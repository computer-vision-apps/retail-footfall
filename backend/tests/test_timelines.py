"""The in-memory track timeline behind overlay playback: bounded, short-lived, never stored."""

import sqlite3
from contextlib import closing
from pathlib import Path

from conftest import Api

from footfall.domain.crossing import Direction
from footfall.service.pipeline import FrameResult, PipelineEvent
from footfall.service.timelines import TimelineStore
from footfall.vision.types import Box, Track


def result(frame: int, *tracks: Track, events: tuple[PipelineEvent, ...] = (), skipped: bool = False) -> FrameResult:
    return FrameResult(frame, skipped, True, None, [], list(tracks), list(events))


def track(track_id: int, x: float) -> Track:
    return Track(track_id, Box(x, 10, x + 20, 50), 0.9, 3)


class Clock:
    now = 0.0

    def __call__(self) -> float:
        return self.now


def test_boxes_are_stored_in_ten_thousandths_of_the_frame() -> None:
    store = TimelineStore(max_runs=2, max_boxes=100, ttl_seconds=60)
    store.start("s", size=(200, 100), fps=10.0, stride=2)
    crossing = PipelineEvent(7, 4, 0.4, Direction.IN, 0.9)
    store.record("s", result(4, track(7, 50), events=(crossing,)))
    store.record("s", result(5, skipped=True))
    store.finish("s")
    document = store.document("s")
    assert document is not None
    assert document["frames"] == [[4, [[7, 2500, 1000, 3500, 5000]]]]
    assert document["events"] == [{"frame": 4, "direction": "IN", "track": 7}]
    assert (document["fps"], document["stride"], document["complete"], document["truncated"]) == (10.0, 2, True, False)


def test_a_run_stops_recording_when_it_reaches_the_bound() -> None:
    store = TimelineStore(max_runs=2, max_boxes=2, ttl_seconds=60)
    store.start("s", size=(100, 100), fps=10.0, stride=1)
    store.record("s", result(0, track(1, 0), track(2, 30)))
    store.record("s", result(1, track(1, 5)))
    store.record("s", result(2, track(1, 5)))
    document = store.document("s")
    assert document is not None
    assert document["truncated"] is True
    assert len(document["frames"]) == 1


def test_timelines_expire_and_only_the_newest_runs_are_kept() -> None:
    clock = Clock()
    store = TimelineStore(max_runs=2, max_boxes=100, ttl_seconds=10, clock=clock)
    for name in ("a", "b", "c"):
        store.start(name, size=(10, 10), fps=1.0, stride=1)
    assert store.document("a") is None  # pushed out by c
    clock.now = 11
    assert store.document("b") is None
    store.record("missing", result(0))  # unknown runs are ignored
    store.start("d", size=(10, 10), fps=1.0, stride=1)
    store.forget("d")
    store.finish("d")
    assert store.document("d") is None


def test_a_finished_run_serves_its_tracks_and_nothing_reaches_the_database(api: Api, tmp_path: Path) -> None:
    """[OV-15]"""
    source = api.make_source()
    session_id = api.make_session(source["sourceId"])["sessionId"]
    api.wait(session_id)
    original = source["config"]["line"]
    changed = {**original, "entrySide": "right" if original["entrySide"] == "left" else "left"}
    update = api.http.patch(f"/api/v1/sources/{source['sourceId']}/line", json=changed, headers={"If-Match": '"1"'})
    assert update.status_code == 200
    document = api.http.get(f"/api/v1/sessions/{session_id}/tracks").json()
    assert document["line"] == original
    assert document["complete"] is True
    assert len(document["frames"]) > 100
    assert {e["direction"] for e in document["events"]} == {"IN", "OUT"}
    with closing(sqlite3.connect(tmp_path / "data" / "footfall.db")) as conn:
        tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert not any("track" in name or "timeline" in name for name in tables)
    assert api.http.delete(f"/api/v1/sessions/{session_id}").status_code == 204
    assert api.http.get(f"/api/v1/sessions/{session_id}/tracks").status_code == 404


def test_a_run_without_a_timeline_says_so(api: Api) -> None:
    source = api.make_source()
    session_id = api.make_session(source["sourceId"])["sessionId"]
    api.wait(session_id)
    from footfall.api.deps import Container

    container: Container = api.http.app.state.container  # type: ignore[attr-defined]
    container.manager.timelines.forget(session_id)
    missing = api.http.get(f"/api/v1/sessions/{session_id}/tracks")
    assert (missing.status_code, missing.json()["error"]["code"]) == (404, "no_timeline")
