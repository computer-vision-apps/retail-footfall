"""Counting and tracking accuracy on the real footage set (evaluation/real/manifest.json).

    python -m footfall.evaluation.realeval --split test --out evaluation/real/results/test.json
    python -m footfall.evaluation.realeval --split dev --out .tmp/sweep.json --set tracker=sort --set iou_threshold=0.3

Detections are computed once per clip and cached in .cache/eval/detections, so every detector + tracker variant
is scored on identical input. Run ``python -m footfall.evaluation.fetch`` first. Tuning (--set) is only allowed on
the dev split: the test split is reported, never tuned on.
"""

import argparse
import hashlib
import json
import statistics
import sys
from collections.abc import Callable
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any

from footfall.domain.geometry import EntrySide, OrientedLine, Point
from footfall.evaluation import holdout
from footfall.evaluation.calibration import Calibration, CalibrationError
from footfall.evaluation.calibration import load as load_calibration
from footfall.evaluation.detcache import REAL_LIMITS, ClipDetections, load_or_detect, stub_frames
from footfall.evaluation.environment import describe
from footfall.evaluation.events import EventRecord
from footfall.evaluation.metrics import count_errors, detection_metrics, match_events, occupancy_drift
from footfall.evaluation.mot17 import GtBox, derive_crossings, parse_gt, per_frame_truth
from footfall.evaluation.mot_metrics import mot_scores
from footfall.evaluation.provenance import ABSENT, PROGRAM_DERIVED, Labels, from_annotation, group_of, source_of
from footfall.evaluation.realdata import ClipSpec, load_manifest, load_truth
from footfall.evaluation.runner import OCCUPANCY_INTERVAL_SECONDS, TOLERANCE_SECONDS
from footfall.service.config import CountingConfig
from footfall.service.pipeline import CountingPipeline
from footfall.service.source_config import SourceConfig
from footfall.vision.decode import probe_video
from footfall.vision.detector import Detector
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.types import FrameDetections, Track, VideoFrame
from footfall.vision.yolox import MODEL_VERSION, YoloxDetector

ROOT = Path(__file__).resolve().parents[4]
REAL = ROOT / "evaluation" / "real"
VARIANTS = (("motion", "greedy"), ("yolox", "greedy"), ("yolox", "sort"), ("yolox", "bytetrack"))
DETECTOR_FLOOR = 0.1  # the detector reports every box above this; trackers decide what to use
MAX_DETECT_WIDTH = 1280
TRUTH_BAND_FRACTION = 0.02
DETECTION_SAMPLE_EVERY = 5  # frames between scored frames for detector precision/recall


@dataclass
class Clip:
    spec: ClipSpec
    detections: dict[str, ClipDetections]
    truth: list[EventRecord]
    boxes: list[GtBox] | None  # MOT17 human boxes in detection-frame pixels, else None
    annotated: bool  # True when someone marked this clip, even if they marked no crossings at all
    labels: Labels  # who made the truth this clip is scored against

    @property
    def frame_count(self) -> int:
        return len(next(iter(self.detections.values())).frames)


class CachedDetector:
    name = "cached"

    def __init__(self, detections: ClipDetections) -> None:
        self._frames = detections.frames

    def detect(self, frame: VideoFrame) -> FrameDetections:
        return self._frames[frame.index]

    def reset(self) -> None:
        """Cached output has no state."""


@dataclass(frozen=True)
class LoadOptions:
    data: Path
    model: Path
    threads: int
    detectors: frozenset[str]
    truth_dir: Path = REAL / "truth"
    adjudicated_dir: Path | None = None  # truth that a blind second labeller and the author agreed on, per clip


def _detect(spec: ClipSpec, options: LoadOptions) -> dict[str, ClipDetections]:
    builders: dict[str, tuple[str, Callable[[], Detector]]] = {
        "motion": ("motion-mog2-v3", lambda: MotionDetector(MotionConfig())),
        "yolox": (
            f"{MODEL_VERSION}-floor{DETECTOR_FLOOR}",
            lambda: YoloxDetector(options.model, score_threshold=DETECTOR_FLOOR, threads=options.threads),
        ),
    }
    found: dict[str, ClipDetections] = {}
    for name in sorted(options.detectors):
        label, build = builders[name]
        cache = options.data / "detections" / f"{spec.id}-{label}-w{MAX_DETECT_WIDTH}.json"
        video = options.data / spec.download.file
        found[name] = load_or_detect(cache, video, build, label, max_width=MAX_DETECT_WIDTH)
    return found


