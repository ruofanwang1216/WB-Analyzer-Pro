"""SR-007 truth set: bands with the vertical shapes of real bands (sr007/shapes.json) and known amounts, added on free
membrane of the set E blots; measured with the app's functions in boxes 8, 10, 14 and 20 px high, with the baseline
allowed to reach further (variants of core.measure.profile_reach).  The app is not changed."""
import io, json, sys, csv, numpy as np, logging
from pathlib import Path
from PIL import Image
sys.path.insert(0, "/home/claude/WB-Analyzer-Pro"); sys.path.insert(0, "/home/claude/WB-Analyzer-Pro/vendor/wb_tiff_exporter")
logging.disable(logging.CRITICAL)
from vendor.wb_tiff_exporter.scn_parser import inspect_scn_file
from core import blank, measure
sys.path.insert(0,"tools")
from sr007_width import band_width, row_width
from core.measure import measure_all_lanes_in_array, background_profile, robustness_boxes
R = Path("/home/claude/data/raw"); E = json.load(open("sets/lists.json"))["E"]; SH = json.load(open("sr007/shapes.json"))
LANES, W_BAND, PITCH, HALF, CLEAR = 6, 22, 28, 22, 34
ORIG = measure.profile_reach
import math
REACH = {"now (half the box)": lambda h, w: ORIG(h), "half + 8 rows": lambda h, w: ORIG(h) + 8,
         "half + 1.5 widths": lambda h, w: max(ORIG(h), ORIG(h) + math.ceil(1.5 * w)), "half + 2 widths": lambda h, w: max(ORIG(h), ORIG(h) + math.ceil(2 * w)),
         "3 widths from the middle": lambda h, w: max(ORIG(h), math.ceil(3 * w - h / 2)), "3.5 widths from the middle": lambda h, w: max(ORIG(h), math.ceil(3.5 * w - h / 2)),
         "4 widths from the middle": lambda h, w: max(ORIG(h), math.ceil(4 * w - h / 2))}
HEIGHTS = (8, 10, 14, 20)
def pixels(f): return np.array(Image.open(io.BytesIO(inspect_scn_file(R / f["folder"] / f["name"]).candidates[0].data)))
def band(shape, stretch, vol):
    c = np.arange(-HALF, HALF + 1.0); v = np.interp(c / stretch, c, shape, left=0, right=0); v = np.clip(v, 0, None)
    xx = np.arange(W_BAND + 0.0) - (W_BAND - 1) / 2; hz = 1 / (1 + np.exp((np.abs(xx) - 0.38 * W_BAND) / 1.0))
    img = np.outer(v, hz); return img / img.sum() * vol, img.max() / img.sum()
def specs(image, boxes):
    size = (image.shape[1], image.shape[0]); out = []
    for i, box in enumerate(boxes):
        others = boxes[:i] + boxes[i + 1:]
        strips = [{"roi": dict(zip(("x", "y", "width", "height"), e["rect"])), "offset": e["offset"], "near": e["near"]} for e in background_profile(box, others, size)]
        out.append({"x": box[0], "y": box[1], "width": box[2], "height": box[3], "lane": i + 1, "band": 1, "background_profile": strips,
                    "profile": {"rect": box}, "robustness": [{"profile": {"rect": n}} for n in robustness_boxes(box, size)]})
    return out
rng = np.random.default_rng(7); rows = []; n_img = 0
for bi, f in enumerate(E, 1):
    P = pixels(f); H, W = P.shape
    if W > 500: continue
    occ = blank.occupied(P); free = ~occ; res = P.astype(float)
    hp = res[1:-1, 1:-1] - (res[:-2, 1:-1] + res[2:, 1:-1] + res[1:-1, :-2] + res[1:-1, 2:]) / 4
    sigma = 1.4826 * np.median(np.abs(hp[free[1:-1, 1:-1]])) / np.sqrt(1.25); span = LANES * PITCH
    cands = [(yc, x0) for yc in range(CLEAR + 2, H - CLEAR - 2, 4) for x0 in range(6, W - span - 6, 7) if occ[yc - CLEAR:yc + CLEAR + 1, x0:x0 + span].mean() <= 0.03]
    rng.shuffle(cands); picked = []
    for yc, x0 in cands:
        if all(abs(yc - y2) >= 6 or abs(x0 - x2) >= PITCH // 2 for y2, x2 in picked): picked.append((yc, x0))
        if len(picked) == 12: break
    print(f"E{bi} sigma {sigma:.0f} placements {len(picked)} of {len(cands)}", flush=True)
    for pi, (yc, x0) in enumerate(picked):
        sh = SH[(n_img * 7) % len(SH)]; wider = pi % 2 == 1; n_img += 1
        Q = P.astype(float); true = []; xs = []
        order = list(range(LANES)) if (pi // 2) % 2 == 0 else list(range(LANES))[::-1]
        unit0, ppv0 = band(sh["shape"], 1.0, 1.0); top = min(64 * sigma, 56000 - float(np.percentile(P[free], 99.5))); a0 = top / ppv0
        for lane in range(LANES):
            step = order[lane]; vol = a0 / 2 ** step
            stretch = (1.25, 1.15, 1.05, 0.95, 0.9, 0.85)[step] if wider else 1.0     # assumed: strong bands are taller
            unit, _ = band(sh["shape"], stretch, 1.0); x = x0 + lane * PITCH + (PITCH - W_BAND) // 2
            Q[yc - HALF:yc + HALF + 1, x:x + W_BAND] += unit * vol; true.append((step, vol)); xs.append(x)
        Q = np.clip(np.rint(Q), 0, 65535).astype(np.uint16)
        for hgt in HEIGHTS:
            boxes = [(float(x), float(yc - hgt // 2), float(W_BAND), float(hgt)) for x in xs]; sp = specs(Q, boxes)
            wrow = row_width([band_width(Q, {"rect": b}) for b in boxes])
            for name, fn in REACH.items():
                measure.profile_reach = (lambda h, r=(fn(hgt, wrow) if wrow else ORIG(hgt)), h0=hgt: int(r + (ORIG(h) - ORIG(h0)))); ms = measure_all_lanes_in_array(Q, sp)
                for lane, (m, (step, vol)) in enumerate(zip(ms, true), 1):
                    net = m.get("Net IntDen"); lo, hi = m.get("Net low"), m.get("Net high")
                    rows.append(dict(blot=f"E{bi:02d}", image=f"E{bi:02d}_p{pi:02d}", shape=f"{sh['image']}.{sh['row']}.{sh['lane']}", wider=wider, lane=lane, step=step,
                                     true=vol, peak_sigma=top / sigma / 2 ** step, box_h=hgt, width=wrow, reach=name, net=net, low=lo, high=hi, source=m.get("Background from"),
                                     strips=(m.get("Net other") if name.startswith("now") else None)))
            measure.profile_reach = ORIG
with open("sr007/truth_w.csv", "w", newline="") as fh:
    wr = csv.DictWriter(fh, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
print(len(rows), "rows", n_img, "images")
