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

A row can also hold several separate groups of bands next to each other (two
sets of samples, replicates, an IP beside its input).  When the groups are of
equal size each one is detected on its own and becomes its own band row, so a
saturated group cannot spoil the boxes of a clean one and each group can get
its own role.  Groups of unequal size stay one row.

Two things along a row are not bands and are taken out before the bands are
counted (``_row_line``): signal that rises up to the left or right image border
(a darkened corner, a band the border cuts through), and, on a grainy image
only, bumps far weaker than the bands of the row.

A band that is darker at its two ends than in its middle shows two tops along
its row.  It is counted as one band where a band of the same group with a
single top shows how wide one band is (``_bands_with_several_tops``).

The estimate is a first guess.  Callers must let the user change the lane
count and run the detection again.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from core import band_clarity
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
# Bands further apart than this many lane widths (edge to edge) start a new group.
GROUP_GAP_PITCHES = 0.8
# Groups loaded close together leave less than that between them.  With no gap
# of GROUP_GAP_PITCHES in the row, a gap still parts two groups when it is at
# least this share of the usual distance between neighbouring bands ...
CLOSE_GROUP_GAP_PITCHES = 0.5
# ... and this many times as wide as every gap between the bands inside the groups.
CLOSE_GROUP_GAP_RATIO = 2.0
# Groups count as equal while the widest is at most this much wider than the narrowest.
GROUP_WIDTH_RATIO = 1.6
# A row takes over the groups of a neighbouring row although haze or grain
# lies beside its bands: no more than this share of the row's signal outside
# the groups (rows of the 24 raw sample blots that do not belong to the
# groups: 96 % and more), and nothing there as high as this share of the
# row's strongest band (that would be a band of its own).
GROUP_STRAY_SHARE = 0.25
GROUP_STRAY_HEIGHT = 0.25
# From this grain (lad._signal_and_grain) on, the grain of the image makes bumps
# of its own along a row of bands.  The 24 raw sample blots: 0.019 and less on
# clean exposures, 0.027 to 0.050 on the noisy ones.
GRAINY_IMAGE = 0.023
# On a grainy image, bumps this many times lower than the lowest band above
# them, and under this share of the strongest band, are grain and not bands.
GRAIN_BUMP_RATIO = 2.0
GRAIN_BUMP_SHARE = 0.25
# Signal that keeps rising up to the image border and reaches this share of the
# strongest band there is a dark corner or a band cut by the border, not a band.
BORDER_RISE_SHARE = 0.25
# ... and the border value is at least this share of the highest point of the rise.
BORDER_RISE_LEVEL = 0.8
# A band that is darker at its two ends than in its middle shows two tops and
# is still one band.  The stretches of a row (or of one group of it) that show
# a single top tell how wide one band is there: the median width of those
# whose top is at least this share of the strongest top (a speck tells nothing).
REFERENCE_BAND_SHARE = 0.5
# A stretch with several tops is one band when it is this share of that width
# at least, and no more than this many times it: two bands that touch make a
# stretch about twice as wide as one band.
BAND_WIDTH_SHARE = 0.7
ONE_BAND_WIDTH = 1.3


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


def _row_line(signal: np.ndarray, row: dict, grainy: bool = False) -> np.ndarray:
    """Signal along one band row, column by column, without what is not a band."""
    from scipy.ndimage import gaussian_filter1d

    width = signal.shape[1]
    line = signal[row["top"]:row["bottom"] + 1].sum(axis=0)
    line = gaussian_filter1d(line, max(1.0, width / 300.0))
    _clear_border_rise(line)
    if grainy:
        _clear_grain_bumps(line)
    return line


