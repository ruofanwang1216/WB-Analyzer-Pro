# The app against three ways of measuring a band in ImageJ

> **Pre-run of Dec 24 2026 (late evening), not the final tables.** Made on the code
> of the dev app of that evening, before the release tag. Everything here is made
> again on the tag (v1.1.0) and these numbers are replaced then.

Answers SR-005, point 1 (the unfair "Gel-Analyzer style" macro), point 4 (cases where
the methods differ) and point 5 (numbers older than the present baseline).

- App: branch `claude/project-thread-861ktz` at `6ee69a8`, the code of the dev app
  of Dec 24 2026 evening (dev folder commit `bef6643`, same files). It holds the
  baseline that ends at the nearest low, the boxes of a hand-dragged row that no
  longer depend on how the region was dragged, the lane count of a band with two
  ends and the box sides moved out to the end of the band.
- Against the tables of the morning of Dec 24 (app at `40caedc`): 3 of the 760
  boxes of the made-up blots and 10 of the 234 boxes of the raw scans are wider
  (their values moved by -1.2 to +0.8% and by -0.4 to +24.9%). In the tables only
  the lines that hold those boxes moved: blot S02, the summary of the made-up
  blots (the app's median error 0.451 to 0.446%, which only happens to round from 0.5
  to 0.4: it did not get more accurate) and the raw scans. The
  two "under" sets and the added bands are the same to the last digit (their boxes
  lie on known places). Set E is new.
- Made twice on Dec 24 2026 by two sessions that did not share files, from the
  same code, the same 24 scans and ImageJ 1.54p: `syn.csv`, `under.csv`, `real.csv`
  and `added.csv` came out byte for byte the same (set E was run once).
- ImageJ 1.54p (`net.imagej:ij:1.54p`), run without a window with
  `benchmark/imagej_three_ways.ijm` on the same boxes as the app.
- Everything is made again with one command (about 5 minutes; see `../../README.md`):
  `python benchmark/three_ways.py WORK --ij ij.jar --scn FOLDER_OF_SCN --set-e LIST.json --raw FOLDER`.
  `tables.md` is its output; `syn.csv`, `under.csv` (and its two halves
  `under_open.csv`, `under_between.csv`), `real.csv`, `added.csv` and `set_e.csv` hold
  one line per box with every way's number, so every table can be made again from them.

## The ways

| Column | What a person does in ImageJ |
|---|---|
| `gel_dips` | Analyze > Gels: the profile of the lane, a straight line drawn under each peak from the dip above it to the dip below it, the area with the wand. The macro closes each peak at its own two dips; the macro of Dec 5 (`fiji_measure.ijm`) took the lowest points of a fixed window, which took a strong neighbour in. |
| `rb50` | Process > Subtract Background, rolling ball 50, on the 16-bit image; then a rectangle on each band, RawIntDen. |
| `rb50_8bit` | The same after Image > Type > 8-bit, as most web guides say. |
| `box_minus_bg` | A rectangle on the band and an equal rectangle on empty membrane of the same lane (the darkest of four places 1.5 and 2.5 box heights above and below); band minus background. |
| `rawintden` | The rectangle with nothing taken off. |

## What came out

1. **Done carefully by hand, the Gel Analyzer of ImageJ is as accurate as the app.**
   Made-up blots (760 bands): target / loading against lane 1 is off by 0.45% (median)
   and 4.4% (mean) in the app, 0.53% and 4.5% with `gel_dips`. Bands added on real
   membrane (432 bands on 21 scans): the same error at every strength, from 0.6% and
   0.5% for the strongest to 33% and 32% where the band is about half as high as the
   pixel noise. On the raw scans the two differ by 7.5% (median) in the ratio of a
   lane to lane 1. The 12% of the earlier table came from the macro, not from ImageJ.
   What the app adds is not accuracy over a careful person: it places the boxes and
   the baseline by rule, the same way every time, and writes down where they are.
2. **The two quick recipes are less accurate than both.** Rolling ball 50 and then
   boxes: 2.3% (median) and 16.7% (mean) on the made-up blots, and it reads faint
   bands on real membrane far too high (+6% for the strongest band, +46% for a
   band five times as high as the noise, +200% for one as high as the noise), 8-bit
   or not. Box minus a background box: 0.7% and 9.0% on the made-up blots (good on
   an even membrane, 7 to 30% on a gradient, an uneven membrane and fuzzy bands),
   and on real membrane about twice the error of the app for all but the strongest
   bands.
3. **A weak band 10 or 12 pixels under a strong one is read low by the app and by
   the hand baseline alike** (12 px: 23% and 22% low; 10 px: half of it is lost with
   `gel_dips`, and the app's value jumps from lane to lane). On these made-up blots
   the two quick recipes are closer (2 to 25%), because the membrane is perfectly
   even there and everything above it in the box is counted. This is the limit
   stated in the README ("Known limits"); the test of Dec 23 with bands added on the
   real tails of strong bands found no way that was better there. At 15 px all ways
   are within 3 to 6%.
4. **Set E (1,152 bands added on 10 real blots of different noise) says the same
   as the 24 sample scans.** Absolute error (median) of the app and of `gel_dips`:
   0.5% and 0.5% for a band 64 times as high as the pixel noise, 2.0% and 2.2% at
   16 times, 6.9% and 6.9% at 4 times, 12.9% and 13.6% at twice, 25.9% and 28.9%
   where the band is as high as the noise. Rolling ball 50: 4.1%, 17%, 73%, 153%,
   307%. Box minus a background box: 0.8%, 4.1%, 15%, 30%, 66%. The app reads the
   faintest bands a little high and `gel_dips` a little low (signed, at twice the
   noise: +10% and -6%).

## What this does not show

- `gel_dips` is a rule standing in for a person (the dip is where the curve stops
  falling by more than its noise for half a box height). A person in Fiji on a
  subset is still worth doing.
- All ways were given the app's boxes (or boxes on the known places). A person
  draws their own.
- The made-up bands have one shape; the added bands lie on bare membrane, not next
  to other bands.
- BandQuant logged in, Image Lab, IOCBIO Gel, GelGenie and GelBox (SR-005, points 2
  and 3) were not run: they need Skye's accounts or her Mac.
- The older tables in `../summary_numbers.md` (Dec 11) were made with the blank
  correction that has since been dropped and with the unfair macro.
