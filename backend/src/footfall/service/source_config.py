"""The persisted, versioned configuration of one source: the doorway line and its counting knobs."""

import json
from dataclasses import dataclass
from typing import Any

from footfall.domain.geometry import EntrySide
from footfall.service.config import CountingConfig, LineConfig


@dataclass(frozen=True, slots=True)
class SourceConfig:
    line: LineConfig
    anchor: str = "foot"
    band_fraction: float = 0.04
    min_track_frames: int = 4
    min_confidence: float = 0.3
    detector: str = "motion"
    stride: int = 1

    def to_counting(self) -> CountingConfig:
        return CountingConfig(
            line=self.line,
            detector=self.detector,
            anchor=self.anchor,
            stride=self.stride,
            band_fraction=self.band_fraction,
            min_track_frames=self.min_track_frames,
            min_confidence=self.min_confidence,
        )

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
            )  # fmt: skip
            config.to_counting()  # validates every knob once
        except (ValueError, KeyError, TypeError) as error:
            raise ValueError("invalid source configuration") from error
        return config
