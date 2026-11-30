"""Overlay playback needs a video the browser can decode; clips in other codecs get a cached WebM copy."""

import dataclasses
from pathlib import Path

import cv2

from footfall.catalog import Catalog
from footfall.service.playable import BROWSER_CODECS, codec, playable
from footfall.vision.decode import VideoLimits

LIMITS = VideoLimits(max_bytes=10**8, max_width=1920, max_height=1080, max_frames=10**5, max_duration_s=600)


def frames(path: Path) -> int:
    capture = cv2.VideoCapture(str(path))
    count = 0
    while capture.grab():
        count += 1
    capture.release()
    return count


def test_an_mp4v_clip_gets_one_cached_vp8_copy_with_every_frame(clips_dir: Path, tmp_path: Path) -> None:
    clip = Catalog.load(clips_dir).get("walk")
    assert codec(clip.video_path) not in BROWSER_CODECS  # OpenCV writes the samples as MPEG-4 Part 2
    copy = playable(clip, tmp_path / "cache", LIMITS)
    assert copy.suffix == ".webm"
    assert codec(copy) in BROWSER_CODECS
    assert frames(copy) == frames(clip.video_path)
    stamp = copy.stat().st_mtime_ns
    assert playable(clip, tmp_path / "cache", LIMITS) == copy  # made once, then reused
    assert copy.stat().st_mtime_ns == stamp


def test_a_clip_browsers_can_play_is_served_as_it_is(clips_dir: Path, tmp_path: Path) -> None:
    clip = Catalog.load(clips_dir).get("walk")
    webm = playable(clip, tmp_path / "cache", LIMITS)
    native = dataclasses.replace(clip, video_path=webm, sample_id="native")
    assert playable(native, tmp_path / "other", LIMITS) == webm
    assert not (tmp_path / "other").exists()
