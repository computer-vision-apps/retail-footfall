"""SQLite persistence: migrations, constraints, idempotent events, optimistic concurrency and retention."""

import contextlib
import datetime
import sqlite3
from pathlib import Path

import pytest

from footfall.store.db import Database, SchemaTooNewError, StoreError, latest_version
from footfall.store.repo import LOCAL_OWNER, ConflictError, LimitError, NotFoundError, Repository

LINE = '{"line":{"ax":0.6,"ay":0.42,"bx":0.4,"by":0.98,"entrySide":"left"}}'


class Clock:
    def __init__(self) -> None:
        self.now = datetime.datetime(2026, 11, 10, 12, 0, 0, tzinfo=datetime.UTC)

    def __call__(self) -> datetime.datetime:
        return self.now

    def advance(self, **kwargs: float) -> None:
        self.now += datetime.timedelta(**kwargs)


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def repo(tmp_path: Path, clock: Clock) -> Repository:
    database = Database(tmp_path / "f.db")
    database.migrate()
    return Repository(database, clock=clock, max_sessions=3, max_events_per_session=5, max_sources=3)


def make_source(repo: Repository, name: str = "Door 1") -> str:
    return repo.create_source(
        owner=LOCAL_OWNER, name=name, sample_id="clear_single", config_json=LINE, timezone="America/Chicago"
    ).source_id


def test_migrating_an_empty_database_creates_the_schema(tmp_path: Path) -> None:
    database = Database(tmp_path / "x.db")
    database.migrate()
    with database.connect() as conn:
        tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    assert {"sources", "count_sessions", "crossing_events", "occupancy_adjustments", "processing_health"} <= tables


def test_migrating_twice_is_a_no_op(tmp_path: Path) -> None:
    database = Database(tmp_path / "x.db")
    database.migrate()
    database.migrate()
    with database.connect() as conn:
        assert conn.execute("pragma user_version").fetchone()[0] == latest_version()


