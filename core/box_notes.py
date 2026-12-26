"""What the boxes of an image leave unsaid.

The boxes are measured as they stand.  Two things about them are worth a
line to the person looking at the result, and neither changes a number:

* **A band beside a row that has no box.**  One lane further than the first
  or last box of a row, or in a gap inside it as wide as a lane, something
  passes the same test the boxes themselves are judged by
  (``band_clarity.boxes_seen``).  With a typed lane count that is usually a
  ladder or an extra lane left out on purpose; with an estimated count it
  may be a faint band that was missed.

* **Two bands where one was boxed.**  Down the lane, inside the box or right
  beside it, a second band nearly as strong as the boxed one (a doublet, or
  a neighbouring band the row was not split from).  Which of the two is
  meant is the user's call: the note asks for a box drawn by hand.

* **A band wider than its box.**  Along the band, past the left or right
  edge of the box, the band goes on where there is room for it (no other box
  of the row right beside it): it ends there, or is still coming down where
  the room ends.  The box holds less than the band; the note names the lane,
  and the user may widen the box.  Detect Band widens its own boxes to an end
  of the band found by the same test (``box_fit.as_wide_as_the_band``), so
  the note is left for the boxes it does not touch and the bands whose end it
  does not see.

Qt-free.  Boxes are (x, y, width, height) in the pixels given, each row left
to right.
"""
from __future__ import annotations

import re
from typing import Any, Sequence

import numpy as np

from core import band_clarity

Box = tuple[float, float, float, float]

# A gap between two neighbouring boxes holds room for a lane from this many
# lane spacings on.
GAP_PITCHES = 1.7
# A second band counts when it is at least this share of the boxed one ...
SECOND_BAND_SHARE = 0.6
# ... the profile falls between the two to below this share of the weaker ...
VALLEY_SHARE = 0.7
# ... and it stands this many noise levels (of a line's mean) above the floor.
SECOND_BAND_NOISE = 6.0
# A band is wider than its box when it still stands at this share of its top ...
WIDER_SHARE = 0.25
# ... this many columns past an edge of the box.
WIDER_PX = 2
# Past the edge the band ends where the line across it has fallen to this share
# of its top: the foot of a band for Detect Band (``lane_auto_detect._BAND_FOOT``) ...
BAND_FOOT = 0.12
# ... or at its lowest point before the line turns up again: by this many times
# the noise of a column, and by more than ``TURN_OF_LOWEST`` of that lowest
# point plus ``TURN_OF_TOP`` of the top (as Detect Band ends a band at a clear
# rise, ``lane_auto_detect._band_end``).
TURN_NOISE = 5.0
TURN_OF_LOWEST = 0.25
TURN_OF_TOP = 0.04
# The membrane of a column is read where the baseline of the box ends, and
# smoothed over this many columns: it changes slowly across a lane, and a
# single column of it is as noisy as the line itself.
MEMBRANE_COLUMNS = 5
# The membrane on one side of a box is lighter than that under the box when
# it lies above it by more than this many times the noise of that
# comparison.  (The rows where a baseline ends are those where the lane
# profile of the box is lowest, so on a level membrane the columns beside
# the box read higher than the box by some 0.4 of that noise, on made-up
# blots: at four times the noise about one such side in 16,000 is taken for
# a lighter one, at three times one in 400.)
MEMBRANE_CLEAR = 4.0
# How an end of a baseline is named when the band is cut off at the edge of
# its box (``measure.ANCHOR_SHOULDER``): the membrane is not read there.
CUT_AT_THE_BOX = "box edge"
_ENDS_NAMED = re.compile(r"^lane profile: (.+) above, (.+?) below(?:, between the lows of the lane curve)?(?:, along the tail)?$")
# How far beside the box the lane is looked at, in box heights.
BESIDE_HEIGHTS = 1.0


