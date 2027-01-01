# The app against ImageJ three ways: run on v1.1.0 (the formal run)

Measured on 2027-01-01 by **WB Analyzer Pro v1.1.0** (tag `v1.1.0`, commit `8f0a127`,
version DOI 10.5281/zenodo.25857443), default settings, and ImageJ 1.54p on the same
boxes. The measuring code is the tag's; only `benchmark/` was added on top of it
(branch `claude/project-thread-n9837g`).

```
QT_QPA_PLATFORM=offscreen python benchmark/three_ways.py WORK --ij ij-1.54p.jar \
    --scn FOLDER_OF_THE_24_SCN --set-e set_e_list.json --raw "<Western results>" \
    --out benchmark/results/imagej_three_ways_v1.1.0
```

`syn.csv` (50 made-up blots, 760 bands), `under.csv` with `under_open.csv` and
`under_between.csv` (60 blots, 480 weak bands under a strong one), `real.csv` (21 raw
scans, 234 boxes, no true amounts), `added.csv` (432 bands of known amount added on
the membrane of those scans), `set_e.csv` (10 real blots, 1,152 added bands; images
and file names stay out of the repository, `../../sets/set_e_ids.csv`), `tables.md`
(the medians).

## Against the pre-runs

- `syn`, `under`, `under_open`, `under_between`, `real`, `added`: byte for byte the same
  files as the pre-run of Dec 30 (`../imagej_three_ways_dec30/`, app at `bba0d6b`).
  What came into the app after `bba0d6b` (scrolling and zoom, Save Experiment, Export,
  Figure Layout strips, Reset All, the workbook) does not measure.
- `set_e`: first run since Dec 24 (`../imagej_three_ways/`, app at `6ee69a8`). The
  ImageJ columns are the same; the app's changed with the faint-band rules of Dec 25-30.
  Median signed error of the app at 64 / 16 / 4 / 2 / 1 / 0.5 x noise: now
  0.0 / +0.4 / +1.3 / +1.2 / +0.1 / +14.1 %, was +0.3 / +1.6 / +5.1 / +10.2 / +22.5 / +58.0 %.
  Absolute error now 0.4 / 1.6 / 4.9 / 10.6 / 20.0 / 43.7 % (ImageJ dip to dip
  0.5 / 2.2 / 6.9 / 13.6 / 28.9 / 45.1 %).

## Correction of Jan 1 2027: 408 added bands, not 432

Scan 03 (`03_vinculin_hires_two_groups`) shows no pixel noise on its bare membrane
(`noise_and_free` gives 0: neighbouring pixels of this high-resolution scan are equal),
so its three rows got a strongest peak of 64 x 0: nothing was added, `true` is 0 and
`peak / noise` is not a number for its 24 bands. They were scored all the same (as
errors against an amount of 0). `three_ways.with_known_amount` now leaves them out of
every score (`tables.md`, Fig. 2b and 4c); `added.csv` keeps them, because leaving
them out when the blots are made would move the random places on every later scan.
`tables.md` is written again from the CSV files by `benchmark/tables_from_csv.py`
(nothing measured again); the old one is `tables_432_bands_with_24_of_true_0.md`.
Only the two tables of signed and absolute error of the added bands changed; the
table "each band against the strongest of its row" was not affected (0 / 0 gives no
number there and was already left out). The same 24 bands are in the pre-run tables
of `../imagej_three_ways/` and `../imagej_three_ways_dec30/`, which are left as they
were. No other set has a band of true amount 0 (made-up blots, weak bands under a
strong one, set E, hand subset, band width series, exposure test checked).
