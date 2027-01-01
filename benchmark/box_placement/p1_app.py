"""Part 2 of PLAN.md: the app's values on the 18 P1 band rows, in the real window.

    QT_QPA_PLATFORM=offscreen python benchmark/box_placement/p1_app.py SCN_FOLDER OUT.csv

SCN_FOLDER holds P1-01.scn ... P1-12.scn (the raw scans; not in the repository).
"""
from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
from app_window import AppWindow  # noqa: E402

# blot: [(labels, (x0, y0, x1, y1), lanes, pick)]  pick: "upper", "split" (P1-04) or "most"
REGIONS = {
    "P1-01": [("A", (62, 0, 235, 42), 5, "most"), ("B", (62, 92, 235, 136), 5, "most")],
    "P1-02": [("A", (45, 46, 238, 92), 6, "most"), ("B", (45, 155, 238, 200), 6, "most")],
    "P1-03": [("A", (45, 44, 280, 100), 7, "upper"), ("B", (45, 192, 280, 244), 7, "most")],
    "P1-04": [("AB", (40, 42, 318, 108), 8, "split")],
    "P1-05": [("A", (78, 70, 303, 128), 7, "most")],
    "P1-06": [("A", (55, 22, 300, 68), 8, "most")],
    "P1-07": [("A", (52, 130, 262, 172), 7, "most")],
    "P1-08": [("A", (75, 100, 325, 146), 7, "upper"), ("B", (75, 192, 325, 232), 7, "upper")],
    "P1-09": [("A", (32, 118, 166, 162), 4, "most")],
    "P1-10": [("A", (35, 6, 240, 52), 6, "most"), ("B", (35, 126, 240, 172), 6, "most")],
    "P1-11": [("B", (45, 120, 220, 158), 5, "upper")],
    "P1-12": [("A", (195, 198, 455, 238), 4, "most")],
}
SPLIT = [("A", (40, 42, 318, 77)), ("B", (40, 77, 318, 108))]


def inside(box: dict, region: tuple) -> bool:
    cx, cy = box["x"] + box["w"] / 2, box["y"] + box["h"] / 2
    return region[0] <= cx <= region[2] and region[1] <= cy <= region[3]


def rows_in(boxes: list[dict], region: tuple) -> list[list[dict]]:
    """The band rows whose boxes lie in a region, top to bottom, each left to right."""
    found: dict[int, list[dict]] = {}
    for box in boxes:
        if inside(box, region):
            found.setdefault(box["row"], []).append(box)
    rows = [sorted(row, key=lambda b: b["x"]) for row in found.values()]
    return sorted(rows, key=lambda row: sum(b["y"] + b["h"] / 2 for b in row) / len(row))


def pick(rows: list[list[dict]], rule: str) -> list[dict] | None:
    if not rows:
        return None
    if rule == "upper":
        return rows[0]
    most = max(len(row) for row in rows)
    return next(row for row in rows if len(row) == most)


def read(win: AppWindow, blot: str) -> dict[str, list[dict]]:
    """The rows used, by label, with what had to be done."""
    boxes = win.boxes()
    out = {}
    for label, region, _lanes, rule in REGIONS[blot]:
        rows = rows_in(boxes, region)
        if rule == "split":
            out["A"] = rows[0] if len(rows) >= 2 else None
            out["B"] = rows[1] if len(rows) >= 2 else None
        else:
            out[label] = pick(rows, rule)
    return out


def main() -> None:
    scans, target = Path(sys.argv[1]), Path(sys.argv[2])
    win = AppWindow()
    lines = []
    for blot, regions in REGIONS.items():
        win.open(scans / f"{blot}.scn")
        win.clear()
        split = False
        for _label, region, _lanes, _rule in regions:
            win.drag(*region)
        got = read(win, blot)
        if blot == "P1-04" and (got["A"] is None or got["B"] is None):
            # PLAN.md: drag again as two regions
            split = True
            win.clear()
            for _label, region in SPLIT:
                win.drag(*region)
            boxes = win.boxes()
            got = {label: pick(rows_in(boxes, region), "most") for label, region in SPLIT}
        known = regions[0][2]
        counted = {label: (len(row) if row else 0) for label, row in got.items()}
        typed = False
        if any(count != known for count in counted.values()):
            typed = True
            win.type_lanes(known)
            if split:
                boxes = win.boxes()
                got = {label: pick(rows_in(boxes, region), "most") for label, region in SPLIT}
            else:
                got = read(win, blot)
        for label, row in got.items():
            note = []
            if split:
                note.append("P1-04 dragged as two regions")
            if typed:
                note.append(f"lanes counted {counted}; typed {known}")
            if row is None or len(row) != known:
                lines.append({"blot": blot, "row": label, "lane": None, "boxes": 0 if row is None else len(row),
                              "note": "; ".join(note + ["left out: box count differs"])})
                continue
            for lane, box in enumerate(row, start=1):
                lines.append({"blot": blot, "row": label, "lane": lane, "x": box["x"], "y": box["y"],
                              "w": box["w"], "h": box["h"], "app": box["net"], "boxes": len(row),
                              "lanes counted": counted[label], "typed": typed, "note": "; ".join(note)})
        print(blot, counted, "typed" if typed else "", "split" if split else "", flush=True)
    pd.DataFrame(lines).to_csv(target, index=False)


if __name__ == "__main__":
    main()
