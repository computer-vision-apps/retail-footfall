"""Cameras the user has chosen to use. A camera appears in the clip list only after the user picks it, so the app
never turns a camera on by itself.
"""

import threading
from pathlib import Path

from footfall.catalog import CatalogError, ClipEntry
from footfall.vision.camera import CameraInfo, snapshot
from footfall.vision.types import Image

PREFIX = "camera_"


class CamerasDisabledError(PermissionError):
    """Live cameras are turned off (always so in public demo mode)."""


def camera_index(sample_id: str) -> int:
    suffix = sample_id.removeprefix(PREFIX)
    if not sample_id.startswith(PREFIX) or not suffix.isdigit() or len(suffix) != 1:
        raise CatalogError("unknown sample")
    return int(suffix)


def _entry(index: int, info: CameraInfo, max_seconds: float) -> ClipEntry:
    return ClipEntry(
        sample_id=f"{PREFIX}{index}", title=f"Camera {index} (live)", video_path=Path(f"camera-{index}"),
        truth_path=Path(f"camera-{index}.no-truth"), sha256="", width=info.width, height=info.height, fps=info.fps,
        frames=max(int(info.fps * max_seconds), 1), conditions=(), split="camera", license="Live camera",
        annotation="none", subjects="unknown", expected_in=0, expected_out=0, kind="camera",
    )  # fmt: skip


class CameraRegistry:
    def __init__(self, *, enabled: bool, max_seconds: float) -> None:
        self.enabled = enabled
        self.max_seconds = max_seconds
        self._lock = threading.Lock()
        self._cameras: dict[int, ClipEntry] = {}

    def _require(self) -> None:
        if not self.enabled:
            raise CamerasDisabledError("cameras are turned off on this server")

    @property
    def entries(self) -> list[ClipEntry]:
        with self._lock:
            return [self._cameras[i] for i in sorted(self._cameras)]

    def register(self, index: int) -> ClipEntry:
        """Check the camera answers (it is switched on for one frame) and list it as a clip."""
        self._require()
        info, _ = snapshot(index)
        entry = _entry(index, info, self.max_seconds)
        with self._lock:
            self._cameras[index] = entry
        return entry

    def get(self, sample_id: str) -> ClipEntry:
        index = camera_index(sample_id)
        self._require()
        with self._lock:
            known = self._cameras.get(index)
        return known if known is not None else self.register(index)  # a source made before a restart

    def frame(self, sample_id: str) -> Image:
        self._require()
        return snapshot(camera_index(sample_id))[1]
