"""Synthetic Western blots with known band amounts, for the tool benchmark.

    python make_synthetic.py OUT_FOLDER [REPLICATES]

Writes 16-bit TIFFs (bands bright on a dark membrane, like raw ChemiDoc
chemiluminescence) and truth.csv: one line per band with the true integrated
signal above background.  Every image has a target row and a loading-control
row, so the true normalised ratio (target / loading, relative to lane 1) is
known exactly.  Deterministic: the same seed gives the same files.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image

H, W = 520, 696
SERIES = [1.0, 0.75, 0.5, 0.35, 0.25, 0.15, 0.1, 0.05]


def band(shape, cx, cy, amount, width=52, height=9.0, sharp=4.0, smile=0.0, tilt=0.0, x_sigma=None):
    """One band: flat-topped across the lane, Gaussian down the lane.  Returns (image, integral)."""
    yy, xx = np.mgrid[0:shape[0], 0:shape[1]].astype(np.float64)
    dx = xx - cx
    centre_y = cy + smile * (dx / (width / 2.0)) ** 2 + tilt * dx
    across = 1.0 / (1.0 + np.exp((np.abs(dx) - width / 2.0) / sharp))
    down = np.exp(-0.5 * ((yy - centre_y) / (height / 2.355)) ** 2)
    img = across * down
    img *= amount / img.sum()
    return img, amount


def background(kind, rng):
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float64)
    if kind == "flat":
        return np.full((H, W), 1500.0)
    if kind == "gradient":
        return 900.0 + 2600.0 * xx / W + 800.0 * yy / H
    if kind == "uneven":
        bg = 1400.0 + 1200.0 * np.exp(-(((xx - 450) / 160) ** 2 + ((yy - 260) / 120) ** 2))
        return bg + 500.0 * np.sin(xx / 70.0) ** 2
    raise ValueError(kind)


def lanes(n, left=60, right=W - 60):
    step = (right - left) / n
    return [left + step * (i + 0.5) for i in range(n)], step


SPECS = [
    # name, background, target amounts (relative), loading amounts, options
    ("S01_dilution_flat", "flat", SERIES, [1.0] * 8, {}),
    ("S02_dilution_gradient", "gradient", SERIES, [1.0] * 8, {}),
    ("S03_dilution_uneven", "uneven", SERIES, [1.0] * 8, {}),
    ("S04_two_groups_fold2", "flat", [1, 1.1, 0.9, 2.0, 2.2, 1.8], [1.0, 1.05, 0.95, 1.0, 0.9, 1.1], {}),
    ("S05_unequal_loading", "gradient", [1.0] * 8, [1.0, 0.6, 1.4, 0.8, 1.2, 0.5, 1.0, 0.7], {}),
    ("S06_smile_tilt", "flat", SERIES, [1.0] * 8, {"smile": 3.0, "tilt": 0.02}),
    ("S07_saturated_top", "flat", [8.0, 5.0, 3.0, 1.5, 0.75, 0.4], [1.0] * 6, {}),
    ("S08_low_signal", "flat", [x * 0.12 for x in SERIES], [0.12] * 8, {"noise": 3.0}),
    ("S09_fuzzy_wide", "gradient", SERIES, [1.0] * 8, {"height": 22.0, "sharp": 9.0}),
    ("S10_close_rows", "flat", SERIES, [1.0] * 8, {"gap": 40}),
]

UNIT = 1.1e7  # integrated counts of a band of relative amount 1


def make(spec, out: Path, rng, suffix="", shift=None):
    name, bg_kind, target, loading, opt = spec
    n = len(target)
    centres, step = lanes(n)
    width = step * 0.68
    height = opt.get("height", 9.0)
    sharp = opt.get("sharp", 3.0)
    y_target = 170
    y_loading = y_target + opt.get("gap", 170)
    signal = np.zeros((H, W))
    rows = []
    for row_name, y, amounts in (("Target", y_target, target), ("Loading", y_loading, loading)):
        for lane, (cx, a) in enumerate(zip(centres, amounts), start=1):
            jitter_y = rng.normal(0, 1.0)
            img, total = band((H, W), cx, y + jitter_y, a * UNIT, width=width, height=height,
                              sharp=sharp, smile=opt.get("smile", 0.0), tilt=opt.get("tilt", 0.0))
            signal += img
            rows.append({"image": name + suffix, "row": row_name, "lane": lane, "true_signal": round(total, 1),
                         "cx": round(cx, 1), "cy": round(y + jitter_y, 1)})
    bg = background(bg_kind, rng)
    noise_scale = opt.get("noise", 1.0)
    expected = bg + signal
    # Shot-like noise plus read noise, in counts
    img = expected + rng.normal(0, 1, (H, W)) * np.sqrt(np.maximum(expected, 1)) * 1.5 * noise_scale \
        + rng.normal(0, 40 * noise_scale, (H, W))
    ceiling = 65535
    if shift:
        img = np.roll(img, shift, axis=(0, 1))
        for r in rows:
            r["cx"] = round(r["cx"] + shift[1], 1)
            r["cy"] = round(r["cy"] + shift[0], 1)
    clipped = np.clip(np.round(img), 0, ceiling).astype(np.uint16)
    sat_pixels = int((img >= ceiling).sum())
    Image.fromarray(clipped).save(out / f"{name}{suffix}.tif")
    for r in rows:
        r["saturated_pixels_in_image"] = sat_pixels
    return rows


def main(out_dir: str, replicates: int = 0):
    """replicates > 0: also write that many copies of each image with fresh noise
    and the whole image moved by 0-3 px (for the fluctuation test), named _r1, _r2..."""
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261205)
    rows = []
    for spec in SPECS:
        rows += make(spec, out, rng)
    for k in range(1, replicates + 1):
        rep_rng = np.random.default_rng(1000 + k)
        for spec in SPECS:
            shift = tuple(int(v) for v in rep_rng.integers(-3, 4, size=2))
            rows += make(spec, out, rep_rng, suffix=f"_r{k}", shift=shift)
    with (out / "truth.csv").open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)
    print(f"{len(SPECS)} images, {len(rows)} bands -> {out}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "synthetic", int(sys.argv[2]) if len(sys.argv) > 2 else 0)
