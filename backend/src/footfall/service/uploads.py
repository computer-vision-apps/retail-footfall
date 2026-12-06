"""Videos the user uploads. They are bounded while they arrive, checked like any other clip, and stored under a
name the server makes up. The client's file name is only ever used as a display label.
"""

import datetime
import hashlib
import os
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, BinaryIO

from footfall.catalog import CatalogError, ClipEntry
from footfall.store.records import UploadRow
from footfall.store.repo import iso, utcnow
from footfall.store.uploads import UploadRepository
from footfall.vision.decode import DecodeError, VideoLimits, probe_video

CONTENT_TYPES = {"video/mp4": ".mp4", "video/webm": ".webm"}
PREFIX = "upload_"
_INCOMING = ".incoming-"


class UploadTooLargeError(ValueError):
    """The body passed the size bound while it was being received."""


class UploadLimitError(RuntimeError):
    """Too many uploads are stored already."""


@dataclass
class Incoming:
    """A file being received. ``write`` refuses to go past the bound, so nothing larger is ever kept."""

    path: Path
    extension: str
    limit: int
    handle: BinaryIO
    received: int = 0
    digest: Any = field(default_factory=hashlib.sha256)

    def write(self, chunk: bytes) -> None:
        self.received += len(chunk)
        if self.received > self.limit:
            raise UploadTooLargeError("upload is larger than the allowed size")
        self.digest.update(chunk)
        self.handle.write(chunk)


def entry(row: UploadRow, directory: Path) -> ClipEntry:
    return ClipEntry(
        sample_id=row.upload_id, title=row.name, video_path=directory / f"{row.upload_id}{row.extension}",
        truth_path=directory / f"{row.upload_id}.no-truth", sha256=row.sha256, width=row.width, height=row.height,
        fps=row.fps, frames=row.frames, conditions=(), split="upload", license="Uploaded by you",
        annotation="none", subjects="unknown", expected_in=0, expected_out=0, kind="upload",
    )  # fmt: skip


class UploadStore:
    def __init__(
        self, repo: UploadRepository, directory: Path, limits: VideoLimits, *, max_uploads: int,
        ttl: datetime.timedelta | None = None,
    ) -> None:  # fmt: skip
        self._repo, self._dir, self._limits, self._max, self._ttl = repo, directory, limits, max_uploads, ttl

    @property
    def directory(self) -> Path:
        return self._dir

    def begin(self, content_type: str) -> Incoming:
        extension = CONTENT_TYPES.get(content_type.split(";")[0].strip().lower())
        if extension is None:
            raise DecodeError("send an MP4 or WebM video")
        if self._repo.count() >= self._max:
            raise UploadLimitError("too many uploaded videos are stored; delete one first")
        self._dir.mkdir(parents=True, exist_ok=True)
        path = self._dir / f"{_INCOMING}{uuid.uuid4().hex}{extension}"
        return Incoming(path, extension, self._limits.max_bytes, path.open("xb"))

    @staticmethod
    def discard(incoming: Incoming) -> None:
        incoming.handle.close()
        incoming.path.unlink(missing_ok=True)

    def commit(self, incoming: Incoming, name: str, owner: str) -> ClipEntry:
        """Check the received file is a video within every limit, then keep it under a server-made name."""
        incoming.handle.close()
        try:
            info = probe_video(incoming.path, self._limits)
            if info.declared_frames <= 0:
                raise DecodeError("the video has no frames")
            upload_id = f"{PREFIX}{uuid.uuid4().hex[:24]}"
            now = utcnow()
            expires = iso(now + self._ttl) if self._ttl else None
            row = UploadRow(
                upload_id, name, incoming.extension, incoming.received, incoming.digest.hexdigest(), info.width,
                info.height, info.fps, info.declared_frames, iso(now), expires, owner,
            )  # fmt: skip
            os.replace(incoming.path, self._dir / f"{upload_id}{incoming.extension}")
        except BaseException:
            incoming.path.unlink(missing_ok=True)
            raise
        self._repo.insert(row)
        return entry(row, self._dir)

    def entries_for(self, owner: str) -> list[ClipEntry]:
        """The uploads this visitor made; nobody else's."""
        return [entry(row, self._dir) for row in self._repo.owned_by(owner)]

    def get(self, upload_id: str) -> ClipEntry:
        """Any upload, for the server's own use (a worker opening the clip of a run that was already authorised)."""
        if not upload_id.startswith(PREFIX):
            raise CatalogError("unknown sample")
        try:
            return entry(self._repo.get(upload_id), self._dir)
        except LookupError:
            raise CatalogError("unknown sample") from None

    def get_for(self, upload_id: str, owner: str) -> ClipEntry:
        """An upload that exists and belongs to this visitor; anything else is reported as unknown."""
        if not upload_id.startswith(PREFIX):
            raise CatalogError("unknown sample")
        try:
            row = self._repo.get(upload_id)
        except LookupError:
            raise CatalogError("unknown sample") from None
        if row.owner_id != owner:
            raise CatalogError("unknown sample")
        return entry(row, self._dir)

    def delete(self, upload_id: str) -> None:
        clip = self.get(upload_id)
        self._repo.delete(upload_id)
        clip.video_path.unlink(missing_ok=True)

    def unused(self, upload_id: str) -> bool:
        return self._repo.sources_using(upload_id) == 0

    def purge_expired(self) -> list[str]:
        """Delete uploads past their expiry (public demo mode). Returns the deleted IDs."""
        expired = self._repo.expired(iso(utcnow()))
        for upload_id in expired:
            self.delete(upload_id)
        return expired

    def remove_leftovers(self) -> int:
        """Files from receptions that never finished (for example a crash mid-upload)."""
        leftovers = list(self._dir.glob(f"{_INCOMING}*")) if self._dir.is_dir() else []
        for path in leftovers:
            path.unlink(missing_ok=True)
        return len(leftovers)
