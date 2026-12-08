# WB Analyzer Pro — S04_two_groups_fold2.tif

User actions counted: **5**  ·  tool processing/waiting time: **3.6 s**  ·  wall time of the scripted run: 4 s

| # | Kind | Action | What it was for | Tool time (s) | Screenshot |
|---|---|---|---|---|---|
| 1 | page open | Start the app | the window opens on Home (Import Images, the two workspaces, Export) | 1.14 | [01.png](../screens/app/S04/01.png) |
| 2 | button click + file choice | Click 'Import Images', pick S04_two_groups_fold2.tif | load the blot; the app opens ① Quantify & Plot by itself and shows the image (status: “Select a blot and click Detect Band to box and measure its bands.”) | 0.39 | [02.png](../screens/app/S04/02.png) |
| 3 | button click | Click 'Detect Band' | box and measure every band; status: “S04_two_groups_fold2.tif: 2 band row(s) × 6 lane(s) found and measured. Wrong count? Change Lanes. Wrong place? Drag a box round the bands.”. Lanes estimated: 6; roles set by default: Row 1 = Target, Row 2 = Loading | 1.85 | [03.png](../screens/app/S04/03.png) |
| 4 | (result) | Data table shows Target, Loading and Ratio (target ÷ loading, relative to the baseline group) per lane | no action needed: the table, the Band rows list and the bar chart fill themselves |  | [04.png](../screens/app/S04/04.png) |
| 5 | export | Click 'Export', choose a folder | write the export folder (analysis_record.json, chart.pdf, methods.txt, results.xlsx, uncropped_blots.pdf); screenshot: the app's confirmation | 0.20 | [05.png](../screens/app/S04/05.png) |
| 6 | button click | Click 'OK' on the export confirmation | close the message that lists the files written |  | [06.png](../screens/app/S04/06.png) |

## Notes

- Every action above is a click on the real window; the system file dialogs are replaced by the file / folder a user would pick.
- Data table after Detect Band — header: ['Replicate', 'Band Type', 'Group A', 'Group B', 'Group C', 'Group D', 'Group E', 'Group F']
- Target: 10793808, 11872310, 9728425, 21634356, 23790515, 19461933
- Loading: 10799893, 11351721, 10243454, 10800374, 9728892, 11883601
- Ratio: 1, 1.04645, 0.950257, 2.00424, 2.44673, 1.63864
- Export folder contents: analysis_record.json, chart.pdf, methods.txt, results.xlsx, uncropped_blots.pdf

Ratio row (target ÷ loading, relative to Group A): 1, 1.04645, 0.950257, 2.00424, 2.44673, 1.63864
