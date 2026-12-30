"""How many lanes a region holds that was dragged round a row of bands.

The count is read from the picture: the bands along the clearest band row of
the region are counted (``bands_along``).  A row of faint bands does not show
all of its lanes, and its grain can make one band look like several, so the
band rows right above and below the region, in the same columns, are looked
at too: the rows of a membrane share its lanes.  Where one of them is clearer
than the row of the region, and the bands of the region lie on its bands, the
lanes are counted on that row (``lanes_in_region``).

Nothing here places a box.  The count is what the user would otherwise type
into **Lanes** before dragging the region.
"""
from __future__ import annotations

from typing import Any

import numpy as np

from core import blot_auto_detect as whole_image
from core import lane_auto_detect as lad

#: A stretch narrower than this share of one band is a piece: a faint band
#: that shows in part, or a speck.
PIECE_WIDTH = 0.45
#: The pieces in one lane are a band when together they span this share of a
#: band; narrower, they are specks.
SPECK_SPAN = 0.2
#: A stretch with less than this share of the signal of a band is left out
#: where the width of one band is read (specks would make it too narrow).
SPECK_SIGNAL = 0.2
#: A stretch shows one band where it has one top, or two tops that each lie
#: within this share of its width from an end (a band darker at its two ends).
TOP_AT_AN_END = 0.2
#: ... and the line between those two tops lies in the lower half of the way
#: down to its lowest point over at least this share of the columns.
LOW_BETWEEN_THE_ENDS = 0.25
#: Bands that all touch are also parted by a dip of this share of the top
#: beside it, where the bands so parted are evenly wide: the narrowest at
#: least ``EVEN_WIDTHS`` of the widest (the lanes of a blot are equally wide).
TOUCHING_DIP = 0.2
EVEN_WIDTHS = 0.6
#: A stretch with several tops that is wider than this many bands holds two.
ONE_BAND_WIDTH = 1.3
#: A stretch at least this many bands wide holds more than one band, with or
#: without a top for each.
WIDE_STRETCH = 1.6
#: The band of a lane is looked for up to this share of the height of its
#: band row higher and lower than the row (a tilted row).
FOLLOW_ROWS = 0.5
#: A band row beside the region is looked at when it lies within this many
#: region heights of it, and within ``REACH_ROWS`` at least.
REACH_HEIGHTS = 2.0
REACH_ROWS = 24
#: Such a row is counted only where it is at least this share as strong as the
#: strongest band row found in those columns.
CLEAR_ROW_SHARE = 0.30
#: More lanes than this are not offered (the Lanes field ends there).
MOST_LANES = 24


def _line_across(
    signal: np.ndarray, row: dict, rows: list[dict] | tuple = (), *, follow: bool = True,
) -> np.ndarray:
    """The signal of one band row, column by column.

    The bands of a row need not lie level: a row may run higher at one end
    than at the other, and its rows are found where its strong bands are.  So
    in every column the band is looked for up to ``FOLLOW_ROWS`` of the height
    of the row higher and lower, never among the rows of another band row of
    the region (``rows``), and the place with the most signal is taken.
    """
    from scipy.ndimage import gaussian_filter1d

    top, bottom = int(row["top"]), int(row["bottom"])
    line = signal[top:bottom + 1].sum(axis=0)
    if follow:
        first = max((one["bottom"] for one in rows if one["center"] < row["center"]), default=-1) + 1
        last = min(
            (one["top"] for one in rows if one["center"] > row["center"]), default=signal.shape[0],
        ) - 1
        summed = np.vstack([np.zeros((1, signal.shape[1])), np.cumsum(signal, axis=0)])
        reach = int(round(FOLLOW_ROWS * (bottom - top + 1)))
        for moved in range(-reach, reach + 1):
            if moved and top + moved >= first and bottom + moved <= last:
                line = np.maximum(line, summed[bottom + moved + 1] - summed[top + moved])
    return gaussian_filter1d(line, max(1.0, signal.shape[1] / 300.0))


