from datetime import timedelta

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import CleanupEvent, ScanSession, User, utcnow
from ..security import admin_key_ok

router = APIRouter(prefix="/admin", tags=["admin"])


def require_admin(x_admin_key: str | None = Header(default=None, max_length=256)):
    if not admin_key_ok(x_admin_key):
        raise HTTPException(404, "Not found")  # indistinguishable from a missing route


@router.get("/stats", dependencies=[Depends(require_admin)])
def admin_stats(db: Session = Depends(get_db)):
    now = utcnow()

    def count_users(**cond):
        q = select(func.count(User.id))
        if "created_since" in cond:
            q = q.where(User.created_at >= cond["created_since"])
        if "seen_since" in cond:
            q = q.where(User.last_seen_at >= cond["seen_since"])
        return db.scalar(q) or 0

    platforms = dict(db.execute(select(User.platform, func.count(User.id)).group_by(User.platform)).all())
    return {
        "total_users": count_users(),
        "new_users_7d": count_users(created_since=now - timedelta(days=7)),
        "active_users_24h": count_users(seen_since=now - timedelta(hours=24)),
        "active_users_7d": count_users(seen_since=now - timedelta(days=7)),
        "active_users_30d": count_users(seen_since=now - timedelta(days=30)),
        "platforms": platforms,
        "completed_scans": db.scalar(select(func.count(ScanSession.id)).where(ScanSession.status == "completed")) or 0,
        "photos_removed": db.scalar(select(func.coalesce(func.sum(CleanupEvent.deleted_count), 0))) or 0,
        "bytes_recovered": db.scalar(select(func.coalesce(func.sum(CleanupEvent.bytes_recovered), 0))) or 0,
    }


@router.get("/users", dependencies=[Depends(require_admin)])
def admin_users(limit: int = Query(50, ge=1, le=100), offset: int = Query(0, ge=0), db: Session = Depends(get_db)):
    """Anonymous IDs only: lets you trace usage per user without knowing who anyone is."""
    scans = (select(ScanSession.user_id, func.count(ScanSession.id).label("n"))
             .where(ScanSession.status == "completed").group_by(ScanSession.user_id).subquery())
    rows = db.execute(
        select(User.id, User.created_at, User.last_seen_at, User.platform, User.app_version,
               func.coalesce(scans.c.n, 0))
        .outerjoin(scans, scans.c.user_id == User.id).order_by(User.created_at.desc())
        .limit(limit).offset(offset)).all()
    return {"total": db.scalar(select(func.count(User.id))) or 0, "items": [
        {"user_id": r[0], "created_at": r[1].isoformat() + "Z", "last_seen_at": r[2].isoformat() + "Z",
         "platform": r[3], "app_version": r[4], "completed_scans": r[5]} for r in rows]}
