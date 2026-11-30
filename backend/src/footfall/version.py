"""The single authoritative product and algorithm versions."""

__version__ = "0.2.0"
# Bump when counting behaviour changes: stored events record which algorithm produced them.
ALGORITHM_VERSION = "crossing-v2"
LEGACY_ALGORITHM_VERSION = "crossing-v1"
# Detector versions are stored with each run, so a resumed run is replayed with the detector that started it.
YOLOX_MODEL_VERSION = "yolox-s-2022nov-ort"  # pretrained person detector, onnxruntime
LEGACY_YOLOX_MODEL_VERSION = "yolox-s-2022nov"  # the same weights run through cv2.dnn (v0.1 runs)
MOTION_MODEL_VERSION = "motion-mog2-v3"  # classical baseline: background subtraction, no score
REVISED_MOTION_MODEL_VERSION = "motion-mog2-v2"  # v0.1 default, with a pair split tuned to the synthetic renderer
LEGACY_MOTION_MODEL_VERSION = "motion-mog2-v1"