def _overlaps(a: Box, b: Box, slack: float = 1.0) -> bool:
    """Whether two boxes share more than a pixel's edge (boxes side by side touch)."""
    return (
        a[0] + slack < b[0] + b[2] and b[0] + slack < a[0] + a[2]
        and a[1] + slack < b[1] + b[3] and b[1] + slack < a[1] + a[3]
    )


def _pitch(row: Sequence[Box]) -> float | None:
    centres = [box[0] + box[2] / 2.0 for box in row]
    steps = [b - a for a, b in zip(centres, centres[1:]) if b - a > 0]
    return float(np.median(steps)) if steps else None


def _places_without_a_box(row: Sequence[Box], width: float) -> list[tuple[str, Box]]:
    """Where a lane would fit beside or inside a row: (side, box) pairs.

    A place is as wide as the box it lies beside, and never reaches into
    that box: the boxes of a row may differ in width (two bands that run
    into each other meet at the lowest point between them), and a box wider
    than the lane spacing would otherwise cover part of the place beside it.
    """
    pitch = _pitch(row)
    if pitch is None:
        return []
    places: list[tuple[str, Box]] = []
    first, last = row[0], row[-1]
    left = (first[0] - pitch, first[1], min(first[2], pitch), first[3])
    if left[0] >= 0:
        places.append(("left", left))
    right = (max(last[0] + pitch, last[0] + last[2]), last[1], last[2], last[3])
    if right[0] + right[2] <= width:
        places.append(("right", right))
    for a, b in zip(row, row[1:]):
        gap = (b[0] + b[2] / 2.0) - (a[0] + a[2] / 2.0)
        if gap >= GAP_PITCHES * pitch:
            places.append(("gap", (max(a[0] + pitch, a[0] + a[2]), a[1], a[2], a[3])))
    return places


def unboxed_bands(
    pixels: np.ndarray,
    rows: Sequence[Sequence[Box]],
    *,
    light_on_dark: bool = True,
    noise: float | None = None,
) -> list[dict[str, Any]]:
    """Places beside the boxes of a row where a band is seen but nothing is boxed.

    Returns ``{"row": n, "side": "left" | "right" | "gap"}`` entries (rows
    counted from 1, one entry per row and side).
    """
    image = band_clarity.to_gray(pixels)
    height, width = image.shape
    boxes = [tuple(float(v) for v in box) for row in rows for box in row]
    if not boxes:
        return []
    if noise is None:
        noise = band_clarity.pixel_noise(image)
    if noise <= 0:
        return []
    # The boxes are read once; each place is then judged beside them by the
    # rule of band_clarity.boxes_seen.
    readings = [
        band_clarity._box_reading(
            image, box, [other for other in boxes if other is not box],
            light_on_dark=light_on_dark, noise=noise,
        )
        for box in boxes
    ]
    strongest = max((reading[0] for reading in readings if reading is not None), default=0.0)
    found: list[dict[str, Any]] = []
    for number, row in enumerate(rows, start=1):
        row = [tuple(float(v) for v in box) for box in row]
        for side, place in _places_without_a_box(row, float(width)):
            if place[1] < 0 or place[1] + place[3] > height:
                continue
            if any(_overlaps(place, box) for box in boxes):
                continue
            reading = band_clarity._box_reading(
                image, place, boxes, light_on_dark=light_on_dark, noise=noise,
            )
            if reading is None:
                continue
            contrast, significance = reading
            top = max(strongest, contrast)
            seen = contrast >= band_clarity.SEEN_CONTRAST or (
                significance >= band_clarity.FAINT_SIGNIFICANCE
                and contrast >= band_clarity.FAINT_SHARE * top
            )
            entry = {"row": number, "side": side}
            if seen and entry not in found:
                found.append(entry)
    return found


