"""Uploading your own video: streamed and bounded, checked like any clip, usable as a source, deleted with it."""

import datetime
from collections.abc import Iterator
from pathlib import Path

import cv2
import pytest
from conftest import DOOR, Api
from fastapi.testclient import TestClient

from footfall.api.app import create_app
from footfall.service.uploads import UploadStore
from footfall.settings import Settings
from footfall.store.db import Database
from footfall.store.uploads import UploadRepository
from footfall.vision.decode import VideoLimits

LINE = {"ax": DOOR.ax, "ay": DOOR.ay, "bx": DOOR.bx, "by": DOOR.by, "entrySide": "left"}
MP4 = {"Content-Type": "video/mp4"}


def client_for(tmp_path: Path, clips: Path, **env: str) -> TestClient:
    settings = Settings.from_env(
        {"FOOTFALL_DATA_DIR": str(tmp_path / "data"), "FOOTFALL_SAMPLES_DIR": str(clips), **env}, root=tmp_path
    )
    return TestClient(create_app(settings), base_url=f"http://127.0.0.1:{settings.port}")


@pytest.fixture
def video(clips_dir: Path) -> bytes:
    return (clips_dir / "walk.mp4").read_bytes()


def upload(api: Api, data: bytes, name: str = "My door", headers: dict[str, str] | None = None) -> dict[str, object]:
    response = api.http.post("/api/v1/uploads", params={"name": name}, content=data, headers=headers or MP4)
    assert response.status_code == 201, response.text
    return dict(response.json())


def frame_count(path: Path) -> int:
    capture = cv2.VideoCapture(str(path))
    count = 0
    while capture.grab():
        count += 1
    capture.release()
    return count


def api_clip_path(tmp_path: Path, upload_id: str) -> Path:
    return next((tmp_path / "data" / "uploads").glob(f"{upload_id}.*"))


def uploaded_files(tmp_path: Path) -> list[str]:
    folder = tmp_path / "data" / "uploads"
    return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []


def test_an_uploaded_video_becomes_a_clip_that_counts_like_a_sample(api: Api, video: bytes, tmp_path: Path) -> None:
    """[UP-01]"""
    clip = upload(api, video)
    assert clip["kind"] == "upload"
    assert clip["title"] == "My door"
    assert clip["expectedIn"] is None
    upload_id = str(clip["sampleId"])
    listed = api.http.get("/api/v1/catalog").json()["items"]
    assert upload_id in {item["sampleId"] for item in listed}
    assert api.http.get(f"/api/v1/catalog/{upload_id}/frame.jpg").headers["content-type"] == "image/jpeg"
    served = api.http.get(f"/api/v1/catalog/{upload_id}/video")
    # The test clip is MPEG-4 Part 2, which browsers cannot play, so a VP8 WebM copy is served instead.
    assert served.headers["content-type"] == "video/webm"
    copy = tmp_path / "served.webm"
    copy.write_bytes(served.content)
    assert frame_count(copy) == frame_count(api_clip_path(tmp_path, upload_id))
    source = api.make_source(sampleId=upload_id)
    assert source["kind"] == "upload"
    session = api.make_session(source["sourceId"])
    summary = api.wait(session["sessionId"])
    assert (summary["entered"], summary["exited"]) == (1, 1)
    assert api.http.get(f"/api/v1/sessions/{session['sessionId']}/evaluation").json() == {"available": False}
    assert api.http.delete(f"/api/v1/sources/{source['sourceId']}").status_code == 204
    assert upload_id not in {item["sampleId"] for item in api.http.get("/api/v1/catalog").json()["items"]}
    assert uploaded_files(tmp_path) == []  # the video went with the last source that used it


def test_a_video_in_use_cannot_be_deleted_on_its_own(api: Api, video: bytes) -> None:
    upload_id = str(upload(api, video)["sampleId"])
    source = api.make_source(sampleId=upload_id)
    assert api.http.delete(f"/api/v1/uploads/{upload_id}").status_code == 409
    api.http.delete(f"/api/v1/sources/{source['sourceId']}")
    other = str(upload(api, video)["sampleId"])
    assert api.http.delete(f"/api/v1/uploads/{other}").status_code == 204
    assert api.http.delete(f"/api/v1/uploads/{other}").status_code == 422  # gone: unknown clip


