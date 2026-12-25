# Changelog

What changed in each version of WB Analyzer Pro, newest first. The README
describes how the app works now; this file says what is different from the
version before, and first of all which changes move numbers.

All versions are archived on Zenodo under one DOI, which opens the newest
version: https://doi.org/10.5281/zenodo.24988537. The DOI of each single
version is given under its heading.

## 1.1.0 (not released yet)

Release date and DOI of this version: not known yet. Zenodo issues the DOI
when the release is published, and both are added by the steps at the end of
this file.

### Numbers are not the same as in 1.0.0

Two things move the net volume of a band: the way its background is found, and
the box that Detect Band places on it. Measured on the 24 sample blots (raw
16-bit scans, 234 boxes, Detect Band on the whole image):

- **The background is found on the lane profile.** The net volume is what
  stands above a baseline drawn under the band on its lane profile, as when a
  peak is closed by hand on a lane plot. Version 1.0.0 took the background
  from strips directly above and below the box. On the same boxes the lane
  profile reads about 8% higher than the strips (median), because its baseline
  lies lower than the strips beside the box do.
- **Detect Band places about half of the boxes differently** (114 of 234, in
  42 of 60 band rows): taller, wider, or with their sides between two bands
  (see Detect Band below).
- Both together: a net volume of 1.1.0 is about 9% higher than that of 1.0.0
  for the same band (median; half of the boxes read 3 to 19% higher, and one
  box in four differs by more than 20%). The ratio of a lane to the first lane
  of its row differs by 5% (median), and by a fifth or more in one ratio in
  nine.

To repeat an analysis that was made with 1.0.0, choose **Experiment ▸
Background method ▸ Strips (version 1.0)**, or `--background strips` in the
batch runner. An experiment file saved with 1.0.0 opens with the strips and
with the boxes it was saved with. With the strips, a box that lies where it
lay in 1.0.0 reads what it read there (all 120 such boxes of the sample set).
A row that is detected again may get other boxes than 1.0.0 gave it, and then
other values, also with the strips.

Measure one analysis with one version, and name the version and the background
method in the methods. Every export states both (the **Method** sheet of the
workbook, `methods.txt` and `analysis_record.json`), and gives for every box
the net volume by the other method, for comparison.

### Measuring a band

- The lane-profile baseline: from the strongest row of the box the profile is
  followed to the valley on either side, and a straight baseline joins the two
  valleys. A band on the tail of a stronger band ends at a foot, a band that
  leans on a stronger one at the edge of its box, and beside a stronger band a
  baseline may end at a step that most lanes of the row show at the same
  place. The README gives the rules in full.
- One band per box. The baseline may end outside the box, but only the rows of
  the box are summed.
- Close bands are also looked for on the surface of the lanes of a row, not
  only on their mean. A box that holds two bands is measured as it stands and
  named by a notice.
- A box that Detect Band ended between two bands, or whose top or bottom was
  dragged inwards, keeps the baseline of the box it came from.
- A second range, **Net volume low / high (sides only)**, is given beside the
  robustness range. It moves only the left and right edge of the box.
- The background method is chosen for a whole analysis. The strips of 1.0.0
  stay available as the second method.

### Detect Band and boxes

- The boxes of a row are made tall enough to hold 80% of their bands.
- Where two neighbouring bands run into each other, the side between their
  boxes is put at the lowest point between the bands.
- Where a band goes on past the left or right side of its box and there is
  room beside it, that side is moved out to the end of the band.
- Where a row holds two bands in its boxes and the lanes agree, the boxes are
  ended between the two (not with **Include adjacent band** ticked).
- A box does not begin on the flank of a stronger band, ends where counting
  ends, and holds one band where a smaller second top lies beside a stronger
  band.
- A region dragged by hand gives the same boxes, values and notice however it
  was dragged round the row, a pixel higher or a few columns wider. A faint
  row under a strong band is found as a top between two valleys, and a notice
  on the image says when a region holds two rows of bands or was cut into
  equal boxes.
- The first click on a whole image counts a band that is darker at its two
  ends as one lane, where a band of the same group shows how wide one band is.
- Dragging the top or bottom of one box moves that edge of the whole row;
  dragging a side changes the width of the row; a box that is only moved
  leaves the others where they are. A change taken back by hand (an edge
  dragged out and back, a box moved away and back) leaves every box and every
  number as it was.