def _lane_profile(
    image: np.ndarray, box: Box, others: Sequence[Box], light_on_dark: bool,
) -> tuple[np.ndarray, int, int, int] | None:
    """Mean of each line of the lane round a box: (profile, box top, box bottom, columns)."""
    height, width = image.shape
    x, y, box_w, box_h = (int(round(v)) for v in box)
    inset = max(0, int(round(box_w * 0.15)))
    x0, x1 = max(0, x + inset), min(width, x + box_w - inset)
    if x1 - x0 < 2 or box_h < 3:
        return None
    reach = max(2, int(round(box_h * BESIDE_HEIGHTS)))
    top, bottom = max(0, y - reach), min(height, y + box_h + reach)
    # Another box in the same columns is a band that has its own box: stop there.
    for other in others:
        ox, oy, ow, oh = other
        if ox < x + box_w and x < ox + ow:
            if oy + oh <= y:
                top = max(top, int(round(oy + oh)))
            elif oy >= y + box_h:
                bottom = min(bottom, int(round(oy)))
    profile = image[top:bottom, x0:x1].astype(np.float64).mean(axis=1)
    if not light_on_dark:
        profile = -profile
    return profile, y - top, y + box_h - top, x1 - x0


def second_bands(
    pixels: np.ndarray,
    rows: Sequence[Sequence[Box]],
    *,
    light_on_dark: bool = True,
    noise: float | None = None,
) -> list[list[bool]]:
    """For each box, whether a second band of similar strength lies in or beside it.

    Same shape as ``rows``.
    """
    image = band_clarity.to_gray(pixels)
    boxes = [tuple(float(v) for v in box) for row in rows for box in row]
    if noise is None and boxes:
        noise = band_clarity.pixel_noise(image)
    out: list[list[bool]] = []
    for row in rows:
        flags: list[bool] = []
        for box in row:
            box = tuple(float(v) for v in box)
            others = [other for other in boxes if other != box]
            flags.append(_has_second_band(image, box, others, light_on_dark, float(noise or 0.0)))
        out.append(flags)
    return out


def _has_second_band(
    image: np.ndarray, box: Box, others: Sequence[Box], light_on_dark: bool, noise: float,
) -> bool:
    reading = _lane_profile(image, box, others, light_on_dark)
    if reading is None:
        return False
    profile, box_top, box_bottom, columns = reading
    if profile.size < 7:
        return False
    # Smooth over three lines: single-line grain is not a band.
    smooth = np.convolve(profile, np.ones(3) / 3.0, mode="same")
    smooth[0], smooth[-1] = profile[0], profile[-1]
    floor = float(np.percentile(smooth, 10))
    above = smooth - floor
    inside = above[max(0, box_top):max(box_top + 1, box_bottom)]
    if inside.size == 0:
        return False
    main = max(0, box_top) + int(np.argmax(inside))
    main_height = float(above[main])
    line_noise = noise / np.sqrt(max(1, columns))
    if main_height <= 0 or main_height < SECOND_BAND_NOISE * line_noise:
        return False
    peaks = [
        index for index in range(1, above.size - 1)
        if above[index] >= above[index - 1] and above[index] > above[index + 1]
    ]
    for peak in peaks:
        if abs(peak - main) < 3:
            continue
        height = float(above[peak])
        if height < SECOND_BAND_SHARE * main_height or height < SECOND_BAND_NOISE * line_noise:
            continue
        low, high = sorted((peak, main))
        valley = float(above[low:high + 1].min())
        if valley <= VALLEY_SHARE * min(height, main_height):
            return True
    return False


