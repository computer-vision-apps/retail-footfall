"""Sources: create, read, change the doorway line (If-Match), delete."""

import re
from dataclasses import replace
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import JSONResponse, Response

from footfall.api.deps import Container, get_container
from footfall.api.errors import ApiError
from footfall.api.presenters import etag, source_json
from footfall.api.schemas import LineIn, SourceCreate
from footfall.domain.geometry import EntrySide
from footfall.service.config import LineConfig
from footfall.service.source_config import SourceConfig
from footfall.store.repo import ConflictError

router = APIRouter(prefix="/api/v1/sources")
# Catalog and licensed stock clips are read-only files: both are stored as "sample" sources.
_SOURCE_KINDS = {"upload": "upload", "camera": "camera"}
_IF_MATCH = re.compile(r'^(?:W/)?"(\d{1,9})"$')


def _line(body: LineIn) -> LineConfig:
    return LineConfig(body.ax, body.ay, body.bx, body.by, EntrySide(body.entrySide))


@router.post("", status_code=201)
def create(body: SourceCreate, c: Annotated[Container, Depends(get_container)]) -> JSONResponse:
    clip = c.media.get(body.sampleId)  # unknown clips are refused (422); paths are never accepted from clients
    config = SourceConfig(
        _line(body.config.line), body.config.anchor, body.config.bandFraction, body.config.minTrackFrames,
        body.config.minConfidence,
    )  # fmt: skip
    row = c.repo.create_source(
        name=body.name, sample_id=body.sampleId, config_json=config.to_json(), timezone=body.timezone,
        retention_days=body.retentionDays, kind=_SOURCE_KINDS.get(clip.kind, "sample"),
    )  # fmt: skip
    c.repo.audit(actor="local", action="source.create", resource=row.source_id, detail=row.sample_id)
    return JSONResponse(
        source_json(row),
        status_code=201,
        headers={"ETag": etag(row.config_version), "Location": f"/api/v1/sources/{row.source_id}"},
    )


@router.get("")
def list_sources(
    c: Annotated[Container, Depends(get_container)],
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    cursor: Annotated[str | None, Query(max_length=64)] = None,
) -> dict[str, Any]:
    rows, next_cursor = c.repo.list_sources(limit, cursor)
    return {"items": [source_json(r) for r in rows], "nextCursor": next_cursor}


@router.get("/{source_id}")
def read(source_id: str, c: Annotated[Container, Depends(get_container)]) -> JSONResponse:
    row = c.repo.get_source(source_id)
    return JSONResponse(source_json(row), headers={"ETag": etag(row.config_version)})


@router.patch("/{source_id}/line")
def change_line(
    source_id: str, body: LineIn, request: Request, c: Annotated[Container, Depends(get_container)]
) -> JSONResponse:
    header = request.headers.get("if-match")
    if header is None:
        raise ApiError(428, "precondition_required", "send If-Match with the ETag you last read")
    match = _IF_MATCH.match(header.strip())
    if match is None:
        raise ApiError(400, "invalid_if_match", "If-Match must be a quoted version number")
    current = c.repo.get_source(source_id)
    updated = replace(SourceConfig.from_json(current.config_json), line=_line(body))
    try:
        version = c.repo.update_source_config(source_id, updated.to_json(), expected_version=int(match.group(1)))
    except ConflictError as error:
        raise ApiError(412, "precondition_failed", "the source changed since you read it; reload and retry") from error
    c.repo.audit(actor="local", action="source.line", resource=source_id, detail=f"v{version}")
    document = source_json(c.repo.get_source(source_id))
    document["newSessionRequired"] = True  # a changed line starts a new counting epoch: existing sessions keep theirs
    return JSONResponse(document, headers={"ETag": etag(version)})


@router.delete("/{source_id}", status_code=204)
def delete(source_id: str, c: Annotated[Container, Depends(get_container)]) -> Response:
    source = c.repo.get_source(source_id)
    if c.repo.has_live_sessions(source_id):
        raise ConflictError("stop the running session before deleting its source")
    c.repo.delete_source(source_id)
    uploads = c.media.uploads
    if source.kind == "upload" and uploads.unused(source.sample_id):
        uploads.delete(source.sample_id)  # an uploaded video goes with the last source that used it
    c.repo.audit(actor="local", action="source.delete", resource=source_id, detail="")
    return Response(status_code=204)
