"""Choosing a detector: new runs get the current versions, old runs are replayed with the detector that made them."""

from pathlib import Path

import numpy as np
import pytest

from footfall.service.detectors import DetectorSettings, build_detector, has_scores, model_version
from footfall.version import (
    LEGACY_MOTION_MODEL_VERSION,
    LEGACY_YOLOX_MODEL_VERSION,
    MOTION_MODEL_VERSION,
    REVISED_MOTION_MODEL_VERSION,
    YOLOX_MODEL_VERSION,
)
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.types import VideoFrame
from footfall.vision.yolox import ModelError

SETTINGS = DetectorSettings(model_path=Path("missing.onnx"))


def test_new_runs_record_the_current_detector_versions() -> None:
    assert model_version("yolox") == YOLOX_MODEL_VERSION
    assert model_version("motion") == MOTION_MODEL_VERSION
    with pytest.raises(ValueError, match="unknown detector"):
        model_version("magic")


def test_only_the_pretrained_detector_has_scores() -> None:
    assert has_scores(YOLOX_MODEL_VERSION)
    assert has_scores(LEGACY_YOLOX_MODEL_VERSION)
    assert not has_scores(MOTION_MODEL_VERSION)
    assert not has_scores(REVISED_MOTION_MODEL_VERSION)


@pytest.mark.parametrize("version", [MOTION_MODEL_VERSION, REVISED_MOTION_MODEL_VERSION, LEGACY_MOTION_MODEL_VERSION])
def test_every_stored_motion_version_can_be_rebuilt(version: str) -> None:
    assert isinstance(build_detector(version, SETTINGS), MotionDetector)


def test_a_missing_model_fails_with_a_model_error_and_unknown_versions_are_refused() -> None:
    with pytest.raises(ModelError):
        build_detector(YOLOX_MODEL_VERSION, SETTINGS)
    with pytest.raises(ValueError, match="unknown detector version"):
        build_detector("motion-mog2-v9", SETTINGS)


def walker_frames() -> list[VideoFrame]:
    frames = []
    for index in range(30):
        image = np.full((120, 160, 3), 90, np.uint8)
        x = 10 + 4 * index
        image[30:100, x : x + 20] = 230
        frames.append(VideoFrame(index, image, index / 10))
    return frames


@pytest.mark.parametrize(("config", "scored"), [(MotionConfig(), False), (MotionConfig(fill_confidence=True), True)])
def test_background_subtraction_has_no_score_unless_replaying_an_old_run(config: MotionConfig, scored: bool) -> None:
    detector = MotionDetector(config)
    found = [d for frame in walker_frames() for d in detector.detect(frame).detections]
    assert found
    if scored:
        assert all(0.5 <= d.confidence <= 1.0 for d in found)
    else:
        assert {d.confidence for d in found} == {1.0}