def line_across(
    image: np.ndarray,
    box: Box,
    *,
    light_on_dark: bool = True,
    baseline: Sequence[Any] | None = None,
    noise: float | None = None,
    room: Sequence[float] | None = None,
) -> tuple[np.ndarray, int, int, int, float | None] | None:
    """The line across the band of a box, the band pointing up.

    The mean of the rows of the box, column by column over the whole width
    of ``image`` (one channel): ``(line, first column of the box, the column
    after its last, how many rows, floor)``.  None for a box with no row or
    fewer than three columns on the image.

    ``baseline`` is what the box is measured with: the mean baseline per
    pixel in image values (``measure.profile_background`` "level"), the
    first and last row of the baseline on the image, or None for the rows,
    and, where it is known, how its two ends were found (the "kinds" of
    ``measure.profile_background``).  The rows of the line are then those of
    the box that are counted (between the two ends of the baseline), and
    ``floor`` is that baseline on the line.  What stands above it in a
    column of the box, times the rows, is what the column adds to the net
    volume of the box.  Without a baseline (or a level of None) the rows are
    those of the box and ``floor`` is None: not known.

    Beside the box the membrane need not lie where it lies under the box: a
    background that gets lighter to one side, or a light stripe, stands
    above the baseline of the box with no band on it.  So where the rows of
    the baseline and the pixel ``noise`` of the image are given (a noise
    above zero), the membrane on either side of the box
    (``_membrane_at_the_ends``) is compared with that under the box, over
    the columns that are looked at on that side: as far as there is
    ``room`` (the columns free to the left and to the right of the box, as
    far as the next box), and no further than half the width of the box,
    which is also what is taken without ``room``.  On a side where it
    clearly lies higher (by more than ``MEMBRANE_CLEAR`` times the noise of
    that comparison) the line is read over the membrane from the last
    column of the box outwards: each of the columns beside the box over the
    higher of the two, the baseline of the box and the membrane of the
    column itself (taken over the columns within two of it on that side,
    ``MEMBRANE_COLUMNS`` at most), and the last column of the box in the
    same way over the membrane of the last ``MEMBRANE_COLUMNS`` columns of
    the box.  That column is what the columns beside the box are compared
    with (does the band still stand at the side, has the line come down
    from there), and two columns are compared over one membrane only.  On a
    side where the membrane lies lower than under the box, or no higher than
    the noise takes it, on a side with fewer than ``2 * WIDER_PX`` columns
    to look at (nothing is asked about such a side), and in the other
    columns of the box the line is left as it is; without ``noise`` all of
    it is.

    The line read over the membrane is asked as a second opinion only
    (``box_fit.as_wide_as_the_band``, ``bands_wider``): a band goes on past
    a side where it does so on the line over the baseline of the box, which
    is what a wider box would count, and on this one as well.
    """
    height, width = image.shape[:2]
    x, y, w, h = (float(value) for value in box)
    y0, y1 = max(0, int(round(y))), min(height, int(round(y + h)))
    x0, x1 = max(0, int(round(x))), min(width, int(round(x + w)))
    level = None
    ends = None
    if baseline is not None and baseline[0] is not None:
        level = float(baseline[0])
        if baseline[1] is not None:
            first, last = (int(row) for row in baseline[1])
            ends = (first, last)
            if min(y1, last + 1) - max(y0, first) >= 1:
                y0, y1 = max(y0, first), min(y1, last + 1)
    if y1 - y0 < 1 or x1 - x0 < 3:
        return None
    line = image[y0:y1].astype(np.float64).mean(axis=0)
    if not light_on_dark:
        line = -line
        level = None if level is None else -level
    if ends is not None and noise is not None and float(noise) > 0.0:
        kinds = baseline[2] if len(baseline) > 2 else None
        membrane, share = _membrane_at_the_ends(image, ends, (y0, y1), kinds)
        if membrane is not None:
            # How far the membrane of each column lies above that under the box.
            lighter = membrane - float(membrane[x0:x1].mean())
            if not light_on_dark:
                lighter = -lighter
            # Looked at as far as the next box, or half a box width.
            left, right = (w, w) if room is None else (float(columns) for columns in room)
            for beside, edge, within in (
                (
                    slice(max(0, x0 - int(min(max(0.0, left), w / 2.0))), x0),
                    x0, slice(x0, min(x1, x0 + MEMBRANE_COLUMNS)),
                ),
                (
                    slice(x1, min(width, x1 + int(min(max(0.0, right), w / 2.0)))),
                    x1 - 1, slice(max(x0, x1 - MEMBRANE_COLUMNS), x1),
                ),
            ):
                count = beside.stop - beside.start
                if count < 2 * WIDER_PX:
                    continue
                clear = MEMBRANE_CLEAR * float(noise) * np.sqrt(
                    share * (1.0 / count + 1.0 / (x1 - x0))
                )
                if float(lighter[beside].mean()) > clear:
                    line[beside] -= np.maximum(_over_columns(lighter[beside]), 0.0)
                    line[edge] -= max(float(lighter[within].mean()), 0.0)
    return line, x0, x1, y1 - y0, level


