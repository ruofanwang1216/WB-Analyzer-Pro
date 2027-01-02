"""Draw each scan with its Detect Band boxes as outlines (lines only, nothing over a band).

    python box_pictures.py --scans FOLDER --boxes batch_bands.csv --reader FOLDER_WITH_scn_parser --out OUT
                           [--marks MARKS_DIR]

Without --marks: the pictures for scoring by a person (boxes and their numbers only).
With --marks: the marked centres are added (+ visible, x not visible, grey = doubtful row), to check the script.
Display only: grey levels between the 0.5th and 99.9th percentile of the raw pixels, bands dark.
"""
from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from PIL import Image


def pixels(path: Path) -> tuple[np.ndarray, bool]:
    from scn_parser import inspect_scn_file

    found = inspect_scn_file(path)
    with Image.open(io.BytesIO(found.candidates[0].data)) as picture:
        values = np.array(picture)
        dark_is_high = picture.tag_v2.get(262) == 0
    return (values[..., :3].mean(axis=2) if values.ndim == 3 else values), dark_is_high


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--scans", type=Path, required=True)
    parser.add_argument("--boxes", type=Path, required=True)
    parser.add_argument("--reader", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--marks", type=Path)
    args = parser.parse_args()
    sys.path.insert(0, str(args.reader))
    args.out.mkdir(parents=True, exist_ok=True)
    boxes = pd.read_csv(args.boxes, encoding="utf-8-sig")
    boxes["scan"] = [Path(str(name)).stem for name in boxes["Image"]]
    marks = {}
    if args.marks:
        for path in args.marks.glob("*.json"):
            if path.name != "LOCKED.json":
                data = json.loads(path.read_text(encoding="utf-8"))
                marks[data["id"]] = marks[Path(data["file"]).stem] = data
    for path in sorted(args.scans.glob("*.scn")):
        values, dark_is_high = pixels(path)
        low, high = np.percentile(values, [0.5, 99.9])
        shown = np.clip((values - low) / max(high - low, 1), 0, 1)
        fig, axis = plt.subplots(figsize=(values.shape[1] / 40, values.shape[0] / 40), dpi=160)
        axis.imshow(1 - shown if dark_is_high else shown, cmap="gray", vmin=0, vmax=1, interpolation="nearest")
        for number, box in enumerate(boxes[boxes["scan"] == path.stem].itertuples(), start=1):
            x, y, w, h = box[boxes.columns.get_loc("Box x") + 1], box[boxes.columns.get_loc("Box y") + 1], \
                box[boxes.columns.get_loc("Box width") + 1], box[boxes.columns.get_loc("Box height") + 1]
            axis.add_patch(plt.Rectangle((x - 0.5, y - 0.5), w, h, fill=False, edgecolor="#d62728", linewidth=0.7))
            axis.text(x - 0.5 + w / 2, y - 1.5, str(number), color="#d62728", fontsize=4, ha="center", va="bottom")
        for row in marks.get(path.stem, {}).get("rows", []):
            for p in row["points"]:
                axis.plot(p["x"], p["y"], "x" if p.get("not_visible") else "+", color="#7f7f7f" if row.get("uncertain") else "#1f77b4",
                          markersize=4, markeredgewidth=0.6)
        axis.set_axis_off()
        fig.subplots_adjust(0, 0, 1, 1)
        fig.savefig(args.out / f"{path.stem}.png")
        plt.close(fig)
        print(path.stem, flush=True)


if __name__ == "__main__":
    main()
