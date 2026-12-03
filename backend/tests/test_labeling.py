"""Blind labelling: a second person marks crossings without seeing the draft or the counter's output, and the two
are compared before anything becomes the truth a clip is scored against."""

import json
from pathlib import Path
from typing import Any

import pytest
from conftest import EVAL_LINE

from footfall.evaluation import labeling, realeval
from footfall.evaluation.realdata import load_manifest

REAL = Path(__file__).resolve().parents[2] / "evaluation" / "real"


def _labels(tmp_path: Path) -> Path:
    return tmp_path / "labels"


def _truth(clip: str, annotator: str, marks: list[tuple[int, str]], *, reviewed: bool = True) -> dict[str, Any]:
    return {
        "schemaVersion": 1, "clip": clip, "line": EVAL_LINE,
        "annotation": {"method": "watched it", "annotator": annotator, "date": "2026-12-02",
                       "reviewedByPerson": reviewed, "confidence": "high"},
        "events": [{"time_ms": t, "direction": d} for t, d in marks],
    }  # fmt: skip


def _file(tmp_path: Path, name: str, document: dict[str, Any]) -> Path:
    path = tmp_path / name
    path.write_text(json.dumps(document), encoding="utf-8")
    return path


def _draft_marks(evalset: Path) -> list[tuple[int, str]]:
    draft = json.loads((evalset.parent / "truth" / "stock-walk.truth.json").read_text(encoding="utf-8"))
    return [(e["time_ms"], e["direction"]) for e in draft["events"]]


def test_the_labelling_request_shows_the_video_and_the_line_and_nothing_else(evalset: Path, tmp_path: Path) -> None:
    packet = labeling.export_request(evalset, tmp_path / "out", ["stock-walk", "stock-unmarked"])
    document = json.loads(packet.read_text(encoding="utf-8"))
    assert [c["id"] for c in document["clips"]] == ["stock-walk", "stock-unmarked"]
    first = document["clips"][0]
    assert set(first) == {"id", "title", "videoUrl", "videoSha256", "line"}
    assert first["line"] == EVAL_LINE
    text = packet.read_text(encoding="utf-8")
    for leaked in ("events", "predicted", "annotator", "marks", "truth", "count"):
        assert leaked not in text.replace("Mark crossings", ""), leaked


def test_changing_the_draft_does_not_change_the_request(evalset: Path, tmp_path: Path) -> None:
    first = labeling.export_request(evalset, tmp_path / "a", ["stock-walk"]).read_text(encoding="utf-8")
    truth = evalset.parent / "truth" / "stock-walk.truth.json"
    original = truth.read_text(encoding="utf-8")
    try:
        truth.write_text(json.dumps(_truth("stock-walk", "somebody else", [(1, "IN"), (2, "OUT"), (3, "IN")])))
        second = labeling.export_request(evalset, tmp_path / "b", ["stock-walk"]).read_text(encoding="utf-8")
    finally:
        truth.write_text(original, encoding="utf-8")
    assert first == second


def test_an_independent_label_is_accepted_and_kept_apart_from_the_draft(evalset: Path, tmp_path: Path) -> None:
    marks = _draft_marks(evalset)
    sent = _file(tmp_path, "sam.json", _truth("stock-walk", "Sam Rivera", marks))
    kept = labeling.import_label(sent, manifest=evalset, labels=_labels(tmp_path))
    assert kept.parent == _labels(tmp_path)
    assert kept.name.startswith("stock-walk.sam-rivera")
    assert json.loads(kept.read_text(encoding="utf-8"))["annotation"]["annotator"] == "Sam Rivera"
    with pytest.raises(labeling.LabelingError, match="already"):
        labeling.import_label(sent, manifest=evalset, labels=_labels(tmp_path))


@pytest.mark.parametrize(
    ("change", "message"),
    [
        ({"clip": "no-such-clip"}, "unknown clip"),
        ({"line": {**EVAL_LINE, "ax": 0.9}}, "line"),
        ({"annotation": {"method": "m", "annotator": "Sam", "date": "2026-12-02", "reviewedByPerson": False,
                         "confidence": "low"}}, "person"),
        ({"annotation": {"method": "m", "annotator": "a", "date": "2026-12-02", "reviewedByPerson": True,
                         "confidence": "high"}}, "draft"),
    ],
)  # fmt: skip
def test_a_label_that_could_not_be_independent_is_refused(
    evalset: Path, tmp_path: Path, change: dict[str, Any], message: str
) -> None:
    document = {**_truth("stock-walk", "Sam", _draft_marks(evalset)), **change}
    with pytest.raises(labeling.LabelingError, match=message):
        labeling.import_label(_file(tmp_path, "x.json", document), manifest=evalset, labels=_labels(tmp_path))
    assert not list(_labels(tmp_path).glob("*")) if _labels(tmp_path).exists() else True


