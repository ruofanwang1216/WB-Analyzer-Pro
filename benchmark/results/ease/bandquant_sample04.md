# BandQuant (Guest Mode) — 04_MEK_vinculin_two_strips.tif

User actions counted: **35**  ·  tool processing/waiting time: **44.5 s**  ·  wall time of the scripted run: 91 s

| # | Kind | Action | What it was for | Tool time (s) | Screenshot |
|---|---|---|---|---|---|
| 1 | page open | Open https://www.tiaodaibao.com/?locale=en-US | the site opens on a login page | 8.97 | [01.png](../screens/bandquant/sample04/01.png) |
| 2 | button click | Click 'Guest Mode (Speed)' | use the tool without an account; waits while it loads 'core algorithm models' | 13.41 | [02.png](../screens/bandquant/sample04/02.png) |
| 3 | typed value | Sample Count → 6 | number of lanes (the AI box detection and the manual box copies use it) |  | [03.png](../screens/bandquant/sample04/03.png) |
| 4 | button click + file choice | Click 'Click to Upload (Batch Supported)', pick 04_MEK_vinculin_two_strips.tif | one list item per strip: this copy becomes the target strip | 0.01 | [04.png](../screens/bandquant/sample04/04.png) |
| 5 | button click + file choice | Click 'Click to Upload (Batch Supported)', pick 04_MEK_vinculin_two_strips.tif again | one list item per strip: this copy becomes the loading control strip | 0.01 | [05.png](../screens/bandquant/sample04/05.png) |
| 6 | button click | Click 'Crop' on item 1 | AI Auto Box stays disabled until the image is cropped to one strip | 0.06 | [06.png](../screens/bandquant/sample04/06.png) |
| 7 | button click | Click 'Start Crop' | enter crop mode |  | [07.png](../screens/bandquant/sample04/07.png) |
| 8 | button click | Click the zoom-out button | at 100 % the right edge of the blot is outside the crop stage |  | [08.png](../screens/bandquant/sample04/08.png) |
| 9 | drag | Drag a rectangle round the target row (image y 12–50, full width) | select the strip |  | [09.png](../screens/bandquant/sample04/09.png) |
| 10 | button click | Click 'Confirm' | apply the crop | 0.03 | [10.png](../screens/bandquant/sample04/10.png) |
| 11 | button click | Click 'Crop' on item 2 | AI Auto Box stays disabled until the image is cropped to one strip | 0.05 | [11.png](../screens/bandquant/sample04/11.png) |
| 12 | button click | Click 'Start Crop' | enter crop mode |  | [12.png](../screens/bandquant/sample04/12.png) |
| 13 | button click | Click the zoom-out button | at 100 % the right edge of the blot is outside the crop stage |  | [13.png](../screens/bandquant/sample04/13.png) |
| 14 | drag | Drag a rectangle round the loading control row (image y 118–160, full width) | select the strip |  | [14.png](../screens/bandquant/sample04/14.png) |
| 15 | button click | Click 'Confirm' | apply the crop | 0.03 | [15.png](../screens/bandquant/sample04/15.png) |
| 16 | button click | Click 'Process' on item 1 (target) | open the band-box editor | 0.06 | [16.png](../screens/bandquant/sample04/16.png) |
| 17 | button click | Click 'AI Auto Box' | server-side band-box detection; tool says: “Detected 4 bands; expected 6. Only real detections are shown. Please review or adjust them manually.” | 2.11 | [17.png](../screens/bandquant/sample04/17.png) |
| 18 | button click | Click 'Extract Data' | refused: the number of boxes must equal Sample Count.  |  | [18.png](../screens/bandquant/sample04/18.png) |
| 19 | button click | Click 'Clear & Redraw' | remove the AI boxes (the tool also runs 'Automatically removing background…' on its server) |  | [19.png](../screens/bandquant/sample04/19.png) |
| 20 | drag | Drag a box round lane 1 | the tool copies it 5 times to the right, evenly spaced |  | [20.png](../screens/bandquant/sample04/20.png) |
| 21 | drag | Drag the 'Adjust Spacing' slider | match the copies to the lanes (lane-centre error vs the app's boxes, px: [-0.1, 0.3, 0.6, -0.0, 1.3, 0.7]) | 3.69 | [21.png](../screens/bandquant/sample04/21.png) |
| 22 | button click | Click 'Extract Data' | measure the boxes (the tool sends the strip to its server to invert the colours first) | 3.02 | [22.png](../screens/bandquant/sample04/22.png) |
| 23 | button click | Click 'Process' on item 2 (loading control) | open the band-box editor | 0.06 | [23.png](../screens/bandquant/sample04/23.png) |
| 24 | button click | Click 'AI Auto Box' | server-side band-box detection; tool says: “Detected 3 bands; expected 6. Only real detections are shown. Please review or adjust them manually.” | 2.63 | [24.png](../screens/bandquant/sample04/24.png) |
| 25 | button click | Click 'Extract Data' | refused: the number of boxes must equal Sample Count.  |  | [25.png](../screens/bandquant/sample04/25.png) |
| 26 | button click | Click 'Clear & Redraw' | remove the AI boxes (the tool also runs 'Automatically removing background…' on its server) |  | [26.png](../screens/bandquant/sample04/26.png) |
| 27 | drag | Drag a box round lane 1 | the tool copies it 5 times to the right, evenly spaced |  | [27.png](../screens/bandquant/sample04/27.png) |
| 28 | drag | Drag the 'Adjust Spacing' slider | match the copies to the lanes (lane-centre error vs the app's boxes, px: [0.1, -0.5, -0.1, 1.2, 1.6, 0.9]) | 3.71 | [28.png](../screens/bandquant/sample04/28.png) |
| 29 | button click | Click 'Extract Data' | measure the boxes (the tool sends the strip to its server to invert the colours first) | 3.52 | [29.png](../screens/bandquant/sample04/29.png) |
| 30 | button click | Open 'Reference Image' | options: ['04_MEK_vinculin_two_strips', '04_MEK_vinculin_two_strips'] — both copies have the same name |  | [30.png](../screens/bandquant/sample04/30.png) |
| 31 | button click | Choose the second item | the loading-control strip divides the target |  | [31.png](../screens/bandquant/sample04/31.png) |
| 32 | button click | Control Sample → 'Sample 1' | express every lane relative to lane 1 | 3.02 | [32.png](../screens/bandquant/sample04/32.png) |
| 33 | button click | Click the 'Relative Expression (Fold Change)' tab | see target / loading, relative to lane 1 | 0.05 | [33.png](../screens/bandquant/sample04/33.png) |
| 34 | export | Click 'Export Data (CSV)' | save the table (bandquant_sample04.csv) | 0.04 | [34.png](../screens/bandquant/sample04/34.png) |
| 35 | export | Click 'Signal Intensity (IntDen)', then 'Export Data (CSV)' | also save the raw IntDen table (bandquant_sample04_intden.csv) |  | [35.png](../screens/bandquant/sample04/35.png) |

## Notes

- BandQuant measures one strip per list item, so a blot with target and loading rows must be uploaded twice and cropped twice. Both items get the same name, which later makes the 'Reference Image' choice ambiguous.
- 'Extract Data' always posts the strip image to the server's /api/invert-colors and measures the inverted 8-bit canvas: it assumes dark bands on a light background, so on raw chemiluminescence (bright bands on dark) the numbers measure the background, not the bands. There is no setting to turn this off.
- 16-bit TIFF is drawn on an 8-bit canvas as value ÷ 257 (fixed scale, no contrast stretch) and that 8-bit PNG is what the server measures; see ../bit_depth/README.md.

Full-page final view: [final_full.png](../screens/bandquant/sample04/final_full.png)
