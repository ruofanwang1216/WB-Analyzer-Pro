"""Combined default, tables only (the app is not changed): every box measured with the strips (version 1.0) and with
the lane profile, then one of the two is taken by a rule.
  R1  strips where both strips are free and agree ("both strips") and the lane profile ends in a valley on both sides
      (and holds one band); the lane profile everywhere else.
  R2  strips wherever at least one strip is free; the lane profile only where there is none."""
import sys, glob, pickle, logging, numpy as np, pandas as pd
ARGS = list(sys.argv); sys.argv = ["x", "/tmp/x"]; sys.path.insert(0, "tools"); import semi
logging.disable(logging.CRITICAL)
from PIL import Image
from core import blank
from core.measure import measure_all_lanes_in_array, background_profile
VV = "lane profile: valley above, valley below"

def both(image, rois):
    """[(profile net, profile source, joined, strips net, strips source)] for app-style box specs."""
    p = measure_all_lanes_in_array(image, [{k: v for k, v in r.items() if k != "robustness"} for r in rois])
    s = measure_all_lanes_in_array(image, [{k: v for k, v in r.items() if k not in ("robustness", "profile")} for r in rois])
    from core import band_clarity
    noise = float(band_clarity.pixel_noise(np.asarray(image, dtype=float)))
    return [dict(profile=a.get("Net IntDen"), p_from=a.get("Background from"), joined=bool(a.get("Joined bands")),
                 strips=b.get("Net IntDen"), s_from=b.get("Background from"), p_level=a.get("Background"), s_level=b.get("Background"),
                 area=a.get("Area"), noise=noise, cuts=bool(b.get("Cuts band"))) for a, b in zip(p, s)]

def choose(d):
    has_s, has_p = d.strips.notna(), d.profile.notna()
    r1 = has_s & (d.s_from == "both strips") & (d.p_from == VV) & ~d.joined
    d["R1_method"] = np.where(r1 | ~has_p, "strips", "profile"); d["R1"] = np.where(d.R1_method == "strips", d.strips, d.profile)
    d["R2_method"] = np.where(has_s, "strips", "profile"); d["R2"] = np.where(has_s, d.strips, d.profile)
    return d

def offline(image, boxes, others=()):
    """Specs for boxes placed by hand on an image shown as stored."""
    allb = list(boxes) + list(others); sp = semi.specs(image, allb, "profile")[:len(boxes)]
    for s in sp: s.pop("robustness", None)
    return sp

def under_boxes(g):
    def bx(row, h):
        return [(float(round(r.cx - 32.5)), float(round(r.cy - h / 2)), 65.0, float(h)) for _, r in g[g.row == row].sort_values("lane").iterrows()]
    weak, load = bx("Target", 10), bx("Loading", 20)
    strong = [(b[0], float(round(s.cy - 8)), 65.0, float(b[1] - round(s.cy - 8))) for b, (_, s) in zip(weak, g[g.row == "Strong"].sort_values("lane").iterrows())]
    below = [(b[0], b[1] + b[3], 65.0, float(round(s.cy + 5) - (b[1] + b[3]))) for b, (_, s) in zip(weak, g[g.row == "Below"].sort_values("lane").iterrows())]
    return weak, load, strong, below

what = ARGS[1]; rows = []
if what == "real":
    for f in sorted(glob.glob("base_profile/pixels/*.rois.pkl")):
        d = pickle.load(open(f, "rb")); rois = [r for r in d["rois"] if "profile" in r]
        for r, m in zip(rois, both(d["raw"], rois)):
            rows.append(dict(image=f.split("/")[-1][:2], row=r["band"], lane=r["lane"], **m))
elif what == "me2":
    d = pickle.load(open("me2/me2_rois.pkl", "rb"))
    for r, m in zip(d["rois"], both(d["raw"], d["rois"])):
        rows.append(dict(image="me2", row=r["band"], lane=r["lane"], **m))
elif what == "setE":
    t = pd.read_csv("semi/semi.csv"); bxs = pd.read_csv("semi/boxes.csv")
    for name, g in t.groupby("image", sort=False):
        img = np.array(Image.open(f"semi/tif/{name}.tif")); bx = [tuple(map(float, r)) for r in bxs[bxs.image == name + ".tif"][["x", "y", "w", "h"]].values]
        for (_, tr), m in zip(g.iterrows(), both(img, offline(img, bx))):
            rows.append(dict(image=name, row="Target", lane=tr.lane, step=tr.step, true=tr.true, peak_sigma=tr.peak_sigma, blank_limit=tr.blank_limit, **m))
elif what == "under":
    t = pd.read_csv("bench/under/truth.csv")
    for im, g in t.groupby("image", sort=False):
        img = np.array(Image.open(f"bench/under/{im}.tif")); weak, load, strong, below = under_boxes(g)
        for name, bx, oth in (("Target", weak, strong + load + below), ("Loading", load, strong + weak + below)):
            for lane, m in enumerate(both(img, offline(img, bx, oth)), 1):
                tr = g[(g.row == name) & (g.lane == lane)].iloc[0]
                rows.append(dict(image=im, row=name, lane=lane, distance=tr.distance, strong=tr.strong, true=tr.true_signal, **m))
elif what == "blank":
    rng = np.random.default_rng(1)
    for f in sorted(glob.glob("base_profile/pixels/*.rois.pkl")):
        d = pickle.load(open(f, "rb")); rois = [r for r in d["rois"] if "profile" in r]
        if not rois: continue
        img = d["raw"]; occ = blank.occupied(img); allb = [tuple(r["profile"]["rect"]) for r in rois]
        nums = sorted({r["band"] for r in rois}); rb = {n: [tuple(r["profile"]["rect"]) for r in rois if r["band"] == n] for n in nums}
        for n in nums:
            places = blank.blank_of_row(img, occ, rb[n], [rb[k] for k in nums], light_on_dark=d["lod"])["places"]
            if len(places) > 150: places = [places[i] for i in sorted(rng.choice(len(places), 150, replace=False))]
            for pl in places:
                pl = tuple(map(float, pl)); sp = offline(img, [pl], allb)
                for s in sp: s["light_on_dark"] = d["lod"]
                rows.append(dict(image=f.split("/")[-1][:2], row=n, lane=0, **both(img, sp)[0]))
d = choose(pd.DataFrame(rows)); d.to_csv(ARGS[2], index=False); print(what, len(d))
print(d.groupby(["s_from"], dropna=False).size().to_string()); print(d.R1_method.value_counts().to_dict(), d.R2_method.value_counts().to_dict())
