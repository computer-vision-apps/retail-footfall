"""Checks for exercises.py. Run: pytest -m exercise exercises"""

import numpy as np
import pytest

from exercises import count_error, iou_matrix, kalman_predict, kalman_update, match_with_gate, side_of_line

pytestmark = pytest.mark.exercise


def test_iou_matrix() -> None:
    tracks = np.array([[0, 0, 10, 10], [100, 100, 110, 120]], dtype=float)
    detections = np.array([[5, 0, 15, 10], [0, 0, 10, 10], [50, 50, 60, 60]], dtype=float)
    expected = np.array([[1 / 3, 1.0, 0.0], [0.0, 0.0, 0.0]])
    assert iou_matrix(tracks, detections) == pytest.approx(expected)
    assert iou_matrix(np.zeros((0, 4)), detections).shape == (0, 3)


def test_kalman_predict_moves_by_the_velocity_and_grows_the_uncertainty() -> None:
    x, p = kalman_predict(np.array([10.0, 2.0]), np.eye(2), np.diag([0.1, 0.01]))
    assert x == pytest.approx([12.0, 2.0])
    assert p == pytest.approx(np.array([[2.1, 1.0], [1.0, 1.01]]))


def test_kalman_update_trusts_the_less_uncertain_side() -> None:
    x, p = kalman_update(np.array([12.0, 2.0]), np.array([[2.1, 1.0], [1.0, 1.01]]), z=14.0, r=2.1)
    assert x[0] == pytest.approx(13.0)  # equal uncertainty: exactly half way
    assert x[1] == pytest.approx(2.0 + 1.0 / 4.2 * 2.0)  # the velocity is corrected too
    assert p[0, 0] == pytest.approx(1.05)
    trusting = kalman_update(np.array([12.0, 2.0]), np.array([[2.1, 1.0], [1.0, 1.01]]), z=14.0, r=1e-6)[0]
    assert trusting[0] == pytest.approx(14.0, abs=1e-3)


def test_match_with_gate_finds_the_best_total_not_the_best_first_pair() -> None:
    iou = np.array([[0.9, 0.8], [0.8, 0.1]])
    assert match_with_gate(iou, min_iou=0.05) == [(0, 1), (1, 0)]  # 0.8 + 0.8 beats 0.9 + 0.1
    assert match_with_gate(np.array([[0.9, 0.0], [0.0, 0.2]]), min_iou=0.3) == [(0, 0)]
    assert match_with_gate(np.zeros((0, 3)), min_iou=0.3) == []


@pytest.mark.parametrize(
    ("p", "sign"), [((5.0, 10.0), 1), ((5.0, -10.0), -1), ((7.0, 0.0), 0)],
)
def test_side_of_line(p: tuple[float, float], sign: int) -> None:
    # walking from (0, 0) to (10, 0) on screen, "down" (y > 0) is on the right-hand side
    value = side_of_line((0.0, 0.0), (10.0, 0.0), p)
    assert np.sign(value) == sign
    assert abs(value) == pytest.approx(abs(p[1]))


def test_count_error() -> None:
    truth = [(1.0, "IN"), (2.0, "IN"), (3.0, "IN"), (4.0, "OUT")]
    predicted = [(1.1, "IN"), (5.0, "OUT"), (6.0, "OUT")]
    assert count_error(truth, predicted) == {"entry_abs": 2, "exit_abs": 1, "entry_rel": 2 / 3, "exit_rel": 1.0}
    assert count_error([], [(1.0, "IN")])["entry_rel"] is None
