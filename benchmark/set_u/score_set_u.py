"""Score Detect Band boxes against marked band centres (Protocol 4, set U). Rules: PLAN.md.

    python score_set_u.py --marks MARKS_DIR --boxes batch_bands.csv --summary batch_summary.csv --out OUT
                          [--sources set_U_candidates.csv]

Needs numpy and pandas only. Reads no image.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

TOLERANCE = 2.0          # px a marked centre may lie outside a box and still count as in it (PLAN.md)
SENSITIVITY = (0.0, 4.0)
SEED = 20270102
RESAMPLES = 2000


def load_marks(folder: Path) -> dict:
    marks = {}
    for path in sorted(folder.glob("*.json")):
        if path.name == "LOCKED.json":
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        points = []
        for row in data.get("rows", []):
            for p in row.get("points", []):
                points.append({"mrow": int(row["row"]), "doubtful": bool(row.get("uncertain")),
                               "x": float(p["x"]), "y": float(p["y"]), "not_visible": bool(p.get("not_visible"))})
        entry = {"id": data["id"], "no_band": bool(data.get("no_measurable_band")), "points": points}
        marks[data["id"]] = entry
        marks[Path(data["file"]).stem] = entry       # the practice marks are keyed by file name
    return marks


def score_scan(points: list, boxes: pd.DataFrame, tolerance: float) -> tuple[list, list]:
    """Returns the marks with their status and the boxes with theirs."""
    bx = boxes[["Box x", "Box y", "Box width", "Box height"]].to_numpy(float) if len(boxes) else np.zeros((0, 4))
    inside = np.zeros((len(points), len(bx)), bool)
    assigned = [-1] * len(points)
    for i, p in enumerate(points):
        best = None
        for j, (x, y, w, h) in enumerate(bx):
            # a box covers pixel columns x .. x+w-1, that is x-0.5 .. x+w-0.5 in centre coordinates
            if x - 0.5 - tolerance <= p["x"] <= x + w - 0.5 + tolerance and y - 0.5 - tolerance <= p["y"] <= y + h - 0.5 + tolerance:
                inside[i, j] = True
                d = ((p["x"] - (x + (w - 1) / 2)) / w) ** 2 + ((p["y"] - (y + (h - 1) / 2)) / h) ** 2
                if best is None or d < best[0]:
                    best = (d, j)
        if best:
            assigned[i] = best[1]
    held = {j: [i for i, a in enumerate(assigned) if a == j] for j in range(len(bx))}
    mark_rows = []
    for i, p in enumerate(points):
        j = assigned[i]
        status = "no box" if j < 0 else ("own box" if len(held[j]) == 1 else "shares a box")
        mark_rows.append({**p, "status": status, "box": j, "app row": int(boxes.iloc[j]["Row"]) if j >= 0 else -1})
    # the marked row an app row belongs to: the one with most of its marks in that app row's boxes
    of_app_row = {}
    for app_row in sorted(set(boxes["Row"])) if len(boxes) else []:
        counts = pd.Series([m["mrow"] for m in mark_rows if m["app row"] == app_row]).value_counts()
        of_app_row[int(app_row)] = int(counts.index[0]) if len(counts) else -1
    box_rows = []
    for j in range(len(bx)):
        if len(held[j]) == 1:
            status = "on one band"
        elif len(held[j]) > 1:
            status = "on several bands"
        else:
            status = "second box on a band" if inside[:, j].any() else "on no band"
        app_row = int(boxes.iloc[j]["Row"])
        box_rows.append({"box": j, "app row": app_row, "marked row": of_app_row[app_row], "status": status,
                         "x": bx[j][0], "y": bx[j][1], "w": bx[j][2], "h": bx[j][3]})
    return mark_rows, box_rows


def row_results(scan: str, mark_rows: list, box_rows: list, need_not_visible: bool = False) -> list:
    out = []
    for mrow in sorted({m["mrow"] for m in mark_rows}):
        mine = [m for m in mark_rows if m["mrow"] == mrow]
        counted = [m for m in mine if need_not_visible or not m["not_visible"]]
        if not counted:
            continue
        own = sum(m["status"] == "own box" for m in counted)
        shared = sum(m["status"] == "shares a box" for m in counted)
        none = sum(m["status"] == "no box" for m in counted)
        extra = sum(b["marked row"] == mrow and b["status"] in ("on no band", "second box on a band") for b in box_rows)
        app_rows = {m["app row"] for m in mine if m["app row"] >= 0}
        boxes_in_row = sum(b["app row"] in app_rows for b in box_rows)
        if own == len(counted) and extra == 0:
            result = "All boxed"
        elif own < len(counted) / 2:
            result = "Failed"
        else:
            result = "Part"
        out.append({"scan": scan, "marked row": mrow, "doubtful": mine[0]["doubtful"], "bands": len(counted),
                    "not visible": sum(m["not_visible"] for m in mine), "own box": own, "shares a box": shared,
                    "no box": none, "extra boxes": extra, "app rows": len(app_rows),
                    "lane count right": boxes_in_row == len(mine), "result": result})
    return out


def interval(scans: list, value) -> tuple[float, float, float]:
    """value(list of scans) -> number; percentile bootstrap over scans."""
    rng = np.random.default_rng(SEED)
    point = value(scans)
    draws = [value([scans[i] for i in rng.integers(0, len(scans), len(scans))]) for _ in range(RESAMPLES)]
    draws = [d for d in draws if np.isfinite(d)]
    return point, float(np.percentile(draws, 2.5)), float(np.percentile(draws, 97.5))


def share(numerator: float, denominator: float) -> float:
    return 100 * numerator / denominator if denominator else float("nan")


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--marks", type=Path, required=True)
    parser.add_argument("--boxes", type=Path, required=True)
    parser.add_argument("--summary", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--only-marked", action="store_true", help="score only the scans that have marks (practice)")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    marks = load_marks(args.marks)
    boxes = pd.read_csv(args.boxes, encoding="utf-8-sig")
    boxes["scan"] = [Path(str(name)).stem for name in boxes["Image"]]
    summary = pd.read_csv(args.summary, encoding="utf-8-sig")
    summary["scan"] = [Path(str(name).replace("\\", "/")).stem for name in summary["Input"]]
    scans = sorted(summary["scan"])
    missing = sorted({e["id"] for e in marks.values()} - {marks[s]["id"] for s in scans if s in marks})
    if args.only_marked:
        scans = [s for s in scans if s in marks]
    not_marked = [s for s in scans if s not in marks]
    if not_marked or (missing and not args.only_marked):
        raise SystemExit(f"scans and marks do not match: no marks for {not_marked}, no run for {missing}")
    source = {}
    if args.sources:
        listing = pd.read_csv(args.sources, encoding="utf-8-sig")
        source = dict(zip(listing["ID"], listing["Source"]))

    per_tolerance = {}
    for tolerance in (TOLERANCE, *SENSITIVITY):
        all_marks, all_boxes, all_rows, all_rows_nv, per_scan = [], [], [], [], {}
        for scan in scans:
            entry = marks[scan]
            mine = boxes[boxes["scan"] == scan].reset_index(drop=True)
            mark_rows, box_rows = score_scan(entry["points"], mine, tolerance)
            rows = row_results(scan, mark_rows, box_rows)
            status = str(summary.loc[summary["scan"] == scan, "Status"].iloc[0])
            unmarked_rows = sorted({b["app row"] for b in box_rows if b["marked row"] < 0})
            per_scan[scan] = {"scan": scan, "id": entry["id"], "source": source.get(entry["id"], ""), "status": status,
                              "no band marked": entry["no_band"], "marked rows": len({m['mrow'] for m in mark_rows}),
                              "bands": sum(not m["not_visible"] for m in mark_rows), "boxes": len(box_rows),
                              "boxes on no band": sum(b["status"] == "on no band" for b in box_rows),
                              "boxes on no band, in a marked row": sum(b["status"] == "on no band" and b["marked row"] >= 0 for b in box_rows),
                              "app rows with no marked row": len(unmarked_rows),
                              "boxes in app rows with no marked row": sum(b["marked row"] < 0 for b in box_rows),
                              "rows": rows, "marks": mark_rows}
            all_marks += [{"scan": scan, **m} for m in mark_rows]
            all_boxes += [{"scan": scan, **b} for b in box_rows]
            all_rows += rows
            all_rows_nv += row_results(scan, mark_rows, box_rows, need_not_visible=True)
        per_tolerance[tolerance] = (all_marks, all_boxes, all_rows, all_rows_nv, per_scan)

    all_marks, all_boxes, all_rows, all_rows_nv, per_scan = per_tolerance[TOLERANCE]
    pd.DataFrame(all_marks).to_csv(args.out / "marks_scored.csv", index=False)
    pd.DataFrame(all_boxes).to_csv(args.out / "boxes_scored.csv", index=False)
    pd.DataFrame(all_rows).to_csv(args.out / "rows_scored.csv", index=False)
    pd.DataFrame([{k: v for k, v in s.items() if k not in ("rows", "marks")} for s in per_scan.values()]).to_csv(args.out / "scans_scored.csv", index=False)

    def rows_of(chosen, doubtful=False, which=None):
        return [r for s in chosen for r in (which[s["scan"]]["rows"] if which else s["rows"]) if r["doubtful"] == doubtful]

    def marks_of(chosen, doubtful=False, not_visible=False):
        return [m for s in chosen for m in s["marks"] if m["doubtful"] == doubtful and m["not_visible"] == not_visible]

    lines = ["# Detect Band on the test set, scored by script (rules: PLAN.md)", "",
             f"Scans: {len(scans)}. A marked centre counts as in a box when it lies in the box or at most {TOLERANCE:g} px outside it. "
             f"95% CI: bootstrap over scans ({RESAMPLES} resamples, seed {SEED}).", ""]

    def block(title: str, chosen: list, doubtful: bool = False) -> None:
        rows = rows_of(chosen, doubtful)
        bands = marks_of(chosen, doubtful)
        lines.extend([f"## {title}", "", f"Scans {len(chosen)}, band rows {len(rows)}, visible bands {len(bands)}.", "",
                      "| Measure | Count | % (95% CI) |", "|---|---|---|"])
        if not rows:
            lines.append("| (no row) | | |")
            lines.append("")
            return
        for name in ("All boxed", "Part", "Failed"):
            p, lo, hi = interval(chosen, lambda c: share(sum(r["result"] == name for r in rows_of(c, doubtful)), len(rows_of(c, doubtful))))
            lines.append(f"| Rows: {name} | {sum(r['result'] == name for r in rows)} of {len(rows)} | {p:.1f} ({lo:.1f}–{hi:.1f}) |")
        for name in ("own box", "shares a box", "no box"):
            p, lo, hi = interval(chosen, lambda c: share(sum(m["status"] == name for m in marks_of(c, doubtful)), len(marks_of(c, doubtful))))
            lines.append(f"| Visible bands: {name} | {sum(m['status'] == name for m in bands)} of {len(bands)} | {p:.1f} ({lo:.1f}–{hi:.1f}) |")
        p, lo, hi = interval(chosen, lambda c: share(sum(r["lane count right"] for r in rows_of(c, doubtful)), len(rows_of(c, doubtful))))
        lines.append(f"| Rows with the right number of boxes | {sum(r['lane count right'] for r in rows)} of {len(rows)} | {p:.1f} ({lo:.1f}–{hi:.1f}) |")
        lines.append("")

    everything = list(per_scan.values())
    block("Main result: rows not flagged doubtful", everything)
    groups = sorted({s["source"] for s in everything if s["source"]})
    for group in groups if len(groups) > 1 else []:
        block(f"By source: {group}", [s for s in everything if s["source"] == group])
    block("Rows flagged doubtful (reported apart)", everything, doubtful=True)

    lines += ["## Per scan", "", "| Measure | Value |", "|---|---|"]
    for name in ("boxes on no band", "boxes on no band, in a marked row", "app rows with no marked row", "boxes in app rows with no marked row"):
        values = [s[name] for s in everything]
        p, lo, hi = interval(everything, lambda c: float(np.mean([s[name] for s in c])))
        lines.append(f"| {name[0].upper() + name[1:]}: total; mean per scan (95% CI); scans with any | {sum(values)}; {p:.2f} ({lo:.2f}–{hi:.2f}); {sum(v > 0 for v in values)} of {len(values)} |")
    lines.append(f"| Scans with bands marked on which nothing was boxed | {sum(s['boxes'] == 0 and s['bands'] > 0 for s in everything)} of {sum(s['bands'] > 0 for s in everything)} |")
    empty = [s for s in everything if s["no band marked"]]
    lines.append(f"| Scans marked 'no measurable band': boxes drawn on each | {', '.join(str(s['boxes']) for s in empty) if empty else 'none in the set'} |")
    lines.append(f"| Scans the app did not export | {', '.join(s['id'] + ' (' + s['status'] + ')' for s in everything if s['status'] != 'exported') or 'none'} |")
    lines.append("")

    hidden = [m for s in everything for m in s["marks"] if m["not_visible"]]
    lines += ["## Bands marked 'not visible' (counted apart)", "",
              f"{len(hidden)} marks: {sum(m['status'] != 'no box' for m in hidden)} lie in a box, {sum(m['status'] == 'no box' for m in hidden)} have none.", ""]
    rows_nv = [r for r in all_rows_nv if not r["doubtful"]]
    if rows_nv:
        lines.append("If these lanes had to be boxed as well: All boxed "
                     f"{sum(r['result'] == 'All boxed' for r in rows_nv)} of {len(rows_nv)} rows "
                     f"({share(sum(r['result'] == 'All boxed' for r in rows_nv), len(rows_nv)):.1f}%).")
        lines.append("")

    lines += ["## Sensitivity to the tolerance", "", "| Tolerance (px) | Rows All boxed | Visible bands with their own box | Boxes on no band |", "|---|---|---|---|"]
    for tolerance in sorted(per_tolerance):
        m, b, r, _nv, _s = per_tolerance[tolerance]
        r = [x for x in r if not x["doubtful"]]
        m = [x for x in m if not x["doubtful"] and not x["not_visible"]]
        lines.append(f"| {tolerance:g}{' (rule)' if tolerance == TOLERANCE else ''} | {sum(x['result'] == 'All boxed' for x in r)} of {len(r)} "
                     f"({share(sum(x['result'] == 'All boxed' for x in r), len(r)):.1f}%) | {sum(x['status'] == 'own box' for x in m)} of {len(m)} "
                     f"({share(sum(x['status'] == 'own box' for x in m), len(m)):.1f}%) | {sum(x['status'] == 'on no band' for x in b)} |")
    (args.out / "tables.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
