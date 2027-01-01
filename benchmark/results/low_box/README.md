# A low box cuts its own band (handoff SR-007)

Offline study, Dec 13 2026; the app is not changed by it. The baseline of the
lane profile may end at most half a box height beyond the box
(`core.measure.profile_reach`), so a low box ends its baseline on the flank of
its own band.

- `sr007_shapes.py`: vertical shapes of 85 real, clean bands of the 24 sample
  blots (lane profile 22 rows either side of the top, ground = line through the
  rows 17 to 22 away). Within 4 rows of its top lies 79% of a band's volume
  (median), within 10 rows 96%.
- `sr007_truth.py`, `sr007_truth_tab.py` → `truth_tables.csv`: bands with those
  shapes and known amounts (two-fold series, six lanes) added on free membrane
  of eight real blots (96 images), measured in boxes 8, 10, 14 and 20 px high
  with the baseline reaching half the box (now), half + 4, half + 8, at least
  10 and at least 14 rows.
- `sr007_real.py`, `sr007_real_tab.py` → `real.csv`, `real_tables.csv`: the same
  variants on the app's own boxes of the 24 samples (never into another box,
  and unchanged where a stronger band is near), and boxes made 4 px taller
  above and below with the reach as now.

The images are not in the repository (they are made from Skye's raw blots).

## Round 4: the reach set by the width of the band (built into the app)

- `sr007_width.py`: the width of a band at half its height on the lane profile
  (now `core.measure.band_width`).
- `sr007_truth_w.py`, `sr007_truth_w_tab.py` → `truth_w_tables.csv` and
  `sr007_real_w.py`, `sr007_real_w_tab.py` → `real_w.csv`, `real_w_tables.csv`:
  the truth set and the 24 samples again with the reach counted in widths of
  the band row (median width at half height): half the box + 1.5 or 2 widths,
  and 3, 3.5 or 4 widths from the middle of the box, beside "now" and
  "half + 8 rows". 3.5 widths from the middle was built.
- `sr007_truth_built.py` → `truth_built_tables.csv`: the truth set measured
  through the app's own functions as built (`set_baseline_reach`, with the
  baseline kept under the profile).