def load_clip(spec: ClipSpec, options: LoadOptions) -> Clip:
    found = _detect(spec, options)
    first = next(iter(found.values()))
    if spec.kind == "mot17" and spec.sequence:
        # gt.txt is in the original 1920-wide pixels; spec.scale maps it to the downloaded video, and the
        # detector may have seen a further scaled copy.
        scale = spec.scale * first.width / probe_video(options.data / spec.download.file, REAL_LIMITS).width
        text = (options.data / "mot17" / spec.sequence / "gt.txt").read_text(encoding="utf-8")
        boxes = parse_gt(text, scale=scale, frames=len(first.frames))
        line = spec.line
        oriented = OrientedLine.from_normalized(
            Point(line.ax, line.ay), Point(line.bx, line.by), EntrySide(line.entrySide), (first.width, first.height)
        )
        truth = derive_crossings(boxes, oriented, band=TRUTH_BAND_FRACTION * first.height, span_margin=0.1)
        return Clip(spec, found, truth, boxes, annotated=True, labels=Labels(PROGRAM_DERIVED, None, len(truth)))
    settled = adjudicated_path(spec, options.adjudicated_dir)
    source = settled or (options.truth_dir / spec.truth if spec.truth else None)
    if source is None:
        return Clip(spec, found, [], None, annotated=False, labels=Labels(ABSENT, None, 0))
    marked = load_truth(source)
    records = marked.records(first.fps)
    labels = from_annotation(marked.annotation, len(records), adjudicated=settled is not None)
    return Clip(spec, found, records, None, annotated=True, labels=labels)


def adjudicated_path(spec: ClipSpec, folder: Path | None) -> Path | None:
    """The agreed truth for this clip, if a blind second labelling has been adjudicated."""
    found = None if folder is None else folder / f"{spec.id}.truth.json"
    return found if found is not None and found.is_file() else None


