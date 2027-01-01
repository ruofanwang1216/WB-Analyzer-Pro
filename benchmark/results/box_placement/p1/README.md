# P1: WB Analyzer Pro 1.1.0 against Skye's ImageJ hand measurement

Run 1 January 2027 on tag `v1.1.0` (8f0a127), by the rules of
`benchmark/box_placement/PLAN.md` (committed in 115823a before the run). Agreement only:
these blots have no known amount, so neither value is called more accurate.

## What was compared

- ImageJ: Skye's Gel Analyzer areas of 25 December 2026 (ImageJ 1.54u, options vertical 2 /
  horizontal 3), 18 band rows of 12 blots, 113 areas, read from her
  `P1-xx_rowA/B_results.csv` (checked by md5, not changed; not copied here).
- App: the raw .scn of each blot (pixel for pixel equal to the TIFF she measured), one region
  per row dragged in the real window (`p1_app.py`), Band intensity (net volume). No box was
  edited. P1-08 and P1-10: the app counted 5 lanes in a row of 7 and 6 (a nearly empty lane),
  so the known count was typed in Lanes, as PLAN.md says. P1-04 gave its two rows from one
  region. All 18 rows then had the known number of boxes; nothing was left out.
- d = 100 × (app lane ratio / ImageJ lane ratio − 1), lanes 2..n against lane 1 (95 ratios).

## Result (`p1_tables.md`)

| Against | n | median abs d | median d | 90th pct abs d | mean log2 (SD) |
|---|---|---|---|---|---|
| lane 1 | 95 ratios, 18 rows, 12 blots | 6.1% (4.0 to 10.4) | +0.5% (−2.3 to +5.7) | 21.9% (16.2 to 34.1) | 0.029 (0.225) |
| strongest lane | 95 | 5.8% (3.5 to 7.7) | +3.6% (+0.8 to +6.3) | 24.4% (13.5 to 32.9) | 0.058 (0.210) |

95% intervals: cluster bootstrap over the 12 blots (2,000 resamples, seed 20270101).

- No overall offset against lane 1 (median d +0.5%, interval holds 0). Against the strongest
  lane the app's ratios are a few percent higher (+3.6%, interval +0.8 to +6.3).
- Half of the ratios agree within 6%; one in ten differs by more than about 22%.
- The rows that differ most: P1-07 (the noisiest blot, background 12,948, noise 548; all
  six ratios +19 to +48%), P1-01 row A (lane 1 is the weakest band of the row, so every ratio
  is 13–21% lower in the app), P1-03 row A lane 4 (−56%; the app's box there is 4 px tall
  against 6 px in the other lanes), P1-08 lanes 2 and 7 and P1-10 row A lane 4 (faint bands,
  +43 to +50%), P1-11 lanes 2 and 5 (+31, +35%; wide IP bands with a shoulder).
- Not pre-specified, descriptive only: where the weaker band of a ratio is under a quarter
  of the row's strongest band (19 ratios), median abs d is 13.7% (90th pct 43.6%); a quarter
  to a half, 7.7% (18.2%); above a half, 4.7% (20.2%).

## Why no ±2 point margin

The margin of 1 January 2027 is for the paired difference in absolute error against a known
truth. Here there is no truth; d is a ratio difference between two measurements, it grows
as bands get fainter, and the ImageJ side is one operator in one session with hand-drawn base
lines. A margin set for another quantity would not mean the same thing here, so the
differences and their intervals are given as they are.

## Files

- `p1_app.csv`: the app's boxes and values (blot IDs only; the scans are not in the repository).
- `p1_values.csv`: app and ImageJ value per lane; `p1_ratios.csv`: every ratio and d.
- `p1_tables.md`: the tables above, per row; `p1_app_vs_imagej.png`: draft figure
  (a, ratio against ratio; b, d by row).

Re-run: `QT_QPA_PLATFORM=offscreen python benchmark/box_placement/p1_app.py P1_SCN_FOLDER p1_app.csv`
then `python benchmark/box_placement/p1_compare.py p1_app.csv IMAGEJ_CSV_FOLDER OUT`.
