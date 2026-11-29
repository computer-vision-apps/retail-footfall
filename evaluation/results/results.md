# Measured results

Generated from `results.json` by `python -m footfall.evaluation.report`. Do not edit by hand.

A counted crossing matches a true one when it has the same direction and falls within 1.5 s of it. Occupancy drift is sampled every 5.0 s. All clips are synthetic (drawn figures); these numbers describe this method on these scenes only.

## Where these were measured

| Field | Value |
| --- | --- |
| `countingSources` | {'domain/geometry.py': 'e543495dd414e864595b016203f46b753a14990b935bda1af6aef3c6a5579624', 'domain/crossing.py': '8d9d15b26a93237dbf0453c8f7ae63cc9d739679b52a83d18e9e93acad9e358c', 'vision/motion.py': '6792b893642c66a17c59f8b6a775ace2c4dc6c7a601fc801f57c57e97b396a08', 'vision/tracker.py': 'c564f63c5061f27c4de9faad9fb772eb9c8d20c8ba74b9710f52f5e7b715fa61', 'service/config.py': '71c83b033e9cc62ae7d3585ab93235471181547a82e3e11dd194560af16b6302', 'service/pipeline.py': '01051483f17c52ccea5f41d3d81c255549c4ca616ac59c4a4b3d2ac5dca75bcf'} |
| `date` | 2026-11-18T02:37:18+00:00 |
| `command` | python -m footfall.evaluation.experiments --root <repo> --out <repo>\evaluation\results --yolox |
| `revision` | no-commits+uncommitted |
| `os` | Windows-11-10.0.26300-SP0 |
| `cpu` | AMD64 Family 25 Model 116 Stepping 1, AuthenticAMD |
| `logicalCores` | 16 |
| `ramGb` | 33.5 |
| `gpu` | none used (CPU only) |
| `python` | 3.13.15 |
| `opencv` | 4.14.0 |
| `numpy` | 2.5.4 |

## Baseline (motion detector) on every scene

| Scene | Used for | True in/out | Counted in/out | Missed | False | Wrong way | Worst drift | Detector precision | Detector recall | ID switches | Fragments | Unjudged frames | p95 ms/frame |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| clear_single | tuning | 5/4 | 5/4 | 0 | 0 | 0 | 0 | 95% | 98% | 0 | 0 | 0 | 3.5 |
| crowd_occlusion | held-out | 12/12 | 14/14 | 0 | 4 | 0 | 1 | 75% | 64% | 54 | 144 | 0 | 4.6 |
| low_light | held-out | 4/4 | 4/5 | 0 | 1 | 0 | 1 | 88% | 93% | 3 | 13 | 0 | 4.1 |
| empty_lighting | held-out | 0/0 | 0/0 | 0 | 0 | 0 | 0 | — | — | 0 | 0 | 0 | 4.8 |
| loiter_backtrack | tuning | 3/2 | 3/2 | 0 | 0 | 0 | 0 | 94% | 98% | 0 | 0 | 0 | 4.0 |
| fast_low_fps | held-out | 4/4 | 4/4 | 0 | 0 | 0 | 0 | 85% | 97% | 0 | 0 | 0 | 3.5 |
| obstruction | held-out | 3/2 | 3/1 | 1 | 0 | 0 | 1 | 95% | 98% | 1 | 1 | 36 | 4.0 |
| low_res_blur | held-out | 3/3 | 3/3 | 0 | 0 | 0 | 0 | 93% | 97% | 1 | 3 | 0 | 1.8 |
| clip_boundary | held-out | 2/1 | 1/1 | 1 | 0 | 0 | 1 | 37% | 83% | 4 | 4 | 0 | 4.1 |
| rush_hour | sealed | 11/5 | 11/5 | 0 | 0 | 0 | 0 | 91% | 90% | 8 | 16 | 0 | 4.0 |
| side_by_side | sealed | 8/8 | 4/4 | 8 | 0 | 0 | 1 | 63% | 37% | 0 | 64 | 0 | 4.3 |
| slow_walkers | sealed | 3/2 | 3/2 | 0 | 0 | 0 | 0 | 95% | 96% | 0 | 3 | 0 | 4.2 |
| far_small | sealed | 4/4 | 4/4 | 0 | 0 | 0 | 0 | 97% | 98% | 0 | 7 | 0 | 3.6 |
| lighting_flicker | sealed | 3/3 | 3/4 | 0 | 1 | 0 | 1 | 70% | 83% | 3 | 9 | 0 | 4.9 |
| mixed_noise | sealed | 3/3 | 15/12 | 0 | 21 | 0 | 3 | 16% | 61% | 0 | 26 | 0 | 4.4 |