def _clear_border_rise(line: np.ndarray) -> None:
    """Remove signal that rises all the way to the left or right image border.

    A band has two flanks.  Signal that is still about at its highest at the
    border is a darkened image corner or a band the border cuts through; left
    in, it counts as a band, shifts the lane spacing and hides the gap between
    two groups.  A low rise (membrane haze) is left alone, and so is a band
    that merely sits close to the border: its line has turned down again there.
    """
    top = float(line.max()) if line.size else 0.0
    if top <= 0:
        return
    for side in (line, line[::-1]):  # the second is a view: it clears the right end
        at_border = float(side[0])
        if at_border < BORDER_RISE_SHARE * top:
            continue
        # Its foot is where the line stops falling, under half of the border
        # value; a ripple higher up the slope is not the foot.
        for foot in range(1, line.size // 4):
            if at_border < BORDER_RISE_LEVEL * side[foot]:
                break  # the line rises on from the border: a band begins here
            if side[foot] <= 0.5 * at_border and side[foot + 1] >= side[foot]:
                side[:foot + 1] = 0.0
                break


def _clear_grain_bumps(line: np.ndarray) -> None:
    """Remove the low bumps the grain of a noisy image leaves between its bands.

    The heights of all bumps of the row are put in order.  Where they fall
    apart into the bands and, at least GRAIN_BUMP_RATIO lower, a set of bumps
    under GRAIN_BUMP_SHARE of the strongest band, the low set is cleared, each
    bump down to the valleys beside it.  A row whose bumps do not fall apart
    like that is left as it is.
    """
    from scipy.signal import find_peaks

    top = float(line.max()) if line.size else 0.0
    if top <= 0:
        return
    padded = np.concatenate([[0.0], line, [0.0]])
    peaks = find_peaks(padded, height=0.05 * top)[0] - 1
    heights = sorted(float(line[peak]) for peak in peaks)
    if len(heights) < 3:
        return
    ratio, index = max(
        (heights[i + 1] / heights[i], i) for i in range(len(heights) - 1)
    )
    grain = heights[index]
    if ratio < GRAIN_BUMP_RATIO or grain >= GRAIN_BUMP_SHARE * top:
        return
    for peak in peaks:
        if line[peak] > grain:
            continue
        left = right = int(peak)
        while left > 0 and line[left - 1] <= line[left]:
            left -= 1
        while right < line.size - 1 and line[right + 1] <= line[right]:
            right += 1
        line[left:right + 1] = 0.0


def _significant_peaks(line: np.ndarray) -> list[tuple[int, float]]:
    """(column, height) of every bump that stands out from its surroundings.

    A bump counts with a prominence of at least 30 % of its height, so faint
    bands next to strong ones count, while ripples on top of one band do not.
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
    return [
        (int(peak - 1), float(padded[peak]))
        for peak, prominence in zip(peaks, prominences)
        if prominence >= 0.3 * padded[peak]
    ]


def _band_peaks(line: np.ndarray) -> list[int]:
    """Columns of the separate bands along one row, or along one group of it.

    The tops that stand out (``_significant_peaks``); two tops much closer
    than the usual distance between tops are one band.

    A band that is darker at its two ends than in its middle shows two tops
    and is still one band (``_bands_with_several_tops``): its highest top
    stands for it.  Beside such a band a top is no guide to the middle of a
    band, and the tops of two neighbouring bands lie close when they sit at
    the ends that face each other.  There two tops with membrane between
    them, each on a stretch as wide as a band, are two bands however close
    they lie.  A line without such a band is counted as it always was.
    """
    kept = _significant_peaks(line)
    stretches = _band_clusters(line)
    band_width = _one_band_width(line)
    one_band = _bands_with_several_tops(line, band_width)
    stretch_of = {
        column: number for number, stretch in enumerate(stretches) for column in stretch["peaks"]
    }
    if one_band:
        kept = [
            (column, value) for column, value in kept
            if one_band.get(stretch_of[column], column) == column
        ]
    wide = {
        number for number, stretch in enumerate(stretches)
        if one_band and stretch["right"] - stretch["left"] + 1 >= BAND_WIDTH_SHARE * band_width
    }

    def two_bands(first: int, second: int) -> bool:
        """Two tops on two stretches as wide as a band, beside a band with several tops."""
        one, other = stretch_of[first], stretch_of[second]
        return one != other and one in wide and other in wide

    if len(kept) >= 3:
        # Two peaks much closer than the usual lane spacing are one band.
        gaps = np.diff([column for column, _ in kept])
        usual = float(np.median(gaps))
        merged = [kept[0]]
        for column, value in kept[1:]:
            if column - merged[-1][0] < 0.55 * usual and not two_bands(merged[-1][0], column):
                if value > merged[-1][1]:
                    merged[-1] = (column, value)
            else:
                merged.append((column, value))
        kept = merged
    return [column for column, _ in kept]


def _one_band_width(line: np.ndarray) -> float:
    """How wide one band is along ``line``, from its stretches that show a single top.

    The median width of the stretches (``_band_clusters``) with one top that
    is at least ``REFERENCE_BAND_SHARE`` of the strongest top of the line; 0.0
    when the line has none, and the width of a band cannot be told.
    """
    heights = dict(_significant_peaks(line))
    if not heights:
        return 0.0
    strongest = max(heights.values())
    widths = [
        stretch["right"] - stretch["left"] + 1
        for stretch in _band_clusters(line)
        if len(stretch["peaks"]) == 1
        and heights[stretch["peaks"][0]] >= REFERENCE_BAND_SHARE * strongest
    ]
    return float(np.median(widths)) if widths else 0.0


def _bands_with_several_tops(line: np.ndarray, band_width: float) -> dict[int, int]:
    """The stretches of ``line`` that are one band with several tops: {stretch number: its highest top}.

    A stretch with more than one top that is as wide as one band of the line
    (``BAND_WIDTH_SHARE`` to ``ONE_BAND_WIDTH`` of ``band_width``): the lanes
    of a blot are equally wide, so it cannot hold two of them.  Two bands that
    touch are not taken for one: their stretch is about twice as wide as one
    band.  Empty when ``band_width`` is not known.
    """
    if band_width <= 0:
        return {}
    heights = dict(_significant_peaks(line))
    found: dict[int, int] = {}
    for number, stretch in enumerate(_band_clusters(line)):
        width = stretch["right"] - stretch["left"] + 1
        if (
            len(stretch["peaks"]) > 1
            and BAND_WIDTH_SHARE * band_width <= width <= ONE_BAND_WIDTH * band_width
        ):
            found[number] = max(stretch["peaks"], key=lambda column: heights[column])
    return found


def _band_clusters(line: np.ndarray) -> list[dict]:
    """Stretches of touching bands along one row, left to right.

    Neighbouring peaks belong to one stretch unless the profile between them
    drops to a quarter of the lower peak.  Each stretch runs out to half the
    height of its outermost peaks.
    """
    peaks = _significant_peaks(line)
    if not peaks:
        return []
    runs = [[peaks[0]]]
    for before, after in zip(peaks, peaks[1:]):
        valley = float(line[before[0]:after[0] + 1].min())
        if valley <= 0.25 * min(before[1], after[1]):
            runs.append([after])
        else:
            runs[-1].append(after)
    clusters = []
    for run in runs:
        left = run[0][0]
        while left > 0 and line[left - 1] >= 0.5 * run[0][1]:
            left -= 1
        right = run[-1][0]
        while right < len(line) - 1 and line[right + 1] >= 0.5 * run[-1][1]:
            right += 1
        clusters.append({
            "left": left, "right": right,
            "peaks": [column for column, _ in run],
            "mass": float(line[left:right + 1].sum()),
        })
    return clusters


def _lane_pitch(clusters: list[dict]) -> float | None:
    """Usual distance between neighbouring bands, or None when it cannot be told."""
    spacings = [
        float(b - a)
        for cluster in clusters
        for a, b in zip(cluster["peaks"], cluster["peaks"][1:])
    ]
    if not spacings:
        peaks = [column for cluster in clusters for column in cluster["peaks"]]
        spacings = [float(b - a) for a, b in zip(peaks, peaks[1:])]
    if not spacings:
        return None
    # The lower half: a wide gap between two groups must not pass as the pitch.
    spacings.sort()
    return float(np.median(spacings[:(len(spacings) + 1) // 2]))


def _without_specks(clusters: list[dict], pitch: float, width: int) -> list[dict]:
    """Drop specks and the smear along a membrane edge: almost weightless."""
    wide = [c for c in clusters if c["right"] - c["left"] + 1 >= 0.4 * pitch]
    if not wide:
        return []
    typical = float(np.median([c["mass"] / len(c["peaks"]) for c in wide]))
    edge = 0.03 * width
    kept = []
    for cluster in clusters:
        at_edge = cluster["left"] < edge or cluster["right"] > width - 1 - edge
        if cluster["mass"] < (0.25 if at_edge else 0.1) * typical:
            continue
        kept.append(cluster)
    return kept


def _row_groups(line: np.ndarray) -> list[tuple[int, int]]:
    """Separate, equally wide groups of bands along one row: [(left, right), ...].

    Empty when the row is one group, or when its parts differ in size (six
    samples and two controls further along are one row of eight lanes).

    A new group starts where the bands are ``GROUP_GAP_PITCHES`` of a lane
    apart; in a row without such a gap, where ``_close_group_gaps`` finds the
    gap between two groups that were loaded close together.
    """
    clusters = _band_clusters(line)
    pitch = _lane_pitch(clusters)
    if len(clusters) < 2 or not pitch:
        return []
    clusters = _without_specks(clusters, pitch, len(line))
    if len(clusters) < 2:
        return []
    gaps = [after["left"] - before["right"] for before, after in zip(clusters, clusters[1:])]
    parting = [gap >= GROUP_GAP_PITCHES * pitch for gap in gaps]
    if not any(parting):
        parting = _close_group_gaps(clusters, gaps)
    groups = [[clusters[0]["left"], clusters[0]["right"]]]
    for cluster, parts in zip(clusters[1:], parting):
        if parts:
            groups.append([cluster["left"], cluster["right"]])
        else:
            groups[-1][1] = cluster["right"]
    if len(groups) < 2:
        return []
    widths = [right - left + 1 for left, right in groups]
    if min(widths) < 1.5 * pitch or max(widths) > GROUP_WIDTH_RATIO * min(widths):
        return []
    return [(int(left), int(right)) for left, right in groups]


def _close_group_gaps(clusters: list[dict], gaps: list[int]) -> list[bool]:
    """Which gaps part two groups in a row whose groups were loaded close together.

    Two groups of three with two thirds of a lane between them have no gap as
    wide as ``GROUP_GAP_PITCHES``, yet the gap between the groups stands out:
    the bands inside a group touch or all but touch.  A gap parts two groups
    when it is at least ``CLOSE_GROUP_GAP_PITCHES`` of the usual distance
    between neighbouring bands and ``CLOSE_GROUP_GAP_RATIO`` times as wide as
    every gap that does not.  The distance is the median over the bands that
    touch (not the lower half ``_lane_pitch`` takes): ripples on a band make
    the lower half too small, and every gap would look wide beside it.
    """
    no_gap = [False] * len(gaps)
    spacings = [
        float(b - a)
        for cluster in clusters
        for a, b in zip(cluster["peaks"], cluster["peaks"][1:])
    ]
    if not spacings:
        return no_gap
    usual = float(np.median(spacings))
    parting = [gap >= CLOSE_GROUP_GAP_PITCHES * usual for gap in gaps]
    between = [gap for gap, parts in zip(gaps, parting) if parts]
    inside = [gap for gap, parts in zip(gaps, parting) if not parts]
    if not between:
        return no_gap
    if inside and CLOSE_GROUP_GAP_RATIO * max(inside) > min(between):
        return no_gap
    return parting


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


def _row_layouts(signal: np.ndarray, rows: list[dict], grainy: bool = False) -> list[dict]:
    """How the bands of every strong row are laid out along the row.

    Per row: ``{"line", "groups", "seen"}``.  ``groups`` lists the separate
    groups of bands as (left, right) and is empty for a row that is one group;
    ``seen`` is the number of bands counted per group (or in the whole row).

    A row whose own bands do not show the groups (some lanes are empty) takes
    them over from the nearest row that does, when its bands fall inside them:
    the rows share the membrane, so they share its lanes.
    """
    layouts = []
    for row in rows:
        line = _row_line(signal, row, grainy)
        layouts.append({"line": line, "groups": _row_groups(line), "seen": 0})
    for index, layout in enumerate(layouts):
        if layout["groups"]:
            continue
        lenders = sorted(
            (other for other in range(len(layouts)) if layouts[other]["groups"]),
            key=lambda other: abs(other - index),
        )
        for other in lenders:
            groups = layouts[other]["groups"]
            if not _own_groups(layouts[other]) or not _fits_groups(layout["line"], groups):
                continue
            layout["groups"] = list(groups)
            layout["borrowed"] = True
            break
    for layout in layouts:
        line = layout["line"]
        if layout["groups"]:
            layout["seen"] = max(
                len(_band_peaks(line[left:right + 1])) for left, right in layout["groups"]
            )
        else:
            layout["seen"] = len(_band_peaks(line))
    # Rows whose groups sit under each other hold the same lanes.
    grouped = [layout for layout in layouts if layout["groups"]]
    for layout in grouped:
        layout["seen"] = max(
            other["seen"] for other in grouped
            if _same_columns(layout["groups"], other["groups"])
        )
    return layouts


def _same_columns(first: list[tuple[int, int]], second: list[tuple[int, int]]) -> bool:
    """True when two rows have their groups in the same places along the row."""
    if len(first) != len(second):
        return False
    for (a1, a2), (b1, b2) in zip(first, second):
        shared = min(a2, b2) - max(a1, b1)
        if shared < 0.6 * max(a2 - a1, b2 - b1):
            return False
    return True


def _own_groups(layout: dict) -> bool:
    return bool(layout["groups"]) and not layout.get("borrowed")


def _fits_groups(line: np.ndarray, groups: list[tuple[int, int]]) -> bool:
    """True when the band stretches of a row lie inside the groups.

    A long exposure leaves haze and grain beside the bands that count as
    stretches of their own.  Low stretches outside the groups, together under
    ``GROUP_STRAY_SHARE`` of the row's signal, are passed over (and not
    boxed); a stretch as high as ``GROUP_STRAY_HEIGHT`` of the strongest band
    is a band, and the row then does not fit.
    """
    clusters = _band_clusters(line)
    pitch = _lane_pitch(clusters)
    if not clusters:
        return False
    if pitch:
        clusters = _without_specks(clusters, pitch, len(line))
    slack = 0.5 * (pitch or 0.0)
    if not clusters:
        return False
    stray = [
        c for c in clusters
        if not any(left - slack <= c["left"] and c["right"] <= right + slack for left, right in groups)
    ]
    if not stray:
        return True
    top = float(line.max())
    if any(float(line[c["left"]:c["right"] + 1].max()) >= GROUP_STRAY_HEIGHT * top for c in stray):
        return False
    return sum(c["mass"] for c in stray) <= GROUP_STRAY_SHARE * sum(c["mass"] for c in clusters)


def estimate_lane_count(pixels: np.ndarray) -> int | None:
    """Best guess of the number of lanes in a row of boxes on a blot image, or None."""
    prepared = _prepare(pixels)
    if prepared is None:
        return None
    signal, rows, _margin, _light, grainy = prepared
    return _estimate_from_layouts(_row_layouts(signal, rows, grainy))


def _estimate_from_layouts(layouts: list[dict], *, grouped: bool | None = None) -> int | None:
    """The largest band count: of all rows, or of the grouped / ungrouped ones only."""
    counts = [
        layout["seen"] for layout in layouts
        if layout["seen"] > 0 and (grouped is None or bool(layout["groups"]) == grouped)
    ]
    if not counts:
        return None
    return int(min(MAX_LANES, max(MIN_LANES, max(counts))))


def _inner_region(gray: np.ndarray) -> tuple[np.ndarray, int] | None:
    """The image without its border (where scanners leave an edge), and the border's width."""
    img_h, img_w = gray.shape
    margin = max(3, int(round(min(img_h, img_w) * 0.02)))
    if img_h - 2 * margin < 12 or img_w - 2 * margin < 12:
        return None
    return gray[margin:img_h - margin, margin:img_w - margin], margin


