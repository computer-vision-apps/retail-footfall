"""Public demo mode: the only mode that may listen publicly, and everything it limits."""

import datetime
import hashlib
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from footfall.api.app import create_app, tidy_demo
from footfall.api.limits import RateLimitedError, RateLimiter, client_key
from footfall.service.runner import RunnerFailure, SessionRunner
from footfall.service.stock import load_stock, stock_id
from footfall.settings import Settings, SettingsError
from footfall.vision.decode import VideoLimits

ORIGIN = "https://footfall.example.org"
LINE = {"ax": 0.6, "ay": 0.42, "bx": 0.4, "by": 0.98, "entrySide": "left"}


def demo_env(tmp_path: Path, clips: Path | None = None, **extra: str) -> dict[str, str]:
    env = {"FOOTFALL_MODE": "demo", "FOOTFALL_HOST": "0.0.0.0", "FOOTFALL_PUBLIC_ORIGIN": ORIGIN,
           "FOOTFALL_DATA_DIR": str(tmp_path / "data")}  # fmt: skip
    if clips is not None:
        env["FOOTFALL_SAMPLES_DIR"] = str(clips)
    return {**env, **extra}


def test_demo_mode_may_listen_publicly_with_cameras_off_and_short_lived_uploads(tmp_path: Path) -> None:
    """[DEMO-01]"""
    settings = Settings.from_env(demo_env(tmp_path), root=tmp_path)
    assert settings.mode == "demo"
    assert settings.cameras_enabled is False
    assert settings.upload_ttl == datetime.timedelta(minutes=30)
    assert settings.public_hosts == frozenset({"footfall.example.org"})
    assert ORIGIN in settings.allowed_origins
    assert settings.video_limits.max_duration_s == 60


@pytest.mark.parametrize(
    "extra",
    [
        {"FOOTFALL_PUBLIC_ORIGIN": ""},
        {"FOOTFALL_PUBLIC_ORIGIN": "http://footfall.example.org"},  # plain HTTP only for localhost
        {"FOOTFALL_PUBLIC_ORIGIN": "https://footfall.example.org/path"},
        {"FOOTFALL_DEMO_TTL_MINUTES": "45"},
        {"FOOTFALL_TRUSTED_PROXIES": "caddy"},
        {"FOOTFALL_MODE": "public"},
    ],
)
def test_unsafe_demo_settings_stop_startup(tmp_path: Path, extra: dict[str, str]) -> None:
    with pytest.raises(SettingsError):
        Settings.from_env(demo_env(tmp_path, **extra), root=tmp_path)


def test_local_mode_still_refuses_a_public_address(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="loopback"):
        Settings.from_env({"FOOTFALL_HOST": "0.0.0.0"}, root=tmp_path)


def demo_client(tmp_path: Path, clips: Path, **extra: str) -> TestClient:
    settings = Settings.from_env(demo_env(tmp_path, clips, **extra), root=tmp_path)
    return TestClient(create_app(settings), base_url=ORIGIN)


def source(client: TestClient) -> str:
    body = {"name": "Door", "sampleId": "walk", "timezone": "UTC", "config": {"line": LINE}}
    response = client.post("/api/v1/sources", json=body, headers={"Origin": ORIGIN})
    assert response.status_code == 201, response.text
    return str(response.json()["sourceId"])


def test_the_demo_says_so_turns_cameras_off_and_limits_each_visitor(tmp_path: Path, clips_dir: Path) -> None:
    """[DEMO-02]"""
    with demo_client(tmp_path, clips_dir, FOOTFALL_RATE_LIMIT="2", FOOTFALL_DEMO_TTL_MINUTES="5") as client:
        config = client.get("/api/v1/config")
        assert config.json()["mode"] == "demo"
        assert config.json()["cameras"] is False
        assert config.json()["demoRetentionMinutes"] == 5
        assert config.headers["strict-transport-security"].startswith("max-age=")
        assert client.post("/api/v1/cameras", json={"index": 0}, headers={"Origin": ORIGIN}).status_code == 403
        source_id = source(client)
        body = {"sourceId": source_id, "detector": "motion", "speed": 0}
        statuses = [client.post("/api/v1/sessions", json=body, headers={"Origin": ORIGIN}) for _ in range(3)]
        limited = statuses[-1]
        assert (limited.status_code, limited.json()["error"]["code"]) == (429, "rate_limited")
        assert 1 <= int(limited.headers["Retry-After"]) <= 600


def test_every_too_many_requests_answer_says_when_to_retry(tmp_path: Path, clips_dir: Path) -> None:
    with demo_client(tmp_path, clips_dir, FOOTFALL_MAX_CONCURRENT_SESSIONS="1") as client:
        source_id = source(client)
        slow = {"sourceId": source_id, "detector": "motion", "speed": 1}
        assert client.post("/api/v1/sessions", json=slow, headers={"Origin": ORIGIN}).status_code == 202
        busy = client.post("/api/v1/sessions", json=slow, headers={"Origin": ORIGIN})
        assert (busy.status_code, busy.headers["Retry-After"]) == (429, "30")


def test_old_sources_and_their_runs_are_deleted(tmp_path: Path, clips_dir: Path) -> None:
    with demo_client(tmp_path, clips_dir) as client:
        source(client)
        container = client.app.state.container  # type: ignore[attr-defined]
        tidy_demo(container)
        assert len(client.get("/api/v1/sources").json()["items"]) == 1  # still fresh
        assert (
            container.repo.delete_sources_created_before(
                datetime.datetime.now(datetime.UTC) + datetime.timedelta(hours=1)
            )
            == 1
        )


