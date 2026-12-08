# WB Analyzer Pro — 04_MEK_vinculin_two_strips.scn

User actions counted: **5**  ·  tool processing/waiting time: **2.9 s**  ·  wall time of the scripted run: 3 s

| # | Kind | Action | What it was for | Tool time (s) | Screenshot |
|---|---|---|---|---|---|
| 1 | page open | Start the app | the window opens on Home (Import Images, the two workspaces, Export) | 1.14 | [01.png](../screens/app/sample04/01.png) |
| 2 | button click + file choice | Click 'Import Images', pick 04_MEK_vinculin_two_strips.scn | load the blot; the app opens ① Quantify & Plot by itself and shows the image (status: “Select a blot and click Detect Band to box and measure its bands.”) | 0.40 | [02.png](../screens/app/sample04/02.png) |
| 3 | button click | Click 'Detect Band' | box and measure every band; status: “04_MEK_vinculin_two_strips.scn: 2 band row(s) × 6 lane(s) found and measured. Wrong count? Change Lanes. Wrong place? Drag a box round the bands.”. Lanes estimated: 6; roles set by default: Row 1 = Target, Row 2 = Loading | 1.16 | [03.png](../screens/app/sample04/03.png) |
| 4 | (result) | Data table shows Target, Loading and Ratio (target ÷ loading, relative to the baseline group) per lane | no action needed: the table, the Band rows list and the bar chart fill themselves |  | [04.png](../screens/app/sample04/04.png) |
| 5 | export | Click 'Export', choose a folder | write the export folder (analysis_record.json, chart.pdf, methods.txt, results.xlsx, uncropped_blots.pdf); screenshot: the app's confirmation | 0.19 | [05.png](../screens/app/sample04/05.png) |
| 6 | button click | Click 'OK' on the export confirmation | close the message that lists the files written |  | [06.png](../screens/app/sample04/06.png) |

## Notes

- Every action above is a click on the real window; the system file dialogs are replaced by the file / folder a user would pick.
- Data table after Detect Band — header: ['Replicate', 'Band Type', 'Group A', 'Group B', 'Group C', 'Group D', 'Group E', 'Group F']
- Target: 975816, 1295344, 1436120, 1715576, 1962376, 2324480
- Loading: 2518328, 2713056, 2370428, 2516880, 2573520, 1973956
- Ratio: 1, 1.23217, 1.56354, 1.75911, 1.96788, 3.03901
- Export folder contents: analysis_record.json, chart.pdf, methods.txt, results.xlsx, uncropped_blots.pdf

Ratio row (target ÷ loading, relative to Group A): 1, 1.23217, 1.56354, 1.75911, 1.96788, 3.03901
