# Set U, second run: one region dragged per band row (the ordinary use of the app)

Written 2 January 2027, after the whole-image run of `PLAN.md` and its result were known (13 of 93
rows "All boxed"), and before any region has been dragged on a set U scan by any build. Why it is
added: Skye pointed out on seeing that result that whole-image Detect Band is meant only for a blot
with one clear band row on a clean background; the use the app is designed for, and that its guide
shows, is to drag a region round a band row, click Detect Band, and type the lane count when the count
is wrong. This run tests that use. The app is unchanged (v1.1.0); the truth is the locked truth of
`PLAN.md`. The whole-image result stays on record and is reported with this one; the paper says that
this run was added after it. Nothing below is changed after the run.

## The run

- Build: the source of tag v1.1.0 (archive of the tag from GitHub) run with Python on Skye's Mac, the
  window driven by `benchmark/box_placement/app_window.py` (a region is handed over exactly as the
  canvas hands over a dragged region). Before the run this build is checked on the 24 development
  scans against the official application: same boxes and values in `--batch` (largest difference 0).
- The scans stay on the SSD (copies `Uxx.scn`, checked by SHA-256 as before).
- For every marked row with at least one visible band (doubtful rows too), on a scan with its boxes cleared:
  1. **Region**, by rule from the marks of the row, no picture looked at:
     left and right = first and last mark ∓ half the lane spacing of the row (median distance between
     neighbouring marks; a row with one mark takes the median of the scan's other rows, else 28 px);
     top = 12 px above the highest mark of the row, but not past the midpoint to the lowest mark of the
     marked row above; bottom likewise; whole pixels, kept inside the image.
  2. **First**: the region is dragged and Detect Band runs; the app counts the lanes.
  3. **Final**: when the number of boxes is not the number of marked lanes of the row (visible and not
     visible), that number is typed in Lanes, as a user who sees a wrong count does. Otherwise Final = First.
  No box is moved, resized, added or deleted, and no other setting is touched. Each row once.
- Tried first on the three practice scans (development samples) only.

## Scoring (script; `score_roi.py`)

As in `PLAN.md` (mark in a box with 2 px tolerance; own box / shares a box / no box; sensitivity 0 and
4 px), for the marks of the dragged row, with two additions for a region: a box that holds a band of
another marked row is counted ("reaches another marked row"), and a box that holds only bands of other
rows counts as a box on no band of the row.

- Row result "All boxed": every visible band of the row has its own box, no box on no band, no second
  box on a band, and no box that holds a band of another marked row. "Failed": fewer than half of the
  visible bands with their own box. "Part": otherwise.
- **Primary outcome: the share of rows not flagged doubtful that are "All boxed" in Final.** The share
  in First is reported beside it, with how many rows needed Lanes typed.
- Also: bands with their own box, sharing, with none; extra boxes; rows with as many boxes as marked
  lanes; rows with no box; marks "not visible" that lie in a box (apart); doubtful rows apart; the two
  sources apart (counts only for the 2-scan source).
- 95% intervals: bootstrap over scans, 2,000 resamples, seed 20270102. No test, no threshold.

## Limits stated in advance

- The region comes from the truth marks, so it is well placed; a person's region can be worse. The
  box-placement test (1 January 2027) measured what a shift of up to 3 px does on other sets.
- The lane count typed in Final also comes from the truth. Final therefore answers: "given a region round
  the row and the right lane count, is every band boxed once?"
- Box size is not judged: "All boxed" is not "no edit needed". Editing boxes by hand, which the app also
  offers, is not part of this run.
- This run was designed after the whole-image result on the same scans had been seen. The app was not
  changed in between, and the rules above were fixed before any region was dragged.
