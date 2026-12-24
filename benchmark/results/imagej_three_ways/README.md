# The app against three ways of measuring a band in ImageJ (Dec 24 2026)

Answers SR-005, point 1 (the unfair "Gel-Analyzer style" macro), point 4 (cases where
the methods differ) and point 5 (numbers older than the present baseline).

- App: branch `claude/project-thread-quutip` at `40caedc`. Its measuring code is that
  of the dev app (`core/measure.py` unchanged since `0b34a82`); the batch on the 24
  raw scans gives the 234 boxes and numbers of the dev app. The baseline ends of
  branch `claude/project-thread-xi7w0x` are **not** in these numbers.
- ImageJ 1.54p (`net.imagej:ij:1.54p`), run without a window with
  `benchmark/imagej_three_ways.ijm` on the same boxes as the app.
- Everything is made again with one command (about half a minute once the app's
  batch has run): `python benchmark/three_ways.py WORK --ij ij.jar --scn FOLDER_OF_SCN`.
  `tables.md` is its output; `syn.csv`, `under.csv`, `real.csv`, `added.csv` hold one
  line per box with every way's number, so every table can be made again from them.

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
   Made-up blots (760 bands): target / loading against lane 1 is off by 0.5% (median)
   and 4.4% (mean) in the app, 0.5% and 4.5% with `gel_dips`. Bands added on real
   membrane (432 bands on 21 scans): the same error at every strength, from 0.6% and
   0.5% for the strongest to 33% and 32% where the band is about half as high as the
   pixel noise. On the raw scans the two differ by 7.6% (median) in the ratio of a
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
