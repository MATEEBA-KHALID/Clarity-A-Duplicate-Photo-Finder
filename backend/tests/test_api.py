import secrets

API = "/api/v1"


def legal(client):
    return client.get(f"{API}/legal/current").json()


def register(client, accepted=True, versions=None):
    lg = legal(client)
    body = {
        "install_id": secrets.token_urlsafe(32), "platform": "android", "app_version": "1.0.0",
        "consent": {"accepted": accepted, "terms_version": (versions or lg)["terms_version"],
                    "privacy_version": (versions or lg)["privacy_version"]},
    }
    return client.post(f"{API}/auth/register", json=body)


def authed(client):
    r = register(client)
    assert r.status_code == 201, r.text
    d = r.json()
    return d, {"Authorization": f"Bearer {d['access_token']}"}


def fp(i, sha=None, phash=None, **kw):
    base = {"asset_id": f"asset-{i}", "media_type": "image", "folder": "Camera", "sha256": sha or f"{i:064x}",
            "phash": phash, "size_bytes": 1000 * (i + 1), "width": 4000, "height": 3000,
            "created_ts": 1_700_000_000_000 + i * 3_600_000, "blur_score": 100.0}
    base.update(kw)
    return base


def run_scan(client, h, items):
    sid = client.post(f"{API}/scans", json={"folders": ["Camera", "WhatsApp"]}, headers=h).json()["id"]
    assert client.post(f"{API}/scans/{sid}/progress", json={"stage": "indexing", "total_assets": len(items)},
                       headers=h).status_code == 200
    r = client.post(f"{API}/scans/{sid}/fingerprints", json={"items": items}, headers=h)
    assert r.status_code == 200, r.text
    assert client.post(f"{API}/scans/{sid}/complete", headers=h).status_code == 200
    return sid


def test_register_requires_current_consent(client):
    assert register(client, accepted=False).status_code == 422
    r = register(client, versions={"terms_version": "old", "privacy_version": "old"})
    assert r.status_code == 409 and r.json()["detail"]["code"] == "consent_outdated"


def test_unauthenticated_rejected(client):
    assert client.get(f"{API}/me").status_code == 401
    assert client.post(f"{API}/scans", json={}).status_code == 401


def test_security_headers(client):
    r = client.get(f"{API}/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "x-request-id" in r.headers


def test_full_scan_flow(client):
    _, h = authed(client)
    items = [fp(0, sha="a" * 64, phash="1234567890abcdef"), fp(1, sha="a" * 64, phash="1234567890abcdef"),
             fp(2, phash="1234567890abcde0", blur_score=400.0), fp(3, phash="0f0f0f0f0f0f0f0f", blur_score=5.0),
             fp(4, phash="00ff00ff00ff00f0", is_screenshot=True)]
    sid = run_scan(client, h, items)

    scan = client.get(f"{API}/scans/{sid}", headers=h).json()
    assert scan["status"] == "completed" and scan["progress"] == 1.0
    assert scan["groups_found"] == 1 and scan["blurry_assets"] == 1 and scan["screenshot_assets"] == 1

    page = client.get(f"{API}/scans/{sid}/groups", headers=h).json()
    g = page["items"][0]
    assert page["total"] == 1 and g["recommended_asset_id"] == "asset-2"
    gid = g["id"]

    # cannot delete everything
    bad = client.post(f"{API}/scans/{sid}/groups/{gid}/resolve", headers=h,
                      json={"keep_asset_ids": [], "deleted_asset_ids": ["asset-0"]})
    assert bad.status_code == 422
    overlap = client.post(f"{API}/scans/{sid}/groups/{gid}/resolve", headers=h,
                          json={"keep_asset_ids": ["asset-2"], "deleted_asset_ids": ["asset-2"]})
    assert overlap.status_code == 422

    ok = client.post(f"{API}/scans/{sid}/groups/{gid}/resolve", headers=h,
                     json={"keep_asset_ids": ["asset-2"], "deleted_asset_ids": ["asset-0", "asset-1"]})
    assert ok.status_code == 200 and ok.json()["bytes_recovered"] == 3000
    assert client.post(f"{API}/scans/{sid}/groups/{gid}/resolve", headers=h,
                       json={"keep_asset_ids": ["asset-2"]}).status_code == 409

    stats = client.get(f"{API}/me/stats", headers=h).json()
    assert stats["photos_removed"] == 2 and stats["bytes_recovered"] == 3000
    assert any(a["key"] == "gallery_organized" and a["unlocked"] for a in stats["achievements"])
    assert client.get(f"{API}/me/report/weekly", headers=h).json()["scans"] == 1
    assert len(client.get(f"{API}/scans/{sid}/insights/blurry", headers=h).json()) == 1


def test_sse_stream_ends_on_completion(client):
    _, h = authed(client)
    sid = run_scan(client, h, [fp(0, phash="1234567890abcdef")])
    with client.stream("GET", f"{API}/scans/{sid}/events", headers=h) as r:
        body = r.read().decode()
    assert "event: progress" in body and '"status": "completed"' in body


def test_cannot_access_other_users_scan(client):
    _, h1 = authed(client)
    _, h2 = authed(client)
    sid = run_scan(client, h1, [fp(0, phash="1234567890abcdef")])
    assert client.get(f"{API}/scans/{sid}", headers=h2).status_code == 404
    assert client.post(f"{API}/scans/{sid}/complete", headers=h2).status_code == 404
    assert client.delete(f"{API}/scans/{sid}", headers=h2).status_code == 404


def test_refresh_rotation_and_reuse_detection(client):
    d, _ = authed(client)
    r1 = client.post(f"{API}/auth/refresh", json={"refresh_token": d["refresh_token"]})
    assert r1.status_code == 200
    new = r1.json()
    # replaying the old token is a theft signal: whole family dies
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": d["refresh_token"]}).status_code == 401
    assert client.post(f"{API}/auth/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401


def test_validation_rejects_bad_input(client):
    _, h = authed(client)
    sid = client.post(f"{API}/scans", json={}, headers=h).json()["id"]
    bad = fp(0, sha="not-a-hash")
    assert client.post(f"{API}/scans/{sid}/fingerprints", json={"items": [bad]}, headers=h).status_code == 422
    assert client.post(f"{API}/scans/{sid}/fingerprints", json={"items": [fp(0)], "extra": 1},
                       headers=h).status_code == 422
    assert client.get(f"{API}/scans/not-a-valid-id", headers=h).status_code == 422


def test_delete_account_kills_token(client):
    _, h = authed(client)
    assert client.delete(f"{API}/me", headers=h).status_code == 204
    assert client.get(f"{API}/me", headers=h).status_code == 401


def test_admin_stats_needs_key(client):
    assert client.get(f"{API}/admin/stats").status_code == 404
    assert client.get(f"{API}/admin/stats", headers={"X-Admin-Key": "wrong"}).status_code == 404
    r = client.get(f"{API}/admin/stats", headers={"X-Admin-Key": "admin-key-for-tests"})
    assert r.status_code == 200 and r.json()["total_users"] >= 1
    assert client.get(f"{API}/admin/users", headers={"X-Admin-Key": "admin-key-for-tests"}).status_code == 200
