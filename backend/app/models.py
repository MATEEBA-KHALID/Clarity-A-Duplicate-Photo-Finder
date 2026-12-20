from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (BigInteger, Boolean, DateTime, Float, ForeignKey, Index, Integer,
                        String, Text, UniqueConstraint)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    """Naive UTC (SQLite has no tz support); every timestamp in the DB is UTC."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def new_id() -> str:
    return uuid.uuid4().hex


class User(Base):
    """Anonymous user. No name, email, phone or device identifiers are stored."""

    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid.uuid4()))
    install_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # HMAC(pepper, install_id)
    platform: Mapped[str] = mapped_column(String(16), default="android")
    app_version: Mapped[str] = mapped_column(String(32), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class ConsentRecord(Base):
    __tablename__ = "consent_records"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    terms_version: Mapped[str] = mapped_column(String(32))
    privacy_version: Mapped[str] = mapped_column(String(32))
    accepted_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    ip_hmac: Mapped[str] = mapped_column(String(64), default="")  # keyed hash, not the raw IP


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    family_id: Mapped[str] = mapped_column(String(32), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, index=True)  # sha256 of the opaque token
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    used_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    revoked_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)


class ScanSession(Base):
    __tablename__ = "scan_sessions"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    status: Mapped[str] = mapped_column(String(16), default="created", index=True)
    stage: Mapped[str] = mapped_column(String(16), default="created")
    progress: Mapped[float] = mapped_column(Float, default=0.0)
    message: Mapped[str] = mapped_column(String(120), default="")
    version: Mapped[int] = mapped_column(Integer, default=0)  # bumps on every change; drives SSE
    total_assets: Mapped[int] = mapped_column(Integer, default=0)
    processed_assets: Mapped[int] = mapped_column(Integer, default=0)
    current_folder: Mapped[str] = mapped_column(String(64), default="")
    folders: Mapped[str] = mapped_column(Text, default="[]")  # JSON list of folder labels
    include_videos: Mapped[bool] = mapped_column(Boolean, default=True)
    similarity_threshold: Mapped[int] = mapped_column(Integer, default=8)  # max Hamming distance (of 64)
    use_embeddings: Mapped[bool] = mapped_column(Boolean, default=False)
    groups_found: Mapped[int] = mapped_column(Integer, default=0)
    duplicate_assets: Mapped[int] = mapped_column(Integer, default=0)
    reclaimable_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    blurry_assets: Mapped[int] = mapped_column(Integer, default=0)
    screenshot_assets: Mapped[int] = mapped_column(Integer, default=0)
    large_assets: Mapped[int] = mapped_column(Integer, default=0)
    removed_assets: Mapped[int] = mapped_column(Integer, default=0)  # photos the user actually removed
    recovered_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    groups: Mapped[list["DuplicateGroup"]] = relationship(
        back_populates="scan", cascade="all, delete-orphan", passive_deletes=True)


class Fingerprint(Base):
    """What the device uploads per asset: hashes + metadata. Never pixels, never file paths."""

    __tablename__ = "fingerprints"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    scan_id: Mapped[str] = mapped_column(ForeignKey("scan_sessions.id", ondelete="CASCADE"))
    asset_id: Mapped[str] = mapped_column(String(128))  # opaque gallery id
    media_type: Mapped[str] = mapped_column(String(8))
    folder: Mapped[str] = mapped_column(String(64))
    sha256: Mapped[str] = mapped_column(String(64))
    phash: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    duration_ms: Mapped[int] = mapped_column(Integer, default=0)
    created_ts: Mapped[int] = mapped_column(BigInteger, default=0)
    blur_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    is_screenshot: Mapped[bool] = mapped_column(Boolean, default=False)
    embedding: Mapped[Optional[str]] = mapped_column(Text, nullable=True)  # JSON float list

    __table_args__ = (
        UniqueConstraint("scan_id", "asset_id", name="uq_fp_scan_asset"),
        Index("ix_fp_scan_sha", "scan_id", "sha256"),
    )


class DuplicateGroup(Base):
    __tablename__ = "duplicate_groups"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    scan_id: Mapped[str] = mapped_column(ForeignKey("scan_sessions.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(8))  # exact | similar | burst | video
    status: Mapped[str] = mapped_column(String(8), default="open")  # open | resolved
    recommended_asset_id: Mapped[str] = mapped_column(String(128))
    reclaimable_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    resolved_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)

    scan: Mapped[ScanSession] = relationship(back_populates="groups")
    members: Mapped[list["GroupMember"]] = relationship(
        back_populates="group", cascade="all, delete-orphan", passive_deletes=True,
        order_by="GroupMember.rank")


class GroupMember(Base):
    __tablename__ = "group_members"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    group_id: Mapped[str] = mapped_column(ForeignKey("duplicate_groups.id", ondelete="CASCADE"), index=True)
    asset_id: Mapped[str] = mapped_column(String(128))
    folder: Mapped[str] = mapped_column(String(64))
    media_type: Mapped[str] = mapped_column(String(8))
    size_bytes: Mapped[int] = mapped_column(BigInteger, default=0)
    width: Mapped[int] = mapped_column(Integer, default=0)
    height: Mapped[int] = mapped_column(Integer, default=0)
    created_ts: Mapped[int] = mapped_column(BigInteger, default=0)
    blur_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    similarity: Mapped[float] = mapped_column(Float, default=1.0)  # to the recommended keeper
    score: Mapped[float] = mapped_column(Float, default=0.0)
    rank: Mapped[int] = mapped_column(Integer, default=0)  # 0 = best
    is_recommended: Mapped[bool] = mapped_column(Boolean, default=False)

    group: Mapped[DuplicateGroup] = relationship(back_populates="members")


class CleanupEvent(Base):
    __tablename__ = "cleanup_events"
    id: Mapped[str] = mapped_column(String(32), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    scan_id: Mapped[Optional[str]] = mapped_column(
        ForeignKey("scan_sessions.id", ondelete="SET NULL"), nullable=True)
    kept_count: Mapped[int] = mapped_column(Integer, default=0)
    deleted_count: Mapped[int] = mapped_column(Integer, default=0)
    bytes_recovered: Mapped[int] = mapped_column(BigInteger, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AuditLog(Base):
    """Security events. No FK on purpose: survives account erasure for abuse investigation (purged after 90d)."""

    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[Optional[str]] = mapped_column(String(36), nullable=True, index=True)
    event: Mapped[str] = mapped_column(String(48), index=True)
    ip_hmac: Mapped[str] = mapped_column(String(64), default="")
    detail: Mapped[str] = mapped_column(String(200), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
