# History (archived)

> **Archived.** This page records how the project got here. It is not current documentation: the current behaviour,
> results and decisions are in the [README](../README.md), [evaluation](evaluation.md) and
> [architecture](architecture.md). Full earlier texts are in the Git history (for example `docs/architecture.md`,
> `docs/guide.md` and `docs/test-scenarios.md` at commit `3639728`).

## Version 0.1 (November 2026): synthetic clips only

The first version counted people in clips that the project rendered itself: line-drawn figures walking past a door,
with the true crossings known exactly from the script that drew them.

- **Detector.** The pretrained YOLOX-s detector found few of the drawn figures (recall 0–81% per scene), so a
  background-subtraction (MOG2) detector was made the default and tuned on the drawn scenes. Its pair split looked
  for two heads in the top of a blob, which matches how the renderer draws heads, not how real people look.
- **Tracker.** Greedy IoU matching with constant-velocity prediction.
- **Results.** On six scenes written after the code was frozen, the revised detector cut false crossings from 41 to 0
  and misses from 5 to 2 against the original detector. An earlier study recorded 30 net count errors across 57
  true crossings. Both used scenes from the same renderer, so they show the code is consistent, not that it counts
  real people.
- **Resume.** Replaying a file from its first frame with stable event IDs was exact at 90 of 90 interruption
  points; rewinding a short window was exact at 59 of 90 (83 double counts, 45 lost). That decision stands.

Version 0.2 replaced all of this with real-footage evaluation, a pretrained detector, SORT and ByteTrack, uploads,
overlay playback and a public demo mode. The drawn clips remain as regression fixtures.

## Quality checks from version 0.1

### QA pass of 2026-11-17: what was tested and what was found

**Method.** The built app was started on a spare port that only your own computer can reach with an empty data folder and tested from the outside,
as a user and as a hostile caller would: 49 API checks (validation, versioning, limits, guards, export, deletion,
corrections), and browser journeys in Edge driven by a script, including killing the server process while a page
was open and while a run was going, restarting it, and resuming from the page. Then every defect got a scenario test
that failed first, a fix, and the same journey was repeated on the rebuilt app.

**Defects found and fixed.**

| # | Severity | What happened | Expected | Fix | Scenario |
| --- | --- | --- | --- | --- | --- |
| 1 | High | With the server killed during a live run, the badge still said "Live: frames are arriving now" 15 s later. | Stale or unknown, never live, when nothing arrives. | The page lowers a live claim to Stale after 6 s without any update and says why. Verified with a real kill: Live at 3 s (reconnecting), Stale by 8 s. | OV-10 |
| 2 | Medium | After resuming an interrupted run, "What the counter sees" stayed on "No frame is available yet" although the server had the picture. | The picture returns. | The picture is retried while the run is going; a finished run without one says pictures are not kept. Verified after a real restart. | OV-13 |
| 3 | Medium | At 4x, 16x or "as fast as possible", "Last crossing counted" and the crossing table showed times after the last frame, in the future. | Times that can be compared. | Crossings are shown as time into the clip (API adds `mediaSeconds` and `lastEventMediaSeconds`), as History already did. | OV-11 |
| 4 | Medium | The correction form greyed out its button for 0, 2.5 or 1001 without saying why. | Say what is accepted. | Hint linked to the field, inline error and `aria-invalid`. | HI-08 |
| 5 | Medium | A correction list that failed to load showed "No corrections have been recorded". | A failure is not "none". | Error with retry. | HI-09 |
| 6 | Low | Times had no zone, and are shown in the source's zone, so a UTC source read as local time. | Name the zone. | `CST`, `UTC` and so on after every time. | OV-12 |
| 7 | Low | History and Evaluation follow the run chosen on the Overview but did not say which one. | Say which run. | A context line with source, start time and status. | HI-10, EV-06 |
| 8 | Low | A crossing list that failed to load showed the error and an empty table. | Only the error. | Table only when there are rows. | OV-14 |

**Checked and correct** (no change needed): validation of every write, version conflicts (412, 428), limits (429),
cross-origin and foreign-Host refusal, 413 and 415, formula-safe CSV, no track numbers in events, HTML in names
shown as text, keyboard tab order, two-tab editing, crash then resume giving the same counts, delete refusals while
running.

**Known and accepted.** When no picture exists the browser logs one "404" for the preview request; the page handles it.
The run list shows each run's start in the source's time zone.

### November 27 recovery check

In the built Edge UI on port 8010, calibrate the clear clip, start at 4× with zero initial occupancy, and interrupt the service after an entry. Keep the original page open. It should show Stale with the last count, explain that updates stopped, and show the unavailable-preview message. Restart the service with the same isolated database, reload and resume. Expect a decoded preview, 5 entries, 4 exits, and the first committed event's original ID among nine unique rows. In History record a −2 correction with a reason, then verify the warning and −1 on Overview. The exported 60-second bucket should still read 5 entries, 4 exits and net 1. These checks exercise OV-10, OV-13, REL-01, REL-02, REL-03 and the History export and correction scenarios. (The full record is in the Git history of `docs/architecture.md` at commit `3639728`.)
