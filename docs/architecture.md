# Retail Footfall: architecture, decisions and evidence

Spec: `CV-01_FOOTFALL.md` (original, built from scratch; no employer code, footage, data or design was used). Current rules: root `AGENTS.md` v2.6.2
plus `02_CV_AGENT_EXTENSION.md`. Written for the developer and for a reviewer deciding whether to approve the project.
Status: **built and locally verified, awaiting your review. Not approved, not committed, not published.**

## Next engineering milestone

M0–M4 are implemented for recorded synthetic scenes. Optional M5 is Kafka. M6 still needs the narrated walkthrough, owner review and outstanding manual checks. The sealed baseline recorded net count error of 30 across 57 true crossings. The old held-out result was 7 across 54. Use both numbers with their split and denominator.

**Code to read.** Trace a frame from [motion detection](../backend/src/footfall/vision/motion.py) through [the tracker](../backend/src/footfall/vision/tracker.py), [crossing decisions](../backend/src/footfall/domain/crossing.py) and [the session pipeline](../backend/src/footfall/service/pipeline.py). Inspect [the measured report](../evaluation/results/results.md) before choosing a detector change.

The November 27 revision completed the two detector acceptance cases and the outage-to-export workflow. The local review now needs the owner's walkthrough and teach-back, human annotations on three varied clips, and a manual accessibility pass. [Detector measurements](#november-27-detector-revision) · [Walkthrough](learning.md#narrated-walkthrough) · [Manual checks](test-scenarios.md#manual-checks-still-to-do)

Run the focused check from this repository root after the README setup.

```powershell
node tools/run-python.mjs -m pytest -q backend/tests/test_crossing.py backend/tests/test_motion.py backend/tests/test_tracker.py
```

For the wider local gate, run

```powershell
npm.cmd run check
npm.cmd run samples
npm.cmd run test:e2e
```

The core check builds the UI but excludes Playwright and the measured evaluation. Browser tests use port 8766 and the dev server 5175, so they do not clash with sibling apps on 5173 and 8765. For simultaneous manual testing use the built UI on Footfall port 8010. Exercise interruption, replay, correction and aggregate export before closing a change to event generation.

The [requirements](../../../portfolio_cv_backend_plan/projects/CV-01_FOOTFALL.md) define the product. The [app assignment](../../Handoffs/CV-01_FOOTFALL_PROMPT.md) gives current ownership and the external instruction paths. Record new measurements in the dated checks section, including the split, environment, command and unresolved owner checks.

## Contents

