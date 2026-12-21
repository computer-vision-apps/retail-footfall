"""Sessions: lifecycle, live summary, events, timeline, stream, export, corrections and truth comparison."""

import asyncio
import json
import re
from typing import Annotated, Any

from fastapi import APIRouter, Query, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse

from footfall.api.deps import Dep, Owner, SessionId, admit
from footfall.api.errors import ApiError
from footfall.api.presenters import adjustment_json, event_json, line_json, session_json
from footfall.api.schemas import AdjustmentCreate, SessionCreate
from footfall.service.detectors import has_scores
from footfall.service.source_config import SourceConfig
from footfall.store.repo import ConflictError

router = APIRouter(prefix="/api/v1/sessions")
_TERMINAL = frozenset({"COMPLETED", "STOPPED", "FAILED", "INTERRUPTED"})
_POLL_SECONDS = 0.5
_HEARTBEAT_SECONDS = 15.0


@router.post("", status_code=202)
def create(body: SessionCreate, request: Request, c: Dep, owner: Owner) -> JSONResponse:
    admit(request, c)  # before any video is opened
    c.repo.get_owned_source(body.sourceId, owner)  # a run can only start on this visitor's own source
    session = c.sessions.create(
        source_id=body.sourceId, initial_occupancy=body.initialOccupancy, detector=body.detector,
        stride=body.stride, speed=body.speed, tracker=body.tracker,
    )  # fmt: skip
    return JSONResponse(
        session_json(session), status_code=202, headers={"Location": f"/api/v1/sessions/{session.session_id}"}
    )


@router.get("")
def list_sessions(c: Dep, owner: Owner, limit: Annotated[int, Query(ge=1, le=200)] = 50) -> dict[str, Any]:
    return {"items": [session_json(s) for s in c.repo.list_sessions(owner, limit)]}


@router.get("/{session_id}")
def read(session_id: SessionId, c: Dep) -> dict[str, Any]:
    return session_json(c.repo.get_session(session_id))


@router.post("/{session_id}/stop")
def stop(session_id: SessionId, c: Dep, owner: Owner) -> dict[str, Any]:
    c.manager.stop(session_id)
    c.repo.audit(actor=owner, action="session.stop", resource=session_id, detail="")
    return session_json(c.repo.get_session(session_id))


@router.post("/{session_id}/resume", status_code=202)
def resume(session_id: SessionId, c: Dep, owner: Owner) -> dict[str, Any]:
    session = c.repo.get_session(session_id)
    if session.status != "INTERRUPTED":
        raise ConflictError("only an interrupted session can be resumed")
    if c.repo.get_source(session.source_id).kind == "camera":
        raise ConflictError("a live camera run cannot be resumed; start a new run")
    c.manager.start(session_id)
    c.repo.audit(actor=owner, action="session.resume", resource=session_id, detail="")
    return session_json(c.repo.get_session(session_id))


@router.delete("/{session_id}", status_code=204)
def delete(session_id: SessionId, c: Dep, owner: Owner) -> Response:
    if c.repo.get_session(session_id).status in {"QUEUED", "RUNNING"}:
        raise ConflictError("stop the session before deleting it")
    c.repo.delete_session(session_id)
    c.manager.timelines.forget(session_id)
    c.repo.audit(actor=owner, action="session.delete", resource=session_id, detail="")
    return Response(status_code=204)


@router.get("/{session_id}/summary")
def summary(session_id: SessionId, c: Dep) -> dict[str, Any]:
    return c.sessions.summary(session_id)


@router.get("/{session_id}/events")
def events(
    session_id: SessionId, c: Dep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    cursor: Annotated[str | None, Query(max_length=80)] = None,
) -> dict[str, Any]:  # fmt: skip
    session = c.repo.get_session(session_id)
    try:
        rows, next_cursor = c.repo.list_events(session_id, limit, cursor)
    except ValueError as error:
        raise ApiError(400, "invalid_cursor", "the cursor is not valid") from error
    scored = has_scores(session.model_version)
    return {"items": [event_json(r, session.fps or 0.0, scored=scored) for r in rows], "nextCursor": next_cursor}


@router.get("/{session_id}/timeline")
def timeline(session_id: SessionId, c: Dep, bucketSeconds: Annotated[int, Query(ge=1, le=3600)] = 10) -> dict[str, Any]:
    try:
        return c.sessions.timeline(session_id, bucketSeconds)
    except ValueError as error:
        raise ApiError(422, "too_many_buckets", str(error)) from error


@router.get("/{session_id}/preview.jpg")
def preview(session_id: SessionId, c: Dep) -> Response:
    c.repo.get_session(session_id)
    jpeg = c.manager.preview(session_id)
    if jpeg is None:
        raise ApiError(404, "no_preview", "no annotated frame is available for this session yet")
    return Response(jpeg, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


@router.get("/{session_id}/tracks")
def tracks(session_id: SessionId, c: Dep) -> dict[str, Any]:
    """Per-frame boxes and track numbers for drawing over the video. Held in memory only, never stored or exported."""
    session = c.repo.get_session(session_id)
    document = c.manager.timelines.document(session_id)
    if document is None:
        raise ApiError(404, "no_timeline", "the tracks of this run are no longer held; run it again to see them")
    return {**document, "line": line_json(SourceConfig.from_json(session.line_config_json).line)}


@router.get("/{session_id}/export.csv")
def export(session_id: SessionId, c: Dep) -> Response:
    text = c.sessions.export_csv(session_id)
    name = re.sub(r"[^0-9a-f]", "", session_id.lower())[:8] or "session"
    return Response(
        text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="footfall-{name}.csv"'},
    )


@router.post("/{session_id}/adjustments", status_code=201)
def add_adjustment(session_id: SessionId, body: AdjustmentCreate, c: Dep, owner: Owner) -> dict[str, Any]:
    row = c.repo.add_adjustment(session_id, amount=body.amount, reason=body.reason, actor=owner)
    c.repo.audit(actor=owner, action="occupancy.adjust", resource=session_id, detail=str(body.amount))
    return adjustment_json(row)


@router.get("/{session_id}/adjustments")
def list_adjustments(session_id: SessionId, c: Dep) -> dict[str, Any]:
    c.repo.get_session(session_id)
    return {"items": [adjustment_json(a) for a in c.repo.list_adjustments(session_id)]}


@router.get("/{session_id}/evaluation")
def evaluation(session_id: SessionId, c: Dep) -> dict[str, Any]:
    return c.sessions.evaluation(session_id)


@router.get("/{session_id}/stream")
async def stream(session_id: SessionId, request: Request, c: Dep) -> StreamingResponse:
    await asyncio.to_thread(c.repo.get_session, session_id)
    if not c.streams.acquire(session_id):
        raise ApiError(429, "limit_reached", "too many open streams")

    async def events_out() -> Any:
        last: dict[str, Any] | None = None
        quiet = 0.0
        try:
            while not await request.is_disconnected():
                current = await asyncio.to_thread(c.sessions.summary, session_id)
                comparable = {k: v for k, v in current.items() if k != "generatedAt"}
                if comparable != last:
                    last, quiet = comparable, 0.0
                    yield f"event: summary\ndata: {json.dumps(current)}\n\n"
                else:
                    quiet += _POLL_SECONDS
                    if quiet >= _HEARTBEAT_SECONDS:
                        quiet = 0.0
                        yield ": heartbeat\n\n"
                if current["status"] in _TERMINAL:
                    return
                await asyncio.sleep(_POLL_SECONDS)
        finally:
            c.streams.release(session_id)

    return StreamingResponse(
        events_out(), media_type="text/event-stream", headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"}
    )
