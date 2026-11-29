"""Restart/replay experiment: interrupt a run at several frames, resume, and compare with an uninterrupted run.

Two resume protocols are measured on purpose:
* ``replayFromStart``: re-run from frame 0 with a deterministic pipeline; events carry stable keys, so re-inserting
  one is a no-op. This is what the recorded-file runner uses.
* ``rewindWindow``: start a fresh pipeline shortly before the checkpoint and discard events emitted before it. This
  is the only option for a live camera, and it is measured to show that it is NOT exact.
"""

from typing import Any

from footfall.evaluation.events import EventRecord
from footfall.evaluation.metrics import match_events
from footfall.evaluation.runner import TOLERANCE_SECONDS
from footfall.evaluation.truthfile import TruthData
from footfall.service.config import CountingConfig
from footfall.service.pipeline import CountingPipeline, PipelineEvent
from footfall.service.resume import rewind_start
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.types import VideoFrame

CHECKPOINT_FRACTIONS = (0.15, 0.3, 0.45, 0.6, 0.75, 0.9)
EventKey = tuple[int, int, str]


def _run(
    frames: list[VideoFrame], config: CountingConfig, fps: float, *, start: int, end: int, accept_from: int
) -> list[PipelineEvent]:
    height, width = frames[0].image.shape[:2]
    pipeline = CountingPipeline(
        config, (width, height), fps, detector=MotionDetector(MotionConfig()), accept_from_frame=accept_from
    )
    for frame in frames[start:end]:
        pipeline.process(frame)
    return pipeline.events


def _keys(events: list[PipelineEvent]) -> set[EventKey]:
    return {(e.frame_index, e.track_id, e.direction.value) for e in events}


def _records(events: list[PipelineEvent]) -> list[EventRecord]:
    return [EventRecord(e.frame_index, e.direction) for e in events]


def restart_experiment(frames: list[VideoFrame], truth: TruthData, config: CountingConfig) -> dict[str, Any]:
    reference = _run(frames, config, truth.fps, start=0, end=len(frames), accept_from=0)
    tolerance = round(TOLERANCE_SECONDS * truth.fps)
    outcomes = []
    for fraction in CHECKPOINT_FRACTIONS:
        checkpoint = int(len(frames) * fraction)
        before = _run(frames, config, truth.fps, start=0, end=checkpoint, accept_from=0)
        replayed = _run(frames, config, truth.fps, start=0, end=len(frames), accept_from=0)
        start = rewind_start(config, truth.fps, checkpoint, MotionConfig().warmup_frames)
        window = _run(frames, config, truth.fps, start=start, end=len(frames), accept_from=checkpoint)
        compared = match_events(_records(reference), _records(before) + _records(window), tolerance)
        outcomes.append(
            {
                "checkpoint": checkpoint,
                "replayFromStart": {
                    "identical": _keys(before) | _keys(replayed) == _keys(reference),
                    "events": len(_keys(before) | _keys(replayed)),
                },
                "rewindWindow": {
                    "identical": compared.false_positives == 0 and compared.false_negatives == 0,
                    "doubleCounted": compared.false_positives,
                    "lost": compared.false_negatives,
                },
            }
        )
    return {"referenceEvents": len(reference), "checkpoints": outcomes}
