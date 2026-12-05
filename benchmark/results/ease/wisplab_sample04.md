# WispLab Blot Workbench — 04_MEK_vinculin_two_strips.tif

User actions counted: **13**  ·  tool processing/waiting time: **2.6 s**  ·  wall time of the scripted run: 7 s

| # | Kind | Action | What it was for | Tool time (s) | Screenshot |
|---|---|---|---|---|---|
| 1 | page open | Open https://wb.wisplab.top/?lang=en | start page of the tool (English) | 1.27 | [01.png](../screens/wisplab/sample04/01.png) |
| 2 | button click | Click 'Multiple rows & reference' | the workspace for target + loading control (quick quantification) | 0.94 | [02.png](../screens/wisplab/sample04/02.png) |
| 3 | button click + file choice | Click 'Choose band image', pick 04_MEK_vinculin_two_strips.tif | load the 16-bit TIFF | 0.09 | [03.png](../screens/wisplab/sample04/03.png) |
| 4 | (result) | Tool shows: 1 rows · 0 bands with the default Image type 'Light background · Dark bands' | automatic sampling ran with the wrong polarity for raw chemiluminescence |  | [04.png](../screens/wisplab/sample04/04.png) |
| 5 | setting changed | Image type → 'Dark background · Light bands' | bands are bright on a dark membrane; tool re-samples: 3 rows · 0 bands | 0.01 | [05.png](../screens/wisplab/sample04/05.png) |
| 6 | button click | Click 'Adjust sampling regions' | review the automatic band/background boxes (the tool asks for review: 'Generated · Review required') | 0.02 | [06.png](../screens/wisplab/sample04/06.png) |
| 7 | button click | Click 'Row 1 0 bands' | select an empty row | 0.02 | [07.png](../screens/wisplab/sample04/07.png) |
| 8 | typed value | Lane count → 6 | tell the tool how many lanes to sample |  | [08.png](../screens/wisplab/sample04/08.png) |
| 9 | button click | Click 'Resample with this count' | re-sample the row; tool now shows 'Row 1 0 bands' | 0.11 | [09.png](../screens/wisplab/sample04/09.png) |
| 10 | button click | Click 'Row 2 0 bands' | select an empty row | 0.03 | [10.png](../screens/wisplab/sample04/10.png) |
| 11 | typed value | Lane count → 6 | tell the tool how many lanes to sample |  | [11.png](../screens/wisplab/sample04/11.png) |
| 12 | button click | Click 'Resample with this count' | re-sample the row; tool now shows 'Row 2 6 bands' | 0.11 | [12.png](../screens/wisplab/sample04/12.png) |
| 13 | export | Click 'Row 2', then 'Export CSV' | record what the tool measured (wisplab_sample04_row2.csv) |  | [13.png](../screens/wisplab/sample04/13.png) |
| 14 | export | Click 'Row 3', then 'Export CSV' | record what the tool measured (wisplab_sample04_row3.csv) |  | [14.png](../screens/wisplab/sample04/14.png) |

## Notes

- Default Image type is 'Light background · Dark bands'; on this raw (bright bands on dark) image it gave 1 rows · 0 bands, so the user must know to switch it.
- Rows after switching: Row 1 0 bands, Row 2 0 bands, Row 3 6 bands
- Rows after the lane-count resample: Row 1 0 bands, Row 2 6 bands, Row 3 6 bands
- The detected rows do not match the blot's two band rows, and the quick workspace has no way to add or move a row: only the existing boxes' X/Y/width/height can be typed. Getting target/loading would need cropping each strip outside the tool and loading them as 'band image' + 'reference image'. Task not completed in the tool.

Task completed in the tool: **no**. Full-page final view: [final_full.png](../screens/wisplab/sample04/final_full.png)
