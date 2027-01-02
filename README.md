# WB Analyzer Pro

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.24988537.svg)](https://doi.org/10.5281/zenodo.24988537)

Desktop app for Western blot quantification and figure layout, for Windows and
macOS. The analysis runs in Python inside the app: no ImageJ or other program
is needed.

## Install

Download the installer for your computer from the
[Releases page](https://github.com/ruofanwang1216/WB-Analyzer-Pro/releases):
a setup program for Windows, a `.dmg` for macOS.

The macOS app is not notarised by Apple, so the first launch is refused with a
message that the developer cannot be verified. Open **System Settings →
Privacy & Security** and click **Open Anyway** (on macOS 14 and earlier you
can also Control-click the app and choose **Open**). This is asked once.

## System requirements

| | Installer | From source |
| --- | --- | --- |
| Windows | 64-bit Windows (x64) | Python 3.10 or newer |
| macOS | Mac with Apple silicon (M1 or later), macOS 14 or newer | Python 3.10 or newer; this is also the way on a Mac with an Intel processor |
| Linux | none | Python 3.10 or newer |

Nothing else has to be installed, and no account, internet connection or
special hardware is needed. The batch runner used at most about 410 MB of
memory on the test set named below.

Every change is tested automatically on Windows Server 2025, macOS 26 (Apple
silicon) and Ubuntu 26.04 (state of December 2026), with Python 3.11 and the
library versions fixed in `requirements-lock.txt`: PySide6 6.12.1, numpy
2.4.6, scipy 1.17.1, pandas 3.1.2, Pillow 13.0.0, openpyxl 3.1.5 and
python-pptx 1.0.2. The installers are built on the same Windows and macOS
systems, with the same versions.

**Install time.** The installer is one download of about 90 MB (Windows) or
105 MB (macOS) and holds everything the app needs. From source, installing the
libraries into an empty Python environment took 13 seconds on a 4-core Linux
computer with a fast connection, downloads included; they take about 1 GB on
disk.

**Run time.** On that computer the app, started from source, showed its window
in under a second. The batch runner
(see [Run many analyses without the window](#run-many-analyses-without-the-window))
measured the two example blots that come with the app in 6 seconds
(`python3 main.py --batch --out demo_out assets/tutorial`), and a set of 24 raw
16-bit scans (0.2 to 0.7 MB each) in 43 seconds, about 2 seconds a
blot; both times include writing the export folder of every blot. The test
suite takes about 10 minutes on Linux and macOS and about 22 minutes on
Windows.

## How it works

The app has two workspaces and one Export button.

### ① Quantify & Plot

1. **Import** a blot: a Bio-Rad Image Lab document (`.scn`) or a TIFF. Drag the
   file onto the window or click **Import Images**.
2. Select the blot and click **Detect Band**, in the bar above the image. A box
   is placed on every band and
   measured: each row of bands appears in the **Band rows** list, the **data
   table** fills itself, and the **bar chart** is drawn. From then on every
   change updates the numbers. Nothing is detected until you ask for it.
   Separate groups of bands in one row (two sets of samples, replicates, an IP
   beside its input) are boxed on their own and listed as their own rows.
   The number of lanes is a first guess from the bands of each row (a band
   that is darker at its two ends than in its middle counts as one lane where
   a band beside it shows how wide one band is); step 3 corrects it.
   A darkened image corner that reaches the border is not taken for a band,
   and on a grainy image (a long exposure of faint bands) bumps far weaker
   than the bands are not either; a real band that faint is boxed by drawing
   a box round it.
   Every box is then checked for a band that stands out of its background. An
   image that shows only noise, or a single spot, is not boxed at all, and a
   row in which no box holds a band is left out; the status line says so. A
   box without a band among good ones (an empty lane, or a box that sits
   beside its band) is drawn dashed on the image, for you to move the box
   onto its band or leave it as an empty lane; the export names it.
3. **Check and adjust** only what needs it:
   - wrong number of boxes: change **Lanes** (the lanes in one row of boxes;
     give the total to keep side-by-side groups in one row);
   - wrong place: drag a box round the row of bands yourself (the boxes of a
     row share one width, wide enough for the widest band from end to end,
     except where two bands run into each other: the side between their two
     boxes is put at the lowest point between the bands; and except where a
     band goes on past a side with room beside it: that side is put at the
     end of the band;
     for a faint row on the smear under a strong band the ends of the bands
     are read across the lanes, where the columns fall to the gaps between
     the lanes). The region need not be drawn closely, and the same row
     gets the same boxes however the region was dragged round it, a pixel
     higher or a few columns wider (see **One band per box**). Where it reaches up
     the flank of a strong band, or down to another row, a faint row is
     found as a top of the lane profile between two valleys: the row nearest
     the middle of the region is boxed, its boxes stay between its two
     valleys, and a notice on the image says that the region holds two rows
     of bands (drag a second region round the other row to box it too).
     Where no band is recognised in the region, it is cut into equal boxes;
     the notice on the image then says that these boxes are not fitted to
     bands, for they are measured as they lie;
   - the lanes of a region you drag are counted from the picture: the count
     appears in **Lanes** and the status line says that it was counted. Where
     it is wrong, type the right number into **Lanes** and the boxes follow.
     A number typed into **Lanes** is used as it is, for that image, from
     then on (see **The lanes of a dragged region are counted**);
   - move a box by dragging it, resize a whole row by dragging an edge, nudge
     with the arrow keys, remove with Delete. A change you take back by hand
     (an edge dragged out and back, a box moved away and back) leaves every
     box and every number as it was;
   - changed your mind: **Undo** (or Ctrl+Z / ⌘Z) puts the boxes back as they
     were before the last change (Detect Band, another lane count, a box
     drawn or moved, Clear boxes, a deleted row), with the roles and
     protein names the rows had, up to 30 steps back;
   - type each row's **protein** (pERK, ERK, Vinculin): the table, the chart
     and the export use these names, and rows with the same name count as
     replicates of that protein. Rows without a name are replicates of one
     protein only when they have the same number of lanes (one lane more or
     less still counts): blots of three lanes and blots of nine open together
     are two densitometries, each divided by its own loading blot. A
     densitometry kept in an experiment file before this rule is split the same
     way when the file is opened. With more
     than one target, each target has
     a **Divide by** chooser (the loading control, another target such as the
     total protein, or nothing), and the data table and the chart switch
     between the proteins. The protein the data table shows has the same
     chooser under the table (see **With or without a loading control**);
   - set each row's **role** (target, loading control, ignore). Beside each
     row the **Band rows** list has one line per box, under the number the
     box carries on the image (#1, #2, …), with its band intensity and
     its saturated pixels. Rows you box yourself are numbered
     in the order you box them, wherever they sit on the blot: the first
     stays Row 1 with boxes #1, #2, #3…, the next one counts on from there,
     and the first stays the target. **Ignore** keeps a row for later; the ⊗
     in front of a row deletes it together with its boxes;
   - name the lanes in the data table header or by double-clicking a group
     name under its bar: table, chart and figure always show the same names.
     Double-clicking an axis title on the chart edits it in place, as in Prism.

The chart shows the mean of the replicates with an error bar of your choice:
**SD**, **SEM** or the **95% CI** (chooser on the chart). The export says
which one was drawn. An error bar needs at least two replicates of the
protein (two rows with the same name, usually on two blots): with one, none
is drawn and the chooser is greyed. **Data points** beside the chooser draws
every replicate as a point on its bar.

**Which value.** The Target and Loading rows of the data table show one
value, the **band intensity**: the area of the band's peak above the baseline
on the lane curve, with the background left out. It is the quantity the Gel
Analyzer of ImageJ reports under *Area*, and the exported tables call it
**Band intensity (net volume)**. The row under them, *Relative* or *Ratio*, is
calculated from it. Nothing else is shown on the screen for a box but its
saturated pixels; the area, mean, minimum, maximum, raw volume and background
of every box are in the exported tables, for checking. An experiment file
saved by an earlier build with Raw volume or Mean chosen opens with the band
intensity.

**With or without a loading control.** One measured target row is enough for
the table and the chart. While no loading control is measured, the target is
shown as it was measured, and the line under the data table reads *No loading
control measured*. **Y axis** above the chart says what the bars are: the **Band
intensity** of each box as measured (the default), or **Relative** (the third
row of the data table). The small **?** beside the name of the value and
beside **Y axis** says how each is calculated. Each of the two keeps its own
axis range. Once a loading control is measured, the target
is divided by it. **Divide by** under the data table then switches between the
loading control (or another protein) and **Nothing**, so the same rows give
the table and the chart with and without the loading control. It is the same
choice as **Divide by** in the Band rows list, and the export follows it: the
workbook, the methods text and the analysis record say when a target is
reported without normalization to a loading control. A table typed by hand
(**Fill from the images** unticked) needs a target and a loading row, as
before.

**The control group.** Every ratio is shown relative to the mean ratio of one
group. Unless you choose one (**Choose control group**, then a click on the
group's header), it is the first group that has a valid ratio: usually the
first lane. It is worked out for each blot from its own values, so a blot
opened or run after another one never takes over that one's control group.
A group you chose is kept (also in a saved experiment); while it has no valid
ratio, the first group that has one stands in. Whenever the control group is
not the first or the chosen group, a line under the chart says so, and so do
the workbook (columns **Control group** and **Control group is**), the methods
text and the analysis record.

**A group without a valid ratio** (no replicate of it has both a target value
and a value above zero to divide it by) has no mean. The chart shows **NA**
in its place, not a bar of height zero; in the workbook its mean is an empty
cell with n = 0 and a note. A target that really measures zero over a good
loading band is a mean of 0 and keeps its place on the axis.

**How many replicates.** The n of a group is the number of its valid ratios,
which can differ between groups (a lane left empty, a loading box without a
band). The workbook gives the n of every group, and the methods text and the
legend say "2 to 3 replicates per group" when they differ. The app counts band
rows: it cannot know whether they are independent experiments, separate
membranes or several exposures of one membrane, so that is yours to state.
When a target row and its loading row are on different image files, the rows
are paired in the order the files were opened; the export notes each such
replicate ("the target and what it is divided by are on different images"), so
check that pairing in the data table before you report it.

The data table holds every measured row and lane, however many there are.
(Only a table typed by hand is limited, to 24 groups and 12 replicates.)

To take the data table into Excel or Prism, select cells (click and drag, or
**Cmd/Ctrl+A** for all) and press **Cmd/Ctrl+C**, or right-click and choose
**Copy**. Several cells are copied with the group names above them and the
Replicate and Role of each row, as tab-separated text that pastes into a
sheet cell by cell; the values are copied in full, not as the table shortens
them. One cell is copied alone.

The value in the table and chart is the **band intensity** (the net volume):
what stands above a baseline drawn under the band on its lane profile.

The lane profile is the mean pixel value of every row across the width of the
box, for the rows of the box and the rows above and below it. How far the
baseline may end from the box is set by the band, not by the box: up to 3.5
times the width of the bands of the row (their median width at half height)
from the middle of the box, and at least half the box height beyond it. So
the baseline of a low box does not cut into the flanks of its own band. Where
a stronger band lies within 15 pixels the baseline may end only half the box
height beyond the box, as in earlier builds, and it never runs into another
box. Where the longer reach moves an end of the baseline,
the line is kept under the profile: if the profile sags below the straight
line between the two ends, an end moves in to where the line touches it.
From the strongest row inside the box the profile is followed upwards and
downwards to the valley on either side, and a straight baseline joins the two
valleys, as when a peak is closed by hand on a lane plot. Two cases have no
valley:

- the band sits on a slope, such as the tail of a stronger band above it, and
  the profile keeps falling: the baseline ends at the **foot**, where a line
  from the other end touches the profile from below;
- the band leans on a stronger band with no dip between them: it is cut off
  at the **box edge** on that side, over a level baseline from the other end.
  Where the top of that stronger band lies well outside the box (the lane
  profile keeps rising for 3 rows or more beyond the box edge), the box
  stands on the **tail** of that band, and a level line would count the tail
  itself as band. The baseline is then the lowest line under the lane
  profile between the two ends, like a string drawn taut under the curve:
  the tail alone measures nothing, and a band on it measures what stands
  above the string. **Background from** then ends with "along the tail", and
  the lane curve of the box shows the bent line.

**The level of a valley.** A valley beside bare membrane is a low of the
noise: the first row beside the band where the smoothed profile stops falling.
Such a low lies under the membrane (by about half the grain of the profile),
and a line between two such lows lies under the membrane too. Every band then
reads high by the same number of counts: nothing for a clear band, but about
5%, 10% and 22% for bands whose top stands 4, 2 and 1 times the pixel noise
above the membrane. For the value, an end at a valley therefore takes the
level of the **membrane beside it**: the mean of the smoothed profile over the
row of the valley and the rows beyond it, up to 5 rows, as far as the profile
stays within 3 times its grain of the valley (a rise beyond that is another
band, a fall beyond that is a slope: neither is membrane). The line goes
through the middle of those rows on either side, so a membrane that slopes is
followed. With fewer than 3 such rows (a real valley between two bands close
together) the end keeps the level of the valley. It also keeps it where the
new level would lie further than 1.25 times the grain from the valley: a low
of the noise lies about half the grain under level membrane, so rows that lie
further off are not level membrane but the flank of something beside the band
(another band, a smear, the edge of a lighter patch), and their level is not
the level under the band. The baseline still begins and
ends on the rows of the two valleys; on the lane curve of a box its ends then
lie at the height of the membrane, a little above the lows of the curve. This
is for the value only, and for the blank boxes, which are read as the bands of
their row are: where the boxes are placed nothing changes, so no box moves. It
is not done in a band row read between the lows of the lane curve (below), for
a box on a tail, or for a box whose top or bottom was set by hand. Known
limits has the numbers.

Beside a stronger band a band may end sooner, at a **step**. A second,
smaller band right under a band can leave no dip on the profile, only a row
where its fall stops and then goes on. Where two lanes or more of a band row,
and at least half of its lanes with a band, show such a step that stands
clear of the grain, at the same distance from their tops, the baseline of
every lane of the row ends there (in a faint lane the step is there as well,
but does not stand clear by itself). The band is then closed between the two
lows nearest to it, as a small peak on the tail of a large one is closed by
hand, and not over a line that runs on under the next band. This is done only
in a band row that stands beside a stronger band (a stronger band within 15
pixels of at least half of its boxes): everywhere else a band keeps the line
described above, and the larger of two bands keeps the line under both. One
lane alone never ends at a step. On the 24 sample blots no baseline ends at a
step, and every value is what it was (Known limits for what the step does to
a value).

In such a band row (one that stands beside a stronger band) the **value** of
every band is read **between the lows of the lane curve itself**. The bands
of such a row are a few rows high and stand on a slope, and smoothing over
three rows lifts the low on either side of such a band and takes from its
top: a line between the smoothed lows reads the band at about half. So, for
the value only, each end of the baseline that is a valley or a step is moved
to the lowest row of the unsmoothed lane curve within one row of where the
smoothed profile has it (never past the top of the band), the baseline takes
the height of the lane curve in that row, and a line along a tail is drawn
under the lane curve itself. That is the line a person draws by hand from low
to low under such a peak in ImageJ's gel plot. **Background from** then ends
with "between the lows of the lane curve" (before "along the tail"), and the
lane curve of the box shows the unsmoothed curve with that line. The baseline
of a box on a tail is drawn, on the card and on the blot, between the two
rows where its band begins and ends: outside them it lies on the lane curve
itself and nothing is counted there, so the value is the same. Where the
boxes are placed nothing changes: the ends that decide where a box begins and
ends stay on the smoothed profile, so no box moves. A band row that does not
stand beside a stronger band, a box whose top or bottom was set by hand, and
the strips method are read as before.

A dip inside the box does not end the band when another top follows it inside
the box: a box that holds two bands is measured as it stands, both together,
and the Notices name it (**Two bands in box** in the workbook). Close bands are also
looked for on the surface of the lanes, not only on their mean: every
three-column strip of every lane of a row is read on its own, and a band is a
row that at least 40% of the strips mark with a top or with a step (a fall
that almost stops and goes on). Where the boxes of a row hold two bands, a
dotted line across each box shows where they part.

**One band per box.** The value of a box is of the band the user framed, as
with a box drawn by hand in ImageJ. The baseline is found as described and
may end outside the box, but the band intensity is summed over the rows of the box
only: nothing outside the box is counted. So:

- **Detect Band** ends the boxes of a row between two bands where it finds two
  in them (the dotted line; the lanes of the row must agree), at the same row
  in every lane. A region dragged by hand keeps the band nearest its middle,
  Detect Band on the whole image the stronger one; the status line says when
  boxes were ended this way. With **Include adjacent band** ticked nothing is
  cut. Bands that overlap without a dip in most lanes are not told apart
  (Known limits).
- **Detect Band** makes the boxes of a row tall enough to hold their bands.
  Where the boxes of a row end on the flanks of their bands, every box of the
  row gets the same rows added above and the same rows below, until a box
  holds 80% of its band: of what stands above the baseline between its two
  ends (the median of the lanes in which a band is seen and that do not stand
  on the tail of a stronger band). A box
  is not made to reach past a valley or a step of a lane profile of its row, into
  another box, or (by this rule) past the top or the bottom of the region that
  was dragged for it, and a row whose
  boxes were ended between two bands stays as it is. Boxes drawn or resized by
  hand are never changed. On the 24 sample blots this makes 41 of 234 boxes
  taller (10 of 60 rows, by one to seven rows); they read 10% higher (median),
  and up to 60% higher on a double band whose box had ended inside the lower
  band. Every other box reads what it read before.
- **Detect Band** puts the box of a lane on the band of its row. The boxes
  of a row have one height, and each is moved up or down its lane, by a few
  rows, to where it holds the most signal. What lies beyond the end of the
  band is left out of that sum: where the lane has come down to the foot of
  the band (12% of its top) outside the lines of the row and then goes up
  again by a tenth of the top, something else begins there (a hot pixel of a
  long exposure, a speck, the band of another row), and it does not draw the
  box towards it. Before, one hot pixel seven rows under a faint band drew
  the box two rows down: the box then ended on the upper flank of its band
  and left part of it outside. Two bands that both lie in the lines of the
  row (a doublet) stay together, and so does all that runs into the band
  without such a low. On a 44 s exposure with nine faint bands this moves
  one box of nine (two rows up; it holds 99% of its band instead of 94% and
  reads 6.9% more), the same in each of 40 regions dragged round the row. On
  the 24 sample blots 6 of 234 boxes of whole-image Detect Band move
  (samples 17, 18 and 19), and 21 of 2,692 boxes of 660 regions dragged by
  hand (samples 13, 16 and 18); every other box reads what it read before.
  What a hot pixel beside a band still does to the value: Known limits.
- **The same band gets the same box however the region was dragged.** A
  region dragged by hand is a little different every time, and Detect Band
  reads the region itself (how bright its membrane is, where its lines rise
  and fall), so its first boxes go by the region. The boxes of a dragged
  region are therefore seated on their bands, and the row is then boxed once
  more in the region that its own boxes give, and again, until that region
  stays the same. That region has a good third of the box height to spare
  above and below the boxes, and at each side a lane and four columns beyond
  the inner side of the outermost box. It reaches further where the band of
  an outermost lane is wider than a lane and still stands at half its height
  there (to two columns beyond the end of that band, so that no band is cut
  off by its region), and it ends sooner where a band of the next lane
  begins, so that a row dragged for some of its lanes keeps to those lanes.
  Where the regions do not come to rest (a row too grainy for Detect Band to
  tell where its bands end is boxed by the region it is given), the boxes
  that are kept are the last ones that the region round them gave back on
  the same bands; boxes whose region reaches a second row of bands stay as
  they are. Seated means: a box that lay on another band than the rest
  of its row is put back on the line of the row; a box holds the top of its
  band where that lay a row or two outside it; neighbouring boxes that stood
  apart meet at the lowest point between two bands that run into each
  other; and in a band row beside a stronger band every box runs from the
  low above its own band to the low below it (of a flat low the row nearest
  the band), lane by lane and not all lanes cut at one row. Such a box may
  reach a little past a region that was dragged tightly. Where a second band
  lies close under the band of such a row, a box is ended at the low between
  the two only where more than half of the lanes of the row show that low,
  at about the same distance from their tops (two rows): the lanes of one
  row are ended alike. A lane that shows the low under its band less
  clearly than the lanes beside it goes by its row: where that low is too
  small to stand clear of the grain and the curve falls on after it (what
  follows has no top of its own in that lane), its box is ended at the row
  where its own curve stops falling, if more than half of the lanes of the
  row end their band there (within a row) and the top of the box lies on
  the line through the tops of the row (four lanes or more; three lanes are
  taken to lie level). A box that only reaches a row past the low of its
  band, onto a rise, is not ended by this. Whether the smoothed curve of
  such a lane still dips at the foot of its band, by a count or two, or
  falls on by as little, goes by the columns its box happens to take, and
  those go by how many lanes were dragged. So a lane whose baseline runs
  more than two rows past the low that more than half of the lanes of its
  row show together (a valley, or a step that stands clear of the grain)
  also ends at its own step there: the fall of the smoothed curve slows to
  under half of the falls beside it, the lane curve itself stops falling,
  and that within a row of where the row ends. Its baseline then ends at
  that step ("step below"), and the box with it; the lanes that show the
  low of the row are read as before. And in a band row of just four lanes,
  three boxes that hold their top give the line of the row, so that a
  fourth box that Detect Band put on the flank of the band above is put
  back on its band. Top and bottom of the boxes are
  found once more where their sides were still moved in the last round (a
  baseline is found in the columns of its box, so its ends could lie a row
  from where the box ends). Boxes that are cut off at an edge of the region (the
  strongest row of half of them or more is their first or their last row:
  they lie on the tail of a band outside the region) are not boxed again.
  Where the region begins on the tail of a strong band above the band that
  was dragged round, so that Detect Band takes that tail for the main band
  or for a row of its own, the region is read again from the low between
  the two on, and the boxes lie on the band inside the region (a tail is
  told by its boxes: half of them or more cut off at that edge of the
  region, a third of those ending in a low on their other side). A region that
  holds two rows of bands is not boxed again, and with **Include adjacent
  band** ticked the boxes stay as the region gave them. That a region holds
  two rows of bands is said of the region as it was dragged; that a faint
  band next to the main one was left out of the boxes is said of the boxes
  that are kept (of the region that gave them), so the same row is told of
  the same way. Whole-image **Detect Band** is not changed by this. What it
  reaches and what not: Known limits.
- Boxes of **Detect Band** meet where their bands meet. The boxes of a row
  are placed with one width. Where two neighbouring bands run into each
  other, no boxes of one width hold both of them from side to side: the side
  the two boxes share lay a column or more off the lowest point between the
  bands, and the end of one band was in the box of the other. That side is
  put at the lowest point between the two bands, and the two boxes are then
  as wide as their bands. Two bands run into each other when the line across
  them (the mean of every column over the rows of the boxes) stays above a
  quarter of the lower band between their two tops and has a dip there, five
  times the noise of a column deep. Nothing changes between two bands with
  membrane between them, in one smear without a dip, beside a box without a
  band, or in boxes drawn or resized by hand, and no top or bottom moves. On
  the 24 sample blots a side of 76 of 234 boxes moves (29 of 60 rows; by one
  column in 50 boxes, by two in 21, by three or four in 5). These boxes read
  1.1% differently (median; 5.7% at the 90th percentile). Eight read more
  than 5% differently: sample 02, row 1, lane 1 (+7%, four columns of its
  band were outside the box); sample 13, row 2, lanes 1 and 2 (+19% and
  −25%, boxes of 10 columns whose side moved by 3); sample 18, rows 5 and 6,
  lanes 3 and 4 (+7%, −8%, +15%, −14%, boxes of 14 columns); and sample 08,
  row 1, lane 2 (+27%), where lane 3, whose box did not move, reads 30%
  higher too. In that row the cause is not the columns that changed boxes:
  the baseline of a row may reach 3.5 widths of its bands, the width came
  out a little larger (7.41 to 7.45 rows), the reach one row longer (19 to
  20), and with that row the baselines of lanes 2 and 3 ended at other feet
  (rows 65 to 92 before, 52 to 105 after). The notices named this row before
  as one whose values depend on where the box begins and ends (±21% and
  ±30%). Every other box reads what it read before.
- A box of **Detect Band** is as wide as its band. Where a band goes on past
  the left or right side of its box and there is room beside the box (no
  other box right there), the box counted less than the band: the region was
  dragged a few columns short of the last band, or the one width of the row
  was too narrow for this band. That side is moved out to the end of the
  band. The band is followed on the line across it (the mean of every column
  over the rows of the box that are counted) and over the baseline the box
  is measured with, so that a column is added for what it adds to the net
  volume: the band goes on while the line stands a quarter of its top above
  the baseline, and ends where the line stops falling or has come down to
  12% of the top. Where the line clearly turns up again, another band
  begins, and the side is put at the lowest point before it, if the line has
  as clearly come down to that point from the side (a side that already lies
  as low as that point, within the noise, stays). A side is moved when the
  band stands in two columns in a row there, the last column of the box
  counted: so also a side that lies half way down the flank of its band,
  with one column of the flank past it. A side is never moved into the next
  box, nor by more than half the width of its own box, and it may leave the
  region that was dragged. A band that is still coming down where the next
  box begins takes the side as far as that box; two boxes whose bands both
  go on into the gap between them meet at the lowest point between the two
  bands. A side stays where it is when the band stays level as far as that
  room goes (a smear, or a neighbour without a box), when it is still coming
  down half a box width from the side with no box there, when what would be
  added is more than half of what the box holds (such a box is not on its
  band), when another band lies half in the box, in a box in which no band
  is seen, and in boxes drawn or resized by hand; no top or bottom is moved.
  In tests with known amounts (three bands in a row, boxed through regions
  dragged up to 10 columns short of the last band or begun up to 10 columns
  inside the first: 702 boxes) 13 boxes read more than 3% low before this
  rule (93.2% at the lowest), each named by the notice **Band wider than its
  box**; with it none does, no box is named, and every box reads 98.3 to
  100.4% of its amount. (Most of what a short drag cuts off is already
  recovered by the region that a dragged row is boxed in, above.) A box from
  the first to the last column of a strong band, its sides half way down the
  flanks, read 95.5% and reads 99.3% (300 made-up bands); a box that holds
  its band from foot to foot is not touched (none of 1,500 made-up bands,
  strong to faint; of 1,500 boxes close round their bands, 5 on the faintest
  gained one or two columns by the noise, with no change of the mean). On
  the 24 sample blots 10 of 234 boxes are widened, by 1 to 11 columns:
  sample 02, row 1, lanes 1 and 8 (+2.8% and +2.5%); sample 09, row 1, lanes
  1 and 3 (+11.7% and +12.6%, the glow beside two saturated bands); sample
  12, row 1, lanes 1 and 2 (−0.4% and +9.2%; one band that runs across the
  lanes, lane 2 now up to the box of lane 3); sample 13, row 1, lane 2
  (+24.9%, a box of 10 columns that gained 2) and row 2, lane 1 (+3.8%);
  sample 19, row 4, lane 2 (+2.3%); and sample 24, row 1, lane 1 (+4.1%).
  Every other box reads what it read before. On the two example blots that
  come with the app no box is widened: each holds its band from end to end.
- Membrane that is lighter beside a box than under it is not taken for the
  band going on. On a background that gets lighter to one side, the
  membrane next to a box stands above the baseline of that box with no band
  on it, and a side that is followed over that baseline alone (above) went
  out over a few columns of it. So the membrane beside the box (read for
  each column at the two rows where the baseline of the box ends, over the
  columns that are looked at on that side) is compared with the membrane
  under the box, and where it clearly lies higher (by more than four times
  the noise of that comparison) the line is read a second time on that
  side, each column over its own membrane, from the last column of the box
  outwards. A side then goes, and a box is named by **Band wider than its
  box**, only as far as the band goes on in both readings: the second one
  can hold a side back or keep a box from being named, and never the other
  way round. Where the membrane beside the box lies lower than under it, or
  no higher than the noise takes it, there is no second reading. On made-up
  blots with a background that gets lighter across the lanes
  (`benchmark/make_synthetic.py`, 50 blots, 760 boxes) the box of the last
  and faintest lane had gained 6, 4 and 2 columns of membrane on three of
  five copies, and two of them were named; with the second reading the
  three boxes are as they were before the sides were moved out (98.3%,
  100.2% and 97.4% of the true amount; 98.6%, 101.0% and 96.2% with the
  membrane in the box), none is named, and no other box changes. A faint
  band in a box that holds it, on a membrane that rises gently, was named
  on up to 9 of 60 made-up blots and is named on none. Nothing changes on
  the 24 sample blots: not one of the 234 boxes of the batch, of the 1,948
  boxes of 432 regions dragged round their rows, or of the 7,762 boxes of
  rows drawn again 33 times each.
- **Detect Band** counts a band that is darker at its two ends as one lane.
  Such a band shows two tops along its row, and the first click on Detect
  Band, which guesses the number of lanes from the tops, took it for two
  bands: on the example target blot that comes with the app it placed four
  boxes on the three bands of each group. A stretch of a row with several
  tops is now one band where it is as wide (0.7 to 1.3 times) as the
  stretches of the same group that show a single top: the lanes of a blot
  are equally wide, so it cannot hold two of them, while two bands that
  touch make a stretch about twice as wide and stay two. Beside such a band
  the tops of two neighbouring bands are no longer taken for one band
  because they lie close: they sit at the ends that face each other. The
  example target blot now gets three boxes a group on the first click, the
  same boxes and values as with **Lanes** set to 3. On the 24 sample blots
  the first click gives the lanes, boxes and values it gave before (234
  boxes). A lane count that was typed, and a region dragged by hand, were
  never guessed and are not changed. What the guess still gets wrong: Known
  limits.
- **The lanes of a dragged region are counted.** A region dragged by hand
  used to take the number that stood in **Lanes**, which had to be set
  first. Its bands are now counted from the picture: the count is put into
  **Lanes**, the boxes are placed with it, and the status line says that the
  lanes were counted. A wrong count is put right as before, by typing the
  number into **Lanes**; the boxes are then placed again. A number typed
  into **Lanes** for an image is used as it is from then on, for the
  regions that are on the image and for those dragged on it later; until
  one is typed, every region is counted by itself, so two groups of one
  image may have different numbers of lanes. Whole-image **Detect Band**
  guesses its lanes as before.
  The region is read as **Detect Band** reads it, and a line is taken across
  its clearest band row. The line follows a row that runs up or down across
  the region: in every column the band is looked for up to half the height
  of the row higher and lower, but never among the rows of another band row
  of the region. Along the line the bands show as stretches. The width of
  one band is the median width of the stretches that show one band (one
  top, or a top at each end with the line low between them: a band darker
  at its two ends). A stretch 1.6 times that width or more holds as many
  bands as its width gives; a stretch between 1.3 and 1.6 times holds two
  where it shows several tops and the narrower of its two parts is at least
  0.45 of a band wide (a smudge at the end of a band is not a band of its
  own); narrow pieces that lie in one lane are one band together, and a
  speck is none. Where no stretch shows one band, the bands are counted by
  their tops, and bands that touch are parted where the dips between them
  are evenly spaced. A single faint row is read as it lies, and its bands
  are counted by the width of its stretches alone: its grain stands as high
  as its bands, so one faint band shows several tops.
  The band rows of one membrane share its lanes, so a faint row is not left
  to itself: where a clearer band row lies above or below the region in the
  same columns (within twice the height of the region, and at least 24
  rows; stronger than the row of the region, and at least 0.3 times as
  strong as the strongest band row there), that row is counted too, in a
  box of its own, and where every band of the region lies on a band of
  that row, or the region shows no band at all, the count of that row is
  taken. Where that gives another count than the region alone, the status
  line says that the lanes were counted on the clearer row beside.
  How often the count is right was measured on regions dragged 35 ways each
  round the same row (top and bottom up to two rows higher or lower, the
  sides three columns in or out, and the region 8 and 16 columns wider),
  with the lanes of every row counted by eye beforehand. On the 55 rows the
  rules were made on (the 24 sample blots and four scans of the lab; 1,925
  regions) 96.5% of the regions get the right count, and 50 rows get it
  however they are dragged. On 15 further scans (39 rows, 1,365 regions)
  the rules as they stood got 86.4% of the regions right (clear rows
  88.5%, faint rows 90.6%); the two rules above on a row that runs up or
  down and on a smudge at the end of a band were made from what went wrong
  there, and 94.9% were right after that. On 14 scans more, picked by a
  rule set beforehand, with the lanes written down before the count was
  run and no rule changed afterwards (45 rows, 1,575 regions), 96.5% of
  the regions are right and 42 rows are right however they are dragged:
  clear rows 99.4% (945 regions), faint rows 93.6% (455), rows in which two
  or more lanes show next to nothing 81% (105), rows of weak bands in grain
  100% (70). Rows of three lanes were right in every region there (980),
  rows of nine lanes in 90.8% (595). What goes wrong: Known limits.
  A lane count that is typed gives the boxes and the values it gave before.
  Checked with the count typed, old against new: the 24 sample blots
  (whole-image **Detect Band**, 180 regions dragged by hand and the 1,980
  redrawn ones), 550 regions on two scans with a faint row under a
  saturated band, 132 regions on two more scans and the 23 made-up blots
  with known amounts give the same boxes and the same values, digit for
  digit.
- **A band reads the same whichever lanes of its row are dragged with it.**
  A dragged region is split evenly into its lanes before the boxes are
  fitted, so the same band dragged with two of its neighbours and with
  eight could get a box that begins a column or two further on and a
  baseline that ends a row further on: about 1% on a clear band, 5 to 19%
  on a faint band six rows high. Once the boxes of a region are placed, the
  band row they lie on is therefore read as a whole, across the whole width
  of the image. Its bands are counted as the lanes of a region are; the
  width of a lane is the usual distance between neighbouring bands; and a
  run of lanes is a stretch of the row in which every lane shows its band
  (a lane without a band ends a run). Each run that the region holds a band
  of is then boxed as if it had been dragged by itself: in its own columns
  (four to spare at each side), in the rows from the low above its bands to
  the low below them (two to spare), and with as many lanes as it has
  bands. The boxes that this places on bands inside the dragged region take
  the place of the boxes that were placed. What a band reads then goes by
  its band row, and not by where the region begins and ends or by how many
  lanes it holds. The number of boxes stays what **Lanes** says, typed or
  counted: a box on a lane in which the row shows no band stays as it was
  placed. All boxes stay as they were placed where the region does not hold
  the middle of the band row (it was dragged through the bands or beside
  them), where the row cannot be read, where a run does not give one box
  for each of its lanes, where the boxes of a run lie a lane off (below),
  where a box of the row lies on the band of no box
  that was placed, or of two, and where a box of the row would reach more
  than a column further into the box beside it than the placed boxes did
  (the row then shows one band where two lanes were boxed).
  Boxes a lane off: the bands of a run are kept as the row was read (the
  middle column of each), and the boxes placed on the run, left to right,
  are its lanes, left to right. Where a box holds the middle of the band of
  another lane, the boxes of that run are not used. This was seen on one
  real scan: a dark patch at the left edge of the membrane was read as two
  more lanes of the row, the eight boxes placed in the region of the row
  left the second band without a box and gave the last band two, and six
  of them took the place of six boxes that had each been on its band. A
  box that only misses the middle of its own band (a faint band to one
  side of its lane) is not a lane off, and such boxes are used as before.
  Checked on the sample blots, the build before against this one: 60 band
  rows dragged in 928 ways (whole, moved by up to 3 pixels at each side,
  and the first and the last lanes of a row alone; **Lanes** counted and
  typed), 3,280 boxes: no box and no value differs. That scan is one of
  the held-out test scans (set U) and was not opened with this build: the
  rule was made after its result with 1.1.0 was known, and was checked on
  the boxes and band middles that 1.1.0 gives there, and in a test that
  hands the row such boxes. Whole-image **Detect Band** does not take
  this step: the 234 boxes of the 24 sample blots are what they were, digit
  for digit. A drag takes 0.2 to 0.8 s longer (measured on four blots).
  Checked, the build before against this one. On the scan with a faint row
  under a strong band (nine lanes), 29 runs of 2 to 7 lanes against the
  whole row: 104 of 107 boxes read the very number of the whole row
  (before: 30, and 35 more than 5% off), and the 451 regions round its
  first three lanes all read what nine lanes read. On the 24 sample blots,
  351 runs of 2 to 7 lanes with **Lanes** typed (1,049 boxes): 614 read
  the very number of the whole row (before 108), 827 are within 1% (403),
  156 differ by more than 5% (273); in 30 of the 52 rows no box differs by
  more than 1% (before: 3). Of 60 rows dragged whole by hand in 11 ways
  each, 54 give one result however they are dragged (before 42). On ten
  made-up blots with known amounts (152 bands), 346 of 360 boxes of
  three-lane runs read the number of the whole row (before 144), and the
  whole row reads the true amount as well as it did (0.988 at the median;
  of the 604 boxes that changed, 177 came nearer the true amount by a
  hundredth or more and 6 went further). On the 16 made-up blots with a
  faint row on a tail, 996 of 1,856 boxes read the number of the whole row
  (before 498), and measured over true is what it was (0.79 to 0.84 for
  every length of run). What this does not mend: Known limits.
- A box of **Detect Band** does not begin on the flank of a stronger band.
  Where the strongest row of a box is its first or last one, the box is
  measured as a band that leans on a stronger one (cut off at that edge, over
  a level baseline); placed one row lower, the same band is measured from
  valley to valley, and on a faint band under a strong one the two readings
  can differ several times over. So rows are taken off that edge, one at a
  time, until the strongest row of the box is neither its first nor its last
  one. The shorter box is kept where a band is left in it that stands out
  (its top five times the noise of a row of the box above its baseline):
  the band is then measured from the valley. Where no such box is left (the
  profile only falls from that edge), the box stays as it is. The value of a
  box that was shortened in this way is the valley-to-valley reading, lower
  than the reading it replaces (Known limits); no other box changes, and no
  box of the 24 sample blots is touched by this rule.
- A box of **Detect Band** beside a stronger band holds one band. Where the
  profile inside such a box dips and rises again to a smaller top (less than
  half as high above the dip as the band of the box), the box ends at the dip
  and the smaller top is left outside. Two tops of like height stay in one
  box, measured together and named by the notice, and so does every box that
  is not beside a stronger band, a box whose strongest row is its first or
  last one, a box without a band, and a box drawn or resized by hand. A cut
  that would leave fewer than three rows, or nothing above the baseline, is
  not made. No box of the 24 sample blots is touched by this rule.
- A box of **Detect Band** ends where counting ends. Rows of a box that lie
  beyond an end of its baseline are not counted, so a box that reached past
  that end framed more than was measured. Such a box is cut back to the end
  of its baseline, box by box: the boxes of a row may then differ by a row or
  two, as their bands do, and the two teal lines of a clicked box lie on its
  top and bottom edge. No value changes by this (a cut that would change the
  band intensity of any box is not made); the raw volume, the area and the
  robustness range are those of the shorter box. On the 24 sample blots 7 of
  234 boxes are cut back, by one or two rows, and every band intensity is what
  it was. Boxes drawn or resized by hand, and boxes ended between two bands,
  are not cut.
- A box that was ended between two bands keeps the baseline of the box as it
  was: the two ends are found on the uncut box, under the whole group of
  bands, and the rows of the cut box are summed over that line. The same holds
  for a box whose top or bottom is dragged inwards by hand (so that a second
  band falls outside, for instance): the baseline it had stays, only the rows
  summed change. The other boxes of the row follow with the same edge: their
  other edge stays and all boxes keep one height, so a row that began and
  ended on the same rows still does. Without this, the baseline of a cut box beside a stronger
  band would end on the top of the band that was cut off. A box that is moved
  keeps the rows its baseline is found on until it no longer touches them;
  made as tall again as it was, it is measured as it stands. The workbook
  names these rows (**Baseline found on box**), and the two ends of every
  baseline (**Baseline first row**, **Baseline last row**).
- Only what you change in one box changes in its row. Dragging the top or
  bottom moves that edge of the row and leaves every box its own sides;
  dragging a side gives the row the new width, about the middle of each box;
  a box that is only moved, or clicked, leaves the others where they are.
  (Before, any touch of one box gave the others its width as well, so the
  sides Detect Band had found for them were lost.)
- A change taken back by hand is taken back in the numbers. A box that comes
  back to a place where it has been is measured as it was there, and the
  other boxes of its row go back to where they stood while it was there, with
  the heights and sides they had. A box you have set by hand in the meantime
  is not put back. What a box remembers for this (up to 16 places) is saved
  in the experiment file and kept by Undo.
- A box drawn by hand is measured like any other, over its own rows. To
  measure two bands together, make the box hold both; the notice **One box
  holds two bands, measured together** then names it.
- Where an end of the baseline lies inside the box (a valley inside it, with
  the flank of the next band beyond), the rows of the box beyond that end are
  not under the baseline and are not counted. For such a box the band intensity
  is not the raw volume minus background per pixel times area (8 of 234 boxes
  of the sample set, by 0.1 to 24%).
- A band that reaches past its box is read low by the part outside. The
  notices **Band taller than its box**, **Band wider than its box** (the band
  goes on two or more columns past the left or right edge, where no other box
  lies right beside it, and only for a box in which a band is seen; **Band
  wider than box** in the workbook) and **Box low for its band** name such
  boxes: make the box larger, unless a second band is in the way. Detect
  Band moves the sides of its own boxes out to the end of such a band
  (above), so **Band wider than its box** is left for boxes drawn or resized
  by hand, for boxes kept from an earlier detection, and for a band whose
  end Detect Band did not find or did not take. The band is told over the
  baseline the box is measured with: it goes on where the line across it
  stands a quarter of its top above that baseline for two columns or more
  and then ends within the room looked at (as far as the next box, at most
  half a box width), or is still coming down where that room ends. Where
  the membrane beside the box is clearly lighter than under it, the band
  has to go on over that membrane as well (the second reading, above):
  lighter membrane beside a box is not named.
  Membrane beside a box that is lighter than the lowest place near it, but
  not above the baseline of the box, is not a band going on (builds before
  this one could name the edge of the membrane beside the last lane).

The workbook names for every box how each end of the baseline was found
(**Background from**). With **Baseline marks** ticked above the image, a box
that is clicked shows the two ends of its baseline as teal dashed lines, and
its lane curve with the baseline, the edges of the box and the part that is
counted in a corner of the image (hovering a box says so). The curve is drawn
to the scale of the band of the box: what lies beside it (the flank of a
strong band next to a faint one) is shown for a few rows and runs off the
card where it is much higher. The curve on the card is the one the ends of
the baseline are found on, the lane profile smoothed over three rows, so the
two ends of the baseline lie on its rows: a step or a foot on the point of the
curve for their row, a valley on the row of its lowest point, at the height of
the membrane beside it (a little above that lowest point, see above). An end
at the edge of the box is drawn out to the edge of its row, as the teal line
on the image is.

Versions up to 1.0 read the background from thin strips directly above and
below the box (their median; where the two differed by more than twice their
noise, the strip with less signal alone, or the level midway between them on a
sloped membrane). That way cannot measure a band on the tail of another band
and reads a band taller than its box too low. It is kept under **Experiment ▸
Background method ▸ Strips (version 1.0)** so that earlier results can be
repeated, and an experiment file saved with version 1.0 opens with it. On
ordinary bands the two ways give similar ratios: on the 24 sample blots the
ratio of a lane to the first lane of its row differs by a median of 4%
between them (a fifth or more in one ratio in eight), and the lane profile
reads about 7% higher, because its baseline lies lower than the strips beside
the box do.

Numbers from version 1.1 on are therefore not the same as those of version
1.0 unless the strips are chosen. Every export says which was used: the
**Method** sheet of the workbook, `methods.txt` and `analysis_record.json`
name the version of the app and the background method, and the record names
for every box how its background was found. [CHANGELOG.md](CHANGELOG.md)
lists what changed between the versions.

The notices under the **Band rows** list name only what is left for you to
decide or to put right: two bands at one box, a band without a box, a band
that goes on past the side of its box, and a ratio that cannot be worked
out. What is good to know about a value, but asks nothing of you, is not
listed there: saturated pixels (red on the image, counted on the line of the
row), a box without a band (dashed on the image), a band hardly above an
empty box, a value that moves with the box, a box lower than its band (a box
of Detect Band holds 80% of its band on purpose), and a target and its
control on different image files. The export writes every notice, those and
these (the **Notices** sheet of the workbook and `methods.txt`).

The notices say when

- a band contains **saturated pixels**: pixels clipped at the signal end of
  the file's range (the largest value for bright bands, 0 for dark bands on a
  light ground, in 16-bit and 8-bit files alike). Such a band is stronger than
  its number says; it needs an image taken with a shorter exposure, since
  changing the contrast on screen does not bring the clipped values back;
- a box **looks empty** (the strongest third of the box's lines stands less
  than 2 pixel-noise levels above the background strips, and the box is either
  within the noise of a box of its size or under a quarter of the strongest
  band of its image, so faint bands on a noisy blot are kept). Close beside a
  stronger band those strips lie on that band and on the next one, and a
  faint band between them has no contrast: there a box holds a band when its
  lane profile has a peak of its own, with a valley on each side and the top
  5 times the noise of a row of the box above the baseline, unless the box is
  not above blank. The workbook has a **Band seen** column;
- a **band reaches past its box** at the top and bottom, so that the
  band is taller than the box (strips directly above and below the box stand
  more than 8% of the band's height above the strips beyond them). What
  lies outside the box is not counted: make the box taller. The workbook has a **Box cuts band** column;
- **no ratio is calculated** for a lane, because the box it would be divided
  by holds no band or measures zero or less. The lane is left empty in the
  data table and does not count as a replicate.
- a box is **not above blank** or **detected, quantify with caution** (see
  below).

**The blank.** An empty box seldom measures exactly zero: on the lane profile
the app takes the highest row of the box for the top of a band and draws a
baseline beside it, so noise alone leaves a small value, above zero on two
empty boxes of three (on nearly every one in a band row read between the lows
of the lane curve). The app therefore measures what an empty box
gives on each image: boxes of the size of a row's boxes are placed on bare
membrane in the lanes above and below the bands (up to 1000, clear of every
box and of everything that stands out of the ground) and measured with the
background method in use, their baselines reaching as far as those of the
row's bands, and read as the bands of the row are (the level of the membrane
at a valley; between the lows of the lane curve where the row is read so).
Their 95th percentile is the **blank limit** of the
row. Nothing is subtracted from any band intensity. A box that measures no more
than the limit is **not above blank**: it cannot be told from empty membrane
(a lane without the protein, for example). It keeps the value it measured, so
that such a lane still has its bar in the chart, but that value is noise and
not an amount. In the data table the value carries a dagger (†); in the chart
a dagger stands above its bar, the bar is hatched when none of its replicates
is above blank, and a line under the chart says what the dagger means. The
**Blank mark** box beside the chart (ticked at first, shown only when there is
such a lane) takes the dagger out of the table, the chart and the legend text,
for those who want to use them as they are; the workbook's **Blank** column
and the Notices still name the lane; no ratio is calculated from a loading-control box that is not
above blank. A box above the limit but under 4 times the limit is **detected,
quantify with caution**: the band is there, its amount is uncertain. With
fewer than 50 blank boxes on an image there is no limit, and the **Blank**
column of the workbook says so. That is common on tightly cropped blots: on
the 24 sample blots 64 of 234 boxes (in 8 images) have no limit with the lane
profile, 54 with the strips. The workbook also gives **Blank limit (95th
percentile)**, **Blank median** and **Blank boxes** for every box.

For every box the workbook also gives a **robustness range**: the columns
**Band intensity low**, **Band intensity high** and **Band intensity range (±%)**. The
box is measured again at 26 places beside the drawn one (moved by 2 px left,
right, up and down, and with every side 1 px further out or in, each with its
own baseline), and the lowest and highest band intensity are reported.
A band well inside its box changes by a few percent; a fuzzy, cut or
saturated band changes far more, and its number depends on where exactly the
box was drawn. The band intensity itself is not changed by this.
With the lane profile a second range is given, **Band intensity low / high (sides
only)**: only the left and right edge of the box are moved, over the baseline
of the drawn box. Where a stronger band lies within 15 pixels of a band and
the full range is 20% or more and more than 3 times this one, the value
depends on where the box begins and ends: the band stands on the tail of its
neighbour. The Notices then name the row
and its lanes (**Value depends on box top and bottom**): compare the lanes
within the row only, with all boxes at the same height, and do not report
amounts. Setting the top and bottom by hand does not make such a value
steadier. Where the same holds with no stronger band near, the box is low for
its band or does not sit in the middle of it (**Box low for its band**): make
the boxes of the row taller, all to the same height.

One background method is used for a whole analysis. For every box the
workbook, `batch_bands.csv` and `analysis_record.json` also give the net
volume by the other method (**Band intensity, strips method (for comparison)**, or
**..., lane profile (for comparison)** when the strips are chosen), so that the
two can be compared on the same boxes. Nothing else is worked out from it.

**Known limits.** Measured on test blots with known amounts (`benchmark/`):

- A weak band close to a stronger one is read too low, because its baseline
  cannot end in a valley on both sides. A weak band between two neighbours
  read 33%, 25% and 5% low with 10, 12 and 15 pixels between the bands, and
  the ratios between its lanes were off by 29%, 12% and 2%. Report ratios
  only for such bands. The strips of version 1.0 give no value there at all.
- A box is read for what it holds. On bands of known amount with the shapes
  of real bands (`benchmark/results/low_box`, `benchmark/results/one_band_per_box`)
  the part of the band inside the box is read 4 to 6% low at every box height
  and never high. Against the whole band a box reads low by what it leaves
  outside: boxes 8, 10, 14 and 20 pixels high held 75, 81, 88 and 94% of these
  bands and read 28, 24, 18 and 12% low. So the value depends on the height of
  the box (15% between 8 and 20 pixels, median): keep all boxes of a row at
  one height, as Detect Band places them (the rows it then takes off a box
  are rows that were not counted), and compare lanes within a row. With
  one height the ratios hold (an 8-fold step is read within 1%); where the
  strong bands of a row are taller than the weak ones, a low box cuts more of
  them and an 8-fold step read 9% too small at 8 pixels, 4% at 20.
- The robustness range is wide for a low box (about ±23% at 8 pixels, ±16%
  at 10, ±9% at 14 in the tests), because a box moved or made smaller holds
  less of the band. The notice **Box low for its band** names such rows.
- Boxes of a row placed by Detect Band may differ in width since the sides
  between bands that run into each other are put at the lowest point between
  them. Detected again, the ratios of the lanes of such a row to its first
  lane move by 0.9% (median over the lanes of the 29 rows of the sample set
  that changed; 8% at the 90th percentile, 37% at most, between the two
  lanes of sample 13 named above). Boxes kept in an experiment file stay as
  they were saved.
- Detect Band moves a side out only to an end of the band that it finds
  before the next box and within half the width of the box, and only by what
  holds no more than half of what the box already holds. A band that goes on
  further is named by **Band wider than its box** when it is still coming
  down where that room ends, and is not named when it stays level there: a
  box on one half of a band with a flat top, a smear beside the band, and
  the band of a neighbour without a box look alike. Check by eye that each
  box lies on its band. Detected again with this build, 10 of the 234 boxes
  of the sample set are wider and read −0.4% to +25% differently (above);
  boxes kept in an experiment file stay as they were saved.
- On a membrane that gets lighter across a lane, a side on the lighter side
  of a box is moved as on a level membrane: one that lies on the flank of
  its band with less than a quarter of the top beyond it stays. Builds
  before the second reading moved such a side out, with the membrane beside
  it. A made-up band in a box whose sides lie where its flanks have come
  down to a quarter of the top, on a membrane that rises by 18 to 30 a
  column, reads 97.6 to 99.1% of its amount, as the mean of 40 blots at
  each of four band strengths (97.8 to 99.7% on a level membrane; 98.5 to
  99.5% before). On the darker side of such a box the flank lies below the
  baseline of the box and is not followed, with or without the second
  reading: a band boxed half way down both flanks reads 98.0 to 99.1% on
  such a membrane (98.2 to 99.5% before), 99.3 to 100.3% on a level one
  (means, as above). The membrane of a column is read from six pixels and
  taken over five columns, so beside a light stripe with a sharp edge a
  side can end a column before the foot of its band.
- A baseline that ends at a foot can end somewhere else when the reach of
  its row grows by one row (sample 08, row 1, above). The robustness range
  of a box moves the box only, not the reach of its row, so it need not
  cover such a change.
- Detect Band of builds before the 80% rule placed lower boxes on some rows
  (10 of the 60 rows of the sample set). Detected again, such a row reads
  higher (10%, median); the ratios of its lanes to its first lane moved by
  1.8% (median; 15.5% at most, on the double band named above). Boxes kept in
  an experiment file stay as they were saved.
- Numbers from builds that summed beyond the box (lane profile before
  "one band per box") are not comparable with later ones: on the 24 sample
  blots the same boxes read 5% lower (median), one in ten 24% lower or more.
  Measure an analysis with one build throughout.
- Two bands closer than about one band width (five rows apart on a small
  image) overlap. Detect Band ends the boxes between them only where the lanes
  of the row agree on two bands; where the profile does not fall between them
  it may take them for one, and no notice says so. A box ended between two
  overlapping bands holds part of each: its value, and the order of the lanes,
  depend on where the edge lies. On the test blot (two faint bands five rows
  apart under a strong one) a 7-row box read 53 to 63% of the 10-row box over
  both, and one pixel up or down moved the value by 15 to 22% in every lane
  alike: the ratios between lanes held (correlation 0.99 with the values
  before the move), the amounts did not. Report such bands as ratios, with
  care.
- **The same box can give two values.** A box that Detect Band ended between
  two bands, or whose top or bottom was dragged inwards, keeps the baseline of
  the taller box it came from; a box drawn by hand on the same rows finds its
  baseline for itself. On the test blot above the box drawn by hand read 17 to
  44% lower than the cut box on the same rows. The column **Baseline found on box** of the workbook (and
  `baseline_found_on_box_rows` of the record) says which a box is, with the
  rows of the taller box, so an analysis can be repeated from its record. Keep
  one way within a row: the boxes of a row that Detect Band placed, or that
  followed one dragged box, are all of one kind.
- The robustness range of a faint box beside a strong band can be several
  hundred percent: a box moved two or three rows towards the strong band
  touches it and reads many times the value (±497% for the faintest lane of
  the test blot above, ±47 to 76% for the other lanes).
- A very faint band is no longer read high, but it is still not read exactly.
  On 1,152 bands of known amount added on bare membrane of 10 real blots
  (boxes on the known places of the bands) the median reading of bands whose
  top stands 4, 2 and 1 times the pixel noise above the membrane is 1.3%,
  1.2% and 0.1% above the true amount (5%, 10% and 22% above with the level
  of the valley itself), and on 408 such bands on 20 of the 24 sample blots,
  which had no part in setting the rule, 0.0%, 2.9% and 4.0% below (5%, 9%
  and 23% above). A single band is still off by 5%, 11% and 20% (median of
  the errors without their sign; one band in ten by more than 17%, 38% and
  60%): that is the noise under the band, which no baseline removes. Half as
  high as the noise, a band reads 14% high and is off by 44%.
- Beside a flank the level of the membrane reads a faint band low. Where the
  membrane a few rows beside a band is brighter than under it (a smear, the
  edge of a patch, the foot of another band) the rows beyond the valley lie
  on that flank, and where their level is still within 1.25 times the grain
  of the valley it is taken. On made-up blots with a flank 5 grains high nine
  rows above the middle of the band, bands 4, 2 and 1 times the pixel noise
  read 8%, 11% and 14% low (5%, 6% and 1% low with the level of the valley
  itself, whose low and the flank cancel in part; 10%, 15% and 22% low
  without the bound of 1.25). On level membrane the same bands read 1% low,
  1% and 2% high (1%, 4% and 11% high with the valley itself).
- Values read with the level of the membrane at a valley are not comparable
  with those of earlier builds. On the 24 sample blots (whole-image Detect
  Band, 234 boxes, none of which moves) 109 of the 223 boxes with a band read
  what they read, 189 within 1%, 33 between 1% and 5% away and one more than
  that (6.0% lower; 4.4% higher at most); the 11 boxes without a band read
  noise before and after. With regions dragged by hand round every band row
  (681 regions, 2,926 boxes, none of which moves) 2,357 of the 2,789 boxes
  with a band read within 1% of what they read, 404 between 1% and 5% away
  and 28 more than that (eight boxes, 14% lower at most). The blank limits
  are lower (0.87 times, median of the 39 rows with a limit), because an
  empty box reads nearer zero; one box went from above blank to "detected,
  quantify with caution". In the one row read between the lows of the lane
  curve the limit is 1.4 to 1.6 times higher, because its blank boxes are now
  read as its bands are. A weak band 10 to 15 pixels from a strong one and a
  band on a tail read exactly what they read (60 and 16 made-up blots).
- A blank box is measured with the reach of its band row, and its baseline may
  run over membrane that was not checked to be bare. Against blank boxes
  measured with the short reach, the blank limit of a row moved by -9% to +32%
  in 24 of 25 rows of the sample blots, and 2.5-fold in one. That comparison
  was not made again for rows whose boxes keep the baseline of a taller box
  (one row of the sample blots; its limits moved by -0.2 to +3.3%).
- A faint band on the tail of a stronger band with a second band right under
  it is read low, and how low depends on where its baseline ends. On 23
  made-up blots with known amounts (a faint row of eight lanes 14 or 15
  pixels under a strong band, a second band of 12 to 70% of the faint one
  five to seven rows below it; 168 bands measured from a valley or a foot)
  the faint band read 49% low (median). Where the baseline ended before the
  top of the second band it read 60% low (43 to 82%); where it ran on under
  both bands and the box held the faint band only, 46% low (12 to 71%);
  where the box held both bands, 9% low (43% low to 11% high: the second band
  makes up for what is lost); with no second band, 37% low (28 to 62%). The
  ratio of a lane to the first lane of its blot was off by 13% (median; 40%
  at the 90th percentile, 62% at most), the fainter lane reading too low,
  and by about as much wherever the baseline ended (12%, median, in each of
  the four cases).
  The step rule was not put to this test: on none of these blots did the
  lanes show a step clear of the grain, and every box read what it read
  before the rule. It ends a baseline at the nearer low, so it reads such a
  band lower, not nearer to its amount. On the scan it was written for (a
  faint row of nine lanes under a strong band, a second small band five rows
  below) eight of the nine baselines end at a step and the bands read 38 to
  67% of what they read with the line under both bands; the ratio between
  two of these lanes changes by up to 76%. The step says where one band ends
  and the next begins. It does not give the amount of a band whose foot lies
  under its neighbours: report such bands as ratios, with care, and say how
  they were closed.
- A hot pixel beside a band still lowers its value. Long exposures have a
  few dozen single pixels near the top of the range (25 on a 44 s scan). The
  box is no longer drawn towards one (see **Detect Band** puts the box of a
  lane on the band of its row), but the lane profile still goes up there, so
  the baseline of the band ends on the foot of the band beside the hot pixel
  and not on the membrane beyond it, and that end stands a little high. On
  80 made-up blots with known amounts and the grain of such a scan, a hot
  pixel seven rows from a faint band made its lane read 5% lower than the
  same lane without it (mean of 48 lanes, from 21% lower to 9% higher;
  before, 5% higher on average, from 16% lower to 35% higher, since some
  boxes took the hot pixel in and others cut their band). The hot pixels are
  not removed from the image. Look at the lane curve of a faint band that
  reads low: a narrow spike beside the band is one.
- **Detect Band** on the whole image did not box a weak row lying 10 to 15
  pixels under a strong one in any of 60 test images: such rows have to be
  boxed by hand.
- The number of lanes on the first click of **Detect Band** is a guess from
  the tops along each row, and tops are a poor guide where bands are darker
  at their ends. A band with two tops counts as one lane only where a band
  of the same group with a single top shows how wide one band is. Where
  every band of a group shows two tops, each is counted as two lanes (six
  boxes on three made-up bands); where no band shows two tops but the tops
  of two neighbours sit at the ends that face each other, the two are
  counted as one (two boxes on three made-up bands); and a group whose bands
  have run into one saturated blob is counted by its tops, whatever lanes it
  holds. Look at the boxes after the first click and set **Lanes** where the
  count is wrong: the boxes then follow.
- The lanes of a dragged region are counted from what shows in it, and the
  count was wrong in three or four regions of a hundred on the scans it
  was measured on: in none of the rows of three lanes, in nine of a hundred
  regions round rows of nine lanes (see **The lanes of a dragged region are
  counted**). It goes wrong where bands touch with no clear and
  even dip between them; where the bands of a row touch and each is darker
  at its two ends; for a band under about a twentieth of the strongest,
  which is taken for a speck; where lanes show next to nothing and no
  clearer row lies beside (the count is then the bands that are seen, not
  the lanes of the gel); where the region cuts a band at its side, is drawn
  so tightly that it cuts the bands, or so wide that it takes in something
  else (a ladder lane, a smear); and a faint row that takes its count from
  the clearer row beside it takes the mistake of that row too. On one of
  the 14 scans above a row of nine bands, three of them much weaker than
  the bands beside them, was counted as eight lanes in 6 of 35 regions,
  and the faint row under it, which took its count from that row, in 29 of
  35; a faint row with three of its nine lanes empty was counted right in
  15 of 35. A fuzzy row can be counted differently from
  one drag to the next. Look at the number in **Lanes** after dragging, and
  type the right one where it is wrong. A typed number then holds for
  every region of that image: an image whose groups have different numbers
  of lanes can be boxed group by group only as long as no number is typed.
- A faint row under a strong band, boxed by dragging a region round it, is
  read low and not exactly. On the 60 test images (region dragged at four
  heights one pixel apart, 1056 boxes) the 68 boxes that began on the flank
  of the strong band and held a band beyond the valley read, cut off at the
  box edge, between 19% low and 539% high with 10 pixels between the rows,
  between 10% low and 109% high with 12, between 5% low and 39% high with 15,
  as the region happened to lie. Taken off the flank they read 42 to 88%, 19
  to 40% and 10 to 30% low: low, as every weak band close to a strong one,
  but within a narrower range. With 12 pixels between the rows the same band
  then read the same at all four heights (1%
  between the highest and the lowest reading, median of 12 bands; 70%
  before). With 10 pixels it did not: most boxes there keep the flank
  reading, because no band that stands out is left beyond the valley, and
  neither reading is right. On such rows report ratios within one detection
  only, and say that the amounts are too low.
- A band on the tail of a stronger band, in a box that is cut off at a box
  edge, is read over a line that follows the tail, and is read low. On 16
  made-up blots (nine lanes, a weak band row on the steep tail of a strong
  band, 144 bands of known amounts, the row boxed by dragging a region in
  the app) the 91 boxes cut off at a box edge read 1.9 to 48 times their
  band over a level line (median 6 times; 12 times in the lanes whose band
  was 15 to 50% of its neighbours: the fainter the band, the more of the
  reading was tail). Over the line that follows the tail they read 0.49
  times their band (median; 0.28 to 0.75, and one box that cuts its own
  band 2.5), as the 53 boxes of the same rows with a valley on both sides
  do (0.51). The faint lanes read lower still (median 0.34, from below zero
  to 1.0): a band that leaves no rise on its lane curve reads nothing, and
  a box that reads zero or less is marked as holding no band. A box on bare
  tail reads about zero, where it read several hundred thousand. Equal
  bands of such a row still differ about twofold from lane to lane. On such
  rows the amounts are too low by about half: take a shorter exposure, or
  report them as estimates. Values of such boxes (**Background from** ends
  with "along the tail") are not comparable with those of earlier builds,
  which were several times higher.
- A band row beside a stronger band, read between the lows of the lane curve
  itself, is read higher than between the smoothed lows, nearer to what it
  holds, and still not exactly. On the 16 made-up tail blots named above (144
  bands) the reading went from 0.48 to 0.79 times the band (median; 10th to
  90th percentile 0.51 to 1.16), in the faint lanes from 0.34 to 0.97 (0.60
  to 1.90), and no band reads zero or less (five did). A lane compared with
  the normal lanes of its blot is off by 15% (median; 21% before), one lane
  in ten by more than 64% (75%), and a faint lane now reads rather too high
  against its neighbours (1.26 times its true share, 0.41 to 4.4; before
  0.59, from below zero to 2.4). The same blot with new grain (two blots,
  eight draws each) gives values that scatter by 21% of the band (median;
  16% before): the lows of single rows are noisier than smoothed ones. On 23
  rider and 18 fused made-up blots the reading rose from 0.53 to 0.58 and
  from 0.63 to 0.68 times the band. On the 24 sample blots 2 of 234 boxes of
  the whole-image batch change (sample 20, row 3) and 77 of 794 boxes of 180
  regions dragged by hand (six blots; median +5%), and no box moves. On the
  faint row of the 1214 scan the nine values rise by 17 to 99%, and lanes 7
  to 9 (119,298, 54,996, 149,376) agree with a line drawn by hand from low
  to low in ImageJ's gel plot (93,290, 51,052, 149,206). Values of such rows
  (**Background from** names "between the lows of the lane curve") are not
  comparable with those of earlier builds, and such a band is still good to
  about a factor of two: take a shorter exposure where the amount matters.
- Values of a faint row under a strong band from builds before these rules
  are not comparable with later ones: the boxes are wider (they hold the band
  from side to side) and may be measured from the valley and not from the
  box edge. On one scan of this kind (two groups of three lanes, eleven
  regions dragged round them) the same lane read up to 2.7 times differently
  from region to region before, and within 7% after.
- A region dragged round a faint row need not be drawn closely, but which
  row is boxed depends on where it lies. On the same scan, 80 regions of
  different heights and side margins were dragged in the app round each
  group of three lanes: reaching up the flank of the strong band, or down
  to the second row under the faint one. Before, no band was recognised in
  40 of them: the region was cut into three equal boxes, up to 35 pixels
  wide on lanes of 30, measured as they lay (92 of those 120 boxes from a
  box edge), and in the other 40 the boxes lay on the faint row or on the
  second one, so that the same lane read 30 to 75 times differently from
  region to region (one lane below zero in one region). With the row found
  between its two valleys, no region
  is cut into equal boxes, the boxes are 28 to 31 pixels wide, every box is
  measured from a valley (228 of 240 at both ends), and a lane reads within
  2 to 24% from region to region; except in 4 regions whose middle lies
  nearer the second row, which is then the row that is boxed. The notice on
  the image says when a region holds two rows: drag the region round the
  row that is meant. A region that takes in membrane above and below both
  rows is read the usual way, where the stronger row is the main band and
  the status line and the notice say that a faint band lies next to it.
  The noise that a faint row must stand out from is read from the steps
  between neighbouring pixels; on an image whose noise is smoothed (blurred
  on purpose, or enlarged) it is read too low, and bumps of the membrane
  may be taken for rows: on made-up empty membranes with smoothed noise
  the notice said that a region held two rows in 185 to 289 of 672 regions
  (in none with unsmoothed noise, and in none of 376 regions on the empty
  membrane of the scan). The 24 sample blots are not affected: regions
  dragged round each of their 60 rows at three sizes gave the same boxes
  and the same values as before.
- The same row dragged again gives the same boxes in most cases, not in
  all. On one scan with a faint row under a strong band (nine lanes), 270
  regions were dragged in the app round that row (tops over 15 rows, from
  inside the strong band to inside the faint one, heights from 7 to 24
  rows): they gave 130 different sets of boxes before, the most frequent
  one 15 times and the same lane reading up to several times differently.
  Now the 182 regions that begin on the lower edge of the strong band or
  under it and hold the whole faint band give one set of boxes, values and
  notice; the 72 that begin inside the strong band box that band (two
  sets); the other 16 end, or begin, inside the faint band itself. With all four sides moved (120
  regions) 119 give that one set (74 different sets before). On the 24
  sample blots each of the 60 band rows was dragged 33 times (top and
  bottom moved by up to two rows, the sides by three columns): 2 rows gave
  the same boxes and values every time before, 39 do now, and the largest
  difference of one box within a row is over 5% in 8 rows (25 before) and
  over 20% in 6 (10 before). On 23 made-up blots with known amounts (a
  faint row on the tail of a strong band, eight lanes) the lanes of a row
  are read more alike: measured over true differs between the lanes of a
  blot by a factor of 1.7 (median; 1.9 before), by more than 3 in none (5
  before; the worst 2.5 against 19), by more than 2 in 8 (9 before). What
  still differs from one region to the next: a region that ends inside the
  band, or takes in a speck beside the row; rows of the uneven, tilted or
  many-banded sample blots (12, 13, 14, 17, 19, 20); a lane without a
  band, whose box has nothing to sit on; and a row where only some lanes
  show the low under their band, whose lanes are then ended at different
  places. With **Include adjacent band** ticked the boxes go by the region
  as before. The faintest band of a row on the tail of a stronger band is
  boxed the same every time, but its value still hangs on a row of the
  lane profile (Known limits above): the same box is not yet the right
  amount. A box of a dragged region may also be a row or two taller or
  lower than the box that whole-image **Detect Band** gives the same band,
  as before.
- A lane goes by its band row only for where its band ends, and only where
  its own curve stops falling there and then falls on; its top must lie on
  the line of the row, and more than half of the lanes must end their band
  at that distance. On the scan this was built on (a faint row under a
  saturated band, nine lanes; 72 regions dragged round that row) the box of
  one lane was more than twice as tall as the boxes beside it and read
  867,125 where they read 80,000 and 171,000, with the notice that a box
  holds two bands. In all 56 regions that hold the row it now ends with its
  row and reads 157,380, and the notice is gone. The sides of the other
  boxes of that row then sit a column or two differently: six values move
  by up to 5%, and one lane, whose box is two columns wider and a row
  taller, reads 20% more (the low above its band lies a row higher in the
  columns it now has: such a value hangs on a row of the lane profile, as
  above). The other 16 regions of that scan give the boxes they gave
  before, and nothing moved in the other checks: 478 regions on a second
  scan of that kind (the 182 above still give their one set), 132 regions
  on two more scans, the 24 sample blots (whole-image **Detect Band**, 180
  regions dragged by hand and the 1,980 redrawn ones) and the 23 made-up
  blots with known amounts. Not reached: a lane whose band has no top of
  its own on its lane curve, because it is weaker than the bands beside it
  and stands on a steeper tail. Its box begins on the flank of the band
  above, its baseline is level, and most of what is counted is tail: on
  that scan one lane reads 211,616 where the lanes beside it read 84,000
  and 100,000, while curves fitted to the three lanes (a tail and a band)
  put its band at a third to a half of theirs. Its box is drawn dashed: no
  band was seen in it. Beginning such a box at the small step that its band
  makes was tried and not kept: it read 4,894, almost nothing. No straight
  baseline reads such a band.
- The same band read with fewer lanes dragged. On that scan the box of one
  lane ran on to a far low (18 rows where the boxes beside it have 8, and
  1,020,476 where the same band reads 205,784 with all nine lanes dragged)
  whenever its 29 columns showed no dip at the foot of its band: in 180 of
  451 regions dragged round its first three lanes, and in 5 of 29 runs of
  2 to 7 lanes. With the step rule for a lane that runs past the low of
  its row, all 451 regions give one set of boxes (206,564; the box is one
  column wider than with nine lanes), and with the line from three tops a
  box of a four-lane run that lay on the flank of the band above (15,468
  for 151,436) is back on its band. What stays on such a row: against the
  whole row dragged, the same band read with 2 to 7 lanes differs by 1.7%
  at the median, by more than 5% in 32 of 107 boxes and by 19% at most
  (before: 7 boxes over 20%, 390% at most). A box of a shorter run sits a
  column or two differently, and a baseline end a row higher or lower: on
  a band six rows high, on a tail, that is 10 to 20% of the value. Two
  lanes go by each other only where the step of the one stands clear of
  the grain by itself. Nothing moved on the 24 sample blots (whole-image
  **Detect Band**: 234 boxes; 660 regions dragged by hand: 2,926 boxes;
  351 runs of 2 to 7 lanes, typed and counted: one changes, a run whose
  lanes were miscounted in both builds), and 3 of 1,858 boxes on the 16
  made-up tail blots with known amounts. Those checks also show what this
  does not mend. On the 24 samples a band read with a run of its lanes
  differs from the whole row by 1.5% at the median, by more than 5% in 273
  of 1,051 boxes and by more than 20% in 97: almost all of those on the
  blots with uneven lanes, stitched membranes, ladders or a saturated row,
  where a run of lanes is split into equal boxes that do not sit on its
  lanes, and in clean rows a box a row or two shorter reads 5 to 8% less
  (only the rows of a box are counted). On the made-up tail blots a quarter
  of the boxes of a three-lane run differ from the whole row by more than
  20%. And the three lanes of that scan were counted as four to seven in
  349 of the 810 regions tried (in 76 of the 432 that hold the row alone,
  more and more often the further a region reaches into the row below):
  type **Lanes** where the count is wrong.
  Since then the band row is read as a whole whichever lanes are dragged
  (above), and most of that is gone: on that scan 104 of 107 boxes read
  the number of the whole row, and on the 24 samples the median difference
  is 0 (614 of 1,049 boxes the very number, 827 within 1%). What stays:
  156 boxes of the 24 samples still differ from the whole row by more than
  5%, 82 of them by more than 20%, all but one on five blots on which the
  row cannot be read as evenly spaced lanes (a curved row, stitched
  membranes with lanes of two widths, a ladder, many lanes with bands
  missing, a neighbouring group in the same rows): there the boxes stay as
  they were placed. On the made-up blots with a faint row on a tail 517 of
  1,856 boxes still differ by more than 5%. Where the boxes that the row
  gives are used, a difference of under 1% can stay: the level of a blank
  box and the reach of a baseline go a little by which other boxes are on
  the image. A region that reaches far under such a faint row (on that
  scan nine rows, with only three lanes dragged) holds two band rows, and
  its boxes may land on the other one (one of 29 runs, as before). Where
  the row is read with lanes that are no lanes (a dark patch at the edge of
  the membrane beside the first band) and its boxes come a lane off, those
  boxes are not used, but the row is not read better for it: such a row
  reads what the dragged region alone gives, as before the row was read as
  a whole, and can go by how it was dragged. And the check is only for
  boxes a lane off: a box of the row that misses its own band without
  holding another is still used. And a row dragged whole no longer
  reads in every case what it read in the build before, because it is now
  boxed in the region that the row gives and not in the one that was
  dragged: of 2,680 boxes of 660 regions dragged by hand on the 24
  samples, 2,168 are within 1% of what they were, 330 within 1 to 5%, 182
  further (ten rows: boxes one to three rows taller or shorter, and a
  saturated row that used to give three results and now gives one). No
  true amounts are known for those rows; against whole-image **Detect
  Band** on the same bands the dragged rows are neither nearer nor further
  than they were (within 1%: 903 of 2,561 boxes, before 959).
- A saturated band is read too low whatever the background method: on the
  test blot with saturated bands the ratios between lanes stay off by 38%
  with every method. Only a shorter exposure helps.

`methods.txt` of an export repeats the first where a stronger band lies
within 15 pixels of a band (or the band leans on its neighbour without a dip
between them), and the third where a band has saturated pixels.

An 8-bit or colour picture is an export made for display, not the detector's
data: the methods text of the export says so when one was measured.

Measurements are always taken from the unmodified image file. Contrast,
rotation and flips change the display only.

#### Several experiments on one blot: Save Densitometry

One membrane often holds several experiments side by side, with the same
proteins in each: nine lanes that are three treatments of three time points,
on the target blot and on the loading blot. Boxes drawn one group after the
other are replicates of one densitometry, so measure such a blot one experiment
at a time:

1. Box the lanes of the first experiment on the target blot and on the loading
   blot. The Data table and the chart show it.
2. Click **Save Densitometry** above the Data table and type a name (such as
   the treatment, `24 h`). What is measured now is kept under that name: its
   Data table, its chart and its boxes. The boxes are taken off the blots and
   the Data table is empty again. The blots keep their roles: the loading blot
   stays the loading control.
3. Box the lanes of the next experiment, save it under its own name, and so on.

The chooser beside **Save Densitometry** lists what was saved. Pick a name to
put its boxes back on the blots, with its table and chart; changes made to it
then are kept. **New (not saved)** goes back to what is measured and not saved
yet. **Remove** takes the one shown off the list and leaves its boxes on the
blots.

Once a densitometry is saved, the export holds the saved ones alone: what is
measured and not saved gets no sheet and no figure. Every saved densitometry has its own sheet in `densitometry_results.xlsx` and
its own figure in `densitometry_figures/`, both named as it was saved, and its
band rows are outlined in `uncropped_blots_labeled.pdf`. They are part of the
experiment file. In Figure Layout, **Use Measured Bands** builds the
figure from the one shown in Quantify & Plot: to make the figure of another,
pick it in the list beside Save Densitometry first.

Replicates of one experiment (the same samples run again) are measured as
before: box them one after the other without saving in between. Nothing is
measured differently: a saved densitometry holds the same boxes and the same
numbers as one that is not saved.

### ② Figure Layout

The figure is there when the workspace opens: it is built from the rows
measured in Quantify & Plot, one strip per target and loading row, cropped
round its boxes and labelled with the protein names and the lane names (lane
names too wide for their lanes are set smaller, so they do not run into each
other). The strips have one scale and their lanes stand under each other:
rows of one blot are cut from the same columns of the image, and rows of
different blots are cut so that their first and last lane fall on the same
places of the frame. **Use Measured Bands** builds it again after changes in Quantify &
Plot. Everything stays editable: frames, labels, conditions table, text and
lines. **Reset** then **New Blot Frames** starts from an empty layout instead,
and **Open a Saved Blot** / **Open a Saved Template** reuse earlier work.

**Size marks.** Sizes are typed on the figure, not in Quantify & Plot: **kDa
Marks** shows a mark to the left of every strip; double-click a mark to type
its size (42 kDa). The marks are off until you switch them on, and they are
what you type: nothing is read from a ladder.

The blot frames of a figure have one size, in every panel: the tallest strip
sets the height, and frames that are still empty take it too. A frame filled
with the wrong bands is emptied with **Delete** (select the frame first): it
goes back to "no image" and can be filled again.

**A frame filled from a drawn region.** Drag a region round the bands on the
blot, select a frame and press **Enter**. With **Auto** the strip is cut round
the bands found in the region, and no side of it lies outside the region: move
or narrow the region and press **Enter** again, and the strip follows. With
**Manual** the strip is the region as drawn.

### Save an experiment

**Experiment → Save Experiment** keeps the work in one file (`.wbexp`), in the
folder you choose: the blots you imported (the `.scn` and TIFF files
themselves), their boxes, roles and protein names, what each target is divided
by, lane names, the baseline and the look of the chart. **Open Experiment**
brings all of it back, on this or another computer; the numbers are measured
again from the stored blots. **Recent Experiments** lists the files saved or
opened lately; moving one to the Trash there removes the file itself. The app
asks before closing work that is not saved. The Figure Layout figure is saved
in the same file, with its labels, size marks, texts and lines.

**Reset All**, beside **Export**, ends the experiment and empties the app: the
blots, Uploaded Files, boxes, names, data table, chart and figure, as if the
app was just opened. If something is not saved it asks first (Save, Don't Save,
Cancel); if everything is saved it clears at once. The saved file is not
touched, and the next **Save Experiment** asks for a new file. The **Reset** in
Figure Layout empties the figure only.

### Export

**Export** in the top bar writes one folder with everything a submission needs.
You name the folder and choose its place in one window; the suggested name is
that of the experiment file, or the date and time. If the name is taken a number
is added, and no earlier export is replaced:

| File | Content |
| --- | --- |
| `densitometry_results.xlsx` | one sheet per densitometry (see below), then every measured box (image, position, background, raw volume and band intensity, its ranges, how it stands to the blank, saturated pixels), the notices and the method |
| `densitometry_figures/` | the bar chart of each densitometry as a PDF (vector) and a TIFF (600 dpi), named as its sheet; also of blots whose window has been closed |
| `figure.pdf`, `figure.tiff`, `figure.pptx` | the blot figure: a PDF page with real text and lines (sharp at any size; each blot strip is a picture of at least 600 dpi), a 1200 dpi image (600 dpi when the figure is larger than about 55 square inches) and an editable slide, on which the figure covers half of the slide, or goes from margin to margin where it is too long and flat for that |
| `uncropped_blots_labeled.pdf` | each whole blot with the regions shown in the figure outlined and named as in the figure: its label and what stands above its lanes, e.g. "IB: MAP3K2 (48h)"; below it the same names and what the outlines are. A blot that is not in the figure has its measured band rows outlined, with their names |
| `uncropped_blots_unlabeled.pdf` | the same pages in the same order, with no outlines and no text |
| `raw_blots/` | the image files as they were imported (`.scn`, `.tif` ...), copied unchanged; in front of its own name each says what it shows, e.g. `MAP3K2 (48h) - scan 12.scn` (a character a file name cannot hold, such as `/`, becomes `-`) |
| `<folder name>.wbexp` | the whole experiment as **Save Experiment** keeps it: open it with **Experiment → Open Experiment**, or drop it on the window, to go on editing |
| `methods.txt` | methods paragraph, figure legend draft, display settings per image and a list of what the journal will still ask for |
| `analysis_record.json` | file hash, boxes, roles, values and display settings of the analysis; the build of the app and the versions of its libraries; for each blot its size, exposure time (from a `.scn`) and whether the lane count was typed or estimated |

**The densitometry sheets.** One target protein, with the blots it was measured
on, is one densitometry and has one sheet, named after the protein. The sheet
holds:

- the Data table as the app shows it: under **Replicate**, **Role** and one
  column per group, each replicate has the row of the target, the row it is
  divided by and the row **Ratio** (or **Relative**). A group that was not
  renamed is called by its lane, `Lane 1 (Group A)`;
- which file and which band row each replicate comes from, for the target and
  for what it is divided by (`blot 1.scn, row 2 (GAPDH)`; rows are numbered as in
  the Band rows list);
- a picture of the chart, and of each blot with the band rows used outlined.

After the densitometry sheets, **Calculations** holds what each chart was drawn
from: the control group, the error bars, the ratios, and mean, SD, SEM, 95% CI
and n of each group.

The windows hold four blots, so more than four are measured in turns. When the
window of a blot is closed, the densitometries it is part of are kept as they
are (also in the `.wbexp` file), and each still gets its sheet; with more than
one sheet, the first, **Contents**, lists them with their blots. Blots closed one
after the other give one sheet, not several. Once all blots of a kept
densitometry are open again, what they show now takes its place. If only some
of them were opened again and their boxes or names changed, the sheet keeps the earlier
values and says in red that it is out of date: open all its blots together and
export again. Taking a blot off Uploaded Files removes its kept densitometries.

An experiment file saved before densitometries were kept (Dec 31 2026) holds
the boxes of its closed blots, not their densitometry: open the blots of each
measurement together once; their boxes come back, and from then on that
densitometry has its sheet.

The uncropped blots and `raw_blots/` hold every blot the figure or a
densitometry was made from, also those whose window has been closed since (more
than four blots can go into one figure), and the other open images. A closed
blot is shown with the display settings and the rotation its strips were cut
with, or, when it is not in the figure, it was measured with. The pages do not name the
files: `methods.txt` lists, page by page, the image file, its proteins and its
display settings. If a file has been moved or
deleted since it was imported, the message after the export names it. A figure
opened from Saved Blots only has the TIFF copy that was saved with it. A batch
run copies neither the imported files nor the experiment.

The `.wbexp` file is a copy: **Save Experiment** goes on writing to the file
you chose for the experiment, not into the export folder. Recent Experiments
lists it. Once it is written, work that had no file of its own counts as saved.
After opening the copy, Save writes to the copy; the other files of that folder
stay as they were exported, so **Export** again after a change.

`figure.pdf` and `figure.tiff` show the whole figure, also what stands beside
the page, such as a long row name of the condition table.

The methods and legend text are generated from what was actually done (net or
raw volume, loading control, control group, number of valid replicates per
group, saturation, gamma).

`analysis_record.json` also holds, under `chart`, the numbers of each chart as
the workbook has them: the values the chart was made from, the control group
and how it was arrived at, every point (target, value divided by, ratio, value
relative to the control group) and every group (n, mean, SD, SEM, 95% CI; a
group without a valid ratio has `null` for its mean and a note). Every number
of a chart can be worked out again from this record alone. `data_table` holds
what was measured on the images.

**Values typed into the table.** While the table follows the images you can
still type into a cell. The typed value is used for the chart and the workbook
until the next measurement writes the measured value back. The export does
not hide this: `methods.txt`, the workbook's **Method** sheet and the record
(`chart`, `typed_over`) list each such cell with the measured value and the
value used. A table that does not follow the images at all (the **Fill from
the images** box is not ticked) is marked as typed by hand in the same places.

The figure files are made for print: journals ask for 500 to 600 dpi for a
figure that mixes a picture with text and lines, and 1000 to 1200 dpi for line
art. A blot strip does not gain detail from this: its detail is that of the
scan, and its few pixels are smoothed in the figure files as they are on
screen. No pictures in these files are stored as JPEG.

## Language, theme, help

The top bar switches between English and Chinese and between a light and a
dark theme. **User Tutorial** plays a short video and can open a built-in
example blot.

The **i** button beside it opens the About window: the version and build that
are running, the system and library versions (for a problem report), how to
cite the app, and a button to the Releases page, where newer versions are
listed. The app does not go online by itself; the page opens in your browser.

## Where the app keeps its files

```
<data folder>/
├── config.json     # window and language settings
├── templates/      # your saved figure templates
└── blot_files/     # your saved Blot Files and their images
```

| Platform | Data folder | Logs |
| --- | --- | --- |
| macOS | `~/Library/Application Support/WB Analyzer Pro` | `~/Library/Logs/WB Analyzer Pro` |
| Windows | `%APPDATA%\WB Analyzer Pro` | `<data folder>\logs` |

Versions up to 0.3.1 kept templates and Blot Files in `~/.wb_analyzer`. On
first launch the app copies them into the data folder; the old folder is left
untouched.

Results are written to disk only when you click Export, and an experiment only
when you save it, where you choose.

## Run from source

Python 3.10 or newer.

```bash
python3 -m pip install -r requirements.txt
python3 main.py
```

On macOS `./run.sh` picks an interpreter that has the dependencies, and
`python3 check_env.py` lists what is missing.

## Run many analyses without the window

For a set of blots, or to repeat saved experiments (for a revision, or to
check that the numbers come out the same), run from the source folder:

```bash
python3 main.py --batch --out results  run1.wbexp run2.wbexp   # saved experiments
python3 main.py --batch --out results  blots/                  # every blot in a folder
python3 main.py --batch --out results --lanes 8  blot.scn      # Detect Band with 8 lanes
python3 main.py --batch --out results --background strips blots/   # background as in version 1.0
```

- An **experiment file** (`.wbexp`) is repeated as it was saved: its blots are
  opened, the boxes, roles and names are put back, every band is measured
  again and the export is written.
- A **blot** (`.scn` or TIFF) gets one Detect Band, with the lane count
  estimated unless `--lanes` is given, and the same export. Nobody checks the
  boxes in a batch: a blot on which no clear band row is found is reported as
  "nothing boxed", and boxes without a band are counted in the summary.

These are the steps the window runs, so the numbers are the ones you see on
screen. Every input starts from an empty data table: the group names, the
control group, the raw or net choice and values typed for one input do not
reach the next, so an input gives the same numbers whatever was run before it.
The output folder holds one export folder per input, and two tables:

| File | What it is |
| --- | --- |
| `batch_summary.csv` | one line per input: exported or not, band rows, boxes, boxes without a band, boxes with saturated pixels, what was left out |
| `batch_bands.csv` | one line per measured box of every input: image, row, protein, lane, box position, raw volume and band intensity, background |

The command ends with exit code 0 when every input was exported.

## Development

`requirements.txt` gives the oldest library versions that work.
`requirements-lock.txt` fixes the exact set the installers are built with and
the tests run on (Python 3.11), so that two builds of one version calculate
with the same libraries. The tests (`python -m pytest tests`) run on GitHub on
every push, on Linux, Windows and macOS; `tests/test_known_answer.py` measures
made-up blots whose band amounts are known and states how far the result may
be from them. `tests/test_same_numbers_on_every_system.py` takes four blots
(the two example blots of the app, a made-up 16-bit blot, and one loaded
tilted and straightened) through import and Detect Band on each of the three
systems and compares every box and every number with stored values: the box
positions, the rows of the baseline and all whole numbers must be equal, the
volumes may differ by one in their third decimal. When a change moves numbers
on purpose, the stored values are written again with
`python tests/test_same_numbers_on_every_system.py --store`.

```
main.py        entry point
batch.py       analyses without the window (python main.py --batch)
config/        settings and file locations
core/          detection, measurement, session, layout and export (no Qt widgets)
gui/           the two workspaces
utils/         translations (one catalog: utils/i18n.py), logging, settings file
tests/         automated tests
```

Run the tests with `python -m pytest` (the Qt tests need
`QT_QPA_PLATFORM=offscreen` on a machine without a display).

Installers are built by `.github/workflows/build-release.yml` for both
platforms (the tests run in `.github/workflows/tests.yml`);
`build_macos_local.sh` builds the macOS `.dmg` locally.

## How to cite

If you use WB Analyzer Pro in your work, please cite it with the version you
measured with, because numbers can differ between versions (see
[CHANGELOG.md](CHANGELOG.md)). The About window and every export name the
version.

> Wang, R. (2027). WB Analyzer Pro (v1.1.1). Zenodo.
> https://doi.org/10.5281/zenodo.24988537

This DOI stands for all versions of the app and opens the newest one. Every
released version also has a DOI of its own, for where the archive of that one
version is to be named: it is listed on the Zenodo page and in
[CHANGELOG.md](CHANGELOG.md).

## Licence

WB Analyzer Pro is released under the [MIT License](LICENSE).
