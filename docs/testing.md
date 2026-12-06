# Testing

How Retail Footfall is tested: the commands, what each layer covers, and every user scenario with the tests that
prove it. Coverage numbers are a side effect, not the goal.

## Running the checks

| Command | What it runs |
| --- | --- |
| `npm run check` | Every gate below in order, with a PASS/FAIL table at the end |
| `npm run lint`, `npm run typecheck` | ESLint (size, complexity, accessibility rules), TypeScript strict |
| `npm run test:coverage` | Frontend unit and component tests; fails under 90% for statements, branches, functions or lines |
| `npm run build` | The production web build |
| `npm run lint:backend`, `npm run types:backend` | Ruff, mypy strict |
| `npm run test:backend` | Backend tests; fails under 90% branch coverage |
| `npm run test:e2e` | Browser tests against the real backend (Edge locally, Chromium in CI). Run `npm run build` and `npm run samples` first |
| `python -m footfall.evaluation.realeval --split test --out <file>` | The real-footage evaluation ([evaluation.md](evaluation.md)); needs `python -m footfall.evaluation.fetch` first |
| `pytest -m exercise exercises` | The learning exercises; they fail until you write the solutions ([exercises](../exercises/)) |

CI (`.github/workflows/ci.yml`) runs the same gates on every push to `main` and every pull request, then the browser
tests in a second job. It uses no secrets and only reads the repository.

## How the scenario catalogue works

* Each scenario has an ID such as `RUN-01`. A test that proves it carries the ID: in its title for TypeScript
  (`it('[RUN-01] ...')`, `test('[RUN-01] ...')`) or in a docstring or comment for Python (`[RUN-01]`).
* `tests/unit/scenarios.test.ts` fails if a scenario below has no test, or if a test names a scenario that is not
  here.
* Priority: **P1** wrong numbers, unsafe behaviour or lost data. **P2** a journey that misleads or blocks the user.
  **P3** polish.
* Layers: **E2E** a real browser against the real backend (`tests/e2e/workflow.spec.ts`); **UI** React component
  scenarios (`src/**/*.test.tsx`); **API** the real FastAPI app with real SQLite and real clips
  (`backend/tests/test_api_*.py` and others); **Engine** pure counting logic (`backend/tests/test_crossing.py`).

One scenario at a time: `npx vitest run -t "RUN-01"`, `npx playwright test -g "RUN-01"`, or
`grep -rn "RUN-01" backend/tests` and run that test with `pytest`.

## The user journey

```mermaid
flowchart LR
  A[Open the app] --> B[Calibrate: draw the doorway line, choose inside]
  B --> C[Start a run on a clip]
  C --> D[Watch counts, freshness and the picture]
  D --> E[Stop, or the run finishes, or the app restarts and the run is resumed]
  E --> F[History: chart, table, CSV, corrections]
  E --> G[Evaluation: compare with the scripted truth]
  F --> H[Delete runs or sources; back up the database]
```

## 1. Calibrate a doorway (CAL)

Goal: tell the counter where the doorway is and which side is inside the store.

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| CAL-01 | Given a clip with no source, when I draw the line, name it and save, then a source is created at line version 1 and I can go to the Overview. | P1 | E2E, UI, API |
| CAL-02 | Given the line editor, when I move an end point with the arrow keys (Shift for 5 %), drag it, or type a percentage, then the line and the number fields stay in step and stay inside the frame. | P2 | E2E, UI |
| CAL-03 | Given a line whose ends are the same point, outside the frame or too short, when I look at the form, then it says why in words and Save is disabled; the API refuses it too. | P1 | E2E, UI, API |
| CAL-04 | Given a saved source, when I change the line and save, then it becomes version 2 and only runs started afterwards use it. | P1 | UI, API |
| CAL-05 | Given the same source open in two tabs, when both save a change, then the second is told it was changed elsewhere and offered Reload, never silently overwriting. | P1 | UI, API, manual |
| CAL-06 | Given a line, when I swap inside and outside, then the arrow points to the new inside and entries and exits swap. | P1 | UI, Engine |
| CAL-07 | Given a saved source, when I choose Delete, then nothing happens until I confirm; after confirming the source and its runs are gone and focus moves to the heading; with a run still going it is refused and says why; an unsaved draft offers no delete. | P1 | E2E, UI, API |
| CAL-08 | Given no generated clips or a broken catalogue, when I open Calibration, then it says so instead of showing an empty editor. | P2 | UI, API |
| CAL-09 | Given the line editor, when I look beside it, then it tells me to place the line where people are visible on both sides, about one step in front of the door, and says a line on the threshold misses people who vanish into the doorway. | P2 | UI |

## 2. Count a clip (RUN)

