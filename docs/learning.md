# CV-01 learning notes and teach-backs

Written for the developer who owns this project. The concepts below are explained so you can check your own understanding against them.
The teach-backs are yours to answer. The review gate remains open until you can explain the code and debug a failed case independently
(`02_CV_AGENT_EXTENSION.md` section 2).

## The six concepts, each tied to code you can read and an experiment you can rerun

### 1. Boxes, IoU and why matching needs it

A detector reports boxes. To follow a person from one frame to the next, the tracker asks "which new box is the same
person as this old box?". Intersection over union (IoU) is the overlap area divided by the combined area: 1 for identical boxes,
0 for disjoint ones. The tracker predicts where each box should be (constant velocity) and links the pairs with the highest IoU.

* Read: `vision/tracker.py` (`iou`, `IouTracker._assign`). Tests: `backend/tests/test_tracker.py`.
* Why prediction matters: `test_velocity_prediction_follows_fast_motion_that_plain_iou_would_lose`.
* Failure to look for: two people who overlap become one blob, so one track disappears. That is an ID switch or a fragment.

### 2. Signed side of a line, and why a band (hysteresis) is needed

The cross product of the line direction and the vector to a point is positive on one side and negative on the other. `OrientedLine.signed_distance`
turns that into pixels. A person who stands on the line would flip sign with every jitter of the detector, so the engine ignores a band around
the line: a track only changes side after it reaches a *stable* position beyond the band.

* Read: `domain/geometry.py`, `domain/crossing.py`. Tests: `test_geometry.py`, `test_crossing.py` (loitering, loop-back, re-entry).
* Experiment: the hysteresis sweep in `evaluation/results/results.md` (band 0, 2, 4, 8 percent of the frame height).

### 3. Why a count is made from events, and why occupancy is only an estimate

Each crossing is one stored event with a stable ID. Entries and exits are counts of those events. Occupancy is
`initial + entered - exited + manual corrections`, so every miss or false count carries forward forever. The app keeps a negative result
visible as an alert. A negative result can come from a wrong starting occupancy, a missed or extra crossing, or the net effect of corrections.

* Read: `domain/occupancy.py`, `store/repo.py` (`insert_event`). Test: `test_occupancy.py`.

### 4. Missed counts versus false counts, and what "accuracy" hides

A counter can be right on total and wrong in every direction. The evaluation reports misses, false counts, wrong-direction counts and occupancy
drift separately, using one-to-one matching of counted and true crossings within 1.5 seconds.

* Read: `evaluation/metrics.py` (`match_events`). Test: `test_evaluation_metrics.py` (hand-computed cases).
* Experiment: the per-scene baseline table. Note which scenes are tuning, held-out and sealed (concept 7).

### 5. Event time versus processing time

A crossing has a media time (frame divided by frame rate) and the app has a wall-clock time at which it processed that frame. A paced run
processes at 1, 4 or 16 times real speed, so the two differ. The summary shows the last frame time and the last crossing time separately,
and a stream that stops is "stale", never zero traffic.

* Read: `service/sessions.py` (`_freshness`), `service/runner.py` (`_pace`).

### 6. Exactly-once replay needs determinism

After a crash there are two ways to resume. Restarting a short window before the interruption is cheap but was measured to double count and
to lose crossings, because the background model restarts too. Replaying the recorded clip from frame 0 gives the same events with the same IDs,
so storing them again changes nothing. The experiment shows both.

* Read: `service/runner.py` (module docstring), `service/resume.py`, `evaluation/restart.py`. Test: `test_determinism.py`.

### 7. Keep the test set sealed until code is frozen

The detector and its settings were shaped while the tuning *and* the held-out scenes were visible, so the held-out figure (7 wrong in 54 true crossings)
was an estimate made by the person who had already seen the answers. Six new scenes were written after the counting code was frozen. The code's SHA-256
hashes are saved with the results, so anyone can see the code did not change between the freeze and the run. Result: **30 wrong in 57**. The honest
reading is that the earlier number was optimistic, and that the sealed scenes are now spent: choosing a setting because it helps them would turn them into
more tuning data. A new change needs new sealed scenes.

* Read: `evaluation/environment.py` (`COUNTING_SOURCES`, `fingerprint`), the `sealed` scenes in `synthetic/scenes.py`, architecture section 13 findings 8 to 10.
* Experiment: in `results.md`, compare the three "net count error / true" columns for the same setting. Which settings look good only on scenes you saw?

