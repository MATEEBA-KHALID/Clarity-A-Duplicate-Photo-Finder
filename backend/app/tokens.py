from __future__ import annotations

from datetime import timedelta
from typing import Optional

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from .audit import audit
from .config import get_settings
from .models import RefreshToken, User, new_id, utcnow
from .schemas import TokenPair
from .security import create_access_token, new_refresh_token, sha256_hex


def issue_pair(db: Session, user_id: str, family_id: Optional[str] = None) -> TokenPair:
    raw = new_refresh_token()
    db.add(RefreshToken(
        user_id=user_id, family_id=family_id or new_id(), token_hash=sha256_hex(raw),
        expires_at=utcnow() + timedelta(days=get_settings().refresh_ttl_days)))
    access, ttl = create_access_token(user_id)
    return TokenPair(user_id=user_id, access_token=access, refresh_token=raw, expires_in=ttl)


def rotate_refresh(db: Session, raw: str, ip: str) -> Optional[TokenPair]:
    """One-time-use refresh tokens. Presenting a used/revoked token burns the whole family (theft signal)."""
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw)))
    if rt is None:
        return None
    now = utcnow()
    if rt.used_at is not None or rt.revoked_at is not None:
        db.execute(update(RefreshToken)
                   .where(RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None))
                   .values(revoked_at=now))
        audit(db, "refresh_reuse_detected", rt.user_id, ip)
        db.commit()
        return None
    if rt.expires_at < now:
        return None
    user = db.get(User, rt.user_id)
    if user is None:
        return None
    rt.used_at = now
    rt.revoked_at = now
    user.last_seen_at = now
    pair = issue_pair(db, rt.user_id, rt.family_id)
    db.commit()
    return pair


def revoke_family(db: Session, raw: str) -> None:
    rt = db.scalar(select(RefreshToken).where(RefreshToken.token_hash == sha256_hex(raw)))
    if rt:
        db.execute(update(RefreshToken)
                   .where(RefreshToken.family_id == rt.family_id, RefreshToken.revoked_at.is_(None))
                   .values(revoked_at=utcnow()))
        db.commit()
