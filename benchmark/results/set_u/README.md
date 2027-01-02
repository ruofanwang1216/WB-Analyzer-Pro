# Set U: Detect Band of WB Analyzer Pro 1.1.0 on 40 scans not opened in development (Protocol 4)

Run once on 2 January 2027, 12:03 (Toronto), by the rules of `benchmark/set_u/PLAN.md`, committed in
8c22feb before the run. Build: the official macOS application of release v1.1.0 (disk image SHA-256
56191092...e1bb, as listed by GitHub), on macOS 27.2.1, `--batch` on copies `U01.scn` ... of the 40
scans (each checked by SHA-256 against its locked truth file; the 40 truth files matched `LOCKED.json`).
Whole image, no region drawn, no box edited. The scans stayed on the SSD. The command ran once and
finished (exit code 1 only says that not every scan was exported).

**Read with `roi/README.md`.** Detect Band on the whole image is not the ordinary use of the application
(Skye, 2 January 2027): it is meant for a blot with one clear band row on a clean background. A second run,
one region dragged round each marked row, was added after this result: 66 of 93 rows All boxed (71.0%).
The number below is the whole-image mode on blots with many close rows, not the accuracy of Detect Band
in ordinary use.

Truth (Skye, locked before the run): 99 band rows (6 flagged doubtful), 576 visible bands (534 in rows
not flagged doubtful), 17 bands marked "not visible", 1 scan flagged "no measurable band". Truth is every
band row Skye can recognise as bands, target or nonspecific.

## Result (`tables.md`; script scoring, the primary outcome of PLAN.md)

| Measure | Count | % (95% CI, bootstrap over scans) |
|---|---|---|
| **Rows "All boxed" (primary)** | 13 of 93 | **14.0 (6.6–23.5)** |
| Rows "Part" | 17 of 93 | 18.3 (8.8–29.4) |
| Rows "Failed" (fewer than half of the bands with their own box) | 63 of 93 | 67.7 (53.4–79.0) |
| Visible bands with their own box | 179 of 534 | 33.5 (22.0–47.2) |
| Visible bands sharing a box with another band | 174 of 534 | 32.6 (19.7–45.3) |
| Visible bands with no box | 181 of 534 | 33.9 (23.3–44.8) |
| Rows with the right number of boxes | 23 of 93 | 24.7 (14.4–35.6) |

- Boxes: 304 on 38 scans; 181 on one band, 59 on several bands, 2 second boxes on a band, 62 on no band
  (1.55 per scan, 0.97–2.17; on 23 of 40 scans; 55 of the 62 in a marked row).
- Nothing boxed on 2 of the 39 scans with bands (U24, UR08). The scan flagged "no measurable band" (U06)
  received 4 boxes.
- App rows with no marked row: 2 (7 boxes), on 2 scans.
- Bands marked "not visible": 1 of 17 lies in a box. Needing them changes no row result (13 of 93).
- Rows flagged doubtful (apart): 0 of 6 All boxed; 39 of their 42 bands have no box.
- Tolerance 0 / 2 (rule) / 4 px: 13 / 13 / 12 rows All boxed.
- By source: second imager, 38 scans, 12 of 90 rows All boxed (13.3%, 6.1–22.4); own imager, 2 scans,
  1 of 3 rows (22 of 24 bands with their own box; too few to interpret).

In words: with Detect Band on the whole image and no region drawn, version 1.1.0 boxed every band of a
row, once and with nothing else, in about one row in seven of this set. This is far below what was seen
on the development samples. "All boxed" is not "no edit needed"; box size was not judged.

## Description of the failures (added after the run; not in PLAN.md, no rule changed)

- 31 of the 93 rows (148 bands, on 19 scans) received no box at all. Of the 62 rows with at least one
  box, 13 are All boxed (21.0%, 10.4–34.0), 17 Part, 32 Failed.
- The 59 boxes on several bands hold 3 marks on average (up to 7): 30 span neighbouring lanes of one
  row (the lane count was too low), 18 hold bands of two or more marked rows (rows one under the
  other boxed as one), 11 both.
- The scans of this set carry more band rows, closer together, than the development samples: 2.5 marked
  rows per scan (up to 8), a quarter of the gaps between neighbouring rows at most 9 px (median 16 px),
  on 348 × 260 px images. The truth counts nonspecific rows; the whole-image Detect Band boxed 7.6 boxes
  per scan for 14.4 marked bands. First marked row of a scan: 9 of 39 All boxed; other rows: 4 of 54.
- Rows per scan against the result: scans with 1 marked row, 5 of 8 rows All boxed; 2 rows, 7 of 34;
  3 or more rows, 1 of 51.
- Every non-doubtful row All boxed on 7 of 39 scans.

These lines describe where the boxes and the marks differ. They are not a second outcome, and the
pictures were not looked at to write them (numbers from the scored tables only).

## What was not done

- Scoring by a person (PLAN.md, secondary): not done. Pictures with the boxes as outlines are on the SSD.
- The app as it is used (one region dragged per band row) was not run on set U: PLAN.md fixed the
  whole-image run. Running it now would be a new analysis on a set whose result is known.
- Image Lab, BandQuant on the same truth: not run here.
- If a rule of Detect Band is changed because of these results, set U is spent.

## Files

- `tables.md`, `rows_scored.csv`, `marks_scored.csv`, `boxes_scored.csv`, `scans_scored.csv`
- `batch_boxes.csv` (box coordinates by ID), `batch_summary.csv`, `run_log.txt`
- Not in the repository (SSD `WB-paper/validation/test-set/set-U-run-v1.1.0/`): the app's full output with
  band intensities and figures, `pictures_for_scoring/`, `pictures_with_marks/`, original file names, the marks.

## Departures

- 2 January 2027, 12:50 (Toronto): `PLAN_ROI.md` and `PLAN_ROI_USER.md` say that all runs on set U are
  reported side by side. As passed on by the project coordinator, Skye decided in the manuscript thread
  that the paper will not show or mention the first two runs (whole image; regions made from the marks
  by rule). The committed rules are not rewritten and the results of both runs stay in this repository
  (`README.md`, `roi/`). The third run (regions drawn by the user) is run as planned.
