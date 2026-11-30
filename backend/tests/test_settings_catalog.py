"""Startup configuration, the sample catalog and the persisted source configuration."""

import json
from pathlib import Path

import pytest

from footfall.catalog import Catalog, CatalogError
from footfall.domain.geometry import EntrySide
from footfall.service.config import LineConfig
from footfall.service.source_config import SourceConfig
from footfall.settings import Settings, SettingsError
from footfall.synthetic.generate import generate_all
from footfall.synthetic.scenes import Actor, SceneSpec, Waypoint


# Scenario [SEC-04] (docs/test-scenarios.md)
def test_defaults_bind_to_loopback_only(tmp_path: Path) -> None:
    settings = Settings.from_env({}, root=tmp_path)
    assert settings.host == "127.0.0.1"
    assert settings.port == 8010
    assert settings.data_dir == tmp_path / "data"
    assert "http://127.0.0.1:5175" in settings.allowed_origins


def test_environment_values_are_read_and_validated(tmp_path: Path) -> None:
    env = {"FOOTFALL_PORT": "9001", "FOOTFALL_MAX_CONCURRENT_SESSIONS": "3", "FOOTFALL_STALE_AFTER_SECONDS": "9"}
    settings = Settings.from_env(env, root=tmp_path)
    assert (settings.port, settings.max_concurrent_sessions, settings.stale_after_seconds) == (9001, 3, 9.0)


def test_detector_thresholds_and_threads_are_configurable(tmp_path: Path) -> None:
    env = {"FOOTFALL_DETECTOR_SCORE": "0.5", "FOOTFALL_DETECTOR_NMS": "0.6", "FOOTFALL_DETECTOR_THREADS": "8"}
    detector = Settings.from_env(env, root=tmp_path).detector
    assert (detector.score_threshold, detector.nms_threshold, detector.threads) == (0.5, 0.6, 8)


@pytest.mark.parametrize(
    "env",
    [
        {"FOOTFALL_HOST": "0.0.0.0"},
        {"FOOTFALL_PORT": "80"},
        {"FOOTFALL_PORT": "abc"},
        {"FOOTFALL_MAX_CONCURRENT_SESSIONS": "0"},
        {"FOOTFALL_STALE_AFTER_SECONDS": "-1"},
        {"FOOTFALL_DETECTOR_SCORE": "1.5"},
        {"FOOTFALL_DETECTOR_THREADS": "0"},
    ],
)
def test_invalid_settings_stop_startup(tmp_path: Path, env: dict[str, str]) -> None:
    with pytest.raises(SettingsError):
        Settings.from_env(env, root=tmp_path)


# Scenario [SEC-04] (docs/test-scenarios.md)
def test_the_app_refuses_a_public_bind_because_it_has_no_login(tmp_path: Path) -> None:
    with pytest.raises(SettingsError, match="loopback"):
        Settings.from_env({"FOOTFALL_HOST": "192.168.1.5"}, root=tmp_path)


def tiny_clip_dir(tmp_path: Path) -> Path:
    actor = Actor(1, (Waypoint(-0.14, 0.78, 3), Waypoint(1.14, 0.78, 22)), palette=1)
    scene = SceneSpec("tiny", "Tiny walk", 12, 26, 3, (actor,), expected_in=1)
    generate_all(tmp_path, scenes=(scene,))
    return tmp_path


def test_the_catalog_lists_manifest_clips(tmp_path: Path) -> None:
    catalog = Catalog.load(tiny_clip_dir(tmp_path))
    (clip,) = catalog.clips
    assert (clip.sample_id, clip.title, clip.split, clip.available) == ("tiny", "Tiny walk", "test", True)
    assert catalog.get("tiny") is clip


# Scenario [CAL-08] (docs/test-scenarios.md)
def test_a_missing_manifest_gives_an_empty_catalog_with_a_reason(tmp_path: Path) -> None:
    catalog = Catalog.load(tmp_path)
    assert catalog.clips == []
    assert "manifest" in (catalog.problem or "")


def test_an_unknown_sample_is_rejected(tmp_path: Path) -> None:
    with pytest.raises(CatalogError, match="unknown"):
        Catalog.load(tiny_clip_dir(tmp_path)).get("nope")


# Scenario [SEC-07] (docs/test-scenarios.md)
def test_a_clip_whose_bytes_changed_fails_verification(tmp_path: Path) -> None:
    directory = tiny_clip_dir(tmp_path)
    catalog = Catalog.load(directory)
    (directory / "tiny.mp4").write_bytes((directory / "tiny.mp4").read_bytes() + b"x")
    with pytest.raises(CatalogError, match="hash"):
        catalog.verify(catalog.get("tiny"))


# Scenario [SEC-07] (docs/test-scenarios.md)
def test_a_manifest_entry_cannot_point_outside_the_samples_folder(tmp_path: Path) -> None:
    directory = tiny_clip_dir(tmp_path)
    manifest = json.loads((directory / "manifest.json").read_text())
    manifest["clips"][0]["file"] = "../secret.mp4"
    (directory / "manifest.json").write_text(json.dumps(manifest))
    assert Catalog.load(directory).clips == []


def test_a_missing_video_marks_the_clip_unavailable(tmp_path: Path) -> None:
    directory = tiny_clip_dir(tmp_path)
    (directory / "tiny.mp4").unlink()
    (clip,) = Catalog.load(directory).clips
    assert clip.available is False


LINE = LineConfig(0.6, 0.42, 0.4, 0.98, EntrySide.LEFT)


def test_source_config_round_trips_through_json() -> None:
    config = SourceConfig(LINE, anchor="center", band_fraction=0.05, min_track_frames=5, min_confidence=0.4)
    assert SourceConfig.from_json(config.to_json()) == config


def test_source_config_converts_to_a_counting_config() -> None:
    counting = SourceConfig(LINE, anchor="center").to_counting()
    assert (counting.anchor, counting.line) == ("center", LINE)


def test_the_tracker_choice_is_saved_and_brings_its_tuned_settings() -> None:
    config = SourceConfig(LINE, detector="yolox", tracker="bytetrack", stride=3)
    assert SourceConfig.from_json(config.to_json()) == config
    counting = config.to_counting()
    assert (counting.tracker, counting.iou_threshold, counting.track_score) == ("bytetrack", 0.1, 0.5)
    assert SourceConfig(LINE).to_counting().iou_threshold == pytest.approx(0.15)  # greedy keeps v0.1 settings


def test_a_configuration_saved_before_trackers_existed_replays_with_greedy() -> None:
    old = '{"line": {"ax": 0.6, "ay": 0.42, "bx": 0.4, "by": 0.98, "entrySide": "left"}, "detector": "motion"}'
    assert SourceConfig.from_json(old).tracker == "greedy"
    with pytest.raises(ValueError, match="source configuration"):
        SourceConfig.from_json(old.replace('"motion"}', '"motion", "tracker": "magic"}'))


@pytest.mark.parametrize("text", ["not json", "[]", '{"line": 3}', '{"line": {"ax": 2}}'])
def test_a_bad_stored_config_is_rejected(text: str) -> None:
    with pytest.raises(ValueError, match="source configuration"):
        SourceConfig.from_json(text)
