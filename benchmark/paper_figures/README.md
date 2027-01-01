# Draft Results figures (Scientific Reports paper)

`make_figures.py` draws the Results figures that can be made from data already in
this repository. **All of them are drafts** (legends not written, some panels still
without data). Since Jan 1 2027 the numbers are those of the formal run on the release
`v1.1.0`, and the stamp reads "DRAFT 草图 — 已画的 panel 是 v1.1.0 的正式数字；红框 panel
仍缺数据，legend 待写"; a table measured by a development commit gives the older stamp
"数字来自 commit XXX，tag 之后要重跑". The note under the stamp names the tables and the
commit of this script.

```
QT_QPA_PLATFORM=offscreen python benchmark/paper_figures/make_figures.py   # writes out/*.png
```

Figure numbers and panels follow the storyline doc of Dec 24 2026 (seven figures and
Table 1). Panels whose data do not exist yet are drawn as red dashed boxes naming
what is missing; no number is made up for them.

## Source of the numbers

Only `{syn,under,real,added}.csv` of the formal run on v1.1.0,
`benchmark/results/imagej_three_ways_v1.1.0/` (made by `benchmark/three_ways.py`; another
folder of such tables can be given with `--data`, and the constant `DATA` of the script
names the default).
The stamp takes the version from "tag `vX.Y.Z`" in the README beside the tables, else
the app commit from its first "at `xxxxxxx`", or `--numbers-commit`. Scores are computed with `three_ways.ratio_errors`,
so they are the same as `tables.md`. `../results/summary_numbers.md` is **not** used:
it was made with the dropped blank correction and the old Fiji macro.

Fig. 4f to i read `benchmark/results/band_width/width.csv` (made by
`benchmark/width_series.py`; another folder with `--width-data`). The app commit of
those panels is read from the README beside that table; if it is not the commit of the
other tables, the stamp names both.

Fig. 4a is not read from a table: it measures four made-up lanes with
`core.measure.lane_curve` of the checked-out code.

No pixel of a real blot is drawn or committed here.

## Drafts so far

| Drawn | App commit | What that build holds | Tables |
|---|---|---|---|
| Dec 24 2026, afternoon | `40caedc` | lane-profile baseline, before the nearest-low baseline ends | `18285e5` |
| Dec 24 2026, late evening | `6ee69a8` (the dev app of that evening) | + baseline that ends at the nearest low, same boxes however a row is dragged, lane count of a band with two ends, box sides moved out to the end of the band | pre-run `025b432` |
| Dec 30 2026, night | `bba0d6b` (the dev app of that night) | + baseline along the tail of a stronger band, a band beside a stronger one read between the lows of the lane curve itself, membrane level at a valley end, a lane read with its whole band row | `../results/imagej_three_ways_dec30/`, `../results/band_width/` |
| Jan 1 2027 (formal) | release `v1.1.0` (`8f0a127`) | the same measuring code as `bba0d6b` (what came after it does not measure) | `../results/imagej_three_ways_v1.1.0/`, `../results/band_width/`: every table byte for byte that of Dec 30, so the figures are the same |

From the first to the second draft 3 of the 760 boxes of the made-up blots and 10 of
the 234 boxes of the raw scans became wider; the weak bands under a strong one and the
bands added on real membrane are the same to the last digit. What the figures show
moved little: the app's error of target / loading on the made-up blots 0.45% (median)
and 4.42% (mean) before, 0.45% and 4.43% now; the mean error on blot S02 0.82% before,
0.77% now; the median difference of ImageJ's ways from the app on the raw scans 7.6,
3.9 and 5.8% before, 7.5, 4.0 and 5.9% now. The row of Fig. 2d is the same and its
values did not move. The pre-run tables were made twice, in two sessions, from the same
commit and the same 24 scans: the four tables came out identical (same md5).

**Dec 25 2026, afternoon: Fig. 4 has a new row, panels f to i** (asked for by the
manuscript after reading GelBox, Gulbulak et al. 2024, and by the mock review: the
error of panels b and c is one of ratios between bands of one shape; what share of a
band is measured, and does it change with the band's width?). 110 simulated blots,
1,760 bands, app at `6ee69a8` (the commit of the other tables; the app's batch table on
these blots is the same, box for box and value for value, with `c8925a6` and with
`5c0ac82`, the dev app before and after 4:10 PM that afternoon). Points are medians, bars the
quartiles. Numbers and what to read with care: `../results/band_width/README.md`.

- **f** even membrane, clear band (32 bands per width): measured / true against the
  band's FWHM down the lane. Dotted: the share of the band that lies inside its box.
- **g** the same for a band 20 times weaker.
- **h** a membrane curved under the band (16 bands per width and side): filled marks, the band lies in
  a valley of the membrane; hollow marks, on a hump. The dip-to-dip macro is not drawn
  on the hump (it does not close the peak at the band there, which a person would).
- **i** a dilution series in which a stronger band is wider (20 bands per amount): each
  band against the strongest of its row, measured / true; over 1 = the fold change is
  read too small.

**Dec 30 2026, night: third draft, every table measured again at `bba0d6b`.** Every
panel that is drawn has new numbers; the red boxes are the same. ImageJ's columns did not
move where the box is the same, the app's did. What a reader sees: Fig. 2b and Fig. 4c,
the app no longer reads the faintest added bands high (signed error at 0.3 times the
pixel noise +84% before, +13% now); Fig. 5b, the app's line for a weak band under a
strong one now lies below dip-to-dip at every distance and is read with the rule the
app's table uses (40 / 16 / 4% at 10 / 12 / 15 px; the second draft drew 38 / 23 / 6%,
read without that rule); Fig. 4b, blot S08 (low signal) reads worse, 4.3 -> 7.4%; Fig. 4i,
the app's fold at the weakest band 1.053 -> 1.037. Fig. 2a, c, d, e and Fig. 4f to h
moved by less than can be seen. All numbers: `../results/imagej_three_ways_dec30/README.md`.