## What changes the answer

Net count error is |counted - true| in each direction, summed over the scenes in each group, out of the true crossings. A miss and a false count in the same direction cancel in it, so the last column lists missed and false counts separately. Lower is better.

### Which point of a person crosses the line

| Setting | Tuning scenes: net count error / true | Held-out scenes: net count error / true | Sealed scenes: net count error / true | Held-out: missed / false counts | Sealed: missed / false counts |
| --- | --- | --- | --- | --- | --- |
| anchor=foot | 0 / 14 | 7 / 54 | 30 / 57 | 2 / 5 | 8 / 22 |
| anchor=center | 0 / 14 | 5 / 54 | 27 / 57 | 7 / 4 | 18 / 13 |

### Hysteresis band and minimum track length

| Setting | Tuning scenes: net count error / true | Held-out scenes: net count error / true | Sealed scenes: net count error / true | Held-out: missed / false counts | Sealed: missed / false counts |
| --- | --- | --- | --- | --- | --- |
| band_fraction=0.0,min_track_frames=1 | 6 / 14 | 13 / 54 | 49 / 57 | 2 / 11 | 8 / 41 |
| band_fraction=0.0,min_track_frames=4 | 6 / 14 | 13 / 54 | 43 / 57 | 2 / 11 | 8 / 35 |
| band_fraction=0.0,min_track_frames=8 | 6 / 14 | 16 / 54 | 36 / 57 | 5 / 11 | 8 / 28 |
| band_fraction=0.02,min_track_frames=1 | 0 / 14 | 7 / 54 | 33 / 57 | 2 / 5 | 8 / 25 |
| band_fraction=0.02,min_track_frames=4 | 0 / 14 | 7 / 54 | 31 / 57 | 2 / 5 | 8 / 23 |
| band_fraction=0.02,min_track_frames=8 | 0 / 14 | 10 / 54 | 26 / 57 | 5 / 5 | 8 / 18 |
| band_fraction=0.04,min_track_frames=1 | 0 / 14 | 7 / 54 | 32 / 57 | 2 / 5 | 8 / 24 |
| band_fraction=0.04,min_track_frames=4 | 0 / 14 | 7 / 54 | 30 / 57 | 2 / 5 | 8 / 22 |
| band_fraction=0.04,min_track_frames=8 | 0 / 14 | 10 / 54 | 26 / 57 | 5 / 5 | 8 / 18 |
| band_fraction=0.08,min_track_frames=1 | 0 / 14 | 5 / 54 | 27 / 57 | 4 / 1 | 9 / 20 |
| band_fraction=0.08,min_track_frames=4 | 0 / 14 | 5 / 54 | 26 / 57 | 4 / 1 | 9 / 19 |
| band_fraction=0.08,min_track_frames=8 | 0 / 14 | 8 / 54 | 22 / 57 | 7 / 1 | 9 / 15 |

### Tracker matching and duplicate suppression

