"""Find the band rows of a whole blot image without a hand-drawn box.

``detect_lanes_in_roi`` (core.lane_auto_detect) places boxes inside a rectangle
the user drew around one group of bands and needs the lane count.  This module
supplies both for the common case, so boxes can appear as soon as an image is
opened:

1. the strong band rows of the whole image are located (faint extra rows and
   rows touching the image border are left out);
2. the lane count is estimated from the row with the most separate bands,
   unless the caller already knows it;
3. each strong row gets its own tight rectangle, exactly like the box a user
   would draw around it, and ``detect_lanes_in_roi`` runs inside it.

Every row is detected on its own because membrane strips are often cut and
imaged side by side: their lanes need not line up.

The estimate is a first guess.  Callers must let the user change the lane
count and run the detection again.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from core import lane_auto_detect as lad
from utils.logger import get_logger

log = get_logger(__name__)

Rect = tuple[float, float, float, float]  # x, y, width, height

MAX_AUTO_ROWS = 4
MIN_LANES = 1
MAX_LANES = 24
# A row must reach this share of the strongest row to be boxed automatically.
STRONG_ROW_SHARE = 0.30
# An edge lane under this share of the typical band is treated as blank.
EDGE_EMPTY_SHARE = 0.10


def _strong_rows(signal: np.ndarray) -> list[dict]:
    """Band rows worth boxing: clear of the border and not faint by comparison."""
    height = signal.shape[0]
    rows = [
        row for row in lad.find_band_rows(signal)
        if row["top"] > 2 and row["bottom"] < height - 3
    ]
    if not rows:
        return []
    strongest = max(row["strength"] for row in rows)
    rows = [row for row in rows if row["strength"] >= STRONG_ROW_SHARE * strongest]
    rows.sort(key=lambda row: -row["strength"])
    return sorted(rows[:MAX_AUTO_ROWS], key=lambda row: row["center"])


def _row_line(signal: np.ndarray, row: dict) -> np.ndarray:
    from scipy.ndimage import gaussian_filter1d

    width = signal.shape[1]
    line = signal[row["top"]:row["bottom"] + 1].sum(axis=0)
    return gaussian_filter1d(line, max(1.0, width / 300.0))


def _band_peaks(line: np.ndarray) -> list[int]:
    """Columns of the separate bands along one row.

    A bump counts when it stands out from its own surroundings (prominence of
    at least 30 % of its height), so faint bands next to strong ones count,
    while ripples on top of one band do not.
    """
    from scipy.signal import find_peaks, peak_prominences

    top = float(line.max()) if line.size else 0.0
    if top <= 0:
        return []
    padded = np.concatenate([[0.0], line, [0.0]])
    peaks, _ = find_peaks(padded, height=0.05 * top)
    if len(peaks) == 0:
        return []
    prominences = peak_prominences(padded, peaks)[0]
    kept = [
        (int(peak - 1), float(padded[peak]))
        for peak, prominence in zip(peaks, prominences)
        if prominence >= 0.3 * padded[peak]
    ]
    if len(kept) >= 3:
        # Two peaks much closer than the usual lane spacing are one band.
        gaps = np.diff([column for column, _ in kept])
        usual = float(np.median(gaps))
        merged = [kept[0]]
        for column, value in kept[1:]:
            if column - merged[-1][0] < 0.55 * usual:
                if value > merged[-1][1]:
                    merged[-1] = (column, value)
            else:
                merged.append((column, value))
        kept = merged
    return [column for column, _ in kept]


def _signal_extent(line: np.ndarray) -> tuple[int, int] | None:
    """First and last column where the row carries signal."""
    lifted = np.cbrt(np.clip(line, 0.0, None))
    top = float(lifted.max()) if lifted.size else 0.0
    if top <= 0:
        return None
    on = np.flatnonzero(lifted > 0.25 * top)
    if on.size == 0:
        return None
    return int(on[0]), int(on[-1]) + 1


def estimate_lane_count(pixels: np.ndarray) -> int | None:
    """Best guess of the number of lanes on a blot image, or None."""
    prepared = _prepare(pixels)
    if prepared is None:
        return None
    signal, rows, _margin, _light = prepared
    return _estimate_from_rows(signal, rows)


def _estimate_from_rows(signal: np.ndarray, rows: list[dict]) -> int | None:
    counts = [len(_band_peaks(_row_line(signal, row))) for row in rows]
    counts = [count for count in counts if count > 0]
    if not counts:
        return None
    return int(min(MAX_LANES, max(MIN_LANES, max(counts))))


def _prepare(pixels: np.ndarray) -> tuple[np.ndarray, list[dict], int, bool] | None:
    gray = lad._to_float_gray(pixels)
    img_h, img_w = gray.shape
    margin = max(3, int(round(min(img_h, img_w) * 0.02)))
    if img_h - 2 * margin < 12 or img_w - 2 * margin < 12:
        return None
    region = gray[margin:img_h - margin, margin:img_w - margin]
    light_on_dark = lad.infer_light_on_dark(region)
    signal = lad._prepare_signal(region, light_on_dark)
    rows = _strong_rows(signal)
    if not rows:
        return None
    return signal, rows, margin, light_on_dark


def detect_blot(
    pixels: np.ndarray,
    lane_count: int | None = None,
    *,
    include_adjacent: bool = False,
) -> dict[str, Any]:
    """Box the strong band rows of a whole image.

    Returns ``{"rows": [...], "lane_count": int, "estimated": bool,
    "light_on_dark": bool, "adjacent_rows": [...]}``.  Each row is
    ``{"row_index", "roi", "lanes"}`` where ``lanes`` has the shape
    ``detect_lanes_in_roi`` returns, holding exactly one band per lane.
    ``rows`` is empty when nothing reliable was found.
    """
    estimated = lane_count is None
    result: dict[str, Any] = {
        "rows": [], "lane_count": 0, "estimated": estimated,
        "light_on_dark": True, "adjacent_rows": [],
    }
    prepared = _prepare(pixels)
    if prepared is None:
        return result
    signal, rows, margin, light_on_dark = prepared
    result["light_on_dark"] = bool(light_on_dark)
    if lane_count is None:
        lane_count = _estimate_from_rows(signal, rows)
    if not lane_count:
        return result
    lane_count = int(min(MAX_LANES, max(MIN_LANES, lane_count)))

    found, adjacent = _detect_rows(
        pixels, signal, rows, margin, light_on_dark, lane_count, include_adjacent)
    # A guessed count that leaves the first or last lane empty in every row
    # was one too high: a speck beside the bands was counted as a band.
    retries = 2 if estimated else 0
    while retries and lane_count > 2 and found and _edge_lane_empty(found, signal, margin):
        retries -= 1
        fewer, fewer_adjacent = _detect_rows(
            pixels, signal, rows, margin, light_on_dark, lane_count - 1, include_adjacent)
        if len(fewer) < len(found):
            break
        lane_count -= 1
        found, adjacent = fewer, fewer_adjacent

    result["lane_count"] = lane_count
    result["rows"] = found
    result["adjacent_rows"] = adjacent
    log.info(
        "Whole-blot detection: %d row(s) × %d lane(s)%s",
        len(found), lane_count, " (estimated)" if estimated else "",
    )
    return result


def _edge_lane_empty(found: list[dict], signal: np.ndarray, margin: int) -> bool:
    """True when the first or the last lane is blank in every row.

    Blank means under ``EDGE_EMPTY_SHARE`` of the row's typical band, which
    keeps faint real bands (typically 20 % or more) and drops stray specks.
    """
    shares: list[tuple[float, float]] = []
    for row in found:
        sums = []
        for lane in row["lanes"]:
            x, y, w, h = lane["bands"][0]["band_rect"]
            x0, y0 = int(x - margin), int(y - margin)
            box = signal[max(0, y0):y0 + int(h) + 1, max(0, x0):x0 + int(w) + 1]
            sums.append(float(box.sum()))
        typical = float(np.median(sums))
        if typical <= 0:
            return False
        shares.append((sums[0] / typical, sums[-1] / typical))
    return any(
        all(share[edge] < EDGE_EMPTY_SHARE for share in shares) for edge in (0, 1)
    )


def _detect_rows(
    pixels: np.ndarray,
    signal: np.ndarray,
    rows: list[dict],
    margin: int,
    light_on_dark: bool,
    lane_count: int,
    include_adjacent: bool,
) -> tuple[list[dict], list[dict]]:
    found: list[dict] = []
    adjacent: list[dict] = []
    sig_h, sig_w = signal.shape
    for position, row in enumerate(rows):
        line = _row_line(signal, row)
        extent = _signal_extent(line)
        if extent is None:
            continue
        left, right = extent
        pitch = max(4.0, (right - left) / lane_count)
        side = 0.6 * pitch
        x1 = max(0.0, left - side)
        x2 = min(float(sig_w), right + side)
        row_h = max(3, row["bottom"] - row["top"] + 1)
        pad = max(4.0, 1.2 * row_h)
        y1 = row["top"] - pad
        y2 = row["bottom"] + 1 + pad
        # Stay clear of the neighbouring strong rows.
        if position > 0:
            y1 = max(y1, (rows[position - 1]["bottom"] + row["top"]) / 2.0)
        if position < len(rows) - 1:
            y2 = min(y2, (row["bottom"] + rows[position + 1]["top"]) / 2.0)
        y1 = max(0.0, y1)
        y2 = min(float(sig_h), y2)
        roi: Rect = (margin + x1, margin + y1, x2 - x1, y2 - y1)
        detection = lad.detect_lanes_in_roi(
            pixels, roi, lane_count,
            light_on_dark=light_on_dark,
            include_adjacent=include_adjacent,
        )
        if not detection["lanes"] or not any(lane["bands"] for lane in detection["lanes"]):
            continue
        centre_y = margin + row["center"]
        row_index = len(found) + 1
        lanes = []
        for lane in detection["lanes"]:
            if not lane["bands"]:
                continue
            band = min(
                lane["bands"],
                key=lambda b: abs(b["band_rect"][1] + b["band_rect"][3] / 2.0 - centre_y),
            )
            kept = dict(band)
            kept["band_index"] = 1
            kept["row_index"] = row_index
            lanes.append({
                "lane_index": lane["lane_index"],
                "lane_rect": lane["lane_rect"],
                "bands": [kept],
            })
        if len(lanes) != lane_count:
            continue
        found.append({"row_index": row_index, "roi": roi, "lanes": lanes})
        if detection.get("adjacent_rows"):
            adjacent.append({"row_index": row_index})
    return found, adjacent
