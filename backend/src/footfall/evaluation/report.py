"""Render evaluation/results/results.json as markdown. Run: python -m footfall.evaluation.report <results.json>."""

import json
import sys
from pathlib import Path
from typing import Any

DASH = "—"
GROUPS = (
    ("anchor", "Which point of a person crosses the line"),
    ("hysteresis", "Hysteresis band and minimum track length"),
    ("tracker", "Tracker matching and duplicate suppression"),
    ("cost", "Frame skipping and resolution"),
)
Run = dict[str, Any]
# dev: used to choose settings. test: reported only, but visible during development.
# sealed: authored after the counting code was frozen and evaluated once.
SPLITS = ("dev", "test", "sealed")
SPLIT_LABELS = {"dev": "tuning", "test": "held-out", "sealed": "sealed"}


def _pct(value: float | None) -> str:
    return DASH if value is None else f"{round(value * 100)}%"


def _table(header: list[str], rows: list[list[str]]) -> list[str]:
    line = "| " + " | ".join(header) + " |"
    divider = "|" + "|".join(" --- " for _ in header) + "|"
    return [line, divider, *("| " + " | ".join(row) + " |" for row in rows), ""]


def _errors(run: Run) -> int:
    return int(run["entryAbsError"]) + int(run["exitAbsError"])


def _truth(run: Run) -> int:
    return int(run["truth"]["in"]) + int(run["truth"]["out"])


def _value(value: object) -> str:
    """A nested record (the code fingerprint) becomes ``file hash`` pairs, shortened so the table stays readable."""
    if isinstance(value, dict):
        return ", ".join(f"{name} {str(digest)[:12]}" for name, digest in value.items())
    return str(value)


def _environment(document: dict[str, Any]) -> list[str]:
    env = document["environment"]
    rows = [[f"`{key}`", _value(value)] for key, value in env.items()]
    return ["## Where these were measured", "", *_table(["Field", "Value"], rows)]


def _baseline(document: dict[str, Any]) -> list[str]:
    header = [
        "Scene",
        "Used for",
        "True in/out",
        "Counted in/out",
        "Missed",
        "False",
        "Wrong way",
        "Worst drift",
        "Detector precision",
        "Detector recall",
        "ID switches",
        "Fragments",
        "Unjudged frames",
        "p95 ms/frame",
    ]
    rows = []
    for clip in document["clips"]:
        r = clip["baseline"]
        rows.append(
            [
                clip["scene"],
                SPLIT_LABELS.get(clip["split"], "held-out"),
                f"{r['truth']['in']}/{r['truth']['out']}",
                f"{r['predicted']['in']}/{r['predicted']['out']}",
                str(r["missedCrossings"]),
                str(r["falsePositives"]),
                str(r["directionSwaps"]),
                str(r["occupancyDriftMax"]),
                _pct(r["detectorPrecision"]),
                _pct(r["detectorRecall"]),
                str(r["idSwitches"]),
                str(r["fragments"]),
                str(r["unusableFrames"]),
                f"{r['totalMsP95']:.1f}",
            ]
        )
    return ["## Baseline (motion detector) on every scene", "", *_table(header, rows)]


def _variants(document: dict[str, Any], group: str) -> list[list[str]]:
    """Per setting: [net error, true crossings, missed, false] summed separately for each split."""
    totals: dict[str, dict[str, list[int]]] = {}
    for clip in document["clips"]:
        split = clip["split"] if clip["split"] in SPLITS else "test"
        for variant, run in (clip.get(group) or {}).items():
            cell = totals.setdefault(variant, {name: [0, 0, 0, 0] for name in SPLITS})[split]
            cell[0] += _errors(run)
            cell[1] += _truth(run)
            cell[2] += int(run["missedCrossings"])
            cell[3] += int(run["falsePositives"])
    return [
        [
            variant,
            *(f"{s[name][0]} / {s[name][1]}" for name in SPLITS),
            *(f"{s[name][2]} / {s[name][3]}" for name in SPLITS[1:]),
        ]
        for variant, s in totals.items()
    ]


