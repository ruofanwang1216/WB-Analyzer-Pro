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


def _row_at(gray: np.ndarray, box: tuple[int, int, int, int], light_on_dark: bool,
            at: float) -> dict[str, Any] | None:
    """The bands of the band row of one region that lies at image row ``at``, or None.

    As ``_row_count``, for the band row that holds that row of the image (the
    nearest one where none does) and not for the clearest.
    """
    read = lad.read_region(gray, box, light_on_dark, drawn_by_hand=True)
    signal, rows = read["signal"], read["rows"]
    if not rows or not signal.any():
        return None
    here = at - box[1]
    row = min(rows, key=lambda one: (
        max(0.0, one["top"] - here, here - one["bottom"]), -one["strength"],
    ))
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


#: Two bands of a band row lie in neighbouring lanes where their middles are
#: between these shares of a lane apart.  Nearer, the second is a piece of the
#: first; further, an empty lane lies between them and the run ends.
NEXT_LANE = (0.5, 1.45)
#: A stretch narrower than this share of a band is a speck and no lane.
LANE_WIDTH = 0.3
#: Rows that the region of a band row has to spare above and below it, as a
#: share of the height of the row, and at least.
ROW_ROOM = (0.35, 3)
#: Columns that the region of a run of lanes has to spare at each side.
SIDE_ROOM = 4.0
#: Rows that it has to spare beyond the low above and the low below its bands.
LOW_ROOM = 2


def _from_low_to_low(
    gray: np.ndarray, columns: tuple[int, int], rows: tuple[int, int], light_on_dark: bool,
) -> tuple[int, int]:
    """The rows from the low above a band row to the low below it.

    The line down the image over ``columns`` (the mean of each row, smoothed
    over three rows) is followed from its highest row within ``rows``, the
    first and last row of the band row, upwards and downwards to where it
    stops falling, no further than three times the height of the row.
    Returns (row of the low above, row of the low below).
    """
    first, last = rows
    reach = 3 * (last - first + 1)
    top, bottom = max(0, first - reach), min(gray.shape[0], last + 1 + reach)
    line = gray[top:bottom, columns[0]:max(columns[0] + 1, columns[1])].mean(axis=1)
    if not light_on_dark:
        line = -line
    padded = np.pad(line, 1, mode="edge")
    line = 0.25 * padded[:-2] + 0.5 * padded[1:-1] + 0.25 * padded[2:]
    peak = (first - top) + int(np.argmax(line[first - top:last + 1 - top]))
    above = peak
    while above > 0 and line[above - 1] < line[above]:
        above -= 1
    below = peak
    while below < len(line) - 1 and line[below + 1] < line[below]:
        below += 1
    return top + above, top + below