Goal: start a counting run with a starting occupancy, a detector and a speed, and stop it if needed.

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| RUN-01 | Given a source, when I start a run, then it finishes with the scripted counts (5 in, 4 out on `clear_single`) shown as an estimate. | P1 | E2E, UI, API |
| RUN-02 | Given the start form, when I enter a fractional or out-of-range starting occupancy or an unknown setting, then I cannot start and am told why. | P2 | UI, API |
| RUN-03 | Given a running run, when I stop it, then it stops, the crossings already counted are kept, and stopping again changes nothing. | P1 | UI, API |
| RUN-04 | Given two runs already going, when I start a third, then it is refused with a clear reason (429), not queued silently. | P2 | UI, API |
| RUN-05 | Given the optional pretrained detector is not installed, when a run needs it, then the run is refused or fails with `model_unavailable` and counts nothing. | P1 | API |
| RUN-06 | Given a playback speed of 1, 4 or 16 times, when the run plays, then it takes about clip length divided by speed. | P3 | API |
| RUN-07 | Given a clip that is missing or whose bytes changed, when a run starts, then it fails with a stated reason and the counts are never shown as zero traffic. | P1 | UI, API |

## 3. Read the Overview while counting (OV)

Goal: trust what the numbers mean right now.

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| OV-01 | Given a fresh install, when I open the app, then it says there is no source yet and offers to set one up; nothing is shown as zero. | P2 | E2E, UI |
| OV-02 | Given a run, when I open the Overview, then I see entered, exited, the occupancy estimate with how it was made, freshness, the last frame time, the picture and the latest crossings. | P1 | UI |
| OV-03 | Given a run that has not processed a frame, when I look, then counts are dashes, not zeros, and no picture is requested. | P1 | UI, API |
| OV-04 | Given corrections or missed exits that make the estimate negative, when I look, then the number is shown as calculated, with an alert, never clamped to zero. | P1 | UI, API |
| OV-05 | Given a covered camera or a lighting jump, when frames cannot be judged, then the run says how many and that counts may be low. | P1 | UI, API |
| OV-06 | Given the live stream drops, when it keeps failing, then the page says it is reconnecting, then that it is checking every two seconds. | P2 | UI |
| OV-07 | Given a run that finishes while I watch, when it ends, then the run list stops saying Running. | P3 | UI |
| OV-08 | Given the moving picture, when I press Pause, then it stops updating (WCAG 2.2.2). | P3 | UI |
| OV-09 | Given the lists or the selected run cannot be loaded, when I open the Overview, then I see the reason and a retry. | P2 | UI |
| OV-10 | Given a live run, when the app or the connection dies while the page stays open, then within about seven seconds the badge says Stale with the reason, never Live; it returns to Live when updates resume. | P1 | UI (+ real-kill check, section 9) |
| OV-11 | Given a run played faster than real time, when I read the last crossing and the latest crossings, then they are times into the clip (for example `0:42`), never later than the last frame; with no crossing yet it shows a dash. | P2 | UI, API |
| OV-12 | Given a source in another time zone than mine, when I read a time, then it names its zone (`CST`, `UTC`). | P2 | UI |
| OV-13 | Given a run whose picture was lost in a restart, when I look, then it says pictures are not kept; when the run is resumed, the picture comes back. | P2 | UI |
| OV-14 | Given the crossing list cannot be loaded, when I look, then I see the error and a retry, not an empty table. | P3 | UI |

## 4. Recover from a crash (REL)

Goal: never lose or double count crossings when the app stops unexpectedly.

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| REL-01 | Given a run that was going when the app was killed, when the app starts again, then the run is Interrupted, shown as Unknown (not zero traffic), with a Resume button. | P1 | UI, API |
| REL-02 | Given an interrupted run, when I resume it, then the final counts equal an uninterrupted run, event for event. | P1 | API |
| REL-03 | Given a crossing that is stored twice (replay, resume, restore), then it is one row. | P1 | API |
| REL-04 | Given a run I stopped, at desktop width and at 320 px, then it stays listed as Stopped with what it had counted and the page does not scroll sideways; when I start another run from the same source, then it finishes and shows its time per frame. | P1 | E2E |

## 5. Counting rules (CNT)

