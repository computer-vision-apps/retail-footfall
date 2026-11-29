"""The classical baseline: background subtraction + contours. Also where its known weaknesses are pinned."""

import numpy as np
import pytest

from footfall.synthetic.render import SceneRenderer
from footfall.synthetic.scenes import Actor, SceneSpec, Waypoint
from footfall.synthetic.truth import actor_box
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.tracker import iou
from footfall.vision.types import Box, VideoFrame


def scene_with(actors: tuple[Actor, ...], frames: int = 60, **kwargs: object) -> SceneSpec:
    return SceneSpec(scene_id="m", title="m", fps=12, frames=frames, seed=5, actors=actors, **kwargs)  # type: ignore[arg-type]


def feed(detector: MotionDetector, scene: SceneSpec, frames: range) -> list[list[Box]]:
    renderer = SceneRenderer(scene)
    out = []
    for index in frames:
        result = detector.detect(VideoFrame(index, renderer.frame(index), index / scene.fps))
        out.append([d.box for d in result.detections])
    return out


def walker(start: int = 20, end: int = 59) -> Actor:
    return Actor(1, (Waypoint(0.1, 0.8, start), Waypoint(0.9, 0.8, end)), palette=2)


def test_an_empty_scene_produces_no_detections_after_warmup() -> None:
    scene = scene_with(())
    boxes = feed(MotionDetector(MotionConfig()), scene, range(40))
    assert all(frame == [] for frame in boxes[15:])


def test_a_walking_person_is_boxed_where_the_truth_box_is() -> None:
    scene = scene_with((walker(),))
    boxes = feed(MotionDetector(MotionConfig()), scene, range(45))
    truth = actor_box(scene.actors[0], 40, scene)
    assert truth is not None
    best = max((iou(b, Box(*truth)) for b in boxes[40]), default=0.0)
    assert best > 0.5


def test_detection_boxes_are_in_frame_pixels() -> None:
    scene = scene_with((walker(),))
    boxes = feed(MotionDetector(MotionConfig()), scene, range(45))
    for box in boxes[40]:
        assert 0 <= box.x1 < box.x2 <= scene.width
        assert 0 <= box.y1 < box.y2 <= scene.height


def test_tiny_specks_below_the_minimum_area_are_ignored() -> None:
    detector = MotionDetector(MotionConfig(min_area_fraction=0.5))
    boxes = feed(detector, scene_with((walker(),)), range(45))
    assert boxes[40] == []


def sliver_frames(detector: MotionDetector, height: int) -> list[list[Box]]:
    """A static grey scene, then a wide, flat dark blob like the shadow disc under a walker's feet."""
    out = []
    for i in range(30):
        image = np.full((360, 640, 3), 140, np.uint8)
        if i >= 15:
            image[300 : 300 + height, 200:290] = 40
        out.append([d.box for d in detector.detect(VideoFrame(i, image, i / 12)).detections])
    return out


def test_a_flat_sliver_such_as_a_ground_shadow_is_not_a_person() -> None:
    boxes = sliver_frames(MotionDetector(MotionConfig(min_height_fraction=0.15)), height=17)
    assert boxes[20] == []


def test_the_same_blob_is_reported_when_the_height_filter_is_off() -> None:
    boxes = sliver_frames(MotionDetector(MotionConfig(min_height_fraction=0.0)), height=17)
    assert boxes[20] != []


def test_a_person_tall_blob_passes_the_height_filter() -> None:
    boxes = sliver_frames(MotionDetector(MotionConfig(min_height_fraction=0.15)), height=60)
    assert boxes[20] != []


def stacked_frames(detector: MotionDetector) -> list[list[Box]]:
    """One tall silhouette whose torso and legs are separated by a 12 px gap of background-coloured pixels."""
    out = []
    for i in range(30):
        image = np.full((360, 640, 3), 140, np.uint8)
        if i >= 15:
            image[100:180, 300:360] = 40
            image[192:300, 305:355] = 40
        out.append([d.box for d in detector.detect(VideoFrame(i, image, i / 12)).detections])
    return out


def test_a_vertical_gap_inside_one_silhouette_is_bridged_into_one_box() -> None:
    boxes = stacked_frames(MotionDetector(MotionConfig(close_height_fraction=0.08)))
    assert len(boxes[20]) == 1
    assert boxes[20][0].height > 190


def test_without_the_tall_closing_kernel_the_silhouette_splits() -> None:
    boxes = stacked_frames(MotionDetector(MotionConfig(close_height_fraction=0.0)))
    assert len(boxes[20]) == 2


def test_a_dark_obstructed_frame_is_unusable_not_empty() -> None:
    scene = scene_with((), obstruction=(20, 40))
    detector = MotionDetector(MotionConfig())
    renderer = SceneRenderer(scene)
    results = [detector.detect(VideoFrame(i, renderer.frame(i), i / 12)) for i in range(30)]
    assert results[10].usable is True
    assert results[25].usable is False
    assert results[25].reason == "obstructed"
    assert results[25].detections == []


def test_a_global_lighting_jump_is_unusable_instead_of_one_giant_person() -> None:
    scene = scene_with((), lighting=((0, 1.0), (24, 1.0), (25, 0.45)))
    detector = MotionDetector(MotionConfig())
    renderer = SceneRenderer(scene)
    results = [detector.detect(VideoFrame(i, renderer.frame(i), i / 12)) for i in range(32)]
    assert results[25].usable is False
    assert results[25].reason == "global_change"


def test_a_person_who_stops_is_eventually_absorbed_into_the_background() -> None:
    standing = Actor(1, (Waypoint(0.3, 0.8, 15), Waypoint(0.3, 0.8, 140)), palette=1)
    scene = scene_with((standing,), frames=150)
    detector = MotionDetector(MotionConfig(history=40))
    boxes = feed(detector, scene, range(145))
    assert boxes[20] != []
    assert boxes[100] == []  # still standing there, but gone from the foreground: documented weakness
    assert boxes[144] != []  # and once they leave, the absorbed person leaves a "ghost" behind


def test_confidence_is_a_bounded_blob_score() -> None:
    boxes_conf = []
    scene = scene_with((walker(),))
    detector = MotionDetector(MotionConfig())
    renderer = SceneRenderer(scene)
    for i in range(45):
        boxes_conf += [d.confidence for d in detector.detect(VideoFrame(i, renderer.frame(i), i / 12)).detections]
    assert boxes_conf
    assert all(0.0 < c <= 1.0 for c in boxes_conf)


@pytest.mark.parametrize(
    "kwargs",
    [
        {"history": 0},
        {"min_area_fraction": -1.0},
        {"max_foreground_fraction": 0.0},
        {"warmup_frames": -1},
        {"background_ratio": 0.0},
        {"min_height_fraction": 1.5},
        {"close_height_fraction": -0.1},
    ],
)
def test_invalid_config_is_rejected(kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="invalid"):
        MotionConfig(**kwargs)  # type: ignore[arg-type]


def test_reset_discards_the_learned_background() -> None:
    scene = scene_with((walker(),))
    detector = MotionDetector(MotionConfig())
    feed(detector, scene, range(40))
    detector.reset()
    frame = SceneRenderer(scene).frame(41)
    assert detector.detect(VideoFrame(41, frame, 3.4)).detections == []  # warm-up again after a reset
    assert np.asarray(frame).dtype == np.uint8
