"""What an empty box measures: the blank of an image.

A baseline under a band on the lane profile runs between two low points of
the profile.  On bare membrane the noise alone has low points too, so an
empty box nearly always measures a little above zero, and a very faint band
measures too high.  Nothing is taken off a measured value for that (what a
real band gains is not what an empty box measures); instead the blank says
how far a small value can be trusted:

- boxes of the size of a row's own boxes are laid on bare membrane beside
  the bands (``blank_places``) and measured exactly like the row's boxes,
  with the background method the row uses (the lane profile, or the strips);
- their 95th percentile is the blank limit.  A box that measures no more
  than that cannot be told from empty membrane: it is "not above blank"
  (``apply_blank``).  It keeps the value it measured (a lane without the
  protein is a result and belongs in the chart), but nothing is divided by it;
- a box above the limit but under ``CAUTION_TIMES`` times the limit is
  "detected, quantify with caution": it keeps its value;
- on the lane profile, a box whose baseline ends at the edge of the box (it
  lies on a slope or leans on a stronger band) measures something else on
  empty membrane than a box with a top between two low points, so the two
  kinds are kept apart (``box_kind``): each box is compared with blank boxes
  of its own kind.

Blank boxes are taken on the membrane only.  The membrane is not outlined in
a blot image, so a blank box must lie where the membrane certainly is: in
the columns of a row of boxes, within ``NEAR_BOX_HEIGHTS`` box heights above
or below it and no further than the first thing that crosses the lane
(another row of bands, or the edge of the membrane), clear of every box,
clear of anything that stands out of the ground (other bands, smears,
specks, writing) and clear of the empty area beside a cut membrane.  With fewer than
``MIN_BLANK_BOXES`` such places there is no limit, and the export says so.

Only whole-number arithmetic and medians are used to choose the places, so
that the same image gives the same places on every machine.
"""
from __future__ import annotations

from typing import Any, Callable, Sequence

import numpy as np

from core.measure import ANCHOR_SHOULDER, as_measured, profile_background, profile_reach

Box = tuple[float, float, float, float]

# Fewer blank boxes than this on an image: there is no blank limit.
MIN_BLANK_BOXES = 50
# No more than this many are measured (evenly taken from all usable places).
MAX_BLANK_BOXES = 1000
# A box must measure more than this percentile of the blank boxes to be a band.
LIMIT_PERCENTILE = 95.0
# Blank boxes lie within this many box heights above or below a row of boxes ...
NEAR_BOX_HEIGHTS = 5.0
# ... but the search reaches at least this far (a row of low boxes).
NEAR_MIN_PX = 50
# Places are tried this many to a box width and to a box height (they overlap).
PLACES_PER_BOX = 4
# The skirt of the row's own bands may reach this many box heights beyond the boxes.
SKIRT_BOX_HEIGHTS = 2
# The ground of the image: the median over a square of this size.
GROUND_SIZE_PX = 41
GROUND_BLOCK_PX = 4
# Something "stands out" when it differs from the ground by more than this
# many times the usual difference (robust standard deviation) ...
STANDS_OUT = 3.0
# ... and blank boxes keep this far away from it.
KEEP_AWAY_PX = 2

# The two kinds of box (see ``box_kind``).
KIND_OPEN = "open"
KIND_EDGE = "edge"

# A box above the blank limit but under this many times the limit is
# "detected, quantify with caution".
CAUTION_TIMES = 4.0

# What the blank says of a box (the "Blank" column).
TIER_NOT_ABOVE = "not above blank"
TIER_CAUTION = "detected, quantify with caution"
TIER_ABOVE = "above blank"
NO_LIMIT = "no blank limit: {count} blank boxes on the membrane, {needed} needed"


def _smooth_121(values: np.ndarray, axis: int) -> np.ndarray:
    padded = np.pad(values, [(1, 1) if index == axis else (0, 0) for index in range(values.ndim)],
                    mode="edge")
    low = [slice(None)] * values.ndim
    mid = [slice(None)] * values.ndim
    high = [slice(None)] * values.ndim
    low[axis], mid[axis], high[axis] = slice(0, -2), slice(1, -1), slice(2, None)
    return (padded[tuple(low)] + 2.0 * padded[tuple(mid)] + padded[tuple(high)]) / 4.0


