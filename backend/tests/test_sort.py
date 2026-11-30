"""SORT and ByteTrack: the Kalman filter, Hungarian assignment and the track life cycle, on hand-built cases."""

import numpy as np
import pytest

from footfall.vision.association import assign, iou_matrix
from footfall.vision.kalman import KalmanBoxFilter, to_box, to_measurement
from footfall.vision.sort import ByteTracker, SortTracker
from footfall.vision.tracker import IouTracker, TrackerConfig
from footfall.vision.tracking import build_tracker
from footfall.vision.types import Box, Detection

CONFIG = TrackerConfig(iou_threshold=0.1, max_age=3, min_hits=1, high_score=0.5, low_score=0.1, second_iou=0.3)


def person(x: float, score: float = 0.9, y: float = 100.0) -> Detection:
    return Detection(Box(x, y, x + 40, y + 100), score)


def test_measurement_round_trips_through_the_state() -> None:
    box = Box(10, 20, 50, 120)
    assert to_box(np.concatenate([to_measurement(box), np.zeros(4)])) == pytest.approx(box)


def test_the_filter_learns_a_constant_velocity_and_extrapolates() -> None:
    kalman = KalmanBoxFilter.start(Box(0, 0, 40, 100))
    for step in range(1, 15):
        kalman.predict()
        kalman.update(Box(10 * step, 0, 10 * step + 40, 100))
    predicted = kalman.predict()
    assert predicted.center.x == pytest.approx(170, abs=3)  # 150 + 20 (centre) + ~10 per frame
    assert predicted.height == pytest.approx(100, abs=1)


def test_an_update_lands_between_prediction_and_measurement() -> None:
    kalman = KalmanBoxFilter.start(Box(0, 0, 40, 100))
    kalman.predict()
    updated = kalman.update(Box(20, 0, 60, 100))
    assert 20 < updated.center.x < 40


def test_height_never_shrinks_through_zero() -> None:
    kalman = KalmanBoxFilter.start(Box(0, 0, 4, 4))
    kalman.mean[7] = -10.0  # shrinking fast
    assert kalman.predict().height == pytest.approx(1.0)


def test_iou_matrix_values() -> None:
    a = Box(0, 0, 10, 10)
    overlaps = iou_matrix([a], [Box(5, 0, 15, 10), Box(20, 20, 30, 30), Box(0, 0, 10, 10)])
    assert overlaps[0].tolist() == pytest.approx([1 / 3, 0.0, 1.0])
    assert iou_matrix([], [a]).shape == (0, 1)


def test_hungarian_finds_the_best_total_where_greedy_would_not() -> None:
    # greedy would take the 0.9 pair first and leave 0.1; the best total is 0.8 + 0.8
    overlaps = np.array([[0.9, 0.8], [0.8, 0.1]])
    assert assign(overlaps, min_iou=0.05).matches == [(0, 1), (1, 0)]


def test_the_gate_drops_weak_pairs() -> None:
    result = assign(np.array([[0.05]]), min_iou=0.1)
    assert (result.matches, result.unmatched_tracks, result.unmatched_detections) == ([], [0], [0])
    empty = assign(np.zeros((0, 2)), min_iou=0.1)
    assert empty.unmatched_detections == [0, 1]


def test_sort_keeps_one_id_through_a_missed_frame() -> None:
    tracker = SortTracker(CONFIG)
    ids = []
    for step in range(8):
        found = [] if step == 4 else [person(10.0 * step)]
        ids += [t.track_id for t in tracker.update(found)]
    assert set(ids) == {1}
    assert tracker.next_id == 2


def test_sort_ignores_low_scores_but_bytetrack_uses_them_to_bridge_occlusion() -> None:
    def run(tracker: SortTracker) -> set[int]:
        ids: set[int] = set()
        for step in range(12):
            score = 0.2 if 4 <= step < 9 else 0.9  # half hidden for five frames: a low score
            ids |= {t.track_id for t in tracker.update([person(8.0 * step, score)])}
        return ids

    config = TrackerConfig(iou_threshold=0.1, max_age=1, min_hits=1, high_score=0.5, low_score=0.1, second_iou=0.3)
    assert run(SortTracker(config)) == {1, 2}  # lost while hidden, a second track: a possible double count
    assert run(ByteTracker(config)) == {1}


def test_a_low_score_continuation_keeps_the_last_confident_score() -> None:
    tracker = ByteTracker(CONFIG)
    tracker.update([person(0, 0.9)])
    (track,) = tracker.update([person(5, 0.2)])
    assert track.confidence == pytest.approx(0.9)
    assert track.hits == 2


def test_new_tracks_need_the_birth_score_and_enough_hits() -> None:
    picky = TrackerConfig(iou_threshold=0.1, max_age=3, min_hits=2, high_score=0.5, birth_margin=0.3)
    tracker = SortTracker(picky)
    assert tracker.update([person(0, 0.6)]) == []  # 0.6 < 0.5 + 0.3: never starts
    assert tracker.update([person(200, 0.9)]) == []  # started, but only one hit
    assert [t.track_id for t in tracker.update([person(205, 0.9)])] == [1]


def test_reset_drops_tracks_and_ids_keep_rising() -> None:
    tracker = ByteTracker(CONFIG)
    tracker.seed_next_id(40)
    tracker.update([person(0)])
    tracker.reset()
    assert [t.track_id for t in tracker.update([person(0)])] == [41]


def test_two_people_crossing_keep_their_ids_with_hungarian_assignment() -> None:
    tracker = SortTracker(CONFIG)
    seen: dict[int, list[float]] = {}
    for step in range(20):
        a, b = person(10.0 * step), person(200 - 10.0 * step, y=110)
        for track in tracker.update([a, b]):
            seen.setdefault(track.track_id, []).append(track.box.x1)
    assert set(seen) == {1, 2}
    assert seen[1][-1] > seen[1][0]  # track 1 kept walking right
    assert seen[2][-1] < seen[2][0]


def test_the_greedy_baseline_respects_the_score_floor_and_the_factory_knows_every_tracker() -> None:
    greedy = IouTracker(TrackerConfig(iou_threshold=0.1, max_age=1, min_hits=1, high_score=0.5))
    assert greedy.update([person(0, 0.4)]) == []
    for name, kind in (("bytetrack", ByteTracker), ("sort", SortTracker), ("greedy", IouTracker)):
        assert isinstance(build_tracker(name, CONFIG), kind)
    with pytest.raises(ValueError, match="unknown tracker"):
        build_tracker("magic", CONFIG)


@pytest.mark.parametrize("kwargs", [{"low_score": 0.6, "high_score": 0.5}, {"second_iou": 1.5}, {"birth_margin": -1}])
def test_invalid_tracker_settings_are_refused(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="invalid tracker"):
        TrackerConfig(iou_threshold=0.1, max_age=1, min_hits=1, **kwargs)
