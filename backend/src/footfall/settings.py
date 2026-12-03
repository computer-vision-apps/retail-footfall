"""Startup configuration read from real environment variables (no .env file is read) and validated up front.

Two modes. ``local`` (the default) only listens on this computer, because the app has no login. ``demo`` is the
only mode that may listen on a public address: it turns cameras off, deletes uploads and runs after a short time,
limits how much each visitor can ask for, and caps every run.
"""

import datetime
import ipaddress
import os
import urllib.parse
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from footfall.service.detectors import DetectorSettings
from footfall.vision.decode import VideoLimits

REAL_RESULTS = Path("evaluation") / "real" / "results" / "v3-test-threshold.json"
_DEV_ORIGINS = ("http://127.0.0.1:5175", "http://localhost:5175")
DEMO_MAX_TTL_MINUTES = 30.0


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

    def flag(self, name: str) -> bool:
        """Off unless set to exactly ``1``; ``0`` or unset is off, anything else stops startup."""
        raw = self._env.get(name, "0")
        if raw not in {"0", "1"}:
            raise SettingsError(f"{name} must be 0 or 1")
        return raw == "1"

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
class DemoLimits:
    """What a public demo allows each visitor, and how long anything they create is kept."""

    ttl: datetime.timedelta  # uploads, runs and sources are deleted after this
    requests_per_window: int  # uploads and run starts per client
    window_seconds: float
    run_max_seconds: float  # wall-clock time per run
    run_max_cpu_seconds: float  # CPU time of the run's own thread (decode, tracking); detector threads are capped
    # by FOOTFALL_DETECTOR_THREADS and the wall-clock limit
    trusted_proxies: frozenset[str]  # only these may say who the client is (X-Forwarded-For)


def _demo(read: _Reader) -> DemoLimits:
    proxies = frozenset(p.strip() for p in read.text("FOOTFALL_TRUSTED_PROXIES", "").split(",") if p.strip())
    for proxy in proxies:
        try:
            ipaddress.ip_address(proxy)
        except ValueError as error:
            raise SettingsError("FOOTFALL_TRUSTED_PROXIES must be IP addresses") from error
    return DemoLimits(
        ttl=datetime.timedelta(minutes=read.number("FOOTFALL_DEMO_TTL_MINUTES", 30.0, 1.0, DEMO_MAX_TTL_MINUTES)),
        requests_per_window=read.integer("FOOTFALL_RATE_LIMIT", 6, 1, 1000),
        window_seconds=read.number("FOOTFALL_RATE_WINDOW_SECONDS", 600.0, 10.0, 86_400.0),
        run_max_seconds=read.number("FOOTFALL_RUN_MAX_SECONDS", 600.0, 10.0, 3600.0),
        run_max_cpu_seconds=read.number("FOOTFALL_RUN_MAX_CPU_SECONDS", 600.0, 10.0, 7200.0),
        trusted_proxies=proxies,
    )


def _public_origin(read: _Reader) -> str:
    origin = read.text("FOOTFALL_PUBLIC_ORIGIN", "")
    parts = urllib.parse.urlsplit(origin)
    secure = parts.scheme == "https" or (parts.scheme == "http" and _loopback(parts.hostname or ""))
    if not secure or not parts.netloc or parts.path not in {"", "/"} or parts.query or parts.fragment:
        raise SettingsError("FOOTFALL_PUBLIC_ORIGIN must be https://<host> (http only for localhost) in demo mode")
    return f"{parts.scheme}://{parts.netloc}"


