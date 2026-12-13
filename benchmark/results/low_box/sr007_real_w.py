"""SR-007 on the 24 samples (the app's own boxes) and MAP3K2me2 9 s: what each direction does.  The app is not changed.
Direction 1: the baseline may reach further (never into another box; only where no stronger band is near).
Direction 2: taller boxes (4 px added above and below, never into another box), reach as now."""
import sys, glob, pickle, csv, numpy as np, logging
sys.path.insert(0, "/home/claude/WB-Analyzer-Pro"); logging.disable(logging.CRITICAL)
sys.path.insert(0,"tools")
import math
from sr007_width import band_width, row_width
from core import measure, band_clarity
ORIG = measure.profile_reach
LONG = {"now": lambda h, w: ORIG(h), "half + 8 rows": lambda h, w: ORIG(h) + 8,
        "half + 1.5 widths": lambda h, w: ORIG(h) + math.ceil(1.5 * w), "half + 2 widths": lambda h, w: ORIG(h) + math.ceil(2 * w),
        "3 widths from the middle": lambda h, w: max(ORIG(h), math.ceil(3 * w - h / 2)), "3.5 widths from the middle": lambda h, w: max(ORIG(h), math.ceil(3.5 * w - h / 2)),
        "4 widths from the middle": lambda h, w: max(ORIG(h), math.ceil(4 * w - h / 2))}
def gap(box, others):
    x, y, w, h = box; g = 10 ** 6
    for ox, oy, ow, oh in others:
        if ox < x + w and x < ox + ow:
            if oy + oh <= y: g = min(g, y - (oy + oh))
            elif oy >= y + h: g = min(g, oy - (y + h))
            else: g = 0
    return g
def one(raw, rect, tc, limited, reach):
    measure.profile_reach = lambda h, r=reach: int(r)
    size = (348, 260) if tc is not None else (raw.shape[1], raw.shape[0])
    try:
        b = measure.profile_background(raw, {"rect": rect, "to_canvas": tc, "limited": limited})
        vals = [b["net"]]
        for nb in measure.robustness_boxes(rect, size):
            m = measure.profile_background(raw, {"rect": nb, "to_canvas": tc, "limited": limited})
            if m["net"] is not None: vals.append(m["net"])
    finally: measure.profile_reach = ORIG
    n = b["net"]; rng = (max(vals) - min(vals)) / 2 / n * 100 if n and n > 0 else np.nan
    return n, rng, b["source"], b["rows"]
rows = []
for f in sorted(glob.glob("base_profile/pixels/*.rois.pkl")) + ["me2/me2_rois.pkl"]:
    d = pickle.load(open(f, "rb")); rois = [r for r in d["rois"] if "profile" in r]
    if not rois: continue
    raw = d["raw"]; me2 = "me2" in f; shown = np.load("me2/me2_pres.npy") if me2 else raw
    noise = float(band_clarity.pixel_noise(np.asarray(shown, float))); boxes = [tuple(r["profile"]["rect"]) for r in rois]; lod = d.get("lod", True)
    widths = {}
    for r in rois: widths.setdefault(r["band"], []).append(band_width(raw, r["profile"], light_on_dark=lod))
    widths = {k: row_width(v) for k, v in widths.items()}
    for i, r in enumerate(rois):
        wr_ = widths[r["band"]]
        sp = r["profile"]; box = boxes[i]; others = boxes[:i] + boxes[i + 1:]; x, y, w, h = box; tc = sp.get("to_canvas"); lim = bool(sp.get("limited"))
        if not lod: continue
        near = measure.stronger_band_nearby(raw, sp, noise=noise); g = gap(box, others); now = ORIG(h)
        rec = dict(image="me2" if me2 else f.split("/")[-1][:2], row=r["band"], lane=r["lane"], h=h, near=near, gap=g, width=wr_, image_w=raw.shape[1])
        grow = int(min(4, g // 2)); tall = (x, y - grow, w, h + 2 * grow); tall2 = (x, y - 4, w, h + 8)
        for name, fn in LONG.items():
            reach = now if (near or not wr_) else max(now, min(fn(h, wr_), g))
            n, rng, src, br = one(raw, box, tc, lim, reach); rec[f"net|{name}"] = n; rec[f"rng|{name}"] = rng; rec[f"src|{name}"] = src
            reach_t = ORIG(h + 8) if (near or not wr_) else max(ORIG(h + 8), min(fn(h + 8, wr_), max(g - 4, 0)))
            rec[f"tall8|{name}"] = one(raw, tall2, tc, lim, reach_t)[0]
        n, rng, src, br = one(raw, tall, tc, lim, ORIG(h + 2 * grow)); rec["net|taller box"] = n; rec["rng|taller box"] = rng
        rec["tall8|taller box"] = one(raw, (tall[0], tall[1] - 4, w, tall[3] + 8), tc, lim, ORIG(tall[3] + 8))[0]
        rows.append(rec)
with open("sr007/real_w.csv", "w", newline="") as fh:
    wr = csv.DictWriter(fh, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
print(len(rows))