def image_light_on_dark(pixels: np.ndarray) -> bool:
    """Whether the bands of this image are brighter than its membrane.

    Told from the whole image, as Detect Band does: a small region round one
    faint row does not tell it reliably.
    """
    gray = lad._to_float_gray(pixels)
    inner = _inner_region(gray)
    return bool(lad.infer_light_on_dark(gray if inner is None else inner[0]))


def _prepare(pixels: np.ndarray) -> tuple[np.ndarray, list[dict], int, bool, bool] | None:
    """Signal, strong rows, cropped margin, polarity and whether the image is grainy."""
    gray = lad._to_float_gray(pixels)
    inner = _inner_region(gray)
    if inner is None:
        return None
    region, margin = inner
    light_on_dark = lad.infer_light_on_dark(region)
    signal, grain = lad._signal_and_grain(region, light_on_dark)
    rows = _strong_rows(signal)
    if not rows:
        return None
    return signal, rows, margin, light_on_dark, grain >= GRAINY_IMAGE


def detect_blot(
    pixels: np.ndarray,
    lane_count: int | None = None,
    *,
    include_adjacent: bool = False,
) -> dict[str, Any]:
    """Box the strong band rows of a whole image.

    Returns ``{"rows": [...], "lane_count": int, "estimated": bool,
    "light_on_dark": bool, "adjacent_rows": [...], "declined", "rows_left_out"}``.
    Each row is ``{"row_index", "roi", "lanes"}`` where ``lanes`` has the shape
    ``detect_lanes_in_roi`` returns, holding exactly one band per lane.
    ``rows`` is empty when nothing reliable was found.

    The boxes are checked before they are returned (core.band_clarity): a row
    in which no box holds a band is left out (``rows_left_out`` counts them),
    and when most boxes sit on empty membrane, or the only thing found is a
    single spot, nothing is boxed and ``declined`` says why ("noise" or
    "single_spot").  Boxing noise would put numbers on the screen that mean
    nothing.
    """
    estimated = lane_count is None
    result: dict[str, Any] = {
        "rows": [], "lane_count": 0, "estimated": estimated,
        "light_on_dark": True, "adjacent_rows": [],
        "declined": None, "rows_left_out": 0,
    }
    prepared = _prepare(pixels)
    if prepared is None:
        return result
    signal, rows, margin, light_on_dark, grainy = prepared
    result["light_on_dark"] = bool(light_on_dark)
    layouts = _row_layouts(signal, rows, grainy)
    if estimated:
        # Rows without groups share one count; a row of groups uses its own.
        lane_count = _estimate_from_layouts(layouts, grouped=False)
        if lane_count is None and not any(layout["groups"] for layout in layouts):
            return result
    else:
        lane_count = int(min(MAX_LANES, max(MIN_LANES, lane_count)))

    def run(count: int | None) -> tuple[list[dict], list[dict]]:
        return _detect_rows(
            pixels, signal, rows, layouts, margin, light_on_dark, count, include_adjacent,
            lane_count_given=not estimated,
        )

    found, adjacent = run(lane_count)
    # A guessed count that leaves the first or last lane empty in every row
    # was one too high: a speck beside the bands was counted as a band.
    retries = 2 if estimated and lane_count else 0
    while retries and lane_count > 2:
        whole = [row for row in found if not row["grouped"]]
        if not whole or not _edge_lane_empty(whole, signal, margin):
            break
        retries -= 1
        fewer, fewer_adjacent = run(lane_count - 1)
        if len(fewer) < len(found):
            break
        lane_count -= 1
        found, adjacent = fewer, fewer_adjacent

    found, adjacent, review = _reviewed(pixels, found, adjacent, light_on_dark, estimated)
    result.update(review)

    counts = [len(row["lanes"]) for row in found]
    if counts:
        # The count most rows of boxes have (the larger one on a tie).
        lane_count = max(set(counts), key=lambda count: (counts.count(count), count))
    result["lane_count"] = int(lane_count or 0)
    result["rows"] = found
    result["adjacent_rows"] = adjacent
    log.info(
        "Whole-blot detection: %d row(s) of boxes, %s lane(s)%s",
        len(found), "/".join(str(count) for count in sorted(set(counts))) or "0",
        " (estimated)" if estimated else "",
    )
    return result