def _shows_one_band(stretch: dict, line: np.ndarray) -> bool:
    """Whether a stretch has the look of one band.

    One top; or a top at each end with the line low for a good part of the way
    between them (a band darker at its two ends).  Two bands that touch show a
    short dip between two level tops instead.
    """
    tops = stretch["peaks"]
    if len(tops) == 1:
        return True
    if len(tops) != 2:
        return False
    reach = TOP_AT_AN_END * (stretch["right"] - stretch["left"] + 1)
    if tops[0] - stretch["left"] > reach or stretch["right"] - tops[1] > reach:
        return False
    between = line[tops[0]:tops[1] + 1]
    half_way_down = 0.5 * (min(line[tops[0]], line[tops[1]]) + between.min())
    return float((between < half_way_down).mean()) >= LOW_BETWEEN_THE_ENDS


def _narrower_part(stretch: dict, line: np.ndarray) -> int:
    """The width of the narrower of the two parts of a stretch with several tops.

    The stretch is parted at the lowest point between its two highest tops.
    A band with a speck or a smudge at its end is such a stretch too: its
    narrower part is then far narrower than a band.
    """
    tops = sorted(sorted(stretch["peaks"], key=lambda top: -line[top])[:2])
    if len(tops) < 2:
        return 0
    low = tops[0] + int(np.argmin(line[tops[0]:tops[1] + 1]))
    return int(min(low - stretch["left"], stretch["right"] - low))


def _evenly_parted(stretch: dict, line: np.ndarray) -> int:
    """How many bands a stretch of touching bands holds, told by even dips; 0 when not told.

    Strong bands that touch show level tops with only a shallow dip between
    them.  A dip of ``TOUCHING_DIP`` parts two bands where the pieces between
    the dips are evenly wide.
    """
    from scipy.signal import find_peaks, peak_prominences

    left, right = int(stretch["left"]), int(stretch["right"])
    piece = np.concatenate([[0.0], line[left:right + 1], [0.0]])
    tops, _ = find_peaks(piece, height=0.05 * float(line.max()))
    if len(tops) < 2:
        return 0
    stand_out = peak_prominences(piece, tops)[0] >= TOUCHING_DIP * piece[tops]
    tops = tops[stand_out]
    if len(tops) < 2:
        return 0
    dips = [
        int(before + np.argmin(piece[before:after + 1]))
        for before, after in zip(tops, tops[1:])
    ]
    widths = np.diff([1] + dips + [len(piece) - 2])
    if widths.min() < EVEN_WIDTHS * widths.max():
        return 0
    return int(len(tops))


