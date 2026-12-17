from __future__ import annotations

import asyncio
import json
import time
from typing import Literal, Optional

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Path, Query, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..config import get_settings
from ..db import SessionLocal, get_db
from ..deps import AuthUser, consented_user
from ..models import CleanupEvent, DuplicateGroup, Fingerprint, ScanSession, utcnow
from ..schemas import (FingerprintBatchIn, GroupOut, GroupPage, InsightItem, ProgressIn, ResolveIn,
                       ResolveOut, ScanCreateIn, ScanOut)
from ..services import ACTIVE, STAGE_MESSAGES, TERMINAL, compute_progress, run_analysis, touch

router = APIRouter(prefix="/scans", tags=["scans"])
ScanId = Path(..., pattern=r"^[0-9a-f]{32}$")
GroupId = Path(..., pattern=r"^[0-9a-f]{32}$")


def _own_scan(db: Session, scan_id: str, user_id: str) -> ScanSession:
    scan = db.scalar(select(ScanSession).where(ScanSession.id == scan_id, ScanSession.user_id == user_id))
    if scan is None:  # same answer for "missing" and "someone else's" => no IDOR oracle
        raise HTTPException(404, "Scan not found")
    return scan


def _insert_ignore(db: Session, rows: list[dict]) -> None:
    dialect = db.get_bind().dialect.name
    if dialect == "postgresql":
        from sqlalchemy.dialects.postgresql import insert
    else:
        from sqlalchemy.dialects.sqlite import insert
    db.execute(insert(Fingerprint).values(rows).on_conflict_do_nothing(index_elements=["scan_id", "asset_id"]))


