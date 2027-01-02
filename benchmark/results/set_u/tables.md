# Detect Band on the test set, scored by script (rules: PLAN.md)

Scans: 40. A marked centre counts as in a box when it lies in the box or at most 2 px outside it. 95% CI: bootstrap over scans (2000 resamples, seed 20270102).

## Main result: rows not flagged doubtful

Scans 40, band rows 93, visible bands 534.

| Measure | Count | % (95% CI) |
|---|---|---|
| Rows: All boxed | 13 of 93 | 14.0 (6.6–23.5) |
| Rows: Part | 17 of 93 | 18.3 (8.8–29.4) |
| Rows: Failed | 63 of 93 | 67.7 (53.4–79.0) |
| Visible bands: own box | 179 of 534 | 33.5 (22.0–47.2) |
| Visible bands: shares a box | 174 of 534 | 32.6 (19.7–45.3) |
| Visible bands: no box | 181 of 534 | 33.9 (23.3–44.8) |
| Rows with the right number of boxes | 23 of 93 | 24.7 (14.4–35.6) |

## By source: collaboration folder (second imager)

Scans 38, band rows 90, visible bands 510.

| Measure | Count | % (95% CI) |
|---|---|---|
| Rows: All boxed | 12 of 90 | 13.3 (6.1–22.4) |
| Rows: Part | 15 of 90 | 16.7 (7.5–28.1) |
| Rows: Failed | 63 of 90 | 70.0 (55.7–81.4) |
| Visible bands: own box | 157 of 510 | 30.8 (19.8–44.4) |
| Visible bands: shares a box | 174 of 510 | 34.1 (20.1–46.9) |
| Visible bands: no box | 179 of 510 | 35.1 (23.9–46.9) |
| Rows with the right number of boxes | 22 of 90 | 24.4 (13.7–36.3) |

## By source: own imager

Scans 2, band rows 3, visible bands 24.

| Measure | Count | % (95% CI) |
|---|---|---|
| Rows: All boxed | 1 of 3 | 33.3 (0.0–100.0) |
| Rows: Part | 2 of 3 | 66.7 (0.0–100.0) |
| Rows: Failed | 0 of 3 | 0.0 (0.0–0.0) |
| Visible bands: own box | 22 of 24 | 91.7 (88.9–100.0) |
| Visible bands: shares a box | 0 of 24 | 0.0 (0.0–0.0) |
| Visible bands: no box | 2 of 24 | 8.3 (0.0–11.1) |
| Rows with the right number of boxes | 1 of 3 | 33.3 (0.0–100.0) |

## Rows flagged doubtful (reported apart)

Scans 40, band rows 6, visible bands 42.

| Measure | Count | % (95% CI) |
|---|---|---|
| Rows: All boxed | 0 of 6 | 0.0 (0.0–0.0) |
| Rows: Part | 0 of 6 | 0.0 (0.0–0.0) |
| Rows: Failed | 6 of 6 | 100.0 (100.0–100.0) |
| Visible bands: own box | 1 of 42 | 2.4 (0.0–11.0) |
| Visible bands: shares a box | 2 of 42 | 4.8 (0.0–21.9) |
| Visible bands: no box | 39 of 42 | 92.9 (67.1–100.0) |
| Rows with the right number of boxes | 0 of 6 | 0.0 (0.0–0.0) |

## Per scan

| Measure | Value |
|---|---|
| Boxes on no band: total; mean per scan (95% CI); scans with any | 62; 1.55 (0.97–2.17); 23 of 40 |
| Boxes on no band, in a marked row: total; mean per scan (95% CI); scans with any | 55; 1.38 (0.82–1.98); 21 of 40 |
| App rows with no marked row: total; mean per scan (95% CI); scans with any | 2; 0.05 (0.00–0.12); 2 of 40 |
| Boxes in app rows with no marked row: total; mean per scan (95% CI); scans with any | 7; 0.17 (0.00–0.45); 2 of 40 |
| Scans with bands marked on which nothing was boxed | 2 of 39 |
| Scans marked 'no measurable band': boxes drawn on each | 4 |
| Scans the app did not export | U24 (nothing boxed), UR08 (nothing boxed) |

## Bands marked 'not visible' (counted apart)

17 marks: 1 lie in a box, 16 have none.

If these lanes had to be boxed as well: All boxed 13 of 93 rows (14.0%).

## Sensitivity to the tolerance

| Tolerance (px) | Rows All boxed | Visible bands with their own box | Boxes on no band |
|---|---|---|---|
| 0 | 13 of 93 (14.0%) | 182 of 534 (34.1%) | 63 |
| 2 (rule) | 13 of 93 (14.0%) | 179 of 534 (33.5%) | 62 |
| 4 | 12 of 93 (12.9%) | 174 of 534 (32.6%) | 61 |
