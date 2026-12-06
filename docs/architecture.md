# Architecture

For engineers. What the parts are, how a count is made, the API, the data model, the decisions behind them, and how
the system is secured, tested and deployed. Users start with the [user guide](user-guide.md).

## 1. Overview

```mermaid
flowchart LR
  subgraph Browser
    UI[React app<br/>src/]
    OV[Overlay canvas]
  end
  subgraph Server["Python service (one process)"]
    G[Request guard] --> V[Visitor identity:<br/>owner id per browser]
    V --> API[FastAPI routes]
    API --> SVC[Session service]
    SVC --> MGR[Run manager<br/>one thread per run]
    MGR --> RUN[Runner]
    RUN --> PIPE[Pipeline:<br/>detect, track, cross]
    RUN --> TL[(Track timeline<br/>memory only)]
    API --> MEDIA[Media library:<br/>samples, stock, uploads, cameras]
    SVC --> DB[(SQLite)]
    RUN --> DB
  end
  UI -- JSON, SSE --> G
  UI -- video --> OV
  MEDIA --> FILES[(Video files)]
  CAM[Local camera] --> RUN
```

One process serves the API and the built web app. Each counting run is a thread. All durable state is one SQLite
database. Per-frame boxes for overlay playback stay in memory and are never stored. Every request carries an owner
id: one fixed id on a local install, one per browser in the public demo (section 7).

## 2. Components

| Module | Responsibility | Public contract | Owns |
| --- | --- | --- | --- |
| `vision/` | Decode video with limits; detectors (YOLOX via onnxruntime, MOG2); trackers (greedy, SORT, ByteTrack); camera reading | `Detector.detect(frame) → FrameDetections`, `Tracker.update(detections) → tracks`, `iter_frames`, `iter_camera` | nothing persistent |
| `domain/` | Line geometry, the crossing state machine, occupancy | `CrossingEngine.update(observation) → events`, `estimate_occupancy` | nothing; pure Python |
| `service/` | Runs (pipeline, runner, manager), session use cases, uploads, cameras, stock clips, playable copies, timelines, detector and tracker choice | `SessionService`, `SessionManager`, `UploadStore`, `MediaLibrary`, `TimelineStore` | uploaded files, the in-memory timeline |
| `store/` | Schema, forward-only migrations, every SQL query, backup and restore | `Repository`, `UploadRepository`, `Database.migrate` | the database |
| `api/` | Routes, DTO validation, error mapping, the request guard, the visitor identity (`visitor.py`), owner checks (`deps.py`), demo rate limits | HTTP (section 4) | nothing |
| `evaluation/` | Real-footage set (manifest, fetch, MOT17 truth), metrics, the evaluation, label provenance (`provenance.py`), saved counting lines (`calibration.py`), the one-time holdout log (`holdout.py`), blind labelling (`labeling.py`), timing, documentation pictures | command-line tools | `.cache/eval` (downloads) |
| `synthetic/` | Renders the drawn sample clips with exact truth | `npm run samples` | `samples/` |
| `src/` | The web app; all text from `public/retail-footfall.model.json` through one validated adapter | the API client (`src/api/client.ts`, zod-validated) | browser state only |

Dependencies point one way: `api → service → (domain, vision, store)`. `domain` imports nothing from the others.
`vision/` and `domain/` are self-contained, so they could become a shared library for a sibling project later.

## 3. How a count is made

```mermaid
sequenceDiagram
  participant B as Browser
  participant A as API
  participant M as Run manager
  participant R as Runner thread
  participant D as SQLite
  B->>A: POST /api/v1/sessions {sourceId, detector, tracker, stride}
  A->>D: insert run (QUEUED) with a snapshot of the line and settings
  A->>M: start(run)
  M->>R: new thread
  loop every frame
    R->>R: decode, detect, track, cross
    R->>D: insert crossing (stable ID, ignored if already there)
    R->>R: record boxes in the timeline (memory)
  end
  R->>D: finish run (COMPLETED / STOPPED / FAILED)
  B->>A: GET /summary, SSE /stream
  B->>A: GET /tracks, GET /catalog/{id}/video
```

