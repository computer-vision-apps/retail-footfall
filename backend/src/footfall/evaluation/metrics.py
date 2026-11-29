"""Counting, occupancy, detection and tracking metrics. Each definition is stated in its docstring."""

from dataclasses import dataclass, field

from footfall.domain.crossing import Direction
from footfall.evaluation.events import EventRecord
from footfall.vision.tracker import iou
from footfall.vision.types import Box, Detection, Track

__all__ = [
    "EventRecord",
    "count_errors",
    "detection_metrics",
    "match_events",
    "occupancy_drift",
    "tracking_metrics",
]

TruthBoxes = list[list[list[float]]]  # per frame: [x1, y1, x2, y2, actor, visibility]


@dataclass(frozen=True, slots=True)
class MatchResult:
    true_positives: int
    false_positives: int
    false_negatives: int
    direction_swaps: int
    matched_truth_frames: list[int] = field(default_factory=list)
    truth_matched: list[bool] = field(default_factory=list)  # aligned with the truth input order
    predicted_matched: list[bool] = field(default_factory=list)  # aligned with the predicted input order


def _pair_up(
    truth: list[EventRecord], predicted: list[EventRecord], tolerance: int, *, same_direction: bool
) -> list[tuple[int, int]]:
    """One-to-one pairs, nearest in time first."""
    candidates = sorted(
        (abs(p.frame - t.frame), ti, pi)
        for ti, t in enumerate(truth)
        for pi, p in enumerate(predicted)
        if abs(p.frame - t.frame) <= tolerance and (p.direction is t.direction) == same_direction
    )
    used_truth: set[int] = set()
    used_pred: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for _, ti, pi in candidates:
        if ti not in used_truth and pi not in used_pred:
            used_truth.add(ti)
            used_pred.add(pi)
            pairs.append((ti, pi))
    return pairs


def match_events(truth: list[EventRecord], predicted: list[EventRecord], tolerance_frames: int) -> MatchResult:
    """Match predicted crossings to true ones: same direction, within the tolerance, one-to-one.

    A prediction near a true event but in the wrong direction is a *swap*: it is one false positive and one
    false negative, and is also counted in ``direction_swaps`` so direction confusion can be reported.
    """
    pairs = _pair_up(truth, predicted, tolerance_frames, same_direction=True)
    matched_truth = {ti for ti, _ in pairs}
    matched_pred = {pi for _, pi in pairs}
    rest_truth = [t for i, t in enumerate(truth) if i not in matched_truth]
    rest_pred = [p for i, p in enumerate(predicted) if i not in matched_pred]
    swaps = len(_pair_up(rest_truth, rest_pred, tolerance_frames, same_direction=False))
    return MatchResult(
        true_positives=len(pairs),
        false_positives=len(predicted) - len(pairs),
        false_negatives=len(truth) - len(pairs),
        direction_swaps=swaps,
        matched_truth_frames=sorted(truth[ti].frame for ti in matched_truth),
        truth_matched=[i in matched_truth for i in range(len(truth))],
        predicted_matched=[i in matched_pred for i in range(len(predicted))],
    )


@dataclass(frozen=True, slots=True)
class CountErrors:
    entry_truth: int
    entry_predicted: int
    exit_truth: int
    exit_predicted: int
    entry_absolute_error: int
    exit_absolute_error: int
    entry_percent_error: float | None
    exit_percent_error: float | None


def _percent(error: int, truth: int) -> float | None:
    return None if truth == 0 else 100.0 * error / truth


def count_errors(truth: list[EventRecord], predicted: list[EventRecord]) -> CountErrors:
    """Absolute count error per direction; the percentage is undefined (None) when the true count is zero."""

    def count(events: list[EventRecord], direction: Direction) -> int:
        return sum(1 for e in events if e.direction is direction)

    entry_t, entry_p = count(truth, Direction.IN), count(predicted, Direction.IN)
    exit_t, exit_p = count(truth, Direction.OUT), count(predicted, Direction.OUT)
    return CountErrors(
        entry_t, entry_p, exit_t, exit_p,
        abs(entry_p - entry_t), abs(exit_p - exit_t),
        _percent(abs(entry_p - entry_t), entry_t), _percent(abs(exit_p - exit_t), exit_t),
    )  # fmt: skip


