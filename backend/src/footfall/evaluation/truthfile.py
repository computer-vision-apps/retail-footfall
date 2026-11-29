"""Loads and validates a ground-truth file. Truth is untrusted input like any other file."""

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from footfall.domain.crossing import Direction
from footfall.evaluation.events import EventRecord

MAX_TRUTH_BYTES = 20_000_000


class TruthError(ValueError):
    """The truth file is missing, too large or malformed."""


@dataclass(frozen=True, slots=True)
class TruthData:
    scene: str
    fps: float
    frames: int
    width: int
    height: int
    events: list[EventRecord]
    boxes: list[list[list[float]]]  # per frame: [x1, y1, x2, y2, actor, visibility]


def _require(raw: dict[str, Any], key: str, kind: type | tuple[type, ...]) -> Any:
    value = raw.get(key)
    if not isinstance(value, kind) or isinstance(value, bool):
        raise TruthError(f"truth file field {key!r} is missing or has the wrong type")
    return value


def load_truth(path: Path) -> TruthData:
    if not path.is_file():
        raise TruthError("truth file not found")
    if path.stat().st_size > MAX_TRUTH_BYTES:
        raise TruthError("truth file is too large")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError) as error:
        raise TruthError("truth file is not valid JSON") from error
    if not isinstance(raw, dict):
        raise TruthError("truth file must be a JSON object")
    frames = int(_require(raw, "frames", int))
    boxes = _require(raw, "boxes", list)
    if len(boxes) != frames:
        raise TruthError("truth file box list does not match its frame count")
    events = [EventRecord(int(item["frame"]), Direction(item["direction"])) for item in _require(raw, "events", list)]
    return TruthData(
        scene=str(_require(raw, "scene", str)),
        fps=float(_require(raw, "fps", (int, float))),
        frames=frames,
        width=int(_require(raw, "width", int)),
        height=int(_require(raw, "height", int)),
        events=events,
        boxes=boxes,
    )
