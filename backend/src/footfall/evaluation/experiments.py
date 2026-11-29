"""The experiment suite. Run: python -m footfall.evaluation.experiments --out evaluation/results [--yolox].

Detector parameters were chosen on the ``dev`` scenes only. The ``test`` scenes were visible while the detector
was being developed, so the split is a reporting discipline, not a sealed hold-out: see docs/architecture.md.
"""

import argparse
import json
import sys
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from footfall.domain.geometry import EntrySide
from footfall.evaluation.environment import describe
from footfall.evaluation.restart import restart_experiment
from footfall.evaluation.runner import DetectionCache, build_cache, evaluate, load_frames
from footfall.evaluation.truthfile import TruthData, load_truth
from footfall.service.config import CountingConfig, LineConfig
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, SCENES
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.types import VideoFrame
from footfall.vision.yolox import YoloxDetector

LINE = LineConfig(DOOR_A.x, DOOR_A.y, DOOR_B.x, DOOR_B.y, EntrySide(DOOR_ENTRY_SIDE))
BASE = CountingConfig(line=LINE)
BANDS = (0.0, 0.02, 0.04, 0.08)
MIN_FRAMES = (1, 4, 8)
IOUS = (0.1, 0.15, 0.3)
GATES = (0.0, 1.5)
DUPLICATE_RADII = (0.0, 0.12)
YOLOX_STRIDE = 2
Run = dict[str, Any]


def _label(config: CountingConfig, *fields: str) -> str:
    return ",".join(f"{name}={getattr(config, name)}" for name in fields)


@dataclass(frozen=True)
class _Clip:
    """One decoded clip with its truth and its cached detector output."""

    truth: TruthData
    frames: list[VideoFrame]
    cache: DetectionCache

    def run(self, config: CountingConfig) -> Run:
        return evaluate(self.truth, self.frames, self.cache, config)

    def sweep(self, configs: list[CountingConfig], fields: tuple[str, ...]) -> dict[str, Run]:
        return {_label(c, *fields): self.run(c) for c in configs}


def _counting_variants(clip: _Clip) -> dict[str, Any]:
    bands = [replace(BASE, band_fraction=b, min_track_frames=m) for b in BANDS for m in MIN_FRAMES]
    trackers = [
        replace(BASE, iou_threshold=i, distance_gate=g, duplicate_radius_fraction=d)
        for i in IOUS
        for g in GATES
        for d in DUPLICATE_RADII
    ]
    return {
        "baseline": clip.run(BASE),
        "anchor": clip.sweep([replace(BASE, anchor=a) for a in ("foot", "center")], ("anchor",)),
        "hysteresis": clip.sweep(bands, ("band_fraction", "min_track_frames")),
        "tracker": clip.sweep(trackers, ("iou_threshold", "distance_gate", "duplicate_radius_fraction")),
    }


def _cost_variants(path: Path, truth: TruthData, frames: list[VideoFrame]) -> dict[str, Run]:
    results: dict[str, Run] = {}
    for stride in (2, 3):
        cache = build_cache(MotionDetector(MotionConfig()), frames, stride)
        results[f"stride={stride},width=native"] = evaluate(truth, frames, cache, replace(BASE, stride=stride))
    small = load_frames(path, max_width=320)
    results["stride=1,width=320"] = evaluate(truth, small, build_cache(MotionDetector(MotionConfig()), small), BASE)
    return results


def _yolox_variant(detector: YoloxDetector, truth: TruthData, frames: list[VideoFrame]) -> dict[str, Run]:
    cache = build_cache(detector, frames, YOLOX_STRIDE)
    motion = build_cache(MotionDetector(MotionConfig()), frames, YOLOX_STRIDE)
    config = replace(BASE, stride=YOLOX_STRIDE)
    return {"yolox": evaluate(truth, frames, cache, config), "motion": evaluate(truth, frames, motion, config)}


def run_clip(root: Path, scene_id: str, detector: YoloxDetector | None) -> dict[str, Any]:
    path = root / "samples" / f"{scene_id}.mp4"
    truth = load_truth(root / "samples" / f"{scene_id}.truth.json")
    frames = load_frames(path)
    cache = build_cache(MotionDetector(MotionConfig()), frames)
    out: dict[str, Any] = {"scene": scene_id, "split": SCENES[scene_id].split, "frames": truth.frames, "fps": truth.fps}
    out.update(_counting_variants(_Clip(truth, frames, cache)))
    out["cost"] = _cost_variants(path, truth, frames)
    out["restart"] = restart_experiment(frames, truth, BASE)
    if detector is not None:
        out["detectors"] = _yolox_variant(detector, truth, frames)
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, required=True, help="Directory for a new experimental sweep")
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--yolox", action="store_true", help="also run the pretrained detector (needs models/)")
    parser.add_argument("--only", nargs="*", default=None)
    args = parser.parse_args(argv)
    if (args.out / "results.json").exists():
        parser.error("choose a new output directory to preserve existing evidence")
    detector = YoloxDetector(args.root / "models" / "object_detection_yolox_2022nov.onnx") if args.yolox else None
    clips = []
    for scene_id in args.only or list(SCENES):
        sys.stdout.write(f"evaluating {scene_id}\n")
        sys.stdout.flush()
        clips.append(run_clip(args.root, scene_id, detector))
    command = "python -m footfall.evaluation.experiments " + " ".join(argv if argv is not None else sys.argv[1:])
    document = {
        "schemaVersion": 1,
        "environment": describe(args.root, command),
        "tolerance": {"seconds": 1.5, "occupancyIntervalSeconds": 5.0},
        "clips": clips,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    with (args.out / "results.json").open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps(document, indent=1) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
