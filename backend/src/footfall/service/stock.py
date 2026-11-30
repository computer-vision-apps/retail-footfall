"""Licensed real clips (Pexels) offered next to the synthetic samples, once they have been fetched.

They come from the evaluation manifest, are checked against its SHA-256 like any sample, and are listed only if
they fit the app's video limits (the 4K clips do not). They are never stored in this repository.
"""

import logging
from pathlib import Path

from footfall.catalog import ClipEntry
from footfall.evaluation.realdata import RealDataError, load_manifest
from footfall.vision.decode import DecodeError, VideoLimits, probe_video

log = logging.getLogger("footfall.stock")


def stock_id(clip_id: str) -> str:
    """Manifest IDs use hyphens; source sample IDs allow only letters, digits and underscores."""
    return clip_id.replace("-", "_")


def load_stock(manifest: Path, directory: Path, limits: VideoLimits) -> list[ClipEntry]:
    try:
        clips = [c for c in load_manifest(manifest).clips if c.kind == "stock"]
    except RealDataError:
        return []
    found: list[ClipEntry] = []
    for spec in clips:
        video = directory / spec.download.file
        if not video.is_file():
            continue
        try:
            info = probe_video(video, limits)
        except DecodeError:
            log.info("stock clip %s is outside the app's video limits; not listed", spec.id)
            continue
        found.append(ClipEntry(
            sample_id=stock_id(spec.id), title=spec.title, video_path=video,
            truth_path=directory / f"{spec.id}.no-truth", sha256=spec.download.sha256, width=info.width,
            height=info.height, fps=info.fps, frames=info.declared_frames, conditions=("real",), split="stock",
            license=f"Pexels License, video by {spec.author}", annotation="none", subjects="real people",
            expected_in=0, expected_out=0, kind="stock",
        ))  # fmt: skip
    return found
