"""Per-frame processing time on this CPU, measured on its own rather than inside a long evaluation.

    python -m footfall.evaluation.latency --clip pexels-6641527 --frames 150 --out evaluation/real/results/latency.json

Two different workloads, reported apart and never mixed in one table:

* fresh inference: the detector run on real pixels (the person detector at several thread counts, and the classical
  baseline). This is what a live camera or a first run of a clip pays per frame.
* cached tracking: the tracker and crossing engine run on stored detections, with no detector. This is what a replay
  of an evaluation costs per frame.

``--cpus N`` limits the process to its first N logical cores and writes that down, so the figures state their CPU
budget. Background CPU use is recorded before and after, because other programs slow the numbers down.
"""

import argparse
import json
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any, Protocol, overload

import psutil

from footfall.evaluation import realeval
from footfall.evaluation.detcache import REAL_LIMITS
from footfall.evaluation.environment import describe
from footfall.evaluation.realdata import load_manifest
from footfall.vision import yolox
from footfall.vision.decode import iter_frames
from footfall.vision.detector import Detector
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.types import VideoFrame
from footfall.vision.yolox import YoloxDetector

_WARMUP = 5


def _stats(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    pick = lambda q: ordered[min(int(q * len(ordered)), len(ordered) - 1)]  # ruff: ignore[lambda-assignment]
    return {"p50": round(pick(0.5), 2), "p95": round(pick(0.95), 2), "mean": round(statistics.fmean(ordered), 2)}


def time_detector(detector: Detector, frames: list[VideoFrame]) -> dict[str, float]:
    for frame in frames[:_WARMUP]:
        detector.detect(frame)
    samples = []
    for frame in frames:
        started = time.perf_counter()
        detector.detect(frame)
        samples.append((time.perf_counter() - started) * 1000)
    return _stats(samples)


def _yolox(model: Path, threads: int) -> Callable[[], Detector]:
    return lambda: YoloxDetector(model, score_threshold=0.1, threads=threads)


class _Affinity(Protocol):
    """The part of ``psutil.Process`` used to limit cores (not available on every platform)."""

    @overload
    def cpu_affinity(self, cpus: None = ...) -> list[int]: ...

    @overload
    def cpu_affinity(self, cpus: list[int]) -> None: ...


def apply_cpu_budget(requested: int | None, process: _Affinity, *, machine_cores: int) -> dict[str, Any]:
    """Limit ``process`` to its first ``requested`` cores and describe the budget the numbers were measured under."""
    if requested is None:
        return {"logicalCoresOnMachine": machine_cores, "logicalCoresUsed": machine_cores, "limited": False}
    allowed = process.cpu_affinity()
    if not 1 <= requested <= min(machine_cores, len(allowed)):
        raise ValueError(f"--cpus must be between 1 and the {len(allowed)} cores this process may use")
    process.cpu_affinity(allowed[:requested])
    return {"logicalCoresOnMachine": machine_cores, "logicalCoresUsed": requested, "limited": True}


def measure(clip_id: str, count: int, threads: list[int], model: Path) -> dict[str, Any]:
    spec = load_manifest(realeval.REAL / "manifest.json").clip(clip_id)
    video = realeval.ROOT / ".cache" / "eval" / spec.download.file
    frames = [f for f, _ in zip(iter_frames(video, REAL_LIMITS, max_width=realeval.MAX_DETECT_WIDTH), range(count),
                                strict=False)]  # fmt: skip
    height, width = frames[0].image.shape[:2]
    detectors: dict[str, Callable[[], Detector]] = {f"yolox threads={n}": _yolox(model, n) for n in threads}
    detectors["motion (classical baseline)"] = lambda: MotionDetector(MotionConfig())
    fresh = {name: time_detector(build(), frames) for name, build in detectors.items()}
    cached: dict[str, dict[str, float]] = {}
    options = realeval.LoadOptions(realeval.ROOT / ".cache" / "eval", model, 4, frozenset({"yolox"}))
    clip = realeval.load_clip(spec, options)
    for tracker in ("bytetrack", "sort", "greedy"):
        config = realeval.app_config(spec, detector="yolox", tracker=tracker, stride=1, overrides={})
        stats = realeval.replay(clip, config).pipeline.stats()
        cached[f"track + count ({tracker})"] = {"p50": round(stats.latency_p50_ms, 3),
                                                 "p95": round(stats.latency_p95_ms, 3)}  # fmt: skip
    return {"clip": clip_id, "frameSize": [width, height], "framesTimed": len(frames), "fresh": fresh, "cached": cached}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clip", default="pexels-6641527")
    parser.add_argument("--frames", type=int, default=150)
    parser.add_argument("--threads", default="1,2,4,8")
    parser.add_argument("--cpus", type=int, help="Limit the run to its first N logical cores and record the budget")
    parser.add_argument("--model", type=Path, default=realeval.ROOT / "models" / "object_detection_yolox_2022nov.onnx")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error("choose a new results file to preserve existing evidence")
    try:
        budget = apply_cpu_budget(args.cpus, psutil.Process(), machine_cores=psutil.cpu_count(logical=True) or 1)
    except ValueError as error:
        parser.error(str(error))
    busy_before = psutil.cpu_percent(interval=3)
    measured = measure(args.clip, args.frames, [int(n) for n in args.threads.split(",")], args.model)
    document = {
        "units": "milliseconds per frame",
        "clip": measured["clip"],
        "frameSize": measured["frameSize"],
        "framesTimed": measured["framesTimed"],
        "cpuBudget": budget,
        "freshInference": {
            "what": "the detector run on pixels: decode is not included, every frame is detected from scratch",
            "detectorInput": [yolox.INPUT_SIZE, yolox.INPUT_SIZE],
            "milliseconds": measured["fresh"],
        },
        "cachedTracking": {
            "what": "tracker and crossing engine on stored detections; no detector runs",
            "milliseconds": measured["cached"],
        },
        "backgroundCpuPercent": {"before": busy_before, "after": psutil.cpu_percent(interval=3)},
    }
    command = "python -m footfall.evaluation.latency " + " ".join(sys.argv[1:] if argv is None else argv)
    document["environment"] = describe(realeval.ROOT, command)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=2)
        handle.write("\n")
    sys.stdout.write(json.dumps({k: document[k] for k in ("freshInference", "cachedTracking")}, indent=1) + "\n")
    sys.stdout.write(f"background CPU: {document['backgroundCpuPercent']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
