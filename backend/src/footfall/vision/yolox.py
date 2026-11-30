"""Pretrained person detector: YOLOX-s (Apache-2.0) from the OpenCV Zoo, run with onnxruntime on the CPU.

The weights are an ONNX file, a data-only format, and are refused unless their SHA-256 matches the pinned value.
Source: https://huggingface.co/opencv/object_detection_yolox (object_detection_yolox_2022nov.onnx, 35,858,002 bytes).

Two thresholds decide what is reported. ``score_threshold`` drops boxes the network is unsure about (score =
objectness x person-class probability). ``nms_threshold`` is the overlap (IoU) above which two boxes are treated
as the same person and only the higher-scoring one is kept.
"""

import hashlib
from collections.abc import Callable
from functools import cache
from pathlib import Path
from typing import Protocol, cast

import cv2
import numpy as np

from footfall.vision.types import AnyArray, Box, Detection, FrameDetections, Image, VideoFrame

MODEL_SHA256 = "c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063"
MODEL_URL = "https://huggingface.co/opencv/object_detection_yolox/resolve/main/object_detection_yolox_2022nov.onnx"
MODEL_VERSION = "yolox-s-2022nov-ort"
INPUT_SIZE = 640  # the exported graph has a fixed 640 x 640 input
_STRIDES = (8, 16, 32)
PAD_VALUE = 114
_PERSON_CLASS = 0
_CLASS_OFFSET = 5


class ModelError(RuntimeError):
    """The model file is missing or is not the pinned one."""


class InferenceSession(Protocol):
    """The part of ``onnxruntime.InferenceSession`` the detector uses."""

    def run(self, output_names: list[str] | None, inputs: dict[str, AnyArray]) -> list[AnyArray]: ...


def verify_model(path: Path) -> None:
    if not path.is_file():
        raise ModelError("model file not found")
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != MODEL_SHA256:
        raise ModelError("model file hash does not match the pinned value")


def open_session(path: Path, threads: int) -> InferenceSession:
    """An onnxruntime CPU session for the pinned weights; any other file is refused before it is parsed.

    onnxruntime is imported here, not at the top, so the rest of the app starts without loading it.
    """
    verify_model(path)
    import onnxruntime  # type: ignore[import-untyped]

    onnxruntime.disable_telemetry_events()  # this app sends nothing anywhere; onnxruntime must not either

    options = onnxruntime.SessionOptions()
    options.intra_op_num_threads = threads
    options.inter_op_num_threads = 1
    session = onnxruntime.InferenceSession(str(path), options, providers=["CPUExecutionProvider"])
    return cast(InferenceSession, session)


def letterbox(image: Image, size: int = INPUT_SIZE) -> tuple[Image, float]:
    """Resize to fit a ``size`` square without distortion and pad the rest with grey, top-left aligned.

    Returns the padded image and the scale factor; dividing a box by the factor maps it back to the frame.
    Stretching instead would make people look thinner or wider than the network was trained on.
    """
    height, width = image.shape[:2]
    ratio = min(size / height, size / width)
    resized = cv2.resize(image, (max(round(width * ratio), 1), max(round(height * ratio), 1)))
    canvas = np.full((size, size, 3), PAD_VALUE, np.uint8)
    canvas[: resized.shape[0], : resized.shape[1]] = resized
    return cast(Image, canvas), ratio


@cache
def grid_and_strides(size: int) -> tuple[AnyArray, AnyArray]:
    grids, strides = [], []
    for stride in _STRIDES:
        cells = size // stride
        x, y = np.meshgrid(np.arange(cells), np.arange(cells))
        grids.append(np.stack((x, y), 2).reshape(1, -1, 2))
        strides.append(np.full((1, cells * cells, 1), stride))
    return np.concatenate(grids, 1).astype(np.float32), np.concatenate(strides, 1).astype(np.float32)


def decode_yolox(
    output: AnyArray, ratio: float, *, score_threshold: float, nms_threshold: float, size: int
) -> list[Detection]:
    """Turn the raw (1, N, 85) output into person boxes in original-frame pixels."""
    grid, strides = grid_and_strides(size)
    rows = output[0].astype(np.float32)
    centre = (rows[:, :2] + grid[0]) * strides[0]
    extent = np.exp(rows[:, 2:4]) * strides[0]
    scores = rows[:, 4] * rows[:, _CLASS_OFFSET + _PERSON_CLASS]
    best_other = rows[:, _CLASS_OFFSET:].argmax(axis=1) != _PERSON_CLASS
    keep = (scores >= score_threshold) & ~best_other
    if not keep.any():
        return []
    boxes = np.concatenate([centre[keep] - extent[keep] / 2, extent[keep]], axis=1) / ratio  # x, y, w, h
    kept_scores = scores[keep]
    chosen = cv2.dnn.NMSBoxes(boxes.tolist(), kept_scores.tolist(), score_threshold, nms_threshold)
    return [
        Detection(Box(float(b[0]), float(b[1]), float(b[0] + b[2]), float(b[1] + b[3])), float(kept_scores[i]))
        for i in np.array(chosen).reshape(-1)
        for b in [boxes[i]]
    ]


def _clip(detection: Detection, width: int, height: int) -> Detection:
    b = detection.box
    box = Box(max(b.x1, 0.0), max(b.y1, 0.0), min(b.x2, float(width)), min(b.y2, float(height)))
    return Detection(box, detection.confidence)


class YoloxDetector:
    name = "yolox"

    def __init__(
        self,
        model_path: Path,
        *,
        score_threshold: float = 0.3,
        nms_threshold: float = 0.45,
        threads: int = 4,
        session_factory: Callable[[Path, int], InferenceSession] = open_session,
    ) -> None:
        if not (0.0 < score_threshold < 1.0 and 0.0 < nms_threshold <= 1.0 and threads >= 1):
            raise ValueError("invalid detector configuration")
        self._session = session_factory(model_path, threads)
        self.score_threshold = score_threshold
        self.nms_threshold = nms_threshold

    def reset(self) -> None:
        """The network keeps no per-stream state."""

    def detect(self, frame: VideoFrame) -> FrameDetections:
        height, width = frame.image.shape[:2]
        canvas, ratio = letterbox(frame.image)
        # This export takes BGR pixel values 0..255 in NCHW order, with no mean/std normalisation.
        blob = np.ascontiguousarray(canvas.transpose(2, 0, 1)[np.newaxis], dtype=np.float32)
        output = self._session.run(None, {"images": blob})[0]
        found = decode_yolox(
            output, ratio, score_threshold=self.score_threshold, nms_threshold=self.nms_threshold, size=INPUT_SIZE
        )
        clipped = [_clip(d, width, height) for d in found]
        return FrameDetections([d for d in clipped if d.box.area > 0])
