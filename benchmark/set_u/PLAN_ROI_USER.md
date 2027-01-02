# Set U, third run: regions drawn by the user (rules fixed before the run)

Written on 2 January 2027, after the results of the whole-image run (`PLAN.md`, 13 of 93 rows All boxed)
and of the run with regions made from the marks by rule (`PLAN_ROI.md`, 66 of 93) were known and shown
to Skye, including the side-by-side pictures of both. Skye found the rule-made regions too tall and
offered to draw the regions herself, as she does in ordinary use. The application (v1.1.0) is unchanged.
This is the last run on set U; no fourth run will be added.

## Rotation (added 2 January 2027, 12:50, before any region was drawn)

Skye pointed out that in the application she levels the blot before dragging a region; on a tilted blot a
region has to be taller and takes in bands of neighbouring rows. So each scan is levelled first:

- The tool starts each scan at the angle Auto Straighten of v1.1.0 gives (the application's own code,
  `core/auto_straighten.py` and `core/image_transform.py`, frozen copy beside the tool). Where Auto
  Straighten finds no clear bands the scan starts unrotated.
- Skye may set another angle by hand (as with Rotate > Custom in the application). The angle and where
  it came from are saved with the regions and locked with them.
- In the run, a scan with the Auto Straighten angle is levelled by the application's own Auto Straighten
  (the script checks that it gives the saved angle); a scan with a hand-set angle gets that rotation
  through the application's image operation. The region is then dragged in the levelled picture.
- Scoring: the truth marks, made on the unrotated scan, are moved into the levelled picture with the
  application's own geometry (`GeometryTransform.map_points_to_canvas`) and scored there as before.
- Tried on the three development samples (two levelled by Auto Straighten, one left unrotated): 4 of 4
  rows All boxed in Final.

### One angle per row (added 2 January 2027, 13:00, before any region of set U was drawn)

Skye found on a practice scan that two groups of lanes on one blot can be tilted differently. Each
region is therefore saved with the angle the picture had when it was drawn, and each row may have its
own angle (tool 1.2). In the run the picture is turned to the row's angle before its region is dragged
(a scan on which a region uses the Auto Straighten angle is first levelled with the application's own
button and the angle checked). The marks are moved into the picture as turned for that row
(`marks_levelled/<scan>__row<n>.json`; `score_roi.py --by-row`). Tried on the three development samples
with two angles on one of them: 4 of 4 rows All boxed in Final.

### A row may be drawn as several regions (added 2 January 2027, 13:10, before any region of set U was drawn)

Skye found on a practice scan that one marked row can be two groups of lanes (far apart, or tilted
differently), which she drags as two regions in the application. A marked row may therefore have
several regions, each with its own angle (tool 1.3); the tool counts a row as finished when every mark
of the row lies in one of its regions. Each region is run by itself on cleared boxes; its lane count
for Final is the number of the row's marks (visible and not visible) inside it. **The row stays the unit
of the result**: the counts of its regions are added, a mark of the row in none of its regions counts as
a band with no box, and the row is All boxed only if every visible band of the row has its own box and
no region has an extra box or a box holding a band of another marked row. The scoring script was
changed for this and gives the same row results as before on the second run (99 rows, checked). Tried
on the three development samples with one row drawn as two regions: 4 of 4 rows All boxed in Final.

### Lane numbers and rows set aside by the user (added 2 January 2027, 13:45, after the regions were locked and before any run on them)

The regions were locked at 13:24 (99 rows, 138 regions, 39 scans). Before the run Skye asked for two
things, both done with `review_roi.py` (shows the scan, her marks and her regions; nothing of the
application) and locked (`review/LOCKED.json`) before the run:

1. **Lane number per region.** For each region she states the number she would type in Lanes (empty
   lanes count). Final uses this number in place of the count of marks; First is unchanged (the app
   counts). Where she states more lanes than the region holds marks, that many boxes on no band are
   expected and are not counted as extra boxes.
2. **Scans and rows set aside.** She may set a scan or a marked row aside. A list of reasons was
   offered first (the blot would not be used for densitometry; she cannot tell the bands herself; not
   a band; repeat exposure); at 13:31 she chose to give no reasons, so the tool records only which
   scans and rows were set aside (tool 1.1). **She had seen where the two earlier runs failed, so this
   choice is not blind and its grounds are not recorded**; for that reason every region is run whatever
   was set aside, and the result with nothing set aside is kept beside the main result, with the number
   of scans and rows set aside.

**Primary outcome now: share of the rows not flagged doubtful and not set aside that are All boxed in
Final.** The scoring script was changed for this and still gives the same result for each of the
99 rows of the second run (checked). Tried on the three development samples (one set aside): 3 of 3 rows, and 4 of 4 with nothing
set aside.

## Regions

- Drawn by Skye with `draw_roi.py` (on the SSD beside the marking tool; copy of the code in
  `benchmark/set_u/draw_roi.py`). The tool shows the raw scan and her own locked marks only; it runs no
  Detect Band and shows no box and no result of an earlier run. The truth marks are not changed.
- **Every** marked band row is drawn (99 rows on 39 scans), so that no row is picked or left out after
  seeing results. Each region is meant to hold one band row only (one group of its lanes, or all).
- Practice first on the three development samples. When all 99 are drawn she locks them
  (`rois/LOCKED.json`, SHA-256 of every file); the run starts only after the lock and the regions are
  not edited afterwards.

## Run and scoring

As `PLAN_ROI.md`, with the drawn region in place of the rule-made one: same build and driver, each row
on cleared boxes, First = drag and Detect Band, Final = where the number of boxes is not the number of
marked lanes (visible and not visible), that number typed in Lanes; no box edited. Run once
(`roi_run.py --rois`; scoring on `marks_levelled/` written by the run). Scoring by `score_roi.py`, unchanged: tolerance 2 px (0 and 4 as sensitivity),
bootstrap over scans, 2,000 resamples, seed 20270102, doubtful rows apart.

**Primary outcome: share of rows not flagged doubtful that are All boxed in Final.** First is reported
beside it.

## What must be stated with the result

- Third run on the same 40 scans; all three results are reported. The regions were drawn by the
  developer of the application, who had marked the truth, and who had seen where the two earlier runs
  failed: the run is not blind.
- The lane count typed in Final is the marked one.
- One person drew the regions once; no other user was tested.
- "All boxed" is not "no edit needed"; box size and values are not judged.
