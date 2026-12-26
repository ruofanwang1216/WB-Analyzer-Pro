"""Bio-Rad Image Lab's Lane and Band tables as values on the bands of known amount.

    python benchmark/imagelab_values.py EXPORTS --frames FRAMES.csv [--truth BANDS.csv]
                                        [--out VALUES.csv] [--matches MATCHES.csv]

EXPORTS: a folder of tables written by Image Lab with File > Export > Lane and Band
Table to File, one per image and setting, named ``<image>__<setting>.csv`` (for
example ``S01_dilution_flat__low.csv``).  The first line of such a table is the image
name, the second the column names; the columns used are the lane, the relative front
(Rf) and the adjusted volume (the volume after Image Lab's lane background, the number
Image Lab reports as the amount of a band).

Image Lab gives no pixel position, only Rf: the place of a band between the top (0)
and the bottom (1) of the lane frame.  FRAMES.csv says where the frame of each image
was put, in image pixels: ``image,frame_top,frame_bottom``.  The lanes of the frame
must be the lanes of the known bands, counted from 1 at the left.

For every known band the detected band of its lane that lies nearest the middle of the
known box is taken, if it lies within half the height of the box (at least 3 pixels).
A known band with no detected band that near has no value and is counted as missing by
``score_known_bands.py``.  Detected bands that belong to no known box (the strong band
above a weak one, the blot's own bands in set E, noise) are left out.

VALUES.csv has the columns ``way,image,name,lane,value`` with ``way`` =
``imagelab_<setting>``; it is what ``score_known_bands.py`` reads.  MATCHES.csv lists
for every known band the detected band that was taken and how far it lies from the
middle of the box, for checking the frame positions.
"""
from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np
import pandas as pd

HERE = Path(__file__).resolve().parent
LANE, FRONT, ADJUSTED = 0, 4, 5
FRONT_NAMES = ("相对前沿", "Rel. Front", "Relative Front")
ADJUSTED_NAMES = ("调整体积(Int)", "Adj. Volume (Int)", "Adj. Vol. (Int)")


def read_export(path: Path) -> tuple[str, pd.DataFrame]:
    """The image name and the detected bands (lane, rf, value) of one exported table."""
    with open(path, encoding="utf-8-sig", newline="") as handle:
        lines = list(csv.reader(handle))
    image, head = lines[0][0].strip(), [cell.strip() for cell in lines[1]]
    if head[FRONT] not in FRONT_NAMES or head[ADJUSTED] not in ADJUSTED_NAMES:
        raise SystemExit(f"{path}: columns {head[FRONT]!r} and {head[ADJUSTED]!r} are not the relative front and "
                         "the adjusted volume of a Lane and Band table")
    bands = [(int(line[LANE]), float(line[FRONT]), float(line[ADJUSTED]))
             for line in lines[2:] if line and line[LANE].strip()]
    return image, pd.DataFrame(bands, columns=["lane", "rf", "value"])


def match(truth: pd.DataFrame, frames: pd.DataFrame, exports: list[Path]) -> pd.DataFrame:
    """One line per known band and setting: the detected band taken for it, if any."""
    frame = frames.set_index("image")
    lines = []
    for path in exports:
        stem, _, setting = path.stem.rpartition("__")
        image, bands = read_export(path)
        if image != stem:
            raise SystemExit(f"{path}: the table is of image {image!r}")
        if image not in frame.index:
            raise SystemExit(f"{path}: no frame for image {image!r}")
        top, bottom = frame.loc[image, ["frame_top", "frame_bottom"]].astype(float)
        bands["y"] = top + bands["rf"] * (bottom - top)
        known = truth[truth["image"] == image]
        if known.empty:
            raise SystemExit(f"{path}: image {image!r} has no known bands")
        for band in known.itertuples(index=False):
            middle, reach = band.y + band.h / 2, max(3.0, band.h / 2)
            lane = bands[bands["lane"] == band.lane]
            line = {"way": f"imagelab_{setting}", "image": image, "name": band.name, "lane": band.lane,
                    "box_middle": middle, "detected_in_lane": len(lane), "detected_y": np.nan, "offset": np.nan,
                    "value": np.nan}
            if len(lane):
                nearest = lane.loc[(lane["y"] - middle).abs().idxmin()]
                if abs(nearest["y"] - middle) <= reach:
                    line.update(detected_y=round(float(nearest["y"]), 2), offset=round(float(nearest["y"] - middle), 2),
                                value=float(nearest["value"]))
            lines.append(line)
    matches = pd.DataFrame(lines)
    taken = matches.dropna(subset=["value"])
    twice = taken[taken.duplicated(["way", "image", "lane", "detected_y"], keep=False)]
    if len(twice):
        raise SystemExit(f"{len(twice)} known bands share a detected band (first: {twice.iloc[0].to_dict()})")
    return matches


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("exports", type=Path, help="folder of <image>__<setting>.csv tables from Image Lab")
    parser.add_argument("--frames", type=Path, required=True, help="image,frame_top,frame_bottom (image pixels)")
    parser.add_argument("--truth", type=Path, default=HERE / "sets" / "hand_subset_bands.csv")
    parser.add_argument("--out", type=Path, help="write way,image,name,lane,value here")
    parser.add_argument("--matches", type=Path, help="write the taken band of every known band here")
    arguments = parser.parse_args()
    truth = pd.read_csv(arguments.truth)
    truth["image"] = truth["image"].astype(str).str.replace(r"\.tif$", "", regex=True)
    exports = sorted(path for path in arguments.exports.glob("*__*.csv"))
    if not exports:
        raise SystemExit(f"{arguments.exports}: no <image>__<setting>.csv table")
    matches = match(truth, pd.read_csv(arguments.frames), exports)
    if arguments.matches:
        matches.to_csv(arguments.matches, index=False)
    if arguments.out:
        matches.dropna(subset=["value"])[["way", "image", "name", "lane", "value"]].to_csv(arguments.out, index=False)
    for way, group in matches.groupby("way", sort=True):
        found = group.dropna(subset=["value"])
        print(f"{way}: {group['image'].nunique()} images, {len(found)} of {len(group)} known bands have a detected band; "
              f"offset from the middle of the box: median {found['offset'].median():+.2f} px, "
              f"largest {found['offset'].abs().max():.2f} px")


if __name__ == "__main__":
    main()
