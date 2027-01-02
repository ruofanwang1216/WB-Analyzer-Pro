# Set U, third run: regions drawn by the user (rules fixed before the run)

Written on 2 January 2027, after the results of the whole-image run (`PLAN.md`, 13 of 93 rows All boxed)
and of the run with regions made from the marks by rule (`PLAN_ROI.md`, 66 of 93) were known and shown
to Skye, including the side-by-side pictures of both. Skye found the rule-made regions too tall and
offered to draw the regions herself, as she does in ordinary use. The application (v1.1.0) is unchanged.
This is the last run on set U; no fourth run will be added.

## Regions

- Drawn by Skye with `draw_roi.py` (on the SSD beside the marking tool; copy of the code in
  `benchmark/set_u/draw_roi.py`). The tool shows the raw scan and her own locked marks only; it runs no
  Detect Band and shows no box and no result of an earlier run. The truth marks are not changed.
- One region for **every** marked band row (99 rows on 39 scans), so that no row is picked or left out
  after seeing results. Each region is meant to hold that one band row only.
- Practice first on the three development samples. When all 99 are drawn she locks them
  (`rois/LOCKED.json`, SHA-256 of every file); the run starts only after the lock and the regions are
  not edited afterwards.

## Run and scoring

As `PLAN_ROI.md`, with the drawn region in place of the rule-made one: same build and driver, each row
on cleared boxes, First = drag and Detect Band, Final = where the number of boxes is not the number of
marked lanes (visible and not visible), that number typed in Lanes; no box edited. Run once
(`roi_run.py --rois`). Scoring by `score_roi.py`, unchanged: tolerance 2 px (0 and 4 as sensitivity),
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
