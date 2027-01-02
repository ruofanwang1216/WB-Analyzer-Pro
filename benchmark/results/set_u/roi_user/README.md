# Set U, third run: regions, angles and lane numbers set by the operator (WB Analyzer Pro 1.1.0)

**This is the third run of v1.1.0 on the same 40 scans, and it is not blind.** It followed the
whole-image run (`../README.md`, 14.0% of rows All boxed) and the run with one region made from the
truth marks by a fixed rule (`../roi/README.md`, 71.0%). The operator (the developer of the
application, who had also made the truth marks) found the rule-made regions too tall, and drew the
regions herself, as she does in routine use: the picture levelled first (the application's Auto
Straighten angle, or an angle typed by her, one angle per region), one region round one band row of
one lane group, and the number of lanes stated for each region. The application was not changed
between the three runs. Rules: `benchmark/set_u/PLAN_ROI_USER.md` and its dated sections, committed
before the run (93cc439 to c46ba78); tried on three development samples only. No fourth run will be
added.

Run on 2 January 2027, 14:26–14:28 (Toronto). Build: the source of tag v1.1.0 on macOS (Python
3.12, PySide6 6.11.0), the real main window driven by `benchmark/box_placement/app_window.py`, the
same set-up as the second run. Input: the same 40 checked copies (SHA-256) and the locked truth marks;
the operator's regions (locked 13:24: 99 marked rows, 138 regions, 39 rows drawn as more than one
region; 104 regions at the Auto Straighten angle, 34 at a typed angle; median region height 9 px) and
her review (locked 14:24: lane number per region, scans and rows set aside). For each region, on
cleared boxes: picture turned to the region's angle, region dragged, Detect Band (**First**: the app
counts the lanes); where the number of boxes was not the operator's lane number, that number typed in
Lanes (**Final**). No box was moved, resized, added or deleted. The unit is the marked row: the counts
of its regions are added, and a mark outside every region of its row counts as "no box".

## Selection by the operator

Before the run the operator set aside 8 scans (U10, U29, U30, U36, U37, U39, UR06, UR08) and 23
further rows on scans she kept: 46 of the 99 marked rows (41 of the 93 rows not flagged doubtful).
**The selection was made after the results of the two earlier runs were known, by the person who
develops the application, and its grounds were not recorded.** Every region was run all the same, and
the result with nothing set aside is given beside the main result. The selected rows are not a random
or representative sample of the scans.

## Result (`roi_tables.md`; 95% CI: bootstrap over scans, 2,000 resamples, seed 20270102)

| Measure | Main: rows kept (52 rows, 302 bands, 31 scans) | Nothing set aside (93 rows, 534 bands, 39 scans) |
|---|---|---|
| Rows "All boxed", First | 36 of 52, 69.2% (55.8–81.6) | 58 of 93, 62.4% (51.0–73.9) |
| **Rows "All boxed", Final** | **44 of 52, 84.6% (75.0–93.0)** (primary of PLAN_ROI_USER.md) | **76 of 93, 81.7% (74.3–88.9)** |
| Rows "Part", Final | 8, 15.4% (7.0–25.0) | 15, 16.1% (9.8–22.2) |
| Rows "Failed", Final | 0 | 2, 2.2% (0.0–5.3) |
| Visible bands with their own box, First | 283 of 302, 93.7% (89.7–97.0) | 438 of 534, 82.0% (71.7–92.2) |
| Visible bands with their own box, Final | 292 of 302, 96.7% (94.5–98.7) | 504 of 534, 94.4% (90.8–97.3) |
| Visible bands sharing a box, Final | 9, 3.0% | 26, 4.9% |
| Visible bands with no box, Final | 1, 0.3% | 4, 0.7% |
| Rows where the app's own lane count was right | 41 of 52 | 66 of 93 |
| Boxes on no band of the row, Final | 2 | 10 |
| Boxes that also hold a band of another marked row, Final | 7 | 23 |

