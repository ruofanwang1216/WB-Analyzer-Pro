"""Automatic lane + band finding inside one user-drawn ROI (densitometry mode).

The user draws one large rectangle around the blot area and says how many
lanes it contains.  This module then

1. works on native-depth pixels (16-bit stays 16-bit) and stretches them by the
   ROI's own intensity range, so faint bands are not lost to an 8-bit cut;
2. removes a fitted background plane and the noise floor;
3. finds the horizontal band rows from the pooled row profile;
4. fits exactly ``lane_count`` lane centres to the column profile with a
   near-equal-pitch model that tolerates small offsets and group gaps, so
   empty lanes still get a position;
5. places one box per (lane, band row).  All boxes of a row share the same
   width and height (equal Area, as in the manual workflow) but each lane may
   shift vertically a little to follow smiling / tilted bands.

Coordinates are returned in the same pixel space as ``pixels`` (callers pass
presentation-space pixels, which equal canvas scene coordinates).
"""
from __future__ import annotations

from typing import Any

import numpy as np

from utils.logger import get_logger

log = get_logger(__name__)

Rect = tuple[float, float, float, float]  # x, y, width, height

MAX_BAND_ROWS = 8
# Brightest signal in a region, relative to its background noise, below which
# the region is treated as empty. Blank membrane measures 4-12 on the sample
# blots; the faintest real bands measure 23 and up.
MIN_SIGNAL_TO_NOISE = 14.0
# A band ends where its line falls to this fraction of its peak (its "foot").
_BAND_FOOT = 0.12


# ── Pixel preparation ─────────────────────────────────────────────────────────


def _to_float_gray(pixels: np.ndarray) -> np.ndarray:
    arr = np.asarray(pixels)
    if arr.ndim == 3:
        rgb = arr[:, :, :3].astype(np.float64)
        return 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    if arr.ndim != 2:
        raise ValueError(f"Unexpected image shape: {arr.shape}")
    return arr.astype(np.float64)


def infer_light_on_dark(region: np.ndarray) -> bool:
    """True when signal is brighter than background (raw chemiluminescence)."""
    # Remove the background gradient first; otherwise a tilted background
    # can outweigh faint bands and flip the answer.
    h, w = region.shape
    yy, xx = np.mgrid[0:h, 0:w]
    design = np.column_stack([np.ones(h * w), xx.ravel() / max(1, w), yy.ravel() / max(1, h)])
    coeffs, *_ = np.linalg.lstsq(design, region.ravel(), rcond=None)
    resid = region.ravel() - design @ coeffs
    lo, med, hi = np.percentile(resid, [0.5, 50.0, 99.5])
    return (hi - med) >= (med - lo)


def _fit_background_plane(img: np.ndarray) -> np.ndarray:
    """Robust plane fit using only the darker (background) pixels."""
    h, w = img.shape
    yy, xx = np.mgrid[0:h, 0:w]
    design = np.column_stack([np.ones(h * w), xx.ravel() / max(1, w), yy.ravel() / max(1, h)])
    values = img.ravel()
    mask = values <= np.percentile(values, 50)
    coeffs = np.zeros(3)
    for _ in range(3):
        if mask.sum() < 8:
            break
        coeffs, *_ = np.linalg.lstsq(design[mask], values[mask], rcond=None)
        # The last digits of a least-squares fit differ between computers
        # (the linear algebra library is not the same everywhere), and a
        # difference of 1e-12 here moved whole boxes on some blots.  Nine
        # digits are far more than the plane needs and the same everywhere.
        coeffs = np.array([float(f"{value:.9g}") for value in coeffs])
        resid = values - design @ coeffs
        mask = resid <= np.percentile(resid, 40)
    return (design @ coeffs).reshape(h, w)


def _prepare_signal(region: np.ndarray, light_on_dark: bool) -> np.ndarray:
    """Background-free signal stretched to the ROI's own range (≈0..1)."""
    return _signal_and_grain(region, light_on_dark)[0]


def _signal_and_grain(
    region: np.ndarray, light_on_dark: bool, *, noise_from_steps: bool = False,
) -> tuple[np.ndarray, float]:
    """The prepared signal and how grainy it is.

    The grain is the noise of the empty membrane as a share of the band signal
    (both after smoothing): about 0.01 on a clean exposure, 0.03 and more on a
    long exposure of faint bands, where the grain itself makes bumps along a
    row of bands.  0.0 when there is no signal to compare with.

    The noise is read from the darker half of the region, which is membrane
    when the region is much larger than its bands.  In a region drawn closely
    round a row the darker half is the flanks of the bands themselves and
    reads several times too noisy; ``noise_from_steps`` reads the noise from
    the steps between pixels a few apart along each line instead, which the
    bands hardly touch.
    """
    from scipy.ndimage import gaussian_filter

    img = region if light_on_dark else (region.max() - region)
    sigma = max(0.8, min(img.shape) / 160.0)
    smooth = gaussian_filter(img, sigma)
    resid = smooth - _fit_background_plane(smooth)
    below = resid[resid <= np.median(resid)]
    noise = 1.4826 * np.median(np.abs(below - np.median(below))) if below.size else 0.0
    if noise_from_steps:
        lag = max(3, int(np.ceil(4 * sigma)))   # far enough apart to be independent
        if smooth.shape[1] > lag + 2:
            steps = smooth[:, lag:] - smooth[:, :-lag]
            noise = 1.4826 * float(np.median(np.abs(steps - np.median(steps)))) / np.sqrt(2.0)
    signal = np.clip(resid - np.median(below) - 2.0 * noise, 0.0, None) if below.size else np.clip(resid, 0, None)
    scale = np.percentile(signal, 99.7)
    if scale <= 0:
        scale = signal.max()
    if scale <= 0:
        return np.zeros_like(signal), 0.0
    if noise > 0 and scale < MIN_SIGNAL_TO_NOISE * noise:
        # Only membrane noise in this region. Stretching it to full range
        # would invent "bands"; report no signal so callers can fall back.
        return np.zeros_like(signal), 0.0
    return np.clip(signal / scale, 0.0, 1.5), float(noise / scale)


# Places of a box whose sums differ by less than this share hold the same band.
BOX_SAME_SUM = 0.03
# A faint row in a hand-drawn region: how far its line average must stand above
# the membrane, in noise levels of such an average, and how much of the
# region's height it may take (more is a slope of the membrane, not a band).
# On the grainy long exposures looked at, regions with no band read up to
# about 3.5 and faint rows that the eye sees plainly 5.9 and more.
FAINT_ROW_SIGMA = 4.5
FAINT_ROW_MAX_SHARE = 0.6


def _faint_row_signal(region: np.ndarray, light_on_dark: bool) -> np.ndarray | None:
    """Signal of one faint row of bands that only shows once lines are averaged.

    On a long exposure a faint band may rise less above the membrane than the
    grain does from pixel to pixel, so ``_prepare_signal`` finds only noise.
    Averaged along a line of the region the grain is many times smaller and
    the row stands out.  Returns the signal (0..1.5, as ``_prepare_signal``),
    or None when no line stands out.
    """
    from scipy.ndimage import gaussian_filter

    img = region if light_on_dark else (region.max() - region)
    h, w = img.shape
    if h < 5 or w < 8:
        return None
    lines = img.mean(axis=1)
    membrane = float(np.median(lines[lines <= np.median(lines)]))
    # Grain from pixel to pixel (differences along a line are free of the row).
    steps = np.diff(img, axis=1)
    grain = 1.4826 * float(np.median(np.abs(steps - np.median(steps)))) / np.sqrt(2.0)
    if grain <= 0:
        return None
    line_noise = grain / np.sqrt(w)
    height = float(lines.max()) - membrane
    if height < FAINT_ROW_SIGMA * line_noise:
        return None
    if np.count_nonzero(lines - membrane > 0.5 * height) > FAINT_ROW_MAX_SHARE * h:
        return None
    # A row falls off again on both sides.  A tilted membrane, or the glow of
    # a strong row outside the region, only climbs towards one edge.
    peak = int(np.argmax(lines))
    half = membrane + 0.5 * height
    if peak == 0 or peak == h - 1 or lines[:peak].min() > half or lines[peak + 1:].min() > half:
        return None
    smooth = gaussian_filter(img, max(0.8, min(img.shape) / 160.0))
    signal = np.clip(smooth - membrane - 0.25 * height, 0.0, None)
    # Only the lines of the row itself, in one piece round its highest line:
    # the grain elsewhere is not a band.
    in_row = lines - membrane > 0.25 * height
    top = bottom = peak
    while top > 0 and in_row[top - 1]:
        top -= 1
    while bottom < h - 1 and in_row[bottom + 1]:
        bottom += 1
    signal[:top] = 0.0
    signal[bottom + 1:] = 0.0
    scale = float(np.percentile(signal[signal > 0], 99.7)) if signal.any() else 0.0
    if scale <= 0:
        return None
    return np.clip(signal / scale, 0.0, 1.5)


