# Bio-Rad Image Lab on the bands of known amount

**Pre-run of the night of Dec 25 to 26 2026, not the final tables.** Made to see where
Image Lab stands before the release tag; the final run is made again when the app is
tagged. Images and boxes: the 32 images of `../../sets/hand_subset.csv` as made for
the pre-run of Dec 24 2026 (`../imagej_three_ways/`). Image Lab 6.0.1 for Mac.

- `values.csv`: one line per known band that Image Lab detected and setting
  (`way,image,name,lane,value`; `imagelab_low`, `imagelab_high`). A known band with
  no detected band has no line and counts as missing.
- `tables.md`: the error tables (`score_known_bands.py`), beside the values of
  `../iocbio_gel/values.csv` (the app, the three ImageJ ways, IOCBIO Gel).
- `frames.csv`: where the lane frame of each image was put (top and bottom, in image
  pixels), which `imagelab_values.py` needs to turn Image Lab's Rf into a position.

```bash
python benchmark/imagelab_values.py EXPORTS --frames benchmark/results/imagelab/frames.csv \
    --out benchmark/results/imagelab/values.csv
python benchmark/score_known_bands.py benchmark/results/iocbio_gel/values.csv \
    benchmark/results/imagelab/values.csv --out benchmark/results/imagelab/tables.md
```

`EXPORTS` is the folder of the 64 tables Image Lab wrote (`<image>__low.csv`,
`<image>__high.csv`). They are not in the repository: the tables of the set E images
also list the bands of the real blots. Of set E only the added bands are in
`values.csv`, under the image ids of `../../sets/set_e_ids.csv`.

## What was run, and what was not

Image Lab is worked by hand in a window. Here the window was driven step by step by
rule, the same steps for every image, and no band was added, removed or moved by
hand. So these are the numbers Image Lab gives when its automatic band detection is
accepted as it is; they are not the measurement of a person who checks every band.

1. File > Open: the 16-bit TIFF as it is (Image Lab opens it directly).
2. Lane and Bands > Lanes > Manual: as many lanes as the image has known lanes (8;
   6 for S04 and S07). The frame is dragged so that its lanes sit on the known
   boxes: left edge half a lane pitch left of the first box centre, right edge half
   a pitch right of the last, top and bottom at the edges of the image
   (`frames.csv`). The lane width is left as Image Lab sets it (79% of the pitch:
   57 px on a 65 px box, 22 px on the 22 px bands of set E).
3. Lane background: left as Image Lab sets it (rolling disk; the Analysis Settings
   of the image report disk size 16.8).
4. Bands > Detect Bands, all lanes, twice: sensitivity Low (the default of every
   new image, custom value 25) and High (custom value 75).
5. File > Export > Lane and Band Table to File after each detection. The value used
   is the adjusted volume (the volume after the lane background). Nothing was saved
   in Image Lab.

`imagelab_values.py` takes for every known box the detected band of the same lane
that lies nearest the middle of the box, within half the height of the box. The
taken bands lie 1.0 px above the middle of their box in the median, 5.5 px at most.
Low gave a band for 327 of the 424 known bands, High for 387.

## What the pre-run shows

1. On a flat membrane Image Lab is as exact as the app and the hand baseline (norm
   err median 0.1 to 0.3% on S01, S06, S10). Where the membrane is not flat it is
   not: 12 to 24% on the gradient and the uneven membrane (S02, S03; app 0.3%),
   6 to 7% with unequal loading (S05; app 0.1%). Over the ten made-up blots: norm
   err median / mean 1.3 / 14.1% (High) and 2.2 / 9.2% (Low), the app 0.4 / 3.9%,
   `gel_dips` 0.5 / 4.2%. The lane background of one rolling disk leaves part of a
   sloping membrane inside the bands.
2. Bands are lost at the default setting. Low misses 10 of the 152 bands of the
   made-up blots (the faintest lane of most blots), 48 of the 96 weak bands under a
   strong one and 39 of the 80 added bands of set E; High misses 1, 16 and 20, and
   marks noise as bands instead (61 bands on S08, which has 16). The norm err above
   counts only lanes in which both bands were found.
3. A weak band 10 px under a strong one, where Image Lab finds it, is read closer
   to its true amount than by any baseline from dip to dip (median error 9 to 19%;
   app 32 to 40%, `gel_dips` 49 to 53%), as the flat zero line of IOCBIO Gel does.
   The app in this table is the code of the pre-run (`6ee69a8`), before its rule for
   a band on a strong band's tail.
4. On real membranes (set E) Image Lab reads too much, more so the weaker the band:
   +5% at 64 times the noise, +26% at 16 times, +91 to +118% at 4 times (the app
   0.8%, 1.8%, 9.8% in absolute terms). At twice the noise High is +147%, at the
   noise level and below several hundred percent (it returns noise); Low returns
   nothing from twice the noise down.

Still open: a measurement by a person in the window (bands checked and corrected,
with the time per blot), and Image Lab's Volume Tools (boxes with local background).
