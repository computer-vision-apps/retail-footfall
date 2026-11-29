"""Runs the counting pipeline over a decoded clip and scores it against ground truth.

Detector output is cached once per clip so tracker and crossing settings can be swept without repeating the
expensive detection step. The cached latency is added back so reported timings stay honest.
"""

import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psutil

from footfall.evaluation.events import EventRecord
from footfall.evaluation.metrics import (
    count_errors,
    detection_metrics,
    match_events,
    occupancy_drift,
    tracking_metrics,
)
from footfall.evaluation.truthfile import TruthData
from footfall.service.config import CountingConfig
from footfall.service.pipeline import CountingPipeline
from footfall.vision.decode import VideoLimits, iter_frames
from footfall.vision.detector import Detector
from footfall.vision.types import Detection, FrameDetections, Track, VideoFrame

LIMITS = VideoLimits(
    max_bytes=200_000_000, max_width=1920, max_height=1080, max_frames=20_000, max_duration_s=1800, max_fps=120
)
TOLERANCE_SECONDS = 1.5
OCCUPANCY_INTERVAL_SECONDS = 5.0


class ReplayDetector:
    """Serves cached detections by frame index, so counting variants reuse one detection pass."""

    name = "replay"

    def __init__(self, cache: "DetectionCache") -> None:
        self._cache = cache

    def detect(self, frame: VideoFrame) -> FrameDetections:
        return self._cache.results[frame.index]

    def reset(self) -> None:
        """Cached results do not depend on any state."""


@dataclass
class DetectionCache:
    detector_name: str
    results: dict[int, FrameDetections] = field(default_factory=dict)
    latency_ms: list[float] = field(default_factory=list)


@dataclass
class RunOutput:
    pipeline: CountingPipeline
    processed: list[int]
    detections: list[list[Detection]]
    tracks: list[list[Track]]
    wall_seconds: float


def load_frames(path: Path, max_width: int | None = None) -> list[VideoFrame]:
    return list(iter_frames(path, LIMITS, max_width=max_width))


def build_cache(detector: Detector, frames: list[VideoFrame], stride: int = 1) -> DetectionCache:
    cache = DetectionCache(detector.name)
    for frame in frames:
        if frame.index % stride:
            continue
        started = time.perf_counter()
        cache.results[frame.index] = detector.detect(frame)
        cache.latency_ms.append((time.perf_counter() - started) * 1000)
    return cache


def count_with_cache(config: CountingConfig, frames: list[VideoFrame], cache: DetectionCache, fps: float) -> RunOutput:
    height, width = frames[0].image.shape[:2]
    pipeline = CountingPipeline(config, (width, height), fps, detector=ReplayDetector(cache))
    processed: list[int] = []
    detections: list[list[Detection]] = []
    tracks: list[list[Track]] = []
    started = time.perf_counter()
    for frame in frames:
        result = pipeline.process(frame)
        if result.skipped:
            continue
        processed.append(frame.index)
        detections.append(result.detections)
        tracks.append(result.tracks)
    return RunOutput(pipeline, processed, detections, tracks, time.perf_counter() - started)


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(int(fraction * len(ordered)), len(ordered) - 1)] if ordered else 0.0


def score_run(truth: TruthData, run: RunOutput, cache: DetectionCache) -> dict[str, Any]:
    predicted = [EventRecord(e.frame_index, e.direction) for e in run.pipeline.events]
    tolerance = round(TOLERANCE_SECONDS * truth.fps)
    matched = match_events(truth.events, predicted, tolerance)
    errors = count_errors(truth.events, predicted)
    drift = occupancy_drift(
        truth.events, predicted, fps=truth.fps, frames=truth.frames, interval_s=OCCUPANCY_INTERVAL_SECONDS
    )
    truth_boxes = [truth.boxes[i] for i in run.processed]
    detection = detection_metrics(truth_boxes, run.detections)
    tracking = tracking_metrics(truth_boxes, run.tracks)
    stats = run.pipeline.stats()
    per_frame = [d + t for d, t in zip(cache.latency_ms, [stats.latency_p50_ms] * len(cache.latency_ms), strict=False)]
    return {
        "truth": {"in": errors.entry_truth, "out": errors.exit_truth},
        "predicted": {"in": errors.entry_predicted, "out": errors.exit_predicted},
        "entryAbsError": errors.entry_absolute_error,
        "exitAbsError": errors.exit_absolute_error,
        "entryPercentError": errors.entry_percent_error,
        "exitPercentError": errors.exit_percent_error,
        "matchedEvents": matched.true_positives,
        "falsePositives": matched.false_positives,
        "missedCrossings": matched.false_negatives,
        "directionSwaps": matched.direction_swaps,
        "occupancyDriftMax": drift.max_abs,
        "occupancyDriftFinal": drift.final_signed,
        "detectorPrecision": detection.precision,
        "detectorRecall": detection.recall,
        "idSwitches": tracking.id_switches,
        "fragments": tracking.fragments,
        "unusableFrames": stats.unusable_frames,
        "framesProcessed": stats.frames_processed,
        "suppressedDuplicates": stats.suppressed_duplicates,
        "unqualifiedPending": stats.unqualified_pending,
        "detectMsP50": _percentile(cache.latency_ms, 0.5),
        "detectMsP95": _percentile(cache.latency_ms, 0.95),
        "countMsP50": stats.latency_p50_ms,
        "totalMsP50": _percentile(per_frame, 0.5),
        "totalMsP95": _percentile(per_frame, 0.95),
        "rssMb": psutil.Process().memory_info().rss / 1_000_000,
    }


def evaluate(
    truth: TruthData, frames: list[VideoFrame], cache: DetectionCache, config: CountingConfig
) -> dict[str, Any]:
    return score_run(truth, count_with_cache(config, frames, cache, truth.fps), cache)
