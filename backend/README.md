# Clarity Backend

FastAPI backend for **Clarity**, a privacy-first duplicate photo finder for Android.

The app never uploads photos. It computes fingerprints on the phone and sends only those. This server groups the fingerprints into duplicate sets, ranks the best photo in each set, streams live scan progress to the app, and records cleanup statistics under an anonymous user ID.

> Companion repo / folder: the Flutter app lives in [`../app`](../app/README.md).

---

## Contents
- [What it does](#what-it-does)
- [What the server receives (and never receives)](#what-the-server-receives-and-never-receives)
- [Tech stack](#tech-stack)
- [Project structure](#project-structure)
- [Quick start](#quick-start)
- [Configuration](#configuration)
- [API overview](#api-overview)
- [Scan lifecycle](#scan-lifecycle)
- [Detection engine](#detection-engine)
- [Security design](#security-design)
- [Testing](#testing)
- [Docker](#docker)
- [Known limitations](#known-limitations)
- [Before going to production](#before-going-to-production)

---

## What it does
- **Consent gate:** a scan can only start for a user who accepted the current Terms and Privacy versions. The server enforces this, not just the screen.
- **Anonymous accounts:** each install gets an anonymous user ID, a short-lived access token and a one-time refresh token.
- **Duplicate detection:** exact copies, visually similar photos, bursts and videos.
- **Best-photo ranking:** one recommended photo per set, with a per-photo similarity score.
- **Live progress:** a Server-Sent Events stream drives the app's scanning animation from real backend state.
- **Cleanup records:** stores which photos the user kept or removed, and rejects any request that keeps none.
- **Data minimisation:** old fingerprints and groups are purged automatically. Users can delete their account and all data.

## What the server receives (and never receives)

| Received per photo | Never received |
|---|---|
| SHA-256 digest | Photo pixels or thumbnails |
| 64-bit perceptual hash (pHash) | File names |
| Blur score | File paths |
| File size, width, height, timestamp | |
| Folder label and an opaque gallery asset ID | |
| Optional AI embedding (8–512 floats) | |

## Tech stack
| Area | Technology |
|---|---|
| Framework | FastAPI, Uvicorn |
| Database | SQLAlchemy 2.0, SQLite in WAL mode (PostgreSQL-ready) |
| Validation | Pydantic v2 (unknown fields rejected) |
| Auth | PyJWT (HS256), rotating refresh tokens |
| Analysis | NumPy |
| Tests | pytest, httpx |
| Container | Docker (Python 3.12 slim, non-root user) |

## Project structure
```
backend/
├── app/
│   ├── main.py          # app factory, middleware, router wiring
│   ├── config.py        # settings and production checks
│   ├── db.py            # engine and sessions
│   ├── models.py        # 9 tables
│   ├── schemas.py       # request/response models
│   ├── security.py      # hashing, HMAC, JWT helpers, admin key check
│   ├── tokens.py        # token issue / rotate / revoke
│   ├── deps.py          # auth + consent dependencies
│   ├── middleware.py    # security headers, body limit, rate limit
│   ├── audit.py         # audit log helper
│   ├── maintenance.py   # retention purge loop
│   ├── analysis.py      # duplicate detection engine (database-free)
│   ├── services.py      # scan lifecycle, progress, background analysis
│   └── routers/         # auth, legal, me, scans, admin
├── tests/               # test_api.py, test_engine.py
├── requirements.txt
├── Dockerfile
└── .env.example
```

## Quick start

Requirements: Python 3.12 (the version the Docker image uses).

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # development: you can leave secrets empty
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- Health check: `GET http://localhost:8000/api/v1/health`
- Interactive docs: `http://localhost:8000/docs` (**development only**, disabled in production)
- Android emulator reaches your PC at `http://10.0.2.2:8000`. A real phone uses your PC's LAN IP.
- If you upgraded from an older version, delete the old `clarity.db` file first (the schema changed).

## Configuration
Settings are read from environment variables (or `.env`). All start with `CLARITY_`.

| Variable | Default / rule |
|---|---|
| `CLARITY_ENV` | `development`. Set `production` to enforce strong secrets and disable docs. |
| `CLARITY_JWT_SECRET` | Required in production, at least 48 characters. |
| `CLARITY_PEPPER` | Required in production, at least 32 characters. Used to HMAC install IDs and IPs. |
| `CLARITY_ADMIN_KEY_SHA256` | SHA-256 hex of your admin key. |
| `CLARITY_DATABASE_URL` | `sqlite:///./data/clarity.db` (set a PostgreSQL URL for scale). |
| `CLARITY_TERMS_VERSION`, `CLARITY_PRIVACY_VERSION` | Current policy versions. Changing them forces re-consent. |
| `CLARITY_TERMS_URL`, `CLARITY_PRIVACY_URL` | Links returned by `/legal/current`. |
| `CLARITY_ACCESS_TTL_MIN` / `CLARITY_REFRESH_TTL_DAYS` | `15` minutes / `30` days. |
| `CLARITY_RETENTION_DAYS` | `30` (fingerprints and groups). Audit logs are kept 90 days. |
| `CLARITY_TRUST_PROXY_HOPS` | Number of reverse-proxy hops to trust for `X-Forwarded-For`. `0` ignores the header. |
| `CLARITY_CORS_ORIGINS` | Empty by default. |

Generate secrets:
```bash
python -c "import secrets; print(secrets.token_urlsafe(64))"
python -c "import hashlib,sys; print(hashlib.sha256(sys.argv[1].encode()).hexdigest())" 'YOUR-LONG-ADMIN-KEY'
```

> **Never commit `.env`, database files or real secrets.** Only `.env.example` belongs in the repository.

## API overview
All routes are under `/api/v1`. "Consent" means the server also requires a current consent record (otherwise `403 consent_required`).

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/health` | Public | Liveness |
| GET | `/legal/current` | Public | Current Terms/Privacy versions and URLs |
| POST | `/auth/register` | Public, rate limited | Create anonymous user with consent; returns tokens |
| POST | `/auth/refresh` | Refresh token | Rotate refresh token, issue a new pair |
| POST | `/auth/logout` | Refresh token | Revoke the token family |
| GET | `/me` | Bearer | Current user summary |
| POST | `/me/consent` | Bearer | Record re-consent after a policy change |
| DELETE | `/me` | Bearer | Delete the account and all its data |
| GET | `/me/stats` | Bearer + consent | Lifetime totals and achievements |
| GET | `/me/report/weekly` | Bearer + consent | Seven-day cleanup report |
| POST | `/scans` | Bearer + consent | Create a scan session |
| GET | `/scans` | Bearer + consent | Scan history |
| GET | `/scans/{id}` | Bearer + consent | Scan state |
| POST | `/scans/{id}/progress` | Bearer + consent | Report stage and totals |
| POST | `/scans/{id}/fingerprints` | Bearer + consent | Upload a batch (max 200) |
| POST | `/scans/{id}/complete` | Bearer + consent | Start analysis |
| POST | `/scans/{id}/cancel` | Bearer + consent | Cancel a scan |
| DELETE | `/scans/{id}` | Bearer + consent | Delete a scan and its fingerprints |
| GET | `/scans/{id}/events` | Bearer + consent | SSE progress stream |
| GET | `/scans/{id}/groups` | Bearer + consent | Duplicate groups (paged, filter by kind) |
| POST | `/scans/{id}/groups/{gid}/resolve` | Bearer + consent | Record which photos were kept/removed |
| GET | `/scans/{id}/insights/{kind}` | Bearer + consent | `blurry`, `screenshots` or `large` |
| GET | `/admin/stats` | `X-Admin-Key` | Aggregate anonymous usage |
| GET | `/admin/users` | `X-Admin-Key` | Anonymous users with scan counts |

## Scan lifecycle
1. `POST /auth/register` after the user accepts the Terms and Privacy Policy.
2. `POST /scans` creates a session (similarity threshold 0–16, default 8).
3. The app uploads fingerprints with `POST /scans/{id}/fingerprints` (the app sends 50 per request) and reports progress.
4. `POST /scans/{id}/complete` starts the analysis in a background task.
5. `GET /scans/{id}/events` streams `{status, stage, progress, message, processed, total}` until the scan is `completed`, `failed` or `cancelled`.
6. `GET /scans/{id}/groups` returns the duplicate sets. After the user decides, `POST .../resolve` records the result.

## Detection engine
Implemented in `app/analysis.py` (no database access, so it is easy to test).

- **Exact:** identical SHA-256.
- **Visual:** perceptual-hash Hamming distance at most the threshold, with an aspect-ratio check. A flat (uniform) hash never matches.
- **Optional AI:** cosine similarity of at least 0.95 on embeddings sent by the client. The server supports it, but the current Flutter app does not send embeddings yet.
- **Clustering:** union-find. Groups larger than 40 are re-split with a stricter cut-off so a long chain of loosely similar photos cannot become one giant group.
- **Bursts:** three or more shots within 10 seconds.
- **Ranking:** sharpness 0.45, resolution 0.30, file size 0.15, not from a messaging folder 0.10.

## Security design
- Anonymous IDs only. The install ID is stored as `HMAC(pepper, install_id)`, and IP addresses only as keyed hashes.
- Access tokens: JWT HS256, 15 minutes, algorithm pinned, issuer/audience/expiry/jti required.
- Refresh tokens: opaque, stored as SHA-256 hashes, one-time use. Reusing a rotated token revokes the whole token family.
- Server-side consent gate on every scan endpoint, with consent versions recorded.
- Every scan and group is looked up by user ID. Someone else's resource returns `404`, not `403`.
- Strict schemas (unknown fields rejected), 2 MB body cap, batch size limits, validation errors that never echo input.
- Per-IP sliding-window rate limits (10/min for auth routes, 240/min otherwise), security headers, no API docs in production, generic 500 errors with a request ID.
- Production refuses to start with a JWT secret under 48 characters or a pepper under 32.
- Admin key checked as a SHA-256 digest in constant time. A wrong key returns `404`.
- Retention: fingerprints and groups purged after 30 days, audit log after 90 days. `DELETE /me` cascades to everything.

## Testing
```bash
cd backend
pytest
```
The suite has **19 tests**: 10 API/security tests (`tests/test_api.py`) and 9 engine tests (`tests/test_engine.py`) covering registration and consent, authorization, token rotation and reuse detection, full scan flow, SSE, account deletion, exact/similar/burst grouping, giant-chain splitting, embeddings, insights and a 5,000-asset performance check.

## Docker
```bash
cd backend
docker build -t clarity-backend .
docker run -p 8000:8000 --env-file .env -v clarity-data:/srv/data clarity-backend
```
The image runs as a non-root user with a single worker (SQLite and the in-memory rate limiter assume one process). Run it behind a TLS-terminating reverse proxy (nginx, Caddy or a cloud load balancer) and set `CLARITY_TRUST_PROXY_HOPS` to match.

## Known limitations
- Terms and Privacy text is a placeholder in the app. The server only returns versions and URLs.
- The rate limiter and refresh-token handling assume a single process. Use Redis or a gateway when running several workers.
- SQLite suits a single server. Use PostgreSQL for scale and add database migrations (for example Alembic).
- The perceptual hash is not rotation- or mirror-invariant, and large crops (about 10%) are only partly detected at the default threshold.
- Registration is open to anyone with the app. Consider Play Integrity checks to stop scripted sign-ups.
- Tests cover the API and engine. There is no load test or penetration test yet.

## Before going to production
- [ ] Set `CLARITY_ENV=production` and real secrets
- [ ] Serve over HTTPS and set `CLARITY_TRUST_PROXY_HOPS`
- [ ] Replace placeholder Terms/Privacy and update the version variables
- [ ] Back up the database and set up monitoring
- [ ] Add dependency scanning and a security review
