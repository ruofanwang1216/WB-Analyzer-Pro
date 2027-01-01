# Benchmark numbers

> **Older numbers (Dec 11 2026).** The lane-profile lines below were made with the
> blank correction that has since been dropped, and the "Fiji Gel-Analyzer style"
> line with a macro that was not fair to ImageJ. The present comparison of the app
> with ImageJ is in `imagej_three_ways/` (Dec 24 2026). The WispLab and BandQuant
> lines have not been run again.

Rerun on Dec 11 2026 for version 1.1 (lane-profile baseline with the blank correction): the app on all 50 synthetic images and the 24 real samples with both background methods (`--background profile`, the default, and `--background strips`, the method of version 1.0), and ImageJ 1.54p on the app's present boxes (22 boxes sit elsewhere than in the first run: 19 on S08, 3 on sample 23; on the other 972 boxes ImageJ gave the stored numbers again). WispLab and BandQuant were not run again; their rows are the Dec 5-6 values.

Synthetic blots: 10 base images + noisy shifted copies _r1.._r4 of S01, S03, S04, S08 (26 images, 412 bands) were run in every tool. `band err` = mean |error| of each band relative to lane 1 of its row; `norm err` = |error| of (target/loading) relative to lane 1; `missing` = bands the tool gave no value for.

## Accuracy on the 26 synthetic images

| Tool | band err % | norm err median % | norm err mean % | norm err max % | missing of 412 |
|---|---|---|---|---|---|
| WB Analyzer Pro 1.1 (lane profile, blank subtracted) | 2.1 | 0.5 | 3.3 | 40.5 | 0 |
| WB Analyzer Pro 1.1, lane profile before the blank correction | 2.1 | 0.4 | 3.5 | 66.7 | 0 |
| WB Analyzer Pro, strips (version 1.0 method) | 2.0 | 0.6 | 3.1 | 41.0 | 0 |
| Fiji Gel-Analyzer style (straight baseline) | 7.2 | 1.2 | 12.2 | 274.0 | 0 |
| Fiji rolling ball 50 + RawIntDen | 12.8 | 2.2 | 24.5 | 366.1 | 0 |
| Fiji RawIntDen, no background | 76.8 | 49.5 | 141.9 | 1154.7 | 0 |
| WispLab (auto, dark background) | 2.5 | 0.4 | 5.4 | 40.6 | 67 |
| BandQuant, raw input (Guest Mode) | 266.3 | 209.7 | 532.6 | 3403.1 | 0 |
| BandQuant, inverted input (Guest Mode) | 77.1 | 51.2 | 142.8 | 1144.1 | 0 |

### Per image: norm err mean % (base images)

| Image | app | app_uncorr | app_strips | fiji_gel | fiji_rb | fiji_raw | wisplab | bandquant | bandquant_inv |
|---|---|---|---|---|---|---|---|---|---|
| S01_dilution_flat | 0.4 | 0.7 | 0.3 | 2.4 | 5.3 | 93.8 | 0.2 | 640.8 | 97.5 |
| S02_dilution_gradient | 0.6 | 0.5 | 0.9 | 4.2 | 4.7 | 169.6 | 2.0 | 643.4 | 175.7 |
| S03_dilution_uneven | 0.5 | 0.4 | 1.8 | 1.3 | 2.1 | 109.9 | 13.0 | 655.5 | 111.2 |
| S04_two_groups_fold2 | 0.3 | 0.3 | 0.2 | 0.1 | 0.3 | 6.4 | 0.1 | 34.6 | 6.5 |
| S05_unequal_loading | 0.3 | 0.3 | 0.3 | 0.3 | 0.3 | 8.5 | 0.3 | 32.0 | 9.2 |
| S06_smile_tilt | 0.6 | 0.8 | 0.4 | 2.5 | 5.0 | 93.9 | 0.2 | 641.0 | 96.7 |
| S07_saturated_top | 37.9 | 38.0 | 38.4 | 39.0 | 39.9 | 69.1 | 37.3 | 1244.3 | 72.3 |
| S08_low_signal | 9.3 | 5.9 | 6.1 | 39.1 | 104.8 | 340.7 | – | 578.4 | 334.8 |
| S09_fuzzy_wide | 1.5 | 1.5 | 0.9 | 7.4 | 5.7 | 291.3 | – | 599.5 | 282.9 |
| S10_close_rows | 0.7 | 0.8 | 0.6 | 2.7 | 5.3 | 93.9 | 0.2 | 640.7 | 97.5 |

## App and Fiji on all 50 synthetic images (every base image × 5)

| Tool | band err % | norm err median % | norm err mean % | norm err max % | missing of 760 |
|---|---|---|---|---|---|
| WB Analyzer Pro 1.1 (lane profile, blank subtracted) | 2.8 | 0.4 | 4.4 | 41.1 | 0 |
| WB Analyzer Pro 1.1, lane profile before the blank correction | 2.9 | 0.4 | 4.5 | 66.7 | 0 |
| WB Analyzer Pro, strips (version 1.0 method) | 2.8 | 0.5 | 4.3 | 41.2 | 0 |
| Fiji Gel-Analyzer style (straight baseline) | 6.1 | 1.3 | 10.0 | 274.0 | 0 |
| Fiji rolling ball 50 + RawIntDen | 9.3 | 2.1 | 16.8 | 366.1 | 0 |
| Fiji RawIntDen, no background | 78.6 | 49.4 | 131.6 | 1154.7 | 0 |

