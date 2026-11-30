"""A constant-velocity Kalman filter for one person's box, as used by SORT, DeepSORT and ByteTrack.

The state is ``[cx, cy, a, h, vcx, vcy, va, vh]``: box centre, aspect ratio (width / height), height, and the
velocity of each. *Predict* moves the box by its velocity and grows the uncertainty. *Update* blends the prediction
with a measured box, trusting whichever is less uncertain (the Kalman gain). Noise scales with box height, so a
near, large person may move more pixels per frame than a far, small one.
"""

from dataclasses import dataclass

import numpy as np

from footfall.vision.types import AnyArray, Box

_DIM = 4
_POSITION_WEIGHT = 1.0 / 20
_VELOCITY_WEIGHT = 1.0 / 160
_MOTION = np.eye(2 * _DIM)
_MOTION[:_DIM, _DIM:] = np.eye(_DIM)  # x' = x + v (one step = one processed frame)
_OBSERVE = np.eye(_DIM, 2 * _DIM)  # only the box is measured, never the velocity


def to_measurement(box: Box) -> AnyArray:
    return np.array([box.center.x, box.center.y, box.width / box.height, box.height], dtype=np.float64)


def to_box(state: AnyArray) -> Box:
    cx, cy, aspect, height = (float(v) for v in state[:_DIM])
    width = aspect * height
    return Box(cx - width / 2, cy - height / 2, cx + width / 2, cy + height / 2)


@dataclass
class KalmanBoxFilter:
    mean: AnyArray
    covariance: AnyArray

    @classmethod
    def start(cls, box: Box) -> "KalmanBoxFilter":
        measured = to_measurement(box)
        h = measured[3]
        std = [2 * _POSITION_WEIGHT * h, 2 * _POSITION_WEIGHT * h, 1e-2, 2 * _POSITION_WEIGHT * h,
               10 * _VELOCITY_WEIGHT * h, 10 * _VELOCITY_WEIGHT * h, 1e-5, 10 * _VELOCITY_WEIGHT * h]  # fmt: skip
        return cls(np.concatenate([measured, np.zeros(_DIM)]), np.diag(np.square(std)))

    @property
    def box(self) -> Box:
        return to_box(self.mean)

    def predict(self) -> Box:
        h = self.mean[3]
        std = [_POSITION_WEIGHT * h, _POSITION_WEIGHT * h, 1e-2, _POSITION_WEIGHT * h,
               _VELOCITY_WEIGHT * h, _VELOCITY_WEIGHT * h, 1e-5, _VELOCITY_WEIGHT * h]  # fmt: skip
        self.mean = _MOTION @ self.mean
        self.covariance = _MOTION @ self.covariance @ _MOTION.T + np.diag(np.square(std))
        if self.mean[3] <= 1.0:  # a box cannot shrink through zero height
            self.mean[3], self.mean[7] = 1.0, 0.0
        return self.box

    def update(self, box: Box) -> Box:
        h = self.mean[3]
        noise = np.diag(np.square([_POSITION_WEIGHT * h, _POSITION_WEIGHT * h, 1e-1, _POSITION_WEIGHT * h]))
        projected = _OBSERVE @ self.covariance @ _OBSERVE.T + noise
        gain = np.linalg.solve(projected, _OBSERVE @ self.covariance).T  # covariance is symmetric
        innovation = to_measurement(box) - _OBSERVE @ self.mean
        self.mean += gain @ innovation
        self.covariance -= gain @ projected @ gain.T
        return self.box
