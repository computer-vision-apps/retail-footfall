"""Counting configuration. Lines are stored normalized (0..1) so they survive a resolution change."""

from dataclasses import dataclass

from footfall.domain.geometry import EntrySide, Point, validate_normalized_line

ANCHORS = ("foot", "center")
DETECTORS = ("motion", "yolox")
MIN_WIDTH = 64
MAX_BAND_FRACTION = 0.25  # of frame height; a wider hysteresis band would swallow the whole doorway
MAX_DUPLICATE_RADIUS_FRACTION = 0.5


@dataclass(frozen=True, slots=True)
class LineConfig:
    ax: float
    ay: float
    bx: float
    by: float
    entry_side: EntrySide

    def __post_init__(self) -> None:
        validate_normalized_line(Point(self.ax, self.ay), Point(self.bx, self.by))


@dataclass(frozen=True, slots=True)
class CountingConfig:
    line: LineConfig
    detector: str = "motion"
    anchor: str = "foot"
    stride: int = 1
    max_width: int | None = None
    band_fraction: float = 0.04  # hysteresis band as a share of frame height
    min_track_frames: int = 4
    track_ttl_seconds: float = 1.5
    min_confidence: float = 0.3
    iou_threshold: float = 0.15
    tracker_max_age_seconds: float = 1.0
    tracker_min_hits: int = 2
    distance_gate: float = 1.5
    duplicate_radius_fraction: float = 0.0  # share of frame height; 0 turns split-track suppression off
    duplicate_window_seconds: float = 0.5

    def __post_init__(self) -> None:
        checks = {
            "detector": self.detector in DETECTORS,
            "anchor": self.anchor in ANCHORS,
            "stride": self.stride >= 1,
            "max_width": self.max_width is None or self.max_width >= MIN_WIDTH,
            "band_fraction": 0.0 <= self.band_fraction <= MAX_BAND_FRACTION,
            "min_track_frames": self.min_track_frames >= 1,
            "track_ttl_seconds": self.track_ttl_seconds > 0,
            "min_confidence": 0.0 <= self.min_confidence <= 1.0,
            "iou_threshold": 0.0 <= self.iou_threshold <= 1.0,
            "tracker_max_age_seconds": self.tracker_max_age_seconds >= 0,
            "tracker_min_hits": self.tracker_min_hits >= 1,
            "distance_gate": self.distance_gate >= 0,
            "duplicate_radius_fraction": 0.0 <= self.duplicate_radius_fraction <= MAX_DUPLICATE_RADIUS_FRACTION,
            "duplicate_window_seconds": self.duplicate_window_seconds >= 0,
        }
        for name, valid in checks.items():
            if not valid:
                raise ValueError(f"invalid {name}")
