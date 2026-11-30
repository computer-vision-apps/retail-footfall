"""Live cameras, tested with a fake device: no real camera is ever switched on by the tests."""

import time
from pathlib import Path

import cv2
import numpy as np
import pytest
from conftest import Api

from footfall.service.cameras import CameraRegistry, CamerasDisabledError, camera_index
from footfall.vision import camera
from footfall.vision.decode import DecodeError
from footfall.vision.types import Image


class FakeCamera:
    """Plays a list of frames, then keeps showing the last one (an empty doorway) until released."""

    def __init__(self, frames: list[Image], fps: float = 12.0, *, opened: bool = True, fail_after: int = -1) -> None:
        self.frames, self.fps, self.opened, self.fail_after = frames, fps, opened, fail_after
        self.reads = 0
        self.released = False

    def isOpened(self) -> bool:
        return self.opened

    def read(self) -> tuple[bool, Image | None]:
        self.reads += 1
        if 0 <= self.fail_after < self.reads:
            return False, None
        return True, self.frames[min(self.reads - 1, len(self.frames) - 1)].copy()

    def get(self, prop: int) -> float:
        return self.fps if prop == cv2.CAP_PROP_FPS else 0.0

    def release(self) -> None:
        self.released = True


def clip_frames(path: Path) -> list[Image]:
    capture = cv2.VideoCapture(str(path))
    frames = []
    while True:
        ok, image = capture.read()
        if not ok:
            break
        frames.append(image)
    capture.release()
    return frames


@pytest.fixture
def fake(monkeypatch: pytest.MonkeyPatch, clips_dir: Path) -> list[FakeCamera]:
    opened: list[FakeCamera] = []
    frames = clip_frames(clips_dir / "walk.mp4")

    def open_camera(index: int) -> FakeCamera:
        device = FakeCamera(frames, opened=index == 0)
        opened.append(device)
        return device

    monkeypatch.setattr(camera, "open_camera", open_camera)
    return opened


def blank(width: int = 64, height: int = 48) -> Image:
    return np.zeros((height, width, 3), np.uint8)


def test_frames_are_timed_by_the_clock_and_stop_at_the_maximum(monkeypatch: pytest.MonkeyPatch) -> None:
    device = FakeCamera([blank()])
    monkeypatch.setattr(camera, "open_camera", lambda _index: device)
    ticks = iter([0.0, 0.0, 0.5, 1.0, 1.5, 2.5])
    frames = list(camera.iter_camera(0, max_seconds=2.0, expected_size=(64, 48), clock=lambda: next(ticks)))
    assert [f.media_seconds for f in frames] == [0.0, 0.5, 1.0, 1.5]
    assert [f.index for f in frames] == [0, 1, 2, 3]
    assert device.released


def test_a_camera_that_stops_answering_or_changes_size_ends_the_run(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(camera, "open_camera", lambda _index: FakeCamera([blank()], fail_after=0))
    with pytest.raises(DecodeError, match="stopped"):
        list(camera.iter_camera(0, max_seconds=60, expected_size=(64, 48)))
    monkeypatch.setattr(camera, "open_camera", lambda _index: FakeCamera([blank(32, 24)]))
    with pytest.raises(DecodeError, match="size changed"):
        list(camera.iter_camera(0, max_seconds=60, expected_size=(64, 48)))


def test_only_device_numbers_that_answer_are_used(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(camera, "open_camera", lambda _index: FakeCamera([blank()], opened=False))
    with pytest.raises(DecodeError, match="no camera"):
        camera.snapshot(1)
    with pytest.raises(DecodeError, match="between 0 and 9"):
        camera.snapshot(10)
    monkeypatch.setattr(camera, "open_camera", lambda _index: FakeCamera([blank()], fps=0.0, fail_after=0))
    with pytest.raises(DecodeError, match="did not return"):
        camera.snapshot(0)
    monkeypatch.setattr(camera, "open_camera", lambda _index: FakeCamera([blank()], fps=0.0))
    assert camera.snapshot(0)[0] == camera.CameraInfo(64, 48, camera.DEFAULT_FPS)  # an unknown rate is not trusted


def test_camera_ids_and_the_off_switch() -> None:
    """[CAM-02]"""
    assert camera_index("camera_3") == 3
    for bad in ("camera_10", "camera_x", "upload_0", "camera_"):
        with pytest.raises(ValueError, match="unknown"):
            camera_index(bad)
    registry = CameraRegistry(enabled=False, max_seconds=60)
    with pytest.raises(CamerasDisabledError):
        registry.register(0)
    with pytest.raises(CamerasDisabledError):
        registry.frame("camera_0")


def test_a_live_camera_counts_like_a_clip_and_can_be_stopped(api: Api, fake: list[FakeCamera]) -> None:
    """[CAM-01]"""
    assert api.http.get("/api/v1/config").json()["cameras"] is True
    assert api.http.post("/api/v1/cameras", json={"index": 1}).status_code == 422  # no such device
    assert api.http.post("/api/v1/cameras", json={"index": "/dev/video0"}).status_code == 422
    added = api.http.post("/api/v1/cameras", json={"index": 0})
    assert (added.status_code, added.json()["kind"], added.json()["sampleId"]) == (201, "camera", "camera_0")
    assert "camera_0" in {item["sampleId"] for item in api.http.get("/api/v1/catalog").json()["items"]}
    still = api.http.get("/api/v1/catalog/camera_0/frame.jpg")
    assert still.headers["content-type"] == "image/jpeg"
    source = api.make_source(sampleId="camera_0")
    assert source["kind"] == "camera"
    session_id = api.make_session(source["sourceId"])["sessionId"]
    deadline = time.monotonic() + 60
    while api.http.get(f"/api/v1/sessions/{session_id}/summary").json()["frameIndex"] < 220:
        assert time.monotonic() < deadline, "the camera run did not get through the walkers"
        time.sleep(0.05)
    api.http.post(f"/api/v1/sessions/{session_id}/stop")
    summary = api.wait(session_id, status="STOPPED")
    assert (summary["entered"], summary["exited"]) == (1, 1)
    assert all(device.released for device in fake)


def test_a_camera_run_cannot_be_resumed(api: Api, fake: list[FakeCamera]) -> None:
    api.http.post("/api/v1/cameras", json={"index": 0})
    source = api.make_source(sampleId="camera_0")
    session_id = api.make_session(source["sourceId"])["sessionId"]
    api.http.post(f"/api/v1/sessions/{session_id}/stop")
    api.wait(session_id, status="STOPPED")
    from footfall.api.deps import Container

    container: Container = api.http.app.state.container  # type: ignore[attr-defined]
    container.repo.finish_session(session_id, "INTERRUPTED", error_code=None)
    refused = api.http.post(f"/api/v1/sessions/{session_id}/resume")
    assert refused.status_code == 409
    assert "camera" in refused.json()["error"]["message"]
