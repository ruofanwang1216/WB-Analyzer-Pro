"""Turn every tool's own export into the benchmark format image,row,lane,value.

    python convert.py WORK_DIR RESULTS_DIR

Synthetic blots: row = Target (upper band row) / Loading (lower row).  Bands are matched
to the truth lanes by the nearest band centre (truth.csv cx, cy) when the tool reports
positions (WispLab, Fiji/app boxes); BandQuant reports no positions, its rows are the
app's rows and its lanes are numbered left to right.
Real samples: row numbers as the tool gives them, top to bottom; lanes left to right.
"""
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

work, res = Path(sys.argv[1]), Path(sys.argv[2])
tables = res / "tables"
tables.mkdir(parents=True, exist_ok=True)
truth = list(csv.DictReader(open(work / "synthetic" / "truth.csv")))
tpos = defaultdict(dict)  # image -> (row, lane) -> (cx, cy)
for t in truth:
    tpos[t["image"]][(t["row"], int(t["lane"]))] = (float(t["cx"]), float(t["cy"]))


def write(name, rows, header=("image", "row", "lane", "value")):
    with open(tables / name, "w", newline="") as fh:
        w = csv.writer(fh)
        w.writerow(header)
        w.writerows(rows)
    print(name, len(rows))


def match(image, items):
    """items: list of (x_centre, y_centre, value).  Assign each truth band the nearest item
    (within 0.6 lane pitch and 25 px vertically); one item per band."""
    out = []
    bands = tpos.get(image)
    if not bands:
        return out
    used = set()
    xs = sorted({c[0] for c in bands.values()})
    pitch = min(b - a for a, b in zip(xs, xs[1:])) if len(xs) > 1 else 100
    for (row, lane), (cx, cy) in sorted(bands.items()):
        best = None
        for i, (x, y, v) in enumerate(items):
            if i in used or abs(x - cx) > 0.6 * pitch or abs(y - cy) > 25:
                continue
            d = (x - cx) ** 2 + (y - cy) ** 2
            if best is None or d < best[0]:
                best = (d, i)
        if best:
            used.add(best[1])
            out.append([image, row, lane, items[best[1]][2]])
    return out


def sorted_by_lane(rows):
    return sorted(rows, key=lambda r: (r[0], r[1], int(r[2])))


# ---------- WB Analyzer Pro (app) and Fiji: boxes from the app's batch_bands.csv
def app_boxes(batch):
    out = []
    for r in csv.DictReader(open(batch, newline="", encoding="utf-8-sig")):
        x, y, w, h = (float(r[k]) for k in ("Box x", "Box y", "Box width", "Box height"))
        out.append(dict(image=Path(r["Image"]).stem, row=int(r["Row"]), x=x, y=y, w=w, h=h,
                        net=r["Net volume (Net IntDen)"], raw=r["Raw volume (IntDen)"],
                        unc=r.get("Net volume uncorrected") or r["Net volume (Net IntDen)"]))
    return out


