"""The pretrained detector adapter: pure decoding is tested synthetically, the real model only if present."""

import hashlib
from pathlib import Path

import numpy as np
import pytest

from footfall.vision.types import VideoFrame
from footfall.vision.yolox import (
    MODEL_SHA256,
    PAD_VALUE,
    ModelError,
    YoloxDetector,
    decode_yolox,
    grid_and_strides,
    letterbox,
    open_session,
    verify_model,
)

MODEL = Path(__file__).resolve().parents[2] / "models" / "object_detection_yolox_2022nov.onnx"


def raw_output(*cells: tuple[int, float, float, float, float, float, int]) -> np.ndarray:
    """Build a (1, 8400, 85) output. Each cell: (index, dx, dy, log_w, log_h, objectness, class_id)."""
    out = np.zeros((1, 8400, 85), np.float32)
    out[..., 5:] = 0.0
    for index, dx, dy, lw, lh, obj, cls in cells:
        out[0, index, :4] = (dx, dy, lw, lh)
        out[0, index, 4] = obj
        out[0, index, 5 + cls] = 0.95
    return out


def test_grid_covers_all_8400_cells_for_three_strides() -> None:
    grid, strides = grid_and_strides(640)
    assert grid.shape == (1, 8400, 2)
    assert strides.shape == (1, 8400, 1)
    assert sorted({int(s) for s in strides.ravel()}) == [8, 16, 32]


def test_a_person_cell_decodes_to_a_box_in_original_pixels() -> None:
    # cell 0 is the top-left stride-8 cell; centre = (0 + 0.5-ish dx) * 8, size = exp(log) * 8
    out = raw_output((0, 0.0, 0.0, float(np.log(5.0)), float(np.log(10.0)), 0.9, 0))
    (found,) = decode_yolox(out, ratio=1.0, score_threshold=0.3, nms_threshold=0.45, size=640)
    assert found.box.width == pytest.approx(40.0, abs=0.5)
    assert found.box.height == pytest.approx(80.0, abs=0.5)
    assert found.confidence == pytest.approx(0.9 * 0.95, abs=0.01)


def test_the_ratio_maps_boxes_back_to_the_original_frame() -> None:
    out = raw_output((0, 0.0, 0.0, float(np.log(5.0)), float(np.log(10.0)), 0.9, 0))
    (found,) = decode_yolox(out, ratio=0.5, score_threshold=0.3, nms_threshold=0.45, size=640)
    assert found.box.width == pytest.approx(80.0, abs=1.0)


def test_other_classes_are_ignored() -> None:
    out = raw_output((0, 0.0, 0.0, 1.0, 2.0, 0.9, 2))  # class 2 is a car
    assert decode_yolox(out, 1.0, score_threshold=0.3, nms_threshold=0.45, size=640) == []


def test_low_scores_are_dropped() -> None:
    out = raw_output((0, 0.0, 0.0, 1.0, 2.0, 0.2, 0))
    assert decode_yolox(out, 1.0, score_threshold=0.3, nms_threshold=0.45, size=640) == []


def test_overlapping_duplicates_are_merged_by_nms() -> None:
    out = raw_output((0, 0.0, 0.0, 1.5, 2.0, 0.9, 0), (1, -1.0, 0.0, 1.5, 2.0, 0.8, 0))
    assert len(decode_yolox(out, 1.0, score_threshold=0.3, nms_threshold=0.45, size=640)) == 1


def test_a_missing_model_is_a_clear_error(tmp_path: Path) -> None:
    with pytest.raises(ModelError, match="not found"):
        verify_model(tmp_path / "none.onnx")


def test_a_model_with_the_wrong_hash_is_refused(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"not the model")
    assert hashlib.sha256(b"not the model").hexdigest() != MODEL_SHA256
    with pytest.raises(ModelError, match="hash"):
        verify_model(path)


@pytest.mark.skipif(not MODEL.is_file(), reason="model not downloaded: run tools/fetch_model.py")
def test_the_real_model_runs_and_returns_in_frame_boxes() -> None:
    detector = YoloxDetector(MODEL)
    frame = VideoFrame(0, np.full((360, 640, 3), 120, np.uint8), 0.0)
    result = detector.detect(frame)
    assert result.usable is True
    for found in result.detections:
        assert 0 <= found.box.x1 <= found.box.x2 <= 640


def test_letterbox_keeps_the_aspect_ratio_and_pads_with_grey() -> None:
    canvas, ratio = letterbox(np.zeros((360, 640, 3), np.uint8))
    assert canvas.shape == (640, 640, 3)
    assert ratio == pytest.approx(1.0)
    assert int(canvas[359, 0, 0]) == 0
    assert int(canvas[360, 0, 0]) == PAD_VALUE  # below the picture is padding, not stretched picture
    tall, tall_ratio = letterbox(np.zeros((1280, 320, 3), np.uint8))
    assert tall_ratio == pytest.approx(0.5)
    assert int(tall[0, 160, 0]) == PAD_VALUE  # right of the picture


class FakeSession:
    def __init__(self, output: np.ndarray) -> None:
        self.output = output
        self.inputs: list[np.ndarray] = []

    def run(self, _names: list[str] | None, inputs: dict[str, np.ndarray]) -> list[np.ndarray]:
        self.inputs.append(inputs["images"])
        return [self.output]


def test_the_detector_feeds_a_letterboxed_blob_and_clips_boxes_to_the_frame(tmp_path: Path) -> None:
    session = FakeSession(raw_output((0, 0.0, 0.0, float(np.log(5.0)), float(np.log(10.0)), 0.9, 0)))
    detector = YoloxDetector(tmp_path / "unused.onnx", session_factory=lambda _path, _threads: session)
    result = detector.detect(VideoFrame(0, np.zeros((360, 640, 3), np.uint8), 0.0))
    assert session.inputs[0].shape == (1, 3, 640, 640)
    assert session.inputs[0].dtype == np.float32
    (found,) = result.detections
    assert found.box.x1 == pytest.approx(0.0)  # the decoded box starts left of the frame and is clipped
    assert found.confidence == pytest.approx(0.9 * 0.95, abs=0.01)
    detector.reset()


@pytest.mark.parametrize("kwargs", [{"score_threshold": 0.0}, {"nms_threshold": 1.5}, {"threads": 0}])
def test_invalid_detector_settings_are_refused(tmp_path: Path, kwargs: dict[str, float]) -> None:
    with pytest.raises(ValueError, match="invalid"):
        YoloxDetector(tmp_path / "m.onnx", **kwargs)  # type: ignore[arg-type]


def test_the_real_session_factory_refuses_an_unpinned_file(tmp_path: Path) -> None:
    path = tmp_path / "m.onnx"
    path.write_bytes(b"not the model")
    with pytest.raises(ModelError, match="hash"):
        open_session(path, 1)
