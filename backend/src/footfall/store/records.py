"""Row types returned by the repository. Persistence entities never leave the service layer as API payloads."""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourceRow:
    source_id: str
    name: str
    kind: str
    sample_id: str
    config_version: int
    config_json: str
    timezone: str
    retention_days: int
    created_at_utc: str


@dataclass(frozen=True, slots=True)
class SessionRow:
    session_id: str
    source_id: str
    started_at_utc: str
    ended_at_utc: str | None
    model_version: str
    line_config_json: str
    config_version: int
    initial_occupancy: int
    status: str
    last_frame: int
    frames_total: int | None
    fps: float | None
    speed: float
    error_code: str | None
    stats_json: str | None


@dataclass(frozen=True, slots=True)
class EventRow:
    event_id: str
    session_id: str
    track_id: int | None
    direction: str
    occurred_at_utc: str
    frame_index: int
    confidence: float
    algorithm_version: str
    track_hits: int | None = None


@dataclass(frozen=True, slots=True)
class AdjustmentRow:
    adjustment_id: str
    session_id: str
    amount: int
    reason: str
    actor: str
    at_utc: str


@dataclass(frozen=True, slots=True)
class HealthRow:
    source_id: str
    status: str
    last_frame_at_utc: str | None
    last_error_code: str | None
    updated_at_utc: str | None


@dataclass(frozen=True, slots=True)
class UploadRow:
    upload_id: str
    name: str
    extension: str
    bytes: int
    sha256: str
    width: int
    height: int
    fps: float
    frames: int
    created_at_utc: str
    expires_at_utc: str | None
    owner_id: str
