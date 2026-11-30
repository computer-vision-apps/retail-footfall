# How accurate is the counter?

This page reports how wrong Retail Footfall is on real video, how that was measured, and where it fails. Every
number comes from a command you can run yourself (see [Reproduce](#reproduce)). Numbers from the synthetic clips
are kept in their own section at the end, because they say nothing about real people.

**Short answer.** On two real street sequences the default setup (YOLOX-s person detector + ByteTrack) counted
21 of 23 true crossings correctly, with 3 false counts. On three doorway clips it counted only 3 of 9, because
the counting line in those clips was drawn on the door threshold. People vanish into the door before they are seen
on the other side. Moving the line one step out of the doorway fixed every one of those misses in a follow-up check.
The classical baseline (background subtraction) was wrong on most crossings everywhere.

## What is measured

| Measure | Meaning | Why it matters |
| --- | --- | --- |
| Count error (entries / exits) | \|counted − true\|, per direction, added over clips | What a store manager sees on the dashboard |
| Relative count error | count error ÷ true count (only when the true count is above 0) | Comparable across busy and quiet doors |
| Missed / false counts | A counted crossing matches a true one if it has the same direction and is within 1.5 s | Separates misses from double counts; they can cancel out in the count error |
| Worst occupancy drift | Largest gap between estimated and true occupancy, checked every 5 s | Occupancy adds up every mistake, so it drifts |
| Detector precision / recall | Share of detector boxes that are people / share of people boxed (IoU ≥ 0.5, people at least half visible) | Whether the detector or the tracker is to blame |
| MOTA | 1 − (misses + false boxes + ID switches) ÷ true boxes | Overall tracking quality |
| IDF1 | How much of each person's time carries the same, correct track number | Identity changes are what double-count people at a door |
| ID switches | Times a person's track number changes | Same reason |
| Time per frame | Milliseconds to detect, track and count one frame (p50 and p95) | Whether it keeps up with a live camera |

MOTA, IDF1, ID switches, precision and recall need a box around every person in every frame, so they exist only
for the MOT17 clips. Definitions are in `backend/src/footfall/evaluation/metrics.py` and `mot_metrics.py`.

## Data

All clips are downloaded by `python -m footfall.evaluation.fetch` and checked against SHA-256 values in
[evaluation/real/manifest.json](../evaluation/real/manifest.json). None is stored in this repository. Sources and
licences are in the [dataset register](dataset-register.md).

| Clip | What it shows | Ground truth | Split |
| --- | --- | --- | --- |
| `mot17-02` | Large square, people walking across (960×540, 20 s) | Crossings derived from MOT17's human-drawn person tracks | Tuning |
| `mot17-04` | Pedestrian street at night, high camera (35 s) | Same | Test |
| `mot17-09` | Shopping street, low camera (18 s) | Same | Test |
| `pexels-6641527`, `pexels-6641343` | Grocery store door, side and front views (720p, 20 s and 18 s) | Marked by the AI coding assistant from frame strips; **not yet checked by a person** | Test |
| `pexels-37563067` | Metro station glass doors (4K, 18 s) | Same, low confidence (glass hides people) | Test |
| `pexels-39905194`, `pexels-4352807`, `pexels-3647789` | Grocery entrance, shop in the rain, busy storefront | None yet: counted but not scored | Test |

**Crossings from MOT17 tracks.** MOT17 has a box and an identity for every person in every frame, drawn by
people. For each clip a virtual line was placed across the main walking direction. A person crosses when their
annotated foot point (bottom centre of the box) moves from one side of the line to the other, at least 2% of the
frame height past it, inside the line's length (`backend/src/footfall/evaluation/mot17.py`). This rule shares no
code with the crossing engine being tested.

**The split.** Clips were split by location before anything was tuned on real footage, and the split is frozen in
[evaluation/real/split.json](../evaluation/real/split.json) with a hash of every truth file. A test checks that
neither changes. All tuning used `mot17-02` only.

The test set is small: 32 true crossings (26 entries, 6 exits) over five scored clips. A difference of one or two
counts between methods is within noise.

## How the defaults were chosen

On the tuning clip, every detector and tracker combination was run with a small sweep of tracker settings (IoU
gate 0.1 or 0.3, detection score 0.3 or 0.5, track memory 1 s or 2 s). The person detector beat background
subtraction by a wide margin (count error 3 against 9 of 12). The three trackers were close on counts. ByteTrack
with IoU gate 0.1, score 0.5 and 2 s memory had the best MOTA (0.21) and fewer ID switches than greedy matching
(37 against 71), so it became the default. Analysing every frame beat one frame in two or three, so the default
analyses every frame. The test split was scored once, after these choices were fixed.

## Results on the test split

Measured 2026-11-30 at revision `2f9e9ce` on an AMD Ryzen 7 7840HS (16 logical cores, 32 GB, CPU only), every frame
analysed. Command: `python -m footfall.evaluation.realeval --split test --out <file>`. Full output:
[evaluation/real/results/test-stride1.json](../evaluation/real/results/test-stride1.json).

| Detector + tracker | Count error (in / out) | Relative error (in / out) | Missed / false | Worst drift | MOTA | IDF1 | ID switches |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Background subtraction + greedy | 13 / 15 | 50% / 250% | 21 / 27 | 9 | −0.13 | 0.09 | 50 |
| Person detector + greedy | 7 / 3 | 27% / 50% | 9 / 3 | 4 | 0.49 | 0.50 | 166 |
| Person detector + SORT | 9 / 3 | 35% / 50% | 11 / 3 | 4 | 0.46 | 0.54 | 68 |
| **Person detector + ByteTrack (default)** | **6 / 3** | **23% / 50%** | **8 / 3** | **3** | **0.50** | **0.52** | **76** |

MOTA, IDF1 and ID switches are means or sums over `mot17-04` and `mot17-09`. In a repeat run, MOTA and IDF1 for the
greedy and SORT rows moved in the fourth decimal; every count was identical.

Per clip, with the default:

| Clip | True in / out | Counted in / out | Missed / false | Precision / recall | MOTA | IDF1 |
| --- | --- | --- | --- | --- | --- | --- |
| `mot17-04` | 8 / 4 | 8 / 4 | 1 / 1 | 96% / 53% | 0.39 | 0.51 |
| `mot17-09` | 10 / 1 | 9 / 3 | 1 / 2 | 82% / 96% | 0.61 | 0.54 |
| `pexels-6641527` | 4 / 1 | 1 / 0 | 4 / 0 | — | — | — |
| `pexels-6641343` | 1 / 0 | 0 / 0 | 1 / 0 | — | — | — |
| `pexels-37563067` | 3 / 0 | 2 / 0 | 1 / 0 | — | — | — |

On `mot17-04` the detector finds only half of the people (recall 53%), but it rarely boxes anything that is not a
person (precision 96%). Its counts were still exactly right.

**One frame in three.** Analysing one frame in three
([test-stride3.json](../evaluation/real/results/test-stride3.json)) raised the default's count error to 11 / 5.
Greedy matching stayed at 6 / 3. With fewer frames, the Kalman filter has less to go on and people move further
between looks.

## Speed

Measured 2026-11-30 with `python -m footfall.evaluation.latency --clip pexels-6641527 --frames 150` on 1280×720
frames, same CPU ([latency-720p.json](../evaluation/real/results/latency-720p.json)). Other programs were using
37–40% of the CPU during the run, so a quiet machine will be somewhat faster.

| Step | p50 ms | p95 ms |
| --- | --- | --- |
| Person detector, 1 thread | 266 | 282 |
| Person detector, 4 threads (the app's default) | 112 | 133 |
| Person detector, 8 threads | 82 | 97 |
| Background subtraction | 19 | 21 |
| ByteTrack + crossing engine | 0.13 | 0.22 |

At 4 threads the person detector handles about 9 frames per second, so a 30 fps clip is processed at about a third
of real time. A live 30 fps camera needs one frame in three at 8 threads (about 12 frames per second) to keep up,
at the accuracy cost shown above.

## Where it fails

Pictures are made with `python -m footfall.evaluation.pictures` from the Pexels clips only. Every box the detector
proposed has its top pixelated. MOT17 frames are not shown, because their licence does not allow it here.

**1. The line is on the door threshold, and people vanish into the door.**

![A shopper reaching the door. Her box's foot point is still short of the line when she disappears inside.](images/failure-threshold-front.jpg)

The green line is the counting line; the white lines mark the hysteresis band a person must pass to count. The
shopper's foot point (yellow dot) stops 16 pixels short of the line. A frame later she is behind the door glass
and the track ends, so the entry is never counted. The same thing happens in the side view:

![A man stepping through the side door. His trailing foot keeps the box bottom outside the line.](images/failure-threshold-side.jpg)

The box bottom follows his trailing foot, still on the pavement, while his body is already in the doorway. On these
two clips the counter found 1 of 6 crossings.

*Follow-up check, not part of the test.* With the same detections and the line moved about one step out of the
doorway (towards the camera), the counter matched all 6 of those crossings, with no false counts. This was done
after seeing the failures, so it is a diagnosis, not a result. The lesson for anyone setting up a camera: **draw the
line where people are visible on both sides of it, not on the threshold itself.** The Calibration page says so.

**2. Background subtraction counts reflections and camera shake.**

![The metro doors with background subtraction: a box covering most of the picture and several tracks on reflections.](images/failure-baseline-glass.jpg)

Background subtraction learns what the empty scene looks like and reports whatever differs from it. In the first
seconds of this clip it marked most of the picture as moving, made one box covering most of the frame, and started
tracks on reflections in the glass. The result was 7 false counts and 2 misses in 18 seconds where 3 people walked
in. The person detector made no false counts on the same clip.

**3. Small people are missed.** On `mot17-04`, people whose box is under 100 pixels tall (in the 960×540 video)
were found 37% of the time; taller people 90% of the time. YOLOX-s sees a 640×640 copy of each frame, so a distant
person is only a few dozen pixels tall. Counting there still worked, but a door far from the camera would not.
Mount the camera so people are large where they cross the line.

## What these numbers cannot tell you

- **The truth for the doorway clips was marked by an AI model, not a person.** It needs checking: open each clip on
  the Mark crossings page with its marks file. Until then, treat the doorway rows as provisional.
- **The set is small and mostly daylight.** There is no low-light clip with truth, no overhead camera, and no clip
  with strollers or trolleys.
- **MOT17 is street footage, not a shop door.** Its crossings are of a virtual line, which is a fair test of the
  detect-track-count pipeline but not of door geometry.
- **One camera cannot tell visits from people.** Someone who walks in and out twice is counted twice. There is no
  re-identification, by design.

## Reproduce

```bash
python -m footfall.evaluation.fetch                       # downloads and checks every clip (about 180 MB)
python tools/fetch_model.py                               # the person detector weights (36 MB)
python -m footfall.evaluation.realeval --split dev  --out .tmp/dev.json
python -m footfall.evaluation.realeval --split test --out .tmp/test.json
python -m footfall.evaluation.realeval --split test --stride 3 --out .tmp/test-stride3.json
python -m footfall.evaluation.latency --out .tmp/latency.json
```

The first test-split run took about 10 minutes on this CPU, because it runs both detectors on every frame. Later
runs reuse the cached detections in `.cache/eval/detections` and take about a minute. Settings can be changed with
`--set name=value` on the tuning split only; the command refuses to tune on the test split.

## Synthetic regression fixtures (not real-world accuracy)

The project also renders its own clips of drawn figures, with the true answer known exactly
(`npm run samples`). They are used as regression tests: if a change to the counting code changes their counts,
a test fails. Earlier versions of this project reported results on these clips, for example that a revised
background-subtraction detector reduced false crossings from 41 to 0 on six such clips. Those clips were made by
the same renderer the detector was tuned on, so the result is circular: it shows the code is consistent, not that
it counts real people. The archived synthetic results are in
[evaluation/results/results.md](../evaluation/results/results.md) and on the Evaluation page under the same heading.
