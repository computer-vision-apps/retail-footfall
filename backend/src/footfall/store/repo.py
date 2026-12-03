"""Repository: every query is parameterized, every list is bounded, every write that can race is conditional."""

import datetime
import sqlite3
import uuid
from collections.abc import Callable
from typing import Any

from footfall.store.db import Database
from footfall.store.records import AdjustmentRow, EventRow, HealthRow, SessionRow, SourceRow
from footfall.version import ALGORITHM_VERSION, LEGACY_ALGORITHM_VERSION, LEGACY_MOTION_MODEL_VERSION

Clock = Callable[[], datetime.datetime]
LOCAL_OWNER = "local"  # a local install has one operator; a public demo gives every visitor their own owner id
_EVENT_NAMESPACE = uuid.UUID("7b6ad6a2-6b7c-4d0f-9d77-0d6f4f2f7c11")
_RESUMABLE = ("QUEUED", "INTERRUPTED")
_ENDED = ("COMPLETED", "STOPPED", "FAILED", "INTERRUPTED")
_MAX_ADJUSTMENT = 1000
_MAX_PAGE = 500
_MAX_EVENT_ID_CHARS = 64


class NotFoundError(LookupError):
    """The record does not exist."""


class ConflictError(RuntimeError):
    """The write conflicts with current state (stale version or illegal transition)."""


class LimitError(RuntimeError):
    """A configured bound would be exceeded."""


def utcnow() -> datetime.datetime:
    return datetime.datetime.now(datetime.UTC)


def iso(moment: datetime.datetime) -> str:
    utc = moment.astimezone(datetime.UTC)
    return f"{utc:%Y-%m-%dT%H:%M:%S}.{utc.microsecond // 1000:03d}Z"


def _page(limit: int) -> int:
    return max(1, min(limit, _MAX_PAGE))


