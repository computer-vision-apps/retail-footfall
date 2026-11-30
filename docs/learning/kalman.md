# The Kalman filter: predict, then update

**Code:** [`backend/src/footfall/vision/kalman.py`](../../backend/src/footfall/vision/kalman.py)

Each track keeps a guess of where its person is and how fast they are moving, plus how uncertain that guess is.
Every frame has two steps.

- **Predict:** move the guess forward by its velocity. Uncertainty grows, because people change speed.
- **Update:** a detection arrives. Blend it with the prediction, giving more weight to whichever is less uncertain.

The app tracks four numbers per box (centre x, centre y, aspect ratio, height) and the velocity of each. The idea is
easiest to see with one number.

## Worked example: the horizontal centre of one person

State `x = [position, velocity] = [100, 4]` (pixels, pixels per frame).
Uncertainty `P = [[4, 0], [0, 1]]` (variance 4 px² for position, 1 for velocity).

**Predict.** Constant velocity: `F = [[1, 1], [0, 1]]`, so `x' = F x = [104, 4]`.
The uncertainty becomes `P' = F P Fᵀ + Q`. With process noise `Q = [[0.25, 0], [0, 0.01]]`:

```
F P Fᵀ = [[4 + 1, 1], [1, 1]] = [[5, 1], [1, 1]]
P'     = [[5.25, 1], [1, 1.01]]
```

The position variance grew from 4 to 5.25, so the filter is now less sure where the person is.

**Update.** The detector measures the centre at `z = 107` with variance `R = 1`. Only the position is measured
(`H = [1, 0]`).

```
S  = H P' Hᵀ + R      = 5.25 + 1 = 6.25          how uncertain the difference "measured − predicted" is
K  = P' Hᵀ / S        = [5.25, 1] / 6.25 = [0.84, 0.16]
y  = z − H x'         = 107 − 104 = 3            the surprise
x  = x' + K y         = [104 + 2.52, 4 + 0.48] = [106.52, 4.48]
P  = (I − K H) P'     → position variance 0.16 × 5.25 = 0.84
```

The gain 0.84 says the measurement (variance 1) is trusted much more than the prediction (variance 5.25), so the
estimate moves most of the way to 107. The velocity is corrected too: the person was faster than thought. The new
uncertainty, 0.84, is smaller than either source alone.

## Why it helps counting

When a detection is missing for a few frames (someone walks behind another person), *predict* keeps moving the box,
so the person can be matched again when they reappear, under the same track number. A tracker without prediction
looks for them where they were last seen, misses, and starts a new track, which can count them twice
([ID switches](id-switches.md)).

In the app, the noise scales with box height (1/20 of the height for position, 1/160 for velocity). A large,
near person may move more pixels per frame than a small, far one.
