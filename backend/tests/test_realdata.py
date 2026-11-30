"""The real evaluation set: manifest and truth validation, MOT17 parsing and crossing derivation, pinned downloads."""

import hashlib
import io
import json
import zipfile
from pathlib import Path

import pytest

from footfall.domain.crossing import Direction
from footfall.domain.geometry import EntrySide, OrientedLine, Point
from footfall.evaluation import fetch
from footfall.evaluation.mot17 import Mot17Error, derive_crossings, parse_gt, per_frame_truth
from footfall.evaluation.realdata import RealDataError, load_manifest, load_truth, same_line

ROOT = Path(__file__).resolve().parents[2]
REAL = ROOT / "evaluation" / "real"


def test_the_committed_manifest_truth_and_split_agree() -> None:
    manifest = load_manifest(REAL / "manifest.json")
    split = json.loads((REAL / "split.json").read_text(encoding="utf-8"))
    assert split["dev"] == [c.id for c in manifest.clips if c.split == "dev"]
    assert split["test"] == [c.id for c in manifest.clips if c.split == "test"]
    for clip in manifest.clips:
        if clip.truth is None:
            continue
        truth = load_truth(REAL / "truth" / clip.truth)
        assert truth.clip == clip.id
        assert same_line(truth.line, clip.line), clip.id
        digest = hashlib.sha256((REAL / "truth" / clip.truth).read_bytes()).hexdigest()
        assert split["truth"][clip.id].endswith(digest), f"{clip.id} truth changed after the split was frozen"


def test_one_location_never_spans_two_splits() -> None:
    manifest = load_manifest(REAL / "manifest.json")
    splits: dict[str, set[str]] = {}
    for clip in manifest.clips:
        splits.setdefault(clip.location, set()).add(clip.split)
    assert all(len(found) == 1 for found in splits.values())


def test_truth_marks_become_frames_at_the_video_rate() -> None:
    truth = load_truth(REAL / "truth" / "pexels-6641527.truth.json")
    records = truth.records(fps=30.0)
    assert records[0].frame == 57  # 1900 ms at 30 fps
    assert records[-1].direction is Direction.OUT
    assert not truth.annotation.reviewedByPerson


def test_malformed_or_oversized_files_are_refused(tmp_path: Path) -> None:
    bad = tmp_path / "manifest.json"
    bad.write_text('{"schemaVersion": 1, "clips": "nope"}', encoding="utf-8")
    with pytest.raises(RealDataError):
        load_manifest(bad)
    with pytest.raises(RealDataError):
        load_truth(tmp_path / "missing.json")
    big = tmp_path / "big.json"
    big.write_bytes(b" " * 2_000_001)
    with pytest.raises(RealDataError, match="too large"):
        load_truth(big)


def test_duplicate_clip_ids_are_refused(tmp_path: Path) -> None:
    document = json.loads((REAL / "manifest.json").read_text(encoding="utf-8"))
    document["clips"].append(document["clips"][0])
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(document), encoding="utf-8")
    with pytest.raises(RealDataError, match="duplicate"):
        load_manifest(path)
    with pytest.raises(RealDataError, match="unknown clip"):
        load_manifest(REAL / "manifest.json").clip("nope")


GT = "\n".join(
    [
        # frame, id, x, y, w, h, consider, class, visibility  (a walker crossing x=100 left to right)
        *(f"{f},1,{60 + 10 * f},40,20,60,1,1,1.0" for f in range(1, 9)),
        "3,2,10,10,5,5,1,7,1.0",  # a static person: never counted
        "4,3,10,10,5,5,0,1,1.0",  # not considered: ignored
        "",
    ]
)


def test_gt_rows_are_parsed_scaled_and_filtered() -> None:
    boxes = parse_gt(GT, scale=0.5, frames=8)
    walker = [b for b in boxes if b.track_id == 1]
    assert walker[0].frame == 0
    assert (walker[0].box.x1, walker[0].box.y2) == pytest.approx((35.0, 50.0))
    truth = per_frame_truth(boxes, 8)
    assert [len(rows) for rows in truth] == [1] * 8


def test_crossings_are_derived_from_annotated_foot_points() -> None:
    boxes = parse_gt(GT, scale=1.0, frames=8)
    line = OrientedLine(Point(100, 0), Point(100, 200), EntrySide.LEFT)  # moving right = inside
    events = derive_crossings(boxes, line, band=4.0, span_margin=0.1)
    assert [(e.frame, e.direction) for e in events] == [(3, Direction.IN)]  # foot x 80, 90, [band 100], 110