def _reviewed(
    pixels: np.ndarray,
    found: list[dict],
    adjacent: list[dict],
    light_on_dark: bool,
    estimated: bool,
) -> tuple[list[dict], list[dict], dict[str, Any]]:
    """Leave out what is not a band row: rows of empty boxes, noise, a lone spot."""
    review: dict[str, Any] = {"declined": None, "rows_left_out": 0}
    if not found:
        return found, adjacent, review
    boxes = [
        tuple(lane["bands"][0]["band_rect"]) for row in found for lane in row["lanes"]
    ]
    seen = band_clarity.boxes_seen(pixels, boxes, light_on_dark=light_on_dark)
    if estimated and len(boxes) == 1:
        # One box on a guessed lane count: a blob or a speck as likely as a band.
        review["declined"] = "single_spot"
        return [], [], review
    if sum(seen) < band_clarity.MIN_SEEN_SHARE * len(boxes):
        review["declined"] = "noise"
        return [], [], review
    kept: list[dict] = []
    position = 0
    old_numbers: dict[int, int] = {}
    for row in found:
        count = len(row["lanes"])
        if any(seen[position:position + count]):
            old_numbers[row["row_index"]] = len(kept) + 1
            kept.append(row)
        position += count
    review["rows_left_out"] = len(found) - len(kept)
    for row in kept:
        row["row_index"] = old_numbers[row["row_index"]]
        for lane in row["lanes"]:
            lane["bands"][0]["row_index"] = row["row_index"]
    adjacent = [
        {"row_index": old_numbers[entry["row_index"]]}
        for entry in adjacent if entry["row_index"] in old_numbers
    ]
    return kept, adjacent, review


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


