"""Tables and figure of the box-placement test (PLAN.md, "What is reported").

    python benchmark/box_placement/summary.py WORK OUT_FOLDER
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
ROUTES = {"A": "App, Detect Band on a dragged region (sides -3..+3 px)",
          "B": "App, boxes edited (x, y, w, h each ±k)",
          "C": "ImageJ Gel Analyzer macro, lane rectangles (x each ±k, width ±k)",
          "D": "ImageJ Gel Analyzer, base-line ends (each ±k rows)"}


def read(work: Path, route: str, subset: str) -> pd.DataFrame:
    name = subset.replace(" ", "_")
    files = sorted((work / "out").glob(f"draws_{route}_{name}*.csv.gz"))
    frames = [pd.read_csv(f, dtype={"row": str}) for f in files if f.stat().st_size > 30]
    return pd.concat(frames, ignore_index=True)


def truth_of(entry: dict) -> dict:
    """(row, lane) -> true amount, and the box it was measured in, for the sets with truth."""
    return {(key, b[0]): (b[5], b[1:5]) for key, row in entry["rows"].items() for b in row}


# ── Routes B, C, D: the box identities are fixed ─────────────────────────────

def changes_fixed(work: Path, route: str, subset: str, entries: dict) -> pd.DataFrame:
    table = read(work, route, subset)
    if route == "C":
        table = table.rename(columns={"gel_dips": "value"})
    table = table[["image", "k", "draw", "row", "lane", "value"]]
    out = []
    for (image, row), group in table.groupby(["image", "row"], sort=False):
        entry = entries[image]
        order = [b[0] for b in entry["rows"][row]]           # lanes left to right
        first = order[0]
        truths = {b[0]: b[5] for b in entry["rows"][row]}
        wide = group.pivot_table(index=["k", "draw"], columns="lane", values="value")
        ref = wide.loc[(0, -1)]
        if not (ref[first] > 0):
            continue
        for lane in order[1:]:
            if not (ref[lane] > 0):
                continue
            r0 = ref[lane] / ref[first]
            r = wide[lane] / wide[first]
            t = truths[lane] / truths[first] if np.isfinite(truths[first]) else np.nan
            frame = pd.DataFrame({"k": [i[0] for i in wide.index], "draw": [i[1] for i in wide.index],
                                  "delta": 100 * (r.to_numpy() / r0 - 1),
                                  "error": 100 * np.abs(r.to_numpy() / t - 1) if np.isfinite(t) else np.nan})
            frame = frame[frame["draw"] >= 0]
            frame["error0"] = 100 * abs(r0 / t - 1) if np.isfinite(t) else np.nan
            frame[["image", "row", "lane", "cluster"]] = image, row, lane, entry["cluster"]
            frame["strength"] = entry.get("peak/noise", {}).get(lane, np.nan)
            out.append(frame)
    return pd.concat(out, ignore_index=True)


# ── Route A: boxes come from the app each time ───────────────────────────────

def iou(a, b) -> float:
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[0] + a[2], b[0] + b[2]), min(a[1] + a[3], b[1] + b[3])
    inter = max(0, x1 - x0) * max(0, y1 - y0)
    return inter / (a[2] * a[3] + b[2] * b[3] - inter) if inter else 0.0


def changes_region(work: Path, subset: str, entries: dict) -> tuple[pd.DataFrame, pd.DataFrame]:
    table = read(work, "A", subset)
    bands, rows_out = [], []
    for image, group in table.groupby("image", sort=True):
        entry = entries[image]
        truth = truth_of(entry)
        ref = group[group["draw"] == -1]
        ref_boxes = [(r.x, r.y, r.w, r.h) for r in ref.itertuples()]
        ref_net = ref["net"].to_numpy()
        ref_row = ref["row"].to_numpy()
        # lane 1 of each app row = its leftmost box
        first_of = {row: ref[ref["row"] == row]["x"].idxmin() for row in set(ref_row)}
        index_of = {idx: i for i, idx in enumerate(ref.index)}
        first_i = {row: index_of[idx] for row, idx in first_of.items()}
        # true amount of each reference box (made-up and added sets): the true band whose box centre it holds
        true_amount = np.full(len(ref_boxes), np.nan)
        strength = np.full(len(ref_boxes), np.nan)
        for i, (x, y, w, h) in enumerate(ref_boxes):
            for (row, lane), (amount, (bx, by, bw, bh)) in truth.items():
                cx, cy = bx + bw / 2, by + bh / 2
                if np.isfinite(amount) and x <= cx <= x + w and y <= cy <= y + h:
                    true_amount[i] = amount
                    strength[i] = entry.get("peak/noise", {}).get(lane, np.nan)
        for draw, moved in group[group["draw"] >= 0].groupby("draw"):
            boxes = [(r.x, r.y, r.w, r.h) for r in moved.itertuples()]
            nets = moved["net"].to_numpy()
            match = []
            for box in ref_boxes:
                scores = [iou(box, other) for other in boxes]
                best = int(np.argmax(scores)) if scores else -1
                match.append(best if best >= 0 and scores[best] >= 0.5 else -1)
            exact = [m >= 0 and boxes[m] == box for m, box in zip(match, ref_boxes)]
            extra = [b for b in boxes if b not in ref_boxes]
            for row in set(ref_row):
                members = [i for i in range(len(ref_boxes)) if ref_row[i] == row]
                touched = any(max((iou(e, ref_boxes[i]) for i in members), default=0) > 0
                              and max(range(len(ref_boxes)), key=lambda j: iou(e, ref_boxes[j])) in members for e in extra)
                rows_out.append({"image": image, "cluster": entry["cluster"], "draw": draw, "row": row,
                                 "unchanged": all(exact[i] for i in members) and not touched,
                                 "lost": sum(match[i] < 0 for i in members), "bands": len(members)})
            for i in range(len(ref_boxes)):
                j = first_i[ref_row[i]]
                if i == j or not (ref_net[i] > 0 and ref_net[j] > 0):
                    continue
                if match[i] < 0 or match[j] < 0:
                    continue
                r0 = ref_net[i] / ref_net[j]
                r = nets[match[i]] / nets[match[j]]
                t = true_amount[i] / true_amount[j] if np.isfinite(true_amount[i]) and np.isfinite(true_amount[j]) else np.nan
                bands.append({"image": image, "cluster": entry["cluster"], "k": 0, "draw": draw, "row": ref_row[i], "lane": i,
                              "delta": 100 * (r / r0 - 1), "error": 100 * abs(r / t - 1) if np.isfinite(t) else np.nan,
                              "error0": 100 * abs(r0 / t - 1) if np.isfinite(t) else np.nan, "strength": strength[i]})
    return pd.DataFrame(bands), pd.DataFrame(rows_out)


# ── Summaries ────────────────────────────────────────────────────────────────

def boot(frame: pd.DataFrame) -> tuple[tuple, tuple]:
    rng = np.random.default_rng(SEED)
    values = np.abs(frame["delta"].to_numpy())
    clusters = frame["cluster"].to_numpy()
    names = np.unique(clusters)
    parts = [values[clusters == n] for n in names]
    med, p90 = [], []
    for _ in range(RESAMPLES):
        pick = rng.integers(0, len(names), len(names))
        sample = np.concatenate([parts[i] for i in pick])
        med.append(np.median(sample))
        p90.append(np.percentile(sample, 90))
    return (np.percentile(med, 2.5), np.percentile(med, 97.5)), (np.percentile(p90, 2.5), np.percentile(p90, 97.5))


def main() -> None:
    work, out = Path(sys.argv[1]), Path(sys.argv[2])
    out.mkdir(parents=True, exist_ok=True)
    entries = {e["image"]: e for e in images(work)}
    summary, strength_lines, region_rows = [], [], []
    for subset in SETS:
        for route in ROUTES:
            if route == "A":
                frame, rows = changes_region(work, subset, entries)
                rows["set"] = subset
                region_rows.append(rows)
            else:
                frame = changes_fixed(work, route, subset, entries)
            frame["set"], frame["route"] = subset, route
            frame.to_csv(out / f"changes_{route}_{subset.replace(' ', '_')}.csv.gz", index=False)
            for k, part in frame.groupby("k"):
                (m_lo, m_hi), (p_lo, p_hi) = boot(part)
                line = {"set": subset, "route": route, "k": "-3..+3" if route == "A" else k,
                        "band-draws": len(part), "images": part["image"].nunique(), "clusters": part["cluster"].nunique(),
                        "median |Δ| %": np.median(np.abs(part["delta"])), "median CI low": m_lo, "median CI high": m_hi,
                        "P90 |Δ| %": np.percentile(np.abs(part["delta"]), 90), "P90 CI low": p_lo, "P90 CI high": p_hi,
                        "error unmoved %": np.nan, "error moved %": np.nan}
                if part["error"].notna().any():
                    first = part.drop_duplicates(["image", "row", "lane"])
                    line["error unmoved %"] = np.nanmedian(first["error0"])
                    line["error moved %"] = np.nanmedian(part["error"])
                if route == "A":
                    line["rows unchanged %"] = 100 * rows["unchanged"].mean()
                    line["bands lost %"] = 100 * rows["lost"].sum() / rows["bands"].sum()
                summary.append(line)
                if subset == "added":
                    for level, group in part.groupby("strength"):
                        strength_lines.append({"route": route, "k": line["k"], "peak / noise": level,
                                               "bands": group.drop_duplicates(["image", "row", "lane"]).shape[0],
                                               "median |Δ| %": np.median(np.abs(group["delta"])),
                                               "P90 |Δ| %": np.percentile(np.abs(group["delta"]), 90),
                                               "error unmoved %": np.nanmedian(group.drop_duplicates(["image", "row", "lane"])["error0"]),
                                               "error moved %": np.nanmedian(group["error"])})
            print(subset, route, flush=True)
    table = pd.DataFrame(summary)
    table.to_csv(out / "summary.csv", index=False)
    pd.DataFrame(strength_lines).to_csv(out / "added_by_strength.csv", index=False)
    pd.concat(region_rows).to_csv(out / "region_rows.csv.gz", index=False)
    write_markdown(table, pd.DataFrame(strength_lines), out)
    figure(table, out)


def write_markdown(table: pd.DataFrame, strength: pd.DataFrame, out: Path) -> None:
    lines = ["# Box-placement test on WB Analyzer Pro 1.1.0 (rules: PLAN.md)", "",
             "|Δ| = |lane ratio moved / lane ratio unmoved - 1| in %, lanes 2..n against lane 1 of their row. "
             f"95% CI: cluster bootstrap ({RESAMPLES} resamples, seed {SEED}), clusters = design (made-up), source scan (added), "
             "scan (dev scans), blot (P1). Error = median |ratio / true ratio - 1| in %.", ""]
    for key, text in ROUTES.items():
        lines.append(f"- {key}: {text}")
    lines += ["", "| Set | Route | k | band-draws (images, clusters) | median abs Δ % (95% CI) | P90 abs Δ % (95% CI) | "
              "rows unchanged % | bands lost % | error unmoved → moved % |", "|---|---|---|---|---|---|---|---|---|"]
    for r in table.itertuples():
        rows = f"{r._15:.1f}" if hasattr(r, "_15") and pd.notna(getattr(r, "_15", np.nan)) else "–"
        lost = f"{r._16:.1f}" if hasattr(r, "_16") and pd.notna(getattr(r, "_16", np.nan)) else "–"
        err = f"{r._13:.2f} → {r._14:.2f}" if pd.notna(r._13) else "–"
        lines.append(f"| {r.set} | {r.route} | {r.k} | {r._4} ({r.images}, {r.clusters}) | "
                     f"{r._7:.2f} ({r._8:.2f}–{r._9:.2f}) | {r._10:.2f} ({r._11:.2f}–{r._12:.2f}) | {rows} | {lost} | {err} |")
    lines += ["", "## Added bands by strength (peak / pixel noise)", "",
              "| Route | k | peak / noise | bands | median abs Δ % | P90 abs Δ % | error unmoved → moved % |", "|---|---|---|---|---|---|---|"]
    for r in strength.sort_values(["route", "k", "peak / noise"], ascending=[True, True, False]).itertuples():
        lines.append(f"| {r.route} | {r.k} | {r._3:g} | {r.bands} | {r._5:.2f} | {r._6:.2f} | {r._7:.2f} → {r._8:.2f} |")
    (out / "tables.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


def figure(table: pd.DataFrame, out: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    fig, axes = plt.subplots(1, 4, figsize=(13, 3.8), sharey=True)
    colours = {"A": "#1b7837", "B": "#2b5d8a", "C": "#b35806", "D": "#8e0152"}
    for axis, subset in zip(axes, SETS):
        part = table[table["set"] == subset]
        x = 0
        ticks, labels = [], []
        for route in ROUTES:
            for line in part[part["route"] == route].itertuples():
                for value, low, high, marker in ((line._7, line._8, line._9, "o"), (line._10, line._11, line._12, "^")):
                    axis.errorbar(x, value, yerr=[[value - low], [high - value]], fmt=marker, color=colours[route],
                                  ms=5, mfc="white" if marker == "^" else colours[route], capsize=2, lw=1)
                ticks.append(x); labels.append(f"{route}\n{line.k if route != 'A' else '±3'}")
                x += 1
            x += 0.6
        axis.set_yscale("log")
        axis.set_xticks(ticks, labels, fontsize=7)
        axis.set_title(subset, fontsize=10)
        axis.spines[["top", "right"]].set_visible(False)
    axes[0].set_ylabel("|Δ lane ratio| vs unmoved (%)\n● median   △ 90th percentile")
    fig.suptitle("Box-placement test, WB Analyzer Pro 1.1.0: A app region, B app boxes, C ImageJ rectangles, D ImageJ base-line ends "
                 "(k = shift in px)", fontsize=9)
    fig.tight_layout()
    fig.savefig(out / "box_placement.png", dpi=200)


if __name__ == "__main__":
    main()
