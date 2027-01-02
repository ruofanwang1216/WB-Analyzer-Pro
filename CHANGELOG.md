# Changelog

What changed in each version of WB Analyzer Pro, newest first. The README
describes how the app works now; this file says what is different from the
version before, and first of all which changes move numbers.

All versions are archived on Zenodo under one DOI, which opens the newest
version: https://doi.org/10.5281/zenodo.24988537. The DOI of each single
version is given under its heading.

## Not in a version yet (after 1.1.1)

### Numbers can differ from 1.1.1 in one case, for a dragged region

- **Detect Band** in a dragged region no longer uses boxes that lie a lane
  off. Once the boxes of a region are placed, the band row they lie on is
  read as a whole and boxed again (since 1.1.0). On one real scan a dark
  patch at the left edge of the membrane was read as two more lanes of the
  row, and the boxes placed in the region of the row left the second of six
  bands without a box and gave the last band two; they took the place of
  six boxes that had each been on its band. Where a box of the row holds
  the middle of the band of another lane, the boxes stay as they were
  placed. Only such a region gives other boxes, and so other band
  intensities, than in 1.1.1. On the sample blots nothing changes: 60 band
  rows dragged in 928 ways give the same 3,280 boxes and values, and
  `batch_bands.csv` of the 24 blots (Detect Band on the whole image, which
  does not take this step) is identical byte for byte. The scan on which
  this was seen is one of the held-out test scans (set U): the rule was
  made after its result with 1.1.0 was known, so a result on set U with a
  later version is not a result on unseen scans.

## 1.1.1 (not released yet)

DOI of this version: not known yet; it is issued when the version is
published.

### Numbers are the same as in 1.1.0

Nothing that measures was changed: the code that finds bands, places boxes,
finds the background and measures a band is that of 1.1.0. On the 24 sample
blots (raw 16-bit scans, Detect Band on the whole image, `python main.py
--batch`) 1.1.1 gives the same boxes and the same band intensities as 1.1.0:
`batch_bands.csv` is identical byte for byte, and in `densitometry_results.xlsx`
every cell of every sheet is the same (19,862 cells in 21 workbooks; the
other 3 blots have nothing boxed in either version), except the two lines of
the Method sheet that name the version and the time of the export. An analysis made with 1.1.0 gives the
same numbers in 1.1.1, so a paper that cites 1.1.0 need not change.

### Several experiments on one blot: Save Densitometry

- **Save Densitometry** above the Data table keeps what is measured under a
  name (such as the treatment, `24 h`) and starts the next densitometry empty.
  One blot that holds several independent experiments side by side is then
  measured one experiment at a time, each with its own Data table and chart,
  instead of the later groups being counted as replicates of the first. The
  blots keep their roles.
- The chooser beside it lists the saved densitometries: picking one puts its
  boxes back on the blots with its table and chart; **New (not saved)** goes
  back to what is not saved yet; **Remove** takes one off the list.
- Once a densitometry is saved, the export holds the saved ones alone: each
  has its own sheet in `densitometry_results.xlsx` and its own figure in
  `densitometry_figures/`, named as it was saved, and its band rows are
  outlined in `uncropped_blots_labeled.pdf`. With nothing saved the export is
  as in 1.1.0. Saved densitometries are kept in the experiment file.
- In Figure Layout, **Use Measured Bands** builds the figure of the
  densitometry shown in Quantify & Plot.

### Data table: Copy

- **Cmd/Ctrl+C**, or right-click ▸ **Copy**, copies every selected cell of the
  Data table, with the group names above them and the Replicate and Role of
  each row, as tab-separated text that pastes into Excel cell by cell. Before,
  only one number was copied.

## 1.1.0 (2027-01-01)

DOI of this version: https://doi.org/10.5281/zenodo.25857443. The date is
the day of the release in UTC, which is the date on Zenodo and the year in
the citation.

### Numbers are not the same as in 1.0.0

The measured value of a band is now called the **band intensity**, on the
screen and in the exports (the column **Band intensity (net volume)**). It is
the net volume under another name.

Two things move the band intensity of a band: the way its background is found,
and the box that Detect Band places on it. Measured on the 24 sample blots
(raw 16-bit scans, 234 boxes, Detect Band on the whole image):

- **The background is found on the lane profile.** The band intensity is what
  stands above a baseline drawn under the band on its lane profile, as when a
  peak is closed by hand on a lane plot. Version 1.0.0 took the background
  from strips directly above and below the box. On the same boxes the lane
  profile reads about 7% higher than the strips (median), because its baseline
  lies lower than the strips beside the box do.
