"""Box-placement test (Protocol 3 Part B), by the rules of PLAN.md.

    python benchmark/box_placement/box_placement.py WORK STEP [--part I/N]

WORK holds the images (not in the repository):
  syn/        the made-up blots (make_synthetic.py WORK/syn 4)
  raw_tif/    the 24 raw dev scans as TIFF (export_raw_tifs.py), scn/ the .scn themselves
  added/      the added-band images (three_ways.add_known_bands, checked against added.csv)
  p1_scn/, p1_tif/   the 12 P1 blots (.scn, and their pixels as plain TIFF)
  out/p1_app.csv     the app's P1 boxes (p1_app.py)
STEP: region (route A, real window), edited (B), imagej (C), ends (D), all-fast (B, C, D).
Raw draws go to WORK/out/draws_<route>_<set>.csv.gz; summary.py makes the tables.
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "benchmark"))
sys.path.insert(0, str(HERE))

RESULTS = ROOT / "benchmark" / "results" / "imagej_three_ways_v1.1.0"
SEED = 20270101
SIZES = (1, 2, 3)
DRAWS_REGION, DRAWS = 100, 200
IJ = Path(os.environ.get("IJ_JAR", "/home/claude/tools/ij-1.54p.jar"))
MACRO = ROOT / "benchmark" / "imagej_three_ways.ijm"


# ── The images and their reference boxes ─────────────────────────────────────

def images(work: Path) -> list[dict]:
    """One entry per image: set, name, cluster, tif, scn (for the window), rows, truth.

    ``rows``: {row key: [(lane, x, y, w, h, true or nan), ...] left to right}.
    """
    import three_ways

    out = []
    syn = pd.read_csv(RESULTS / "syn.csv").dropna(subset=["x"])
    for name, blot in syn.groupby("image", sort=True):
        rows = {}
        for key, row in blot.groupby("name"):
            row = row.sort_values("x")
            rows[key] = [(int(b.lane), int(b.x), int(b.y), int(b.w), int(b.h), float(b.true)) for b in row.itertuples()]
        out.append({"set": "made-up", "image": name, "cluster": name.split("_r")[0][:3],
                    "tif": work / "syn" / f"{name}.tif", "open": work / "syn" / f"{name}.tif", "rows": rows})
    added = three_ways.with_known_amount(pd.read_csv(RESULTS / "added.csv"))
    real = pd.read_csv(RESULTS / "real.csv")
    for name, row in added.groupby("image", sort=True):
        row = row.sort_values("x")
        scan = row["scan"].iloc[0]
        others = real[real["image"] == scan][["x", "y", "w", "h"]].values.tolist()
        out.append({"set": "added", "image": name, "cluster": scan[:2],
                    "tif": work / "added" / f"{name}.tif", "open": work / "added" / f"{name}.tif",
                    "rows": {"1": [(int(b.lane), int(b.x), int(b.y), int(b.w), int(b.h), float(b.true)) for b in row.itertuples()]},
                    "others": others, "peak/noise": dict(zip(row["lane"], row["peak / noise"])),
                    "step": dict(zip(row["lane"], row["step"]))})
    for name, blot in real.groupby("image", sort=True):
        rows = {}
        for key, row in blot.groupby("row"):
            row = row.sort_values("x")
            rows[str(key)] = [(int(b.lane), int(b.x), int(b.y), int(b.w), int(b.h), np.nan) for b in row.itertuples()]
        out.append({"set": "dev scans", "image": name, "cluster": name[:2],
                    "tif": work / "raw_tif" / f"{name}.tif", "open": work / "scn" / f"{name}.scn", "rows": rows})
    p1 = pd.read_csv(work / "out" / "p1_app.csv").dropna(subset=["lane"])
    for name, blot in p1.groupby("blot", sort=True):
        rows = {}
        for key, row in blot.groupby("row"):
            row = row.sort_values("x")
            rows[key] = [(int(b.lane), int(b.x), int(b.y), int(b.w), int(b.h), np.nan) for b in row.itertuples()]
        out.append({"set": "P1", "image": name, "cluster": name,
                    "tif": work / "p1_tif" / f"{name}.tif", "open": work / "p1_scn" / f"{name}.scn", "rows": rows})
    return out


def rng_for(route: str, subset: str) -> np.random.Generator:
    """One generator per route and set (PLAN.md), independent of the others."""
    return np.random.default_rng(SEED)


def signs(rng: np.random.Generator, shape) -> np.ndarray:
    return np.where(rng.random(shape) < 0.5, -1, 1)


# ── Route A: Detect Band on a dragged region, in the real window ─────────────

def reference_regions(entry: dict, shape: tuple[int, int]) -> list[tuple[int, int, int, int]]:
    """PLAN.md: the unmoved region of each row, top to bottom."""
    if entry["set"] == "P1":
        from p1_app import REGIONS

        return sorted((region for _l, region, _n, _r in REGIONS[entry["image"]]), key=lambda r: r[1])
    high, wide = shape
    rows = list(entry["rows"].values())
    all_boxes = [(b[1], b[2], b[3], b[4], i) for i, row in enumerate(rows) for b in row]
    others_fixed = [(x, y, w, h, -1) for x, y, w, h in entry.get("others", [])]
    regions = []
    for i, row in enumerate(rows):
        xs0 = min(b[1] for b in row); xs1 = max(b[1] + b[3] for b in row)
        ys0 = min(b[2] for b in row); ys1 = max(b[2] + b[4] for b in row)
        pad_x = round(0.5 * float(np.median([b[3] for b in row])))
        pad_y = round(0.5 * float(np.median([b[4] for b in row])))
        x0, x1, y0, y1 = xs0 - pad_x, xs1 + pad_x, ys0 - pad_y, ys1 + pad_y
        for ox, oy, ow, oh, j in all_boxes + others_fixed:
            if j == i:
                continue
            if ox < x1 and ox + ow > x0:          # above or below, across the region's width
                if oy + oh <= ys0:
                    y0 = max(y0, min(ys0, oy + oh + 4))
                elif oy >= ys1:
                    y1 = min(y1, max(ys1, oy - 4))
            if oy < y1 and oy + oh > y0:          # beside it
                if ox + ow <= xs0:
                    x0 = max(x0, min(xs0, ox + ow + 4))
                elif ox >= xs1:
                    x1 = min(x1, max(xs1, ox - 4))
        regions.append((max(0, x0), max(0, y0), min(wide, x1), min(high, y1)))
    return sorted(regions, key=lambda r: r[1])


def region_count(entry: dict) -> int:
    if entry["set"] == "P1":
        from p1_app import REGIONS

        return len(REGIONS[entry["image"]])
    return len(entry["rows"])


def route_a(work: Path, part: int, parts: int) -> None:
    from app_window import AppWindow

    entries = images(work)
    win = AppWindow()
    for subset in ("made-up", "added", "dev scans", "P1"):
        target = work / "out" / f"draws_A_{subset.replace(' ', '_')}.part{part}of{parts}.csv.gz"
        if target.exists():
            continue
        chosen = [e for e in entries if e["set"] == subset]
        rng = rng_for("A", subset)
        # every image's draws are made (so the draws do not depend on how the work is split)
        shifts = {e["image"]: rng.integers(-3, 4, size=(DRAWS_REGION, region_count(e), 4)) for e in chosen}
        lines = []
        for number, entry in enumerate(chosen):
            if number % parts != part:
                continue
            # one file per image, so that a stopped run goes on where it stopped (same draws)
            kept = work / "out" / "A_images" / f"{subset.replace(' ', '_')}__{entry['image']}.csv.gz"
            if kept.exists():
                lines.extend(pd.read_csv(kept, dtype={"row": str}).to_dict("records"))
                continue
            first = len(lines)
            high, wide = np.array(Image.open(entry["tif"])).shape
            regions = reference_regions(entry, (high, wide))
            moves = shifts[entry["image"]]
            win.open(entry["open"])

            def run(regs):
                win.clear()
                for x0, y0, x1, y1 in regs:
                    win.drag(x0, y0, x1, y1)
                return win.boxes()

            # the draws done so far are kept too (the cloud machine stops a run after some minutes)
            partial, mark = kept.with_suffix(".partial.csv"), kept.with_suffix(".done")
            kept.parent.mkdir(exist_ok=True)
            done = int(mark.read_text()) if mark.exists() and partial.exists() else -2
            if done >= -1:
                old = pd.read_csv(partial, dtype={"row": str})
                lines.extend(old[old["draw"] <= done].to_dict("records"))
            elif partial.exists():
                partial.unlink()
            ref = []
            for draw in range(done + 1, DRAWS_REGION):
                before = len(lines)
                if draw < 0:
                    got = ref = run(regions)
                else:
                    moved = []
                    for (x0, y0, x1, y1), (a, b, c, d) in zip(regions, moves[draw]):
                        moved.append((max(0, x0 + a), max(0, y0 + b), min(wide, x1 + c), min(high, y1 + d)))
                    got = run(moved)
                for box in got:
                    lines.append({"image": entry["image"], "draw": draw, **box})
                if draw == done + 1 and done >= -1:      # rows of a draw that was cut off: written again below
                    pd.DataFrame(lines[first:before]).to_csv(partial, index=False)
                if len(lines) > before:
                    pd.DataFrame(lines[before:]).to_csv(partial, mode="a", index=False, header=not partial.exists())
                mark.write_text(str(draw))
            pd.DataFrame(lines[first:]).to_csv(kept.with_suffix(".tmp.gz"), index=False)
            kept.with_suffix(".tmp.gz").rename(kept)
            partial.unlink()
            mark.unlink()
            print(subset, entry["image"], len(ref), "boxes", flush=True)
        pd.DataFrame(lines).to_csv(target, index=False)


# ── Route B: boxes edited by hand, measured by the app's code ────────────────

def route_b(work: Path) -> None:
    import three_ways

    for subset in ("made-up", "added", "dev scans", "P1"):
        target = work / "out" / f"draws_B_{subset.replace(' ', '_')}.csv.gz"
        if target.exists():
            continue
        rng = rng_for("B", subset)
        lines = []
        for entry in [e for e in images(work) if e["set"] == subset]:
            pixels = np.array(Image.open(entry["tif"]))
            keys = list(entry["rows"])
            boxes = np.array([[b[1], b[2], b[3], b[4]] for k in keys for b in entry["rows"][k]], float)
            ids = [(k, b[0]) for k in keys for b in entry["rows"][k]]
            sizes = [len(entry["rows"][k]) for k in keys]

            def measure(all_boxes):
                rows, start = [], 0
                for n in sizes:
                    rows.append([tuple(v) for v in all_boxes[start:start + n]])
                    start += n
                return [v for row in three_ways.app_measure(pixels, rows) for v in row]

            for (row, lane), value in zip(ids, measure(boxes)):
                lines.append({"image": entry["image"], "k": 0, "draw": -1, "row": row, "lane": lane, "value": value})
            for k in SIZES:
                for draw in range(DRAWS):
                    moved = boxes + k * signs(rng, boxes.shape)
                    moved[:, 2:] = np.maximum(moved[:, 2:], 2)
                    for (row, lane), value in zip(ids, measure(moved)):
                        lines.append({"image": entry["image"], "k": k, "draw": draw, "row": row, "lane": lane, "value": value})
            print("B", subset, entry["image"], flush=True)
        pd.DataFrame(lines).to_csv(target, index=False)


# ── Route C: ImageJ lane rectangles, in the macro ────────────────────────────

def run_macro(listing: pd.DataFrame, folder: Path, scratch: Path) -> pd.DataFrame:
    boxes, out = scratch.with_suffix(".boxes.csv"), scratch.with_suffix(".ij.csv")
    listing[["image", "row", "lane", "x", "y", "w", "h"]].to_csv(boxes, index=False)
    command = ["java", "-jar", str(IJ), "-batch", str(MACRO), f"{boxes}|{folder}|{out}"]
    if not os.environ.get("DISPLAY"):
        command = ["xvfb-run", "-a", *command]
    subprocess.run(command, check=True, timeout=3600, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    result = pd.read_csv(out, dtype={"row": str})
    boxes.unlink()
    out.unlink()
    return result


def route_c(work: Path, part: int, parts: int) -> None:
    scratch = work / "scratch"
    scratch.mkdir(exist_ok=True)
    for subset in ("made-up", "added", "dev scans", "P1"):
        target = work / "out" / f"draws_C_{subset.replace(' ', '_')}.part{part}of{parts}.csv.gz"
        if target.exists():
            continue
        rng = rng_for("C", subset)
        chosen = [e for e in images(work) if e["set"] == subset]
        plans = {}
        for entry in chosen:   # all draws first, so they do not depend on the split
            keys = list(entry["rows"])
            plans[entry["image"]] = {k: [(signs(rng, (DRAWS, len(entry["rows"][key]))), signs(rng, DRAWS)) for key in keys]
                                     for k in SIZES}
        results = []
        for number, entry in enumerate(chosen):
            if number % parts != part:
                continue
            lines = []
            file = entry["tif"].name
            for row_number, key in enumerate(entry["rows"]):
                row = entry["rows"][key]
                for lane, x, y, w, h, _true in row:
                    lines.append({"image": file, "row": f"0|-1|{key}", "lane": lane, "x": x, "y": y, "w": w, "h": h})
                for k in SIZES:
                    moves, widths = plans[entry["image"]][k][row_number]
                    for draw in range(DRAWS):
                        for i, (lane, x, y, w, h, _true) in enumerate(row):
                            lines.append({"image": file, "row": f"{k}|{draw}|{key}", "lane": lane,
                                          "x": x + k * moves[draw, i], "y": y, "w": max(2, w + k * widths[draw]), "h": h})
            # The macro builds its output as one string: calls of at most 600 boxes keep that quick.
            listing = pd.DataFrame(lines)
            got = pd.concat([run_macro(listing.iloc[start:start + 600], entry["tif"].parent,
                                       scratch / f"{subset[:3]}_{entry['image']}_{part}_{start}")
                             for start in range(0, len(listing), 600)], ignore_index=True)
            parts_of = got["row"].str.split("|", expand=True)
            got["k"], got["draw"], got["row"] = parts_of[0].astype(int), parts_of[1].astype(int), parts_of[2]
            got["image"] = entry["image"]
            results.append(got[["image", "k", "draw", "row", "lane", "gel_dips", "dip_above", "dip_below", "rb50", "box_minus_bg"]])
            print("C", subset, entry["image"], flush=True)
        pd.concat(results).to_csv(target, index=False) if results else pd.DataFrame().to_csv(target, index=False)


# ── Route D: the ends of the base line ───────────────────────────────────────

def lane_profile(pixels: np.ndarray, x: int, w: int) -> np.ndarray:
    """The macro's profile: the rectangle (x, 0, w, H) averaged across, row by row."""
    return pixels[:, x:x + w].astype(float).mean(axis=1)


