## Made-up blots (10 blots, 152 bands)

`band err`: each band against lane 1 of its row; `norm err`: target / loading against lane 1; `amount`: the value itself against the true amount (median, signed).

| Way | band err % | norm err median % | norm err mean % | norm err max % | amount % | missing of 152 |
|---|---|---|---|---|---|---|
| app | 2.3 | 0.4 | 3.9 | 40.8 | -1.1 | 0 |
| gel_dips | 2.4 | 0.5 | 4.2 | 41.0 | -0.7 | 0 |
| box_minus_bg | 5.1 | 0.6 | 8.7 | 96.9 | -0.9 | 0 |
| rb50 | 8.9 | 2.1 | 16.8 | 332.4 | -0.2 | 0 |
| iocbio_default | 9.8 | 3.1 | 17.6 | 147.9 | 0.7 | 0 |
| iocbio_ball500 | 9.8 | 3.1 | 17.6 | 147.9 | 0.7 | 0 |
| iocbio_dips | 3.2 | 0.7 | 5.4 | 41.0 | -0.8 | 0 |
| imagelab_low | 7.7 | 2.2 | 9.2 | 49.4 | -2.7 | 10 |
| imagelab_high | 11.0 | 1.3 | 14.1 | 149.0 | -2.2 | 1 |

## A weak band 10, 12 or 15 pixels under a strong one (12 blots, 96 weak bands)

`alone`: nothing below the weak band; `between`: a third band the same distance below it.

### Signed error % of the weak band, median

| case | distance px | app | gel_dips | box_minus_bg | rb50 | iocbio_default | iocbio_ball500 | iocbio_dips | imagelab_low | imagelab_high |
|---|---|---|---|---|---|---|---|---|---|---|
| alone | 10 | -1.0 | -49.0 | 20.0 | 28.0 | 14.0 | 14.0 | -44.0 | -11.0 | -19.0 |
| alone | 12 | -23.0 | -22.0 | -2.0 | 6.0 | 0.0 | 0.0 | -17.0 | -7.0 | -4.0 |
| alone | 15 | -6.0 | -4.0 | -3.0 | 4.0 | -0.0 | -0.0 | -3.0 | -2.0 | -2.0 |
| between | 10 | -24.0 | -53.0 | 22.0 | 29.0 | 17.0 | 17.0 | -46.0 | -9.0 | -18.0 |
| between | 12 | -24.0 | -23.0 | -2.0 | 5.0 | 0.0 | 0.0 | -18.0 | -6.0 | -7.0 |
| between | 15 | -6.0 | -5.0 | -5.0 | 4.0 | -0.0 | -0.0 | -4.0 | -3.0 | -2.0 |

### Absolute error % of the weak band, median

| case | distance px | app | gel_dips | box_minus_bg | rb50 | iocbio_default | iocbio_ball500 | iocbio_dips | imagelab_low | imagelab_high |
|---|---|---|---|---|---|---|---|---|---|---|
| alone | 10 | 40.0 | 49.0 | 20.0 | 28.0 | 14.0 | 14.0 | 44.0 | 11.0 | 19.0 |
| alone | 12 | 23.0 | 22.0 | 2.0 | 6.0 | 2.0 | 2.0 | 17.0 | 7.0 | 4.0 |
| alone | 15 | 6.0 | 4.0 | 3.0 | 4.0 | 2.0 | 2.0 | 3.0 | 2.0 | 2.0 |
| between | 10 | 32.0 | 53.0 | 22.0 | 29.0 | 17.0 | 17.0 | 46.0 | 9.0 | 18.0 |
| between | 12 | 24.0 | 23.0 | 2.0 | 5.0 | 2.0 | 2.0 | 18.0 | 6.0 | 7.0 |
| between | 15 | 6.0 | 5.0 | 5.0 | 4.0 | 2.0 | 2.0 | 4.0 | 3.0 | 2.0 |

### norm err % (weak / loading against lane 1), median

| case | distance px | app | gel_dips | box_minus_bg | rb50 | iocbio_default | iocbio_ball500 | iocbio_dips | imagelab_low | imagelab_high |
|---|---|---|---|---|---|---|---|---|---|---|
| alone | 10 | 86.4 | 24.6 | 21.5 | 28.3 | 16.0 | 16.0 | 20.2 | 7.9 | 13.2 |
| alone | 12 | 9.5 | 9.1 | 1.2 | 7.4 | 2.8 | 2.8 | 6.9 | 2.4 | 1.9 |
| alone | 15 | 1.3 | 1.3 | 0.7 | 6.4 | 2.4 | 2.4 | 0.4 | 0.8 | 0.8 |
| between | 10 | 37.8 | 31.5 | 21.3 | 24.9 | 16.8 | 16.8 | 27.3 | 1.7 | 8.8 |
| between | 12 | 11.4 | 11.9 | 1.5 | 7.6 | 3.0 | 3.0 | 9.8 | 2.4 | 2.9 |
| between | 15 | 1.3 | 2.4 | 2.0 | 6.4 | 2.7 | 2.7 | 1.6 | 0.3 | 1.2 |

### Bands with no value

