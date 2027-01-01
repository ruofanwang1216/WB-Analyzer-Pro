"""Bands of known amount measured with the measuring code of IOCBIO Gel, on the same boxes.

    python benchmark/iocbio_gel_ways.py WORK RESULTS --iocbio /path/to/iocbio-gel/bin/python
        [--all] [--out FOLDER]

(run from the repository root with the Python that runs the app, after
``three_ways.py`` has filled WORK and RESULTS; ``--iocbio`` is the Python of the
environment that IOCBIO Gel 1.1.1 is installed in, see ``OTHER_TOOLS.md``)

IOCBIO Gel is worked by hand in a window: a person places the lanes, moves the zero
line under the lane profile and sets the limits of each band.  This script does not
open the window.  It calls the same code the window calls (``ImageRepository``,
``RollingBall``, ``CurvedLaneRegion``, ``GelImageLane.calculate_area``) and puts
the lanes, the zero line and the limits by rule where the person would put them by
eye.  The numbers are therefore what the program computes, not what a person gets
with it.

Each band is a lane as wide as its box, from the top of the image to the bottom (as
"Add new lane" places it), and is measured in three ways:

``iocbio_default``  background "none"; the zero line as the program first draws it
                    (flat, at the 0.1th percentile of the lane profile); the limits
                    at the top and the bottom of the box.  Nothing moved by hand.
``iocbio_ball500``  the same after the background "Ball" with radius 500, the size
                    the user guide advises ("500 or more"), scaling on (the default).
``iocbio_dips``     background "none"; the zero line moved to the dips on the two
                    sides of the band, as the user guide advises ("adjust the
                    baseline to follow the dips of the intensity profile"), and the
                    limits on these dips.  The dips are those of the ImageJ baseline
                    of the same box (``dip_above``, ``dip_below`` of the tables).

Without ``--all`` only the 32 images of ``sets/hand_subset.csv`` are measured.
Written into FOLDER (default ``benchmark/results/iocbio_gel``): one line per band and
way (``values.csv``, as ``score_known_bands.py`` reads it; the app and the ways in
ImageJ on the same boxes are in it too) and the tables (``tables.md``).
"""
from __future__ import annotations

import argparse
import csv
import subprocess
import sys
from pathlib import Path

WAYS = {
    "iocbio_default": "IOCBIO Gel, no background, its own first zero line",
    "iocbio_ball500": "IOCBIO Gel, background Ball 500, its own first zero line",
    "iocbio_dips": "IOCBIO Gel, zero line moved to the dips of the band",
}
HERE = Path(__file__).resolve().parent


# ── Run by the Python of IOCBIO Gel ──────────────────────────────────────────

def measure(listed: Path, out: Path) -> None:
    """``listed``: one line per band (path, key, x, y, w, h, dip_above, dip_below)."""
    import numpy as np
    from iocbio.gel.application.image.background_method import BackgroundMethod
    from iocbio.gel.application.image.region import Region
    from iocbio.gel.application.thread.rolling_ball import RollingBall
    from iocbio.gel.domain.curved_lane_region import CurvedLaneRegion
    from iocbio.gel.domain.gel_image import GelImage
    from iocbio.gel.domain.gel_image_lane import GelImageLane
    from iocbio.gel.repository.image_repository import ImageRepository
    # Every table of the program must be known before the first image is made.
    import iocbio.gel.domain.gel  # noqa: F401
    import iocbio.gel.domain.gel_lane  # noqa: F401
    import iocbio.gel.domain.measurement  # noqa: F401
    import iocbio.gel.domain.measurement_lane  # noqa: F401
    import iocbio.gel.domain.measurement_type  # noqa: F401
    import iocbio.gel.domain.project  # noqa: F401

    def opened(path: str, method) -> GelImage:
        # Bands are light on a dark membrane in these images: "background is dark".
        image = GelImage(background_is_dark=True)
        image.image.raw = ImageRepository.get_raw_data(path)
        image.image.region = Region.crop(image, image.image.raw)
        if method == BackgroundMethod.BALL:
            scale = RollingBall(0, None, method, False, 500, None, True, "")._get_scale_factor()
            image.image.background, image.image.subtracted = RollingBall._subtract_background(
                image.image.region, method, False, 500, 500, scale_factor=scale)
        return image

    def lane_on(image: GelImage, band: dict) -> GelImageLane:
        lane = GelImageLane()
        lane.gel_image = image
        middle = float(band["x"]) + float(band["w"]) / 2
        high = image.get_plot_data().shape[0]
        lane.set_region(CurvedLaneRegion(nodes=[[middle, 0], [middle, high]], width=float(band["w"])))
        return lane

    with open(listed, newline="", encoding="utf-8") as file:
        bands = list(csv.DictReader(file))
    lines = []
    for path in dict.fromkeys(band["path"] for band in bands):
        plain, ball = opened(path, BackgroundMethod.NONE), opened(path, BackgroundMethod.BALL)
        for band in (band for band in bands if band["path"] == path):
            top, bottom = float(band["y"]), float(band["y"]) + float(band["h"])
            line = {"key": band["key"]}
            line["iocbio_default"] = lane_on(plain, band).calculate_area(top, bottom)
            line["iocbio_ball500"] = lane_on(ball, band).calculate_area(top, bottom)
            line["iocbio_dips"] = ""
            if band["dip_above"] and band["dip_below"]:
                lane = lane_on(plain, band)
                profile = lane.calculate_intensities()
                above, below = int(float(band["dip_above"])), int(float(band["dip_below"]))
                above, below = max(above, 0), min(below, len(profile) - 1)
                lane.set_zero_line([[above, float(profile[above])], [below, float(profile[below])]])
                line["iocbio_dips"] = lane.calculate_area(above, below)
            lines.append(line)
    with open(out, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=["key", *WAYS])
        writer.writeheader()
        writer.writerows(lines)


