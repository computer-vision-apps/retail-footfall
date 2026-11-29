"""Exact ground truth from the scene script.

Truth deliberately does not use CrossingEngine, so a bug in the engine cannot agree with itself. It
reads the true foot path: a crossing is a change of sign that reaches a small margin on the far side.
"""

from dataclasses import dataclass
from typing import Any

import numpy as np

from footfall.domain.crossing import Direction
from footfall.domain.geometry import OrientedLine, Point
from footfall.synthetic.scenes import DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, Actor, SceneSpec

TRUTH_MARGIN_PX = 6.0
_EXACT_ZERO = 1e-12  # a path point lying exactly on the line counts as the crossing frame
_ASPECT = 0.38


@dataclass(frozen=True, slots=True)
class TruthEvent:
    actor_id: int
    frame: int
    direction: Direction


def person_height(foot_y: float, frame_height: int) -> float:
    """Pixel height for a person standing at a floor position: nearer the camera is taller."""
    return (0.30 + 0.45 * (foot_y - 0.5) / 0.45) * frame_height


def scene_line(scene: SceneSpec) -> OrientedLine:
    return OrientedLine.from_normalized(DOOR_A, DOOR_B, DOOR_ENTRY_SIDE, (scene.width, scene.height))


def _actor_events(actor: Actor, scene: SceneSpec, line: OrientedLine) -> list[TruthEvent]:
    events: list[TruthEvent] = []
    stable = 0
    last_zero_cross = 0
    previous = 0.0
    for frame in range(actor.path[0].frame, min(actor.path[-1].frame, scene.frames - 1) + 1):
        position = actor.position(frame)
        if position is None:  # pragma: no cover - the range above stays within the path
            continue
        distance = line.signed_distance(Point(position[0] * scene.width, position[1] * scene.height))
        if previous * distance < 0 or (abs(previous) < _EXACT_ZERO and frame != actor.path[0].frame):
            last_zero_cross = frame
        previous = distance
        if abs(distance) < TRUTH_MARGIN_PX:
            continue
        side = 1 if distance > 0 else -1
        if stable not in {0, side}:
            direction = Direction.IN if side > 0 else Direction.OUT
            events.append(TruthEvent(actor.actor_id, last_zero_cross, direction))
        stable = side
    return events


def truth_events(scene: SceneSpec) -> list[TruthEvent]:
    line = scene_line(scene)
    events = [event for actor in scene.actors for event in _actor_events(actor, scene, line)]
    return sorted(events, key=lambda event: (event.frame, event.actor_id))


def actor_box(actor: Actor, frame: int, scene: SceneSpec) -> tuple[float, float, float, float] | None:
    position = actor.position(frame)
    if position is None:
        return None
    foot_x, foot_y = position[0] * scene.width, position[1] * scene.height
    height = person_height(position[1], scene.height)
    half_width = height * _ASPECT / 2
    return (foot_x - half_width, foot_y - height, foot_x + half_width, foot_y)


def _clip(box: tuple[float, float, float, float], scene: SceneSpec) -> tuple[int, int, int, int]:
    x1, y1, x2, y2 = box
    return (max(int(x1), 0), max(int(y1), 0), min(int(x2), scene.width), min(int(y2), scene.height))


def _frame_boxes(frame: int, scene: SceneSpec) -> list[list[float]]:
    """Boxes for one frame, far to near. Visibility is the share not hidden by nearer people or the frame edge."""
    visible = [(a, box) for a in scene.actors if (box := actor_box(a, frame, scene)) is not None]
    visible.sort(key=lambda item: -item[1][3])  # nearest first
    covered = np.zeros((scene.height, scene.width), dtype=bool)
    blocked = scene.obstruction is not None and scene.obstruction[0] <= frame < scene.obstruction[1]
    rows: list[list[float]] = []
    for actor, box in visible:
        x1, y1, x2, y2 = _clip(box, scene)
        full_area = max((box[2] - box[0]) * (box[3] - box[1]), 1.0)
        if x2 <= x1 or y2 <= y1:
            fraction = 0.0
        else:
            uncovered = int((~covered[y1:y2, x1:x2]).sum())
            fraction = uncovered / full_area
            covered[y1:y2, x1:x2] = True
        rows.append([*box, float(actor.actor_id), 0.0 if blocked else round(min(fraction, 1.0), 3)])
    return rows


def build_truth(scene: SceneSpec) -> dict[str, Any]:
    return {
        "scene": scene.scene_id,
        "annotation": "generated-from-script",
        "fps": scene.fps,
        "frames": scene.frames,
        "width": scene.width,
        "height": scene.height,
        "line": {"a": [DOOR_A.x, DOOR_A.y], "b": [DOOR_B.x, DOOR_B.y], "entrySide": DOOR_ENTRY_SIDE.value},
        "events": [
            {"actor": event.actor_id, "frame": event.frame, "direction": event.direction.value}
            for event in truth_events(scene)
        ],
        "boxes": [_frame_boxes(frame, scene) for frame in range(scene.frames)],
    }
