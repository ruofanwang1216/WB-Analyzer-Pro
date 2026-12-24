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
  of the row right beside it).  The box holds less than the band; the note
  names the lane, and the user may widen the box.

Qt-free.  Boxes are (x, y, width, height) in the pixels given, each row left
to right.
"""
from __future__ import annotations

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


def bands_wider(
    pixels: np.ndarray,
    rows: Sequence[Sequence[Box]],
    *,
    light_on_dark: bool = True,
    noise: float | None = None,
) -> list[list[tuple[int, int]]]:
    """For each box, how many columns its band goes on past the left and right edge.

    Same shape as ``rows``; ``(0, 0)`` for a box that holds its band from side
    to side.  The band is followed on the mean of the rows of the box, from
    each edge outwards, for as long as it stands ``WIDER_SHARE`` of its top
    above the membrane on that side (the lowest the line falls to within the
    columns looked at); never further than half the way to the next box of
    the row (what lies there may be the neighbour's band), nor than half a
    box width.  Fewer than ``WIDER_PX`` columns do not count, nor does a side
    with fewer than ``2 * WIDER_PX`` columns of room.
    """
    image = band_clarity.to_gray(pixels)
    if noise is None:
        noise = band_clarity.pixel_noise(image) if any(len(row) for row in rows) else 0.0
    height, width = image.shape[:2]
    out: list[list[tuple[int, int]]] = []
    for row in rows:
        boxes = [tuple(float(v) for v in box) for box in row]
        found: list[tuple[int, int]] = []
        for index, (x, y, w, h) in enumerate(boxes):
            y0, y1 = max(0, int(round(y))), min(height, int(round(y + h)))
            x0, x1 = max(0, int(round(x))), min(width, int(round(x + w)))
            if y1 - y0 < 1 or x1 - x0 < 3:
                found.append((0, 0))
                continue
            line = image[y0:y1].astype(np.float64).mean(axis=0)
            if not light_on_dark:
                line = -line
            top_value = float(line[x0:x1].max())
            line_noise = float(noise) / np.sqrt(max(1, y1 - y0))
            others = [b for position, b in enumerate(boxes) if position != index]
            room_left = min([x - (b[0] + b[2]) for b in others if b[0] < x], default=w)
            room_right = min([b[0] - (x + w) for b in others if b[0] > x], default=w)
            sides = []
            for step, start, room in ((-1, x0 - 1, room_left), (1, x1, room_right)):
                # Looked at as far as half the way to the next box, or half a box width.
                reach = int(min(max(0.0, room) / 2.0, w / 2.0))
                columns = [start + step * n for n in range(reach) if 0 <= start + step * n < width]
                if len(columns) < 2 * WIDER_PX:
                    sides.append(0)          # no room to tell the band from the membrane beside it
                    continue
                # The membrane on this side: the lowest the line falls to there.
                floor = float(min(line[column] for column in columns))
                top = top_value - floor
                if top <= 0 or top < SECOND_BAND_NOISE * line_noise:
                    sides.append(0)
                    continue
                level = floor + WIDER_SHARE * top
                count = 0
                for column in columns:
                    if line[column] < level:
                        break
                    count += 1
                # A band that never falls within the room looked at is a smear or a
                # neighbour, not this band going on.
                sides.append(count if WIDER_PX <= count < len(columns) else 0)
            found.append((sides[0], sides[1]))
        out.append(found)
    return out
