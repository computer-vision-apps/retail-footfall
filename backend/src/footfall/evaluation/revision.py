"""Compare the original and revised motion detectors on the same encoded clips and counting settings."""

import argparse
import json
import sys
from dataclasses import asdict
from pathlib import Path
from typing import Any

from footfall.evaluation.environment import COUNTING_SOURCES, describe, fingerprint
from footfall.evaluation.experiments import BASE
from footfall.evaluation.runner import build_cache, count_with_cache, load_frames, score_run
from footfall.evaluation.truthfile import load_truth
from footfall.synthetic.generate import generate_all
from footfall.synthetic.revision_scenes import development
from footfall.synthetic.scenes import SceneSpec
from footfall.version import LEGACY_MOTION_MODEL_VERSION, MOTION_MODEL_VERSION
from footfall.vision.motion import MotionConfig, MotionDetector

CODE = Path(__file__).resolve().parents[1]
FREEZE_SOURCES = (
    *COUNTING_SOURCES,
    "version.py",
    "vision/types.py",
    "vision/decode.py",
    "service/source_config.py",
    "service/runner.py",
    "service/sessions.py",
    "store/repo.py",
)


def _score(scene: SceneSpec, directory: Path) -> dict[str, Any]:
    truth = load_truth(directory / f"{scene.scene_id}.truth.json")
    frames = load_frames(directory / f"{scene.scene_id}.mp4")
    scores = {}
    for model, legacy in ((LEGACY_MOTION_MODEL_VERSION, True), (MOTION_MODEL_VERSION, False)):
        cache = build_cache(MotionDetector(MotionConfig(legacy=legacy)), frames)
        run = count_with_cache(BASE, frames, cache, truth.fps)
        scores[model] = score_run(truth, run, cache)
        scores[model]["events"] = [
            {"frame": event.frame_index, "track": event.track_id, "direction": event.direction.value}
            for event in run.pipeline.events
        ]
    return scores


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--split", choices=("dev", "sealed", "pilot"), default="dev")
    parser.add_argument("--freeze", type=Path, help="A pre-existing counting source fingerprint for a sealed run")
    parser.add_argument("--out", type=Path, required=True, help="New JSON file for the results")
    parser.add_argument("--clips", type=Path, required=True, help="Directory for generated media and annotations")
    args = parser.parse_args()
    before = fingerprint(CODE, FREEZE_SOURCES)
    if args.split == "dev":
        scenes = development()
    else:
        from footfall.synthetic.release_scenes import sealed
        from footfall.synthetic.revision_scenes import sealed as pilot

        if args.freeze is None or json.loads(args.freeze.read_text(encoding="utf-8"))["sources"] != before:
            parser.error("the sealed evaluation needs a matching counting source freeze")
        scenes = sealed() if args.split == "sealed" else pilot()
    if args.out.exists():
        parser.error("choose a new results file to preserve existing evidence")

    manifest = generate_all(args.clips, scenes)
    rows = [{"scene": scene.scene_id, "scores": _score(scene, args.clips)} for scene in scenes]
    if before != fingerprint(CODE, FREEZE_SOURCES):
        raise RuntimeError("counting sources changed during evaluation")
    document = {
        "environment": describe(Path.cwd(), "python -m footfall.evaluation.revision " + " ".join(sys.argv[1:])),
        "countingSources": before,
        "countingConfig": asdict(BASE),
        "manifest": manifest,
        "clips": rows,
    }
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8", newline="\n") as handle:
        json.dump(document, handle, indent=2)
        handle.write("\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