# Lines above and below a hand-drawn region in which the valleys beside a
# faint row may lie when the region itself ends on the row.
FAINT_ROW_CONTEXT = 8


def _faint_rows_between_valleys(
    around: np.ndarray, first: int, count: int, light_on_dark: bool,
) -> tuple[np.ndarray | None, int, tuple[int, int] | None]:
    """A faint row that stands between two valleys of the line profile; how many such rows.

    ``_faint_row_signal`` asks for the highest line of the region to lie
    inside it, over the membrane.  A region that reaches onto the flank of a
    strong band, or down to another row, has its highest line at an edge, and
    its faint row is a bump on a slope: a top of the line profile with a
    valley on each side.  Each such top is measured over the straight line
    between its two valleys (on the profile smoothed over three lines, so that
    one noisy line does not end a row), and counts as a row when it stands
    ``FAINT_ROW_SIGMA`` noise levels of a line average above that line.

    ``around`` is the region with some lines above and below it, of which
    ``count`` lines from ``first`` on are the region: the top of a row must
    lie in the region, its valleys may lie just outside (a region drawn
    closely may end on the row).

    Returns the signal of the row nearest the middle of the region, for the
    lines of the region (0..1.5, as ``_faint_row_signal``; None when there is
    none), the number of rows of the region that stand out, and the lines of
    the region between which the row lies (its two valleys, or the edge of
    the region where a valley lies outside it).
    """
    from scipy.ndimage import gaussian_filter

    img = around if light_on_dark else (around.max() - around)
    h, w = img.shape
    if count < 5 or w < 8:
        return None, 0, None
    lines = img.mean(axis=1)
    steps = np.diff(img[first:first + count], axis=1)
    grain = 1.4826 * float(np.median(np.abs(steps - np.median(steps)))) / np.sqrt(2.0)
    if grain <= 0:
        return None, 0, None
    line_noise = grain / np.sqrt(w)
    padded = np.concatenate([lines[:1], lines, lines[-1:]])
    level = (padded[:-2] + padded[1:-1] + padded[2:]) / 3.0
    found: list[tuple[int, int, int, float]] = []    # top, valley above, valley below, height
    for top in range(max(1, first), min(h - 1, first + count)):
        if not (level[top] > level[top - 1] and level[top] >= level[top + 1]):
            continue
        above = top
        while above > 0 and level[above - 1] < level[above]:
            above -= 1
        below = top
        while below < h - 1 and level[below + 1] < level[below]:
            below += 1
        if above == top or below == top:
            continue
        rows = np.arange(above, below + 1)
        under = np.interp(rows, [above, below], [level[above], level[below]])
        height = float(np.max(lines[above:below + 1] - under))
        if height >= FAINT_ROW_SIGMA * line_noise:
            found.append((top, above, below, height))
    if not found:
        return None, 0, None
    middle = first + (count - 1) / 2.0
    top, above, below, height = min(found, key=lambda row: (abs(row[0] - middle), row[0]))
    under = np.interp(np.arange(h), [above, below], [level[above], level[below]])
    smooth = gaussian_filter(img, max(0.8, min(count, w) / 160.0))
    signal = np.clip(smooth - under[:, None] - 0.25 * height, 0.0, None)
    # Only the lines of the row itself, in one piece round its top, between its valleys.
    in_row = level - under > 0.25 * height
    start = end = top
    while start > above and in_row[start - 1]:
        start -= 1
    while end < below and in_row[end + 1]:
        end += 1
    signal[:start] = 0.0
    signal[end + 1:] = 0.0
    signal = signal[first:first + count]
    scale = float(np.percentile(signal[signal > 0], 99.7)) if signal.any() else 0.0
    if scale <= 0:
        return None, 0, None
    within = (max(0, above - first), min(count - 1, below - first))
    return np.clip(signal / scale, 0.0, 1.5), len(found), within


def _faint_row_across_the_lanes(
    region: np.ndarray, light_on_dark: bool, first: int, last: int,
) -> np.ndarray:
    """How far the bands of a faint row reach from side to side.

    ``_faint_row_signal`` measures every pixel from one level, the lines of
    the region above and below the row.  Under a strong band those lines are
    its tail, and a lane whose tail is lower than the others' loses the
    fainter end of its band: the box then covers only a part of the band.
    Across the lanes the bands end where the columns fall to the level of the
    gaps between the lanes, whatever lies under the row.  Returns the average
    of the lines ``first`` to ``last`` (not included) of the region, above
    the lowest tenth of its columns.
    """
    from scipy.ndimage import gaussian_filter1d

    img = region if light_on_dark else (region.max() - region)
    line = gaussian_filter1d(img[first:last].mean(axis=0), 0.8)
    return np.clip(line - np.percentile(line, 10.0), 0.0, None)


# ── Band rows ────────────────────────────────────────────────────────────────


def _row_extent(profile: np.ndarray, peak: int, floor_frac: float = 0.25) -> tuple[int, int]:
    """Walk outwards from a peak until the profile falls to floor_frac*peak or rises again."""
    target = profile[peak] * floor_frac
    top = peak
    while top > 0 and profile[top - 1] > target and profile[top - 1] <= profile[top] * 1.02:
        top -= 1
    bottom = peak
    n = len(profile)
    while bottom < n - 1 and profile[bottom + 1] > target and profile[bottom + 1] <= profile[bottom] * 1.02:
        bottom += 1
    return top, bottom