def _over_columns(values: np.ndarray) -> np.ndarray:
    """Each of ``values`` with those within ``MEMBRANE_COLUMNS // 2`` columns of it, their mean.

    Only the columns given are taken: at either end the mean is over fewer
    of them.
    """
    half = MEMBRANE_COLUMNS // 2
    total = np.concatenate(([0.0], np.cumsum(np.asarray(values, dtype=np.float64))))
    at = np.arange(len(values))
    first, after = np.maximum(at - half, 0), np.minimum(at + half + 1, len(values))
    return (total[after] - total[first]) / (after - first)


def _membrane_at_the_ends(
    image: np.ndarray,
    ends: tuple[int, int],
    counted: tuple[int, int],
    kinds: Sequence[str] | None,
) -> tuple[np.ndarray | None, float]:
    """The baseline of every column of ``image`` by itself, under the rows counted.

    A box is measured over a straight line between the two ends of its
    baseline (``measure.profile_background``): the lane profile there,
    smoothed over three rows.  The same line drawn for one column alone,
    between the same two rows, is the membrane of that column; its mean over
    the rows ``counted`` (first row, the row after the last) is returned for
    every column, with the share of the variance of one pixel that is in it.
    Where the band is cut off at an edge of its box (``kinds``:
    ``CUT_AT_THE_BOX``) the baseline is level at the height of its other
    end, and so is this one.  ``(None, 0)`` where both ends are cut off: no
    membrane is read then.
    """
    height = image.shape[0]
    first, last = ends
    cut = (
        [kind == CUT_AT_THE_BOX for kind in kinds]
        if kinds is not None and len(kinds) == 2 else [False, False]
    )
    if all(cut):
        return None, 0.0
    if cut[0]:
        weights = (0.0, 1.0)
    elif cut[1]:
        weights = (1.0, 0.0)
    elif last > first:
        below = ((counted[0] + counted[1] - 1) / 2.0 - first) / float(last - first)
        below = min(1.0, max(0.0, below))
        weights = (1.0 - below, below)
    else:
        weights = (0.5, 0.5)
    level = np.zeros(image.shape[1], dtype=np.float64)
    for row, weight in zip((first, last), weights):
        if not weight:
            continue
        row = min(height - 1, max(0, int(row)))
        above, under = max(0, row - 1), min(height - 1, row + 1)
        level += weight * (
            image[above].astype(np.float64) + 2.0 * image[row].astype(np.float64)
            + image[under].astype(np.float64)
        ) / 4.0
    # Three rows weighted 1-2-1 hold 6/16 of the variance of one pixel.
    return level, (weights[0] ** 2 + weights[1] ** 2) * 6.0 / 16.0


def ends_named(source: Any) -> tuple[str, str] | None:
    """How the two ends of a baseline were found, from the text that says so.

    ``source`` is the "Background from" of a box measured over the lane
    profile (``measure.PROFILE_SOURCE``: "lane profile: valley above, box
    edge below", with ``measure.ALONG_THE_TAIL`` after it for a box on the
    tail of a stronger band); None for any other text.
    """
    found = _ENDS_NAMED.match(str(source or ""))
    return None if found is None else (found.group(1), found.group(2))


