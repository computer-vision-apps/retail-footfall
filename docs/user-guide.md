# User guide

Retail Footfall counts people walking in and out of a doorway in video. This guide covers every feature: what it
does, when you would use it, the exact steps, what you see, how it works and when it fails.

To start the app, see the [README](../README.md#try-it). The app has six pages, listed across the top: **Overview**,
**Calibration**, **History**, **Evaluation**, **Mark crossings** and **Privacy and limits**.

1. [Adding a video](#1-adding-a-video)
2. [Drawing the doorway line](#2-drawing-the-doorway-line)
3. [Running a count and choosing a detector](#3-running-a-count-and-choosing-a-detector)
4. [Watching the overlay playback](#4-watching-the-overlay-playback)
5. [Reading entries, exits, occupancy and freshness](#5-reading-entries-exits-occupancy-and-freshness)
6. [Correcting occupancy](#6-correcting-occupancy)
7. [History and CSV export](#7-history-and-csv-export)
8. [The Evaluation page](#8-the-evaluation-page)
9. [Deleting runs and sources](#9-deleting-runs-and-sources)
10. [Backup and restore](#10-backup-and-restore)
11. [Marking crossings yourself](#11-marking-crossings-yourself)

## 1. Adding a video

**What it does.** Gives the counter something to watch: a sample clip, your own video file, or a camera on the
computer running the app.

**When to use it.** Before anything else. Use the sample clips to try the app, your own video to count your own
door, and a camera to count live.

**How to use it.** Open **Calibration**.

- *A sample or licensed clip:* choose it in **Clip**. Drawn sample clips are always there; real Pexels clips appear
  once they have been fetched (`python -m footfall.evaluation.fetch`).
- *Your own video:* under **Use your own video**, pick the file with **Video file**, change **Name shown in the clip
  list** if you like, and press **Upload video**. When the upload has been checked, the clip is selected.
- *A camera:* under **Count from a camera on this computer**, choose the **Camera**, read the notice, tick **I have
  read this and want to switch the camera on**, and press **Use this camera**. Nothing switches on before that.

**What you see.** The clip appears in **Clip** with its length and licence. The camera appears as "Camera 0 (live)".

![The Calibration page with the upload, camera and line panels](screenshots/calibration.png)

**How it works.** An upload is streamed to the server and stopped as soon as it passes the size limit. It is then
opened with the same limits as every clip (size, resolution, frame rate, length) and stored under a name the server
makes up; your file name is only a label. A camera is opened by its number only, for one still picture
(`backend/src/footfall/service/uploads.py`, `backend/src/footfall/vision/camera.py`).

**Limits.** MP4 or WebM, up to 1080p, 30 minutes and 200 MB on your computer (1 minute and 50 MB on the public
demo). Uploaded videos stay in the app's data folder until you delete the source that uses them. Cameras are not
available on the public demo.

## 2. Drawing the doorway line

**What it does.** Tells the counter where the door is and which side is inside.

**When to use it.** Once for each door or camera position, and again if the camera moves.

**How to use it.** On **Calibration**, with the clip chosen:

1. Move **Frame to show** to a frame where the door is clear.
2. Drag the end points **A** and **B**, or focus one and use the arrow keys (Shift for bigger steps), or type
   **Point A across (%)**, **Point A down (%)**, **Point B across (%)** and **Point B down (%)**.
3. Set **Which side is inside the store**, or press **Swap inside and outside**. The green arrow must point into
   the store.
4. Type a **Name for this source** and press **Save as a new source** (or **Save the changed line** later).

**What you see.** "The line is valid" when it can be used, or the reason it cannot. Under the picture, **Where to put
the line** says to place it where people are visible on both sides, about one step in front of the door. After
saving: "Saved as line version 1. Start a new run for it to take effect."

**How it works.** The line is stored as fractions of the picture, so it still fits if the resolution changes. Each
save makes a new version; runs keep the version they started with (`backend/src/footfall/domain/geometry.py`).

**Limits.** **Draw the line about one step in front of the door, where people can be seen on both sides of it.**
A line on the threshold misses people who disappear into the doorway before they are seen beyond it. On the two
store-door test clips, a line on the threshold found 1 of 6 crossings and lines moved towards the camera found 2, 5
and 2 of 6. That was tried after the failures were seen, so it shows the line matters, not where to put it
([evaluation](evaluation.md#line-placement-exploratory)).

## 3. Running a count and choosing a detector

**What it does.** Runs the counter over the clip (or the live camera) and records each crossing.

**When to use it.** After the line is saved.

**How to use it.** On **Overview**, choose the **Source**, then under **Start counting**:

1. **People already inside when the run starts**: leave 0 if you do not know.
2. **Detector**: *Person detector (YOLOX-s, recommended)* for real video; *Classical baseline (background
   subtraction)* for the drawn sample clips or to compare.
3. **Tracker**: *Recommended for this detector* (ByteTrack for the person detector), or SORT, or greedy matching.
4. **Frames to analyse**: *Every frame (recommended)*, or one frame in 2, 3 or 4 on a slow computer.
5. **Playback speed**: real time, faster, or *As fast as possible*.
6. Press **Start counting**. **Stop this run** ends it early.

**What you see.** **Counts so far** appears above the form and fills in while the run goes, and the run appears in **Run**.

![The Overview after a finished run on a sample clip](screenshots/overview-finished.png)

**How it works.** Each analysed frame goes through the detector, the tracker and the crossing engine. A person is
counted when the bottom of their box moves from one stable side of the line to the other
([how it works](learning.md)). Counts are stored as events with a stable ID, so a resumed run never counts twice
(`backend/src/footfall/service/runner.py`).

**Limits.** The person detector needs about 0.1 s per 720p frame on a laptop CPU, so *As fast as possible* is
slower than real time for 30 fps video. The person detector does not recognise the drawn figures in the sample
clips; use the classical baseline for those. A live camera run stops after 10 minutes and cannot be resumed.

## 4. Watching the overlay playback

**What it does.** After a run, plays the clip with what the counter saw drawn on top.

**When to use it.** To check a count, to see why a crossing was missed, or to show someone how it works.

**How to use it.** On **Overview**, choose a finished run. Under **What the counter sees**:

- **Play** / **Pause**, **Back one frame**, **Forward one frame**, and **Speed** (0.25× to 2×). All are buttons,
  so they work from the keyboard.
- **Show boxes, track numbers and paths** turns the drawing on and off.
- In the table of counted crossings, **Go to** jumps to that moment.

**What you see.** A blue box and a temporary track number on each person being followed, a yellow line showing the
last 1.5 seconds of their path, and the doorway line, which flashes green for an entry and orange for an exit
("IN +1"). The table lists every counted crossing with its time, direction and track. A note says that playback replays the boxes
stored by the run and runs no detector, so how smoothly it plays says nothing about detection speed, and repeats the
run's time per frame with the frame size.

![Overlay playback with the controls and the table of counted crossings](screenshots/overlay-playback.png)

**How it works.** During the run, the server keeps each frame's boxes in memory only. Afterwards the browser plays
the clip itself and draws the boxes on a canvas above it, frame by frame. A clip uploaded from this browser tab is
played from your own copy; clips in codecs browsers cannot play are converted once to WebM
(`src/features/overview/OverlayPlayback.tsx`, `src/lib/trackOverlay.ts`).

**Limits.** The overlay is kept for two hours (30 minutes on the public demo) and is lost when the app restarts.
Runs from a live camera have no overlay, because no video is kept. If your system asks for less motion, the line
does not flash; the table still lists every count.

## 5. Reading entries, exits, occupancy and freshness

**What it does.** Shows how many people entered and left, how many are probably inside, and how current that is.

**When to use it.** During and after a run.

**How to use it.** Look at **Counts so far** on **Overview**. **Latest crossings** lists the eight most recent.

**What you see.**

- **Entered** and **Exited**: crossings counted so far.
- **Estimated occupancy**: starting value + entries − exits + corrections. A value below zero is shown as an alert,
  not hidden, because it means something was missed.
- **Progress** and **Last frame processed**: how far through the clip the run is.
- **Time per frame**: the median and the slowest 1 in 20 frames, in milliseconds. Under it, the screen says what the
  figure covers (detection, tracking and counting together, measured on this computer while the run went), the
  clip's frame size and, for the person detector, that it looks at a 640 × 640 copy of each frame with the number of
  threads it used. A run that has not analysed a frame yet shows no timing.
- A freshness badge: **Live** (frames are arriving), **Stale** (no frame recently: these are old counts, not zero
  traffic), **Finished**, or **Unknown** (no current reading, which is not zero).
- In **Latest crossings**: **Detector score** (how sure the person detector was; a dash for the classical
  baseline, which has no score) and **Frames tracked** (how long the person was followed before being counted).

**How it works.** Counts are read from the stored events, so the page can never disagree with the database. The
live view updates through a server-sent event stream (`backend/src/footfall/service/sessions.py`).

**Limits.** Every number is an estimate from one camera view. Occupancy adds up every miss, so it drifts over a long
run; correct it when you know the true number.

## 6. Correcting occupancy

**What it does.** Adds or removes people from the occupancy estimate, with a reason, without touching the counts.

**When to use it.** When you know the real number, for example zero at closing time, or a staff head count.

**How to use it.** Open **History** for the run. Under **Manual corrections**, enter a **Correction (positive adds
people, negative removes)** and a **Reason**, then press **Record correction**.

**What you see.** The correction listed with its reason and time, and **Estimated occupancy** updated on the Overview.

**How it works.** Corrections are stored separately from the counted crossings, so you can always see what the
counter said and what a person changed (`backend/src/footfall/store/repo.py`).

**Limits.** A correction changes occupancy only, not entries or exits. Corrections cannot be edited or removed.

## 7. History and CSV export

**What it does.** Shows entries and exits over time and lets you download them.

**When to use it.** To see busy periods, or to use the counts in a spreadsheet.

**How to use it.** Open **History**, choose **Group by** (seconds per bar), and press **Download counts as CSV**.

**What you see.** A chart and a table with the same numbers by time into the clip, and the corrections below.

![History: the chart, the table and manual corrections](screenshots/history.png)

**How it works.** Events are grouped by frame range in the database. The CSV has one row per minute:
`source, bucket_start_utc, bucket_seconds, entered, exited, net`.

**Limits.** The CSV has counts per minute only: no frames, images or track numbers. A source name that starts with
`=`, `+`, `-` or `@` gets a leading quote so a spreadsheet cannot run it as a formula.

## 8. The Evaluation page

**What it does.** Shows how accurate the counter is, on real footage and on the drawn test clips.

**When to use it.** To decide whether to trust the counts, or to compare a run with the truth for its clip.

**How to use it.** Open **Evaluation**. Choose a finished run on **Overview** first if you want **This run against
the ground truth**.

**What you see.**

- **Accuracy on real footage (held-out test clips)**: street footage and doorway footage in separate tables, never
  pooled. Each table gives every detector and tracker with the true and counted entries and exits, how many true
  crossings were matched, missed and false counts, MOTA and IDF1 (street footage only: they need person boxes). A line
  says who made the truth: computed from human-drawn boxes, a draft by the author's assistant that nobody has
  checked, a person, or a second person's blind labels. Clips that were counted but have no truth are listed as not
  scored. Above the tables, a note says which counting lines were used. If they were moved after failures were seen
  it says **Exploratory** and names the clips. Below, a table of each clip shows its source (author, linked) and who
  made its truth.
- **This run against the ground truth**: for a drawn sample clip, every counted and missed crossing.
- **Synthetic regression fixtures (not real-world accuracy)**: results on the drawn clips, used to catch changes
  in the counting code.

![The Evaluation page](screenshots/evaluation.png)

**How it works.** The real-footage tables are produced by `python -m footfall.evaluation.realeval` and explained in
[docs/evaluation.md](evaluation.md); the street and doorway totals come from `totals_by_group` in
`backend/src/footfall/evaluation/realeval.py`.

**Limits.** The real test set has 32 crossings: 23 street and 9 doorway. The doorway marks were drafted by the author's
assistant and no person has checked them, so treat the doorway rows as provisional until someone labels those clips blind
([how](recording-protocol.md#5-have-a-second-person-label-the-clips-blind)).

## 9. Deleting runs and sources

**What it does.** Removes a run, or a source with all its runs and its uploaded video.

**When to use it.** To tidy up, or to remove data you no longer want.

**How to use it.**

- A run: on **Overview**, choose it, press **Delete this run**, then **Delete permanently** (or **Keep it**).
- A source: on **Calibration**, choose its clip, press **Delete this source**, then **Delete permanently**.

**What you see.** Nothing is deleted until you confirm. Afterwards the page returns to its empty state.

![The Overview after a run was deleted](screenshots/overview-after-delete.png)

**How it works.** Deleting a source deletes its runs, their events and corrections, and the uploaded video if no
other source uses it. Finished runs are also deleted automatically after 30 days, and track numbers are forgotten
after a day.

**Limits.** A running run must be stopped first. Deletion cannot be undone; restore from a backup if you need it.

## 10. Backup and restore

**What it does.** Copies the database safely, even while the app is counting, and puts a copy back.

**When to use it.** Before an upgrade, or on a schedule if the counts matter to you.

**How to use it.** From the project folder (there is no button for this):

```powershell
.venv\Scripts\python -m footfall.store.backup backup --db data/footfall.db --to backups/footfall.db
.venv\Scripts\python -m footfall.store.backup verify backups/footfall.db
# with the app stopped:
.venv\Scripts\python -m footfall.store.backup restore --from backups/footfall.db --db data/footfall.db
```

**What you see.** Each command prints what it checked: the schema version and the number of rows in each table.

**How it works.** SQLite's online backup makes a consistent copy while the app writes. A copy is accepted only after
integrity, foreign-key, table and schema checks, and restore refuses a copy written by a newer version
(`backend/src/footfall/store/backup.py`).

**Limits.** Uploaded videos are not in the backup; copy `data/uploads` yourself. Backups are not encrypted.

## 11. Marking crossings yourself

**What it does.** Lets you mark every entry and exit in a video by hand, to create the true answer the counter is
scored against.

**When to use it.** When you record your own clips ([recording protocol](recording-protocol.md)), or to check the
marks that came with the stock clips.

**How to use it.** Open **Mark crossings**.

1. Choose the **Video file**. To check existing marks, also choose them in **Open saved marks**.
2. Enter the **Clip name** from the evaluation manifest and **Your name or initials**, and set the **Doorway line**.
3. Step through the video: Space plays or pauses, the left and right arrows step one frame. Press **I** (or
   **Mark entry (I)**) when someone crosses inwards, **O** for outwards.
4. Remove mistakes with **Remove**, then press **Save marks file**.

**What you see.** The video with the line on it, and **Your marks** in time order with **Go to** buttons.

**How it works.** The video never leaves your browser. The marks file is a list of `{time_ms, direction}` that
`python -m footfall.evaluation.realeval` reads (`src/features/annotate/`).

**Limits.** Set **Frames per second of the video** to the clip's real rate, or frame stepping will be uneven.
