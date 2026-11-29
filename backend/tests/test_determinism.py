"""Exactly-once replay of a recorded file depends on the pipeline being deterministic. Prove it, don't assume."""

from footfall.service.config import CountingConfig, LineConfig
from footfall.service.pipeline import CountingPipeline, PipelineEvent
from footfall.synthetic.render import SceneRenderer
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, Actor, SceneSpec, Waypoint
from footfall.vision.types import VideoFrame

CONFIG = CountingConfig(line=LineConfig(DOOR_A.x, DOOR_A.y, DOOR_B.x, DOOR_B.y, DOOR_ENTRY_SIDE))


def scene() -> SceneSpec:
    a = Actor(1, (Waypoint(-0.14, 0.78, 15), Waypoint(1.14, 0.78, 100)), palette=2)
    b = Actor(2, (Waypoint(1.14, 0.84, 60), Waypoint(-0.14, 0.84, 150)), palette=5)
    return SceneSpec("d", "d", 12, 170, 3, (a, b))


def run_pipeline(frames: list[VideoFrame]) -> list[PipelineEvent]:
    pipeline = CountingPipeline(CONFIG, (640, 360), 12.0)
    for frame in frames:
        pipeline.process(frame)
    return pipeline.events


# Scenario [REL-02] (docs/test-scenarios.md)
def test_two_runs_over_the_same_frames_give_identical_events_and_track_ids() -> None:
    renderer = SceneRenderer(scene())
    frames = [VideoFrame(i, renderer.frame(i), i / 12) for i in range(170)]
    first, second = run_pipeline(frames), run_pipeline(frames)
    assert len(first) == 2
    assert first == second