Goal: count people crossing the doorway, and only that. These are the deterministic engine fixtures.

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| CNT-01 | A person walks from outside to inside: one entry; inside to outside: one exit. | P1 | Engine |
| CNT-02 | A person stands on the line, jitters inside the band, or loiters on one side: no count. | P1 | Engine |
| CNT-03 | A person starts across and backs off before reaching the far side of the band: no count. | P1 | Engine |
| CNT-04 | A person crosses and comes back: one in and one out; a valid re-entry counts again. | P1 | Engine |
| CNT-05 | A person walks past or around the end of the door: no count. | P1 | Engine |
| CNT-06 | A track's number changes mid-crossing or after it: missed rather than double counted. | P1 | Engine |
| CNT-07 | A few frames are dropped mid-crossing: still counted; a long gap restarts the track without inventing a crossing. | P1 | Engine |
| CNT-08 | A frame arrives twice or out of order: ignored, never a reverse count. | P1 | Engine |
| CNT-09 | The line direction is reversed: entries and exits swap. | P1 | Engine |
| CNT-10 | A crossing on the last frame of the clip: counted when the track qualifies. | P2 | Engine |
| CNT-11 | A track younger than 4 frames: its crossing waits; if it returns or ends first, nothing is counted. | P1 | Engine |
| CNT-12 | A track splits in two close together: one count; two people side by side further apart: two counts. | P1 | Engine |

## 6. History, export and corrections (HI)

Goal: see the run over time, export aggregates, and correct the estimate with an audit trail.

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| HI-01 | Given a finished run, when I open History, then a chart and a table show the same numbers, by time into the clip, with a CSV link. | P2 | E2E, UI |
| HI-02 | Given the CSV, when I open it, then it has counts per minute only (no frames, track numbers or images) and a name starting with `=` cannot run as a formula. | P1 | API |
| HI-03 | Given a run, when I record a correction with a reason, then the estimate changes, the stored crossings do not, and the correction is listed with who and when. | P1 | E2E, UI |
| HI-04 | Given a correction of 0, a fraction, or no reason, then it is not accepted; a server refusal is shown in words. | P2 | UI, API |
| HI-05 | Given a run with no crossings, then History says nothing was counted. | P3 | UI |
| HI-06 | Given too many bars for the chosen bucket, then History says so with a retry. | P3 | UI, API |
| HI-07 | Given no run chosen, then History asks me to choose or start one. | P3 | UI |
| HI-08 | Given I type an invalid correction amount, then the field says what is accepted (whole number from -1000 to 1000, not 0), not only a greyed-out button. | P2 | UI |
| HI-09 | Given the correction list cannot be loaded, then I see an error and a retry, never "No corrections have been recorded". | P1 | UI |
| HI-10 | Given History, then it says which source and which run (start time, status) it is showing. | P2 | UI |

## 7. Evaluation (EV)

Goal: see how wrong the counter is, against truth that is known exactly.

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| EV-01 | Given a finished run, when I open Evaluation, then each crossing is labelled matched, false count or missed, against the scripted truth. | P1 | E2E, UI, API |
| EV-02 | Given a run still going, or no saved experiment results, then the page says what to do instead of showing nothing. | P2 | UI, API |
| EV-03 | Given saved results, then the baseline table, every experiment, the environment and the limits are shown. | P2 | UI |
| EV-04 | Given tuning, held-out and held-out test scenes, then their totals are kept apart and never averaged. | P1 | UI, API |
| EV-05 | Given a corrupt results file, then it is reported, not served. | P2 | UI, API |
| EV-06 | Given Evaluation, then it says which run is being compared. | P2 | UI |
| EV-07 | Given saved real-footage results, then Evaluation shows them first, per detector and tracker and per clip, with the default marked, before the synthetic fixtures, which are labelled as not real-world accuracy. | P1 | UI, API |
| EV-08 | Given saved real-footage results, then street footage and doorway footage are separate tables with their own true and counted events, who made each kind of truth, the clip author with a link, and the clips that were counted but not scored; they are never pooled. | P1 | UI, API |
| EV-09 | Given results made with counting lines saved before scoring, then the page names the calibration; given lines moved after failures were seen, then it says the result is exploratory and names the clips that informed it. | P1 | UI |

### Public demo (DEMO)

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| DEMO-01 | Given the public demo, then every page says not to upload private video, cameras are off, and anything uploaded or counted is deleted within 30 minutes. | P1 | UI, API |
| DEMO-02 | Given a visitor who uploads or starts runs too often, or a server already counting its limit of runs, then the request is refused with 429 and a Retry-After time before any video is read. | P1 | API |
| DEMO-03 | Given a public demo with two visitors, when one uploads, counts, corrects, exports or deletes, then the other cannot list, play back, export, correct or delete any of it: every route that names an upload, source or run answers as if the id did not exist. | P1 | API |

### Watch the counter work (OV)

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| OV-15 | Given a finished run, when I open it, then the clip plays with boxes, track numbers, paths, the line and a flash on each count; I can pause, step, change speed, hide the overlay, and jump to any count from a table. | P1 | UI, API |
| OV-16 | Given a run that has analysed frames, when I read its summary, then the time per frame gives its unit, says it covers detection, tracking and counting, and names the clip frame size and (for the person detector) its 640 by 640 input and thread count; before any frame there is no timing row. | P2 | UI, API |
| OV-17 | Given a finished run, when I watch its playback, then it says playback replays stored boxes and runs no detector, so how smoothly it plays is not the detection speed. | P2 | UI |

