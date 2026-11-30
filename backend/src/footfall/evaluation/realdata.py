"""The real-footage evaluation set: a committed manifest of downloadable clips, their counting lines and truth.

Video is never committed. ``tools/fetch_eval_data.py`` downloads each file and checks it against the SHA-256 in
the manifest. Counting truth for stock clips is a list of ``{time_ms, direction}`` marks made by watching the
video; for MOT17 it is derived from the dataset's human-annotated tracks (``footfall.evaluation.mot17``).
"""

import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from footfall.domain.crossing import Direction
from footfall.domain.geometry import EntrySide
from footfall.evaluation.events import EventRecord
from footfall.service.config import LineConfig

MAX_MANIFEST_BYTES = 1_000_000
MAX_TRUTH_BYTES = 2_000_000
_SAFE_NAME = r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,99}$"


class RealDataError(ValueError):
    """The manifest or a truth file is missing, too large or malformed."""


class _Frozen(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class LineSpec(_Frozen):
    ax: float = Field(ge=0, le=1)
    ay: float = Field(ge=0, le=1)
    bx: float = Field(ge=0, le=1)
    by: float = Field(ge=0, le=1)
    entrySide: Literal["left", "right"]

    def to_config(self) -> LineConfig:
        return LineConfig(self.ax, self.ay, self.bx, self.by, EntrySide(self.entrySide))


class Download(_Frozen):
    url: str = Field(pattern=r"^https://")
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    bytes: int = Field(gt=0, le=200_000_000)
    file: str = Field(pattern=_SAFE_NAME)


class ClipSpec(_Frozen):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")
    kind: Literal["mot17", "stock"]
    split: Literal["dev", "test"]
    location: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=120)
    download: Download
    pageUrl: str = Field(pattern=r"^https://")
    author: str = Field(min_length=1, max_length=120)
    license: str = Field(min_length=1, max_length=200)
    line: LineSpec
    truth: str | None = Field(default=None, pattern=_SAFE_NAME)
    sequence: str | None = Field(default=None, pattern=r"^MOT17-\d{2}-[A-Z]+$")
    scale: float = Field(default=1.0, gt=0, le=1)
    note: str = Field(default="", max_length=400)


class Manifest(_Frozen):
    schemaVersion: Literal[1]
    mot17Labels: Download
    clips: list[ClipSpec]

    def clip(self, clip_id: str) -> ClipSpec:
        for spec in self.clips:
            if spec.id == clip_id:
                return spec
        raise RealDataError(f"unknown clip {clip_id!r}")


class Annotation(_Frozen):
    method: str = Field(min_length=1, max_length=400)
    annotator: str = Field(min_length=1, max_length=120)
    date: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    reviewedByPerson: bool
    confidence: Literal["high", "medium", "low"]


class Mark(_Frozen):
    time_ms: int = Field(ge=0, le=24 * 3600 * 1000)
    direction: Literal["IN", "OUT"]


class TruthFile(_Frozen):
    schemaVersion: Literal[1]
    clip: str = Field(min_length=1, max_length=60)
    line: LineSpec
    annotation: Annotation
    events: list[Mark] = Field(max_length=10_000)

    def records(self, fps: float) -> list[EventRecord]:
        """Marks converted to frame indices of a video decoded at ``fps``."""
        return [EventRecord(round(m.time_ms / 1000 * fps), Direction(m.direction)) for m in self.events]


def _read(path: Path, limit: int) -> str:
    if not path.is_file():
        raise RealDataError(f"{path.name} not found")
    if path.stat().st_size > limit:
        raise RealDataError(f"{path.name} is too large")
    return path.read_text(encoding="utf-8")


def load_manifest(path: Path) -> Manifest:
    text = _read(path, MAX_MANIFEST_BYTES)
    try:
        manifest = Manifest.model_validate(json.loads(text))
    except (ValueError, ValidationError) as error:
        raise RealDataError("evaluation manifest is malformed") from error
    ids = [clip.id for clip in manifest.clips]
    if len(set(ids)) != len(ids):
        raise RealDataError("evaluation manifest has duplicate clip ids")
    return manifest


def load_truth(path: Path) -> TruthFile:
    text = _read(path, MAX_TRUTH_BYTES)
    try:
        return TruthFile.model_validate(json.loads(text))
    except (ValueError, ValidationError) as error:
        raise RealDataError(f"{path.name} is malformed") from error


def same_line(a: LineSpec, b: LineSpec, tolerance: float = 1e-6) -> bool:
    """Truth only means something for the line it was marked against."""
    pairs = ((a.ax, b.ax), (a.ay, b.ay), (a.bx, b.bx), (a.by, b.by))
    return a.entrySide == b.entrySide and all(abs(x - y) <= tolerance for x, y in pairs)
