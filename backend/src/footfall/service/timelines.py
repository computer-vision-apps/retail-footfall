"""Per-frame tracks of recent runs, kept in memory so the browser can draw them over the video afterwards.

This is the only place track boxes and track numbers are kept after a frame is processed. It is never written to
the database, never exported, and is dropped after a time limit, when too many runs are held, or on restart.
Boxes are stored as integers in 1/10000ths of the frame size, so the browser can draw them at any display size.
"""

import threading
import time
from collections import OrderedDict
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from footfall.service.pipeline import FrameResult

_SCALE = 10_000


@dataclass
class _Timeline:
    width: int
    height: int
    fps: float
    stride: int
    frames: list[tuple[int, tuple[tuple[int, int, int, int, int], ...]]] = field(default_factory=list)
    events: list[tuple[int, str, int]] = field(default_factory=list)  # (frame, direction, track)
    boxes: int = 0
    truncated: bool = False
    complete: bool = False
    touched: float = 0.0


class TimelineStore:
    def __init__(
        self, *, max_runs: int, max_boxes: int, ttl_seconds: float, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._max_runs, self._max_boxes, self._ttl, self._clock = max_runs, max_boxes, ttl_seconds, clock
        self._lock = threading.Lock()
        self._runs: OrderedDict[str, _Timeline] = OrderedDict()

    def _expire(self) -> None:
        cutoff = self._clock() - self._ttl
        for session_id in [s for s, run in self._runs.items() if run.touched < cutoff]:
            del self._runs[session_id]
        while len(self._runs) > self._max_runs:
            self._runs.popitem(last=False)

    def start(self, session_id: str, *, size: tuple[int, int], fps: float, stride: int) -> None:
        """A (re)started run begins a fresh timeline: a replayed clip records every frame again."""
        with self._lock:
            self._runs[session_id] = _Timeline(size[0], size[1], fps, stride, touched=self._clock())
            self._runs.move_to_end(session_id)
            self._expire()

    def record(self, session_id: str, result: FrameResult) -> None:
        with self._lock:
            run = self._runs.get(session_id)
            if run is None or result.skipped or run.truncated:
                return
            if run.boxes + len(result.tracks) > self._max_boxes:
                run.truncated = True
                return
            sx, sy = _SCALE / run.width, _SCALE / run.height
            boxes = tuple(
                (t.track_id, round(t.box.x1 * sx), round(t.box.y1 * sy), round(t.box.x2 * sx), round(t.box.y2 * sy))
                for t in result.tracks
            )
            run.frames.append((result.frame_index, boxes))
            run.events.extend((e.frame_index, e.direction.value, e.track_id) for e in result.events)
            run.boxes += len(boxes)
            run.touched = self._clock()

    def finish(self, session_id: str) -> None:
        with self._lock:
            run = self._runs.get(session_id)
            if run is not None:
                run.complete = True
                run.touched = self._clock()

    def forget(self, session_id: str) -> None:
        with self._lock:
            self._runs.pop(session_id, None)

    def document(self, session_id: str) -> dict[str, Any] | None:
        """The timeline as JSON, or None when it is not (or no longer) held."""
        with self._lock:
            self._expire()
            run = self._runs.get(session_id)
            if run is None:
                return None
            return {
                "scale": _SCALE,
                "width": run.width,
                "height": run.height,
                "fps": run.fps,
                "stride": run.stride,
                "complete": run.complete,
                "truncated": run.truncated,
                "frames": [[index, [list(box) for box in boxes]] for index, boxes in run.frames],
                "events": [{"frame": f, "direction": d, "track": t} for f, d, t in run.events],
            }
