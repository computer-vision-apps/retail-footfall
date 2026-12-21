"""Domain/persistence rows -> public JSON. Persistence entities and server paths never leave through here."""

from typing import Any

from footfall.catalog import ClipEntry
from footfall.service.config import LineConfig
from footfall.service.source_config import SourceConfig
from footfall.store.records import AdjustmentRow, EventRow, SessionRow, SourceRow
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, SCENES


def etag(version: int) -> str:
    return f'"{version}"'


def source_json(row: SourceRow) -> dict[str, Any]:
    config = SourceConfig.from_json(row.config_json)
    return {
        "sourceId": row.source_id,
        "name": row.name,
        "kind": row.kind,
        "sampleId": row.sample_id,
        "suggestedDetector": "motion" if row.kind == "sample" and row.sample_id in SCENES else "yolox",
        "configVersion": row.config_version,
        "config": {
            "line": line_json(config.line),
            "anchor": config.anchor,
            "bandFraction": config.band_fraction,
            "minTrackFrames": config.min_track_frames,
            "minConfidence": config.min_confidence,
        },
        "timezone": row.timezone,
        "retentionDays": row.retention_days,
        "createdAt": row.created_at_utc,
    }


def line_json(line: LineConfig) -> dict[str, float | str]:
    return {"ax": line.ax, "ay": line.ay, "bx": line.bx, "by": line.by, "entrySide": line.entry_side.value}


def session_json(row: SessionRow) -> dict[str, Any]:
    return {
        "sessionId": row.session_id,
        "sourceId": row.source_id,
        "status": row.status,
        "startedAt": row.started_at_utc,
        "endedAt": row.ended_at_utc,
        "modelVersion": row.model_version,
        "configVersion": row.config_version,
        "initialOccupancy": row.initial_occupancy,
        "speed": row.speed,
        "framesTotal": row.frames_total,
        "fps": row.fps,
        "lastFrame": row.last_frame,
        "errorCode": row.error_code,
    }


def event_json(row: EventRow, fps: float, *, scored: bool) -> dict[str, Any]:
    """Track IDs are ephemeral working data and are deliberately not part of the public contract.

    ``mediaSeconds`` is where the crossing happened in the clip. It is what a person can check against the video;
    ``occurredAt`` is the run start plus that offset, so for a run played faster than real time it lies in the future.
    ``detectorScore`` is the detector's own score for the person, or null when the detector has none (background
    subtraction). ``trackHits`` is how many frames the person had been followed when they were counted.
    """
    return {
        "eventId": row.event_id,
        "direction": row.direction,
        "occurredAt": row.occurred_at_utc,
        "mediaSeconds": round(row.frame_index / fps, 2) if fps > 0 else None,
        "frameIndex": row.frame_index,
        "detectorScore": round(row.confidence, 3) if scored else None,
        "trackHits": row.track_hits,
        "algorithmVersion": row.algorithm_version,
    }


def adjustment_json(row: AdjustmentRow) -> dict[str, Any]:
    return {
        "adjustmentId": row.adjustment_id,
        "amount": row.amount,
        "reason": row.reason,
        "actor": row.actor,
        "at": row.at_utc,
    }


def clip_json(clip: ClipEntry) -> dict[str, Any]:
    preset = None
    if clip.kind == "sample" and clip.annotation == "generated-from-script" and clip.sample_id in SCENES:
        preset = line_json(LineConfig(DOOR_A.x, DOOR_A.y, DOOR_B.x, DOOR_B.y, DOOR_ENTRY_SIDE))
    return {
        "sampleId": clip.sample_id,
        "title": clip.title,
        "width": clip.width,
        "height": clip.height,
        "fps": clip.fps,
        "frames": clip.frames,
        "durationSeconds": round(clip.duration_seconds, 1),
        "conditions": list(clip.conditions),
        "split": clip.split,
        "license": clip.license,
        "annotation": clip.annotation,
        "subjects": clip.subjects,
        "available": clip.available,
        "expectedIn": clip.expected_in if clip.kind == "sample" else None,
        "expectedOut": clip.expected_out if clip.kind == "sample" else None,
        "kind": clip.kind,
        "suggestedLine": preset,
    }
