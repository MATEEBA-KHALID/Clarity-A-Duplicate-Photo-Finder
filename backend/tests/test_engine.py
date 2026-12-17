import random

import numpy as np

from app.analysis import AssetInfo, analyze, insights, popcount64


def mk(i, sha=None, phash=None, **kw):
    base = dict(asset_id=f"a{i}", media_type="image", folder="Camera", sha256=sha or f"{i:064x}",
                phash=phash, size_bytes=1000, width=4000, height=3000, created_ts=1_700_000_000_000 + i * 3_600_000)
    base.update(kw)
    return AssetInfo(**base)


def test_popcount():
    x = np.array([0, 1, 0xFFFFFFFFFFFFFFFF, 0xF0F0], dtype=np.uint64)
    assert popcount64(x).tolist() == [0, 1, 64, 8]


def test_exact_and_similar_groups():
    h = 0x1234567890ABCDEF
    assets = [
        mk(0, sha="a" * 64, phash=h, size_bytes=900),
        mk(1, sha="a" * 64, phash=h, size_bytes=900, folder="WhatsApp"),          # exact copy
        mk(2, phash=h ^ 0b111, blur_score=300.0),                                  # near-duplicate, sharper
        mk(3, phash=0x0F0F0F0F0F0F0F0F),                                           # unrelated
    ]
    groups = analyze(assets, threshold=8)
    assert len(groups) == 1
    g = groups[0]
    assert {m.index for m in g.members} == {0, 1, 2}
    assert g.keeper_index == 2                      # sharpest wins
    assert g.kind == "similar"
    assert g.reclaimable_bytes == 1800


def test_exact_group_prefers_camera_over_whatsapp():
    assets = [mk(i, sha="b" * 64, phash=i + 1, folder="WhatsApp" if i == 0 else "Camera") for i in range(3)]
    g = analyze(assets)[0]
    assert g.kind == "exact"
    assert assets[g.keeper_index].folder == "Camera"


def test_burst_detection():
    h = 0xAAAAAAAAAAAAAAAA
    assets = [mk(i, phash=h ^ i, created_ts=1_700_000_000_000 + i * 500) for i in range(4)]
    assert analyze(assets)[0].kind == "burst"


def test_flat_hash_never_matches():
    assets = [mk(0, phash=0), mk(1, phash=0)]
    assert analyze(assets) == []


def test_giant_chain_is_split():
    # hashes that differ by one bit each step form a long chain; it must not become one 100-photo set
    h = 0
    assets = []
    for i in range(100):
        h = (h ^ (1 << (i % 60))) | (1 << 62)
        assets.append(mk(i, phash=h))
    groups = analyze(assets, threshold=8)
    assert all(len(g.members) <= 40 for g in groups)


def test_embedding_path():
    rng = np.random.default_rng(1)
    v = rng.normal(size=64)
    assets = [mk(0, phash=0x1111111111111111, embedding=v),
              mk(1, phash=0xEEEEEEEE00000000, embedding=v + rng.normal(scale=0.01, size=64)),
              mk(2, phash=0x7777777777777777, embedding=rng.normal(size=64))]
    assert analyze(assets, use_embeddings=False) == []
    groups = analyze(assets, use_embeddings=True)
    assert len(groups) == 1 and {m.index for m in groups[0].members} == {0, 1}


def test_insights():
    assets = [mk(0, blur_score=10.0), mk(1, is_screenshot=True), mk(2, size_bytes=30 * 1024 * 1024)]
    ins = insights(assets, 60.0, 25 * 1024 * 1024)
    assert ins == {"blurry": [0], "screenshots": [1], "large": [2]}


def test_performance_5k():
    random.seed(0)
    assets = [mk(i, phash=random.getrandbits(64)) for i in range(5000)]
    assert analyze(assets) is not None
