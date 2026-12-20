"""Central configuration. Fails closed in production if secrets are weak."""
from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from functools import lru_cache

try:  # optional .env support
    from dotenv import load_dotenv

    load_dotenv()
except Exception:  # pragma: no cover
    pass


def _int(name: str, default: int) -> int:
    try:
        return int(os.getenv(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    env: str
    database_url: str
    jwt_secret: str
    pepper: str
    admin_key_sha256: str
    access_ttl_min: int
    refresh_ttl_days: int
    terms_version: str
    privacy_version: str
    terms_url: str
    privacy_url: str
    cors_origins: tuple[str, ...]
    trust_proxy_hops: int
    max_body_bytes: int
    rate_auth_per_min: int
    rate_default_per_min: int
    retention_days: int
    max_assets_per_scan: int
    large_file_bytes: int
    blur_threshold: float
    jwt_issuer: str = "clarity-api"
    jwt_audience: str = "clarity-app"

    @property
    def is_prod(self) -> bool:
        return self.env == "production"


@lru_cache
def get_settings() -> Settings:
    env = os.getenv("CLARITY_ENV", "development").lower()
    jwt_secret = os.getenv("CLARITY_JWT_SECRET", "")
    pepper = os.getenv("CLARITY_PEPPER", "")

    if env == "production":
        if len(jwt_secret) < 48 or len(pepper) < 32:
            raise RuntimeError(
                "Refusing to start: CLARITY_JWT_SECRET (>=48 chars) and "
                "CLARITY_PEPPER (>=32 chars) must be set in production."
            )
    else:  # dev/test: ephemeral secrets, tokens die on restart
        jwt_secret = jwt_secret or secrets.token_urlsafe(64)
        pepper = pepper or secrets.token_urlsafe(32)

    origins = tuple(o.strip() for o in os.getenv("CLARITY_CORS_ORIGINS", "").split(",") if o.strip())
    return Settings(
        env=env,
        database_url=os.getenv("CLARITY_DATABASE_URL", "sqlite:///./clarity.db"),
        jwt_secret=jwt_secret,
        pepper=pepper,
        admin_key_sha256=os.getenv("CLARITY_ADMIN_KEY_SHA256", "").lower(),
        access_ttl_min=_int("CLARITY_ACCESS_TTL_MIN", 15),
        refresh_ttl_days=_int("CLARITY_REFRESH_TTL_DAYS", 30),
        terms_version=os.getenv("CLARITY_TERMS_VERSION", "2026-11-29"),
        privacy_version=os.getenv("CLARITY_PRIVACY_VERSION", "2026-11-29"),
        terms_url=os.getenv("CLARITY_TERMS_URL", "https://example.com/terms"),
        privacy_url=os.getenv("CLARITY_PRIVACY_URL", "https://example.com/privacy"),
        cors_origins=origins,
        trust_proxy_hops=_int("CLARITY_TRUST_PROXY_HOPS", 0),
        max_body_bytes=_int("CLARITY_MAX_BODY_BYTES", 2_000_000),
        rate_auth_per_min=_int("CLARITY_RATE_AUTH_PER_MIN", 10),
        rate_default_per_min=_int("CLARITY_RATE_DEFAULT_PER_MIN", 240),
        retention_days=_int("CLARITY_RETENTION_DAYS", 30),
        max_assets_per_scan=_int("CLARITY_MAX_ASSETS_PER_SCAN", 200_000),
        large_file_bytes=_int("CLARITY_LARGE_FILE_BYTES", 25 * 1024 * 1024),
        blur_threshold=float(os.getenv("CLARITY_BLUR_THRESHOLD", "60")),
    )
