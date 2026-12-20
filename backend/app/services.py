"""Scan state machine helpers + the background analysis job."""
from __future__ import annotations

import json
import logging
from typing import Optional

import numpy as np
from sqlalchemy import select

from . import analysis
from .config import get_settings
from .db import SessionLocal
from .models import DuplicateGroup, Fingerprint, GroupMember, ScanSession, utcnow

log = logging.getLogger("clarity.analysis")

ACTIVE = ("created", "scanning", "analyzing")
TERMINAL = ("completed", "failed", "cancelled")

STAGE_MESSAGES = {
    "created": "Preparing scan",
    "indexing": "Reading your gallery",
    "hashing": "Fingerprinting photos and videos",
    "grouping": "Finding exact and visual duplicates",
    "ranking": "Picking the best photo in each set",
    "completed": "Scan complete",
    "failed": "Scan failed",
    "cancelled": "Scan cancelled",
}


def compute_progress(stage: str, processed: int, total: int) -> float:
    """Single source of truth for the number the app's animation is bound to."""
    if stage == "created":
        return 0.0
    if stage == "indexing":
        return 0.03
    if stage == "hashing":
        frac = min(processed / total, 1.0) if total > 0 else 0.0
        return round(0.05 + 0.75 * frac, 4)
    if stage == "grouping":
        return 0.82
    if stage == "ranking":
        return 0.94
    return 1.0 if stage == "completed" else 0.0


def touch(db, scan: ScanSession, **fields) -> ScanSession:
    for k, v in fields.items():
        setattr(scan, k, v)
    scan.version += 1
    scan.updated_at = utcnow()
    db.commit()
    return scan


def _to_asset(f: Fingerprint) -> analysis.AssetInfo:
    emb = np.asarray(json.loads(f.embedding), dtype=np.float32) if f.embedding else None
    return analysis.AssetInfo(
        asset_id=f.asset_id, media_type=f.media_type, folder=f.folder, sha256=f.sha256,
        phash=int(f.phash, 16) if f.phash else None, size_bytes=f.size_bytes, width=f.width,
        height=f.height, duration_ms=f.duration_ms, created_ts=f.created_ts, blur_score=f.blur_score,
        is_screenshot=f.is_screenshot, embedding=emb)


def run_analysis(scan_id: str) -> None:
    s = get_settings()
    db = SessionLocal()
    try:
        scan = db.get(ScanSession, scan_id)
        if scan is None or scan.status != "analyzing":
            return
        rows = db.scalars(select(Fingerprint).where(Fingerprint.scan_id == scan_id)).all()
        assets = [_to_asset(r) for r in rows]
        if not scan.include_videos:  # filter here so indices below always refer to this list
            assets = [a for a in assets if a.media_type == "image"]

        def report(stage: str, progress: float, message: str) -> None:
            db.refresh(scan)
            if scan.status == "cancelled":
                raise InterruptedError
            touch(db, scan, stage=stage, progress=progress, message=message)

        groups = analysis.analyze(
            assets, threshold=scan.similarity_threshold, use_embeddings=scan.use_embeddings,
            include_videos=scan.include_videos, report=report)
        ins = analysis.insights(assets, s.blur_threshold, s.large_file_bytes)

        for g in groups:
            db_group = DuplicateGroup(
                scan_id=scan_id, kind=g.kind, recommended_asset_id=assets[g.keeper_index].asset_id,
                reclaimable_bytes=g.reclaimable_bytes)
            for m in g.members:
                a = assets[m.index]
                db_group.members.append(GroupMember(
                    asset_id=a.asset_id, folder=a.folder, media_type=a.media_type, size_bytes=a.size_bytes,
                    width=a.width, height=a.height, created_ts=a.created_ts, blur_score=a.blur_score,
                    similarity=m.similarity, score=m.score, rank=m.rank, is_recommended=m.is_recommended))
            db.add(db_group)
        db.flush()

        touch(db, scan, status="completed", stage="completed", progress=1.0,
              message=STAGE_MESSAGES["completed"], completed_at=utcnow(),
              groups_found=len(groups), duplicate_assets=sum(len(g.members) - 1 for g in groups),
              reclaimable_bytes=sum(g.reclaimable_bytes for g in groups),
              blurry_assets=len(ins["blurry"]), screenshot_assets=len(ins["screenshots"]),
              large_assets=len(ins["large"]))
    except InterruptedError:
        db.rollback()
    except Exception:  # never leak internals to the client
        log.exception("analysis failed for scan %s", scan_id)
        db.rollback()
        scan = db.get(ScanSession, scan_id)
        if scan is not None:
            touch(db, scan, status="failed", stage="failed", message=STAGE_MESSAGES["failed"])
    finally:
        db.close()
