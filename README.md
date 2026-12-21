# Retail Footfall

[![CI](https://github.com/computer-vision-apps/retail-footfall/actions/workflows/ci.yml/badge.svg)](https://github.com/computer-vision-apps/retail-footfall/actions/workflows/ci.yml)

Counts people walking in and out of a shop door from a fixed camera, keeps a running occupancy estimate, and tells
you how wrong it is. For store managers who want footfall numbers, and for anyone learning how detection, tracking
and counting fit together.

![The counter at work on a real shop door: a box and track number on each shopper, their recent path, and the counting line flashing on each entry](docs/images/overlay-demo.gif)

*A real Pexels clip (Casey Whalen) counted by this app, heads pixelated. The line flashes green on each entry.*

## What you can do

- **Upload your own video** (MP4 or WebM), or use a sample clip or a camera on your computer.
- **Draw the doorway line** on a still frame by dragging, with the arrow keys, or by typing positions.
- **Count entries, exits and occupancy** with a pretrained person detector and a choice of three trackers.
- **Watch the result**: the clip plays back with every box, track number, path and count drawn on it.
- **Correct the occupancy** with a reason, see counts per minute, and export them as CSV.
- **Measure accuracy** against hand-marked crossings, and mark your own on the Mark crossings page.

## Try it

Public demo: *not deployed yet* (see [docs/deploy.md](docs/deploy.md)).

On your own computer with Docker (not re-run since 2026-11-30):

```bash
git clone https://github.com/computer-vision-apps/retail-footfall.git
cd retail-footfall
git checkout 9fab04425628d9e0251527c1cf7e9de922f7d932
docker build -t retail-footfall .
docker run --rm -p 127.0.0.1:8010:8010 -e FOOTFALL_PUBLIC_ORIGIN=http://localhost:8010 retail-footfall
```

Then open <http://localhost:8010>. The image runs the public-demo settings: cameras are off, and uploads are off
unless you add `-e FOOTFALL_DEMO_UPLOADS=1` (each browser then sees only its own). For the full app from source
(Windows, Python 3.13 and Node 22):

```powershell
npm ci; python -m venv .venv
.venv\Scripts\python -m pip install --no-deps -r backend/requirements.lock.txt; .venv\Scripts\python -m pip install --no-deps -e backend
.venv\Scripts\python tools/fetch_model.py; npm run samples; npm run build
$env:FOOTFALL_STATIC_DIR = "dist"; npm run serve      # then open http://127.0.0.1:8010
```

On Linux or macOS use `.venv/bin/python` and `export FOOTFALL_STATIC_DIR=dist`.

The current build checks server settings before it offers uploads or camera access. In public demo mode, the
banner shows the server's retention period. Keep private video on your local installation. If server settings
are unavailable, use **Retry server settings** or continue with a sample clip.

**First run.** On a build with **Try demo**, choose it from an empty Overview. It runs **One person at a time, even
light** with the sample's doorway line and the motion detector. The result is 5 entries, 4 exits and a net change of
+1. Jump to a crossing in the playback table, or download the raw aggregates from History. Synthetic samples
default to motion. For real footage, choose YOLOX-s after fetching its weights. In Calibration, place the line where
feet are visible on both sides and check the arrow points inside. A negative occupancy estimate can come from the
starting value, crossing errors or corrections. **Review corrections** opens History, where you can record an
adjustment with a reason. The raw crossings and aggregate CSV stay available for review.
After reloading, History can restore the saved run and its export directly.

Published `main` at `9fab044` contains visitor isolation. The first-run and review updates here require this local build.

## How it works

```mermaid
flowchart LR
  V[Video file or camera] --> D[Detect people<br/>YOLOX-s, onnxruntime]
  D --> T[Track<br/>Kalman filter + ByteTrack]
  T --> C[Crossing engine<br/>signed side + hysteresis]
  C --> E[(Events<br/>SQLite)]
  E --> S[Counts, occupancy,<br/>per-minute CSV]
  T -. boxes, in memory only .-> P[Overlay playback]
```

Each frame is letterboxed to 640 × 640 and passed to YOLOX-s, which returns a box and a score for every person.
ByteTrack links boxes into tracks: a Kalman filter predicts where each person moves, and optimal assignment matches
predictions to new boxes, with a second pass for unsure boxes so half-hidden people keep their track. A person is
counted when the bottom of their box moves from one side of your line to the other, past a small band that stops
jitter on the line from counting. Each count is stored once with a stable ID; occupancy is entries minus exits plus
your starting value and corrections. The [learning pages](docs/learning.md) explain each step with worked numbers.

## Results

Measured on 2026-12-03 at revision `70e86c9` on an AMD Ryzen 7 7840HS (CPU only, every frame analysed), on held-out
real clips: two MOT17 street sequences and three Pexels doorway clips. Street answer keys are computed from
human-drawn boxes. Doorway answer keys are drafts made by the project's AI assistant that no person has checked, so
those rows are provisional. The two kinds of footage are never pooled.

| Footage | Detector + tracker | True in / out | Counted in / out | Matched | Missed / false |
| --- | --- | --- | --- | --- | --- |
| Street | Background subtraction + greedy (classical baseline) | 18 / 5 | 15 / 13 | 9 of 23 | 14 / 19 |
| Street | YOLOX-s + ByteTrack (default) | 18 / 5 | 17 / 7 | 21 of 23 | 2 / 3 |
| Doorway | Background subtraction + greedy (classical baseline) | 8 / 1 | 2 / 8 | 2 of 9 | 7 / 8 |
| Doorway | YOLOX-s + ByteTrack (default) | 8 / 1 | 3 / 0 | 3 of 9 | 6 / 0 |

Doorway misses include people vanishing near the threshold or losing a usable foot position. Lines moved
towards the camera matched 2, 5 and 2 of the 6 store-door crossings (1 of 6 on the threshold). They were tried after
the failures were seen, so they are exploratory: the line matters, but where to put it is not shown. Three more doorway
clips were counted but have no answer key.

Speed is a different workload, so it is a separate table: 150 frames of a 1280×720 clip, on 4 (or 2) of the 16
logical cores. Other programs kept the machine 53–70% busy, so a quiet one is faster, and the 2-core row is not a sizing
figure.

| Workload | Median ms per frame | Slowest 1 in 20 (ms) |
| --- | --- | --- |
| Person detector on fresh pixels, 4 cores, 4 threads | 162 | 212 |
| Person detector on fresh pixels, 2 cores, 2 threads | 319 | 577 |
| Tracking and counting on stored detections (no detector) | 0.2 | 0.9 |

Method, all trackers, who made each answer key, line placements, failure pictures and what was looked at:
[docs/evaluation.md](docs/evaluation.md).

## Limitations

- **Line placement matters most.** Draw the line where people are visible on both sides, not on the threshold. How far
  to move it is not known: the one test of that was exploratory.
- **The doorway numbers are provisional.** Their answer keys are an unchecked draft, and nobody independent has labelled
  a doorway clip. A [blind labelling workflow](docs/recording-protocol.md#5-have-a-second-person-label-the-clips-blind)
  is ready for someone to use.
- **Small or distant people are missed.** Recall fell to 37% for people under 100 pixels tall.
- **Speed.** About 6 frames per second on 4 busy cores, so a 30 fps clip counts slower than real time unless you
  analyse fewer frames, which costs accuracy.
- **No identities.** A person who enters twice is counted twice. There is no face recognition or re-identification.
- **The evaluation set is small** (32 crossings: 23 street, 9 doorway) and daylight only.
- **No login.** Run it on your own computer, or as the locked-down public demo in [docs/deploy.md](docs/deploy.md)
  (not deployed yet; uploads are off there unless the operator turns them on).

## Project layout

```text
backend/src/footfall/   Python service
  vision/               decoding, YOLOX and background-subtraction detectors, Kalman/SORT/ByteTrack trackers
  domain/               line geometry, crossing engine, occupancy (pure Python)
  service/              runs, uploads, cameras, overlay timelines, demo limits
  store/                SQLite schema, migrations, queries, backup
  api/                  FastAPI routes and the request guard
  evaluation/           real-footage evaluation, saved counting lines, blind labelling, metrics, timing
src/                    React + TypeScript web app; all text in public/retail-footfall.model.json
evaluation/real/        clip manifest (SHA-256 pinned), marks, frozen split, saved lines, results
exercises/              functions to write yourself, with tests
tests/e2e/              browser tests (Playwright)
```

## Development and tests

`npm run check` runs every gate: ESLint, TypeScript, frontend tests with a 90% coverage gate, the production build,
Ruff, mypy, and the backend tests with a 90% branch-coverage gate. `npm run test:e2e` runs the browser tests (Edge
locally, Chromium in CI). How the tests are organised: [docs/testing.md](docs/testing.md).

There are no releases or installers. CI runs on every push to `main` and every pull request.

## Documentation

- [User guide](docs/user-guide.md): every feature, step by step.
- [Evaluation](docs/evaluation.md): how accurate it is, and where it fails.
- [Architecture](docs/architecture.md): components, API, data model, decisions, security.
- [Learning](docs/learning.md): the computer vision behind it, with worked numbers, and [exercises](exercises/).
- [Deploy the public demo](docs/deploy.md), [record your own test clips](docs/recording-protocol.md),
  [dataset register](docs/dataset-register.md), [testing](docs/testing.md), [history](docs/history.md).

## Licence and credits

MIT, see [LICENSE](LICENSE). Third-party data and models are not part of the licence and are not stored here:

- **YOLOX-s** weights from the [OpenCV Zoo](https://huggingface.co/opencv/object_detection_yolox), Apache-2.0
  (YOLOX by Megvii).
- **MOT17** ([MOTChallenge](https://motchallenge.net/data/MOT17/)), CC BY-NC-SA 3.0, for evaluation only. Milan et
  al., "MOT16: A Benchmark for Multi-Object Tracking", arXiv:1603.00831.
- **Pexels videos** by Casey Whalen, Travel Oyo, Altaf Shah, Davron Usmonov and George Morina, under the
  [Pexels License](https://www.pexels.com/license/).
- **ByteTrack** (Zhang et al., ECCV 2022, MIT) and **SORT** (Bewley et al., 2016) are reimplemented, not copied.
- Libraries: FastAPI, NumPy, OpenCV, onnxruntime, SciPy, py-motmetrics, React, zod and others, pinned in
  `backend/requirements.lock.txt` and `package-lock.json`. Full register: [docs/dataset-register.md](docs/dataset-register.md).
