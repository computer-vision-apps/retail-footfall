# MOTA versus IDF1

**Code:** [`backend/src/footfall/evaluation/mot_metrics.py`](../../backend/src/footfall/evaluation/mot_metrics.py)
(computed with [py-motmetrics](https://github.com/cheind/py-motmetrics))

Both scores compare the tracker's boxes with human-drawn boxes, frame by frame. A predicted box matches a true box
when their IoU is at least 0.5.

## MOTA: how many mistakes, of any kind

```
MOTA = 1 − (misses + false boxes + ID switches) / true boxes
```

**Worked example.** A clip has 1,000 true boxes. The tracker misses 300, adds 100 that are not people, and switches
identity 20 times. `MOTA = 1 − (300 + 100 + 20) / 1000 = 0.58`. MOTA can be negative when there are more mistakes
than true boxes. Background subtraction scored −0.13 on the test clips.

Notice that 20 identity switches cost only 0.02. **MOTA is dominated by detection quality**, so two trackers with
the same detector score almost the same.

## IDF1: how often the right identity is given

IDF1 first finds the best one-to-one match between true people and track numbers over the whole clip. Then it
counts frames where a box carries its person's matched number (IDTP), frames where a track box has no matching
person (IDFP), and frames where a person is not covered by their matched track (IDFN):

```
IDF1 = 2·IDTP / (2·IDTP + IDFP + IDFN)
```

**Worked example.** One person is visible for 100 frames. The tracker follows them as #3 for 60 frames, then
switches to #8 for the last 40. The best match pairs the person with #3, so IDTP = 60, IDFN = 40 and, counting
#8's 40 frames, IDFP = 40. `IDF1 = 120 / (120 + 40 + 40) = 0.60`. MOTA for the same clip would count one switch and
lose only 1/100.

## Which one matters for counting?

A count is made per track number ([why](id-switches.md)), so **identity is what matters**. On the test clips:

| Tracker | MOTA | IDF1 | ID switches | Count error (in / out) |
| --- | --- | --- | --- | --- |
| Greedy | 0.49 | 0.50 | 166 | 7 / 3 |
| SORT | 0.46 | 0.54 | 68 | 9 / 3 |
| ByteTrack | 0.50 | 0.52 | 76 | 6 / 3 |

Greedy has almost the same MOTA as ByteTrack but more than twice the switches. On a doorway where people pass close
together, that difference is what turns into double counts.
