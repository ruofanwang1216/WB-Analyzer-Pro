"""Weak band under a strong one: boxes placed on the known band positions, measured with the app's functions and ImageJ."""
import sys, csv, subprocess, numpy as np, pandas as pd
ARGS = list(sys.argv); sys.argv = ["x", "/tmp/x"]; sys.path.insert(0, "tools"); import semi
from PIL import Image
from core import blank
from core.measure import measure_all_lanes_in_array
B = "bench"; t = pd.read_csv(f"{B}/under/truth.csv"); HB = int(ARGS[2]) if len(ARGS) > 2 else 10
rows = []; fb = []
for im, g in t.groupby("image", sort=False):
    img = np.array(Image.open(f"{B}/under/{im}.tif"))
    def boxes(row, h, top_limit=None):
        out = []
        for _, r in g[g.row == row].sort_values("lane").iterrows():
            y0 = round(r.cy - h / 2); out.append((float(round(r.cx - 32.5)), float(y0), 65.0, float(h)))
        return out
    weak = boxes("Target", HB); load = boxes("Loading", 20)
    strong = [(b[0], float(round(s.cy - 8)), 65.0, float(w[1] - round(s.cy - 8))) for b, w, (_, s) in zip(weak, weak, g[g.row == "Strong"].sort_values("lane").iterrows())]
    below = [(b[0], b[1] + b[3], 65.0, float(round(s.cy + 5) - (b[1] + b[3]))) for b, (_, s) in zip(weak, g[g.row == "Below"].sort_values("lane").iterrows())]
    allb = strong + weak + load + below; occ = blank.occupied(img); rws = [strong, weak, load] + ([below] if below else [])
    st = measure_all_lanes_in_array(img, semi.specs(img, allb, "strips"))
    for name, bx, off in (("Target", weak, 8), ("Loading", load, 16)):
        prof = measure_all_lanes_in_array(img, semi.specs(img, bx, "profile"))
        found = blank.blank_of_row(img, occ, bx, rws); blank.apply_blank(prof, found)
        for lane, (p, b) in enumerate(zip(prof, bx), 1):
            tr = g[(g.row == name) & (g.lane == lane)].iloc[0]; k = blank.box_kind(p.get("Background from", ""))
            rows.append(dict(image=im, row=name, lane=lane, distance=tr.distance, strong=tr.strong, true=tr.true_signal, uncorrected=p["Net uncorrected"],
                             corrected=p["Net IntDen"], blank_median=found[k]["median"], blank_limit=found[k]["limit"], kind=k, source=p.get("Background from"),
                             joined=p.get("Joined bands"), strips=st[off + lane - 1]["Net IntDen"], strips_from=st[off + lane - 1].get("Background from")))
            fb.append([im + ".tif", 1 if name == "Target" else 2, lane, int(b[0]), int(b[1]), int(b[2]), int(b[3])])
with open(f"{B}/boxes_under.csv", "w", newline="") as fh:
    w = csv.writer(fh); w.writerow(["image", "row", "lane", "x", "y", "w", "h"]); w.writerows(fb)
subprocess.run(["xvfb-run", "-a", "java", "-jar", "ij/ij.jar", "-batch", "/home/claude/WB-Analyzer-Pro/benchmark/fiji_measure.ijm", f"/home/claude/work/{B}/boxes_under.csv|/home/claude/work/{B}/under|/home/claude/work/{B}/fiji_under.csv"], capture_output=True)
f = pd.read_csv(f"{B}/fiji_under.csv"); f["image"] = f.image.str[:-4]; f["row"] = f.row.map({1: "Target", 2: "Loading"})
d = pd.DataFrame(rows).merge(f[["image", "row", "lane", "gel_area", "rb_intden"]], on=["image", "row", "lane"])
d.to_csv(ARGS[1], index=False); print(len(d), d.kind.value_counts().to_dict())
