# Weak band under a strong one (Dec 11 2026)

> **Older numbers (Dec 11 2026).** Made with the blank correction the app no longer has; the ImageJ
> columns come from the removed macro `fiji_measure.ijm`, which took the strong neighbouring band in.
> The set is measured again by `benchmark/three_ways.py` (`under_open.csv`, `under_between.csv`); see `benchmark/sets/README.md`.

`python benchmark/make_under_strong.py OUT 4` makes 60 images: a weak band of known amount 10, 12 or 15 px under a strong one (strong amount 0.5 or 1, weak 1 to 40% of it), alone (`under_open*`) or with a third band the same distance below (`under_between*`).

Whole-image Detect Band boxes the strong row and the loading row only; it never boxes the weak row. The numbers here are from boxes placed on the known position of each weak band (65 x 10 px), measured with the app's own functions (`under.py`: lane profile with and without the blank correction, strips of version 1.0) and with ImageJ 1.54p on the same boxes (`benchmark/fiji_measure.ijm`). `under_tab.py` writes the `*_tables.csv`.

With a neighbour on both sides the strips have no free strip and give no value.
