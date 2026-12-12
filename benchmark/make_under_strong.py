"""Synthetic blots with a weak band of known amount close under a strong one.

    python make_under_strong.py OUT_FOLDER [COPIES]

Twelve blots (U_d10_s05 ... U_d15_s10, and the same with "_b"): eight lanes; in every lane a strong band
(row "Strong", relative amount 0.5 or 1), a weak band 10, 12 or 15 px below its
centre (row "Target", a dilution series from 0.2 down to 0.01) and a loading
band further down (row "Loading").  The "_b" blots have a third band (row
"Below", relative amount 0.1) the same distance under the weak one, so that
the weak band has a neighbour on both sides.  The close bands are 5 px high (full
width at half height), so that they stand apart as on a real blot; with the
9 px of make_synthetic.py they run into one band at these distances.  COPIES more images of each with fresh
noise (_r1, _r2 ...).  Bands, background and noise as in make_synthetic.py;
truth.csv has one line per band.  Deterministic.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from make_synthetic import H, W, SERIES, UNIT, band, lanes

DISTANCES = (10, 12, 15)
STRONG = (0.5, 1.0)
WEAK_TOP = 0.2
CLOSE_BAND_HEIGHT = 5.0
Y_STRONG, Y_LOADING = 170, 340


BELOW = 0.1


def make(distance: int, strong: float, out: Path, rng, suffix: str = "", below: bool = False) -> list[dict]:
    name = f"U_d{distance}_s{int(strong * 10):02d}{'_b' if below else ''}{suffix}"
    centres, step = lanes(8)
    width = step * 0.68
    signal = np.zeros((H, W))
    rows = []
    for lane, cx in enumerate(centres, start=1):
        y = Y_STRONG + rng.normal(0, 1.0)          # the two close bands move together
        for row_name, cy, amount in (
            ("Strong", y, strong),
            ("Target", y + distance, WEAK_TOP * SERIES[lane - 1]),
            *([("Below", y + 2 * distance, BELOW)] if below else []),
            ("Loading", Y_LOADING + rng.normal(0, 1.0), 1.0),
        ):
            height = 9.0 if row_name == "Loading" else CLOSE_BAND_HEIGHT
            img, total = band((H, W), cx, cy, amount * UNIT, width=width, height=height, sharp=3.0)
            signal += img
            rows.append({"image": name, "row": row_name, "lane": lane, "true_signal": round(total, 1),
                         "cx": round(cx, 1), "cy": round(cy, 1), "distance": distance, "strong": strong})
    expected = 1500.0 + signal
    img = expected + rng.normal(0, 1, (H, W)) * np.sqrt(expected) * 1.5 + rng.normal(0, 40, (H, W))
    Image.fromarray(np.clip(np.round(img), 0, 65535).astype(np.uint16)).save(out / f"{name}.tif")
    return rows


def main(out_dir: str, copies: int = 0) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rows = []
    for k in range(copies + 1):
        rng = np.random.default_rng(20261211 + k)
        for distance in DISTANCES:
            for strong in STRONG:
                rows += make(distance, strong, out, rng, suffix=f"_r{k}" if k else "")
        rng = np.random.default_rng(20261311 + k)
        for distance in DISTANCES:
            for strong in STRONG:
                rows += make(distance, strong, out, rng, suffix=f"_r{k}" if k else "", below=True)
    with (out / "truth.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} bands in {len({row['image'] for row in rows})} images -> {out}")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 0)
