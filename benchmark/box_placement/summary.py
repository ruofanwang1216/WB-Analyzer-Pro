"""Tables and figure of the box-placement test (PLAN.md, "What is reported").

    python benchmark/box_placement/summary.py WORK OUT_FOLDER [ROUTES]

The measure of PLAN.md is the lane ratio against lane 1 of the row. On the added bands
lane 1 is the strongest band in half of the rows and the faintest (half the pixel noise) in
the other half, so the same table is also given against the strongest band of the row, as
in three_ways.py ("against strongest": an addition, not in PLAN.md).
"""
from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

from box_placement import SEED, images  # noqa: E402

SETS = ("made-up", "added", "dev scans", "P1")
RESAMPLES = 2000
ROUTES = {"A": "App, Detect Band on a dragged region (each side -3..+3 px)",
          "B": "App, boxes edited (x, y, width, height each ±k px), measured by the app's code",
          "C": "ImageJ Gel Analyzer macro, lane rectangles (x of each lane ±k, shared width ±k)",
          "D": "ImageJ Gel Analyzer, base-line ends (each end ±k rows)"}


def read(work: Path, route: str, subset: str) -> pd.DataFrame:
    name = subset.replace(" ", "_")
    files = sorted((work / "out").glob(f"draws_{route}_{name}*.csv.gz"))
    frames = [pd.read_csv(f, dtype={"row": str}) for f in files if f.stat().st_size > 30]
    return pd.concat(frames, ignore_index=True)


def finish(frame: pd.DataFrame) -> pd.DataFrame:
    frame["no value"] = ~np.isfinite(frame["delta"])
    return frame


# ── Routes B, C, D: the box identities are fixed ─────────────────────────────

def changes_fixed(work: Path, route: str, subset: str, entries: dict, against: str) -> pd.DataFrame:
    table = read(work, route, subset)
    if route == "C":
        table = table.rename(columns={"gel_dips": "value"})
    table = table[["image", "k", "draw", "row", "lane", "value"]]
    out = []
    for (image, row), group in table.groupby(["image", "row"], sort=False):
        entry = entries[image]
        order = [b[0] for b in entry["rows"][row]]           # lanes left to right
        truths = {b[0]: b[5] for b in entry["rows"][row]}
        first = order[0] if against == "lane 1" else max(order, key=lambda lane: truths[lane])
        wide = group.pivot_table(index=["k", "draw"], columns="lane", values="value", dropna=False)
        ref = wide.loc[(0, -1)]
        if not (ref[first] > 0):
            continue
        for lane in order:
            if lane == first or not (ref[lane] > 0):
                continue
            r0 = ref[lane] / ref[first]
            r = (wide[lane] / wide[first]).to_numpy()
            t = truths[lane] / truths[first] if np.isfinite(truths[first]) else np.nan
            frame = pd.DataFrame({"k": [i[0] for i in wide.index], "draw": [i[1] for i in wide.index],
                                  "delta": 100 * (r / r0 - 1),
                                  "error": 100 * np.abs(r / t - 1) if np.isfinite(t) else np.nan})
            frame = frame[frame["draw"] >= 0].copy()
            frame["error0"] = 100 * abs(r0 / t - 1) if np.isfinite(t) else np.nan
            frame[["image", "row", "lane", "cluster"]] = image, row, lane, entry["cluster"]
            frame["step"] = entry.get("step", {}).get(lane, np.nan)
            frame["peak / noise"] = entry.get("peak/noise", {}).get(lane, np.nan)
            out.append(frame)
    return finish(pd.concat(out, ignore_index=True))


# ── Route A: boxes come from the app each time ───────────────────────────────

