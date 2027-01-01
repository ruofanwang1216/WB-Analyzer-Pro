# Share of a band that is measured as the band gets wider

Measured on 2027-01-01 by **WB Analyzer Pro v1.1.0** (tag `v1.1.0`, commit `8f0a127`),
default settings, and ImageJ 1.54p on the same boxes: the formal run. `width.csv` is
byte for byte the file of the pre-run of 2026-12-30 (app at `bba0d6b`), so every
number of that pre-run stands. First measured on 2026-12-25 at `6ee69a8`: every box
was the same then, ImageJ's columns the same to the last digit, and the app's values
moved by 3.1% at most (1,644 of the 1,718 boxed bands within 1%).

```
python benchmark/width_series.py WORK --ij /path/to/ij.jar
```

- `width.csv`: one line per band (1,760): what was drawn, its box, the value of
  every way of measuring, `in_box`, `<way>_recovered` (measured / true) and
  `<way>_fold` (the band against the strongest of its row, measured / true).
- `tables.md`: the medians.
- The blots and what is made up in them: `benchmark/make_width_series.py`.

## Why

`three_ways.py` scores ratios between bands of one shape, in which a share cut
off every band alike cancels. GelBox (Gulbulak et al. 2024, doi
10.1152/ajpheart.00144.2024) reports that a straight-line background
underestimates a band on simulated images. Here the value itself is set against
the true amount.

## What the tables say (pre-run)

1. **Even membrane, clear band** (amount 1; FWHM 5 to 30 px): the app gives
   0.98 to 0.99 of the true amount at every width, and that is the share of the
   band that lies inside its box (`in box`, equal within 0.002). The straight
   baseline takes nothing off; the box does (1% at 5 px, 2% at 30 px).
   Dip-to-dip on the lane profile, which is not held to the box's height: 0.993.
2. **Even membrane, weak and wide band**: the app falls below its box. At
   amount 0.05 (peak 5 times the pixel noise at 30 px): 0.96 at 16 px, 0.94 at
   22 px, 0.90 at 30 px (share in the box 0.97 to 0.98). Its baseline then ends
   2 to 3 px outside the box, on the tails of the band, about 11 counts over
   the membrane. Box minus background box stays at the share in the box;
   rolling ball reads 1.10 to 1.35.
3. **Curved membrane** (0.17 counts per px per px): every straight way errs
   with the curve, and more the wider the band. Band in a valley, amount 1,
   30 px: app 0.92, dip-to-dip 0.93, box minus background box 0.79, rolling
   ball 0.96. Band on a hump: app 1.07, box minus background box 1.21, rolling
   ball 1.03. At 9 px all are within 2.5% (app 0.986 and 0.994).
4. **A stronger band is wider** (G1; 18 px at amount 1 down to 6.6 px at 0.05):
   the 20-fold change is read 4% too small by the app (fold 1.037; 1.053 at
   `6ee69a8`), 4% by box minus background box, 1% by dip-to-dip, 32% by rolling
   ball. With one shape
   at every amount (G0) all but rolling ball are within 1%.

## Read with care

- On the **hump** the dip-to-dip macro does not close the peak at the band: its
  rule ("the first dip going away from the top") runs on to the valleys of the
  membrane 150 px away and takes the hump with the band (1.8 to 2.0). A person
  would close the peak at the feet of the band. Those values say nothing about
  ImageJ by hand; they are in the table and left out of the figure.
- **Not boxed** (whole-image Detect Band, no lane number typed): the 32 bands of
  amount 0.25 and 30 px on the curved membrane, and the weakest band (0.05) of
  the one-shape series in 5 of its 10 images (seven lanes counted).
- The wave of the membrane and the laws by which a band widens with its amount
  are made up. How much real bands widen was not measured.
- No spline baseline was run. GelBox's spline has a smoothing value the user
  sets, so a spline written here would not be GelBox's; `in box` is given
  instead as what the true background would leave. GelBox itself can be run on
  these blots by hand (see `benchmark/OTHER_TOOLS.md`).