def test_labels_that_agree_within_the_tolerance_are_adjudicated_as_agreed(evalset: Path, tmp_path: Path) -> None:
    near = [(t + 400, d) for t, d in _draft_marks(evalset)]
    labeling.import_label(_file(tmp_path, "s.json", _truth("stock-walk", "Sam", near)), manifest=evalset,
                          labels=_labels(tmp_path))  # fmt: skip
    report = labeling.adjudicate("stock-walk", manifest=evalset, labels=_labels(tmp_path))
    assert (report.status, report.agreed, report.only_draft, report.only_independent) == ("agreed", 2, [], [])


def test_labels_that_disagree_are_listed_not_merged(evalset: Path, tmp_path: Path) -> None:
    marks = _draft_marks(evalset)
    other = [(marks[0][0], "OUT" if marks[0][1] == "IN" else "IN"), (marks[1][0] + 30_000, marks[1][1])]
    labeling.import_label(_file(tmp_path, "s.json", _truth("stock-walk", "Sam", other)), manifest=evalset,
                          labels=_labels(tmp_path))  # fmt: skip
    report = labeling.adjudicate("stock-walk", manifest=evalset, labels=_labels(tmp_path))
    assert report.status == "disputed"
    assert report.agreed == 0
    assert len(report.only_draft) == 2
    assert len(report.only_independent) == 2
    assert not (_labels(tmp_path) / "adjudicated").exists()


def test_without_an_independent_label_there_is_nothing_to_adjudicate(evalset: Path, tmp_path: Path) -> None:
    with pytest.raises(labeling.LabelingError, match="independent"):
        labeling.adjudicate("stock-walk", manifest=evalset, labels=_labels(tmp_path))


def test_agreed_labels_become_the_truth_a_clip_is_scored_against(evalset: Path, tmp_path: Path) -> None:
    marks = _draft_marks(evalset)
    labeling.import_label(_file(tmp_path, "s.json", _truth("stock-walk", "Sam", marks)), manifest=evalset,
                          labels=_labels(tmp_path))  # fmt: skip
    adopted = labeling.adopt("stock-walk", manifest=evalset, labels=_labels(tmp_path), resolution=None)
    assert adopted == _labels(tmp_path) / "adjudicated" / "stock-walk.truth.json"
    options = realeval.LoadOptions(
        evalset.parents[1] / "data", Path("unused.onnx"), 1, frozenset({"motion"}),
        evalset.parent / "truth", _labels(tmp_path) / "adjudicated",
    )  # fmt: skip
    clip = realeval.load_clip(load_manifest(evalset).clip("stock-walk"), options)
    assert clip.labels.state == "independent-adjudicated"
    assert clip.labels.annotator == "Sam"


def test_a_dispute_needs_a_third_person_to_decide(evalset: Path, tmp_path: Path) -> None:
    marks = _draft_marks(evalset)
    wrong = [(marks[0][0] + 30_000, marks[0][1])]
    labeling.import_label(_file(tmp_path, "s.json", _truth("stock-walk", "Sam", wrong)), manifest=evalset,
                          labels=_labels(tmp_path))  # fmt: skip
    with pytest.raises(labeling.LabelingError, match="disputed"):
        labeling.adopt("stock-walk", manifest=evalset, labels=_labels(tmp_path), resolution=None)
    by_labeller = _file(tmp_path, "r1.json", _truth("stock-walk", "Sam", marks))
    with pytest.raises(labeling.LabelingError, match="third"):
        labeling.adopt("stock-walk", manifest=evalset, labels=_labels(tmp_path), resolution=by_labeller)
    by_third = _file(tmp_path, "r2.json", _truth("stock-walk", "Jo Okafor", marks))
    kept = labeling.adopt("stock-walk", manifest=evalset, labels=_labels(tmp_path), resolution=by_third)
    assert json.loads(kept.read_text(encoding="utf-8"))["annotation"]["annotator"] == "Jo Okafor"


def test_the_repository_holds_no_human_labels_nobody_supplied() -> None:
    """Counts for the doorway clips stay pending until a person supplies them: nothing is adopted without a record."""
    adopted = sorted((REAL / "labels" / "adjudicated").glob("*.truth.json"))
    for path in adopted:
        clip = path.name.removesuffix(".truth.json")
        document = json.loads(path.read_text(encoding="utf-8"))
        assert document["annotation"]["reviewedByPerson"] is True, path.name
        assert list((REAL / "labels").glob(f"{clip}.*.label.json")), f"{clip} has no independent label on file"
        assert (REAL / "labels" / "adjudication" / f"{clip}.json").is_file(), f"{clip} has no adjudication record"


def test_pending_clips_are_the_doorway_clips_with_no_adjudicated_truth(evalset: Path, tmp_path: Path) -> None:
    assert labeling.pending(evalset, _labels(tmp_path)) == {"stock-walk": "human-labeled", "stock-unmarked": "absent"}
    marks = _draft_marks(evalset)
    labeling.import_label(_file(tmp_path, "s.json", _truth("stock-walk", "Sam", marks)), manifest=evalset,
                          labels=_labels(tmp_path))  # fmt: skip
    labeling.adopt("stock-walk", manifest=evalset, labels=_labels(tmp_path), resolution=None)
    assert labeling.pending(evalset, _labels(tmp_path)) == {"stock-unmarked": "absent"}
