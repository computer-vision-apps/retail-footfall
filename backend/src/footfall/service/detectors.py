"""Which detector a run uses. A run stores its detector version, so a resumed run gets the same detector back."""

from dataclasses import dataclass
from pathlib import Path

from footfall.version import (
    LEGACY_MOTION_MODEL_VERSION,
    LEGACY_YOLOX_MODEL_VERSION,
    MOTION_MODEL_VERSION,
    REVISED_MOTION_MODEL_VERSION,
    YOLOX_MODEL_VERSION,
)
from footfall.vision.detector import Detector
from footfall.vision.motion import MotionConfig, MotionDetector
from footfall.vision.yolox import YoloxDetector

DETECTORS = ("yolox", "motion")
DEFAULT_DETECTOR = "yolox"
_YOLOX_VERSIONS = frozenset({YOLOX_MODEL_VERSION, LEGACY_YOLOX_MODEL_VERSION})
_MOTION_CONFIGS = {
    MOTION_MODEL_VERSION: MotionConfig(),
    REVISED_MOTION_MODEL_VERSION: MotionConfig(pair_split=True, fill_confidence=True),
    LEGACY_MOTION_MODEL_VERSION: MotionConfig(legacy=True, fill_confidence=True),
}


@dataclass(frozen=True, slots=True)
class DetectorSettings:
    model_path: Path
    score_threshold: float = 0.3
    nms_threshold: float = 0.45
    threads: int = 4


def model_version(detector: str) -> str:
    """The version recorded for a new run with this detector."""
    if detector not in DETECTORS:
        raise ValueError(f"unknown detector {detector!r}")
    return YOLOX_MODEL_VERSION if detector == "yolox" else MOTION_MODEL_VERSION


def has_scores(version: str) -> bool:
    """Only the pretrained detector reports how sure it is. Background subtraction has no score."""
    return version in _YOLOX_VERSIONS


def build_detector(version: str, settings: DetectorSettings) -> Detector:
    if version in _YOLOX_VERSIONS:
        return YoloxDetector(
            settings.model_path,
            score_threshold=settings.score_threshold,
            nms_threshold=settings.nms_threshold,
            threads=settings.threads,
        )
    try:
        return MotionDetector(_MOTION_CONFIGS[version])
    except KeyError:
        raise ValueError(f"unknown detector version {version!r}") from None
