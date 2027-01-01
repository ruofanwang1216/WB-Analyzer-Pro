## Made-up blots with known amounts (50 blots, 760 bands)

Boxes: the app's own (Detect Band), the same for every way. `band err`: each band against lane 1 of its row; `norm err`: target / loading against lane 1; `amount`: the value itself against the true amount (median, signed; not for the 8-bit recipe, whose scale is another).

| Way | band err % | norm err median % | norm err mean % | norm err max % | amount % | missing of 760 |
|---|---|---|---|---|---|---|
| WB Analyzer Pro (baseline on the lane profile) | 2.5 | 0.4 | 4.4 | 66.7 | -1.1 | 0 |
| ImageJ, Analyze > Gels, baseline by hand from dip to dip | 2.6 | 0.5 | 4.5 | 41.2 | -0.7 | 0 |
| ImageJ, rolling ball 50, then the box | 8.9 | 2.3 | 16.7 | 349.2 | -0.2 | 0 |
| ImageJ, 8-bit, rolling ball 50, then the box | 7.7 | 1.4 | 14.6 | 328.7 | – | 0 |
| ImageJ, box minus an equal box on empty membrane | 5.3 | 0.7 | 9.0 | 115.5 | -0.9 | 0 |
| ImageJ, the box with no background taken off | 78.6 | 49.5 | 132.7 | 1121.7 | 32.6 | 0 |

### Per blot: norm err mean % (the 10 blots without their copies)

| Blot | app | gel_dips | rb50 | rb50_8bit | box_minus_bg | rawintden |
|---|---|---|---|---|---|---|
| S01_dilution_flat | 0.6 | 0.5 | 5.3 | 3.4 | 0.2 | 93.8 |
| S02_dilution_gradient | 0.8 | 1.2 | 5.8 | 4.1 | 7.4 | 191.8 |
| S03_dilution_uneven | 0.4 | 1.3 | 2.4 | 1.9 | 14.4 | 117.8 |
| S04_two_groups_fold2 | 0.2 | 0.2 | 0.3 | 0.2 | 0.1 | 6.4 |
| S05_unequal_loading | 0.3 | 0.3 | 0.6 | 0.4 | 0.7 | 8.9 |
| S06_smile_tilt | 0.5 | 0.4 | 5.0 | 2.2 | 0.2 | 93.9 |
| S07_saturated_top | 38.2 | 38.1 | 39.9 | 39.3 | 38.4 | 69.1 |
| S08_low_signal | 4.3 | 6.3 | 100.1 | 91.4 | 1.5 | 327.1 |
| S09_fuzzy_wide | 2.5 | 1.1 | 5.2 | 4.5 | 30.4 | 281.6 |
| S10_close_rows | 0.6 | 0.7 | 5.3 | 2.6 | 0.2 | 93.9 |

### Spread over a blot and its four noisy copies (CV % of target / loading against lane 1)

| Way | S01 | S03 | S04 | S08 |
|---|---|---|---|---|
| WB Analyzer Pro (baseline on the lane profile) | 0.4 | 0.6 | 0.2 | 7.0 |
| ImageJ, Analyze > Gels, baseline by hand from dip to dip | 0.4 | 1.1 | 0.1 | 8.5 |
| ImageJ, rolling ball 50, then the box | 0.5 | 0.7 | 0.2 | 2.9 |
| ImageJ, 8-bit, rolling ball 50, then the box | 1.1 | 0.7 | 0.1 | 3.3 |
| ImageJ, box minus an equal box on empty membrane | 0.3 | 1.8 | 0.1 | 3.5 |
| ImageJ, the box with no background taken off | 0.1 | 2.3 | 0.4 | 1.6 |

## A weak band 10, 12 or 15 pixels under a strong one (60 blots, 480 weak bands)

Boxes on the known place of each weak band (65 x 10 pixels) and of each loading band (65 x 20), the same for every way. `alone`: nothing below the weak band; `between`: a third band the same distance below it.

Check of the ImageJ baseline (`gel_dips`): in all 480 weak bands the line begins at the dip between the two bands, 5 to 10 pixels below the centre of the strong band; the strong band is in none of them. The run stops if it is.

### Signed error % of the weak band, median