def _row_parts(
    signal: np.ndarray,
    rows: list[dict],
    layouts: list[dict],
    position: int,
    lane_count: int | None,
    lane_count_given: bool,
) -> list[dict]:
    """Where to look for the bands of one row: one rectangle per group of bands.

    Each part is ``{"x1", "x2", "y1", "y2", "centre", "lanes", "merge"}`` in
    signal coordinates.  ``merge`` is set when the groups are to be shown as
    one row: the caller asked for exactly as many lanes as all groups hold
    together.
    """
    sig_h, sig_w = signal.shape
    row = rows[position]
    layout = layouts[position]
    line = layout["line"]
    row_h = max(3, row["bottom"] - row["top"] + 1)
    # Stay clear of the neighbouring strong rows.
    y_low = (rows[position - 1]["bottom"] + row["top"]) / 2.0 if position > 0 else 0.0
    y_high = (
        (row["bottom"] + rows[position + 1]["top"]) / 2.0
        if position < len(rows) - 1 else float(sig_h)
    )

    groups = layout["groups"]
    merge = False
    per_group = layout["seen"]
    if groups and lane_count_given:
        per_group = lane_count
        if layout["seen"] and lane_count == layout["seen"] * len(groups):
            merge, per_group = True, layout["seen"]
    if groups and not per_group:
        return []
    if not groups and not lane_count:
        return []
    if not groups:
        extent = _signal_extent(line)
        if extent is None:
            return []
        left, right = extent
        side = 0.6 * max(4.0, (right - left) / lane_count)
        pad = max(4.0, 1.2 * row_h)
        return [{
            "x1": max(0.0, left - side), "x2": min(float(sig_w), right + side),
            "y1": max(0.0, y_low, row["top"] - pad),
            "y2": min(float(sig_h), y_high, row["bottom"] + 1 + pad),
            "centre": float(row["center"]), "lanes": lane_count, "merge": False,
        }]

    parts = []
    for index, (left, right) in enumerate(groups):
        if float(line[left:right + 1].max()) <= 0:
            continue  # nothing of this row in that group
        # The group's own band: a saturated neighbour must not set its height.
        top = int(max(y_low, row["top"] - row_h))
        bottom = int(min(y_high, row["bottom"] + 1 + row_h))
        own_rows = lad.find_band_rows(signal[top:bottom, left:right + 1])
        if own_rows:
            own = max(own_rows, key=lambda r: r["strength"])
            band_top, band_bottom = top + own["top"], top + own["bottom"]
            centre = float(top + own["center"])
        else:
            band_top, band_bottom, centre = row["top"], row["bottom"], float(row["center"])
        # A thick, saturated band needs proportionally less room round it.
        band_h = max(3, band_bottom - band_top + 1)
        pad = max(4.0, min(1.2 * band_h, 0.4 * band_h + 8.0))
        side = 0.6 * max(4.0, (right - left) / per_group)
        # Half the gap to the neighbouring group at most.
        x_low = (groups[index - 1][1] + left) / 2.0 if index > 0 else 0.0
        x_high = (right + groups[index + 1][0]) / 2.0 if index < len(groups) - 1 else float(sig_w)
        parts.append({
            "x1": max(x_low, left - side), "x2": min(x_high, right + side),
            "y1": max(0.0, y_low, band_top - pad),
            "y2": min(float(sig_h), y_high, band_bottom + 1 + pad),
            "centre": centre, "lanes": per_group, "merge": merge,
            "fused": _fused_extent(line, left, right, per_group),
        })
    return parts


