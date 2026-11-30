"""Backup and restore: a copy is only as good as the proof that it opens, matches and refuses damage."""

import contextlib
import hashlib
import json
import sqlite3
import threading
from pathlib import Path

import pytest

from footfall.store.backup import REQUIRED_TABLES, BackupError, backup, main, restore, verify
from footfall.store.db import Database, SchemaTooNewError, latest_version
from footfall.store.repo import Repository

LINE = '{"line":{"ax":0.6,"ay":0.42,"bx":0.4,"by":0.98,"entrySide":"left"}}'


def populate(path: Path, events: int = 6) -> tuple[Repository, str]:
    database = Database(path)
    database.migrate()
    repo = Repository(database)
    source = repo.create_source(name="Door", sample_id="clear_single", config_json=LINE, timezone="America/Chicago")
    session = repo.create_session(
        source_id=source.source_id, initial_occupancy=2, model_version="m", line_config_json=LINE
    )
    for frame in range(events):
        direction = "IN" if frame % 3 else "OUT"
        repo.insert_event(session.session_id, frame_index=frame, track_id=frame, direction=direction,
                          confidence=0.9, media_seconds=frame / 12)  # fmt: skip
    return repo, session.session_id


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def live(tmp_path: Path) -> tuple[Path, Repository, str]:
    path = tmp_path / "footfall.db"
    repo, session_id = populate(path)
    return path, repo, session_id