def request_from(peer: str, forwarded: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", forwarded.encode())] if forwarded else []
    return Request({"type": "http", "client": (peer, 1234), "headers": headers})


def test_only_a_trusted_proxy_may_say_who_the_visitor_is() -> None:
    proxies = frozenset({"10.0.0.2"})
    assert client_key(request_from("203.0.113.9", "198.51.100.1"), proxies) == "203.0.113.9"
    assert client_key(request_from("10.0.0.2", "spoof, 198.51.100.1"), proxies) == "198.51.100.1"
    assert client_key(request_from("10.0.0.2", "not-an-ip"), proxies) == "10.0.0.2"


def test_the_limiter_frees_a_slot_when_the_window_passes() -> None:
    now = [0.0]
    limiter = RateLimiter(2, 60, clock=lambda: now[0])
    limiter.admit("a")
    limiter.admit("a")
    limiter.admit("b")  # someone else is not affected
    with pytest.raises(RateLimitedError) as caught:
        limiter.admit("a")
    assert caught.value.retry_after == 60
    now[0] = 61
    limiter.admit("a")


def test_a_demo_run_stops_at_its_time_limit(tmp_path: Path) -> None:
    settings = Settings.from_env(demo_env(tmp_path), root=tmp_path)
    runner = SessionRunner.__new__(SessionRunner)
    runner._settings = settings  # only the caps are exercised here
    runner._check_caps(started=1e12, cpu_started=1e12)  # just started: fine
    with pytest.raises(RunnerFailure) as caught:
        runner._check_caps(started=-1e9, cpu_started=0.0)
    assert caught.value.code == "run_limit"


def test_licensed_real_clips_are_listed_only_when_fetched_and_within_limits(tmp_path: Path, clips_dir: Path) -> None:
    video = (clips_dir / "walk.mp4").read_bytes()
    folder = tmp_path / "stock"
    folder.mkdir()
    (folder / "door.mp4").write_bytes(video)
    download = {"url": "https://videos.pexels.com/d.mp4", "sha256": hashlib.sha256(video).hexdigest(),
                "bytes": len(video), "file": "door.mp4"}  # fmt: skip
    clip = {"id": "pexels-1", "kind": "stock", "split": "test", "location": "x", "title": "A door",
            "download": download,
            "pageUrl": "https://www.pexels.com/video/1/", "author": "Someone", "license": "Pexels License",
            "line": LINE}  # fmt: skip
    missing = {**clip, "id": "pexels-2", "download": {**download, "file": "absent.mp4"}}
    labels = {"url": "https://motchallenge.net/l.zip", "sha256": "0" * 64, "bytes": 1, "file": "l.zip"}
    manifest = tmp_path / "manifest.json"
    manifest.write_text(json.dumps({"schemaVersion": 1, "mot17Labels": labels, "clips": [clip, missing]}), "utf-8")
    limits = VideoLimits(max_bytes=10**8, max_width=1920, max_height=1080, max_frames=10**5, max_duration_s=600)
    (entry,) = load_stock(manifest, folder, limits)
    assert (entry.sample_id, entry.kind, entry.license) == ("pexels_1", "stock", "Pexels License, video by Someone")
    tight = VideoLimits(max_bytes=10**8, max_width=100, max_height=100, max_frames=10**5, max_duration_s=600)
    assert load_stock(manifest, folder, tight) == []
    assert load_stock(tmp_path / "none.json", folder, limits) == []
    assert stock_id("pexels-6641527") == "pexels_6641527"


def test_a_licensed_real_clip_can_be_calibrated_and_counted(tmp_path: Path, clips_dir: Path) -> None:
    """A stock clip is a read-only catalog clip, so its source is stored like a sample's."""
    video = (clips_dir / "walk.mp4").read_bytes()
    stock = tmp_path / "stock"
    stock.mkdir()
    (stock / "door.mp4").write_bytes(video)
    download = {"url": "https://videos.pexels.com/d.mp4", "sha256": hashlib.sha256(video).hexdigest(),
                "bytes": len(video), "file": "door.mp4"}  # fmt: skip
    clip = {"id": "pexels-1", "kind": "stock", "split": "test", "location": "x", "title": "A door",
            "download": download,
            "pageUrl": "https://www.pexels.com/video/1/", "author": "Someone", "license": "Pexels License",
            "line": LINE}  # fmt: skip
    labels = {"url": "https://motchallenge.net/l.zip", "sha256": "0" * 64, "bytes": 1, "file": "l.zip"}
    manifest = tmp_path / "evaluation" / "real" / "manifest.json"
    manifest.parent.mkdir(parents=True)
    manifest.write_text(json.dumps({"schemaVersion": 1, "mot17Labels": labels, "clips": [clip]}), "utf-8")
    with demo_client(tmp_path, clips_dir, FOOTFALL_STOCK_DIR=str(stock)) as client:
        body = {"name": "Door", "sampleId": "pexels_1", "timezone": "UTC", "config": {"line": LINE}}
        created = client.post("/api/v1/sources", json=body, headers={"Origin": ORIGIN})
        assert created.status_code == 201, created.text
        assert created.json()["kind"] == "sample"
        run = {"sourceId": created.json()["sourceId"], "detector": "motion", "speed": 0}
        assert client.post("/api/v1/sessions", json=run, headers={"Origin": ORIGIN}).status_code == 202
