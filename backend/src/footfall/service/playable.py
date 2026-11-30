"""A copy of a clip that a browser can play, for overlay playback.

OpenCV writes the synthetic samples as MPEG-4 Part 2 ('mp4v'), which browsers do not play, and an upload may use
any codec OpenCV can read. Those clips are re-encoded once to VP8 in WebM, frame for frame at the same rate, so the
overlay timeline still lines up. H.264, VP8, VP9 and AV1 clips are served as they are.
"""

import os
import threading
from pathlib import Path
from typing import cast

import cv2

from footfall.catalog import ClipEntry
from footfall.vision.decode import VideoLimits, iter_frames
from footfall.vision.types import Image

BROWSER_CODECS = frozenset({"avc1", "h264", "vp08", "vp80", "vp09", "vp90", "av01"})
_locks: dict[str, threading.Lock] = {}
_guard = threading.Lock()


def codec(path: Path) -> str:
    capture = cv2.VideoCapture(str(path))
    try:
        value = int(capture.get(cv2.CAP_PROP_FOURCC))
    finally:
        capture.release()
    return "".join(chr((value >> 8 * i) & 0xFF) for i in range(4)).strip().lower()


def _lock(key: str) -> threading.Lock:
    with _guard:
        return _locks.setdefault(key, threading.Lock())


def playable(clip: ClipEntry, cache: Path, limits: VideoLimits) -> Path:
    """The clip itself when a browser can play it, otherwise a cached VP8 WebM copy (made on first request)."""
    if codec(clip.video_path) in BROWSER_CODECS:
        return clip.video_path
    target = cache / f"{clip.sample_id}-{clip.sha256[:16] or 'live'}.webm"
    with _lock(target.name):
        if target.is_file():
            return target
        cache.mkdir(parents=True, exist_ok=True)
        partial = target.with_name(target.name + ".part.webm")
        writer: cv2.VideoWriter | None = None
        try:
            for frame in iter_frames(clip.video_path, limits):
                image = cast(Image, frame.image)
                if writer is None:
                    height, width = image.shape[:2]
                    writer = cv2.VideoWriter(str(partial), cv2.VideoWriter.fourcc(*"VP80"), clip.fps, (width, height))
                writer.write(image)
        finally:
            if writer is not None:
                writer.release()
        if not partial.is_file() or partial.stat().st_size == 0:
            partial.unlink(missing_ok=True)
            raise RuntimeError("could not make a playable copy of the clip")
        os.replace(partial, target)
    return target
