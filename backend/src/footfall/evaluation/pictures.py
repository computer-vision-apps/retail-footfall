"""Pictures for the documentation, made from fetched clips and the counter's own output.

Every person the detector finds at any score has the top of their box pixelated, so no face is published.
Pictures are only made from clips whose licence allows it (the Pexels clips); never from MOT17 (CC BY-NC-SA).

    python -m footfall.evaluation.pictures still --clip pexels-6641343 --frame 310 --out docs/images/x.jpg
    python -m footfall.evaluation.pictures gif --clip pexels-6641527 --start 0 --end 200 --out docs/images/demo.gif
"""

import argparse
import sys
from collections import defaultdict, deque
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from typing import cast

import cv2
import numpy as np

from footfall.domain.geometry import EntrySide, OrientedLine, Point
from footfall.evaluation import realeval
from footfall.evaluation.detcache import ClipDetections
from footfall.evaluation.realdata import ClipSpec, LineSpec, load_manifest
from footfall.vision.types import Box, Image, Track

HEAD_FRACTION = 0.3  # of a standing person's box height: generous, so a tall forehead or a hat is covered too
_BLOCK = 10
_MIN_SIDE = 2
_GREEN, _ORANGE, _BLUE, _YELLOW, _WHITE = (113, 204, 46), (28, 159, 255), (255, 163, 77), (0, 196, 255), (255,) * 3
_TRAIL = 18


