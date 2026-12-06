"""The real-footage evaluation, run end to end on a small synthetic stand-in so it needs no downloads."""

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from conftest import SHA

from footfall.domain.crossing import Direction
from footfall.evaluation import realeval
from footfall.evaluation.detcache import ClipDetections, detect_clip, load_or_detect
from footfall.evaluation.mot17 import GtBox, parse_gt
from footfall.evaluation.mot_metrics import mot_scores
from footfall.service.source_config import SourceConfig
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.types import Box, Track


def _args(manifest: Path, out: Path, *extra: str) -> list[str]:
    data = manifest.parents[1] / "data"
    return ["--split", "dev", "--out", str(out), "--manifest", str(manifest), "--data", str(data), *extra]


def test_the_evaluation_scores_counting_detection_and_tracking(evalset: Path, tmp_path: Path) -> None:
    out = tmp_path / "dev.json"
    assert realeval.main(_args(evalset, out, "--set", "detector=motion")) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    result = document["results"]["motion+greedy"]
    assert result["settings"]["tracker"] == "greedy"
    rows = {row["clip"]: row for row in result["clips"]}
    assert rows["mot-walk"]["counting"]["entry_truth"] == 1
    assert rows["stock-walk"]["counting"]["exit_truth"] == 1
    assert "counting" not in rows["stock-unmarked"]
    assert rows["mot-walk"]["tracking"]["mota"] > 0.5
    assert rows["mot-walk"]["detector"]["recall"] > 0.5
    assert result["totals"]["clips"] == 2
    assert result["totals"]["truth"] == {"in": 2, "out": 2}
    assert document["overrides"] == {}
    # the detection cache was written and is reused
    assert list((evalset.parents[1] / "data" / "detections").glob("*.json"))


def test_existing_results_are_never_replaced_and_the_test_split_is_never_tuned(evalset: Path, tmp_path: Path) -> None:
    out = tmp_path / "taken.json"
    out.write_text("{}", encoding="utf-8")
    with pytest.raises(SystemExit):
        realeval.main(_args(evalset, out))
    with pytest.raises(SystemExit):
        realeval.main(["--split", "test", "--out", str(tmp_path / "t.json"), "--set", "iou_threshold=0.2"])


def test_overrides_are_typed() -> None:
    assert realeval._overrides(["tracker=sort", "iou_threshold=0.2", "tracker_min_hits=3"]) == {
        "tracker": "sort", "iou_threshold": 0.2, "tracker_min_hits": 3,
    }  # fmt: skip


def test_the_evaluation_uses_the_settings_a_run_in_the_app_would_get(evalset: Path) -> None:
    spec = realeval.load_manifest(evalset).clip("mot-walk")
    config = realeval.app_config(spec, detector="yolox", tracker="bytetrack", stride=3, overrides={})
    expected = SourceConfig(spec.line.to_config(), detector="yolox", stride=3, tracker="bytetrack").to_counting()
    assert config == expected
    assert replace(config, iou_threshold=0.3) == realeval.app_config(
        spec, detector="yolox", tracker="bytetrack", stride=3, overrides={"iou_threshold": 0.3}
    )


def test_totals_handle_clips_without_truth() -> None:
    empty = realeval.totals([{"clip": "x", "latency": {"detectP50": 1.0, "detectP95": 2.0}}])
    assert empty["clips"] == 0
    assert empty["entryRelError"] is None
    assert empty["meanMota"] is None


def test_detections_round_trip_through_the_cache(evalset: Path, tmp_path: Path) -> None:
    video = evalset.parents[1] / "data" / "walk.mp4"
    fresh = detect_clip(video, MotionDetector(MotionConfig()), "motion", max_width=None)
    assert len(fresh.frames) == len(fresh.latency_ms) == 215
    cache = tmp_path / "c.json"
    first = load_or_detect(cache, video, lambda: MotionDetector(MotionConfig()), "motion", max_width=None)
    again = load_or_detect(cache, video, lambda: MotionDetector(MotionConfig()), "motion", max_width=None)
    assert again.frames == first.frames
    with pytest.raises(ValueError, match="schema"):
        ClipDetections.from_json({"schema": 99})


def _gt(frame: int, track: int, x: float, category: int = 1) -> GtBox:
    return GtBox(frame, track, Box(x, 0, x + 10, 30), True, category, 1.0)


def test_mot_scores_count_switches_and_ignore_distractors() -> None:
    truth = [_gt(0, 7, 0), _gt(1, 7, 2), _gt(2, 7, 4), _gt(0, 9, 100, category=7)]
    perfect = [[Track(1, Box(0, 0, 10, 30), 0.9, 1)], [Track(1, Box(2, 0, 12, 30), 0.9, 2)],
               [Track(1, Box(4, 0, 14, 30), 0.9, 3)]]  # fmt: skip
    distractor_hit = [*perfect[0], Track(5, Box(100, 0, 110, 30), 0.9, 1)]
    scores = mot_scores(truth, [0, 1, 2], [distractor_hit, perfect[1], perfect[2]])
    assert (scores.mota, scores.idf1, scores.false_positives) == (pytest.approx(1.0), pytest.approx(1.0), 0)
    switched = mot_scores(truth, [0, 1, 2], [perfect[0], perfect[1], [Track(2, Box(4, 0, 14, 30), 0.9, 1)]])
    assert switched.id_switches == 1


def test_parsed_gt_can_drive_the_metrics() -> None:
    boxes = parse_gt("1,3,0,0,10,30,1,1,1\n", scale=1.0, frames=1)
    assert mot_scores(boxes, [0], [[]]).misses == 1