# ── Run by the Python of the app ─────────────────────────────────────────────

def main() -> None:
    if len(sys.argv) == 4 and sys.argv[1] == "--measure":
        measure(Path(sys.argv[2]), Path(sys.argv[3]))
        return

    import numpy as np
    import pandas as pd

    sys.path.insert(0, str(HERE))
    import score_known_bands

    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("work", type=Path, help="the WORK folder of three_ways.py (the images)")
    parser.add_argument("results", type=Path, help="the tables of three_ways.py (syn.csv, under.csv, set_e.csv)")
    parser.add_argument("--iocbio", type=Path, required=True, help="the Python of the IOCBIO Gel environment")
    parser.add_argument("--all", action="store_true", help="every image, not only the 32 measured by hand")
    parser.add_argument("--out", type=Path, default=HERE / "results" / "iocbio_gel")
    arguments = parser.parse_args()
    work, out = arguments.work.resolve(), arguments.out
    out.mkdir(parents=True, exist_ok=True)

    chosen = pd.read_csv(HERE / "sets" / "hand_subset.csv")
    parts = []
    for name, folder in (("syn", "syn"), ("under", "under"), ("set_e", "set_e")):
        table = pd.read_csv(arguments.results / f"{name}.csv")
        if not arguments.all:
            names = chosen.loc[chosen["folder"] == folder, "image"].str.replace(r"\.tif$", "", regex=True)
            table = table[table["image"].isin(set(names))]
        table = table[np.isfinite(table["x"])].copy()
        table["path"] = [str(work / folder / f"{image}.tif") for image in table["image"]]
        if name == "syn":
            table["set"] = "made-up blots"
        elif name == "under":
            table["set"] = np.where(table["image"].str.contains("_b"), "under_between", "under_open")
        else:
            table["set"], table["name"] = "set E", "Added"
        parts.append(table)
    bands = pd.concat(parts, ignore_index=True)
    bands["key"] = bands.index.astype(str)

    listed, measured = work / "iocbio_boxes.csv", work / "iocbio_values.csv"
    bands[["path", "key", "x", "y", "w", "h", "dip_above", "dip_below"]].to_csv(listed, index=False)
    subprocess.run([str(arguments.iocbio), "-W", "ignore", str(Path(__file__).resolve()), "--measure",
                    str(listed), str(measured)], check=True)
    bands = bands.merge(pd.read_csv(measured, dtype={"key": str}), on="key", how="left")

    # One line per band and way, as score_known_bands.py reads it; the app and the
    # ways in ImageJ on the same boxes stand beside the three ways of IOCBIO Gel.
    beside = ["app", "gel_dips", "box_minus_bg", "rb50"]
    values = bands.melt(id_vars=["image", "name", "lane"], value_vars=[*beside, *WAYS], var_name="way")
    values[["way", "image", "name", "lane", "value"]].to_csv(out / "values.csv", index=False)
    truth = bands[["set", "image", "name", "lane", "x", "y", "w", "h", "true", "distance", "step", "peak / noise"]]
    text = score_known_bands.tables(truth, values)
    (out / "tables.md").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