@router.post("", response_model=ScanOut, status_code=201)
def create_scan(body: ScanCreateIn, user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    for old in db.scalars(select(ScanSession).where(ScanSession.user_id == user.id, ScanSession.status.in_(ACTIVE))):
        old.status, old.stage, old.message = "cancelled", "cancelled", STAGE_MESSAGES["cancelled"]
        old.version += 1
        old.updated_at = utcnow()
    scan = ScanSession(user_id=user.id, folders=json.dumps(body.folders), include_videos=body.include_videos,
                       similarity_threshold=body.similarity_threshold, use_embeddings=body.use_embeddings,
                       message=STAGE_MESSAGES["created"])
    db.add(scan)
    db.commit()
    return scan


@router.get("", response_model=list[ScanOut])
def scan_history(limit: int = Query(30, ge=1, le=100), user: AuthUser = Depends(consented_user),
                 db: Session = Depends(get_db)):
    return db.scalars(select(ScanSession).where(ScanSession.user_id == user.id)
                      .order_by(ScanSession.created_at.desc()).limit(limit)).all()


@router.get("/{scan_id}", response_model=ScanOut)
def get_scan(scan_id: str = ScanId, user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    return _own_scan(db, scan_id, user.id)


@router.post("/{scan_id}/progress", response_model=ScanOut)
def report_progress(body: ProgressIn, scan_id: str = ScanId, user: AuthUser = Depends(consented_user),
                    db: Session = Depends(get_db)):
    scan = _own_scan(db, scan_id, user.id)
    if scan.status not in ("created", "scanning"):
        raise HTTPException(409, "Scan is not accepting progress")
    if body.total_assets > get_settings().max_assets_per_scan:
        raise HTTPException(413, "Gallery too large for a single scan")
    if scan.stage == "hashing" and body.stage == "indexing":
        raise HTTPException(409, "Stage cannot go backwards")
    return touch(db, scan, status="scanning", stage=body.stage, total_assets=body.total_assets,
                 current_folder=body.current_folder or scan.current_folder,
                 progress=compute_progress(body.stage, scan.processed_assets, body.total_assets),
                 message=STAGE_MESSAGES[body.stage])


@router.post("/{scan_id}/fingerprints", response_model=ScanOut)
def upload_fingerprints(body: FingerprintBatchIn, scan_id: str = ScanId,
                        user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    s = get_settings()
    scan = _own_scan(db, scan_id, user.id)
    if scan.status not in ("created", "scanning"):
        raise HTTPException(409, "Scan is not accepting fingerprints")
    existing = db.scalar(select(func.count(Fingerprint.id)).where(Fingerprint.scan_id == scan.id)) or 0
    if existing + len(body.items) > s.max_assets_per_scan:
        raise HTTPException(413, "Too many assets for one scan")

    rows = [dict(
        scan_id=scan.id, asset_id=i.asset_id, media_type=i.media_type, folder=i.folder, sha256=i.sha256,
        phash=i.phash, size_bytes=i.size_bytes, width=i.width, height=i.height, duration_ms=i.duration_ms,
        created_ts=i.created_ts, blur_score=i.blur_score, is_screenshot=i.is_screenshot,
        embedding=json.dumps([round(x, 5) for x in i.embedding]) if i.embedding else None,
    ) for i in body.items]
    _insert_ignore(db, rows)
    processed = db.scalar(select(func.count(Fingerprint.id)).where(Fingerprint.scan_id == scan.id)) or 0
    total = max(scan.total_assets, processed)
    return touch(db, scan, status="scanning", stage="hashing", processed_assets=processed, total_assets=total,
                 current_folder=body.items[-1].folder, message=STAGE_MESSAGES["hashing"],
                 progress=compute_progress("hashing", processed, total))


@router.post("/{scan_id}/complete", response_model=ScanOut)
def complete_scan(background: BackgroundTasks, scan_id: str = ScanId,
                  user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    scan = _own_scan(db, scan_id, user.id)
    if scan.status not in ("created", "scanning"):
        raise HTTPException(409, "Scan already finished or running")
    touch(db, scan, status="analyzing", stage="grouping", progress=compute_progress("grouping", 0, 0),
          message=STAGE_MESSAGES["grouping"])
    background.add_task(run_analysis, scan.id)
    return scan


@router.post("/{scan_id}/cancel", response_model=ScanOut)
def cancel_scan(scan_id: str = ScanId, user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    scan = _own_scan(db, scan_id, user.id)
    if scan.status in ACTIVE:
        touch(db, scan, status="cancelled", stage="cancelled", message=STAGE_MESSAGES["cancelled"])
    return scan


@router.delete("/{scan_id}", status_code=204)
def delete_scan(scan_id: str = ScanId, user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    scan = _own_scan(db, scan_id, user.id)
    db.delete(scan)
    db.commit()
    return Response(status_code=204)


# ---------- live progress (the animation is bound to this) ----------
def _snapshot(scan_id: str, user_id: str) -> Optional[dict]:
    with SessionLocal() as db:
        scan = db.scalar(select(ScanSession).where(ScanSession.id == scan_id, ScanSession.user_id == user_id))
        return ScanOut.model_validate(scan).model_dump(mode="json") if scan else None


@router.get("/{scan_id}/events")
async def scan_events(request: Request, scan_id: str = ScanId, user: AuthUser = Depends(consented_user)):
    """Server-Sent Events. Each event is the full ScanOut; `progress` (0..1) and `stage` drive the UI."""
    if await run_in_threadpool(_snapshot, scan_id, user.id) is None:
        raise HTTPException(404, "Scan not found")

    async def stream():
        last_version, last_sent, started = -1, time.monotonic(), time.monotonic()
        while time.monotonic() - started < 1800:
            if await request.is_disconnected():
                return
            snap = await run_in_threadpool(_snapshot, scan_id, user.id)
            if snap is None:
                yield "event: gone\ndata: {}\n\n"
                return
            if snap["version"] != last_version:
                last_version, last_sent = snap["version"], time.monotonic()
                yield f"event: progress\ndata: {json.dumps(snap)}\n\n"
                if snap["status"] in TERMINAL:
                    return
            elif time.monotonic() - last_sent > 15:
                last_sent = time.monotonic()
                yield ": keep-alive\n\n"
            await asyncio.sleep(0.4)

    return StreamingResponse(stream(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})


# ---------- results ----------
@router.get("/{scan_id}/groups", response_model=GroupPage)
def list_groups(scan_id: str = ScanId, kind: Optional[Literal["exact", "similar", "burst", "video"]] = None,
                status: Literal["open", "resolved", "all"] = "open", limit: int = Query(50, ge=1, le=200),
                offset: int = Query(0, ge=0), user: AuthUser = Depends(consented_user),
                db: Session = Depends(get_db)):
    scan = _own_scan(db, scan_id, user.id)
    if scan.status != "completed":
        raise HTTPException(409, "Scan is not complete")
    cond = [DuplicateGroup.scan_id == scan.id]
    if kind:
        cond.append(DuplicateGroup.kind == kind)
    if status != "all":
        cond.append(DuplicateGroup.status == status)
    total = db.scalar(select(func.count(DuplicateGroup.id)).where(*cond)) or 0
    items = db.scalars(select(DuplicateGroup).options(selectinload(DuplicateGroup.members)).where(*cond)
                       .order_by(DuplicateGroup.reclaimable_bytes.desc(), DuplicateGroup.id)
                       .limit(limit).offset(offset)).all()
    return GroupPage(total=total, items=[GroupOut.model_validate(g) for g in items])


@router.post("/{scan_id}/groups/{group_id}/resolve", response_model=ResolveOut)
def resolve_group(body: ResolveIn, scan_id: str = ScanId, group_id: str = GroupId,
                  user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    """Records what the user kept/deleted. Server enforces: at least one photo of every set is kept."""
    scan = _own_scan(db, scan_id, user.id)
    group = db.scalar(select(DuplicateGroup).options(selectinload(DuplicateGroup.members))
                      .where(DuplicateGroup.id == group_id, DuplicateGroup.scan_id == scan.id))
    if group is None:
        raise HTTPException(404, "Group not found")
    if group.status != "open":
        raise HTTPException(409, "Group already resolved")
    members = {m.asset_id: m for m in group.members}
    keep, deleted = set(body.keep_asset_ids), set(body.deleted_asset_ids)
    if not keep or keep & deleted:
        raise HTTPException(422, "At least one photo must be kept and keep/delete must not overlap")
    if not (keep | deleted) <= members.keys():
        raise HTTPException(422, "Unknown asset for this group")
    recovered = sum(members[a].size_bytes for a in deleted)
    group.status, group.resolved_at = "resolved", utcnow()
    scan.removed_assets += len(deleted)
    scan.recovered_bytes += recovered
    db.add(CleanupEvent(user_id=user.id, scan_id=scan.id, kept_count=len(keep), deleted_count=len(deleted),
                        bytes_recovered=recovered))
    db.commit()
    return ResolveOut(group_id=group.id, bytes_recovered=recovered, deleted_count=len(deleted), kept_count=len(keep))


@router.get("/{scan_id}/insights/{kind}", response_model=list[InsightItem])
def insights(kind: Literal["blurry", "screenshots", "large"], scan_id: str = ScanId,
             limit: int = Query(100, ge=1, le=500), offset: int = Query(0, ge=0),
             user: AuthUser = Depends(consented_user), db: Session = Depends(get_db)):
    s = get_settings()
    scan = _own_scan(db, scan_id, user.id)
    if scan.status != "completed":
        raise HTTPException(409, "Scan is not complete")
    q = select(Fingerprint).where(Fingerprint.scan_id == scan.id)
    if kind == "blurry":
        q = q.where(Fingerprint.media_type == "image", Fingerprint.blur_score.is_not(None),
                    Fingerprint.blur_score < s.blur_threshold).order_by(Fingerprint.blur_score)
    elif kind == "screenshots":
        q = q.where(Fingerprint.is_screenshot.is_(True)).order_by(Fingerprint.size_bytes.desc())
    else:
        q = q.where(Fingerprint.size_bytes >= s.large_file_bytes).order_by(Fingerprint.size_bytes.desc())
    rows = db.scalars(q.limit(limit).offset(offset)).all()
    return [InsightItem(asset_id=r.asset_id, folder=r.folder, media_type=r.media_type,
                        size_bytes=r.size_bytes, blur_score=r.blur_score) for r in rows]
