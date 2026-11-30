# ByteTrack: a second chance for unsure detections

**Code:** [`backend/src/footfall/vision/sort.py`](../../backend/src/footfall/vision/sort.py) (`ByteTracker`).
Paper: Zhang et al., *ByteTrack: Multi-Object Tracking by Associating Every Detection Box*, ECCV 2022 (MIT
licence). This project reimplements the idea; it does not copy the original code.

## The problem with throwing away low scores

A person who is half hidden behind another gets a low detector score, say 0.2. A tracker that only uses confident
boxes (above 0.5) loses them. When they step out again they get a new track number, and the counter can count them
twice or not at all.

## Two passes

1. **First pass.** Split the detections at the track score (0.5 here): *high* (≥ 0.5) and *low* (0.1–0.5).
   Match every track's predicted box to the high detections with Hungarian assignment and the normal IoU gate (0.1).
   Unmatched high detections may start new tracks.
2. **Second pass.** Take the tracks that were seen last frame but found no partner in the first pass, and match
   them to the *low* detections only, with a stricter gate (IoU ≥ 0.5). A low-score box never starts a track; it
   can only keep an existing one alive.

## Worked example (from the test suite)

A person walks steadily to the right. For frames 4 to 8 a passer-by partly hides them, and their score drops from
0.9 to 0.2. The track may be missed for 1 frame before it is dropped.

| Frames | Detector score | SORT | ByteTrack |
| --- | --- | --- | --- |
| 0–3 | 0.9 | track #1 | track #1 |
| 4–8 | 0.2 | ignored; #1 dropped after frame 5 | matched in the second pass; still #1 |
| 9–11 | 0.9 | new track #2 | track #1 |

`test_sort_ignores_low_scores_but_bytetrack_uses_them_to_bridge_occlusion` in
[`backend/tests/test_sort.py`](../../backend/tests/test_sort.py) checks exactly this.

A low-score update moves the box but does not lower the track's confidence: the track keeps the score of its last
confident detection. Otherwise the crossing engine, which ignores observations below its own minimum, would drop the
person exactly while they are hidden.

## On real footage

On the MOT17 test clips, ByteTrack had 76 identity switches against 166 for greedy matching, and the lowest counting
error (6 entries, 3 exits). SORT had slightly fewer switches (68) but missed more crossings. The full table is in the
[evaluation](../evaluation.md#results-on-the-test-split).
