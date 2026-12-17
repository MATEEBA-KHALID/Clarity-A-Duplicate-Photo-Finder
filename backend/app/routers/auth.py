from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import client_ip
from ..models import ConsentRecord, User
from ..schemas import RefreshIn, RegisterIn, TokenPair
from ..security import hmac_hex
from ..tokens import issue_pair, revoke_family, rotate_refresh

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/register", response_model=TokenPair, status_code=201)
def register(body: RegisterIn, request: Request, db: Session = Depends(get_db)):
    """Creates the anonymous user. Impossible without accepting the *current* Terms + Privacy versions."""
    s = get_settings()
    c = body.consent
    if not c.accepted:
        raise HTTPException(422, "Consent is required to use Clarity")
    if c.terms_version != s.terms_version or c.privacy_version != s.privacy_version:
        raise HTTPException(409, {"code": "consent_outdated", "terms_version": s.terms_version,
                                  "privacy_version": s.privacy_version})
    ip = client_ip(request)
    install_hash = hmac_hex(body.install_id)
    if db.scalar(select(User.id).where(User.install_hash == install_hash)):
        raise HTTPException(409, {"code": "already_registered", "message": "Use /auth/refresh"})

    user = User(install_hash=install_hash, platform=body.platform, app_version=body.app_version)
    db.add(user)
    db.flush()
    db.add(ConsentRecord(user_id=user.id, terms_version=c.terms_version,
                         privacy_version=c.privacy_version, ip_hmac=hmac_hex(ip)))
    pair = issue_pair(db, user.id)
    audit(db, "register", user.id, ip)
    db.commit()
    return pair


@router.post("/refresh", response_model=TokenPair)
def refresh(body: RefreshIn, request: Request, db: Session = Depends(get_db)):
    pair = rotate_refresh(db, body.refresh_token, client_ip(request))
    if pair is None:
        raise HTTPException(401, "Invalid or expired credentials", headers={"WWW-Authenticate": "Bearer"})
    return pair


@router.post("/logout", status_code=204)
def logout(body: RefreshIn, db: Session = Depends(get_db)):
    revoke_family(db, body.refresh_token)
    return Response(status_code=204)
