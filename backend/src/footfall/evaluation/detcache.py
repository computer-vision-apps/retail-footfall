"""Detector output for a whole clip, computed once and kept on disk, so trackers and settings can be compared on
exactly the same detections. Each frame keeps its measured detection time, so reported latency stays honest.
"""

import json
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import numpy as np

from footfall.vision.decode import VideoLimits, iter_frames, probe_video
from footfall.vision.detector import Detector
from footfall.vision.types import Box, Detection, FrameDetections, VideoFrame

# Real clips may be 4K: they are decoded at full size and scaled down before detection.
REAL_LIMITS = VideoLimits(
    max_bytes=200_000_000, max_width=3840, max_height=2160, max_frames=20_000, max_duration_s=1800, max_fps=120
)
_SCHEMA = 1


@dataclass
class ClipDetections:
    detector: str
    fps: float
    width: int  # of the frames the detector saw
    height: int
    frames: list[FrameDetections] = field(default_factory=list)
    latency_ms: list[float] = field(default_factory=list)

    def to_json(self) -> dict[str, Any]:
        return {
            "schema": _SCHEMA, "detector": self.detector, "fps": self.fps, "width": self.width, "height": self.height,
            "latencyMs": [round(v, 3) for v in self.latency_ms],
            "frames": [
                {"usable": f.usable, "reason": f.reason,
                 "boxes": [[round(d.box.x1, 2), round(d.box.y1, 2), round(d.box.x2, 2), round(d.box.y2, 2),
                            round(d.confidence, 4)] for d in f.detections]}
                for f in self.frames
            ],
        }  # fmt: skip

    @classmethod
    def from_json(cls, raw: dict[str, Any]) -> "ClipDetections":
        if raw.get("schema") != _SCHEMA:
            raise ValueError("detection cache schema mismatch")
        frames = [
            FrameDetections(
                [Detection(Box(b[0], b[1], b[2], b[3]), b[4]) for b in item["boxes"]], item["usable"], item["reason"]
            )
            for item in raw["frames"]
        ]
        return cls(raw["detector"], raw["fps"], raw["width"], raw["height"], frames, list(raw["latencyMs"]))


def detect_clip(video: Path, detector: Detector, label: str, *, max_width: int | None) -> ClipDetections:
    """Run ``detector`` on every frame, streaming (no clip is held in memory)."""
    fps = probe_video(video, REAL_LIMITS).fps
    result: ClipDetections | None = None
    for frame in iter_frames(video, REAL_LIMITS, max_width=max_width):
        if result is None:
            height, width = frame.image.shape[:2]
            result = ClipDetections(label, fps, width, height)
        started = time.perf_counter()
        result.frames.append(detector.detect(frame))
        result.latency_ms.append((time.perf_counter() - started) * 1000)
    if result is None:
        raise ValueError(f"{video.name} has no frames")
    return result


def load_or_detect(
    cache: Path, video: Path, build: Callable[[], Detector], label: str, *, max_width: int | None
) -> ClipDetections:
    """Cached detections if present; otherwise build the detector (only then is a model needed) and run it."""
    if cache.is_file():
        return ClipDetections.from_json(json.loads(cache.read_text(encoding="utf-8")))
    result = detect_clip(video, build(), label, max_width=max_width)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(result.to_json(), separators=(",", ":")), encoding="utf-8")
    return result


def stub_frames(count: int, fps: float) -> list[VideoFrame]:
    """Frames without pixels: replaying cached detections only needs each frame's index and time."""
    pixel = np.zeros((1, 1, 3), np.uint8)
    return [VideoFrame(index, pixel, index / fps) for index in range(count)]
