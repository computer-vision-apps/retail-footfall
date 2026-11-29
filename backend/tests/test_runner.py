"""The session runner: durable counts, pacing, stop, crash recovery and failure states that never read as zero."""

import json
import shutil
import time
from pathlib import Path

import pytest
from conftest import Stack, build_stack

from footfall.service.manager import SessionManager
from footfall.store.repo import ConflictError, LimitError


def event_keys(stack: Stack, session_id: str) -> list[tuple[int, int | None, str]]:
    events, _ = stack.repo.list_events(session_id, limit=500, after=None)
    return [(e.frame_index, e.track_id, e.direction) for e in events]


def test_a_run_to_the_end_persists_counts_progress_and_health(stack: Stack) -> None:
    session_id = stack.session(stack.source())
    stack.manager.start(session_id)
    assert stack.wait(session_id) == "COMPLETED"
    assert stack.repo.counts(session_id) == (1, 1)
    session = stack.repo.get_session(session_id)
    assert session.frames_total == 215
    assert session.last_frame == 214
    assert json.loads(session.stats_json or "{}")["framesProcessed"] == 215
    assert stack.repo.get_health(session.source_id).status == "COMPLETED"


def test_a_finished_run_keeps_its_last_annotated_preview(stack: Stack) -> None:
    session_id = stack.session(stack.source())
    stack.manager.start(session_id)
    stack.wait(session_id)
    jpeg = stack.manager.preview(session_id)
    assert jpeg is not None
    assert jpeg[:2] == b"\xff\xd8"


# Scenario [RUN-06] (docs/test-scenarios.md)
def test_pacing_makes_a_run_take_about_media_time_over_speed(stack: Stack) -> None:
    session_id = stack.session(stack.source(), speed=40.0)
    started = time.monotonic()
    stack.manager.start(session_id)
    assert stack.wait(session_id) == "COMPLETED"
    elapsed = time.monotonic() - started
    assert 0.3 <= elapsed < 15  # 17.9 s of video at 40x is ~0.45 s; decode and startup dominate the upper end


# Scenario [RUN-03] (docs/test-scenarios.md)
def test_stop_ends_a_paced_run_and_is_idempotent(stack: Stack) -> None:
    session_id = stack.session(stack.source(), speed=2.0)
    stack.manager.start(session_id)
    time.sleep(0.5)
    stack.manager.stop(session_id)
    assert stack.wait(session_id) == "STOPPED"
    stack.manager.stop(session_id)
    assert stack.repo.get_session(session_id).status == "STOPPED"
    assert stack.repo.get_session(session_id).last_frame < 214


def test_stopping_a_session_that_never_started_ends_it_cleanly(stack: Stack) -> None:
    session_id = stack.session(stack.source())
    stack.manager.stop(session_id)
    assert stack.repo.get_session(session_id).status == "STOPPED"


def test_a_stopped_session_cannot_be_started_again(stack: Stack) -> None:
    session_id = stack.session(stack.source())
    stack.manager.stop(session_id)
    with pytest.raises(ConflictError):
        stack.manager.start(session_id)


# Scenario [REL-02] (docs/test-scenarios.md)
def test_shutdown_then_resume_gives_exactly_the_uninterrupted_result(stack: Stack) -> None:
    reference = stack.session(stack.source())
    stack.manager.start(reference)
    stack.wait(reference)

    session_id = stack.session(stack.source(), speed=8.0)
    stack.manager.start(session_id)
    deadline = time.monotonic() + 20
    while stack.repo.get_session(session_id).last_frame < 90 and time.monotonic() < deadline:
        time.sleep(0.05)
    stack.manager.shutdown()
    assert stack.repo.get_session(session_id).status == "INTERRUPTED"

    resumed = SessionManager(stack.repo, stack.settings, stack.catalog)
    try:
        resumed.start(session_id)
        deadline = time.monotonic() + 30
        while stack.repo.get_session(session_id).status != "COMPLETED" and time.monotonic() < deadline:
            time.sleep(0.05)
        resumed.join(session_id, timeout=10)
    finally:
        resumed.shutdown()
    assert stack.repo.get_session(session_id).status == "COMPLETED"
    assert event_keys(stack, session_id) == event_keys(stack, reference)
    assert stack.repo.counts(session_id) == stack.repo.counts(reference)


