# Retail Footfall

Counts people entering and leaving a doorway in video, and says how wrong it is.

An analyst places a line across a doorway on a sample clip, starts a run, and watches entries, exits and an **estimated** occupancy
build up, with the freshness of the data and the uncertainty always on screen. Every claim about accuracy comes from comparing the
counter with ground truth that is scripted into synthetic clips, so the true answer is known exactly.

![The overview after a finished run](docs/screenshots/overview-finished.png)

*A real screenshot from Microsoft Edge against the running app (captured by `tests/e2e/workflow.spec.ts`).*

| | |
| --- | --- |
| **Status** | Built and verified locally; **awaiting your review and sign-off** (see [Status and limits](#status-and-limits)). |
| **Version** | 0.1.0 (`backend/src/footfall/version.py` is the single source). |
| **CI badge** | Omitted on purpose: this repository has no remote and no hosted CI run has been observed. |
| **Platforms** | Windows 11 verified. Linux/macOS untested. Python 3.13, Node 22, a modern browser. CPU only, no GPU. |
| **Download** | Not applicable: a local web app run from source, not an installable package. No release has been published. |

For the current implementation task, code entry points and acceptance checks, read the [next engineering milestone](docs/architecture.md#next-engineering-milestone).

## What it does

* **Calibrate** the doorway line on a still frame by dragging, with the keyboard, or by typing exact positions. The line is saved as a
  versioned source configuration (ETag / `If-Match`), and a changed line only affects new runs.
* **Count** a licensed or synthetic clip with a classical motion detector (or an optional pretrained YOLOX person detector), a short-lived
  IoU tracker and a crossing engine with hysteresis. Counts are stored as events with stable IDs.
* **Show** entries, exits and occupancy as estimates, with the time of the last frame and of the last crossing shown separately. A stopped
  or failed source is *stale* or *unknown*, never zero traffic. Frames that cannot be judged (camera covered, lighting jump) are reported.
* **Correct** the occupancy estimate with a reason, kept as an auditable record. A negative estimate is shown as an alert, not clamped.
* **Evaluate** against scripted ground truth: missed, false and wrong-direction counts, occupancy drift, detector precision and recall, ID
  switches, latency and the effect of each setting, with the environment recorded.
* **Resume** an interrupted run exactly once by replaying the clip from the start (measured, not assumed).
* **Export** counts per minute only: no frames, no track IDs. **Delete** a finished run (Overview page) or a source with its runs (Calibration page),
  each after a confirmation.
* **Back up and restore** the database with a verified copy: `python -m footfall.store.backup backup --db data/footfall.db --to backups/footfall.db`
  (safe while the app runs), then `verify <file>` and, with the app stopped, `restore --from <file> --db data/footfall.db`.
  A copy is accepted only after an integrity check; see [docs/architecture.md](docs/architecture.md) section 8.

## Quick start

Requirements: Python 3.13, Node 22 (22.12 or newer) and, for the browser tests, Microsoft Edge.

```powershell
npm ci
python -m venv .venv
.venv\Scripts\python -m pip install --no-deps -r backend/requirements.lock.txt
.venv\Scripts\python -m pip install --no-deps -e backend
npm run samples        # generates the 15 synthetic clips; the .mp4 files are not committed
npm run build
$env:FOOTFALL_STATIC_DIR = "dist"; npm run serve    # then open http://127.0.0.1:8010
```

For development run `npm run api` (API on 127.0.0.1:8010) and `npm run dev` (web app on 127.0.0.1:5173) in two terminals.

Optional pretrained detector (35.9 MB, Apache-2.0, hash-verified, the only network access the project performs and only when you run it):

```powershell
.venv\Scripts\python tools/fetch_model.py
```

The app reads real environment variables only, never a `.env` file. See [.env.example](.env.example) for every setting. It refuses to
start on an invalid value, and **refuses any non-loopback host because it has no login**.

## Checks

| Command | What it runs |
| --- | --- |
| `npm run check` | Every gate below in order, with a PASS/FAIL table. |
| `npm run lint` / `npm run typecheck` | ESLint (size, complexity and accessibility rules) / TypeScript strict. |
| `npm run test:coverage` | Frontend unit and component tests with a 90% coverage gate. |
| `npm run lint:backend` / `npm run types:backend` | Ruff / mypy strict. |
| `npm run test:backend` | Backend tests with branch coverage (gate 90%). |
| `npm run test:e2e` | Browser tests in Edge: a real workflow, 4 viewport sizes, dark mode, 200% text, axe scans, confirmed deletion. Needs `npm run build` and `npm run samples` first. |
| `npm.cmd run evaluate -- --clips .tmp/dev-clips --out .tmp/dev-results.json` | Generates the two development fixtures and compares the original and revised motion detectors. Choose a new output path for each run. |

Testing starts from user scenarios, not coverage: [docs/test-scenarios.md](docs/test-scenarios.md) lists 82 of them
(given / when / then) and every test that proves one carries its ID, for example `npx vitest run -t "OV-10"`. A check
fails if a scenario has no test. Dated results and the evidence for each requirement are in
[docs/architecture.md](docs/architecture.md) sections 15 and 16 and are not repeated here.

## Releases and CI

| Event | What happens |
| --- | --- |
| Pull request or push to `main` | `.github/workflows/ci.yml`: frozen installs, lint, types, tests with coverage, build, sample generation, production dependency audit. Actions are pinned to commit SHAs. **This workflow has not been run on GitHub yet.** |
| Release / deploy | None. Nothing is published, deployed or signed; that needs your separate authorisation. |
| End-to-end browser tests | Run locally only (they need Edge). |

## Layout

```text
backend/src/footfall/
  domain/       geometry, crossing engine, occupancy: pure, no OpenCV/HTTP/DB
  vision/       decode (bounded), detectors (motion, YOLOX), IoU tracker
  synthetic/    scripted scenes, renderer, exact ground truth, sample generator
  service/      pipeline, runner thread, session manager, session use-cases
  store/        SQLite + migrations + repository (all SQL lives here)
  api/          FastAPI app, request guard, schemas, routes, error mapping
  evaluation/   metrics, runner, experiments, restart study, markdown report
src/            React + TypeScript: api client (zod-validated), screens, content adapter
public/retail-footfall.model.json   all authored UI text
samples/        manifest.json + ground-truth JSON (the .mp4 files are generated)
evaluation/results/                 measured results (JSON + generated markdown)
tests/e2e/, backend/tests/, src/**/*.test.*
docs/           guide.md, test-scenarios.md, architecture.md, learning.md, screenshots/
```

## Documentation

* [docs/guide.md](docs/guide.md): **start here.** What the app does, the ideas behind it, how to run it locally, a guided tour of every feature, and how to test it.
* [docs/test-scenarios.md](docs/test-scenarios.md): every user scenario with its tests, and the findings of the 2026-11-17 QA pass.
* [docs/architecture.md](docs/architecture.md): scope, decisions (ADRs), contracts, privacy and egress, evaluation, limits, dated evidence.
* [docs/learning.md](docs/learning.md): concepts, failures studied and the teach-back questions that are yours to answer.
* [November 27 detector results](docs/architecture.md#november-27-detector-revision) and [November 18 archived results](evaluation/results/results.md).
* [Narrated walkthrough script](docs/learning.md#narrated-walkthrough) for the local demo.

## Status and limits

* **Every clip is synthetic** (drawn figures, no real people). The numbers describe this method on these scenes. They say nothing certain about a real doorway, a real camera or a real crowd.
* The November 18 study recorded **30 net count errors across 57 true crossings** on its six sealed scenes. The Evaluation page displays that archived study.
* On six fresh sealed scenes, the new motion detector lowered false crossings from **41 to 0** and misses from **5 to 2** against the original detector.
  The remaining misses came from almost complete overlap and a covered camera. Both studies used scripted truth from the same synthetic renderer.
* Lighthouse lab numbers exist for the initial page only (performance 100, accessibility 100, best practices 96); field Web Vitals were not measured.
* The pretrained detector **missed most of the drawn figures**; the motion detector is the working baseline. See the architecture document for the measured recall.
* A **local single-user tool**: no login, no roles, no multi-user data, no live camera or RTSP source, no Kafka (the optional milestone), no PostgreSQL.
* No claim of production readiness, security certification or WCAG conformance. A clean automated scan is evidence, not proof.
* The **learning gates are open**: the teach-backs in [docs/learning.md](docs/learning.md) are `PENDING` until you answer them.
* Nothing has been committed, pushed, published or deployed.

## Third-party components and licences

* Runtime: FastAPI, Starlette, uvicorn, pydantic, NumPy, OpenCV (headless), psutil, tzdata (Python); React, zod, intl-messageformat (JavaScript). Exact versions are pinned in `backend/requirements.lock.txt` and `package-lock.json`.
* Optional model: YOLOX-s `object_detection_yolox_2022nov.onnx` from the [OpenCV Zoo](https://huggingface.co/opencv/object_detection_yolox), Apache-2.0, SHA-256 `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`. Not stored in Git.
* The sample clips are generated by this repository and contain only drawn figures.
* **This project has no licence file yet: the owner chooses one.** Until then nobody else has permission to reuse it.
