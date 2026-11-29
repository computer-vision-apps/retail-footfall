"""Metrics are checked against hand-computed answers, because a wrong metric would invalidate every result."""

import json
from pathlib import Path

import pytest

from footfall.domain.crossing import Direction
from footfall.evaluation.metrics import (
    EventRecord,
    count_errors,
    detection_metrics,
    match_events,
    occupancy_drift,
    tracking_metrics,
)
from footfall.evaluation.truthfile import TruthError, load_truth
from footfall.vision.types import Box, Detection, Track

IN, OUT = Direction.IN, Direction.OUT


def ev(frame: int, direction: Direction) -> EventRecord:
    return EventRecord(frame, direction)


def test_perfect_prediction_matches_everything() -> None:
    result = match_events([ev(10, IN), ev(50, OUT)], [ev(12, IN), ev(49, OUT)], tolerance_frames=6)
    assert (result.true_positives, result.false_positives, result.false_negatives) == (2, 0, 0)


def test_a_late_event_outside_the_tolerance_is_one_miss_and_one_false_alarm() -> None:
    result = match_events([ev(10, IN)], [ev(40, IN)], tolerance_frames=6)
    assert (result.true_positives, result.false_positives, result.false_negatives) == (0, 1, 1)


def test_wrong_direction_is_a_swap_and_also_counts_as_fp_and_fn() -> None:
    result = match_events([ev(10, IN)], [ev(11, OUT)], tolerance_frames=6)
    assert result.direction_swaps == 1
    assert (result.true_positives, result.false_positives, result.false_negatives) == (0, 1, 1)


def test_one_predicted_event_cannot_match_two_truth_events() -> None:
    result = match_events([ev(10, IN), ev(12, IN)], [ev(11, IN)], tolerance_frames=6)
    assert (result.true_positives, result.false_positives, result.false_negatives) == (1, 0, 1)


def test_matching_prefers_the_nearest_truth_event() -> None:
    result = match_events([ev(10, IN), ev(20, IN)], [ev(19, IN)], tolerance_frames=15)
    assert result.matched_truth_frames == [20]


def test_per_event_outcomes_are_aligned_with_the_inputs() -> None:
    truth = [ev(10, IN), ev(50, OUT), ev(90, IN)]
    predicted = [ev(11, IN), ev(200, OUT)]
    result = match_events(truth, predicted, tolerance_frames=6)
    assert result.truth_matched == [True, False, False]
    assert result.predicted_matched == [True, False]


def test_count_errors_report_per_direction_error_and_percentage() -> None:
    errors = count_errors([ev(1, IN), ev(2, IN), ev(3, IN), ev(4, IN), ev(5, OUT)], [ev(1, IN), ev(2, IN), ev(9, OUT)])
    assert errors.entry_absolute_error == 2
    assert errors.exit_absolute_error == 0
    assert errors.entry_percent_error == pytest.approx(50.0)
    assert errors.exit_percent_error == pytest.approx(0.0)


def test_percentage_error_is_undefined_when_the_truth_count_is_zero() -> None:
    errors = count_errors([], [ev(1, IN)])
    assert errors.entry_absolute_error == 1
    assert errors.entry_percent_error is None


def test_occupancy_drift_compares_running_estimates_with_truth() -> None:
    truth = [ev(10, IN), ev(30, IN), ev(70, OUT)]
    predicted = [ev(10, IN), ev(70, OUT)]
    drift = occupancy_drift(truth, predicted, fps=10, frames=100, interval_s=2.0)
    # Sampled at frames 0,20,...,100 the truth runs 0,1,2,2,1,1 and the estimate 0,1,1,1,0,0.
    assert drift.max_abs == 1
    assert drift.final_abs == 1
    assert drift.final_signed == -1


def test_occupancy_drift_is_zero_for_a_perfect_run() -> None:
    events = [ev(10, IN), ev(30, OUT)]
    drift = occupancy_drift(events, events, fps=10, frames=60, interval_s=1.0)
    assert (drift.max_abs, drift.final_signed) == (0, 0)


def box(x1: float, y1: float, x2: float, y2: float) -> Box:
    return Box(x1, y1, x2, y2)


def test_detection_metrics_count_matches_misses_and_false_alarms() -> None:
    truth = [[[0, 0, 10, 20, 1, 1.0], [100, 0, 110, 20, 2, 1.0]]]
    detected = [[Detection(box(0, 0, 10, 20), 0.9), Detection(box(300, 0, 310, 20), 0.9)]]
    result = detection_metrics(truth, detected)
    assert (result.true_positives, result.false_positives, result.false_negatives) == (1, 1, 1)
    assert result.precision == pytest.approx(0.5)
    assert result.recall == pytest.approx(0.5)


def test_heavily_occluded_truth_is_not_required_and_not_penalised() -> None:
    truth = [[[0, 0, 10, 20, 1, 0.2]]]
    result = detection_metrics(truth, [[Detection(box(0, 0, 10, 20), 0.9)]])
    assert (result.true_positives, result.false_positives, result.false_negatives) == (0, 0, 0)


def test_precision_and_recall_are_none_with_no_denominator() -> None:
    result = detection_metrics([[]], [[]])
    assert result.precision is None
    assert result.recall is None


def test_tracking_counts_id_switches_and_fragments() -> None:
    truth = [[[0, 0, 10, 20, 1, 1.0]] for _ in range(6)]

    def tr(track_id: int) -> list[Track]:
        return [Track(track_id, box(0, 0, 10, 20), 0.9, 5)]

    tracks = [tr(7), tr(7), tr(8), tr(8), [], tr(8)]
    result = tracking_metrics(truth, tracks)
    assert result.id_switches == 1
    assert result.fragments == 1
    assert result.matched_frames == 5
    assert result.truth_frames == 6


def test_load_truth_reads_events_and_boxes(tmp_path: Path) -> None:
    path = tmp_path / "t.truth.json"
    path.write_text(
        json.dumps(
            {
                "scene": "s",
                "fps": 12,
                "frames": 2,
                "width": 64,
                "height": 48,
                "line": {"a": [0.6, 0.4], "b": [0.4, 1.0], "entrySide": "left"},
                "events": [{"actor": 1, "frame": 5, "direction": "IN"}],
                "boxes": [[], [[0, 0, 5, 5, 1, 1.0]]],
            }
        )
    )
    truth = load_truth(path)
    assert truth.fps == 12
    assert truth.events == [EventRecord(5, IN)]
    assert truth.boxes[1][0][4] == 1


def test_load_truth_rejects_a_malformed_file(tmp_path: Path) -> None:
    path = tmp_path / "bad.truth.json"
    path.write_text('{"scene": "x"}')
    with pytest.raises(TruthError):
        load_truth(path)


def test_load_truth_rejects_invalid_json(tmp_path: Path) -> None:
    path = tmp_path / "bad.truth.json"
    path.write_text("{nope")
    with pytest.raises(TruthError, match="JSON"):
        load_truth(path)
