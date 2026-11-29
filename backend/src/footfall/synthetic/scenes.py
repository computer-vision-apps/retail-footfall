"""Scripted doorway scenes. Every actor's path is authored, so the true crossings are known exactly.

Coordinates are normalized to the frame. The door line is slanted on purpose: on a slanted line the
centre of a person and their feet cross at different moments, which the anchor experiment measures.
"""

import random
from dataclasses import dataclass, field

from footfall.domain.geometry import EntrySide, Point

DOOR_A = Point(0.60, 0.42)
DOOR_B = Point(0.40, 0.98)
DOOR_ENTRY_SIDE = EntrySide.LEFT  # travelling top to bottom along the door, the store is on screen-right
EDGE = 0.14


@dataclass(frozen=True, slots=True)
class Waypoint:
    x: float
    y: float
    frame: int


@dataclass(frozen=True, slots=True)
class Actor:
    actor_id: int
    path: tuple[Waypoint, ...]
    palette: int

    def position(self, frame: int) -> tuple[float, float] | None:
        """Foot position at a frame, or None when the actor is not in the scene."""
        if frame < self.path[0].frame or frame > self.path[-1].frame:
            return None
        for start, end in zip(self.path, self.path[1:], strict=False):
            if start.frame <= frame <= end.frame:
                span = max(end.frame - start.frame, 1)
                t = (frame - start.frame) / span
                return (start.x + (end.x - start.x) * t, start.y + (end.y - start.y) * t)
        return (self.path[-1].x, self.path[-1].y)


@dataclass(frozen=True, slots=True)
class SceneSpec:
    scene_id: str
    title: str
    fps: int
    frames: int
    seed: int
    actors: tuple[Actor, ...]
    width: int = 640
    height: int = 360
    expected_in: int = 0
    expected_out: int = 0
    lighting: tuple[tuple[int, float], ...] = ((0, 1.0),)
    noise_sigma: float = 2.0
    blur_kernel: int = 0
    obstruction: tuple[int, int] | None = None
    conditions: tuple[str, ...] = field(default_factory=tuple)
    # "dev": may be used to choose parameters. "test": reported only, but was visible during development.
    # "sealed": authored after the counting code was frozen and evaluated once; never used to choose anything.
    split: str = "test"


class _Script:
    """Builds actors one at a time so IDs and palettes stay reproducible for a seed."""

    def __init__(self, seed: int, fps: int) -> None:
        self.rng = random.Random(seed)  # ruff: ignore[suspicious-non-cryptographic-random-usage] - reproducible fixture layout, not security
        self.fps = fps
        self.actors: list[Actor] = []

    def add(self, points: list[tuple[float, float, int]]) -> None:
        path = tuple(Waypoint(x, y, frame) for x, y, frame in points)
        self.actors.append(Actor(len(self.actors) + 1, path, palette=self.rng.randrange(1000)))

    def walk(self, start_second: float, entering: bool, speed: float = 0.27, y: float | None = None) -> None:
        """One full pass across the frame. ``speed`` is frame-widths per second."""
        floor_y = y if y is not None else self.rng.uniform(0.66, 0.88)
        start = round(start_second * self.fps)
        duration = round((1 + 2 * EDGE) / speed * self.fps)
        x0, x1 = (-EDGE, 1 + EDGE) if entering else (1 + EDGE, -EDGE)
        self.add([(x0, floor_y, start), (x1, floor_y + self.rng.uniform(-0.03, 0.03), start + duration)])

    def seconds(self, value: float) -> int:
        return round(value * self.fps)


def _clear_single() -> SceneSpec:
    script = _Script(101, 12)
    for index in range(9):
        script.walk(1.5 + index * 4.8, entering=index % 2 == 0)
    return SceneSpec(
        "clear_single", "One person at a time, even light", 12, 12 * 50, 101, tuple(script.actors),
        expected_in=5, expected_out=4, conditions=("clean",), split="dev",
    )  # fmt: skip


def _crowd_occlusion() -> SceneSpec:
    script = _Script(202, 12)
    for index in range(8):
        base = 1.5 + index * 5.0
        entering = index % 2 == 0
        script.walk(base, entering, y=0.70)
        script.walk(base + 0.5, entering, y=0.78)
        script.walk(base + 1.6, not entering, y=0.86)
    return SceneSpec(
        "crowd_occlusion", "Small groups with opposing flows and occlusion", 12, 12 * 50, 202, tuple(script.actors),
        expected_in=12, expected_out=12, conditions=("crowd", "occlusion"),
    )  # fmt: skip