def band_spans_in_boxes(
    pixels: np.ndarray,
    boxes: list[tuple[float, float, float, float]],
    *,
    light_on_dark: bool,
) -> list[tuple[float, float]]:
    """Top and bottom of the band itself inside each measuring box of one row.

    A measuring box keeps some membrane above and below its band.  A figure
    crop is set by the band, so this finds the band's own extent the way the
    detector does for a band row: the lanes are pooled (each relative to its
    own box, so boxes that follow a slanted row still add up), background is
    taken from the thin strips above and below the boxes, and the extent is
    walked out from the peak.  The result never reaches outside a box; a row
    without a recognisable band keeps the boxes' own tops and bottoms.
    """
    from scipy.ndimage import gaussian_filter1d

    gray = _to_float_gray(pixels)
    image_h, image_w = gray.shape
    own = [(float(y), float(y) + float(h)) for _x, y, _w, h in boxes]
    bounds = []
    for x, y, w, h in boxes:
        x0, x1 = int(max(0, round(x))), int(min(image_w, round(x + w)))
        y0, y1 = int(max(0, round(y))), int(min(image_h, round(y + h)))
        if x1 - x0 < 1 or y1 - y0 < 3:
            return own
        bounds.append((x0, x1, y0, y1))
    if not bounds:
        return own
    height = min(y1 - y0 for _x0, _x1, y0, y1 in bounds)
    strip = max(2, int(round(height / 4.0)))
    profiles = []
    for x0, x1, y0, _y1 in bounds:
        rows = np.full(height + 2 * strip, np.nan)
        lo, hi = max(0, y0 - strip), min(image_h, y0 + height + strip)
        values = gray[lo:hi, x0:x1].mean(axis=1)
        rows[lo - (y0 - strip):hi - (y0 - strip)] = values if light_on_dark else -values
        outside = np.concatenate([rows[:strip], rows[strip + height:]])
        outside = outside[np.isfinite(outside)]
        base = float(np.median(outside)) if outside.size else float(np.nanmin(rows))
        profiles.append(np.nan_to_num(rows - base, nan=0.0))
    stack = np.array(profiles)
    inside = stack[:, strip:strip + height]
    # The brighter half of the lanes, so empty lanes do not dilute the band.
    order = np.argsort(inside.max(axis=1))[::-1][:max(1, (len(profiles) + 1) // 2)]
    pooled = np.clip(gaussian_filter1d(stack[order].mean(axis=0), 1.0), 0.0, None)
    peak = strip + int(np.argmax(pooled[strip:strip + height]))
    if pooled[peak] <= 1e-9:
        return own
    top, bottom = _row_extent(pooled, peak)
    top = min(max(top, strip), strip + height - 1) - strip
    bottom = min(max(bottom, strip), strip + height - 1) - strip
    return [(float(y0 + top), float(y0 + bottom + 1)) for _x0, _x1, y0, _y1 in bounds]


def find_band_rows(signal: np.ndarray, min_rel: float = 0.12) -> list[dict]:
    """Return band rows (top..bottom, centre) from the pooled row profile."""
    from scipy.ndimage import gaussian_filter1d
    from scipy.signal import find_peaks

    h, w = signal.shape
    # Use the brighter half of the columns so sparse lanes still register.
    k = max(1, w // 2)
    top_cols = np.sort(signal, axis=1)[:, -k:]
    profile = gaussian_filter1d(top_cols.mean(axis=1), 1.0)
    peak_max = float(profile.max())
    if peak_max <= 1e-6:
        return []
    # Pad with zeros so a band cut by the top or bottom edge of a tightly
    # drawn ROI still counts as a peak.
    padded = np.concatenate([[0.0], profile, [0.0]])
    peaks, props = find_peaks(padded, prominence=peak_max * min_rel, distance=max(2, h // 60))
    peaks = peaks - 1
    rows: list[dict] = []
    for peak, prom in zip(peaks, props["prominences"]):
        top, bottom = _row_extent(profile, int(peak))
        rows.append({"center": int(peak), "top": top, "bottom": bottom, "strength": float(prom)})
    rows.sort(key=lambda r: -r["strength"])
    rows = sorted(rows[:MAX_BAND_ROWS], key=lambda r: r["center"])
    # Neighbouring rows must not overlap: split at the profile minimum between them.
    for upper, lower in zip(rows, rows[1:]):
        if upper["bottom"] >= lower["top"]:
            lo, hi = upper["center"], lower["center"]
            valley = lo + int(np.argmin(profile[lo:hi + 1]))
            upper["bottom"] = max(upper["center"], valley - 1)
            lower["top"] = min(lower["center"], valley + 1)
    for row in rows:
        row["adjacent"] = None
    return rows


def _flank_shoulder(profile: np.ndarray, peak: int, step: int, limit: int) -> tuple[int, int] | None:
    """Find the nearest band riding on one flank of a main band.

    Walking outwards from the peak, the flank first falls steeply.  If it then
    flattens out while still well above the baseline, that plateau (or small
    second hump) is an adjacent band.  It ends where the profile falls steeply
    a second time and flattens again (anything further out is a different
    band), or where it reaches the baseline.  Returns (last index of the main
    band, last index of the adjacent band), or None for a clean flank.
    """
    peak_v = float(profile[peak])
    if peak_v <= 0:
        return None
    idx = [peak]
    i = peak
    quiet = 0
    while 0 <= (i + step) < len(profile) and (i + step - limit) * step <= 0:
        i += step
        idx.append(i)
        quiet = quiet + 1 if profile[i] < 0.04 * peak_v else 0
        if quiet >= 3:
            break
    if len(idx) < 5:
        return None
    values = profile[idx] / peak_v
    drops = values[:-1] - values[1:]
    biggest = float(drops.max())
    if biggest <= 0:
        return None
    steep, flat = 0.6 * biggest, 0.45 * biggest
    # The main band's own fall...
    j = 0
    while j < len(drops) and drops[j] < steep:
        j += 1
    # ...then the first place it levels off while still above the baseline.
    start = None
    for k in range(j + 1, len(drops)):
        if values[k] <= 0.08:
            break
        if drops[k] < flat:
            start = k
            break
    if start is None:
        return None
    reach = min(len(values) - 1, start + max(4, int(round(1.5 * start))))
    end = start
    fell_again = False
    while end + 1 <= reach and values[end + 1] > 0.08:
        drop = drops[end]
        if drop >= steep:
            fell_again = True
        elif fell_again and drop < flat:
            break  # a second plateau: that is the next band, not this one
        end += 1
    extent = end - start + 1
    main_area = float(values[:start].sum())
    shoulder_area = float(values[start:end + 1].sum())
    if extent < 3 or main_area <= 0 or shoulder_area < 0.15 * main_area:
        return None
    return idx[start - 1], idx[end]


def _resolve_adjacent_bands(
    signal: np.ndarray, rows: list[dict], centres: np.ndarray, pitch: float
) -> None:
    """Look for a second band touching each row's main band.

    Bands in neighbouring lanes rarely sit at exactly the same height, so a
    profile pooled across lanes blurs two touching bands into one.  Each lane
    is therefore examined on its own, measured from its own peak: a second
    band shows up as a shoulder or small hump on one flank.  The lanes then
    vote, and the row gets an adjacent band only when at least half of the
    lanes that carry signal agree on the side.

    Sets ``row["adjacent"]`` (side, main extent, extent with the nearest
    adjacent band) and ``row["lane_shifts"]`` (each lane's vertical offset
    from the row's reference position) on rows where one is found.
    """

    h, w = signal.shape
    half = max(2, int(round(0.3 * pitch)))
    # ``signal`` is already lightly smoothed; more would hide the shoulder.
    columns = [
        signal[:, max(0, int(round(c)) - half): min(w, int(round(c)) + half + 1)].mean(axis=1)
        for c in centres
    ]
    for index, row in enumerate(rows):
        # Never look past the neighbouring rows: their bands are not ours.
        lo_limit = rows[index - 1]["bottom"] + 1 if index > 0 else 0
        hi_limit = rows[index + 1]["top"] - 1 if index < len(rows) - 1 else h - 1
        if hi_limit - lo_limit < 5:
            continue
        strengths = [float(col[row["top"]: row["bottom"] + 1].max()) for col in columns]
        top_strength = max(strengths) if strengths else 0.0
        if top_strength <= 0:
            continue
        strong = [i for i, value in enumerate(strengths) if value >= 0.15 * top_strength]
        peaks: dict[int, int] = {}
        votes: dict[str, list[tuple[int, int]]] = {"above": [], "below": []}
        tops: list[int] = []
        bottoms: list[int] = []
        for i in strong:
            col = columns[i]
            peak = row["top"] + int(np.argmax(col[row["top"]: row["bottom"] + 1]))
            peaks[i] = peak
            top_i, bottom_i = _row_extent(col, peak)
            tops.append(max(top_i, lo_limit) - peak)
            bottoms.append(min(bottom_i, hi_limit) - peak)
            above = _flank_shoulder(col, peak, -1, lo_limit)
            below = _flank_shoulder(col, peak, +1, hi_limit)
            if (above is None) == (below is None):
                # None, or both sides (a diffuse halo around a strong band).
                continue
            if below is not None:
                votes["below"].append((below[0] - peak, below[1] - peak))
            else:
                votes["above"].append((above[0] - peak, above[1] - peak))
        needed = max(1, (len(strong) + 1) // 2)
        side = "below" if len(votes["below"]) >= len(votes["above"]) else "above"
        if len(votes[side]) < needed or len(votes[side]) == len(votes["above" if side == "below" else "below"]):
            continue
        reference = int(round(float(np.median(list(peaks.values())))))
        main_rel = int(round(float(np.median([vote[0] for vote in votes[side]]))))
        far_rel = int(round(float(np.median([vote[1] for vote in votes[side]]))))
        top0 = max(lo_limit, reference + int(round(float(np.median(tops)))))
        bottom0 = min(hi_limit, reference + int(round(float(np.median(bottoms)))))
        if side == "below":
            main_edge = min(hi_limit, reference + main_rel)
            far_edge = min(hi_limit, reference + far_rel)
            adjacent = {
                "side": "below",
                "main": (top0, max(reference, main_edge)),
                "full": (top0, max(main_edge, far_edge)),
            }
        else:
            main_edge = max(lo_limit, reference + main_rel)
            far_edge = max(lo_limit, reference + far_rel)
            adjacent = {
                "side": "above",
                "main": (min(reference, main_edge), bottom0),
                "full": (min(main_edge, far_edge), bottom0),
            }
        if adjacent["main"][1] - adjacent["main"][0] + 1 < 3:
            continue  # too thin to be a believable main band
        neighbour = index - 1 if adjacent["side"] == "above" else index + 1
        if 0 <= neighbour < len(rows) and rows[neighbour].get("strength", 0.0) >= 2.0 * row.get(
            "strength", 0.0
        ):
            # Next to a much stronger row, a "band" on that side is its tail.
            continue
        row["adjacent"] = adjacent
        row["center"] = reference
        row["lane_shifts"] = [peaks.get(i, reference) - reference for i in range(len(columns))]
    # Two neighbouring rows may claim the same stretch between them.  When
    # both do, it belongs to the stronger row; the weaker row's "adjacent
    # band" is only the stronger row's tail.
    for upper, lower in zip(rows, rows[1:]):
        up_adj, low_adj = upper.get("adjacent"), lower.get("adjacent")
        if (
            up_adj and low_adj
            and up_adj["side"] == "below" and low_adj["side"] == "above"
            and up_adj["full"][1] >= low_adj["full"][0]
        ):
            weaker = lower if upper.get("strength", 0.0) >= lower.get("strength", 0.0) else upper
            weaker["adjacent"] = None
            weaker.pop("lane_shifts", None)
            up_adj, low_adj = upper.get("adjacent"), lower.get("adjacent")
        up_end = up_adj["full"][1] if up_adj else upper["bottom"]
        low_start = low_adj["full"][0] if low_adj else lower["top"]
        if up_end >= low_start:
            cut = (upper["bottom"] + lower["top"]) // 2
            if up_adj:
                up_adj["full"] = (up_adj["full"][0], max(up_adj["main"][1], min(up_end, cut)))
            if low_adj:
                low_adj["full"] = (min(low_adj["main"][0], max(low_start, cut + 1)), low_adj["full"][1])


# ── Lanes ────────────────────────────────────────────────────────────────────


def _lane_kernel(pitch: float) -> np.ndarray:
    """Matched filter: reward signal in the lane core, punish signal on the lane edge."""
    half = int(np.ceil(0.6 * pitch))
    x = np.arange(-half, half + 1, dtype=np.float64)
    ax = np.abs(x) / pitch
    kernel = np.where(ax <= 0.32, 1.0, np.where(ax <= 0.42, 0.0, -1.6))
    return kernel


def _fit_lane_centres(profile: np.ndarray, lane_count: int) -> tuple[np.ndarray, float]:
    """Choose exactly lane_count centres maximising matched-filter score."""
    w = len(profile)
    best: tuple[float, np.ndarray, float] | None = None
    p_max = w / lane_count
    floor = 0.08 * float(np.percentile(profile, 95))
    # The ROI may be much wider than the blot, so allow pitches well below W/N.
    p_min = max(3.0, p_max * 0.2)
    for pitch in np.geomspace(p_min, p_max, 44):
        kernel = _lane_kernel(pitch)
        # Core pixels below the floor count against the lane, so an over-wide
        # pitch (cores spilling into valleys) is not rewarded.
        score = np.convolve(profile, kernel, mode="same") - floor * np.count_nonzero(kernel > 0)
        # An empty slot between two bright lanes must not look worse than an
        # empty slot outside the blot, so cap how negative a position can be.
        top = float(score.max())
        if top <= 0:
            continue
        # Concave reward: N lanes each sitting on a band beat N/2 double-wide
        # lanes that swallow two bands apiece (matters when the ROI is much
        # wider than the blot).
        # (No per-pitch normalisation here: totals must stay comparable
        # across pitches.)
        score = np.sign(score) * np.sqrt(np.abs(score))
        score = np.maximum(score, -0.05 * np.sqrt(top))
        centres, total = _dp_place(score, lane_count, pitch)
        if centres is None:
            continue
        if best is None or total > best[0]:
            best = (total, centres, pitch)
    if best is None:
        pitch = p_max
        return np.array([pitch * (i + 0.5) for i in range(lane_count)]), pitch
    centres, pitch = best[1], best[2]
    # The model pitch only constrains spacing; report the measured one.
    if len(centres) > 1:
        gaps = np.diff(centres)
        regular = gaps[gaps <= 1.5 * np.min(gaps)]
        pitch = float(np.median(regular))
    return centres, pitch


def _dp_place(score: np.ndarray, n: int, pitch: float) -> tuple[np.ndarray | None, float]:
    """Dynamic programme over positions with near-equal spacing and gap penalty."""
    w = len(score)
    d_min = max(2, int(round(0.82 * pitch)))
    d_reg_hi = int(round(1.22 * pitch))
    d_max = int(round(3.2 * pitch))
    margin = int(round(0.25 * pitch))
    lo_x, hi_x = margin, w - 1 - margin
    if hi_x - lo_x < d_min * (n - 1):
        return None, -np.inf
    scale = max(1e-9, float(np.max(np.abs(score))))
    gap_pen = 0.12 * scale
    irreg_pen = 0.5 * scale

    neg = -np.inf
    dp = np.full((n, w), neg)
    back = np.zeros((n, w), dtype=np.int32)
    dp[0, lo_x:hi_x + 1] = score[lo_x:hi_x + 1]
    dists = np.arange(d_min, d_max + 1)
    dev = np.abs(dists - pitch) / pitch
    pen = np.where(dists <= d_reg_hi, irreg_pen * dev ** 2, gap_pen + irreg_pen * 0.05)
    for i in range(1, n):
        prev = dp[i - 1]
        for x in range(lo_x + d_min * i, hi_x + 1):
            src = x - dists
            valid = src >= lo_x
            if not valid.any():
                continue
            cand = prev[src[valid]] - pen[valid]
            j = int(np.argmax(cand))
            if cand[j] == neg:
                continue
            dp[i, x] = cand[j] + score[x]
            back[i, x] = src[valid][j]
    last = int(np.argmax(dp[n - 1]))
    total = float(dp[n - 1, last])
    if not np.isfinite(total):
        return None, -np.inf
    centres = [last]
    for i in range(n - 1, 0, -1):
        centres.append(int(back[i, centres[-1]]))
    return np.array(centres[::-1], dtype=np.float64), total


def spread_apart(
    lefts: list[float], widths: list[float], weights: list[float], lo: float, hi: float
) -> list[float]:
    """Left edges of boxes (given left to right) moved so that none overlaps the next.

    The boxes move as little as possible (least squares, a heavier box moving
    less) and stay between ``lo`` and ``hi`` when there is room for them all.
    """
    if not lefts:
        return []
    offsets = np.concatenate([[0.0], np.cumsum(np.asarray(widths, dtype=np.float64))[:-1]])
    # With the widths taken out, "no overlap" means "never decreasing".
    blocks: list[list[float]] = []   # value, weight, number of boxes
    for value, weight in zip(np.asarray(lefts, dtype=np.float64) - offsets, weights):
        blocks.append([float(value), max(1e-6, float(weight)), 1])
        while len(blocks) > 1 and blocks[-2][0] > blocks[-1][0]:
            v2, w2, n2 = blocks.pop()
            v1, w1, n1 = blocks.pop()
            blocks.append([(v1 * w1 + v2 * w2) / (w1 + w2), w1 + w2, n1 + n2])
    values = np.array([block[0] for block in blocks for _ in range(int(block[2]))])
    room = max(0.0, float(hi) - float(lo) - float(np.sum(widths)))
    return [float(v) for v in np.clip(values, lo, lo + room) + offsets]


def _place_boxes(
    wanted: list[float],
    spans: list[tuple[float, float] | None],
    width: float,
    margin: float,
    first: float,
    limit: float,
) -> list[float] | None:
    """Left edges for one row of equally wide boxes, as near ``wanted`` as possible.

    No box overlaps the next, each holds its band (``spans``, foot to foot)
    with ``margin`` to spare where the width allows, and all stay between
    ``first`` and ``limit``.  None when that cannot all be had.
    """
    count = len(wanted)
    last = max(first, limit - width)
    low = [first] * count
    high = [last] * count
    for index, span in enumerate(spans):
        if span is None:
            continue
        spare = width - (span[1] - span[0])
        if spare < 0:
            low[index], high[index] = span[0], span[1] - width   # the band fills the box
        else:
            pad = min(margin, spare / 2.0)
            low[index], high[index] = span[1] + pad - width, span[0] - pad
        low[index] = float(np.clip(low[index], first, last))
        high[index] = float(np.clip(high[index], first, last))
    for index in range(1, count):
        low[index] = max(low[index], low[index - 1] + width)
    for index in range(count - 2, -1, -1):
        high[index] = min(high[index], high[index + 1] - width)
    if any(a > b + 1e-6 for a, b in zip(low, high)):
        return None
    placed: list[float] = []
    for index in range(count):
        floor = low[index] if not placed else max(low[index], placed[-1] + width)
        placed.append(float(np.clip(wanted[index], floor, max(floor, high[index]))))
    return placed


# Bands that almost touch leave no place where every box holds its band from
# foot to foot.  The boxes then hold each band down to the lowest of these
# shares of its height at which the bands stand apart and a place exists.
_HELD_LEVELS = (_BAND_FOOT, 0.2, 0.3, 0.4, 0.5)


def _span_at_level(
    line: np.ndarray, reach: tuple[int, int], core: tuple[float, float], floor_v: float,
) -> tuple[float, float, bool, bool]:
    """The part of a band where ``line`` stays above ``floor_v``, inside ``reach``.

    Followed outwards from ``core``, the band at half its height, so a rise
    beyond a dip that goes below ``floor_v`` is not counted.  Returns the
    left edge, the right edge, and for each of them whether the band really
    ends there: False when the line is still above ``floor_v`` where ``reach``
    ends, as it is where two bands run into each other.
    """
    lo, hi = int(reach[0]), int(reach[1]) - 1
    left = int(np.clip(core[0], lo, hi))
    right = int(np.clip(core[1] - 1, lo, hi))
    while left > lo and line[left - 1] > floor_v:
        left -= 1
    while right < hi and line[right + 1] > floor_v:
        right += 1
    ends_left = left == 0 or bool(line[left - 1] <= floor_v)
    ends_right = right == len(line) - 1 or bool(line[right + 1] <= floor_v)
    return float(left), float(right + 1), ends_left, ends_right


def _place_boxes_on_touching_bands(
    wanted: list[float],
    line: np.ndarray,
    spans: list[tuple[float, float] | None],
    cores: list[tuple[float, float] | None],
    peaks: list[int | None],
    width: float,
    limits: list[tuple[float, float]],
) -> tuple[list[float], float] | None:
    """Left edges and width of the boxes when no place holds every band foot to foot.

    Equally wide boxes that may not overlap cannot follow bands of unequal
    length that almost touch.  Sharing the misfit out evenly (``spread_apart``,
    which gives ``wanted``) can leave the end of one band outside its box
    while its neighbour has room to spare.  Here the border between two
    neighbouring bands is the lowest point of the line between their peaks,
    and every box holds its band down to the same share of its height: the
    lowest share at which neighbouring bands stand apart and a place exists
    (``_HELD_LEVELS``).  What stays outside is then the faintest part of the
    bands.  The boxes get no wider than the room between the bands on either
    side of them, and boxes that already hold their bands stay where they are.
    ``limits`` are tried in turn for each share (the drawn region first, then
    the whole image).

    None when there is no such share: two bands that run into each other
    without a dip between them have no end to hold.
    """
    count = len(spans)
    reach: list[list[int] | None] = [
        None if span is None or core is None or peak is None else [int(span[0]), int(span[1])]
        for span, core, peak in zip(spans, cores, peaks)
    ]
    for index in range(count - 1):
        a, b = peaks[index], peaks[index + 1]
        if reach[index] is None or reach[index + 1] is None or a is None or b is None or b - a < 2:
            continue
        between = line[a:b + 1]
        lowest_at = np.flatnonzero(between <= float(between.min()) + 1e-12)
        border = int(np.clip(a + int(lowest_at[len(lowest_at) // 2]), a + 1, b))
        reach[index][1] = border
        reach[index + 1][0] = border
    for level in _HELD_LEVELS:
        held: list[tuple[float, float] | None] = []
        ends: list[tuple[bool, bool]] = []
        for bounds, core, peak in zip(reach, cores, peaks):
            if bounds is None:
                held.append(None)
                ends.append((True, True))
                continue
            left, right, ends_left, ends_right = _span_at_level(
                line, (bounds[0], bounds[1]), core, level * float(line[peak])
            )
            held.append((left, right))
            ends.append((ends_left, ends_right))
        apart = all(
            held[index] is None or held[index + 1] is None
            or (ends[index][1] and ends[index + 1][0])
            for index in range(count - 1)
        )
        if not apart:
            continue
        seen = [(index, span) for index, span in enumerate(held) if span is not None]
        widest = max(b - a for _index, (a, b) in seen)
        room = min(
            (
                (later[0] - earlier[1]) / (j - i - 1)
                for position, (i, earlier) in enumerate(seen)
                for j, later in seen[position + 1:]
                if j - i > 1
            ),
            default=width,
        )
        fitting = float(min(width, np.floor(room)))
        if fitting < widest:
            continue   # at this share the longest band is longer than the room
        centred = [left + (width - fitting) / 2.0 for left in wanted]
        for first, limit in limits:
            placed = _place_boxes(centred, held, fitting, 0.0, first, limit)
            if placed is not None:
                return placed, fitting
    return None


# What a clear rise means while a band is followed down to its foot.
_RISE_STOPS = "stops"        # the neighbour's shoulder: the band ends before it
_RISE_MAY_PASS = "may pass"  # this band's other end, if the line reaches the foot again after it
_RISE_PASSES = "passes"      # this band's other end: a real gap lies between it and the neighbour


def _band_end(
    line: np.ndarray, start: int, step: int, limit: int, foot_v: float, rise_v: float, rise: str,
) -> int:
    """Follow a band from ``start`` towards ``limit`` (``step`` -1 or +1) down to its foot.

    The walk ends where the line is at ``foot_v`` or lower.  A clear rise on
    the way is taken for the neighbour's shoulder and ends the walk before it
    (``_RISE_STOPS``).  With ``whole_bands`` a band that is stronger at one end
    than in its middle keeps both ends: where a real gap separates it from its
    neighbour the walk goes over the rise (``_RISE_PASSES``), and at the outer
    side of a row it does so when the line comes down to the foot again
    before the limit (``_RISE_MAY_PASS``).
    """
    pos = int(start)
    lowest = float(line[pos])
    while (limit - pos) * step > 0 and line[pos + step] > foot_v:
        value = float(line[pos + step])
        if value > 1.25 * lowest + rise_v and rise != _RISE_PASSES:
            if rise == _RISE_STOPS:
                break
            ahead = line[pos + 1:limit + 1] if step > 0 else line[limit:pos]
            if not np.any(ahead <= foot_v):
                break
            rise = _RISE_PASSES   # settled for the rest of this walk
        lowest = min(lowest, value)
        pos += step
    return pos


#: Past a low at which the band of a row has ended, the lane goes up again by
#: this share of the top of the band: something else stands there.
_RISES_AGAIN = 0.1


def _band_of_the_row(column: np.ndarray, row_top: int, row_bottom: int) -> np.ndarray:
    """The signal of a lane down its rows, without what lies beyond the band of the row.

    A box is put where it holds most of the signal of its lane.  A speck a few
    lines above or below a band, or the band of another row, adds to that
    sum, and draws the box towards it and off its own band: the box then ends
    on the flank of its band on the far side, and part of the band is left
    outside.

    From the highest point of ``column`` in the lines of the band row
    (``row_top`` to ``row_bottom``) the band is followed up and down.  Where
    it has come down to its foot (``_BAND_FOOT`` of its top) and, outside the
    lines of the band row, the lane goes up again by ``_RISES_AGAIN`` of the
    top, the band has ended and something else begins: from there on the
    signal is taken out.  Two bands that both lie in the lines of the row (a
    doublet) are left together, and so is all that runs into the band without
    such a low.
    """
    first, last = max(0, int(row_top)), min(len(column) - 1, int(row_bottom))
    if last < first:
        return column
    peak = first + int(np.argmax(column[first:last + 1]))
    top = float(column[peak])
    if top <= 0:
        return column
    foot, rise = _BAND_FOOT * top, _RISES_AGAIN * top
    own = np.array(column, dtype=float)
    low = peak
    for index in range(peak + 1, len(column)):
        if column[index] < column[low]:
            low = index
        elif index > last and column[low] <= foot and column[index] > column[low] + rise:
            own[index:] = 0.0
            break
    low = peak
    for index in range(peak - 1, -1, -1):
        if column[index] < column[low]:
            low = index
        elif index < first and column[low] <= foot and column[index] > column[low] + rise:
            own[:index + 1] = 0.0
            break
    return own


def _offset_with_band_in_the_middle(
    column: np.ndarray, base_top: int, box_h: int, sums: dict[int, float], best_off: int, slack: int,
) -> int:
    """The place of a box, near ``best_off``, that has its band in the middle.

    A box is taller than its band, so several places hold the whole band and
    their sums differ only by the grain beside it; the largest sum then puts
    the band anywhere between the top and the bottom of the box.  Among the
    places within ``slack`` lines of the largest sum that keep all but
    ``BOX_SAME_SUM`` of it, the one whose middle is nearest the middle of the
    band (taken at half its height) is returned.
    """
    best_val = sums[best_off]
    top = base_top + best_off
    tt, bb = max(0, top), min(len(column), top + box_h)
    if bb <= tt or best_val <= 0:
        return best_off
    peak = tt + int(np.argmax(column[tt:bb]))
    half = 0.5 * float(column[peak])
    if half <= 0:
        return best_off
    first = last = peak
    while first > 0 and column[first - 1] > half:
        first -= 1
    while last < len(column) - 1 and column[last + 1] > half:
        last += 1
    wanted = (first + last + 1) / 2.0 - box_h / 2.0 - base_top
    allowed = [
        off for off, val in sums.items()
        if abs(off - best_off) <= slack and val >= (1.0 - BOX_SAME_SUM) * best_val
    ]
    return min(allowed, key=lambda off: (abs(off - wanted), -sums[off], abs(off)))


# ── Public API ───────────────────────────────────────────────────────────────


def read_region(
    gray: np.ndarray,
    box: tuple[int, int, int, int],
    light_on_dark: bool,
    *,
    drawn_by_hand: bool = False,
) -> dict[str, Any]:
    """What stands out in one region of ``gray``, and its band rows.

    ``box`` is (first column, first row, column after the last, row after the
    last).  This is how ``detect_lanes_in_roi`` reads a region before it
    places a box, and ``core.lane_count`` reads it the same way to count the
    lanes.  Returns ``{"signal", "rows", "one_faint_row", "between_valleys",
    "rows_not_boxed"}``: ``one_faint_row`` says that nothing stood out pixel by
    pixel and a faint row was found line by line (``drawn_by_hand`` only), and
    ``between_valleys`` holds the two lines between which its boxes stay.
    """
    x1, y1, x2, y2 = box
    img_h = gray.shape[0]
    region = gray[y1:y2, x1:x2]
    signal = _prepare_signal(region, light_on_dark)
    one_faint_row = False
    between_valleys: tuple[int, int] | None = None
    rows_not_boxed = 0
    if drawn_by_hand and not signal.any():
        # Drawn closely round its bands, a region has no membrane of its own
        # to read the noise from.
        signal = _signal_and_grain(region, light_on_dark, noise_from_steps=True)[0]
    if drawn_by_hand and not signal.any():
        # A faint row.  Where the region holds two of them (each a top of the
        # line profile between two valleys), the one nearest the middle of
        # the region is boxed: the highest line of the region may belong to
        # either, and one box over both would measure them together.
        before = min(FAINT_ROW_CONTEXT, y1)
        after = min(FAINT_ROW_CONTEXT, img_h - y2)
        between, standing_out, valleys = _faint_rows_between_valleys(
            gray[y1 - before:y2 + after, x1:x2], before, y2 - y1, light_on_dark,
        )
        faint = _faint_row_signal(region, light_on_dark) if standing_out < 2 else None
        if faint is None and between is not None:
            # Also where the region reaches onto the flank of a strong band:
            # its highest line is then at its edge, and the row a bump on a slope.
            faint = between
            between_valleys = valleys
            rows_not_boxed = standing_out - 1
        if faint is not None:
            signal, one_faint_row = faint, True

    rows = find_band_rows(signal)
    if one_faint_row and len(rows) > 1:
        # The faint signal is one row by construction; a dip along it is grain.
        strongest = max(rows, key=lambda r: r["strength"])
        rows = [dict(
            strongest,
            top=min(r["top"] for r in rows), bottom=max(r["bottom"] for r in rows),
        )]
    return {
        "signal": signal, "rows": rows, "one_faint_row": one_faint_row,
        "between_valleys": between_valleys, "rows_not_boxed": rows_not_boxed,
    }


def detect_lanes_in_roi(
    pixels: np.ndarray,
    roi: Rect,
    lane_count: int,
    *,
    light_on_dark: bool | None = None,
    include_adjacent: bool = False,
    drawn_by_hand: bool = False,
    whole_bands: bool | None = None,
) -> dict[str, Any]:
    """Detect ``lane_count`` lanes and their band boxes inside ``roi``.

    ``drawn_by_hand`` is for a region the user drew round one row.  Four
    things then differ: when the region holds nothing that stands out pixel by
    pixel, a row that still stands out once every line of the region is
    averaged is boxed (see ``_faint_row_signal``, and ``noise_from_steps`` of
    ``_signal_and_grain`` for a region drawn closely round strong bands); a
    band that is uneven along its length keeps both ends (``whole_bands``, see
    ``_band_end``); when the region holds one row, where several places of a
    box hold its whole band the one with the band in the middle is taken; and
    where bands of unequal length almost touch, so that no place holds them
    all from foot to foot, the edges between the boxes go to the dips between
    the bands (see ``_place_boxes_on_touching_bands``).
    Give ``light_on_dark`` of the whole image with it: a small region does not
    tell it reliably.

    ``whole_bands`` alone switches on only the second of these; left out, it
    follows ``drawn_by_hand``.

    When a faint band sits right next to a main band, boxes wrap the main band
    only unless ``include_adjacent`` is set; ``result["adjacent_rows"]`` lists
    the rows where that choice exists.

    Returns ``{"lanes": [...], "rows": [...], "light_on_dark": bool, "message": str}``.
    Each lane is ``{"lane_index", "lane_rect", "bands": [{"band_rect", "band_index",
    "row_index", "empty"}]}`` with rects as (x, y, w, h) in pixel space.
    """
    from scipy.ndimage import gaussian_filter1d

    gray = _to_float_gray(pixels)
    img_h, img_w = gray.shape
    rx, ry, rw, rh = roi
    x1 = max(0, int(np.floor(rx)))
    y1 = max(0, int(np.floor(ry)))
    x2 = min(img_w, int(np.ceil(rx + rw)))
    y2 = min(img_h, int(np.ceil(ry + rh)))
    lane_count = max(1, int(lane_count))
    result: dict[str, Any] = {
        "lanes": [], "rows": [], "light_on_dark": True, "message": "",
        "adjacent_rows": [], "include_adjacent": bool(include_adjacent),
        "rows_not_boxed": 0,
    }
    if x2 - x1 < max(6, 2 * lane_count) or y2 - y1 < 6:
        result["message"] = "ROI is too small for automatic lane detection."
        return result

    region = gray[y1:y2, x1:x2]
    if light_on_dark is None:
        light_on_dark = infer_light_on_dark(region)
    result["light_on_dark"] = bool(light_on_dark)
    if whole_bands is None:
        whole_bands = drawn_by_hand
    read = read_region(gray, (x1, y1, x2, y2), light_on_dark, drawn_by_hand=drawn_by_hand)
    signal, rows = read["signal"], read["rows"]
    one_faint_row = read["one_faint_row"]
    # The lines between which the boxes of a faint row stay (its two valleys).
    between_valleys: tuple[int, int] | None = read["between_valleys"]
    result["rows_not_boxed"] = read["rows_not_boxed"]
    h, w = signal.shape
    if not rows:
        result["message"] = "No band rows found in the ROI."
        rows_for_lanes = [{"center": h // 2, "top": 0, "bottom": h - 1}]
    else:
        rows_for_lanes = rows

    # Column profile pooled over band rows only (less smear / noise).
    row_mask = np.zeros(h, dtype=bool)
    for row in rows_for_lanes:
        pad = max(1, (row["bottom"] - row["top"]) // 3)
        row_mask[max(0, row["top"] - pad):min(h, row["bottom"] + pad + 1)] = True
    col_profile = signal[row_mask].mean(axis=0)
    col_profile = np.cbrt(gaussian_filter1d(col_profile, 0.8))  # lift faint lanes

    centres, pitch = _fit_lane_centres(col_profile, lane_count)

    _resolve_adjacent_bands(signal, rows, centres, pitch)
    for row in rows:
        adjacent = row.get("adjacent")
        row["pad_top"] = row["pad_bottom"] = True
        if adjacent is None:
            continue
        row["top"], row["bottom"] = adjacent["full"] if include_adjacent else adjacent["main"]
        if include_adjacent:
            # The far side of the adjacent band already ends where the next
            # band begins, so no extra margin there either.
            row["pad_bottom" if adjacent["side"] == "below" else "pad_top"] = False
        else:
            # No extra margin on the side that faces the adjacent band.
            row["pad_bottom" if adjacent["side"] == "below" else "pad_top"] = False
    box_w = max(2.0, round(0.8 * pitch))
    if len(centres) > 1:
        box_w = max(2.0, min(box_w, float(np.floor(np.min(np.diff(centres))))))

    # Lane frames: Voronoi split between neighbouring centres.
    bounds = [max(0.0, centres[0] - pitch / 2)]
    for a, b in zip(centres, centres[1:]):
        bounds.append((a + b) / 2)
    bounds.append(min(float(w), centres[-1] + pitch / 2))

    lanes: list[dict] = []
    for i, c in enumerate(centres):
        left, right = bounds[i], bounds[i + 1]
        if i > 0 and centres[i] - centres[i - 1] > 1.5 * pitch:
            left = max(left, c - pitch / 2)
        if i < len(centres) - 1 and centres[i + 1] - centres[i] > 1.5 * pitch:
            right = min(right, c + pitch / 2)
        lanes.append({
            "lane_index": i + 1,
            "centre": float(c),
            "lane_rect": (x1 + left, float(y1), right - left, float(h)),
            "bands": [],
        })

    for row_index, row in enumerate(rows, start=1):
        row_h = max(3, row["bottom"] - row["top"] + 1)
        pad = max(2, int(round(row_h * 0.25)))
        pad_top = pad if row.get("pad_top", True) else 0
        pad_bottom = pad if row.get("pad_bottom", True) else 0
        box_h = row_h + pad_top + pad_bottom
        base_top = row["top"] - pad_top
        max_shift = max(1, int(round(0.6 * row_h)))
        offsets: list[int | None] = []
        strengths: list[float] = []
        # Strips are often cut and re-laid slightly shifted: let the whole row
        # slide sideways (same shift for every lane) to sit on its own bands.
        r_top, r_bot = max(0, base_top), min(h, base_top + box_h)
        row_cols = np.concatenate([[0.0], np.cumsum(signal[r_top:r_bot].sum(axis=0))])
        max_dx = int(round(0.45 * pitch))
        best_dx, best_sum = 0, -1.0
        for dx in sorted(range(-max_dx, max_dx + 1), key=abs):
            total = 0.0
            for lane in lanes:
                a = int(np.clip(round(lane["centre"] + dx - box_w / 2), 0, w))
                b = int(np.clip(round(lane["centre"] + dx + box_w / 2), 0, w))
                total += row_cols[b] - row_cols[a]
            if total > best_sum * 1.02 + 1e-9:
                best_dx, best_sum = dx, total
        row_dx = best_dx

        # Horizontal extent of every band in this row, so the boxes wrap the
        # whole band instead of a fixed fraction of the lane pitch.
        row_line = gaussian_filter1d(signal[r_top:r_bot].sum(axis=0), 0.8)
        # Where the bands end from side to side is read from ``across``.
        across = row_line
        if one_faint_row:
            across = _faint_row_across_the_lanes(region, light_on_dark, r_top, r_bot)
        spans: list[tuple[float, float] | None] = []   # each band from foot to foot
        cores: list[tuple[float, float] | None] = []   # ... and at half maximum
        # Where each lane may look for its band, and the highest point there.
        limits: list[list[int]] = []
        peaks: list[int | None] = []
        for lane_i, lane in enumerate(lanes):
            c = lane["centre"] + row_dx
            lo_lim = int(np.clip(np.floor(c - 0.75 * pitch), 0, w - 1))
            hi_lim = int(np.clip(np.ceil(c + 0.75 * pitch), 0, w - 1))
            if lane_i > 0:
                lo_lim = max(lo_lim, int(np.ceil((lanes[lane_i - 1]["centre"] + lane["centre"]) / 2 + row_dx)))
            if lane_i < len(lanes) - 1:
                hi_lim = min(hi_lim, int(np.floor((lanes[lane_i + 1]["centre"] + lane["centre"]) / 2 + row_dx)))
            limits.append([lo_lim, hi_lim])
            core_a = int(np.clip(round(c - 0.3 * pitch), lo_lim, hi_lim))
            core_b = int(np.clip(round(c + 0.3 * pitch), lo_lim, hi_lim))
            peak_x = core_a + int(np.argmax(row_line[core_a:core_b + 1])) if core_b > core_a else None
            if peak_x is not None and float(row_line[peak_x]) <= 0.02 * (r_bot - r_top):
                peak_x = None
            if peak_x is not None and across is not row_line:
                peak_x = core_a + int(np.argmax(across[core_a:core_b + 1]))
                if float(across[peak_x]) <= 0.0:
                    peak_x = None
            peaks.append(peak_x)
        # How the walk to a band's foot treats a rise on each side of each lane.
        rises = [[_RISE_STOPS, _RISE_STOPS] for _ in lanes]
        if whole_bands:
            for lane_i in range(len(lanes)):
                if lane_i == 0 or peaks[lane_i - 1] is None:
                    rises[lane_i][0] = _RISE_MAY_PASS
                if lane_i == len(lanes) - 1 or peaks[lane_i + 1] is None:
                    rises[lane_i][1] = _RISE_MAY_PASS
            for lane_i in range(len(lanes) - 1):
                a, b = peaks[lane_i], peaks[lane_i + 1]
                if a is None or b is None or b - a < 2:
                    continue
                between = across[a:b + 1]
                lowest = float(between.min())
                if lowest > _BAND_FOOT * min(float(across[a]), float(across[b])):
                    continue   # the two bands touch: half way between the lanes, as ever
                # A real gap lies between the two bands, so each band reaches as
                # far as the gap, however uneven it is on the way.
                lowest_at = np.flatnonzero(between <= lowest + 1e-12)
                border = int(np.clip(a + int(lowest_at[len(lowest_at) // 2]), a + 1, b))
                limits[lane_i][1] = border - 1
                limits[lane_i + 1][0] = border
                rises[lane_i][1] = rises[lane_i + 1][0] = _RISE_PASSES
        for (lo_lim, hi_lim), peak_x, (rise_left, rise_right) in zip(limits, peaks, rises):
            if peak_x is None:
                spans.append(None)
                cores.append(None)
                continue
            peak_v = float(across[peak_x])
            # Half-maximum edges: a low threshold lets a one-sided tail or the
            # neighbour's shoulder drag the box off-centre and clip the far end.
            floor_v = 0.5 * peak_v
            left = peak_x
            while left > lo_lim and across[left - 1] > floor_v:
                left -= 1
            right = peak_x
            while right < hi_lim and across[right + 1] > floor_v:
                right += 1
            cores.append((float(left), float(right + 1)))
            # The ends of a band are often thinner or fainter than its middle and
            # fall below half maximum well before the band is over.  Follow each
            # end down to its foot (see ``_band_end`` for what a rise on the way
            # means).
            foot_v = _BAND_FOOT * peak_v
            rise_v = 0.04 * peak_v
            left = _band_end(across, left, -1, lo_lim, foot_v, rise_v, rise_left)
            right = _band_end(across, right, +1, hi_lim, foot_v, rise_v, rise_right)
            spans.append((float(left), float(right + 1)))
        side_pad = max(2.0, round(0.08 * pitch))
        foot_pad = max(1.0, round(0.03 * pitch))
        row_box_w = box_w
        if any(span is not None for span in spans):
            # Wide enough for the widest band from foot to foot, and never
            # narrower than its half-maximum width plus the usual margin.
            widest_core = max(b - a for core in cores if core is not None for a, b in [core])
            widest = max(b - a for span in spans if span is not None for a, b in [span])
            row_box_w = max(
                box_w,
                float(np.ceil(widest_core + 2 * side_pad)),
                float(np.ceil(widest + 2 * foot_pad)),
            )
        if len(lanes) > 1:
            row_box_w = min(row_box_w, float(np.floor(np.mean(np.sort(np.diff([ln["centre"] for ln in lanes]))[: max(1, len(lanes) // 2)]))))
        row_box_w = float(min(row_box_w, w / len(lanes)))
        if any(span is not None for span in spans):
            # Boxes of one width must all fit beside each other with every band
            # inside its own box: the boxes between two bands cannot be wider
            # than the room between those bands.
            seen = [(index, span) for index, span in enumerate(spans) if span is not None]
            room = min(
                (
                    (later[0] - earlier[1]) / (j - i - 1)
                    for position, (i, earlier) in enumerate(seen)
                    for j, later in seen[position + 1:]
                    if j - i > 1
                ),
                default=row_box_w,
            )
            row_box_w = float(max(min(row_box_w, np.floor(room)), min(row_box_w, np.ceil(widest))))
        # Centre each box on its own band; empty lanes keep the fitted centre.
        box_centres = []
        for lane, span, core in zip(lanes, spans, cores):
            fitted = lane["centre"] + row_dx
            if span is None or core is None:
                # No band: trust the lane fit.
                box_centres.append(fitted)
                continue
            # On the bulk of the band; only a noisy sliver of one: on the lane fit.
            centre = (core[0] + core[1]) / 2.0 if (core[1] - core[0]) >= 0.4 * pitch else fitted
            centre = float(np.clip(centre, fitted - 0.3 * pitch, fitted + 0.3 * pitch))
            # In every case the box holds its band from foot to foot; a band
            # wider than the box fills it.
            reach = abs(row_box_w - (span[1] - span[0])) / 2.0
            middle = (span[0] + span[1]) / 2.0
            box_centres.append(float(np.clip(centre, middle - reach, middle + reach)))
        box_lefts = [float(np.clip(cx - row_box_w / 2, 0, max(0.0, w - row_box_w))) for cx in box_centres]
        # Neighbouring boxes must not overlap, and each keeps its band inside
        # (an empty lane's box gives way to a real band).
        # They stay inside the drawn region if they can; a band that ends
        # right at its edge may need its box to reach a little past it.
        image_first, image_limit = float(-x1), float(img_w - x1)
        fitting = (
            _place_boxes(box_lefts, spans, row_box_w, foot_pad, 0.0, float(w))
            or _place_boxes(box_lefts, spans, row_box_w, foot_pad, image_first, image_limit)
        )
        if fitting is None:
            # No place holds every band from foot to foot: the misfit is shared
            # out among the boxes ...
            fitting = spread_apart(
                box_lefts, [row_box_w] * len(box_lefts),
                [0.05 if span is None else 1.0 for span in spans], image_first, image_limit,
            )
            if drawn_by_hand:
                # ... and then no box leaves more of its band outside than it must.
                held = _place_boxes_on_touching_bands(
                    fitting, across, spans, cores, peaks, row_box_w,
                    [(0.0, float(w)), (image_first, image_limit)],
                )
                if held is not None:
                    fitting, row_box_w = held
        box_lefts = fitting
        for lane_pos, (lane, box_left) in enumerate(zip(lanes, box_lefts)):
            cx1 = int(max(0, round(box_left)))
            cx2 = int(min(w, round(box_left + row_box_w)))
            column = signal[:, cx1:cx2].mean(axis=1) if cx2 > cx1 else np.zeros(h)
            # The box is put on the band of this row: a speck or another band
            # beyond the end of the band does not draw the box towards it.
            own = _band_of_the_row(column, row["top"], row["bottom"])
            best_off, best_val = 0, -1.0
            sums: dict[int, float] = {}
            for off in range(-max_shift, max_shift + 1):
                t = base_top + off
                tt, bb = max(0, t), min(h, t + box_h)
                if bb <= tt:
                    continue
                val = float(own[tt:bb].sum())
                sums[off] = val
                if val > best_val + 1e-9 or (abs(val - best_val) <= 1e-9 and abs(off) < abs(best_off)):
                    best_off, best_val = off, val
            if drawn_by_hand and len(rows) == 1 and best_val > 0.02 * box_h:
                # (With a second row in the region the largest sum is what
                # keeps a box off the other row's bands.)
                best_off = _offset_with_band_in_the_middle(own, base_top, box_h, sums, best_off, pad)
            lane_shifts = row.get("lane_shifts")
            if lane_shifts is not None and best_val > 0.02 * box_h:
                # Rows with an adjacent band: the largest sum would slide the
                # box between the two bands, so use the offset that brought
                # this lane into register with the others.
                best_off = int(lane_shifts[lane_pos])
            base_val = float(column[max(0, base_top):min(h, base_top + box_h)].sum())
            strengths.append(base_val)
            offsets.append(best_off if best_val > 0.02 * box_h else None)
        known = [o for o in offsets if o is not None]
        fallback = int(round(float(np.median(known)))) if known else 0
        row_peak = max(strengths) if strengths else 0.0
        for lane, off, strength, box_left in zip(lanes, offsets, strengths, box_lefts):
            top = base_top + (fallback if off is None else off)
            top = int(min(max(0, top), max(0, h - box_h)))
            height = min(box_h, h)
            if between_valleys is not None:
                # Beyond a valley lies the flank of the strong band, or the
                # other row: a box that reached there would hold part of it.
                first = max(top, between_valleys[0])
                last = min(top + height - 1, between_valleys[1])
                if last - first + 1 >= 3:
                    top, height = first, last - first + 1
            bx = box_left
            lane["bands"].append({
                "band_rect": (x1 + bx, float(y1 + top), float(row_box_w), float(height)),
                # The band itself, without the vertical margin of the box.
                "signal_rect": (
                    x1 + bx,
                    float(y1 + min(h - 1, top + pad_top)),
                    float(row_box_w),
                    float(max(1, min(row_h, h - (top + pad_top)))),
                ),
                "row_index": row_index,
                "empty": off is None or strength < 0.05 * row_peak,
            })

    for lane in lanes:
        lane["bands"].sort(key=lambda b: b["band_rect"][1])
        # Per-lane shifts must not make neighbouring rows overlap: split the overlap.
        for upper, lower in zip(lane["bands"], lane["bands"][1:]):
            ux, uy, uw, uh = upper["band_rect"]
            lx, ly, lw, lh = lower["band_rect"]
            overlap = (uy + uh) - ly
            if overlap > 0:
                cut = overlap / 2.0
                upper["band_rect"] = (ux, uy, uw, max(1.0, uh - cut))
                lower["band_rect"] = (lx, ly + cut, lw, max(1.0, lh - cut))
        for band_index, band in enumerate(lane["bands"], start=1):
            band["band_index"] = band_index
        lane.pop("centre", None)

    result["lanes"] = lanes
    result["rows"] = [
        {"top": y1 + r["top"], "bottom": y1 + r["bottom"], "center": y1 + r["center"]} for r in rows
    ]
    result["adjacent_rows"] = [
        {"row_index": index, "side": r["adjacent"]["side"]}
        for index, r in enumerate(rows, start=1)
        if r.get("adjacent") is not None
    ]
    result["include_adjacent"] = bool(include_adjacent)
    result["pitch"] = float(pitch)
    if rows:
        result["message"] = f"{len(lanes)} lane(s), {len(rows)} band row(s)."
    log.info("Lane auto-detect: %s (pitch %.1f px)", result["message"], pitch)
    return result
