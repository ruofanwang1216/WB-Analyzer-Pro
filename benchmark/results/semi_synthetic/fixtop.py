"""Blank boxes measured with the top row fixed at the middle of the box (not the strongest row):
what the baseline rule adds to a band whose top is given.  Analysis only; the repo is not changed."""
import sys, types, csv, glob, numpy as np, pandas as pd, logging
from PIL import Image
sys.path.insert(0, "/home/claude/WB-Analyzer-Pro"); logging.disable(logging.CRITICAL)
from core import blank, measure
src = open("/home/claude/WB-Analyzer-Pro/core/measure.py").read()
old = "    peak = edge_above + int(np.argmax(smooth[edge_above:edge_below + 1]))\n"
assert old in src
src = src.replace(old, "    peak = edge_above + (int(np.argmax(smooth[edge_above:edge_below + 1])) if not spec.get('fixed_top') else (edge_below - edge_above) // 2)\n")
fx = types.ModuleType("measure_fx"); fx.__dict__["__name__"] = "core.measure_fx"; fx.__package__ = "core"
exec(compile(src, "measure_fx", "exec"), fx.__dict__)

def fixed_blank(image, boxes, rows_of_boxes=None):
    """{'open': [values], 'edge': [values]} of the row's blank places, top fixed; kinds as the fixed measurement gives them."""
    found = blank.blank_of_row(image, blank.occupied(image), boxes, rows_of_boxes or [boxes])
    vals = {"open": [], "edge": []}; allv = []
    for place in found["places"]:
        m = fx.profile_background(image, {"rect": tuple(map(float, place)), "fixed_top": True})
        if m["net"] is not None:
            vals[blank.box_kind(m["source"])].append(float(m["net"])); allv.append(float(m["net"]))
    return found, vals, allv

if __name__ == "__main__":
    which = sys.argv[1]
    if which == "semi":
        d = pd.read_csv("semi/semi.csv"); out = []
        for name, g in d.groupby("image", sort=False):
            img = np.array(Image.open(f"semi/tif/{name}.tif"))
            bx = [tuple(map(float, r)) for r in pd.read_csv("semi/boxes.csv").query("image == @name + '.tif'")[["x", "y", "w", "h"]].values]
            found, vals, allv = fixed_blank(img, bx)
            out.append(dict(image=name, n_places=len(found["places"]), fx_open_n=len(vals["open"]), fx_open_median=np.median(vals["open"]) if vals["open"] else np.nan,
                            fx_all_median=np.median(allv) if allv else np.nan, fx_open_mean=np.mean(vals["open"]) if vals["open"] else np.nan,
                            fx_share_pos=np.mean(np.array(allv) > 0) if allv else np.nan))
        pd.DataFrame(out).to_csv("semi/fixtop_semi.csv", index=False); print(pd.DataFrame(out).describe().round(2).to_string())
    else:
        bb = pd.read_csv("bench/app_syn/batch_bands.csv", encoding="utf-8-sig"); out = []
        for im, g in bb.groupby("Image", sort=False):
            img = np.array(Image.open(f"bench/synthetic/{im}"))
            rows = [[tuple(map(float, r)) for r in gg[["Box x", "Box y", "Box width", "Box height"]].values] for _, gg in g.groupby("Row")]
            for (rn, gg), bx in zip(g.groupby("Row"), rows):
                found, vals, allv = fixed_blank(img, bx, rows)
                out.append(dict(image=im[:-4], Row=rn, n_places=len(found["places"]), app_median=found["open"]["median"], csv_median=gg["Blank median"].iloc[0],
                                fx_open_n=len(vals["open"]), fx_open_median=np.median(vals["open"]) if vals["open"] else np.nan))
        pd.DataFrame(out).to_csv("semi/fixtop_syn.csv", index=False); print(pd.DataFrame(out).head(12).to_string())
