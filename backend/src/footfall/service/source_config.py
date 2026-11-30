"""The persisted, versioned configuration of one source: the doorway line and its counting knobs."""

import json
from collections.abc import Mapping
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Any

from footfall.domain.geometry import EntrySide
from footfall.service.config import CountingConfig, LineConfig

# Tracker settings chosen on the dev split of the real evaluation set (MOT17-02) before the test split was scored;
# see docs/evaluation.md. The greedy tracker keeps the v0.1 settings so old runs and fixtures replay exactly.
TRACKER_SETTINGS: Mapping[str, Mapping[str, Any]] = MappingProxyType(
    {
        "bytetrack": MappingProxyType({"iou_threshold": 0.1, "track_score": 0.5, "tracker_max_age_seconds": 2.0}),
        "sort": MappingProxyType({"iou_threshold": 0.1, "track_score": 0.5, "tracker_max_age_seconds": 2.0}),
        "greedy": MappingProxyType({}),
    }
)
DEFAULT_TRACKER = MappingProxyType({"yolox": "bytetrack", "motion": "greedy"})


@dataclass(frozen=True, slots=True)
class SourceConfig:
    line: LineConfig
    anchor: str = "foot"
    band_fraction: float = 0.04
    min_track_frames: int = 4
    min_confidence: float = 0.3
    detector: str = "motion"
    stride: int = 1
    tracker: str = "greedy"  # configurations saved before v0.2 have no tracker field: they used greedy

    def to_counting(self) -> CountingConfig:
        if self.tracker not in TRACKER_SETTINGS:
            raise ValueError("invalid tracker")
        base = CountingConfig(
            line=self.line,
            detector=self.detector,
            tracker=self.tracker,
            anchor=self.anchor,
            stride=self.stride,
            band_fraction=self.band_fraction,
            min_track_frames=self.min_track_frames,
            min_confidence=self.min_confidence,
        )
        return replace(base, **TRACKER_SETTINGS[self.tracker])

    def to_json(self) -> str:
        line = self.line
        document: dict[str, Any] = {
            "line": {"ax": line.ax, "ay": line.ay, "bx": line.bx, "by": line.by, "entrySide": line.entry_side.value},
            "anchor": self.anchor,
            "bandFraction": self.band_fraction,
            "minTrackFrames": self.min_track_frames,
            "minConfidence": self.min_confidence,
            "detector": self.detector,
            "stride": self.stride,
            "tracker": self.tracker,
        }
        return json.dumps(document, separators=(",", ":"))

    @classmethod
    def from_json(cls, text: str) -> "SourceConfig":
        try:
            raw = json.loads(text)
            line = raw["line"]
            config = cls(
                LineConfig(
                    float(line["ax"]), float(line["ay"]), float(line["bx"]), float(line["by"]),
                    EntrySide(line["entrySide"]),
                ),
                anchor=str(raw.get("anchor", "foot")),
                band_fraction=float(raw.get("bandFraction", 0.04)),
                min_track_frames=int(raw.get("minTrackFrames", 4)),
                min_confidence=float(raw.get("minConfidence", 0.3)),
                detector=str(raw.get("detector", "motion")),
                stride=int(raw.get("stride", 1)),
                tracker=str(raw.get("tracker", "greedy")),
            )  # fmt: skip
            config.to_counting()  # validates every knob once
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError("invalid source configuration") from error
        return config