def test_a_database_from_a_newer_app_is_refused_not_downgraded(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    with contextlib.closing(sqlite3.connect(path)) as conn:
        conn.execute("pragma user_version = 99")
    with pytest.raises(SchemaTooNewError):
        Database(path).migrate()


def test_a_corrupt_database_is_reported_clearly(tmp_path: Path) -> None:
    path = tmp_path / "x.db"
    path.write_bytes(b"this is not a sqlite database at all" * 40)
    with pytest.raises(StoreError, match="database"):
        Database(path).migrate()


def test_foreign_keys_are_enforced(repo: Repository) -> None:
    with pytest.raises(NotFoundError):
        repo.create_session(source_id="missing", initial_occupancy=0, model_version="v", line_config_json=LINE)


def test_a_source_round_trips_with_version_one(repo: Repository) -> None:
    source = repo.get_source(make_source(repo))
    assert (source.name, source.config_version, source.sample_id) == ("Door 1", 1, "clear_single")


def test_updating_the_line_bumps_the_version_and_rejects_a_stale_one(repo: Repository) -> None:
    source_id = make_source(repo)
    assert repo.update_source_config(source_id, '{"line":{}}', expected_version=1) == 2
    with pytest.raises(ConflictError):
        repo.update_source_config(source_id, '{"line":{}}', expected_version=1)


def test_updating_a_missing_source_is_not_found(repo: Repository) -> None:
    with pytest.raises(NotFoundError):
        repo.update_source_config("nope", "{}", expected_version=1)


def test_the_source_count_is_bounded(repo: Repository) -> None:
    for index in range(3):
        make_source(repo, f"s{index}")
    with pytest.raises(LimitError):
        make_source(repo, "one too many")


def test_sources_list_is_paginated_and_stable(repo: Repository) -> None:
    ids = [make_source(repo, f"s{i}") for i in range(3)]
    first, cursor = repo.list_sources(LOCAL_OWNER, limit=2, after=None)
    rest, end = repo.list_sources(LOCAL_OWNER, limit=2, after=cursor)
    assert len(first) == 2
    assert sorted(s.source_id for s in first + rest) == sorted(ids)
    assert end is None


def new_session(repo: Repository) -> str:
    source_id = (
        make_source(repo)
        if not repo.list_sources(LOCAL_OWNER, limit=1, after=None)[0]
        else repo.list_sources(LOCAL_OWNER, 1, None)[0][0].source_id
    )
    return repo.create_session(
        source_id=source_id, initial_occupancy=2, model_version="m1", line_config_json=LINE
    ).session_id


def test_a_session_starts_queued_and_records_its_config(repo: Repository) -> None:
    session = repo.get_session(new_session(repo))
    assert (session.status, session.initial_occupancy, session.model_version) == ("QUEUED", 2, "m1")


def test_the_session_count_is_bounded(repo: Repository) -> None:
    for _ in range(3):
        new_session(repo)
    with pytest.raises(LimitError):
        new_session(repo)


def test_status_progress_and_stats_are_persisted(repo: Repository) -> None:
    session_id = new_session(repo)
    repo.mark_running(session_id, frames_total=600, fps=12.0, speed=4.0)
    repo.update_progress(session_id, last_frame=120, stats_json='{"x":1}')
    session = repo.get_session(session_id)
    assert (session.status, session.last_frame, session.frames_total, session.fps) == ("RUNNING", 120, 600, 12.0)
    repo.finish_session(session_id, "COMPLETED", error_code=None)
    finished = repo.get_session(session_id)
    assert finished.status == "COMPLETED"
    assert finished.ended_at_utc is not None


def test_a_finished_session_cannot_go_back_to_running(repo: Repository) -> None:
    session_id = new_session(repo)
    repo.finish_session(session_id, "STOPPED", error_code=None)
    with pytest.raises(ConflictError):
        repo.mark_running(session_id, frames_total=1, fps=1.0, speed=0)


# Scenario [REL-03] (docs/testing.md)
def test_inserting_the_same_event_twice_stores_one_row(repo: Repository) -> None:
    session_id = new_session(repo)
    assert repo.insert_event(session_id, frame_index=40, track_id=3, direction="IN", confidence=0.8, media_seconds=3.3)
    assert not repo.insert_event(
        session_id, frame_index=40, track_id=3, direction="IN", confidence=0.8, media_seconds=3.3
    )
    assert repo.counts(session_id) == (1, 0)


def test_the_same_frame_and_track_in_the_other_direction_is_a_different_event(repo: Repository) -> None:
    session_id = new_session(repo)
    repo.insert_event(session_id, frame_index=40, track_id=3, direction="IN", confidence=0.8, media_seconds=3.3)
    repo.insert_event(session_id, frame_index=40, track_id=3, direction="OUT", confidence=0.8, media_seconds=3.3)
    assert repo.counts(session_id) == (1, 1)


def test_event_history_per_session_is_bounded(repo: Repository) -> None:
    session_id = new_session(repo)
    for frame in range(5):
        repo.insert_event(session_id, frame_index=frame, track_id=1, direction="IN", confidence=0.9, media_seconds=0.0)
    with pytest.raises(LimitError):
        repo.insert_event(session_id, frame_index=99, track_id=1, direction="IN", confidence=0.9, media_seconds=0.0)


def test_events_are_paginated_by_a_stable_cursor(repo: Repository) -> None:
    session_id = new_session(repo)
    for frame in (30, 10, 20):
        repo.insert_event(
            session_id, frame_index=frame, track_id=1, direction="IN", confidence=0.9, media_seconds=frame / 10
        )
    first, cursor = repo.list_events(session_id, limit=2, after=None)
    rest, end = repo.list_events(session_id, limit=2, after=cursor)
    assert [e.frame_index for e in first + rest] == [10, 20, 30]
    assert end is None


def test_event_times_are_utc_from_the_session_start_plus_media_time(repo: Repository) -> None:
    session_id = new_session(repo)
    repo.insert_event(session_id, frame_index=12, track_id=1, direction="IN", confidence=0.9, media_seconds=5.5)
    (event,), _ = repo.list_events(session_id, limit=10, after=None)
    assert event.occurred_at_utc == "2026-11-10T12:00:05.500Z"


def test_adjustments_are_summed_and_audited(repo: Repository) -> None:
    session_id = new_session(repo)
    repo.add_adjustment(session_id, amount=-2, reason="counted twice at the door", actor="local")
    repo.add_adjustment(session_id, amount=1, reason="missed a stroller", actor="local")
    assert repo.adjustment_total(session_id) == -1
    assert len(repo.list_adjustments(session_id)) == 2


@pytest.mark.parametrize("amount", [0, 5000, -5000])
def test_adjustment_amounts_are_validated(repo: Repository, amount: int) -> None:
    with pytest.raises(ValueError, match="amount"):
        repo.add_adjustment(new_session(repo), amount=amount, reason="x", actor="local")


def test_health_is_upserted_per_source(repo: Repository, clock: Clock) -> None:
    source_id = make_source(repo)
    repo.set_health(source_id, status="RUNNING", last_frame_at=clock(), error_code=None)
    clock.advance(seconds=3)
    repo.set_health(source_id, status="FAILED", last_frame_at=None, error_code="source_unavailable")
    health = repo.get_health(source_id)
    assert (health.status, health.last_error_code) == ("FAILED", "source_unavailable")


def test_health_for_a_source_that_never_ran_is_unknown(repo: Repository) -> None:
    assert repo.get_health(make_source(repo)).status == "UNKNOWN"


# Scenario [DEL-03] (docs/testing.md)
def test_purge_forgets_track_ids_and_deletes_expired_sessions(repo: Repository, clock: Clock) -> None:
    session_id = new_session(repo)
    repo.insert_event(session_id, frame_index=1, track_id=7, direction="IN", confidence=0.9, media_seconds=0.1)
    repo.finish_session(session_id, "COMPLETED", error_code=None)
    clock.advance(hours=25)
    assert repo.purge(track_id_ttl_hours=24, retention_days=30) == (1, 0)
    (event,), _ = repo.list_events(session_id, limit=5, after=None)
    assert event.track_id is None
    assert repo.counts(session_id) == (1, 0)  # the aggregate survives; only the ephemeral ID is forgotten
    clock.advance(days=31)
    assert repo.purge(track_id_ttl_hours=24, retention_days=30)[1] == 1
    with pytest.raises(NotFoundError):
        repo.get_session(session_id)


def test_deleting_a_source_removes_its_sessions_and_events(repo: Repository) -> None:
    session_id = new_session(repo)
    repo.insert_event(session_id, frame_index=1, track_id=1, direction="IN", confidence=0.9, media_seconds=0.0)
    source_id = repo.get_session(session_id).source_id
    repo.delete_source(source_id)
    with pytest.raises(NotFoundError):
        repo.get_session(session_id)


def test_audit_entries_are_appended(repo: Repository) -> None:
    repo.audit(actor="local", action="source.create", resource="s1", detail="x")
    assert repo.audit_count() == 1
