"""detect -> track -> crossing for one stream. The pipeline owns the authoritative counts."""

import math
import statistics
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass, field

import cv2

from footfall import ALGORITHM_VERSION
from footfall.domain.crossing import CrossingConfig, CrossingEngine, Direction, TrackObservation
from footfall.domain.geometry import EntrySide, OrientedLine, Point
from footfall.service.config import CountingConfig
from footfall.vision.detector import Detector
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.tracker import TrackerConfig
from footfall.vision.tracking import build_tracker
from footfall.vision.types import Detection, Image, Track, VideoFrame

_LATENCY_SAMPLES = 50_000
_PREVIEW_QUALITY = 70
_ARROW_REACH_PX = 40
_GREEN, _BLUE, _AMBER = (80, 200, 80), (230, 140, 40), (40, 180, 240)


@dataclass(frozen=True, slots=True)
class PipelineEvent:
    track_id: int
    frame_index: int
    media_seconds: float
    direction: Direction
    confidence: float
    algorithm_version: str = ALGORITHM_VERSION
    track_hits: int = 0  # frames the track had been seen when it was counted


@dataclass(frozen=True, slots=True)
class FrameResult:
    frame_index: int
    skipped: bool
    usable: bool
    reason: str | None
    detections: list[Detection] = field(default_factory=list)
    tracks: list[Track] = field(default_factory=list)
    events: list[PipelineEvent] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class PipelineStats:
    frames_processed: int
    frames_skipped: int
    unusable_frames: int
    last_frame_index: int
    stale_observations: int
    suppressed_duplicates: int
    unqualified_pending: int
    replay_discarded: int
    latency_p50_ms: float
    latency_p95_ms: float

    @property
    def status(self) -> str:
        return "degraded" if self.unusable_frames > 0 else "ok"


