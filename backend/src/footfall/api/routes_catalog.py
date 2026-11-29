"""Health, the sample catalog, still frames for calibration and the committed measured results."""

import json
from typing import Annotated, Any

import cv2
from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse, Response

from footfall import __version__
from footfall.api.deps import Container, get_container
from footfall.api.errors import ApiError
from footfall.api.presenters import clip_json
from footfall.vision.decode import iter_frames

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
        c.repo.list_sources(1, None)
        checks["database"] = "ok"
    except Exception:
        checks["database"] = "failed"
    checks["samples"] = "ok" if c.catalog.clips else "missing"
    healthy = checks["database"] == "ok"
    body: dict[str, Any] = {"status": "ready" if healthy else "unavailable", "checks": checks, "version": __version__}
    return JSONResponse(body, status_code=200 if healthy else 503)


@router.get("/api/v1/catalog")
def catalog(c: Annotated[Container, Depends(get_container)]) -> dict[str, Any]:
    return {"items": [clip_json(clip) for clip in c.catalog.clips], "problem": c.catalog.problem}


@router.get("/api/v1/catalog/{sample_id}/frame.jpg")
def frame(
    sample_id: str,
    c: Annotated[Container, Depends(get_container)],
    index: Annotated[int, Query(ge=0, le=1_000_000)] = 0,
) -> Response:
    clip = c.catalog.get(sample_id)
    if index >= clip.frames:
        raise ApiError(404, "frame_out_of_range", "the clip has no such frame")
    if not clip.available:
        raise ApiError(404, "source_unavailable", "the sample clip has not been generated")
    c.catalog.verify(clip)
    frames = iter_frames(clip.video_path, c.settings.video_limits, start=index)
    try:
        first = next(frames, None)
    finally:
        frames.close()
    if first is None:
        raise ApiError(404, "frame_out_of_range", "the clip has no such frame")
    ok, encoded = cv2.imencode(".jpg", first.image, [cv2.IMWRITE_JPEG_QUALITY, _FRAME_QUALITY])
    if not ok:  # pragma: no cover - encoding a decoded frame does not fail
        raise ApiError(500, "internal_error", "could not encode the frame")
    return Response(bytes(encoded.tobytes()), media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/api/v1/evaluation/results")
def results(c: Annotated[Container, Depends(get_container)]) -> JSONResponse:
    path = c.settings.results_path
    if not path.is_file():
        raise ApiError(404, "not_available", "no evaluation results have been generated yet")
    if path.stat().st_size > _MAX_RESULTS_BYTES:
        raise ApiError(500, "results_unreadable", "the results file is too large")
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError) as error:
        raise ApiError(500, "results_unreadable", "the results file is not valid JSON") from error
    return JSONResponse(document)