def _fused_extent(
    line: np.ndarray, left: int, right: int, lanes: int
) -> tuple[float, float] | None:
    """Left and right edge of a group whose bands have run into one blob.

    Saturated bands bloom into each other and leave nothing to tell the lanes
    apart by.  Such a group is one stretch with a single peak that fills the
    group; its lanes are then taken as equal shares of the stretch.
    """
    if lanes < 2:
        return None
    inside = [
        cluster for cluster in _band_clusters(line[left:right + 1])
        if cluster["mass"] > 0
    ]
    if len(inside) != 1 or len(inside[0]["peaks"]) != 1:
        return None
    blob = inside[0]
    if blob["right"] - blob["left"] + 1 < 0.6 * (right - left + 1):
        return None
    return float(left + blob["left"]), float(left + blob["right"] + 1)


def _share_out(lanes: list[dict], left: float, right: float) -> None:
    """Give the lanes of a fused group equal shares of its width, at one height."""
    width = (right - left) / len(lanes)
    rects = [lane["bands"][0]["band_rect"] for lane in lanes]
    top = float(np.median([rect[1] for rect in rects]))
    height = float(np.median([rect[3] for rect in rects]))
    for number, lane in enumerate(lanes):
        x = left + number * width
        band = lane["bands"][0]
        band["band_rect"] = (x, top, width, height)
        signal_rect = band.get("signal_rect")
        if signal_rect is not None:
            band["signal_rect"] = (x, signal_rect[1], width, signal_rect[3])
        lane_rect = lane["lane_rect"]
        lane["lane_rect"] = (x, lane_rect[1], width, lane_rect[3])


