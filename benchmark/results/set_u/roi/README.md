# Set U, second run: one region dragged round each marked band row (WB Analyzer Pro 1.1.0)

**This run was designed after the whole-image result (`../README.md`) was known.** The whole-image run
followed the wording of Protocol 4 and did not follow the way the application is meant to be used: the
ordinary use is to drag a region round one band row, press Detect Band, and correct the lane count or
the boxes where they are wrong; Detect Band on the whole image is meant only for a blot with a single
clear band row on a clean background. The application was not changed between the two runs. Rules:
`benchmark/set_u/PLAN_ROI.md`, committed in 8d7036e before this run; tried on three development
samples only (4 of 4 rows All boxed).

Run once on 2 January 2027, 12:26–12:28 (Toronto). Build: the source of tag v1.1.0 on macOS 27.2.1
(Python 3.12.12, PySide6 6.11.0), the real main window driven by `benchmark/box_placement/app_window.py`;
on the 24 development scans this set-up gave the same 234 boxes and values as the official macOS
application (largest difference 0). Input: the same 40 checked copies and locked truth as the first run.
For each of the 99 marked rows, on cleared boxes: a region from the marks by the fixed rule (half a lane
spacing beyond the end marks, 12 px above and below, not past the midpoint to the neighbouring marked
row), then Detect Band (**First**: the app counts the lanes); where the number of boxes was not the
number of marked lanes, that number typed in Lanes (**Final**). No box was moved, resized, added or
deleted.

## Result (`roi_tables.md`; rows not flagged doubtful: 93 rows, 534 visible bands, 39 scans)

| Measure | Whole image (first run) | Region, First | Region, Final |
|---|---|---|---|
| **Rows "All boxed"** | 13 of 93, 14.0% (6.6–23.5) | 58 of 93, 62.4% (51.4–73.0) | **66 of 93, 71.0% (60.2–81.2)** (primary of PLAN_ROI.md) |
| Rows "Part" | 17, 18.3% | 24, 25.8% | 22, 23.7% (14.8–33.7) |
| Rows "Failed" | 63, 67.7% | 11, 11.8% | 5, 5.4% (1.1–11.7) |
| Visible bands with their own box | 179 of 534, 33.5% | 434, 81.3% (71.7–90.5) | 482, 90.3% (83.8–95.4) |
| Visible bands sharing a box | 174, 32.6% | 76, 14.2% | 34, 6.4% (1.5–13.3) |
| Visible bands with no box | 181, 33.9% | 24, 4.5% | 18, 3.4% (1.3–5.6) |
| Rows with as many boxes as marked lanes | 23 of 93 | 73 of 93 | 90 of 93 |
| Rows with no box | 31 | 0 | 0 |

95% CI: bootstrap over scans, 2,000 resamples, seed 20270102.

- Lanes typed for 20 of the 93 rows (the app's own lane count was right for 73, 78%). Typing the lane
  count moved 8 rows to All boxed.
- Final, boxes on no band of their row: 43; boxes that also hold a band of another marked row: 35
  (rows closer than a box is tall); bands marked "not visible" that lie in a box: 8 of 17 (6 in First).
- Rows flagged doubtful (apart): 4 of 6 All boxed in First and Final.
- Tolerance 0 / 2 (rule) / 4 px, All boxed: First 64 / 58 / 45, Final 72 / 66 / 52 of 93. The fall at
  4 px comes from boxes of close rows being counted as holding the neighbouring row's marks.
- By source: second imager 63 of 90 rows All boxed in Final (70.0%, 58.9–80.4); own imager 3 of 3.

Description added after the run (not in PLAN_ROI.md):
- The 27 rows not All boxed in Final: 13 have a band sharing a box (in all 13 the box also holds a
  band of the neighbouring marked row), 13 have a band with no box, 16 have a box on no band; 3 have
  every band in its own box and fail only on an extra box.
- Every marked row All boxed on 20 of 39 scans (whole image: 7 of 39).
- Against the whole-image run, row by row: the 13 rows All boxed there are All boxed here; of the 63
  rows Failed there, 37 are All boxed, 21 Part, 5 Failed here.

## What this run does and does not show

- The region and the typed lane count come from the truth marks. A user draws the region by eye and
  knows the lane count, so the run stands for a user who frames the row about as the rule does; it is
  not a measurement of users. How much a region drawn a few pixels differently changes the values is
  the box-placement test (`../../box_placement/`).
- Every marked row was run, target or nonspecific; in use only the target row is measured.
- "All boxed" is not "no edit needed", and box size and the measured values were not judged.
- The rules were written with the whole-image result in view, so this run is reported beside the first
  one and not in its place; the first run stays the outcome of `PLAN.md`.
- Not done: scoring by a person; other tools on this truth.

## Files

`roi_regions.csv` (region per row, boxes after each step), `roi_boxes.csv` (box geometry, IDs only),
`roi_rows_scored.csv`, `roi_tables.md`, `roi_run_log.txt`. Scans, truth marks and pictures stay on the
SSD and are not in the repository.
