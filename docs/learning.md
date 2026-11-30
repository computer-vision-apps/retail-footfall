# Learning: the computer vision behind Retail Footfall

Seven short pages, each with worked numbers and a link to the code that does it. Read them in order the first time.

| Page | What you will understand |
| --- | --- |
| [Letterboxing, confidence and NMS](learning/letterbox.md) | How a frame becomes the detector's input, and what the two detector thresholds do |
| [The Kalman filter](learning/kalman.md) | The predict and update steps, with one person's position worked through |
| [Hungarian assignment](learning/hungarian.md) | Why matching the best pair first can lose a person, and what optimal assignment does instead |
| [ByteTrack](learning/bytetrack.md) | The two-stage association that keeps half-hidden people on their track |
| [ID switches and wrong counts](learning/id-switches.md) | How a tracking mistake becomes a counting mistake |
| [MOTA versus IDF1](learning/mota-vs-idf1.md) | Two tracking scores, and which one matters for counting |
| [Counting error versus detection error](learning/counting-vs-detection.md) | Why a poor detector can count well, and a good one badly |

## The pipeline in one picture

```mermaid
flowchart LR
  F[Frame] --> L[Letterbox to 640x640] --> Y[YOLOX-s: boxes and scores]
  Y --> N[Non-maximum suppression]
  N --> K[Kalman predict] --> H[Hungarian match, then a second pass for unsure boxes]
  H --> U[Kalman update] --> C[Crossing engine: signed side, band, track age]
  C --> E[Counted IN or OUT]
```

## Exercises

[`exercises/`](../exercises/) has functions to write yourself, with tests that fail until your answer is right, and a
real failure to debug. No solutions are included. Run them with `pytest -m exercise exercises`.

## Check your understanding

1. A 1920×1080 frame is letterboxed for YOLOX. What is the scale factor, and where does a box at (320, 100)–(400,
   300) in the square land in the frame?
2. Two people walk shoulder to shoulder and only one is counted. Which threshold would you look at first, and what
   would you watch for if you changed it?
3. A track's position variance is 9 and the detector's is 1. Roughly how far does the update move towards the
   measurement?
4. Why can MOTA hardly change while the counts get much worse?
5. The counts on a clip are exactly right. Name two reasons that is not proof the counter works on that door.
