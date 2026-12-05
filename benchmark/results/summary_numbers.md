# Benchmark numbers

Synthetic blots: 10 base images + noisy shifted copies _r1.._r4 of S01, S03, S04, S08 (26 images, 412 bands) were run in every tool. `band err` = mean |error| of each band relative to lane 1 of its row; `norm err` = |error| of (target/loading) relative to lane 1; `missing` = bands the tool gave no value for.

## Accuracy on the 26 synthetic images

| Tool | band err % | norm err median % | norm err mean % | norm err max % | missing of 412 |
|---|---|---|---|---|---|
| WB Analyzer Pro (net volume) | 1.9 | 0.6 | 3.0 | 41.0 | 0 |
| Fiji Gel-Analyzer style (straight baseline) | 7.4 | 1.2 | 12.5 | 280.9 | 0 |
| Fiji rolling ball 50 + RawIntDen | 12.6 | 2.2 | 24.0 | 341.1 | 0 |
| Fiji RawIntDen, no background | 76.4 | 49.5 | 141.1 | 1122.6 | 0 |
| WispLab (auto, dark background) | 2.5 | 0.4 | 5.4 | 40.6 | 67 |
| BandQuant (Guest Mode) | 269.8 | 205.3 | 531.5 | 3721.4 | 0 |

### Per image: norm err mean % (base images)

| Image | app | fiji_gel | fiji_rb | fiji_raw | wisplab | bandquant |
|---|---|---|---|---|---|---|
| S01_dilution_flat | 0.3 | 2.4 | 5.3 | 93.8 | 0.2 | 635.7 |
| S02_dilution_gradient | 0.9 | 4.2 | 4.7 | 169.6 | 2.0 | 632.5 |
| S03_dilution_uneven | 1.8 | 1.3 | 2.1 | 109.9 | 13.0 | 648.2 |
| S04_two_groups_fold2 | 0.2 | 0.1 | 0.3 | 6.4 | 0.1 | 34.1 |
| S05_unequal_loading | 0.3 | 0.3 | 0.3 | 8.5 | 0.3 | 30.4 |
| S06_smile_tilt | 0.4 | 2.5 | 5.0 | 93.9 | 0.2 | 633.0 |
| S07_saturated_top | 38.4 | 39.0 | 39.9 | 69.1 | 37.3 | 1362.7 |
| S08_low_signal | 5.3 | 40.5 | 99.1 | 331.6 | – | 577.6 |
| S09_fuzzy_wide | 0.9 | 7.4 | 5.7 | 291.3 | – | 601.4 |
| S10_close_rows | 0.6 | 2.7 | 5.3 | 93.9 | 0.2 | 635.4 |

## App and Fiji on all 50 synthetic images (every base image × 5)

| Tool | band err % | norm err median % | norm err mean % | norm err max % | missing of 760 |
|---|---|---|---|---|---|
| WB Analyzer Pro (net volume) | 2.8 | 0.5 | 4.2 | 41.2 | 0 |
| Fiji Gel-Analyzer style (straight baseline) | 6.2 | 1.3 | 10.1 | 280.9 | 0 |
| Fiji rolling ball 50 + RawIntDen | 9.2 | 2.1 | 16.5 | 341.1 | 0 |
| Fiji RawIntDen, no background | 78.4 | 49.4 | 131.1 | 1122.6 | 0 |

## Spread across noisy copies (CV % of target/loading vs lane 1, base + _r1.._r4)

| Tool | S01 | S03 | S04 | S08 | mean |
|---|---|---|---|---|---|
| WB Analyzer Pro (net volume) | 0.5 | 1.0 | 0.2 | 7.7 | 2.3 |
| Fiji Gel-Analyzer style (straight baseline) | 0.9 | 0.8 | 0.3 | 10.3 | 3.1 |
| Fiji rolling ball 50 + RawIntDen | 0.5 | 0.6 | 0.2 | 2.3 | 0.9 |
| Fiji RawIntDen, no background | 0.1 | 2.4 | 0.4 | 0.4 | 0.8 |
| WispLab (auto, dark background) | 0.3 | 0.2 | 0.3 | – | 0.3 |
| BandQuant (Guest Mode) | 0.3 | 0.8 | 0.4 | 0.1 | 0.4 |

## Same image three times (S04, unchanged)

- WispLab: identical values in all three runs (12 bands)
- BandQuant: identical values in all three runs (12 bands)
- WB Analyzer Pro and Fiji: deterministic (the .scn and raw-TIFF batches gave identical boxes and numbers; Fiji RawIntDen equals the app's raw volume on all 234 real boxes).

## Real samples (24 raw TIFFs)

| Tool | images with ≥1 band | bands measured | note |
|---|---|---|---|
| WB Analyzer Pro (net volume) | 21 | 234 |  |
| Fiji Gel-Analyzer style (straight baseline) | 21 | 234 | boxes = the app's boxes |
| Fiji rolling ball 50 + RawIntDen | 21 | 234 | boxes = the app's boxes |
| Fiji RawIntDen, no background | 21 | 234 | boxes = the app's boxes |
| WispLab (auto, dark background) | 6 | 20 |  |
| BandQuant (Guest Mode) | 21 | 234 | rows = the app's rows (cropped); AI boxes or hand-drawn at the app's boxes |
- fiji_gel vs app, lane/lane-1 ratios on the same boxes: median difference 7.0%, 90th percentile 39.5% (167 lanes)
- fiji_rb vs app, lane/lane-1 ratios on the same boxes: median difference 5.9%, 90th percentile 42.3% (169 lanes)
