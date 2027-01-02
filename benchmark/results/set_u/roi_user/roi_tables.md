# Detect Band on the test set with one region dragged per marked row (rules: PLAN_ROI.md)

Rows: 99. First = region dragged, Detect Band, lanes counted by the app. Final = the same, and where the number of boxes was not the number of marked lanes, that number typed in Lanes. Tolerance 2 px. 95% CI: bootstrap over scans (2000 resamples, seed 20270102).

## Main result: rows not flagged doubtful and not set aside

Scans 31, rows 52, visible bands 302; Lanes typed for 11 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 36 of 52, 69.2% (55.8–81.6) | 44 of 52, 84.6% (75.0–93.0) |
| Rows: Part | 15 of 52, 28.8% (17.0–42.3) | 8 of 52, 15.4% (7.0–25.0) |
| Rows: Failed | 1 of 52, 1.9% (0.0–5.9) | 0 of 52, 0.0% (0.0–0.0) |
| Visible bands: own box | 283 of 302, 93.7% (89.7–97.0) | 292 of 302, 96.7% (94.5–98.7) |
| Visible bands: shares a box | 12 of 302, 4.0% (1.6–6.8) | 9 of 302, 3.0% (1.0–5.1) |
| Visible bands: no box | 7 of 302, 2.3% (0.6–4.6) | 1 of 302, 0.3% (0.0–1.1) |
| Boxes on no band of the row (all kinds) | 11 | 2 |
| Boxes that also hold a band of another marked row | 8 | 7 |
| Bands marked not visible that lie in a box | 1 | 1 |
| Rows with as many boxes as marked lanes | 41 of 52 | 52 of 52 |
| Rows with no box | 0 | 0 |

## Set aside by the user before the run

Scans with every row set aside: 8; rows set aside in all: 46 (of them 23 on scans that were kept).

## Sensitivity: nothing set aside (all rows not flagged doubtful)

Scans 39, rows 93, visible bands 534; Lanes typed for 27 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 58 of 93, 62.4% (51.0–73.9) | 76 of 93, 81.7% (74.3–88.9) |
| Rows: Part | 26 of 93, 28.0% (18.6–37.8) | 15 of 93, 16.1% (9.8–22.2) |
| Rows: Failed | 9 of 93, 9.7% (2.9–17.6) | 2 of 93, 2.2% (0.0–5.3) |
| Visible bands: own box | 438 of 534, 82.0% (71.7–92.2) | 504 of 534, 94.4% (90.8–97.3) |
| Visible bands: shares a box | 75 of 534, 14.0% (5.2–23.2) | 26 of 534, 4.9% (1.8–8.6) |
| Visible bands: no box | 21 of 534, 3.9% (2.0–5.9) | 4 of 534, 0.7% (0.0–1.9) |
| Boxes on no band of the row (all kinds) | 16 | 10 |
| Boxes that also hold a band of another marked row | 23 | 23 |
| Bands marked not visible that lie in a box | 12 | 15 |
| Rows with as many boxes as marked lanes | 66 of 93 | 93 of 93 |
| Rows with no box | 0 | 0 |

## By source: collaboration folder (second imager)

Scans 29, rows 49, visible bands 278; Lanes typed for 11 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 33 of 49, 67.3% (54.0–80.0) | 41 of 49, 83.7% (73.6–92.5) |
| Rows: Part | 15 of 49, 30.6% (18.0–44.8) | 8 of 49, 16.3% (7.5–26.4) |
| Rows: Failed | 1 of 49, 2.0% (0.0–6.1) | 0 of 49, 0.0% (0.0–0.0) |
| Visible bands: own box | 259 of 278, 93.2% (88.9–96.8) | 268 of 278, 96.4% (94.1–98.5) |
| Visible bands: shares a box | 12 of 278, 4.3% (1.7–7.2) | 9 of 278, 3.2% (1.1–5.6) |
| Visible bands: no box | 7 of 278, 2.5% (0.7–5.0) | 1 of 278, 0.4% (0.0–1.2) |
| Boxes on no band of the row (all kinds) | 11 | 2 |
| Boxes that also hold a band of another marked row | 8 | 7 |
| Bands marked not visible that lie in a box | 1 | 1 |
| Rows with as many boxes as marked lanes | 38 of 49 | 49 of 49 |
| Rows with no box | 0 | 0 |

## By source: own imager

Scans 2, rows 3, visible bands 24; Lanes typed for 0 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 3 of 3, 100.0% (100.0–100.0) | 3 of 3, 100.0% (100.0–100.0) |
| Rows: Part | 0 of 3, 0.0% (0.0–0.0) | 0 of 3, 0.0% (0.0–0.0) |
| Rows: Failed | 0 of 3, 0.0% (0.0–0.0) | 0 of 3, 0.0% (0.0–0.0) |
| Visible bands: own box | 24 of 24, 100.0% (100.0–100.0) | 24 of 24, 100.0% (100.0–100.0) |
| Visible bands: shares a box | 0 of 24, 0.0% (0.0–0.0) | 0 of 24, 0.0% (0.0–0.0) |
| Visible bands: no box | 0 of 24, 0.0% (0.0–0.0) | 0 of 24, 0.0% (0.0–0.0) |
| Boxes on no band of the row (all kinds) | 0 | 0 |
| Boxes that also hold a band of another marked row | 0 | 0 |
| Bands marked not visible that lie in a box | 0 | 0 |
| Rows with as many boxes as marked lanes | 3 of 3 | 3 of 3 |
| Rows with no box | 0 | 0 |

## Rows flagged doubtful (reported apart)

Scans 5, rows 6, visible bands 42; Lanes typed for 3 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 3 of 6, 50.0% (0.0–100.0) | 5 of 6, 83.3% (33.3–100.0) |
| Rows: Part | 2 of 6, 33.3% (0.0–100.0) | 1 of 6, 16.7% (0.0–66.7) |
| Rows: Failed | 1 of 6, 16.7% (0.0–66.7) | 0 of 6, 0.0% (0.0–0.0) |
| Visible bands: own box | 28 of 42, 66.7% (18.2–100.0) | 40 of 42, 95.2% (87.5–100.0) |
| Visible bands: shares a box | 9 of 42, 21.4% (0.0–56.2) | 2 of 42, 4.8% (0.0–12.5) |
| Visible bands: no box | 5 of 42, 11.9% (0.0–26.1) | 0 of 42, 0.0% (0.0–0.0) |
| Boxes on no band of the row (all kinds) | 1 | 1 |
| Boxes that also hold a band of another marked row | 0 | 0 |
| Bands marked not visible that lie in a box | 0 | 0 |
| Rows with as many boxes as marked lanes | 3 of 6 | 6 of 6 |
| Rows with no box | 0 | 0 |

## Sensitivity to the tolerance (rows not flagged doubtful, All boxed)

| Tolerance (px) | First | Final |
|---|---|---|
| 0 | 40 of 52 | 49 of 52 |
| 2 (rule) | 36 of 52 | 44 of 52 |
| 4 | 28 of 52 | 32 of 52 |