def _low_light() -> SceneSpec:
    script = _Script(303, 12)
    for index in range(8):
        script.walk(1.5 + index * 5.0, entering=index % 2 == 1)
    return SceneSpec(
        "low_light", "Dim scene with sensor noise", 12, 12 * 46, 303, tuple(script.actors),
        expected_in=4, expected_out=4, lighting=((0, 0.34),), noise_sigma=5.0, conditions=("low_light", "noise"),
    )  # fmt: skip


def _empty_lighting() -> SceneSpec:
    return SceneSpec(
        "empty_lighting", "Empty scene with a lighting change", 12, 12 * 20, 404, (),
        lighting=((0, 1.0), (80, 1.0), (120, 0.6), (180, 1.0)), conditions=("empty", "illumination"),
    )  # fmt: skip


def _loiter_backtrack() -> SceneSpec:
    script = _Script(505, 12)
    s = script.seconds
    # Stands on the line, then turns back: no crossing.
    script.add([(-EDGE, 0.75, s(1)), (0.47, 0.75, s(4)), (0.47, 0.75, s(8)), (-EDGE, 0.75, s(11))])
    # Approaches and backtracks short of the line: no crossing.
    script.add([(1 + EDGE, 0.82, s(12)), (0.62, 0.82, s(15)), (1 + EDGE, 0.82, s(18))])
    # Goes in, changes their mind and comes back out: one IN and one OUT.
    script.add([(-EDGE, 0.78, s(19)), (0.75, 0.78, s(23)), (0.75, 0.78, s(24)), (-EDGE, 0.78, s(28))])
    # Crosses, leaves, then re-enters: IN, OUT, IN.
    script.add([
        (-EDGE, 0.72, s(29)), (0.8, 0.72, s(33)), (0.15, 0.72, s(36)), (1 + EDGE, 0.72, s(41)),
    ])  # fmt: skip
    return SceneSpec(
        "loiter_backtrack", "Loitering on the line, backtracking and re-entry", 12, 12 * 44, 505, tuple(script.actors),
        expected_in=3, expected_out=2, conditions=("loiter", "backtrack", "reentry"), split="dev",
    )  # fmt: skip


def _fast_low_fps() -> SceneSpec:
    script = _Script(606, 6)
    for index in range(8):
        script.walk(1.0 + index * 3.5, entering=index % 2 == 0, speed=0.62)
    return SceneSpec(
        "fast_low_fps", "Fast walkers at 6 frames per second", 6, 6 * 32, 606, tuple(script.actors),
        expected_in=4, expected_out=4, conditions=("low_fps", "speed"),
    )  # fmt: skip


def _obstruction() -> SceneSpec:
    script = _Script(707, 12)
    for index in range(5):
        script.walk(1.5 + index * 5.5, entering=index % 2 == 0)
    return SceneSpec(
        "obstruction", "Camera covered while someone crosses", 12, 12 * 32, 707, tuple(script.actors),
        expected_in=3, expected_out=2, obstruction=(12 * 8, 12 * 11), conditions=("obstruction",),
    )  # fmt: skip


def _low_res_blur() -> SceneSpec:
    script = _Script(808, 12)
    for index in range(6):
        script.walk(1.5 + index * 5.0, entering=index % 2 == 0)
    return SceneSpec(
        "low_res_blur", "Low resolution with lens blur", 12, 12 * 36, 808, tuple(script.actors),
        width=320, height=180, expected_in=3, expected_out=3, noise_sigma=3.0, blur_kernel=5,
        conditions=("low_resolution", "blur"),
    )  # fmt: skip


def _clip_boundary() -> SceneSpec:
    script = _Script(909, 12)
    frames = 12 * 14
    # Already almost at the line on the first frame.
    script.add([(0.36, 0.78, 0), (1 + EDGE, 0.78, script.seconds(3))])
    script.walk(4.5, entering=False)
    # Finishes crossing just before the clip ends and is still in frame at the last frame.
    script.add([(-EDGE, 0.8, frames - script.seconds(3)), (0.62, 0.8, frames - 1)])
    return SceneSpec(
        "clip_boundary", "Crossings at the first and last frames of a clip", 12, frames, 909, tuple(script.actors),
        expected_in=2, expected_out=1, conditions=("clip_boundary",),
    )  # fmt: skip


