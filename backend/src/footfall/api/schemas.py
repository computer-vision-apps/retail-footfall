"""Request DTOs. Each field has a length, range or enum bound; unknown fields are rejected."""

import zoneinfo
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from footfall.domain.geometry import LineError, Point, validate_normalized_line

_BAD_CHARS = {chr(c) for c in range(32)} | {chr(127)}


def clean_text(value: str) -> str:
    """Trimmed text without control characters (labels shown back to the user)."""
    value = value.strip()
    if any(ch in _BAD_CHARS for ch in value):
        raise ValueError("control characters are not allowed")
    return value


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class LineIn(_Strict):
    ax: float = Field(ge=0, le=1)
    ay: float = Field(ge=0, le=1)
    bx: float = Field(ge=0, le=1)
    by: float = Field(ge=0, le=1)
    entrySide: Literal["left", "right"]

    @model_validator(mode="after")
    def _usable(self) -> "LineIn":
        try:
            validate_normalized_line(Point(self.ax, self.ay), Point(self.bx, self.by))
        except LineError as error:
            raise ValueError(str(error)) from error
        return self


class SourceConfigIn(_Strict):
    line: LineIn
    anchor: Literal["foot", "center"] = "foot"
    bandFraction: float = Field(0.04, ge=0, le=0.25)
    minTrackFrames: int = Field(4, ge=1, le=60)
    minConfidence: float = Field(0.3, ge=0, le=1)


class SourceCreate(_Strict):
    name: str = Field(min_length=1, max_length=80)
    sampleId: str = Field(pattern=r"^[a-z0-9_]{1,40}$")
    timezone: str = Field(min_length=1, max_length=64)
    retentionDays: int = Field(30, ge=1, le=3650)
    config: SourceConfigIn

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return clean_text(value)

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str) -> str:
        try:
            zoneinfo.ZoneInfo(value)
        except (zoneinfo.ZoneInfoNotFoundError, ValueError, OSError) as error:
            raise ValueError("unknown time zone") from error
        return value


class SessionCreate(_Strict):
    sourceId: str = Field(min_length=1, max_length=64)
    initialOccupancy: int = Field(0, ge=-100_000, le=100_000)
    detector: Literal["motion", "yolox"] = "yolox"
    tracker: Literal["bytetrack", "sort", "greedy"] | None = None  # None: the default for the detector
    stride: int | None = Field(None, ge=1, le=8)
    speed: float = Field(0.0, ge=0, le=64)


class CameraCreate(_Strict):
    index: int = Field(ge=0, le=9)  # a device number only: never a path, URL or stream address


class AdjustmentCreate(_Strict):
    amount: int = Field(ge=-1000, le=1000)
    reason: str = Field(min_length=1, max_length=200)

    @field_validator("amount")
    @classmethod
    def _non_zero(cls, value: int) -> int:
        if value == 0:
            raise ValueError("amount must not be zero")
        return value

    @field_validator("reason")
    @classmethod
    def _reason(cls, value: str) -> str:
        return clean_text(value)
