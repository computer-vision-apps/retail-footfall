# Counting error versus detection error

**Code:** [`backend/src/footfall/evaluation/metrics.py`](../../backend/src/footfall/evaluation/metrics.py)

A detector can be poor while the counts are right, and a detector can be good while the counts are wrong. Measuring
only one of them tells you little about the other.

## Example 1: half the people missed, totals exactly right

On the test clip `mot17-04`, the person detector found only 53% of the people in the frames scored (recall). People
under 100 pixels tall were found 37% of the time, taller people 90%. Yet the counter's totals were exactly right:
8 entries and 4 exits (one missed entry and one false entry cancelled out). Recall over every person in the picture is not the same as recall where people cross the
line: a count only needs each person to be followed through the few seconds around the line.

## Example 2: almost everyone found, but wrong counts

On `mot17-09`, recall was 96%. The counter still made 2 false exits and missed 1 entry. Finding out why is the
[debug this failure](../../exercises/debug-this-failure.md) exercise.

## Example 3: errors that cancel

Truth: 3 entries. The counter misses one entry and counts one exit as an entry.

| | Entries | Exits |
| --- | --- | --- |
| True | 3 | 1 |
| Counted | 3 | 0 |
| Count error | 0 | 1 |
| Missed / false | 1 missed + 1 false = 2 mistakes | 1 missed |

The entry total looks perfect, but two of the three counted entries are not real matches. The evaluation therefore
matches each counted crossing to a true one (same direction, within 1.5 seconds) and reports **missed** and **false**
counts as well as the count error.

## Which number should a store care about?

- **Count error** is what the dashboard shows. It decides staffing and conversion rate (transactions ÷ visitors).
- **Missed + false** tells you whether a good total was luck.
- **Occupancy drift** adds up every mistake over time, so it gets worse the longer a run goes. Correct it with a
  known head count (for example zero at closing time).
- **Detector precision and recall** tell you whether to fix the camera and detector, or the tracking and the line.
