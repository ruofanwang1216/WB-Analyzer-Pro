"""The app's values on the hand subset (the 32 images of known amount), on the boxes
every tool is given there, in the format ``score_known_bands.py`` reads.

    python benchmark/app_known_bands.py IMAGES [SET_E_IMAGES] --out values.csv [--way app]

IMAGES: the folder with the 10 made-up blots and the 12 blots with a weak band under a
strong one (S*.tif, U*.tif).  SET_E_IMAGES: the 10 images of set E; they are real,
unpublished blots and stay out of the repository.  Left out, set E is not measured.

The boxes are those of ``sets/hand_subset_bands.csv``.  The values are read as the
app's table shows them (``three_ways.app_measure``), every row of an image together.
Under a strong band the strong band has a box too, and so has the third band below
where there is one, as in ``three_ways.py``: a row is read against the rows beside it.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from three_ways import app_measure  # noqa: E402

BANDS = Path(__file__).resolve().parent / "sets" / "hand_subset_bands.csv"


def rows_of(bands: pd.DataFrame) -> dict[str, list[tuple]]:
    """The boxes of an image by row, from the top down."""
    rows = {name: [(float(band.x), float(band.y), float(band.w), float(band.h))
                   for band in row.sort_values("lane").itertuples()]
            for name, row in bands.groupby("name", sort=False)}
    weak = bands[bands["distance"].notna() & (bands["name"] == "Target")].sort_values("lane")
    if len(weak):
        rows["Strong"] = [(float(band.x), float(band.y - band.distance), float(band.w), float(band.h))
                          for band in weak.itertuples()]
        if (bands["set"] == "under_between").any():
            rows["Below"] = [(float(band.x), float(band.y + band.distance), float(band.w), float(band.h))
                             for band in weak.itertuples()]
    return dict(sorted(rows.items(), key=lambda item: item[1][0][1]))


def measured(folders: list[Path], way: str) -> pd.DataFrame:
    bands = pd.read_csv(BANDS)
    lines = []
    for image, here in bands.groupby("image", sort=False):
        stem = image.removesuffix(".tif")
        found = [folder / f"{stem}.tif" for folder in folders if (folder / f"{stem}.tif").exists()]
        if not found:
            continue
        rows = rows_of(here)
        nets = dict(zip(rows, app_measure(np.array(Image.open(found[0])), list(rows.values()))))
        for name, row in here.groupby("name", sort=False):
            for band, net in zip(row.sort_values("lane").itertuples(), nets[name]):
                lines.append({"image": stem, "name": name, "lane": band.lane, "value": net, "way": way})
    return pd.DataFrame(lines)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("images", type=Path, nargs="+")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--way", default="app")
    args = parser.parse_args()
    table = measured(args.images, args.way)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    table.to_csv(args.out, index=False)
    print(f"{len(table)} bands of {table['image'].nunique()} images -> {args.out}")
