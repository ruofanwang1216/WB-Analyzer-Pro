"""Turn WB Analyzer Pro batch_bands.csv into the score.py format.

    python app_to_tool_csv.py batch_bands.csv out.csv [column]

Row 1 (top) = Target, row 2 = Loading; lanes numbered left to right.
column: which measurement (default "Band intensity (net volume)").
"""
import csv
import sys
from pathlib import Path

src, dst = sys.argv[1], sys.argv[2]
col = sys.argv[3] if len(sys.argv) > 3 else "Band intensity (net volume)"
rows = list(csv.DictReader(open(src, newline="", encoding="utf-8-sig")))
by = {}
for r in rows:
    key = (Path(r["Image"]).stem, int(r["Row"]))
    by.setdefault(key, []).append(r)
with open(dst, "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["image", "row", "lane", "value", "low", "high"])
    for (im, row), rs in sorted(by.items()):
        if row > 2:
            continue
        rs.sort(key=lambda r: float(r["Box x"]))
        for lane, r in enumerate(rs, start=1):
            w.writerow([im, "Target" if row == 1 else "Loading", lane, r[col],
                        r.get("Band intensity low", ""), r.get("Band intensity high", "")])