| case | distance px | app | gel_dips | rb50 | box_minus_bg |
|---|---|---|---|---|---|
| alone | 10 | 18.0 | -51.0 | 25.0 | 18.0 |
| alone | 12 | -23.0 | -22.0 | 6.0 | -2.0 |
| alone | 15 | -6.0 | -4.0 | 4.0 | -3.0 |
| between | 10 | -32.0 | -54.0 | 21.0 | 15.0 |
| between | 12 | -25.0 | -24.0 | 5.0 | -1.0 |
| between | 15 | -6.0 | -5.0 | 4.0 | -5.0 |

### Absolute error % of the weak band, median

| case | distance px | app | gel_dips | rb50 | box_minus_bg |
|---|---|---|---|---|---|
| alone | 10 | 38.0 | 51.0 | 25.0 | 18.0 |
| alone | 12 | 23.0 | 22.0 | 6.0 | 2.0 |
| alone | 15 | 6.0 | 4.0 | 4.0 | 3.0 |
| between | 10 | 38.0 | 54.0 | 21.0 | 15.0 |
| between | 12 | 25.0 | 24.0 | 5.0 | 2.0 |
| between | 15 | 6.0 | 5.0 | 4.0 | 5.0 |

### Absolute error %, median, by how strong the weak band is against the strong one

| weak band, % of the strong one | app | gel_dips | rb50 | box_minus_bg |
|---|---|---|---|---|
| 1-2.5 | 34.0 | 36.0 | 43.0 | 10.0 |
| 3-5 | 25.0 | 28.0 | 17.0 | 5.0 |
| 6-10 | 22.0 | 23.0 | 8.0 | 3.0 |
| 14-20 | 18.0 | 18.0 | 2.0 | 3.0 |
| 30-40 | 15.0 | 14.0 | 1.0 | 3.0 |

### norm err % (weak / loading against lane 1), median

| case | distance px | app | gel_dips | rb50 | rb50_8bit | box_minus_bg |
|---|---|---|---|---|---|---|
| alone | 10 | 85.9 | 28.5 | 26.8 | 19.3 | 19.9 |
| alone | 12 | 10.1 | 10.3 | 7.2 | 2.3 | 1.0 |
| alone | 15 | 1.3 | 1.3 | 6.5 | 2.8 | 0.8 |
| between | 10 | 29.9 | 32.1 | 22.9 | 11.6 | 17.6 |
| between | 12 | 11.6 | 12.0 | 7.5 | 2.4 | 1.6 |
| between | 15 | 1.7 | 2.0 | 6.1 | 1.8 | 2.1 |

## The raw scans (21 scans with boxes, 234 boxes)

No true amounts here: how far each way in ImageJ is from the app on the app's own boxes, as the ratio of each lane to lane 1 of its row.

| Way | lanes | median difference % | 90th percentile % |
|---|---|---|---|
| ImageJ, Analyze > Gels, baseline by hand from dip to dip | 172 | 7.5 | 29.0 |
| ImageJ, rolling ball 50, then the box | 174 | 5.9 | 46.8 |
| ImageJ, 8-bit, rolling ball 50, then the box | 174 | 5.5 | 44.6 |
| ImageJ, box minus an equal box on empty membrane | 174 | 4.0 | 26.3 |
| ImageJ, the box with no background taken off | 174 | 11.1 | 80.6 |

## Bands of known amount added on real membrane (21 scans, 54 rows of eight, 432 bands)

Boxes on the added bands, the same for every way. Each step is half the amount of the one before; `peak / noise` is the height of the band over the pixel noise of the bare membrane (median over the scans).

### Signed error %, median

| step | peak / noise | app | gel_dips | rb50 | box_minus_bg |
|---|---|---|---|---|---|
| 0 | 40.2 | 0.4 | 0.3 | 6.0 | 0.6 |
| 1 | 20.1 | 0.8 | 0.2 | 11.0 | 1.7 |
| 2 | 10.0 | 1.4 | -1.1 | 22.0 | 2.5 |
| 3 | 5.0 | 2.0 | -1.9 | 45.6 | 6.9 |
| 4 | 2.5 | 6.3 | -2.3 | 91.7 | 12.5 |
| 5 | 1.3 | 11.0 | -4.7 | 199.1 | 32.3 |
| 6 | 0.6 | 29.1 | -8.4 | 430.0 | 63.1 |
| 7 | 0.3 | 84.3 | -25.5 | 810.0 | 111.5 |

### Absolute error %, median

