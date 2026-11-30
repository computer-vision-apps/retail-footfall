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

On your own computer with Docker:

```bash
git clone https://github.com/computer-vision-apps/retail-footfall.git && cd retail-footfall
docker build -t retail-footfall .
docker run --rm -p 127.0.0.1:8010:8010 -e FOOTFALL_PUBLIC_ORIGIN=http://localhost:8010 retail-footfall
```

Then open <http://localhost:8010>. The image runs the public-demo settings, so cameras are off. For the full app
from source (Windows, Python 3.13 and Node 22):

```powershell
npm ci; python -m venv .venv
.venv\Scripts\python -m pip install --no-deps -r backend/requirements.lock.txt; .venv\Scripts\python -m pip install --no-deps -e backend
.venv\Scripts\python tools/fetch_model.py; npm run samples; npm run build
$env:FOOTFALL_STATIC_DIR = "dist"; npm run serve      # then open http://127.0.0.1:8010
```

On Linux or macOS use `.venv/bin/python` and `export FOOTFALL_STATIC_DIR=dist`.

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

Measured on 2026-11-30 on an AMD Ryzen 7 7840HS (CPU only), on held-out real clips: two MOT17 street sequences
(crossings from human-drawn tracks) and three Pexels door clips (crossings marked by the AI coding assistant, not yet
checked by a person). 26 true entries and 6 true exits; settings were chosen on a separate clip first.

| Detector + tracker | Count error (in / out) | Missed / false | MOTA | IDF1 | Detector time per 720p frame |
| --- | --- | --- | --- | --- | --- |
| Background subtraction + greedy (classical baseline) | 13 / 15 | 21 / 27 | −0.13 | 0.09 | 19 ms |
| YOLOX-s + ByteTrack (default) | 6 / 3 | 8 / 3 | 0.50 | 0.52 | 112 ms (4 threads) |

On the street clips the default matched 21 of 23 crossings. On the door clips it matched 3 of 9 because the line
was drawn on the door threshold, where people vanish into the doorway. With the line one step outside, it matched
all 6 crossings on the two store clips. Method, all trackers, timing and failure pictures:
[docs/evaluation.md](docs/evaluation.md).

## Limitations

- **Line placement matters most.** Draw the line where people are visible on both sides, not on the threshold.
- **Small or distant people are missed.** Recall fell to 37% for people under 100 pixels tall.
- **Speed.** About 9 frames per second with 4 threads on a laptop CPU, so a 30 fps clip counts at a third of
  real time unless you analyse fewer frames, which costs accuracy.
- **No identities.** A person who enters twice is counted twice. There is no face recognition or re-identification.
- **The evaluation set is small** (32 crossings), daylight only, and its door-clip marks are not yet checked by a
  person.
- **No login.** Run it on your own computer, or as the locked-down public demo in [docs/deploy.md](docs/deploy.md).

## Project layout

```text
backend/src/footfall/   Python service
  vision/               decoding, YOLOX and background-subtraction detectors, Kalman/SORT/ByteTrack trackers
  domain/               line geometry, crossing engine, occupancy (pure Python)
  service/              runs, uploads, cameras, overlay timelines, demo limits
  store/                SQLite schema, migrations, queries, backup
  api/                  FastAPI routes and the request guard
  evaluation/           real-footage evaluation, metrics, pictures, timing
src/                    React + TypeScript web app; all text in public/retail-footfall.model.json
evaluation/real/        clip manifest (SHA-256 pinned), marks, frozen split, results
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