| Setting | Tuning scenes: net count error / true | Held-out scenes: net count error / true | Sealed scenes: net count error / true | Held-out: missed / false counts | Sealed: missed / false counts |
| --- | --- | --- | --- | --- | --- |
| iou_threshold=0.1,distance_gate=0.0,duplicate_radius_fraction=0.0 | 0 / 14 | 4 / 54 | 28 / 57 | 2 / 2 | 9 / 21 |
| iou_threshold=0.1,distance_gate=0.0,duplicate_radius_fraction=0.12 | 0 / 14 | 8 / 54 | 27 / 57 | 7 / 1 | 9 / 20 |
| iou_threshold=0.1,distance_gate=1.5,duplicate_radius_fraction=0.0 | 0 / 14 | 7 / 54 | 34 / 57 | 2 / 5 | 8 / 26 |
| iou_threshold=0.1,distance_gate=1.5,duplicate_radius_fraction=0.12 | 0 / 14 | 4 / 54 | 29 / 57 | 6 / 4 | 8 / 21 |
| iou_threshold=0.15,distance_gate=0.0,duplicate_radius_fraction=0.0 | 0 / 14 | 5 / 54 | 27 / 57 | 3 / 2 | 9 / 20 |
| iou_threshold=0.15,distance_gate=0.0,duplicate_radius_fraction=0.12 | 0 / 14 | 9 / 54 | 26 / 57 | 8 / 1 | 9 / 19 |
| iou_threshold=0.15,distance_gate=1.5,duplicate_radius_fraction=0.0 | 0 / 14 | 7 / 54 | 30 / 57 | 2 / 5 | 8 / 22 |
| iou_threshold=0.15,distance_gate=1.5,duplicate_radius_fraction=0.12 | 0 / 14 | 4 / 54 | 28 / 57 | 6 / 4 | 8 / 20 |
| iou_threshold=0.3,distance_gate=0.0,duplicate_radius_fraction=0.0 | 0 / 14 | 13 / 54 | 12 / 57 | 11 / 2 | 8 / 4 |
| iou_threshold=0.3,distance_gate=0.0,duplicate_radius_fraction=0.12 | 0 / 14 | 17 / 54 | 12 / 57 | 16 / 1 | 8 / 4 |
| iou_threshold=0.3,distance_gate=1.5,duplicate_radius_fraction=0.0 | 0 / 14 | 6 / 54 | 28 / 57 | 3 / 5 | 9 / 21 |
| iou_threshold=0.3,distance_gate=1.5,duplicate_radius_fraction=0.12 | 0 / 14 | 5 / 54 | 26 / 57 | 7 / 4 | 9 / 19 |

### Frame skipping and resolution

| Setting | Tuning scenes: net count error / true | Held-out scenes: net count error / true | Sealed scenes: net count error / true | Held-out: missed / false counts | Sealed: missed / false counts |
| --- | --- | --- | --- | --- | --- |
| stride=2,width=native | 0 / 14 | 10 / 54 | 26 / 57 | 10 / 0 | 10 / 20 |
| stride=3,width=native | 0 / 14 | 16 / 54 | 33 / 57 | 16 / 0 | 11 / 28 |
| stride=1,width=320 | 0 / 14 | 7 / 54 | 9 / 57 | 3 / 4 | 8 / 1 |

## Pretrained detector against the motion baseline

Same frames (every second one) and same counting settings.

| Scene | YOLOX recall | Motion recall | YOLOX precision | Motion precision | Count errors YOLOX / motion | ms per frame YOLOX / motion |
| --- | --- | --- | --- | --- | --- | --- |
| clear_single | 18% | 99% | 97% | 94% | 7 / 0 | 156 / 3.8 |
| crowd_occlusion | 9% | 65% | 93% | 77% | 22 / 3 | 153 / 3.9 |
| low_light | 62% | 95% | 99% | 91% | 1 / 0 | 148 / 3.4 |
| empty_lighting | — | — | — | — | 0 / 0 | 149 / 3.6 |
| loiter_backtrack | 7% | 98% | 100% | 95% | 5 / 0 | 149 / 3.4 |
| fast_low_fps | 0% | 86% | — | 84% | 8 / 5 | 150 / 3.2 |
| obstruction | 26% | 99% | 96% | 96% | 3 / 1 | 148 / 3.3 |
| low_res_blur | 81% | 96% | 96% | 93% | 0 / 0 | 149 / 1.1 |
| clip_boundary | 8% | 73% | 100% | 36% | 3 / 1 | 148 / 3.4 |
| rush_hour | 16% | 89% | 98% | 89% | 14 / 0 | 148 / 3.7 |
| side_by_side | 8% | 38% | 96% | 65% | 16 / 8 | 149 / 3.7 |
| slow_walkers | 24% | 95% | 97% | 95% | 4 / 0 | 149 / 3.4 |
| far_small | 46% | 97% | 100% | 97% | 2 / 0 | 163 / 3.4 |
| lighting_flicker | 26% | 97% | 97% | 92% | 5 / 0 | 170 / 4.6 |
| mixed_noise | 68% | 46% | 99% | 7% | 1 / 18 | 161 / 3.4 |

## Stopping and resuming a run

* Replay from the start was exact at 90 of 90 interruption points.
* A short rewind window was exact at 59 of 90, with 83 crossings counted twice and 45 lost in total.
