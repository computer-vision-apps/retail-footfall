"""Public demo: each visitor sees, changes, exports and deletes only what they created themselves."""

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_demo import LINE, ORIGIN, demo_env

from footfall.api.app import create_app
from footfall.settings import Settings

MP4 = {"Content-Type": "video/mp4"}
COOKIE = "__Host-footfall_visitor"
ID_PARAMS = ("{session_id}", "{source_id}", "{upload_id}", "{sample_id}")
BY_SESSION = "/api/v1/sessions/{session_id}"
BY_SOURCE = "/api/v1/sources/{source_id}"
CLIP = "/api/v1/catalog/{upload_id}"
# Every route that names a session, source or upload, with a request body or header that would be valid for its owner.
NAMED_RESOURCE_ROUTES: dict[tuple[str, str], dict[str, Any]] = {
    ("GET", BY_SESSION): {},
    ("POST", f"{BY_SESSION}/stop"): {},
    ("POST", f"{BY_SESSION}/resume"): {},
    ("DELETE", BY_SESSION): {},
    ("GET", f"{BY_SESSION}/summary"): {},
    ("GET", f"{BY_SESSION}/events"): {},
    ("GET", f"{BY_SESSION}/timeline"): {},
    ("GET", f"{BY_SESSION}/preview.jpg"): {},
    ("GET", f"{BY_SESSION}/tracks"): {},
    ("GET", f"{BY_SESSION}/export.csv"): {},
    ("POST", f"{BY_SESSION}/adjustments"): {"json": {"amount": 5, "reason": "not yours"}},
    ("GET", f"{BY_SESSION}/adjustments"): {},
    ("GET", f"{BY_SESSION}/evaluation"): {},
    ("GET", f"{BY_SESSION}/stream"): {},
    ("GET", BY_SOURCE): {},
    ("PATCH", f"{BY_SOURCE}/line"): {"json": LINE, "headers": {"If-Match": '"1"'}},
    ("DELETE", BY_SOURCE): {},
    ("DELETE", "/api/v1/uploads/{upload_id}"): {},
    ("GET", f"{CLIP}/video"): {},
    ("GET", f"{CLIP}/frame.jpg"): {},
}


@dataclass
class World:
    app: FastAPI
    alice: TestClient
    bob: TestClient
    upload_id: str
    source_id: str
    session_id: str
    data: Path

    def path(self, template: str) -> str:
        return template.format(session_id=self.session_id, source_id=self.source_id, upload_id=self.upload_id,
                               sample_id=self.upload_id)  # fmt: skip


def _new_visitor(app: FastAPI) -> TestClient:
    return TestClient(app, base_url=ORIGIN, headers={"Origin": ORIGIN})


def _story(alice: TestClient, video: bytes) -> tuple[str, str, str]:
    """An upload, a source on it, and a finished run with a correction: someone's things. Returns their ids."""
    sent = alice.post("/api/v1/uploads", params={"name": "Alice's door"}, content=video, headers=MP4)
    assert sent.status_code == 201, sent.text
    upload_id = str(sent.json()["sampleId"])
    body = {"name": "Door", "sampleId": upload_id, "timezone": "UTC", "config": {"line": LINE}}
    source = alice.post("/api/v1/sources", json=body)
    assert source.status_code == 201, source.text
    source_id = str(source.json()["sourceId"])
    run = alice.post("/api/v1/sessions", json={"sourceId": source_id, "detector": "motion", "speed": 0})
    assert run.status_code == 202, run.text
    session_id = str(run.json()["sessionId"])
    _wait_until_finished(alice, session_id)
    alice.post(f"/api/v1/sessions/{session_id}/adjustments", json={"amount": 2, "reason": "staff"})
    return upload_id, source_id, session_id


@pytest.fixture(scope="module")
def world(tmp_path_factory: pytest.TempPathFactory, clips_dir: Path) -> Iterator[World]:
    root = tmp_path_factory.mktemp("visitors")
    env = demo_env(root, clips_dir, FOOTFALL_RATE_LIMIT="1000", FOOTFALL_DEMO_UPLOADS="1")
    app = create_app(Settings.from_env(env, root=root))
    with _new_visitor(app) as alice:  # entering the first client starts the app; the others share it
        ids = _story(alice, (clips_dir / "walk.mp4").read_bytes())
        yield World(app, alice, _new_visitor(app), *ids, root / "data")


@pytest.fixture
def lone_world(world: World, clips_dir: Path) -> World:
    """Another visitor's things, made fresh for one test, so a refusal that failed cannot hide behind an earlier one."""
    alice = _new_visitor(world.app)
    ids = _story(alice, (clips_dir / "walk.mp4").read_bytes())
    return World(world.app, alice, world.bob, *ids, world.data)