def _percentile(values: list[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[min(int(fraction * len(ordered)), len(ordered) - 1)] if ordered else 0.0


@dataclass
class Replay:
    pipeline: CountingPipeline
    frames: list[int]
    tracks: list[list[Track]]


def replay(clip: Clip, config: CountingConfig) -> Replay:
    detections = clip.detections[config.detector]
    pipeline = CountingPipeline(config, (detections.width, detections.height), detections.fps,
                                detector=CachedDetector(detections))  # fmt: skip
    run = Replay(pipeline, [], [])
    for frame in stub_frames(clip.frame_count, detections.fps):
        result = pipeline.process(frame)
        if not result.skipped:
            run.frames.append(frame.index)
            run.tracks.append(result.tracks)
    return run


def _counting(clip: Clip, run: Replay, fps: float) -> dict[str, Any]:
    predicted = [EventRecord(e.frame_index, e.direction) for e in run.pipeline.events]
    errors = count_errors(clip.truth, predicted)
    matched = match_events(clip.truth, predicted, round(TOLERANCE_SECONDS * fps))
    drift = occupancy_drift(clip.truth, predicted, fps=fps, frames=clip.frame_count,
                            interval_s=OCCUPANCY_INTERVAL_SECONDS)  # fmt: skip
    return {**asdict(errors), "matched": matched.true_positives, "falseCounts": matched.false_positives,
            "missed": matched.false_negatives, "directionSwaps": matched.direction_swaps,
            "occupancyDriftMax": drift.max_abs, "occupancyDriftFinal": drift.final_signed}  # fmt: skip


def _tracking(boxes: list[GtBox], run: Replay, detections: ClipDetections, min_score: float) -> dict[str, Any]:
    truth_rows = per_frame_truth(boxes, len(detections.frames))
    sampled = [f for f in run.frames if f % DETECTION_SAMPLE_EVERY == 0]
    found = detection_metrics(
        [truth_rows[f] for f in sampled],
        [[d for d in detections.frames[f].detections if d.confidence >= min_score] for f in sampled],
    )
    mot = mot_scores(boxes, run.frames, run.tracks)
    return {
        "detector": {"precision": found.precision, "recall": found.recall, "sampledFrames": len(sampled)},
        "tracking": asdict(mot),
    }


def app_config(
    spec: ClipSpec, *, detector: str, tracker: str, stride: int, overrides: dict[str, Any]
) -> CountingConfig:
    base = SourceConfig(spec.line.to_config(), detector=detector, stride=stride, tracker=tracker).to_counting()
    return replace(base, **overrides)


def score(clip: Clip, config: CountingConfig) -> dict[str, Any]:
    detections = clip.detections[config.detector]
    run = replay(clip, config)
    stats = run.pipeline.stats()
    detect_ms = [detections.latency_ms[i] for i in run.frames]
    document: dict[str, Any] = {
        "clip": clip.spec.id,
        "group": group_of(clip.spec),
        "line": clip.spec.line.model_dump(),
        "provenance": {"source": source_of(clip.spec), "labels": clip.labels.to_json()},
        "annotated": clip.annotated,
        "frames": len(run.frames),
        "predicted": {"in": run.pipeline.entered, "out": run.pipeline.exited},
        "latency": {"detectP50": _percentile(detect_ms, 0.5), "detectP95": _percentile(detect_ms, 0.95),
                    "trackCountP50": stats.latency_p50_ms, "trackCountP95": stats.latency_p95_ms},
    }  # fmt: skip
    if clip.annotated:
        document["counting"] = _counting(clip, run, detections.fps)
    if clip.boxes is not None:
        document |= _tracking(clip.boxes, run, detections, config.track_score)
    return document


def totals(rows: list[dict[str, Any]]) -> dict[str, Any]:
    counted = [r["counting"] for r in rows if "counting" in r]
    tracked = [r["tracking"] for r in rows if "tracking" in r]
    entry_truth = sum(c["entry_truth"] for c in counted)
    exit_truth = sum(c["exit_truth"] for c in counted)
    entry_error = sum(c["entry_absolute_error"] for c in counted)
    exit_error = sum(c["exit_absolute_error"] for c in counted)
    return {
        "clips": len(counted),
        "truth": {"in": entry_truth, "out": exit_truth},
        "predicted": {
            "in": sum(r["predicted"]["in"] for r in rows if "counting" in r),
            "out": sum(r["predicted"]["out"] for r in rows if "counting" in r),
        },
        "matched": sum(c["matched"] for c in counted),
        "labelStates": sorted({r["provenance"]["labels"]["state"] for r in rows if "counting" in r}),
        "unscored": [r["clip"] for r in rows if "counting" not in r],
        "entryAbsError": entry_error,
        "exitAbsError": exit_error,
        "entryRelError": entry_error / entry_truth if entry_truth else None,
        "exitRelError": exit_error / exit_truth if exit_truth else None,
        "missed": sum(c["missed"] for c in counted),
        "falseCounts": sum(c["falseCounts"] for c in counted),
        "occupancyDriftMax": max((abs(c["occupancyDriftMax"]) for c in counted), default=None),
        "meanMota": statistics.fmean(t["mota"] for t in tracked) if tracked else None,
        "meanIdf1": statistics.fmean(t["idf1"] for t in tracked) if tracked else None,
        "idSwitches": sum(t["id_switches"] for t in tracked),
        "detectP50": statistics.median(r["latency"]["detectP50"] for r in rows),
        "detectP95": max(r["latency"]["detectP95"] for r in rows),
    }


def totals_by_group(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Street footage and doorway footage are different problems with different label quality: never pooled."""
    return {group: totals([r for r in rows if r["group"] == group]) for group in sorted({r["group"] for r in rows})}


def _overrides(pairs: list[str]) -> dict[str, Any]:
    result: dict[str, Any] = {}
    for pair in pairs:
        key, _, value = pair.partition("=")
        result[key] = (
            value if key in {"tracker", "detector", "anchor"} else float(value) if "." in value else int(value)
        )
    return result


def _variants(overrides: dict[str, Any], *, single: bool) -> list[tuple[str, str]]:
    """Every variant the overrides allow; a one-time holdout scores only the one the app would use."""
    if single:
        detector = overrides.get("detector", "yolox")
        return [(detector, overrides.get("tracker", "bytetrack" if detector == "yolox" else "greedy"))]
    return [(d, t) for d, t in VARIANTS if overrides.get("detector", d) == d and overrides.get("tracker", t) == t]


def evaluate_split(
    args: argparse.Namespace, overrides: dict[str, Any], calibration: Calibration | None = None
) -> dict[str, Any]:
    """Every detector + tracker variant on every clip of the split, each with the settings the app would use."""
    manifest = load_manifest(args.manifest)
    variants = _variants(overrides, single=bool(args.holdout))
    truth_dir = args.manifest.parent / "truth"
    specs = [c for c in manifest.clips if c.split == args.split and (not args.holdout or c.id in args.holdout)]
    if calibration is not None:
        specs = calibration.apply(specs, truth_dir, known={c.id for c in manifest.clips})
    detectors = frozenset(d for d, _ in variants)
    options = LoadOptions(args.data, args.model, args.threads, detectors, truth_dir, args.adjudicated)
    clips = [load_clip(spec, options) for spec in specs]
    settings = {k: v for k, v in overrides.items() if k not in {"detector", "tracker"}}
    results: dict[str, Any] = {}
    for detector, tracker in variants:
        configs = [
            app_config(c.spec, detector=detector, tracker=tracker, stride=args.stride, overrides=settings)
            for c in clips
        ]
        rows = [score(c, config) for c, config in zip(clips, configs, strict=True)]
        used = {k: v for k, v in asdict(configs[0]).items() if k != "line"} if configs else {}
        results[f"{detector}+{tracker}"] = {
            "settings": used, "totals": totals(rows), "groups": totals_by_group(rows), "clips": rows,
        }  # fmt: skip
    return results


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=("dev", "test"), required=True)
    parser.add_argument("--out", type=Path, required=True, help="A new JSON file; existing results are kept")
    parser.add_argument("--manifest", type=Path, default=REAL / "manifest.json")
    parser.add_argument("--data", type=Path, default=ROOT / ".cache" / "eval")
    parser.add_argument("--model", type=Path, default=ROOT / "models" / "object_detection_yolox_2022nov.onnx")
    parser.add_argument("--threads", type=int, default=8)
    parser.add_argument("--stride", type=int, default=1)
    parser.add_argument("--set", action="append", default=[], help="Override a counting setting (dev split only)")
    parser.add_argument("--calibration", type=Path, help="Counting lines saved before scoring (calibration.py)")
    parser.add_argument("--holdout", action="append", default=[], metavar="CLIP",
                        help="Score this never-scored clip once, with the app's default settings")  # fmt: skip
    parser.add_argument("--holdout-log", type=Path, default=REAL / "holdout-log.json")
    parser.add_argument("--adjudicated", type=Path, default=REAL / "labels" / "adjudicated",
                        help="Folder of truth files a blind second labeller and the author agreed on")  # fmt: skip
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _parser()
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error("choose a new results file to preserve existing evidence")
    overrides = _overrides(args.set)
    if overrides and args.split != "dev":
        parser.error("settings may only be tuned on the dev split")
    split_path = args.manifest.parent / "split.json"
    try:
        calibration = load_calibration(args.calibration, split_path=split_path) if args.calibration else None
        if args.holdout:
            settled = {c: (args.adjudicated / f"{c}.truth.json").is_file() for c in args.holdout}
            holdout.check(args.holdout_log, args.holdout, settled)
            revision = describe(ROOT, "")["revision"]
            holdout.begin(args.holdout_log, args.holdout, revision=revision,
                          calibration_sha256=calibration.sha256 if calibration else None)  # fmt: skip
        results = evaluate_split(args, overrides, calibration)
    except (CalibrationError, holdout.HoldoutError) as error:
        parser.error(str(error))
    settings = {k: v for k, v in overrides.items() if k not in {"detector", "tracker"}}
    command = "python -m footfall.evaluation.realeval " + " ".join(sys.argv[1:] if argv is None else argv)
    document = {
        "environment": describe(ROOT, command),
        "split": args.split,
        "splitFileSha256": hashlib.sha256(split_path.read_bytes()).hexdigest(),
        "stride": args.stride,
        "detectorFloor": DETECTOR_FLOOR,
        "overrides": settings,
        "calibration": calibration.describe() if calibration else None,
        "holdout": args.holdout or None,
        "results": results,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=2, default=str)
        handle.write("\n")
    if args.holdout:
        holdout.finish(args.holdout_log, args.holdout, args.out)
    for name, value in results.items():
        sys.stdout.write(f"{name}: {json.dumps(value['totals'])}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