for kind, batch in (("syn", work / "app_syn" / "batch_bands.csv"), ("real", work / "app_tif" / "batch_bands.csv")):
    boxes = app_boxes(batch)
    by = defaultdict(list)
    for b in boxes:
        by[(b["image"], b["row"])].append(b)
    lane_of = {}
    for key, bs in by.items():
        for lane, b in enumerate(sorted(bs, key=lambda b: b["x"]), start=1):
            lane_of[(b["image"], b["row"], b["x"])] = lane
    fiji = {}
    fcsv = work / ("fiji_syn.csv" if kind == "syn" else "fiji_real.csv")
    for r in csv.DictReader(open(fcsv)):
        fiji[(Path(r["image"]).stem, int(r["row"]), int(r["lane"]))] = r
    out = {"app": [], "app_uncorr": [], "app_strips": [], "fiji_gel": [], "fiji_rb": [], "fiji_raw": []}
    # the same boxes measured with the strips of version 1.0 (python main.py --batch --background strips)
    strips = {(b["image"], b["row"], b["x"]): b["net"] for b in app_boxes(batch.parent.with_name(batch.parent.name + "_strips") / "batch_bands.csv")}
    for b in boxes:
        b["strips"] = strips[(b["image"], b["row"], b["x"])]
    if kind == "syn":
        per_img = defaultdict(lambda: defaultdict(list))
        for b in boxes:
            lane = lane_of[(b["image"], b["row"], b["x"])]
            f = fiji[(b["image"], b["row"], lane)]
            c = (b["x"] + b["w"] / 2, b["y"] + b["h"] / 2)
            per_img[b["image"]]["app"].append((*c, b["net"]))
            per_img[b["image"]]["app_uncorr"].append((*c, b["unc"]))
            per_img[b["image"]]["app_strips"].append((*c, b["strips"]))
            per_img[b["image"]]["fiji_gel"].append((*c, f["gel_area"]))
            per_img[b["image"]]["fiji_rb"].append((*c, f["rb_intden"]))
            per_img[b["image"]]["fiji_raw"].append((*c, f["rawintden"]))
        for im, d in per_img.items():
            for k, items in d.items():
                out[k] += match(im, items)
    else:
        for b in boxes:
            lane = lane_of[(b["image"], b["row"], b["x"])]
            f = fiji[(b["image"], b["row"], lane)]
            out["app"].append([b["image"], b["row"], lane, b["net"]])
            out["app_uncorr"].append([b["image"], b["row"], lane, b["unc"]])
            out["app_strips"].append([b["image"], b["row"], lane, b["strips"]])
            out["fiji_gel"].append([b["image"], b["row"], lane, f["gel_area"]])
            out["fiji_rb"].append([b["image"], b["row"], lane, f["rb_intden"]])
            out["fiji_raw"].append([b["image"], b["row"], lane, f["rawintden"]])
    for k, rows in out.items():
        write(f"{k}_{kind}.csv", sorted_by_lane(rows))

# ---------- WispLab
for tag, kind in (("synthetic", "syn"), ("real", "real"), ("repeat_S04_run1", "rep1"),
                  ("repeat_S04_run2", "rep2"), ("repeat_S04_run3", "rep3"), ("inv_synthetic", "inv_syn")):
    p = res / "wisplab" / f"{tag}_long.csv"
    if not p.exists():
        continue
    rows = [r for r in csv.DictReader(open(p)) if r["lane"]]
    if kind == "real":
        write(f"wisplab_{kind}.csv", sorted_by_lane([[r["image"], int(r["row"]), int(r["lane"]), r["net_signal"]] for r in rows]))
        continue
    per = defaultdict(list)
    for r in rows:
        x = float(r["roi_x"]) + float(r["roi_w"]) / 2
        y = float(r["roi_y"]) + float(r["roi_h"]) / 2
        per[r["image"]].append((x, y, r["net_signal"]))
    out = []
    for im, items in per.items():
        out += match(im, items)
    write(f"wisplab_{kind}.csv", sorted_by_lane(out))

# ---------- BandQuant (rows = the app's rows; for synthetic row 1 = Target, row 2 = Loading)
for tag, kind in (("synthetic", "syn"), ("real", "real"), ("repeat_S04_run1", "rep1"),
                  ("repeat_S04_run2", "rep2"), ("repeat_S04_run3", "rep3"), ("inv_synthetic", "inv_syn"),
                  ("inv_real", "inv_real"), ("inv_repeat_S04_run1", "inv_rep1"), ("inv_repeat_S04_run2", "inv_rep2"),
                  ("inv_repeat_S04_run3", "inv_rep3")):
    is_real = kind.endswith("real")
    p = res / "bandquant" / f"{tag}_long.csv"
    if not p.exists():
        continue
    rows = [r for r in csv.DictReader(open(p)) if r["lane"] and r["method"] not in ("error", "failed")]
    out = []
    for r in rows:
        row = int(r["row"])
        if not is_real:
            if row > 2:
                continue
            row = "Target" if row == 1 else "Loading"
        out.append([r["image"], row, int(r["lane"]), r["intden"]])
    name = f"bandquant_{kind}.csv"
    write(name, sorted_by_lane(out))
    # which box each band came from (AI Auto Box or hand-drawn at the app's boxes)
    how = [[r["image"], ("Target" if int(r["row"]) == 1 else "Loading") if not is_real else r["row"],
            r["lane"], r["method"]] for r in rows if is_real or int(r["row"]) <= 2]
    write(name.replace(".csv", "_box_source.csv"), how, header=("image", "row", "lane", "box_source"))
