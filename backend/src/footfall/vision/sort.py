"""SORT and a ByteTrack-style tracker, sharing one track model: a Kalman box filter per person.

SORT (Bewley et al., 2016): predict every track, match predictions to confident detections by IoU with the
Hungarian algorithm, update matched tracks, age the rest, start new tracks from unmatched detections.

ByteTrack (Zhang et al., 2022, MIT licence; reimplemented here): the same first pass, then a second pass that
matches the tracks still unmatched to the *low-score* detections the first pass ignored. A person who is half
hidden often gets a low score; the second pass keeps their track alive instead of losing it and starting a new one,
which is what causes a double count at a doorway.

Track IDs are ephemeral: they exist only for one stream and are never linked to an identity.
"""

from dataclasses import dataclass

from footfall.vision.association import assign, iou_matrix
from footfall.vision.kalman import KalmanBoxFilter
from footfall.vision.tracker import TrackerConfig
from footfall.vision.types import Detection, Track


@dataclass(slots=True)
class _KalmanTrack:
    track_id: int
    filter: KalmanBoxFilter
    score: float  # the last confident detector score: a low-score continuation does not lower it
    hits: int = 1
    missed: int = 0

    def update(self, detection: Detection, *, confident: bool) -> None:
        self.filter.update(detection.box)
        if confident:
            self.score = detection.confidence
        self.hits += 1
        self.missed = 0


class SortTracker:
    """Kalman prediction plus Hungarian assignment on IoU. Detections below ``high_score`` are ignored."""

    second_pass = False

    def __init__(self, config: TrackerConfig) -> None:
        self._config = config
        self._tracks: list[_KalmanTrack] = []
        self._next_id = 1

    @property
    def next_id(self) -> int:
        return self._next_id

    def seed_next_id(self, next_id: int) -> None:
        """After a process restart, continue above every ID already stored so IDs never collide."""
        self._next_id = max(self._next_id, next_id)

    def reset(self) -> None:
        """Invalidate all tracks. The ID counter keeps rising so an old ID can never be reissued."""
        self._tracks.clear()

    def update(self, detections: list[Detection]) -> list[Track]:
        config = self._config
        high = [d for d in detections if d.confidence >= config.high_score]
        low = [d for d in detections if config.low_score <= d.confidence < config.high_score]
        was_tracked = [t.missed == 0 for t in self._tracks]
        predicted = [t.filter.predict() for t in self._tracks]
        first = assign(iou_matrix(predicted, [d.box for d in high]), config.iou_threshold)
        for ti, di in first.matches:
            self._tracks[ti].update(high[di], confident=True)
        unmatched = first.unmatched_tracks
        if self.second_pass and low:
            candidates = [ti for ti in unmatched if was_tracked[ti]]
            second = assign(iou_matrix([predicted[ti] for ti in candidates], [d.box for d in low]), config.second_iou)
            for ci, di in second.matches:
                self._tracks[candidates[ci]].update(low[di], confident=False)
            matched_second = {candidates[ci] for ci, _ in second.matches}
            unmatched = [ti for ti in unmatched if ti not in matched_second]
        for ti in unmatched:
            self._tracks[ti].missed += 1
        self._tracks = [t for t in self._tracks if t.missed <= config.max_age]
        birth = min(config.high_score + config.birth_margin, 1.0)
        for di in first.unmatched_detections:
            if high[di].confidence >= birth:
                self._tracks.append(
                    _KalmanTrack(self._next_id, KalmanBoxFilter.start(high[di].box), high[di].confidence)
                )
                self._next_id += 1
        return [
            Track(t.track_id, t.filter.box, t.score, t.hits)
            for t in self._tracks
            if t.missed == 0 and t.hits >= config.min_hits
        ]


class ByteTracker(SortTracker):
    """SORT plus a second association pass on low-score detections."""

    second_pass = True
