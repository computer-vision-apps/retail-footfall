# Letterboxing, confidence and non-maximum suppression

**Code:** [`backend/src/footfall/vision/yolox.py`](../../backend/src/footfall/vision/yolox.py)

## Letterboxing: fitting any frame into a square without stretching it

YOLOX-s was exported with a fixed 640 × 640 input. A video frame is usually 16:9. Squashing it into a square would
make every person look thinner than the people the network was trained on, so the frame is **letterboxed**:

1. Scale it so the longer side fits: `ratio = min(640 / height, 640 / width)`.
2. Paste it into the top-left corner of a 640 × 640 grey (value 114) canvas.
3. After detection, divide every box coordinate by `ratio` to get back to frame pixels.

**Worked example.** A 1280 × 720 frame: `ratio = min(640/720, 640/1280) = min(0.889, 0.5) = 0.5`. The picture
becomes 640 × 360, with 280 rows of grey below it. The network returns a box at (100, 50)–(140, 130) in the
square. In the frame that is (100/0.5, 50/0.5)–(140/0.5, 130/0.5) = (200, 100)–(280, 260).

A distant person 60 pixels tall in the frame is only 30 pixels tall in what the network sees. That is why recall
drops for small people (see [evaluation](../evaluation.md#where-it-fails)).

## Confidence: how sure is the network?

For each of 8,400 candidate boxes, YOLOX outputs an *objectness* (is there any object here?) and a probability for
each of 80 classes. The person score is `objectness × P(person)`. For example `0.8 × 0.9 = 0.72`.

The app keeps every person box scoring at least **0.1** (`FOOTFALL_DETECTOR_SCORE`) and lets the tracker decide
what to trust. ByteTrack starts and updates tracks only from boxes scoring 0.5 or more, and uses the 0.1–0.5 boxes
only to keep an existing track alive ([ByteTrack](bytetrack.md)).

## Non-maximum suppression: one box per person

Neighbouring candidates often find the same person. **NMS** sorts the boxes by score and removes any box that
overlaps a higher-scoring one by more than the NMS threshold (IoU 0.45 here,
`FOOTFALL_DETECTOR_NMS`). IoU is overlap area divided by combined area.

**Worked example.**

| Pair of boxes | Overlap | Combined area | IoU | At threshold 0.45 |
| --- | --- | --- | --- | --- |
| (0,0)–(40,100) and (5,0)–(45,100): the same person, found twice | 35 × 100 = 3,500 | 4,000 + 4,000 − 3,500 = 4,500 | 0.78 | the weaker box is removed |
| (0,0)–(40,100) and (30,0)–(70,100): two people side by side | 10 × 100 = 1,000 | 7,000 | 0.14 | both are kept |

Set the threshold too low (say 0.1) and two people walking shoulder to shoulder become one box, so one of them is
never counted. Set it too high (say 0.9) and one person can keep two boxes, two tracks and two counts.