- Rows set aside and not flagged doubtful, alone: 32 of 41 All boxed in Final.
- Rows flagged doubtful (apart): 5 of 6 All boxed in Final (3 of 6 in First).
- By source (main): second imager 41 of 49, 83.7% (73.6–92.5); own imager 3 of 3.
- Tolerance 0 / 2 (rule) / 4 px, main, Final: 49 / 44 / 32 of 52.
- Every kept row All boxed on 23 of the 31 kept scans.
- The 8 kept rows not All boxed are all "Part": in U01 row 1, U24 row 3, U26 row 1, U34 row 2 and
  UR03 row 7 one band shares a box with a band of a neighbouring marked row; U40 row 1 has two such
  bands; U05 row 1 has two and one extra box; U16 row 1 has one band with no box and one extra box.
- Kept rows against the second run (rule-made regions): 42 All boxed in both, 2 Part then All boxed,
  3 All boxed then Part, 2 Failed then Part, 3 Part in both.

## Limits

- Third run on the same scans; regions, angles, lane numbers and the selection come from the developer,
  who knew the earlier results. It describes what Detect Band returns when the region and the lane
  number are given as in her routine use; it is not a measurement of other users, and not a test on
  scans analysed for the first time.
- Final uses a lane number typed by the operator; First is the figure without any typed number.
- "All boxed" means every visible band has its own box and there is no box on no band (beyond the
  empty lanes the operator stated). It does not mean that no box would be edited: box size and the
  measured values are not judged here.
- The truth marks were made by the same person (once, no repeat marking).

## Departures

- **First start stopped by a script check.** The first start (a few minutes before the run above) stopped at the 12th scan: the
  run script asserted that the application's Auto Straighten angle equals the angle the drawing tool
  had used, but the application leaves a picture unturned when the correction is under 0.15°, while
  the tool had turned it (U12, 0.022°; also U20, 0.137°). The check was relaxed (6a9dcb9; the
  regions of these two scans are run at the angle they were drawn on) and the run was started again
  from the first scan. No result of the first start was scored or looked at; its 152 boxes are
  identical to those of the full run (kept beside the run output, not in the repository).
- The first line of `roi_tables.md` still names `PLAN_ROI.md` and "one region per marked row" (a fixed
  title of `score_roi.py`); the rules of this run are `PLAN_ROI_USER.md`.
- **Main figure changed after the result (author's decision, 2 January 2027, 15:21 Toronto).** The rule
  committed before the run counts a mark as in a box within 2 px and gave 44 of 52 rows All boxed
  (84.6%); the no-tolerance count, 49 of 52 (94.2%), was committed as a sensitivity. After the result
  the 8 rows not All boxed were looked at: in 5 (U01 row 1, U24 row 3, U26 row 1, U34 row 2, UR03
  row 7) every band has its own box and the only fault is a box edge within 2 px of a mark of the
  neighbouring row; in U05 row 1 the three boxes agree with those the author obtained in the
  application window, and her mark of band 3 lies 2.3 px outside its box. The author decided that the
  manuscript gives the no-tolerance figure (mark inside the box) as the main figure. Nothing in this
  folder is recomputed: both figures stand in `roi_tables.md`, and the 2 px rule remains the rule
  that was set before the run. With no tolerance the rows not All boxed are U05 row 1, U16 row 1
  and U40 row 1.
- The manuscript will report this run only (decision of the author, 2 January 2027; see `../README.md`,
  Departures). The two earlier runs and the unselected result stay in this repository.

## Files

`roi_regions.csv` (138 regions: edges in the turned picture, angle, lane number by the operator, boxes
in First and Final), `roi_boxes.csv`, `roi_rows_scored.csv` (one line per marked row, with "set aside"),
`roi_tables.md`, `roi_user_run_log.txt`. Scans, truth marks, the operator's region and review files and
the comparison pictures are not in the repository.