def occupied(pixels: np.ndarray) -> np.ndarray:
    """True where the image shows something else than bare, even ground.

    ``pixels`` is the image as shown.  The ground is the median over a
    square of ``GROUND_SIZE_PX``; what differs from it (after smoothing over
    a few pixels) by more than ``STANDS_OUT`` robust standard deviations
    stands out, darker or lighter: bands, smears, specks, the line at the
    edge of a membrane, writing.  Areas without any signal (the pixels beside
    a cut membrane read zero) count as occupied too, unless the whole image
    reads zero there (an image with its ground taken off).
    """
    from scipy import ndimage

    image = np.asarray(pixels, dtype=np.float64)
    # The ground: block means (whole pixels, exact), their median over the
    # square, each block's value given back to its pixels.
    block = GROUND_BLOCK_PX
    height, width = image.shape
    padded = np.pad(image, ((0, -height % block), (0, -width % block)), mode="edge")
    small = padded.reshape(padded.shape[0] // block, block, padded.shape[1] // block, block)
    small = small.sum(axis=(1, 3)) / float(block * block)
    size = max(3, (GROUND_SIZE_PX // block) | 1)
    ground = ndimage.median_filter(small, size=size, mode="reflect")
    ground = np.repeat(np.repeat(ground, block, axis=0), block, axis=1)[:height, :width]
    rest = image - ground
    for _ in range(2):
        rest = _smooth_121(_smooth_121(rest, 0), 1)
    # Areas without any signal (mostly zero in the 5 x 5 pixels around,
    # counted in whole numbers) are not membrane, unless the ground of the
    # whole image reads zero.
    empty = np.zeros(image.shape, dtype=bool)
    if float(np.median(image)) > 0:
        zero = np.pad((image <= 0).astype(np.int64), 2, mode="edge")
        sums = np.pad(zero.cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
        count = (
            sums[5:5 + height, 5:5 + width] - sums[:height, 5:5 + width]
            - sums[5:5 + height, :width] + sums[:height, :width]
        )
        empty = count > 12
    # What is usual is judged on the membrane alone.
    usual = rest[~empty] if not empty.all() else rest.ravel()
    centre = float(np.median(usual))
    spread = 1.4826 * float(np.median(np.abs(usual - centre)))
    # An image without noise (a drawn one): the faintest trace of a band
    # would stand out.  A thousandth of the image's range is the least.
    spread = max(spread, 0.001 * float(image.max() - image.min()))
    out = np.abs(rest - centre) > STANDS_OUT * spread
    out = ndimage.binary_dilation(out, iterations=KEEP_AWAY_PX)
    return out | empty
    return out


def _open_ground(
    taken: np.ndarray, crossed: np.ndarray, edge: int, step: int, left: int, right: int,
    near: int, skirt: int,
) -> np.ndarray:
    """Rows of each column that are membrane for certain, going ``step`` from ``edge``.

    From the row of boxes (``edge`` is its first row beyond the boxes, going
    up with ``step`` -1 or down with +1), a column is followed for ``near``
    rows at most.  What crosses the lane right at the boxes is the skirt of
    their own bands and is passed (``skirt`` rows at most); after that the
    column ends at the first thing that crosses the lane: another row of
    bands, a smear, or the edge of the membrane.
    """
    image_h = taken.shape[0]
    columns = slice(left, right)
    out = np.zeros(taken.shape, dtype=bool)
    in_skirt = np.ones(right - left, dtype=bool)
    going = np.ones(right - left, dtype=bool)
    for distance in range(near):
        row = edge + step * distance
        if row < 0 or row >= image_h:
            break
        across = crossed[row, columns]
        in_skirt &= across & (distance < skirt)
        going &= in_skirt | ~across
        out[row, columns] = going & ~in_skirt
    return out


def blank_places(
    taken: np.ndarray,
    rows_of_boxes: Sequence[Sequence[Box]],
    size: tuple[int, int],
    *,
    reach: int | None = None,
    reach_of: Callable[[Box], int] | None = None,
) -> list[Box]:
    """Where blank boxes of ``size`` (width, height) can lie on the membrane.

    ``taken`` is ``occupied`` of the image; ``rows_of_boxes`` holds the boxes
    of the image, row by row.  The membrane is taken to be, for each row of
    boxes, its columns (from its first to its last box) going up and down
    from the row for ``NEAR_BOX_HEIGHTS`` box heights, as far as nothing
    crosses the lane (see ``_open_ground``).  A place is usable when the box
    and the rows its baseline may reach (``profile_reach``) lie on that
    ground, clear of every box of the image and the rows their baselines may
    reach, and clear of everything ``taken``.  ``reach`` is how far the
    baseline of a blank box may reach (that of the row it stands for; half the
    box height when None) and ``reach_of`` gives it for a box of the image.

    Places are tried a quarter of a box apart; at most ``MAX_BLANK_BOXES`` are
    returned, evenly taken from all usable ones, in reading order.
    """
    rows_of_boxes = [list(row) for row in rows_of_boxes if row]
    width, height = int(size[0]), int(size[1])
    if not rows_of_boxes or width < 1 or height < 1:
        return []
    image_h, image_w = taken.shape
    reach = profile_reach(height) if reach is None else max(int(reach), profile_reach(height))
    # Crossed: more than half of the pixels a box wide around are taken.
    along = np.pad(taken.astype(np.int64).cumsum(axis=1), ((0, 0), (1, 0)))
    half = width // 2
    lows = np.clip(np.arange(image_w) - half, 0, image_w)
    highs = np.clip(np.arange(image_w) - half + width, 0, image_w)
    crossed = 2 * (along[:, highs] - along[:, lows]) > (highs - lows)[None, :]
    ground = np.zeros(taken.shape, dtype=bool)
    for boxes in rows_of_boxes:
        left = max(0, int(np.floor(min(box[0] for box in boxes))))
        right = min(image_w, int(np.ceil(max(box[0] + box[2] for box in boxes))))
        if right <= left:
            continue
        tall = max(1, int(round(float(np.median([box[3] for box in boxes])))))
        near = max(NEAR_MIN_PX, int(round(NEAR_BOX_HEIGHTS * tall)))
        top = int(np.floor(min(box[1] for box in boxes)))
        bottom = int(np.ceil(max(box[1] + box[3] for box in boxes)))
        ground |= _open_ground(taken, crossed, top - 1, -1, left, right, near, SKIRT_BOX_HEIGHTS * tall)
        ground |= _open_ground(taken, crossed, bottom, 1, left, right, near, SKIRT_BOX_HEIGHTS * tall)
    blocked = taken | ~ground
    for boxes in rows_of_boxes:
        for x, y, w, h in boxes:
            own = profile_reach(h) if reach_of is None else int(reach_of((x, y, w, h)))
            top, bottom = int(np.floor(y)) - own, int(np.ceil(y + h)) + own
            blocked[max(0, top):max(0, bottom), max(0, int(np.floor(x))):max(0, int(np.ceil(x + w)))] = True
    sums = np.pad(blocked.astype(np.int64).cumsum(axis=0).cumsum(axis=1), ((1, 0), (1, 0)))
    step_x, step_y = max(1, width // PLACES_PER_BOX), max(1, height // PLACES_PER_BOX)
    places: list[Box] = []
    for y in range(reach, image_h - height - reach + 1, step_y):
        first, last = y - reach, y + height + reach
        for x in range(0, image_w - width + 1, step_x):
            if sums[last, x + width] - sums[first, x + width] - sums[last, x] + sums[first, x] == 0:
                places.append((float(x), float(y), float(width), float(height)))
    if len(places) > MAX_BLANK_BOXES:
        # Evenly taken, with whole numbers only.
        count = len(places)
        places = [places[(index * count) // MAX_BLANK_BOXES] for index in range(MAX_BLANK_BOXES)]
    return places


def box_kind(source: str | None) -> str:
    """Which blank boxes a box is compared with, from its "Background from".

    ``KIND_EDGE`` when an end of its baseline is the edge of the box (the
    strongest row of the box is its first or last one: it lies on a slope or
    leans on something beside it), else ``KIND_OPEN`` (a top inside the box,
    between two low points).  The two measure different things on empty
    membrane: noise between two low points, or the slope of the ground.
    """
    return KIND_EDGE if ANCHOR_SHOULDER in str(source or "") else KIND_OPEN


def blank_of_row(
    raw_image: np.ndarray,
    taken: np.ndarray,
    row_boxes: Sequence[Box],
    rows_of_boxes: Sequence[Sequence[Box]],
    *,
    to_canvas: Any = None,
    limited: bool = False,
    light_on_dark: bool = True,
    measure: Callable[[Box], tuple[float | None, str | None]] | None = None,
    reach: int | None = None,
    reach_of: Callable[[Box], int] | None = None,
    group: tuple[float, float] | None = None,
    between_the_lows: bool = False,
) -> dict[str, Any]:
    """The blank for one row of boxes: ``{"places", KIND_OPEN: {...}, KIND_EDGE: {...}}``.

    Blank boxes have the middle width and height of the row's boxes, lie on
    the membrane anywhere beside the rows of the image (``blank_places``)
    and are measured like the row's boxes: on the lane profile
    (``profile_background``; ``limited`` when the top and bottom of the row's
    boxes were set by hand), or by ``measure`` when it is given: it takes a
    place and returns its net volume and its "Background from" (the strips
    of version 1.0; a place without a free strip has no value and is left out).
    ``reach`` is how far the baselines of the row may reach (the longer reach
    set by the width of its bands, ``measure.set_baseline_reach``): the blank
    boxes are given the same, so that an empty box is measured as a band of
    the row is.  ``reach_of`` gives the reach of every box of the image, for
    the room they need.  ``group`` is given for a row whose boxes were ended
    between two bands or shortened by hand: the rows above and below a box
    that the box its baseline is found on is taller by
    (``measure.group_box``); the blank boxes get the same.
    The blank boxes are read as the values of the row are
    (``measure.as_measured``): an end at a valley takes the level of the
    membrane beside it, and with ``between_the_lows`` (the row stands beside
    a stronger band and its bands are read between the lows of the lane
    curve itself) so are its blank boxes.  An empty box read another way than
    the bands would say nothing of what a band of the row measures on empty
    membrane.
    They are kept apart by ``box_kind``, and each kind has its ``"count"``,
    ``"median"`` and ``"limit"`` (the ``LIMIT_PERCENTILE``); the last two are
    None with fewer than ``MIN_BLANK_BOXES`` of that kind.
    """
    out: dict[str, Any] = {
        "places": [],
        KIND_OPEN: {"count": 0, "median": None, "limit": None},
        KIND_EDGE: {"count": 0, "median": None, "limit": None},
    }
    if not row_boxes:
        return out
    width = int(round(float(np.median([box[2] for box in row_boxes]))))
    height = int(round(float(np.median([box[3] for box in row_boxes]))))
    # The places keep the room of the usual reach (with that of the longer one
    # hardly a place is left near the rows), and stay clear of every box and
    # of the rows its baseline may reach: a longer baseline of a blank box
    # then ends before it comes to a box.
    places = blank_places(taken, rows_of_boxes, (width, height), reach_of=reach_of)
    above, below = (max(0.0, float(value)) for value in (group or (0.0, 0.0)))
    wide = reach is not None and int(reach) > profile_reach(height + above + below)
    out["places"] = places
    values: dict[str, list[float]] = {KIND_OPEN: [], KIND_EDGE: []}
    for place in places:
        if measure is not None:
            net, source = measure(place)
        else:
            with as_measured():
                measured = profile_background(
                    raw_image,
                    {"rect": place, "to_canvas": to_canvas, "limited": limited,
                     **({"reach": int(reach)} if wide and not limited else {}),
                     **({"between_the_lows": True} if between_the_lows and not limited else {}),
                     **({"group": (place[1] - above, place[1] + place[3] + below)}
                        if above or below else {})},
                    light_on_dark=light_on_dark,
                )
            net, source = measured["net"], measured["source"]
        if net is not None:
            values[box_kind(source)].append(round(float(net), 3))
    for kind, found in values.items():
        out[kind]["count"] = len(found)
        if len(found) >= MIN_BLANK_BOXES:
            out[kind]["median"] = round(float(np.median(found)), 3)
            out[kind]["limit"] = round(float(np.percentile(found, LIMIT_PERCENTILE)), 3)
    return out


def tier_of(net: float | None, limit: float | None) -> str | None:
    """What the blank says of a measured value: one of the ``TIER_`` texts.

    None without a value or without a limit.
    """
    if net is None or limit is None:
        return None
    if float(net) <= float(limit):
        return TIER_NOT_ABOVE
    if float(net) < CAUTION_TIMES * float(limit):
        return TIER_CAUTION
    return TIER_ABOVE


def apply_blank(measurements: list[dict[str, Any]], blank: dict[str, Any]) -> None:
    """Say of the measured boxes of one row how they stand to its blank, in place.

    No value is changed.  Every box gets ``"Blank median"``,
    ``"Blank limit"``, ``"Blank boxes"`` and ``"Blank note"`` (why there is
    no limit, else None), from the blank boxes of its own kind
    (``box_kind``).  With a limit, ``"Blank tier"`` is one of the ``TIER_``
    texts (``tier_of``) and ``"Below blank"`` says whether the box measured
    no more than the limit: it cannot be told from empty membrane.
    """
    for m in measurements:
        own = blank.get(box_kind(m.get("Background from"))) or {}
        median, limit = own.get("median"), own.get("limit")
        count = int(own.get("count") or 0)
        net = m.get("Net IntDen")
        m["Blank boxes"] = count
        m["Blank median"] = median
        m["Blank limit"] = limit
        m["Blank tier"] = tier_of(net, limit)
        m["Blank note"] = (
            None if limit is not None else NO_LIMIT.format(count=count, needed=MIN_BLANK_BOXES)
        )
        m["Below blank"] = None if m["Blank tier"] is None else m["Blank tier"] == TIER_NOT_ABOVE
