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
"""
from __future__ import annotations

from typing import Any, Sequence

import numpy as np

from core.measure import ANCHOR_VALLEY, lane_curve, profile_background, set_baseline_reach

#: The share of its band that a box of Detect Band holds, where nothing is in the way.
TARGET_SHARE = 0.80
#: How often the boxes are measured again after they were made taller (the
#: baseline of a taller box can end a little further out).
ROUNDS = 3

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
