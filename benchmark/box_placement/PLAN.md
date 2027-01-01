# Box-placement test and P1 comparison: rules fixed before the run

Written 1 January 2027, 2:30 PM Toronto, before any result of either test was computed.
Committed and pushed before the run; the commit hash of this file is the record. After the
run nothing below is changed. Anything that turns out to be unclear during the run is
settled in the way that is stated here, and any departure is listed under "Departures" in
the results README, with its reason.

Code measured: tag `v1.1.0` (8f0a127). The branch differs from the tag only in `benchmark/`
(`git diff v1.1.0 -- . ':!benchmark'` is empty).

Sources of the rules: Protocol 3 Part B of `WB_validation_protocols_draft2.md` (the same text
as the Claude Doc "WB Analyzer Pro: validation protocols", checked 1 January 2027), the
definitions of 1 January 2027 in that Doc, and Protocol 1 (P1) with `P1_blot_list.csv` of
25 December 2026.

## Part 1. Box-placement test (Protocol 3 Part B)

It is a simulation of placement sensitivity, not a study of how people place boxes.

### Images

| Set | Images | Band rows | Reference boxes | Cluster for the CI |
|---|---|---|---|---|
| Made-up blots | the 50 blots of `make_synthetic.py` (seed in the script) | 100 (Target, Loading) | the app's boxes of `imagej_three_ways_v1.1.0/syn.csv` | the 10 designs (S01–S10; a design and its four noisy copies are one cluster) |
| Added bands | the 51 rows of eight added bands on 20 dev scans (scan 03 left out: true amount 0) | 51 | the placed boxes of `added.csv` (408 bands) | the source scan (20) |
| Dev scans | the 21 of the 24 raw dev scans that hold a band row | 60 | the app's boxes of `real.csv` (234) | the scan (21) |
| P1 blots | the 12 blots of Protocol 1 | 18 | the app's boxes of the unmoved P1 regions (Part 2) | the blot (12) |

No scan of set U or set T is opened. Images are rebuilt from the raw .scn by the scripts of
`three_ways.py` (the added images were checked to reproduce every box and true amount of
`added.csv`).

### The four routes and the values in square brackets (now fixed)

A shift of size k moves a quantity by exactly +k or −k pixels, the sign drawn with equal
chance, each quantity by itself. k = 1, 2, 3.

