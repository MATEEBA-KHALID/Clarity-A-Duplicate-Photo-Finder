from datetime import timedelta

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..deps import AuthUser, client_ip, consent_is_current, consented_user, current_user, latest_consent
from ..models import CleanupEvent, ConsentRecord, DuplicateGroup, ScanSession, User, utcnow
from ..schemas import Achievement, ConsentIn, ConsentOut, MeOut, StatsOut, WeeklyReportOut
from ..security import hmac_hex

router = APIRouter(prefix="/me", tags=["me"])

MB100 = 100 * 1024 * 1024


@router.get("", response_model=MeOut)
def me(user: AuthUser = Depends(current_user), db: Session = Depends(get_db)):
    u = db.get(User, user.id)
    c = latest_consent(db, user.id)
    return MeOut(user_id=u.id, created_at=u.created_at, last_seen_at=u.last_seen_at,
                 consent=ConsentOut.model_validate(c) if c else None, consent_current=consent_is_current(c))


@router.post("/consent", response_model=ConsentOut)
def accept_consent(body: ConsentIn, request: Request, user: AuthUser = Depends(current_user),
                   db: Session = Depends(get_db)):
    """Re-consent after the Terms/Privacy versions change."""
    s = get_settings()
    if not body.accepted:
        raise HTTPException(422, "Consent is required to use Clarity")
    if body.terms_version != s.terms_version or body.privacy_version != s.privacy_version:
        raise HTTPException(409, {"code": "consent_outdated", "terms_version": s.terms_version,
                                  "privacy_version": s.privacy_version})
    rec = ConsentRecord(user_id=user.id, terms_version=body.terms_version,
                        privacy_version=body.privacy_version, ip_hmac=hmac_hex(client_ip(request)))
    db.add(rec)
    audit(db, "reconsent", user.id, client_ip(request))
    db.commit()
    return rec


@router.delete("", status_code=204)
def delete_account(request: Request, user: AuthUser = Depends(current_user), db: Session = Depends(get_db)):
    """Right to erasure: removes the user and, via cascade, every scan, fingerprint, group and token."""
    u = db.get(User, user.id)
    if u:
        audit(db, "account_deleted", user.id, client_ip(request))
        db.delete(u)
        db.commit()
    return Response(status_code=204)


def _lifetime(db: Session, uid: str):
    return db.execute(
        select(func.count(CleanupEvent.id), func.coalesce(func.sum(CleanupEvent.deleted_count), 0),
               func.coalesce(func.sum(CleanupEvent.bytes_recovered), 0)).where(CleanupEvent.user_id == uid)).one()


@router.get("/stats", response_model=StatsOut)
def stats(user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    resolved, removed, recovered = _lifetime(db, user.id)
    total_scans = db.scalar(select(func.count(ScanSession.id)).where(
        ScanSession.user_id == user.id, ScanSession.status == "completed")) or 0
    latest = db.scalar(select(ScanSession).where(
        ScanSession.user_id == user.id, ScanSession.status == "completed")
        .order_by(ScanSession.created_at.desc()).limit(1))
    organized = False
    if latest is not None:
        open_groups = db.scalar(select(func.count(DuplicateGroup.id)).where(
            DuplicateGroup.scan_id == latest.id, DuplicateGroup.status == "open")) or 0
        organized = open_groups == 0
    achievements = [
        Achievement(key="first_100mb", title="First 100 MB recovered", unlocked=recovered >= MB100,
                    progress=min(1.0, recovered / MB100)),
        Achievement(key="hundred_duplicates", title="100 duplicate photos removed", unlocked=removed >= 100,
                    progress=min(1.0, removed / 100)),
        Achievement(key="gallery_organized", title="Gallery organized", unlocked=organized,
                    progress=1.0 if organized else 0.0),
    ]
    return StatsOut(total_scans=total_scans, groups_resolved=resolved, photos_removed=removed,
                    bytes_recovered=recovered, achievements=achievements)


@router.get("/report/weekly", response_model=WeeklyReportOut)
def weekly_report(user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    since = utcnow() - timedelta(days=7)
    sc = db.execute(
        select(func.count(ScanSession.id), func.coalesce(func.sum(ScanSession.groups_found), 0),
               func.coalesce(func.sum(ScanSession.duplicate_assets), 0),
               func.coalesce(func.sum(ScanSession.reclaimable_bytes), 0),
               func.coalesce(func.sum(ScanSession.blurry_assets), 0),
               func.coalesce(func.sum(ScanSession.screenshot_assets), 0),
               func.coalesce(func.sum(ScanSession.large_assets), 0))
        .where(ScanSession.user_id == user.id, ScanSession.status == "completed",
               ScanSession.created_at >= since)).one()
    ev = db.execute(
        select(func.coalesce(func.sum(CleanupEvent.deleted_count), 0),
               func.coalesce(func.sum(CleanupEvent.bytes_recovered), 0))
        .where(CleanupEvent.user_id == user.id, CleanupEvent.created_at >= since)).one()
    return WeeklyReportOut(period_days=7, scans=sc[0], duplicate_sets_found=sc[1], duplicate_photos_found=sc[2],
                           reclaimable_bytes=sc[3], blurry_photos=sc[4], screenshots=sc[5], large_files=sc[6],
                           photos_removed=ev[0], bytes_recovered=ev[1])