## Spread across noisy copies (CV % of target/loading vs lane 1, base + _r1.._r4)

| Tool | S01 | S03 | S04 | S08 | mean |
|---|---|---|---|---|---|
| WB Analyzer Pro 1.1 (lane profile, blank subtracted) | 0.5 | 0.6 | 0.2 | 8.6 | 2.5 |
| WB Analyzer Pro 1.1, lane profile before the blank correction | 0.5 | 0.6 | 0.2 | 8.0 | 2.3 |
| WB Analyzer Pro, strips (version 1.0 method) | 0.5 | 1.0 | 0.2 | 8.4 | 2.5 |
| Fiji Gel-Analyzer style (straight baseline) | 0.9 | 0.8 | 0.3 | 10.0 | 3.0 |
| Fiji rolling ball 50 + RawIntDen | 0.5 | 0.6 | 0.2 | 2.6 | 1.0 |
| Fiji RawIntDen, no background | 0.1 | 2.4 | 0.4 | 1.0 | 1.0 |
| WispLab (auto, dark background) | 0.3 | 0.2 | 0.3 | – | 0.3 |
| BandQuant, raw input (Guest Mode) | 0.1 | 0.6 | 0.6 | 0.0 | 0.3 |
| BandQuant, inverted input (Guest Mode) | 0.8 | 2.3 | 0.7 | 0.7 | 1.1 |

## Same image three times (S04, unchanged)