@dataclass(frozen=True, slots=True)
class Settings:
    mode: str  # "local" or "demo"
    host: str
    port: int
    public_hosts: frozenset[str]  # Host header values accepted besides loopback (demo mode only)
    demo: DemoLimits | None
    data_dir: Path
    samples_dir: Path
    stock_dir: Path  # licensed real clips listed with the samples when they have been fetched
    stock_manifest: Path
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
        mode = read.text("FOOTFALL_MODE", "local")
        if mode not in {"local", "demo"}:
            raise SettingsError("FOOTFALL_MODE must be local or demo")
        demo = _demo(read) if mode == "demo" else None
        host = read.text("FOOTFALL_HOST", "127.0.0.1")
        if demo is None and not _loopback(host):
            raise SettingsError("FOOTFALL_HOST must be a loopback address: this app has no login (use demo mode)")
        port = read.integer("FOOTFALL_PORT", 8010, 1024, 65535)
        origin = _public_origin(read) if demo else None
        static = read.text("FOOTFALL_STATIC_DIR", "")
        extra = tuple(o for o in read.text("FOOTFALL_ALLOWED_ORIGINS", "").split(",") if o)
        model = Path(read.text("FOOTFALL_MODEL_PATH", str(base / "models" / "object_detection_yolox_2022nov.onnx")))
        timeline_minutes = read.number("FOOTFALL_TIMELINE_TTL_MINUTES", 120.0, 1.0, 24 * 60.0)
        local_origins = (f"http://127.0.0.1:{port}", f"http://localhost:{port}", *_DEV_ORIGINS)
        origins = (*local_origins, *extra, *([origin] if origin else []))
        max_bytes = 50_000_000 if demo else 200_000_000
        return cls(
            mode=mode,
            host=host,
            port=port,
            public_hosts=frozenset({urllib.parse.urlsplit(origin).netloc}) if origin else frozenset(),
            demo=demo,
            data_dir=Path(read.text("FOOTFALL_DATA_DIR", str(base / "data"))),
            samples_dir=Path(read.text("FOOTFALL_SAMPLES_DIR", str(base / "samples"))),
            stock_dir=Path(read.text("FOOTFALL_STOCK_DIR", str(base / ".cache" / "eval"))),
            stock_manifest=base / "evaluation" / "real" / "manifest.json",
            static_dir=Path(static) if static and Path(static).is_absolute() else (base / static if static else None),
            results_path=Path(
                read.text("FOOTFALL_RESULTS_PATH", str(base / "evaluation" / "results" / "results.json"))
            ),
            real_results_path=Path(read.text("FOOTFALL_REAL_RESULTS_PATH", str(base / REAL_RESULTS))),
            model_path=model,
            detector=DetectorSettings(
                model_path=model,
                # The lowest score the detector reports. Trackers decide which boxes to use: ByteTrack needs the
                # unsure ones for its second pass, which is how it was evaluated.
                score_threshold=read.number("FOOTFALL_DETECTOR_SCORE", 0.1, 0.05, 0.95),
                nms_threshold=read.number("FOOTFALL_DETECTOR_NMS", 0.45, 0.1, 0.95),
                threads=read.integer("FOOTFALL_DETECTOR_THREADS", 4, 1, 32),
            ),
            max_concurrent_sessions=read.integer("FOOTFALL_MAX_CONCURRENT_SESSIONS", 2, 1, 8),
            max_sessions=read.integer("FOOTFALL_MAX_SESSIONS", 1000, 1, 100_000),
            max_events_per_session=read.integer("FOOTFALL_MAX_EVENTS_PER_SESSION", 100_000, 1, 1_000_000),
            max_sources=read.integer("FOOTFALL_MAX_SOURCES", 100, 1, 10_000),
            max_uploads=read.integer("FOOTFALL_MAX_UPLOADS", 50, 0, 10_000),
            # A public demo takes no uploads unless the operator opts in: every visitor's uploads, runs and files
            # are then kept apart by the visitor cookie (see footfall.api.visitor).
            uploads_enabled=demo is None or read.flag("FOOTFALL_DEMO_UPLOADS"),
            upload_ttl=demo.ttl if demo else None,
            cameras_enabled=demo is None,  # never in a public demo
            camera_max_seconds=read.number("FOOTFALL_CAMERA_MAX_SECONDS", 600.0, 10.0, 7200.0),
            timeline_ttl_seconds=demo.ttl.total_seconds() if demo else 60 * timeline_minutes,
            stale_after_seconds=read.number("FOOTFALL_STALE_AFTER_SECONDS", 5.0, 0.5, 3600.0),
            track_id_ttl_hours=read.number("FOOTFALL_TRACK_ID_TTL_HOURS", 24.0, 0.1, 24 * 365.0),
            retention_days=read.integer("FOOTFALL_RETENTION_DAYS", 30, 1, 3650),
            allowed_origins=origins,
            video_limits=VideoLimits(
                max_bytes=read.integer("FOOTFALL_MAX_VIDEO_BYTES", max_bytes, 1, 2_000_000_000),
                max_width=1920,
                max_height=1080,
                max_frames=read.integer("FOOTFALL_MAX_VIDEO_FRAMES", 20_000, 1, 200_000),
                max_duration_s=60 if demo else 1800,
            ),
        )
