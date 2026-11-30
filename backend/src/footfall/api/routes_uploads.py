"""Uploading a video (streamed and bounded), deleting it, and serving clips back to the browser for playback."""

import asyncio
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response

from footfall.api.deps import Container, admit, get_container
from footfall.api.errors import ApiError
from footfall.api.presenters import clip_json
from footfall.api.schemas import clean_text
from footfall.service.playable import playable
from footfall.service.uploads import CONTENT_TYPES, UploadStore, UploadTooLargeError

router = APIRouter()
Dep = Annotated[Container, Depends(get_container)]
_MEDIA_TYPES = {extension: content for content, extension in CONTENT_TYPES.items()}


def _store(c: Container) -> UploadStore:
    if not c.settings.uploads_enabled:
        raise ApiError(403, "uploads_disabled", "uploading videos is turned off on this server")
    return c.media.uploads


@router.post("/api/v1/uploads", status_code=201)
async def upload(request: Request, c: Dep, name: Annotated[str, Query(min_length=1, max_length=80)]) -> JSONResponse:
    """The body is the video itself (Content-Type video/mp4 or video/webm), read in chunks and never buffered whole."""
    store = _store(c)
    admit(request, c)  # before a single byte of the body is read
    label = clean_text(name)
    if not label:
        raise ApiError(422, "validation_failed", "name: must not be empty")
    incoming = await asyncio.to_thread(store.begin, request.headers.get("content-type", ""))
    try:
        async for chunk in request.stream():
            incoming.write(chunk)
    except UploadTooLargeError as error:
        store.discard(incoming)
        raise ApiError(413, "payload_too_large", "the video is larger than the allowed size") from error
    except BaseException:  # the guard's own bound, a disconnect, a cancel: nothing half-received is kept
        store.discard(incoming)
        raise
    clip = await asyncio.to_thread(store.commit, incoming, label)
    await asyncio.to_thread(c.repo.audit, actor="local", action="upload.create", resource=clip.sample_id, detail="")
    return JSONResponse(clip_json(clip), status_code=201)


@router.delete("/api/v1/uploads/{upload_id}", status_code=204)
def delete(upload_id: str, c: Dep) -> Response:
    store = c.media.uploads
    store.get(upload_id)
    if not store.unused(upload_id):
        raise ApiError(409, "conflict", "a source still uses this video; delete the source first")
    store.delete(upload_id)
    c.repo.audit(actor="local", action="upload.delete", resource=upload_id, detail="")
    return Response(status_code=204)


@router.get("/api/v1/catalog/{sample_id}/video")
async def video(sample_id: str, c: Dep) -> FileResponse:
    """The clip, so the browser can play it under the overlay (re-encoded once if browsers cannot play its codec)."""
    clip = await asyncio.to_thread(c.media.get, sample_id)
    if clip.kind == "camera" or not clip.available:
        raise ApiError(404, "source_unavailable", "the clip is not on this server")
    await asyncio.to_thread(c.media.verify, clip)
    path = await asyncio.to_thread(playable, clip, c.settings.data_dir / "playable", c.settings.video_limits)
    media_type = _MEDIA_TYPES.get(path.suffix.lower(), "application/octet-stream")
    return FileResponse(path, media_type=media_type, headers={"Cache-Control": "no-store"})
