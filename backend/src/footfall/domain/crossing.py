"""The crossing state machine: an oriented line, a hysteresis band and per-track state.

A person only counts when their track moves from one *stable* side of the line to the other. Points
inside the hysteresis band never change state, so standing on the line cannot produce counts. A young
track's crossing is held as pending until the track is old enough, then dated to the frame it happened.
"""

import math
from collections import deque
from dataclasses import dataclass
from enum import StrEnum

from footfall.domain.geometry import OrientedLine, Point, Zone

_RECENT_EVENT_LIMIT = 64


class Direction(StrEnum):
    IN = "IN"
    OUT = "OUT"


@dataclass(frozen=True, slots=True)
class CrossingConfig:
    band: float
    min_track_frames: int
    track_ttl_frames: int
    min_confidence: float
    span_margin: float = 0.1
    duplicate_radius: float = 0.0
    duplicate_window: int = 0

    def __post_init__(self) -> None:
        checks = {
            "band": self.band >= 0,
            "min_track_frames": self.min_track_frames >= 1,
            "track_ttl_frames": self.track_ttl_frames >= 1,
            "min_confidence": 0.0 <= self.min_confidence <= 1.0,
            "span_margin": self.span_margin >= 0,
            "duplicate_radius": self.duplicate_radius >= 0,
            "duplicate_window": self.duplicate_window >= 0,
        }
        for name, valid in checks.items():
            if not valid:
                raise ValueError(f"invalid {name}")


@dataclass(frozen=True, slots=True)
class TrackObservation:
    track_id: int
    frame_index: int
    point: Point
    confidence: float


@dataclass(frozen=True, slots=True)
class CrossingEvent:
    track_id: int
    frame_index: int
    direction: Direction
    confidence: float
    point: Point


@dataclass(frozen=True, slots=True)
class CrossingStats:
    """Everything the engine chose not to count, so uncertainty can be reported instead of hidden."""

    unqualified_pending: int
    stale_observations: int
    suppressed_duplicates: int


@dataclass(slots=True)
class _Pending:
    zone: Zone
    frame_index: int
    point: Point


@dataclass(slots=True)
class _TrackState:
    last_frame: int
    age: int = 0
    confidence_sum: float = 0.0
    stable: Zone | None = None
    pending: _Pending | None = None


class CrossingEngine:
    """Turns track observations into directional events. Deterministic for a given input order."""

    def __init__(self, line: OrientedLine, config: CrossingConfig) -> None:
        self._line = line
        self._config = config
        self._tracks: dict[int, _TrackState] = {}
        self._recent: deque[CrossingEvent] = deque(maxlen=_RECENT_EVENT_LIMIT)
        self._clock = -1
        self._unqualified = 0
        self._stale = 0
        self._suppressed = 0

    @property
    def active_tracks(self) -> int:
        return len(self._tracks)

    def update(self, observation: TrackObservation) -> list[CrossingEvent]:
        self._expire(observation.frame_index)
        if observation.confidence < self._config.min_confidence:
            return []
        state = self._tracks.get(observation.track_id)
        if state is None:
            state = _TrackState(last_frame=observation.frame_index)
            self._tracks[observation.track_id] = state
        elif observation.frame_index <= state.last_frame:
            self._stale += 1
            return []
        state.last_frame = observation.frame_index
        state.age += 1
        state.confidence_sum += observation.confidence
        return self._advance(state, observation)

    def reset(self) -> None:
        """Forget all tracks: IDs do not survive a stream restart, so no crossing may span one."""
        self._unqualified += sum(1 for state in self._tracks.values() if state.pending is not None)
        self._tracks.clear()
        self._recent.clear()

    def finish(self) -> CrossingStats:
        pending = sum(1 for state in self._tracks.values() if state.pending is not None)
        return CrossingStats(self._unqualified + pending, self._stale, self._suppressed)

    def _expire(self, frame_index: int) -> None:
        if frame_index <= self._clock:
            return
        self._clock = frame_index
        ttl = self._config.track_ttl_frames
        expired = [track for track, state in self._tracks.items() if frame_index - state.last_frame > ttl]
        for track in expired:
            if self._tracks[track].pending is not None:
                self._unqualified += 1
            del self._tracks[track]

    def _advance(self, state: _TrackState, observation: TrackObservation) -> list[CrossingEvent]:
        zone = self._line.classify(observation.point, self._config.band, self._config.span_margin)
        if zone is Zone.OFF_SPAN:
            # Walking around the end of the door must not read as walking through it.
            state.stable = None
            state.pending = None
            return []
        if zone is not Zone.BAND:
            if state.stable is None:
                state.stable = zone
                return []
            if zone is state.stable:
                state.pending = None
                return []
            if state.pending is None:
                state.pending = _Pending(zone, observation.frame_index, observation.point)
        return self._emit_if_qualified(state, observation.track_id)

    def _emit_if_qualified(self, state: _TrackState, track_id: int) -> list[CrossingEvent]:
        pending = state.pending
        if pending is None or state.age < self._config.min_track_frames:
            return []
        state.pending = None
        state.stable = pending.zone
        event = CrossingEvent(
            track_id=track_id,
            frame_index=pending.frame_index,
            direction=Direction.IN if pending.zone is Zone.INSIDE else Direction.OUT,
            confidence=state.confidence_sum / state.age,
            point=pending.point,
        )
        if self._is_duplicate(event):
            self._suppressed += 1
            return []
        self._recent.append(event)
        return [event]

    def _is_duplicate(self, event: CrossingEvent) -> bool:
        """A split track looks like two near-coincident crossings in the same direction."""
        radius = self._config.duplicate_radius
        if radius <= 0:
            return False
        return any(
            other.direction is event.direction
            and other.track_id != event.track_id
            and abs(other.frame_index - event.frame_index) <= self._config.duplicate_window
            and math.hypot(other.point.x - event.point.x, other.point.y - event.point.y) <= radius
            for other in self._recent
        )