def test_leaving_the_span_forgets_the_side() -> None:
    rows = "1,1,10,0,10,10,1,1,1\n2,1,10,500,10,10,1,1,1\n3,1,200,500,10,10,1,1,1\n4,1,200,0,10,10,1,1,1\n"
    line = OrientedLine(Point(100, 0), Point(100, 200), EntrySide.LEFT)
    assert derive_crossings(parse_gt(rows, scale=1.0, frames=4), line, band=1.0, span_margin=0.1) == []


@pytest.mark.parametrize("text", ["1,2,3", "a,1,1,1,1,1,1,1,1"])
def test_malformed_gt_is_refused(text: str) -> None:
    with pytest.raises(Mot17Error):
        parse_gt(text, scale=1.0, frames=10)


def test_gt_with_too_many_rows_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("footfall.evaluation.mot17.MAX_GT_LINES", 2)
    with pytest.raises(Mot17Error, match="too many"):
        parse_gt("1\n2\n3", scale=1.0, frames=10)


def _download(data: bytes, url: str = "https://videos.pexels.com/v.mp4") -> fetch.Download:
    return fetch.Download(url=url, sha256=hashlib.sha256(data).hexdigest(), bytes=len(data), file="v.mp4")


def test_a_pinned_download_is_verified_and_kept(tmp_path: Path) -> None:
    data = b"video-bytes" * 100
    calls: list[str] = []

    def opener(url: str) -> io.BytesIO:
        calls.append(url)
        return io.BytesIO(data)

    target = fetch.fetch(_download(data), tmp_path, opener)
    assert target.read_bytes() == data
    fetch.fetch(_download(data), tmp_path, opener)  # already verified: no second download
    assert len(calls) == 1


@pytest.mark.parametrize("served", [b"tampered!!!", b"much longer than the pinned size"])
def test_a_wrong_or_oversized_download_is_discarded(tmp_path: Path, served: bytes) -> None:
    item = _download(b"original!!!")
    with pytest.raises(fetch.FetchError):
        fetch.fetch(item, tmp_path, lambda _url: io.BytesIO(served))
    assert list(tmp_path.iterdir()) == []


def test_hosts_outside_the_allowlist_are_refused(tmp_path: Path) -> None:
    with pytest.raises(fetch.FetchError, match="allowlist"):
        fetch.fetch(_download(b"x", "https://example.com/v.mp4"), tmp_path, lambda _url: io.BytesIO(b"x"))


def _labels(tmp_path: Path, size: int = 10) -> Path:
    path = tmp_path / "labels.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("train/MOT17-02-SDP/gt/gt.txt", "1" * size)
    return path


def test_gt_is_extracted_by_manifest_name(tmp_path: Path) -> None:
    out = fetch.extract_gt(_labels(tmp_path), "MOT17-02-SDP", tmp_path / "dest")
    assert out.read_text() == "1" * 10
    with pytest.raises(fetch.FetchError, match="not in"):
        fetch.extract_gt(_labels(tmp_path), "MOT17-04-SDP", tmp_path / "dest")


def test_oversized_gt_is_refused(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fetch, "MAX_GT_BYTES", 5)
    with pytest.raises(fetch.FetchError, match="larger"):
        fetch.extract_gt(_labels(tmp_path), "MOT17-02-SDP", tmp_path / "dest")


def test_fetch_all_downloads_clips_and_labels(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    manifest = load_manifest(REAL / "manifest.json")
    labels = _labels(tmp_path)
    served = {manifest.mot17Labels.url: labels.read_bytes()}
    clip = manifest.clip("mot17-02")
    pinned = {clip.download.url: b"clip"}
    monkeypatch.setattr(fetch, "fetch", lambda item, dest, opener: _fake_fetch(item, dest, served | pinned))
    written = fetch.fetch_all(manifest, tmp_path / "dest", {"mot17-02"})
    assert [p.name for p in written] == ["MOT17-02-SDP-raw.mp4", "gt.txt"]


def _fake_fetch(item: fetch.Download, dest: Path, served: dict[str, bytes]) -> Path:
    dest.mkdir(parents=True, exist_ok=True)
    (dest / item.file).write_bytes(served[item.url])
    return dest / item.file


def test_the_cli_reports_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def broken(*_args: object) -> list[Path]:
        raise fetch.FetchError("boom")

    monkeypatch.setattr(fetch, "fetch_all", broken)
    assert fetch.main(["--dest", str(tmp_path), "--only", "mot17-02"]) == 1
    assert "boom" in capsys.readouterr().err
    monkeypatch.setattr(fetch, "fetch_all", lambda *_args: [tmp_path / "a.mp4"])
    assert fetch.main(["--dest", str(tmp_path)]) == 0
    assert "ok  a.mp4" in capsys.readouterr().out