def goes_on_past(
    line: np.ndarray,
    columns: Sequence[int],
    top_value: float,
    line_noise: float,
    floor: float | None = None,
    edge_value: float | None = None,
    *,
    from_the_side: bool = False,
) -> tuple[int, int | None]:
    """How far the band of a box goes on past one of its sides: ``(stands, ends)``.

    ``line`` is the line across the band (``line_across``), ``columns`` those
    beside the box from its side outwards, as far as there is room,
    ``top_value`` the top of the line inside the box, ``edge_value`` the line
    in the last column of the box on that side.  ``floor`` is the level of
    the membrane on the line: the baseline the box is measured with or,
    where that is not known, the lowest the line falls to within
    ``columns`` (which the edge of the membrane, or anything else lighter
    than the membrane, pulls down).

    ``stands`` is in how many columns the band still stands: the line at
    ``WIDER_SHARE`` of the top above the floor, before it first falls below
    that share.  Where the line clearly turns up again on the way
    (``TURN_NOISE``, ``TURN_OF_LOWEST``, ``TURN_OF_TOP``) another band begins
    there, and this one stands as far as the lowest point before it: where
    the line has come down to that point from the side of the box as clearly
    (``TURN_NOISE`` times the noise of a column).  A side that lies as low
    as the lowest point between the two bands, within the noise, is at the
    end of its band already, and which column is the lowest is then a matter
    of the noise.

    ``ends`` is how many columns from the side the band ends: on down its
    flank from there, for as long as the line keeps falling and has not
    reached ``BAND_FOOT`` of the top, or at that lowest point.  None when
    the band stands to the last of ``columns``: a smear, or the band of a
    neighbour, with no end to be seen in the room there is.

    ``(0, None)`` when the band stands in fewer than ``WIDER_PX`` columns
    (the box holds it), with fewer than ``2 * WIDER_PX`` columns (no room to
    tell the band from what lies beside it), for a top less than
    ``SECOND_BAND_NOISE`` times ``line_noise`` above the floor, and for a
    side that lies in the low between two bands already.

    ``from_the_side`` counts the last column of the box with those past it
    where the band stands in that column too: a side that lies on the flank
    of its band, with one column of the flank past it, is then a band going
    on.  Detect Band asks so for its own boxes (``box_fit.as_wide_as_the_band``);
    the note counts the columns past the side only.
    """
    if len(columns) < 2 * WIDER_PX:
        return 0, None
    values = np.array([line[column] for column in columns], dtype=np.float64)
    if floor is None:
        floor = float(values.min())
    top = float(top_value) - float(floor)
    if top <= 0 or top < SECOND_BAND_NOISE * line_noise:
        return 0, None
    values = values - float(floor)
    lowest = float("inf") if edge_value is None else float(edge_value) - float(floor)
    lowest_at = -1
    stands, turned = 0, False
    for position, value in enumerate(values):
        if value < WIDER_SHARE * top:
            break
        if value - lowest > max(
            TURN_NOISE * line_noise, TURN_OF_LOWEST * max(lowest, 0.0) + TURN_OF_TOP * top,
        ):
            stands, turned = lowest_at + 1, True
            break
        if value < lowest:
            lowest, lowest_at = float(value), position
        stands = position + 1
    least = WIDER_PX
    if from_the_side and edge_value is not None and float(edge_value) - float(floor) >= WIDER_SHARE * top:
        least -= 1
    if stands < max(1, least):
        return 0, None
    if turned:
        beside = float(values[0]) if edge_value is None else float(edge_value) - float(floor)
        if beside - lowest <= TURN_NOISE * line_noise:
            return 0, None      # the side lies in the low between the two bands already
        return stands, stands
    if stands == len(values):
        return stands, None
    ends = stands
    while ends < len(values) and BAND_FOOT * top <= values[ends] < values[ends - 1]:
        ends += 1
    return stands, ends


