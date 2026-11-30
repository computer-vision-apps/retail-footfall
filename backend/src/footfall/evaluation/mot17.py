"""MOT17 ground truth: read ``gt.txt``, scale it to the video in use, and derive line crossings from it.

MOT17 boxes and identities were drawn by people, frame by frame, including through occlusion. A crossing is
derived from those human tracks with a deliberately simple rule that does not share code with the crossing
engine under test: a person crosses when their annotated foot point moves from one stable side of the line to
the other inside the line's span. Data terms: CC BY-NC-SA 3.0 (see docs/dataset-register.md).
"""

from collections import defaultdict
from dataclasses import dataclass

from footfall.domain.crossing import Direction
from footfall.domain.geometry import OrientedLine, Zone
from footfall.evaluation.events import EventRecord
from footfall.vision.types import Box

PEDESTRIAN = 1
# Person on a vehicle, static person, distractor, reflection: predictions on these are neither rewarded nor
# punished by the MOTChallenge protocol.
DISTRACTOR_CLASSES = frozenset({2, 7, 8, 12})
_FIELDS = 9
MAX_GT_LINES = 500_000

TruthBoxes = list[list[list[float]]]  # per frame: [x1, y1, x2, y2, actor, visibility]


class Mot17Error(ValueError):
    """The ground-truth text is malformed or too large."""


@dataclass(frozen=True, slots=True)
class GtBox:
    frame: int  # 0-based, matching the decoded video
    track_id: int
    box: Box
    considered: bool
    category: int
    visibility: float

    @property
    def is_pedestrian(self) -> bool:
        return self.considered and self.category == PEDESTRIAN


def parse_gt(text: str, *, scale: float, frames: int) -> list[GtBox]:
    """Parse ``frame,id,x,y,w,h,consider,class,visibility`` rows (1-based frames) into scaled boxes."""
    lines = text.splitlines()
    if len(lines) > MAX_GT_LINES:
        raise Mot17Error("ground truth has too many rows")
    found: list[GtBox] = []
    for number, line in enumerate(lines, start=1):
        if not line.strip():
            continue
        parts = line.split(",")
        if len(parts) < _FIELDS:
            raise Mot17Error(f"row {number} has too few fields")
        try:
            frame, track = int(parts[0]) - 1, int(parts[1])
            x, y, w, h = (float(v) * scale for v in parts[2:6])
            considered, category, visibility = int(parts[6]) == 1, int(parts[7]), float(parts[8])
        except ValueError as error:
            raise Mot17Error(f"row {number} is not numeric") from error
        if 0 <= frame < frames and w > 0 and h > 0:
            found.append(GtBox(frame, track, Box(x, y, x + w, y + h), considered, category, visibility))
    return found


def per_frame_truth(boxes: list[GtBox], frames: int) -> TruthBoxes:
    """Pedestrian boxes per frame in the evaluation format ``[x1, y1, x2, y2, actor, visibility]``."""
    rows: TruthBoxes = [[] for _ in range(frames)]
    for item in boxes:
        if item.is_pedestrian:
            b = item.box
            rows[item.frame].append([b.x1, b.y1, b.x2, b.y2, float(item.track_id), item.visibility])
    return rows


def derive_crossings(boxes: list[GtBox], line: OrientedLine, *, band: float, span_margin: float) -> list[EventRecord]:
    """Crossings of the annotated pedestrians' foot points, dated to the first frame on the new side.

    Leaving the line's span forgets the side, so walking around the end of a door never counts.
    """
    tracks: dict[int, list[GtBox]] = defaultdict(list)
    for item in boxes:
        if item.is_pedestrian:
            tracks[item.track_id].append(item)
    events: list[EventRecord] = []
    for items in tracks.values():
        side: Zone | None = None
        for item in sorted(items, key=lambda b: b.frame):
            zone = line.classify(item.box.foot, band, span_margin)
            if zone is Zone.OFF_SPAN:
                side = None
            elif zone is not Zone.BAND:
                if side is not None and zone is not side:
                    events.append(EventRecord(item.frame, Direction.IN if zone is Zone.INSIDE else Direction.OUT))
                side = zone
    return sorted(events, key=lambda e: (e.frame, e.direction.value))