@dataclass(frozen=True, slots=True)
class OccupancyDrift:
    max_abs: int
    final_abs: int
    final_signed: int


def _running(events: list[EventRecord], frame: int) -> int:
    return sum(1 if e.direction is Direction.IN else -1 for e in events if e.frame <= frame)


def occupancy_drift(
    truth: list[EventRecord], predicted: list[EventRecord], *, fps: float, frames: int, interval_s: float
) -> OccupancyDrift:
    """Estimated minus true running occupancy (in - out), sampled every ``interval_s`` and at the last frame."""
    step = max(round(interval_s * fps), 1)
    samples = [*range(0, frames, step), frames]
    diffs = [_running(predicted, frame) - _running(truth, frame) for frame in samples]
    return OccupancyDrift(max(abs(d) for d in diffs), abs(diffs[-1]), diffs[-1])


@dataclass(frozen=True, slots=True)
class DetectionMetrics:
    true_positives: int
    false_positives: int
    false_negatives: int

    @property
    def precision(self) -> float | None:
        total = self.true_positives + self.false_positives
        return None if total == 0 else self.true_positives / total

    @property
    def recall(self) -> float | None:
        total = self.true_positives + self.false_negatives
        return None if total == 0 else self.true_positives / total


def _box(row: list[float]) -> Box:
    return Box(row[0], row[1], row[2], row[3])


def _greedy(truth: list[Box], found: list[Box], threshold: float) -> list[tuple[int, int]]:
    scored = sorted(((iou(t, f), ti, fi) for ti, t in enumerate(truth) for fi, f in enumerate(found)), reverse=True)
    used_t: set[int] = set()
    used_f: set[int] = set()
    pairs: list[tuple[int, int]] = []
    for score, ti, fi in scored:
        if score < threshold:
            break
        if ti not in used_t and fi not in used_f:
            used_t.add(ti)
            used_f.add(fi)
            pairs.append((ti, fi))
    return pairs


def detection_metrics(
    truth: TruthBoxes,
    detected: list[list[Detection]],
    *,
    iou_threshold: float = 0.5,
    min_visibility: float = 0.5,
    ignore_iou: float = 0.3,
) -> DetectionMetrics:
    """Per-frame box matching. Heavily occluded people are neither required nor held against the detector."""
    tp = fp = fn = 0
    for rows, found in zip(truth, detected, strict=True):
        required = [_box(r) for r in rows if r[5] >= min_visibility]
        optional = [_box(r) for r in rows if 0 < r[5] < min_visibility]
        boxes = [d.box for d in found]
        pairs = _greedy(required, boxes, iou_threshold)
        matched = {fi for _, fi in pairs}
        tp += len(pairs)
        fn += len(required) - len(pairs)
        for index, candidate in enumerate(boxes):
            if index in matched or any(iou(candidate, o) >= ignore_iou for o in optional):
                continue
            fp += 1
    return DetectionMetrics(tp, fp, fn)


@dataclass(frozen=True, slots=True)
class TrackingMetrics:
    id_switches: int
    fragments: int
    matched_frames: int
    truth_frames: int


def tracking_metrics(
    truth: TruthBoxes, tracks: list[list[Track]], *, iou_threshold: float = 0.5, min_visibility: float = 0.5
) -> TrackingMetrics:
    """ID switches: an actor's matched track ID changes. Fragments: an actor is lost, then matched again."""
    last_id: dict[int, int] = {}
    lost: set[int] = set()
    switches = fragments = matched_frames = truth_frames = 0
    for rows, found in zip(truth, tracks, strict=True):
        required = [r for r in rows if r[5] >= min_visibility]
        pairs = _greedy([_box(r) for r in required], [t.box for t in found], iou_threshold)
        matched = {ti: fi for ti, fi in pairs}
        for index, row in enumerate(required):
            actor = int(row[4])
            truth_frames += 1
            if index not in matched:
                if actor in last_id:
                    lost.add(actor)
                continue
            matched_frames += 1
            track_id = found[matched[index]].track_id
            if actor in last_id and last_id[actor] != track_id:
                switches += 1
            if actor in lost:
                fragments += 1
                lost.discard(actor)
            last_id[actor] = track_id
    return TrackingMetrics(switches, fragments, matched_frames, truth_frames)