def runs_of_the_row(
    pixels: np.ndarray,
    rows: tuple[float, float],
    columns: tuple[float, float],
    *,
    at: float | None = None,
    lane: float = 0.0,
    light_on_dark: bool | None = None,
) -> dict[str, Any] | None:
    """The whole band row that a region lies on: its rows, and its runs of lanes.

    ``rows`` is (first row, row after the last) of a region round the band
    row, ``columns`` the (first, last) columns of that region, and ``at``
    the row of the image that the band row lies at (the middle of ``rows``
    when it is not given): where the rows hold more than one band row, the
    one at that row is read.  The bands of
    the row are read across the whole width of the image (``bands_along``),
    in the rows that the row itself gives (its own rows and ``ROW_ROOM``
    above and below, read again until they stay): nothing of what is
    returned goes by where the region begins and ends, only by which bands
    of the row it holds.

    A run is a stretch of the row in which every lane shows its band: the
    middle of each band lies a lane from the middle of the one before it
    (``NEXT_LANE``).  The width of a lane is the usual distance between
    neighbouring bands of the row; ``lane`` is used where the row shows too
    few bands to tell it.  Specks (``LANE_WIDTH``) are no lanes.

    Returns ``{"row", "lane", "runs"}``: ``row`` the (first, last) row of the
    band row, ``lane`` the width of a lane, and for each run that has a band
    in ``columns`` ``{"left", "right", "top", "bottom", "count", "inside",
    "middles"}``: the region of the run (its columns with ``SIDE_ROOM`` to
    spare, and the rows from the low above its bands to the low below them,
    ``_from_low_to_low``, with ``LOW_ROOM`` to spare), how many lanes it has,
    how many of them have their middle in ``columns``, and the middle column
    of the band of each lane, left to right (the bands the run was read by:
    boxes placed on the run belong on these).  None where the row could not
    be read or shows no band in ``columns``.
    """
    gray = lad._to_float_gray(pixels)
    img_h, img_w = gray.shape
    top = max(0, int(np.floor(rows[0])))
    bottom = min(img_h, int(np.ceil(rows[1])))
    if bottom - top < 6:
        return None
    if light_on_dark is None:
        light_on_dark = whole_image.image_light_on_dark(pixels)
    if at is None:
        at = 0.5 * (top + bottom)
    found = None
    seen: list[tuple[int, int]] = []
    for _again in range(4):
        seen.append((top, bottom))
        found = _row_at(gray, (0, top, img_w, bottom), light_on_dark, at)
        if found is None:
            return None
        first, last = found["row"]
        at = 0.5 * (first + last)
        room = max(ROW_ROOM[1], int(round(ROW_ROOM[0] * (last - first + 1))))
        again = (max(0, first - room), min(img_h, last + 1 + room))
        if again in seen or again[1] - again[0] < 6:
            break
        top, bottom = again
    spans = sorted(_band_spans(found))
    band = float(found["width"]) or float(np.median([last - first + 1 for first, last in spans]))
    spans = [(first, last) for first, last in spans if last - first + 1 >= LANE_WIDTH * band]
    if not spans:
        return None
    middles = [0.5 * (first + last) for first, last in spans]
    # The width of a lane: the usual step from one band to the next, the
    # steps over an empty lane and those within one lane left out.
    steps = np.diff(middles)
    if len(steps) >= 2:
        usual = float(np.median(steps))
        for _again in range(4):
            near = [step for step in steps if NEXT_LANE[0] * usual <= step <= NEXT_LANE[1] * usual]
            if not near or abs(float(np.median(near)) - usual) < 0.25:
                break
            usual = float(np.median(near))
        lane = usual
    elif len(steps) == 1 and (lane <= 0 or NEXT_LANE[0] * lane <= steps[0] <= NEXT_LANE[1] * lane):
        lane = float(steps[0])
    if lane < 4:
        return None
    runs: list[list[float]] = []
    for middle in middles:
        if runs and middle - runs[-1][-1] < NEXT_LANE[0] * lane:
            continue        # a piece of the band before it
        if runs and middle - runs[-1][-1] <= NEXT_LANE[1] * lane:
            runs[-1].append(middle)
        else:
            runs.append([middle])
    first, last = found["row"]
    held = []
    for run in runs:
        inside = sum(1 for middle in run if columns[0] <= middle <= columns[1])
        if not inside:
            continue
        left = max(0.0, float(np.floor(run[0] - 0.5 * lane - SIDE_ROOM)))
        right = min(float(img_w), float(np.ceil(run[-1] + 0.5 * lane + SIDE_ROOM)))
        above, below = _from_low_to_low(
            gray, (int(left), int(right)), (int(first), int(last)), light_on_dark,
        )
        held.append({
            "left": left, "right": right,
            "top": float(max(0, above - LOW_ROOM)),
            "bottom": float(min(img_h, below + 1 + LOW_ROOM)),
            "count": len(run), "inside": inside,
            "middles": [float(middle) for middle in run],
        })
    if not held:
        return None
    return {"row": (int(first), int(last)), "lane": lane, "runs": held}