def bands_wider(
    pixels: np.ndarray,
    rows: Sequence[Sequence[Box]],
    *,
    light_on_dark: bool = True,
    noise: float | None = None,
    baselines: Sequence[Sequence[Any]] | None = None,
) -> list[list[tuple[int, int]]]:
    """For each box, how many columns its band goes on past the left and right edge.

    Same shape as ``rows``; ``(0, 0)`` for a box that holds its band from side
    to side.  The band is followed on the line across it (``line_across``),
    from each edge outwards, for as long as it stands ``WIDER_SHARE`` of its
    top above the membrane, and counts where it ends in the room looked at
    (``goes_on_past``): never further than the next box of the row, nor than
    half a box width.  Fewer than ``WIDER_PX`` columns do not count, nor does
    a side with fewer than ``2 * WIDER_PX`` columns of room.

    A band with no end in that room counts where it is still coming down
    there: where its first columns stand ``WIDER_SHARE`` of the way from the
    lowest place of the room up to the top.  What stays level to the end of
    the room is not named: it may be a smear or the band of a neighbour
    without a box as well as this band going on.

    ``baselines`` (same shape as ``rows``; an entry, or all of it, may be
    None) is what each box is measured with: ``(level, (first row, last
    row))`` and, where it is known, how the two ends were found, as for
    ``line_across``.  The membrane is then at the baseline of the box, so
    that what stands above it beside the box is what a wider box would
    count.  On a side where the membrane beside the box is clearly lighter
    than under it, the band has to go on over the membrane of each column
    as well (``line_across``), and the box is named by the lesser of the two
    answers: membrane that is lighter than under the box is not a band
    going on.  Without it the membrane on a side is taken to be the lowest
    the line falls to within the columns looked at.
    """
    image = band_clarity.to_gray(pixels)
    if noise is None:
        noise = band_clarity.pixel_noise(image) if any(len(row) for row in rows) else 0.0
    width = image.shape[1]
    out: list[list[tuple[int, int]]] = []
    for number, row in enumerate(rows):
        boxes = [tuple(float(v) for v in box) for box in row]
        found: list[tuple[int, int]] = []
        for index, (x, y, w, h) in enumerate(boxes):
            baseline = None if baselines is None or baselines[number] is None else baselines[number][index]
            others = [b for position, b in enumerate(boxes) if position != index]
            room_left = min([x - (b[0] + b[2]) for b in others if b[0] < x], default=w)
            room_right = min([b[0] - (x + w) for b in others if b[0] > x], default=w)
            across = line_across(image, boxes[index], light_on_dark=light_on_dark, baseline=baseline)
            if across is None:
                found.append((0, 0))
                continue
            line, x0, x1, count, floor = across
            # The same line, read over the membrane where that lies higher beside the box.
            own = line_across(
                image, boxes[index], light_on_dark=light_on_dark, baseline=baseline, noise=noise,
                room=(room_left, room_right),
            )[0]
            top_value = float(line[x0:x1].max())
            line_noise = float(noise) / np.sqrt(count)
            sides = []
            for step, start, room, edge in ((-1, x0 - 1, room_left, x0), (1, x1, room_right, x1 - 1)):
                # Looked at as far as the next box, or half a box width.
                reach = int(min(max(0.0, room), w / 2.0))
                columns = [start + step * n for n in range(reach) if 0 <= start + step * n < width]
                wider = []
                for read in (line, own):
                    stands, ends = goes_on_past(
                        read, columns, top_value, line_noise, floor, float(read[edge]),
                    )
                    if stands and ends is None and floor is not None:
                        # No end in the room: is the band still coming down there?  Told
                        # from the lowest place of the room, as without a baseline.
                        stands, ends = goes_on_past(
                            read, columns, top_value, line_noise, None, float(read[edge]),
                        )
                    wider.append(stands if ends is not None else 0)
                    if not wider[-1]:
                        break
                # Named where the band goes on over the baseline of the box and
                # over the membrane beside it: by the lesser of the two.
                sides.append(min(wider))
            found.append((sides[0], sides[1]))
        out.append(found)
    return out
