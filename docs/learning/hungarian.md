# Hungarian assignment: matching tracks to detections

**Code:** [`backend/src/footfall/vision/association.py`](../../backend/src/footfall/vision/association.py)

Every frame, each track's predicted box must be paired with at most one new detection, and each detection with at
most one track. The quality of a pair is the IoU (overlap ÷ combined area) between the predicted box and the
detected box.

## Greedy matching can make the wrong choice

Two tracks, A and B, and two detections, 1 and 2:

| | Detection 1 | Detection 2 |
| --- | --- | --- |
| Track A | 0.9 | 0.8 |
| Track B | 0.8 | 0.1 |

**Greedy:** take the best pair first, A–1 (0.9). Only B–2 (0.1) is left. Total overlap 1.0, and if the gate is 0.2,
B–2 is rejected: track B is lost and detection 2 starts a new track. That is an ID switch waiting to happen.

**Hungarian (optimal assignment):** consider every one-to-one pairing and choose the largest total. A–2 + B–1 =
0.8 + 0.8 = 1.6 beats A–1 + B–2 = 1.0. Both tracks continue.

The Hungarian algorithm finds that best pairing in polynomial time (about n³ for n tracks) instead of trying all
n! pairings. The app uses SciPy's `linear_sum_assignment`, minimising the negated IoU matrix.

## The gate

After the best pairing is chosen, any pair with IoU below the gate (0.1 for SORT and ByteTrack here) is dropped:
those boxes are too far apart to be the same person. The detection then starts a new track and the track counts a
missed frame. The gate was chosen on the tuning clip ([evaluation](../evaluation.md#how-the-defaults-were-chosen)).

A low gate keeps tracks through fast movement and skipped frames, but risks pairing a track with a neighbour. A high
gate does the opposite. Prediction ([Kalman filter](kalman.md)) is what makes a low gate safe: the predicted box is
already where the person is going.