def bands_along(line: np.ndarray, *, grainy: bool = False) -> dict[str, Any]:
    """The bands along the line across one band row.

    The line is cut into stretches of signal (``_band_clusters``: neighbouring
    tops belong to one stretch unless the line between them drops to a quarter
    of the lower top).  The width of one band of this row is the middle one of
    the widths of the stretches that show one band (``_shows_one_band``),
    specks left out.  With that width known:

    * a stretch as wide as several bands holds several (bands that touch need
      not show a top each), counted by its width and the usual gap;
    * any other stretch is one band, or two where it has several tops, is
      wider than one band, and the narrower of its two parts is no mere piece
      (a smudge at the end of a band is not a band of its own);
    * narrow pieces are taken lane by lane, the lanes being as far apart as a
      band and a gap: the pieces in one lane are one band, unless together
      they are no more than a speck, lie in the lane of a band already
      counted, or are cut off by the side of the region.

    Where no stretch shows one band (the bands of the row all touch), the tops
    are counted (``_band_peaks``), and shallower dips too where they part the
    stretch evenly (``_evenly_parted``).

    ``grainy``: a faint row, whose grain stands as high as its bands, so that
    one band shows several tops.  The tops are then no guide: where the row
    has more than one stretch, every stretch that is not a speck stands for
    the width of one band, and a stretch is counted by its width alone.

    Returns ``{"count", "bands", "width"}``: ``bands`` is a list of (first
    column, last column, bands held, whole) for everything that was counted,
    ``whole`` False for a band made of narrow pieces, and ``width`` the width
    of one band (0.0 when it could not be told).
    """
    line = np.clip(np.asarray(line, dtype=np.float64), 0.0, None)
    stretches = whole_image._band_clusters(line)
    if not stretches:
        return {"count": 0, "bands": [], "width": 0.0}
    widths = [float(stretch["right"] - stretch["left"] + 1) for stretch in stretches]
    # What one band holds: the most signal a stretch has for each of its tops.
    one_band_signal = max(stretch["mass"] / len(stretch["peaks"]) for stretch in stretches)
    last_column = len(line) - 1
    if grainy:
        most = max(stretch["mass"] for stretch in stretches)
        one_band = [
            width for stretch, width in zip(stretches, widths)
            if stretch["mass"] >= SPECK_SIGNAL * most
        ]
        if len(one_band) < 2:
            one_band = []
    else:
        one_band = [
            width for stretch, width in zip(stretches, widths)
            if _shows_one_band(stretch, line)
            and stretch["mass"] >= SPECK_SIGNAL * one_band_signal
        ]
    if not one_band:
        # The bands all touch: the tops are counted.  A speck beside them is
        # told by the width the widest stretch has for each of its tops.
        columns = whole_image._band_peaks(line)
        widest = max(range(len(stretches)), key=lambda index: widths[index])
        speck = SPECK_SPAN * widths[widest] / len(stretches[widest]["peaks"])
        counted = []
        for stretch, width in zip(stretches, widths):
            held = sum(1 for column in columns if stretch["left"] <= column <= stretch["right"])
            if not grainy:
                held = max(held, _evenly_parted(stretch, line))
            cut_off = stretch["left"] == 0 or stretch["right"] == last_column
            if held and (width >= speck and not (cut_off and width < PIECE_WIDTH * widths[widest])):
                counted.append((int(stretch["left"]), int(stretch["right"]), held, True))
        return {
            "count": int(sum(held for _, _, held, _ in counted)), "bands": counted, "width": 0.0,
        }
    band = float(np.median(one_band))
    whole = [index for index, width in enumerate(widths) if width >= PIECE_WIDTH * band]
    gaps = [
        stretches[after]["left"] - stretches[before]["right"] - 1
        for before, after in zip(whole, whole[1:])
    ]
    gaps = [gap for gap in gaps if gap < band]
    gap = float(np.median(gaps)) if gaps else 0.2 * band
    pitch = band + gap

    counted: list[tuple[int, int, int, bool]] = []
    for index in whole:
        stretch, width = stretches[index], widths[index]
        if width >= WIDE_STRETCH * band:
            held = max(1, int(round((width + gap) / pitch)))
        elif (
            not grainy and width > ONE_BAND_WIDTH * band and not _shows_one_band(stretch, line)
            and _narrower_part(stretch, line) >= PIECE_WIDTH * band
        ):
            held = 2
        else:
            held = 1
        counted.append((int(stretch["left"]), int(stretch["right"]), held, True))

    # Narrow pieces, lane by lane.  A lane is told from the whole band before
    # the piece (from the first one, for the pieces before it).
    lanes: dict[tuple[int, int], list[dict]] = {}
    for index, stretch in enumerate(stretches):
        if index in whole:
            continue
        if stretch["left"] == 0 or stretch["right"] == last_column:
            continue  # cut off by the side of the region: not a band of it
        before = [one for one in whole if one < index]
        middle = 0.5 * (stretch["left"] + stretch["right"])
        if before:
            anchor = before[-1]
            steps = int(round((middle - (stretches[anchor]["right"] - 0.5 * band)) / pitch))
            after = [one for one in whole if one > index]
            if after:
                room = (
                    stretches[after[0]]["left"] + 0.5 * band
                    - (stretches[anchor]["right"] - 0.5 * band)
                ) / pitch
                if steps >= int(round(room)):
                    continue  # in the lane of the next band
        else:
            anchor = whole[0]
            steps = int(round((middle - (stretches[anchor]["left"] + 0.5 * band)) / pitch))
        if steps == 0:
            continue  # in the lane of that band
        lanes.setdefault((anchor, steps), []).append(stretch)
    for pieces in lanes.values():
        left = min(piece["left"] for piece in pieces)
        right = max(piece["right"] for piece in pieces)
        if right - left + 1 >= SPECK_SPAN * band:
            counted.append((int(left), int(right), 1, False))
    counted.sort()
    return {"count": int(sum(held for _, _, held, _ in counted)), "bands": counted, "width": band}