| step | peak / noise | app | gel_dips | rb50 | box_minus_bg |
|---|---|---|---|---|---|
| 0 | 40.2 | 0.6 | 0.5 | 6.0 | 1.0 |
| 1 | 20.1 | 1.6 | 1.2 | 11.0 | 2.1 |
| 2 | 10.0 | 2.0 | 2.6 | 22.0 | 4.6 |
| 3 | 5.0 | 4.5 | 4.9 | 45.6 | 10.0 |
| 4 | 2.5 | 7.4 | 8.8 | 91.7 | 18.1 |
| 5 | 1.3 | 14.6 | 14.0 | 199.1 | 38.1 |
| 6 | 0.6 | 33.2 | 32.1 | 430.0 | 75.1 |
| 7 | 0.3 | 84.3 | 62.1 | 810.0 | 135.4 |

### Each band against the strongest of its row: absolute error %, median

| step | true ratio | app | gel_dips | rb50 | rb50_8bit | box_minus_bg |
|---|---|---|---|---|---|---|
| 1 | 1/2 | 1.2 | 0.8 | 5.2 | 4.5 | 1.3 |
| 2 | 1/4 | 1.6 | 2.0 | 13.3 | 13.2 | 3.4 |
| 3 | 1/8 | 4.0 | 4.2 | 35.7 | 34.2 | 8.9 |
| 4 | 1/16 | 7.3 | 9.0 | 79.0 | 73.3 | 17.2 |
| 5 | 1/32 | 14.1 | 13.5 | 170.8 | 153.0 | 33.5 |
| 6 | 1/64 | 30.1 | 29.6 | 381.6 | 354.7 | 65.3 |
| 7 | 1/128 | 70.4 | 55.1 | 734.5 | 665.3 | 121.6 |

## Set E: bands of known amount added on 10 real blots of different noise (10 scans, 144 rows of eight, 1152 bands)

Boxes on the added bands, the same for every way. Each step is half the amount of the one before; `peak / noise` is the height of the band over the pixel noise of the bare membrane (median over the scans).

### Signed error %, median

| step | peak / noise | app | gel_dips | rb50 | box_minus_bg |
|---|---|---|---|---|---|
| 0 | 64.0 | 0.3 | 0.2 | 4.1 | 0.6 |
| 1 | 32.0 | 0.6 | -0.2 | 8.5 | 1.4 |
| 2 | 16.0 | 1.6 | -0.7 | 17.3 | 3.6 |
| 3 | 8.0 | 2.7 | -1.3 | 35.2 | 5.7 |
| 4 | 4.0 | 5.1 | -2.3 | 72.9 | 12.5 |
| 5 | 2.0 | 10.2 | -5.8 | 152.5 | 23.5 |
| 6 | 1.0 | 22.5 | -9.8 | 306.8 | 53.1 |
| 7 | 0.5 | 58.0 | -29.9 | 602.3 | 104.4 |

### Absolute error %, median

| step | peak / noise | app | gel_dips | rb50 | box_minus_bg |
|---|---|---|---|---|---|
| 0 | 64.0 | 0.5 | 0.5 | 4.1 | 0.8 |
| 1 | 32.0 | 1.0 | 1.0 | 8.5 | 1.8 |
| 2 | 16.0 | 2.0 | 2.2 | 17.3 | 4.1 |
| 3 | 8.0 | 3.8 | 4.1 | 35.2 | 7.3 |
| 4 | 4.0 | 6.9 | 6.9 | 72.9 | 15.4 |
| 5 | 2.0 | 12.9 | 13.6 | 152.5 | 30.3 |
| 6 | 1.0 | 25.9 | 28.9 | 306.8 | 65.7 |
| 7 | 0.5 | 58.0 | 45.1 | 602.3 | 116.4 |

### Each band against the strongest of its row: absolute error %, median

| step | true ratio | app | gel_dips | rb50 | rb50_8bit | box_minus_bg |
|---|---|---|---|---|---|---|
| 1 | 1/2 | 0.8 | 1.1 | 4.1 | 3.7 | 1.1 |
| 2 | 1/4 | 1.6 | 2.2 | 12.8 | 11.7 | 3.5 |
| 3 | 1/8 | 3.3 | 4.3 | 29.6 | 27.5 | 6.7 |
| 4 | 1/16 | 6.5 | 6.9 | 66.9 | 61.8 | 14.6 |
| 5 | 1/32 | 12.7 | 13.6 | 143.0 | 125.7 | 29.1 |
| 6 | 1/64 | 26.0 | 29.4 | 293.0 | 259.9 | 64.1 |
| 7 | 1/128 | 57.8 | 44.9 | 576.4 | 548.3 | 113.8 |