**Crossing state machine** (per track, `domain/crossing.py`):

```mermaid
stateDiagram-v2
  [*] --> NoSide: first observation
  NoSide --> Outside: foot point beyond the band, outside
  NoSide --> Inside: foot point beyond the band, inside
  Outside --> PendingIn: reaches the inside, beyond the band
  Inside --> PendingOut: reaches the outside, beyond the band
  PendingIn --> Inside: track at least 4 frames old, counted IN
  PendingOut --> Outside: track at least 4 frames old, counted OUT
  Outside --> NoSide: leaves the line's span
  Inside --> NoSide: leaves the line's span
```

Points inside the band never change state, so standing on the line cannot count. Walking around the end of the line
forgets the side. A pending crossing is dated to the frame where it happened.

**Failure handling.** A run that fails stores a sanitized code (`invalid_media`, `model_unavailable`,
`run_limit`, …), never a trace. A server restart marks running runs interrupted; resuming replays a file from its
first frame, and stable event IDs make the replay add nothing twice. A live camera run cannot be resumed. A frame
that cannot be judged (covered camera, sudden lighting change) is reported, not counted as an empty doorway.

## 4. API

All JSON. Errors share one shape: `{"error": {"code", "message", "correlationId"}}`. Lists are paged and bounded.

| Method and path | Purpose |
| --- | --- |
| `GET /health/live`, `GET /health/ready` | Liveness; readiness checks the database |
| `GET /api/v1/config` | What this server allows (mode, uploads, cameras, limits). In demo mode `uploads` is false unless the operator sets `FOOTFALL_DEMO_UPLOADS=1` |
| `GET /api/v1/catalog` | Every clip: samples, fetched stock clips, uploads, chosen cameras |
| `GET /api/v1/catalog/{id}/frame.jpg?index=` | One still frame for drawing the line (a camera takes one picture) |
| `GET /api/v1/catalog/{id}/video` | The clip for overlay playback (a WebM copy if browsers cannot play it) |
| `POST /api/v1/uploads?name=` | Upload a video; the body is the file (`video/mp4` or `video/webm`) |
| `DELETE /api/v1/uploads/{id}` | Delete an upload no source uses |
| `POST /api/v1/cameras` | Check a local camera answers and list it (local mode only) |
| `POST /api/v1/sources`, `GET /api/v1/sources`, `GET /api/v1/sources/{id}`, `DELETE /api/v1/sources/{id}` | Sources: a clip plus a line |
| `PATCH /api/v1/sources/{id}/line` (needs `If-Match`) | Change the line; returns a new `ETag` |
| `POST /api/v1/sessions`, `GET /api/v1/sessions`, `GET /api/v1/sessions/{id}`, `DELETE /api/v1/sessions/{id}` | Runs |
| `POST /api/v1/sessions/{id}/stop`, `POST /api/v1/sessions/{id}/resume` | Stop; resume an interrupted file run |
| `GET /api/v1/sessions/{id}/summary`, `GET /api/v1/sessions/{id}/stream` | Counts, occupancy, freshness; the same as server-sent events |
| `GET /api/v1/sessions/{id}/events`, `GET /api/v1/sessions/{id}/timeline?bucketSeconds=` | Crossings; counts per time bucket |
| `GET /api/v1/sessions/{id}/tracks` | Per-frame boxes for overlay playback (memory only, `404 no_timeline` once gone) |
| `GET /api/v1/sessions/{id}/export.csv` | Counts per minute |
| `POST /api/v1/sessions/{id}/adjustments`, `GET …/adjustments` | Occupancy corrections |
| `GET /api/v1/sessions/{id}/evaluation` | A finished run against its clip's truth (drawn samples) |
| `GET /api/v1/evaluation/real`, `GET /api/v1/evaluation/results` | Saved real-footage results; synthetic fixture results |
| `GET /api/v1/sessions/{id}/preview.jpg` | The latest annotated frame while a run is going |

