# Set U: the single run of WB Analyzer Pro 1.1.0 and its scoring (Protocol 4)

Written 2 January 2027, before the tagged build has opened any scan of set U. Nothing below is
changed after the run; anything added afterwards is labelled "added after the run".

## What is fixed already

- Set U: the 40 scans U01 to U40 of `set_U_candidates.csv` (38 from the collaboration folder, second
  imager; 2 from the laboratory's own imager), none opened by a development build.
- Truth: band centres marked by Skye in the marking tool on raw pixels with no box shown, locked on
  2 January 2027, 11:55 (Toronto): 99 band rows (6 flagged doubtful), 576 visible bands, 17 bands
  marked "not visible", 1 scan flagged "no measurable band". Truth = every band row Skye can recognise
  as bands, target or not; no marker or ladder lane, smear, spot, scratch or bubble. The files are
  checked against `LOCKED.json` (SHA-256) before scoring.

## The run

1. Build: the official macOS application of release v1.1.0 (`WBAnalyzerPro-Setup-macOS.dmg`,
   SHA-256 5619109289ba775c4ac0226b335e8290a6d3278fca8f1acc1e77f1e694e9e1bb, the digest GitHub
   lists for the asset), run from the mounted disk image on Skye's Mac. The scans do not leave the SSD.
2. Input: copies of the 40 scans named `U01.scn` to `U40.scn` in one temporary folder on the SSD, each
   checked by SHA-256 against the locked truth file of its ID. The copies are deleted afterwards.
3. Command: `WBAnalyzerPro --batch --out OUT FOLDER`: Detect Band on the whole image, no region
   drawn, no box edited, no setting changed. Once. If the command stops before it has written
   `batch_bands.csv` for reasons of the computer (disk, permission), it is started again and the README says so;
   a scan the app cannot open or boxes nothing on stays in the set as that result.
4. Before this run the same steps are tried on development samples only (the three practice scans
   with practice marks), never on set U.

## Scoring by script (primary)

`score_set_u.py`, no picture involved. Coordinates: a mark (x, y) is in pixel-centre units; a box
covers x − 0.5 to x + width − 0.5 and y − 0.5 to y + height − 0.5.

- **In a box**: a marked centre lies in a box, or at most 2 px outside it (a click is not exact).
  Sensitivity: 0 px and 4 px, reported beside the rule.
- A mark that lies in several boxes goes to the box whose centre is nearest (distance in box widths and heights).
- **Band**: "own box" (its box holds no other mark), "shares a box" (its box holds two or more marks),
  "no box".
- **Box**: "on one band", "on several bands", "second box on a band" (it contains a mark that went to
  a nearer box), "on no band" (it contains no mark of any kind).
- An app row belongs to the marked row that has most marks in its boxes; an app row with no mark in
  any box is an "app row with no marked row" (for example a ladder, or a row Skye did not mark).
- **Row result**, for each marked row, over its visible bands:
  - "All boxed": every visible band has its own box, and the app rows of this row hold no box on no
    band and no second box on a band.
  - "Failed": fewer than half of the visible bands have their own box.
  - "Part": all other cases.
- Bands marked "not visible" are counted apart: how many lie in a box. They are not needed for "All
  boxed", and a box on one is not a box on no band. Sensitivity: the row result if they were needed.
- Rows flagged doubtful are scored the same way and reported apart; the main result leaves them out.
  Boxes on their marks are not boxes on no band.
- "Right number of boxes": the boxes in the app rows of a marked row equal its marks (visible and not visible).

**Primary outcome**: the share of rows not flagged doubtful with the result "All boxed".
Also reported: Part and Failed; the share of visible bands with their own box, sharing a box, with no
box; boxes on no band per scan (all, and those in a marked row); app rows with no marked row per scan;
scans with bands on which nothing was boxed; the boxes drawn on the scan flagged "no measurable band"
(none is the right answer); scans not exported. The two sources are tabulated apart (the second has
2 scans: counts only, its interval is not interpreted).

95% intervals: percentile bootstrap over scans (2,000 resamples, seed 20270102), because the rows of
one scan are not independent. No test, no threshold for success.

What this scoring does not say: whether a box has the size a person would accept. "All boxed" means
every band was found once and nothing else was boxed in its row; it is not "no edit needed".

## Scoring by a person (secondary, only if Skye decides to do it later)

By Protocol 4, steps 2 to 4, on the pictures `pictures_for_scoring/` (boxes as outlines, numbered, no
marks): for each marked row the counts "box accepted as it is", "box that needs an edit", "band with
no box", "box on no band"; row result "No edit" / "Edit" / "Failed" (fewer than half of the marked
bands with an accepted box). The repeat (code S1r) is made 7 days later on 13 scans drawn now:
`numpy.random.default_rng(20270102).choice(40, 13, replace=False)` + 1 gives the U numbers. Agreement
of the two rounds as Cohen's kappa. The scorer is the developer and has by then seen the script's
result; the paper says both. This result is reported beside the script's, never in its place.

## Outputs

`benchmark/results/set_u/`: `batch_bands.csv` and `batch_summary.csv` with IDs in place of paths and file
names, `tables.md`, the scored tables, README. Pictures, original file names and the marks stay on the
SSD (`WB-paper/validation/test-set/set-U-run-v1.1.0/`), not in the repository.
If a rule of Detect Band is changed after these results have been seen, set U is spent.
