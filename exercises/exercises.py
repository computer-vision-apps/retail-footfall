"""Write these yourself. Each function has a docstring that says exactly what to return.

The app's own versions live in backend/src/footfall/ (association.py, kalman.py, geometry.py, metrics.py). Try
not to look at them until your tests pass; then compare.
"""

import numpy as np
import numpy.typing as npt

Array = npt.NDArray[np.float64]


def iou_matrix(tracks: Array, detections: Array) -> Array:
    """Intersection over union of every track box with every detection box.

    ``tracks`` has shape (N, 4) and ``detections`` shape (M, 4); each row is ``x1, y1, x2, y2`` in pixels.
    Return an (N, M) array where ``[i, j]`` is overlap area / combined area of track i and detection j.
    Boxes that do not touch have IoU 0. Do it without Python loops over boxes (use NumPy broadcasting).
    """
    raise NotImplementedError


def kalman_predict(x: Array, p: Array, q: Array) -> tuple[Array, Array]:
    """One predict step of a constant-velocity filter for a single coordinate.

    State ``x = [position, velocity]`` (shape (2,)), covariance ``p`` (2, 2), process noise ``q`` (2, 2).
    One step is one frame: the position moves by the velocity, the velocity stays the same.
    Return the predicted ``(x, p)``.
    """
    raise NotImplementedError


def kalman_update(x: Array, p: Array, z: float, r: float) -> tuple[Array, Array]:
    """One update step: blend the prediction with a measured position ``z`` whose noise variance is ``r``.

    Only the position is measured (H = [1, 0]). Return the updated ``(x, p)``.
    """
    raise NotImplementedError


def match_with_gate(iou: Array, min_iou: float) -> list[tuple[int, int]]:
    """Pair tracks (rows) with detections (columns) so the total IoU is as large as possible.

    Each track and each detection is used at most once. After choosing the pairing, drop every pair whose IoU is
    below ``min_iou``. Return the kept pairs as ``(track, detection)`` sorted by track. You may use
    ``scipy.optimize.linear_sum_assignment`` or write the search yourself.
    """
    raise NotImplementedError


def side_of_line(a: tuple[float, float], b: tuple[float, float], p: tuple[float, float]) -> float:
    """Signed distance of point ``p`` from the line through ``a`` and ``b``, in the same units as the points.

    Image coordinates: x grows to the right, y grows DOWN. Positive means ``p`` is on the right-hand side when
    you walk from ``a`` to ``b`` as drawn on the screen; negative means the left-hand side; 0 means on the line.
    """
    raise NotImplementedError


def count_error(truth: list[tuple[float, str]], predicted: list[tuple[float, str]]) -> dict[str, float | None]:
    """How wrong the counts are. Each event is ``(seconds, "IN" or "OUT")``.

    Return ``{"entry_abs": ..., "exit_abs": ..., "entry_rel": ..., "exit_rel": ...}`` where *_abs is
    |counted - true| for that direction and *_rel is *_abs / true count, or None when the true count is 0.
    Times are not used: this is the error a store manager sees on a dashboard.
    """
    raise NotImplementedError
