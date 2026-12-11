"""Bands of a row found on the surface of its lanes, not on one curve per lane.

The lane profile (the mean of every row across the box) is what a band is
measured on, but it hides where one band ends and the next begins when two
lie close together: a dip that is clear in some columns and blurred in others
is flattened to a step, or to nothing.  Here every narrow strip of columns of
every lane of a row is read on its own, and the strips vote: a band is a row
on which enough strips, in enough lanes, show a top or a step.

Nothing here changes a measurement.  It says how many bands lie in the boxes
of a row and on which rows, for the notice and the marks on the image.
"""
from __future__ import annotations

from typing import Sequence

import numpy as np

Box = tuple[float, float, float, float]

STRIP_PX = 3           # columns averaged into one strip (a single column is mostly grain)
EDGE_PX = 2            # columns left out at either side of a box (the lane's soft edges)
REACH_ROWS = 3         # rows read above and below the box, to tell a top at its edge
STEP_SHARE = 0.35      # a step: the fall slows to under this share of the falls beside it
BAND_SHARE = 0.4       # a band: this share of all strips of the row mark it (within a row)
BAND_CONTRAST = 1.6    # ... and that many times the share of the rows between two bands
BAND_APART_ROWS = 3    # two bands are at least this many rows apart
TOP_GRAIN = 4.0        # a top stands this many times the grain above the rows around it
STEP_GRAIN = 3.0       # the falls beside a step are each this many times the grain


def _smoothed(profile: np.ndarray) -> np.ndarray:
    if profile.size < 3:
        return profile.astype(np.float64)
    out = profile.astype(np.float64).copy()
    out[1:-1] = (profile[:-2] + 2.0 * profile[1:-1] + profile[2:]) / 4.0
    return out


def strip_marks(profile: np.ndarray, grain: float = 0.0) -> list[int]:
    """Rows of one strip that look like a band: its tops and its steps.

    A top is where the (three-row smoothed) curve rises and then falls.  A
    step is where a fall almost stops and then goes on, or a rise almost stops
    and goes on: a band that sits on the flank of a stronger one.  Either must
    stand clear of the ``grain`` of the strip (the noise left after smoothing).
    """
    smooth = _smoothed(np.asarray(profile, dtype=np.float64))
    count = smooth.size
    if count < 5:
        return []
    tops = [
        index for index in range(1, count - 1)
        if smooth[index] >= smooth[index - 1] and smooth[index] > smooth[index + 1]
        and smooth[index] - smooth[max(0, index - 3):index + 4].min() >= TOP_GRAIN * grain
    ]
    marks = list(tops)
    change = np.diff(smooth)
    for sign in (-1.0, 1.0):        # down a flank, then up a flank
        slope = sign * change
        for index in range(2, slope.size - 2):
            if slope[index] <= 0 or slope[index - 1] <= 0 or slope[index + 1] <= 0:
                continue
            if slope[index] > slope[index - 1] or slope[index] > slope[index + 1]:
                continue
            before = slope[max(0, index - 3):index].max()
            after = slope[index + 1:index + 4].max()
            if slope[index] >= STEP_SHARE * before or slope[index] >= STEP_SHARE * after:
                continue
            if min(before, after) < STEP_GRAIN * grain:
                continue
            row = index if sign < 0 else index + 1
            if all(abs(row - top) > 2 for top in tops):
                marks.append(row)
    return sorted(set(marks))


def lane_votes(image: np.ndarray, box: Box, *, light_on_dark: bool = True) -> np.ndarray | None:
    """Share of the strips of one box that mark each of its rows (top row first)."""
    x, y, width, height = (int(round(float(value))) for value in box)
    rows, columns = image.shape[:2]
    top, bottom = max(0, y - REACH_ROWS), min(rows, y + height + REACH_ROWS)
    left, right = max(0, x + EDGE_PX), min(columns, x + width - EDGE_PX)
    if height < 5 or right - left < STRIP_PX or y < 0 or y + height > rows:
        return None
    lane = image[top:bottom, left:right].astype(np.float64)
    if lane.ndim == 3:
        lane = lane.mean(axis=2)
    if not light_on_dark:
        lane = -lane
    votes = np.zeros(height)
    strips = 0
    curves = [
        lane[:, start:start + STRIP_PX].mean(axis=1)
        for start in range(0, lane.shape[1] - STRIP_PX + 1)
    ]
    # The grain of a strip: what three-row smoothing takes away from it, which
    # is as large as what it leaves of the grain.
    left_over = np.concatenate([(curve - _smoothed(curve))[1:-1] for curve in curves])
    grain = 1.4826 * float(np.median(np.abs(left_over - np.median(left_over))))
    for curve in curves:
        strips += 1
        for mark in strip_marks(curve, grain):
            row = mark + top - y
            if 0 <= row < height:
                votes[row] += 1.0
    return votes / strips if strips else None


def row_votes(
    image: np.ndarray, boxes: Sequence[Box], *, light_on_dark: bool = True,
) -> np.ndarray | None:
    """Share of all strips of a row of boxes that mark each row of the boxes, give or take a row."""
    lanes = [lane_votes(image, box, light_on_dark=light_on_dark) for box in boxes]
    lanes = [votes for votes in lanes if votes is not None]
    if not lanes or len({votes.size for votes in lanes}) != 1:
        return None                      # boxes of unequal height share no rows
    mean = np.mean(lanes, axis=0)
    return np.convolve(mean, np.ones(3), mode="same")


def bands_in_row(
    image: np.ndarray, boxes: Sequence[Box], *, light_on_dark: bool = True,
) -> dict[str, list[int]]:
    """The bands the boxes of one row hold, as rows counted from the top of each box.

    ``{"bands": [...], "divides": [...]}``: the row of every band, strongest
    agreement first found, top to bottom; and between two bands the row on
    which the fewest strips mark anything, where one ends and the next begins.
    A row of boxes with one band gives one entry and no divide.
    """
    votes = row_votes(image, boxes, light_on_dark=light_on_dark)
    if votes is None:
        return {"bands": [], "divides": []}
    peaks = [
        index for index in range(votes.size)
        if votes[index] >= BAND_SHARE
        and (index == 0 or votes[index] >= votes[index - 1])
        and (index == votes.size - 1 or votes[index] > votes[index + 1])
    ]
    # Strongest first; a weaker one counts when it stands apart from those taken.
    taken: list[int] = []
    for peak in sorted(peaks, key=lambda index: -votes[index]):
        apart = True
        for other in taken:
            low, high = sorted((peak, other))
            between = float(votes[low:high + 1].min())
            if high - low < BAND_APART_ROWS or votes[peak] < BAND_CONTRAST * between:
                apart = False
                break
        if apart:
            taken.append(peak)
    taken.sort()
    divides = []
    for first, second in zip(taken, taken[1:]):
        between = votes[first:second + 1]
        lowest = np.flatnonzero(between <= between.min() + 1e-9)
        divides.append(first + int(lowest[len(lowest) // 2]))   # the middle of the lowest stretch
    return {"bands": taken, "divides": divides}