@pytest.mark.parametrize(
    ("headers", "status"), [({"Content-Type": "application/json"}, 415), ({"Content-Type": "image/png"}, 415)]
)
def test_only_mp4_or_webm_bodies_are_accepted(api: Api, video: bytes, headers: dict[str, str], status: int) -> None:
    response = api.http.post("/api/v1/uploads", params={"name": "x"}, content=video, headers=headers)
    assert response.status_code == status


def test_a_file_that_is_not_a_video_is_refused_and_not_kept(api: Api, tmp_path: Path) -> None:
    """[UP-02]"""
    response = api.http.post("/api/v1/uploads", params={"name": "x"}, content=b"\x00" * 4096, headers=MP4)
    assert (response.status_code, response.json()["error"]["code"]) == (422, "invalid_media")
    assert uploaded_files(tmp_path) == []


def test_a_name_is_required_and_cleaned(api: Api, video: bytes) -> None:
    assert api.http.post("/api/v1/uploads", content=video, headers=MP4).status_code == 422
    assert api.http.post("/api/v1/uploads", params={"name": "  "}, content=video, headers=MP4).status_code == 422


def test_cross_origin_uploads_are_refused(api: Api, video: bytes) -> None:
    headers = {**MP4, "Origin": "https://evil.example"}
    assert api.http.post("/api/v1/uploads", params={"name": "x"}, content=video, headers=headers).status_code == 403


def test_json_routes_still_refuse_a_video_body(api: Api, video: bytes) -> None:
    assert api.http.post("/api/v1/sources", content=video, headers=MP4).status_code == 415


def test_an_upload_larger_than_the_bound_is_stopped_while_it_arrives(
    tmp_path: Path, clips_dir: Path, video: bytes
) -> None:
    with client_for(tmp_path, clips_dir, FOOTFALL_MAX_VIDEO_BYTES=str(len(video) - 1)) as client:
        declared = client.post("/api/v1/uploads", params={"name": "x"}, content=video, headers=MP4)
        assert declared.status_code == 413  # refused on Content-Length before reading

        def chunks() -> Iterator[bytes]:
            yield from (video[i : i + 4096] for i in range(0, len(video), 4096))

        streamed = client.post("/api/v1/uploads", params={"name": "x"}, content=chunks(), headers=MP4)
        assert streamed.status_code == 413  # no Content-Length: refused while reading
    assert uploaded_files(tmp_path) == []


def test_the_number_of_stored_uploads_is_bounded(tmp_path: Path, clips_dir: Path, video: bytes) -> None:
    with client_for(tmp_path, clips_dir, FOOTFALL_MAX_UPLOADS="1") as client:
        assert client.post("/api/v1/uploads", params={"name": "a"}, content=video, headers=MP4).status_code == 201
        second = client.post("/api/v1/uploads", params={"name": "b"}, content=video, headers=MP4)
        assert (second.status_code, second.json()["error"]["code"]) == (409, "upload_limit")


def test_expired_uploads_and_unfinished_receptions_are_cleaned_up(tmp_path: Path, clips_dir: Path) -> None:
    database = Database(tmp_path / "f.db")
    database.migrate()
    limits = VideoLimits(max_bytes=10_000_000, max_width=1920, max_height=1080, max_frames=20_000, max_duration_s=600)
    folder = tmp_path / "uploads"
    store = UploadStore(UploadRepository(database), folder, limits, max_uploads=5, ttl=datetime.timedelta(seconds=-1))
    incoming = store.begin("video/mp4")
    incoming.write((clips_dir / "walk.mp4").read_bytes())
    clip = store.commit(incoming, "old", "local")
    leftover = store.begin("video/webm; codecs=vp9")
    leftover.handle.close()
    assert store.remove_leftovers() == 1
    assert store.purge_expired() == [clip.sample_id]
    assert list(folder.iterdir()) == []