def _row_count(gray: np.ndarray, box: tuple[int, int, int, int], light_on_dark: bool,
               *, drawn_by_hand: bool) -> dict[str, Any] | None:
    """The bands of the clearest band row of one region, or None when it shows none."""
    read = lad.read_region(gray, box, light_on_dark, drawn_by_hand=drawn_by_hand)
    signal, rows = read["signal"], read["rows"]
    if not rows or not signal.any():
        return None
    row = max(rows, key=lambda one: one["strength"])
    # A faint row is one row by construction: its line is taken as it is.
    line = _line_across(signal, row, rows, follow=not read["one_faint_row"])
    found = bands_along(line, grainy=bool(read["one_faint_row"]))
    if not found["count"]:
        return None
    return dict(found, row=(box[1] + int(row["top"]), box[1] + int(row["bottom"])),
                faint=bool(read["one_faint_row"]))


def _band_spans(found: dict[str, Any]) -> list[tuple[float, float]]:
    """(first column, last column) of every band of a counted row.

    A stretch that holds several bands is shared out evenly among them.
    """
    spans: list[tuple[float, float]] = []
    for left, right, held, _whole in found["bands"]:
        share = (right - left + 1) / held
        for part in range(held):
            spans.append((left + part * share, left + (part + 1) * share - 1))
    return spans


def _on_its_bands(own: dict[str, Any], other: dict[str, Any]) -> bool:
    """Whether the stretches of ``own`` lie on the bands of ``other``: the same lanes.

    A stretch lies on the bands whose middles it covers; a stretch that covers
    no middle lies on the band its own middle is on.  A stretch on no band, or
    two stretches on one band, and the two rows do not share their lanes.
    Bands made of narrow pieces are not asked: where they lie is not sure.
    """
    theirs = _band_spans(other)
    if not theirs:
        return False
    taken: set[int] = set()
    for left, right, _held, whole in own["bands"]:
        if not whole:
            continue
        on = [
            number for number, (first, last) in enumerate(theirs)
            if left <= 0.5 * (first + last) <= right
        ]
        if not on:
            middle = 0.5 * (left + right)
            on = [
                number for number, (first, last) in enumerate(theirs) if first <= middle <= last
            ][:1]
        if not on or taken.intersection(on):
            return False
        taken.update(on)
    return True