def _percentile(values: list[float], fraction: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    return ordered[min(math.ceil(fraction * len(ordered)) - 1, len(ordered) - 1)]


class CountingPipeline:
    def __init__(
        self,
        config: CountingConfig,
        frame_size: tuple[int, int],
        fps: float,
        *,
        detector: Detector | None = None,
        accept_from_frame: int = 0,
    ) -> None:
        self._config = config
        self._fps = fps
        self._accept_from = accept_from_frame
        self._detector: Detector = detector or MotionDetector(MotionConfig())
        step_seconds = config.stride / fps
        tracking = TrackerConfig(
            config.iou_threshold,
            max(math.ceil(config.tracker_max_age_seconds / step_seconds), 1),
            config.tracker_min_hits,
            config.distance_gate,
            high_score=config.track_score,
            low_score=config.low_score,
            second_iou=config.second_iou,
            birth_margin=config.birth_margin,
        )
        self._tracker = build_tracker(config.tracker, tracking)
        line = config.line
        self._line = OrientedLine.from_normalized(
            Point(line.ax, line.ay), Point(line.bx, line.by), EntrySide(line.entry_side), frame_size
        )
        self._engine = CrossingEngine(self._line, self._crossing_config(step_seconds, frame_size[1]))
        self.events: list[PipelineEvent] = []
        self.on_frame: Callable[[FrameResult], None] | None = None
        self._processed = self._skipped = self._unusable = self._replay_discarded = 0
        self._last_frame = -1
        self._latency: deque[float] = deque(maxlen=_LATENCY_SAMPLES)

    def _crossing_config(self, step_seconds: float, height: int) -> CrossingConfig:
        c = self._config
        return CrossingConfig(
            band=c.band_fraction * height,
            min_track_frames=c.min_track_frames,
            track_ttl_frames=max(math.ceil(c.track_ttl_seconds / step_seconds), 1),
            min_confidence=c.min_confidence,
            duplicate_radius=c.duplicate_radius_fraction * height,
            duplicate_window=math.ceil(c.duplicate_window_seconds / step_seconds),
        )

    @property
    def entered(self) -> int:
        return sum(1 for e in self.events if e.direction is Direction.IN)

    @property
    def exited(self) -> int:
        return sum(1 for e in self.events if e.direction is Direction.OUT)

    @property
    def engine_active_tracks(self) -> int:
        return self._engine.active_tracks

    @property
    def next_track_id(self) -> int:
        return self._tracker.next_id

    def restore_track_counter(self, next_id: int) -> None:
        self._tracker.seed_next_id(next_id)

    def reset_for_restart(self) -> None:
        """A restarted stream invalidates every track and the learned background; counts are kept."""
        self._detector.reset()
        self._tracker.reset()
        self._engine.reset()

    def process(self, frame: VideoFrame) -> FrameResult:
        stride = self._config.stride
        if frame.index % stride != 0:
            self._skipped += 1
            return FrameResult(frame.index, skipped=True, usable=True, reason=None)
        started = time.perf_counter()
        self._last_frame = frame.index
        self._processed += 1
        found = self._detector.detect(frame)
        if not found.usable:
            # Not fed to the tracker: a gap must never be read as an empty doorway or a crossing.
            self._unusable += 1
            return self._finish(FrameResult(frame.index, False, False, found.reason), started)
        tracks = self._tracker.update(found.detections)
        events = self._count(frame, tracks)
        return self._finish(FrameResult(frame.index, False, True, None, found.detections, tracks, events), started)

    def _count(self, frame: VideoFrame, tracks: list[Track]) -> list[PipelineEvent]:
        stride = self._config.stride
        accepted: list[PipelineEvent] = []
        for track in tracks:
            point = track.box.foot if self._config.anchor == "foot" else track.box.center
            observation = TrackObservation(track.track_id, frame.index // stride, point, track.confidence)
            for crossing in self._engine.update(observation):
                if frame.index < self._accept_from:
                    self._replay_discarded += 1
                    continue
                raw = crossing.frame_index * stride
                accepted.append(
                    PipelineEvent(
                        crossing.track_id, raw, raw / self._fps, crossing.direction, crossing.confidence,
                        track_hits=track.hits,
                    )
                )  # fmt: skip
        self.events.extend(accepted)
        return accepted

    def _finish(self, result: FrameResult, started: float) -> FrameResult:
        self._latency.append((time.perf_counter() - started) * 1000)
        if self.on_frame is not None:
            self.on_frame(result)
        return result

    def stats(self) -> PipelineStats:
        crossing = self._engine.finish()
        latency = list(self._latency)
        return PipelineStats(
            frames_processed=self._processed,
            frames_skipped=self._skipped,
            unusable_frames=self._unusable,
            last_frame_index=self._last_frame,
            stale_observations=crossing.stale_observations,
            suppressed_duplicates=crossing.suppressed_duplicates,
            unqualified_pending=crossing.unqualified_pending,
            replay_discarded=self._replay_discarded,
            latency_p50_ms=statistics.median(latency) if latency else 0.0,
            latency_p95_ms=_percentile(latency, 0.95),
        )

    def render_preview(self, image: Image, result: FrameResult) -> bytes:
        """A JPEG with the door line and tracks drawn on. It is a view of the result, never the source of counts."""
        canvas = image.copy()
        a, b = self._line.a, self._line.b
        cv2.line(canvas, (round(a.x), round(a.y)), (round(b.x), round(b.y)), _GREEN, 2, cv2.LINE_AA)
        self._draw_entry_arrow(canvas)
        for track in result.tracks:
            box = track.box
            cv2.rectangle(canvas, (round(box.x1), round(box.y1)), (round(box.x2), round(box.y2)), _BLUE, 2)
            cv2.putText(
                canvas,
                f"#{track.track_id}",
                (round(box.x1), max(round(box.y1) - 4, 10)),
                cv2.FONT_HERSHEY_SIMPLEX,
                0.5,
                _BLUE,
                1,
                cv2.LINE_AA,
            )
            anchor = box.foot if self._config.anchor == "foot" else box.center
            cv2.circle(canvas, (round(anchor.x), round(anchor.y)), 4, _AMBER, -1)
        if not result.usable:
            cv2.putText(canvas, f"UNUSABLE: {result.reason}", (10, 24), cv2.FONT_HERSHEY_SIMPLEX, 0.7, _AMBER, 2)
        ok, encoded = cv2.imencode(".jpg", canvas, [cv2.IMWRITE_JPEG_QUALITY, _PREVIEW_QUALITY])
        if not ok:  # pragma: no cover - encoding a valid array does not fail
            raise RuntimeError("could not encode the preview frame")
        return bytes(encoded.tobytes())

    def _draw_entry_arrow(self, canvas: Image) -> None:
        start, tip = entry_arrow_points(self._line, _ARROW_REACH_PX)
        cv2.arrowedLine(canvas, start, tip, _GREEN, 2, cv2.LINE_AA, tipLength=0.3)
        cv2.putText(canvas, "IN", (tip[0] + 4, tip[1]), cv2.FONT_HERSHEY_SIMPLEX, 0.5, _GREEN, 1, cv2.LINE_AA)


def entry_arrow_points(line: OrientedLine, reach: float) -> tuple[tuple[int, int], tuple[int, int]]:
    """Start (the line's middle) and tip of the arrow that shows the direction of an entry: toward the inside."""
    middle = Point((line.a.x + line.b.x) / 2, (line.a.y + line.b.y) / 2)
    nx, ny = line.inward_normal()
    return (round(middle.x), round(middle.y)), (round(middle.x + nx * reach), round(middle.y + ny * reach))
