from __future__ import annotations

import math
from datetime import datetime, timezone
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, PlainSerializer, StringConstraints, field_validator


def _fmt(d: datetime) -> str:
    return d.replace(tzinfo=timezone.utc).isoformat().replace("+00:00", "Z")


UTCDateTime = Annotated[datetime, PlainSerializer(_fmt, return_type=str, when_used="json")]
AssetId = Annotated[str, StringConstraints(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_\-:./]+$")]
FolderLabel = Annotated[str, StringConstraints(min_length=1, max_length=64, pattern=r"^[\w \-.()]+$")]


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


# ---------- legal / auth ----------
class LegalOut(BaseModel):
    terms_version: str
    privacy_version: str
    terms_url: str
    privacy_url: str
    data_we_collect: list[str]
    data_we_never_collect: list[str]


class ConsentIn(Strict):
    accepted: bool
    terms_version: str = Field(max_length=32)
    privacy_version: str = Field(max_length=32)


class RegisterIn(Strict):
    install_id: str = Field(min_length=32, max_length=128, pattern=r"^[A-Za-z0-9_\-]+$")
    platform: Literal["android", "ios", "other"] = "android"
    app_version: str = Field(default="", max_length=32, pattern=r"^[0-9A-Za-z.+\-]*$")
    consent: ConsentIn


class RefreshIn(Strict):
    refresh_token: str = Field(min_length=40, max_length=128)


class TokenPair(BaseModel):
    user_id: str
    access_token: str
    refresh_token: str
    token_type: str = "Bearer"
    expires_in: int


# ---------- scans ----------
class ScanCreateIn(Strict):
    folders: list[FolderLabel] = Field(default_factory=list, max_length=60)
    include_videos: bool = True
    similarity_threshold: int = Field(default=8, ge=0, le=16)
    use_embeddings: bool = False


class ProgressIn(Strict):
    stage: Literal["indexing", "hashing"]
    total_assets: int = Field(ge=0, le=500_000)
    current_folder: Optional[FolderLabel] = None


class FingerprintIn(Strict):
    asset_id: AssetId
    media_type: Literal["image", "video"]
    folder: FolderLabel
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    phash: Optional[str] = Field(default=None, pattern=r"^[0-9a-f]{16}$")
    size_bytes: int = Field(ge=0, le=64 * 1024**3)
    width: int = Field(default=0, ge=0, le=100_000)
    height: int = Field(default=0, ge=0, le=100_000)
    duration_ms: int = Field(default=0, ge=0, le=86_400_000)
    created_ts: int = Field(default=0, ge=0, le=4_102_444_800_000)
    blur_score: Optional[float] = Field(default=None, ge=0, le=1e7)
    is_screenshot: bool = False
    embedding: Optional[list[float]] = Field(default=None, min_length=8, max_length=512)

    @field_validator("embedding")
    @classmethod
    def _finite(cls, v):
        if v is not None and not all(math.isfinite(x) for x in v):
            raise ValueError("embedding must be finite")
        return v


class FingerprintBatchIn(Strict):
    items: list[FingerprintIn] = Field(min_length=1, max_length=200)


class ResolveIn(Strict):
    keep_asset_ids: list[AssetId] = Field(min_length=1, max_length=500)
    deleted_asset_ids: list[AssetId] = Field(default_factory=list, max_length=500)


class ScanOut(Out):
    id: str
    status: str
    stage: str
    progress: float
    message: str
    version: int
    total_assets: int
    processed_assets: int
    current_folder: str
    include_videos: bool
    similarity_threshold: int
    use_embeddings: bool
    groups_found: int
    duplicate_assets: int
    reclaimable_bytes: int
    blurry_assets: int
    screenshot_assets: int
    large_assets: int
    removed_assets: int
    recovered_bytes: int
    created_at: UTCDateTime
    updated_at: UTCDateTime
    completed_at: Optional[UTCDateTime] = None


class MemberOut(Out):
    asset_id: str
    folder: str
    media_type: str
    size_bytes: int
    width: int
    height: int
    created_ts: int
    blur_score: Optional[float]
    similarity: float
    score: float
    rank: int
    is_recommended: bool


class GroupOut(Out):
    id: str
    kind: str
    status: str
    recommended_asset_id: str
    reclaimable_bytes: int
    members: list[MemberOut]


class GroupPage(BaseModel):
    total: int
    items: list[GroupOut]


class InsightItem(BaseModel):
    asset_id: str
    folder: str
    media_type: str
    size_bytes: int
    blur_score: Optional[float] = None


class ResolveOut(BaseModel):
    group_id: str
    bytes_recovered: int
    deleted_count: int
    kept_count: int


# ---------- me ----------
class ConsentOut(Out):
    terms_version: str
    privacy_version: str
    accepted_at: UTCDateTime


class MeOut(BaseModel):
    user_id: str
    created_at: UTCDateTime
    last_seen_at: UTCDateTime
    consent: Optional[ConsentOut]
    consent_current: bool


class Achievement(BaseModel):
    key: str
    title: str
    unlocked: bool
    progress: float


class StatsOut(BaseModel):
    total_scans: int
    groups_resolved: int
    photos_removed: int
    bytes_recovered: int
    achievements: list[Achievement]


class WeeklyReportOut(BaseModel):
    period_days: int
    scans: int
    duplicate_sets_found: int
    duplicate_photos_found: int
    reclaimable_bytes: int
    blurry_photos: int
    screenshots: int
    large_files: int
    photos_removed: int
    bytes_recovered: int