- With **Baseline marks** ticked, a box that is clicked shows the two ends of
  its baseline on the image and, on a card in a corner, its lane curve with
  the baseline, the edges of the box and the part that is counted.
- Only the band boxes are drawn on the image: the grey dotted frame round each
  lane is gone.

### Notices and the blank

- **The blank.** Empty boxes of the size of a row's boxes are measured on bare
  membrane of each image, and their 95th percentile is the blank limit of the
  row. Nothing is subtracted. A box at or below the limit is marked **not
  above blank** (a dagger in the table and on the chart, which the **Blank
  mark** box hides); a box under 4 times the limit is **detected, quantify
  with caution**.
- New notices: **One box holds two bands, measured together**, **Band wider
  than its box**, **Box low for its band** and **Value depends on box top and
  bottom**.
- Every notice begins with a few words that name it. The list under **Band
  rows** shows only what is left for you to decide or to put right; the export
  writes every notice.

### Chart and data table

- The group every ratio is divided by is called the **control group**
  everywhere. It is worked out for each blot from its own values (the first
  group with a valid ratio unless you chose one) and is never taken over from
  the blot before.
- A group without a valid ratio shows **NA** and has no mean, not a bar of
  height zero.
- The data table holds every measured row and lane, however many there are.
- Names changed so that one thing has one name: **Role** (was Band Type) and
  **Ratio** in the data table and the workbook, **Match Size** (was Same Size)
  and the **New Blot Frames** window in Figure Layout.

### Export

- `band_audit.pdf`: every measured box, eight to a page, with the blot round
  it, its lane curve with the baseline, its numbers and any remark.
- The figure is exported as a PDF page with real text and lines (each blot
  strip a picture of at least 600 dpi, never JPEG) and as a 1200 dpi TIFF (600
  dpi for a very large figure). Before, the picture was 300 dpi.
- `results.xlsx` and `batch_bands.csv` name for every box the two ends of its
  baseline and how each was found, the two ranges, how the box stands to the
  blank, and the net volume by the other background method.
- `analysis_record.json` holds the numbers of every chart (control group,
  every point, n, mean, SD, SEM and 95% CI of every group) and lists every
  value that was typed over a measured one. `methods.txt` and the **Method**
  sheet list those values too.

### Figure Layout

- **Use Measured Bands** cuts every strip at one scale, so the lanes of the
  strips stand under each other.
- Where a band is wider than its box, the strip takes the whole band in.

### The app

- An About window (the **i** button in the top bar) shows the version and
  build that are running, the system and library versions, how to cite the
  app and the way to the Releases page. The app does not go online by itself.
- The app no longer risks standing still when several blots are imported at
  once.
- The batch runner starts every input from an empty data table, so an input
  gives the same numbers whatever was run before it, and takes `--background
  strips`.
- The tutorial video has a new step, **Check each band**.
- The README states the system requirements, the install time and the run
  time, and the known limits of the measurement with the numbers they were
  measured with.

### For developers

- A test on Linux, Windows and macOS takes four blots through import and
  Detect Band and compares every box and every number with stored values.
- `benchmark/` compares the app with three ways of measuring a band in ImageJ
  on the same boxes, made again with one command.

## 1.0.0 (2026-12-08)

The first archived release, under the MIT licence:
https://doi.org/10.5281/zenodo.24988538. Background from strips above and
below the box.

## Steps for a release

The version of the app is `VERSION` in `config/settings.py`; the installers
read it from there. The citation is written in four places, which
`tests/test_about_dialog.py` compares: `config/settings.py`, `CITATION.cff`,
"How to cite" in the README and this file. It gives the DOI of all versions,
which stays the same from release to release.

1. Before the tag: set `VERSION` and `CITED_VERSION`, set `version:` in
   `CITATION.cff` (Zenodo reads the version and the authors from that file),
   change the version in "How to cite" in the README, and give the version
   its section here. If the release will be published in another year than
   `CITED_YEAR` says, change `CITED_YEAR` and the year in the README.
2. Publish the release on GitHub from the tag. The installers are built from
   the tag, and Zenodo archives it and issues the DOI of the version.
3. After that, on `main`: write the date and the DOI of the version under its
   heading here, add the line `date-released:` to `CITATION.cff`, add the
   version and its DOI to `ARCHIVED` in `tests/test_about_dialog.py`, and add
   the DOI to the release notes on GitHub.

A DOI can only be issued for a published release, so the installers of a
version cannot hold the DOI of that version: their About window gives the DOI
of all versions and names the version in words.