**Who may see what.** Every route that names a session, source or upload first checks that the caller owns it
(`api/deps.py`). In the public demo another visitor's id answers exactly like an id that never existed: `404
not_found` for sessions and sources, `422 unknown_sample` for clips and uploads. A test reads the OpenAPI paths and
fails when a route that names a resource is missing from its isolation matrix (`test_visitor_isolation.py`).
The built-in sample and stock clips are the same for everyone.

**Examples** (shortened; scores, IDs and counts are illustrative):

```http
POST /api/v1/sources
{"name": "Front door", "sampleId": "pexels_6641527", "timezone": "Europe/London",
 "config": {"line": {"ax": 0.25, "ay": 0.8, "bx": 0.42, "by": 0.93, "entrySide": "left"}}}
→ 201  ETag: "1"
{"sourceId": "322bfceb-…", "kind": "sample", "configVersion": 1, "config": {"line": {…}, "anchor": "foot", …}}

POST /api/v1/sessions
{"sourceId": "322bfceb-…", "initialOccupancy": 0, "detector": "yolox", "speed": 0}
→ 202  {"sessionId": "46e11798-…", "status": "RUNNING", "modelVersion": "yolox-s-2022nov-ort", …}

GET /api/v1/sessions/46e11798-…/summary
→ 200  {"status": "COMPLETED", "freshness": "final", "entered": 4, "exited": 1, "occupancyEstimate": 3,
        "estimated": true, "frameIndex": 591, "framesTotal": 592, "degraded": false,
        "timing": {"unit": "milliseconds per analysed frame", "covers": "detection, tracking and counting",
                   "p50": 112.0, "p95": 133.0, "frameSize": {"width": 1280, "height": 720},
                   "detectorInput": {"width": 640, "height": 640}, "threads": 4}, …}

GET /api/v1/sessions/46e11798-…/events?limit=2
→ 200  {"items": [{"eventId": "…", "direction": "IN", "mediaSeconds": 2.34, "frameIndex": 70,
                   "detectorScore": 0.871, "trackHits": 31, "algorithmVersion": "crossing-v2"}, …],
        "nextCursor": "110:…"}

GET /api/v1/sessions/46e11798-…/tracks
→ 200  {"scale": 10000, "width": 1280, "height": 720, "fps": 29.97, "stride": 1, "complete": true,
        "truncated": false, "frames": [[0, [[1, 2410, 3920, 3020, 9310]]], …],
        "events": [{"frame": 70, "direction": "IN", "track": 1}, …]}

