"""What share of a band is measured as the band gets wider: the app and ImageJ on the same boxes.

    python benchmark/width_series.py WORK --ij /path/to/ij.jar [--out RESULTS]

(run from the repository root, as ``three_ways.py``; Java and, on a machine
without a screen, ``xvfb-run`` must be installed)

The question (asked of every straight baseline, see GelBox, Gulbulak et al. 2024,
doi 10.1152/ajpheart.00144.2024): the error of ``three_ways.py`` on the made-up
blots is an error of ratios between bands of one shape, in which a share that
is cut off every band alike cancels.  Here the value itself is set against the
true amount (``recovered`` = measured / true), on bands of one amount and
different widths, on an even and on a curved membrane, and on dilution series
in which a stronger band is wider.

Steps; a step that finds its files in WORK is skipped:

1. ``make_width_series.py`` makes the blots;
2. the app boxes and measures them (``python main.py --batch``: Detect Band on
   the whole image, default background);
3. ImageJ measures the same boxes (``imagej_three_ways.ijm``);
4. for every box the share of its band that lies inside it is worked out from
   the band as it was drawn (``in_box``): what a measurement that knew the true
   background would give in that box, the ceiling of any way of measuring it;
5. ``width.csv`` (one line per band) and ``tables.md`` go to RESULTS (default
   ``benchmark/results/band_width``).
"""
from __future__ import annotations

import argparse
import logging
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from make_synthetic import H, W, band  # noqa: E402
from three_ways import app_batch, batch_boxes, imagej, joined, markdown  # noqa: E402

WAYS = ("app", "gel_dips", "box_minus_bg", "rb50")


def share_in_box(truth: pd.Series, box: pd.Series) -> float:
    """Share of the band, as drawn without noise, that lies in the pixels of the box."""
    image, total = band((H, W), truth.cx, truth.cy, 1.0, width=truth.width_across, height=truth.fwhm_down,
                        sharp=truth.sharp)
    x, y, w, h = (int(box[key]) for key in ("x", "y", "w", "h"))
    return float(image[max(y, 0):y + h, max(x, 0):x + w].sum() / total)


def measured(work: Path, ij_jar: Path) -> pd.DataFrame:
    folder = work / "width"
    if not (folder / "truth.csv").exists():
        subprocess.run([sys.executable, "benchmark/make_width_series.py", str(folder)], cwd=ROOT, check=True)
    boxes = batch_boxes(app_batch(folder, work / "app_width"))
    table = joined(boxes, imagej(ij_jar, boxes, folder, work, "width"))
    truth = pd.read_csv(folder / "truth.csv").rename(columns={"true_signal": "true"})
    lines = []
    for band_ in truth.itertuples():
        # The box of a band is the one its centre lies in; a band without one was not boxed.
        here = table[(table["image"] == band_.image)
                     & (table["x"] <= band_.cx) & (band_.cx < table["x"] + table["w"])
                     & (table["y"] <= band_.cy) & (band_.cy < table["y"] + table["h"])]
        line = {"image": band_.image, "row": band_.row, "lane": band_.lane, "membrane": band_.membrane,
                "amount": band_.amount, "fwhm_down": band_.fwhm_down, "width_across": band_.width_across,
                "true": band_.true, "boxes_on_band": len(here)}
        if len(here) == 1:
            box = here.iloc[0]
            line.update({key: box[key] for key in ("x", "y", "w", "h", *WAYS, "rb50_8bit", "rawintden",
                                                   "dip_above", "dip_below")})
            line["in_box"] = share_in_box(band_, box)
        lines.append(line)
    table = pd.DataFrame(lines)
    table["set"] = table["image"].str.replace(r"_r\d+$", "", regex=True)
    for way in WAYS:
        table[f"{way}_recovered"] = table[way] / table["true"]
    # The same band against the strongest of its row (lane 1), measured / true: 1 when the fold change is read right.
    first = table[table["lane"] == 1].set_index(["image", "row"])
    index = pd.MultiIndex.from_frame(table[["image", "row"]])
    for way in WAYS:
        table[f"{way}_fold"] = (table[way].to_numpy() / first[way].reindex(index).to_numpy()) \
            / (table["true"].to_numpy() / first["true"].reindex(index).to_numpy())
    return table