# Scenario [REL-01] (docs/test-scenarios.md)
def test_a_session_left_running_by_a_crash_is_marked_interrupted_at_startup(stack: Stack) -> None:
    session_id = stack.session(stack.source())
    stack.repo.mark_running(session_id, frames_total=215, fps=12.0, speed=0.0)
    SessionManager(stack.repo, stack.settings, stack.catalog).shutdown()
    assert stack.repo.get_session(session_id).status == "INTERRUPTED"


# Scenario [RUN-07] (docs/test-scenarios.md)
def test_a_missing_clip_fails_loudly_and_health_is_failed_not_zero(stack: Stack, clips_dir: Path) -> None:
    source_id = stack.source()
    session_id = stack.session(source_id)
    (stack.catalog.get("walk").video_path).rename(clips_dir / "walk.mp4.moved")
    try:
        stack.manager.start(session_id)
        assert stack.wait(session_id) == "FAILED"
    finally:
        (clips_dir / "walk.mp4.moved").rename(clips_dir / "walk.mp4")
    session = stack.repo.get_session(session_id)
    assert session.error_code == "source_unavailable"
    health = stack.repo.get_health(source_id)
    assert (health.status, health.last_error_code) == ("FAILED", "source_unavailable")


# Scenario [RUN-07][SEC-07] (docs/test-scenarios.md)
def test_a_clip_that_no_longer_matches_its_hash_is_refused(stack: Stack, tmp_path: Path, clips_dir: Path) -> None:
    copy = tmp_path / "tampered"
    shutil.copytree(clips_dir, copy)
    (copy / "walk.mp4").write_bytes((copy / "walk.mp4").read_bytes() + b"tamper")
    other = build_stack(tmp_path / "other", copy)
    try:
        session_id = other.session(other.source())
        other.manager.start(session_id)
        assert other.wait(session_id) == "FAILED"
        assert other.repo.get_session(session_id).error_code == "sample_modified"
    finally:
        other.manager.shutdown()


# Scenario [RUN-05] (docs/test-scenarios.md)
def test_an_unavailable_model_stops_the_run_without_inventing_counts(stack: Stack) -> None:
    session_id = stack.session(stack.source(), detector="yolox")
    stack.manager.start(session_id)
    status = stack.wait(session_id)
    if stack.settings.model_path.is_file():
        pytest.skip("the real model is present, so this failure path cannot be triggered here")
    assert status == "FAILED"
    assert stack.repo.get_session(session_id).error_code == "model_unavailable"
    assert stack.repo.counts(session_id) == (0, 0)


def test_an_obstructed_camera_is_reported_as_degraded(stack: Stack) -> None:
    session_id = stack.session(stack.source("blocked"))
    stack.manager.start(session_id)
    assert stack.wait(session_id) == "COMPLETED"
    stats = json.loads(stack.repo.get_session(session_id).stats_json or "{}")
    assert stats["unusableFrames"] > 0


# Scenario [RUN-04] (docs/test-scenarios.md)
def test_only_the_configured_number_of_sessions_run_at_once(tmp_path: Path, clips_dir: Path) -> None:
    limited = build_stack(tmp_path, clips_dir, max_concurrent_sessions=1)
    try:
        first = limited.session(limited.source(), speed=1.0)
        second = limited.session(limited.source(), speed=1.0)
        limited.manager.start(first)
        with pytest.raises(LimitError):
            limited.manager.start(second)
    finally:
        limited.manager.shutdown()


def test_a_session_that_exceeds_the_event_limit_fails_with_a_clear_code(tmp_path: Path, clips_dir: Path) -> None:
    tiny = build_stack(tmp_path, clips_dir, max_events_per_session=1)
    try:
        session_id = tiny.session(tiny.source())
        tiny.manager.start(session_id)
        assert tiny.wait(session_id) == "FAILED"
        assert tiny.repo.get_session(session_id).error_code == "event_limit"
        assert sum(tiny.repo.counts(session_id)) == 1
    finally:
        tiny.manager.shutdown()
