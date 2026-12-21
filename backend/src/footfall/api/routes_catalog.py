"""Health, the sample catalog, still frames for calibration and the committed measured results."""

import json
from pathlib import Path
from typing import Annotated, Any

import cv2
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response

from footfall import __version__
from footfall.api.deps import ClipId, Container, Owner, get_container
from footfall.api.errors import ApiError
from footfall.api.presenters import clip_json
from footfall.api.schemas import CameraCreate
from footfall.vision.decode import iter_frames
from footfall.vision.types import Image

router = APIRouter()
_MAX_RESULTS_BYTES = 5_000_000
_FRAME_QUALITY = 80


@router.get("/health/live")
def live() -> dict[str, str]:
    return {"status": "ok"}


@router.get("/health/ready")
def ready(c: Annotated[Container, Depends(get_container)]) -> JSONResponse:
    checks: dict[str, str] = {}
    try:
        c.repo.audit_count()
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "failed"
    checks["samples"] = "ok" if c.media.shared_clips else "missing"
    healthy = checks["database"] == "ok"
    body: dict[str, Any] = {"status": "ready" if healthy else "unavailable", "checks": checks, "version": __version__}
    return JSONResponse(body, status_code=200 if healthy else 503)


@router.get("/api/v1/config")
def config(c: Annotated[Container, Depends(get_container)]) -> dict[str, Any]:
    """What this server allows, so the interface only offers what will work."""
    s = c.settings
    return {
        "mode": s.mode,
        "uploads": s.uploads_enabled,
        "cameras": s.cameras_enabled,
        "maxUploadBytes": s.video_limits.max_bytes,
        "maxUploadSeconds": s.video_limits.max_duration_s,
        "cameraMaxSeconds": s.camera_max_seconds,
        "demoRetentionMinutes": s.demo.ttl.total_seconds() / 60 if s.demo else None,
    }


@router.post("/api/v1/cameras", status_code=201)
def add_camera(body: CameraCreate, c: Annotated[Container, Depends(get_container)], owner: Owner) -> JSONResponse:
    """Switch the chosen camera on for one frame to check it works, then list it as a clip."""
    clip = c.media.cameras.register(body.index)
    c.repo.audit(actor=owner, action="camera.add", resource=clip.sample_id, detail="")
    return JSONResponse(clip_json(clip), status_code=201)


def _still(c: Container, sample_id: str, index: int) -> Image:
    clip = c.media.get(sample_id)
    if clip.kind == "camera":
        return c.media.cameras.frame(sample_id)
    if index >= clip.frames:
        raise ApiError(404, "frame_out_of_range", "the clip has no such frame")
    if not clip.available:
        raise ApiError(404, "source_unavailable", "the sample clip has not been generated")
    c.media.verify(clip)
    frames = iter_frames(clip.video_path, c.settings.video_limits, start=index)
    try:
        first = next(frames, None)
    finally:
        frames.close()
    if first is None:
        raise ApiError(404, "frame_out_of_range", "the clip has no such frame")
    return first.image


@router.get("/api/v1/catalog")
def catalog(c: Annotated[Container, Depends(get_container)], owner: Owner) -> dict[str, Any]:
    return {"items": [clip_json(clip) for clip in c.media.clips_for(owner)], "problem": c.media.problem}


@router.get("/api/v1/catalog/{sample_id}/frame.jpg")
def frame(
    sample_id: ClipId,
    c: Annotated[Container, Depends(get_container)],
    index: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Response:
    image = _still(c, sample_id, index)
    ok, encoded = cv2.imencode(".jpg", image, [cv2.IMWRITE_JPEG_QUALITY, _FRAME_QUALITY])
    if not ok:  # pragma: no cover - encoding a decoded frame does not fail
        raise ApiError(500, "internal_error", "could not encode the frame")
    return Response(bytes(encoded.tobytes()), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def _results_file(path: Path) -> JSONResponse:
    if not path.is_file():
        raise ApiError(404, "not_available", "no evaluation results have been generated yet")
    if path.stat().st_size > _MAX_RESULTS_BYTES:
        raise ApiError(500, "results_unreadable", "the results file is too large")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as error:
        raise ApiError(500, "results_unreadable", "the results file is not valid JSON") from error
    return JSONResponse(document)


@router.get("/api/v1/evaluation/results")
def results(c: Annotated[Container, Depends(get_container)]) -> JSONResponse:
    """The synthetic regression fixtures: drawn figures with scripted truth, not real-world accuracy."""
    return _results_file(c.settings.results_path)


@router.get("/api/v1/evaluation/real")
def real_results(c: Annotated[Container, Depends(get_container)]) -> JSONResponse:
    """Measured accuracy on the held-out real clips (python -m footfall.evaluation.realeval)."""
    return _results_file(c.settings.real_results_path)
