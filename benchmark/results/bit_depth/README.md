# Do the web tools measure 16-bit values or an 8-bit canvas?

## WispLab: 16-bit values (the earlier "8-bit in both web tools" was wrong for WispLab)

Its CSV export gives each band's ROI (`roi_x, roi_y, roi_width, roi_height`) and `raw_signal`; the method column says
`quick-v1; 16-bit pixels; local mean background subtraction`. Summing the 16-bit TIFF pixels in the exported ROI
reproduces `raw_signal` exactly:

| Export | Lane | WispLab raw_signal | sum of 16-bit pixels in ROI | sum of (pixel ÷ 257), i.e. 8-bit |
|---|---|---|---|---|
| S04_two_groups_fold2 row 1 | 1 | 13 687 868 | 13 687 868 | 53 260 |
| S04_two_groups_fold2 row 1 | 2 | 14 775 971 | 14 775 971 | 57 485 |
| S04_two_groups_fold2 row 2 | 1 | 13 727 389 | 13 727 389 | 53 426 |
| 06_four_groups_faint_lane row 1 | 1 | 5 113 576 | 5 113 576 | 19 895 |
| 23_auto_exposure_hires_doublet row 1 | 1 | 284 633 355 | 284 633 355 | 1 107 557 |

(all 11 checked bands match to the unit; exports in `../wisplab/exports/`.)

## BandQuant: 8-bit canvas, 16-bit value ÷ 257

Captured with `scripts/runners/probe_bits.py` (inverted S04, row 1, Guest Mode). 'Extract Data' sends three requests:
`POST /api/subtract-background`, `POST /api/invert-colors` (JSON `{"imageData": "data:image/png;base64,…"}`) and
`POST /api/measure-rectangles`; the measuring is done on the server from that PNG.

- The PNG sent to `/api/invert-colors` (saved here: `bandquant_invert_payload_S04_inv_row1.png`) is **8-bit RGBA, 696 × 71 px**
  (full resolution of the cropped strip, but 8 bits per channel).
- Least-squares fit of the PNG grey value against the 16-bit TIFF pixels of the same rows (136–207):
  **8-bit = 0.00388 × v16 + 0.9** (corr 0.996), i.e. v16 ÷ 257 — a fixed 0–65535 → 0–255 scale, no contrast stretch.
- The strip had 8 255 distinct 16-bit levels; the PNG has 153.
- Consequence for raw chemiluminescence, where signal often uses a small part of the 16-bit range: e.g. synthetic S08
  (pixel values 476–5 260) becomes 8-bit values 2–20, about 19 grey levels in all.
- The page's JS (`448.*.async.js`) calls `/api/invert-colors` with that canvas data URL; there is no option for 16-bit input
  or to skip the inversion.
