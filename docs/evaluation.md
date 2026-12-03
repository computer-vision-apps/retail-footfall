# How accurate is the counter?

This page reports how wrong Retail Footfall is on real video, how that was measured, who made the answer key, and
where it fails. Every number comes from a command you can run yourself (see [Reproduce](#reproduce)). Numbers from
the drawn clips are kept in their own section at the end, because they say nothing about real people.

**Short answer.**

- **Street footage.** On two real street sequences the default setup (YOLOX-s person detector + ByteTrack) matched
  21 of 23 true crossings, with 3 false counts. The answer key comes from human-drawn boxes.
- **Doorway footage.** On three doorway clips it matched 3 of 9, because the counting line sat on the door
  threshold and people vanish into the door before they are seen on the other side. The answer key for these clips is
  a draft that no person has checked, so treat these rows as provisional.
- **Moving the line.** Lines moved towards the camera matched 2, 5 and 2 of the 6 store-door crossings, against 1 of 6
  on the threshold. That was tried after the failures were seen, so it is exploratory: it shows the line matters,
  not where to put it.
- **Not yet known.** Whether any placement rule works on a doorway nobody has looked at. That needs a person to
  label such a clip blind ([how](recording-protocol.md#5-have-a-second-person-label-the-clips-blind)).

## What is measured

| Measure | Meaning | Why it matters |
| --- | --- | --- |
| Count error (entries / exits) | \|counted − true\|, per direction, added over clips | What a store manager sees on the dashboard |
| Matched crossings | A counted crossing matches a true one if it has the same direction and is within 1.5 s | The denominator is the true crossings of the scored clips |
| Missed / false counts | True crossings nobody matched; counted crossings that match no true one | They can cancel out in the count error |
| Worst occupancy drift | Largest gap between estimated and true occupancy, checked every 5 s | Occupancy adds up every mistake, so it drifts |
| Detector precision / recall | Share of detector boxes that are people / share of people boxed (IoU ≥ 0.5, people at least half visible) | Whether the detector or the tracker is to blame |
| MOTA | 1 − (misses + false boxes + ID switches) ÷ true boxes | Overall tracking quality |
| IDF1 | How much of each person's time carries the same, correct track number | Identity changes are what double-count people at a door |
| ID switches | Times a person's track number changes | Same reason |

MOTA, IDF1, ID switches, precision and recall need a box around every person in every frame, so they exist only for
the street clips. Time per frame is reported separately in [Speed](#speed), because a replay on stored detections
and a run on fresh pixels are different workloads. Definitions are in `backend/src/footfall/evaluation/metrics.py`
and `mot_metrics.py`.

## Data, and who made each answer key

All clips are downloaded by `python -m footfall.evaluation.fetch` and checked against SHA-256 values in
[evaluation/real/manifest.json](../evaluation/real/manifest.json). None is stored in this repository. Sources and
licences are in the [dataset register](dataset-register.md).

| Clip | What it shows | Answer key | Split |
| --- | --- | --- | --- |
| `mot17-02` | Large square, people walking across (960×540, 20 s) | Computed from MOT17's human-drawn person tracks | Tuning |
| `mot17-04` | Pedestrian street at night, high camera (35 s) | Same | Test |
| `mot17-09` | Shopping street, low camera (18 s) | Same | Test |
| `pexels-6641527`, `pexels-6641343` | Grocery store door, side and front views (720p, 20 s and 18 s) | **Author draft:** marked by the AI coding assistant from frame strips; no person has checked it | Test |
| `pexels-37563067` | Metro station glass doors (4K, 18 s) | **Author draft**, low confidence (glass hides people) | Test |
| `pexels-39905194`, `pexels-4352807`, `pexels-3647789` | Grocery entrance, shop in the rain, busy storefront | **None:** counted but not scored | Test |

There are no independent human labels for any doorway clip yet. The five kinds of answer key the results can name,
in the order you can trust them: independent blind labels agreed with the draft; a person's marks; computed from
human boxes; an author draft; none. Every row in the app and in the result files says which one it used.

**Crossings from MOT17 tracks.** MOT17 has a box and an identity for every person in every frame, drawn by people. For
each clip a virtual line was placed across the main walking direction. A person crosses when their annotated foot
point (bottom centre of the box) moves from one side of the line to the other, at least 2% of the frame height past
it, inside the line's length (`backend/src/footfall/evaluation/mot17.py`). This rule shares no code with the
crossing engine being tested.

**The split.** Clips were split by location before anything was tuned on real footage, and the split is frozen in
[evaluation/real/split.json](../evaluation/real/split.json) with a hash of every truth file. A test checks that neither
changes. All tuning used `mot17-02` only.

The test set is small: 32 true crossings (26 entries, 6 exits), 23 on street footage and 9 on doorway footage. A
difference of one or two counts between methods is within noise.

## How the defaults were chosen

On the tuning clip, every detector and tracker combination was run with a small sweep of tracker settings (IoU
gate 0.1 or 0.3, detection score 0.3 or 0.5, track memory 1 s or 2 s). The person detector beat background
subtraction by a wide margin (count error 3 against 9 of 12). The three trackers were close on counts. ByteTrack
with IoU gate 0.1, score 0.5 and 2 s memory had the best MOTA (0.21) and fewer ID switches than greedy matching
(37 against 71), so it became the default. Analysing every frame beat one frame in two or three, so the default
analyses every frame. The test split was first scored after these choices were fixed (see the next section).

## What was looked at

The test split was scored for the first time on 2026-11-30, with settings fixed on `mot17-02`. After that run, the
failures on the two store-door clips were inspected, the pictures in [Where it fails](#where-it-fails) were made from
them, and three line placements were tried on those two clips (below). On 2026-12-03 the test split was scored again
at a clean revision to check that the numbers reproduce and to record the line placements; no setting changed, and
every count matched the first run. So the two store-door clips and their answer keys are no longer unseen, and
nothing here validates a rule on a new doorway.

## Results on the test split

Measured 2026-12-03 at revision `70e86c9` on an AMD Ryzen 7 7840HS (16 logical cores, 32 GB, CPU only), every frame
analysed, with the counting lines saved as calibration `threshold` (the lines frozen with the split). Command:
`python -m footfall.evaluation.realeval --split test --calibration evaluation/real/calibration/threshold.json --out <file>`.
Full output: [v3-test-threshold.json](../evaluation/real/results/v3-test-threshold.json). The two kinds of footage are
never pooled: their answer keys come from different places.

**Street footage** (`mot17-04`, `mot17-09`): 18 true entries and 5 true exits, answer key computed from human boxes.

| Detector + tracker | True in / out | Counted in / out | Matched | Missed / false | Count error (in / out) | Worst drift | MOTA | IDF1 | ID switches |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| Background subtraction + greedy | 18 / 5 | 15 / 13 | 9 of 23 | 14 / 19 | 7 / 8 | 9 | −0.13 | 0.09 | 50 |
| Person detector + greedy | 18 / 5 | 16 / 7 | 20 of 23 | 3 / 3 | 2 / 2 | 4 | 0.49 | 0.50 | 166 |
| Person detector + SORT | 18 / 5 | 16 / 7 | 20 of 23 | 3 / 3 | 2 / 2 | 4 | 0.46 | 0.54 | 68 |
| **Person detector + ByteTrack (default)** | 18 / 5 | 17 / 7 | **21 of 23** | **2 / 3** | **1 / 2** | **3** | **0.50** | **0.52** | **76** |

**Doorway footage** (`pexels-6641527`, `pexels-6641343`, `pexels-37563067`): 8 true entries and 1 true exit, answer key
an unchecked author draft. Three more doorway clips were counted but have no answer key and are not scored.

| Detector + tracker | True in / out | Counted in / out | Matched | Missed / false | Count error (in / out) |
| --- | --- | --- | --- | --- | --- |
| Background subtraction + greedy | 8 / 1 | 2 / 8 | 2 of 9 | 7 / 8 | 6 / 7 |
| Person detector + greedy | 8 / 1 | 3 / 0 | 3 of 9 | 6 / 0 | 5 / 1 |
| Person detector + SORT | 8 / 1 | 1 / 0 | 1 of 9 | 8 / 0 | 7 / 1 |
| **Person detector + ByteTrack (default)** | 8 / 1 | 3 / 0 | **3 of 9** | **6 / 0** | **5 / 1** |

Pooling both kinds gives a count error of 6 / 3 for the default, the figure earlier versions of this page led with. It
is not published as a result because it mixes a computed key with an unchecked draft.

Per clip, with the default:

| Clip | Answer key | True in / out | Counted in / out | Missed / false | Precision / recall | MOTA | IDF1 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `mot17-04` | From human boxes | 8 / 4 | 8 / 4 | 1 / 1 | 96% / 53% | 0.39 | 0.51 |
| `mot17-09` | From human boxes | 10 / 1 | 9 / 3 | 1 / 2 | 82% / 96% | 0.61 | 0.54 |
| `pexels-6641527` | Author draft | 4 / 1 | 1 / 0 | 4 / 0 | — | — | — |
| `pexels-6641343` | Author draft | 1 / 0 | 0 / 0 | 1 / 0 | — | — | — |
| `pexels-37563067` | Author draft | 3 / 0 | 2 / 0 | 1 / 0 | — | — | — |
| `pexels-39905194` | None | not scored | 3 / 0 | — | — | — | — |
| `pexels-4352807` | None | not scored | 0 / 0 | — | — | — | — |
| `pexels-3647789` | None | not scored | 9 / 4 | — | — | — | — |

On `mot17-04` the detector finds only half of the people (recall 53%), but it rarely boxes anything that is not a
person (precision 96%). Its counts were still exactly right.

**One frame in three.** Analysing one frame in three
([test-stride3.json](../evaluation/real/results/test-stride3.json), 2026-11-30, the earlier run) raised the default's
pooled count error to 11 / 5. Greedy matching stayed at 6 / 3. With fewer frames, the Kalman filter has less to go on
and people move further between looks.

## Line placement (exploratory)

The three store-door misses on the threshold line led to one question: does moving the line towards the camera fix
them? The earlier version of this page said it matched all 6 crossings, but it did not record the line, so nobody could
reproduce it. Here the placements are saved files, each marked exploratory because it was chosen after the failures
were seen, with the two clips that informed it named in the file.

| Calibration | Lines (down the picture) | Store-door crossings matched | All doorway crossings matched |
| --- | --- | --- | --- |
| `threshold` (settled) | as frozen with the split | 1 of 6 | 3 of 9 |
| `outside-04` (exploratory) | both store lines 0.04 of the frame height lower | 2 of 6 | 4 of 9 |
| `outside-08` (exploratory) | 0.08 lower | 5 of 6 | 7 of 9 |
| `outside-12` (exploratory) | 0.12 lower | 2 of 6 | 4 of 9 |

Each row is the default detector and tracker on `pexels-6641527` and `pexels-6641343` (the metro clip's line is never
moved), at revision `70e86c9`, with no false counts in any row. Files: `evaluation/real/results/v3-test-outside-*.json`.

What this says: the placement matters a great deal, and the effect is not smooth (0.08 helps, 0.04 and 0.12 barely
do), so a simple rule such as "one step out" is not supported by these two clips. The earlier claim that every
crossing was matched is not reproduced by any placement tried. What it does not say: that 0.08 is right. It was one of
three values, the one with the best result, picked on the clips it is scored on.

To test a rule, a door clip that nobody has looked at needs a person to label it blind, and then it can be scored once
(`--holdout`, which refuses a clip without independent labels and a clip that was scored before). No such labels
exist yet, so **that test has not been run**.

## Speed

Two different workloads, reported apart: **fresh inference** runs the detector on real pixels (what a first run
of a clip or a live camera pays), **cached tracking** runs the tracker and crossing engine on stored detections with no
detector (what replaying an evaluation costs). The figures are milliseconds per frame on 1280×720 frames of
`pexels-6641527`, 150 frames timed after a 5-frame warm-up. The person detector looks at a
640×640 copy of each frame whatever the
frame size, so a 1080p clip costs about the same in the detector and more in decoding. The CPU budget is stated per
row: the process was limited to its first 4 (or 2) logical cores of the 16 on the machine (`--cpus`).

Measured 2026-12-03 with `python -m footfall.evaluation.latency --cpus 4 --threads 1,2,4` and
`... --cpus 2 --threads 1,2` at revision `aa543c3` on the AMD Ryzen 7 7840HS. Other programs were using
53–57% of the CPU around the 4-core run and 61–70% around the 2-core run (measured before and
after), so a quiet machine will be somewhat faster.
Files: [v3-latency-4cpu.json](../evaluation/real/results/v3-latency-4cpu.json),
[v3-latency-2cpu.json](../evaluation/real/results/v3-latency-2cpu.json).

| Workload and CPU budget | Step | p50 ms | p95 ms | Mean ms |
| --- | --- | --- | --- | --- |
| Fresh inference, 4 logical cores | yolox threads=1 | 312.7 | 370.3 | 316.06 |
| Fresh inference, 4 logical cores | yolox threads=2 | 199.41 | 278.42 | 209.87 |
| Fresh inference, 4 logical cores | yolox threads=4 | 162.38 | 211.71 | 168.51 |
| Fresh inference, 4 logical cores | motion (classical baseline) | 25.89 | 33.2 | 26.28 |
| Cached tracking, 4 logical cores | track + count (bytetrack) | 0.205 | 0.884 | — |
| Cached tracking, 4 logical cores | track + count (sort) | 0.174 | 0.463 | — |
| Cached tracking, 4 logical cores | track + count (greedy) | 0.015 | 0.076 | — |
| Fresh inference, 2 logical cores | yolox threads=1 | 337.89 | 447.86 | 344.99 |
| Fresh inference, 2 logical cores | yolox threads=2 | 319.1 | 577.24 | 353.28 |
| Fresh inference, 2 logical cores | motion (classical baseline) | 34.65 | 57.7 | 37.46 |
| Cached tracking, 2 logical cores | track + count (bytetrack) | 0.199 | 0.869 | — |
| Cached tracking, 2 logical cores | track + count (sort) | 0.203 | 0.78 | — |
| Cached tracking, 2 logical cores | track + count (greedy) | 0.016 | 0.132 | — |

At 4 threads the person detector handled about 6 frames per second, so a 30 fps clip is processed at about
21% of real time on this loaded machine. The 2-core rows match the public demo's limit of 2 CPUs, but the
machine was 61–70% busy and 2 threads were no faster than 1, so those rows show a contended machine,
not what a dedicated 2-CPU server does; **that is not measured**. The 2026-11-30 run (112 ms at 4 threads, 37–40%
background load, all 16 cores available, no stated budget) timed the same step and was faster, which is the
difference a stated budget and a recorded load are there to explain. The tracker costs a fraction of a millisecond
beside the detector's hundreds, so a faster computer helps through the detector alone.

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
two clips the counter found 1 of 6 crossings. The advice to draw the line where people are visible on both sides of it
comes from these failures; [Line placement](#line-placement-exploratory) shows how far it can be trusted.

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

- **The doorway answer keys were drafted by an AI model, not a person.** They need checking. Until a second person
  has labelled those clips blind, treat the doorway rows as provisional.
- **The line-placement result is exploratory.** It was chosen after seeing the clips it is scored on.
- **The set is small and mostly daylight.** There is no low-light clip with an answer key, no overhead camera, and no
  clip with strollers or trolleys.
- **MOT17 is street footage, not a shop door.** Its crossings are of a virtual line, which is a fair test of the
  detect-track-count pipeline but not of door geometry.
- **One camera cannot tell visits from people.** Someone who walks in and out twice is counted twice. There is no
  re-identification, by design.

## Reproduce

```bash
python -m footfall.evaluation.fetch                       # downloads and checks every clip (about 180 MB)
python tools/fetch_model.py                               # the person detector weights (36 MB)
python -m footfall.evaluation.realeval --split dev  --out .tmp/dev.json
python -m footfall.evaluation.calibration save --name threshold --out evaluation/real/calibration/threshold.json \
    --basis "the lines as committed with the split"       # save the lines before scoring
python -m footfall.evaluation.realeval --split test --calibration evaluation/real/calibration/threshold.json \
    --out .tmp/test.json
python -m footfall.evaluation.latency --cpus 4 --threads 1,2,4 --out .tmp/latency.json
python -m footfall.evaluation.labeling status             # which doorway clips still need independent labels
```

The recorded results in `evaluation/real/results/` were written to `.tmp/` first and copied in, so each was made
from a clean checkout of the revision it names. The first test-split run took about 10 minutes on this CPU, because
it runs both detectors on every frame. Later runs reuse the cached detections in `.cache/eval/detections` and take
about a minute. Settings can be changed with `--set name=value` on the tuning split only; the command refuses to
tune on the test split. The exploratory placements were saved with `calibration save --exploratory --informed-by
<clip>` and a `--line CLIP=ax,ay,bx,by,left|right` for each clip they move.

## Synthetic regression fixtures (not real-world accuracy)

The project also renders its own clips of drawn figures, with the true answer known exactly
(`npm run samples`). They are used as regression tests: if a change to the counting code changes their counts,
a test fails. Earlier versions of this project reported results on these clips, for example that a revised
background-subtraction detector reduced false crossings from 41 to 0 on six such clips. Those clips were made by
the same renderer the detector was tuned on, so the result is circular: it shows the code is consistent, not that
it counts real people. The archived synthetic results are in
[evaluation/results/results.md](../evaluation/results/results.md) and on the Evaluation page under the same heading.
