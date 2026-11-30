"""A camera attached to this computer, read live. Frames go straight to the counter and are never written to disk.

Only a device index (0-9) is accepted, never a path, URL or stream address. A live run stops after a fixed
maximum duration, so a forgotten run cannot keep the camera on indefinitely.
"""

import time
from collections.abc import Callable, Generator
from dataclasses import dataclass
from typing import Protocol, cast

import cv2

from footfall.vision.decode import DecodeError, scale_to_width
from footfall.vision.types import Image, VideoFrame

MAX_INDEX = 9
DEFAULT_FPS = 15.0
_FPS_RANGE = (1.0, 60.0)  # outside this the driver is guessing; assume DEFAULT_FPS
_MAX_FAILED_READS = 30


class Capture(Protocol):
    def isOpened(self) -> bool: ...

    def read(self) -> tuple[bool, Image | None]: ...

    def get(self, prop: int) -> float: ...

    def release(self) -> None: ...


def _open_device(index: int) -> Capture:
    return cast(Capture, cv2.VideoCapture(index))


# Replaced in tests with a fake device; production always opens a numbered local camera.
open_camera: Callable[[int], Capture] = _open_device


@dataclass(frozen=True, slots=True)
class CameraInfo:
    width: int
    height: int
    fps: float


def _checked(index: int) -> Capture:
    if not 0 <= index <= MAX_INDEX:
        raise DecodeError("camera number must be between 0 and 9")
    capture = open_camera(index)
    if not capture.isOpened():
        capture.release()
        raise DecodeError("no camera with that number")
    return capture


def snapshot(index: int) -> tuple[CameraInfo, Image]:
    """Open the camera, read one frame and close it again."""
    capture = _checked(index)
    try:
        ok, image = capture.read()
        if not ok or image is None:
            raise DecodeError("the camera did not return a picture")
        fps = capture.get(cv2.CAP_PROP_FPS)
        height, width = image.shape[:2]
        trusted = _FPS_RANGE[0] <= fps <= _FPS_RANGE[1]
        return CameraInfo(width, height, fps if trusted else DEFAULT_FPS), image
    finally:
        capture.release()


def iter_camera(
    index: int, *, max_seconds: float, expected_size: tuple[int, int], max_width: int | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Generator[VideoFrame]:  # fmt: skip
    """Frames as they arrive, timed by the clock. Stops at ``max_seconds`` or when the camera stops answering."""
    capture = _checked(index)
    started = clock()
    failures = 0
    frame_index = 0
    try:
        while (elapsed := clock() - started) < max_seconds:
            ok, image = capture.read()
            if not ok or image is None:
                failures += 1
                if failures >= _MAX_FAILED_READS:
                    raise DecodeError("the camera stopped sending pictures")
                continue
            failures = 0
            if (image.shape[1], image.shape[0]) != expected_size:
                raise DecodeError("the camera picture size changed; choose the camera again")
            yield VideoFrame(frame_index, scale_to_width(image, max_width), elapsed)
            frame_index += 1
    finally:
        capture.release()
