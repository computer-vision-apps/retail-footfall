# Exercises

Small functions to write yourself, each with tests that check your answer. They are not part of the app's test
suite or CI, and no solutions are included. Read the matching page in [docs/learning](../docs/learning/) first.

```bash
.venv/Scripts/python -m pytest -m exercise exercises          # Windows
.venv/bin/python -m pytest -m exercise exercises              # Linux / macOS
.venv/Scripts/python -m pytest -m exercise exercises -k iou   # one exercise at a time
```

Every test fails until you replace the `raise NotImplementedError` in `exercises.py` with your own code.

| Exercise | Function | Background |
| --- | --- | --- |
| 1. Overlap of every pair of boxes | `iou_matrix` | [Hungarian assignment](../docs/learning/hungarian.md) |
| 2. One Kalman step | `kalman_predict`, `kalman_update` | [Kalman filter](../docs/learning/kalman.md) |
| 3. Matching with a gate | `match_with_gate` | [Hungarian assignment](../docs/learning/hungarian.md) |
| 4. Which side of the line? | `side_of_line` | [ID switches and double counts](../docs/learning/id-switches.md) |
| 5. How wrong were the counts? | `count_error` | [Counting error vs detection error](../docs/learning/counting-vs-detection.md) |
| 6. Debug this failure | (a question, no code) | [debug-this-failure.md](debug-this-failure.md) |
