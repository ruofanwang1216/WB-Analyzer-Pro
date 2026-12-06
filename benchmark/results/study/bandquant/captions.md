# BandQuant (tiaodaibao.com) — Guest Mode screenshots and network captures (synthetic S04 only)

Site: https://www.tiaodaibao.com/?locale=en-US, Guest Mode (Speed), 2026-12-06. Input: synthetic S04
(`synthetic/S04_two_groups_fold2.tif`, raw, and `synthetic_inv/S04_two_groups_fold2.tif`, inverted), cropped to the
target row (image y 140–205), Sample Count 6. No real blot was uploaded.
Runners: `../../scripts/study_bq_capture.py` (AI path, 2× screenshots) and `../../scripts/study_bq_manual.py`
(hand-drawn path, 1× screenshots because the box-placing helper reads 1× pixels).

| File | What it shows |
|---|---|
| `01_login_guest_mode.png` | Login page with the "Guest Mode (Speed)" entry. |
| `02_guest_workbench.png` | Guest workbench: 1. Basic Settings & Upload (Sample Count, batch upload, demo picture), 2. Advanced Options (reference image + control sample), result tabs, "Login to unlock" panel (cloud data, multi-image reference alignment, omics comparison). |
| `03_crop_step_S04inv.png` | Crop dialog with the selection dragged round the target row. |
| `04_box_editor.png` | "Extract Band Data" editor before detection: instructions (AI Auto Box / Manual Draw / Fine-tune), AI Auto Box, Select All & Move, Clear & Redraw, Adjust Spacing slider. |
| `05_ai_auto_box_S04inv.png` | After AI Auto Box on inverted S04: **3 boxes for 6 lanes**, each ~2 lanes wide and sitting above the bands; message "Detected 3 bands; expected 6. Only real detections are shown." Extract Data is then refused (box count ≠ Sample Count). |
| `05b_ai_auto_box_S04raw.png` | Same on the raw (dark-background) S04: identical server answer (polarity "auto"). |
| `06_manual_boxes_adjust_spacing.png` | Manual path: first box drawn on lane 1, the tool lays the other 5 copies to its right at a fixed gap; the "Adjust Spacing" slider spreads them evenly (here set to the 96 px lane pitch; centre errors 0.2 to 1.3 px). |
| `07_result_intden_chart.png` | Result tab "Signal Intensity (IntDen)": bar chart per sample, "Show Strips" toggle, Download HD Chart, Data Details Table, Export Data (CSV). Values 51 929 … 84 759 (ratios to lane 1: 1.00, 1.08, 0.92, 1.80, 1.96, 1.63 vs truth 1.0, 1.1, 0.9, 2.0, 2.2, 1.8 — compressed because no background is subtracted). |
| `08_result_fold_change_tab.png` | "Relative Expression (Fold Change)" tab: needs a reference image and a control sample first ("Missing Parameters"). |
| `network_ai_auto_box_S04inv.json`, `network_ai_auto_box_S04raw.json` | Every API call of the AI path with the full `/api/v2/strip-detections` response. |
| `network_manual_boxes_S04inv.json` | `subtract-background` (403 for guests), `invert-colors`, and `measure-rectangles` request (rectangles in px) and response (IntDen, Area, Mean, Min, Max). |
