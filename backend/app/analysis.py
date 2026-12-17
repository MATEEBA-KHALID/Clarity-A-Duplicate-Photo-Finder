"""Pure duplicate-detection engine (numpy only, no DB). Works on fingerprints, never on pixels.

Edge types between assets:
  exact      identical SHA-256                       strength 1.0
  perceptual pHash Hamming distance <= threshold     strength 1 - d/64
  embedding  cosine similarity >= emb threshold      strength = cosine   (optional AI path)
Components are found with union-find; oversized components are re-split with a stricter cut
so a chain of loosely-similar photos can never collapse into one giant "duplicate" set.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Callable, Optional

import numpy as np

MAX_GROUP = 40
MAX_EDGES = 2_000_000
BURST_WINDOW_MS = 10_000
LOW_QUALITY_FOLDERS = {"whatsapp", "telegram", "messenger", "messaging"}

_M1 = np.uint64(0x5555555555555555)
_M2 = np.uint64(0x3333333333333333)
_M4 = np.uint64(0x0F0F0F0F0F0F0F0F)
_H01 = np.uint64(0x0101010101010101)


def popcount64(x: np.ndarray) -> np.ndarray:
    x = x - ((x >> np.uint64(1)) & _M1)
    x = (x & _M2) + ((x >> np.uint64(2)) & _M2)
    x = (x + (x >> np.uint64(4))) & _M4
    return ((x * _H01) >> np.uint64(56)).astype(np.uint8)


@dataclass(slots=True)
class AssetInfo:
    asset_id: str
    media_type: str  # image | video
    folder: str
    sha256: str
    phash: Optional[int] = None
    size_bytes: int = 0
    width: int = 0
    height: int = 0
    duration_ms: int = 0
    created_ts: int = 0
    blur_score: Optional[float] = None
    is_screenshot: bool = False
    embedding: Optional[np.ndarray] = None


@dataclass(slots=True)
class MemberResult:
    index: int
    score: float
    similarity: float
    rank: int
    is_recommended: bool


@dataclass(slots=True)
class GroupResult:
    kind: str
    members: list[MemberResult] = field(default_factory=list)
    keeper_index: int = 0
    reclaimable_bytes: int = 0


Report = Callable[[str, float, str], None]


def _aspect_ok(a: AssetInfo, b: AssetInfo, tol: float = 0.12) -> bool:
    if min(a.width, a.height, b.width, b.height) <= 0:
        return True
    ra, rb = a.width / a.height, b.width / b.height
    return abs(ra - rb) / max(ra, rb) <= tol


def _usable_hash(h: Optional[int]) -> bool:
    # all-zero / all-one hashes come from flat images; they match everything, so don't trust them
    return h is not None and h not in (0, 0xFFFFFFFFFFFFFFFF)


def _exact_edges(assets: list[AssetInfo]) -> list[tuple[int, int, float]]:
    buckets: dict[tuple[str, str], list[int]] = {}
    for i, a in enumerate(assets):
        buckets.setdefault((a.media_type, a.sha256), []).append(i)
    edges = []
    for idxs in buckets.values():
        for a, b in zip(idxs, idxs[1:]):  # a chain is enough: all strengths are 1.0
            edges.append((a, b, 1.0))
    return edges


def _phash_edges(assets: list[AssetInfo], media: str, t: int) -> list[tuple[int, int, float]]:
    idxs = [i for i, a in enumerate(assets) if a.media_type == media and _usable_hash(a.phash)]
    n = len(idxs)
    if n < 2:
        return []
    hashes = np.array([assets[i].phash for i in idxs], dtype=np.uint64)
    block = max(1, 4_000_000 // n)
    edges: list[tuple[int, int, float]] = []
    for start in range(0, n, block):
        end = min(n, start + block)
        pc = popcount64(hashes[start:end, None] ^ hashes[None, :])
        rows, cols = np.nonzero(pc <= t)
        for r, c in zip(rows.tolist(), cols.tolist()):
            i = start + r
            if c <= i:
                continue
            a, b = assets[idxs[i]], assets[idxs[c]]
            if a.sha256 == b.sha256 or not _aspect_ok(a, b):
                continue
            if media == "video" and abs(a.duration_ms - b.duration_ms) > 1000:
                continue
            edges.append((idxs[i], idxs[c], 1.0 - int(pc[r, c]) / 64.0))
            if len(edges) >= MAX_EDGES:
                return edges
    return edges


def _embedding_edges(assets: list[AssetInfo], thr: float) -> list[tuple[int, int, float]]:
    by_dim: dict[int, list[int]] = {}
    for i, a in enumerate(assets):
        if a.media_type == "image" and a.embedding is not None:
            by_dim.setdefault(len(a.embedding), []).append(i)
    edges: list[tuple[int, int, float]] = []
    for idxs in by_dim.values():
        n = len(idxs)
        if n < 2:
            continue
        mat = np.vstack([assets[i].embedding for i in idxs]).astype(np.float32)
        norms = np.linalg.norm(mat, axis=1, keepdims=True)
        mat = mat / np.maximum(norms, 1e-9)
        block = max(1, 4_000_000 // n)
        for start in range(0, n, block):
            end = min(n, start + block)
            sims = mat[start:end] @ mat.T
            rows, cols = np.nonzero(sims >= thr)
            for r, c in zip(rows.tolist(), cols.tolist()):
                i = start + r
                if c <= i:
                    continue
                a, b = assets[idxs[i]], assets[idxs[c]]
                if a.sha256 == b.sha256 or not _aspect_ok(a, b):
                    continue
                edges.append((idxs[i], idxs[c], float(sims[r, c])))
                if len(edges) >= MAX_EDGES:
                    return edges
    return edges


def _components(nodes: list[int], edges, min_strength: float):
    parent = {n: n for n in nodes}

    def find(x: int) -> int:
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for i, j, s in edges:
        if s >= min_strength:
            ri, rj = find(i), find(j)
            if ri != rj:
                parent[ri] = rj
    comps: dict[int, list[int]] = {}
    for n in nodes:
        comps.setdefault(find(n), []).append(n)
    edges_by_root: dict[int, list] = {}
    for e in edges:
        if e[2] >= min_strength:
            edges_by_root.setdefault(find(e[0]), []).append(e)
    return [(c, edges_by_root.get(r, [])) for r, c in comps.items()]


def cluster(nodes: list[int], edges, min_strength: float, max_group: int = MAX_GROUP) -> list[list[int]]:
    out: list[list[int]] = []
    for comp, comp_edges in _components(nodes, edges, min_strength):
        if len(comp) < 2:
            continue
        if len(comp) <= max_group or min_strength >= 0.999:
            out.append(comp)
            continue
        nxt = min(1.0, min_strength + (1.0 - min_strength) / 2)
        if nxt - min_strength < 0.001:
            nxt = 1.0
        out.extend(cluster(comp, comp_edges, nxt, max_group))
    return out


def _norm(values: list[float]) -> list[float]:
    mx = max(values) if values else 0.0
    return [v / mx if mx > 0 else 1.0 for v in values]


def _similarity(a: AssetInfo, b: AssetInfo) -> float:
    if a.sha256 == b.sha256:
        return 1.0
    if _usable_hash(a.phash) and _usable_hash(b.phash):
        return 1.0 - bin(a.phash ^ b.phash).count("1") / 64.0
    if a.embedding is not None and b.embedding is not None and len(a.embedding) == len(b.embedding):
        na, nb = np.linalg.norm(a.embedding), np.linalg.norm(b.embedding)
        if na > 0 and nb > 0:
            return float(np.dot(a.embedding, b.embedding) / (na * nb))
    return 0.0


def rank_group(assets: list[AssetInfo], comp: list[int]) -> GroupResult:
    members = [assets[i] for i in comp]
    sharp = _norm([math.log1p(max(m.blur_score or 0.0, 0.0)) for m in members])
    res = _norm([float(m.width * m.height) for m in members])
    size = _norm([float(m.size_bytes) for m in members])
    bonus = [0.0 if m.folder.lower() in LOW_QUALITY_FOLDERS else 1.0 for m in members]
    scores = [0.45 * s + 0.30 * r + 0.15 * z + 0.10 * b for s, r, z, b in zip(sharp, res, size, bonus)]
    order = sorted(range(len(comp)), key=lambda k: (-scores[k], members[k].created_ts or 1 << 62, members[k].asset_id))
    keeper_local = order[0]
    keeper = members[keeper_local]

    if len({m.sha256 for m in members}) == 1:
        kind = "exact"
    elif keeper.media_type == "video":
        kind = "video"
    else:
        span = max(m.created_ts for m in members) - min(m.created_ts for m in members)
        kind = "burst" if len(members) >= 3 and 0 < span <= BURST_WINDOW_MS else "similar"

    result = GroupResult(kind=kind, keeper_index=comp[keeper_local])
    for rank, k in enumerate(order):
        result.members.append(MemberResult(
            index=comp[k], score=round(scores[k], 4), similarity=round(_similarity(keeper, members[k]), 4),
            rank=rank, is_recommended=(k == keeper_local)))
    result.reclaimable_bytes = sum(m.size_bytes for k, m in enumerate(members) if k != keeper_local)
    return result


def analyze(assets: list[AssetInfo], threshold: int = 8, use_embeddings: bool = False,
            emb_threshold: float = 0.95, include_videos: bool = True,
            report: Optional[Report] = None) -> list[GroupResult]:
    report = report or (lambda *_: None)
    threshold = max(0, min(16, threshold))
    if not include_videos:
        assets = [a for a in assets if a.media_type == "image"]

    report("grouping", 0.82, "Matching identical files")
    edges = _exact_edges(assets)
    report("grouping", 0.85, "Comparing visual fingerprints")
    edges += _phash_edges(assets, "image", threshold)
    if include_videos:
        edges += _phash_edges(assets, "video", threshold)
    if use_embeddings:
        report("grouping", 0.89, "Comparing AI embeddings")
        edges += _embedding_edges(assets, emb_threshold)

    min_strength = 1.0 - threshold / 64.0
    comps = cluster(list(range(len(assets))), edges, min(min_strength, 0.999))
    report("ranking", 0.94, "Picking the best photo in each set")
    groups = [rank_group(assets, c) for c in comps]
    groups.sort(key=lambda g: -g.reclaimable_bytes)
    return groups


def insights(assets: list[AssetInfo], blur_threshold: float, large_bytes: int) -> dict[str, list[int]]:
    return {
        "blurry": [i for i, a in enumerate(assets)
                   if a.media_type == "image" and a.blur_score is not None and a.blur_score < blur_threshold],
        "screenshots": [i for i, a in enumerate(assets) if a.is_screenshot],
        "large": [i for i, a in enumerate(assets) if a.size_bytes >= large_bytes],
    }
