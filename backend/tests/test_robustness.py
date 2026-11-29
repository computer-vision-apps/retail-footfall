"""Failure paths and operational plumbing: the things that only matter when something goes wrong."""

import asyncio
import json
import logging
import sqlite3
from pathlib import Path
from typing import Any

import pytest
from conftest import Api

from footfall.api.guard import GuardMiddleware
from footfall.catalog import CatalogError
from footfall.evaluation import experiments, restart
from footfall.evaluation.environment import describe, fingerprint
from footfall.evaluation.truthfile import TruthError, load_truth
from footfall.logging_setup import JsonFormatter, configure
from footfall.service.config import CountingConfig, LineConfig
from footfall.service.runner import RunnerFailure, failure_code
from footfall.service.streams import StreamLimiter
from footfall.settings import Settings, SettingsError
from footfall.store.db import Database, StoreError
from footfall.store.repo import LimitError
from footfall.synthetic.generate import write_scene
from footfall.synthetic.render import SceneRenderer
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, Actor, SceneSpec, Waypoint, get_scene
from footfall.vision.decode import DecodeError
from footfall.vision.types import VideoFrame
from footfall.vision.yolox import ModelError


def call_guard(headers: list[tuple[bytes, bytes]], method: str = "POST", path: str = "/api/x") -> dict[str, Any]:
    """Drive the ASGI guard directly, so malformed raw headers can be sent that an HTTP client would normalise."""
    seen: dict[str, Any] = {"status": None, "body": b""}

    async def app(scope: Any, receive: Any, send: Any) -> None:
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    async def receive() -> dict[str, Any]:
        return {"type": "http.request", "body": b"{}", "more_body": False}

    async def send(message: dict[str, Any]) -> None:
        if message["type"] == "http.response.start":
            seen["status"] = message["status"]
        else:
            seen["body"] += message.get("body", b"")

    guard = GuardMiddleware(app, allowed_hosts=frozenset({"127.0.0.1:8010"}), allowed_origins=frozenset())
    scope = {"type": "http", "method": method, "path": path, "headers": [(b"host", b"127.0.0.1:8010"), *headers]}
    asyncio.run(guard(scope, receive, send))
    return seen


def test_a_non_numeric_content_length_is_a_400_not_a_crash() -> None:
    seen = call_guard([(b"content-length", b"abc"), (b"content-type", b"application/json")])
    assert seen["status"] == 400
    assert b"invalid_content_length" in seen["body"]


def test_a_negative_content_length_is_refused() -> None:
    assert call_guard([(b"content-length", b"-5")])["status"] == 400


def test_a_streamed_body_over_the_bound_is_cut_off() -> None:
    async def run() -> int:
        statuses: list[int] = []

        async def app(scope: Any, receive: Any, send: Any) -> None:
            while (await receive()).get("more_body"):
                pass
            await send({"type": "http.response.start", "status": 200, "headers": []})
            await send({"type": "http.response.body", "body": b""})

        chunks = iter([{"type": "http.request", "body": b"x" * 40_000, "more_body": True}] * 2
                      + [{"type": "http.request", "body": b"", "more_body": False}])  # fmt: skip

        async def receive() -> dict[str, Any]:
            return next(chunks)

        async def send(message: dict[str, Any]) -> None:
            if message["type"] == "http.response.start":
                statuses.append(message["status"])

        guard = GuardMiddleware(app, allowed_hosts=frozenset({"h"}), allowed_origins=frozenset())
        scope = {
            "type": "http",
            "method": "POST",
            "path": "/api/x",
            "headers": [(b"host", b"h"), (b"content-type", b"application/json"), (b"transfer-encoding", b"chunked")],
        }
        await guard(scope, receive, send)
        return statuses[0]

    assert asyncio.run(run()) == 413


def test_an_unexpected_server_error_is_a_500_that_leaks_nothing(api: Api) -> None:
    app = api.http.app

    def boom() -> None:
        raise RuntimeError("INTERNAL-DETAIL at /srv/app/internal")

    app.add_api_route("/api/v1/boom", boom)  # type: ignore[attr-defined]
    response = api.http.get("/api/v1/boom")
    assert response.status_code == 500
    assert "INTERNAL-DETAIL" not in response.text
    assert "/srv/app" not in response.text
    assert response.json()["error"]["code"] == "internal_error"
    assert response.json()["error"]["correlationId"] == response.headers["x-correlation-id"]
    assert "frame-ancestors 'none'" in response.headers["content-security-policy"]  # the 500 is guarded too
    assert response.headers["cache-control"] == "no-store"


def test_a_storage_failure_is_a_503_without_the_driver_message(api: Api) -> None:
    app = api.http.app

    def broken() -> None:
        raise StoreError("sqlite exploded at C:\\secret\\path.db")

    app.add_api_route("/api/v1/broken", broken)  # type: ignore[attr-defined]
    response = api.http.get("/api/v1/broken")
    assert response.status_code == 503
    assert "secret" not in response.text