## The other tools on the images of known amount (`make_tools_figure.py`)

A second script draws one draft figure for the Supplementary: the app beside the other
tools on the 32 images that are also measured by hand (`../sets/hand_subset_bands.csv`,
424 bands of known amount). It reads values in the format of `../score_known_bands.py`
and scores them the same way.

```
python benchmark/paper_figures/make_tools_figure.py VALUES_FOLDER --app WAY --app-commit COMMIT --out FOLDER
```

The app's own row is measured with `python benchmark/app_known_bands.py IMAGES SET_E_IMAGES --out VALUES_FOLDER/app.csv`
(the boxes every tool is given, read as the app's table shows them).

- One row per tool and setting (the list `TOOLS` in the script, with the versions of the
  pre-run of Dec 24 to 26 2026; change them with the formal run). Rows above the dashed
  line are the tools compared in the main text; `--only main` draws those alone.
- **a** made-up blots: error of target / loading against lane 1 (median, quartiles, mean),
  and how many of the 152 bands have no value.
- **b** set E, bands added on real blots: absolute error of the amount at each band
  strength (10 bands per cell).
- **c** a weak band 10, 12 or 15 px from a strong one, with and without a third band
  below it: absolute error of its amount (16 bands per cell).
- In b and c the median is over the bands that have a value; where not all do, the cell
  says how many do. A tool that finds its bands itself is scored on the bands it found.
  A tool that reports in its own unit is scaled, image by image, by its loading bands.

**The figure and the collected values are not in this repository.** Some of the other
tools' numbers are pre-run values that are not cleared for print, so `--out` has no
default and the draft is kept with the project's files until the formal run. Only the
script is here. The values of IOCBIO Gel and Image Lab are in `../results/iocbio_gel/`
and `../results/imagelab/`.

## After the v1.1.0 tag

1. Re-run the benchmark on the tag: `python benchmark/three_ways.py WORK --ij ij.jar --scn FOLDER_OF_SCN`
   (see `../results/imagej_three_ways/README.md`) and `python benchmark/width_series.py WORK2 --ij ij.jar`
   (see `../results/band_width/README.md`; about 10 minutes).
2. Write the new app commit into both READMEs ("at `xxxxxxx`"; for the first, `--numbers-commit` does the same).
3. Run this script again and replace the stamp's "DRAFT" once the numbers are final.
4. Run every other tool again by the steps of its pre-run, collect the values in one folder and run
   `make_tools_figure.py` on it, with `--app app --app-commit` the tag.

## What is drawn and what is missing

| Figure | Drawn now | Missing (red box or not drawn) |
|---|---|---|
| Fig. 1 One application replaces three programs | – | Screens of the frozen version; manual route counted under the ImageJ protocol |
| Fig. 2 Analysis choices change the fold change | a error by procedure, made-up blots (760 bands); b signed error vs band strength, bands added on real membrane; c lane-ratio difference from the app on 21 raw scans; d one real row measured every way; e saturated band | Raw scan vs contrast-stretched exported picture (not measured) |
| Fig. 3 Detect Band | – | Test set of 40–60 unseen scans scored by two people; Image Lab (and BandQuant) auto detection; boxes drawn by several people; example pictures from the frozen version (real blots: not for this public repo) |
| Fig. 4 Baseline by rule as accurate as a careful hand baseline | a lane profile and the four kinds of baseline end (made-up lanes); b error per made-up scenario; c median abs error vs band strength (added bands); f to i share of a band that is measured against its width (simulated blots: even membrane, weak band, curved membrane, stronger band wider) | d B1 lysate dilution + B3 BSA series; e Image Lab on the same blots; no spline baseline (GelBox) in f to i |
| Fig. 5 Reliability outputs | b weak band under a strong one (60 made-up blots) | a blank limit on the tag (batch on the 24 scans, no new experiment); c robustness range vs true error (made-up blots, can be computed on the tag); d B4 exposure series (saturation flag) |
| Fig. 6 Figure built from the measured boxes | – | A real experiment that may be published; hand-made figure from the operator study |
| Fig. 7 Operators | – | Operator study; the runs / three systems panel needs a run on the tag |

Caveats to keep in the legends: `gel_dips` is a macro rule standing in for a person
drawing the baseline in ImageJ Gels; every way was given the app's boxes (or the known
places); Fig. 2d's row is the six-lane row where the ways differ most, chosen by the script
(set another with `--example IMAGE:ROW`).
