# Does BandQuant subtract background in Guest Mode?

**No.** In Guest Mode the background-subtraction request is refused by the server, so the exported IntDen is a plain box sum
on the (inverted, 8-bit) strip and still contains the membrane background. The Guest page offers no other background option.
Files: `background_check/` (screenshots, captured requests and responses, the images each request sent),
runners `scripts/runners/probe_bg.py` and `probe_js.py`.

## 1. What the Guest page offers

- Main page: Sample Count, Upload, Crop, Process, "Advanced Options (Relative Quant)" (reference image + control sample),
  Signal Intensity (IntDen) / Relative Expression (Fold Change) tabs, Export Data (CSV). No background control.
- "Extract Band Data" dialog (`*/ui_02_editor.png`): AI Auto Box, Select All & Move, Clear & Redraw, Adjust Spacing slider,
  Cancel, Extract Data. No background control, and no net or corrected column in the result table or the CSV.
- When the dialog opens, the page shows a red **"Response status:403"** message (visible in `ui_02_editor.png`). The page
  shows that message to any guest user, not only to our automation.
- The site's own JS (`js_excerpts.json`, `umi.*.js`) contains a logged-in "process" dialog with
  "Background Subtraction (Smaller Radius = Stronger Denoising)" (`rollingBallRadius`), "Invert Colors" and a
  "Subtract Background" button. That dialog belongs to the logged-in experiment pages
  (`pages.newExpeOriginalData.processModal`). It is not part of Guest Mode.

## 2. What the server receives and returns (one strip each)

| Step | inverted S01, row 1, hand-drawn boxes | real sample 07, row 4, AI Auto Box (3 of 3 found) |
|---|---|---|
| `POST /api/subtract-background` (sent when the dialog opens) | **403** `missing required parameters` / 没有提供令牌 ("no token provided") | **403**, same |
| `POST /api/invert-colors` | OK; input = the 8-bit canvas of the strip | OK |
| `POST /api/measure-rectangles` | measures an image that is **exactly 255 − the canvas sent to subtract-background** (max pixel difference 0); returns IntDen, Area, Mean, Min, Max per box | same, max pixel difference 0 |

- Inverted S01 row 1: the measured image has a background median of 6 (8-bit) and box Min 5–6. Lane 1 box: IntDen 51 448,
  area 1 518 px, so about 9 100 (≈18%) of that value is flat background. Subtracting the strip median gives 42 340.
- Real sample 07 row 4 (raw chemiluminescence: bright bands on a dark background): after the forced inversion the measured
  image has median 232 and box Min 204–225, so the values mostly measure background.
- `measure-rectangles` returns only IntDen, Area, Mean, Min and Max, with no background-corrected field. The CSV exports IntDen.

## 3. AI boxes vs. hand-drawn boxes

The 403 happens when the dialog opens, before any box exists, so it is the same for every box path. Both the AI Auto Box
path (sample 07 row 4, AI found the right count, Extract accepted) and the hand-drawn path (inverted S01) send the
same un-subtracted image to `measure-rectangles`. Fixing AI boxes by moving, adding or deleting them cannot change which image
is measured. Clear & Redraw does not bypass any step either, because the background step has already failed.

## 4. Consequence for the benchmark

- BandQuant's Guest-Mode IntDen = box sum **including background** on an 8-bit (value ÷ 257) inverted strip.
  This matches the synthetic results: inverted-input BandQuant errors track Fiji RawIntDen with no background subtraction
  (S01 97.5 vs 93.8%, S02 175.7 vs 169.6%, S03 111.2 vs 109.9% mean target/loading error).
- A background-corrected path exists only in the logged-in pages (rolling-ball radius). It was not tested: the brief
  allows Guest Mode only, and testing would need an account.