# ---- Sealed scenes -------------------------------------------------------------------------------------------
# Authored AFTER the detector, tracker and crossing engine were frozen (their SHA-256 hashes are in the evaluation
# results), and evaluated once. No setting was chosen or changed by looking at them.
# See docs/architecture.md, section 13.


def _rush_hour() -> SceneSpec:
    script = _Script(1101, 12)
    lanes = (0.70, 0.80, 0.88)
    for index in range(16):
        script.walk(1.0 + index * 2.9, entering=index % 3 != 1, y=lanes[index % 3])
    return SceneSpec(
        "rush_hour", "Busy two-way flow with crossing paths", 12, 12 * 52, 1101, tuple(script.actors),
        expected_in=11, expected_out=5, conditions=("crowd", "opposing_flows"), split="sealed",
    )  # fmt: skip


def _side_by_side() -> SceneSpec:
    script = _Script(1202, 12)
    for index in range(8):
        start = 1.5 + index * 5.0
        script.walk(start, index % 2 == 0, y=0.72)
        script.walk(start + 0.3, index % 2 == 0, y=0.80)
    return SceneSpec(
        "side_by_side", "Pairs walking shoulder to shoulder", 12, 12 * 45, 1202, tuple(script.actors),
        expected_in=8, expected_out=8, conditions=("groups", "occlusion"), split="sealed",
    )  # fmt: skip


def _slow_walkers() -> SceneSpec:
    script = _Script(1303, 12)
    for index in range(5):
        script.walk(1.0 + index * 9.0, entering=index % 2 == 0, speed=0.10)
    return SceneSpec(
        "slow_walkers", "Very slow walkers", 12, 12 * 52, 1303, tuple(script.actors),
        expected_in=3, expected_out=2, conditions=("slow_motion",), split="sealed",
    )  # fmt: skip


def _far_small() -> SceneSpec:
    script = _Script(1404, 12)
    for index in range(8):
        script.walk(1.5 + index * 5.0, entering=index % 2 == 0, y=0.52 + 0.04 * (index % 2))
    return SceneSpec(
        "far_small", "Small, distant people", 12, 12 * 45, 1404, tuple(script.actors),
        expected_in=4, expected_out=4, conditions=("small_subjects",), split="sealed",
    )  # fmt: skip


def _lighting_flicker() -> SceneSpec:
    script = _Script(1505, 12)
    frames = 12 * 40
    for index in range(6):
        script.walk(1.5 + index * 6.0, entering=index % 2 == 0)
    flicker = tuple((frame, 1.0 if (frame // 6) % 2 == 0 else 0.8) for frame in range(0, frames, 6))
    return SceneSpec(
        "lighting_flicker", "Light flickering twice a second", 12, frames, 1505, tuple(script.actors),
        expected_in=3, expected_out=3, lighting=flicker, conditions=("illumination", "flicker"), split="sealed",
    )  # fmt: skip


def _mixed_noise() -> SceneSpec:
    script = _Script(1606, 12)
    for index in range(6):
        script.walk(1.5 + index * 5.5, entering=index % 2 == 0)
    return SceneSpec(
        "mixed_noise", "Heavy sensor noise and blur at low resolution", 12, 12 * 40, 1606, tuple(script.actors),
        width=480, height=270, noise_sigma=8.0, blur_kernel=3, expected_in=3, expected_out=3,
        conditions=("noise", "blur", "low_resolution"), split="sealed",
    )  # fmt: skip


SCENES: dict[str, SceneSpec] = {
    scene.scene_id: scene
    for scene in (
        _clear_single(), _crowd_occlusion(), _low_light(), _empty_lighting(), _loiter_backtrack(),
        _fast_low_fps(), _obstruction(), _low_res_blur(), _clip_boundary(),
        _rush_hour(), _side_by_side(), _slow_walkers(), _far_small(), _lighting_flicker(), _mixed_noise(),
    )
}  # fmt: skip


def scene_ids() -> list[str]:
    return list(SCENES)


def get_scene(scene_id: str) -> SceneSpec:
    return SCENES[scene_id]