- **Detect Band places about half of the boxes differently** (114 of 234, in
  43 of 60 band rows): taller, wider, or with their sides between two bands
  (see Detect Band below).
- Both together: a band intensity of 1.1.0 is about 9% higher than the net
  volume of 1.0.0 for the same band (median; half of the boxes read 2 to 19%
  higher, and one box in four differs by more than 20%). The ratio of a lane
  to the first lane of its row differs by 4% (median), and by a fifth or more
  in one ratio in eight.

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
the band intensity by the other method, for comparison.

### Measuring a band

- The lane-profile baseline: from the strongest row of the box the profile is
  followed to the valley on either side, and a straight baseline joins the two
  valleys. A band on the tail of a stronger band ends at a foot, a band that
  leans on a stronger one at the edge of its box, and beside a stronger band a
  baseline may end at a step that most lanes of the row show at the same
  place. The README gives the rules in full.
- An end of the baseline at a valley beside bare membrane takes the level of
  that membrane, not of the valley itself, which is a low of the noise. A
  very faint band is therefore no longer read high: bands whose top stands 4,
  2 and 1 times the pixel noise above the membrane read about 5%, 10% and 22%
  too high over a line between the two lows. On the 24 sample blots 189 of
  the 223 boxes with a band stay within 1% of what they read without this.
- A box that stands on the tail of a stronger band is measured over the
  lowest line under the lane curve between its two ends, so that the tail
  itself is not counted. Over a level line such a box read several times its
  band.
- In a band row beside a stronger band, every band is read between the lows
  of the lane curve itself, not of the smoothed profile, as a line is drawn
  by hand from low to low under such a peak. Such a band is still good to
  about a factor of two only (README, Known limits).
- One band per box. The baseline may end outside the box, but only the rows of
  the box are summed.
- Close bands are also looked for on the surface of the lanes of a row, not
  only on their mean. A box that holds two bands is measured as it stands and
  named by a notice.
- A box that Detect Band ended between two bands, or whose top or bottom was
  dragged inwards, keeps the baseline of the box it came from.
- A second range, **Band intensity low / high (sides only)**, is given beside
  the robustness range. It moves only the left and right edge of the box.
- The background method is chosen for a whole analysis. The strips of 1.0.0
  stay available as the second method.

### Detect Band and boxes

- The boxes of a row are made tall enough to hold 80% of their bands.
- Where two neighbouring bands run into each other, the side between their
  boxes is put at the lowest point between the bands.
- Where a band goes on past the left or right side of its box and there is
  room beside it, that side is moved out to the end of the band. Membrane
  that is lighter beside a box than under it is not taken for the band going
  on.
- The box of a lane is put on the band of its row: a hot pixel, a speck or
  another band beyond the end of the band no longer draws the box off it.
- Where a row holds two bands in its boxes and the lanes agree, the boxes are
  ended between the two (not with **Include adjacent band** ticked).
- A box does not begin on the flank of a stronger band, ends where counting
  ends, and holds one band where a smaller second top lies beside a stronger
  band.
- **The lanes of a region dragged by hand are counted from the picture.** The
  count is put into **Lanes** and the status line says so. A number typed
  into **Lanes** is used as it is. On scans that had no part in making the
  rules the count was right in about 96 regions of 100 (README, with what
  goes wrong). Detect Band on the whole image guesses its lanes as before.
- A region dragged by hand gives the same boxes, values and notice however it
  was dragged round the row, a pixel higher or a few columns wider. A faint
  row under a strong band is found as a top between two valleys, and a notice
  on the image says when a region holds two rows of bands or was cut into
  equal boxes.
- A band reads the same whichever lanes of its row are dragged with it: once
  the boxes of a region are placed, the band row they lie on is read as a
  whole. Where the row cannot be read as evenly spaced lanes, the boxes stay
  as they were placed.
- In a dragged region a lane that shows the low under its band less clearly
  than the lanes beside it is ended where its band row ends.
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
  membrane of each image, as the bands of that row are, and their 95th
  percentile is the blank limit of the row. Nothing is subtracted. A box at
  or below the limit is marked **not above blank** (a dagger in the table and
  on the chart, which the **Blank mark** box hides); a box under 4 times the
  limit is **detected, quantify with caution**.
- New notices: **One box holds two bands, measured together**, **Band wider
  than its box**, **Box low for its band** and **Value depends on box top and
  bottom**.
