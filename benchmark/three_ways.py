"""The app against three ways of measuring a band in ImageJ, on the same boxes.

    python benchmark/three_ways.py WORK --ij /path/to/ij.jar [--scn FOLDER_OF_SCN]
        [--set-e LIST.json --raw FOLDER] [--out RESULTS]

(run from the repository root, with the Python that runs the app; Java and, on a
machine without a screen, ``xvfb-run`` must be installed)

What it does, step by step; every step that finds its files in WORK is skipped:

1. makes the made-up blots with known amounts: ``make_synthetic.py`` (10 blots and
   4 noisy, moved copies of each) and ``make_under_strong.py`` (a weak band 10, 12
   or 15 pixels under a strong one, 60 blots);
2. runs the app on the made-up blots (``python main.py --batch``: Detect Band and
   the default background, the baseline on the lane profile) and, with ``--scn``,
   on the raw scans, which are also written as 16-bit TIFFs for ImageJ;
3. measures the same boxes in ImageJ (``imagej_three_ways.ijm``): the baseline drawn
   by hand in Analyze > Gels with each peak closed at its own dips, Subtract
   Background (rolling ball 50) and then the box, and the box minus an equal box on
   empty membrane.  For the weak bands under a strong one the boxes lie on the known
   places of the bands (65 x 10 pixels; Detect Band on the whole image does not box
   that row), and the app measures them as it measures a box drawn by hand;
4. with ``--scn``, adds bands of known amount on band-free membrane of the raw scans
   (rows of eight bands, each half the one before, from a peak of 64 times the pixel
   noise down to half the noise, at up to eight places per scan) and measures boxes
   placed on them in every way;
5. writes one line per box (``syn.csv``, ``under.csv``, ``real.csv``, ``added.csv``)
   and the tables (``tables.md``) into RESULTS (default:
   ``benchmark/results/imagej_three_ways``).  ``real.csv`` and ``added.csv`` hold no
   pixels, only boxes and numbers.
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

METHODS = {
    "app": "WB Analyzer Pro (baseline on the lane profile)",
    "gel_dips": "ImageJ, Analyze > Gels, baseline by hand from dip to dip",
    "rb50": "ImageJ, rolling ball 50, then the box",
    "rb50_8bit": "ImageJ, 8-bit, rolling ball 50, then the box",
    "box_minus_bg": "ImageJ, box minus an equal box on empty membrane",
    "rawintden": "ImageJ, the box with no background taken off",
}
NET = "Band intensity (net volume)"


# ── The app ──────────────────────────────────────────────────────────────────

def app_batch(inputs: Path, out: Path) -> pd.DataFrame:
    """Detect Band and the default measurement of every blot in ``inputs``."""
    table = out / "batch_bands.csv"
    if not table.exists():
        env = dict(os.environ, QT_QPA_PLATFORM=os.environ.get("QT_QPA_PLATFORM", "offscreen"))
        # The batch ends with 1 when a blot got no box (three of the 24 scans hold no
        # band row): its tables are complete all the same, so only their absence stops.
        done = subprocess.run(
            [sys.executable, "main.py", "--batch", "--out", str(out), str(inputs)],
            cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True,
        )
        if not table.exists():
            raise SystemExit(f"the app's batch run wrote no table for {inputs}:\n{done.stderr[-2000:]}")
    return pd.read_csv(table, encoding="utf-8-sig")


def app_measure(image: np.ndarray, rows: list[list[tuple]], groups: dict | None = None) -> list[list[float]]:
    """Band intensities of boxes on one image, as the app measures boxes that stand on it.

    ``rows``: the band rows, each a list of boxes (x, y, width, height).  All boxes
    of the image are given together, as in the app: how far a baseline may reach
    is set from the bands of its row and stops at the next box.
    """
    from core.band_clarity import pixel_noise
    from core.measure import as_measured, profile_background, set_baseline_reach

    rois = []
    for number, boxes in enumerate(rows, start=1):
        for lane, box in enumerate(boxes, start=1):
            rect = tuple(float(value) for value in box)
            spec = {"rect": rect}
            if groups and rect in groups:
                spec["group"] = groups[rect]
            rois.append({
                "x": rect[0], "y": rect[1], "width": rect[2], "height": rect[3],
                "lane": lane, "band": number, "profile": spec, "light_on_dark": True,
            })
    set_baseline_reach(image, rois, noise=pixel_noise(image))
    # The value as the app's table shows it: a band row beside a stronger band is read
    # between the lows of the lane curve itself, and a valley end takes the level of the
    # membrane beside it.  Outside this block both are left out.
    with as_measured():
        nets = [profile_background(image, roi["profile"])["net"] for roi in rois]
    values = iter(nets)
    return [[next(values) for _box in boxes] for boxes in rows]


# ── ImageJ ───────────────────────────────────────────────────────────────────

def imagej(ij_jar: Path, boxes: pd.DataFrame, images: Path, work: Path, name: str) -> pd.DataFrame:
    """Run ``imagej_three_ways.ijm`` on ``boxes`` (image, row, lane, x, y, w, h)."""
    out = work / f"imagej_{name}.csv"
    if not out.exists():
        listed = work / f"boxes_{name}.csv"
        boxes[["image", "row", "lane", "x", "y", "w", "h"]].to_csv(listed, index=False)
        command = ["java", "-jar", str(ij_jar), "-batch", str(Path(__file__).with_name("imagej_three_ways.ijm")),
                   f"{listed}|{images}|{out}"]
        if not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
            command = ["xvfb-run", "-a", *command]
        # A fault in the macro opens a window and waits: better to stop than to hang.
        subprocess.run(command, check=True, timeout=3600, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return pd.read_csv(out)


def batch_boxes(bands: pd.DataFrame) -> pd.DataFrame:
    """The boxes of a batch table, lanes numbered left to right within each row."""
    lines = []
    for (image, row), group in bands.groupby(["Image", "Row"], sort=True):
        for lane, (_index, band) in enumerate(group.sort_values("Box x").iterrows(), start=1):
            lines.append({
                "image": Path(image).stem + ".tif", "row": int(row), "lane": lane,
                "x": int(round(band["Box x"])), "y": int(round(band["Box y"])),
                "w": int(round(band["Box width"])), "h": int(round(band["Box height"])),
                "app": float(band[NET]) if pd.notna(band[NET]) else np.nan,
            })
    return pd.DataFrame(lines)


def joined(boxes: pd.DataFrame, measured: pd.DataFrame) -> pd.DataFrame:
    table = boxes.merge(measured, on=["image", "row", "lane"], how="left", validate="one_to_one")
    table["image"] = table["image"].str.replace(r"\.tif$", "", regex=True)
    return table


# ── Scores ───────────────────────────────────────────────────────────────────

def ratio_errors(table: pd.DataFrame, column: str) -> tuple[list[float], list[float], int]:
    """Errors in percent, as ``score.py``: each band against lane 1 of its row, and
    target / loading against lane 1; and how many bands have no value."""
    band_errors, norm_errors, missing = [], [], 0
    for _image, blot in table.groupby("image", sort=True):
        value = {(row, lane): number for row, lane, number in zip(blot["name"], blot["lane"], blot[column])}
        true = {(row, lane): number for row, lane, number in zip(blot["name"], blot["lane"], blot["true"])}
        for (row, lane), amount in true.items():
            got = value.get((row, lane), np.nan)
            if not np.isfinite(got):
                missing += 1
                continue
            first = value.get((row, 1), np.nan)
            if lane > 1 and np.isfinite(first):
                band_errors.append(abs((got / first) / (amount / true[(row, 1)]) - 1) * 100)
        for lane in sorted({lane for _row, lane in true if lane > 1}):
            four = [value.get(key, np.nan) for key in (("Target", lane), ("Loading", lane), ("Target", 1), ("Loading", 1))]
            if all(np.isfinite(four)) and all(key in true for key in (("Target", lane), ("Loading", lane))):
                found = (four[0] / four[1]) / (four[2] / four[3])
                real = (true[("Target", lane)] / true[("Loading", lane)]) / (true[("Target", 1)] / true[("Loading", 1)])
                norm_errors.append(abs(found / real - 1) * 100)
    return band_errors, norm_errors, missing


def spread(table: pd.DataFrame, column: str, base: str) -> float:
    """Mean CV in percent of target / loading against lane 1, over a blot and its noisy copies."""
    copies = table[table["image"].str.replace(r"_r\d+$", "", regex=True) == base]
    ratios: dict[int, list[float]] = {}
    for _image, blot in copies.groupby("image"):
        value = {(row, lane): number for row, lane, number in zip(blot["name"], blot["lane"], blot[column])}
        for lane in sorted({lane for _row, lane in value if lane > 1}):
            try:
                ratio = (value[("Target", lane)] / value[("Loading", lane)]) / (value[("Target", 1)] / value[("Loading", 1)])
            except KeyError:
                continue
            if np.isfinite(ratio):
                ratios.setdefault(lane, []).append(ratio)
    cvs = [np.std(found, ddof=1) / np.mean(found) * 100 for found in ratios.values() if len(found) >= 3]
    return float(np.mean(cvs)) if cvs else float("nan")


def markdown(frame: pd.DataFrame) -> str:
    head = "| " + " | ".join(str(column) for column in frame.columns) + " |"
    rule = "|" + "---|" * len(frame.columns)
    body = ["| " + " | ".join("–" if (isinstance(cell, float) and not np.isfinite(cell)) else str(cell) for cell in line) + " |"
            for line in frame.itertuples(index=False)]
    return "\n".join([head, rule, *body])


# ── The three sets ───────────────────────────────────────────────────────────

def made_up_blots(work: Path, ij_jar: Path) -> pd.DataFrame:
    folder = work / "syn"
    if not (folder / "truth.csv").exists():
        subprocess.run([sys.executable, "benchmark/make_synthetic.py", str(folder), "4"], cwd=ROOT, check=True)
    boxes = batch_boxes(app_batch(folder, work / "app_syn"))
    table = joined(boxes, imagej(ij_jar, boxes, folder, work, "syn"))
    # Row 1 (the upper one) is the target, row 2 the loading control.
    table = table[table["row"] <= 2].copy()
    table["name"] = table["row"].map({1: "Target", 2: "Loading"})
    truth = pd.read_csv(folder / "truth.csv").rename(columns={"row": "name", "true_signal": "true"})
    # A lane is the lane of the nearest true band: a row with a box missing still lines up.
    lanes = []
    for line in table.itertuples():
        bands = truth[(truth["image"] == line.image) & (truth["name"] == line.name)]
        lanes.append(int(bands.iloc[(bands["cx"] - (line.x + line.w / 2)).abs().argmin()]["lane"]))
    table["lane"] = lanes
    full = truth[["image", "name", "lane", "true"]].merge(table, on=["image", "name", "lane"], how="left")
    return full


def weak_under_strong(work: Path, ij_jar: Path) -> pd.DataFrame:
    folder = work / "under"
    if not (folder / "truth.csv").exists():
        subprocess.run([sys.executable, "benchmark/make_under_strong.py", str(folder), "4"], cwd=ROOT, check=True)
    truth = pd.read_csv(folder / "truth.csv")
    lines = []
    for image, bands in truth.groupby("image", sort=False):
        pixels = np.array(Image.open(folder / f"{image}.tif"))

        def placed(name: str, height: int) -> list[tuple]:
            return [(float(round(band.cx - 32.5)), float(round(band.cy - height / 2)), 65.0, float(height))
                    for band in bands[bands["row"] == name].sort_values("lane").itertuples()]

        rows = {"Strong": placed("Strong", 10), "Target": placed("Target", 10), "Loading": placed("Loading", 20)}
        if (bands["row"] == "Below").any():
            rows["Below"] = placed("Below", 10)
        order = sorted(rows, key=lambda name: rows[name][0][1])
        nets = dict(zip(order, app_measure(pixels, [rows[name] for name in order])))
        for name in ("Target", "Loading"):
            for lane, (box, net) in enumerate(zip(rows[name], nets[name]), start=1):
                band = bands[(bands["row"] == name) & (bands["lane"] == lane)].iloc[0]
                lines.append({
                    "image": f"{image}.tif", "row": 1 if name == "Target" else 2, "name": name, "lane": lane,
                    "x": int(box[0]), "y": int(box[1]), "w": int(box[2]), "h": int(box[3]),
                    "distance": int(band.distance), "strong": float(band.strong), "true": float(band.true_signal),
                    "app": net,
                })
    boxes = pd.DataFrame(lines)
    table = joined(boxes, imagej(ij_jar, boxes, folder, work, "under"))
    # The check the macro of Dec 5 failed (fiji_measure.ijm, now removed): the line under
    # a weak band must begin at the dip between it and the strong band, never on or
    # beyond the strong band.  Rows: the centre of the weak band is y + h / 2, the
    # centre of the strong band `distance` above it.
    weak = table[table["name"] == "Target"]
    strong_centre = weak["y"] + weak["h"] / 2 - weak["distance"]
    table.loc[weak.index, "baseline starts, px below the strong band"] = weak["dip_above"] - strong_centre
    reached = weak[weak["dip_above"] - strong_centre < 3]
    if len(reached):
        raise SystemExit(f"imagej_three_ways.ijm: the baseline of {len(reached)} weak bands reaches the strong band "
                         f"(first: {reached.iloc[0]['image']} lane {reached.iloc[0]['lane']})")
    return table


def real_scans(work: Path, ij_jar: Path, scans: Path) -> pd.DataFrame:
    folder = work / "raw_tif"
    if not (folder / "pixels.csv").exists():
        subprocess.run([sys.executable, "benchmark/export_raw_tifs.py", str(scans), str(folder)],
                       cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
    boxes = batch_boxes(app_batch(scans, work / "app_scn"))
    return joined(boxes, imagej(ij_jar, boxes, folder, work, "real"))


LANES, PLACES = 8, 8


def noise_and_free(pixels: np.ndarray):
    """Pixel noise of the band-free membrane and the mask of what is occupied."""
    from core import blank

    occupied = blank.occupied(pixels)
    free = ~occupied
    values = pixels.astype(float)
    rough = values[1:-1, 1:-1] - (values[:-2, 1:-1] + values[2:, 1:-1] + values[1:-1, :-2] + values[1:-1, 2:]) / 4
    noise = 1.4826 * np.median(np.abs(rough[free[1:-1, 1:-1]])) / np.sqrt(1.25)
    return noise, occupied, free


def add_known_bands(sources: list[tuple[int, Path]], folder: Path, prefix: str, places: int,
                    apart: str = "whole row") -> pd.DataFrame:
    """Rows of eight bands of known amount, each half the one before (a peak of 64
    times the pixel noise down to half the noise), on band-free membrane of real scans.

    Every row is written as its own image (the scan with that one row added), so that
    rows never stand on each other.  ``apart``: how far two places on one scan must
    be: ``"whole row"`` (two band heights or one row width) or ``"half"`` (half a band
    height or half a lane pitch, the rule of the set E of Dec 11 2026).
    """
    folder.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(11)
    lines = []
    for number, path in sources:
        pixels = np.array(Image.open(path))
        high, wide = pixels.shape
        scale = 2 if wide > 500 else 1
        w, h, pitch = 22 * scale, 12 * scale, 28 * scale
        noise, occupied, free = noise_and_free(pixels)
        if free.sum() < 2000:
            continue
        span, half = LANES * pitch, int(2.5 * h)
        found = [
            (middle, left)
            for middle in range(half + 4, high - half - 4, max(2, h // 3))
            for left in range(6, wide - span - 6, max(4, pitch // 4))
            if occupied[middle - half:middle + half, left:left + span].mean() <= 0.03
        ]
        rng.shuffle(found)
        picked: list[tuple[int, int]] = []
        for middle, left in found:
            if apart == "half":
                far = all(abs(middle - other) >= h // 2 or abs(left - beside) >= pitch // 2 for other, beside in picked)
            else:
                far = all(abs(middle - other) >= 2 * h or abs(left - beside) >= span for other, beside in picked)
            if far:
                picked.append((middle, left))
            if len(picked) == places:
                break
        down = np.exp(-0.5 * ((np.arange(h) - (h - 1) / 2) / (h / 6)) ** 2)
        across = 1 / (1 + np.exp((np.abs(np.arange(w) - (w - 1) / 2) - 0.38 * w) / 1.0))
        shape = np.outer(down, across)
        unit, peak_of_one = shape / shape.sum(), shape.max() / shape.sum()
        # The strongest band: a peak of 64 times the noise, kept under saturation.
        top = min(64 * noise, 56000 - float(np.percentile(pixels[free], 99.5)))
        for place, (middle, left) in enumerate(picked):
            with_bands = pixels.astype(float)
            order = list(range(LANES)) if place % 2 == 0 else list(range(LANES))[::-1]
            name = f"{prefix}{number:02d}_p{place:02d}"
            for lane in range(LANES):
                amount = top / peak_of_one / 2 ** order[lane]
                x, y = left + lane * pitch + (pitch - w) // 2, middle - h // 2
                with_bands[y:y + h, x:x + w] += unit * amount
                lines.append({
                    "image": f"{name}.tif", "scan": path.stem, "row": 1, "lane": lane + 1,
                    "x": x, "y": y, "w": w, "h": h, "step": order[lane], "true": amount,
                    "peak / noise": top / noise / 2 ** order[lane],
                })
            Image.fromarray(np.clip(np.rint(with_bands), 0, 65535).astype(np.uint16)).save(folder / f"{name}.tif")
    return pd.DataFrame(lines)


def measure_known_bands(boxes: pd.DataFrame, folder: Path, work: Path, ij_jar: Path, name: str) -> pd.DataFrame:
    nets = []
    for image, row in boxes.groupby("image", sort=False):
        pixels = np.array(Image.open(folder / image))
        nets += app_measure(pixels, [[(band.x, band.y, band.w, band.h) for band in row.itertuples()]])[0]
    boxes = boxes.copy()
    boxes["app"] = nets
    return joined(boxes, imagej(ij_jar, boxes, folder, work, name))


def added_on_real(work: Path, ij_jar: Path) -> pd.DataFrame:
    """Rows of bands of known amount added on band-free membrane of the raw scans."""
    scans, folder = work / "raw_tif", work / "added"
    listed = work / "added_boxes.csv"
    if not listed.exists():
        sources = list(enumerate(sorted(scans.glob("*.tif")), start=1))
        add_known_bands(sources, folder, "A", PLACES).to_csv(listed, index=False)
    return measure_known_bands(pd.read_csv(listed), folder, work, ij_jar, "added")


SETS = Path(__file__).resolve().parent / "sets"


def read_scan(path: Path) -> np.ndarray:
    """The raw pixels of a .scn, read as the app reads them (as ``export_raw_tifs.py``)."""
    import io

    sys.path.insert(0, str(ROOT / "vendor" / "wb_tiff_exporter"))
    from scn_parser import inspect_scn_file
    from core.image_transform import image_array_to_raw_luminance

    with Image.open(io.BytesIO(inspect_scn_file(path).candidates[0].data)) as image:
        return np.ascontiguousarray(image_array_to_raw_luminance(np.array(image)).astype(np.uint16))


def set_e(work: Path, ij_jar: Path, listing: Path, raw_root: Path) -> pd.DataFrame:
    """Set E (Dec 11 2026): 10 real blots of different noise, bands of known amount
    added on their bare membrane, up to 16 rows of eight per blot.

    ``listing``: a JSON list of {"id": "E1", "path": "<folder>/<file>.scn"} with the
    paths under ``raw_root``.  The list and the images are not in the repository (the
    file names tell unpublished work); ``sets/set_e_ids.csv`` holds the hash of the
    pixels of each blot, and a blot whose pixels differ stops the run.
    """
    import hashlib
    import json

    scans, folder = work / "set_e_raw", work / "set_e"
    listed = work / "set_e_boxes.csv"
    if not listed.exists():
        scans.mkdir(parents=True, exist_ok=True)
        expected = pd.read_csv(SETS / "set_e_ids.csv").set_index("id")
        sources = []
        for entry in json.loads(listing.read_text(encoding="utf-8")):
            pixels = read_scan(raw_root / entry["path"])
            digest = hashlib.sha256(pixels.tobytes()).hexdigest()[:16]
            if digest != expected.loc[entry["id"], "sha256_16"]:
                raise SystemExit(f"set E {entry['id']}: the pixels are not those of the list ({digest})")
            number = int(entry["id"][1:])
            Image.fromarray(pixels).save(scans / f"E{number:02d}.tif")
            sources.append((number, scans / f"E{number:02d}.tif"))
        add_known_bands(sorted(sources), folder, "E", 16, apart="half").to_csv(listed, index=False)
    return measure_known_bands(pd.read_csv(listed), folder, work, ij_jar, "set_e")


# ── Tables ───────────────────────────────────────────────────────────────────

def with_known_amount(added: pd.DataFrame) -> pd.DataFrame:
    """The added bands that were really added.

    On a scan whose bare membrane shows no pixel noise (``noise_and_free`` gives 0, as on
    scan 03, a high-resolution scan whose neighbouring pixels are equal), the strongest
    band gets a peak of 64 x 0: nothing is added, ``true`` is 0 and ``peak / noise`` is
    not a number.  Such rows are kept in ``added.csv`` (leaving them out when the blots
    are made would move the random places of every later scan) and left out of every
    score here.
    """
    known = (added["true"] > 0) & np.isfinite(added["peak / noise"])
    return added[known]


def known_band_tables(added: pd.DataFrame, ways: list[str], title_of_set: str) -> list[str]:
    left_out = len(added) - len(with_known_amount(added))
    added = with_known_amount(added)
    text: list[str] = []
    text.append(f"## {title_of_set} ({added['scan'].nunique()} scans, "
                f"{added['image'].nunique()} rows of eight, {len(added)} bands)\n")
    text.append("Boxes on the added bands, the same for every way. Each step is half the amount of the "
                "one before; `peak / noise` is the height of the band over the pixel noise of the bare "
                "membrane (median over the scans)."
                + (f" {left_out} bands of true amount 0 (a scan with no measurable pixel noise, where "
                   "nothing was added) are left out." if left_out else "") + "\n")
    four = [way for way in ways if way not in ("rb50_8bit", "rawintden")]
    for title, how in (("Signed error %, median", "median"), ("Absolute error %, median", "abs")):
        lines = []
        for step, group in added.groupby("step", sort=True):
            line = {"step": step, "peak / noise": round(float(group["peak / noise"].median()), 1)}
            for way in four:
                error = (group[way] / group["true"] - 1) * 100
                line[way] = round(float(error.abs().median() if how == "abs" else error.median()), 1)
            lines.append(line)
        text.append(f"### {title}\n")
        text.append(markdown(pd.DataFrame(lines)) + "\n")
    text.append("### Each band against the strongest of its row: absolute error %, median\n")
    lines = []
    strongest = added[added["step"] == 0].set_index("image")
    for step, group in added[added["step"] > 0].groupby("step", sort=True):
        line = {"step": step, "true ratio": f"1/{2 ** step}"}
        for way in [way for way in ways if way != "rawintden"]:
            first = strongest.loc[group["image"], way].to_numpy()
            real_first = strongest.loc[group["image"], "true"].to_numpy()
            error = ((group[way].to_numpy() / first) / (group["true"].to_numpy() / real_first) - 1) * 100
            line[way] = round(float(np.nanmedian(np.abs(error))), 1)
        lines.append(line)
    text.append(markdown(pd.DataFrame(lines)) + "\n")
    return text


def tables(syn: pd.DataFrame, under: pd.DataFrame, real: pd.DataFrame | None,
           added: pd.DataFrame | None = None, extra: pd.DataFrame | None = None) -> str:
    text: list[str] = []
    ways = [way for way in METHODS if way in syn.columns]

    text.append("## Made-up blots with known amounts (50 blots, 760 bands)\n")
    text.append("Boxes: the app's own (Detect Band), the same for every way. `band err`: each band against "
                "lane 1 of its row; `norm err`: target / loading against lane 1; `amount`: the value itself "
                "against the true amount (median, signed; not for the 8-bit recipe, whose scale is another).\n")
    lines = []
    for way in ways:
        band, norm, missing = ratio_errors(syn, way)
        amount = ((syn[way] / syn["true"] - 1) * 100).median() if way != "rb50_8bit" else np.nan
        lines.append({
            "Way": METHODS[way], "band err %": round(float(np.mean(band)), 1),
            "norm err median %": round(float(np.median(norm)), 1), "norm err mean %": round(float(np.mean(norm)), 1),
            "norm err max %": round(float(np.max(norm)), 1), "amount %": round(float(amount), 1),
            "missing of 760": missing,
        })
    text.append(markdown(pd.DataFrame(lines)) + "\n")

    text.append("### Per blot: norm err mean % (the 10 blots without their copies)\n")
    lines = []
    for image in sorted(name for name in syn["image"].unique() if not re.search(r"_r\d+$", name)):
        line = {"Blot": image}
        for way in ways:
            _band, norm, _missing = ratio_errors(syn[syn["image"] == image], way)
            line[way] = round(float(np.mean(norm)), 1) if norm else np.nan
        lines.append(line)
    text.append(markdown(pd.DataFrame(lines)) + "\n")

    text.append("### Spread over a blot and its four noisy copies (CV % of target / loading against lane 1)\n")
    lines = []
    for way in ways:
        line = {"Way": METHODS[way]}
        for base in ("S01_dilution_flat", "S03_dilution_uneven", "S04_two_groups_fold2", "S08_low_signal"):
            line[base[:3]] = round(spread(syn, way, base), 1)
        lines.append(line)
    text.append(markdown(pd.DataFrame(lines)) + "\n")

    text.append("## A weak band 10, 12 or 15 pixels under a strong one (60 blots, 480 weak bands)\n")
    text.append("Boxes on the known place of each weak band (65 x 10 pixels) and of each loading band "
                "(65 x 20), the same for every way. `alone`: nothing below the weak band; `between`: a "
                "third band the same distance below it.\n")
    weak = under[under["name"] == "Target"].copy()
    starts = weak["baseline starts, px below the strong band"]
    text.append(f"Check of the ImageJ baseline (`gel_dips`): in all {len(weak)} weak bands the line begins at the "
                f"dip between the two bands, {starts.min():.0f} to {starts.max():.0f} pixels below the centre of "
                "the strong band; the strong band is in none of them. The run stops if it is.\n")
    weak["case"] = np.where(weak["image"].str.contains("_b"), "between", "alone")
    weak["of the strong %"] = (weak["true"] / 1.1e7 / weak["strong"] * 100).round(1)
    ways_here = [way for way in ways if way != "rawintden"]
    for title, how in (("Signed error % of the weak band, median", "median"),
                       ("Absolute error % of the weak band, median", "abs")):
        lines = []
        for (case, distance), group in weak.groupby(["case", "distance"], sort=True):
            line = {"case": case, "distance px": distance}
            for way in ways_here:
                if way == "rb50_8bit":
                    continue
                error = (group[way] / group["true"] - 1) * 100
                line[way] = round(float(error.abs().median() if how == "abs" else error.median()), 0)
            lines.append(line)
        text.append(f"### {title}\n")
        text.append(markdown(pd.DataFrame(lines)) + "\n")
    text.append("### Absolute error %, median, by how strong the weak band is against the strong one\n")
    weak["share"] = pd.cut(weak["of the strong %"], [0, 2.5, 5, 10, 20, 41], labels=["1-2.5", "3-5", "6-10", "14-20", "30-40"])
    lines = []
    for share, group in weak.groupby("share", observed=True):
        line = {"weak band, % of the strong one": share}
        for way in ways_here:
            if way == "rb50_8bit":
                continue
            line[way] = round(float(((group[way] / group["true"] - 1) * 100).abs().median()), 0)
        lines.append(line)
    text.append(markdown(pd.DataFrame(lines)) + "\n")
    text.append("### norm err % (weak / loading against lane 1), median\n")
    lines = []
    for (case, distance), group in weak.groupby(["case", "distance"], sort=True):
        blots = under[under["image"].isin(group["image"])]
        line = {"case": case, "distance px": distance}
        for way in ways_here:
            _band, norm, _missing = ratio_errors(blots, way)
            line[way] = round(float(np.median(norm)), 1) if norm else np.nan
        lines.append(line)
    text.append(markdown(pd.DataFrame(lines)) + "\n")

    if real is not None:
        measured = real[np.isfinite(real["app"])]
        text.append(f"## The raw scans ({measured['image'].nunique()} scans with boxes, {len(measured)} boxes)\n")
        text.append("No true amounts here: how far each way in ImageJ is from the app on the app's own "
                    "boxes, as the ratio of each lane to lane 1 of its row.\n")
        lines = []
        for way in [way for way in ways if way != "app"]:
            differences = []
            for (_image, _row), group in measured.groupby(["image", "row"]):
                first = group[group["lane"] == 1]
                if first.empty or not first["app"].iloc[0] > 0 or not first[way].iloc[0] > 0:
                    continue
                for line in group[group["lane"] > 1].itertuples():
                    one, other = line.app / first["app"].iloc[0], getattr(line, way) / first[way].iloc[0]
                    if one > 0 and np.isfinite(other):
                        differences.append(abs(other / one - 1) * 100)
            lines.append({
                "Way": METHODS[way], "lanes": len(differences),
                "median difference %": round(float(np.median(differences)), 1),
                "90th percentile %": round(float(np.percentile(differences, 90)), 1),
            })
        text.append(markdown(pd.DataFrame(lines)) + "\n")

    if added is not None:
        text += known_band_tables(added, ways, "Bands of known amount added on real membrane")
    if extra is not None:
        text += known_band_tables(extra, ways, "Set E: bands of known amount added on 10 real blots of different noise")
    return "\n".join(text)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("work", type=Path, help="folder for the blots and the raw outputs (large; not for the repository)")
    parser.add_argument("--ij", type=Path, required=True, help="ij.jar of ImageJ (1.54p was used)")
    parser.add_argument("--scn", type=Path, help="folder of raw .scn scans")
    parser.add_argument("--set-e", type=Path, metavar="LIST.json",
                        help="list of the 10 blots of set E (see benchmark/sets/README.md); needs --raw")
    parser.add_argument("--raw", type=Path, help="folder the paths of LIST.json start from")
    parser.add_argument("--out", type=Path, default=Path(__file__).parent / "results" / "imagej_three_ways")
    arguments = parser.parse_args()
    logging.disable(logging.CRITICAL)
    work = arguments.work.resolve()
    work.mkdir(parents=True, exist_ok=True)
    arguments.out.mkdir(parents=True, exist_ok=True)

    syn = made_up_blots(work, arguments.ij)
    under = weak_under_strong(work, arguments.ij)
    real = real_scans(work, arguments.ij, arguments.scn.resolve()) if arguments.scn else None
    added = added_on_real(work, arguments.ij) if arguments.scn else None
    extra = None
    if arguments.set_e:
        if not arguments.raw:
            parser.error("--set-e needs --raw")
        extra = set_e(work, arguments.ij, arguments.set_e.resolve(), arguments.raw.resolve())
        extra.to_csv(arguments.out / "set_e.csv", index=False)
    syn.to_csv(arguments.out / "syn.csv", index=False)
    under.to_csv(arguments.out / "under.csv", index=False)
    # The two cases of the weak band as tables of their own, with what each line is called in the handoff.
    between = under["image"].str.contains("_b")
    under[~between].to_csv(arguments.out / "under_open.csv", index=False)
    under[between].to_csv(arguments.out / "under_between.csv", index=False)
    if real is not None:
        real.to_csv(arguments.out / "real.csv", index=False)
        added.to_csv(arguments.out / "added.csv", index=False)
    text = tables(syn, under, real, added, extra)
    (arguments.out / "tables.md").write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
