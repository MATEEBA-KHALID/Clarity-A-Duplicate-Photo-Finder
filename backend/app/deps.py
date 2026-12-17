from __future__ import annotations

from dataclasses import dataclass
from datetime import timedelta

import jwt
from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select

from .config import get_settings
from .db import SessionLocal
from .models import ConsentRecord, User, utcnow
from .security import client_ip_from_scope, decode_access_token

bearer = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class AuthUser:
    id: str
    consent_ok: bool


def _unauthorized() -> HTTPException:
    return HTTPException(401, "Invalid or expired credentials", headers={"WWW-Authenticate": "Bearer"})


def latest_consent(db, user_id: str):
    return db.scalar(select(ConsentRecord).where(ConsentRecord.user_id == user_id)
                     .order_by(ConsentRecord.accepted_at.desc(), ConsentRecord.id.desc()).limit(1))


def consent_is_current(consent) -> bool:
    s = get_settings()
    return bool(consent and consent.terms_version == s.terms_version
                and consent.privacy_version == s.privacy_version)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(bearer)) -> AuthUser:
    """Own short-lived DB session so streaming endpoints don't pin a connection."""
    if creds is None or creds.scheme.lower() != "bearer":
        raise _unauthorized()
    try:
        claims = decode_access_token(creds.credentials)
    except jwt.PyJWTError:
        raise _unauthorized()
    uid = claims["sub"]
    with SessionLocal() as db:
        user = db.get(User, uid)
        if user is None:  # deleted account => token is dead immediately
            raise _unauthorized()
        now = utcnow()
        if now - user.last_seen_at > timedelta(minutes=5):
            user.last_seen_at = now
            db.commit()
        return AuthUser(uid, consent_is_current(latest_consent(db, uid)))


def consented_user(user: AuthUser = Depends(current_user)) -> AuthUser:
    if not user.consent_ok:
        raise HTTPException(403, {"code": "consent_required",
                                  "message": "Accept the current Terms and Privacy Policy to continue."})
    return user


def client_ip(request: Request) -> str:
    return client_ip_from_scope(request.scope)
