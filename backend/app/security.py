from __future__ import annotations

import hashlib
import hmac
import secrets
import time
import uuid
from datetime import datetime, timedelta, timezone

import jwt

from .config import get_settings

ALGORITHM = "HS256"  # pinned; never read from the token header


def sha256_hex(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def hmac_hex(value: str) -> str:
    """Keyed hash with the server pepper. Used for install ids and IP addresses."""
    return hmac.new(get_settings().pepper.encode(), value.encode(), hashlib.sha256).hexdigest()


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


def create_access_token(user_id: str) -> tuple[str, int]:
    s = get_settings()
    now = datetime.now(timezone.utc)
    ttl = timedelta(minutes=s.access_ttl_min)
    payload = {
        "sub": user_id, "jti": uuid.uuid4().hex, "iat": int(now.timestamp()),
        "exp": int((now + ttl).timestamp()), "iss": s.jwt_issuer, "aud": s.jwt_audience, "typ": "access",
    }
    return jwt.encode(payload, s.jwt_secret, algorithm=ALGORITHM), int(ttl.total_seconds())


def decode_access_token(token: str) -> dict:
    s = get_settings()
    claims = jwt.decode(
        token, s.jwt_secret, algorithms=[ALGORITHM], audience=s.jwt_audience, issuer=s.jwt_issuer,
        options={"require": ["exp", "iat", "sub", "jti", "aud", "iss"]},
    )
    if claims.get("typ") != "access":
        raise jwt.InvalidTokenError("wrong token type")
    return claims


def admin_key_ok(presented: str | None) -> bool:
    expected = get_settings().admin_key_sha256
    if not expected or not presented:
        return False
    return hmac.compare_digest(sha256_hex(presented), expected)


def client_ip_from_scope(scope: dict) -> str:
    """Only trusts X-Forwarded-For for the configured number of proxy hops (right-most entries)."""
    hops = get_settings().trust_proxy_hops
    if hops > 0:
        for name, value in scope.get("headers", []):
            if name == b"x-forwarded-for":
                parts = [p.strip() for p in value.decode("latin-1").split(",") if p.strip()]
                if len(parts) >= hops:
                    return parts[-hops]
    client = scope.get("client")
    return client[0] if client else "unknown"


def monotonic() -> float:
    return time.monotonic()
