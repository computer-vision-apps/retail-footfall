"""The clips a source can use: the built-in samples plus the user's uploads, behind one interface."""

import hashlib

from footfall.catalog import Catalog, CatalogError, ClipEntry
from footfall.service.cameras import PREFIX as CAMERA_PREFIX
from footfall.service.cameras import CameraRegistry
from footfall.service.uploads import PREFIX, UploadStore


class MediaLibrary:
    def __init__(
        self, catalog: Catalog, uploads: UploadStore, cameras: CameraRegistry, stock: list[ClipEntry] | None = None
    ) -> None:
        self._catalog = catalog
        self._stock = {clip.sample_id: clip for clip in stock or []}
        self._uploads = uploads
        self._cameras = cameras
        self._verified: dict[str, tuple[int, int]] = {}

    @property
    def shared_clips(self) -> list[ClipEntry]:
        """The built-in samples and licensed real clips: read-only, and the same for every visitor."""
        return [*self._catalog.clips, *self._stock.values()]

    def clips_for(self, owner: str) -> list[ClipEntry]:
        """What this visitor may choose from: the shared clips plus their own uploads (and any camera they added)."""
        return [*self.shared_clips, *self._uploads.entries_for(owner), *self._cameras.entries]

    @property
    def problem(self) -> str | None:
        return self._catalog.problem

    @property
    def uploads(self) -> UploadStore:
        return self._uploads

    @property
    def cameras(self) -> CameraRegistry:
        return self._cameras

    def get_for(self, sample_id: str, owner: str) -> ClipEntry:
        """A clip this visitor may use. Someone else's upload is reported as unknown, like one that never existed."""
        if sample_id.startswith(PREFIX):
            return self._uploads.get_for(sample_id, owner)
        return self.get(sample_id)

    def get(self, sample_id: str) -> ClipEntry:
        """Any clip, for the server's own use: a run that was authorised when it was created opens its clip here."""
        if sample_id.startswith(PREFIX):
            return self._uploads.get(sample_id)
        if sample_id.startswith(CAMERA_PREFIX):
            return self._cameras.get(sample_id)
        return self._stock.get(sample_id) or self._catalog.get(sample_id)

    def verify(self, clip: ClipEntry) -> None:
        """Samples are checked against the manifest; an upload against the hash taken when it arrived."""
        if clip.kind == "camera":
            return  # live pictures have nothing to verify
        if clip.kind != "upload":
            self._catalog.verify(clip)
            return
        stat = clip.video_path.stat()
        signature = (stat.st_mtime_ns, stat.st_size)
        if self._verified.get(clip.sample_id) == signature:
            return
        digest = hashlib.sha256()
        with clip.video_path.open("rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        if digest.hexdigest() != clip.sha256:
            raise CatalogError("sample bytes do not match the manifest hash")
        self._verified[clip.sample_id] = signature
