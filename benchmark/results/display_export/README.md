# Do the copies of Export Display TIFFs carry the display in their pixels? (Jan 1 2027)

Checked with version 1.1.0 (tag `v1.1.0`, 8f0a127) on the 24 raw `.scn` samples, ImageJ 1.54p.

**What was done.** Each scan was imported through the window, Detect Band was clicked,
and Export Display TIFFs was run (`export_through_the_window.py`; only the folder
dialog is answered by the script), once as the blot opened and once after High had been
halved with Image Transform. The copies were compared with the raw pixels, and the boxes
of the `.scn` were measured on both: with the app's measuring code as boxes placed by
hand (`three_ways.app_measure`) and with ImageJ the three ways of `imagej_three_ways.ijm`
(`same_boxes.csv`). The copies were also given to `main.py --batch` as new blots.

**Findings.**

- Every copy equals the raw pixels with the Low, High and Gamma saved in the Image Lab
  document applied, stretched to 0–65535 and clipped (exactly, all 24). 23 of 24 differ
  from the raw pixels; the one that does not was saved with 0–65535 and Gamma 1.
- A change made with Image Transform in the app is not in the copy: the two exports
  are identical in all 24.
- Same boxes, band / strongest band of its row, 163 ratios on 21 scans
  (`ratio_changes_same_boxes.csv`): median change 0%; moved by more than 10%: the app's
  measuring code 11 ratios (6.7%), ImageJ Gel Analyzer way 10 (6.1%), box minus
  background box 10, rolling ball 9; on 4 of 21 scans (3 for rolling ball); largest 74%.
  Single values are on another scale: copy / raw 1.8 in the median (0.8 to 4.1).
- The copies as new blots in the app: boxes on 23 of 24 (the `.scn`: 21), another number
  of boxes on 9 of 24, 164 of 234 boxes in the same place; boxes with saturated pixels on
  20 copies (the `.scn`: 10). The app does not recognise a copy: `methods.txt` says
  "on the unmodified image files".
- What guards against it in 1.1.0: the file name `..._display.tif` and the tooltip of the
  button ("Not for quantification"). The README did not mention the button.

Tables hold box places and numbers, no pixels.
