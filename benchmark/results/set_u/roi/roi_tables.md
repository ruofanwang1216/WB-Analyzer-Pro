# Detect Band on the test set with one region dragged per marked row (rules: PLAN_ROI.md)

Rows: 99. First = region dragged, Detect Band, lanes counted by the app. Final = the same, and where the number of boxes was not the number of marked lanes, that number typed in Lanes. Tolerance 2 px. 95% CI: bootstrap over scans (2000 resamples, seed 20270102).

## Main result: rows not flagged doubtful

Scans 39, rows 93, visible bands 534; Lanes typed for 20 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 58 of 93, 62.4% (51.4–73.0) | 66 of 93, 71.0% (60.2–81.2) |
| Rows: Part | 24 of 93, 25.8% (17.5–34.1) | 22 of 93, 23.7% (14.8–33.7) |
| Rows: Failed | 11 of 93, 11.8% (4.8–19.4) | 5 of 93, 5.4% (1.1–11.7) |
| Visible bands: own box | 434 of 534, 81.3% (71.7–90.5) | 482 of 534, 90.3% (83.8–95.4) |
| Visible bands: shares a box | 76 of 534, 14.2% (5.6–23.6) | 34 of 534, 6.4% (1.5–13.3) |
| Visible bands: no box | 24 of 534, 4.5% (2.1–7.3) | 18 of 534, 3.4% (1.3–5.6) |
| Boxes on no band of the row (all kinds) | 43 | 43 |
| Boxes that also hold a band of another marked row | 35 | 35 |
| Bands marked not visible that lie in a box | 6 | 8 |
| Rows with as many boxes as marked lanes | 73 of 93 | 90 of 93 |
| Rows with no box | 0 | 0 |

## By source: collaboration folder (second imager)

Scans 37, rows 90, visible bands 510; Lanes typed for 20 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 55 of 90, 61.1% (49.5–72.0) | 63 of 90, 70.0% (58.9–80.4) |
| Rows: Part | 24 of 90, 26.7% (18.3–35.3) | 22 of 90, 24.4% (15.3–34.7) |
| Rows: Failed | 11 of 90, 12.2% (5.1–20.0) | 5 of 90, 5.6% (1.1–12.2) |
| Visible bands: own box | 410 of 510, 80.4% (70.3–89.9) | 458 of 510, 89.8% (83.2–95.3) |
| Visible bands: shares a box | 76 of 510, 14.9% (5.9–24.6) | 34 of 510, 6.7% (1.5–13.9) |
| Visible bands: no box | 24 of 510, 4.7% (2.2–7.6) | 18 of 510, 3.5% (1.3–5.8) |
| Boxes on no band of the row (all kinds) | 43 | 43 |
| Boxes that also hold a band of another marked row | 35 | 35 |
| Bands marked not visible that lie in a box | 6 | 8 |
| Rows with as many boxes as marked lanes | 70 of 90 | 87 of 90 |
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

Scans 5, rows 6, visible bands 42; Lanes typed for 1 rows.

| Measure | First | Final |
|---|---|---|
| Rows: All boxed | 4 of 6, 66.7% (31.5–100.0) | 4 of 6, 66.7% (31.5–100.0) |
| Rows: Part | 1 of 6, 16.7% (0.0–40.0) | 2 of 6, 33.3% (0.0–68.5) |
| Rows: Failed | 1 of 6, 16.7% (0.0–66.7) | 0 of 6, 0.0% (0.0–0.0) |
| Visible bands: own box | 27 of 42, 64.3% (18.8–100.0) | 38 of 42, 90.5% (84.2–100.0) |
| Visible bands: shares a box | 13 of 42, 31.0% (0.0–68.8) | 2 of 42, 4.8% (0.0–14.3) |
| Visible bands: no box | 2 of 42, 4.8% (0.0–12.5) | 2 of 42, 4.8% (0.0–12.5) |
| Boxes on no band of the row (all kinds) | 0 | 2 |
| Boxes that also hold a band of another marked row | 2 | 2 |
| Bands marked not visible that lie in a box | 0 | 0 |
| Rows with as many boxes as marked lanes | 5 of 6 | 6 of 6 |
| Rows with no box | 0 | 0 |

## Sensitivity to the tolerance (rows not flagged doubtful, All boxed)

| Tolerance (px) | First | Final |
|---|---|---|
| 0 | 64 of 93 | 72 of 93 |
| 2 (rule) | 58 of 93 | 66 of 93 |
| 4 | 45 of 93 | 52 of 93 |
