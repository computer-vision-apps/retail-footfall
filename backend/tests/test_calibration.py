"""Counting lines are saved with a code revision and the frozen split before anything is scored, and a door clip that
has never been scored can be scored only once, only against independent labels."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest
from conftest import EVAL_LINE

from footfall.evaluation import calibration, realeval
from footfall.evaluation.realdata import LineSpec

MOVED = {**EVAL_LINE, "ay": 0.6, "by": 0.9}


def _split(evalset: Path) -> Path:
    return evalset.parent / "split.json"


def _save(evalset: Path, out: Path, **overrides: Any) -> None:
    options: dict[str, Any] = {
        "name": "threshold", "lines": {"stock-walk": LineSpec(**EVAL_LINE)}, "basis": "the line as committed",
        "exploratory": False, "informed_by": [], "split_path": _split(evalset), "revision": "abc1234",
    }  # fmt: skip
    calibration.save(out, **{**options, **overrides})


def _args(manifest: Path, out: Path, *extra: str) -> list[str]:
    data = manifest.parents[1] / "data"
    return ["--split", "dev", "--out", str(out), "--manifest", str(manifest), "--data", str(data), *extra]


def test_a_saved_calibration_names_its_revision_and_the_split_it_belongs_to(evalset: Path, tmp_path: Path) -> None:
    out = tmp_path / "threshold.json"
    _save(evalset, out)
    saved = json.loads(out.read_text(encoding="utf-8"))
    assert saved["revision"] == "abc1234"
    assert saved["splitFileSha256"] == hashlib.sha256(_split(evalset).read_bytes()).hexdigest()
    assert saved["exploratory"] is False
    with pytest.raises(FileExistsError):
        _save(evalset, out)  # a saved calibration is never replaced


def test_a_calibration_saved_for_a_different_split_is_refused(evalset: Path, tmp_path: Path) -> None:
    out = tmp_path / "threshold.json"
    _save(evalset, out)
    _split(evalset).write_text('{"dev": ["changed"]}', encoding="utf-8")
    try:
        with pytest.raises(calibration.CalibrationError, match="split"):
            calibration.load(out, split_path=_split(evalset))
    finally:
        _split(evalset).write_text("{}", encoding="utf-8")


def test_an_exploratory_calibration_must_say_what_it_was_chosen_after_seeing(evalset: Path, tmp_path: Path) -> None:
    with pytest.raises(calibration.CalibrationError, match="informed"):
        _save(evalset, tmp_path / "x.json", exploratory=True, informed_by=[])


def test_the_evaluation_counts_on_the_calibrated_line_and_says_which_calibration_it_used(
    evalset: Path, tmp_path: Path
) -> None:
    out = tmp_path / "moved.json"
    _save(evalset, out, name="moved", lines={"stock-walk": LineSpec(**MOVED)}, exploratory=True,
          informed_by=["stock-walk"], basis="moved after watching misses")  # fmt: skip
    results = tmp_path / "dev.json"
    assert realeval.main(_args(evalset, results, "--set", "detector=motion", "--calibration", str(out))) == 0
    document = json.loads(results.read_text(encoding="utf-8"))
    rows = {r["clip"]: r for r in document["results"]["motion+greedy"]["clips"]}
    assert rows["stock-walk"]["line"] == {**MOVED}
    assert rows["mot-walk"]["line"] == EVAL_LINE  # clips the calibration does not name keep the committed line
    used = document["calibration"]
    assert (used["name"], used["exploratory"], used["revision"]) == ("moved", True, "abc1234")
    assert used["informedBy"] == ["stock-walk"]
    assert used["sha256"] == hashlib.sha256(out.read_bytes()).hexdigest()


def test_without_a_calibration_the_committed_lines_are_used_and_the_results_say_so(
    evalset: Path, tmp_path: Path
) -> None:
    results = tmp_path / "dev.json"
    assert realeval.main(_args(evalset, results, "--set", "detector=motion")) == 0
    assert json.loads(results.read_text(encoding="utf-8"))["calibration"] is None


def test_a_settled_calibration_cannot_move_a_line_away_from_the_marks_made_against_it(
    evalset: Path, tmp_path: Path
) -> None:
    out = tmp_path / "moved.json"
    _save(evalset, out, name="moved", lines={"stock-walk": LineSpec(**MOVED)})
    with pytest.raises(SystemExit):
        realeval.main(_args(evalset, tmp_path / "dev.json", "--set", "detector=motion", "--calibration", str(out)))


def _adjudicated(evalset: Path, tmp_path: Path) -> Path:
    """An adjudicated truth file for the stock clip, as the labelling tool writes it."""
    original = json.loads((evalset.parent / "truth" / "stock-walk.truth.json").read_text(encoding="utf-8"))
    folder = tmp_path / "adjudicated"
    folder.mkdir()
    note = {"method": "blind second label agreed with the draft", "annotator": "Pat", "reviewedByPerson": True}
    (folder / "stock-walk.truth.json").write_text(
        json.dumps({**original, "annotation": {**original["annotation"], **note}}), encoding="utf-8"
    )
    return folder


def _holdout_args(evalset: Path, tmp_path: Path, name: str, *extra: str) -> list[str]:
    return _args(evalset, tmp_path / name, "--holdout", "stock-walk", "--holdout-log", str(tmp_path / "log.json"),
                 *extra)  # fmt: skip


def test_a_door_clip_without_independent_labels_cannot_be_used_up(evalset: Path, tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        realeval.main(_holdout_args(evalset, tmp_path, "h1.json"))
    assert not (tmp_path / "log.json").exists()
    assert not (tmp_path / "h1.json").exists()


def test_a_door_clip_with_independent_labels_is_scored_once_and_never_again(evalset: Path, tmp_path: Path) -> None:
    folder = _adjudicated(evalset, tmp_path)
    args = _holdout_args(evalset, tmp_path, "h1.json", "--adjudicated", str(folder), "--set", "detector=motion")
    assert realeval.main(args) == 0
    document = json.loads((tmp_path / "h1.json").read_text(encoding="utf-8"))
    assert list(document["results"]) == ["motion+greedy"]  # one variant: the one the app would use
    assert [r["clip"] for r in document["results"]["motion+greedy"]["clips"]] == ["stock-walk"]
    assert document["results"]["motion+greedy"]["clips"][0]["provenance"]["labels"]["state"] == (
        "independent-adjudicated"
    )
    log = json.loads((tmp_path / "log.json").read_text(encoding="utf-8"))
    assert [e["clip"] for e in log["evaluated"]] == ["stock-walk"]
    assert log["evaluated"][0]["resultsSha256"] == hashlib.sha256((tmp_path / "h1.json").read_bytes()).hexdigest()
    with pytest.raises(SystemExit):
        realeval.main(_holdout_args(evalset, tmp_path, "h2.json", "--adjudicated", str(folder)))
    assert not (tmp_path / "h2.json").exists()


def test_a_calibration_may_cover_every_clip_but_may_not_name_one_that_does_not_exist(
    evalset: Path, tmp_path: Path
) -> None:
    everything = tmp_path / "all.json"
    _save(
        evalset, everything, name="all", lines={"stock-walk": LineSpec(**EVAL_LINE), "mot-walk": LineSpec(**EVAL_LINE)}
    )
    only_stock = _args(evalset, tmp_path / "a.json", "--set", "detector=motion", "--calibration", str(everything))
    assert realeval.main(only_stock) == 0  # both clips are in the dev split here
    typo = tmp_path / "typo.json"
    _save(evalset, typo, name="typo", lines={"stock-wlak": LineSpec(**EVAL_LINE)})
    with pytest.raises(SystemExit):
        realeval.main(_args(evalset, tmp_path / "b.json", "--set", "detector=motion", "--calibration", str(typo)))


def test_lines_for_clips_in_the_other_split_are_left_alone(evalset: Path, tmp_path: Path) -> None:
    manifest = json.loads(evalset.read_text(encoding="utf-8"))
    manifest["clips"][1] = {**manifest["clips"][1], "split": "test", "location": "elsewhere"}
    other = tmp_path / "manifest" / "manifest.json"
    (other.parent / "truth").mkdir(parents=True)
    (other.parent / "split.json").write_text("{}", encoding="utf-8")
    (other.parent / "truth" / "stock-walk.truth.json").write_text(
        (evalset.parent / "truth" / "stock-walk.truth.json").read_text(encoding="utf-8"), encoding="utf-8"
    )
    other.write_text(json.dumps(manifest), encoding="utf-8")
    saved = tmp_path / "both.json"
    calibration.save(
        saved, name="both", lines={"stock-walk": LineSpec(**EVAL_LINE), "mot-walk": LineSpec(**EVAL_LINE)},
        basis="x", exploratory=False, informed_by=[], split_path=other.parent / "split.json", revision="abc1234",
    )  # fmt: skip
    data = str(evalset.parents[1] / "data")
    args = ["--split", "dev", "--out", str(tmp_path / "r.json"), "--manifest", str(other), "--data", data,
            "--set", "detector=motion", "--calibration", str(saved)]  # fmt: skip
    assert realeval.main(args) == 0
    rows = json.loads((tmp_path / "r.json").read_text(encoding="utf-8"))["results"]["motion+greedy"]["clips"]
    assert [r["clip"] for r in rows] == ["mot-walk", "stock-unmarked"]  # stock-walk is in the test split
