"""Part 2 of PLAN.md: the app's P1 values against Skye's ImageJ hand measurements.

    python benchmark/box_placement/p1_compare.py P1_APP.csv IMAGEJ_FOLDER OUT_FOLDER

IMAGEJ_FOLDER holds Skye's P1-xx_rowA_results.csv / _rowB_results.csv (read only).
Agreement only: there is no true amount on these blots.
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

SEED, RESAMPLES = 20270101, 2000


def hand_values(folder: Path) -> pd.DataFrame:
    lines = []
    for path in sorted(folder.glob("P1-*_row?_results.csv")):
        blot, row = path.name[:5], path.name[9]
        table = pd.read_csv(path)
        for number, area in enumerate(table["Area"], start=1):
            lines.append({"blot": blot, "row": row, "lane": number, "imagej": float(area)})
    return pd.DataFrame(lines)


def ratios(table: pd.DataFrame) -> pd.DataFrame:
    """Lane 2..n against lane 1, and every lane but the strongest against the strongest (by ImageJ)."""
    lines = []
    for (blot, row), group in table.groupby(["blot", "row"], sort=True):
        group = group.sort_values("lane")
        if (group[["app", "imagej"]] <= 0).any().any() or group[["app", "imagej"]].isna().any().any():
            bad = group[(group[["app", "imagej"]] <= 0).any(axis=1) | group[["app", "imagej"]].isna().any(axis=1)]
            group = group.drop(bad.index)
        first = group[group["lane"] == 1]
        top = group.loc[group["imagej"].idxmax()]
        for line in group.itertuples():
            if len(first) and line.lane != 1:
                r_app = line.app / first["app"].iloc[0]
                r_ij = line.imagej / first["imagej"].iloc[0]
                lines.append({"blot": blot, "row": row, "lane": line.lane, "against": "lane 1",
                              "r_app": r_app, "r_imagej": r_ij})
            if line.lane != top["lane"]:
                lines.append({"blot": blot, "row": row, "lane": line.lane, "against": f"strongest (lane {int(top['lane'])})",
                              "r_app": line.app / top["app"], "r_imagej": line.imagej / top["imagej"]})
    out = pd.DataFrame(lines)
    out["d"] = 100 * (out["r_app"] / out["r_imagej"] - 1)
    out["log2"] = np.log2(out["r_app"] / out["r_imagej"])
    return out


def stats(frame: pd.DataFrame) -> dict:
    d = frame["d"].to_numpy()
    return {"median |d|": np.median(np.abs(d)), "median d": np.median(d), "P90 |d|": np.percentile(np.abs(d), 90),
            "mean log2": frame["log2"].mean(), "SD log2": frame["log2"].std(ddof=1)}


def bootstrap(frame: pd.DataFrame) -> dict:
    rng = np.random.default_rng(SEED)
    blots = sorted(frame["blot"].unique())
    parts = {b: frame[frame["blot"] == b] for b in blots}
    draws = []
    for _ in range(RESAMPLES):
        pick = rng.choice(blots, size=len(blots), replace=True)
        draws.append(stats(pd.concat([parts[b] for b in pick])))
    draws = pd.DataFrame(draws)
    return {key: (np.percentile(draws[key], 2.5), np.percentile(draws[key], 97.5)) for key in draws}


def main() -> None:
    app_file, hand_folder, out = Path(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
    out.mkdir(parents=True, exist_ok=True)
    app = pd.read_csv(app_file).dropna(subset=["lane"])
    app["lane"] = app["lane"].astype(int)
    hand = hand_values(hand_folder)
    table = hand.merge(app[["blot", "row", "lane", "app", "typed", "note"]], on=["blot", "row", "lane"], how="left")
    table.to_csv(out / "p1_values.csv", index=False)
    all_ratios = ratios(table)
    all_ratios.to_csv(out / "p1_ratios.csv", index=False)
    lines = ["| Against | n ratios (rows, blots) | median abs d (95% CI) | median d (95% CI) | P90 abs d (95% CI) | mean log2 (95% CI) | SD log2 |",
             "|---|---|---|---|---|---|---|"]
    for label, frame in (("lane 1", all_ratios[all_ratios["against"] == "lane 1"]),
                         ("strongest lane", all_ratios[all_ratios["against"] != "lane 1"])):
        s, ci = stats(frame), bootstrap(frame)
        rows = frame.groupby(["blot", "row"]).ngroups
        f = lambda key, p=1: f"{s[key]:.{p}f} ({ci[key][0]:.{p}f} to {ci[key][1]:.{p}f})"
        lines.append(f"| {label} | {len(frame)} ({rows}, {frame['blot'].nunique()}) | {f('median |d|')} | {f('median d')} | "
                     f"{f('P90 |d|')} | {f('mean log2', 3)} | {s['SD log2']:.3f} |")
    per_row = ["| Blot | Row | Lanes | App lanes typed? | median abs d | largest abs d (lane) | signed d by lane 2..n |", "|---|---|---|---|---|---|---|"]
    first = all_ratios[all_ratios["against"] == "lane 1"]
    for (blot, row), group in first.groupby(["blot", "row"], sort=True):
        typed = bool(table[(table["blot"] == blot) & (table["row"] == row)]["typed"].iloc[0])
        worst = group.loc[group["d"].abs().idxmax()]
        per_row.append(f"| {blot} | {row} | {len(group) + 1} | {'yes' if typed else 'no'} | {group['d'].abs().median():.1f} | "
                       f"{abs(worst['d']):.1f} (lane {int(worst['lane'])}) | {', '.join(f'{v:+.1f}' for v in group['d'])} |")
    text = ("# P1: app (WB Analyzer Pro 1.1.0) vs Skye's ImageJ hand measurement\n\n"
            "d = 100 x (app ratio / ImageJ ratio - 1), in %. Agreement only (no true amount). "
            f"CI: cluster bootstrap over the 12 blots, {RESAMPLES} resamples, seed {SEED}, percentile.\n\n"
            + "\n".join(lines) + "\n\n## Per row (against lane 1)\n\n" + "\n".join(per_row) + "\n")
    (out / "p1_tables.md").write_text(text, encoding="utf-8")
    print(text)
    figure(all_ratios, out)


def figure(all_ratios: pd.DataFrame, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    first = all_ratios[all_ratios["against"] == "lane 1"].copy()
    first["key"] = first["blot"].str[3:] + first["row"]
    fig, (left, right) = plt.subplots(1, 2, figsize=(10, 4.4), gridspec_kw={"width_ratios": [1, 1.5]})
    left.loglog(first["r_imagej"], first["r_app"], "o", ms=4, mfc="none", color="#2b5d8a")
    low, high = first[["r_imagej", "r_app"]].min().min() * 0.8, first[["r_imagej", "r_app"]].max().max() * 1.25
    left.plot([low, high], [low, high], color="0.5", lw=0.8)
    left.set_xlim(low, high); left.set_ylim(low, high)
    left.set_xlabel("ImageJ by hand (Skye): lane / lane 1")
    left.set_ylabel("WB Analyzer Pro 1.1.0: lane / lane 1")
    left.set_title("a  Lane ratios, 18 rows of 12 blots", loc="left", fontsize=10)
    keys = sorted(first["key"].unique())
    for i, key in enumerate(keys):
        values = first[first["key"] == key]["d"]
        right.plot([i] * len(values), values, "o", ms=4, mfc="none", color="#2b5d8a")
    right.axhline(0, color="0.5", lw=0.8)
    right.set_xticks(range(len(keys)), keys, rotation=60, fontsize=8)
    right.set_ylabel("d = app ratio / ImageJ ratio - 1 (%)")
    right.set_xlabel("blot and row")
    right.set_title("b  Difference by row", loc="left", fontsize=10)
    for axis in (left, right):
        axis.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(out / "p1_app_vs_imagej.png", dpi=200)


if __name__ == "__main__":
    main()
