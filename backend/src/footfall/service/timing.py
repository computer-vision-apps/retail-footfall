"""How long a run took per frame, described so a reader knows what was timed.

One number for "the speed" is not enough: it depends on the picture size, on what is included, and on what else the
computer was doing. The summary carries the unit, what the figure covers and the sizes involved, and the screens
repeat them next to the number.
"""

from typing import Any

from footfall.service.detectors import has_scores
from footfall.vision.yolox import INPUT_SIZE

UNIT = "milliseconds per analysed frame"
COVERS = "detection, tracking and counting"


def describe_timing(
    stats: dict[str, Any], model_version: str, frame_size: tuple[int, int] | None, *, threads: int
) -> dict[str, Any] | None:
    """The timing of a run so far, or ``None`` before it has analysed a frame or if the picture size is unknown."""
    if int(stats.get("framesProcessed", 0)) <= 0 or frame_size is None or "latencyP50Ms" not in stats:
        return None
    person_detector = has_scores(model_version)
    return {
        "unit": UNIT,
        "covers": COVERS,
        "p50": float(stats["latencyP50Ms"]),
        "p95": float(stats["latencyP95Ms"]),
        "frameSize": {"width": frame_size[0], "height": frame_size[1]},
        "detectorInput": {"width": INPUT_SIZE, "height": INPUT_SIZE} if person_detector else None,
        "threads": threads if person_detector else None,
    }