- Every notice begins with a few words that name it. The list under **Band
  rows** shows only what is left for you to decide or to put right; the export
  writes every notice.

### Chart and data table

- The screen shows one measured value for a box, the band intensity. The
  **Band rows** list shows it with the saturated pixels of the box; area,
  mean, minimum, maximum, raw volume and background are in the exported
  tables.
- One measured target row is enough for the data table and the chart. While
  no loading control is measured, the target is shown as it was measured, and
  **Y axis** above the chart switches between **Band intensity** and
  **Relative**. Once a loading control is measured, **Divide by** under the
  data table switches between it and **Nothing**. The export says when a
  target is reported without a loading control. A small **?** beside the name
  of the value and beside **Y axis** says how each is calculated.
- Band rows without a name are replicates of one protein only when they have
  the same number of lanes (one more or less still counts): blots of three
  lanes and blots of nine that are open together are two densitometries, each
  divided by its own loading blot.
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

- **Export** asks for the name and the place of its folder, and puts the
  whole experiment into it as a `.wbexp` file, so that an export can be
  opened again and edited. No earlier export is replaced.
- The workbook is `densitometry_results.xlsx` (was `results.xlsx`). One target
  protein with the blots it was measured on is one densitometry and has one
  sheet: the data table as the app shows it, the file and band row each
  replicate comes from, the chart, and each blot with the band rows used
  outlined. **Calculations** holds what each chart was drawn from; **Band
  measurements**, **Notices** and **Method** follow.
- The densitometry of a blot whose window was closed is kept, also in the
  experiment file, and gets its sheet: more than four blots can be measured
  in turns and exported together.
- `densitometry_figures/` holds the bar chart of every densitometry as a PDF
  and as a 600 dpi TIFF (was `chart.pdf`).
- The figure is exported as a PDF page with real text and lines (each blot
  strip a picture of at least 600 dpi, never JPEG) and as a 1200 dpi TIFF (600
  dpi for a very large figure). Before, the picture was 300 dpi. Both show
  the whole figure, also what stands beside the page.
- The uncropped blots come twice (was `uncropped_blots.pdf`):
  `uncropped_blots_labeled.pdf`, with every region of the figure outlined and
  named as the figure names it, and `uncropped_blots_unlabeled.pdf`, the same
  pages with no outline and no text. Blots whose window was closed are in
  both.
- `raw_blots/` holds the image files as they were imported, copied unchanged;
  in front of its own name each file says what it shows in the figure.
- The band measurements and `batch_bands.csv` name for every box the two ends
  of its baseline and how each was found, the two ranges, how the box stands
  to the blank, and the band intensity by the other background method.
- `analysis_record.json` holds the numbers of every chart (control group,
  every point, n, mean, SD, SEM and 95% CI of every group) and lists every
  value that was typed over a measured one. `methods.txt` and the **Method**
  sheet list those values too, and `methods.txt` lists the uncropped pages
  with their image files and display settings.

### Figure Layout

- **Use Measured Bands** cuts every strip at one scale, so the lanes of the
  strips stand under each other.
- Where a band is wider than its box, the strip takes the whole band in.
- A strip that **Auto** cuts from a drawn region stays inside the region, and
  follows the region when it is moved or narrowed and Enter is pressed again.

### The app

- **Reset All**, beside **Export**, ends the experiment and empties the app.
  It asks to save first when something is not saved, and never touches the
  saved file.
- A blot whose window was closed keeps its boxes, roles, names and figure
  strips: they come back when it is opened again from Uploaded Files, and
  they are saved in the experiment file. **Save Experiment** says that it
  saved.
- Scrolling moves the picture, on the blot image and on the figure preview:
  two fingers on a trackpad in any direction, a mouse wheel up and down
  (Shift: sideways). A pinch, or Ctrl / Cmd with the wheel, zooms at the
  pointer. Before, the wheel zoomed.
- **Auto Straighten** follows the bands and not the long thin lines of a
  picture (the tray, the frame of a merged picture, the edge of the
  membrane).
- An About window (the **i** button in the top bar) shows the version and
  build that are running, the system and library versions, how to cite the
  app and the way to the Releases page. The app does not go online by itself.
- The app no longer risks standing still when several blots are imported at
  once.
- The batch runner starts every input from an empty data table, so an input
  gives the same numbers whatever was run before it, and takes `--background
  strips`.
- The tutorial video follows the current screens and has a new step, **Check
  each band**.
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
