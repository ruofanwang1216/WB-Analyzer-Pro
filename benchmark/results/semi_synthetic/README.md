# Semi-synthetic truth (Dec 11 2026)

> **Older numbers (Dec 11 2026).** Made with the blank correction the app no longer has; the ImageJ
> columns come from the removed macro `fiji_measure.ijm`, which took the strong neighbouring band in.
> The set is measured again by `benchmark/three_ways.py` (`set_e.csv`, with `--set-e`); see `benchmark/sets/README.md`.

Bands of known amount added on band-free membrane of 10 real blots of different noise (not in the repository): rows of eight bands, a 2-fold series from a peak of 64 times the pixel noise down to 0.5 times, up to 16 places per blot, 1,152 bands. Boxes are placed on the added bands and measured with the app's own functions (`semi.py`) and with ImageJ 1.54p on the same boxes.

- `semi.csv`: every band (true amount, lane profile before and after the blank correction, blank median and limit, strips).
- `setE_tables.csv`: error per 2-fold step for every method.
- `point1_options.csv`, `point1_signed_error.png` (`point1.py`): signed error against the true amount for the ways to correct for the blank; `fixtop.py` measures blank boxes with the top row fixed.
- `synthetic_signed.csv`: the same for the made-up blots of `make_synthetic.py`.
