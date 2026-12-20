from __future__ import annotations

from sqlalchemy.orm import Session

from .models import AuditLog
from .security import hmac_hex


def audit(db: Session, event: str, user_id: str | None = None, ip: str | None = None, detail: str = "") -> None:
    """Adds an audit row to the session (caller commits). Raw IPs are never stored."""
    db.add(AuditLog(user_id=user_id, event=event, ip_hmac=hmac_hex(ip) if ip else "", detail=detail[:200]))
