"""Per-frame processing time on this CPU, measured on its own rather than inside a long evaluation.

    python -m footfall.evaluation.latency --clip pexels-6641527 --frames 150 --out evaluation/real/results/latency.json

Times the person detector at several thread counts, the classical baseline, and tracking + counting on cached
detections. Background CPU use is recorded before and after, because other programs slow the numbers down.
"""

import argparse
import json
import statistics
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psutil

from footfall.evaluation import realeval
from footfall.evaluation.detcache import REAL_LIMITS
from footfall.evaluation.environment import describe
from footfall.evaluation.realdata import load_manifest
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


def measure(clip_id: str, count: int, threads: list[int], model: Path) -> dict[str, Any]:
    spec = load_manifest(realeval.REAL / "manifest.json").clip(clip_id)
    video = realeval.ROOT / ".cache" / "eval" / spec.download.file
    frames = [f for f, _ in zip(iter_frames(video, REAL_LIMITS, max_width=realeval.MAX_DETECT_WIDTH), range(count),
                                strict=False)]  # fmt: skip
    height, width = frames[0].image.shape[:2]
    detectors: dict[str, Callable[[], Detector]] = {f"yolox threads={n}": _yolox(model, n) for n in threads}
    detectors["motion (classical baseline)"] = lambda: MotionDetector(MotionConfig())
    results = {name: time_detector(build(), frames) for name, build in detectors.items()}
    options = realeval.LoadOptions(realeval.ROOT / ".cache" / "eval", model, 4, frozenset({"yolox"}))
    clip = realeval.load_clip(spec, options)
    for tracker in ("bytetrack", "sort", "greedy"):
        config = realeval.app_config(spec, detector="yolox", tracker=tracker, stride=1, overrides={})
        stats = realeval.replay(clip, config).pipeline.stats()
        results[f"track + count ({tracker})"] = {"p50": round(stats.latency_p50_ms, 3),
                                                  "p95": round(stats.latency_p95_ms, 3)}  # fmt: skip
    return {"clip": clip_id, "frameSize": [width, height], "framesTimed": len(frames), "milliseconds": results}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--clip", default="pexels-6641527")
    parser.add_argument("--frames", type=int, default=150)
    parser.add_argument("--threads", default="1,2,4,8")
    parser.add_argument("--model", type=Path, default=realeval.ROOT / "models" / "object_detection_yolox_2022nov.onnx")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.out.exists():
        parser.error("choose a new results file to preserve existing evidence")
    busy_before = psutil.cpu_percent(interval=3)
    document = measure(args.clip, args.frames, [int(n) for n in args.threads.split(",")], args.model)
    document["backgroundCpuPercent"] = {"before": busy_before, "after": psutil.cpu_percent(interval=3)}
    command = "python -m footfall.evaluation.latency " + " ".join(sys.argv[1:] if argv is None else argv)
    document["environment"] = describe(realeval.ROOT, command)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=2)
        handle.write("\n")
    sys.stdout.write(json.dumps(document["milliseconds"], indent=1) + "\n")
    sys.stdout.write(f"background CPU: {document['backgroundCpuPercent']}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
