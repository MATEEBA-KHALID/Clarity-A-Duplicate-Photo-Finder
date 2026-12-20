# Clarity Backend (FastAPI + SQLite)

Privacy-first duplicate-photo backend. **Photos never leave the phone.** The app uploads only fingerprints
(SHA-256, 64-bit perceptual hash, size, dimensions, folder label, date, blur score, optional AI embedding).
The server groups them, ranks the best photo per set, tracks scan state live, and records cleanup stats.

## Run
```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env            # dev: leave secrets empty (random per start). prod: fill them in
uvicorn app.main:app --reload   # docs at /docs in development only
pytest                          # run the tests
```
Android emulator -> `http://10.0.2.2:8000`. Real device: HTTPS only.

## Flow (matches your app)
1. Install -> **consent gate** (`GET /legal/current`) -> user taps Agree -> `POST /auth/register`
   (rejected unless accepted + current policy versions). Returns anonymous `user_id`, 15-min JWT, rotating refresh token.
2. Folder screen -> gallery permission (device) -> real folders, WhatsApp replaces Messaging (device).
3. `POST /scans` -> `/progress` -> `/fingerprints` (batches of <=200) -> `/complete`.
4. **Animation**: `GET /scans/{id}/events` (SSE) streams `{status, stage, progress 0..1, message, processed/total}`.
   Stages: created -> indexing -> hashing (progress follows uploads) -> grouping -> ranking -> completed.
5. `GET /scans/{id}/groups` -> user keeps one set -> `POST /scans/{id}/groups/{gid}/resolve`.
   Server rejects any request that keeps nothing.

## Endpoints (`/api/v1`)
| Method | Path | Purpose |
|---|---|---|
| GET | /health, /legal/current | liveness, policy versions |
| POST | /auth/register, /auth/refresh, /auth/logout | anonymous account, rotation, revoke |
| GET/DELETE | /me | profile / **erase account + all data** |
| POST | /me/consent | re-consent after policy change |
| GET | /me/stats, /me/report/weekly | savings, achievements, weekly cleanup report |
| POST/GET | /scans, /scans/{id} | create / status / history |
| POST | /scans/{id}/progress, /fingerprints, /complete, /cancel | scan lifecycle |
| GET | /scans/{id}/events | live SSE progress |
| GET | /scans/{id}/groups?kind=&status= | exact / similar / burst / video sets with keeper + similarity |
| GET | /scans/{id}/insights/{blurry,screenshots,large} | cleanup lists |
| POST | /scans/{id}/groups/{gid}/resolve | record keep/delete |
| DELETE | /scans/{id} | delete a scan and its fingerprints |
| GET | /admin/stats, /admin/users | usage counts per anonymous user (`X-Admin-Key`) |

## Detection engine (`app/analysis.py`)
exact (SHA-256) + visual (pHash Hamming <= threshold, aspect-ratio guard) + optional AI embedding cosine,
union-find clustering with automatic re-splitting of chains > 40 photos, burst detection (>=3 shots in 10 s),
best-photo ranking (sharpness 45%, resolution 30%, size 15%, not-from-WhatsApp 10%).
To add AI: have the app send a TFLite embedding per photo (`embedding`, 8-512 floats) and create the scan with `use_embeddings: true`.

## Security design
- Anonymous IDs only; install id stored as HMAC(pepper); IPs stored only as keyed hashes.
- JWT HS256 pinned, 15 min, iss/aud/exp/jti required; refresh tokens opaque, hashed at rest, one-time use,
  **reuse revokes the whole token family**. Deleted accounts invalidate tokens immediately.
- Consent enforced server-side on every scan endpoint; consent versions recorded.
- Ownership check on every scan/group (404 for both "missing" and "not yours" -> no IDOR oracle).
- Strict pydantic schemas (`extra=forbid`, regex/length/range limits), 2 MB body cap, batch caps, validation errors never echo input.
- Per-IP sliding-window rate limits (auth 10/min, register 30/h), security headers, no docs/OpenAPI in production,
  generic 500s with request id, secrets required at boot in production, constant-time admin key check.
- Data minimisation: fingerprints/groups auto-purged after `CLARITY_RETENTION_DAYS` (30), audit log after 90 days.

## Before you go live (honest limits)
- Terms/Privacy text is yours to write; `/legal/current` only carries versions + URLs.
- Run behind HTTPS (nginx/Caddy/cloud LB) and set `CLARITY_TRUST_PROXY_HOPS`. Add certificate pinning in the app.
- Rate limiter is in-memory per process: with several workers use Redis or your gateway.
- SQLite suits one server process. For scale move to PostgreSQL (code already supports it) and add Alembic.
- Registration is open to anyone who has the app; add Play Integrity verification to stop scripted signups.
- "No breaches" cannot be guaranteed by code alone: add dependency scanning, backups, monitoring, and a pen test.