### Your own video and cameras (UP, CAM)

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| UP-01 | Given an MP4 or WebM file, when I upload it with a name, then it appears in the clip list, can be calibrated and counted like a sample, and is deleted with its source. | P1 | UI, API |
| UP-02 | Given a file that is too large, not a video, or sent from another site, then it is refused while it arrives and nothing is kept. | P1 | UI, API |
| CAM-01 | Given a camera on this computer, then nothing is switched on until I accept the notice; a live run counts, can be stopped, and cannot be resumed. | P1 | UI, API |
| CAM-02 | Given a server with uploads or cameras turned off, then the page does not offer them and the API refuses them. | P2 | UI, API |

### Mark crossings for ground truth (AN)

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| AN-01 | Given a local video, when I mark entries and exits with the buttons or the I and O keys, then each mark is listed in time order and I can remove one. | P1 | UI |
| AN-02 | Given a saved marks file, when I open it, then its clip, line and marks load; saving needs a clip name and my name. | P2 | UI |
| AN-03 | Given a file that is not a marks file, when I open it, then nothing is loaded and the page says why. | P2 | UI |

## 8. Delete and keep data (DEL)

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| DEL-01 | Given a finished run, when I delete it, then nothing happens until I confirm; afterwards it is gone and focus moves to the heading. | P1 | E2E, UI, API |
| DEL-02 | Given a running run, then it cannot be deleted and the refusal is explained. | P1 | UI, API |
| DEL-03 | Given runs older than the retention period, when the app starts, then they are deleted and old track numbers are forgotten. | P1 | API |
| DEL-04 | Given a database, when I back it up (even while counting) and restore it elsewhere, then the counts, corrections and event IDs are identical. | P1 | API |
| DEL-05 | Given a damaged, foreign or newer-version backup, or a target whose log is still open, then restore refuses and changes nothing. | P1 | API |

## 9. Safety and privacy guards (SEC)

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| SEC-01 | Given a page on another site, when it tries to write to the app (with or without an Origin), then it is refused. | P1 | E2E, API |
| SEC-02 | Given a request with a foreign Host header (DNS rebinding), then it is refused. | P1 | API |
| SEC-03 | Given a write that is not JSON or is over 64 KiB, then it is refused before parsing. | P1 | API |
| SEC-04 | Given a setting that would listen beyond this computer, then the app refuses to start, because it has no login. | P1 | API |
| SEC-05 | Given any page, API reply or export, then no face, identity, track number or video frame leaves the app, and the Privacy page says so. | P1 | E2E, UI, API |
| SEC-06 | Given any error, then the reply has a stable code and a correlation ID, never a stack trace or the submitted value, with security headers. | P1 | API |
| SEC-07 | Given a sample clip whose bytes changed, or a manifest pointing outside the samples folder, then it is refused. | P1 | API |
| SEC-08 | Given a source name containing HTML or a spreadsheet formula, then it is shown as plain text and exported harmlessly. | P1 | UI, API |

## 10. Accessibility and content (A11Y, CON)

| ID | Scenario | Pri | Tested by |
| --- | --- | --- | --- |
| A11Y-01 | Given widths of 320, 390, 768 and 1440 px, then every section fits with no sideways scroll and no axe violations. | P1 | E2E |
| A11Y-02 | Given the dark colour scheme, then every section passes axe. | P2 | E2E |
| A11Y-03 | Given 200 % text size, then sections stay readable without sideways scroll. | P2 | E2E |
| A11Y-04 | Given the keyboard only, then a skip link reaches the main content and changing section moves focus to its heading. | P1 | UI |
| A11Y-05 | Given status shown by colour, then it is also shown by shape, words or `aria-current`. | P2 | UI |
| A11Y-06 | Given a screen reader (NVDA or Narrator), when I do the main journey, then everything is announced sensibly. | P2 | **manual** |
| CON-01 | Given any text the UI shows or any API error code, then it has wording in the content file. | P2 | UI |
| CON-02 | Given the content file fails to load, then the built-in copy is shown with a notice. | P2 | UI |
| CON-03 | Given a missing text key, then the page never shows the raw key. | P3 | UI |

## Manual checks still to do

* A screen-reader pass (NVDA or Narrator) over the main journey, including overlay playback and Mark crossings.
* Real phones and tablets (layouts were checked at phone widths in a desktop browser only).
* Firefox and Safari (browser tests run in Edge and Chromium).
* A real camera (camera tests use a fake device).
* The public demo behind Caddy, and on Hugging Face Spaces (the container itself was checked locally).