POST /api/v1/uploads?name=Shop%20door   (body: the MP4 file)
→ 201  {"sampleId": "upload_23f91e66…", "kind": "upload", "width": 1280, "height": 720, "fps": 30.0, …}
→ 413 payload_too_large | 415 unsupported_media_type | 422 invalid_media | 429 rate_limited (demo)
```

The full machine-readable contract is at `/api/v1/openapi.json`.

## 5. Data model

| Table | Holds | Notes |
| --- | --- | --- |
| `sources` | A clip (`sample_id`: sample, stock, upload or camera ID), the line and settings as versioned JSON, and `owner_id` | `kind` ∈ sample, upload, camera; deleting cascades to runs; a run belongs to its source's owner |
| `count_sessions` | One run: status, the snapshot of line and settings it started with, detector version, progress | status ∈ QUEUED, RUNNING, STOPPED, COMPLETED, FAILED, INTERRUPTED |
| `crossing_events` | One counted crossing: direction, frame, time, detector score, frames tracked, algorithm version | ID derived from (run, frame, track, direction), so a replay cannot insert it twice |
| `occupancy_adjustments` | A manual correction with its reason | never edited |
| `processing_health` | Last frame time and status per source | drives the freshness badge |
| `uploads` | An uploaded file's metadata and SHA-256; `owner_id`; `expires_at_utc` in demo mode | the file is `data/uploads/<id>.<ext>` |
| `audit_log` | Who did what to which resource | no request bodies |

Migrations are numbered SQL files applied in one transaction each (`store/migrations/`). Version 2 added frames
tracked; version 3 added uploads and rebuilt `sources` to widen its `kind` check, with foreign keys switched off
for the rebuild and checked afterwards; version 4 added `uploads.owner_id` and owner indexes (rows from before it belong
to the local operator, so no demo visitor can reach them). A database from a newer version is refused, never downgraded.

## 6. Decisions

| # | Decision | Alternatives | Why | Consequences |
| --- | --- | --- | --- | --- |
| 1 | Evaluate on real footage: MOT17 sequences with human-drawn tracks, plus licensed stock door clips; split by location and frozen before tuning | Synthetic clips only (v0.1); recording our own first | v0.1 measured its detector on clips from its own renderer, which proved nothing about real doors. MOT17 gives human truth today. | Small set (32 crossings). Door-clip marks need a person's check; MOT17 may not be published. |
| 2 | YOLOX-s through onnxruntime is the default detector; MOG2 stays as the baseline | RT-DETR (not tried yet); Ultralytics YOLO (AGPL-3.0) | Apache-2.0, already integrated, about 2.5× faster with onnxruntime than `cv2.dnn` here. MOG2 misses most real crossings. | About 0.1 s per 720p frame on a laptop CPU. No GPU path. |
| 3 | ByteTrack is the default tracker, chosen on the tuning clip | SORT; greedy IoU (v0.1) | Fewest ID switches with the best MOTA on the tuning clip; also best counting on the test split. | Needs the detector to report low scores (floor 0.1). |
| 4 | A count = the foot point moves between stable sides of an oriented line, beyond a band, on a track at least 4 frames old | Centre point; first touch | Matches where feet meet the floor; the band stops jitter; the age stops one-frame ghosts. | A line on the threshold misses people who vanish into the door (documented, with the fix). |
| 5 | Uploads are streamed under a size bound and stored under server-made names | Multipart form; keeping client names | Bounded memory; no path from the client ever touches the filesystem. | Files live in the data folder until their source is deleted. |
| 6 | A camera is read live and never recorded | Record to a file, then count | No raw video is kept. | No overlay playback and no resume for camera runs. |
| 7 | Overlay boxes are held in memory per run, bounded and short-lived; the browser draws them over its own video | Burn boxes into a video server-side; store boxes | Track numbers are working data; keeping them out of the database keeps the privacy promise. | Lost on restart; a WebM copy is made when browsers cannot play a clip's codec. |
| 8 | A separate `demo` mode is the only way to listen publicly | Add a login | A login would need accounts and recovery; a public demo needs limits and short retention instead. | No private data belongs on a demo server. Uploads stay off there unless the operator opts in (decision 12). |
| 9 | SQLite, one process, a thread per run | PostgreSQL, a queue, Kafka | A single-door tool; constraints and migrations are enough. | Not built for many cameras at once. |
| 10 | Resume a file run by replaying from frame 0 with stable event IDs | Rewind a short window | Measured in v0.1: replay was exact at 90 of 90 interruption points; rewinding was exact at 59. | Resume time grows with clip length. |
| 11 | All interface text in one JSON content model, validated in CI | Strings in components | One place to change wording; tests prove no key is missing. | Only English ships. |
| 12 | In the demo, each browser gets a random 256-bit cookie; a hash of it is stored as the owner id on sources and uploads, and every route checks it | Accounts; one shared workspace; scoping by IP address | Visitors had shared one repository: anyone could list, play back, export or delete anyone's run. An IP address is not an identity (shared networks), and accounts need recovery and email. | Clearing cookies abandons your runs (they expire in 30 minutes anyway). One visitor can still use up shared global caps (sources, uploads, runs). |
| 13 | Counting lines are saved with the code revision and the split's hash before scoring; a line chosen after seeing failures is saved as exploratory; a never-scored door clip is scored once, only against independent labels | Edit the manifest and re-run; report the best geometry | Moving a line after looking at a clip's failures and scoring the same clip again measures the tuning, not the counter. | Door-clip claims stay exploratory until a person labels a clip nobody has looked at. |
| 14 | Results are totalled per kind of footage (street, doorway), each row carrying its source and who made its truth; the pooled figure is not the headline | One pooled table | Street truth is computed from human boxes; doorway truth is an unchecked draft. One number hid that. | The in-app results page and the README show two tables. |

## 7. Security and privacy

**Threats and controls.**

| Threat | Control | Tested in |
| --- | --- | --- |
| Another web page posts to the local server (CSRF) or reads it | Origin allowlist, `Sec-Fetch-Site` check, JSON-only writes except the upload route | `test_api_security.py` |
| DNS rebinding | Host allowlist (127.0.0.1 and localhost, plus the configured public host in demo mode) | `test_api_security.py`, `test_demo.py` |
| Huge or endless request bodies | 64 KiB bound for JSON; the upload bound applied while reading, before anything is kept | `test_robustness.py`, `test_uploads.py` |
| Malicious or broken video | Extension and container signature checks; limits on bytes, size, frames, length and rate, enforced on decoded frames | `test_decode.py`, `test_uploads.py` |
| Paths from the client | Clips are addressed by ID only; uploads get server-made names; cameras by number 0–9 | `test_uploads.py`, `test_cameras.py` |
| Abuse of the public demo | Per-visitor rate limit and global run limit before any decode (429 + `Retry-After`); run time cap; 30-minute retention; `X-Forwarded-For` trusted from configured proxies only | `test_demo.py`, container smoke test |
| Formulas in exported CSV | Leading quote on risky cells | `test_api_sessions.py` |
| Leaks in errors and logs | Sanitized codes, correlation IDs, allowlisted log fields | `test_robustness.py` |
| Clickjacking, sniffing, foreign scripts | CSP `default-src 'self'` (media from `blob:` allowed for local playback), `frame-ancestors 'none'`, `nosniff`; HSTS in demo mode | `test_api_security.py`, `test_demo.py` |
| Tampered models or clips | SHA-256 pinned for the model, samples, stock clips and MOT17 files | `test_yolox.py`, `test_realdata.py` |
| One demo visitor reading or changing another's uploads, runs or exports | Owner id on every source and upload; every route that names one checks it first; another visitor's id looks unknown; the cookie is HttpOnly, `SameSite=Strict`, `Secure` and `__Host-` prefixed over HTTPS, random and 256 bits; two cookies of the name, or a malformed one, are refused or replaced; the database stores only a hash | `test_visitor_isolation.py` (matrix of every route, two real clients) |
| Public uploads before they are isolated | Off in demo mode unless `FOOTFALL_DEMO_UPLOADS=1`; the client hides the upload panel when `config.uploads` is false | `test_visitor_isolation.py` |
| Tuning on the test split, or using a held-out clip twice | `--set` refused off the dev split; calibrations are saved first and name the clips that informed them; the holdout log is written before scoring | `test_calibration.py`, `test_realeval.py` |

**Privacy.** No face recognition, no identity, no age or gender inference. Track numbers last one run and are
removed from stored events after 24 hours. No video or image is stored, except files you upload yourself. Exports
are per-minute counts. Pictures published in the documentation have every head pixelated.

**Network.** The app makes no outbound requests while running, and switches off onnxruntime's telemetry. Downloads
happen only when you run a fetch command:

| Data | Destination | When |
| --- | --- | --- |
| YOLOX-s weights (36 MB) | huggingface.co | `python tools/fetch_model.py` |
| Evaluation clips and MOT17 labels | videos.pexels.com, motchallenge.net | `python -m footfall.evaluation.fetch` |

## 8. Testing

`npm run check` runs lint, types, unit and component tests with coverage gates, the build, Ruff, mypy and the
backend tests. Browser tests run in Playwright (Edge locally, Chromium in CI). Every user scenario has an ID and at
least one test that cites it; a test fails if they drift apart. Details: [testing.md](testing.md). The real-footage
evaluation is a separate command, because it needs downloads: [evaluation.md](evaluation.md). Visitor isolation is
tested with two real clients against one app and a matrix of every route that names a resource.

## 9. Deployment

Locally: one process, `npm run serve`. Publicly: the container image in demo mode behind Caddy, or a Hugging Face
Docker Space: [deploy.md](deploy.md). Nothing is deployed from this repository's CI.

## Appendix A. Requirements traceability

| Feature | Done when | Code | Status | How it was checked | Risk |
| --- | --- | --- | --- | --- | --- |
| Real evaluation data | Clips pinned by SHA-256, licences recorded, split frozen before tuning | `evaluation/realdata.py`, `fetch.py`, `mot17.py` | Done | `test_realdata.py`; fetch run 2026-11-29 | Door-clip marks not yet checked by a person |
| Marking crossings | A person can mark IN/OUT frame by frame and save `{time_ms, direction}` | `src/features/annotate/` | Done | `annotate.test.tsx` | Manual screen-reader check not done |
| Person detector default | YOLOX-s via onnxruntime, letterbox, score and NMS settings, timing | `vision/yolox.py` | Done | `test_yolox.py`; `latency-720p.json` | CPU speed |
| Real detector scores | No fill-ratio "confidence"; frames tracked shown instead | `vision/motion.py`, `api/presenters.py` | Done | `test_detectors.py`, `test_api_sessions.py` | — |
| SORT and ByteTrack | Kalman + Hungarian; second pass on low scores; default chosen on the tuning clip | `vision/kalman.py`, `association.py`, `sort.py` | Done | `test_sort.py`; `dev-stride1.json` | Tuning clip is a single sequence |
| Real accuracy | All variants on the test split with count error, drift, P/R, MOTA, IDF1, latency | `evaluation/realeval.py` | Done | `test-stride1.json`, `test-stride3.json` | 32 crossings |
| Upload | Streamed, bounded, validated, usable like a sample | `service/uploads.py`, `api/routes_uploads.py` | Done | `test_uploads.py`; e2e `[UP-01]`; container smoke | — |
| Camera | Local only, after consent, never recorded | `vision/camera.py`, `service/cameras.py` | Done | `test_cameras.py` (fake device) | Not run with a real camera |
| Overlay playback | Boxes, IDs, paths, line, flashes; keyboard controls; table alternative; reduced motion | `src/features/overview/OverlayPlayback.tsx`, `service/timelines.py` | Done | `overlay.test.tsx`, `trackOverlay.test.ts`, e2e `[UP-01]` | — |
| Public demo | Mode, limits, retention, banner, container, deploy guide | `settings.py`, `api/limits.py`, `Dockerfile`, `compose.yaml` | Done | `test_demo.py`; local container smoke test 2026-11-30 | Not deployed; Caddy and Spaces not run |
| Visitor isolation | Each demo visitor sees, plays, exports, corrects and deletes only their own uploads, sources and runs | `api/visitor.py`, `api/deps.py`, `store/repo.py`, `service/uploads.py`, migration 004 | Done | `test_visitor_isolation.py` (33 cases) | Not run behind the real proxy or with the browser; shared global caps |
| Honest door results | Street and doorway reported apart with raw counts, source and label state; saved calibrations; one-time holdout | `evaluation/provenance.py`, `calibration.py`, `holdout.py`, `realeval.py` | Done | `test_realeval.py`, `test_calibration.py`; `v3-test-*.json` | No independent labels yet: door rows stay provisional |
| Blind labelling | Export shows only the video address and line; imports are validated; disagreements need a third person | `evaluation/labeling.py` | Done | `test_labeling.py` | Nobody has used it yet |
| Timing labels | Units, what is covered, frame size and detector input on the result and playback screens; fresh inference benchmarked apart from cached tracking | `service/timing.py`, `evaluation/latency.py`, `SummaryPanel.tsx`, `OverlayPlayback.tsx` | Done | `test_api_sessions.py`, `components.test.tsx`, `overlay.test.tsx`, `v3-latency-4cpu.json` | One machine |
| Documentation and CI | README, user guide, evaluation, learning pages, exercises; browser tests in CI | `docs/`, `.github/workflows/ci.yml` | Done | Link and term checks (Appendix B) | CI e2e job not yet observed on GitHub |

## Appendix B. Checks

Dated check records, with commands and results, are in [evidence/2026-12-02.md](evidence/2026-12-02.md) (the
latest) and [evidence/2026-11-30.md](evidence/2026-11-30.md). Earlier records are in [history.md](history.md).