def _separate_boxes(lanes: list[dict], image_width: float) -> None:
    """Boxes of one row never overlap, also where two groups of a row meet."""
    bands = [lane["bands"][0] for lane in lanes]
    lefts = [float(band["band_rect"][0]) for band in bands]
    moved = lad.spread_apart(
        lefts, [float(band["band_rect"][2]) for band in bands], [1.0] * len(bands),
        0.0, image_width,
    )
    for band, before, after in zip(bands, lefts, moved):
        if abs(after - before) < 1e-9:
            continue
        x, y, w, h = band["band_rect"]
        band["band_rect"] = (after, y, w, h)
        signal_rect = band.get("signal_rect")
        if signal_rect is not None:
            band["signal_rect"] = (after, signal_rect[1], signal_rect[2], signal_rect[3])


def _detect_rows(
    pixels: np.ndarray,
    signal: np.ndarray,
    rows: list[dict],
    layouts: list[dict],
    margin: int,
    light_on_dark: bool,
    lane_count: int | None,
    include_adjacent: bool,
    *,
    lane_count_given: bool = False,
) -> tuple[list[dict], list[dict]]:
    found: list[dict] = []
    adjacent: list[dict] = []
    for position in range(len(rows)):
        parts = _row_parts(signal, rows, layouts, position, lane_count, lane_count_given)
        grouped = bool(layouts[position]["groups"]) and not (parts and parts[0]["merge"])
        detected: list[tuple[dict, list[dict], bool]] = []
        for part in parts:
            roi: Rect = (
                margin + part["x1"], margin + part["y1"],
                part["x2"] - part["x1"], part["y2"] - part["y1"],
            )
            detection = lad.detect_lanes_in_roi(
                pixels, roi, part["lanes"],
                light_on_dark=light_on_dark,
                include_adjacent=include_adjacent,
                whole_bands=True,
            )
            centre_y = margin + part["centre"]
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
                lanes.append({
                    "lane_index": lane["lane_index"],
                    "lane_rect": lane["lane_rect"],
                    "bands": [kept],
                })
            if len(lanes) != part["lanes"]:
                continue
            if part.get("fused"):
                _share_out(lanes, margin + part["fused"][0], margin + part["fused"][1])
            detected.append(({"roi": roi}, lanes, bool(detection.get("adjacent_rows"))))
        if parts and parts[0]["merge"]:
            if len(detected) != len(parts):
                continue
            # One row after all: the lanes are numbered across the groups.
            lanes = [lane for _part, part_lanes, _adj in detected for lane in part_lanes]
            for number, lane in enumerate(lanes, start=1):
                lane["lane_index"] = number
            xs = [part["roi"][0] for part, _l, _a in detected]
            ys = [part["roi"][1] for part, _l, _a in detected]
            x2 = max(part["roi"][0] + part["roi"][2] for part, _l, _a in detected)
            y2 = max(part["roi"][1] + part["roi"][3] for part, _l, _a in detected)
            detected = [(
                {"roi": (min(xs), min(ys), x2 - min(xs), y2 - min(ys))},
                lanes,
                any(adj for _p, _l, adj in detected),
            )]
        for part, lanes, has_adjacent in detected:
            _separate_boxes(lanes, float(pixels.shape[1]))
            row_index = len(found) + 1
            for lane in lanes:
                lane["bands"][0]["row_index"] = row_index
            # ``line`` tells which rows sit side by side on the membrane.
            found.append({
                "row_index": row_index, "line": position + 1, "grouped": grouped,
                "roi": part["roi"], "lanes": lanes,
            })
            if has_adjacent:
                adjacent.append({"row_index": row_index})
    return found, adjacent
