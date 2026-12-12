"""Semi-synthetic truth: bands of known amount added on band-free membrane of real blots.
Measured with the app's own functions (core.measure, core.blank) in boxes placed on the added bands."""
import io, json, sys, csv, numpy as np
from pathlib import Path
from PIL import Image
sys.path.insert(0, "/home/claude/WB-Analyzer-Pro"); sys.path.insert(0, "/home/claude/WB-Analyzer-Pro/vendor/wb_tiff_exporter")
from vendor.wb_tiff_exporter.scn_parser import inspect_scn_file
from core import blank
import logging; logging.disable(logging.CRITICAL)
from core.measure import measure_all_lanes_in_array, robustness_boxes, background_profile
R = Path("/home/claude/data/raw"); OUT = Path(sys.argv[1]); OUT.mkdir(exist_ok=True, parents=True); (OUT / "tif").mkdir(exist_ok=True)
E = json.load(open("/home/claude/work/sets/lists.json"))["E"]
LANES, STEPS = 8, 8

def pixels(f):
    return np.array(Image.open(io.BytesIO(inspect_scn_file(R / f["folder"] / f["name"]).candidates[0].data)))

def band_image(w, h, vol):
    yy = np.arange(h + 0.0) - (h - 1) / 2; xx = np.arange(w + 0.0) - (w - 1) / 2
    img = np.outer(np.exp(-0.5 * (yy / (h / 6)) ** 2), 1 / (1 + np.exp((np.abs(xx) - 0.38 * w) / 1.0)))
    return img / img.sum() * vol, img.max() / img.sum()

def specs(image, boxes, method):
    size = (image.shape[1], image.shape[0]); out = []
    for i, box in enumerate(boxes):
        others = boxes[:i] + boxes[i + 1:]
        strips = [{"roi": dict(zip(("x", "y", "width", "height"), e["rect"])), "offset": e["offset"], "near": e["near"]}
                  for e in background_profile(box, others, size)]
        s = {"x": box[0], "y": box[1], "width": box[2], "height": box[3], "lane": i + 1, "band": 1, "background_profile": strips}
        if method == "profile":
            s["profile"] = {"rect": box}
            s["robustness"] = [{"profile": {"rect": n}} for n in robustness_boxes(box, size)]
        out.append(s)
    return out

def measure(image, boxes):
    prof = measure_all_lanes_in_array(image, specs(image, boxes, "profile"))
    found = blank.blank_of_row(image, blank.occupied(image), boxes, [boxes])
    blank.apply_blank(prof, found)
    strips = measure_all_lanes_in_array(image, specs(image, boxes, "strips"))
    return prof, strips, found

if __name__ == "__main__":
    rng = np.random.default_rng(11); rows = []; boxrows = []
    for bi, f in enumerate(E, 1):
        P = pixels(f); H, W = P.shape; k = 2 if W > 500 else 1
        w, h, pitch = 22 * k, 12 * k, 28 * k
        occ = blank.occupied(P)
        free = ~occ
        res = P.astype(float); hp = res[1:-1, 1:-1] - (res[:-2, 1:-1] + res[2:, 1:-1] + res[1:-1, :-2] + res[1:-1, 2:]) / 4
        sigma = 1.4826 * np.median(np.abs(hp[free[1:-1, 1:-1]])) / np.sqrt(1.25)   # pixel noise of the free membrane
        span = LANES * pitch; half = int(2.5 * h)
        cands = []
        for yc in range(half + 4, H - half - 4, max(2, h // 3)):
            for x0 in range(6, W - span - 6, max(4, pitch // 4)):
                if occ[yc - half:yc + half, x0:x0 + span].mean() <= 0.03:
                    cands.append((yc, x0))
        rng.shuffle(cands); picked = []
        for yc, x0 in cands:
            if all(abs(yc - y2) >= h // 2 or abs(x0 - x2) >= pitch // 2 for y2, x2 in picked):
                picked.append((yc, x0))
            if len(picked) == 16: break
        unit, peak_per_vol = band_image(w, h, 1.0)
        top = min(64 * sigma, 56000 - float(np.percentile(P[free], 99.5)))   # strongest band: peak 64 x pixel noise, kept under saturation
        a0 = top / peak_per_vol
        print(f"E{bi} {f['name'][:40]} sigma {sigma:.0f} placements {len(picked)} of {len(cands)}", flush=True)
        for pi, (yc, x0) in enumerate(picked):
            Q = P.astype(float); boxes = []; true = []
            order = list(range(LANES)) if pi % 2 == 0 else list(range(LANES))[::-1]
            for lane in range(LANES):
                step = order[lane]; vol = a0 / 2 ** step
                x = x0 + lane * pitch + (pitch - w) // 2; y = yc - h // 2
                Q[y:y + h, x:x + w] += unit * vol
                boxes.append((float(x), float(y), float(w), float(h))); true.append((step, vol))
            Q = np.clip(np.rint(Q), 0, 65535).astype(np.uint16)
            name = f"E{bi:02d}_p{pi:02d}"
            Image.fromarray(Q).save(OUT / "tif" / f"{name}.tif")
            prof, strips, found = measure(Q, boxes)
            for lane, (b, (step, vol), p, s) in enumerate(zip(boxes, true, prof, strips), 1):
                kind = blank.box_kind(p.get("Background from", ""))
                st = found[kind]
                rows.append(dict(blot=f"E{bi:02d}", image=name, lane=lane, step=step, true=vol, sigma=sigma, peak_sigma=top / sigma / 2 ** step,
                                 uncorrected=p["Net uncorrected"], corrected=p["Net IntDen"], below=bool(p["Below blank"]),
                                 correction=p["Blank correction"], blank_median=st["median"], blank_limit=st["limit"], blank_n=st["count"], kind=kind,
                                 source=p.get("Background from"), strips=s["Net IntDen"], sat=int(p.get("Saturated pixels") or 0)))
                boxrows.append([name + ".tif", 1, lane, int(b[0]), int(b[1]), int(b[2]), int(b[3])])
    with open(OUT / "semi.csv", "w", newline="") as fh:
        wr = csv.DictWriter(fh, fieldnames=list(rows[0])); wr.writeheader(); wr.writerows(rows)
    with open(OUT / "boxes.csv", "w", newline="") as fh:
        wr = csv.writer(fh); wr.writerow(["image", "row", "lane", "x", "y", "w", "h"]); wr.writerows(boxrows)
    print(len(rows))
