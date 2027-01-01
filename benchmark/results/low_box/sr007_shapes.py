"""Vertical shapes of real, clean bands (24 samples): lane profile +-22 rows about the top, ground = line through the
medians of rows 17..22 on either side.  Only bands with nothing else within 22 rows (no other box, profile ends low on both sides)."""
import sys, glob, pickle, json, numpy as np, logging
sys.path.insert(0, "/home/claude/WB-Analyzer-Pro"); logging.disable(logging.CRITICAL)
from core import measure, band_clarity
R = 22; shapes = []
for f in sorted(glob.glob("base_profile/pixels/*.rois.pkl")):
    d = pickle.load(open(f, "rb")); rois = [r for r in d["rois"] if "profile" in r]
    if not rois: continue
    raw = d["raw"]; noise = float(band_clarity.pixel_noise(np.asarray(raw, float))); boxes = [tuple(r["profile"]["rect"]) for r in rois]
    if rois[0]["profile"].get("to_canvas") is not None or not d.get("lod", True): continue
    for i, r in enumerate(rois):
        x, y, w, h = boxes[i]
        sums, counts, first = measure.lane_profile(raw, boxes[i], None, reach=R + int(h))
        if (counts <= 0).any(): continue
        p = sums / counts; rows = np.arange(first, first + len(p)); sm = measure._smoothed(p)
        inb = (rows >= y) & (rows < y + h); top = int(rows[inb][np.argmax(sm[inb])])
        if top - R < rows[0] or top + R > rows[-1]: continue
        if any(ox < x + w and x < ox + ow and oy < top + R and top - R < oy + oh for j, (ox, oy, ow, oh) in enumerate(boxes) if j != i): continue
        seg = p[(rows >= top - R) & (rows <= top + R)]
        a, b = np.median(seg[:6]), np.median(seg[-6:]); ground = np.interp(np.arange(2 * R + 1), [2.5, 2 * R - 2.5], [a, b])
        s = seg - ground; peak = s[R]
        if peak < 30 * noise / np.sqrt(w): continue                       # strong enough to see its skirt
        if np.abs(s[:6]).max() > 0.05 * peak or np.abs(s[-6:]).max() > 0.05 * peak: continue
        if s.max() > 1.05 * peak or s[:R - 6].max() > 0.3 * peak or s[R + 7:].max() > 0.3 * peak: continue
        shapes.append(dict(image=f.split("/")[-1][:2], row=r["band"], lane=r["lane"], h=h, peak=float(peak), shape=(s / s.sum()).tolist()))
print(len(shapes), "bands")
S = np.array([s["shape"] for s in shapes]); c = np.arange(-R, R + 1)
def inside(k): return S[:, np.abs(c) <= k].sum(1)
for half, lab in ((4, "8 px box"), (5, "10 px"), (7, "14 px"), (10, "20 px"), (8, "8 px box + reach 4"), (10, "10 px + reach 5"), (14, "14 + 7"), (20, "20 + 10")):
    v = inside(half); print(f"share of the band within +-{half} rows ({lab}): median {np.median(v):.2f}  10th-90th {np.percentile(v,10):.2f}-{np.percentile(v,90):.2f}")
fw = [(np.array(s["shape"]) > 0.5 * max(s["shape"])).sum() for s in shapes]; print("FWHM rows median", np.median(fw), "range", min(fw), max(fw))
import collections; print(collections.Counter(s["image"] for s in shapes))
json.dump(shapes, open("sr007/shapes.json", "w"))
