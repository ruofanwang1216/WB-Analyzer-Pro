import pandas as pd, numpy as np
d = pd.read_csv("sr007/truth_w.csv"); d["err"] = (d.net / d.true - 1) * 100; d["rng"] = (d.high - d.low) / 2 / d.net * 100
order = ["now (half the box)", "half + 8 rows", "half + 1.5 widths", "half + 2 widths", "3 widths from the middle", "3.5 widths from the middle", "4 widths from the middle"]
out = []
def tab(q, title, val="err", f=np.median):
    t = q.pivot_table(index="reach", columns="box_h", values=val, aggfunc=f).reindex(order).round(1); print("\n" + title); print(t.to_string()); out.append(title); out.append(t.to_csv())
s = d[d.peak_sigma >= 8]
tab(s, f"Signed error %, median; bands with peak >= 8 x noise (n per cell {len(s)//(4*len(order))})")
tab(s, "Absolute error %, median; same bands", f=lambda v: np.median(np.abs(v)))
tab(s, "Error %: spread across box heights is in the columns; 90th percentile of |error|", f=lambda v: np.percentile(np.abs(v), 90))
tab(d[(d.peak_sigma >= 2) & (d.peak_sigma < 8)], "Signed error %, median; weak bands, peak 2 to 8 x noise")
tab(d[(d.peak_sigma >= 2) & (d.peak_sigma < 8)], "Absolute error %, median; weak bands, peak 2 to 8 x noise", f=lambda v: np.median(np.abs(v)))
tab(s[s.wider], "Signed error %, median; rows where strong bands are taller (assumed), peak >= 8 x noise")
tab(s, "Robustness range (+-%), median; peak >= 8 x noise", val="rng")
# strips for reference
st = d[d.reach == order[0]].copy(); st["serr"] = (st.strips / st.true - 1) * 100
t = st[st.peak_sigma >= 8].groupby("box_h").serr.agg(lambda v: round(float(np.median(v)), 1)); print("\nstrips (version 1.0), signed error % median, peak >= 8 x noise"); print(t.to_string()); out += ["strips signed error % median, peak >= 8 x noise", t.to_csv()]
# dependence on the box height: per band, largest minus smallest net over the four heights, % of true
g = d.groupby(["image", "lane", "reach", "peak_sigma"]).net.agg(lambda v: (v.max() - v.min())).reset_index().merge(d[["image", "lane", "true"]].drop_duplicates(), on=["image", "lane"])
g["dep"] = g.net / g.true * 100
t = g[g.peak_sigma >= 8].groupby("reach").dep.agg(["median", lambda v: np.percentile(v, 90)]).reindex(order).round(1); t.columns = ["median", "90th pct"]
print("\nHow much the value depends on the box height (largest minus smallest of the four heights, % of truth), peak >= 8 x noise"); print(t.to_string()); out += ["dependence on box height, % of truth", t.to_csv()]
# dilution series: step 0 against step 3 (8-fold), ratio measured / true, wider rows
for w in (False, True):
    q = d[d.wider == w]; a = q[q.step == 0].set_index(["image", "box_h", "reach"]).net; b = q[q.step == 3].set_index(["image", "box_h", "reach"]).net
    r = ((a / b) / 8 - 1) * 100; r = r.reset_index().pivot_table(index="reach", columns="box_h", values="net", aggfunc=np.median).reindex(order).round(1)
    title = f"8-fold step (strongest against 1/8): measured ratio against true, % off, median; strong bands taller: {w}"; print("\n" + title); print(r.to_string()); out += [title, r.to_csv()]
g2 = d[d.box_h >= 10].groupby(["image", "lane", "reach", "peak_sigma"]).net.agg(lambda v: (v.max() - v.min())).reset_index().merge(d[["image", "lane", "true"]].drop_duplicates(), on=["image", "lane"])
g2["dep"] = g2.net / g2.true * 100
t = g2[g2.peak_sigma >= 8].groupby("reach").dep.agg(["median", lambda v: np.percentile(v, 90)]).reindex(order).round(1); t.columns = ["median", "90th pct"]
print("\nDependence on the box height, boxes of 10 px and more only (Science's rule: <= 5 median, <= 15 at the 90th)"); print(t.to_string()); out += ["dependence on box height, boxes of 10 px and more, % of truth", t.to_csv()]
w = d[d.reach == order[0]].groupby("box_h").width.describe()[["min", "50%", "max"]].round(1); print("\nrow width at half height (rows) by box height"); print(w.to_string()); out += ["row width at half height, rows, by box height", w.to_csv()]
open("sr007/truth_w_tables.csv", "w").write("\n".join(out))
