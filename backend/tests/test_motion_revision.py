"""Encoded regressions for the detector failures that reached the counter."""

from pathlib import Path

import pytest
from conftest import build_stack

from footfall.evaluation.events import EventRecord
from footfall.evaluation.experiments import BASE
from footfall.evaluation.metrics import match_events
from footfall.evaluation.runner import TOLERANCE_SECONDS, load_frames
from footfall.service.pipeline import CountingPipeline
from footfall.synthetic.generate import generate_all, write_scene
from footfall.synthetic.revision_scenes import development
from footfall.synthetic.scenes import SceneSpec
from footfall.synthetic.truth import truth_events
from footfall.version import (
    ALGORITHM_VERSION,
    LEGACY_ALGORITHM_VERSION,
    LEGACY_MOTION_MODEL_VERSION,
    REVISED_MOTION_MODEL_VERSION,
)
from footfall.vision.motion import MotionConfig, MotionDetector


@pytest.mark.parametrize("scene", development(), ids=lambda scene: scene.scene_id)
def test_encoded_regressions_resolve_noise_and_adjacent_walkers(scene: SceneSpec, tmp_path: Path) -> None:
    frames = load_frames(write_scene(scene, tmp_path))
    revised = CountingPipeline(  # the v0.1 revision, with its renderer-specific pair split
        BASE, (scene.width, scene.height), scene.fps,
        detector=MotionDetector(MotionConfig(pair_split=True, fill_confidence=True)),
    )  # fmt: skip
    legacy = CountingPipeline(
        BASE, (scene.width, scene.height), scene.fps, detector=MotionDetector(MotionConfig(legacy=True))
    )
    for frame in frames:
        legacy.process(frame)
        revised.process(frame)

    truth = [EventRecord(event.frame, event.direction) for event in truth_events(scene)]
    predicted = [EventRecord(event.frame_index, event.direction) for event in revised.events]
    matched = match_events(truth, predicted, round(scene.fps * TOLERANCE_SECONDS))
    assert (matched.false_positives, matched.false_negatives, matched.direction_swaps) == (0, 0, 0)
    assert (revised.entered, revised.exited) == (scene.expected_in, scene.expected_out)
    if scene.actors:
        assert (legacy.entered, legacy.exited) == (1, 0)
        assert len({event.track_id for event in revised.events}) == 2
    else:
        assert legacy.entered + legacy.exited > 0


# Scenario [REL-02] (docs/test-scenarios.md)
@pytest.mark.parametrize(
    ("model", "algorithm", "expected"),
    [(LEGACY_MOTION_MODEL_VERSION, LEGACY_ALGORITHM_VERSION, 1), (REVISED_MOTION_MODEL_VERSION, ALGORITHM_VERSION, 2)],
)
def test_replay_keeps_the_persisted_detector_and_event_identity(
    model: str, algorithm: str, expected: int, tmp_path: Path
) -> None:
    _, scene = development()
    clips = tmp_path / "clips"
    generate_all(clips, scenes=(scene,))
    stack = build_stack(tmp_path, clips)
    source = stack.repo.get_source(stack.source(sample_id=scene.scene_id))
    session = stack.repo.create_session(
        source_id=source.source_id, initial_occupancy=0, model_version=model, line_config_json=source.config_json
    )
    first_frame = 51 if model == LEGACY_MOTION_MODEL_VERSION else 49
    stack.repo.mark_running(session.session_id, frames_total=scene.frames, fps=scene.fps, speed=0)
    stack.repo.insert_event(
        session.session_id, frame_index=first_frame, track_id=1, direction="IN",
        confidence=0.8, media_seconds=first_frame / scene.fps,
    )  # fmt: skip
    before, _ = stack.repo.list_events(session.session_id, limit=10, after=None)
    assert stack.repo.interrupt_running() == 1
    try:
        stack.manager.start(session.session_id)
        assert stack.wait(session.session_id) == "COMPLETED"
    finally:
        stack.manager.shutdown()
    after, _ = stack.repo.list_events(session.session_id, limit=10, after=None)
    assert len(after) == expected
    assert after[0] == before[0]
    assert all(event.algorithm_version == algorithm for event in after)
