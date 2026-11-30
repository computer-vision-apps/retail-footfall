"""Owns the worker threads: bounded concurrency, stop, graceful shutdown and the last preview frame per session."""

import logging
import threading
from collections import OrderedDict

from footfall.catalog import CatalogError, ClipLibrary
from footfall.service.runner import RunObservers, SessionRunner
from footfall.service.timelines import TimelineStore
from footfall.settings import Settings
from footfall.store.repo import LimitError, Repository

log = logging.getLogger("footfall.manager")
_MAX_PREVIEWS = 32
_JOIN_SECONDS = 10.0
_MAX_TIMELINES = 8
_MAX_TIMELINE_BOXES = 400_000  # about 15 MB of track boxes per run at most


class _Active:
    def __init__(self, runner: SessionRunner, thread: threading.Thread, cancel: threading.Event) -> None:
        self.runner, self.thread, self.cancel = runner, thread, cancel


class SessionManager:
    def __init__(self, repo: Repository, settings: Settings, catalog: ClipLibrary, *, recover: bool = True) -> None:
        self._repo = repo
        self._settings = settings
        self._catalog = catalog
        self._lock = threading.RLock()
        self._active: dict[str, _Active] = {}
        self._previews: OrderedDict[str, bytes] = OrderedDict()
        self.timelines = TimelineStore(
            max_runs=_MAX_TIMELINES, max_boxes=_MAX_TIMELINE_BOXES, ttl_seconds=settings.timeline_ttl_seconds
        )
        if recover:
            recovered = repo.interrupt_running()
            if recovered:
                log.warning("marked %d session(s) interrupted after an unclean stop", recovered)

    def _prune(self) -> None:
        for session_id in [s for s, a in self._active.items() if not a.thread.is_alive()]:
            del self._active[session_id]

    def _remember_preview(self, session_id: str, jpeg: bytes) -> None:
        with self._lock:
            self._previews[session_id] = jpeg
            self._previews.move_to_end(session_id)
            while len(self._previews) > _MAX_PREVIEWS:
                self._previews.popitem(last=False)

    def start(self, session_id: str) -> None:
        with self._lock:
            self._prune()
            if session_id in self._active:
                return  # already running: starting twice is a no-op
            if len(self._active) >= self._settings.max_concurrent_sessions:
                raise LimitError("too many sessions are running")
            session = self._repo.get_session(session_id)
            try:
                clip = self._catalog.get(self._repo.get_source(session.source_id).sample_id)
                total, fps = clip.frames, clip.fps
            except CatalogError:
                total, fps = 0, 1.0  # the runner will fail the session with a clear code
            self._repo.mark_running(session_id, frames_total=total, fps=fps, speed=session.speed)
            cancel = threading.Event()
            runner = SessionRunner(
                self._repo,
                self._settings,
                self._catalog,
                session_id=session_id,
                cancel=cancel,
                observers=RunObservers(self._remember_preview, self.timelines),
            )
            thread = threading.Thread(target=runner.run, name=f"session-{session_id[:8]}", daemon=True)
            self._active[session_id] = _Active(runner, thread, cancel)
            thread.start()

    def stop(self, session_id: str) -> None:
        with self._lock:
            active = self._active.get(session_id)
            if active is not None and active.thread.is_alive():
                active.runner.cancel_reason = "stop"
                active.cancel.set()
                return
            session = self._repo.get_session(session_id)
            if session.status in {"QUEUED", "INTERRUPTED"}:
                self._repo.finish_session(session_id, "STOPPED", error_code=None)

    def join(self, session_id: str, timeout: float) -> None:
        with self._lock:
            active = self._active.get(session_id)
        if active is not None:
            active.thread.join(timeout)

    def preview(self, session_id: str) -> bytes | None:
        with self._lock:
            return self._previews.get(session_id)

    def is_active(self, session_id: str) -> bool:
        with self._lock:
            self._prune()
            return session_id in self._active

    def shutdown(self) -> None:
        with self._lock:
            workers = list(self._active.values())
            for worker in workers:
                worker.runner.cancel_reason = "shutdown"
                worker.cancel.set()
        for worker in workers:
            worker.thread.join(_JOIN_SECONDS)
