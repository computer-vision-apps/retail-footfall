"""One counting run for one session, on its own thread.

A recorded file is replayed *from its first frame* every time, even when resuming. The pipeline is deterministic
and every event has a stable ID, so replayed events are ignored by the database. That makes resume exactly-once
for recorded files, which a rewind-window protocol was measured NOT to be (docs/architecture.md, section 12).
"""

import datetime
import json
import logging
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

from footfall.catalog import CatalogError, ClipEntry, ClipLibrary
from footfall.service.cameras import camera_index
from footfall.service.config import CountingConfig
from footfall.service.detectors import build_detector
from footfall.service.pipeline import CountingPipeline, FrameResult, PipelineEvent
from footfall.service.source_config import SourceConfig
from footfall.service.timelines import TimelineStore
from footfall.settings import Settings
from footfall.store.db import StoreError
from footfall.store.repo import LimitError, Repository
from footfall.vision.camera import iter_camera
from footfall.vision.decode import DecodeError, iter_frames, probe_video
from footfall.vision.types import VideoFrame
from footfall.vision.yolox import ModelError

log = logging.getLogger("footfall.runner")
_PROGRESS_FRAMES = 10
_PROGRESS_SECONDS = 0.5
_PREVIEW_FRAMES = 3


class RunnerFailure(Exception):
    """A run cannot continue; ``code`` is the stable, sanitized reason shown to clients."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


_FAILURE_CODES: tuple[tuple[type[Exception], str], ...] = (
    (ModelError, "model_unavailable"),
    (DecodeError, "invalid_media"),
    (LimitError, "event_limit"),
    (StoreError, "storage_error"),
    (sqlite3.Error, "storage_error"),
)


def failure_code(error: Exception) -> str:
    """A stable, sanitized code for a failure. Raw exception text is never shown to clients."""
    if isinstance(error, RunnerFailure):
        return error.code
    if isinstance(error, CatalogError):
        return "sample_modified" if "hash" in str(error) else "unknown_sample"
    return next((code for kind, code in _FAILURE_CODES if isinstance(error, kind)), "internal_error")


@dataclass(frozen=True, slots=True)
class RunObservers:
    """Who else sees a run as it happens: the live preview picture and the in-memory track timeline."""

    preview: Callable[[str, bytes], None]
    timelines: TimelineStore | None = None


class SessionRunner:
    def __init__(
        self,
        repo: Repository,
        settings: Settings,
        catalog: ClipLibrary,
        *,
        session_id: str,
        cancel: threading.Event,
        observers: "RunObservers",
    ) -> None:
        self._repo = repo
        self._settings = settings
        self._catalog = catalog
        self._session_id = session_id
        self._cancel = cancel
        self._on_preview = observers.preview
        self._timelines = observers.timelines
        self.cancel_reason = "stop"
        self._origin: float | None = None
        self._resume_from = 0
        self._speed = 0.0
        self._source_id = ""
        self._live = False  # a camera: frames arrive in real time and are never paced

    def run(self) -> None:
        try:
            self._execute()
        except Exception as error:
            code = failure_code(error)
            if code == "internal_error":
                log.exception("session %s failed unexpectedly", self._session_id)
            else:
                log.warning("session %s failed: %s", self._session_id, code)
            self._end("FAILED", code)

    def _end(self, status: str, code: str | None) -> None:
        if self._timelines is not None:
            self._timelines.finish(self._session_id)
        self._repo.finish_session(self._session_id, status, error_code=code)
        health = "FAILED" if status == "FAILED" else status
        self._repo.set_health(self._source_id, status=health, last_frame_at=None, error_code=code)

    def _execute(self) -> None:
        session = self._repo.get_session(self._session_id)
        self._source_id = session.source_id
        self._resume_from, self._speed = session.last_frame, session.speed
        clip = self._catalog.get(self._repo.get_source(session.source_id).sample_id)
        if not clip.available:
            raise RunnerFailure("source_unavailable")
        self._catalog.verify(clip)
        config = SourceConfig.from_json(session.line_config_json).to_counting()
        self._live = clip.kind == "camera"
        if self._live:
            size, fps = (clip.width, clip.height), clip.fps
        else:
            info = probe_video(clip.video_path, self._settings.video_limits)
            size, fps = (info.width, info.height), info.fps
        pipeline = CountingPipeline(
            config, size, fps, detector=build_detector(session.model_version, self._settings.detector)
        )
        if self._timelines is not None:
            self._timelines.start(self._session_id, size=size, fps=fps, stride=config.stride)
        self._loop(pipeline, clip, config)
        if self._cancel.is_set():
            self._end("STOPPED" if self.cancel_reason == "stop" else "INTERRUPTED", None)
        else:
            self._end("COMPLETED", None)

    def _frames(self, clip: ClipEntry, config: CountingConfig) -> Iterator[VideoFrame]:
        if self._live:
            return iter_camera(
                camera_index(clip.sample_id), max_seconds=self._settings.camera_max_seconds,
                expected_size=(clip.width, clip.height), max_width=config.max_width,
            )  # fmt: skip
        return iter_frames(
            clip.video_path, self._settings.video_limits, stride=config.stride, max_width=config.max_width
        )

    def _check_caps(self, started: float, cpu_started: float) -> None:
        """Public demo: one run may not take more than its share of wall-clock or CPU time."""
        demo = self._settings.demo
        if demo is None:
            return
        wall = time.monotonic() - started > demo.run_max_seconds
        if wall or time.thread_time() - cpu_started > demo.run_max_cpu_seconds:
            raise RunnerFailure("run_limit")

    def _loop(self, pipeline: CountingPipeline, clip: ClipEntry, config: CountingConfig) -> None:
        last_flush = started = time.monotonic()
        cpu_started = time.thread_time()
        frames = self._frames(clip, config)
        last: tuple[int, FrameResult] | None = None
        for processed, frame in enumerate(frames, start=1):
            if self._cancel.is_set():
                break
            self._check_caps(started, cpu_started)
            self._pace(frame.media_seconds, frame.index)
            result = pipeline.process(frame)
            for event in result.events:
                self._store(event)
            if self._timelines is not None:
                self._timelines.record(self._session_id, result)
            if processed % _PREVIEW_FRAMES == 0 or result.events:
                self._on_preview(self._session_id, pipeline.render_preview(frame.image, result))
            last = (frame.index, result)
            if processed % _PROGRESS_FRAMES == 0 or time.monotonic() - last_flush >= _PROGRESS_SECONDS:
                self._flush(pipeline, frame.index, result)
                last_flush = time.monotonic()
        if last is not None:
            self._flush(pipeline, last[0], last[1])

    def _pace(self, media_seconds: float, frame_index: int) -> None:
        if self._live or self._speed <= 0 or frame_index <= self._resume_from:
            return  # unpaced: either a fast run, or replaying frames that were already counted
        if self._origin is None:
            self._origin = time.monotonic() - media_seconds / self._speed
        wait = self._origin + media_seconds / self._speed - time.monotonic()
        if wait > 0:
            self._cancel.wait(wait)

    def _store(self, event: PipelineEvent) -> None:
        self._repo.insert_event(
            self._session_id,
            frame_index=event.frame_index,
            track_id=event.track_id,
            direction=event.direction.value,
            confidence=event.confidence,
            media_seconds=event.media_seconds,
            track_hits=event.track_hits,
        )

    def _flush(self, pipeline: CountingPipeline, frame_index: int, result: FrameResult) -> None:
        stats = pipeline.stats()
        document = {
            "framesProcessed": stats.frames_processed,
            "framesSkipped": stats.frames_skipped,
            "unusableFrames": stats.unusable_frames,
            "lastUnusableReason": result.reason,
            "staleObservations": stats.stale_observations,
            "suppressedDuplicates": stats.suppressed_duplicates,
            "unqualifiedPending": stats.unqualified_pending,
            "latencyP50Ms": round(stats.latency_p50_ms, 3),
            "latencyP95Ms": round(stats.latency_p95_ms, 3),
        }
        self._repo.update_progress(self._session_id, last_frame=frame_index, stats_json=json.dumps(document))
        status = "RUNNING" if result.usable else "DEGRADED"
        now = datetime.datetime.now(datetime.UTC)
        self._repo.set_health(self._source_id, status=status, last_frame_at=now, error_code=result.reason)
