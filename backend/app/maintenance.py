from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import delete, select, update

from .config import get_settings
from .db import SessionLocal
from .models import AuditLog, DuplicateGroup, Fingerprint, RefreshToken, ScanSession, utcnow
from .services import ACTIVE

log = logging.getLogger("clarity.maintenance")


def purge_once() -> None:
    """Data minimisation: raw fingerprints/groups expire; stuck scans fail; old tokens/audit rows go."""
    s = get_settings()
    now = utcnow()
    with SessionLocal() as db:
        old_ids = select(ScanSession.id).where(ScanSession.created_at < now - timedelta(days=s.retention_days))
        db.execute(delete(DuplicateGroup).where(DuplicateGroup.scan_id.in_(old_ids)))
        db.execute(delete(Fingerprint).where(Fingerprint.scan_id.in_(old_ids)))
        db.execute(update(ScanSession)
                   .where(ScanSession.status.in_(ACTIVE), ScanSession.updated_at < now - timedelta(hours=2))
                   .values(status="failed", stage="failed", message="Scan timed out"))
        db.execute(delete(RefreshToken).where(RefreshToken.expires_at < now - timedelta(days=7)))
        db.execute(delete(AuditLog).where(AuditLog.created_at < now - timedelta(days=90)))
        db.commit()


async def maintenance_loop() -> None:
    while True:
        try:
            await run_in_threadpool(purge_once)
        except Exception:
            log.exception("maintenance failed")
        await asyncio.sleep(3600)
