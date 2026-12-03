"""Shared fixtures: a small generated clip with known truth, and a fully wired service stack."""

import json
import time
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from footfall.catalog import Catalog
from footfall.domain.geometry import EntrySide
from footfall.service.config import LineConfig
from footfall.service.detectors import model_version
from footfall.service.manager import SessionManager
from footfall.service.source_config import SourceConfig
from footfall.settings import Settings
from footfall.store.db import Database
from footfall.store.repo import LOCAL_OWNER, Repository
from footfall.synthetic.generate import generate_all, write_scene
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, Actor, SceneSpec, Waypoint

DOOR = LineConfig(DOOR_A.x, DOOR_A.y, DOOR_B.x, DOOR_B.y, EntrySide(DOOR_ENTRY_SIDE))
TERMINAL = {"COMPLETED", "STOPPED", "FAILED", "INTERRUPTED"}


def make_scenes() -> tuple[SceneSpec, ...]:
    walker_in = Actor(1, (Waypoint(-0.14, 0.78, 15), Waypoint(1.14, 0.78, 100)), palette=2)
    walker_out = Actor(2, (Waypoint(1.14, 0.84, 110), Waypoint(-0.14, 0.84, 195)), palette=5)
    walk = SceneSpec("walk", "Two walkers", 12, 215, 77, (walker_in, walker_out), expected_in=1, expected_out=1)
    blocked = SceneSpec("blocked", "Covered camera", 12, 215, 78, (walker_in, walker_out), expected_in=1,
                        expected_out=1, obstruction=(30, 120))  # fmt: skip
    return walk, blocked


@pytest.fixture(scope="session")
def clips_dir(tmp_path_factory: pytest.TempPathFactory) -> Path:
    directory = tmp_path_factory.mktemp("clips")
    generate_all(directory, scenes=make_scenes())
    return directory


@dataclass
class Stack:
    settings: Settings
    repo: Repository
    catalog: Catalog
    manager: SessionManager
    root: Path

    def source(self, sample_id: str = "walk", config: SourceConfig | None = None) -> str:
        chosen = config or SourceConfig(DOOR)
        return self.repo.create_source(
            owner=LOCAL_OWNER,
            name="Door",
            sample_id=sample_id,
            config_json=chosen.to_json(),
            timezone="America/Chicago",
        ).source_id

    def session(self, source_id: str, *, speed: float = 0.0, detector: str = "motion") -> str:
        config = SourceConfig.from_json(self.repo.get_source(source_id).config_json)
        snapshot = SourceConfig(config.line, config.anchor, config.band_fraction, config.min_track_frames,
                                config.min_confidence, detector, config.stride)  # fmt: skip
        session = self.repo.create_session(
            source_id=source_id, initial_occupancy=0, model_version=model_version(detector),
            line_config_json=snapshot.to_json(), speed=speed,
        )  # fmt: skip
        return session.session_id

    def wait(self, session_id: str, timeout: float = 60.0) -> str:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            status = self.repo.get_session(session_id).status
            if status in TERMINAL:
                self.manager.join(session_id, timeout=10)
                return status
            time.sleep(0.05)
        raise AssertionError("session did not finish before the deadline")


def build_stack(tmp_path: Path, clips: Path, **overrides: int) -> Stack:
    env = {
        "FOOTFALL_DATA_DIR": str(tmp_path / "data"),
        "FOOTFALL_SAMPLES_DIR": str(clips),
        **{f"FOOTFALL_{k.upper()}": str(v) for k, v in overrides.items()},
    }
    settings = Settings.from_env(env, root=tmp_path)
    settings.data_dir.mkdir(parents=True, exist_ok=True)
    database = Database(settings.data_dir / "footfall.db")
    database.migrate()
    repo = Repository(
        database,
        max_sessions=settings.max_sessions,
        max_events_per_session=settings.max_events_per_session,
        max_sources=settings.max_sources,
    )
    catalog = Catalog.load(clips)
    return Stack(settings, repo, catalog, SessionManager(repo, settings, catalog), tmp_path)


@pytest.fixture
def stack(tmp_path: Path, clips_dir: Path) -> Iterator[Stack]:
    built = build_stack(tmp_path, clips_dir)
    yield built
    built.manager.shutdown()


