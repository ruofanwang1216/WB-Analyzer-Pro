"""Make the box list imagej_three_ways.ijm reads, from WB Analyzer Pro's batch_bands.csv.

    python boxes_for_fiji.py batch_bands.csv boxes.csv

Every measured box becomes one line: image,row,lane,x,y,w,h (image = TIFF name).
Lanes are numbered left to right inside each row.
"""
import csv
import sys
from pathlib import Path

rows = list(csv.DictReader(open(sys.argv[1], newline="", encoding="utf-8-sig")))
by = {}
for r in rows:
    by.setdefault((r["Image"], int(r["Row"])), []).append(r)
with open(sys.argv[2], "w", newline="") as fh:
    w = csv.writer(fh)
    w.writerow(["image", "row", "lane", "x", "y", "w", "h"])
    for (im, row), rs in sorted(by.items()):
        rs.sort(key=lambda r: float(r["Box x"]))
        for lane, r in enumerate(rs, start=1):
            name = Path(im).stem + ".tif"
            w.writerow([name, row, lane] + [int(round(float(r[k]))) for k in ("Box x", "Box y", "Box width", "Box height")])
