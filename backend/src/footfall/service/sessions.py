"""Session use-cases: start, summary, timeline, export and truth comparison. HTTP concerns stay in footfall.api."""

import csv
import datetime
import io
import json
from collections.abc import Callable
from dataclasses import replace
from typing import Any

from footfall.catalog import CatalogError, ClipLibrary
from footfall.domain.crossing import Direction
from footfall.domain.occupancy import estimate_occupancy
from footfall.evaluation.events import EventRecord
from footfall.evaluation.metrics import count_errors, match_events
from footfall.evaluation.runner import TOLERANCE_SECONDS
from footfall.evaluation.truthfile import TruthError, load_truth
from footfall.service.detectors import model_version
from footfall.service.manager import SessionManager
from footfall.service.source_config import DEFAULT_TRACKER, SourceConfig
from footfall.service.timing import describe_timing
from footfall.settings import Settings
from footfall.store.records import SessionRow
from footfall.store.repo import ConflictError, LimitError, NotFoundError, Repository, iso, utcnow

MAX_BUCKETS = 500
_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")
_ENDED_FOR_EVALUATION = ("COMPLETED", "STOPPED")
_EVENT_PAGE = 500


class ModelUnavailableError(ConflictError):
    """The requested pretrained detector has no installed weights."""


def safe_cell(value: str) -> str:
    """Neutralise spreadsheet formulas in untrusted text by prefixing a quote (OWASP CSV injection guidance)."""
    return f"'{value}" if value.startswith(_FORMULA_PREFIXES) else value


