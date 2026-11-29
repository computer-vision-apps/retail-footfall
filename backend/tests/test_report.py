"""The markdown report is generated from results.json, so the documented numbers cannot drift from the measured ones."""

import json
from pathlib import Path
from typing import Any

import pytest

from footfall.evaluation.report import main, render


def run(**over: Any) -> dict[str, Any]:
    base: dict[str, Any] = {
        "truth": {"in": 3, "out": 2},
        "predicted": {"in": 3, "out": 1},
        "entryAbsError": 0,
        "exitAbsError": 1,
        "missedCrossings": 1,
        "falsePositives": 0,
        "directionSwaps": 0,
        "occupancyDriftMax": 1,
        "detectorPrecision": 0.9,
        "detectorRecall": None,
        "idSwitches": 2,
        "fragments": 3,
        "unusableFrames": 0,
        "detectMsP50": 3.0,
        "detectMsP95": 4.0,
        "totalMsP50": 3.2,
        "totalMsP95": 4.5,
        "framesProcessed": 600,
    }
    return {**base, **over}


def results() -> dict[str, Any]:
    clip = {
        "scene": "clear_single",
        "split": "dev",
        "frames": 600,
        "fps": 12,
        "baseline": run(),
        "anchor": {"anchor=foot": run(), "anchor=center": run(entryAbsError=2)},
        "hysteresis": {"band_fraction=0.04,min_track_frames=4": run()},
        "tracker": {},
        "cost": {"stride=2,width=native": run(totalMsP50=3.9)},
        "detectors": {"yolox": run(detectorRecall=0.13, totalMsP50=200.0), "motion": run(detectorRecall=0.97)},
        "restart": {
            "referenceEvents": 9,
            "checkpoints": [
                {
                    "checkpoint": 90,
                    "replayFromStart": {"identical": True},
                    "rewindWindow": {"identical": False, "doubleCounted": 3, "lost": 0},
                },
                {
                    "checkpoint": 180,
                    "replayFromStart": {"identical": True},
                    "rewindWindow": {"identical": True, "doubleCounted": 0, "lost": 0},
                },
            ],
        },
    }
    other = {**clip, "scene": "crowd_occlusion", "split": "test", "baseline": run(falsePositives=4), "detectors": None}
    sealed = {**clip, "scene": "rush_hour", "split": "sealed", "baseline": run(missedCrossings=2), "detectors": None}
    return {
        "schemaVersion": 1,
        "environment": {"date": "2026-11-12", "revision": "abc", "cpu": "test cpu", "gpu": "none used (CPU only)"},
        "tolerance": {"seconds": 1.5, "occupancyIntervalSeconds": 5.0},
        "clips": [clip, other, sealed],
    }


def test_the_report_has_the_environment_and_a_row_per_scene() -> None:
    text = render(results())
    assert "test cpu" in text
    assert "| clear_single | tuning |" in text
    assert "| crowd_occlusion | held-out |" in text
    assert "| rush_hour | sealed |" in text


def test_the_code_fingerprint_is_listed_as_short_file_hash_pairs() -> None:
    document = results()
    document["environment"]["countingSources"] = {"vision/motion.py": "ab" * 32, "domain/crossing.py": "cd" * 32}
    text = render(document)
    assert "vision/motion.py abababababab, domain/crossing.py cdcdcdcdcdcd" in text
    assert "{" not in next(row for row in text.splitlines() if row.startswith("| `countingSources`"))


# Scenario [EV-04] (docs/test-scenarios.md)
def test_sealed_scenes_are_summed_apart_from_tuning_and_held_out_scenes() -> None:
    text = render(results())
    header = next(row for row in text.splitlines() if row.startswith("| Setting | Tuning"))
    assert "Sealed scenes: net count error / true" in header
    assert "Sealed: missed / false counts" in header


def test_missing_ratios_are_dashes_not_zeros() -> None:
    assert "| — |" in render(results())


def test_variant_tables_sum_tuning_and_held_out_scenes_separately() -> None:
    text = render(results())
    assert "anchor=center" in text
    line = next(row for row in text.splitlines() if row.startswith("| anchor=center"))
    cells = [c.strip() for c in line.split("|")]
    assert cells[2] == "3 / 5"  # entry error 2 + exit error 1, over 5 true crossings (tuning scene)
    assert cells[3] == "3 / 5"  # the held-out fixture clip carries the same numbers
    assert cells[4] == "3 / 5"  # and so does the sealed one, counted in its own column


def test_the_detector_comparison_only_lists_scenes_where_it_ran() -> None:
    text = render(results())
    assert "| clear_single | 13% |" in text
    assert "crowd_occlusion | " not in text.split("Pretrained detector")[1].split("##")[0]


def test_the_restart_section_reports_both_protocols() -> None:
    text = render(results())
    assert "6 of 6" in text  # replay from the start was exact at every interruption point (2 per clip, 3 clips)
    assert "3 of 6" in text  # the rewind window was exact at one of the two points in each clip
    assert "9 crossings counted twice" in text  # 3 in each of the three clips


def test_the_command_line_writes_markdown_next_to_the_json(tmp_path: Path) -> None:
    source = tmp_path / "results.json"
    source.write_text(json.dumps(results()), encoding="utf-8")
    assert main([str(source)]) == 0
    assert (tmp_path / "results.md").read_text(encoding="utf-8").startswith("# Measured results")


def test_the_command_line_refuses_a_missing_file(tmp_path: Path) -> None:
    with pytest.raises(SystemExit):
        main([str(tmp_path / "nope.json")])
