# Dataset and model register

Every piece of third-party footage, annotation and model weights the project uses is listed here with its source
and licence. Nothing in this table is committed to Git: `python -m footfall.evaluation.fetch` downloads it into
`.cache/eval/` and checks each file against the SHA-256 pinned in
[evaluation/real/manifest.json](../evaluation/real/manifest.json). Licences were checked on 2026-11-29.

## Footage

| Clip | Source | Owner | Licence and allowed use | Attribution | Redistribution |
| --- | --- | --- | --- | --- | --- |
| `mot17-02`, `mot17-04`, `mot17-09` | [MOT17 training set](https://motchallenge.net/data/MOT17/) (raw videos and `MOT17Labels.zip`) | MOTChallenge; MOT17-02 footage originally from [vimeo.com/60139361](https://vimeo.com/60139361) | CC BY-NC-SA 3.0: non-commercial research and teaching only | Required: cite Milan et al., "MOT16: A Benchmark for Multi-Object Tracking", arXiv:1603.00831 (2016) | Not done. ShareAlike would apply to anything derived from it, so derived truth files are generated locally and never committed. |
| `pexels-6641527` | [Pexels](https://www.pexels.com/video/people-going-inside-a-store-with-automatic-sliding-doors-6641527/) | Casey Whalen | [Pexels License](https://www.pexels.com/license/): free to use and modify, including in apps | Not required; given here and in the README | Not allowed as a standalone file or on other stock sites. |
| `pexels-6641343` | [Pexels](https://www.pexels.com/video/a-person-entering-a-commercial-establishment-6641343/) | Casey Whalen | Pexels License | Not required | As above. |
| `pexels-37563067` | [Pexels](https://www.pexels.com/video/commuters-at-dubai-internet-city-metro-entrance-37563067/) | Travel Oyo | Pexels License | Not required | As above. |
| `pexels-39905194` | [Pexels](https://www.pexels.com/video/entrance-at-farmfoods-grocery-store-39905194/) | Altaf Shah | Pexels License | Not required | As above. |
| `pexels-4352807` | [Pexels](https://www.pexels.com/video/people-waiting-at-the-shop-front-while-raining-4352807/) | Davron Usmonov | Pexels License | Not required | As above. |
| `pexels-3647789` | [Pexels](https://www.pexels.com/video/pedestrians-passing-by-a-storefront-3647789/) | George Morina | Pexels License | Not required | As above. |

The Pexels License forbids showing identifiable people "in a bad light or in a way that is offensive". The project
only counts people and never identifies them, and every published picture made from these clips has heads
pixelated.

## Annotations

| Clip | Ground truth | Made by | Checked by a person |
| --- | --- | --- | --- |
| `mot17-*` | Crossings derived from MOT17's human-annotated boxes and identities, using the lines in the manifest (`footfall/evaluation/mot17.py`) | MOTChallenge annotators (boxes); derivation rule written for this project | Boxes: yes, by the dataset authors |
| `pexels-6641527`, `pexels-6641343` | `evaluation/real/truth/*.truth.json`, `{time_ms, direction}` marks | The AI coding assistant, from frame strips with the line drawn in | **No.** Open them on the Mark crossings page to check them. |
| `pexels-37563067` | As above, marked as low confidence (glass doors hide people) | The AI coding assistant | **No** |
| `pexels-39905194`, `pexels-4352807`, `pexels-3647789` | None yet | None | Not applicable |

A second person's blind labels would go in `evaluation/real/labels/` (see
[recording-protocol.md](recording-protocol.md#5-have-a-second-person-label-the-clips-blind)). **There are none yet**, and a
test fails if a label appears there without its independent file and adjudication record.

The dev/test split is frozen in [evaluation/real/split.json](../evaluation/real/split.json): clips from one location
are always in the same split, and the truth files are hashed so a later edit is detected by the tests.

## Models

| Model | Source | Licence | SHA-256 |
| --- | --- | --- | --- |
| YOLOX-s, `object_detection_yolox_2022nov.onnx` | [OpenCV Zoo on Hugging Face](https://huggingface.co/opencv/object_detection_yolox) | Apache-2.0 | `c5c2d13e59ae883e6af3b45daea64af4833a4951c92d116ec270d9ddbe998063` |

Ultralytics packages and weights (AGPL-3.0) are not used.