def test_an_interrupted_session_can_be_resumed_through_the_api_to_the_same_counts(api: Api) -> None:
    source = api.make_source()
    session = api.make_session(source["sourceId"], speed=6)
    deadline = 30
    import time

    end = time.monotonic() + deadline
    while api.http.get(f"/api/v1/sessions/{session['sessionId']}").json()["lastFrame"] < 60 and time.monotonic() < end:
        time.sleep(0.05)
    api.http.app.state.container.manager.shutdown()  # type: ignore[attr-defined]
    assert api.http.get(f"/api/v1/sessions/{session['sessionId']}/summary").json()["status"] == "INTERRUPTED"
    assert api.http.get(f"/api/v1/sessions/{session['sessionId']}/summary").json()["freshness"] == "unknown"
    resumed = api.http.post(f"/api/v1/sessions/{session['sessionId']}/resume")
    assert resumed.status_code == 202
    summary = api.wait(session["sessionId"])
    assert (summary["entered"], summary["exited"]) == (1, 1)


def test_a_session_that_never_started_has_no_preview(api: Api) -> None:
    container = api.http.app.state.container  # type: ignore[attr-defined]
    source = api.make_source()
    session = container.repo.create_session(
        source_id=source["sourceId"], initial_occupancy=0, model_version="motion", line_config_json="{}"
    )
    response = api.http.get(f"/api/v1/sessions/{session.session_id}/preview.jpg")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "no_preview"


def test_too_many_open_streams_for_one_session_is_a_429(api: Api) -> None:
    source = api.make_source()
    session = api.make_session(source["sourceId"], speed=1)
    limiter = api.http.app.state.container.streams  # type: ignore[attr-defined]
    held = [limiter.acquire(session["sessionId"]) for _ in range(8)]
    assert all(held)
    assert api.http.get(f"/api/v1/sessions/{session['sessionId']}/stream").status_code == 429
    for _ in held:
        limiter.release(session["sessionId"])
    api.http.post(f"/api/v1/sessions/{session['sessionId']}/stop")
    api.wait(session["sessionId"], "STOPPED")


def test_a_timeline_that_would_exceed_the_bucket_bound_is_refused(api: Api, monkeypatch: pytest.MonkeyPatch) -> None:
    source = api.make_source()
    session = api.make_session(source["sourceId"])
    api.wait(session["sessionId"])
    monkeypatch.setattr("footfall.service.sessions.MAX_BUCKETS", 1)
    response = api.http.get(f"/api/v1/sessions/{session['sessionId']}/timeline", params={"bucketSeconds": 1})
    assert response.status_code == 422
    assert response.json()["error"]["code"] == "too_many_buckets"


def test_the_stream_limiter_enforces_both_bounds_and_frees_slots() -> None:
    limiter = StreamLimiter(per_session=2, total=3)
    assert limiter.acquire("a")
    assert limiter.acquire("a")
    assert not limiter.acquire("a")
    assert limiter.acquire("b")
    assert not limiter.acquire("c")
    limiter.release("a")
    assert limiter.acquire("c")


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (RunnerFailure("source_unavailable"), "source_unavailable"),
        (CatalogError("sample bytes do not match the manifest hash"), "sample_modified"),
        (CatalogError("unknown sample"), "unknown_sample"),
        (ModelError("x"), "model_unavailable"),
        (DecodeError("x"), "invalid_media"),
        (LimitError("x"), "event_limit"),
        (StoreError("x"), "storage_error"),
        (sqlite3.OperationalError("x"), "storage_error"),
        (RuntimeError("anything else"), "internal_error"),
    ],
)
def test_failures_map_to_stable_sanitized_codes(error: Exception, code: str) -> None:
    assert failure_code(error) == code


