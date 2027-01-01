"""SR-012 tables on the real-shape truth set; same definitions as round 4 (bands with peak >= 8 x noise)."""
import pandas as pd, numpy as np, sys, warnings
warnings.simplefilter("ignore")
d = pd.concat([pd.read_csv(f) for f in sys.argv[1:]]) if len(sys.argv) > 1 else pd.read_csv("sr007/truth_B.csv")
d["err"] = (d.net / d.true - 1) * 100; d["framed"] = (d.net / (d.true * d.inside_share) - 1) * 100; d["rng"] = (d.high - d.low) / 2 / d.net * 100
order = list(dict.fromkeys(d.reach)); s = d[d.peak_sigma >= 8]
def tab(q, title, val, f=np.median):
    print("\n" + title); print(q.pivot_table(index="reach", columns="box_h", values=val, aggfunc=f).reindex(order).round(1).to_string())
print("share of the band that lies inside the box (median):", s.groupby("box_h").inside_share.median().round(2).to_dict())
tab(s, "Signed error % against the WHOLE band, median", "err")
tab(s, "Signed error % against the part of the band INSIDE THE BOX, median", "framed")
tab(s, "The same, 10th percentile", "framed", lambda v: np.percentile(v, 10)); tab(s, "The same, 90th percentile", "framed", lambda v: np.percentile(v, 90))
tab(s, "Robustness range (+-%), median", "rng")
g = d.groupby(["image", "lane", "reach", "peak_sigma"]).net.agg(lambda v: v.max() - v.min()).reset_index().merge(d[["image", "lane", "true"]].drop_duplicates(), on=["image", "lane"])
g["dep"] = g.net / g.true * 100
t = g[g.peak_sigma >= 8].groupby("reach").dep.agg(["median", lambda v: np.percentile(v, 90)]).reindex(order).round(1); t.columns = ["median", "90th pct"]
print("\nHow much the value depends on the box height (largest minus smallest of the four heights, % of truth)"); print(t.to_string())
for w in (False, True):
    q = d[d.wider == w]; a = q[q.step == 0].set_index(["image", "box_h", "reach"]).net; b = q[q.step == 3].set_index(["image", "box_h", "reach"]).net
    r = ((a / b) / 8 - 1) * 100; r = r.reset_index().pivot_table(index="reach", columns="box_h", values="net", aggfunc=np.median).reindex(order).round(1)
    print(f"\n8-fold step (strongest against 1/8): measured ratio against true, % off, median; strong bands taller: {w}"); print(r.to_string())
a = d.set_index(["image", "box_h", "reach", "step"]).net.unstack("step")
r = pd.concat([((a[0] / a[k]) / 2 ** k - 1).abs() * 100 for k in (1, 2, 3)]).reset_index().pivot_table(index="reach", columns="box_h", values=0, aggfunc=np.median).reindex(order).round(1)
print("\nRatios strongest lane / lanes at 1/2, 1/4, 1/8: |error| %, median"); print(r.to_string())
