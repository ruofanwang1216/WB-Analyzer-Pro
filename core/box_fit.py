"""Boxes that hold their bands: how tall Detect Band makes the boxes of a row.

A box is measured over its own rows only (``measure.profile_background``), so
a box that ends on the flank of its band reads the band low by the part
outside.  After Detect Band has placed the boxes of a row, they are therefore
made as tall as it takes for a box to hold ``TARGET_SHARE`` of its band: of
what stands above the baseline on the lane profile, between the two ends of
the baseline.

The boxes of a row keep one height and stay on the rows they share: every box
of the row gets the same number of rows added above and the same number
below.  That number is what the lanes of the row need, taken as their median,
so that one odd lane (a smear, a speck) does not set the height of all.

A box is never made to run into what is not its band:

- not past a valley of the lane profile of any lane of the row that counts
  (another band may begin there);
- not into another box, and not off the image;
- a row with a box that was ended between two bands is left as it is.

Lanes without a band that is seen, and lanes whose band stands on the tail of
a stronger band, do not count for the height (their profile says nothing
about how tall the band is), but their boxes are resized with the row.

Then neighbouring boxes meet where their bands meet
(``meet_in_the_valley``).  Detect Band gives the boxes of a row one width,
and where two bands run into each other no boxes of one width hold both of
them from side to side: the side two boxes share then lies a few columns
off the lowest point between the two bands, and the end of one band is in the
box of the other.  That side is put at the lowest point between the two
bands, and the two boxes are as wide as their bands.  The tops and bottoms
stay as they were fitted.

A side with room beside it goes out to the end of its band
(``as_wide_as_the_band``).  Boxes of one width cannot hold the bands of a
row from end to end where the bands differ in length, so the faint end of a
band can lie outside its box although nothing but membrane lies beyond it:
what the note "Band wider than its box" names.  Such a side is moved down
the flank of the band to its foot, never nearer another box than half the
gap between the two.  The membrane is taken at the baseline the box is
measured with, so a side is moved only for what a wider box would count.

Then a box is taken off the flank of a stronger band (``off_the_flank``).  A
box whose first or last row is its strongest is measured as a band that leans
on a stronger one, with a level baseline from its other end; one row up or
down the same band is measured from valley to valley, and the two readings
can differ several times over.  Where a valley lies inside such a box, with a
band that stands out beyond it, the box begins at that valley.

Last, a box ends where counting ends (``end_where_counting_ends``).  Rows of a
box beyond an end of its baseline are not counted, so a box that reaches past
that end shows more than was measured.  Such a box is cut back to the end of
its baseline, box by box, and only where every value stays what it was.
"""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from core import band_clarity
from core.box_notes import WIDER_SHARE, goes_on_past, line_across
from core.measure import (
    ANCHOR_SHOULDER, ANCHOR_VALLEY, ON_THE_CURVE, STEP_GRAIN, lane_curve, lane_profile,
    profile_background, profile_grain, set_baseline_reach,
)

#: The share of its band that a box of Detect Band holds, where nothing is in the way.
TARGET_SHARE = 0.80
#: How often the boxes are measured again after they were made taller (the
#: baseline of a taller box can end a little further out).
ROUNDS = 3

#: A box is never cut back to fewer rows than this.
FEWEST_ROWS = 3
#: A band beyond a valley inside a box stands out when its top is this many
#: times the noise of a row of the box above its baseline.
STANDS_OUT = 5.0
#: Values are the same when they differ by less than this share (rounding).
SAME_VALUE = 1e-9
#: Two neighbouring bands of a row run into each other when the line across
#: them stays above this share of the lower of their tops: the quarter of
#: its top above which Detect Band takes a line to lie in a band
#: (``lane_auto_detect._row_extent``), so that neither band ends between them.
RUN_TOGETHER = 0.25
#: The dip between two such bands is one when both tops stand this many times
#: the noise of a column of the boxes above its lowest point.
DIP_NOISE = 5.0
#: Boxes meet in the valley when no more than this share of the narrower one
#: (two columns at least) lies between them.
MEETING_GAP = 0.2
#: The same in a region dragged by hand, where the width of the boxes follows
#: the width of the region: wide enough that the side between two touching
#: bands is always the valley between them, and less than the width of a lane
#: without a box, whose band would otherwise be given to a neighbour.
MEETING_GAP_BY_HAND = 0.5
#: Beside the outermost lane of a band row a band of the next lane begins
#: where the line across the row rises again past its lowest point by this
#: share of what the band of that lane stands above the point (and by
#: ``DIP_NOISE`` times the noise of a column).  It is a little less than the
#: share of its top down to which Detect Band follows a band to its foot
#: (``lane_auto_detect._BAND_FOOT``), so that nothing it could take for a
#: part of the row is left in the region (``before_the_next_band``).
NEXT_BAND = 0.1
#: The line counts as still at its lowest point while it stays within this
#: many times the noise of a column of it.
LOW_NOISE = 2.0

#: The top of a band may lie this many rows outside the box that Detect Band
#: gave it, and the box is still made to hold it (``hold_the_top``).
TOP_OUTSIDE_ROWS = 2

#: A box lies off the line of its band row when its top is this many rows or
#: more from the line through the tops of the row, and as far from where its
#: neighbours' tops put it (``on_the_line_of_the_row``).
OFF_THE_LINE_ROWS = 3
#: The lanes a band row needs for its tops to give a line.
LINE_LANES = 4
#: ... and as many of its boxes must hold their top (the strongest row of the
#: box is not its first or last one).  In a row of just that many lanes, this
#: many: the three others say where the fourth belongs.
LINE_TOPS = 3

#: A band still stands at a column where the line across its row is this share
#: of the band's height above the lows beside it (``to_the_end_of_the_band``).
STILL_STANDING = 0.5

#: Two lanes of a band row show the same low when it lies no more than this
#: many rows nearer to or further from the top of the one box than of the
#: other (``one_band_in_the_box`` with ``row_agrees``).
SAME_LOW_ROWS = 2

#: A low too small to stand clear of the grain ends a box where the lane curve
#: stops falling, and then falls on, within this many rows of where the other
#: lanes of its band row show their low (``one_band_in_the_box`` with
#: ``row_agrees``).
WITH_THE_ROW_ROWS = 1

#: What a box is widened by at a side is the rest of its band: no more than
#: this share of what the box holds above its baseline, so that the box held
#: the larger part of what it then holds.  More than that beside a box is the
#: band itself, or another one: the box is not on its band, which is not for
#: a wider box to mend.
END_SHARE = 0.5

Rect = tuple[float, float, float, float]