def dip_area(p: np.ndarray, above: int, below: int, w: int) -> float:
    """The macro's area: straight line from the smoothed curve at one dip to the other."""
    n = len(p)
    s = (np.r_[p[0], p[:-1]] + 2 * p + np.r_[p[1:], p[-1]]) / 4
    k = np.arange(above, below + 1)
    base = s[above] + (s[below] - s[above]) * (k - above) / max(1, below - above)
    return float(np.clip(p[k] - base, 0, None).sum() * w)


def route_d(work: Path) -> None:
    for subset in ("made-up", "added", "dev scans", "P1"):
        target = work / "out" / f"draws_D_{subset.replace(' ', '_')}.csv.gz"
        if target.exists():
            continue
        unmoved = pd.concat(pd.read_csv(f, dtype={"row": str}) for f in sorted((work / "out").glob(
            f"draws_C_{subset.replace(' ', '_')}.part*.csv.gz")))
        unmoved = unmoved[unmoved["k"] == 0].set_index(["image", "row", "lane"])
        rng = rng_for("D", subset)
        lines, worst = [], 0.0
        for entry in [e for e in images(work) if e["set"] == subset]:
            pixels = np.array(Image.open(entry["tif"]))
            for key, row in entry["rows"].items():
                ends = []
                for lane, x, y, w, h, _true in row:
                    line = unmoved.loc[(entry["image"], key, lane)]
                    p = lane_profile(pixels, x, w)
                    above, below = int(line["dip_above"]), int(line["dip_below"])
                    value = dip_area(p, above, below, w)
                    if line["gel_dips"] > 0:
                        worst = max(worst, abs(value / line["gel_dips"] - 1))
                    lines.append({"image": entry["image"], "k": 0, "draw": -1, "row": key, "lane": lane, "value": value})
                    ends.append((lane, p, above, below, w))
                for k in SIZES:
                    moves = signs(rng, (DRAWS, len(row), 2))
                    for draw in range(DRAWS):
                        for i, (lane, p, above, below, w) in enumerate(ends):
                            a = int(np.clip(above + k * moves[draw, i, 0], 0, len(p) - 1))
                            b = int(np.clip(below + k * moves[draw, i, 1], 0, len(p) - 1))
                            if b <= a:
                                a, b = above, below
                            lines.append({"image": entry["image"], "k": k, "draw": draw, "row": key, "lane": lane,
                                          "value": dip_area(p, a, b, w)})
        print(f"D {subset}: largest difference of the Python area from the macro at zero shift {worst:.2e}", flush=True)
        (work / "out" / f"port_check_D_{subset.replace(' ', '_')}.txt").write_text(f"{worst:.6e}\n")
        pd.DataFrame(lines).to_csv(target, index=False)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("step", choices=["region", "edited", "imagej", "ends", "all-fast"])
    parser.add_argument("--part", default="0/1")
    arguments = parser.parse_args()
    part, parts = (int(v) for v in arguments.part.split("/"))
    import logging

    logging.disable(logging.CRITICAL)
    if arguments.step == "region":
        route_a(arguments.work, part, parts)
    if arguments.step in ("edited", "all-fast"):
        route_b(arguments.work)
    if arguments.step in ("imagej", "all-fast"):
        route_c(arguments.work, part, parts)
    if arguments.step in ("ends", "all-fast"):
        route_d(arguments.work)


if __name__ == "__main__":
    main()
