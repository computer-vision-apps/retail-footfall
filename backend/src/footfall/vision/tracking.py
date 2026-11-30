"""The tracker contract and the choice between the three trackers."""

from typing import Protocol

from footfall.vision.sort import ByteTracker, SortTracker
from footfall.vision.tracker import IouTracker, TrackerConfig
from footfall.vision.types import Detection, Track

TRACKERS = ("bytetrack", "sort", "greedy")


class Tracker(Protocol):
    @property
    def next_id(self) -> int: ...

    def seed_next_id(self, next_id: int) -> None: ...

    def reset(self) -> None: ...

    def update(self, detections: list[Detection]) -> list[Track]: ...


def build_tracker(name: str, config: TrackerConfig) -> Tracker:
    if name == "bytetrack":
        return ByteTracker(config)
    if name == "sort":
        return SortTracker(config)
    if name == "greedy":
        return IouTracker(config)
    raise ValueError(f"unknown tracker {name!r}")
