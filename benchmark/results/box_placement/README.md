# Box-placement test on WB Analyzer Pro 1.1.0 (Protocol 3, part B)

Run 1 January 2027 on tag `v1.1.0` (8f0a127), by the rules of
`benchmark/box_placement/PLAN.md`, committed in 115823a before any route was run. Sets U and T
were not used. The P1 comparison with Skye's ImageJ values is in `p1/`.

The question: how far does a lane ratio move when the person's placement moves by 1 to 3
pixels? Δ = 100 × (lane ratio moved / lane ratio unmoved − 1), lanes 2..n against lane 1 of
their row. No margin is applied (PLAN.md): the test reports sizes of change, not a pass.

## Routes

- **A** App, as it is used: one region per band row dragged in the real window, each side of the
  region moved by −3..+3 px (uniform), 100 draws per image; Detect Band places the boxes.
- **B** App, boxes edited by hand: x, y, width, height of every box each ±k px, measured by the
  app's own code (`three_ways.app_measure`), 200 draws per k.
- **C** ImageJ 1.54p Gel Analyzer macro: x of each lane rectangle ±k, shared width ±k, 200 draws per k.
- **D** ImageJ Gel Analyzer: each end of the hand-drawn base line ±k rows, 200 draws per k
  (Python port of the macro's area; it differs from the macro by at most 1.3 × 10⁻⁵ at zero shift).

k = 1, 2, 3 px. Sets: made-up (50 blots, 10 designs), added bands (51 rows on 20 scans), dev
scans (21 scans), P1 (12 blots). 95% CI: cluster bootstrap, 2,000 resamples, seed 20270101,
clusters = design / source scan / scan / blot.

## Result

Route A, the app's ordinary route (dragged region moved by up to 3 px on each side):

| Set | band-draws | lane ratio exactly unchanged | changed > 1% | changed > 10% | largest | rows with every box unchanged | bands lost | images unchanged in all 100 draws |
|---|---|---|---|---|---|---|---|---|
| made-up | 63,500 | 100% | 0% | 0% | 0 | 100% | 0% | 50 of 50 |
| added | 19,641 | 99.3% | 0.2% | 0% | 4% | 95.5% | 0.9% | 38 of 51 |
| dev scans | 15,278 | 93.9% | 3.8% | 1.3% | 62% | 88.1% | 2.5% | 14 of 21 |
| P1 | 9,583 | 89.1% | 6.0% | 2.6% | 540% | 85.6% | 1.1% | 9 of 12 |

Median |Δ| is 0 in all four sets (95% CI 0 to 0); the 90th percentile is 0 (made-up, added),
0 (0 to 0.05, dev scans) and 0.12% (0 to 1.41, P1). The change is not spread evenly: most images
never change, and a few change often (the least stable image kept 57% / 61% / 38% of its
row-draws unchanged in added / dev scans / P1). "Bands lost" = a reference box with no box of
IoU ≥ 0.5 in the draw; Δ is taken over matched bands only.

All routes, median and 90th percentile of |Δ| in % (95% CI). Full table with counts: `tables.md`;
figure: `box_placement.png`.

| Set | Route | k | median abs Δ % | P90 abs Δ % |
|---|---|---|---|---|
| made-up | A | ±3 (uniform) | 0.00 (0.00–0.00) | 0.0 (0.0–0.0) |
| made-up | B | 1 | 0.43 (0.34–0.59) | 1.5 (1.0–2.2) |
| made-up | B | 2 | 1.40 (1.15–1.71) | 4.5 (3.7–5.7) |
| made-up | B | 3 | 2.94 (2.49–3.50) | 12.2 (10.3–15.4) |
| made-up | C | 1 | 0.08 (0.05–0.19) | 0.8 (0.2–1.6) |
| made-up | C | 2 | 0.21 (0.14–0.44) | 1.3 (0.5–2.2) |
| made-up | C | 3 | 0.38 (0.27–0.75) | 1.8 (1.2–2.7) |
| made-up | D | 1 | 0.20 (0.14–0.39) | 2.0 (0.6–4.3) |
| made-up | D | 2 | 0.43 (0.30–0.77) | 4.0 (1.3–8.3) |
| made-up | D | 3 | 0.85 (0.61–1.33) | 6.4 (2.3–13.0) |
| added | A | ±3 (uniform) | 0.00 (0.00–0.00) | 0.0 (0.0–0.0) |
| added | B | 1 | 7.77 (5.73–10.21) | 82.1 (47.7–132.2) |
| added | B | 2 | 17.34 (15.03–19.78) | 129.9 (90.6–202.1) |
| added | B | 3 | 39.80 (33.63–45.05) | 204.8 (144.5–279.3) |
| added | C | 1 | 7.07 (5.50–8.59) | 47.3 (35.0–57.8) |
| added | C | 2 | 8.83 (7.40–11.45) | 59.5 (44.6–76.6) |
| added | C | 3 | 16.34 (13.85–18.97) | 78.3 (60.2–89.1) |
| added | D | 1 | 17.98 (14.28–21.89) | 85.9 (69.6–116.5) |
| added | D | 2 | 33.53 (29.48–38.64) | 172.4 (121.6–248.5) |
| added | D | 3 | 47.81 (43.84–51.92) | 161.5 (109.5–226.5) |
| added (vs strongest) | A | ±3 (uniform) | 0.00 (0.00–0.00) | 0.0 (0.0–0.0) |
| added (vs strongest) | B | 1 | 3.23 (2.87–3.70) | 29.0 (22.1–36.9) |
| added (vs strongest) | B | 2 | 10.74 (9.86–11.56) | 46.1 (38.7–56.2) |
| added (vs strongest) | B | 3 | 26.15 (23.33–28.39) | 108.2 (100.6–115.9) |
| added (vs strongest) | C | 1 | 2.75 (2.38–3.30) | 27.8 (21.5–37.5) |
| added (vs strongest) | C | 2 | 5.24 (4.38–5.99) | 30.0 (24.2–36.6) |
| added (vs strongest) | C | 3 | 7.90 (6.85–8.91) | 37.5 (31.7–44.4) |
| added (vs strongest) | D | 1 | 8.32 (7.23–9.58) | 43.8 (39.4–48.2) |
| added (vs strongest) | D | 2 | 20.70 (18.76–22.47) | 71.1 (66.7–74.5) |
| added (vs strongest) | D | 3 | 37.26 (33.25–41.19) | 86.8 (84.7–89.6) |
| dev scans | A | ±3 (uniform) | 0.00 (0.00–0.00) | 0.0 (0.0–0.1) |
| dev scans | B | 1 | 5.13 (3.33–7.56) | 26.8 (20.1–33.8) |
| dev scans | B | 2 | 12.04 (8.94–15.65) | 61.9 (42.5–83.3) |
| dev scans | B | 3 | 24.40 (19.21–30.17) | 139.3 (100.2–214.0) |
| dev scans | C | 1 | 1.51 (1.06–2.49) | 13.0 (5.3–21.4) |
| dev scans | C | 2 | 3.97 (2.82–5.81) | 25.3 (12.3–31.9) |
| dev scans | C | 3 | 7.51 (5.63–10.69) | 37.5 (18.4–52.2) |
| dev scans | D | 1 | 2.78 (1.83–4.10) | 13.9 (8.1–20.1) |
| dev scans | D | 2 | 5.74 (3.76–8.52) | 34.3 (17.3–59.7) |
| dev scans | D | 3 | 8.83 (6.06–13.55) | 65.6 (30.8–96.7) |
| P1 | A | ±3 (uniform) | 0.00 (0.00–0.00) | 0.1 (0.0–1.4) |
| P1 | B | 1 | 3.60 (2.94–4.55) | 14.4 (9.3–28.7) |
| P1 | B | 2 | 8.51 (6.92–10.84) | 34.0 (21.9–64.5) |
| P1 | B | 3 | 20.04 (15.08–27.72) | 104.3 (69.3–152.1) |
| P1 | C | 1 | 2.58 (1.74–3.82) | 9.3 (7.5–13.9) |
| P1 | C | 2 | 3.68 (2.98–4.58) | 11.1 (8.7–14.9) |
| P1 | C | 3 | 6.26 (5.34–7.32) | 20.1 (16.7–22.9) |
| P1 | D | 1 | 3.31 (2.32–4.79) | 11.8 (7.5–17.2) |
| P1 | D | 2 | 6.05 (3.72–9.08) | 23.3 (14.9–31.6) |
| P1 | D | 3 | 8.38 (5.58–12.78) | 38.1 (23.5–48.4) |

In words: a hand edit of an app box (B) or a hand-drawn ImageJ base line (D) moves a lane
ratio by a few percent per pixel on real scans (dev scans, k = 1: B 5.1%, D 2.8%, C 1.5%;
P1: B 3.6%, D 3.3%, C 2.6%), and several times that at the 90th percentile. On clean made-up
blots all three stay under 1% at k = 1. The app's ordinary route (A) does not pass the
person's pixels on to the boxes in most draws.

## How to read it, and what it does not show

- A and B-D do not move the same thing. In A the person drags a region and the rule places the
  boxes; in B-D the person's own line or box is what is measured. The fair statement is "in the
  app's ordinary route a 3-px difference in the drag usually changes nothing; a hand-placed
  box or base line carries the difference into the ratio". It is not "the app is k times more
  stable than ImageJ" on like-for-like input: B shows the app's values are at least as
  sensitive as ImageJ's once its boxes are edited by hand (the Detect Band box is tight, 80% of
  the band's profile area).
- A draws each side from −3..+3 (so 0 is possible); B-D move by exactly ±k.
- A can only score the bands Detect Band boxed: on the added set 252 of 408 bands (the faint
  ones are not boxed), so A's added-set numbers cover stronger bands than B-D's.
- The dev scans were used while the app was developed (in-sample). P1 and the added bands were
  not tuned on, but the added bands sit on dev scans.
- Added bands, "lane 1": lane 1 of an added row is the strongest band in half of the rows and
  the faintest (0.5 × pixel noise or less) in the other half, so the ratio against lane 1 is
  dominated by noise in the denominator. The rows "added (vs strongest)" give the same measure
  against the strongest band of the row, with a table by band strength in `tables.md`. This
  second table is an addition, not in PLAN.md.
- "No value" (in `tables.md`): band-draws whose ratio could not be formed (area 0 or not
  returned); they are counted and left out. Largest share: 1.1% (dev scans, B, k = 3).
- Nothing here says which value is closer to the truth. Where the truth is known (made-up,
  added), `tables.md` gives the error before → after the move.

## Departures from PLAN.md and events of the run

1. Route A: 100 draws per image, not 200 (cut after a timing pilot, before the run; in PLAN.md).
2. Route C: the macro is called on at most 600 boxes at a time (speed only; same draws).
3. Route A was stopped twice by restarts of the cloud machine before any of its output had
   been saved or looked at. It was restarted from the first image with the same seed, and now
   keeps every draw (`box_placement.py`), so the stored draws are those of one uninterrupted
   run: 134 images × 101 runs, checked for gaps and duplicates.
4. `summary.py` was changed after a first look at B-D's summary (not at A): it now leaves out
   and counts band-draws with no value (the first version returned "nan" for one cell), groups
   the added bands by their step instead of per scan, and adds the "vs strongest" table. The
   measure, the draws, the clusters and the bootstrap were not changed.

## Files

- `summary.csv`, `tables.md`, `added_by_strength.csv`, `box_placement.png`
- Every band-draw (`changes_<route>_<set>.csv.gz`) and route A per row and draw (`region_rows.csv.gz`) are not in the
  repository (29 MB); `summary.py` rebuilds them from the draws.
- Scripts: `benchmark/box_placement/` (`box_placement.py`, `app_window.py`, `summary.py`)
- Raw draws (boxes and values of every draw) are not in the repository (size); they are rebuilt by the scripts.
