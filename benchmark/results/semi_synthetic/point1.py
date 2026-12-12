import pandas as pd, numpy as np, matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
pd.set_option("display.width", 250)
d = pd.read_csv("semi/semi.csv").merge(pd.read_csv("semi/fixtop_semi.csv"), on="image")
d = d[d.blank_median.notna()].copy()                       # rows of boxes with a blank (>= 50 blank boxes of the kind)
s = pd.read_csv("semi/synthetic_signed.csv")
bb = pd.read_csv("bench/app_syn/batch_bands.csv", encoding="utf-8-sig")
bb["image"] = bb.Image.str[:-4]; bb["row"] = bb.Row.map({1: "Target", 2: "Loading"})
lim = bb.groupby(["image", "row"]).agg(blank_limit=("Blank limit (95th percentile)", "first"), blank_median=("Blank median", "first")).reset_index()
s = s.merge(lim, on=["image", "row"]).merge(pd.read_csv("semi/fixtop_syn.csv").assign(row=lambda x: x.Row.map({1: "Target", 2: "Loading"}))[["image", "row", "fx_open_median"]], on=["image", "row"])
s = s[s.blank_median.notna()].rename(columns={"app_uncorr": "uncorrected", "app_strips": "strips"})
def options(x):
    u, m, L = x.uncorrected, x.blank_median, x.blank_limit
    x["A flag only (uncorrected)"] = u
    x["B now: minus blank median"] = u - m
    x["C minus 0.7 x blank median"] = u - 0.7 * m
    x["D shrinking: minus median x limit/value"] = u - m * np.minimum(1.0, L / u.clip(lower=1e-9))
    x["E minus blank measured with the top fixed"] = u - x.fx_open_median
    x["strips (version 1.0)"] = x.strips
    x["ratio"] = x.true / L; x["above"] = u > L
    return x
d, s = options(d), options(s)
OPT = ["A flag only (uncorrected)", "B now: minus blank median", "C minus 0.7 x blank median", "D shrinking: minus median x limit/value", "E minus blank measured with the top fixed", "strips (version 1.0)"]
bins = [0, 1, 2, 4, 8, 16, 32, 1e9]; lab = ["<1", "1-2", "2-4", "4-8", "8-16", "16-32", ">32"]
out = []
for name, x in (("semi-synthetic (10 real blots)", d), ("synthetic (benchmark, no S07)", s)):
    x["bin"] = pd.cut(x.ratio, bins, labels=lab)
    print("\n==", name, len(x), "bands; share at or below the blank limit per bin:")
    print((1 - x.groupby("bin", observed=True).above.mean()).mul(100).round(0).to_string())
    for stat in ("median", "mean"):
        t = pd.DataFrame({o: ((x[o] / x.true - 1) * 100).where(x.above | (o.startswith("strips"))).groupby(x.bin, observed=True).agg(stat) for o in OPT}).round(1)
        t.insert(0, "n", x.groupby("bin", observed=True).size()); print(f"signed error %, {stat} (bands above the blank limit; strips: all)"); print(t.to_string())
        t.insert(0, "set", name); t.insert(1, "stat", stat); out.append(t.reset_index())
    t = pd.DataFrame({o: ((x[o] / x.true - 1) * 100).abs().where(x.above | (o.startswith("strips"))).groupby(x.bin, observed=True).median() for o in OPT}).round(1)
    print("absolute error %, median"); print(t.to_string())
    print("negative values among all bands, %:", {o[:1]: round((x[o] <= 0).mean() * 100, 1) for o in OPT})
pd.concat(out).to_csv("semi/point1_options.csv", index=False)
fig, ax = plt.subplots(1, 2, figsize=(13, 5), sharey=True)
for a, (name, x) in zip(ax, (("Semi-synthetic: known bands added to 10 real blots", d), ("Synthetic benchmark blots (S07 left out)", s))):
    for o, c in (("A flag only (uncorrected)", "#c0392b"), ("B now: minus blank median", "#1f6fb2"), ("strips (version 1.0)", "#7f8c8d")):
        e = ((x[o] / x.true - 1) * 100).where(x.above | o.startswith("strips"))
        g = e.groupby(x.bin, observed=True); xs = np.arange(len(g))
        a.fill_between(xs, g.quantile(.25), g.quantile(.75), color=c, alpha=.13, lw=0)
        a.plot(xs, g.median(), "-o", color=c, lw=2, ms=4, label={"A": "lane profile, uncorrected", "B": "lane profile, blank median subtracted", "s": "strips (version 1.0)"}[o[0]])
    a.axhline(0, color="k", lw=.8); a.set_xticks(xs); a.set_xticklabels(g.median().index); a.set_ylim(-40, 80)
    a.set_xlabel("true band amount / blank limit of its image"); a.set_title(name, fontsize=11); a.grid(axis="y", alpha=.3)
ax[0].set_ylabel("signed error, % of the true amount (median, shade = middle half)"); ax[0].legend(frameon=False, fontsize=9)
fig.suptitle("Signed error against true band amount, before and after the blank correction (bands at or below the blank limit carry no value)", fontsize=11)
plt.tight_layout(); plt.savefig("semi/point1_signed_error.png", dpi=200)