def test_mot_crossing_truth_is_dated_in_frames(evalset: Path) -> None:
    options = realeval.LoadOptions(evalset.parents[1] / "data", Path("unused.onnx"), 1, frozenset({"motion"}))
    clip = realeval.load_clip(realeval.load_manifest(evalset).clip("mot-walk"), options)
    assert [e.direction for e in clip.truth] == [Direction.IN, Direction.OUT]
    assert clip.frame_count == 215


def _score_with_truth_marks(evalset: Path, tmp_path: Path, marks: list[dict[str, Any]] | None) -> dict[str, Any]:
    """Score the stock clip against a truth file with ``marks`` (None = no truth file at all)."""
    manifest = realeval.load_manifest(evalset)
    spec = manifest.clip("stock-walk")
    truth_dir = tmp_path / "truth"
    truth_dir.mkdir()
    if marks is None:
        spec = spec.model_copy(update={"truth": None})
    else:
        original = json.loads((evalset.parent / "truth" / "stock-walk.truth.json").read_text(encoding="utf-8"))
        (truth_dir / "stock-walk.truth.json").write_text(json.dumps({**original, "events": marks}), encoding="utf-8")
    options = realeval.LoadOptions(
        evalset.parents[1] / "data", Path("unused.onnx"), 1, frozenset({"motion"}), truth_dir
    )
    clip = realeval.load_clip(spec, options)
    config = realeval.app_config(spec, detector="motion", tracker="greedy", stride=1, overrides={})
    return realeval.score(clip, config)


def test_a_fully_marked_clip_with_no_crossings_counts_every_crossing_the_app_makes_as_false(
    evalset: Path, tmp_path: Path
) -> None:
    row = _score_with_truth_marks(evalset, tmp_path, marks=[])
    spurious = row["predicted"]["in"] + row["predicted"]["out"]
    assert spurious >= 1  # the synthetic walkers do cross the line, and the truth says nobody did
    assert row["annotated"] is True
    assert row["counting"]["falseCounts"] == spurious
    assert row["counting"]["entry_truth"] == row["counting"]["exit_truth"] == 0
    assert realeval.totals([row])["falseCounts"] == spurious


def test_a_clip_without_marks_stays_unscored(evalset: Path, tmp_path: Path) -> None:
    row = _score_with_truth_marks(evalset, tmp_path, marks=None)
    assert row["annotated"] is False
    assert "counting" not in row
    assert realeval.totals([row])["clips"] == 0


def _rows(evalset: Path, tmp_path: Path) -> dict[str, dict[str, Any]]:
    out = tmp_path / "dev.json"
    assert realeval.main(_args(evalset, out, "--set", "detector=motion")) == 0
    document = json.loads(out.read_text(encoding="utf-8"))
    return {row["clip"]: row for row in document["results"]["motion+greedy"]["clips"]}


def test_every_row_says_where_its_clip_came_from_and_who_made_its_labels(evalset: Path, tmp_path: Path) -> None:
    rows = _rows(evalset, tmp_path)
    street, doorway, unmarked = rows["mot-walk"], rows["stock-walk"], rows["stock-unmarked"]
    assert street["group"] == "street"
    assert doorway["group"] == "doorway"
    assert street["provenance"]["labels"]["state"] == "program-derived"
    assert doorway["provenance"]["labels"] == {"state": "human-labeled", "annotator": "a", "marks": 2}
    assert unmarked["provenance"]["labels"] == {"state": "absent", "annotator": None, "marks": 0}
    assert doorway["provenance"]["source"] == {
        "title": "stock-walk", "author": "test", "license": "test", "pageUrl": "https://example.org",
        "sha256": SHA, "location": "stock-walk", "split": "dev",
    }  # fmt: skip


def test_an_unchecked_ai_draft_is_labelled_as_a_draft(evalset: Path, tmp_path: Path) -> None:
    draft = json.loads((evalset.parent / "truth" / "stock-walk.truth.json").read_text(encoding="utf-8"))
    draft["annotation"] = {**draft["annotation"], "reviewedByPerson": False, "annotator": "AI coding assistant"}
    truth_dir = tmp_path / "truth"
    truth_dir.mkdir()
    (truth_dir / "stock-walk.truth.json").write_text(json.dumps(draft), encoding="utf-8")
    options = realeval.LoadOptions(
        evalset.parents[1] / "data", Path("unused.onnx"), 1, frozenset({"motion"}), truth_dir
    )
    clip = realeval.load_clip(realeval.load_manifest(evalset).clip("stock-walk"), options)
    assert clip.labels.state == "author-draft"
    assert clip.labels.annotator == "AI coding assistant"


def test_street_and_doorway_clips_are_totalled_separately_with_raw_counts(evalset: Path, tmp_path: Path) -> None:
    out = tmp_path / "dev.json"
    assert realeval.main(_args(evalset, out, "--set", "detector=motion")) == 0
    result = json.loads(out.read_text(encoding="utf-8"))["results"]["motion+greedy"]
    street, doorway = result["groups"]["street"], result["groups"]["doorway"]
    assert (street["clips"], doorway["clips"]) == (1, 1)
    assert street["truth"] == doorway["truth"] == {"in": 1, "out": 1}
    for group in (street, doorway):
        assert set(group["predicted"]) == {"in", "out"}
        assert group["matched"] + group["missed"] == 2  # every true crossing is matched or missed
        assert group["labelStates"] == sorted(group["labelStates"])
    assert street["labelStates"] == ["program-derived"]
    assert doorway["labelStates"] == ["human-labeled"]
    assert result["totals"]["clips"] == 2  # the pooled figure is still there, but the groups are what is published
