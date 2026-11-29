"""The minimal event shape both ground truth and predictions are reduced to before comparison."""

from dataclasses import dataclass

from footfall.domain.crossing import Direction


@dataclass(frozen=True, slots=True)
class EventRecord:
    frame: int
    direction: Direction
