"""Set U, the ordinary use: one region dragged round each marked band row, then Detect Band.

    python roi_run.py --repo SOURCE_OF_v1.1.0 --scans FOLDER --marks MARKS_DIR --out OUT

Rules: PLAN_ROI.md.  The window is the app's own (benchmark/box_placement/app_window.py hands the
region over as the canvas does).  For each marked row: boxes cleared, region dragged (step 1); when the
number of boxes is not the number of marked lanes, that number is typed in Lanes (step 2).
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

import numpy as np

HALF_HEIGHT = 12      # px above and below the marks of a row with no marked row beside it
DEFAULT_PITCH = 28.0  # px between lanes for a row with one mark on a scan with no other row


def regions_of(data: dict, width: int, height: int) -> list[dict]:
    rows = [r for r in data.get("rows", []) if r.get("points")]
    spans = {r["row"]: (min(p["y"] for p in r["points"]), max(p["y"] for p in r["points"])) for r in rows}
    pitches = {}
    for r in rows:
        xs = sorted(p["x"] for p in r["points"])
        if len(xs) > 1:
            pitches[r["row"]] = float(np.median(np.diff(xs)))
    out = []
    for r in rows:
        if all(p.get("not_visible") for p in r["points"]):
            continue
        xs = [p["x"] for p in r["points"]]
        pitch = pitches.get(r["row"]) or (float(np.median(list(pitches.values()))) if pitches else DEFAULT_PITCH)
        low, high = spans[r["row"]]
        above = [s[1] for k, s in spans.items() if k != r["row"] and s[1] < low]
        below = [s[0] for k, s in spans.items() if k != r["row"] and s[0] > high]
        top = max(low - HALF_HEIGHT, (low + max(above)) / 2) if above else low - HALF_HEIGHT
        bottom = min(high + HALF_HEIGHT, (high + min(below)) / 2) if below else high + HALF_HEIGHT
        # marks are pixel centres; the region is given in the canvas's edge coordinates (+0.5), whole pixels
        x0 = max(0, int(np.floor(min(xs) - pitch / 2 + 0.5)))
        x1 = min(width, int(np.ceil(max(xs) + pitch / 2 + 0.5)))
        y0 = max(0, int(np.floor(top + 0.5)))
        y1 = min(height, int(np.ceil(bottom + 0.5)))
        out.append({"mrow": int(r["row"]), "lanes": len(r["points"]), "x0": x0, "y0": y0, "x1": x1, "y1": y1})
    return out


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--scans", type=Path, required=True)
    parser.add_argument("--marks", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--review", type=Path, help="folder of the user's review (review_roi.py): the lane number she states for each region")
    parser.add_argument("--rois", type=Path, help="folder of regions drawn by the user (draw_roi.py); replaces the rule")
    args = parser.parse_args()
    sys.path.insert(0, str(args.repo / "benchmark" / "box_placement"))
    from app_window import AppWindow

    marks = {}
    for path in sorted(args.marks.glob("*.json")):
        if path.name != "LOCKED.json":
            data = json.loads(path.read_text(encoding="utf-8"))
            marks[data["id"]] = marks[Path(data["file"]).stem] = data
    args.out.mkdir(parents=True, exist_ok=True)
    win = AppWindow()
    with open(args.out / "roi_regions.csv", "w", newline="", encoding="utf-8") as rf, \
            open(args.out / "roi_boxes.csv", "w", newline="", encoding="utf-8") as bf:
        regions_out = csv.writer(rf)
        boxes_out = csv.writer(bf)
        regions_out.writerow(["scan", "marked row", "lanes marked", "x0", "y0", "x1", "y1", "boxes step 1", "lanes typed", "boxes step 2", "piece", "rotation", "lanes by user"])
        boxes_out.writerow(["scan", "marked row", "step", "Row", "Box x", "Box y", "Box width", "Box height", "lanes from", "piece"])
        for path in sorted(args.scans.glob("*.scn")):
            data = marks[path.stem]
            regions = regions_of(data, int(data["image_width"]), int(data["image_height"]))
            if args.rois:
                drawn = json.loads((args.rois / f"{data['id']}.json").read_text(encoding="utf-8")) if (args.rois / f"{data['id']}.json").exists() else {"rois": []}
                assert drawn.get("scan_sha256", data["scan_sha256"]) == data["scan_sha256"], path.stem
                lanes = {region["mrow"]: region["lanes"] for region in regions}
                assert {q["row"] for q in drawn["rois"]} <= set(lanes), path.stem
                print(path.stem, "rotation", [(q["row"], q["rotation"], q["rotation_from"]) for q in drawn["rois"]], flush=True)
                # a marked row may be drawn as several regions (groups of lanes): each is run by itself
                regions = [{"mrow": q["row"], "x0": q["x0"], "y0": q["y0"], "x1": q["x1"], "y1": q["y1"], "rotation": float(q["rotation"])}
                           for q in sorted(drawn["rois"], key=lambda q: (q["row"], q["x0"], q["y0"]))]
                for region in regions:
                    region["piece"] = 1 + sum(other["mrow"] == region["mrow"] for other in regions[:regions.index(region)])
            if not regions:
                print(path.stem, "no row", flush=True)
                continue
            win.open(path)
            if args.rois:
                import numpy as np
                from core.image_transform import GeometryTransform
                window = win.window
                if any(q.get("rotation_from") == "auto straighten" for q in drawn["rois"]):
                    window._on_auto_straighten_requested()     # the button of the application itself
                    win.settle()
                    got = window.canvas.get_geometry_transform().rotation
                    # Below its smallest correction the button leaves the picture as it is; the drawing tool
                    # turned it by that small angle all the same, and the region is run at the angle drawn on.
                    small = abs(float(drawn["auto_rotation"])) < 0.15 and got == 0.0  # MIN_AUTO_STRAIGHTEN_DEG of v1.1.0
                    assert small or abs(got - float(drawn["auto_rotation"])) < 1e-6, (path.stem, got, drawn["auto_rotation"])
                    if small:
                        print(path.stem, "auto straighten leaves the picture unturned; drawn at", drawn["auto_rotation"], flush=True)
                (args.out / "marks_levelled").mkdir(exist_ok=True)
            for region in regions:
                if args.rois:
                    # level the picture as it was when this region was drawn (each row may have its own angle)
                    geometry = GeometryTransform(rotation=region["rotation"]).sanitized()
                    if abs(window.canvas.get_geometry_transform().rotation - geometry.rotation) > 1e-9:
                        window._commit_image_operation(geometry, window._image_operation_snapshot(), "")
                        win.settle()
                    assert abs(window.canvas.get_geometry_transform().rotation - geometry.rotation) < 1e-9
                    # the truth marks in that picture, for the scoring (pixel-centre convention kept)
                    width, height = int(data["image_width"]), int(data["image_height"])
                    # Marks of the row that lie in the region are its lanes; the row's marks in its other
                    # regions are set apart (row number negative) and are scored with those regions.
                    moved = json.loads(json.dumps(data))
                    apart = []
                    region["lanes"] = 0
                    for row in moved["rows"]:
                        kept = []
                        for point in row["points"]:
                            x, y = geometry.map_points_to_canvas(np.array([[point["x"] + 0.5, point["y"] + 0.5]]), width, height)[0]
                            point["x"], point["y"] = float(x) - 0.5, float(y) - 0.5
                            inside = region["x0"] <= x <= region["x1"] and region["y0"] <= y <= region["y1"]
                            if row["row"] == region["mrow"] and not inside:
                                apart.append(point)
                            else:
                                kept.append(point)
                                region["lanes"] += row["row"] == region["mrow"]
                        row["points"] = kept
                    if apart:
                        moved["rows"].append({"row": -int(region["mrow"]), "uncertain": False, "points": apart})
                    moved["rotation"] = geometry.rotation
                    (args.out / "marks_levelled" / f"{data['id']}__row{region['mrow']}__p{region['piece']}.json").write_text(json.dumps(moved, indent=1), encoding="utf-8")
                region["typed"] = region["lanes"]
                if args.review:
                    stated = json.loads((args.review / f"{data['id']}.json").read_text(encoding="utf-8"))["regions"][f"{region['mrow']}:{region['piece']}"]
                    assert [stated[k] for k in ("x0", "y0", "x1", "y1")] == [region[k] for k in ("x0", "y0", "x1", "y1")], path.stem
                    assert stated["marks_inside"] == region["lanes"], (path.stem, region["mrow"], region["piece"])
                    region["typed"] = int(stated["lanes"])
                win.clear()
                win.drag(region["x0"], region["y0"], region["x1"], region["y1"])
                first = win.boxes()
                second = None
                if len(first) != region["typed"]:
                    win.type_lanes(region["typed"])
                    second = win.boxes()
                for step, boxes in ((1, first), (2, second)):
                    for box in boxes or []:
                        boxes_out.writerow([path.stem, region["mrow"], step, box["row"], box["x"], box["y"], box["w"], box["h"], box["lanes_from"], region.get("piece", 1)])
                regions_out.writerow([path.stem, region["mrow"], region["lanes"], region["x0"], region["y0"], region["x1"], region["y1"],
                                      len(first), "yes" if second is not None else "no", len(second) if second is not None else "", region.get("piece", 1),
                                      region.get("rotation", 0.0), region["typed"]])
            rf.flush()
            bf.flush()
            print(path.stem, len(regions), "rows", flush=True)


if __name__ == "__main__":
    main()