def _wait_until_finished(client: TestClient, session_id: str) -> None:
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        if client.get(f"/api/v1/sessions/{session_id}/summary").json()["status"] == "COMPLETED":
            return
        time.sleep(0.05)
    raise AssertionError("the run did not finish")


def _call(client: TestClient, method: str, path: str, options: dict[str, Any]) -> Any:
    return client.request(method, path, **options)


def test_a_visitor_lists_only_what_they_made(world: World) -> None:
    """[DEMO-03]"""
    assert [s["sessionId"] for s in world.alice.get("/api/v1/sessions").json()["items"]] == [world.session_id]
    assert [s["sourceId"] for s in world.alice.get("/api/v1/sources").json()["items"]] == [world.source_id]
    assert world.upload_id in {c["sampleId"] for c in world.alice.get("/api/v1/catalog").json()["items"]}
    assert world.bob.get("/api/v1/sessions").json()["items"] == []
    assert world.bob.get("/api/v1/sources").json()["items"] == []
    bobs_catalog = {c["sampleId"] for c in world.bob.get("/api/v1/catalog").json()["items"]}
    assert world.upload_id not in bobs_catalog
    assert "walk" in bobs_catalog  # the built-in samples are the same for everyone


READS = sorted(route for route in NAMED_RESOURCE_ROUTES if route[0] == "GET")
WRITES = sorted(route for route in NAMED_RESOURCE_ROUTES if route[0] != "GET")


def _assert_refused_like_an_unknown_id(world: World, method: str, template: str) -> None:
    options = NAMED_RESOURCE_ROUTES[method, template]
    refused = _call(world.bob, method, world.path(template), options)
    clip_route = "{upload_id}" in template
    expected = (422, "unknown_sample") if clip_route else (404, "not_found")
    assert (refused.status_code, refused.json()["error"]["code"]) == expected, f"{method} {template}"
    assert refused.json()["error"]["message"] != "no such resource", "no such route: fix the path in this table"
    if clip_route:  # someone else's upload looks exactly like one that never existed
        never = world.path(template).replace(world.upload_id, "upload_" + "0" * 24)
        unknown = _call(world.bob, method, never, options)
        assert (unknown.status_code, unknown.json()["error"]["code"]) == expected
    for private in (world.session_id, world.source_id, world.upload_id, "Alice"):
        assert private not in json.dumps(refused.json())


def _intact(world: World, template: str) -> bool:
    """Whether what the route names is still there for its owner."""
    path = {"sessions": "/api/v1/sessions/{session_id}", "sources": BY_SOURCE, "uploads": f"{CLIP}/frame.jpg"}
    kind = "sessions" if "/sessions/" in template else "sources" if "/sources/" in template else "uploads"
    return bool(world.alice.get(world.path(path[kind])).status_code == 200)


@pytest.mark.parametrize(("method", "template"), READS)
def test_another_visitor_cannot_read_what_they_did_not_make(world: World, method: str, template: str) -> None:
    _assert_refused_like_an_unknown_id(world, method, template)


@pytest.mark.parametrize(("method", "template"), WRITES)
def test_another_visitor_cannot_change_or_delete_what_they_did_not_make(
    lone_world: World, method: str, template: str
) -> None:
    _assert_refused_like_an_unknown_id(lone_world, method, template)
    assert _intact(lone_world, template), f"{method} {template} changed or removed the owner's thing"


def test_every_route_that_names_a_resource_is_in_the_table_above(world: World) -> None:
    paths = world.app.openapi()["paths"]
    found = {
        (method.upper(), path.replace("{sample_id}", "{upload_id}"))
        for path, operations in paths.items()
        if any(p in path for p in ID_PARAMS)
        for method in operations
    }
    assert found == set(NAMED_RESOURCE_ROUTES), "a new route needs an owner check and a row in this table"


def test_what_another_visitor_tried_changed_nothing(world: World) -> None:
    session = world.alice.get(f"/api/v1/sessions/{world.session_id}")
    assert session.status_code == 200
    assert session.json()["status"] == "COMPLETED"
    adjustments = world.alice.get(f"/api/v1/sessions/{world.session_id}/adjustments").json()["items"]
    assert [a["amount"] for a in adjustments] == [2]
    assert world.alice.get(f"/api/v1/sources/{world.source_id}").json()["configVersion"] == 1
    assert world.alice.get(f"/api/v1/catalog/{world.upload_id}/frame.jpg").status_code == 200
    assert world.alice.get(f"/api/v1/sessions/{world.session_id}/export.csv").status_code == 200
    assert list((world.data / "uploads").glob(f"{world.upload_id}.*"))