def test_a_backup_is_one_verified_file_with_the_same_contents(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, repo, session_id = live
    report = backup(path, tmp_path / "out" / "copy.db")
    assert report.file == "copy.db"
    assert report.schema_version == latest_version()
    assert report.rows["crossing_events"] == 6
    assert report.rows.keys() >= REQUIRED_TABLES
    assert sorted(p.name for p in (tmp_path / "out").iterdir()) == ["copy.db"]  # no log files, no temporary leftovers
    assert verify(tmp_path / "out" / "copy.db") == report
    assert repo.counts(session_id) == (4, 2)


# Scenario [DEL-04] (docs/test-scenarios.md)
def test_restoring_into_an_empty_place_reproduces_the_counts(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, repo, session_id = live
    repo.add_adjustment(session_id, amount=-1, reason="staff entrance", actor="local")
    backup(path, tmp_path / "copy.db")
    restore(tmp_path / "copy.db", tmp_path / "fresh" / "footfall.db")
    reopened = Database(tmp_path / "fresh" / "footfall.db")
    reopened.migrate()
    restored = Repository(reopened)
    assert restored.counts(session_id) == repo.counts(session_id)
    assert restored.adjustment_total(session_id) == -1
    assert [e.event_id for e in restored.list_events(session_id, 100, None)[0]] == [
        e.event_id for e in repo.list_events(session_id, 100, None)[0]
    ]
    assert restored.get_session(session_id).initial_occupancy == 2


# Scenario [REL-03][DEL-04] (docs/test-scenarios.md)
def test_replaying_an_event_after_a_restore_still_adds_nothing(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, _, session_id = live
    backup(path, tmp_path / "copy.db")
    restore(tmp_path / "copy.db", tmp_path / "again.db")
    restored = Repository(Database(tmp_path / "again.db"))
    before = restored.counts(session_id)
    assert not restored.insert_event(
        session_id, frame_index=1, track_id=1, direction="IN", confidence=0.9, media_seconds=0.0
    )
    assert restored.counts(session_id) == before


def test_an_existing_destination_is_refused_unless_replacing_is_asked_for(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, repo, session_id = live
    target = tmp_path / "copy.db"
    backup(path, target)
    first = digest(target)
    repo.insert_event(session_id, frame_index=99, track_id=9, direction="IN", confidence=0.9, media_seconds=8.0)
    with pytest.raises(BackupError, match="already exists"):
        backup(path, target)
    assert digest(target) == first  # a refused backup changes nothing
    backup(path, target, overwrite=True)
    assert digest(target) != first
    assert digest(tmp_path / "copy.db.previous") == first  # the replaced file is kept, not destroyed
    assert verify(target).rows["crossing_events"] == 7


def test_the_database_cannot_be_its_own_destination_and_a_missing_one_is_reported(tmp_path: Path) -> None:
    with pytest.raises(BackupError, match="not found"):
        backup(tmp_path / "missing.db", tmp_path / "x.db")
    path = tmp_path / "footfall.db"
    populate(path)
    with pytest.raises(BackupError, match="itself"):
        backup(path, path, overwrite=True)
    assert verify(path).rows["crossing_events"] == 6


def page_of(path: Path, where: str) -> tuple[int, int]:
    with contextlib.closing(sqlite3.connect(path)) as conn:
        root = int(conn.execute(f"SELECT rootpage FROM sqlite_master WHERE {where}").fetchone()[0])
        return root, int(conn.execute("PRAGMA page_size").fetchone()[0])


def damaged(path: Path, how: str) -> Path:
    data = bytearray(path.read_bytes())
    if how == "garbage":
        data = bytearray(b"this is not a database " * 200)
    elif how == "truncated":
        data = data[: len(data) // 2]
    elif how == "flipped":  # break the cell pointers on the page that holds the events
        root, size = page_of(path, "name = 'crossing_events'")
        start = (root - 1) * size + 8
        data[start : start + 16] = b"\xff" * 16
    elif how == "index":  # change one key inside the unique index, so the index no longer matches the table
        root, size = page_of(path, "name = 'ix_events_session_frame'")
        with contextlib.closing(sqlite3.connect(path)) as conn:
            session_id = str(conn.execute("SELECT session_id FROM count_sessions").fetchone()[0])
        at = data.find(session_id.encode(), (root - 1) * size, root * size)
        assert at > 0
        data[at] ^= 0x01
    out = path.with_name(f"{how}.db")
    out.write_bytes(bytes(data))
    return out


def test_an_index_that_disagrees_with_its_table_fails_the_integrity_check(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, _, _ = live
    backup(path, tmp_path / "good.db")
    with pytest.raises(BackupError, match="integrity check failed"):
        verify(damaged(tmp_path / "good.db", "index"))


@pytest.mark.parametrize("how", ["garbage", "truncated", "flipped", "index"])
# Scenario [DEL-05] (docs/test-scenarios.md)
def test_a_damaged_file_is_refused_as_a_backup_and_as_a_restore_source(
    live: tuple[Path, Repository, str], tmp_path: Path, how: str
) -> None:
    path, _, _ = live
    backup(path, tmp_path / "good.db")
    bad = damaged(tmp_path / "good.db", how)
    with pytest.raises(BackupError):
        verify(bad)
    target = tmp_path / "restored.db"
    with pytest.raises(BackupError):
        restore(bad, target)
    assert not target.exists()
    assert [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")] == []


# Scenario [DEL-05] (docs/test-scenarios.md)
def test_a_backup_from_a_newer_schema_is_refused_not_downgraded(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, _, _ = live
    backup(path, tmp_path / "copy.db")
    with contextlib.closing(sqlite3.connect(tmp_path / "copy.db")) as conn:
        conn.execute("PRAGMA user_version = 99")
    with pytest.raises(SchemaTooNewError):
        verify(tmp_path / "copy.db")
    with pytest.raises(SchemaTooNewError):
        restore(tmp_path / "copy.db", tmp_path / "target.db")


def test_a_valid_sqlite_file_from_another_program_is_refused(tmp_path: Path) -> None:
    other = tmp_path / "other.db"
    with contextlib.closing(sqlite3.connect(other)) as conn:
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY)")
    with pytest.raises(BackupError, match="not a database written by this application"):
        verify(other)


def test_rows_that_point_at_nothing_are_caught(live: tuple[Path, Repository, str], tmp_path: Path) -> None:
    path, _, _ = live
    backup(path, tmp_path / "copy.db")
    with contextlib.closing(sqlite3.connect(tmp_path / "copy.db")) as conn:
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.execute("DELETE FROM count_sessions")
        conn.commit()
    with pytest.raises(BackupError, match="refer to rows that do not exist"):
        verify(tmp_path / "copy.db")


def test_restore_never_touches_the_backup_and_keeps_what_it_replaces(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, repo, session_id = live
    backup(path, tmp_path / "copy.db")
    before_backup = digest(tmp_path / "copy.db")
    repo.insert_event(session_id, frame_index=50, track_id=50, direction="OUT", confidence=0.9, media_seconds=4.0)
    backup(path, tmp_path / "newer.db")
    with pytest.raises(BackupError, match="already exists"):
        restore(tmp_path / "copy.db", tmp_path / "newer.db")
    newer_digest = digest(tmp_path / "newer.db")
    restore(tmp_path / "copy.db", tmp_path / "newer.db", overwrite=True)
    assert digest(tmp_path / "copy.db") == before_backup
    assert digest(tmp_path / "newer.db.previous") == newer_digest
    assert verify(tmp_path / "newer.db").rows["crossing_events"] == 6


# Scenario [DEL-05] (docs/test-scenarios.md)
def test_a_target_with_unmerged_log_data_is_refused_even_when_replacing_is_asked_for(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, _, _ = live
    backup(path, tmp_path / "copy.db")
    target = tmp_path / "target.db"
    backup(path, target)
    (tmp_path / "target.db-wal").write_bytes(b"x" * 64)
    with pytest.raises(BackupError, match="stop the app"):
        restore(tmp_path / "copy.db", target, overwrite=True)
    assert not (tmp_path / "target.db.previous").exists()


# Scenario [DEL-04] (docs/test-scenarios.md)
def test_a_backup_taken_while_the_app_is_writing_is_consistent(
    live: tuple[Path, Repository, str], tmp_path: Path
) -> None:
    path, repo, session_id = live
    stop = threading.Event()
    written = [6]

    def write() -> None:
        frame = 100
        while not stop.is_set() and frame < 2000:
            repo.insert_event(
                session_id, frame_index=frame, track_id=frame, direction="IN", confidence=0.9, media_seconds=0.0
            )
            written[0] += 1
            frame += 1

    writer = threading.Thread(target=write)
    writer.start()
    try:
        reports = [backup(path, tmp_path / f"copy{n}.db") for n in range(5)]
    finally:
        stop.set()
        writer.join()
    for report in reports:
        assert 6 <= report.rows["crossing_events"] <= written[0]  # a whole number of committed events, never torn
    assert [r.rows["crossing_events"] for r in reports] == sorted(r.rows["crossing_events"] for r in reports)


# Scenario [DEL-04] (docs/test-scenarios.md)
def test_the_command_line_backs_up_verifies_and_restores(live: tuple[Path, Repository, str], tmp_path: Path,
                                                         capsys: pytest.CaptureFixture[str]) -> None:  # fmt: skip
    path, _, _ = live
    copy, target = tmp_path / "copy.db", tmp_path / "restored.db"
    assert main(["backup", "--db", str(path), "--to", str(copy)]) == 0
    assert json.loads(capsys.readouterr().out)["rows"]["crossing_events"] == 6
    assert main(["verify", str(copy)]) == 0
    capsys.readouterr()
    assert main(["restore", "--from", str(copy), "--db", str(target)]) == 0
    assert json.loads(capsys.readouterr().out)["file"] == "restored.db"
    assert main(["restore", "--from", str(copy), "--db", str(target)]) == 1
    assert "already exists" in capsys.readouterr().err


def test_the_command_line_reports_a_refusal_in_words_and_never_prints_a_directory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert main(["verify", str(tmp_path / "missing.db")]) == 1
    captured = capsys.readouterr()
    assert captured.err.startswith("refused: the file was not found")
    assert str(tmp_path) not in captured.err + captured.out