def _variant_sections(document: dict[str, Any]) -> list[str]:
    out = [
        "## What changes the answer",
        "",
        "Net count error is |counted - true| in each direction, summed over the scenes in each group, out of the true "
        "crossings. A miss and a false count in the same direction cancel in it, so the last column lists missed and "
        "false counts separately. "
        "Lower is better.",
        "",
    ]
    for group, title in GROUPS:
        rows = _variants(document, group)
        if rows:
            header = [
                "Setting",
                "Tuning scenes: net count error / true",
                "Held-out scenes: net count error / true",
                "Sealed scenes: net count error / true",
                "Held-out: missed / false counts",
                "Sealed: missed / false counts",
            ]
            out += [f"### {title}", "", *_table(header, rows)]
    return out


def _detectors(document: dict[str, Any]) -> list[str]:
    rows = []
    for clip in document["clips"]:
        found = clip.get("detectors")
        if not found:
            continue
        y, m = found["yolox"], found["motion"]
        rows.append(
            [
                clip["scene"],
                _pct(y["detectorRecall"]),
                _pct(m["detectorRecall"]),
                _pct(y["detectorPrecision"]),
                _pct(m["detectorPrecision"]),
                f"{_errors(y)} / {_errors(m)}",
                f"{y['totalMsP50']:.0f} / {m['totalMsP50']:.1f}",
            ]
        )
    if not rows:
        return ["## Pretrained detector against the motion baseline", "", "Not run (the model was not installed).", ""]
    header = [
        "Scene",
        "YOLOX recall",
        "Motion recall",
        "YOLOX precision",
        "Motion precision",
        "Count errors YOLOX / motion",
        "ms per frame YOLOX / motion",
    ]
    return [
        "## Pretrained detector against the motion baseline",
        "",
        "Same frames (every second one) and same counting settings.",
        "",
        *_table(header, rows),
    ]


def _restart(document: dict[str, Any]) -> list[str]:
    points = [p for clip in document["clips"] for p in clip["restart"]["checkpoints"]]
    exact_replay = sum(1 for p in points if p["replayFromStart"]["identical"])
    exact_window = sum(1 for p in points if p["rewindWindow"]["identical"])
    doubled = sum(int(p["rewindWindow"]["doubleCounted"]) for p in points)
    lost = sum(int(p["rewindWindow"]["lost"]) for p in points)
    return [
        "## Stopping and resuming a run",
        "",
        f"* Replay from the start was exact at {exact_replay} of {len(points)} interruption points.",
        f"* A short rewind window was exact at {exact_window} of {len(points)}, with {doubled} crossings counted "
        f"twice and {lost} lost in total.",
        "",
    ]


def render(document: dict[str, Any]) -> str:
    tolerance = document["tolerance"]
    lines = [
        "# Measured results",
        "",
        "Generated from `results.json` by `python -m footfall.evaluation.report`. Do not edit by hand.",
        "",
        f"A counted crossing matches a true one when it has the same direction and falls within "
        f"{tolerance['seconds']} s of it. Occupancy drift is sampled every {tolerance['occupancyIntervalSeconds']} s. "
        "All clips are synthetic (drawn figures); these numbers describe this method on these scenes only.",
        "",
        *_environment(document),
        *_baseline(document),
        *_variant_sections(document),
        *_detectors(document),
        *_restart(document),
    ]
    return "\n".join(lines).rstrip() + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        raise SystemExit("pass the path to a sweep's results.json")
    source = Path(args[0])
    target = source.parent / "results.md"
    if target.exists():
        raise SystemExit(f"report already exists: {target}")
    if not source.is_file():
        raise SystemExit(f"results file not found: {source}")
    document = json.loads(source.read_text(encoding="utf-8"))
    with target.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(render(document))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