def pixelate_heads(image: Image, boxes: list[Box]) -> Image:
    """Replace the head end of every box with coarse blocks."""
    out = image.copy()
    height, width = out.shape[:2]
    for box in boxes:
        pad = 0.1 * box.width
        x1, x2 = max(int(box.x1 - pad), 0), min(int(box.x2 + pad), width)
        y1, y2 = max(int(box.y1 - pad), 0), min(int(box.y1 + HEAD_FRACTION * box.height), height)
        if x2 - x1 < _MIN_SIDE or y2 - y1 < _MIN_SIDE:
            continue
        region = out[y1:y2, x1:x2]
        small = cv2.resize(region, (max((x2 - x1) // _BLOCK, 1), max((y2 - y1) // _BLOCK, 1)))
        out[y1:y2, x1:x2] = cv2.resize(small, (x2 - x1, y2 - y1), interpolation=cv2.INTER_NEAREST)
    return out


@dataclass(frozen=True)
class Scene:
    line: OrientedLine
    band: float
    tracks: list[Track]
    trails: dict[int, list[tuple[int, int]]]
    flash: str | None  # "IN" or "OUT" just counted


def _pt(p: Point) -> tuple[int, int]:
    return round(p.x), round(p.y)


def draw(image: Image, scene: Scene, *, scale: float) -> Image:
    out = image.copy()
    thick = max(int(2 * scale), 1)
    nx, ny = scene.line.inward_normal()
    a, b = scene.line.a, scene.line.b
    for offset in (-scene.band, scene.band):  # the hysteresis band: a count needs a stable side beyond it
        shift = Point(nx * offset, ny * offset)
        cv2.line(out, _pt(Point(a.x + shift.x, a.y + shift.y)), _pt(Point(b.x + shift.x, b.y + shift.y)), _WHITE, 1)
    color = _GREEN if scene.flash == "IN" else _ORANGE if scene.flash == "OUT" else _GREEN
    cv2.line(out, _pt(a), _pt(b), color, thick * (4 if scene.flash else 2), cv2.LINE_AA)
    for track in scene.tracks:
        trail = scene.trails.get(track.track_id, [])
        for p, q in pairwise(trail):
            cv2.line(out, p, q, _YELLOW, thick, cv2.LINE_AA)
        box = track.box
        cv2.rectangle(out, _pt(Point(box.x1, box.y1)), _pt(Point(box.x2, box.y2)), _BLUE, thick)
        cv2.putText(out, f"#{track.track_id}", (round(box.x1), max(round(box.y1) - 6, 14)),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6 * scale, _BLUE, thick, cv2.LINE_AA)  # fmt: skip
        cv2.circle(out, _pt(box.foot), 3 * thick, _YELLOW, -1)
    if scene.flash:
        cv2.putText(out, f"{scene.flash} +1", (_pt(b)[0] + 8, _pt(b)[1] - 8), cv2.FONT_HERSHEY_SIMPLEX,
                    1.0 * scale, color, 2 * thick, cv2.LINE_AA)  # fmt: skip
    return out


def _read(video: Path, frames: list[int], max_width: int) -> dict[int, Image]:
    wanted, found = set(frames), {}
    capture = cv2.VideoCapture(str(video))
    index = 0
    try:
        while index <= max(frames):
            ok, image = capture.read()
            if not ok:
                break
            if index in wanted:
                height, width = image.shape[:2]
                if width > max_width:
                    image = cv2.resize(
                        image, (max_width, round(height * max_width / width)), interpolation=cv2.INTER_AREA
                    )
                found[index] = cast(Image, image)
            index += 1
    finally:
        capture.release()
    return found


@dataclass
class _Replayed:
    spec: ClipSpec
    found: ClipDetections
    people: ClipDetections
    run: realeval.Replay
    band: float


def _replay(clip_id: str, line: LineSpec | None, detector: str) -> _Replayed:
    root = realeval.ROOT
    spec = load_manifest(realeval.REAL / "manifest.json").clip(clip_id)
    if spec.kind != "stock":
        raise ValueError("pictures are only made from clips whose licence allows publishing")
    spec = spec.model_copy(update={"line": line or spec.line})
    model = root / "models" / "object_detection_yolox_2022nov.onnx"
    options = realeval.LoadOptions(root / ".cache" / "eval", model, 4, frozenset({detector, "yolox"}))
    clip = realeval.load_clip(spec, options)
    tracker = "bytetrack" if detector == "yolox" else "greedy"
    config = realeval.app_config(spec, detector=detector, tracker=tracker, stride=1, overrides={})
    found = clip.detections[detector]
    return _Replayed(spec, found, clip.detections["yolox"], realeval.replay(clip, config),
                     config.band_fraction * found.height)  # fmt: skip


def scenes(clip_id: str, frames: list[int], *, line: LineSpec | None, detector: str) -> tuple[list[Image], float]:
    """The chosen frames with the counter's view drawn on and heads pixelated. Uses cached detections."""
    replayed = _replay(clip_id, line, detector)
    spec, found = replayed.spec, replayed.found
    oriented = OrientedLine.from_normalized(Point(spec.line.ax, spec.line.ay), Point(spec.line.bx, spec.line.by),
                                            EntrySide(spec.line.entrySide), (found.width, found.height))  # fmt: skip
    events = {e.frame_index: e.direction.value for e in replayed.run.pipeline.events}
    images = _read(realeval.ROOT / ".cache" / "eval" / spec.download.file, frames, found.width)
    trails: dict[int, deque[tuple[int, int]]] = defaultdict(lambda: deque(maxlen=_TRAIL))
    flash_until, flash = -1, None
    out: list[Image] = []
    for frame, tracks in zip(replayed.run.frames, replayed.run.tracks, strict=True):
        for track in tracks:
            trails[track.track_id].append(_pt(track.box.foot))
        if frame in events:
            flash, flash_until = events[frame], frame + round(0.6 * found.fps)
        if frame in images:
            # Every box the detector proposed at any score, plus every track: no head is left unblurred.
            heads = [d.box for d in replayed.people.frames[frame].detections] + [t.box for t in tracks]
            scene = Scene(oriented, replayed.band, tracks, {k: list(v) for k, v in trails.items()},
                          flash if frame <= flash_until else None)  # fmt: skip
            out.append(draw(pixelate_heads(images[frame], heads), scene, scale=found.height / 720))
    return out, found.fps


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("kind", choices=("still", "gif"))
    parser.add_argument("--clip", required=True)
    parser.add_argument("--frame", type=int, default=0)
    parser.add_argument("--start", type=int, default=0)
    parser.add_argument("--end", type=int, default=0)
    parser.add_argument("--every", type=int, default=2)
    parser.add_argument("--width", type=int, default=480)
    parser.add_argument("--colors", type=int, default=64, help="GIF palette size: fewer colours, smaller file")
    parser.add_argument("--detector", choices=("yolox", "motion"), default="yolox")
    parser.add_argument("--line", help="ax,ay,bx,by,side: draw and count with another line (demo only)")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    line = None
    if args.line:
        ax, ay, bx, by, side = args.line.split(",")
        line = LineSpec(ax=float(ax), ay=float(ay), bx=float(bx), by=float(by), entrySide=side)  # type: ignore[arg-type]
    frames = [args.frame] if args.kind == "still" else list(range(args.start, args.end + 1, args.every))
    images, fps = scenes(args.clip, frames, line=line, detector=args.detector)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    if args.kind == "still":
        cv2.imwrite(str(args.out), images[0], [cv2.IMWRITE_JPEG_QUALITY, 85])
    else:
        from PIL import Image as PilImage  # documentation-only dependency

        small = [cv2.resize(i, (args.width, round(i.shape[0] * args.width / i.shape[1])), interpolation=cv2.INTER_AREA)
                 for i in images]  # fmt: skip
        pictures = [PilImage.fromarray(np.ascontiguousarray(i[:, :, ::-1])).quantize(colors=args.colors) for i in small]
        pictures[0].save(args.out, save_all=True, append_images=pictures[1:], optimize=True, loop=0,
                         duration=round(1000 * args.every / fps))  # fmt: skip
    sys.stdout.write(f"wrote {args.out} ({len(images)} frame(s))\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
