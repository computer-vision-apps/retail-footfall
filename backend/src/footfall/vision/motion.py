"""Classical baseline: background subtraction (MOG2) and contours.

Known weaknesses: a person who stops is absorbed into the background, people who overlap merge into one blob, and
a global lighting change fools the model until it re-learns. Frames that cannot be judged are reported as unusable
rather than as empty scenes.

Background subtraction has no notion of how sure it is, so its detections carry no score: their confidence is
fixed at 1.0 and the interface shows "no score". Runs recorded by v0.1 used the blob's fill ratio instead and
a pair split tuned to the synthetic renderer; both are kept only to replay those runs exactly.
"""

from dataclasses import dataclass
from typing import cast

import cv2
import numpy as np

from footfall.vision.types import Box, Detection, FrameDetections, Image, VideoFrame

_FOREGROUND = 200  # MOG2 marks shadows as 127 and definite foreground as 255
_RELEARN_RATE = 0.1
MAX_CLOSE_FRACTION = 0.5  # of frame height
_UPPER_COLUMN_SUPPORT = 0.45
_PAIR_SIZE = 2


@dataclass(frozen=True, slots=True)
class MotionConfig:
    history: int = 300
    var_threshold: float = 32.0
    min_area_fraction: float = 0.003
    max_foreground_fraction: float = 0.30
    warmup_frames: int = 10
    min_mean_brightness: float = 18.0
    close_kernel: int = 9
    # A new colour counts as background once it holds more than (1 - ratio) of the model. MOG2's default of 0.9
    # absorbs a person who stops within a few frames; 0.5 with a fixed learning rate takes ~0.7 * history frames.
    background_ratio: float = 0.5
    # Blobs shorter than this share of the frame height are not people: ground shadows and speckle split off
    # from a walker otherwise become a second track and a duplicate count.
    min_height_fraction: float = 0.15
    # Closing with a tall kernel bridges the vertical gaps inside one silhouette (torso/legs where the clothes
    # match the floor) so a single walker is not reported as two stacked boxes.
    close_height_fraction: float = 0.08
    legacy: bool = False  # reproduce persisted motion-mog2-v1 sessions on restart
    pair_split: bool = False  # reproduce motion-mog2-v2 sessions: split two heads found in one blob
    fill_confidence: bool = False  # reproduce v1/v2 sessions: report the fill ratio as a "confidence"

    def __post_init__(self) -> None:
        valid = (
            self.history >= 1
            and 0 <= self.close_height_fraction <= MAX_CLOSE_FRACTION
            and 0 <= self.min_height_fraction <= 1
            and 0 < self.background_ratio <= 1
            and self.var_threshold > 0
            and self.min_area_fraction >= 0
            and 0 < self.max_foreground_fraction <= 1
            and self.warmup_frames >= 0
            and self.close_kernel >= 1
        )
        if not valid:
            raise ValueError("invalid motion detector configuration")


def _pair_boundary(mask: np.ndarray) -> int | None:
    """Look for exactly two separated, substantial upper silhouettes in a joined component."""
    height, width = mask.shape
    if width < 0.32 * height:
        return None
    crown = mask[: max(2, round(0.16 * height))]
    supported = crown.mean(axis=0) >= _UPPER_COLUMN_SUPPORT
    changes = np.flatnonzero(np.diff(supported, prepend=False, append=False))
    spans = [(int(a), int(b)) for a, b in changes.reshape(-1, 2) if b - a >= 0.06 * height]
    if len(spans) != _PAIR_SIZE:
        return None
    (a, b), (c, d) = spans
    if c - b < 0.02 * height or (c + d - a - b) / 2 < 0.15 * height:
        return None
    return (b + c) // 2


def _split_pair(mask: np.ndarray, support: np.ndarray, box: Box, confidence: float) -> list[Detection]:
    middle = _pair_boundary(support)
    if middle is None:
        return []
    detections = []
    for start, stop in ((0, middle), (middle, mask.shape[1])):
        dx, dy, width, height = cv2.boundingRect(mask[:, start:stop])
        if not width or not height:
            return []
        left, top = box.x1 + start + dx, box.y1 + dy
        detections.append(Detection(Box(left, top, left + width, top + height), confidence))
    return detections


class MotionDetector:
    name = "motion"

    def __init__(self, config: MotionConfig) -> None:
        self._config = config
        self._seen = 0
        self._model = self._new_model()
        self._open = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
        self._closers: dict[int, np.ndarray] = {}

    def _closing_kernel(self, frame_height: int) -> np.ndarray:
        if frame_height not in self._closers:
            tall = max(round(self._config.close_height_fraction * frame_height), 1)
            self._closers[frame_height] = cv2.getStructuringElement(
                cv2.MORPH_ELLIPSE, (self._config.close_kernel, max(tall, self._config.close_kernel))
            )
        return self._closers[frame_height]

    def _new_model(self) -> cv2.BackgroundSubtractorMOG2:
        model = cv2.createBackgroundSubtractorMOG2(
            history=self._config.history, varThreshold=self._config.var_threshold, detectShadows=True
        )
        model.setBackgroundRatio(self._config.background_ratio)
        return model

    def reset(self) -> None:
        self._seen = 0
        self._model = self._new_model()

    def detect(self, frame: VideoFrame) -> FrameDetections:
        image = frame.image
        if float(image.mean()) < self._config.min_mean_brightness:
            return FrameDetections([], usable=False, reason="obstructed")  # the model is left untouched
        if not self._config.legacy:
            image = cast(Image, cv2.GaussianBlur(image, (3, 3), 0))
        mask = self._model.apply(image, learningRate=1.0 / self._config.history)
        self._seen += 1
        if self._seen <= self._config.warmup_frames:
            return FrameDetections([])
        foreground = mask > _FOREGROUND
        if float(foreground.mean()) > self._config.max_foreground_fraction:
            self._model.apply(image, learningRate=_RELEARN_RATE)  # re-learn quickly after a global change
            return FrameDetections([], usable=False, reason="global_change")
        return FrameDetections(self._boxes(foreground, image.shape[:2]))

    def _boxes(self, foreground: np.ndarray, shape: tuple[int, int]) -> list[Detection]:
        # Close first: a low-contrast limb has a speckled mask, and opening first would cut it off the body.
        cleaned = cv2.morphologyEx(foreground.astype(np.uint8) * 255, cv2.MORPH_CLOSE, self._closing_kernel(shape[0]))
        cleaned = cv2.morphologyEx(cleaned, cv2.MORPH_OPEN, self._open)
        contours, _ = cv2.findContours(cleaned, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        minimum = self._config.min_area_fraction * shape[0] * shape[1]
        min_height = self._config.min_height_fraction * shape[0]
        found: list[Detection] = []
        for contour in contours:
            area = float(cv2.contourArea(contour))
            x, y, w, h = cv2.boundingRect(contour)
            if area < minimum or h < min_height:
                continue
            fill = min(area / max(w * h, 1), 1.0)
            confidence = round(0.5 + 0.5 * fill, 3) if self._config.fill_confidence else 1.0
            box = Box(float(x), float(y), float(x + w), float(y + h))
            # Seed the split from the mask before closing can bridge the upper silhouettes.
            pair = (
                []
                if self._config.legacy or not self._config.pair_split
                else _split_pair(
                    cleaned[y : y + h, x : x + w],
                    foreground[y : y + h, x : x + w],
                    box,
                    confidence,
                )
            )
            found.extend(pair or [Detection(box, confidence)])
        return sorted(found, key=lambda d: (d.box.x1, d.box.y1))