def iou(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    return inter / (a[2] * a[3] + b[2] * b[3] - inter) if inter else 0.0


def changes_region(work: Path, subset: str, entries: dict, against: str) -> tuple[pd.DataFrame, pd.DataFrame]:
    table = read(work, "A", subset)
    bands, rows_out = [], []
    for image, group in table.groupby("image", sort=True):
        entry = entries[image]
        truth = {(key, b[0]): (b[5], b[1:5]) for key, row in entry["rows"].items() for b in row}
        ref = group[group["draw"] == -1].reset_index(drop=True)
        ref_boxes = [(r.x, r.y, r.w, r.h) for r in ref.itertuples()]
        ref_net = ref["net"].to_numpy()
        ref_row = ref["row"].to_numpy()
        # true amount of each reference box (made-up and added sets): the true band whose box centre it holds
        true_amount = np.full(len(ref_boxes), np.nan)
        step = np.full(len(ref_boxes), np.nan)
        strength = np.full(len(ref_boxes), np.nan)
        for i, (x, y, w, h) in enumerate(ref_boxes):
            for (_row, lane), (amount, (bx, by, bw, bh)) in truth.items():
                cx, cy = bx + bw / 2, by + bh / 2
                if np.isfinite(amount) and x <= cx <= x + w and y <= cy <= y + h:
                    true_amount[i] = amount
                    step[i] = entry.get("step", {}).get(lane, np.nan)
                    strength[i] = entry.get("peak/noise", {}).get(lane, np.nan)
        # the denominator of each app row: its leftmost box, or the box on its strongest true band
        first_i = {}
        for row in set(ref_row):
            members = [i for i in range(len(ref_boxes)) if ref_row[i] == row]
            if against == "lane 1":
                first_i[row] = min(members, key=lambda i: ref_boxes[i][0])
            else:
                known = [i for i in members if np.isfinite(true_amount[i])]
                first_i[row] = max(known, key=lambda i: true_amount[i]) if known else None
        for draw, moved in group[group["draw"] >= 0].groupby("draw"):
            boxes = [(r.x, r.y, r.w, r.h) for r in moved.itertuples()]
            nets = moved["net"].to_numpy()
            match = []
            for box in ref_boxes:
                scores = [iou(box, other) for other in boxes]
                best = int(np.argmax(scores)) if scores else -1
                match.append(best if best >= 0 and scores[best] >= 0.5 else -1)
            if against == "lane 1":
                exact = [m >= 0 and boxes[m] == box for m, box in zip(match, ref_boxes)]
                extra = [b for b in boxes if b not in ref_boxes]
                nearest = [max(range(len(ref_boxes)), key=lambda j: iou(e, ref_boxes[j])) for e in extra]
                for row in set(ref_row):
                    members = [i for i in range(len(ref_boxes)) if ref_row[i] == row]
                    touched = any(iou(e, ref_boxes[j]) > 0 and j in members for e, j in zip(extra, nearest))
                    rows_out.append({"image": image, "cluster": entry["cluster"], "draw": draw, "row": row,
                                     "unchanged": all(exact[i] for i in members) and not touched,
                                     "lost": sum(match[i] < 0 for i in members), "bands": len(members)})
            for i in range(len(ref_boxes)):
                j = first_i[ref_row[i]]
                if j is None or i == j or not (ref_net[i] > 0 and ref_net[j] > 0):
                    continue
                if against != "lane 1" and not np.isfinite(true_amount[i]):
                    continue
                if match[i] < 0 or match[j] < 0:
                    continue
                r0 = ref_net[i] / ref_net[j]
                r = nets[match[i]] / nets[match[j]]
                t = true_amount[i] / true_amount[j] if np.isfinite(true_amount[i]) and np.isfinite(true_amount[j]) else np.nan
                bands.append({"image": image, "cluster": entry["cluster"], "k": 0, "draw": draw, "row": ref_row[i], "lane": i,
                              "delta": 100 * (r / r0 - 1), "error": 100 * abs(r / t - 1) if np.isfinite(t) else np.nan,
                              "error0": 100 * abs(r0 / t - 1) if np.isfinite(t) else np.nan,
                              "step": step[i], "peak / noise": strength[i]})
    return finish(pd.DataFrame(bands)), pd.DataFrame(rows_out)


# ── Summaries ────────────────────────────────────────────────────────────────

def boot(frame: pd.DataFrame) -> tuple[tuple, tuple]:
    rng = np.random.default_rng(SEED)
    values = np.abs(frame["delta"].to_numpy())
    clusters = frame["cluster"].to_numpy()
    names = np.unique(clusters)
    parts = [values[clusters == n] for n in names]
    med, p90 = [], []
    if len(parts) == 0:
        return (np.nan, np.nan), (np.nan, np.nan)
    for _ in range(RESAMPLES):
        pick = rng.integers(0, len(names), len(names))
        sample = np.concatenate([parts[i] for i in pick])
        med.append(np.median(sample))
        p90.append(np.percentile(sample, 90))
    return (np.percentile(med, 2.5), np.percentile(med, 97.5)), (np.percentile(p90, 2.5), np.percentile(p90, 97.5))


def main() -> None:
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    routes = sys.argv[3] if len(sys.argv) > 3 else "ABCD"   # a subset only for a look before route A ends
    out.mkdir(parents=True, exist_ok=True)
    entries = {e["image"]: e for e in images(work)}
    summary, strength_lines, region_rows = [], [], []
    for subset in SETS:
        for against in (("lane 1", "strongest") if subset == "added" else ("lane 1",)):
            for route in [r for r in ROUTES if r in routes]:
                if route == "A":
                    frame, rows = changes_region(work, subset, entries, against)
                    if against == "lane 1":
                        rows["set"] = subset
                        region_rows.append(rows)
                else:
                    frame = changes_fixed(work, route, subset, entries, against)
                frame["set"], frame["route"], frame["against"] = subset, route, against
                tag = "" if against == "lane 1" else "_vs_strongest"
                frame.to_csv(out / f"changes_{route}_{subset.replace(' ', '_')}{tag}.csv.gz", index=False)
                for k, part in frame.groupby("k"):
                    missing = int(part["no value"].sum())
                    part = part[~part["no value"]]
                    if part.empty:
                        continue
                    (m_lo, m_hi), (p_lo, p_hi) = boot(part)
                    line = {"set": subset, "against": against, "route": route, "k": "±3 (uniform)" if route == "A" else k,
                            "band-draws": len(part), "no value": missing, "images": part["image"].nunique(),
                            "clusters": part["cluster"].nunique(),
                            "median |Δ| %": np.median(np.abs(part["delta"])), "median CI low": m_lo, "median CI high": m_hi,
                            "P90 |Δ| %": np.percentile(np.abs(part["delta"]), 90), "P90 CI low": p_lo, "P90 CI high": p_hi,
                            "error unmoved %": np.nan, "error moved %": np.nan,
                            "rows unchanged %": np.nan, "bands lost %": np.nan}
                    if part["error"].notna().any():
                        first = part.drop_duplicates(["image", "row", "lane"])
                        line["error unmoved %"] = np.nanmedian(first["error0"])
                        line["error moved %"] = np.nanmedian(part["error"])
                    if route == "A" and against == "lane 1":
                        line["rows unchanged %"] = 100 * rows["unchanged"].mean()
                        line["bands lost %"] = 100 * rows["lost"].sum() / rows["bands"].sum()
                    summary.append(line)
                    if subset == "added":
                        for step, group in part.groupby("step"):
                            first = group.drop_duplicates(["image", "row", "lane"])
                            strength_lines.append({"against": against, "route": route, "k": line["k"], "step": int(step),
                                                   "peak / noise (median)": float(np.nanmedian(group["peak / noise"])),
                                                   "bands": len(first),
                                                   "median |Δ| %": np.median(np.abs(group["delta"])),
                                                   "P90 |Δ| %": np.percentile(np.abs(group["delta"]), 90),
                                                   "error unmoved %": np.nanmedian(first["error0"]),
                                                   "error moved %": np.nanmedian(group["error"])})
                print(subset, against, route, flush=True)
    table = pd.DataFrame(summary)
    table.to_csv(out / "summary.csv", index=False)
    strength = pd.DataFrame(strength_lines)
    strength.to_csv(out / "added_by_strength.csv", index=False)
    if region_rows:
        pd.concat(region_rows).to_csv(out / "region_rows.csv.gz", index=False)
    write_markdown(table, strength, out)
    figure(table, out)


def number(value, digits=2) -> str:
    return "–" if not np.isfinite(value) else f"{value:.{digits}f}"


def write_markdown(table: pd.DataFrame, strength: pd.DataFrame, out: Path) -> None:
    lines = ["# Box-placement test on WB Analyzer Pro 1.1.0 (rules: PLAN.md)", "",
             "|Δ| = |lane ratio moved / lane ratio unmoved − 1| in %, each band against lane 1 of its row "
             "(added bands: also against the strongest band of the row, not in PLAN.md). "
             f"95% CI: cluster bootstrap ({RESAMPLES} resamples, seed {SEED}); clusters = design (made-up), "
             "source scan (added), scan (dev scans), blot (P1). Error = median |ratio / true ratio − 1| in %, "
             "unmoved → moved. 'No value': band-draws whose ratio could not be formed (left out).", ""]
    for key, text in ROUTES.items():
        lines.append(f"- {key}: {text}")
    lines += ["", "| Set | Against | Route | k | band-draws (no value) | images, clusters | median abs Δ % (95% CI) | "
              "P90 abs Δ % (95% CI) | rows unchanged % | bands lost % | error % unmoved → moved |",
              "|---|---|---|---|---|---|---|---|---|---|---|"]
    for _i, r in table.iterrows():
        err = f"{r['error unmoved %']:.2f} → {r['error moved %']:.2f}" if np.isfinite(r["error unmoved %"]) else "–"
        lines.append(f"| {r['set']} | {r['against']} | {r['route']} | {r['k']} | {r['band-draws']} ({r['no value']}) | "
                     f"{r['images']}, {r['clusters']} | {r['median |Δ| %']:.2f} ({r['median CI low']:.2f}–{r['median CI high']:.2f}) | "
                     f"{r['P90 |Δ| %']:.2f} ({r['P90 CI low']:.2f}–{r['P90 CI high']:.2f}) | "
                     f"{number(r['rows unchanged %'], 1)} | {number(r['bands lost %'], 1)} | {err} |")
    if len(strength):
        lines += ["", "## Added bands by strength (step 0 = peak 64 × pixel noise, each step half the one before)", "",
                  "| Against | Route | k | step | peak / noise (median) | bands | median abs Δ % | P90 abs Δ % | error % unmoved → moved |",
                  "|---|---|---|---|---|---|---|---|---|"]
        for _i, r in strength.sort_values(["against", "route", "k", "step"], key=lambda c: c.astype(str)).iterrows():
            lines.append(f"| {r['against']} | {r['route']} | {r['k']} | {r['step']} | {r['peak / noise (median)']:.1f} | {r['bands']} | "
                         f"{r['median |Δ| %']:.2f} | {r['P90 |Δ| %']:.2f} | {number(r['error unmoved %'])} → {number(r['error moved %'])} |")
    (out / "tables.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def figure(table: pd.DataFrame, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    table = table[table["against"] == "lane 1"]
    fig, axes = plt.subplots(1, 4, figsize=(13, 3.9), sharey=True)
    colours = {"A": "#1b7837", "B": "#2b5d8a", "C": "#b35806", "D": "#8e0152"}
    for axis, subset in zip(axes, SETS):
        part = table[table["set"] == subset]
        x = 0
        ticks, labels = [], []
        for route in ROUTES:
            for _i, line in part[part["route"] == route].iterrows():
                for value, low, high, marker in ((line["median |Δ| %"], line["median CI low"], line["median CI high"], "o"),
                                                 (line["P90 |Δ| %"], line["P90 CI low"], line["P90 CI high"], "^")):
                    axis.errorbar(x, max(value, 1e-3), yerr=[[max(value - low, 0)], [max(high - value, 0)]], fmt=marker,
                                  color=colours[route], ms=5, mfc="white" if marker == "^" else colours[route], capsize=2, lw=1)
                ticks.append(x)
                labels.append(f"{route}\n{'±3' if route == 'A' else line['k']}")
                x += 1
            x += 0.6
        axis.set_yscale("log")
        axis.set_xticks(ticks, labels, fontsize=7)
        axis.set_title(subset, fontsize=10)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("|Δ lane ratio| vs unmoved (%)\n● median   △ 90th percentile (95% CI)\n(a value of 0 is drawn at 0.001)")
    fig.suptitle("Box-placement test, WB Analyzer Pro 1.1.0: A app dragged region, B app boxes edited, "
                 "C ImageJ lane rectangles, D ImageJ base-line ends (k = shift in px)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "box_placement.png", dpi=200)


if __name__ == "__main__":
    main()