1. [Scope and boundaries](#1-scope-and-boundaries)
2. [System overview](#2-system-overview)
3. [Decisions (ADRs)](#3-decisions-adrs)
4. [Source ownership](#4-source-ownership)
5. [Platform adapters](#5-platform-adapters)
6. [Screens and navigation](#6-screens-and-navigation)
7. [Flows: failure, cancel, retry, recovery](#7-flows-failure-cancel-retry-recovery)
8. [Domain and persistence](#8-domain-and-persistence)
9. [API contracts](#9-api-contracts)
10. [Native integration](#10-native-integration)
11. [Privacy, security and egress](#11-privacy-security-and-egress)
12. [Design and accessibility](#12-design-and-accessibility)
13. [Evaluation protocol and findings](#13-evaluation-protocol-and-findings)
14. [Build, test and release](#14-build-test-and-release)
15. [Requirements traceability](#15-requirements-traceability)
16. [Dated checks](#16-dated-checks)
17. [Limits and open items](#17-limits-and-open-items)
18. [Extension rules](#18-extension-rules)

## 1. Scope and boundaries

**Users and jobs.** A learner/developer who wants to understand and measure a people counter; and a store analyst *in simulation* who places a
virtual line across a doorway, starts a run on a clip, and reads entries, exits and an estimated occupancy with freshness and uncertainty.

**In scope (this build).** Decode a bounded local clip; detect people (classical motion baseline, optional pretrained YOLOX-s); track them with a
short-lived IoU tracker; count oriented line crossings with hysteresis, a minimum track age and duplicate handling; store crossings as idempotent
events; serve versioned REST and SSE; a React dashboard (calibration, overview, history, evaluation); a measured evaluation against exact ground
truth; recovery after interruption.

**Out of scope, and why.**

| Not built | Reason |
| --- | --- |
| Live camera, webcam, RTSP | The spec says local sources first; a live source needs a permission flow, credential handling and SSRF controls that were not designed. Sources are *only* clips named in `samples/manifest.json`. |
| Login, roles, multi-user data | Single local operator on loopback. The app refuses any non-loopback bind because it has no login. |
| PostgreSQL, SSE/WebSocket auth, multi-camera | Needed only with multiple users or cameras (spec milestone 4 conditions). |
| Kafka / outbox (spec milestone 5, optional) | The spec says to add it only for a multi-consumer replay demonstration, behind its own ADR. Not done. |
| Real footage | No licensed real clips were obtained. All evidence is synthetic; see section 17. |
| Face, identity, demographic or per-person analytics | Excluded by the extension. Nothing in the code can do this. |

**Constraints.** Windows 11 verified; CPU only (no GPU was available or used); free/open-source dependencies only; no network access at run time
except the optional, explicit, hash-verified model download.

**Success.** A deterministic crossing engine proven by fixtures; an honest, reproducible error measurement; stale never shown as zero; exactly-once
replay of a recorded file; accessible, responsive UI; documentation that says what was and was not verified.

## 2. System overview

```mermaid
flowchart LR
  S[(samples/manifest.json + clips)] --> D[Bounded decode]
  D --> DET[Detector: motion or YOLOX]
  DET --> T[IoU tracker: ephemeral IDs]
  T --> C[Crossing engine: oriented line, hysteresis]
  C --> E[(SQLite: crossing_events)]
  E --> A[FastAPI: REST + SSE]
  A --> U[React dashboard]
  P[Annotated preview JPEG, in memory only] --> A
  C --> P
  G[Scripted ground truth] --> V[Evaluation: metrics, experiments, restart study]
  C --> V
  V --> R[(evaluation/results)]
  R --> A
```

Counts are computed in Python only; the React app never calculates a count. The preview is a picture of what the counter saw, held in memory.

```mermaid
sequenceDiagram
  participant U as Browser
  participant A as API (guarded)
  participant M as Session manager
  participant R as Runner thread
  participant DB as SQLite
  U->>A: POST /api/v1/sessions
  A->>DB: create session QUEUED
  A->>M: start (bounded concurrency)
  M->>DB: mark RUNNING
  M->>R: spawn worker
  loop each frame
    R->>R: decode, detect, track, count
    R->>DB: INSERT OR IGNORE event (stable ID)
    R->>DB: progress + health every 10 frames
  end
  U->>A: GET /sessions/{id}/stream (SSE)
  A->>DB: summary (counts derived from events)
  A-->>U: event: summary (until the run ends)
  R->>DB: COMPLETED / STOPPED / FAILED(code) / INTERRUPTED
```

The three diagrams in this document are parsed by Mermaid's own parser in `tests/unit/diagrams.test.ts` (Mermaid 12.2.0, dev dependency), with an invalid diagram as a negative control. **Parsing is not rendering:** no check here draws them in a browser.

## 3. Decisions (ADRs)

| # | Decision | Alternatives considered | Why | Cost / exit |
| --- | --- | --- | --- | --- |
| 1 | **Synthetic clips with scripted truth** | Public pedestrian datasets; self-recorded video | Truth is exact by construction, no consent, rights or privacy questions, fully reproducible. | Everything measured is about drawn figures. Real footage needs a licensed set and a new evaluation (section 17). |
| 2 | **Classical MOG2 motion detector is the working baseline** | Pretrained YOLOX as default | Measured: the pretrained model has low recall on drawn figures and is 40+ times slower on CPU (section 13). | Weak on stopped people and groups; those weaknesses are measured. The detector sits behind a protocol and can be swapped. |
| 3 | **Own small IoU tracker** (constant-velocity prediction, greedy assignment, optional distance gate) | ByteTrack / DeepSORT / ultralytics trackers | Teaches the mechanism; no licence (AGPL) or heavy dependency; deterministic. | Weaker under occlusion (54 ID switches on the crowd scene). |
| 4 | **Crossing = foot point passes from one *stable* side to the other, held pending until the track is 4 frames old** | Centre point; crossing on first touch | Foot point matches where the floor line is; the band stops jitter; the age gate stops one-frame ghosts. Sweeps in section 13. | A real crossing can be late or lost if the track is young or briefly lost. |
| 5 | **Duplicate-crossing suppression is off by default** | On at 12% of frame height | Measured to raise misses (it suppresses real side-by-side crossings). | A split track can double count. Available as a setting. |
| 6 | **SQLite, one process, threads** | PostgreSQL, a queue | Local single-user tool; durable, constraints, migrations. | No multi-writer scale. |
| 7 | **FastAPI + React/TypeScript + Vite** | Streamlit; server-rendered pages | Matches the spec stack; typed contract; accessible custom controls. | Two toolchains. |
| 8 | **SSE for live counts, derived from the database** | WebSocket | One-way data; reconnects natively; no message auth surface; the stream is a function of stored state so it cannot disagree with the counts. | Up to half a second of delay. |
| 9 | **Resume a recorded file by replaying from frame 0** with deterministic pipeline and idempotent event IDs | Rewind a short window before the checkpoint | **Measured** (section 13): replay was exact at 90 of 90 interruption points; the short rewind was exact at 59 of 90 (83 double counts, 45 lost). | Resume cost grows with clip length (bounded by the 20,000-frame cap). Not possible for a live camera. |
| 10 | **Loopback only, no login, request guard** (Host allowlist, Origin and Fetch-Metadata checks, JSON-only writes, body bound) | Add a login | Single local user; a hostile web page in the same browser is the real threat. | Not safe to expose to a network; refused at startup. |
| 11 | **All authored UI text in `public/retail-footfall.model.json`** through one validated adapter | Inline strings | Required by AGENTS section 12; tests prove no key is missing and every API error code has wording. | Only English ships; the adapter and validator support more locales. |
| 12 | **No Kafka** | Outbox + `vision.crossing.v1` | Optional milestone; not justified without independent consumers. | Add later behind its own ADR; events already have stable IDs and versions. |
| 13 | **A sealed scene set, tied to the counting code by hash** | Keep calling the held-out scenes a test set; a separate repository | The held-out scenes were visible during development, so they could not be called a test. Six new scenes were written after the code was frozen; `results.json` records SHA-256 of the six counting source files, and they were run once. | The author wrote them and knew the weaknesses, and they share one renderer, so "sealed" means *no tuning after seeing the result*, not independence. A scene used to change a setting stops being sealed. |
| 14 | **Backup with SQLite's online backup API, verified before it is trusted** | Copy the `.db`, `-wal` and `-shm` files; `VACUUM INTO` | A file copy of a live WAL database can be torn; the backup API yields a consistent snapshot while the app writes. A copy is accepted only after integrity, foreign-key, table and schema checks (section 8). | On demand, not scheduled; not encrypted. |

## 4. Source ownership

| Path | Owns | Must not contain |
| --- | --- | --- |
| `backend/src/footfall/domain/` | Oriented-line geometry, crossing state machine, occupancy | OpenCV, HTTP, SQL |
| `.../vision/` | Bounded decode, detector protocol, motion and YOLOX detectors, IoU tracker | Counting rules |
| `.../synthetic/` | Scenes, renderer, exact ground truth, sample generator | Anything used at run time by the API |
| `.../service/` | Pipeline, runner thread, session manager, session use-cases, source config | HTTP details |
| `.../store/` | All SQL, migrations, repository, row types | Business rules |
| `.../api/` | Routes, request/response mapping, guard, error shape | Counting or SQL |
| `.../evaluation/` | Metrics, experiment runner, restart study, report | Imports from `api/` |
| `src/api/` | The only place the browser talks HTTP; zod-validates every reply | UI |
| `src/features/*` | One screen each; `src/components` shared pieces; `src/lib` hooks and pure helpers | Counting |
| `public/retail-footfall.model.json` | All authored text | Secrets, markup, code |
| `tools/` | Model fetch, secret scan, check runner | Application code |

Dependency direction: `api → service → (domain, vision, store)`; `evaluation → (domain, vision, service)`; nothing imports `api`.

## 5. Platform adapters

Web only. The one adapter is the **source adapter**: a `Catalog` of manifest-listed clips, each verified against its SHA-256 before use, opened
through `vision/decode.py`. Camera, file-upload and RTSP adapters: **N/A (not built)**.

## 6. Screens and navigation

Tabs in one page, with focus moved to the new section heading on change and a skip link. States designed for each: empty, loading, error with retry,
no data, stale, unknown, finished, failed, interrupted, degraded, invalid, conflict.

| Screen | Job | Key states |
| --- | --- | --- |
| Overview | Pick a source and run, start a run, read counts and freshness, see the annotated picture and the latest crossings, delete a finished run after a confirmation | no source, no data (dashes, not zero), live, stale, unknown, finished, failed, interrupted + resume, degraded, impossible (negative) estimate |
| Calibration | Place the doorway line: drag, arrow keys, or numeric fields; choose the inside; save a versioned source | create, edit with `If-Match`, conflict (412) with reload, invalid line |
| History | Entries and exits over time as a chart and a table of the same numbers; CSV export; manual corrections with a reason | empty, error, loading |
| Evaluation | A finished run against its ground truth; the saved experiment results with their environment | no run, not finished, no truth, no results |
| Privacy and limits | What is stored, what is not, what the numbers can claim | none |

## 7. Flows: failure, cancel, retry, recovery

Session state machine (`store/repo.py` enforces transitions):

```mermaid
stateDiagram-v2
  [*] --> QUEUED
  QUEUED --> RUNNING: start
  RUNNING --> COMPLETED: last frame
  RUNNING --> STOPPED: user stop
  RUNNING --> FAILED: error code
  RUNNING --> INTERRUPTED: shutdown or crash
  INTERRUPTED --> RUNNING: resume (replay from frame 0)
  QUEUED --> STOPPED: stop before start
```

| Situation | Behaviour | Evidence |
| --- | --- | --- |
| Missing, modified, undecodable clip | `FAILED` with a stable code (`source_unavailable`, `sample_modified`, `invalid_media`); health `FAILED`; counts stay at what was stored, shown as unknown | `test_runner.py` |
| Model not installed | Refused at session creation (409); a run that still reaches it fails with `model_unavailable` and counts nothing | `test_runner.py`, `test_api_sessions.py` |
| Camera covered / lighting jump | Frames reported as *unusable*, not fed to the tracker; summary `degraded`, never "empty doorway" | `test_motion.py`, `test_pipeline.py`, e2e |
| Stop | Cooperative; idempotent; frames already counted are kept | `test_runner.py`, `test_api_sessions.py` |
| Shutdown or crash | `INTERRUPTED` (a leftover `RUNNING` row is converted at startup) | `test_runner.py` |
| Resume | Replays from frame 0; stored events are ignored on re-insert; final events equal an uninterrupted run | `test_runner.py` (event-for-event), restart study |
| Event history full | Run fails with `event_limit`; what was stored stays | `test_runner.py` |
| Too many running sessions | 429 `limit_reached` | `test_api_sessions.py` |
| Stream drops | Browser retries; after three failures it polls and says so | `hooks.test.tsx` |
| Retry of a failed request | The UI offers a retry; writes are not auto-retried | `screens.test.tsx` |

## 8. Domain and persistence

**Definitions.**

* `entered` / `exited`: one qualified track's foot point moves from a *stable* side of the oriented line to the other (beyond a hysteresis band) once
  the track is at least 4 processed frames old. Standing on the line, jitter, backing off and walking round the end of the door do not count.
* `occupancy estimate = initial + entered - exited + manual corrections`. It is an estimate. A negative value is **kept and flagged**, never clamped.
* `freshness` is decided by the server, and the page may only lower it: a `live` claim that has not been refreshed for
  6 s (the server sends one at least every half second while frames are processed) is shown as `stale`, with the
  reason, because the page has lost the app or the connection (`src/lib/useSummary.ts`, scenario OV-10).
* `freshness`: `live` (running, a frame within 5 s, worker alive), `stale` (running but not), `final` (completed or stopped), `unknown` (queued, failed,
  interrupted, or running with no frame yet). `hasData` is false until a frame was processed, and the UI shows dashes, not zeros.
* The summary reports the last *frame* time and the last *crossing* time separately. Event time is the session start plus media time (UTC).
* One line change makes a new source *version*; a session keeps the configuration it started with.

**Schema** (`store/migrations/001_init.sql`, version 1, forward-only, refuses a newer database):

| Table | Purpose / key constraints |
| --- | --- |
| `sources` | Clip binding and versioned configuration; `config_version >= 1`; retention 1 to 3650 days |
| `count_sessions` | Status check constraint; config snapshot; progress and stats |
| `crossing_events` | `UNIQUE(session_id, frame_index, track_ephemeral_id, direction)`; event ID is a UUIDv5 of that identity, so replay cannot add a second row |
| `occupancy_adjustments` | Non-zero amount within +/-1000, reason required, actor |
| `processing_health` | Per-source last frame time, last error code, status |
| `audit_log` | Append-only record of source and session actions and corrections |

Cascades delete a source's sessions and events. Retention: ended sessions are deleted after 30 days (configurable), or by the operator: a run from the Overview page and a source from the Calibration page, each after a confirmation (the API refuses a source that still has a running session with 409); ephemeral track IDs are set to
NULL for ended sessions after 24 hours; raw frames are never stored.

**Backup and restore** (`store/backup.py`, `python -m footfall.store.backup backup|restore|verify`). A backup uses SQLite's online backup API, so it is a consistent snapshot while the app is writing (WAL readers do not block the writer). A file is trusted only after it has been opened read-only and passed `integrity_check`, `foreign_key_check`, the expected tables and a schema version no newer than the build. Output is written beside its destination and renamed into place, so an interrupted run never replaces a good file with half of one; a replaced file is kept as `<name>.previous`. Restore needs the app stopped, refuses a target that still has unmerged write-ahead-log data, never touches the backup, and does not migrate (the app brings an older backup forward at start). Objectives: backup is on demand, not scheduled; recovery point is the moment of the backup; recovery time is a file copy. Backups are not encrypted, so keep them where the data directory would be kept. Evidence: `test_backup.py` (isolated restore reproduces counts, adjustments and event IDs; damaged, truncated, orphaned, foreign and newer-schema files are refused; a backup during concurrent writes is consistent).

## 9. API contracts

Base `/api/v1`. JSON requests must be `application/json`; bodies are bounded at 64 KiB; lists are paginated with an opaque cursor and `limit <= 500`
(`<= 200` for sources and sessions). Errors always have the shape `{"error": {"code", "message", "correlationId"}}`; messages never echo input, paths
or traces. The OpenAPI document is served at `/api/v1/openapi.json`; the interactive docs pages (which load external scripts) are not served.

| Method and path | Success | Notable errors |
| --- | --- | --- |
| `GET /health/live`, `/health/ready` | 200 | ready: 503 if the database fails |
| `GET /catalog`, `/catalog/{sampleId}/frame.jpg?index=` | 200 | 404 out of range or not generated |
| `POST /sources`, `GET /sources`, `GET /sources/{id}` | 201 (+ `ETag`, `Location`), 200 | 422 invalid line, name, clip or time zone; 429 too many sources |
| `PATCH /sources/{id}/line` (`If-Match`) | 200 (+ new `ETag`, `newSessionRequired`) | 428 missing, 412 stale, 400 malformed, 422 invalid |
| `DELETE /sources/{id}` | 204 | 409 while a run is live |
| `POST /sessions` | 202 (+ `Location`) | 404 source, 409 model missing, 422 bad detector/stride/speed, 429 limit |
| `GET /sessions`, `GET /sessions/{id}` | 200 | 404 |
| `POST /sessions/{id}/stop`, `/resume`; `DELETE /sessions/{id}` | 200, 202, 204 | 409 wrong state |
| `GET /sessions/{id}/summary` | `entered, exited, occupancyEstimate, inconsistentEstimate, estimated, freshness, hasData, asOf, lastFrameAt, lastEventAt, lastEventMediaSeconds, mediaSeconds, degraded, unusableFrames, modelVersion, configVersion, errorCode` | 404 |
| `GET /sessions/{id}/events` | Paginated crossings (**no track IDs**): `eventId, direction, occurredAt, mediaSeconds, frameIndex, confidence, algorithmVersion` | 400 bad cursor |

**Two clocks.** `lastFrameAt` is when this computer processed the last frame (freshness). `occurredAt` and `lastEventAt`
are the run start plus the crossing's position in the clip, so for a run played faster than real time they lie in the
future. `mediaSeconds` and `lastEventMediaSeconds` give that position directly; the UI shows crossings by them (time
into the clip), as History always did. Added 2026-11-17 after QA found crossings shown "after" the last frame.
| `GET /sessions/{id}/timeline?bucketSeconds=` | Buckets | 422 more than 500 buckets |
| `GET /sessions/{id}/stream` | `text/event-stream` of summaries, heartbeat 15 s | 429 more than 8 streams per session or 32 in total |
| `GET /sessions/{id}/preview.jpg` | Latest annotated frame, `no-store` | 404 none yet |
| `GET /sessions/{id}/export.csv` | Per-minute counts: `source,bucket_start_utc,bucket_seconds,entered,exited,net`; formula-safe cells | |
| `POST/GET /sessions/{id}/adjustments` | 201 / 200 | 422 zero, out of range or no reason |
| `GET /sessions/{id}/evaluation` | Truth comparison with a per-crossing outcome | 409 until the run has ended |
| `GET /evaluation/results` | The saved experiment results | 404 `not_available`, 500 unreadable |

Differences from the spec text: sources are created only from catalog clips (`kind` is always `sample`); the summary is a superset of the spec's fields.

## 10. Native integration

**N/A.** No native, mobile or desktop packaging.

## 11. Privacy, security and egress

**Assets.** Counts, configuration, the local database file; sample clips (synthetic); optional model weights.
**Actors.** The local operator; a hostile web page open in the operator's browser; a malformed or tampered video file.
**Trust boundaries.** Browser to loopback API; API to filesystem; decoder (OpenCV with bundled FFmpeg) to a video file.

| Abuse case | Control | Negative test |
| --- | --- | --- |
| Another site posts to `127.0.0.1` (CSRF) or reads data | Origin allowlist, `Sec-Fetch-Site` check, JSON-only writes | `test_api_security.py`, e2e |
| DNS rebinding | Host header allowlist (`127.0.0.1:<port>`, `localhost:<port>`) | `test_a_foreign_host_header_is_refused` |
| Oversized or malformed requests | 64 KiB bound enforced on streamed bytes; malformed `Content-Length` is a 400 | `test_robustness.py` |
| Malicious or corrupt video | Only manifest-listed local files, extension and container signature allowlist, SHA-256 verified, limits on bytes, dimensions, frames, duration and frame rate enforced on the frames actually read | `test_decode.py`, `test_runner.py` |
| Traversal through a sample name or manifest entry | Names must match a pattern and resolve inside the samples folder; entries that do not are ignored | `test_settings_catalog.py` |
| Resource exhaustion | Bounded concurrent runs, sessions, sources, events per run, streams, page sizes, bucket counts | API and runner tests |
| Spreadsheet formula in an exported name | Cells starting `= + - @` tab or CR get a leading quote | `test_api_sessions.py` |
| Information leak in errors and logs | One error shape; 500s carry only a correlation ID; log formatter emits an allowlist of fields and the exception type only | `test_robustness.py` |
| Clickjacking, content sniffing, external loads | CSP (`default-src 'self'`, `frame-ancestors 'none'`), `nosniff`, `no-referrer`, `Permissions-Policy` | `test_api_security.py`, e2e (the CSP also blocked an injected style tag in a browser test) |
| Exposing the app to a network | Non-loopback host refused at startup | `test_settings_catalog.py` |

Security headers are on **every** response including 500s (a defect found and fixed: Starlette's outer error layer had sent 500s without them).

**Role / resource / action.** One local operator may do every action; every other origin or host is denied by the guard. UI visibility, CORS and
role selectors are not used as authorisation. Multi-user authorisation: **N/A**.

**Data register (egress).**

| Data | Destination | Purpose | Trigger / consent | Retention | Control |
| --- | --- | --- | --- | --- | --- |
| Counts, crossing times, line configuration | Local SQLite file | The product | Starting a run | 30 days after a run ends (configurable) | Delete a run (Overview) or a source and its runs (Calibration) in the UI, each confirmed, or by API; startup purge |
| A copy of that file (a backup) | A file path the operator chooses, local | Recovery | Running `python -m footfall.store.backup backup` | Until the operator deletes it; **not covered by the purge**, so it keeps deleted runs | Operator's; not encrypted; keep it where the data directory is kept |
| Ephemeral track numbers | Same file | De-duplicating replayed events | Automatic | Nulled after 24 h for ended runs | Never in the API, the UI or exports |
| Video frames | None stored; one annotated JPEG per run kept in memory | The live picture | Automatic | Until the process exits (32 runs at most) | Not written to disk |
| Model weights (35.9 MB) | Downloaded from huggingface.co once | Optional detector | Only if you run `tools/fetch_model.py` | The file in `models/` (not in Git) | Size bound, host pin, SHA-256 verified or discarded |
| Everything else | **None.** No telemetry, no fonts or scripts from a CDN, no analytics | | | | CSP `connect-src 'self'` |

**Secrets.** None are used. A scanner (`tools/scan_secrets.py`) checks the tree for key and token patterns and personal paths, and is proven by synthetic
positive and negative controls (section 16).

**Dataset register (CV extension section 3).**

| Item | Value |
| --- | --- |
| Source and owner | Generated by this repository (`footfall.synthetic`), seeds recorded in `samples/manifest.json` |
| Licence / training permission | Created by this project; no third-party rights. Not used for training |
| Capture consent, subjects | None needed: drawn, faceless figures, no real people |
| Sensitive attributes | None |
| Annotation format | `generated-from-script` truth JSON: per-frame boxes, visibility and actor, plus exact crossing events |
| Scenes | 9: `clear_single`, `loiter_backtrack` (tuning); `crowd_occlusion`, `low_light`, `empty_lighting`, `fast_low_fps`, `obstruction`, `low_res_blur`, `clip_boundary` (held-out) |
| Retention / deletion | Clips are regenerated on demand and not committed; truth files and the manifest are committed |
| Bias and domain risk | Uniform drawn figures, flat lighting, one doorway geometry: results do not transfer to real footage |

**Model cards.**

*Motion detector* (`vision/motion.py`). Task: person-sized foreground blobs. Method: MOG2 background subtraction (explicit learning rate,
background ratio 0.5), close-then-open morphology with a tall kernel, blob area and height filters; a dark or globally changed frame is *unusable*.
Not a learned model, no training data. Known failures (measured or pinned by tests): a person who stops is absorbed after roughly 0.7 times the history length (about 17 seconds at 12 fps with the default history of 300) and
leaves a ghost when they move on; overlapping people merge; a person already in view in the first frames becomes background.

*YOLOX-s* (`vision/yolox.py`). The `object_detection_yolox_2022nov.onnx` weights from the OpenCV Zoo (Apache-2.0), 35,858,002 bytes, SHA-256
`c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063`, run with `cv2.dnn` on CPU, 640 px letterbox, BGR input, score threshold 0.3, NMS 0.45.
Pretrained, **not fine-tuned**, an ONNX data file (no pickle). Measured on these clips: recall 0% to 81% depending on the scene (section 13).

## 12. Design and accessibility

**Users and devices.** An analyst at a desk or a phone; keyboard and pointer; light and dark schemes. **Tone.** Plain and sober; every number is called
an estimate where it is one.

**Design discovery was not performed.** AGENTS section 10 asks for three current product references and a comparison of two visual directions. No
browsing was done for this build, so the layout is a labelled assumption: a dense operations dashboard using semantic tokens (`src/styles/tokens.css`),
a 44 px minimum target size, system fonts (no downloads), shapes and words (never colour alone) for status.

**Checked in a real browser (Microsoft Edge 157, emulated viewports and schemes):** 5 sections at 320, 390, 768 and 1440 px with no sideways scroll;
axe-core 4.14 (tags wcag2a, wcag2aa, wcag21a, wcag21aa, wcag22aa) with no violations at those widths and in dark mode; 200% text size with no sideways
scroll; keyboard-only line editing; focus moved to each new section heading; a focusable, named scroll region for wide tables; a pause control for the
auto-updating picture. Defects the checks found and that were fixed: the page was 88 px too wide at 320 px (long `<select>` text and a fieldset's
`min-content` width), scrollable tables were not keyboard reachable, a numeric field could not be cleared and retyped, the run list kept saying
"Running" for a finished run, and a KPI tile wrapped a sentence.

**Not checked:** any screen reader (NVDA, VoiceOver, TalkBack), a physical phone or tablet, high-contrast mode, multi-monitor DPI, reduced motion beyond
the absence of animation, and WCAG success criteria that need human judgement. **No conformance claim is made.**

## 13. Evaluation protocol and findings

**Protocol.** Truth is read from the scene script, not from the counter. A counted crossing matches a true one when the direction is the same and the
frame is within 1.5 s, one to one. Reported: missed, false and wrong-direction counts; net count error `|counted - true|` per direction (a miss and a
false count in the same direction cancel, so misses and false counts are also listed separately); percentage error only when the true count is above
zero; occupancy drift against truth sampled every 5 s (the clips are about 50 s, so "per minute" is not meaningful); detector precision and recall at
IoU 0.5 over people at least half visible; ID switches and fragments; p50/p95 time per frame. **Latency covers detect + track + count, not decoding or
drawing the preview.** Parameters were chosen on the two *tuning* scenes. The seven *held-out* scenes were visible while the detector was being built (two
detector fixes were found on small synthetic scenes and one by inspecting a tuning scene), so that split is a reporting discipline, not a sealed test.

**The sealed scenes.** Six further scenes (`rush_hour`, `side_by_side`, `slow_walkers`, `far_small`, `lighting_flicker`, `mixed_noise`; seeds 1101 to 1606)
were written after the counting code was frozen. `results.json` records the SHA-256 of the six counting source files (`countingSources`); they were
compared with the hashes taken before the sealed scenes were first evaluated and were equal. The scenes were evaluated once. No setting, threshold or
detector has been changed since, and none will be on the strength of these numbers: a scene that is used to change a setting is no longer sealed. The
author wrote them knowing the weak points, and they come from the same renderer, so "sealed" means *not tuned on*, not *independent*.

**Environment** (recorded in `results.json`): Windows 11 (10.0.26300), AMD Ryzen 7 7840HS class CPU (16 logical cores), 33.5 GB, **no GPU used**,
Python 3.13.15, OpenCV 4.14.0, NumPy 2.5.4; full run 2026-11-18T02:37Z (evening of 2026-11-17 local; the first nine scenes were first measured at
2026-11-12T02:21Z); code revision "no commits, uncommitted". Nothing else was run while the suite ran (file edits and log reads only). Full tables:
`evaluation/results/results.md` (generated from the JSON).

**Findings.** Findings 1 to 7 are over the 9 tuning and held-out scenes. Re-running the whole suite on 2026-11-17 with the same code reproduced every
count on those nine scenes exactly (only latency and memory differ). Findings 8 to 10 use the 6 sealed scenes. All scenes are synthetic; "net error"
is as defined above.

1. *Baseline.* Tuning scenes: 0 errors in 14 true crossings (so they cannot tell settings apart: nearly every sweep also scores 0 there). Held-out
   scenes: net error 7 in 54, made of 2 missed and 5 false counts: 4 false counts in the crowd scene (14/14 counted for 12/12 true; 54 ID switches, 144
   fragments, detector recall 64%), 1 false exit in low light, 1 crossing missed under the covered camera (36 frames reported as unusable), and 1 missed
   entry on the clip whose first frame already contained a person (detector precision 37%: a background ghost).
2. *Which point crosses.* Foot point: 7 net error, 2 missed, 5 false. Centre point: 5 net error but 7 missed, 4 false. The centre looks better on the net
   figure only because misses and false counts cancel; it misses more than three times as many crossings.
3. *Hysteresis.* No band: 6 errors on the tuning scenes and 11 false counts on the held-out ones. A band of 2 to 4% of the frame height cuts the held-out false counts from 11 to 5 and brings the tuning scenes to 0 errors. A
   minimum track age of 8 frames adds misses (5 vs 2).
4. *Tracker settings.* On the held-out scenes the best setting (IoU 0.1, no distance gate) scored 4 net error vs 7 for the default, but choosing it from
   these numbers would be tuning on the held-out scenes, so the default was **not** changed. Duplicate suppression raised the held-out misses in all six settings it
   was tried with (for example from 2 to 7).
5. *Cost.* Skipping every second frame: 10 missed crossings (0 false) vs 2; every third: 16. Halving the resolution: 7 net error, no latency problem to
   solve (the motion detector already runs at about 4 ms per frame, roughly 17 times faster than a 12 fps clip).
6. *Pretrained detector.* Recall 0% to 81% (18% and 7% on the two easiest scenes), precision 93% to 100% when it fires, 37 net error on the held-out
   scenes vs 10 for the motion detector on the same frames, and about 160 ms per frame vs 1.5 to 4.2 ms. It does better on the dim, noisy and
   low-resolution scenes (62%, 81% recall) than on clean ones. This is a **domain gap on drawn figures**, not a statement about YOLOX on real video.
7. *Restart* (all 15 scenes). Replay from the start: identical at 90 of 90 interruption points. Rewinding a short window: identical at 59 of 90, with 83
   crossings counted twice and 45 lost, because the background model restarts too and people already in view become background.
8. *The sealed scenes: the held-out figure was too optimistic.* With the default settings the sealed scenes score net error **30 in 57** true crossings
   (8 missed, 22 false) against 7 in 54 on the held-out scenes. Four scenes were fine: `rush_hour` 16 of 16 counted exactly, `slow_walkers` 5 of 5,
   `far_small` 8 of 8, and `lighting_flicker` one false exit. Two failed badly. `mixed_noise` (sensor noise and blur, 480x270): 15 entries and 12 exits
   counted for 3 and 3 true, 21 false counts, detector precision 16%: the background model reads noise as movement. `side_by_side` (two people walking
   together each way): 4 and 4 counted for 8 and 8, detector recall 37%: two bodies merge into one blob, so one person is counted for two. A figure measured on scenes
   the builder has seen is a lower bound on the error.
9. *What the sealed scenes say about settings (read, not acted on).* Halving the resolution scored 9 in 57 on the sealed scenes (1 false count) against 30,
   because it smooths out the noise, while on the held-out scenes it was neutral (7 in 54, as the default). An IoU threshold of 0.3 scored 12 in 57 on the
   sealed scenes but 13 in 54 on the held-out ones, which is worse than the default there. These are hypotheses for a new
   iteration with a **new** sealed set; the defaults were **not** changed.
10. *Pretrained against classical, sealed.* On the same every-second frames the pretrained detector scored net error 42 and the motion detector 26 over the
   sealed scenes; recall was 8% to 68% (16%, 8%, 24%, 46%, 26%, 68%). It wins only on `mixed_noise` (1 error against 18, recall 68% against 46%, precision
   99% against 7%), where the classical detector is unusable. Across all 15 scenes the classical detector counts at least as well on 14 and worse on one:
   ADR 2 stands, but not under heavy sensor noise.

**Failures studied and what changed** (also in `docs/learning.md`): a ground shadow became its own person (minimum blob height); a low-contrast leg
split off its body (close the mask before opening it); a stopped person vanished in three frames (fixed learning rate, lower background ratio); the
"IN" arrow in the preview pointed outward (`inward_normal()` with a test); security headers were missing on 500 responses; the experiment wording said
"missed plus extra" for a net metric.

### November 27 detector revision

The motion detector now smooths the image with a 3 × 3 Gaussian filter before MOG2. The filter reduces high-frequency grain before it becomes foreground, where closing can connect isolated pixels into a large contour. Joined contours qualify for a split when the mask before closing shows two separated, supported upper silhouettes. Both halves still travel through IoU assignment and the same foot-point crossing rules. Saved `motion-mog2-v1` runs replay with their original detector. New motion sessions save `motion-mog2-v2`; event rows carry their algorithm version. Four encoded regressions exercise the two counts and replay against both persisted versions. [Detector](../backend/src/footfall/vision/motion.py) · [Regression tests](../backend/tests/test_motion_revision.py)

| Development fixture | Truth In/Out | Original In/Out | Revised In/Out | False original → revised | Missed original → revised |
| --- | --- | --- | --- | --- | --- |
| Vacant noisy threshold | 0/0 | 7/11 | 0/0 | 18 → 0 | 0 → 0 |
| Two adjacent entries | 2/0 | 1/0 | 2/0 | 0 → 0 | 1 → 0 |

- **Empty doorway.** Frame 10 was the first wrong detection. It produced one full-frame box after closing, with no confirmed track or event. For the first false crossing, the tracker associated separate noise blobs as track 18. Its signed foot-point distance changed from −86.6 px at frame 99 to +35.1 px at frame 100. The engine held the transition for age qualification, then emitted an IN at frame 101 dated to frame 100. After denoising those frames produced no boxes.
- **Paired walkers.** One box persisted from frame 23 as actor 2 entered at the edge. By frame 26 both scripted bodies were more than half visible and the legacy detector still reported one contour, yielding one track at the line. It emitted one IN at frame 51 and no second event. The revised mask yields two boxes from frame 26 and two confirmed tracks from frame 27. The revised counter emitted IN at frames 49 and 55 for the scripted crossings at 50 and 52.
- **Single-walker regression.** An initial 5 × 5 blur created a short, detached lower-body box on `clear_single`. The new track emitted an extra IN at frame 50 after the true track counted at frame 46. Reducing the blur to 3 × 3 kept the two new development cases correct and restored 5 IN and 4 OUT on the original development clip. The final revision was frozen at 13:16 CST before authoring the six final sealed scenes. The initial candidate's freeze, detector source, and first sealed results are retained. [Initial candidate evidence](../evaluation/revision-2/sealed.json) · [Final freeze](../evaluation/revision-2/final/freeze.json)

Both detectors received identical decoded frames at native resolution and 8–14 fps, with the default counter settings. The final set had 17 true crossings. Net directional count error was **44 → 2**, false crossings **41 → 0**, missed crossings **5 → 2**, and wrong directions **0 → 0**. The truth and sample SHA-256 hashes, settings, runtime and detector metrics are in the generated JSON. [Final development evidence](../evaluation/revision-2/final/development.json) · [Final sealed evidence](../evaluation/revision-2/final/sealed.json)

| Fresh sealed scene | Truth In/Out | Original In/Out | Revised In/Out | False original → revised | Missed original → revised |
| --- | --- | --- | --- | --- | --- |
| Vacant doorway with grain | 0/0 | 10/8 | 0/0 | 18 → 0 | 0 → 0 |
| Walkers under grain | 2/2 | 14/12 | 2/2 | 23 → 0 | 1 → 0 |
| Three nearby pairs | 4/2 | 2/2 | 4/2 | 0 → 0 | 2 → 0 |
| Almost fully overlapping exits | 0/2 | 0/1 | 0/1 | 0 → 0 | 1 → 1 |
| Covered camera | 1/1 | 0/1 | 0/1 | 0 → 0 | 1 → 1 |
| Distant low-rate walkers | 2/1 | 2/1 | 2/1 | 0 → 0 | 0 → 0 |

Near alignment can hide the second upper silhouette. If the camera is covered at a crossing, the app reports unusable frames and the crossing can be lost. The paired test still showed one person of transient occupancy drift. The six final scenes share the synthetic renderer with the development fixtures. Human-labeled footage is still required to assess performance on a real doorway. The November 18 report and its **30/57** measurement remain available with their original hashes. [November 18 archive](../evaluation/results/results.md)

To reproduce the recorded final evaluation with the frozen implementation, use new output filenames. To test a future detector change, use development data followed by a new freeze and fresh scenes.

```powershell
npm.cmd run evaluate -- --split dev --clips .tmp/repro-dev --out .tmp/repro-dev.json
npm.cmd run evaluate -- --split sealed --freeze evaluation/revision-2/final/freeze.json --clips .tmp/repro-sealed --out .tmp/repro-sealed.json
```

## 14. Build, test and release

Commands are in the README. Backend `pyproject.toml` and `requirements.lock.txt` pin Python dependencies; `package-lock.json` pins JavaScript.
`.github/workflows/ci.yml` runs frozen installs, lint, types, tests with coverage, build, sample generation and a production dependency audit with
least-privilege permissions and SHA-pinned actions (SHAs looked up from GitHub's API on 2026-11-12). **The workflow has never run: there is no remote.**
End-to-end tests need Edge and run locally. **No release, package, signature or deployment exists**, and none was authorised. AGENTS section 18
(installable-app delivery) does not apply: this is a local web app run from source.

Toolchain notes: Node 22.13.1 is older than `jsdom` 31 requires, so `jsdom` is pinned to 29.1.1. ESLint 9 is reported deprecated by npm; a major
upgrade was not in scope. On 2026-11-17 `npm audit` (all dependencies) reports 14 advisories (6 moderate, 8 high), all in dev tooling: a `picomatch`
regular-expression denial of service reached through `vite`, `vitest` and `tinyglobby`, and a `minimatch` denial of service reached through `typescript-eslint`.
They need attacker-chosen glob patterns, and these tools only read this repository's own files (the Vite dev server listens on loopback). The same 14 appear in
a scratch copy of the lockfile with Mermaid removed, so Mermaid adds none. Production dependencies report 0. `npm audit fix` itself crashed (an npm
error), and the fixes mean raising pinned direct dev dependencies (`vite`, `vitest`, `typescript-eslint`), which was not in this slice. **Accepted for now, open.**
Mermaid 12.2.0 (published 2026-10-13) is a dev dependency used only to parse the diagrams in this repository's documentation.

## 15. Requirements traceability

| Spec requirement (`CV-01_FOOTFALL.md`) | Status | Evidence |
| --- | --- | --- |
| Business definitions: entered, exited, occupancy, freshness, per-camera, manual correction | verified | Section 8; `test_crossing.py`, `test_occupancy.py`, `test_freshness.py`, `test_api_sessions.py` |
| Negative raw occupancy raises an alert, not a clamp | verified | `test_occupancy.py`, API test, `components.test.tsx`; mutation check |
| Deterministic crossing fixtures (stationary on line, re-entry, loop-back, clip boundary, ID switch, split/merge, dropped/duplicate/out-of-order frames, reversed direction) | verified | `test_crossing.py` (39 cases) |
| Source, detector, tracker, engine, event writer, API, React contracts and failure modes | verified | Sections 4, 7, 9 |
| Camera config: normalized validated line, versioned, new epoch on change | verified | `test_api_sources.py`, `calibration.test.tsx`, e2e |
| Versioned REST/SSE contracts and listed error statuses | verified | Section 9; contract tests |
| Data minimisation: short-TTL track IDs, no raw frames | verified | Section 11; `test_store.py` (purge) |
| UX: overview, video lab, calibration, evaluation, history | verified in Edge; manual screen reader not done | Section 12, e2e |
| UX states (empty, loading, invalid, offline, stale, reconnecting, slow, model unavailable, paused, complete, needs calibration) | partial | Most covered; "inference slow" and "permission denied" have no dedicated state (no camera permission exists) |
| `public/retail-footfall.model.json`, locale parity, accessibility labels | verified for one locale | `content.test.ts`, `keys.test.ts`; only English ships |
| Evaluation: at least 3 varied human-labeled scenes | partial | 15 scenes (2 tuning, 7 held-out, 6 sealed), but **synthetic and script-labeled**, not human-labeled real footage |
| Metrics: entry/exit abs error, % error when denominator > 0, occupancy drift, detector precision/recall, ID switches, p50/p95 | verified, with the 5 s sampling noted | `results.json` |
| Experiments 1 to 5 (classical vs pretrained, centre vs foot, tracker/hysteresis, CPU vs GPU and resolution/skip, restart/replay) | 4 verified; GPU **not run** (no GPU) | Section 13 |
| Source hash, config, annotations, command, hardware saved | verified | Manifest hash, `results.json` environment |
| M0 design | verified | Sections 1 to 3, 11 |
| M1 deterministic engine | verified | |
| M2 recorded-video pipeline and evaluation | verified on synthetic clips | |
| M3 API, persistence, React, safe export | verified | |
| M4 reliability: source state, correction, concurrency, migrations | verified, including backup and an isolated restore; auth N/A | Section 8; `test_backup.py` |
| M5 optional Kafka | not built (optional) | ADR 12 |
| M6 portfolio: screenshots, results, failures, walkthrough, GitHub docs | screenshots, results, failures, docs done; **narrated walkthrough not produced**; nothing published | `docs/screenshots/` |
| Exit: stale is not zero; duplicate and restart tested; API contracts; manual UI/keyboard check; CI evidence | stale, restart, contracts, automated keyboard check verified; **manual screen-reader check and hosted CI evidence missing** | |
| Extension: learning checkpoints and developer review gate | **open** | `docs/learning.md` (all `PENDING`) |

## 16. Dated checks

### 2026-11-27 owner handoff

CV-01 remains **ready for local review**. The detector revision addressed the two development failures, and the six fresh sealed scenes measured 41 → 0 false crossings and 5 → 2 misses across 17 true crossings. The original November 18 evidence was hash-checked against its pre-edit bytes. The checkout was an uncommitted local `main` without a remote. [Evaluation protocol and failure trace](#november-27-detector-revision)

| Capability | Acceptance and evidence | Status |
| --- | --- | --- |
| Development fixtures | Empty noisy threshold gives 0 IN / 0 OUT. Two adjacent walkers yield 2 IN / 0 OUT from distinct tracks. Encoded fixture tests also replay both persisted motion detector versions. | Passed |
| Build and tests | `npm.cmd run check` passed lint, types, frontend build, 409 Python tests and 189 web tests. `npm.cmd run samples` generated 15 clips with the original manifest hash. `npm.cmd run test:e2e` passed all 18 Edge tests on port 8765. | Passed |
| Built UI and crash recovery | Edge on port 8010 with an isolated SQLite database. After calibration and one entry, terminating the service made the page Stale in about 6–7 seconds while it showed the last received count. On restart the run reported Interrupted. Resume restored the preview and finished at 5 IN / 4 OUT. The first stored event ID survived and the final nine IDs were unique. | Verified |
| Manual adjustment and export | A −2 correction recorded a reason and local actor. Occupancy was −1 with an inconsistency warning. The downloaded aggregate CSV showed a single 60-second bucket with 5 IN, 4 OUT and net 1. | Verified |
| Screenshots | [Stale badge during outage](screenshots/recovery-stale.png), [finished run with signed correction](screenshots/recovery-corrected.png). | Captured in Edge |
| Field and portfolio checks | Three varied human-annotated clips, screen reader, physical devices, additional browsers, narrated recording and owner teach-back. | Pending |

The owner can use the local walkthrough to review the app and explain the detector trace before signing off. [Walkthrough and teach-back](learning.md#narrated-walkthrough)

Environment unless stated: Windows 11 10.0.26300, Python 3.13.15, Node 22.13.1, npm 10.9.2, Edge 157.0.4341.60, revision "no commits, uncommitted".
Dataset: the 15 synthetic clips (SHA-256s in `samples/manifest.json`).

| Requirement | Command | Date | Result | Measured output | Remaining risk |
| --- | --- | --- | --- | --- | --- |
| Backend behaviour and coverage | `npm run test:backend` | 2026-11-17 | **passed** | 405 tests; 97.55% statements and branches combined (3203 statements, 556 branches); `store/backup.py` 95% | Coverage is not a measure of correctness; mutation checks below |
| User scenarios | `docs/test-scenarios.md` + `tests/unit/scenarios.test.ts` | 2026-11-17 | **passed** | 82 scenarios in 11 groups; all 81 not marked manual have at least one test carrying their ID (171 tags across TypeScript and Python tests); no test cites an unknown ID; the checker's own failure path is tested | One scenario (screen reader, A11Y-06) is manual and not done |
| QA pass against the running app | Exploratory: 49 API checks and Edge journeys driven by a script on a spare loopback port, including killing the server mid-run and resuming from the page | 2026-11-17 | **8 defects found, all fixed and re-verified** | Listed in `docs/test-scenarios.md` (QA pass). Each got a failing scenario test first; the empty-table fix, made before its test, was proven by restoring the old code and watching the test fail | Exploratory scripts were scratch files and are not committed; the journeys are documented as manual checks |
| Backend lint and types | `npm run lint:backend`, `npm run types:backend` | 2026-11-17 | **passed** | ruff clean; mypy strict, 55 source files | |
| Frontend lint and types | `npm run lint`, `npm run typecheck` | 2026-11-17 | **passed** | ESLint 0 problems (size, complexity, a11y rules); tsc strict | |
| Frontend tests and coverage | `npm run test:coverage` | 2026-11-17 | **passed** | 187 tests (including diagram and scenario checks); statements 96.74%, branches 93.54%, functions 94.75%, lines 97.76% | |
| Production build | `npm run build` | 2026-11-17 | **passed** | 421 kB JavaScript (126 kB gzip), 10.1 kB CSS | Field Web Vitals (LCP, INP, CLS p75) **not measured** |
| Lab performance, accessibility, best practices | `lighthouse@13.6.0` on the built app, loopback, Edge headless, empty state: mobile preset x3, desktop preset x1 | 2026-11-17 | **recorded** | Performance 100 and accessibility 100 in all four runs; best practices 96 in all four. Mobile (simulated slow 4G and CPU): FCP 0.8 s, LCP 0.8 s, TBT 0 to 20 ms, CLS 0. Desktop: FCP 0.2 s, LCP 0.7 s, TBT 0 ms, CLS 0 | **Lab data, not field p75.** Only the initial Overview page (nothing counted yet) can be loaded by URL; the other sections were not measured. The 4 points lost are one audit, "Issues logged in the DevTools Issues panel" (category: content security policy, no detail given); the page raises no console error in the browser tests, and the cause was **not isolated** (possibly Lighthouse's own instrumentation) |
| Browser workflow, responsive, a11y | `npm run test:e2e` | 2026-11-17 | **passed** | 18 tests in Edge: real run counted 5 in / 4 out as scripted; 4 viewport widths x 5 sections; dark mode; 200% text; keyboard line editing; confirmed deletion of a run and of a source (with an axe scan of the confirmation); CSRF/Host refusal | Emulated viewports only; no screen reader |
| Measured evaluation | `python -m footfall.evaluation.experiments --root <repo> --out <repo>/evaluation/results --yolox` | 2026-11-18 02:37Z (15 scenes); first nine scenes first measured 2026-11-12 02:21Z | **completed** | Section 13; `results.json`. Counting-source hashes recorded in the results equal the hashes taken before the sealed scenes were first evaluated; the nine earlier scenes reproduced every count exactly | Synthetic data; the 7 held-out scenes are not sealed; the 6 sealed scenes are now used and must not be tuned on |
| Backup and restore | `test_backup.py` (18 tests) | 2026-11-17 | **passed** | Isolated restore reproduces counts, adjustments and event IDs; a replayed event after restore adds nothing; garbage, truncated, structurally broken, index-mismatched, orphaned-row, foreign and newer-schema files are refused; a refused run changes nothing; the backup is never modified; a backup taken during concurrent writes is whole | Tested on one machine, Windows, with the app stopped for restore; a restore over a running app is refused only when unmerged log data exists |
| Diagram validity | `npx vitest run tests/unit/diagrams.test.ts` (Mermaid 12.2.0 parser) | 2026-11-17 | **parsed**: 5 diagrams (architecture, guide, test scenarios); invalid input rejected as a control | | Parsing is not rendering; no browser drew them |
| Guard mutation checks | script in session scratch, not committed | 2026-11-17 | **7 of 7 mutants caught**, originals restored byte-for-byte | Host allowlist, Origin check, idempotent insert, live-vs-stale, occupancy clamp, hysteresis band, CSV formula quote | Seven targeted mutants, not a full mutation run |
| Content key checks | two mutants (removed error wording, renamed UI key) | 2026-11-17 | **both caught** | | |
| Secret and personal-path scan | `python tools/scan_secrets.py` | 2026-11-17 | **0 findings** | Rules proven by planted secrets (6 rules) and clean text in `test_secret_scan.py` | **No Git history exists to scan**; rerun once commits exist |
| Dependency audit | `npm audit --omit=dev`; `pip-audit -r backend/requirements.lock.txt` | 2026-11-17 (npm audit rerun at the end of the enhancement work; pip-audit as recorded earlier that day) | **0 production npm findings; pip-audit none** | 14 dev-only npm advisories (picomatch, minimatch; section 14) | The lock has no hashes; the Python lock has not changed since |
| Native libraries | `cv2.getBuildInformation()` | 2026-11-17 | recorded | OpenCV 4.14.0 with bundled FFmpeg libs avcodec 61.19.100, avformat 61.7.100 | Patch currency of Python, Node and FFmpeg was **not assessed**; untrusted video is never opened (only hash-verified clips) |
| CI | `.github/workflows/ci.yml` | | **not run** | | No remote repository |
| Manual screen reader, physical device, high contrast | | | **not run** | | |

## 17. Limits and open items

1. **All evidence is synthetic.** It supports statements about this method on these scenes and nothing about a real doorway.
2. The 7 held-out scenes are not sealed. The 6 sealed scenes were not tuned on, but the author wrote them and they share one renderer, and they are now used: a
   further change needs a new sealed set. The tuning scenes saturate at zero errors and cannot rank settings.
3. The motion detector fails in known ways (stopped people, groups, a person present at the start, global lighting changes). They are measured, not fixed.
4. The pretrained detector's weak result is a domain gap and says nothing about real video.
5. Single user, loopback, no login; no live source; no PostgreSQL; no Kafka; one locale.
6. Backups are on demand, not scheduled and not encrypted; restore needs the app stopped; a damaged database is refused, not repaired.
7. The learning gates are open and the walkthrough video does not exist.
8. Nothing is committed, pushed, published or deployed. No licence is chosen.
9. Hosted CI, a rendered view of the diagrams, screen-reader testing and field Web Vitals are unverified. The Lighthouse numbers are lab data for the initial page only.
10. The dev tooling (`vite`, `vitest`, `typescript-eslint`) carries 14 open advisories (section 14); production dependencies carry none.
11. The revised detector handled the measured grain and partially separated pairs. Near-complete overlap and a fully obscured crossing still caused misses. [November 27 detector revision](#november-27-detector-revision)

## 18. Extension rules

* A new detector implements `vision/detector.py::Detector` and returns `FrameDetections`; an unusable frame must be reported as unusable, never as empty.
* Any change that alters counts bumps `ALGORITHM_VERSION` and the evaluation is re-run; never edit `results.json` by hand (the report is generated).
* A new source kind needs: permission and consent flow, credential handling kept server-side, egress and SSRF controls, an ADR and tests, before code.
* Persistence changes are a new numbered migration; never edit an applied one. Keep events idempotent.
* New UI text goes in `public/retail-footfall.model.json`; `keys.test.ts` fails if a key or an API error code lacks wording.
* Keep the `Settings` loopback refusal unless real authentication is added and tested first.
* Real footage needs a dataset register entry (rights, consent, retention, bias) before it is used, and a fresh evaluation with a sealed test split.
* A change to the counting code or its settings needs a **new** sealed set. Add scenes to `synthetic/scenes.py` with `split="sealed"`, freeze the code, record
  its hashes (`evaluation/environment.py::COUNTING_SOURCES`), evaluate once, and report the numbers as they come. Do not choose a setting from sealed results.
