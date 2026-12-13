import pandas as pd, numpy as np
d = pd.read_csv("sr007/real_w.csv"); B = pd.read_csv("r2_profile/batch_bands.csv"); B["image"] = B.Image.str[:2]
c = "Net volume (Net IntDen)"; B["full"] = (B["Net volume high"] - B["Net volume low"]) / 2 / B[c] * 100; B["side"] = (B["Net volume high (sides only)"] - B["Net volume low (sides only)"]) / 2 / B[c] * 100
B = B.rename(columns={"Row": "row", "Lane": "lane"}); me2 = d[d.image == "me2"]; d = d[d.image != "me2"].merge(B[["image", "row", "lane", c, "full", "side", "Band seen", "Blank"]], on=["image", "row", "lane"])
print("check: net|now equals the app's export in", (np.abs(d["net|now"] - d[c]) < 0.51).sum(), "of", len(d))
q = d[(d[c] > 0) & (d["Band seen"] == "yes")].copy(); q["flag"] = (q.full >= 20) & (q.full > 3 * q.side)
V = ["now", "half + 8 rows", "half + 1.5 widths", "half + 2 widths", "3 widths from the middle", "3.5 widths from the middle", "4 widths from the middle"] + ["taller box"]; out = []
def line(name, g):
    r = {"direction": name}
    ch = (g[f"net|{name}"] / g["net|now"] - 1) * 100; r["net changes by, median %"] = round(ch.median(), 1); r["10th-90th"] = f"{np.percentile(ch,10):.0f} to {np.percentile(ch,90):.0f}"
    t = (g[f"tall8|{name}"] / g[f"net|{name}"] - 1).abs() * 100; r["8 px taller box moves it by, median %"] = round(t.median(), 1); r["90th pct"] = round(np.percentile(t.dropna(), 90), 1)
    r["range +-%, median"] = round(g[f"rng|{name}"].median(), 1); r["boxes with range >= 20%"] = int((g[f"rng|{name}"] >= 20).sum())
    return r
hi = q.image_w > 500
for title, g in (("the two high-resolution samples (03, 23)", q[hi]), ("the other samples", q[~hi]), ("all 223 boxes with a band", q), ("boxes without a stronger band nearby", q[~q.near]), ("the 80 boxes of the SR-002 rule", q[q.flag]), ("the other 143", q[~q.flag])):
    t = pd.DataFrame([line(v, g) for v in V]).set_index("direction"); print(f"\n{title} (n {len(g)})"); print(t.to_string()); out += [f"{title} (n {len(g)})", t.to_csv()]
# lane / lane-1 ratios
def ratios(col):
    r = []
    for (im, row), g in q.groupby(["image", "row"]):
        g = g.sort_values("lane"); 
        if len(g) < 2 or g.lane.iloc[0] != g.lane.min(): continue
        r.append(pd.Series((g[col].values[1:] / g[col].values[0]), index=[(im, row, l) for l in g.lane.values[1:]]))
    return pd.concat(r)
base = ratios("net|now"); t = {}
for v in V[1:]:
    ch = ((ratios(f"net|{v}") / base - 1).abs() * 100).dropna(); t[v] = (round(ch.median(), 1), round(np.percentile(ch, 90), 1))
t = pd.DataFrame(t, index=["lane / lane-1 ratio changes by, median %", "90th pct"]).T; print("\n", t.to_string()); out += ["ratios against now", t.to_csv()]
for v in V[1:-1]:
    u = q[~q.near]; print(v, "boxes changed:", int((np.abs(u[f"net|{v}"] / u["net|now"] - 1) > 0.005).sum()), "of", len(u), "; rise >= 33%:", int((u[f"net|{v}"] / u["net|now"] - 1 >= 0.33).sum()), "; near changed:", int((np.abs(q[q.near][f"net|{v}"] / q[q.near]["net|now"] - 1) > 1e-9).sum()))
print("\nsample 02:"); s2 = q[q.image == "02"]; print(pd.DataFrame([line(v, s2) for v in V]).set_index("direction").to_string())
print("\nMAP3K2me2 9 s: near stronger in", int(me2.near.sum()), "of", len(me2), "; net changes (largest %):", {v: round(float(((me2[f'net|{v}'] / me2['net|now'] - 1).abs() * 100).max()), 1) for v in V[1:]})
print("gap to another box < 8 px:", int((q.gap < 8).sum()), "boxes; sources now:", q["src|now"].str.replace("lane profile: ", "").value_counts().to_dict())
print("sources 3.5 widths from the middle:", q["src|3.5 widths from the middle"].str.replace("lane profile: ", "").value_counts().to_dict())
open("sr007/real_w_tables.csv", "w").write("\n".join(out))