class SessionService:
    def __init__(
        self,
        repo: Repository,
        manager: SessionManager,
        catalog: ClipLibrary,
        settings: Settings,
        *,
        clock: Callable[[], datetime.datetime] = utcnow,
    ) -> None:
        self._repo, self._manager, self._catalog, self._settings, self._clock = repo, manager, catalog, settings, clock

    def create(
        self, *, source_id: str, initial_occupancy: int, detector: str, stride: int | None, speed: float,
        tracker: str | None = None,
    ) -> SessionRow:  # fmt: skip
        source = self._repo.get_source(source_id)
        if detector == "yolox" and not self._settings.model_path.is_file():
            raise ModelUnavailableError("the pretrained model is not installed (run tools/fetch_model.py)")
        # Every frame by default: on the dev clip, one frame in three cost a count (docs/evaluation.md).
        chosen = stride if stride is not None else 1
        snapshot = replace(
            SourceConfig.from_json(source.config_json), detector=detector, stride=chosen,
            tracker=tracker or DEFAULT_TRACKER[detector],
        )  # fmt: skip
        self._repo.purge(
            track_id_ttl_hours=self._settings.track_id_ttl_hours, retention_days=self._settings.retention_days
        )
        session = self._repo.create_session(
            source_id=source_id, initial_occupancy=initial_occupancy, model_version=model_version(detector),
            line_config_json=snapshot.to_json(), speed=speed,
        )  # fmt: skip
        try:
            self._manager.start(session.session_id)
        except LimitError:
            self._repo.delete_session(session.session_id)
            raise
        self._repo.audit(actor="local", action="session.start", resource=session.session_id, detail=detector)
        return self._repo.get_session(session.session_id)

    def summary(self, session_id: str) -> dict[str, Any]:
        session = self._repo.get_session(session_id)
        health = self._repo.get_health(session.source_id)
        entered, exited = self._repo.counts(session_id)
        adjustments = self._repo.adjustment_total(session_id)
        estimate = estimate_occupancy(
            initial=session.initial_occupancy, entered=entered, exited=exited, adjustment_total=adjustments
        )
        stats: dict[str, Any] = json.loads(session.stats_json or "{}")
        now = self._clock()
        fps = session.fps or 0.0
        last_event_frame = self._repo.last_event_frame(session_id)
        return {
            "sessionId": session_id,
            "sourceId": session.source_id,
            "status": session.status,
            "freshness": self._freshness(session, health.last_frame_at_utc, now),
            "hasData": int(stats.get("framesProcessed", 0)) > 0,
            "entered": entered,
            "exited": exited,
            "initialOccupancy": session.initial_occupancy,
            "adjustmentTotal": adjustments,
            "occupancyEstimate": estimate.value,
            "inconsistentEstimate": estimate.inconsistent,
            "estimated": True,
            "asOf": session.ended_at_utc if session.status != "RUNNING" else health.last_frame_at_utc,
            "lastFrameAt": health.last_frame_at_utc,
            "lastEventAt": self._repo.last_event_at(session_id),
            # where the last crossing is in the clip: comparable with mediaSeconds, unlike lastEventAt at speed > 1
            "lastEventMediaSeconds": round(last_event_frame / fps, 2) if last_event_frame is not None and fps else None,
            "frameIndex": session.last_frame,
            "framesTotal": session.frames_total,
            "mediaSeconds": round(session.last_frame / fps, 2) if fps else 0.0,
            "degraded": int(stats.get("unusableFrames", 0)) > 0,
            "currentlyUnusable": health.status == "DEGRADED",
            "unusableFrames": int(stats.get("unusableFrames", 0)),
            "lastUnusableReason": stats.get("lastUnusableReason"),
            "timing": self._timing(session, stats),
            "modelVersion": session.model_version,
            "configVersion": session.config_version,
            "errorCode": session.error_code,
            "generatedAt": iso(now),
        }

    def _timing(self, session: SessionRow, stats: dict[str, Any]) -> dict[str, Any] | None:
        try:
            clip = self._catalog.get(self._repo.get_source(session.source_id).sample_id)
        except (CatalogError, NotFoundError):
            return None  # the clip is gone; the figures stay in the run's record but cannot be described
        threads = self._settings.detector.threads
        return describe_timing(stats, session.model_version, (clip.width, clip.height), threads=threads)

    def _freshness(self, session: SessionRow, last_frame_at: str | None, now: datetime.datetime) -> str:
        if session.status in _ENDED_FOR_EVALUATION:
            return "final"
        if session.status != "RUNNING":
            return "unknown"
        if last_frame_at is None:
            return "unknown"
        age = (now - datetime.datetime.fromisoformat(last_frame_at)).total_seconds()
        alive = self._manager.is_active(session.session_id)
        return "live" if alive and age <= self._settings.stale_after_seconds else "stale"

    def timeline(self, session_id: str, bucket_seconds: int) -> dict[str, Any]:
        session = self._repo.get_session(session_id)
        fps = session.fps or 1.0
        per_bucket = max(round(bucket_seconds * fps), 1)
        rows = self._repo.bucket_counts(session_id, per_bucket, MAX_BUCKETS + 1)
        if len(rows) > MAX_BUCKETS:
            raise ValueError("too many buckets: choose a larger bucket size")
        started = datetime.datetime.fromisoformat(session.started_at_utc)
        running = session.initial_occupancy
        buckets = []
        for index, entered, exited in rows:
            running += entered - exited
            start = index * per_bucket / fps
            buckets.append({
                "index": index, "startSeconds": round(start, 2),
                "startUtc": iso(started + datetime.timedelta(seconds=start)),
                "entered": entered, "exited": exited, "net": entered - exited, "occupancyBeforeCorrections": running,
            })  # fmt: skip
        return {"bucketSeconds": bucket_seconds, "buckets": buckets}

    def export_csv(self, session_id: str) -> str:
        session = self._repo.get_session(session_id)
        name = safe_cell(self._repo.get_source(session.source_id).name)
        fps = session.fps or 1.0
        rows = self._repo.bucket_counts(session_id, round(60 * fps), MAX_BUCKETS)
        started = datetime.datetime.fromisoformat(session.started_at_utc)
        out = io.StringIO()
        writer = csv.writer(out, lineterminator="\n")
        writer.writerow(["source", "bucket_start_utc", "bucket_seconds", "entered", "exited", "net"])
        for index, entered, exited in rows:
            start = iso(started + datetime.timedelta(seconds=index * 60))
            writer.writerow([name, start, 60, entered, exited, entered - exited])
        return out.getvalue()

    def evaluation(self, session_id: str) -> dict[str, Any]:
        session = self._repo.get_session(session_id)
        if session.status not in _ENDED_FOR_EVALUATION:
            raise ConflictError("the session has not finished")
        clip = self._catalog.get(self._repo.get_source(session.source_id).sample_id)
        try:
            truth = load_truth(clip.truth_path)
        except TruthError:
            return {"available": False}
        predicted = self._all_events(session_id)
        expected = [e for e in truth.events if e.frame <= session.last_frame]
        tolerance = round(TOLERANCE_SECONDS * truth.fps)
        matched = match_events(expected, predicted, tolerance)
        errors = count_errors(expected, predicted)
        events = [
            {"frame": e.frame, "mediaSeconds": round(e.frame / truth.fps, 2), "direction": e.direction.value,
             "outcome": "matched" if ok else "false_positive"}
            for e, ok in zip(predicted, matched.predicted_matched, strict=True)
        ] + [
            {"frame": e.frame, "mediaSeconds": round(e.frame / truth.fps, 2), "direction": e.direction.value,
             "outcome": "missed"}
            for e, ok in zip(expected, matched.truth_matched, strict=True) if not ok
        ]  # fmt: skip
        return {
            "available": True,
            "annotation": clip.annotation,
            "toleranceSeconds": TOLERANCE_SECONDS,
            "truth": {"in": errors.entry_truth, "out": errors.exit_truth},
            "predicted": {"in": errors.entry_predicted, "out": errors.exit_predicted},
            "entryAbsError": errors.entry_absolute_error,
            "exitAbsError": errors.exit_absolute_error,
            "entryPercentError": errors.entry_percent_error,
            "exitPercentError": errors.exit_percent_error,
            "matchedEvents": matched.true_positives,
            "falsePositives": matched.false_positives,
            "missedCrossings": matched.false_negatives,
            "directionSwaps": matched.direction_swaps,
            "events": sorted(events, key=lambda e: (e["frame"], str(e["direction"]))),
        }

    def _all_events(self, session_id: str) -> list[EventRecord]:
        found: list[EventRecord] = []
        cursor: str | None = None
        while True:
            page, cursor = self._repo.list_events(session_id, _EVENT_PAGE, cursor)
            found += [EventRecord(e.frame_index, Direction(e.direction)) for e in page]
            if cursor is None:
                return found
