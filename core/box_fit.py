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

from core.measure import (
    ANCHOR_SHOULDER, ANCHOR_VALLEY, lane_curve, profile_background, set_baseline_reach,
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

Rect = tuple[float, float, float, float]


def _above_the_baseline(curve: dict[str, Any]) -> tuple[np.ndarray, np.ndarray]:
    """Rows of a lane curve and what stands above the baseline in each, between its two ends."""
    values = np.array(
        [np.nan if value is None else float(value) for value in curve["values"]], dtype=float
    )
    rows = int(curve["first_row"]) + np.arange(len(values))
    end_above, end_below = (int(row) for row in curve["ends"])
    if end_below > end_above:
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
                if found["kinds"][0] == ANCHOR_VALLEY:
                    to_valley_above.append(curve["box"][0] - curve["ends"][0])
                if found["kinds"][1] == ANCHOR_VALLEY:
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
