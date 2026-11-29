"""The pipeline wires detect -> track -> crossing and reports what it could not use, never a silent zero."""

import pytest

from footfall.domain.crossing import Direction
from footfall.domain.geometry import EntrySide, OrientedLine, Point
from footfall.service.config import CountingConfig, LineConfig
from footfall.service.pipeline import CountingPipeline, entry_arrow_points
from footfall.synthetic.render import SceneRenderer
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, Actor, SceneSpec, Waypoint
from footfall.vision.types import VideoFrame


def door_config(**overrides: object) -> CountingConfig:
    line = LineConfig(DOOR_A.x, DOOR_A.y, DOOR_B.x, DOOR_B.y, DOOR_ENTRY_SIDE)
    return CountingConfig(line=line, **overrides)  # type: ignore[arg-type]


def crossing_scene(entering: bool = True, frames: int = 130, **kwargs: object) -> SceneSpec:
    x0, x1 = (-0.14, 1.14) if entering else (1.14, -0.14)
    actor = Actor(1, (Waypoint(x0, 0.8, 15), Waypoint(x1, 0.8, frames - 10)), palette=4)
    return SceneSpec(scene_id="p", title="p", fps=12, frames=frames, seed=9, actors=(actor,), **kwargs)  # type: ignore[arg-type]


def run(scene: SceneSpec, config: CountingConfig | None = None) -> CountingPipeline:
    renderer = SceneRenderer(scene)
    pipeline = CountingPipeline(config or door_config(), (scene.width, scene.height), float(scene.fps))
    for index in range(scene.frames):
        pipeline.process(VideoFrame(index, renderer.frame(index), index / scene.fps))
    return pipeline


def test_one_person_walking_in_is_counted_as_one_entry() -> None:
    pipeline = run(crossing_scene(entering=True))
    assert [e.direction for e in pipeline.events] == [Direction.IN]
    assert pipeline.entered == 1
    assert pipeline.exited == 0


def test_one_person_walking_out_is_counted_as_one_exit() -> None:
    pipeline = run(crossing_scene(entering=False))
    assert [e.direction for e in pipeline.events] == [Direction.OUT]


def test_an_empty_scene_counts_nothing_but_is_still_healthy() -> None:
    pipeline = run(SceneSpec("e", "e", 12, 60, 1, ()))
    assert pipeline.entered == pipeline.exited == 0
    assert pipeline.stats().unusable_frames == 0


def test_event_carries_the_frame_and_media_time_of_the_crossing() -> None:
    pipeline = run(crossing_scene())
    (event,) = pipeline.events
    assert 40 <= event.frame_index <= 90
    assert event.media_seconds == pytest.approx(event.frame_index / 12)


def test_unusable_frames_are_reported_and_not_treated_as_zero_traffic() -> None:
    pipeline = run(crossing_scene(obstruction=(40, 120)))
    stats = pipeline.stats()
    assert stats.unusable_frames == 80
    assert stats.status == "degraded"
    assert pipeline.entered == 0  # the crossing happened under the obstruction and is not invented


def test_stride_skips_frames_but_keeps_original_frame_indexes() -> None:
    pipeline = run(crossing_scene(), door_config(stride=2))
    assert pipeline.stats().frames_processed == 65
    (event,) = pipeline.events
    assert event.frame_index % 2 == 0


def test_the_anchor_setting_changes_which_point_crosses() -> None:
    foot = run(crossing_scene(), door_config(anchor="foot")).events[0].frame_index
    centre = run(crossing_scene(), door_config(anchor="center")).events[0].frame_index
    assert foot != centre


def test_downscale_keeps_a_working_count() -> None:
    scene = crossing_scene()
    renderer = SceneRenderer(scene)
    pipeline = CountingPipeline(door_config(max_width=320), (320, 180), 12.0)
    import cv2

    for index in range(scene.frames):
        small = cv2.resize(renderer.frame(index), (320, 180))
        pipeline.process(VideoFrame(index, small, index / 12))
    assert pipeline.entered == 1


def test_per_frame_observers_see_detections_and_tracks() -> None:
    seen: list[int] = []
    scene = crossing_scene()
    renderer = SceneRenderer(scene)
    pipeline = CountingPipeline(door_config(), (scene.width, scene.height), 12.0)
    pipeline.on_frame = lambda result: seen.append(len(result.tracks))
    for index in range(scene.frames):
        pipeline.process(VideoFrame(index, renderer.frame(index), index / 12))
    assert max(seen) == 1


def test_annotated_preview_is_a_jpeg_of_the_frame_size() -> None:
    import cv2
    import numpy as np

    scene = crossing_scene()
    renderer = SceneRenderer(scene)
    pipeline = CountingPipeline(door_config(), (scene.width, scene.height), 12.0)
    result = pipeline.process(VideoFrame(40, renderer.frame(40), 40 / 12))
    jpeg = pipeline.render_preview(renderer.frame(40), result)
    decoded = cv2.imdecode(np.frombuffer(jpeg, np.uint8), cv2.IMREAD_COLOR)
    assert decoded.shape == (scene.height, scene.width, 3)


def test_the_in_arrow_points_into_the_store_not_out_of_it() -> None:
    line = OrientedLine.from_normalized(DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, (640, 360))
    start, tip = entry_arrow_points(line, 40)
    assert line.signed_distance(Point(*tip)) > line.signed_distance(Point(*start))
    assert line.signed_distance(Point(*tip)) == pytest.approx(40, abs=1.0)
    assert tip[0] > start[0]  # on this scene the store is on the right of the screen


def test_reset_for_restart_invalidates_tracks_but_keeps_counts() -> None:
    scene = crossing_scene()
    renderer = SceneRenderer(scene)
    pipeline = CountingPipeline(door_config(), (scene.width, scene.height), 12.0)
    for index in range(70):
        pipeline.process(VideoFrame(index, renderer.frame(index), index / 12))
    before = pipeline.entered
    pipeline.reset_for_restart()
    assert pipeline.entered == before
    assert pipeline.engine_active_tracks == 0


def test_replay_window_discards_events_emitted_before_the_checkpoint() -> None:
    scene = crossing_scene()
    renderer = SceneRenderer(scene)
    full = run(scene)
    (event,) = full.events
    pipeline = CountingPipeline(
        door_config(), (scene.width, scene.height), 12.0, accept_from_frame=event.frame_index + 30
    )
    for index in range(scene.frames):
        pipeline.process(VideoFrame(index, renderer.frame(index), index / 12))
    assert pipeline.events == []
    assert pipeline.stats().replay_discarded >= 1


def test_invalid_line_is_rejected_by_the_config() -> None:
    with pytest.raises(ValueError, match=r"short|distinct|inside"):
        CountingConfig(line=LineConfig(0.5, 0.5, 0.5, 0.5, EntrySide.LEFT))


@pytest.mark.parametrize("kwargs", [{"stride": 0}, {"anchor": "head"}, {"band_fraction": 0.9}, {"max_width": 8}])
def test_invalid_pipeline_settings_are_rejected(kwargs: dict[str, object]) -> None:
    with pytest.raises(ValueError, match=r"invalid|anchor|stride|band|width"):
        door_config(**kwargs)