def test_nobody_can_start_a_run_or_a_source_on_someone_elses_things(world: World) -> None:
    run = world.bob.post("/api/v1/sessions", json={"sourceId": world.source_id, "detector": "motion", "speed": 0})
    assert (run.status_code, run.json()["error"]["code"]) == (404, "not_found")
    body = {"name": "Mine now", "sampleId": world.upload_id, "timezone": "UTC", "config": {"line": LINE}}
    source = world.bob.post("/api/v1/sources", json=body)
    assert (source.status_code, source.json()["error"]["code"]) == (422, "unknown_sample")


def test_two_visitors_can_upload_the_same_file_and_each_deletes_only_their_own(world: World, clips_dir: Path) -> None:
    video = (clips_dir / "walk.mp4").read_bytes()
    mine = world.bob.post("/api/v1/uploads", params={"name": "Bob's"}, content=video, headers=MP4)
    assert mine.status_code == 201, mine.text
    bobs_id = mine.json()["sampleId"]
    assert bobs_id != world.upload_id
    assert world.alice.delete(f"/api/v1/uploads/{bobs_id}").status_code == 422
    assert world.bob.delete(f"/api/v1/uploads/{bobs_id}").status_code == 204
    assert list((world.data / "uploads").glob(f"{world.upload_id}.*"))


def test_a_visitor_who_loses_their_cookie_cannot_get_their_things_back(world: World) -> None:
    stranger = _new_visitor(world.app)
    assert stranger.get(f"/api/v1/sessions/{world.session_id}").status_code == 404
    assert stranger.get("/api/v1/sessions").json()["items"] == []


def test_the_visitor_cookie_is_private_to_the_browser_and_to_this_site(world: World) -> None:
    first = _new_visitor(world.app).get("/api/v1/catalog")
    cookie = first.headers["set-cookie"]
    assert cookie.startswith(f"{COOKIE}=")
    attributes = {part.strip().lower() for part in cookie.split(";")[1:]}
    assert {"httponly", "secure", "samesite=strict", "path=/"} <= attributes
    assert not any(a.startswith("domain") for a in attributes)
    assert any(a.startswith("max-age=") for a in attributes)
    token = cookie.split(";")[0].partition("=")[2]
    assert len(token) >= 43  # 256 random bits
    assert token not in first.text


def test_a_returning_visitor_is_not_given_a_new_cookie_and_other_pages_set_none(world: World) -> None:
    assert "set-cookie" not in world.alice.get("/api/v1/catalog").headers
    assert "set-cookie" not in _new_visitor(world.app).get("/health/live").headers


def test_two_visitor_cookies_in_one_request_are_refused(world: World) -> None:
    token = "A" * 43
    doubled = _new_visitor(world.app).get("/api/v1/catalog", headers={"Cookie": f"{COOKIE}={token}; {COOKIE}={token}"})
    assert (doubled.status_code, doubled.json()["error"]["code"]) == (400, "invalid_visitor")


def test_a_cookie_that_is_not_a_token_is_replaced_not_trusted(world: World) -> None:
    odd = _new_visitor(world.app).get("/api/v1/sessions", headers={"Cookie": f"{COOKIE}=local"})
    assert odd.status_code == 200
    assert odd.json()["items"] == []
    assert odd.headers["set-cookie"].startswith(f"{COOKIE}=")
    assert not odd.headers["set-cookie"].startswith(f"{COOKIE}=local;")


def test_the_server_never_shows_a_visitor_their_identity_or_anyone_elses(world: World) -> None:
    source = world.alice.get(f"/api/v1/sources/{world.source_id}").text
    session = world.alice.get(f"/api/v1/sessions/{world.session_id}").text
    assert "owner" not in (source + session).lower()


def test_uploads_in_the_public_demo_are_off_until_the_operator_turns_them_on(tmp_path: Path, clips_dir: Path) -> None:
    settings = Settings.from_env(demo_env(tmp_path, clips_dir), root=tmp_path)
    with _new_visitor(create_app(settings)) as client:
        assert client.get("/api/v1/config").json()["uploads"] is False
        sent = client.post("/api/v1/uploads", params={"name": "x"}, content=b"not a video", headers=MP4)
        assert (sent.status_code, sent.json()["error"]["code"]) == (403, "uploads_disabled")


def test_a_local_install_has_one_operator_and_sets_no_cookie(api: Any) -> None:
    response = api.http.get("/api/v1/catalog")
    assert response.status_code == 200
    assert "set-cookie" not in response.headers
