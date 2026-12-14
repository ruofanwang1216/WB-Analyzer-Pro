# One band per box (handoff SR-012): study before any build

Skye's decision of Dec 14 2026: the value of a box is of the one band the user
framed. Way B: the baseline is found as now (it may end outside the box), but
only the rows of the box are summed. Nothing here is in the app.

- `way_b_study.patch`: the study switch. Apply it to `core/measure.py` at
  commit ec0ff54 or later and set `WB_STUDY_SUM_INSIDE_BOX=1`; without the
  variable nothing changes.
- `sr012_truth_B.py`, `r6_tab.py` -> `truth_real_shapes.txt`: bands of known
  amount with the shapes of real bands (the SR-007 truth set), boxes 8, 10, 14
  and 20 px high.
- `r6_real.py` -> `samples_24.txt`, `samples_24_boxes.csv`: the 24 sample
  blots, way B against ec0ff54 (same boxes).
- `made_up_blots.txt`: the 50 made-up blots of `benchmark/`, scored with
  `benchmark/score.py`.
- `r6_cut.py` -> `cut_between_bands.txt`: prototype of where a row of boxes
  holds two bands (a dip, or a bulge without a dip). Thresholds untested.
- `r6_under.py`: the weak band under a strong one (`benchmark/under`) with
  its given boxes, now against way B (no difference: -26 / -23 / -4 to -6% at
  10 / 12 / 15 px in both).
