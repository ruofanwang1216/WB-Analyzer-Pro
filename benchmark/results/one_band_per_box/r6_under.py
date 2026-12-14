"""Weak band under a strong one (benchmark/under), boxes given (bench/boxes_under.csv): now against way B.  Needs the study patch (run from the patched copy)."""
import sys, numpy as np, pandas as pd, logging
from PIL import Image
sys.path.insert(0, "/home/claude/work/repoB"); logging.disable(logging.CRITICAL)
from core import measure, band_clarity
from core.measure import measure_all_lanes_in_array, background_profile, robustness_boxes
B = pd.read_csv("bench/boxes_under.csv"); T = pd.read_csv("bench/under/truth.csv"); out = []
for img, g in B.groupby("image"):
    P = np.array(Image.open(f"bench/under/{img}")); size = (P.shape[1], P.shape[0]); g = g.sort_values(["row", "lane"])
    boxes = [(float(r.x), float(r.y), float(r.w), float(r.h)) for r in g.itertuples()]; noise = band_clarity.pixel_noise(band_clarity.to_gray(P))
    for name, inside in (("now", False), ("B", True)):
        sp = []
        for i, (box, r) in enumerate(zip(boxes, g.itertuples())):
            others = boxes[:i] + boxes[i + 1:]
            strips = [{"roi": dict(zip(("x", "y", "width", "height"), e["rect"])), "offset": e["offset"], "near": e["near"]} for e in background_profile(box, others, size)]
            sp.append({"x": box[0], "y": box[1], "width": box[2], "height": box[3], "lane": int(r.lane), "band": int(r.row), "background_profile": strips,
                       "profile": {"rect": box}, "robustness": [{"profile": {"rect": n}} for n in robustness_boxes(box, size)]})
        measure.set_baseline_reach(P, sp, noise=noise); measure.SUM_INSIDE_BOX = inside
        ms = measure_all_lanes_in_array(P, sp); measure.SUM_INSIDE_BOX = False
        for r, m in zip(g.itertuples(), ms): out.append((name, img[:-4], int(r.row), int(r.lane), r.y, r.h, m.get("Net IntDen")))
o = pd.DataFrame(out, columns=["rule", "image", "boxrow", "lane", "y", "h", "net"]); o.to_csv("r6_under_boxes.csv", index=False)
print(o.groupby(["rule", "boxrow"]).agg(y=("y", "median"), n=("net", "size")).to_string())
