# The app against ImageJ three ways: pre-run of Dec 30 2026

**Pre-run, not the final run.** Measured on 2026-12-30 by the app at `bba0d6b`
(the code the dev app held that night), default settings, and ImageJ 1.54p on the
same boxes. To be run again on the v1.1.0 tag. The tables of the first pre-run
(`6ee69a8`, Dec 24) and what was found in them are in `../imagej_three_ways/`;
they are left as they were.

```
python benchmark/three_ways.py WORK --ij /path/to/ij.jar --scn FOLDER_OF_SCN --out benchmark/results/imagej_three_ways_dec30
```

`syn.csv` (50 made-up blots, 760 bands), `under.csv` with `under_open.csv` and
`under_between.csv` (60 blots, 480 weak bands under a strong one), `real.csv` (21 raw
scans, 234 boxes, no true amounts), `added.csv` (432 bands of known amount added on
the membrane of those scans), `tables.md` (the medians). Set E was not run again:
there is no `set_e.csv` here.

## What is new against `6ee69a8`

The app's measuring code: the baseline along the tail of a stronger band
(`e71e532`), a band beside a stronger band read between the lows of the lane curve
itself (`b52e569`), an end of a baseline at a valley taking the level of the membrane
(`289084f`), a lane read with its whole band row (`6c77044`, `1199b19`). `bba0d6b` adds
only Auto Straighten, which the batch does not use.

`three_ways.py`: the app's value on a placed box (the weak bands, the added bands) is
now read as the app's table shows it, inside `core.measure.as_measured()`. Two of the
rules above work only there; the first pre-run read these two sets without it.

## What moved

Every column of ImageJ is the same to the last digit wherever the box is the same.
Only the app's column moved.

| Set | Boxes | The app's values against the first pre-run |
|---|---|---|
| Made-up blots, 760 bands | 757 the same (S02 lane 8 of three copies narrower) | 722 within 1%, 8 over 5% |
| Weak band under a strong one, 960 boxes | placed, the same | 528 within 1%, 301 over 5% |
| Raw scans, 234 boxes | 228 the same (6 boxes of scans 17, 18, 19 of another height) | of the 228: 185 within 1%, 9 over 5% |
| Added bands, 432 | placed, the same | 140 within 1%, 187 over 5% |

- **Made-up blots**: error of target / loading against lane 1, median 0.45 -> 0.40%,
  mean 4.4 -> 4.2%, largest 67 -> 41%. Blot S08 (low signal) reads worse, mean 4.3 ->
  7.4% (dip-to-dip in ImageJ: 6.3%).
- **Weak band 10, 12, 15 px under a strong one**, signed error of its amount, median:
  +18 / -23 / -6% -> -40 / -16 / -4% with nothing below it; -32 / -25 / -6% ->
  -46 / -19 / -4% with a third band below. At 10 px with nothing below, the first
  pre-run read the four stronger lanes of a weak row 33 to 41% low and the four fainter
  ones 27 to 100% high; now every lane is low, 27% (strongest) to 60% (faintest). So
  the amount is further off for the faint lanes, and weak / loading against lane 1,
  which is what a user reports, is better at every distance: 86 / 10 / 1.3% -> 21 / 6.7 / 0.9% alone,
  30 / 12 / 1.7% -> 26 / 9.0 / 1.1% between. Dip-to-dip in ImageJ: 29 / 10 / 1.3% and
  32 / 12 / 2.0%.
- **Bands added on real membrane**: the app no longer reads the faint ones high.
  Signed error, median, at 2.5 / 1.3 / 0.6 / 0.3 times the pixel noise: +6.3 / +11.0 /
  +29.1 / +84.3% -> +0.5 / -1.4 / -2.0 / +13.2%. Absolute error, median, at the same
  steps: 6.7 / 11.5 / 24.2 / 48.3% (dip-to-dip in ImageJ 8.8 / 14.0 / 32.1 / 62.1%).
- **Raw scans** (no truth): the ways of ImageJ against the app, lane against lane 1,
  median 7.5 / 5.9 / 4.0% -> 7.3 / 5.8 / 4.0% (dip-to-dip, rolling ball 50, box minus
  background box).

The numbers of every line: `tables.md`.