## A minimal implementation to study without the library

`vision/tracker.py` is about 120 lines with no tracking library. A good exercise is to delete `_score`'s distance fallback, rerun
`python -m footfall.evaluation.experiments --out .tmp-eval --only crowd_occlusion` and watch the ID switch count change. Write to a
fresh scratch folder each time. The output command protects existing measurements.

## Failures studied (real ones found while building this)

| What happened | How it was found | What fixed it |
| --- | --- | --- |
| A drawn ground-shadow became its own "person" and gave a duplicate exit | A unit test over a small scene counted 2 exits for 1 walker | A minimum blob height (`min_height_fraction`) |
| A low-contrast back leg split from the body, giving a second track | Overlaying the foreground mask on the frame | Close the mask before opening it |
| A person who stopped was absorbed into the background in three frames | A synthetic stationary-person test | A fixed learning rate and a lower background ratio |
| The pretrained detector missed most drawn figures | Measuring recall instead of assuming | Reported as a measured limit; the motion detector is the baseline |
| Restarting from a short window double counted and lost crossings | The restart experiment | Replay recorded files from the start |
| The "IN" arrow in the preview pointed outward | Writing the calibration overlay | `OrientedLine.inward_normal()` with a test |
| Sensor noise produced crossing tracks | The historical sealed scene `mixed_noise` prompted a fresh empty development clip | A 3 × 3 Gaussian filter before background subtraction eliminated the false crossings in both fresh empty clips |
| Two walkers merged into one foreground component | The historical sealed scene `side_by_side` prompted a fresh two-entry development clip | Two separated upper silhouettes can seed a split. Almost completely overlapping walkers can still merge. |

## Narrated walkthrough

1. Open the built UI at `http://127.0.0.1:8010`. In Calibration choose the one-person-at-a-time clip. Set A to (60%, 42%), B to (40%, 98%) and inside to left. Save the line. Explain how the line's orientation determines entry.
2. Start counting at 4× with zero initial occupancy. Point out the track overlay, the last frame and crossing times, and the estimated occupancy. In a disposable demo database, stop the server while the run is active. Keep the tab open until the status turns Stale. Restart against the same database, reload, and choose Resume.
3. Show the finished run with 5 entries and 4 exits. Explain how replay regenerates the same frame, track and direction keys. Show a −2 correction with a reason. The estimate becomes −1 and the warning remains visible. Download the aggregate CSV and read the row aloud.
4. Compare the two development fixtures in the dated architecture notes. Explain why denoising acts before background subtraction and how two upper silhouettes let the detector emit two boxes. Show the fresh sealed comparison and the two remaining misses. For human annotation, plan a clean single-walker clip, a group with occlusion and a low-light clip. Record permission and license before using the clips.

Optional exercise for the developer. Given the empty fixture's track 18 at frames 99–101, explain why the event is dated to frame 100 but first emitted at frame 101. For the two-walker fixture, decide whether a wider hysteresis band alone could recover the missing track. Compare your answer against the trace. [Frame trace](architecture.md#november-27-detector-revision)

## Teach-back (answer in your own words; status is yours to set)

| # | Question | Your answer | Status |
| --- | --- | --- | --- |
| 1 | Two people overlap for two seconds and then separate. List three things that can happen to their track IDs and what each does to the entry count. | | PENDING |
| 2 | Why does the engine hold a crossing as "pending" until the track is four frames old? What does that cost? | | PENDING |
| 3 | The occupancy estimate shows -2. List two different reasons this can happen and how you would tell them apart. | | PENDING |
| 4 | You move the line five percent. Which running sessions are affected, and why was it designed that way? | | PENDING |
| 5 | Why is replaying from frame 0 exactly-once here, but not for a live camera? | | PENDING |
| 6 | The held-out scenes were visible while the detector was built. What does that do to the meaning of those numbers? | | PENDING |
| 7 | Debug a failed example without help: open a held-out scene with a wrong count, find the frame where it goes wrong, and say whether the detector, the tracker or the crossing engine caused it. | | PENDING |
| 8 | The sealed scenes scored 30 wrong in 57 where the held-out scenes scored 7 in 54. Halving the resolution scores 9 in 57 on the sealed scenes. Why must you not adopt it because of that, and what would you do instead? | | PENDING |

**Review gate:** closed only when you explain items 1 to 8 and debug item 7 without the agent. Record the date and what you needed help with.
