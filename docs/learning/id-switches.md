# Why ID switches cause wrong counts

**Code:** [`backend/src/footfall/domain/crossing.py`](../../backend/src/footfall/domain/crossing.py) and
[`backend/src/footfall/domain/geometry.py`](../../backend/src/footfall/domain/geometry.py)

## How a count is made

The counter never sees "a person crossed". It sees track numbers with a foot point (the bottom centre of the box)
in each frame, and applies three rules:

1. **Signed side.** For a line from A to B, the cross product of (B − A) with (P − A), divided by the line's length,
   is the signed distance of point P from the line. Its sign says which side P is on; the entry side setting says
   which sign means "inside the store".
2. **Hysteresis band.** Points within the band around the line (4% of the frame height, 29 pixels at 720p) count
   as neither side. A track gets a *stable side* only when its foot point is outside the band.
3. **Crossing.** A track that moves from one stable side to the other is counted once, in that direction, after it
   has been seen for at least 4 frames.

All three rules are about **one track number**. Mistakes in tracking therefore become mistakes in counting.

## Worked example: two people swap numbers

A horizontal line at y = 300, inside is above (smaller y), band ±15 pixels.

| Frame | Track #7 (person P) | Track #9 (person Q) | What the counter sees |
| --- | --- | --- | --- |
| 10 | y = 330, outside | y = 270, inside | each track has a stable side |
| 11 | P and Q pass close; the tracker swaps their numbers | | |
| 12 | #7 is now on Q: y = 268, inside | #9 is now on P: y = 332, outside | **#7 counted IN, #9 counted OUT** |

Nobody crossed the line, yet two crossings were counted. The occupancy estimate is unchanged here, because the two
mistakes cancel. That is why the evaluation reports missed and false counts separately, not just the totals.

## Worked example: a track breaks in the doorway

Track #12 has a stable side "outside" at y = 320. The person steps into the band and is then hidden for 3 seconds
(longer than the tracker's 2-second memory). Track #12 is dropped. When the person reappears at y = 280 (inside),
they get track #15. Its first stable side is *inside*, so #15 never crosses anything: **the entry is missed**.

## What reduces it

- Prediction and optimal assignment keep identities through close passes ([Kalman](kalman.md),
  [Hungarian](hungarian.md)).
- ByteTrack's second pass keeps tracks alive through partial occlusion ([ByteTrack](bytetrack.md)).
- A camera mounted high above the door separates people from each other in the picture.
- A line placed where people are visible on both sides (see the
  [evaluation's failure gallery](../evaluation.md#where-it-fails)).

IDF1 measures how well identities are kept ([MOTA vs IDF1](mota-vs-idf1.md)).
