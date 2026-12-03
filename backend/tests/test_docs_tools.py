"""The tools behind the documentation: real results served to the page, pictures with heads hidden, timing."""

import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from conftest import Api

from footfall.domain.geometry import EntrySide, OrientedLine, Point
from footfall.evaluation import latency, pictures
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.types import Box, Track, VideoFrame


def test_real_results_are_served_when_present(api: Api, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """[EV-07]"""
    from footfall.api.deps import Container

    container: Container = api.http.app.state.container  # type: ignore[attr-defined]
    path = tmp_path / "real.json"
    monkeypatch.setattr(container, "settings", container.settings.__class__(
        **{**{f: getattr(container.settings, f) for f in container.settings.__dataclass_fields__},
           "real_results_path": path}))  # fmt: skip
    assert api.http.get("/api/v1/evaluation/real").status_code == 404
    path.write_text(json.dumps({"split": "test"}), encoding="utf-8")
    assert api.http.get("/api/v1/evaluation/real").json() == {"split": "test"}
    path.write_text("{broken", encoding="utf-8")
    assert api.http.get("/api/v1/evaluation/real").json()["error"]["code"] == "results_unreadable"


def test_heads_are_pixelated_and_the_rest_of_the_picture_is_not() -> None:
    image = np.zeros((200, 200, 3), np.uint8)
    image[::2, ::2] = 255  # fine detail that pixelation removes
    out = pictures.pixelate_heads(image, [Box(50, 20, 110, 180), Box(0, 0, 1, 1)])

    def detail(region: np.ndarray) -> float:  # mean jump between neighbouring pixels
        return float(np.abs(np.diff(region.astype(int), axis=1)).mean())

    assert detail(out[20:60, 60:100]) < detail(image[20:60, 60:100]) / 5  # the fine pattern is gone
    assert np.array_equal(out[150:200], image[150:200])  # legs and floor untouched


def test_the_scene_drawing_marks_line_band_tracks_and_a_count() -> None:
    line = OrientedLine(Point(0, 100), Point(200, 100), EntrySide.RIGHT)
    scene = pictures.Scene(line, 8.0, [Track(3, Box(40, 40, 80, 160), 0.9, 5)], {3: [(60, 150), (60, 160)]}, "IN")
    out = pictures.draw(np.zeros((200, 200, 3), np.uint8), scene, scale=1.0)
    assert out.any()
    assert out[100, 150].tolist() != [0, 0, 0]  # the line is drawn


def test_pictures_are_never_made_from_non_commercial_data() -> None:
    with pytest.raises(ValueError, match="licence"):
        pictures.scenes("mot17-04", [0], line=None, detector="yolox")


def test_detector_timing_reports_percentiles() -> None:
    frames = [VideoFrame(i, np.full((60, 80, 3), 90, np.uint8), i / 10) for i in range(12)]
    timed = latency.time_detector(MotionDetector(MotionConfig()), frames)
    assert set(timed) == {"p50", "p95", "mean"}
    assert 0 <= timed["p50"] <= timed["p95"]
    assert latency._stats([1.0, 2.0, 3.0, 4.0])["p95"] == pytest.approx(4.0)


def _fake_measure(*_args: Any) -> dict[str, Any]:
    return {
        "clip": "x", "frameSize": [1280, 720], "framesTimed": 5,
        "fresh": {"yolox threads=4": {"p50": 112.0, "p95": 133.0, "mean": 113.0}},
        "cached": {"track + count (bytetrack)": {"p50": 0.13, "p95": 0.22}},
    }  # fmt: skip


def test_the_latency_command_records_background_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(latency, "measure", _fake_measure)
    out = tmp_path / "latency.json"
    assert latency.main(["--out", str(out), "--threads", "1"]) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert set(document["backgroundCpuPercent"]) == {"before", "after"}
    assert "<repo>" in document["environment"]["command"] or "latency" in document["environment"]["command"]
    with pytest.raises(SystemExit):
        latency.main(["--out", str(out)])


def test_fresh_inference_and_cached_tracking_are_reported_apart_with_units_and_input_size(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(latency, "measure", _fake_measure)
    out = tmp_path / "latency.json"
    assert latency.main(["--out", str(out), "--threads", "4"]) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert document["units"] == "milliseconds per frame"
    fresh, cached = document["freshInference"], document["cachedTracking"]
    assert fresh["detectorInput"] == [640, 640]
    assert "pixels" in fresh["what"]
    assert "no detector runs" in cached["what"]
    assert "yolox threads=4" in fresh["milliseconds"]
    assert "track + count (bytetrack)" in cached["milliseconds"]
    assert not set(fresh["milliseconds"]) & set(cached["milliseconds"])  # the two workloads are never mixed in a table
    assert document["frameSize"] == [1280, 720]


class _Process:
    def __init__(self, cores: list[int]) -> None:
        self.cores = cores

    def cpu_affinity(self, chosen: list[int] | None = None) -> list[int]:
        if chosen is not None:
            self.cores = chosen
        return self.cores


def test_a_stated_cpu_budget_limits_the_cores_and_is_written_down() -> None:
    process = _Process(list(range(16)))
    budget = latency.apply_cpu_budget(4, process, machine_cores=16)
    assert process.cores == [0, 1, 2, 3]
    assert budget == {"logicalCoresOnMachine": 16, "logicalCoresUsed": 4, "limited": True}


def test_no_cpu_budget_says_every_core_was_available() -> None:
    budget = latency.apply_cpu_budget(None, _Process(list(range(8))), machine_cores=8)
    assert budget == {"logicalCoresOnMachine": 8, "logicalCoresUsed": 8, "limited": False}


def test_a_budget_larger_than_the_machine_is_refused() -> None:
    with pytest.raises(ValueError, match="cores"):
        latency.apply_cpu_budget(32, _Process(list(range(8))), machine_cores=8)