def lanes_in_region(
    pixels: np.ndarray,
    roi: tuple[float, float, float, float],
    *,
    light_on_dark: bool | None = None,
) -> dict[str, Any]:
    """Count the lanes of a region dragged round one row of bands.

    ``roi`` is (x, y, width, height) in pixels of ``pixels``.  Returns
    ``{"count", "own", "from"}``: ``count`` is 0 when nothing could be counted
    (the caller keeps the count it has), ``own`` is what the region shows by
    itself, and ``from`` says where the count was read: ``"region"``, or
    ``"row above"`` / ``"row below"`` when a clearer band row beside the
    region, with the same lanes, told them.
    """
    gray = lad._to_float_gray(pixels)
    img_h, img_w = gray.shape
    rx, ry, rw, rh = roi
    x1 = max(0, int(np.floor(rx)))
    y1 = max(0, int(np.floor(ry)))
    x2 = min(img_w, int(np.ceil(rx + rw)))
    y2 = min(img_h, int(np.ceil(ry + rh)))
    nothing = {"count": 0, "own": 0, "from": None}
    if x2 - x1 < 6 or y2 - y1 < 6:
        return nothing
    if light_on_dark is None:
        light_on_dark = whole_image.image_light_on_dark(pixels)
    own = _row_count(gray, (x1, y1, x2, y2), light_on_dark, drawn_by_hand=True)
    count = min(MOST_LANES, own["count"]) if own else 0
    result = {"count": count, "own": count, "from": "region" if count else None}

    # The band rows right above and below, in the same columns.
    reach = int(max(REACH_ROWS, round(REACH_HEIGHTS * (y2 - y1))))
    first, last = max(0, y1 - reach), min(img_h, y2 + reach)
    signal = lad._prepare_signal(gray[first:last, x1:x2], light_on_dark)
    if not signal.any():
        return result
    rows = lad.find_band_rows(signal)
    if not rows:
        return result

    def inside(row: dict) -> bool:
        return y1 <= first + 0.5 * (row["top"] + row["bottom"]) < y2

    strongest = max(row["strength"] for row in rows)
    # A row beside the region tells the lanes only where it is clearer than
    # what the region holds itself; the clearest such row that has the lanes
    # of the region is the one that tells them.
    own_strength = max((row["strength"] for row in rows if inside(row)), default=0.0)
    for row in sorted(rows, key=lambda one: -one["strength"]):
        top, bottom = first + int(row["top"]), first + int(row["bottom"])
        if row["strength"] < CLEAR_ROW_SHARE * strongest or row["strength"] <= own_strength:
            break
        if inside(row):
            continue
        # Read by itself, as a region drawn round it would be.
        pad = max(2, (bottom - top + 1) // 2)
        other = _row_count(
            gray, (x1, max(0, top - pad), x2, min(img_h, bottom + pad + 1)), light_on_dark,
            drawn_by_hand=True,
        )
        if other is None or other["faint"] or not 0 < other["count"] <= MOST_LANES:
            continue
        if own is not None and not _on_its_bands(own, other):
            continue
        return {
            "count": int(other["count"]), "own": count,
            "from": "row above" if bottom < y1 + 0.5 * (y2 - y1) else "row below",
        }
    return result


#: A band beside the lanes that were dragged is the next lane of their row
#: where its middle lies between these shares of a lane from the middle of
#: the lane before it.
NEXT_LANE = (0.6, 1.45)
#: ... and it is at least this share of a band wide: a speck is no lane.
LANE_WIDTH = 0.3
#: Rows that the region of a band row has to spare above and below it, as a
#: share of the height of the row, and at least.
ROW_ROOM = (0.35, 3)
#: Columns that it has to spare at each side.
SIDE_ROOM = 4.0


def runs_of_the_row(
    pixels: np.ndarray,
    rows: tuple[float, float],
    lanes: list[tuple[float, float]],
    *,
    light_on_dark: bool | None = None,
) -> dict[str, Any] | None:
    """The whole band row of which ``lanes`` are some: its rows, and its runs of lanes.

    ``rows`` is (first row, row after the last) of a region round the band
    row, ``lanes`` the (left, right) columns of the boxes placed on some of
    its lanes.  The bands of the row are read across the whole width of the
    image (``bands_along``), in the rows that the row itself gives (its own
    rows and ``ROW_ROOM`` above and below, read again until they stay).

    A run is a stretch of the row in which every lane shows its band: from
    the lanes given the row is followed to the left and to the right, lane by
    lane, for as long as the next band lies a lane further on (``NEXT_LANE``)
    and is no speck (``LANE_WIDTH``).  Lanes given that have an empty lane
    between them belong to two runs.

    Returns ``{"rows", "runs"}``: ``rows`` the (first row, row after the
    last) of the region of the row, and each run ``{"left", "right", "count",
    "given", "lane"}``: the columns of its region, how many lanes it has,
    which of the lanes given (by position, left to right) lie in it, and how
    wide a lane is.  None where the row could not be read, or the lanes
    given tell no lane width (one lane, and fewer than two bands in the row).
    """
    gray = lad._to_float_gray(pixels)
    img_h, img_w = gray.shape
    top = max(0, int(np.floor(rows[0])))
    bottom = min(img_h, int(np.ceil(rows[1])))
    lanes = sorted((float(left), float(right)) for left, right in lanes)
    if not lanes or bottom - top < 6:
        return None
    if light_on_dark is None:
        light_on_dark = whole_image.image_light_on_dark(pixels)
    found = None
    seen: list[tuple[int, int]] = []
    for _again in range(4):
        seen.append((top, bottom))
        found = _row_count(gray, (0, top, img_w, bottom), light_on_dark, drawn_by_hand=True)
        if found is None:
            return None
        first, last = found["row"]
        room = max(ROW_ROOM[1], int(round(ROW_ROOM[0] * (last - first + 1))))
        again = (max(0, first - room), min(img_h, last + 1 + room))
        if again in seen or again[1] - again[0] < 6:
            break
        top, bottom = again
    spans = sorted(_band_spans(found))
    middle_of = [0.5 * (first + last) for first, last in spans]
    box_middles = [0.5 * (left + right) for left, right in lanes]
    if len(lanes) >= 2:
        lane = float(np.median(np.diff(box_middles)))
    elif len(spans) >= 2:
        lane = float(np.median(np.diff(middle_of)))
    else:
        return None
    if lane < 4:
        return None
    band = float(found["width"]) or float(np.median([last - first + 1 for first, last in spans]))
    # Where each lane given has its band: the band that the row shows in its
    # box (the widest, where it shows several pieces), or the middle of the box.
    at: list[float] = []
    for (left, right), middle in zip(lanes, box_middles):
        held = [
            (last - first, 0.5 * (first + last)) for first, last in spans
            if left <= 0.5 * (first + last) <= right
        ]
        at.append(max(held)[1] if held else middle)

    def followed(start: float, step: int, until: float | None) -> list[float]:
        on: list[float] = []
        here = start
        order = range(len(spans)) if step > 0 else range(len(spans) - 1, -1, -1)
        for index in order:
            gap = step * (middle_of[index] - here)
            if gap < NEXT_LANE[0] * lane:
                continue    # before the start, or in the lane of the band before it
            if until is not None and step * (until - middle_of[index]) < NEXT_LANE[0] * lane:
                break       # the lane of the next lane given
            first, last = spans[index]
            if gap > NEXT_LANE[1] * lane or last - first + 1 < LANE_WIDTH * band:
                break
            here = middle_of[index]
            on.append(here)
        return on

    def runs_with(lane: float) -> list[dict[str, Any]]:
        groups: list[list[int]] = [[0]]
        for position in range(1, len(lanes)):
            # Lanes given that lie more than a lane apart: the row is followed
            # from one towards the other; where it does not get there, an
            # empty lane lies between them, and they are in two runs.
            between = followed(at[position - 1], +1, at[position])
            reached = (between[-1] if between else at[position - 1])
            if at[position] - reached > NEXT_LANE[1] * lane:
                groups.append([position])
            else:
                groups[-1].append(position)
        runs = []
        for group in groups:
            before = followed(at[group[0]], -1, None if group[0] == 0 else at[group[0] - 1])
            after = followed(
                at[group[-1]], +1, None if group[-1] == len(lanes) - 1 else at[group[-1] + 1])
            inside: list[float] = []
            for one, other in zip(group, group[1:]):
                inside += followed(at[one], +1, at[other])
            along = sorted(before + [at[position] for position in group] + inside + after)
            runs.append({"along": along, "given": list(group)})
        return runs

    # The lane width that two boxes give is a rough one: it is read again
    # from the lanes that were followed, until it stays.
    runs = runs_with(lane)
    for _again in range(4):
        steps = [step for run in runs for step in np.diff(run["along"])]
        if len(steps) < 2:
            break
        read = float(np.median(steps))
        if abs(read - lane) < 0.25 or read < 4:
            break
        lane = read
        runs = runs_with(lane)
    return {
        "rows": (int(top), int(bottom)),
        "runs": [
            {
                "left": max(0.0, float(np.floor(run["along"][0] - 0.5 * lane - SIDE_ROOM))),
                "right": min(float(img_w), float(np.ceil(run["along"][-1] + 0.5 * lane + SIDE_ROOM))),
                "count": len(run["along"]), "given": run["given"], "lane": lane,
            }
            for run in runs
        ],
    }
