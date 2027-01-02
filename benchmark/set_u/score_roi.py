"""Score the dragged-region run of set U (rules: PLAN_ROI.md).

    python score_roi.py --marks MARKS_DIR --run OUT_OF_roi_run --out OUT [--sources set_U_candidates.csv]
"""
from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd

from score_set_u import RESAMPLES, SEED, SENSITIVITY, TOLERANCE, interval, load_marks, score_scan, share


def score_row(points: list, mrow: int, boxes: pd.DataFrame, tolerance: float) -> dict:
    mark_rows, box_rows = score_scan(points, boxes.reset_index(drop=True), tolerance)
    mine = [m for m in mark_rows if m["mrow"] == mrow]
    visible = [m for m in mine if not m["not_visible"]]
    held = {}
    for m in mark_rows:
        if m["box"] >= 0:
            held.setdefault(m["box"], []).append(m)
    own = sum(m["status"] == "own box" for m in visible)
    shared = sum(m["status"] == "shares a box" for m in visible)
    other_row = sum(any(m["mrow"] != mrow for m in ms) for ms in held.values())
    extra = sum(b["status"] in ("on no band", "second box on a band") for b in box_rows) + \
        sum(all(m["mrow"] != mrow for m in ms) for ms in held.values())
    if own == len(visible) and extra == 0 and other_row == 0:
        result = "All boxed"
    elif own < len(visible) / 2:
        result = "Failed"
    else:
        result = "Part"
    return {"bands": len(visible), "not visible": len(mine) - len(visible), "own box": own, "shares a box": shared,
            "no box": len(visible) - own - shared, "extra boxes": extra, "boxes reaching another marked row": other_row,
            "boxes": len(box_rows), "not visible in a box": sum(m["not_visible"] and m["box"] >= 0 for m in mine),
            "result": result}


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--marks", type=Path, required=True)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--sources", type=Path)
    parser.add_argument("--by-row", type=Path, help="marks_levelled/ of a run with drawn regions: the marks in the picture as levelled for each row")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    marks = load_marks(args.marks)
    regions = pd.read_csv(args.run / "roi_regions.csv")
    boxes = pd.read_csv(args.run / "roi_boxes.csv")
    source = {}
    if args.sources:
        listing = pd.read_csv(args.sources, encoding="utf-8-sig")
        source = dict(zip(listing["ID"], listing["Source"]))

    tables = {}
    for tolerance in (TOLERANCE, *SENSITIVITY):
        rows = []
        for region in regions.itertuples(index=False):
            scan, mrow = region[0], int(region[1])
            entry = marks[scan]
            doubtful = next(p["doubtful"] for p in entry["points"] if p["mrow"] == mrow)
            mine = boxes[(boxes["scan"] == scan) & (boxes["marked row"] == mrow)]
            typed = region[8] == "yes"
            points = entry["points"]
            if args.by_row:
                import tempfile, shutil
                with tempfile.TemporaryDirectory() as one:
                    shutil.copy(args.by_row / f"{entry['id']}__row{mrow}.json", Path(one) / "m.json")
                    points = load_marks(Path(one))[entry["id"]]["points"]
            first = score_row(points, mrow, mine[mine["step"] == 1], tolerance)
            final = score_row(points, mrow, mine[mine["step"] == 2], tolerance) if typed else first
            base = {"scan": scan, "id": entry["id"], "source": source.get(entry["id"], ""), "marked row": mrow,
                    "doubtful": doubtful, "lanes marked": int(region[2]), "lanes typed": typed}
            rows.append({**base, **{f"first: {k}": v for k, v in first.items()}, **{f"final: {k}": v for k, v in final.items()}})
        tables[tolerance] = pd.DataFrame(rows)
    table = tables[TOLERANCE]
    table.to_csv(args.out / "roi_rows_scored.csv", index=False)
    scans = sorted({e["id"] for e in marks.values()})

    def ci(frame: pd.DataFrame, value) -> tuple:
        parts = {s: frame[frame["id"] == s] for s in scans}
        return interval(scans, lambda chosen: value(pd.concat([parts[s] for s in chosen])))

    lines = ["# Detect Band on the test set with one region dragged per marked row (rules: PLAN_ROI.md)", "",
             f"Rows: {len(table)}. First = region dragged, Detect Band, lanes counted by the app. Final = the same, and where the "
             "number of boxes was not the number of marked lanes, that number typed in Lanes. "
             f"Tolerance {TOLERANCE:g} px. 95% CI: bootstrap over scans ({RESAMPLES} resamples, seed {SEED}).", ""]

    def block(title: str, frame: pd.DataFrame) -> None:
        lines.extend([f"## {title}", "", f"Scans {frame['id'].nunique()}, rows {len(frame)}, visible bands {int(frame['first: bands'].sum())}; "
                      f"Lanes typed for {int(frame['lanes typed'].sum())} rows.", "", "| Measure | First | Final |", "|---|---|---|"])
        if not len(frame):
            lines.append("")
            return
        for name in ("All boxed", "Part", "Failed"):
            cells = []
            for step in ("first", "final"):
                p, lo, hi = ci(frame, lambda f: share((f[f"{step}: result"] == name).sum(), len(f)))
                cells.append(f"{(frame[f'{step}: result'] == name).sum()} of {len(frame)}, {p:.1f}% ({lo:.1f}–{hi:.1f})")
            lines.append(f"| Rows: {name} | {cells[0]} | {cells[1]} |")
        for name in ("own box", "shares a box", "no box"):
            cells = []
            for step in ("first", "final"):
                p, lo, hi = ci(frame, lambda f: share(f[f"{step}: {name}"].sum(), f[f"{step}: bands"].sum()))
                cells.append(f"{int(frame[f'{step}: {name}'].sum())} of {int(frame[f'{step}: bands'].sum())}, {p:.1f}% ({lo:.1f}–{hi:.1f})")
            lines.append(f"| Visible bands: {name} | {cells[0]} | {cells[1]} |")
        for name, label in (("extra boxes", "Boxes on no band of the row (all kinds)"), ("boxes reaching another marked row", "Boxes that also hold a band of another marked row"),
                            ("not visible in a box", "Bands marked not visible that lie in a box")):
            lines.append(f"| {label} | {int(frame[f'first: {name}'].sum())} | {int(frame[f'final: {name}'].sum())} |")
        right = [int((frame[f"{step}: boxes"] == frame["lanes marked"]).sum()) for step in ("first", "final")]
        lines.append(f"| Rows with as many boxes as marked lanes | {right[0]} of {len(frame)} | {right[1]} of {len(frame)} |")
        lines.append(f"| Rows with no box | {int((frame['first: boxes'] == 0).sum())} | {int((frame['final: boxes'] == 0).sum())} |")
        lines.append("")

    main_rows = table[~table["doubtful"]]
    block("Main result: rows not flagged doubtful", main_rows)
    groups = sorted(set(main_rows["source"]) - {""})
    for group in groups if len(groups) > 1 else []:
        block(f"By source: {group}", main_rows[main_rows["source"] == group])
    block("Rows flagged doubtful (reported apart)", table[table["doubtful"]])
    lines += ["## Sensitivity to the tolerance (rows not flagged doubtful, All boxed)", "", "| Tolerance (px) | First | Final |", "|---|---|---|"]
    for tolerance in sorted(tables):
        frame = tables[tolerance]
        frame = frame[~frame["doubtful"]]
        lines.append(f"| {tolerance:g}{' (rule)' if tolerance == TOLERANCE else ''} | {(frame['first: result'] == 'All boxed').sum()} of {len(frame)} | "
                     f"{(frame['final: result'] == 'All boxed').sum()} of {len(frame)} |")
    (args.out / "roi_tables.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