class Api:
    """A TestClient plus the small helpers every API test needs."""

    def __init__(self, client: TestClient, results: Path) -> None:
        self.http = client
        self.results = results

    def make_source(self, **overrides: object) -> dict[str, Any]:
        body: dict[str, Any] = {
            "name": "Front door",
            "sampleId": "walk",
            "timezone": "America/Chicago",
            "config": {"line": {"ax": DOOR.ax, "ay": DOOR.ay, "bx": DOOR.bx, "by": DOOR.by, "entrySide": "left"}},
            **overrides,
        }
        response = self.http.post("/api/v1/sources", json=body)
        assert response.status_code == 201, response.text
        return dict(response.json())

    def make_session(self, source_id: str, **overrides: object) -> dict[str, Any]:
        body = {"sourceId": source_id, "initialOccupancy": 0, "detector": "motion", **overrides}
        response = self.http.post("/api/v1/sessions", json=body)
        assert response.status_code == 202, response.text
        return dict(response.json())

    def wait(self, session_id: str, status: str = "COMPLETED", timeout: float = 60.0) -> dict[str, Any]:
        deadline = time.monotonic() + timeout
        summary: dict[str, Any] = {}
        while time.monotonic() < deadline:
            summary = self.http.get(f"/api/v1/sessions/{session_id}/summary").json()
            if summary["status"] == status:
                return summary
            time.sleep(0.05)
        raise AssertionError(f"session never reached {status}: {summary}")


@pytest.fixture
def api(tmp_path: Path, clips_dir: Path) -> Iterator[Api]:
    from footfall.api.app import create_app

    env = {
        "FOOTFALL_DATA_DIR": str(tmp_path / "data"),
        "FOOTFALL_SAMPLES_DIR": str(clips_dir),
        "FOOTFALL_RESULTS_PATH": str(tmp_path / "results.json"),
    }
    settings = Settings.from_env(env, root=tmp_path)
    with TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}") as client:
        yield Api(client, tmp_path / "results.json")


SHA = "0" * 64
EVAL_LINE = {"ax": DOOR_A.x, "ay": DOOR_A.y, "bx": DOOR_B.x, "by": DOOR_B.y, "entrySide": DOOR_ENTRY_SIDE}


def clip_spec(clip_id: str, kind: str, **extra: Any) -> dict[str, Any]:
    return {
        "id": clip_id, "kind": kind, "split": "dev", "location": clip_id, "title": clip_id,
        "download": {"url": "https://videos.pexels.com/x.mp4", "sha256": SHA, "bytes": 1, "file": "walk.mp4"},
        "pageUrl": "https://example.org", "author": "test", "license": "test", "line": EVAL_LINE, **extra,
    }  # fmt: skip


@pytest.fixture(scope="module")
def evalset(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """A manifest with one MOT-style clip (box truth) and one stock-style clip (marked truth), same video."""
    root = tmp_path_factory.mktemp("real")
    walker_in = Actor(1, (Waypoint(-0.14, 0.78, 15), Waypoint(1.14, 0.78, 100)), palette=2)
    walker_out = Actor(2, (Waypoint(1.14, 0.84, 110), Waypoint(-0.14, 0.84, 195)), palette=5)
    scene = SceneSpec("walk", "walk", 12, 215, 77, (walker_in, walker_out), expected_in=1, expected_out=1)
    data = root / "data"
    write_scene(scene, data)
    synthetic = json.loads((data / "walk.truth.json").read_text(encoding="utf-8"))
    gt_rows = [
        f"{frame + 1},{int(row[4])},{row[0]},{row[1]},{row[2] - row[0]},{row[3] - row[1]},1,1,{row[5]}"
        for frame, rows in enumerate(synthetic["boxes"]) for row in rows
    ]  # fmt: skip
    (data / "mot17" / "MOT17-99-SYN").mkdir(parents=True)
    (data / "mot17" / "MOT17-99-SYN" / "gt.txt").write_text("\n".join(gt_rows) + "\n", encoding="utf-8")
    manifest = root / "manifest" / "manifest.json"
    (manifest.parent / "truth").mkdir(parents=True)
    marks = [{"time_ms": round(e["frame"] / 12 * 1000), "direction": e["direction"]} for e in synthetic["events"]]
    truth = {"schemaVersion": 1, "clip": "stock-walk", "line": EVAL_LINE, "events": marks,
             "annotation": {"method": "m", "annotator": "a", "date": "2026-11-29", "reviewedByPerson": True,
                            "confidence": "high"}}  # fmt: skip
    (manifest.parent / "truth" / "stock-walk.truth.json").write_text(json.dumps(truth), encoding="utf-8")
    clips = [
        clip_spec("mot-walk", "mot17", sequence="MOT17-99-SYN"),
        clip_spec("stock-walk", "stock", truth="stock-walk.truth.json"),
        clip_spec("stock-unmarked", "stock"),
    ]
    labels = {"url": "https://motchallenge.net/l.zip", "sha256": SHA, "bytes": 1, "file": "l.zip"}
    manifest.write_text(json.dumps({"schemaVersion": 1, "mot17Labels": labels, "clips": clips}), encoding="utf-8")
    (manifest.parent / "split.json").write_text("{}", encoding="utf-8")
    return manifest