| Route | What moves | Draws | Value read |
|---|---|---|---|
| A. App, Detect Band on a dragged region | each of the four sides of each region by an integer drawn uniformly from −3 to +3 (independently per side) | 100 per image (every row of the image moved in each draw) | Band intensity (net volume) of the real window (`_on_quant_region_drawn`, lanes counted by the app, no typed lane count) |
| B. App, boxes edited by hand | x, y, width and height of every box, each ±k | 200 per image per k | `three_ways.app_measure` (the app's measuring code, `as_measured()`), all boxes of the image together, baseline placed again by the rule |
| C. ImageJ macro, lane rectangle | x of each lane ±k; one width change ±k shared by all lanes of the row | 200 per image per k | `gel_dips` of `imagej_three_ways.ijm` run in ImageJ 1.54p |
| D. ImageJ, base-line ends | the upper and the lower end of each base line, each ±k rows | 200 per image per k | the area of `gel_dips` recomputed in Python from the same lane profile with the moved ends (port checked to reproduce `gel_dips` at zero shift to 0.1%, else this route is run in the macro) |

Draw counts: the proposal was 200 per row. Route A was cut to 100 per image after the
timing pilot of 1 January 2027 (0.8–2.1 s per region in the real window; about 2.5 hours on
4 cores at 100 draws), before any result was seen. Routes B–D keep 200.

Seed: `numpy.random.default_rng(20270101)`, one generator per route and set, draws made in
the order of the sorted image names.

### Reference (unmoved) regions for route A

For a row of reference boxes: x from the leftmost box edge minus half the median box width to
the rightmost edge plus half the median box width; y from the top edge minus half the median
box height to the bottom edge plus half the median box height. A side is then pulled in so
that it stays at least 4 pixels from any box of another row (or, on the added images, any
box the batch found on the source scan) that it would otherwise reach, but never inside the
row's own boxes; and clipped to the image. On the P1 blots the regions are those of Part 2.
The rows of an image are dragged one after another, top to bottom, after "Clear boxes".

### Matching boxes and the lane ratio

- Lane ratio: band / band in lane 1 (the leftmost box) of its row.
- Change: Δ = 100 × (ratio moved / ratio unmoved − 1), in %, for lanes 2 and above.
- Route A: each box of the unmoved result is matched to the moved box with the largest
  overlap (intersection over union); below 0.5 it is lost in that draw. A draw "leaves the
  boxes unchanged" for a row when every box of the row is found at the same x, y, width and
  height and no box is added.
- Bands whose unmoved value is not above 0 are left out, with their whole row when it is
  lane 1. Counts are reported.

### What is reported

For each set, route and k (route A: its one spread):
1. route A only: share of row-draws with unchanged boxes; share of bands lost;
2. median and 90th percentile of |Δ| over all band-draws;
3. on the made-up blots and the added bands: median absolute error of the lane ratio against
   the true ratio, unmoved and moved; the added bands also by the eight strengths (peak 64 to
   0.5 times the pixel noise);
4. 95% interval of the median and the 90th percentile of |Δ| by a cluster bootstrap over the
   units of the table above (2,000 resamples, seed 20270101, percentile interval).

No equivalence margin applies: this test asks how far a value moves, not whether two methods
agree with the truth. The realistic size of a placement change (Skye's session 1 vs session 2
of Part A) does not exist yet and is not reported.

## Part 2. P1: app vs Skye's ImageJ measurements

### Inputs

- Skye's values: `P1-xx_rowA_results.csv` / `_rowB_results.csv` in the SSD folder
  `WB-paper/validation/P1_ImageJ/results/` (18 rows, 113 areas, ImageJ 1.54u, Gel Analyzer,
  25 December 2026). Read only; never changed. `P1-01_rowA_results_v1_6values_superseded.csv`
  is not used.
- App: WB Analyzer Pro 1.1.0 opening the raw .scn of each blot (checked pixel for pixel equal
  to the TIFF Skye measured).

### The app's steps (fixed)

One region per row in the list below, dragged in the real window after "Clear boxes", top to
bottom. y is the row range of `P1_blot_list.csv`; x was read off the image around the lanes
to be measured (before any app value), about half a lane beyond the outer lanes.

| Blot | Row | Region x0–x1, y0–y1 | Lanes |
|---|---|---|---|
| P1-01 | A / B | 62–235, 0–42 / 62–235, 92–136 | 5 / 5 |
| P1-02 | A / B | 45–238, 46–92 / 45–238, 155–200 | 6 / 6 |
| P1-03 | A / B | 45–280, 44–100 / 45–280, 192–244 | 7 / 7 |
| P1-04 | A+B (one region) | 40–318, 42–108 | 8 and 8 |
| P1-05 | A | 78–303, 70–128 | 7 |
| P1-06 | A | 55–300, 22–68 | 8 |
| P1-07 | A | 52–262, 130–172 (marker lane on the left left out) | 7 |
| P1-08 | A / B | 75–325, 100–146 / 75–325, 192–232 | 7 / 7 |
| P1-09 | A | 32–166, 118–162 (left group only) | 4 |
| P1-10 | A / B | 35–240, 6–52 / 35–240, 126–172 | 6 / 6 |
| P1-11 | B | 45–220, 120–158 | 5 |
| P1-12 | A | 195–455, 198–238 | 4 |

- Lane count: counted by the app. When the row used does not hold the known number of boxes,
  the known count is typed in Lanes (the app places that image's regions again) and this is
  recorded. No box is edited.
- Row used when a region gives more than one band row: P1-04, the upper row = A and the lower
  = B (if only one row comes out, the region is dragged again as two, y 42–77 and 77–108,
  and this is recorded); P1-03 A, P1-08 A and B, P1-11 B: the upper row (the target named in
  the P1 notes); any other blot: the row with the most boxes, a tie going to the upper.
- Lanes: app boxes of the row from left to right = Skye's lanes 1 to n. A row whose box count
  still differs from n is left out and reported.
- Value: Band intensity (net volume).

### Measures

- Primary: for lanes 2..n of each row, r = value / value of lane 1 (Skye's control lane), and
  d = 100 × (r_app / r_ImageJ − 1), in %. 95 lane ratios.
- Secondary: the same against the lane that is strongest in Skye's values for that row
  (that lane left out).
- Reported: median |d|, median d, 90th percentile of |d|, and mean and SD of
  log2(r_app / r_ImageJ); 95% intervals by a cluster bootstrap over the 12 blots (2,000
  resamples, seed 20270101, percentile); a table per row; a figure of r_app against
  r_ImageJ and of d by row.
- Left out: empty or non-positive values on either side (none in Skye's files).

### No "more accurate" and no ±2 point margin

There is no true amount on these blots, so the result is agreement only: neither value is
called more accurate. The ±2 percentage-point margin of 1 January 2027 was defined for the
paired difference in absolute error against a known truth, bootstrapped over scans. Here
there is no error against truth, and the quantity is a ratio difference whose size depends
on band strength and on where a hand-drawn base line was put, with one operator and one
session. A margin set for a different quantity would not mean the same thing, so none is
applied: the differences and their intervals are reported as they are.
