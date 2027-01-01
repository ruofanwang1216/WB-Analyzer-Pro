"""SR-002: MAP3K2me2 9 s, each box with its top and bottom set by hand ("limited") to the two valleys.
Two readings of "the two valleys": (a) the nearest low points of the smoothed lane profile on either side of the top;
(b) the rows Science gives (dip_above, foot_below).  Full range = the app's 26 moved boxes; sideways = the ones whose
top and bottom stay."""
import sys, pickle, csv, numpy as np
sys.path.insert(0, "/home/claude/WB-Analyzer-Pro")
import logging; logging.disable(logging.CRITICAL)
from core import measure
d = pickle.load(open('me2/me2_rois.pkl', 'rb')); raw = d['raw']
H, W = raw.shape[:2] if d['rois'][0]['profile']['to_canvas'] is None else (260, 348)
SCI = {1:(170,185),2:(167,183),3:(168,183),4:(167,182),5:(168,183),6:(168,182),7:(168,182),8:(169,182),9:(168,180)}
out = []
def rng(rect, tc):
    base = measure.profile_background(raw, {"rect": rect, "to_canvas": tc, "limited": True})
    vals, side = [base["net"]], [base["net"]]
    for nb in measure.robustness_boxes(rect, (W, H)):
        m = measure.profile_background(raw, {"rect": nb, "to_canvas": tc, "limited": True})
        if m["net"] is None: continue
        vals.append(m["net"])
        if nb[1] == rect[1] and nb[3] == rect[3]: side.append(m["net"])
    n = base["net"]; p = lambda v: round((v / n - 1) * 100, 1)
    return n, p(min(vals)), p(max(vals)), p(min(side)), p(max(side)), base["source"], base["rows"]
for i, r in enumerate(d['rois'], 1):
    sp = r['profile']; x, y, w, h = sp['rect']; tc = sp['to_canvas']
    app = measure.profile_background(raw, sp)
    sums, counts, first = measure.lane_profile(raw, sp['rect'], tc, reach=14)
    sm = measure._smoothed(sums / np.maximum(counts, 1)); rows = np.arange(first, first + len(sm))
    inbox = (rows >= y) & (rows < y + h); j = int(rows[inbox][np.argmax(sm[inbox])] - first)
    a = j
    while a > 0 and sm[a - 1] < sm[a]: a -= 1
    b = j
    while b < len(sm) - 1 and sm[b + 1] < sm[b]: b += 1
    for name, (va, vb) in (("profile low points", (first + a, first + b)), ("Science rows", SCI[i])):
        n, lo, hi, slo, shi, src, br = rng((x, float(va), w, float(vb - va + 1)), tc)
        out.append(dict(lane=i, edges=name, top_row=va, bottom_row=vb, net_hand_set=round(n), full_low_pct=lo, full_high_pct=hi,
                        sides_low_pct=slo, sides_high_pct=shi, background_from=src, baseline_rows=str(list(br)),
                        net_detect_box=round(app["net"]), detect_box_rows=f"{int(y)}-{int(y+h-1)}"))
with open("sr002/me2_hand_set_range.csv", "w", newline="") as f:
    wr = csv.DictWriter(f, fieldnames=list(out[0])); wr.writeheader(); wr.writerows(out)
for o in out: print(o["lane"], o["edges"], o["top_row"], o["bottom_row"], o["net_hand_set"], o["full_low_pct"], o["full_high_pct"], o["sides_low_pct"], o["sides_high_pct"], o["background_from"], o["net_detect_box"])
