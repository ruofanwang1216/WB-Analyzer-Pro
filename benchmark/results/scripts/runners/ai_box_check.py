"""Where did BandQuant's boxes sit?  Reads the screenshot taken right before Extract Data
(shots/<tag>__<image>_row<r>_ai.png for AI Auto Box, _manual.png for hand-drawn boxes), finds the green boxes, maps them to image pixels and compares them,
left to right, with the app's boxes for that row.

    python ai_box_check.py BANDQUANT_DIR BOXES_CSV TAG IMAGE_DIR OUT_CSV

Display geometry (checked on dark strips): the strip is drawn 640 px wide (x 518..1157), centred at y 322.5.
"""
import csv, sys
from collections import defaultdict
from pathlib import Path
import numpy as np
from PIL import Image

bq, boxes_csv, tag, imgdir, out = Path(sys.argv[1]), sys.argv[2], sys.argv[3], Path(sys.argv[4]), sys.argv[5]
boxes = defaultdict(lambda: defaultdict(list))
for r in csv.DictReader(open(boxes_csv)):
    boxes[Path(r["image"]).stem][int(r["row"])].append(tuple(int(r[k]) for k in "xywh"))
X0, DW, YC = 518, 640, 322.5
rows = [r for r in csv.DictReader(open(bq / f"{tag}_long.csv")) if r["method"] == "AI Auto Box" or r["method"].startswith("manual")]
seen = {}
for r in rows:
    seen.setdefault((r["image"], int(r["row"])), (int(r["crop_y0"]), int(r["crop_y1"]), "ai" if r["method"] == "AI Auto Box" else "manual"))
res = []
for (im, row), (y0, y1, src) in sorted(seen.items()):
    W = Image.open(next(imgdir.glob(im + ".tif"))).size[0]
    s = DW / W; top = YC - (y1 - y0) * s / 2
    a = np.asarray(Image.open(bq / "shots" / f"{tag}__{im}_row{row}_{src}.png").convert("RGB")).astype(int)
    g = (a[:, :, 1] > 150) & (a[:, :, 0] < 130) & (a[:, :, 2] < 130)
    g[:, :X0 - 4] = False; g[:, X0 + DW + 4:] = False; g[:120] = False; g[560:] = False
    cols = g.any(axis=0)
    runs, start = [], None
    for x in range(len(cols) + 1):
        on = x < len(cols) and cols[x]
        if on and start is None: start = x
        if not on and start is not None:
            if x - start > 3: runs.append((start, x - 1))
            start = None
    ai = []
    for xa, xb in runs:
        ys = np.where(g[:, xa:xb + 1].any(axis=1))[0]
        ai.append(((xa - X0) / s, y0 + (ys.min() - top) / s, (xb - xa) / s, (ys.max() - ys.min()) / s))
    app = sorted(boxes[im][row])
    for lane, (b, c) in enumerate(zip(app, ai), start=1):
        ix = max(0, min(b[0] + b[2], c[0] + c[2]) - max(b[0], c[0]))
        iy = max(0, min(b[1] + b[3], c[1] + c[3]) - max(b[1], c[1]))
        cov = ix * iy / (b[2] * b[3])
        dx = (c[0] + c[2] / 2) - (b[0] + b[2] / 2); dy = (c[1] + c[3] / 2) - (b[1] + b[3] / 2)
        res.append([im, row, lane, src, len(app), len(ai), round(dx, 1), round(dy, 1), round(cov, 2),
                    "ok" if cov >= 0.5 and abs(dx) < b[2] / 3 else "misaligned"])
    if len(ai) != len(app):
        res.append([im, row, "", src, len(app), len(ai), "", "", "", "box count found in screenshot != app lanes"])
with open(out, "w", newline="") as f:
    w = csv.writer(f); w.writerow(["image", "row", "lane", "box_source", "app_lanes", "boxes_found", "dx_px", "dy_px",
                                   "app_box_covered", "verdict"]); w.writerows(res)
from collections import Counter
print(Counter((r[3], r[-1]) for r in res))
