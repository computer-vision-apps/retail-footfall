"""End to end on a small synthetic clip: render -> encode -> decode -> count -> score against truth."""

from pathlib import Path

import pytest

from footfall.evaluation.runner import DetectionCache, build_cache, count_with_cache, evaluate, load_frames
from footfall.evaluation.truthfile import load_truth
from footfall.service.config import CountingConfig, LineConfig
from footfall.synthetic.generate import write_scene
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, Actor, SceneSpec, Waypoint
from footfall.vision.motion import MotionConfig, MotionDetector

CONFIG = CountingConfig(line=LineConfig(DOOR_A.x, DOOR_A.y, DOOR_B.x, DOOR_B.y, DOOR_ENTRY_SIDE))


@pytest.fixture(scope="module")
def clip(tmp_path_factory: pytest.TempPathFactory) -> Path:
    walker_in = Actor(1, (Waypoint(-0.14, 0.78, 15), Waypoint(1.14, 0.78, 100)), palette=2)
    walker_out = Actor(2, (Waypoint(1.14, 0.84, 110), Waypoint(-0.14, 0.84, 195)), palette=5)
    scene = SceneSpec("run", "run", 12, 215, 77, (walker_in, walker_out), expected_in=1, expected_out=1)
    directory = tmp_path_factory.mktemp("clip")
    write_scene(scene, directory)
    return directory


def test_a_known_clip_is_counted_and_scored_against_its_truth(clip: Path) -> None:
    truth = load_truth(clip / "run.truth.json")
    frames = load_frames(clip / "run.mp4")
    cache = build_cache(MotionDetector(MotionConfig()), frames)
    result = evaluate(truth, frames, cache, CONFIG)
    assert result["truth"] == {"in": 1, "out": 1}
    assert result["predicted"] == {"in": 1, "out": 1}
    assert result["missedCrossings"] == 0
    assert result["falsePositives"] == 0
    assert result["directionSwaps"] == 0
    assert result["detectorRecall"] > 0.8
    assert result["idSwitches"] == 0


def test_counting_variants_reuse_one_detection_pass(clip: Path) -> None:
    frames = load_frames(clip / "run.mp4")
    cache = build_cache(MotionDetector(MotionConfig()), frames)
    foot = count_with_cache(CONFIG, frames, cache, 12.0)
    centre = count_with_cache(CountingConfig(line=CONFIG.line, anchor="center"), frames, cache, 12.0)
    assert len(foot.pipeline.events) == len(centre.pipeline.events) == 2
    assert [e.frame_index for e in foot.pipeline.events] != [e.frame_index for e in centre.pipeline.events]


def test_stride_only_scores_the_frames_it_processed(clip: Path) -> None:
    frames = load_frames(clip / "run.mp4")
    cache = build_cache(MotionDetector(MotionConfig()), frames, stride=2)
    run = count_with_cache(CountingConfig(line=CONFIG.line, stride=2), frames, cache, 12.0)
    assert run.processed == list(range(0, 215, 2))
    assert len(run.detections) == len(run.processed)


def test_load_frames_can_downscale(clip: Path) -> None:
    (first, *_) = load_frames(clip / "run.mp4", max_width=320)
    assert first.image.shape[1] == 320


def test_latency_summary_fields_are_present_and_positive(clip: Path) -> None:
    truth = load_truth(clip / "run.truth.json")
    frames = load_frames(clip / "run.mp4")
    cache: DetectionCache = build_cache(MotionDetector(MotionConfig()), frames)
    result = evaluate(truth, frames, cache, CONFIG)
    assert 0 < result["detectMsP50"] <= result["detectMsP95"]
    assert result["totalMsP95"] >= result["totalMsP50"] > 0
    assert result["rssMb"] > 0
