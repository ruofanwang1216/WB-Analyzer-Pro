# IOCBIO Gel on the bands of known amount

**Pre-run of Dec 25 2026 (late evening), not the final tables.** Made to see where
IOCBIO Gel stands before the release tag; the final run is made again on the tagged
app. Images and boxes: those of the pre-run of Dec 24 2026 in
`../imagej_three_ways/` (app code: branch `claude/project-thread-861ktz` at
`6ee69a8`). IOCBIO Gel 1.1.1 with Python 3.12 on Linux, scikit-image 0.24.0.

```bash
python benchmark/iocbio_gel_ways.py WORK benchmark/results/imagej_three_ways \
    --iocbio <IOCBIO Gel environment>/bin/python
```

- `values.csv`: one line per band and way (`way,image,name,lane,value`), the 424
  bands of the 32 images of `../../sets/hand_subset.csv`.
- `tables.md`: the error tables (`score_known_bands.py`).

## What was run, and what was not

IOCBIO Gel is worked by hand in a window. Here its window was not used: the script
calls the code the window calls and puts the lane, the zero line and the limits by
rule. So these are the numbers the program computes when the three things a person
does by eye are done as stated; they are not a person's measurement.

| Way | Background | Zero line under the lane profile | Limits of the band |
|---|---|---|---|
| `iocbio_default` | none | where the program first draws it: flat, at the 0.1th percentile of the lane profile | top and bottom of the box |
| `iocbio_ball500` | Ball, radius 500 (the size its user guide advises), scaling on | the same | the same |
| `iocbio_dips` | none | moved to the two dips of the band (what its user guide advises) | the two dips |

The lane is as wide as the box and runs from the top of the image to the bottom, as
"Add new lane" places it. The dips are those of the ImageJ baseline of the same box.
`app`, `gel_dips`, `box_minus_bg` and `rb50` in the tables are the values of the
pre-run of Dec 24 on the same boxes, for comparison.

## What the pre-run shows

1. With the zero line moved to the dips, IOCBIO Gel is the hand baseline of ImageJ
   under another name: its values differ from `gel_dips` by 0.0% in the median
   (5th to 95th percentile -7% to +13%, the faint bands), and its errors are close
   to those of `gel_dips` in every table. Made-up blots, norm err median: app 0.4%,
   `gel_dips` 0.5%, `iocbio_dips` 0.7%.
2. With the zero line left where the program draws it, the error is several times
   larger wherever the membrane is not flat (made-up blots, norm err median 3.1%,
   mean 17.6%; set E at 16 times the noise 18%), because one flat line under a whole
   lane leaves the local background inside the band. It is close to the rolling
   ball in ImageJ (`rb50`).
3. The background "Ball" with radius 500 changes nothing on images of this size
   (348 x 260 to 696 x 520 pixels): the values differ from "none" by less than 0.5%.
   The program shrinks the image 16 times before the ball rolls, so the ball is
   much larger than the image and takes off a constant, which the flat zero line
   takes off anyway.
4. For a weak band 10 or 12 pixels under a strong one the flat zero line reads
   closer to the true amount than every dip-to-dip baseline (median error 14 to 17%
   at 10 px against 44 to 53%; the app 32 to 40%), as the box minus empty membrane does: the made-up
   membrane under these bands is flat, so nothing is lost by not following the dips.
   On set E, where the membrane is real, the same way is the worst.

Still open: a measurement by a person in the window (lanes, zero line and limits by
eye, with the time per blot).
