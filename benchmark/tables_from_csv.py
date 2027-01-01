"""Write tables.md of a results folder of ``three_ways.py`` again from its CSV files,
without measuring anything (after a change of the scoring only).

    python benchmark/tables_from_csv.py benchmark/results/imagej_three_ways_v1.1.0
"""
import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from three_ways import tables  # noqa: E402

folder = Path(sys.argv[1])
read = lambda name: pd.read_csv(folder / f"{name}.csv") if (folder / f"{name}.csv").exists() else None  # noqa: E731
text = tables(read("syn"), read("under"), read("real"), read("added"), read("set_e"))
(folder / "tables.md").write_text(text, encoding="utf-8")
print(folder / "tables.md")
