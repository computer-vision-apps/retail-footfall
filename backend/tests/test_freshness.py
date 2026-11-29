"""A source that stops is stale or unknown, never zero traffic: the freshness states of a session summary."""

import datetime

import pytest
from conftest import Stack

from footfall.service.sessions import SessionService

NOW = datetime.datetime(2026, 11, 10, 12, 0, 0, tzinfo=datetime.UTC)


def service(stack: Stack, now: datetime.datetime = NOW) -> SessionService:
    return SessionService(stack.repo, stack.manager, stack.catalog, stack.settings, clock=lambda: now)


def running_session(stack: Stack, last_frame_age_seconds: float | None) -> str:
    source_id = stack.source()
    session_id = stack.session(source_id)
    stack.repo.mark_running(session_id, frames_total=215, fps=12.0, speed=0.0)
    if last_frame_age_seconds is not None:
        stack.repo.set_health(
            source_id,
            status="RUNNING",
            last_frame_at=NOW - datetime.timedelta(seconds=last_frame_age_seconds),
            error_code=None,
        )
    return session_id


def test_a_running_session_with_no_frame_yet_is_unknown(stack: Stack) -> None:
    session_id = running_session(stack, None)
    assert service(stack).summary(session_id)["freshness"] == "unknown"


def test_a_running_session_whose_worker_is_gone_is_stale_even_if_the_last_frame_is_recent(stack: Stack) -> None:
    # Nothing is actually processing: the row says RUNNING but no worker owns it (for example after a crash).
    session_id = running_session(stack, 0.5)
    assert service(stack).summary(session_id)["freshness"] == "stale"


def test_a_running_session_with_an_old_last_frame_is_stale(stack: Stack) -> None:
    session_id = running_session(stack, 600)
    summary = service(stack).summary(session_id)
    assert summary["freshness"] == "stale"
    assert summary["hasData"] is False  # no frames were counted, so the zeros are "no data", not "no traffic"


@pytest.mark.parametrize(("status", "expected"), [("STOPPED", "final"), ("COMPLETED", "final")])
def test_ended_sessions_are_final(stack: Stack, status: str, expected: str) -> None:
    session_id = running_session(stack, 1)
    stack.repo.finish_session(session_id, status, error_code=None)
    assert service(stack).summary(session_id)["freshness"] == expected


@pytest.mark.parametrize("status", ["FAILED", "INTERRUPTED"])
def test_failed_and_interrupted_sessions_are_unknown_not_final(stack: Stack, status: str) -> None:
    session_id = running_session(stack, 1)
    stack.repo.finish_session(session_id, status, error_code="storage_error" if status == "FAILED" else None)
    assert service(stack).summary(session_id)["freshness"] == "unknown"


def test_a_queued_session_is_unknown(stack: Stack) -> None:
    session_id = stack.session(stack.source())
    assert service(stack).summary(session_id)["freshness"] == "unknown"
