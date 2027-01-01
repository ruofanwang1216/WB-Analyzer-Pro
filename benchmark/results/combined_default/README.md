# Combined default: tables only (Dec 11 2026)

Not in the app. Every box is measured with the strips of version 1.0 and with the lane profile (`combined.py`, the app's own functions), then one value is taken by a rule (`combined_tab.py` writes `combined_tables.csv`):

- **R1**: strips where both strips are free and agree and the lane profile ends in a valley on both sides and holds one band; the lane profile elsewhere.
- **R2**: strips wherever at least one strip is free; the lane profile only where there is none.
- **R3**: per band row. q = (background level of the strips - mean baseline level of the lane profile) / pixel noise of the image. The row is measured on the lane profile when q > 1 in a quarter of its boxes or more, or when a box has no free strip; with the strips otherwise. The two numbers (1 and a quarter) were set after looking at the MAP3K2me2 9 s blot and are not validated on other blots.

Sets: the 234 boxes of the 24 real samples (`real.csv`), set E (`setE.csv`), weak band under a strong one (`under.csv`), MAP3K2me2 9 s (`me2.csv`, with the ImageJ Gel Analyzer areas of Dec 10), blank boxes of the 24 samples (`blank.csv`).
