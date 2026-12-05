# WispLab Blot Workbench — S04_two_groups_fold2.tif

User actions counted: **8**  ·  tool processing/waiting time: **2.5 s**  ·  wall time of the scripted run: 5 s

| # | Kind | Action | What it was for | Tool time (s) | Screenshot |
|---|---|---|---|---|---|
| 1 | page open | Open https://wb.wisplab.top/?lang=en | start page of the tool (English) | 1.27 | [01.png](../screens/wisplab/S04/01.png) |
| 2 | button click | Click 'Multiple rows & reference' | the workspace for target + loading control (quick quantification) | 0.95 | [02.png](../screens/wisplab/S04/02.png) |
| 3 | button click + file choice | Click 'Choose band image', pick S04_two_groups_fold2.tif | load the 16-bit TIFF | 0.15 | [03.png](../screens/wisplab/S04/03.png) |
| 4 | (result) | Tool shows: 1 rows · 0 bands with the default Image type 'Light background · Dark bands' | automatic sampling ran with the wrong polarity for raw chemiluminescence |  | [04.png](../screens/wisplab/S04/04.png) |
| 5 | setting changed | Image type → 'Dark background · Light bands' | bands are bright on a dark membrane; tool re-samples: 2 rows · 6 bands | 0.02 | [05.png](../screens/wisplab/S04/05.png) |
| 6 | button click | Click 'Adjust sampling regions' | review the automatic band/background boxes (the tool asks for review: 'Generated · Review required') | 0.03 | [06.png](../screens/wisplab/S04/06.png) |
| 7 | button click | Click 'Row 1' | make the upper row the protein shown in the results | 0.03 | [07.png](../screens/wisplab/S04/07.png) |
| 8 | setting changed | Reference → 'Row 2 · Protein 2' | divide each lane's target by its loading control | 0.01 | [08.png](../screens/wisplab/S04/08.png) |
| 9 | export | Click 'Export CSV' | save per-lane net signal, reference net signal and ratio (wisplab_S04.csv) | 0.03 | [09.png](../screens/wisplab/S04/09.png) |

## Notes

- Default Image type is 'Light background · Dark bands'; on this raw (bright bands on dark) image it gave 1 rows · 0 bands, so the user must know to switch it.
- Rows after switching: Row 1 6 bands, Row 2 6 bands

Task completed in the tool: **yes**. Full-page final view: [final_full.png](../screens/wisplab/S04/final_full.png)
