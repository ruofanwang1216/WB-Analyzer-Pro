# WispLab Blot Workbench — screenshots (synthetic images only)

Site: https://wb.wisplab.top/?lang=en (source: github.com/Gaoyuan-0423/blot-workbench, MIT, commit 4ecdd69 of 2026-12-01).
Taken 2026-12-06, 1440 px wide, deviceScaleFactor 2. Inputs: `synthetic/S04_two_groups_fold2.tif` and
`synthetic/S03_dilution_uneven.tif` (16-bit, bright bands on a dark background), Image type set to
"Dark background · Light bands". Runners: `../../scripts/study_wisplab_shots.py`, `../../scripts/study_wisplab_real.py`.

| File | What it shows |
|---|---|
| `01_home.png` | Home page: entry cards (Single-strip analysis, Multiple rows & reference, Original-image projects, BlotLens screenshot review, Synthetic demo, Guide). |
| `02_quick_S04_result.png` | Quick quantification, S04: "2 rows · 6 bands", Row 1/Row 2 switch, band boxes (indigo) + background boxes (dashed amber, above each band), bar chart and table side by side. |
| `03_quick_S04_boxes_crop.png` | Close crop of the image panel, S04 row 1: six equal-width boxes, each with its background box directly above. |
| `04_quick_S04_notices_open.png` | "1 sampling notices" opened: only the generic "rows were detected from horizontal signals, check each row" notice. |
| `05_quick_S04_adjust_panel.png` | "Adjust sampling regions" open: Lane count + "Resample with this count", lane/region selectors, X/Y/Width/Height fields. |
| `06_quick_S04_chart_table.png` | Results card: protein name, Control = 1 selector, Reference selector, chart (1×, 1.1×, 0.9×, 2×, 2.2×, 1.8× — exactly the truth), net-signal table, method line. |
| `07_quick_S04_row2_boxes_crop.png` | Image crop after switching to Row 2. |
| `02_quick_S03_result.png` | Quick quantification, S03 (8-lane dilution): row 1 gets **7 bands** — the faintest lane 8 (5 % of lane 1) is not boxed. Row 2 gets 8. |
| `03_quick_S03_boxes_crop.png` | Crop of S03 row 1: seven boxes; lane 8 visible at the right with no box. |
| `04_quick_S03_notices_open.png` | S03 notices: still only the generic row notice — nothing says a lane was missed. |
| `05_quick_S03_adjust_panel.png` | S03 adjust panel: the lane count field (the user would type 8 and "Resample with this count", which divides the whole width into 8 equal boxes). |
| `06_quick_S03_chart_table.png`, `07_quick_S03_row2_boxes_crop.png` | S03 chart/table (7 lanes) and row 2 boxes. |
| `08_single_S04_tworows.png` | Single-strip analysis with the whole S04: refuses ("Multiple band rows detected. Crop to one strip before importing.") and offers Straighten strip / Select one row / Display adjustments. |
| `08_single_S04_row1crop.png` | Single-strip with a one-row crop of S04 (rows 100–250, made from the synthetic image): "6 bands detected", horizontal-bar result chart. |
| `09_single_S04_row1crop_tools_open.png` | Same, "Straighten strip" open (Overall tilt: click two points; Curved strip: 3–8 points) and "Need a correction? Adjust sampling". |
| `09_single_S04_tworows_tools_open.png` | Two-row image with the straighten tool open. |
| `10_project_demo.png` | Project demo (#demo) overview: sidebar workspace, batches, image cards with "Review needed"/"Excluded". |
| `11_project_demo_band.png` | Demo "Band analysis": image list with exposure tags, ROI editor, per-lane ROI coordinates, reusable ROI template (versioned), reference pairing, review note + "Confirm review". |
| `11_project_demo_results.png` | Demo "Results & history". |
| `12_real_full_after_run.png` | Real-image workspace (#real) with its built-in synthetic example after "Propose & calculate all" and "Run all & report": the whole 5-step page. |
| `13_real_regions_review.png` | Step 03: per-image tabs with "Review needed · r3" revision tags, region editor, signal direction, quality-warning box, per-lane table (area, band sum, background mean, net, clipped %), "I reviewed this image" checkbox. |
| `14_real_stats.png` | Step 04: normalization baseline, background correction (local ROIs or ImageJ-identical rolling ball), opt-in two-sided paired t-test, bar + individual points + SD, P, n, df, 95 % CI, DRAFT stamp, every review warning listed under the chart, per-pair table. |
| `15_real_figure_export.png` | Step 05: figure composer (strips + chart), export checks list, SVG/PNG/PPTX/source-data HTML/complete ZIP. |