- WispLab: identical values in all three runs (12 bands)
- BandQuant, raw input: identical values in all three runs (12 bands)
- BandQuant, inverted input: identical values in all three runs (12 bands)
- WB Analyzer Pro and Fiji: deterministic (the .scn and raw-TIFF batches gave identical boxes and numbers; Fiji RawIntDen equals the app's raw volume on all 234 real boxes).

## Real samples (24 raw TIFFs)

| Tool | images with ≥1 band | bands measured | note |
|---|---|---|---|
| WB Analyzer Pro 1.1 (lane profile, blank subtracted) | 21 | 234 |  |
| WB Analyzer Pro 1.1, lane profile before the blank correction | 21 | 234 |  |
| WB Analyzer Pro, strips (version 1.0 method) | 21 | 234 |  |
| Fiji Gel-Analyzer style (straight baseline) | 21 | 234 | boxes = the app's boxes |
| Fiji rolling ball 50 + RawIntDen | 21 | 234 | boxes = the app's boxes |
| Fiji RawIntDen, no background | 21 | 234 | boxes = the app's boxes |
| WispLab (auto, dark background) | 6 | 20 |  |
| BandQuant, raw input (Guest Mode) | 20 | 222 | rows = the app's rows (cropped); AI boxes or hand-drawn at the app's boxes; AI box count wrong and no app boxes to draw from: 11, 21, 22; automation timed out (twice) on 23, rows after row 1 missing |
| BandQuant, inverted input (Guest Mode) | 21 | 234 | rows = the app's rows (cropped); AI boxes or hand-drawn at the app's boxes; input = 65535 − pixel; AI box count wrong and no app boxes to draw from: 11, 21, 22 |
- fiji_gel vs app, lane/lane-1 ratios on the same boxes: median difference 8.0%, 90th percentile 35.4% (168 lanes)
- fiji_rb vs app, lane/lane-1 ratios on the same boxes: median difference 6.4%, 90th percentile 34.9% (168 lanes)
- bandquant vs app, lane/lane-1 ratios: median difference 32.2%, 90th percentile 322.0% (160 lanes)
- bandquant_inv vs app, lane/lane-1 ratios: median difference 17.2%, 90th percentile 107.5% (168 lanes)
- fiji_gel vs app_uncorr, lane/lane-1 ratios on the same boxes: median difference 7.9%, 90th percentile 36.0% (172 lanes)
- fiji_rb vs app_uncorr, lane/lane-1 ratios on the same boxes: median difference 6.3%, 90th percentile 44.2% (174 lanes)
- bandquant vs app_uncorr, lane/lane-1 ratios: median difference 33.1%, 90th percentile 374.3% (166 lanes)
- bandquant_inv vs app_uncorr, lane/lane-1 ratios: median difference 16.9%, 90th percentile 113.2% (174 lanes)
- fiji_gel vs app_strips, lane/lane-1 ratios on the same boxes: median difference 7.0%, 90th percentile 39.5% (167 lanes)
- fiji_rb vs app_strips, lane/lane-1 ratios on the same boxes: median difference 5.9%, 90th percentile 42.3% (169 lanes)
- bandquant vs app_strips, lane/lane-1 ratios: median difference 32.4%, 90th percentile 368.4% (161 lanes)
- bandquant_inv vs app_strips, lane/lane-1 ratios: median difference 15.0%, 90th percentile 91.6% (169 lanes)

## BandQuant: where its boxes came from

- raw input, synthetic: manual (lane 1 box + spacing slider): 392 bands
- inverted input, synthetic: manual (lane 1 box + spacing slider): 392 bands
- raw input, real: AI Auto Box: 29 bands, manual (lane 1 box + spacing slider): 193 bands
- inverted input, real: AI Auto Box: 30 bands, manual (lane 1 box + spacing slider): 204 bands
- raw input, S04 repeats: manual (lane 1 box + spacing slider): 12 bands
- inverted input, S04 repeats: manual (lane 1 box + spacing slider): 12 bands

## BandQuant: box-to-band alignment (left to right)

Each BandQuant box (found in the screenshot taken just before Extract Data, mapped to image pixels) is paired, left to right, with the app's box for that lane. `ok` = it covers ≥50% of the app's box and its centre is within a third of a box width; else `misaligned`. Checked on hand-drawn rows: median |offset| 0.5 px. Files: bandquant/box_alignment_*.csv.

| Set | box source | boxes | ok | misaligned | median abs. dx (px) | median covered |
|---|---|---|---|---|---|---|
| raw input, synthetic | hand-drawn (lane 1 box + equal spacing) | 392 | 392 | 0 | 1.5 | 0.93 |
| inverted input, synthetic | hand-drawn (lane 1 box + equal spacing) | 392 | 392 | 0 | 1.5 | 0.92 |
| raw input, real | AI Auto Box | 29 | 1 | 28 | 63.7 | 0.00 |
| raw input, real | hand-drawn (lane 1 box + equal spacing) | 193 | 173 | 20 | 0.5 | 0.84 |
| inverted input, real | AI Auto Box | 29 | 1 | 28 | 65.4 | 0.00 |
| inverted input, real | hand-drawn (lane 1 box + equal spacing) | 204 | 184 | 20 | 0.5 | 0.84 |

## BandQuant: background (see bandquant/background_check.md)

- In Guest Mode BandQuant does not subtract background: its `POST /api/subtract-background` is refused with 403 ("no token provided"), and the page shows "Response status:403". The image that `measure-rectangles` measures is exactly 255 − the 8-bit canvas, so the exported IntDen is a plain box sum including the membrane background. This holds for AI boxes and hand-drawn boxes alike. A rolling-ball background option exists only in the logged-in pages, which were not tested (registration needs an e-mail code that did not arrive).
- This is why the inverted-input errors track Fiji RawIntDen with no background (S01 97.5 vs 93.8%, S02 175.7 vs 169.6%, S03 111.2 vs 109.9%), and why raw input (bright bands on dark, inverted by the tool) mostly measures background.

## Bit depth (see bit_depth/README.md)

- Correction: an earlier note said both web tools measure 8-bit values. That holds for BandQuant only.
- WispLab measures the 16-bit pixels: its exported raw_signal equals the sum of the 16-bit TIFF pixels in its ROI (11 of 11 bands checked).
- BandQuant draws the 16-bit TIFF on an 8-bit canvas (value ÷ 257, no contrast stretch), inverts it on the server and measures that 8-bit image.

## What changed from the first BandQuant run

The first run cropped each strip about 10% too narrow (BandQuant's crop panel shifts 56 px when dragged), so the right-hand lanes fell partly outside the strip. Its tables are replaced; its summary is kept in bandquant/first_run_invalid/. Other tools' numbers are unchanged.

| Table | first run (invalid) | now, raw input | now, inverted input |
|---|---|---|---|
| accuracy: band err / norm err median / mean / max / missing | 269.8 / 205.3 / 531.5 / 3721.4 / 0 | 266.3 / 209.7 / 532.6 / 3403.1 / 0 | 77.1 / 51.2 / 142.8 / 1144.1 / 0 |
| CV across copies: S01 / S03 / S04 / S08 / mean | 0.3 / 0.8 / 0.4 / 0.1 / 0.4 | 0.1 / 0.6 / 0.6 / 0.0 / 0.3 | 0.8 / 2.3 / 0.7 / 0.7 / 1.1 |
| real: images / bands | 21 / 234 | 20 / 222 | 21 / 234 |
- S04 three times: first run identical values in all three; now see 'Same image three times' above.

## Ease of use: one blot, each lane's target ÷ loading control

| Tool | Image | User actions | Tool time (s) | Task done in the tool |
|---|---|---|---|---|
| WB Analyzer Pro | S04 (synthetic) | 5 | 3.6 | yes |
| WB Analyzer Pro | sample 04 | 5 | 2.9 | yes |
| WispLab | S04 (synthetic) | 8 | 2.5 | yes |
| WispLab | sample 04 | 13 | 2.6 | no |
| BandQuant | S04 (synthetic) | 35 | 43.0 | yes |
| BandQuant | S04 inverted | 35 | 42.5 | yes |
| BandQuant | sample 04 | 35 | 44.5 | yes |
| BandQuant | sample 04 inverted | 35 | 37.6 | yes |
