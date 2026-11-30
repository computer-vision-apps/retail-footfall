# Debug this failure: a counted exit that never happened

This is a real mistake the counter made on the held-out test clip `mot17-09` (a shopping street filmed from a low
camera, with a virtual line across the walkway; walking right is IN). The default setup is used: YOLOX-s person
detector, ByteTrack, every frame analysed.

## What happened

The true crossings, from MOT17's human-drawn tracks, include no exit before frame 408. The counter reported:

| Frame | Direction | Track |
| --- | --- | --- |
| 164 | OUT | #1 |
| 192 | OUT | #7 |
| 199 | IN | #6 |
| … | … | … |
| 272 | IN | #7 |

So track #7 was counted leaving at frame 192 and entering again at frame 272. A true entry happened at frame 270.
The exits at 164 and 192 have no true crossing anywhere near them.

## Your questions

1. Follow track #7 from frame 150 to 280. Which side of the line is it on, frame by frame? Is it one person all the
   way, or does the number move from one person to another?
2. Explain, with the numbers you printed, exactly which rule in the crossing engine produced the OUT at frame 192.
3. Do the same for track #1 at frame 164. Is it the same kind of mistake?
4. Propose one change to a setting, and one change to the code, that would have prevented these two false exits.
   For each, say which other kind of mistake it could make more likely, and how you would measure that trade-off
   without tuning on the test clips.

## Where to look

- Print the tracks: `python exercises/trace_track.py mot17-09 150 280 --track 7` (and without `--track`).
- Try another tracker on the same detections: add `--tracker sort` or `--tracker greedy`.
- The crossing rules: `backend/src/footfall/domain/crossing.py` (stable sides, the band, `min_track_frames`,
  duplicate suppression) and `backend/src/footfall/domain/geometry.py` (signed distance, span).
- The tracker: `backend/src/footfall/vision/sort.py` and the settings in
  `backend/src/footfall/service/source_config.py`.
- To see the frames themselves, open `.cache/eval/MOT17-09-SDP-raw.mp4` in a video player and step to frame 192
  (6.4 s at 30 fps). MOT17 may be used for research and teaching; do not publish its frames.
- [ID switches and double counts](../docs/learning/id-switches.md) and [ByteTrack](../docs/learning/bytetrack.md).

There is no answer in this repository. Write yours down before you change any code.
