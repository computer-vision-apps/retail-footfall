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


def test_the_latency_command_records_background_load(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fake_measure(*_args: Any) -> dict[str, Any]:
        return {"clip": "x", "milliseconds": {"motion": {"p50": 1.0}}}

    monkeypatch.setattr(latency, "measure", fake_measure)
    out = tmp_path / "latency.json"
    assert latency.main(["--out", str(out), "--threads", "1"]) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    assert set(document["backgroundCpuPercent"]) == {"before", "after"}
    assert "<repo>" in document["environment"]["command"] or "latency" in document["environment"]["command"]
    with pytest.raises(SystemExit):
        latency.main(["--out", str(out)])