def test_a_migration_that_fails_midway_is_rolled_back_entirely(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("footfall.store.db._migrations", lambda: [(1, "CREATE TABLE ok (x INTEGER); NOT VALID SQL;")])
    path = tmp_path / "x.db"
    with pytest.raises(StoreError):
        Database(path).migrate()
    connection = sqlite3.connect(path)
    try:
        assert connection.execute("PRAGMA user_version").fetchone()[0] == 0
        assert connection.execute("SELECT name FROM sqlite_master WHERE name = 'ok'").fetchone() is None
    finally:
        connection.close()


def test_malformed_numeric_settings_stop_startup(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="must be a number"):
        Settings.from_env({"FOOTFALL_STALE_AFTER_SECONDS": "soon"}, root=tmp_path)


def test_a_relative_static_dir_is_resolved_against_the_root(tmp_path: Path) -> None:
    assert Settings.from_env({"FOOTFALL_STATIC_DIR": "dist"}, root=tmp_path).static_dir == tmp_path / "dist"


def test_truth_files_are_validated_defensively(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(TruthError, match="not found"):
        load_truth(tmp_path / "none.json")
    array = tmp_path / "a.json"
    array.write_text("[]")
    with pytest.raises(TruthError, match="JSON object"):
        load_truth(array)
    mismatch = tmp_path / "m.json"
    mismatch.write_text(
        json.dumps({"scene": "s", "fps": 1, "frames": 3, "width": 1, "height": 1, "events": [], "boxes": []})
    )
    with pytest.raises(TruthError, match="frame count"):
        load_truth(mismatch)
    monkeypatch.setattr("footfall.evaluation.truthfile.MAX_TRUTH_BYTES", 1)
    with pytest.raises(TruthError, match="too large"):
        load_truth(mismatch)


def test_the_log_formatter_emits_only_allowlisted_fields_and_no_traces() -> None:
    record = logging.LogRecord("footfall.x", logging.ERROR, __file__, 1, "request failed", None, None)
    record.status = 500
    record.password = "hunter2"
    try:
        raise ValueError("secret detail")
    except ValueError:
        import sys

        record.exc_info = sys.exc_info()
    line = json.loads(JsonFormatter().format(record))
    assert line["status"] == 500
    assert line["error"] == "ValueError"
    assert "hunter2" not in json.dumps(line)
    assert "secret detail" not in json.dumps(line)


def test_configure_installs_one_json_handler() -> None:
    configure()
    configure()
    assert len(logging.getLogger("footfall").handlers) == 1


def test_environment_description_records_the_context_of_a_measurement(tmp_path: Path) -> None:
    info = describe(tmp_path, "python -m x")
    assert info["command"] == "python -m x"
    assert info["gpu"].startswith("none")
    assert {"os", "cpu", "python", "opencv", "numpy", "ramGb", "revision"} <= set(info)


def test_the_counting_code_is_fingerprinted_so_a_result_can_be_tied_to_the_code_that_made_it(tmp_path: Path) -> None:
    (tmp_path / "a.py").write_text("one", encoding="utf-8")
    (tmp_path / "b.py").write_text("two", encoding="utf-8")
    first = fingerprint(tmp_path, ("a.py", "b.py"))
    assert set(first) == {"a.py", "b.py"}
    assert all(len(value) == 64 for value in first.values())
    (tmp_path / "b.py").write_text("two changed", encoding="utf-8")
    second = fingerprint(tmp_path, ("a.py", "b.py"))
    assert second["a.py"] == first["a.py"]
    assert second["b.py"] != first["b.py"]


def test_the_environment_record_fingerprints_the_real_counting_files() -> None:
    info = describe(Path.cwd(), "x")
    assert {"domain/crossing.py", "vision/motion.py", "vision/tracker.py", "service/pipeline.py"} <= set(
        info["countingSources"]
    )


def test_the_recorded_command_never_contains_the_machine_path(tmp_path: Path) -> None:
    info = describe(tmp_path, f"python -m x --root {tmp_path} --out {tmp_path / 'out'}")
    assert str(tmp_path) not in info["command"]
    assert info["command"] == f"python -m x --root <repo> --out {Path('<repo>') / 'out'}"


def test_the_revision_is_unknown_when_git_is_unavailable(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("shutil.which", lambda _name: None)
    assert describe(tmp_path, "x")["revision"] == "unknown"


def test_the_restart_experiment_finds_replay_exact_and_reports_the_window_protocol(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(restart, "CHECKPOINT_FRACTIONS", (0.5,))
    walker = Actor(1, (Waypoint(-0.14, 0.78, 15), Waypoint(1.14, 0.78, 100)), palette=2)
    scene = SceneSpec("r", "r", 12, 130, 5, (walker,))
    renderer = SceneRenderer(scene)
    frames = [VideoFrame(i, renderer.frame(i), i / 12) for i in range(scene.frames)]
    from footfall.evaluation.truthfile import TruthData

    truth = TruthData("r", 12.0, 130, 640, 360, [], [[] for _ in range(130)])
    line = LineConfig(DOOR_A.x, DOOR_A.y, DOOR_B.x, DOOR_B.y, DOOR_ENTRY_SIDE)
    result = restart.restart_experiment(frames, truth, CountingConfig(line=line))
    (outcome,) = result["checkpoints"]
    assert result["referenceEvents"] == 1
    assert outcome["replayFromStart"]["identical"] is True
    assert set(outcome["rewindWindow"]) == {"identical", "doubleCounted", "lost"}


def test_the_experiment_suite_writes_a_complete_results_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(experiments, "BANDS", (0.04,))
    monkeypatch.setattr(experiments, "MIN_FRAMES", (4,))
    monkeypatch.setattr(experiments, "IOUS", (0.15,))
    monkeypatch.setattr(restart, "CHECKPOINT_FRACTIONS", (0.5,))
    write_scene(get_scene("empty_lighting"), tmp_path / "samples")
    out = tmp_path / "out"
    code = experiments.main(["--root", str(tmp_path), "--out", str(out), "--only", "empty_lighting"])
    assert code == 0
    document = json.loads((out / "results.json").read_text())
    (clip,) = document["clips"]
    assert clip["scene"] == "empty_lighting"
    assert {"baseline", "anchor", "hysteresis", "tracker", "cost", "restart"} <= set(clip)
    assert clip["baseline"]["predicted"] == {"in": 0, "out": 0}
    assert document["environment"]["gpu"].startswith("none")
