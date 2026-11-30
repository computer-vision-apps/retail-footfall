"""Print where tracks are relative to the counting line, frame by frame, on one evaluation clip.

    python exercises/trace_track.py mot17-09 150 280            # every track between frames 150 and 280
    python exercises/trace_track.py mot17-09 150 280 --track 7  # one track

Needs the clips (python -m footfall.evaluation.fetch) and cached detections (one run of footfall.evaluation.realeval).
Columns: frame, track number, signed distance of the foot point from the line in pixels (positive = inside),
position along the line (0 = point A, 1 = point B), and the track's detector score.
"""

import argparse
from pathlib import Path

from footfall.domain.geometry import EntrySide, OrientedLine, Point
from footfall.evaluation import realeval
from footfall.evaluation.realdata import load_manifest


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("clip")
    parser.add_argument("start", type=int)
    parser.add_argument("end", type=int)
    parser.add_argument("--track", type=int)
    parser.add_argument("--tracker", default="bytetrack", choices=("bytetrack", "sort", "greedy"))
    args = parser.parse_args()
    root = realeval.ROOT
    spec = load_manifest(realeval.REAL / "manifest.json").clip(args.clip)
    model = root / "models" / "object_detection_yolox_2022nov.onnx"
    clip = realeval.load_clip(spec, realeval.LoadOptions(root / ".cache" / "eval", model, 4, frozenset({"yolox"})))
    found = clip.detections["yolox"]
    config = realeval.app_config(spec, detector="yolox", tracker=args.tracker, stride=1, overrides={})
    run = realeval.replay(clip, config)
    line = OrientedLine.from_normalized(Point(spec.line.ax, spec.line.ay), Point(spec.line.bx, spec.line.by),
                                        EntrySide(spec.line.entrySide), (found.width, found.height))
    print(f"band: {config.band_fraction * found.height:.1f} px either side of the line")
    print("true crossings:", [(e.frame, e.direction.value) for e in clip.truth])
    print("counted:", [(e.frame_index, e.direction.value, f"#{e.track_id}") for e in run.pipeline.events])
    for frame, tracks in zip(run.frames, run.tracks, strict=True):
        if args.start <= frame <= args.end:
            for t in tracks:
                if args.track in (None, t.track_id):
                    foot = t.box.foot
                    print(f"{frame:5d}  #{t.track_id:<4d} {line.signed_distance(foot):8.1f}  "
                          f"{line.projection(foot):5.2f}  {t.confidence:.2f}")


if __name__ == "__main__":
    main()
