"""Synthetic blots whose bands differ in width, for the share of a band that is measured.

    python make_width_series.py OUT_FOLDER

Every blot has eight lanes and two rows of bands that are alike (a second
sample of the same bands), with the noise of make_synthetic.py.  "Width" is the
full width at half height of a band down its lane (FWHM: the width of its peak
on the lane profile); across the lane a band is 0.68 of the lane step wide
unless said otherwise.  A relative amount of 1 is the unit of make_synthetic.py.

- ``W_aAAA_hHH`` (21 blots, 2 images each): even membrane (1,500 counts).  All
  sixteen bands alike: relative amount 1, 0.25 or 0.05 (AAA = 100, 025, 005) and
  FWHM 5, 7, 9, 12, 16, 22 or 30 px.  One amount, many widths.
- ``C_aAAA_hHH`` (14 blots, 2 images each): the same for the amounts 1 and 0.25
  on a membrane that waves down the lane: 2,000 counts under the first row,
  which lies in the valley, and 3,000 under the second, which lies on the hump
  (curved by 0.17 counts per px per px under both, about what the "uneven"
  membrane of make_synthetic.py has at its hump).  A straight baseline cannot
  follow a curve: this is the case of GelBox's simulated images (Gulbulak et
  al. 2024), which had a curved background under one band.
- ``X_wWW`` (5 blots, 2 images each): even membrane, amount 1, FWHM 9 px, and a
  band that is 0.45, 0.55, 0.68, 0.80 or 0.90 of the lane step wide across its lane.
- ``G0`` (10 images): the dilution series of make_synthetic.py (1 down to 0.05),
  every band 9 px: the shape does not change with the amount.
- ``G1`` (10 images): the same amounts, FWHM = 18 px x amount^(1/3) (18 px at 1,
  6.6 px at 0.05): a stronger band is wider down the lane.
- ``G2`` (10 images): as G1, and across the lane the band is 0.80 x amount^(1/6)
  of the lane step wide (58 px at 1, 35 px at 0.05): wider both ways.

The wave of the membrane and the two laws of G1 and G2 are made up: no
measurement of real blots stands behind them.  Further images of a blot have
fresh noise (_r1, _r2 ...).  truth.csv has one line per band with its amount,
its shape and the membrane under it.  Deterministic.
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

import numpy as np
from PIL import Image

from make_synthetic import H, W, SERIES, UNIT, band, lanes

AMOUNTS = (1.0, 0.25, 0.05)
AMOUNTS_ON_THE_WAVE = (1.0, 0.25)
WIDTHS = (5.0, 7.0, 9.0, 12.0, 16.0, 22.0, 30.0)
ACROSS = 0.68                      # width of a band across its lane, as a share of the lane step
ACROSS_SERIES = (0.45, 0.55, 0.68, 0.80, 0.90)
SHARP = 3.0
ROWS = (170, 340)                  # the two rows of bands
EVEN = 1500.0
WAVE = (2000.0, 3000.0)            # counts under the first and under the second row


def grows_down(amount: float) -> float:
    """FWHM down the lane of a band that widens with its amount (G1, G2)."""
    return 18.0 * amount ** (1.0 / 3.0)


def grows_across(amount: float) -> float:
    """Width across the lane, as a share of the lane step, of a band that widens both ways (G2)."""
    return 0.80 * amount ** (1.0 / 6.0)


def membrane(kind: str) -> np.ndarray:
    if kind == "even":
        return np.full((H, W), EVEN)
    if kind == "wavy":
        low, high = WAVE
        rows = np.arange(H, dtype=np.float64)
        wave = (low + high) / 2.0 - (high - low) / 2.0 * np.cos(2.0 * np.pi * (rows - ROWS[0]) / (2.0 * (ROWS[1] - ROWS[0])))
        return np.repeat(wave[:, None], W, axis=1)
    raise ValueError(kind)


def specs() -> list[tuple[str, str, list[tuple[float, float, float]], int]]:
    """(name, membrane, [(amount, FWHM down the lane, share of the lane step across it) per lane], images)."""
    out = []
    for amount in AMOUNTS:
        for width in WIDTHS:
            out.append((f"W_a{int(round(amount * 100)):03d}_h{int(width):02d}", "even", [(amount, width, ACROSS)] * 8, 2))
    for amount in AMOUNTS_ON_THE_WAVE:
        for width in WIDTHS:
            out.append((f"C_a{int(round(amount * 100)):03d}_h{int(width):02d}", "wavy", [(amount, width, ACROSS)] * 8, 2))
    for across in ACROSS_SERIES:
        out.append((f"X_w{int(round(across * 100)):02d}", "even", [(1.0, 9.0, across)] * 8, 2))
    out.append(("G0", "even", [(a, 9.0, ACROSS) for a in SERIES], 10))
    out.append(("G1", "even", [(a, grows_down(a), ACROSS) for a in SERIES], 10))
    out.append(("G2", "even", [(a, grows_down(a), grows_across(a)) for a in SERIES], 10))
    return out


def make(name: str, kind: str, bands: list[tuple[float, float, float]], out: Path, rng) -> list[dict]:
    centres, step = lanes(len(bands))
    signal = np.zeros((H, W))
    rows = []
    for row, y in enumerate(ROWS, start=1):
        under = "even" if kind == "even" else ("valley", "hump")[row - 1]
        for lane, (cx, (amount, down, across)) in enumerate(zip(centres, bands), start=1):
            cy = y + rng.normal(0, 1.0)
            img, total = band((H, W), cx, cy, amount * UNIT, width=step * across, height=down, sharp=SHARP)
            signal += img
            rows.append({"image": name, "row": row, "lane": lane, "true_signal": round(total, 1),
                         "cx": round(cx, 3), "cy": round(cy, 3), "amount": amount, "fwhm_down": round(down, 3),
                         "width_across": round(step * across, 3), "sharp": SHARP, "membrane": under})
    expected = membrane(kind) + signal
    img = expected + rng.normal(0, 1, (H, W)) * np.sqrt(expected) * 1.5 + rng.normal(0, 40, (H, W))
    Image.fromarray(np.clip(np.round(img), 0, 65535).astype(np.uint16)).save(out / f"{name}.tif")
    return rows


def main(out_dir: str) -> None:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(20261225)
    rows = []
    for name, kind, bands, images in specs():
        for k in range(images):
            rows += make(name + (f"_r{k}" if k else ""), kind, bands, out, rng)
    with (out / "truth.csv").open("w", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    print(f"{len(rows)} bands in {len({row['image'] for row in rows})} images -> {out}")


if __name__ == "__main__":
    main(sys.argv[1])
