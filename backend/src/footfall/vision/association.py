"""Matching predicted tracks to new detections: an IoU matrix and optimal (Hungarian) assignment with a gate."""

from dataclasses import dataclass

import numpy as np
from scipy.optimize import linear_sum_assignment  # type: ignore[import-untyped]

from footfall.vision.types import AnyArray, Box


def iou_matrix(tracks: list[Box], detections: list[Box]) -> AnyArray:
    """``[i, j]`` = overlap area / combined area of track box i and detection box j (0 when they do not touch)."""
    if not tracks or not detections:
        return np.zeros((len(tracks), len(detections)))
    a = np.array([[b.x1, b.y1, b.x2, b.y2] for b in tracks], dtype=np.float64)[:, None, :]
    b = np.array([[d.x1, d.y1, d.x2, d.y2] for d in detections], dtype=np.float64)[None, :, :]
    width = np.clip(np.minimum(a[..., 2], b[..., 2]) - np.maximum(a[..., 0], b[..., 0]), 0, None)
    height = np.clip(np.minimum(a[..., 3], b[..., 3]) - np.maximum(a[..., 1], b[..., 1]), 0, None)
    overlap = width * height
    area_a = (a[..., 2] - a[..., 0]) * (a[..., 3] - a[..., 1])
    area_b = (b[..., 2] - b[..., 0]) * (b[..., 3] - b[..., 1])
    union = area_a + area_b - overlap
    result: AnyArray = np.where(union > 0, overlap / np.where(union > 0, union, 1), 0.0)
    return result


@dataclass(frozen=True, slots=True)
class Assignment:
    matches: list[tuple[int, int]]  # (track index, detection index)
    unmatched_tracks: list[int]
    unmatched_detections: list[int]


def assign(overlaps: AnyArray, min_iou: float) -> Assignment:
    """The one-to-one pairing with the largest total IoU, then drop pairs below ``min_iou`` (the gate).

    Greedy matching takes the best pair first and can leave a worse total; the Hungarian algorithm finds the
    pairing that is best overall, which matters when two people walk close together.
    """
    tracks, detections = overlaps.shape
    if tracks == 0 or detections == 0:
        return Assignment([], list(range(tracks)), list(range(detections)))
    rows, cols = linear_sum_assignment(-overlaps)
    matches = [
        (int(r), int(c)) for r, c in zip(rows, cols, strict=True) if overlaps[r, c] >= min_iou and overlaps[r, c] > 0
    ]
    used_tracks = {r for r, _ in matches}
    used_detections = {c for _, c in matches}
    return Assignment(
        sorted(matches),
        [i for i in range(tracks) if i not in used_tracks],
        [j for j in range(detections) if j not in used_detections],
    )