def by_width(part: pd.DataFrame, key: str, title: str) -> pd.DataFrame:
    lines = []
    for value, group in part.groupby(key, sort=True):
        line = {title: round(float(value), 1), "bands": len(group), "not boxed": int((group["boxes_on_band"] != 1).sum()),
                "box h": group["h"].median(), "box w": group["w"].median(), "in box": round(group["in_box"].median(), 3)}
        for way in WAYS:
            line[way] = round(group[f"{way}_recovered"].median(), 3)
        lines.append(line)
    return pd.DataFrame(lines)


def tables(table: pd.DataFrame) -> str:
    text = ["Every number is a median over the bands named in `bands`. `recovered` (the columns named after a "
            "way of measuring): measured / true amount. `in box`: share of the band, as it was drawn, that lies "
            "inside its box: what a measurement that knew the true background would give. `box h`, `box w`: "
            "height and width of the boxes (px). `not boxed`: bands without exactly one box of their own, "
            "left out of the medians.\n"]
    fixed = table[table["set"].str.startswith("W_")]
    text.append(f"## Even membrane: one amount, many widths ({fixed['image'].nunique()} images, {len(fixed)} bands)\n")
    for amount, part in fixed.groupby("amount", sort=False):
        text.append(f"### Relative amount {amount:g}\n")
        text.append(markdown(by_width(part, "fwhm_down", "FWHM px")) + "\n")
    curved = table[table["set"].str.startswith("C_")]
    text.append(f"## Curved membrane: one amount, many widths ({curved['image'].nunique()} images, {len(curved)} bands)\n")
    text.append("`valley`: the membrane is lowest under the band (2,000 counts) and rises on both sides; `hump`: "
                "it is highest under the band (3,000 counts). Curved by 0.17 counts per px per px in both.\n")
    for (amount, under), part in curved.groupby(["amount", "membrane"], sort=False):
        text.append(f"### Relative amount {amount:g}, band in the {under}\n")
        text.append(markdown(by_width(part, "fwhm_down", "FWHM px")) + "\n")
    across = table[table["set"].str.startswith("X_")]
    text.append(f"## Even membrane: wider across the lane ({across['image'].nunique()} images, {len(across)} bands)\n")
    text.append("Amount 1, FWHM 9 px; the lane step is 72 px.\n")
    text.append(markdown(by_width(across, "width_across", "across px")) + "\n")
    text.append("## Dilution series, 1 down to 0.05 (10 images each, two rows: 20 bands per amount)\n")
    text.append("`fold`: the band against the strongest of its row (lane 1), measured / true: over 1 means the "
                "fold change between the strongest band and this one is read smaller than it is (compressed), "
                "under 1 larger.\n")
    for name, title in (("G0", "G0: every band 9 px (the shape does not change)"),
                        ("G1", "G1: a stronger band is wider down the lane"),
                        ("G2", "G2: a stronger band is wider down and across the lane")):
        part = table[table["set"] == name]
        lines = []
        for lane, group in part.groupby("lane", sort=True):
            line = {"amount": group["amount"].iloc[0], "FWHM px": round(group["fwhm_down"].iloc[0], 1),
                    "across px": round(group["width_across"].iloc[0], 1),
                    "not boxed": int((group["boxes_on_band"] != 1).sum()), "in box": round(group["in_box"].median(), 3)}
            for way in WAYS:
                line[f"{way} recovered"] = round(group[f"{way}_recovered"].median(), 3)
            for way in WAYS:
                line[f"{way} fold"] = round(group[f"{way}_fold"].median(), 3)
            lines.append(line)
        text.append(f"### {title}\n")
        text.append(markdown(pd.DataFrame(lines)) + "\n")
    return "\n".join(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("work", type=Path, help="folder for the blots and the raw outputs (not for the repository)")
    parser.add_argument("--ij", type=Path, required=True, help="ij.jar of ImageJ (1.54p was used)")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results" / "band_width")
    arguments = parser.parse_args()
    logging.disable(logging.CRITICAL)
    work = arguments.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    arguments.out.mkdir(parents=True, exist_ok=True)
    table = measured(work, arguments.ij)
    table.to_csv(arguments.out / "width.csv", index=False)
    text = tables(table)
    (arguments.out / "tables.md").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
