"""Startup configuration read from real environment variables (no .env file is read) and validated up front."""

import datetime
import ipaddress
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from footfall.service.detectors import DetectorSettings
from footfall.vision.decode import VideoLimits

REAL_RESULTS = Path("evaluation") / "real" / "results" / "test-stride1.json"
_DEV_ORIGINS = ("http://127.0.0.1:5175", "http://localhost:5175")


class SettingsError(ValueError):
    """A configuration value is missing, malformed or unsafe."""


class _Reader:
    """Typed, range-checked access to environment values; any bad value stops startup with its name."""

    def __init__(self, env: Mapping[str, str]) -> None:
        self._env = env

    def text(self, name: str, default: str) -> str:
        return self._env.get(name, default)

    def integer(self, name: str, default: int, low: int, high: int) -> int:
        raw = self._env.get(name)
        try:
            value = default if raw is None else int(raw)
        except ValueError as error:
            raise SettingsError(f"{name} must be an integer") from error
        if not low <= value <= high:
            raise SettingsError(f"{name} must be between {low} and {high}")
        return value

    def number(self, name: str, default: float, low: float, high: float) -> float:
        raw = self._env.get(name)
        try:
            value = default if raw is None else float(raw)
        except ValueError as error:
            raise SettingsError(f"{name} must be a number") from error
        if not low <= value <= high:
            raise SettingsError(f"{name} must be between {low} and {high}")
        return value


def _loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


@dataclass(frozen=True, slots=True)
class Settings:
    host: str
    port: int
    data_dir: Path
    samples_dir: Path
    static_dir: Path | None
    results_path: Path
    real_results_path: Path
    model_path: Path
    detector: DetectorSettings
    max_concurrent_sessions: int
    max_sessions: int
    max_events_per_session: int
    max_sources: int
    max_uploads: int
    uploads_enabled: bool
    upload_ttl: datetime.timedelta | None  # None keeps uploads until deleted
    cameras_enabled: bool
    camera_max_seconds: float
    timeline_ttl_seconds: float  # how long a finished run's track boxes stay in memory for overlay playback
    stale_after_seconds: float
    track_id_ttl_hours: float
    retention_days: int
    allowed_origins: tuple[str, ...]
    video_limits: VideoLimits

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, *, root: Path | None = None) -> "Settings":
        read = _Reader(os.environ if env is None else env)
        base = root or Path.cwd()
        host = read.text("FOOTFALL_HOST", "127.0.0.1")
        if not _loopback(host):
            raise SettingsError("FOOTFALL_HOST must be a loopback address: this app has no login")
        port = read.integer("FOOTFALL_PORT", 8010, 1024, 65535)
        static = read.text("FOOTFALL_STATIC_DIR", "")
        extra = tuple(o for o in read.text("FOOTFALL_ALLOWED_ORIGINS", "").split(",") if o)
        model = base / "models" / "object_detection_yolox_2022nov.onnx"
        return cls(
            host=host,
            port=port,
            data_dir=Path(read.text("FOOTFALL_DATA_DIR", str(base / "data"))),
            samples_dir=Path(read.text("FOOTFALL_SAMPLES_DIR", str(base / "samples"))),
            static_dir=Path(static) if static and Path(static).is_absolute() else (base / static if static else None),
            results_path=Path(
                read.text("FOOTFALL_RESULTS_PATH", str(base / "evaluation" / "results" / "results.json"))
            ),
            real_results_path=Path(read.text("FOOTFALL_REAL_RESULTS_PATH", str(base / REAL_RESULTS))),
            model_path=Path(read.text("FOOTFALL_MODEL_PATH", str(model))),
            detector=DetectorSettings(
                model_path=Path(read.text("FOOTFALL_MODEL_PATH", str(model))),
                score_threshold=read.number("FOOTFALL_DETECTOR_SCORE", 0.3, 0.05, 0.95),
                nms_threshold=read.number("FOOTFALL_DETECTOR_NMS", 0.45, 0.1, 0.95),
                threads=read.integer("FOOTFALL_DETECTOR_THREADS", 4, 1, 32),
            ),
            max_concurrent_sessions=read.integer("FOOTFALL_MAX_CONCURRENT_SESSIONS", 2, 1, 8),
            max_sessions=read.integer("FOOTFALL_MAX_SESSIONS", 1000, 1, 100_000),
            max_events_per_session=read.integer("FOOTFALL_MAX_EVENTS_PER_SESSION", 100_000, 1, 1_000_000),
            max_sources=read.integer("FOOTFALL_MAX_SOURCES", 100, 1, 10_000),
            max_uploads=read.integer("FOOTFALL_MAX_UPLOADS", 50, 0, 10_000),
            uploads_enabled=True,
            upload_ttl=None,
            cameras_enabled=True,
            camera_max_seconds=read.number("FOOTFALL_CAMERA_MAX_SECONDS", 600.0, 10.0, 7200.0),
            timeline_ttl_seconds=60 * read.number("FOOTFALL_TIMELINE_TTL_MINUTES", 120.0, 1.0, 24 * 60.0),
            stale_after_seconds=read.number("FOOTFALL_STALE_AFTER_SECONDS", 5.0, 0.5, 3600.0),
            track_id_ttl_hours=read.number("FOOTFALL_TRACK_ID_TTL_HOURS", 24.0, 0.1, 24 * 365.0),
            retention_days=read.integer("FOOTFALL_RETENTION_DAYS", 30, 1, 3650),
            allowed_origins=(f"http://127.0.0.1:{port}", f"http://localhost:{port}", *_DEV_ORIGINS, *extra),
            video_limits=VideoLimits(
                max_bytes=read.integer("FOOTFALL_MAX_VIDEO_BYTES", 200_000_000, 1, 2_000_000_000),
                max_width=1920,
                max_height=1080,
                max_frames=read.integer("FOOTFALL_MAX_VIDEO_FRAMES", 20_000, 1, 200_000),
                max_duration_s=1800,
            ),
        )