class Repository:  # ruff: ignore[too-many-public-methods] - the one persistence boundary; split by aggregate if it grows
    def __init__(
        self,
        database: Database,
        *,
        clock: Clock = utcnow,
        max_sessions: int = 1000,
        max_events_per_session: int = 100_000,
        max_sources: int = 100,
    ) -> None:
        self._db = database
        self._clock = clock
        self._max_sessions = max_sessions
        self._max_events = max_events_per_session
        self._max_sources = max_sources

    # ---- sources -------------------------------------------------------------------------------------------
    def create_source(  # ruff: ignore[too-many-arguments] - the fields of one source row, all keyword-only
        self, *, owner: str, name: str, sample_id: str, config_json: str, timezone: str, retention_days: int = 30,
        kind: str = "sample",
    ) -> SourceRow:  # fmt: skip
        source_id = str(uuid.uuid4())
        with self._db.connect() as conn:
            if conn.execute("SELECT count(*) FROM sources").fetchone()[0] >= self._max_sources:
                raise LimitError("too many sources")
            conn.execute(
                "INSERT INTO sources VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?)",
                (source_id, name, kind, sample_id, owner, config_json, timezone, retention_days, iso(self._clock())),
            )
        return self.get_source(source_id)

    def get_source(self, source_id: str) -> SourceRow:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM sources WHERE source_id = ?", (source_id,)).fetchone()
        if row is None:
            raise NotFoundError("source not found")
        return SourceRow(
            row["source_id"], row["name"], row["kind"], row["sample_id"], row["config_version"],
            row["config_json"], row["timezone"], row["retention_days"], row["created_at_utc"],
        )  # fmt: skip

    def get_owned_source(self, source_id: str, owner: str) -> SourceRow:
        """A source that exists and belongs to ``owner``; someone else's is reported as not found."""
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM sources WHERE source_id = ? AND owner_id = ?", (source_id, owner)
            ).fetchone()
        if row is None:
            raise NotFoundError("source not found")
        return self.get_source(source_id)

    def list_sources(self, owner: str, limit: int, after: str | None) -> tuple[list[SourceRow], str | None]:
        floor = after or ""
        with self._db.connect() as conn:
            ids = [
                r[0]
                for r in conn.execute(
                    "SELECT source_id FROM sources WHERE owner_id = ? AND source_id > ? ORDER BY source_id LIMIT ?",
                    (owner, floor, _page(limit) + 1),
                )
            ]
        page = ids[: _page(limit)]
        return [self.get_source(i) for i in page], (page[-1] if len(ids) > len(page) else None)

    def update_source_config(self, source_id: str, config_json: str, *, expected_version: int) -> int:
        with self._db.connect() as conn:
            cursor = conn.execute(
                "UPDATE sources SET config_json = ?, config_version = config_version + 1 "
                "WHERE source_id = ? AND config_version = ?",
                (config_json, source_id, expected_version),
            )
            if cursor.rowcount == 1:
                return expected_version + 1
            exists = conn.execute("SELECT 1 FROM sources WHERE source_id = ?", (source_id,)).fetchone()
        if exists is None:
            raise NotFoundError("source not found")
        raise ConflictError("source configuration changed since it was read")

    def delete_source(self, source_id: str) -> None:
        with self._db.connect() as conn:
            conn.execute("DELETE FROM sources WHERE source_id = ?", (source_id,))

    # ---- sessions ------------------------------------------------------------------------------------------
    def create_session(
        self, *, source_id: str, initial_occupancy: int, model_version: str, line_config_json: str, speed: float = 0.0
    ) -> SessionRow:
        source = self.get_source(source_id)
        session_id = str(uuid.uuid4())
        with self._db.connect() as conn:
            if conn.execute("SELECT count(*) FROM count_sessions").fetchone()[0] >= self._max_sessions:
                raise LimitError("too many sessions")
            conn.execute(
                "INSERT INTO count_sessions (session_id, source_id, started_at_utc, model_version, line_config_json, "
                "config_version, initial_occupancy, status, speed) VALUES (?, ?, ?, ?, ?, ?, ?, 'QUEUED', ?)",
                (session_id, source_id, iso(self._clock()), model_version, line_config_json,
                 source.config_version, initial_occupancy, speed),
            )  # fmt: skip
        return self.get_session(session_id)

    def get_session(self, session_id: str) -> SessionRow:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM count_sessions WHERE session_id = ?", (session_id,)).fetchone()
        if row is None:
            raise NotFoundError("session not found")
        return _session(row)

    def get_owned_session(self, session_id: str, owner: str) -> SessionRow:
        """A session that exists and belongs to ``owner`` (through its source); anyone else's is not found."""
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT s.* FROM count_sessions s JOIN sources o ON o.source_id = s.source_id "
                "WHERE s.session_id = ? AND o.owner_id = ?",
                (session_id, owner),
            ).fetchone()
        if row is None:
            raise NotFoundError("session not found")
        return _session(row)

    def list_sessions(self, owner: str, limit: int) -> list[SessionRow]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT s.* FROM count_sessions s JOIN sources o ON o.source_id = s.source_id WHERE o.owner_id = ? "
                "ORDER BY s.started_at_utc DESC, s.session_id LIMIT ?",
                (owner, _page(limit)),
            ).fetchall()
        return [_session(r) for r in rows]

    def mark_running(self, session_id: str, *, frames_total: int, fps: float, speed: float) -> None:
        with self._db.connect() as conn:
            cursor = conn.execute(
                "UPDATE count_sessions SET status = 'RUNNING', frames_total = ?, fps = ?, speed = ?, "
                "ended_at_utc = NULL, error_code = NULL WHERE session_id = ? AND status IN (?, ?)",
                (frames_total, fps, speed, session_id, *_RESUMABLE),
            )
        if cursor.rowcount != 1:
            self.get_session(session_id)  # raises NotFound for a missing session
            raise ConflictError("session cannot be started from its current status")

    def update_progress(self, session_id: str, *, last_frame: int, stats_json: str) -> None:
        with self._db.connect() as conn:
            conn.execute(
                "UPDATE count_sessions SET last_frame = ?, stats_json = ? WHERE session_id = ?",
                (last_frame, stats_json, session_id),
            )

    def finish_session(self, session_id: str, status: str, *, error_code: str | None) -> None:
        if status not in _ENDED:
            raise ValueError("status is not an ending status")
        with self._db.connect() as conn:
            conn.execute(
                "UPDATE count_sessions SET status = ?, error_code = ?, ended_at_utc = ? WHERE session_id = ?",
                (status, error_code, iso(self._clock()), session_id),
            )

    def delete_session(self, session_id: str) -> None:
        with self._db.connect() as conn:
            conn.execute("DELETE FROM count_sessions WHERE session_id = ?", (session_id,))

    def has_live_sessions(self, source_id: str) -> bool:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM count_sessions WHERE source_id = ? AND status IN ('QUEUED', 'RUNNING') LIMIT 1",
                (source_id,),
            ).fetchone()
        return row is not None

    def interrupt_running(self) -> int:
        """At startup: a session still marked RUNNING lost its worker (crash/kill) and is resumable."""
        with self._db.connect() as conn:
            return conn.execute(
                "UPDATE count_sessions SET status = 'INTERRUPTED', ended_at_utc = ? WHERE status = 'RUNNING'",
                (iso(self._clock()),),
            ).rowcount

    # ---- events --------------------------------------------------------------------------------------------
    # Keyword-only fields of one event row; a wrapper object would only rename them.
    def insert_event(  # ruff: ignore[too-many-arguments]
        self, session_id: str, *, frame_index: int, track_id: int, direction: str, confidence: float,
        media_seconds: float, track_hits: int | None = None,
    ) -> bool:  # fmt: skip
        """Idempotent: the event ID is derived from its identity, so replaying a frame cannot add a second row."""
        event_id = str(uuid.uuid5(_EVENT_NAMESPACE, f"{session_id}:{frame_index}:{track_id}:{direction}"))
        session = self.get_session(session_id)
        started = datetime.datetime.fromisoformat(session.started_at_utc)
        occurred = iso(started + datetime.timedelta(seconds=media_seconds))
        algorithm = (
            LEGACY_ALGORITHM_VERSION if session.model_version == LEGACY_MOTION_MODEL_VERSION else ALGORITHM_VERSION
        )
        with self._db.connect() as conn:
            cursor = conn.execute(
                "INSERT OR IGNORE INTO crossing_events VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (event_id, session_id, session.source_id, track_id, direction, occurred, frame_index,
                 confidence, algorithm, track_hits),
            )  # fmt: skip
            if cursor.rowcount == 0:
                return False
            total = conn.execute("SELECT count(*) FROM crossing_events WHERE session_id = ?", (session_id,)).fetchone()[
                0
            ]
            if total > self._max_events:
                raise LimitError("event history limit reached for this session")
        return True

    def counts(self, session_id: str) -> tuple[int, int]:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT coalesce(sum(direction = 'IN'), 0), coalesce(sum(direction = 'OUT'), 0) "
                "FROM crossing_events WHERE session_id = ?",
                (session_id,),
            ).fetchone()
        return int(row[0]), int(row[1])

    def bucket_counts(self, session_id: str, frames_per_bucket: int, limit: int) -> list[tuple[int, int, int]]:
        """(bucket index, entered, exited) grouped by frame range, in frame order, at most ``limit`` buckets."""
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT frame_index / ? AS bucket, sum(direction = 'IN'), sum(direction = 'OUT') "
                "FROM crossing_events WHERE session_id = ? GROUP BY bucket ORDER BY bucket LIMIT ?",
                (max(frames_per_bucket, 1), session_id, limit),
            ).fetchall()
        return [(int(r[0]), int(r[1]), int(r[2])) for r in rows]

    def last_event_frame(self, session_id: str) -> int | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT max(frame_index) FROM crossing_events WHERE session_id = ?", (session_id,)
            ).fetchone()
        return None if row[0] is None else int(row[0])

    def last_event_at(self, session_id: str) -> str | None:
        with self._db.connect() as conn:
            row = conn.execute(
                "SELECT max(occurred_at_utc) FROM crossing_events WHERE session_id = ?", (session_id,)
            ).fetchone()
        return None if row[0] is None else str(row[0])

    def list_events(self, session_id: str, limit: int, after: str | None) -> tuple[list[EventRow], str | None]:
        frame, event_id = _parse_cursor(after)
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM crossing_events WHERE session_id = ? AND (frame_index, event_id) > (?, ?) "
                "ORDER BY frame_index, event_id LIMIT ?",
                (session_id, frame, event_id, _page(limit) + 1),
            ).fetchall()
        page = rows[: _page(limit)]
        events = [_event(r) for r in page]
        more = len(rows) > len(page)
        return events, (f"{events[-1].frame_index}:{events[-1].event_id}" if more else None)

    # ---- adjustments, health, audit, retention --------------------------------------------------------------
    def add_adjustment(self, session_id: str, *, amount: int, reason: str, actor: str) -> AdjustmentRow:
        if amount == 0 or abs(amount) > _MAX_ADJUSTMENT:
            raise ValueError("amount must be non-zero and within +/-1000")
        self.get_session(session_id)
        adjustment_id = str(uuid.uuid4())
        with self._db.connect() as conn:
            conn.execute(
                "INSERT INTO occupancy_adjustments VALUES (?, ?, ?, ?, ?, ?)",
                (adjustment_id, session_id, amount, reason, actor, iso(self._clock())),
            )
        return next(a for a in self.list_adjustments(session_id) if a.adjustment_id == adjustment_id)

    def list_adjustments(self, session_id: str) -> list[AdjustmentRow]:
        with self._db.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM occupancy_adjustments WHERE session_id = ? ORDER BY at_utc, adjustment_id LIMIT 500",
                (session_id,),
            ).fetchall()
        return [AdjustmentRow(r["adjustment_id"], r["session_id"], r["amount"], r["reason"], r["actor"], r["at_utc"])
                for r in rows]  # fmt: skip

    def adjustment_total(self, session_id: str) -> int:
        with self._db.connect() as conn:
            return int(conn.execute(
                "SELECT coalesce(sum(amount), 0) FROM occupancy_adjustments WHERE session_id = ?", (session_id,)
            ).fetchone()[0])  # fmt: skip

    def set_health(
        self, source_id: str, *, status: str, last_frame_at: datetime.datetime | None, error_code: str | None
    ) -> None:
        stamp = None if last_frame_at is None else iso(last_frame_at)
        with self._db.connect() as conn:
            conn.execute(
                "INSERT INTO processing_health VALUES (?, ?, ?, ?, ?) ON CONFLICT (source_id) DO UPDATE SET "
                "last_frame_at_utc = coalesce(excluded.last_frame_at_utc, last_frame_at_utc), "
                "last_error_code = excluded.last_error_code, status = excluded.status, "
                "updated_at_utc = excluded.updated_at_utc",
                (source_id, stamp, error_code, status, iso(self._clock())),
            )

    def get_health(self, source_id: str) -> HealthRow:
        with self._db.connect() as conn:
            row = conn.execute("SELECT * FROM processing_health WHERE source_id = ?", (source_id,)).fetchone()
        if row is None:
            return HealthRow(source_id, "UNKNOWN", None, None, None)
        return HealthRow(
            source_id, row["status"], row["last_frame_at_utc"], row["last_error_code"], row["updated_at_utc"]
        )

    def audit(self, *, actor: str, action: str, resource: str, detail: str) -> None:
        with self._db.connect() as conn:
            conn.execute(
                "INSERT INTO audit_log (at_utc, actor, action, resource, detail) VALUES (?, ?, ?, ?, ?)",
                (iso(self._clock()), actor, action, resource, detail[:500]),
            )

    def audit_count(self) -> int:
        with self._db.connect() as conn:
            return int(conn.execute("SELECT count(*) FROM audit_log").fetchone()[0])

    def delete_sources_created_before(self, cutoff: datetime.datetime) -> int:
        """Public demo housekeeping: drop old sources with all their runs, except ones still counting."""
        with self._db.connect() as conn:
            return conn.execute(
                "DELETE FROM sources WHERE created_at_utc < ? AND source_id NOT IN "
                "(SELECT source_id FROM count_sessions WHERE status IN ('RUNNING', 'QUEUED'))",
                (iso(cutoff),),
            ).rowcount

    def purge(self, *, track_id_ttl_hours: float, retention_days: int) -> tuple[int, int]:
        """Forget ephemeral track IDs of ended sessions and delete sessions past retention. Returns both counts."""
        now = self._clock()
        track_cutoff = iso(now - datetime.timedelta(hours=track_id_ttl_hours))
        with self._db.connect() as conn:
            forgotten = conn.execute(
                "UPDATE crossing_events SET track_ephemeral_id = NULL WHERE track_ephemeral_id IS NOT NULL AND "
                "session_id IN (SELECT session_id FROM count_sessions WHERE status NOT IN ('RUNNING', 'QUEUED') "
                "AND started_at_utc < ?)",
                (track_cutoff,),
            ).rowcount
            deleted = conn.execute(
                "DELETE FROM count_sessions WHERE status NOT IN ('RUNNING', 'QUEUED') AND ended_at_utc IS NOT NULL "
                "AND ended_at_utc < strftime('%Y-%m-%dT%H:%M:%fZ', ?, '-' || min(?, "
                "(SELECT retention_days FROM sources "
                "WHERE sources.source_id = count_sessions.source_id)) || ' days')",
                (iso(now), retention_days),
            ).rowcount
        return forgotten, deleted


def _parse_cursor(cursor: str | None) -> tuple[int, str]:
    if cursor is None:
        return -1, ""
    frame, _, event_id = cursor.partition(":")
    if not frame.isdigit() or len(event_id) > _MAX_EVENT_ID_CHARS:
        raise ValueError("invalid cursor")
    return int(frame), event_id


def _session(row: sqlite3.Row) -> SessionRow:
    fields: dict[str, Any] = dict(row)
    return SessionRow(**fields)


def _event(row: sqlite3.Row) -> EventRow:
    return EventRow(
        row["event_id"], row["session_id"], row["track_ephemeral_id"], row["direction"], row["occurred_at_utc"],
        row["frame_index"], row["confidence"], row["algorithm_version"], row["track_hits"],
    )  # fmt: skip