def _above_the_baseline(curve: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """Rows of a lane curve and what stands above the baseline in each, between its two ends."""
    values = np.array(
        [np.nan if value is None else float(value) for value in curve["values"]], dtype=float
    )
    rows = int(curve["first_row"]) + np.arange(len(values))
    end_above, end_below = (int(row) for row in curve["ends"])
    if curve.get("baseline"):
        # A box on the tail of a stronger band: the baseline follows the
        # lane curve from below and is given row by row.
        baseline = np.interp(
            rows, end_above + np.arange(len(curve["baseline"])), curve["baseline"]
        )
    elif end_below > end_above:
        baseline = np.interp(rows, (end_above, end_below), curve["line"])
    else:
        baseline = np.full(len(values), float(curve["line"][0]))
    above = np.nan_to_num(np.clip(values - baseline, 0.0, None))
    above[(rows < end_above) | (rows > end_below)] = 0.0
    return rows, above


def share_held(curve: dict[str, Any]) -> float | None:
    """The share of its band that a box holds, or None where nothing stands above the baseline."""
    rows, above = _above_the_baseline(curve)
    total = float(above.sum())
    if total <= 0:
        return None
    first, last = curve["box"]
    return float(above[(rows >= first) & (rows <= last)].sum() / total)


def rows_needed(curve: dict[str, Any], target: float = TARGET_SHARE) -> tuple[int, int]:
    """Rows to add above and below a box so that it holds ``target`` of its band.

    Row by row, the side on which more of the band stands in the next row
    first: the box grows towards where the band is.
    """
    rows, above = _above_the_baseline(curve)
    total = float(above.sum())
    if total <= 0:
        return 0, 0
    first, last = (int(row) for row in curve["box"])
    held = float(above[(rows >= first) & (rows <= last)].sum())
    at = dict(zip(rows.tolist(), above.tolist()))
    add_above = add_below = 0
    while held < target * total:
        up = at.get(first - add_above - 1, 0.0)
        down = at.get(last + add_below + 1, 0.0)
        if up <= 0 and down <= 0:
            break
        if up >= down:
            add_above += 1
            held += up
        else:
            add_below += 1
            held += down
    return add_above, add_below


def meet_in_the_valley(
    pixels: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    fixed_rows: Sequence[Any] = (),
    seen: Sequence[bool] | None = None,
    gap: float = MEETING_GAP,
) -> list[Rect]:
    """The boxes of Detect Band, neighbours meeting at the lowest point between their bands.

    ``pixels`` is the image as shown, ``rects`` the boxes (x, y, width,
    height) on it, ``rows_of`` the band row of each box, ``noise`` the pixel
    noise of the image.  For every two neighbouring boxes of a row the line
    across them is read: the mean of every column over the rows of the two
    boxes, lightly smoothed.  The top of each band is the highest point of
    that line in the middle of its box.  The two bands run into each other
    when the line between the two tops stays above ``RUN_TOGETHER`` of the
    lower top (measured from the membrane beside the row), and has a dip
    there: both tops ``DIP_NOISE`` times the noise of a column above its
    lowest point.  The side the two boxes share is then put at that lowest
    point, so that each box holds its band up to where the next one begins.

    Nothing is changed

    - between two bands with a gap of membrane between them (each box holds
      its band from foot to foot already);
    - where the line has no dip (one smear: there is no place to part it);
    - between boxes that lie apart by more than ``gap`` of the narrower one
      (``MEETING_GAP`` unless another share is given); boxes further apart
      than ``MEETING_GAP`` meet only where the lowest point lies between
      them (give or take a column), so that neither is moved onto the
      columns of the other;
    - where a box would be left narrower than half of what it was;
    - beside a box without a band (``seen``, one answer per box, where it is
      given): an empty box has no band to part from its neighbour;
    - in the band rows of ``fixed_rows``.

    Returns the boxes in the same order; their tops and bottoms are
    unchanged.  The boxes of a row may then differ in width.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    image = np.asarray(pixels)
    if image.ndim == 3:
        image = image[:, :, :3].astype(np.float64).mean(axis=2)
    if image.ndim != 2 or not boxes or noise <= 0:
        return boxes
    height, width = image.shape
    fixed = set(fixed_rows)
    sign = 1.0 if light_on_dark else -1.0
    has_band = [True] * len(boxes) if seen is None else [bool(answer) for answer in seen]
    by_row: dict[Any, list[int]] = {}
    for index, row in enumerate(rows_of):
        if row not in fixed:
            by_row.setdefault(row, []).append(index)
    for members in by_row.values():
        if len(members) < 2:
            continue
        members = sorted(members, key=lambda index: boxes[index][0])
        first = int(max(0, np.floor(min(boxes[index][1] for index in members))))
        last = int(min(height, np.ceil(max(boxes[index][1] + boxes[index][3] for index in members))))
        widest = max(boxes[index][2] for index in members)
        left = int(max(0, np.floor(boxes[members[0]][0] - widest / 2.0)))
        right = int(min(width, np.ceil(boxes[members[-1]][0] + boxes[members[-1]][2] + widest / 2.0)))
        if last - first < 1 or right - left < 3:
            continue
        line = sign * image[first:last, left:right].astype(np.float64).mean(axis=0)
        padded = np.concatenate([line[:1], line, line[-1:]])
        line = (padded[:-2] + 2.0 * padded[1:-1] + padded[2:]) / 4.0
        membrane = float(np.percentile(line, 2.0))
        column_noise = float(noise) / np.sqrt(float(last - first))
        # The top of each band: the highest point in the middle of its box.
        tops: list[int | None] = []
        for index in members:
            x, _y, box_width, _height = boxes[index]
            a = int(np.clip(np.floor(x + 0.2 * box_width) - left, 0, len(line) - 1))
            b = int(np.clip(np.ceil(x + 0.8 * box_width) - left, a + 1, len(line)))
            tops.append(a + int(np.argmax(line[a:b])) if b > a else None)
        for position in range(len(members) - 1):
            one, other = members[position], members[position + 1]
            top_one, top_other = tops[position], tops[position + 1]
            if top_one is None or top_other is None or top_other - top_one < 3:
                continue
            if not (has_band[one] and has_band[other]):
                continue        # a box without a band beside it
            ax, ay, aw, ah = boxes[one]
            bx, by, bw, bh = boxes[other]
            if bx - (ax + aw) > max(2.0, gap * min(aw, bw)):
                continue
            between = line[top_one:top_other + 1]
            lowest = float(between.min())
            lower_top = min(float(line[top_one]), float(line[top_other]))
            if lowest - membrane <= RUN_TOGETHER * (lower_top - membrane):
                continue        # membrane between the two bands
            if lower_top - lowest < DIP_NOISE * column_noise:
                continue        # no dip: nowhere to part them
            at = np.flatnonzero(between <= lowest + 1e-9)
            valley = top_one + int(at[len(at) // 2])
            if valley <= top_one or valley >= top_other:
                continue
            # The side goes to the edge of the lowest column that lies
            # towards its lower neighbour.
            edge = float(left + (valley if line[valley - 1] < line[valley + 1] else valley + 1))
            if edge - ax < max(3.0, aw / 2.0) or bx + bw - edge < max(3.0, bw / 2.0):
                continue
            if bx - (ax + aw) > max(2.0, MEETING_GAP * min(aw, bw)) and not (
                ax + aw - 1.0 <= edge <= bx + 1.0
            ):
                continue        # boxes that stood apart meet between them, or not at all
            boxes[one] = (ax, ay, edge - ax, ah)
            boxes[other] = (edge, by, bx + bw - edge, bh)
    return boxes


def before_the_next_band(
    pixels: np.ndarray,
    rows: tuple[float, float],
    lane: tuple[float, float],
    far: float,
    *,
    noise: float,
    light_on_dark: bool = True,
) -> float:
    """The column at which the region round a band row ends beside its outermost lane.

    ``pixels`` is the image as shown, ``rows`` the top and the bottom of the
    region, ``lane`` the outermost lane of the row from its inner side to
    its outer side, ``far`` the column the region reaches to when nothing
    stands beside that lane, and ``noise`` the pixel noise of the image.

    The line across the rows (the mean of every column, lightly smoothed) is
    read from the middle of the lane out to ``far``.  Where it rises again
    past its lowest point, a band of the next lane begins: Detect Band
    places its lanes by the signal it finds in the region, and a piece of
    the next band would draw the outermost box towards that band.  The
    region then ends where the rise begins: after the last column that
    still lies within ``LOW_NOISE`` times the noise of a column of the
    lowest point.  A rise counts when it is ``DIP_NOISE`` times the noise of
    a column, and ``NEXT_BAND`` of what the band of the lane stands above
    the lowest point.  Without such a rise the region ends at ``far``.
    """
    image = np.asarray(pixels)
    if image.ndim == 3:
        image = image[:, :, :3].astype(np.float64).mean(axis=2)
    inner, outer, far = float(lane[0]), float(lane[1]), float(far)
    if image.ndim != 2 or noise <= 0 or far == inner:
        return far
    height, width = image.shape
    first = int(max(0, np.floor(rows[0])))
    last = int(min(height, np.ceil(rows[1])))
    outward = far > inner
    a = int(np.clip(np.floor(min(inner, far)), 0, width))
    b = int(np.clip(np.ceil(max(inner, far)), 0, width))
    if last - first < 1 or b - a < 4:
        return far
    sign = 1.0 if light_on_dark else -1.0
    line = sign * image[first:last, a:b].astype(np.float64).mean(axis=0)
    padded = np.concatenate([line[:1], line, line[-1:]])
    line = (padded[:-2] + 2.0 * padded[1:-1] + padded[2:]) / 4.0
    if not outward:
        line = line[::-1]       # from the inner side of the lane outwards
    across = abs(outer - inner)
    middle = int(np.clip(round(across / 2.0), 0, len(line) - 2))
    lowest = middle + int(np.argmin(line[middle:]))
    column_noise = float(noise) / np.sqrt(float(last - first))
    low = lowest
    while low + 1 < len(line) and line[low + 1] <= line[lowest] + LOW_NOISE * column_noise:
        low += 1
    rise = float(line[low:].max() - line[lowest])
    quarter = int(np.clip(round(across / 4.0), 0, lowest))
    stands = float(line[quarter:lowest + 1].max() - line[lowest])
    if rise < DIP_NOISE * column_noise or rise < NEXT_BAND * stands:
        return far
    # The last column before the rise still belongs to the region.
    return float(a + low + 1) if outward else float(b - 1 - low)


def to_the_end_of_the_band(
    pixels: np.ndarray,
    rows: tuple[float, float],
    lane: tuple[float, float],
    far: float,
    *,
    room: float,
    noise: float,
    light_on_dark: bool = True,
) -> float:
    """The column that the region round a band row reaches to beside its outermost lane.

    ``pixels`` is the image as shown, ``rows`` the top and the bottom of the
    region, ``lane`` the outermost lane of the row from its inner side to
    its outer side, ``far`` the column the region reaches to by the lanes of
    the row, and ``noise`` the pixel noise of the image.

    A lane is as wide as the lanes in the middle of the row.  The band of
    the outermost lane may be wider than that, and Detect Band cuts off a
    band that goes on past the region it is given.  The line across the rows
    (the mean of every column, lightly smoothed) is therefore read from the
    inner side of the lane outwards, over two lanes.  From its highest point
    in the lane on, the band ends where the line has come down to its lowest
    point before it rises again: to within ``LOW_NOISE`` times the noise of
    a column of that point, or ``NEXT_BAND`` of what the band stands above
    it.  Where the band still stands at ``far``, the region reaches ``room``
    columns beyond the end of the band; otherwise ``far`` is left as it is.
    It still stands there when the line is ``DIP_NOISE`` times the noise of
    a column, and ``STILL_STANDING`` of the height of the band, above the
    higher of the lows on the two sides of the band (the inner side of the
    lane, and that lowest point): a membrane that grows darker towards the
    edge of the image, or a fainter band of the next lane that runs into
    this one, is not the band going on.
    """
    image = np.asarray(pixels)
    if image.ndim == 3:
        image = image[:, :, :3].astype(np.float64).mean(axis=2)
    inner, outer, far = float(lane[0]), float(lane[1]), float(far)
    across = abs(outer - inner)
    if image.ndim != 2 or noise <= 0 or across < 2:
        return far
    height, width = image.shape
    first = int(max(0, np.floor(rows[0])))
    last = int(min(height, np.ceil(rows[1])))
    outward = outer > inner
    a = int(np.clip(np.floor(inner if outward else inner - 2.0 * across), 0, width))
    b = int(np.clip(np.ceil(inner + 2.0 * across if outward else inner), 0, width))
    if last - first < 1 or b - a < 4:
        return far
    sign = 1.0 if light_on_dark else -1.0
    line = sign * image[first:last, a:b].astype(np.float64).mean(axis=0)
    padded = np.concatenate([line[:1], line, line[-1:]])
    line = (padded[:-2] + 2.0 * padded[1:-1] + padded[2:]) / 4.0
    if not outward:
        line = line[::-1]       # from the inner side of the lane outwards
    column_noise = float(noise) / np.sqrt(float(last - first))
    top = int(np.argmax(line[: int(round(across)) + 1]))
    lowest = top
    for index in range(top + 1, len(line)):
        if line[index] < line[lowest]:
            lowest = index
        elif line[index] > line[lowest] + DIP_NOISE * column_noise:
            break               # it rises again: the band of another lane
    # The outermost column of the region, counted from the inner side of the lane.
    edge = int(np.floor(far - 1 - a)) if outward else int(np.ceil(b - 1 - far))
    if not top <= edge < lowest:
        return far              # the region reaches the low beside the band
    low = max(float(line[0]), float(line[lowest]))
    if line[edge] - low < max(DIP_NOISE * column_noise, STILL_STANDING * (line[top] - low)):
        return far
    stands = float(line[top] - line[lowest])
    level = float(line[lowest]) + max(LOW_NOISE * column_noise, NEXT_BAND * stands)
    # The first column beyond the band.
    end = next(index for index in range(top, lowest + 1) if line[index] <= level)
    if outward:
        return float(min(float(width), max(far, a + end + float(room))))
    return float(max(0.0, min(far, b - end - float(room))))


def _in_the_way(
    boxes: Sequence[Rect], rows_of: Sequence[Any], index: int, position: int,
) -> tuple[bool, bool]:
    """Whether box ``position`` lies in the way of box ``index`` on its left, on its right.

    The other boxes of its band row do, and any box of another row that
    shares rows with it and lies beside it.
    """
    if position == index:
        return False, False
    x, y, w, h = boxes[index]
    ox, oy, ow, oh = boxes[position]
    if rows_of[position] == rows_of[index]:
        return ox < x, ox > x
    if min(y + h, oy + oh) - max(y, oy) > 0:
        return ox + ow <= x + w / 2.0, ox >= x + w / 2.0
    return False, False


def as_wide_as_the_band(
    raw_image: np.ndarray,
    pixels: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
    seen: Sequence[bool] | None = None,
) -> list[Rect]:
    """The boxes of Detect Band, a side moved out to the end of a band that goes on past it.

    ``raw_image`` is what is measured, ``pixels`` the image as shown,
    ``rects`` the boxes (x, y, width, height) on it, ``rows_of`` the band row
    of each box, ``noise`` the pixel noise of the image.  The band of a box
    is followed as for the note "Band wider than its box"
    (``box_notes.bands_wider``), with its numbers: on the line across the
    band, from a side outwards, over the baseline the box is measured with
    (``box_notes.line_across``, ``box_notes.goes_on_past``).  The band goes
    on past a side when the line still stands ``box_notes.WIDER_SHARE`` of
    its top above that baseline for ``box_notes.WIDER_PX`` columns or more,
    and ends in the columns looked at.  The side is then moved out to that
    end: down the flank of the band to where the line has fallen to
    ``box_notes.BAND_FOOT`` of the top or stops falling, or to the lowest
    point before another band begins.

    The last column of the box counts with the columns past it (the note
    counts those past the side only): a side on the flank of its band, with
    one column of the flank past it, is moved out too.  Left there, a box
    that ends where its band is half way down reads the band some 4% low, and
    whether a second column past the side still stands at that share is a
    matter of the noise, so one box of two would be widened.

    A side stays where it is

    - where a box lies in the way: it is never moved past the next box of
      its band row, or any other box in its rows, nor by more than half the
      width of its box, nor off the image;
    - with fewer than ``2 * box_notes.WIDER_PX`` columns of such room (the
      band cannot be told from what lies beside it);
    - where the line stands at that share as far as that room goes and is
      not coming down there (a smear, or the band of a neighbour: there is
      no end to go to), or is still coming down half a box width from the
      side with no box there (the band is much wider than its box, and where
      it ends is not seen);
    - where what lies beside the box is not above its baseline: the membrane
      between two lanes, the edge of the membrane, or beyond it;
    - where what lies beside the box is membrane that is lighter than under
      the box (a background that gets lighter to that side, a light stripe):
      on a side whose membrane clearly lies higher, the line is read a
      second time, over the membrane of each column
      (``box_notes.line_across``), and the side goes no further than the
      band goes on there as well;
    - where the line falls below that share between the top of the band and
      the side: what lies at the side is another band, half in the box, and
      which of the two is meant is not for Detect Band to say;
    - where the columns to be added hold more than ``END_SHARE`` of what the
      box holds above its baseline: that is not the rest of its band but the
      band itself or another one (a box beside its band, or on the flank of
      a neighbour), which the note is left to say;
    - in a box without a band (``seen``, one answer per box, where it is
      given), in a box that cannot be measured, and in the band rows of
      ``fixed_rows``.

    A band that is still coming down where the next box begins ends in that
    box or at it: the side goes as far as that box.

    Two boxes with a gap between them may both have a band that goes on
    into it.  Each side is moved to the end found for it; where the two ends
    lie past each other (two bands that run into each other, each followed
    down to the lowest point between them on its own line), the two sides
    meet half way between them, so that no two boxes overlap.

    Returns the boxes in the same order; their tops and bottoms are
    unchanged.  Every side is judged on the boxes as they were given, so the
    order of the boxes does not matter.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    image = band_clarity.to_gray(pixels)
    if image.ndim != 2 or not boxes:
        return boxes
    width = image.shape[1]
    fixed = set(fixed_rows)
    has_band = [True] * len(boxes) if seen is None else [bool(answer) for answer in seen]
    found, _specs = _measured(
        raw_image, boxes, rows_of, noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas,
    )
    out = list(boxes)
    # The boxes with a side moved out: first column, the column after the last.
    sides: dict[int, list[int]] = {}
    went: dict[int, tuple[int, int]] = {}
    for index, (x, y, w, h) in enumerate(boxes):
        if rows_of[index] in fixed or not has_band[index]:
            continue
        if found[index]["net"] is None or found[index]["level"] is None:
            continue
        room_left = room_right = w
        for position in range(len(boxes)):
            left, right = _in_the_way(boxes, rows_of, index, position)
            ox, _oy, ow, _oh = boxes[position]
            if left:
                room_left = min(room_left, x - (ox + ow))
            if right:
                room_right = min(room_right, ox - (x + w))
        across = line_across(
            image, boxes[index], light_on_dark=light_on_dark,
            baseline=(found[index]["level"], found[index]["rows"]),
        )
        if across is None:
            continue
        line, x0, x1, count, floor = across
        # The same line, read over the membrane where that lies higher beside the box.
        own = line_across(
            image, boxes[index], light_on_dark=light_on_dark,
            baseline=(found[index]["level"], found[index]["rows"], found[index]["kinds"]),
            noise=noise, room=(room_left, room_right),
        )[0]
        top_at = x0 + int(np.argmax(line[x0:x1]))
        top_value = float(line[top_at])
        line_noise = float(noise) / np.sqrt(count)
        held = float((line[x0:x1] - floor).sum())
        add = []
        for step, start, room, edge, inside in (
            (-1, x0 - 1, room_left, x0, range(x0, top_at + 1)),
            (1, x1, room_right, x1 - 1, range(top_at, x1)),
        ):
            # Looked at as far as the next box, or half a box width.
            reach = int(min(max(0.0, room), w / 2.0))
            columns = [start + step * n for n in range(reach) if 0 <= start + step * n < width]
            far = []
            for read in (line, own):
                stands, ends = goes_on_past(
                    read, columns, top_value, line_noise, floor, float(read[edge]),
                    from_the_side=True,
                )
                if stands and ends is None and room <= w / 2.0 and len(columns) == reach:
                    # The band stands as far as the next box.  Still coming down there
                    # (told from the lowest place on the way, as the note tells it), it
                    # ends in that box or at it: the side goes as far as it can.
                    if goes_on_past(
                        read, columns, top_value, line_noise, None, float(read[edge]),
                        from_the_side=True,
                    )[1] is not None:
                        ends = reach
                if ends and any(
                    read[column] - floor < WIDER_SHARE * (top_value - floor) for column in inside
                ):
                    ends = 0        # what lies at the side is another band, half in the box
                if ends and sum(read[column] - floor for column in columns[:ends]) > END_SHARE * held:
                    ends = 0        # more than the end of a band: the box is not on its band
                far.append(int(ends or 0))
                if not far[-1]:
                    break
            # As far as the band goes on over the baseline of the box, and no
            # further than it goes on over the membrane beside the box.
            add.append(min(far))
        if any(add):
            sides[index] = [x0 - add[0], x1 + add[1]]
            went[index] = (add[0], add[1])
    # Two sides that went into the same gap and past each other meet half
    # way between the two ends found.
    for one in sides:
        for other in sides:
            if not (went[one][1] and went[other][0]):
                continue
            if not _in_the_way(boxes, rows_of, one, other)[1]:
                continue
            if sides[one][1] > sides[other][0]:
                sides[one][1] = sides[other][0] = (sides[one][1] + sides[other][0]) // 2
    for index, (first, after) in sides.items():
        _x, y, _w, h = boxes[index]
        out[index] = (float(first), y, float(after - first), h)
    return out


def _free_rows(rect: Rect, others: Sequence[Rect]) -> tuple[float, float]:
    """Rows free above and below a box before another box in its columns begins."""
    x, y, width, height = rect
    above = below = float("inf")
    for other in others:
        if other is rect or other[0] + other[2] <= x or other[0] >= x + width:
            continue
        if other[1] + other[3] <= y:
            above = min(above, y - (other[1] + other[3]))
        elif other[1] >= y + height:
            below = min(below, other[1] - (y + height))
    return above, below


def fit_boxes_to_bands(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    image_height: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    counts: Sequence[bool] | None = None,
    fixed_rows: Sequence[Any] = (),
    limits: tuple[float, float] | None = None,
    target: float = TARGET_SHARE,
) -> list[Rect]:
    """The boxes of Detect Band, each row made tall enough to hold its bands.

    ``rects`` are the boxes (x, y, width, height on the image as shown) and
    ``rows_of`` the band row of each; ``to_canvas`` as for
    ``measure.lane_profile``.  ``counts`` says for each box whether its lane
    counts for the height of its row (a band is seen in it); ``fixed_rows``
    are band rows that are left as they are.  ``limits`` are the first and
    last row (exclusive) that boxes may reach, where the user drew a region
    for them; the image otherwise.

    Returns the boxes in the same order.  Their sides are unchanged; tops
    and bottoms stay on whole rows.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    if not boxes:
        return boxes
    top_limit, bottom_limit = (0.0, float(image_height)) if limits is None else limits
    fixed = set(fixed_rows)
    for _round in range(ROUNDS):
        rois = [
            {
                "profile": {"rect": box, "to_canvas": to_canvas},
                "band": row, "light_on_dark": bool(light_on_dark),
            }
            for box, row in zip(boxes, rows_of)
        ]
        set_baseline_reach(raw_image, rois, noise=noise)
        grown = list(boxes)
        changed = False
        for row in dict.fromkeys(rows_of):
            if row in fixed:
                continue
            members = [index for index, value in enumerate(rows_of) if value == row]
            needs: list[tuple[int, int]] = []
            to_valley_above: list[int] = []
            to_valley_below: list[int] = []
            for index in members:
                if counts is not None and not counts[index]:
                    continue
                roi = rois[index]
                if roi.get("near_stronger"):
                    continue
                found = profile_background(raw_image, roi["profile"], light_on_dark=light_on_dark)
                if found["net"] is None or found["net"] <= 0 or found["rows"] is None:
                    continue
                curve = lane_curve(raw_image, roi["profile"], light_on_dark=light_on_dark)
                if curve is None:
                    continue
                needs.append(rows_needed(curve, target))
                if found["kinds"][0] in ON_THE_CURVE:
                    to_valley_above.append(curve["box"][0] - curve["ends"][0])
                if found["kinds"][1] in ON_THE_CURVE:
                    to_valley_below.append(curve["ends"][1] - curve["box"][1])
            if not needs:
                continue
            add_above = int(np.ceil(np.median([need[0] for need in needs])))
            add_below = int(np.ceil(np.median([need[1] for need in needs])))
            # Not past a valley of any lane that counts: another band may begin there.
            if to_valley_above:
                add_above = min(add_above, max(0, min(to_valley_above)))
            if to_valley_below:
                add_below = min(add_below, max(0, min(to_valley_below)))
            # Not into another box, and not past the rows the boxes may reach.
            for index in members:
                free_above, free_below = _free_rows(boxes[index], boxes)
                x, y, width, height = boxes[index]
                add_above = int(max(0, min(add_above, free_above, y - top_limit)))
                add_below = int(max(0, min(add_below, free_below, bottom_limit - (y + height))))
            if not add_above and not add_below:
                continue
            changed = True
            for index in members:
                x, y, width, height = boxes[index]
                grown[index] = (x, y - add_above, width, height + add_above + add_below)
        boxes = grown
        if not changed:
            break
    return boxes


def _measured(
    raw_image: np.ndarray, boxes: Sequence[Rect], rows_of: Sequence[Any], *,
    noise: float, light_on_dark: bool, to_canvas: Any,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Every box measured as the window measures it; the specs that were measured."""
    rois = [
        {
            "profile": {"rect": box, "to_canvas": to_canvas},
            "band": row, "light_on_dark": bool(light_on_dark),
        }
        for box, row in zip(boxes, rows_of)
    ]
    set_baseline_reach(raw_image, rois, noise=noise)
    found = [
        profile_background(raw_image, roi["profile"], light_on_dark=light_on_dark)
        for roi in rois
    ]
    return found, [roi["profile"] for roi in rois]


def off_the_flank(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
) -> list[Rect]:
    """The boxes of Detect Band, none beginning on the flank of a stronger band.

    Where the strongest row of a box is its first or last one, the box is
    measured as a band that leans on a stronger band beside it: cut off at
    that edge, over a level baseline at the height of its other end
    (``measure.ANCHOR_SHOULDER``).  A box placed one row lower is measured
    from valley to valley instead, and on a faint band under a strong one the
    two readings differ several times over.  Which of the two it is should
    not hang on one row of margin that Detect Band gave the box.

    So rows are taken off that edge, one at a time, until the strongest row
    of the box is neither its first nor its last (a band between two
    stronger ones loses rows at both edges).  The shorter box is taken where
    a band is left in it that stands out (its top ``STANDS_OUT`` times the
    noise of a row of the box above its baseline): the band is then measured
    from the valley.  Where no such box is left (the profile only falls from
    that edge: a band that truly leans on the stronger one, or a box that
    ends inside its band) the box stays as it is, and so do the band rows in
    ``fixed_rows``.  Arguments as for ``fit_boxes_to_bands``.

    Returns the boxes in the same order; their sides are unchanged.  The
    value of a box that was changed is that of the valley-to-valley reading.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    if not boxes:
        return boxes
    fixed = set(fixed_rows)
    measure = dict(noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas)
    found, specs = _measured(raw_image, boxes, rows_of, **measure)
    for index in range(len(boxes)):
        kinds = found[index]["kinds"]
        if rows_of[index] in fixed or kinds is None or ANCHOR_SHOULDER not in kinds:
            continue
        trial, found_trial = list(boxes), found
        while True:
            one = found_trial[index]
            if one["kinds"] is None or one["net"] is None:
                break
            if ANCHOR_SHOULDER not in one["kinds"]:
                # Off both flanks: taken, where a band is left that stands out.
                if one["net"] > 0 and _stands_out(raw_image, specs[index], noise, light_on_dark):
                    boxes, found = trial, found_trial
                break
            x, y, width, height = trial[index]
            if int(np.ceil(y + height)) - int(np.floor(y)) - 1 < FEWEST_ROWS:
                break       # no valley inside: the box stays on the flank
            trial = list(trial)
            trial[index] = (
                (x, y + 1.0, width, height - 1.0) if one["kinds"][0] == ANCHOR_SHOULDER
                else (x, y, width, height - 1.0)
            )
            found_trial, specs = _measured(raw_image, trial, rows_of, **measure)
        if boxes is not trial:
            # Not taken: the specs are those of the boxes as they stand.
            found, specs = _measured(raw_image, boxes, rows_of, **measure)
    return boxes


def _stands_out(raw_image: np.ndarray, spec: dict[str, Any], noise: float, light_on_dark: bool) -> bool:
    """Whether the band of a box rises clearly above its baseline (``STANDS_OUT``)."""
    curve = lane_curve(raw_image, spec, light_on_dark=light_on_dark, margin=0)
    if curve is None:
        return False
    _rows, above = _above_the_baseline(curve)
    width = max(1.0, float(spec["rect"][2]))
    return float(above.max(initial=0.0)) >= STANDS_OUT * float(noise) / np.sqrt(width)


def one_band_in_the_box(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
    seen: Sequence[bool] | None = None,
    row_agrees: bool = False,
) -> list[Rect]:
    """The boxes of Detect Band beside a stronger band, each ended where its band ends.

    A box may reach past the foot of its band onto what follows: a dip of the
    lane curve inside the box with a smaller top after it, or a step (the
    fall stops and then goes on, in the lanes of the band row alike).  The
    baseline of such a box runs under both, since the box holds both.  For a
    band beside a stronger band ``measure.profile_background`` names the
    nearest such place on each side of the top as ``inner``, and a box that
    Detect Band placed is ended there, box by box: it then holds the band
    with the highest top, and its baseline ends at the foot of that band.  A
    small band on the tail of a large one is so measured between the two
    lows nearest to it, as a rider peak is skimmed off a tail.

    Boxes of band rows that are not beside a stronger band are not touched
    (two bands of about one size in a box stay together, and the Notices
    name them).  A box also stays as it is where fewer than ``FEWEST_ROWS``
    rows would be left, where nothing would stand above the baseline of the
    shorter box, where no band is seen (``seen``), where its strongest row
    is its first or last one (it lies on the flank of the stronger band, and
    its own band is the lower top), and in the band rows of ``fixed_rows``.
    Arguments as for ``fit_boxes_to_bands``.

    With ``row_agrees`` a box is ended at such a place only where more than
    half of the boxes of its band row show a low there too: one inside the
    box, or the end of the baseline at a valley or a step, no more than
    ``SAME_LOW_ROWS`` rows nearer to or further from the top of the box.  Which lanes
    show the low between two bands goes by how strong their bands are, and a
    box that is ended there reads a band on a tail several times lower than
    one that holds both.  So where only some lanes show it, the boxes of the
    row all hold both bands, and the ratios between the lanes stay what
    they are.  (A box that reads nothing as it is, the line under both bands
    lying above them, is ended at its own low whatever the row shows.)

    With ``row_agrees`` a box is also ended at a low of its lane curve that
    is too small to be named as ``inner``: the curve stops falling for a row
    and falls on (what follows has no top of its own, so there is no dip to
    stand clear of the grain, and the lanes beside it need not show a step).
    The lanes of a band row hold the same band.  Where the top of the box
    lies on the line through the tops of its band row
    (``_off_the_line_of_the_row``), more than half of the boxes of the row
    end their band at about the same distance from their tops
    (``SAME_LOW_ROWS`` round the median), and the lane curve of this box
    stops falling within ``WITH_THE_ROW_ROWS`` of that distance from its own
    top and then comes down further inside the box (``_low_with_the_row``),
    the box is ended there as the others are, and is not measured together
    with what follows.  A box that only reaches a row past the low of its
    band, onto a rise, is not ended by this.

    This changes values: what lay beyond the foot of the band is no longer
    counted, and the baseline ends nearer the band.

    Returns the boxes in the same order; their sides are unchanged.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    if not boxes:
        return boxes
    fixed = set(fixed_rows)
    for _round in range(ROUNDS):
        found, specs = _measured(
            raw_image, boxes, rows_of, noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas,
        )
        cut = list(boxes)
        lows = (
            _lows_of_the_lanes(raw_image, boxes, found, to_canvas, light_on_dark)
            if row_agrees else None
        )
        off_the_line = (
            _off_the_line_of_the_row(raw_image, boxes, rows_of, to_canvas, light_on_dark)
            if row_agrees else None
        )
        for index, (box, one) in enumerate(zip(boxes, found)):
            if rows_of[index] in fixed or (seen is not None and not seen[index]):
                continue
            if one["net"] is None:
                continue
            if ANCHOR_SHOULDER in (one["kinds"] or ()):
                # The strongest row of the box is at its edge: the flank of a
                # stronger band, not the top of the band the box is for.
                continue
            # (Also a box over which nothing stands above the baseline: the
            # line under two bands on a tail can lie above both.  The shorter
            # box is kept only where its band then stands above its own line.)
            inner_above, inner_below = named = one.get("inner") or (None, None)
            if lows is not None:
                asked = [
                    number for number in range(len(boxes))
                    if rows_of[number] == rows_of[index] and lows[number] is not None
                    and (seen is None or seen[number])
                ]
                if one["net"] > 0:
                    # Only where the lanes of the band row show that low together.
                    agreed = []
                    for side, inner in ((0, inner_above), (1, inner_below)):
                        mine = lows[index][side] if lows[index] is not None else None
                        same = [
                            number for number in asked
                            if mine is not None and lows[number][side] is not None
                            and abs(lows[number][side] - mine) <= SAME_LOW_ROWS
                        ]
                        agreed.append(inner is not None and 2 * len(same) > len(asked))
                    inner_above = inner_above if agreed[0] else None
                    inner_below = inner_below if agreed[1] else None
                off = off_the_line[index]
                if (
                    specs[index].get("beside_stronger") and index in asked
                    and off is not None and abs(off) < OFF_THE_LINE_ROWS
                ):
                    # A low too small to stand clear of the grain, where the
                    # other lanes of the band row show theirs.
                    with_the_row = _low_with_the_row(
                        raw_image, box, to_canvas, light_on_dark,
                        [lows[number] for number in asked if number != index], len(asked),
                        noise=noise,
                    )
                    if named[0] is None:
                        inner_above = with_the_row[0]
                    if named[1] is None:
                        inner_below = with_the_row[1]
            if inner_above is None and inner_below is None:
                continue
            x, y, width, height = box
            first, last = int(np.floor(y)), int(np.ceil(y + height)) - 1
            new_first = first if inner_above is None else max(first, int(inner_above))
            new_last = last if inner_below is None else min(last, int(inner_below))
            if new_last - new_first + 1 < FEWEST_ROWS or (new_first, new_last) == (first, last):
                continue
            cut[index] = (x, y + (new_first - first), width, height - (new_first - first) - (last - new_last))
        if cut == boxes:
            break
        after, _specs = _measured(
            raw_image, cut, rows_of, noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas,
        )
        for index, one in enumerate(after):
            if cut[index] != boxes[index] and (one["net"] is None or one["net"] <= 0):
                cut[index] = boxes[index]
        if cut == boxes:
            break
        boxes = cut
    return boxes


def _lows_of_the_lanes(
    raw_image: np.ndarray, boxes: Sequence[Rect], found: Sequence[dict[str, Any]],
    to_canvas: Any, light_on_dark: bool,
) -> list[tuple[int | None, int | None] | None]:
    """For each box, how many rows from its top its band ends in a low, above and below.

    The low is the nearest place inside the box where the band ends
    (``inner`` of ``measure.profile_background``), or else the end of the
    baseline where that is a valley or a step (``measure.ON_THE_CURVE``).
    None for a side without one, and for a box that cannot be measured.
    """
    lows: list[tuple[int | None, int | None] | None] = []
    for box, one in zip(boxes, found):
        if one["net"] is None or one["kinds"] is None or one["rows"] is None:
            lows.append(None)
            continue
        rows, smooth = _smoothed_lane(raw_image, box, to_canvas, light_on_dark, 0)
        if rows.size == 0:
            lows.append(None)
            continue
        top = int(rows[int(np.argmax(smooth))])
        inner = one.get("inner") or (None, None)
        sides: list[int | None] = []
        for side in (0, 1):
            if inner[side] is not None:
                sides.append(abs(int(inner[side]) - top))
            elif one["kinds"][side] in ON_THE_CURVE:
                sides.append(abs(int(one["rows"][side]) - top))
            else:
                sides.append(None)
        lows.append((sides[0], sides[1]))
    return lows


def _off_the_line_of_the_row(
    raw_image: np.ndarray, boxes: Sequence[Rect], rows_of: Sequence[Any],
    to_canvas: Any, light_on_dark: bool,
) -> list[float | None]:
    """For each box, how many rows its top lies off the line through the tops of its band row.

    The line is that of ``_line_through_the_tops``.  A band row of three
    boxes is too short for one: there the tops are taken to lie level, at
    the median of the tops of the other boxes.  None for a box of a band row
    that gives no line (its boxes do not hold one band), and of one with
    fewer than three boxes.
    """
    off: list[float | None] = [None] * len(boxes)
    for row in dict.fromkeys(rows_of):
        members = [index for index, value in enumerate(rows_of) if value == row]
        members.sort(key=lambda index: boxes[index][0])
        if len(members) >= LINE_LANES:
            line = _line_through_the_tops(raw_image, boxes, members, to_canvas, light_on_dark)
            if line is not None:
                for position, index in enumerate(members):
                    off[index] = float(line["off"][position])
            continue
        if len(members) < 3:
            continue
        tops: list[float | None] = []
        for index in members:
            x, y, width, height = boxes[index]
            first, last = int(np.floor(y)), int(np.ceil(y + height)) - 1
            rows, smooth = _smoothed_lane(raw_image, boxes[index], to_canvas, light_on_dark, 1)
            inside = (rows >= first) & (rows <= last)
            tops.append(float(rows[inside][int(np.argmax(smooth[inside]))]) if inside.any() else None)
        for position, index in enumerate(members):
            others = [top for number, top in enumerate(tops) if number != position and top is not None]
            if tops[position] is not None and len(others) >= 2:
                off[index] = tops[position] - float(np.median(others))
    return off


def _low_with_the_row(
    raw_image: np.ndarray, box: Rect, to_canvas: Any, light_on_dark: bool,
    others: Sequence[tuple[int | None, int | None] | None], asked: int, *, noise: float,
) -> tuple[int | None, int | None]:
    """The rows inside a box, above and below its top, where its band ends as the band row shows.

    ``others`` are the lows of the other boxes of the band row
    (``_lows_of_the_lanes``), ``asked`` how many boxes of the row were asked,
    this one with them.  On each side: where more than half of the boxes
    asked show a low, and more than half within ``SAME_LOW_ROWS`` of the
    median of those distances, the row inside the box where the lane curve
    stops falling on its way from the top and then falls on (inside the box
    it comes down ``measure.STEP_GRAIN`` times its grain or more below that
    row), nearest that distance and within ``WITH_THE_ROW_ROWS`` of it.

    None for a side where the row shows no such low together, where the
    curve of this box falls on without a stop there, where it rises after
    the stop and does not come down below it inside the box (the box ends in
    a valley there: nothing follows that could be measured with the band),
    and for a box whose strongest row is its first or last one.
    """
    x, y, width, height = box
    first, last = int(np.floor(y)), int(np.ceil(y + height)) - 1
    rows, smooth = _smoothed_lane(raw_image, box, to_canvas, light_on_dark, 1)
    inside = (rows >= first) & (rows <= last)
    if not inside.any():
        return None, None
    value = {int(row): float(level) for row, level in zip(rows, smooth)}
    top = int(rows[inside][int(np.argmax(smooth[inside]))])
    if top in (first, last):
        return None, None
    clear = STEP_GRAIN * profile_grain(np.empty(0), np.empty(0), noise=noise, width=width)
    found: list[int | None] = []
    for side, step, edge in ((0, -1, first), (1, 1, last)):
        shown = [low[side] for low in others if low is not None and low[side] is not None]
        if 2 * len(shown) <= asked:
            found.append(None)
            continue
        usual = float(np.median(shown))
        if 2 * sum(1 for rows_off in shown if abs(rows_off - usual) <= SAME_LOW_ROWS) <= asked:
            found.append(None)
            continue
        # Where the curve stops falling between the top and that edge of the
        # box, and then falls on.
        stops: list[int] = []
        row, falling = top, False
        while row != edge:
            ahead = row + step
            if ahead not in value:
                break
            if value[ahead] < value[row]:
                falling = True
            elif falling:
                beyond = [value[later] for later in range(ahead, edge + step, step) if later in value]
                if beyond and value[row] - min(beyond) >= clear:
                    stops.append(row)
                falling = False
            row = ahead
        near = [stop for stop in stops if abs(abs(stop - top) - usual) <= WITH_THE_ROW_ROWS]
        found.append(min(near, key=lambda stop: (abs(abs(stop - top) - usual), abs(stop - top))) if near else None)
    return found[0], found[1]


def _smoothed_lane(
    raw_image: np.ndarray, rect: Rect, to_canvas: Any, light_on_dark: bool, reach: int,
) -> tuple[np.ndarray, np.ndarray]:
    """Rows and smoothed lane profile (the band pointing up) of a box and ``reach`` rows beside it."""
    sums, counts, first = lane_profile(raw_image, rect, to_canvas, reach=int(reach))
    filled = np.flatnonzero(counts > 0)
    if filled.size == 0:
        return np.empty(0, dtype=int), np.empty(0)
    low, high = int(filled[0]), int(filled[-1])
    profile = (1.0 if light_on_dark else -1.0) * sums[low:high + 1] / np.maximum(counts[low:high + 1], 1.0)
    padded = np.pad(profile, 1, mode="edge")
    smooth = (padded[:-2] + 2.0 * padded[1:-1] + padded[2:]) / 4.0
    return first + low + np.arange(len(smooth)), smooth


def on_the_line_of_the_row(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
) -> list[Rect]:
    """The boxes of Detect Band, each round the band that the rest of its band row is on.

    The bands of a band row lie on a line across the lanes (level, or slanted
    where the gel ran unevenly).  Where several bands follow each other down
    a lane, Detect Band can put the box of one lane on the next band, or
    between two bands: it takes the strongest rows within the rows it looked
    at, and those go by the region that was dragged.

    The line of a row is laid through the tops of its boxes: the strongest
    row of the lane curve inside each box, of the boxes that hold their top
    (it is not their first or last row).  The slope is the median of the
    slopes between any two of them, so that a box or two off the line do not
    turn it.  A box is then looked at again

    - where its top is ``OFF_THE_LINE_ROWS`` rows or more from the line, and
      as far from where the top of the box beside it puts it (it is on
      another band), or
    - where its strongest row is its first or last one (it begins or ends on
      a flank).

    Where the lane curve of such a box has a top of its own within two rows of
    the line (it stands ``measure.STEP_GRAIN`` times the grain above the
    higher of the two lows beside it), the box is put round that top as the
    other boxes of the row sit round theirs.  A box that begins on a flank
    and holds that top already is left as it is (``off_the_flank`` takes it
    off the flank).

    Nothing is changed in a band row where fewer than ``LINE_LANES`` boxes, or
    fewer than half of them, hold their top (all but one in a band row of
    just ``LINE_LANES`` boxes), where more than a quarter of
    those lie off the line (there is no line), where the lane has no top on
    the line, where the moved box would run into another box, and in the
    band rows of ``fixed_rows``.  Arguments as for ``fit_boxes_to_bands``.

    Returns the boxes in the same order; their sides and heights are unchanged.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    fixed = set(fixed_rows)
    for row in dict.fromkeys(rows_of):
        members = [index for index, value in enumerate(rows_of) if value == row]
        if row in fixed or len(members) < LINE_LANES:
            continue
        members.sort(key=lambda index: boxes[index][0])
        line = _line_through_the_tops(raw_image, boxes, members, to_canvas, light_on_dark)
        if line is None:
            continue
        tops, holds, middles = line["tops"], line["holds"], line["middles"]
        slope, level, off, on_the_line = line["slope"], line["level"], line["off"], line["on_the_line"]
        # How the boxes of the row sit round their tops.
        rows_above = float(np.floor(
            float(np.median([tops[p] - boxes[members[p]][1] for p in on_the_line])) + 0.5
        ))
        for position, index in enumerate(members):
            if position in on_the_line:
                continue
            beside = min(on_the_line, key=lambda other: abs(other - position))
            elsewhere = (
                abs(off[position]) >= OFF_THE_LINE_ROWS
                and abs(off[position] - off[beside]) >= OFF_THE_LINE_ROWS
            )
            if not elsewhere and holds[position]:
                continue
            x, y, width, height = boxes[index]
            first, last = int(np.floor(y)), int(np.ceil(y + height)) - 1
            expected = slope * middles[position] + level
            rows, smooth = _smoothed_lane(
                raw_image, boxes[index], to_canvas, light_on_dark,
                int(np.ceil(abs(off[position]))) + int(np.ceil(height)) + 2,
            )
            if len(rows) < 3:
                continue
            grain = profile_grain(np.empty(0), np.empty(0), noise=noise, width=width)
            best: tuple[float, int] | None = None
            for at in range(1, len(rows) - 1):
                if abs(rows[at] - expected) > 2.0 or not (
                    smooth[at] >= smooth[at - 1] and smooth[at] > smooth[at + 1]
                ):
                    continue
                before = at
                while before > 0 and smooth[before - 1] < smooth[before]:
                    before -= 1
                after = at
                while after < len(rows) - 1 and smooth[after + 1] < smooth[after]:
                    after += 1
                stands = float(smooth[at] - max(smooth[before], smooth[after]))
                if stands >= STEP_GRAIN * grain and (best is None or stands > best[0]):
                    best = (stands, int(rows[at]))
            if best is None:
                continue
            if not elsewhere and first < best[1] < last:
                continue        # on a flank, but the box holds its top: ``off_the_flank``
            moved = (x, float(best[1]) - rows_above, width, height)
            if moved == boxes[index]:
                continue
            others = [other for number, other in enumerate(boxes) if number != index]
            if moved[1] < 0 or any(
                other[0] < moved[0] + moved[2] and moved[0] < other[0] + other[2]
                and other[1] < moved[1] + moved[3] and moved[1] < other[1] + other[3]
                for other in others
            ):
                continue
            boxes[index] = moved
    return boxes


def _line_through_the_tops(
    raw_image: np.ndarray, boxes: Sequence[Rect], members: Sequence[int],
    to_canvas: Any, light_on_dark: bool,
) -> dict[str, Any] | None:
    """The line across the lanes on which the tops of a band row lie, or None where it has none.

    ``members`` are the boxes of the band row, left to right.  The line is
    laid through the tops of those that hold their top (the strongest row of
    the lane curve inside the box is not its first or last row); its slope is
    the median of the slopes between any two of them.  None where fewer than
    ``LINE_LANES`` boxes, or fewer than half of them, hold their top (in a
    band row of just ``LINE_LANES`` boxes: fewer than ``LINE_TOPS``, so that
    one box of four that Detect Band put on the flank of the band above is
    put back by the three others), in a band row of fewer boxes than
    ``LINE_LANES``, and where more than a quarter of the boxes that hold
    their top lie ``OFF_THE_LINE_ROWS`` rows or more off the line.

    Returns ``{"tops", "holds", "middles", "off"}`` (one entry per member:
    the row of its top, whether it holds it, the middle column of its box,
    and how many rows its top lies off the line), ``"slope"`` and ``"level"``
    of the line (row = slope * column + level), and ``"on_the_line"``: the
    positions in ``members`` of the boxes that hold their top on the line.
    """
    tops: list[float] = []
    holds: list[bool] = []
    for index in members:
        x, y, width, height = boxes[index]
        first, last = int(np.floor(y)), int(np.ceil(y + height)) - 1
        rows, smooth = _smoothed_lane(raw_image, boxes[index], to_canvas, light_on_dark, 1)
        inside = (rows >= first) & (rows <= last)
        if not inside.any():
            tops.append(float("nan"))
            holds.append(False)
            continue
        top = int(rows[inside][int(np.argmax(smooth[inside]))])
        tops.append(float(top))
        holds.append(first < top < last)
    if not np.all(np.isfinite(tops)):
        return None
    middles = [boxes[index][0] + boxes[index][2] / 2.0 for index in members]
    holding = [position for position, held in enumerate(holds) if held]
    if len(members) < LINE_LANES:
        return None
    # (In a row of just ``LINE_LANES`` boxes all but one of them.)
    fewest = LINE_LANES if len(members) > LINE_LANES else LINE_TOPS
    if len(holding) < max(fewest, int(np.ceil(len(members) / 2.0))):
        return None
    slopes = [
        (tops[b] - tops[a]) / (middles[b] - middles[a])
        for number, a in enumerate(holding) for b in holding[number + 1:]
        if middles[b] - middles[a] > 0
    ]
    if not slopes:
        return None
    slope = float(np.median(slopes))
    level = float(np.median([tops[p] - slope * middles[p] for p in holding]))
    off = [top - (slope * middle + level) for top, middle in zip(tops, middles)]
    on_the_line = [p for p in holding if abs(off[p]) < OFF_THE_LINE_ROWS]
    if len(holding) - len(on_the_line) > len(holding) / 4.0 or not on_the_line:
        return None
    return {
        "tops": tops, "holds": holds, "middles": middles, "off": off,
        "slope": slope, "level": level, "on_the_line": on_the_line,
    }


def beside_a_stronger_band(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
) -> set:
    """The band rows whose bands stand beside a stronger band (``measure.set_baseline_reach``)."""
    if not rects:
        return set()
    _found, specs = _measured(
        raw_image, [tuple(float(value) for value in rect) for rect in rects], rows_of,
        noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas,
    )
    return {row for row, spec in zip(rows_of, specs) if spec.get("beside_stronger")}


def cut_off_at_an_edge(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    of_rows: Sequence[Any] | None = None,
) -> bool:
    """Whether half the boxes or more are cut off at their first rows, or at their last rows.

    A box whose strongest row is its first or last one holds no top of its
    own: what it holds goes on beyond that edge (``measure.ANCHOR_SHOULDER``),
    as the tail of a stronger band does, or a band that the region was
    dragged through.  Boxes that are cut off like that do not say where their
    band row lies: placed again in a region round them, they follow what they
    lean on a few rows at a time, onto the stronger band itself.

    The boxes of the band rows in ``of_rows`` are counted (all boxes when it
    is None); the others are measured along with them, as in the window.
    """
    if not rects:
        return False
    found, _specs = _measured(
        raw_image, [tuple(float(value) for value in rect) for rect in rects], rows_of,
        noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas,
    )
    counted = [
        one for one, row in zip(found, rows_of)
        if (of_rows is None or row in of_rows) and one["kinds"] is not None
    ]
    return bool(counted) and any(
        2 * sum(1 for one in counted if one["kinds"][side] == ANCHOR_SHOULDER) >= len(counted)
        for side in (0, 1)
    )


def where_the_tail_ends(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    side: int,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    of_rows: Sequence[Any] | None = None,
) -> int | None:
    """The row where boxes that lie on a tail come down to a low, or None.

    ``side`` is the edge the boxes are cut off at: 0 their first rows (the
    tail of a band above them), 1 their last rows.  Where half the boxes or
    more are cut off there (``cut_off_at_an_edge``) and the baselines of a
    third of these or more end at a valley on their other side, the tail
    ends in that valley: the median of those rows is returned.  None where
    fewer boxes are cut off at that edge, or fewer of their other ends are
    valleys.

    The boxes of the band rows in ``of_rows`` are counted (all boxes when it
    is None); the others are measured along with them, as in the window.
    """
    if not rects:
        return None
    found, _specs = _measured(
        raw_image, [tuple(float(value) for value in rect) for rect in rects], rows_of,
        noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas,
    )
    counted = [
        one for one, row in zip(found, rows_of)
        if (of_rows is None or row in of_rows) and one["kinds"] is not None
    ]
    cut_off = [one for one in counted if one["kinds"][side] == ANCHOR_SHOULDER]
    lows = [
        int(one["rows"][1 - side]) for one in cut_off
        if one["kinds"][1 - side] == ANCHOR_VALLEY
    ]
    if not lows or 2 * len(cut_off) < len(counted) or 3 * len(lows) < len(cut_off):
        return None
    return int(round(float(np.median(lows))))


def hold_the_top(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    image_height: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
) -> list[Rect]:
    """The boxes of Detect Band, each holding the top of its own band.

    A box whose strongest row is its first or last one is measured as a band
    that leans on a stronger one (``measure.ANCHOR_SHOULDER``): cut off at
    that edge, over a level baseline from its other end.  That is right for a
    band with no low between it and the stronger one.  But Detect Band may
    have placed the box a row or two off a faint band: the top of the band is
    then just outside the box, and the box is read as if it leaned on that
    top, several times too high.

    So rows are added at that edge, one at a time, as long as the top is
    still at the edge: ``TOP_OUTSIDE_ROWS`` rows to the top and one beyond it.
    The taller box is taken where the lane curve turns down again within those
    rows and goes on down: the top stands ``measure.STEP_GRAIN`` times the
    grain of the curve above the end of the baseline on that side (a top that
    is only a ripple on the flank of the stronger band does not).  Where the
    curve goes on rising (the flank of the stronger band), or another box or
    the edge of the image is in the way, the box stays as it is, and so do
    the band rows in ``fixed_rows``.  This runs after ``off_the_flank``,
    which has taken the boxes off a flank that lies inside them.  Arguments
    as for ``fit_boxes_to_bands``.

    Returns the boxes in the same order; their sides are unchanged.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    if not boxes:
        return boxes
    fixed = set(fixed_rows)
    measure = dict(noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas)
    found, _specs = _measured(raw_image, boxes, rows_of, **measure)
    for index in range(len(boxes)):
        if rows_of[index] in fixed:
            continue
        for side in (0, 1):
            kinds = found[index]["kinds"]
            if kinds is None or kinds[side] != ANCHOR_SHOULDER:
                continue
            trial = list(boxes)
            for _row in range(TOP_OUTSIDE_ROWS + 1):
                x, y, width, height = trial[index]
                free_above, free_below = _free_rows(trial[index], trial)
                if side == 0:
                    if y - 1.0 < 0 or free_above < 1:
                        break
                    trial[index] = (x, y - 1.0, width, height + 1.0)
                else:
                    if y + height + 1.0 > image_height or free_below < 1:
                        break
                    trial[index] = (x, y, width, height + 1.0)
                found_trial, specs_trial = _measured(raw_image, trial, rows_of, **measure)
                one = found_trial[index]
                if one["kinds"] is None or one["net"] is None:
                    break
                if one["kinds"][side] == ANCHOR_SHOULDER:
                    continue        # the top is still at the edge
                if one["net"] > 0 and _top_above_the_end(
                    raw_image, specs_trial[index], side, noise, light_on_dark,
                ):
                    boxes, found = trial, found_trial
                break
    return boxes


def _top_above_the_end(
    raw_image: np.ndarray, spec: dict[str, Any], side: int, noise: float, light_on_dark: bool,
) -> bool:
    """Whether the top of a box stands clear of the lane curve at one end of its baseline."""
    curve = lane_curve(raw_image, spec, light_on_dark=light_on_dark, margin=0)
    if curve is None:
        return False
    first = int(curve["first_row"])
    smooth = curve["smooth"]
    box_first, box_last = curve["box"]
    inside = [
        value for value in smooth[box_first - first:box_last - first + 1] if value is not None
    ]
    low = smooth[int(curve["ends"][side]) - first]
    if not inside or low is None:
        return False
    grain = profile_grain(np.empty(0), np.empty(0), noise=noise, width=float(spec["rect"][2]))
    return float(max(inside)) - float(low) >= STEP_GRAIN * grain


def from_low_to_low(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    image_height: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
    seen: Sequence[bool] | None = None,
) -> list[Rect]:
    """The boxes of Detect Band beside a stronger band, each from one low of its band to the other.

    The boxes of a band row beside a stronger band are not made taller by the
    80 % rule (``fit_boxes_to_bands``: the curve of a band on the tail of
    another says nothing about how tall the band is), so such a box was as
    tall as Detect Band first placed it, and began where the dragged region
    began.  The same band boxed twice was so read differently.

    The baseline of such a band ends at the low on either side of it: a
    valley, or a step (``measure.ON_THE_CURVE``).  Where such an end lies
    outside the box, the box is made to reach it, box by box.  How far a
    baseline may be looked for goes by the height of its box, so a low box
    may not see the low beside its band: its baseline then ends at a foot
    (``measure.ANCHOR_TANGENT``) short of it.  Such a box is made to reach
    that foot where its baseline then ends at a low on that side, and stays
    as it is where it does not (a band on a slope has no low to reach).
    Together with ``one_band_in_the_box`` and ``end_where_counting_ends``,
    which end a box at a low inside it, a box then holds its band from the
    low above it to the low below it, wherever it was first placed.

    A box is not made to reach into another box or off the image.  It stays
    as it is where it would then no longer be measured as a band between its
    ends, where no band is seen (``seen``), and in the band rows of
    ``fixed_rows``.  Arguments as for ``fit_boxes_to_bands``.

    This changes values: the rows between the box and the low are counted.

    Returns the boxes in the same order; their sides are unchanged.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    if not boxes:
        return boxes
    fixed = set(fixed_rows)
    measure = dict(noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas)
    for _round in range(2 * ROUNDS):
        found, specs = _measured(raw_image, boxes, rows_of, **measure)
        longer = list(boxes)
        # The sides on which a box is made to reach a foot: taken only where
        # the baseline of the taller box ends at a low there.
        tried: dict[int, list[int]] = {}
        for index, (box, one, spec) in enumerate(zip(boxes, found, specs)):
            if rows_of[index] in fixed or (seen is not None and not seen[index]):
                continue
            if not spec.get("beside_stronger"):
                continue
            if one["net"] is None or one["net"] <= 0 or one["rows"] is None or one["kinds"] is None:
                continue
            if ANCHOR_SHOULDER in one["kinds"]:
                continue
            x, y, width, height = box
            first, last = int(np.floor(y)), int(np.ceil(y + height)) - 1
            free_above, free_below = _free_rows(box, boxes)
            add = [
                int(max(0, min(first - int(one["rows"][0]), free_above, y))),
                int(max(0, min(
                    int(one["rows"][1]) - last, free_below, float(image_height) - (y + height),
                ))),
            ]
            for side in (0, 1):
                if add[side] and one["kinds"][side] not in ON_THE_CURVE:
                    tried.setdefault(index, []).append(side)
            if add[0] or add[1]:
                longer[index] = (x, y - add[0], width, height + add[0] + add[1])
        if longer == boxes:
            break
        after, _specs = _measured(raw_image, longer, rows_of, **measure)
        for index, one in enumerate(after):
            if longer[index] == boxes[index]:
                continue
            if (
                one["net"] is None or one["net"] <= 0
                or one["kinds"] is None or ANCHOR_SHOULDER in one["kinds"]
                or any(one["kinds"][side] not in ON_THE_CURVE for side in tried.get(index, ()))
            ):
                longer[index] = boxes[index]
        if longer == boxes:
            break
        boxes = longer
    return boxes


def off_the_flat(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
) -> list[Rect]:
    """The boxes of Detect Band beside a stronger band, none running along the flat beside its band.

    The low between a faint band and the stronger band beside it can be flat
    over several rows.  Which of those rows is the lowest goes by the grain,
    and a box that reaches onto the flat has its baseline end at the far end
    of it, a box that ends at the band at the near end.  For a faint band on
    a tail that is not the same reading: the line under the band turns about
    its other end.  The same band boxed twice was so read differently.

    So a box ends at the low nearest its band.  Going from the top of the
    band towards an edge of the box, that is the first row where the lane
    curve stops falling.  Where the rows of the box beyond it lie flat (none
    more than ``measure.STEP_GRAIN`` times the grain of the curve above or
    below that row), the box is ended there.  Rows that rise or fall further
    are another band, the flank of the stronger band, or the band going on:
    those are left to ``one_band_in_the_box`` and ``end_where_counting_ends``.

    Only the boxes of a band row beside a stronger band are looked at.  A
    box stays as it is where fewer than ``FEWEST_ROWS`` rows would be left,
    where it would then no longer be measured as a band between its two
    ends, and in the band rows of ``fixed_rows``.  Arguments as for
    ``fit_boxes_to_bands``.

    This changes values: the baseline ends nearer the band.

    Returns the boxes in the same order; their sides are unchanged.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    if not boxes:
        return boxes
    fixed = set(fixed_rows)
    measure = dict(noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas)
    found, specs = _measured(raw_image, boxes, rows_of, **measure)
    shorter = list(boxes)
    for index, (box, one, spec) in enumerate(zip(boxes, found, specs)):
        if rows_of[index] in fixed or not spec.get("beside_stronger"):
            continue
        if one["net"] is None or one["kinds"] is None or ANCHOR_SHOULDER in one["kinds"]:
            continue
        curve = lane_curve(raw_image, spec, light_on_dark=light_on_dark, margin=0)
        if curve is None:
            continue
        x, y, width, height = box
        first, last = (int(row) for row in curve["box"])
        start = int(curve["first_row"])
        smooth = curve["smooth"][first - start:last - start + 1]
        if len(smooth) < FEWEST_ROWS or any(value is None for value in smooth):
            continue
        smooth = np.array(smooth, dtype=np.float64)
        peak = int(np.argmax(smooth))
        flat = STEP_GRAIN * profile_grain(np.empty(0), np.empty(0), noise=noise, width=width)
        above = peak
        while above > 0 and smooth[above - 1] < smooth[above]:
            above -= 1
        if above == peak or np.any(np.abs(smooth[:above] - smooth[above]) >= flat):
            above = 0
        below = peak
        while below < len(smooth) - 1 and smooth[below + 1] < smooth[below]:
            below += 1
        if below == peak or np.any(np.abs(smooth[below + 1:] - smooth[below]) >= flat):
            below = len(smooth) - 1
        if below - above + 1 < FEWEST_ROWS or (above, below) == (0, len(smooth) - 1):
            continue
        shorter[index] = (x, float(first + above), width, float(below - above + 1))
    if shorter == boxes:
        return boxes
    after, _specs = _measured(raw_image, shorter, rows_of, **measure)
    for index, one in enumerate(after):
        if shorter[index] != boxes[index] and (
            one["net"] is None or one["net"] <= 0
            or one["kinds"] is None or ANCHOR_SHOULDER in one["kinds"]
        ):
            shorter[index] = boxes[index]
    return shorter


def end_where_counting_ends(
    raw_image: np.ndarray,
    rects: Sequence[Rect],
    rows_of: Sequence[Any],
    *,
    noise: float,
    light_on_dark: bool = True,
    to_canvas: Any = None,
    fixed_rows: Sequence[Any] = (),
) -> list[Rect]:
    """The boxes of Detect Band, none reaching past the rows that are counted.

    The net volume of a box is summed over the rows of the box between the two
    ends of its baseline.  Where an end lies inside the box, the rows of the
    box beyond it are not counted, and the box is cut back to that end: what
    the box frames is then what was measured.  Box by box, so the boxes of a
    row may end on different rows, as their bands do.

    No value changes by this: every box is measured again with the boxes cut
    back, and a cut that would change the net volume of any box is undone.
    A box with nothing above its baseline is left as it is, and so are the
    band rows in ``fixed_rows``.  Arguments as for ``fit_boxes_to_bands``.

    Returns the boxes in the same order; their sides are unchanged.
    """
    boxes: list[Rect] = [tuple(float(value) for value in rect) for rect in rects]
    if not boxes:
        return boxes
    fixed = set(fixed_rows)

    def measured(candidates: Sequence[Rect]) -> list[dict[str, Any]]:
        return _measured(
            raw_image, candidates, rows_of,
            noise=noise, light_on_dark=light_on_dark, to_canvas=to_canvas,
        )[0]

    def same(one: dict[str, Any], other: dict[str, Any]) -> bool:
        a, b = one["net"], other["net"]
        if a is None or b is None:
            return a is None and b is None
        return abs(float(a) - float(b)) <= SAME_VALUE * max(abs(float(a)), abs(float(b)), 1.0)

    before = measured(boxes)
    cut = list(boxes)
    for index, (box, found) in enumerate(zip(boxes, before)):
        if rows_of[index] in fixed:
            continue
        if found["net"] is None or found["net"] <= 0 or found["rows"] is None:
            continue
        x, y, width, height = box
        first, last = int(np.floor(y)), int(np.ceil(y + height)) - 1
        end_above, end_below = (int(row) for row in found["rows"])
        off_top = max(0, end_above - first)
        off_bottom = max(0, last - end_below)
        if not off_top and not off_bottom:
            continue
        if (last - first + 1) - off_top - off_bottom < FEWEST_ROWS:
            continue
        cut[index] = (x, y + off_top, width, height - off_top - off_bottom)
    if cut == boxes:
        return boxes
    # Only cuts that leave every value what it was.  (How far a baseline may
    # reach goes by the height of its box and by the boxes near it, so a cut
    # can move the baseline of its own box or of a neighbour.)
    for _attempt in range(len(boxes)):
        after = measured(cut)
        moved = [index for index in range(len(boxes)) if not same(before[index], after[index])]
        if not moved:
            return cut
        undo = [index for index in moved if cut[index] != boxes[index]]
        if not undo:
            break
        for index in undo:
            cut[index] = boxes[index]
        if cut == boxes:
            break
    return boxes