| Way | weak bands, of 96 | all bands, of 192 |
|---|---|---|
| app | 0 | 0 |
| gel_dips | 0 | 0 |
| box_minus_bg | 0 | 0 |
| rb50 | 0 | 0 |
| iocbio_default | 0 | 0 |
| iocbio_ball500 | 0 | 0 |
| iocbio_dips | 0 | 0 |
| imagelab_low | 48 | 48 |
| imagelab_high | 16 | 16 |

## Set E, bands of known amount added on real blots (10 rows of eight, 80 bands)

Each step is half the amount of the one before; `peak / noise` is the height of the band over the pixel noise of the bare membrane (median).

### Signed error %, median

| step | peak / noise | app | gel_dips | box_minus_bg | rb50 | iocbio_default | iocbio_ball500 | iocbio_dips | imagelab_low | imagelab_high |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 64.0 | 0.4 | -0.0 | 0.9 | 4.3 | 3.2 | 3.2 | 0.4 | 5.0 | 5.0 |
| 1 | 32.0 | 0.6 | -0.2 | 2.0 | 8.0 | 7.6 | 7.6 | 0.4 | 12.0 | 14.6 |
| 2 | 16.0 | 1.2 | -0.9 | 6.2 | 16.5 | 18.3 | 18.3 | 0.5 | 25.7 | 26.9 |
| 3 | 8.0 | 2.7 | -1.1 | 10.5 | 31.8 | 26.2 | 26.2 | 1.9 | 30.8 | 27.2 |
| 4 | 4.0 | 9.4 | -2.8 | 18.6 | 68.5 | 47.6 | 47.6 | -1.7 | 118.0 | 90.7 |
| 5 | 2.0 | 21.6 | 4.6 | 36.0 | 159.7 | 112.6 | 112.6 | -1.0 | – | 146.8 |
| 6 | 1.0 | 36.6 | 1.9 | 77.6 | 325.6 | 267.3 | 267.3 | -7.0 | – | 822.6 |
| 7 | 0.5 | 82.2 | 28.9 | 150.0 | 569.8 | 525.4 | 525.4 | -26.4 | – | 798.4 |

### Absolute error %, median

| step | peak / noise | app | gel_dips | box_minus_bg | rb50 | iocbio_default | iocbio_ball500 | iocbio_dips | imagelab_low | imagelab_high |
|---|---|---|---|---|---|---|---|---|---|---|
| 0 | 64.0 | 0.8 | 0.8 | 1.0 | 4.3 | 3.2 | 3.2 | 1.3 | 5.0 | 5.0 |
| 1 | 32.0 | 1.2 | 1.4 | 2.7 | 8.0 | 7.6 | 7.6 | 1.4 | 12.0 | 14.6 |
| 2 | 16.0 | 1.8 | 3.6 | 6.2 | 16.5 | 18.3 | 18.3 | 2.6 | 25.7 | 26.9 |
| 3 | 8.0 | 4.1 | 3.2 | 10.5 | 31.8 | 26.2 | 26.2 | 3.9 | 30.8 | 27.2 |
| 4 | 4.0 | 9.8 | 5.5 | 18.6 | 68.5 | 47.6 | 47.6 | 8.8 | 118.0 | 90.7 |
| 5 | 2.0 | 21.6 | 10.5 | 36.0 | 159.7 | 112.6 | 112.6 | 27.9 | – | 146.8 |
| 6 | 1.0 | 36.6 | 28.9 | 87.2 | 325.6 | 267.3 | 267.3 | 23.6 | – | 822.6 |
| 7 | 0.5 | 82.2 | 64.2 | 150.0 | 569.8 | 525.4 | 525.4 | 69.7 | – | 798.4 |

### Each band against the strongest of its row: absolute error %, median

| step | true ratio | app | gel_dips | box_minus_bg | rb50 | iocbio_default | iocbio_ball500 | iocbio_dips | imagelab_low | imagelab_high |
|---|---|---|---|---|---|---|---|---|---|---|
| 1 | 1/2 | 0.7 | 1.1 | 0.9 | 3.6 | 3.2 | 3.2 | 1.4 | 6.5 | 6.7 |
| 2 | 1/4 | 1.4 | 2.8 | 4.7 | 11.8 | 13.5 | 13.5 | 2.5 | 15.8 | 18.4 |
| 3 | 1/8 | 3.1 | 3.7 | 9.6 | 26.4 | 23.5 | 23.5 | 3.1 | 23.9 | 19.5 |
| 4 | 1/16 | 9.2 | 5.6 | 17.4 | 62.3 | 43.6 | 43.6 | 9.2 | 106.4 | 81.1 |
| 5 | 1/32 | 21.4 | 11.1 | 33.9 | 150.8 | 104.5 | 104.5 | 29.5 | – | 125.4 |
| 6 | 1/64 | 35.8 | 29.1 | 84.6 | 311.1 | 253.3 | 253.3 | 22.7 | – | 712.7 |
| 7 | 1/128 | 81.0 | 65.9 | 147.6 | 548.3 | 501.6 | 501.5 | 69.3 | – | 757.5 |

### Bands with no value

| Way | of 80 |
|---|---|
| app | 0 |
| gel_dips | 0 |
| box_minus_bg | 0 |
| rb50 | 0 |
| iocbio_default | 0 |
| iocbio_ball500 | 0 |
| iocbio_dips | 0 |
| imagelab_low | 39 |
| imagelab_high | 20 |

