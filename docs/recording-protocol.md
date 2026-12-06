# Recording your own evaluation clips

The counter is only as trustworthy as the footage it was measured on. Stock clips and public datasets help, but
your own doorway, recorded the way a real counting camera would see it, is the best test. This page explains how
to record 10–15 short clips, get permission from the people in them, and prepare the files.

## 1. Camera placement

- **Fixed and high.** Mount the camera above head height (2.5–3.5 m) and angle it down at the doorway. Directly
  overhead is best: people rarely hide each other from above. A high side angle works too.
- **Door fully in view.** The whole doorway, plus about one body length of floor on each side of it, must be inside
  the picture. The counter needs to see a person on one side and then on the other.
- **Nothing moves the camera.** Use a tripod, clamp or wall mount. Do not hold the phone. Turn off stabilisation
  and auto-zoom if you can.
- **Avoid strong backlight.** A bright street behind a dark doorway turns people into silhouettes. If you cannot
  avoid it, record it anyway and note it.

## 2. What to record

Record **10–15 clips of 30–90 seconds each** at **720p (1280 × 720) or 1080p**, 25 or 30 frames per second, MP4.
Cover these situations at least once each, and note which clip shows which:

| Situation | Why it matters |
| --- | --- |
| One person at a time walking through | The easy case. If this fails, nothing else will work. |
| Two people side by side | The detector may see one wide person instead of two. |
| A group of three or more | People hide each other; the tracker may swap or lose them. |
| Someone stopping on the line | Standing on the line must not produce repeated counts. |
| Someone stepping in and then back out | A backtrack should count as one entry and one exit, or as nothing. |
| A stroller, trolley or large bag | Extra shapes near a person confuse the detector. |
| Low light (evening, dimmed lights) | Detection confidence drops in the dark. |
| A lighting change (lights switched on or off) | Sudden changes break background-subtraction detectors. |

Record at least two different doorways or camera positions if you can. Clips from one doorway all go into the same
evaluation split, so that the test measures a place the counter has never seen.

## 3. Consent

Only record people who have agreed to it. Put a printed notice at the door while you record, and ask anyone who
appears in a clip whether they agree to it being used. Keep a note of who agreed. If someone says no, delete the clip.

You can use this text for the notice and for the consent note:

> **Video recording for a people-counting test.** We are recording this doorway between [start time] and
> [end time] on [date] to test software that counts how many people walk in and out. The software does not
> recognise faces or identify anyone. The video is used only to measure the counter's accuracy, is stored on
> [whose] computer, is never published, and will be deleted by [date]. Any picture that is shown publicly will
> have heads blurred. If you do not want to appear, tell [name] or walk through after [end time], and we will
> delete any clip you are in. Contact: [email or phone].

## 4. Prepare the files

Remove the audio track and the metadata (GPS position, phone model, recording time) before you copy the files
anywhere. With [FFmpeg](https://ffmpeg.org/):

```bash
ffmpeg -i original.mp4 -an -map_metadata -1 -c:v copy door1-clip01.mp4
```

`-an` drops the audio, `-map_metadata -1` drops the metadata, and `-c:v copy` keeps the video exactly as recorded.
Check the result with `ffprobe door1-clip01.mp4`: it should list one video stream and no audio.

Then:

1. Keep the clips **outside the repository** (for example in `.cache/eval/`, which Git ignores). Never commit them.
2. Open each clip on the **Mark crossings** page in the app, draw the doorway line, and mark every entry and exit.
   Save the marks file.
3. Add the clip to `evaluation/real/manifest.json` with its SHA-256 (`sha256sum door1-clip01.mp4`) and its line,
   put the marks file in `evaluation/real/truth/`, and record the clip in [dataset-register.md](dataset-register.md).
4. Decide whether the doorway is a development or a test location **before** you look at any results for it.

## 5. Have a second person label the clips, blind

Marks made by the person who built the counter, or by the assistant that drafted them, are a draft. The doorway
numbers stay provisional until someone else has marked the same clips without seeing the draft or the counter's
output. The commands below are not part of any deployed app; they only move files around.

1. **Send a request.** `python -m footfall.evaluation.labeling export --out .tmp/request` writes one file with, for each
   clip still waiting for labels, a download address, its SHA-256 and the line to mark against. It contains no
   draft marks and no counter output. `python -m footfall.evaluation.labeling status` lists those clips and what
   each has now.
2. **The labeller marks the clips.** They download the video, open it on the **Mark crossings** page, and type their own
   name in **Your name or initials**. They must not use **Open saved marks to check or continue them (optional)**,
   because that shows someone else's answer. They send back the file the page saves.
3. **Import it.** `python -m footfall.evaluation.labeling import marks.json` accepts the file only if it is for a
   known clip, was marked against the same line, says a person made the marks, and is not by the author of the draft.
   It is kept in `evaluation/real/labels/` next to, never over, the draft.
4. **Compare.** `python -m footfall.evaluation.labeling adjudicate <clip>` pairs each mark with the nearest mark of the
   same direction within 1.5 seconds and writes `evaluation/real/labels/adjudication/<clip>.json`: *agreed*, or
   *disputed* with the marks only one side has. A clip with no draft needs two independent labels.
5. **Adopt.** `python -m footfall.evaluation.labeling adopt <clip>` turns agreed labels into the truth the clip is scored
   against (`evaluation/real/labels/adjudicated/<clip>.truth.json`). For a dispute, a third person marks the clip and you
   pass their file with `--resolution`; the command refuses a resolution from the labeller or the draft's author.

A door clip that nobody has looked at can then be scored once: `python -m footfall.evaluation.realeval --split test
--holdout <clip> --calibration evaluation/real/calibration/threshold.json --out <new file>`. The command refuses a clip
without adjudicated labels (it would use the clip up for nothing) and a clip that was scored before
(`evaluation/real/holdout-log.json` records every attempt before scoring starts).
