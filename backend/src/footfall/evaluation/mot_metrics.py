"""Tracking accuracy against MOT17 ground truth with py-motmetrics (MIT licence).

MOTA = 1 - (misses + false positives + ID switches) / ground-truth boxes: one number for "how many mistakes".
IDF1 = how much of each person's time was given the *right* ID: it punishes a track that changes identity much
more than MOTA does, and identity changes are what double-count people at a doorway.

Protocol (an approximation of the official MOTChallenge one): only considered pedestrians count; a predicted box that
overlaps a distractor (static person, reflection, person on a vehicle) by IoU >= 0.5 is removed before matching;
a prediction matches a person when IoU >= 0.5. Only frames the tracker processed are scored.
"""

from dataclasses import dataclass

import numpy as np

from footfall.evaluation.mot17 import DISTRACTOR_CLASSES, GtBox
from footfall.vision.association import assign, iou_matrix
from footfall.vision.types import Box, Track

MATCH_IOU = 0.5


@dataclass(frozen=True, slots=True)
class MotScores:
    mota: float
    idf1: float
    id_switches: int
    false_positives: int
    misses: int
    truth_boxes: int


def _without_distractors(tracks: list[Track], distractors: list[Box]) -> list[Track]:
    if not tracks or not distractors:
        return tracks
    overlap = iou_matrix([t.box for t in tracks], distractors)
    hidden = {ti for ti, _ in assign(overlap, MATCH_IOU).matches}
    return [t for i, t in enumerate(tracks) if i not in hidden]


def mot_scores(truth: list[GtBox], frames: list[int], tracks: list[list[Track]]) -> MotScores:
    """Score per-frame tracker output (``tracks[k]`` belongs to frame ``frames[k]``)."""
    import motmetrics as mm  # type: ignore[import-untyped]  # evaluation-only dependency

    people: dict[int, list[GtBox]] = {}
    ignore: dict[int, list[Box]] = {}
    for item in truth:
        if item.is_pedestrian:
            people.setdefault(item.frame, []).append(item)
        elif item.category in DISTRACTOR_CLASSES:
            ignore.setdefault(item.frame, []).append(item.box)
    accumulator = mm.MOTAccumulator(auto_id=True)
    for frame, found in zip(frames, tracks, strict=True):
        gt = people.get(frame, [])
        kept = _without_distractors(found, ignore.get(frame, []))
        overlap = iou_matrix([g.box for g in gt], [t.box for t in kept])
        distances = np.where(overlap >= MATCH_IOU, 1.0 - overlap, np.nan)
        accumulator.update([g.track_id for g in gt], [t.track_id for t in kept], distances)
    summary = mm.metrics.create().compute(
        accumulator, metrics=["mota", "idf1", "num_switches", "num_false_positives", "num_misses", "num_objects"]
    )
    row = summary.iloc[0]
    return MotScores(
        mota=float(row["mota"]),
        idf1=float(row["idf1"]),
        id_switches=int(row["num_switches"]),
        false_positives=int(row["num_false_positives"]),
        misses=int(row["num_misses"]),
        truth_boxes=int(row["num_objects"]),
    )
