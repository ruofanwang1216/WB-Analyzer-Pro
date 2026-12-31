"""The same band gets the same box however the region was dragged round it.

A region dragged by hand is a little different every time: a row or two
higher or lower, a few columns wider.  Detect Band reads the rows and columns
of the region, so its first boxes go by the region.  The rules here seat the
boxes on the bands themselves: a box holds the top of its band, runs from the
low on one side of the band to the low on the other (the nearest row of a
flat low), sits on the same band as the rest of its band row, and meets its
neighbour in the valley between two bands that touch.  The window then boxes
the row once more in the region that the boxes themselves give.
"""
from __future__ import annotations

from unittest.mock import patch

import numpy as np

from PySide6.QtCore import QRectF

from core import box_fit, measure
from core.box_fit import (
    MEETING_GAP_BY_HAND, before_the_next_band, beside_a_stronger_band, cut_off_at_an_edge,
    end_where_counting_ends, from_low_to_low, hold_the_top, meet_in_the_valley, off_the_flank,
    off_the_flat, on_the_line_of_the_row, one_band_in_the_box, to_the_end_of_the_band,
    where_the_tail_ends,
)
from gui.main_window_quantify import QuantifyMixin
from test_band_ends_at_the_nearest_low import (
    BAND_Y, HEIGHTS, LANE_GAP, LANE_WIDTH, LEFT, WITH_A_STEP, blot, measured,
)
from test_quantify_flow import FlowCase

NOISE = 10.0
LANES = len(HEIGHTS)


def rows(boxes) -> list[tuple[int, int]]:
    """First and last row of every box."""
    return [(int(box[1]), int(box[1] + box[3]) - 1) for box in boxes]


def at_rows(boxes, first: int, last: int) -> list[tuple]:
    """The boxes with other rows: ``first`` to ``last``."""
    return [(x, float(first), width, float(last - first + 1)) for x, _y, width, _height in boxes]


def seated(image, boxes, rows_of=None, noise=NOISE) -> list[tuple]:
    """The boxes as the window seats them on their bands in a dragged region (rows only)."""
    rows_of = [1] * len(boxes) if rows_of is None else rows_of
    args = dict(noise=noise)
    tall = dict(image_height=float(image.shape[0]), **args)
    boxes = off_the_flank(image, boxes, rows_of, **args)
    boxes = hold_the_top(image, boxes, rows_of, **tall)
    for _round in range(2):
        boxes = one_band_in_the_box(image, boxes, rows_of, **args)
        boxes = end_where_counting_ends(image, boxes, rows_of, **args)
        boxes = off_the_flat(image, boxes, rows_of, **args)
        boxes = end_where_counting_ends(image, from_low_to_low(image, boxes, rows_of, **tall), rows_of, **args)
    return boxes


#: Where Detect Band may first put the boxes of the band row of ``blot``: on
#: the band, short inside it, on its lower flank, on the tail of the band
#: above, over the band and what follows it.
PLACED = (
    (BAND_Y - 4, BAND_Y + 3), (BAND_Y - 1, BAND_Y + 2), (BAND_Y - 2, BAND_Y + 2),
    (BAND_Y, BAND_Y + 2), (BAND_Y + 1, BAND_Y + 5), (BAND_Y + 2, BAND_Y + 7),
    (BAND_Y - 8, BAND_Y + 3), (BAND_Y - 7, BAND_Y + 12), (BAND_Y - 6, BAND_Y + 2),
    (BAND_Y - 3, BAND_Y + 10),
)


# ── A band row beside a stronger band ────────────────────────────────────────


def test_a_band_row_under_a_strong_band_is_known_as_one_beside_a_stronger_band():
    image, boxes = blot(WITH_A_STEP)
    assert beside_a_stronger_band(image, boxes, [1] * LANES, noise=NOISE) == {1}
    alone, boxes = blot(WITH_A_STEP, strong_above=False)
    assert beside_a_stronger_band(alone, boxes, [1] * LANES, noise=NOISE) == set()
    assert beside_a_stronger_band(image, [], [], noise=NOISE) == set()


def test_wherever_the_boxes_were_first_placed_they_end_at_the_same_two_lows():
    image, boxes = blot(WITH_A_STEP)
    results = []
    for first, last in PLACED:
        placed = seated(image, at_rows(boxes, first, last))
        found, _rois = measured(image, placed)
        results.append((rows(placed), [round(one["net"]) for one in found]))
        # From the valley above the band to the step below it, in every lane.
        assert all(one["kinds"] == (measure.ANCHOR_VALLEY, measure.ANCHOR_STEP) for one in found)
        assert all(one["rows"] == box for one, box in zip(found, rows(placed)))
    assert all(result == results[0] for result in results)
    # As they were first placed the same bands read 2.6 times apart.
    as_placed = [measured(image, at_rows(boxes, first, last))[0][0]["net"] for first, last in PLACED]
    assert max(as_placed) / min(as_placed) > 2.0


def test_a_box_reaches_the_low_beside_its_band_and_no_further():
    image, boxes = blot(WITH_A_STEP)
    tall = dict(noise=NOISE, image_height=float(image.shape[0]))
    low = at_rows(boxes, BAND_Y - 1, BAND_Y + 2)
    # Too low a box to see the valley above its band: its baseline ends at a foot.
    assert measured(image, low)[0][0]["kinds"][0] == measure.ANCHOR_TANGENT
    reached = from_low_to_low(image, low, [1] * LANES, **tall)
    assert rows(reached) == [(BAND_Y - 5, BAND_Y + 3)] * LANES
    assert from_low_to_low(image, reached, [1] * LANES, **tall) == reached
    # Sides are kept, and a band row that is fixed stays as it is.
    assert [(box[0], box[2]) for box in reached] == [(box[0], box[2]) for box in low]
    assert from_low_to_low(image, low, [1] * LANES, fixed_rows=[1], **tall) == low
    # Not into another box.
    other = [(x, float(BAND_Y - 4), width, 2.0) for x, _y, width, _height in boxes]
    both = from_low_to_low(image, low + other, [1] * LANES + [2] * LANES, **tall)
    assert all(box[1] >= BAND_Y - 2 for box in both[:LANES])
    # A band that is not beside a stronger one keeps the box it was given.
    alone, boxes = blot(WITH_A_STEP, strong_above=False)
    low = at_rows(boxes, BAND_Y - 1, BAND_Y + 2)
    assert from_low_to_low(alone, low, [1] * LANES, **tall) == low


def test_a_box_placed_just_under_the_top_of_its_band_is_made_to_hold_it():
    image, boxes = blot(WITH_A_STEP)
    tall = dict(noise=NOISE, image_height=float(image.shape[0]))
    under = at_rows(boxes, BAND_Y + 1, BAND_Y + 5)
    # Its strongest row is its first: read as a band leaning on a stronger one.
    before, _rois = measured(image, under)
    assert all(one["kinds"][0] == measure.ANCHOR_SHOULDER for one in before)
    held = hold_the_top(image, under, [1] * LANES, **tall)
    after, _rois = measured(image, held)
    assert all(measure.ANCHOR_SHOULDER not in one["kinds"] for one in after)
    for was, now in zip(under, held):
        assert now[1] < was[1] <= now[1] + 3 and now[1] + now[3] == was[1] + was[3]
        assert int(now[1]) < BAND_Y
    assert hold_the_top(image, held, [1] * LANES, **tall) == held
    assert hold_the_top(image, under, [1] * LANES, fixed_rows=[1], **tall) == under
    # On the tail of the band above the curve goes on rising: nothing to hold.
    on_the_tail = at_rows(boxes, BAND_Y - 9, BAND_Y - 6)
    assert hold_the_top(image, on_the_tail, [1] * LANES, **tall) == on_the_tail


def far_strong_band(shape=WITH_A_STEP, rows_between=17, seed=3):
    """The band row of ``blot`` with the strong band further up: a flat low of some rows between them."""
    image, boxes = blot(shape, strong_above=False, seed=seed)
    image = image.astype(np.float64)
    at = np.arange(image.shape[0], dtype=float)[:, None]
    for index in range(LANES):
        left = LEFT + index * (LANE_WIDTH + LANE_GAP)
        image[:, left:left + LANE_WIDTH] += 30000.0 * np.exp(-0.5 * ((at - (BAND_Y - rows_between)) / 2.2) ** 2)
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes


def test_of_a_flat_low_the_row_nearest_the_band_ends_the_box():
    image, boxes = far_strong_band()
    assert beside_a_stronger_band(image, boxes, [1] * LANES, noise=NOISE) == {1}
    args = dict(noise=NOISE)
    seen, shortened = [], 0
    for first in range(BAND_Y - 9, BAND_Y - 3):
        on_the_flat = at_rows(boxes, first, BAND_Y + 3)
        cut = off_the_flat(image, on_the_flat, [1] * LANES, **args)
        assert off_the_flat(image, cut, [1] * LANES, **args) == cut
        assert off_the_flat(image, on_the_flat, [1] * LANES, fixed_rows=[1], **args) == on_the_flat
        seen.append(rows(seated(image, on_the_flat)))
        # Sides and bottoms are kept, and no row of the band is lost.
        for was, now in zip(on_the_flat, cut):
            assert (now[0], now[2], now[1] + now[3]) == (was[0], was[2], was[1] + was[3])
            assert was[1] <= now[1] <= BAND_Y - 3
            shortened += now[1] > was[1]
    # Boxes that began on the flat were ended nearer their band ...
    assert shortened >= 3
    # ... and wherever on the flat a box began, it is seated on the same rows.
    assert all(result == seen[0] for result in seen)
    for first, last in seen[0]:
        assert BAND_Y - 8 <= first <= BAND_Y - 4 and last == BAND_Y + 3
    # A band that is not beside a stronger one is left as it is.
    alone, boxes = blot(WITH_A_STEP, strong_above=False)
    wide = at_rows(boxes, BAND_Y - 9, BAND_Y + 3)
    assert off_the_flat(alone, wide, [1] * LANES, **args) == wide


# ── A lane on another band than the rest of its row ──────────────────────────


def ladder(slant=0.0, lanes=LANES, seed=0):
    """Lanes with three like bands, 7 rows apart; ``slant`` rows lower from lane to lane."""
    rng = np.random.default_rng(seed)
    width = LEFT + lanes * (LANE_WIDTH + LANE_GAP) + 10
    image = 3000.0 + rng.normal(0.0, NOISE, (150, width))
    at = np.arange(image.shape[0], dtype=float)[:, None]
    boxes = []
    for index in range(lanes):
        left = LEFT + index * (LANE_WIDTH + LANE_GAP)
        top = BAND_Y + int(round(slant * index))
        for rung in range(3):
            image[:, left:left + LANE_WIDTH] += 4000.0 * np.exp(-0.5 * ((at - (top + 7 * rung)) / 1.3) ** 2)
        boxes.append((float(left), float(top - 3), float(LANE_WIDTH), 7.0))
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes


def test_a_box_on_the_next_band_of_its_lane_is_put_back_on_the_line_of_its_row():
    for slant in (0.0, 0.6):
        image, boxes = ladder(slant)
        args = dict(noise=NOISE)
        assert on_the_line_of_the_row(image, boxes, [1] * LANES, **args) == boxes
        for lane in (0, 3, LANES - 1):
            x, y, width, height = boxes[lane]
            # One band down, and between two bands (its strongest row is its last).
            for off in (7.0, 4.0):
                moved = list(boxes)
                moved[lane] = (x, y + off, width, height)
                back = on_the_line_of_the_row(image, moved, [1] * LANES, **args)
                assert back == boxes, (slant, lane, off)
            # A fixed band row is left alone.
            moved[lane] = (x, y + 7.0, width, height)
            assert on_the_line_of_the_row(image, moved, [1] * LANES, fixed_rows=[1], **args) == moved


def test_rows_without_a_line_are_left_as_they_are():
    # Three lanes do not make a line.
    image, boxes = ladder(lanes=3)
    moved = [boxes[0], boxes[1], (boxes[2][0], boxes[2][1] + 7.0, boxes[2][2], boxes[2][3])]
    assert on_the_line_of_the_row(image, moved, [1] * 3, noise=NOISE) == moved
    # Half of the lanes on one band and half on the next: neither is the line.
    image, boxes = ladder()
    split = [
        box if lane % 2 else (box[0], box[1] + 7.0, box[2], box[3])
        for lane, box in enumerate(boxes)
    ]
    assert on_the_line_of_the_row(image, split, [1] * LANES, noise=NOISE) == split
    # Not onto a band that another box holds.
    moved = list(boxes)
    moved[2] = (boxes[2][0], boxes[2][1] + 7.0, boxes[2][2], boxes[2][3])
    held = moved + [boxes[2]]
    assert on_the_line_of_the_row(image, held, [1] * LANES + [2], noise=NOISE)[2] == moved[2]


# ── Side to side ─────────────────────────────────────────────────────────────


def touching_bands(seed=0):
    """Six bands that run into each other, with a dip between every two; boxes that stand apart."""
    rng = np.random.default_rng(seed)
    pitch = 30
    image = 3000.0 + rng.normal(0.0, NOISE, (120, LEFT + 6 * pitch + 20))
    yy, xx = np.mgrid[0:image.shape[0], 0:image.shape[1]].astype(float)
    boxes = []
    for index in range(6):
        centre = LEFT + pitch / 2.0 + index * pitch
        image += 5000.0 * np.exp(-0.5 * ((yy - BAND_Y) / 3.0) ** 2) * np.exp(-0.5 * ((xx - centre) / 8.5) ** 2)
        boxes.append((centre - 11.0, float(BAND_Y - 5), 22.0, 10.0))    # 8 columns apart
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes


def test_boxes_that_stand_apart_on_touching_bands_meet_in_the_valley_in_a_dragged_region():
    image, boxes = touching_bands()
    args = dict(noise=NOISE)
    # Whole-image Detect Band: boxes this far apart are left as they are.
    assert meet_in_the_valley(image, boxes, [1] * 6, **args) == boxes
    met = meet_in_the_valley(image, boxes, [1] * 6, gap=MEETING_GAP_BY_HAND, **args)
    line = image[BAND_Y - 5:BAND_Y + 5].mean(axis=0)
    for one, other in zip(met, met[1:]):
        # The two boxes share a side, at the lowest column between the two bands.
        side = one[0] + one[2]
        assert side == other[0]
        centre_one, centre_other = int(one[0] + one[2] / 2), int(other[0] + other[2] / 2)
        lowest = centre_one + int(np.argmin(line[centre_one:centre_other]))
        assert abs(side - lowest) <= 2
    # Tops and bottoms are kept, and so are the outer sides of the row.
    assert [(box[1], box[3]) for box in met] == [(box[1], box[3]) for box in boxes]
    assert met[0][0] == boxes[0][0] and met[-1][0] + met[-1][2] == boxes[-1][0] + boxes[-1][2]
    # Whatever width the boxes had, the shared sides are the same.
    narrow = [(x + 1.0, y, width - 2.0, height) for x, y, width, height in boxes]
    again = meet_in_the_valley(image, narrow, [1] * 6, gap=MEETING_GAP_BY_HAND, **args)
    assert [box[0] for box in again[1:]] == [box[0] for box in met[1:]]


def test_boxes_that_stood_apart_are_not_moved_onto_the_columns_of_each_other():
    image, boxes = touching_bands()
    args = dict(noise=NOISE, gap=MEETING_GAP_BY_HAND)
    # The second box stands to the right of its band, eight columns from the
    # first, which is wider: the lowest point between the two tops lies inside
    # the first box, not between the two.
    first = (boxes[0][0], boxes[0][1], 30.0, boxes[0][3])
    second = (first[0] + 38.0, boxes[1][1], 22.0, boxes[1][3])
    apart = [first, second]
    assert meet_in_the_valley(image, apart, [1, 1], **args) == apart
    # Standing on its band, the same box meets the first one in the valley.
    on_its_band = [boxes[0], boxes[1]]
    met = meet_in_the_valley(image, on_its_band, [1, 1], **args)
    assert met[0][0] + met[0][2] == met[1][0]


# ── Where the region of a band row ends ──────────────────────────────────────

PITCH = 30


def row_of_bands(heights, seed=0):
    """Bands that run into each other, ``PITCH`` columns apart, one for every height."""
    rng = np.random.default_rng(seed)
    image = 3000.0 + rng.normal(0.0, NOISE, (120, LEFT + len(heights) * PITCH + 20))
    yy, xx = np.mgrid[0:image.shape[0], 0:image.shape[1]].astype(float)
    for index, height in enumerate(heights):
        centre = LEFT + PITCH / 2.0 + index * PITCH
        image += height * np.exp(-0.5 * ((yy - BAND_Y) / 3.0) ** 2) * np.exp(-0.5 * ((xx - centre) / 8.5) ** 2)
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16)


def test_the_region_of_a_band_row_ends_before_the_band_of_the_next_lane():
    image = row_of_bands((5000.0, 5000.0, 5000.0, 1800.0, 6500.0, 5000.0))
    rows_read = (BAND_Y - 8.0, BAND_Y + 8.0)
    args = dict(noise=NOISE)
    # A row dragged for its first four lanes.  A lane and four columns beyond
    # the inner side of the fourth box would take in the rise of the fifth
    # band: the region ends where that rise begins, in the valley.
    line = image[BAND_Y - 8:BAND_Y + 8].astype(float).mean(axis=0)

    def lowest_between(lane: int) -> int:
        """The lowest column between the band of a lane (counted from 0) and the next."""
        one = int(LEFT + PITCH / 2 + lane * PITCH)
        return one + int(np.argmin(line[one:one + PITCH]))

    inner = LEFT + 3.0 * PITCH
    valley = lowest_between(3)
    assert valley < inner + PITCH        # nearer the fainter band of the two
    side = before_the_next_band(image, rows_read, (inner, inner + PITCH), inner + PITCH + 4.0, **args)
    assert valley <= side <= valley + 2
    # However far the region would have gone.
    for far in (inner + PITCH + 2.0, inner + PITCH + 9.0):
        assert before_the_next_band(image, rows_read, (inner, inner + PITCH), far, **args) == side
    # The same at the left side, for a row dragged from its third lane on.
    inner = LEFT + 3.0 * PITCH
    valley = lowest_between(1)
    side = before_the_next_band(image, rows_read, (inner, inner - PITCH), inner - PITCH - 4.0, **args)
    assert valley - 1 <= side <= valley + 1
    # Nothing stands beside the last lane of the blot: the region keeps its room.
    inner = LEFT + 5.0 * PITCH
    far = inner + PITCH + 4.0
    assert before_the_next_band(image, rows_read, (inner, inner + PITCH), far, **args) == far
    assert before_the_next_band(image, rows_read, (LEFT + PITCH, LEFT), LEFT - 4.0, **args) == LEFT - 4.0
    # A band of the next lane too faint for Detect Band to take for part of
    # the row does not end the region either.
    faint = row_of_bands((5000.0, 5000.0, 5000.0, 5000.0, 150.0, 0.0))
    inner = LEFT + 3.0 * PITCH
    far = inner + PITCH + 4.0
    assert before_the_next_band(faint, rows_read, (inner, inner + PITCH), far, **args) == far
    # Without the pixel noise nothing can be told: the region as it would have been.
    assert before_the_next_band(image, rows_read, (inner, inner + PITCH), far, noise=0.0) == far


# ── A box over two bands that reads nothing ──────────────────────────────────

#: A small band on the shelf under a strong band, a steep fall after it, and a
#: smaller band on the long low that follows (rows from the top of the band,
#: values above the membrane).
ON_A_SHELF = {
    -8: 3000, -7: 3000, -6: 3000, -5: 2900, -4: 2660, -3: 2800, -2: 3050, -1: 3250, 0: 3300,
    1: 3200, 2: 2900, 3: 2300, 4: 1500, 5: 800, 6: 420, 7: 480, 8: 560, 9: 480, 10: 400,
    11: 350, 12: 300, 13: 260, 14: 230, 15: 200, 16: 180, 17: 150, 18: 170, 19: 200, 20: 230,
    21: 260, 22: 280, 23: 290, 24: 300,
}


#: The same with no low between the two bands: the first runs into the second.
RUN_TOGETHER = {**ON_A_SHELF, 6: 640, 7: 560, 8: 500, 9: 450, 10: 400}


def two_bands_on_a_shelf(seed=0, with_a_low=range(LANES)):
    """Lanes of ``ON_A_SHELF`` under a strong band; one box over both bands, from low to low.

    Only the lanes in ``with_a_low`` show the low between the two bands
    (the others are of ``RUN_TOGETHER``).
    """
    rng = np.random.default_rng(seed)
    width = LEFT + LANES * (LANE_WIDTH + LANE_GAP) + 10
    image = 3000.0 + rng.normal(0.0, NOISE, (150, width))
    at = np.arange(image.shape[0], dtype=float)[:, None]
    boxes = []
    for index in range(LANES):
        left = LEFT + index * (LANE_WIDTH + LANE_GAP)
        strength = 0.8 + 0.08 * index
        image[:, left:left + LANE_WIDTH] += 30000.0 * np.exp(-0.5 * ((at - (BAND_Y - 12)) / 2.2) ** 2)
        for offset, value in (ON_A_SHELF if index in with_a_low else RUN_TOGETHER).items():
            image[BAND_Y + offset, left:left + LANE_WIDTH] += strength * value
        image[BAND_Y + 25:, left:left + LANE_WIDTH] += strength * 300.0
        boxes.append((float(left), float(BAND_Y - 4), float(LANE_WIDTH), 22.0))
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes


def test_a_box_over_two_bands_that_reads_nothing_is_still_ended_at_the_foot_of_the_first():
    image, boxes = two_bands_on_a_shelf()
    found, _rois = measured(image, boxes)
    # The line from the low above the first band to the low under the second
    # lies above most of what is between them: nothing is counted.
    assert all(one["net"] < 0 for one in found)
    cut = one_band_in_the_box(image, boxes, [1] * LANES, noise=NOISE)
    after, _rois = measured(image, cut)
    for was, now, one in zip(boxes, cut, after):
        assert now[1] == was[1] and now[3] < was[3]
        assert int(now[1] + now[3]) - 1 <= BAND_Y + 7      # the low between the two bands
        assert one["net"] > 0
    assert one_band_in_the_box(image, cut, [1] * LANES, noise=NOISE) == cut


def test_a_box_is_ended_between_two_bands_only_where_the_lanes_of_its_row_show_the_low_together():
    alike = dict(noise=NOISE, row_agrees=True)
    low = BAND_Y + 7
    # Every lane shows the low: every box ends there, as without asking the row.
    image, boxes = two_bands_on_a_shelf()
    cut = one_band_in_the_box(image, boxes, [1] * LANES, **alike)
    assert cut == one_band_in_the_box(image, boxes, [1] * LANES, noise=NOISE)
    assert all(last <= low for _first, last in rows(cut))
    # Four lanes of six show it: those four end there.
    image, boxes = two_bands_on_a_shelf(with_a_low=(0, 1, 2, 4))
    cut = one_band_in_the_box(image, boxes, [1] * LANES, **alike)
    assert [last <= low for _first, last in rows(cut)] == [True, True, True, False, True, False]
    # One lane alone, or half the lanes: not by themselves, though each would be.
    for some in ((2,), (0, 2, 4)):
        image, boxes = two_bands_on_a_shelf(with_a_low=some)
        each = one_band_in_the_box(image, boxes, [1] * LANES, noise=NOISE)
        assert [index for index in range(LANES) if each[index] != boxes[index]] == list(some)
        found, _rois = measured(image, boxes)
        if all(one["net"] > 0 for one in found):
            assert one_band_in_the_box(image, boxes, [1] * LANES, **alike) == boxes


def test_a_box_that_reads_nothing_is_ended_at_its_own_low_whatever_its_row_shows():
    # Half the lanes show the low.  Over both bands a box reads nothing here
    # (the line under the two lies above them), so each such box is ended.
    image, boxes = two_bands_on_a_shelf(with_a_low=(0, 2, 4))
    found, _rois = measured(image, boxes)
    assert all(one["net"] < 0 for one in found)
    cut = one_band_in_the_box(image, boxes, [1] * LANES, noise=NOISE, row_agrees=True)
    assert [index for index in range(LANES) if cut[index] != boxes[index]] == [0, 2, 4]
    after, _rois = measured(image, cut)
    assert all(after[index]["net"] > 0 for index in (0, 2, 4))


# ── Boxes that lean on what lies beyond them ─────────────────────────────────


def test_boxes_that_hold_no_top_of_their_own_are_known_as_cut_off_at_an_edge():
    image, boxes = blot(WITH_A_STEP)
    how = dict(noise=NOISE)
    assert not cut_off_at_an_edge(image, boxes, [1] * LANES, **how)
    assert not cut_off_at_an_edge(image, [], [], **how)
    # On the tail of the strong band above, the lane curve only falls: the
    # strongest row of such a box is its first one.
    on_the_tail = at_rows(boxes, BAND_Y - 9, BAND_Y - 6)
    found, _rois = measured(image, on_the_tail)
    assert all(one["kinds"][0] == measure.ANCHOR_SHOULDER for one in found)
    assert cut_off_at_an_edge(image, on_the_tail, [1] * LANES, **how)
    # Half the boxes are enough, fewer are not.
    assert cut_off_at_an_edge(image, on_the_tail[:3] + boxes[3:], [1] * LANES, **how)
    assert not cut_off_at_an_edge(image, on_the_tail[:2] + boxes[2:], [1] * LANES, **how)
    # Only the band rows that are asked about count.
    both, rows_of = on_the_tail + boxes, [1] * LANES + [2] * LANES
    assert cut_off_at_an_edge(image, both, rows_of, of_rows={1}, **how)
    assert not cut_off_at_an_edge(image, both, rows_of, of_rows={2}, **how)


def test_where_boxes_on_a_tail_come_down_to_the_low_before_the_next_band():
    image, boxes = blot(WITH_A_STEP)
    how = dict(noise=NOISE)
    # Boxes on the tail of the strong band above: it ends in the valley
    # before the faint band, a row above where that band begins.
    for last in (BAND_Y - 6, BAND_Y - 3):
        on_the_tail = at_rows(boxes, BAND_Y - 9, last)
        assert where_the_tail_ends(image, on_the_tail, [1] * LANES, side=0, **how) == BAND_Y - 5
        # They are not cut off at their last rows.
        assert where_the_tail_ends(image, on_the_tail, [1] * LANES, side=1, **how) is None
    # Boxes on their bands lie on no tail; nor do two boxes of six.
    assert where_the_tail_ends(image, boxes, [1] * LANES, side=0, **how) is None
    two = at_rows(boxes, BAND_Y - 9, BAND_Y - 6)[:2] + boxes[2:]
    assert where_the_tail_ends(image, two, [1] * LANES, side=0, **how) is None
    assert where_the_tail_ends(image, [], [], side=0, **how) is None
    # Only the band rows that are asked about count.
    on_the_tail = at_rows(boxes, BAND_Y - 9, BAND_Y - 6)
    both, rows_of = on_the_tail + boxes, [1] * LANES + [2] * LANES
    assert where_the_tail_ends(image, both, rows_of, side=0, of_rows={1}, **how) == BAND_Y - 5
    assert where_the_tail_ends(image, both, rows_of, side=0, of_rows={2}, **how) is None


def test_a_tail_ends_where_a_third_of_the_boxes_cut_off_on_it_end_in_a_valley():
    image, boxes = blot(WITH_A_STEP)
    edge, valley, foot = measure.ANCHOR_SHOULDER, measure.ANCHOR_VALLEY, measure.ANCHOR_TANGENT

    def ends(kinds_and_rows):
        found = [{"kinds": kinds, "rows": rows} for kinds, rows in kinds_and_rows]
        with patch("core.box_fit._measured", return_value=(found, None)):
            return where_the_tail_ends(image, boxes, [1] * len(found), side=0, noise=NOISE)

    # Four boxes of six are cut off at their first rows; two of the four end
    # in a valley, the others at a foot further down: the tail ends in the valley.
    on_a_tail = [((edge, valley), (51, 55)), ((edge, valley), (51, 56)),
                 ((edge, foot), (51, 59)), ((edge, foot), (51, 59))]
    grown = [((foot, valley), (44, 56)), ((foot, foot), (44, 58))]
    assert ends(on_a_tail + grown) == 56
    # One valley among four boxes that are cut off is too few, and so are
    # two boxes of six that are cut off.
    assert ends([on_a_tail[0]] + [on_a_tail[2]] * 3 + grown) is None
    assert ends(on_a_tail[:2] + grown * 2) is None
    # A box that could not be measured is not counted.
    assert ends(on_a_tail + grown + [(None, None)]) == 56


def faint_row_on_a_long_tail():
    """Eight lanes: a strong band with a long tail, and 15 rows under it a faint band row.

    The faint bands are a quarter of the strong one at most, and 7 rows under
    each a fainter one follows.  Where a region dragged round the faint row
    begins, the tail of the strong band is still as high as the faint bands.
    Returns the image and the row of the top of the strong band in each lane
    (that of the faint band is 15 rows lower).
    """
    height, width, lanes = 520, 696, 8
    rng = np.random.default_rng(4186)
    step = (width - 120) / lanes
    across_lane = 0.68 * step
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    signal = np.zeros((height, width))
    tops = []
    for lane, amount in enumerate((1.0, 0.8, 0.6, 0.5, 0.4, 0.3, 0.7, 0.9)):
        cx = 60 + step * (lane + 0.5)
        y = 170 + rng.normal(0, 0.6)
        tops.append(int(round(y - 15)))
        across = 1.0 / (1.0 + np.exp((np.abs(xx - cx) - across_lane / 2.0) / 3.0))
        signal += across * 22000.0 * np.exp(-np.clip(yy - (y - 15), 0, None) / 14.0) * (yy >= y - 15)
        for cy, total, tall in (
            (y, 0.3 * amount, 5.5), (y - 15, 1.2, 7.0), (y + 7, 0.35 * 0.3 * amount, 4.5),
        ):
            one = across * np.exp(-0.5 * ((yy - cy) / (tall / 2.355)) ** 2)
            signal += one * (total * 1.1e7 / one.sum())
    expected = 1500.0 + signal
    image = expected + rng.normal(0, 1, (height, width)) * np.sqrt(expected) * 1.5
    image += rng.normal(0, 40, (height, width))
    return np.clip(np.round(image), 0, 65535).astype(np.uint16), tops


# ── The region that the boxes give ───────────────────────────────────────────


def frames_of(boxes, row=1) -> list[dict]:
    return [
        {"lane_index": lane + 1, "bands": [{"band_rect": QRectF(*box), "row_index": row}]}
        for lane, box in enumerate(boxes)
    ]


class Size:
    def __init__(self, width, height):
        self._size = (float(width), float(height))

    def width(self):
        return self._size[0]

    def height(self):
        return self._size[1]


def test_the_region_round_a_band_row_goes_by_its_boxes_and_not_by_what_was_dragged():
    _image, boxes = blot(WITH_A_STEP)
    size = Size(250, 130)
    region_of = QuantifyMixin._region_round_the_row
    first = region_of(frames_of(boxes), size, QRectF(10, 40, 230, 40))
    assert first is not None
    # Rows to spare above and below the boxes; at the sides a lane (from the
    # middle of one box to the middle of the next) and four columns beyond
    # the inner side of the first and of the last box.
    assert first.top() <= boxes[0][1] - 3 and first.bottom() >= boxes[0][1] + boxes[0][3] + 3
    lane = LANE_WIDTH + LANE_GAP
    assert first.left() == boxes[0][0] + boxes[0][2] - lane - 4
    assert first.right() == boxes[-1][0] + lane + 4
    # However much higher, lower, wider or narrower the region was dragged.
    for dragged in (
        QRectF(12, 30, 226, 60), QRectF(8, 44, 236, 30), QRectF(0, 0, 250, 130),
        QRectF(boxes[0][0] + 6, 40, 150, 40),
    ):
        assert region_of(frames_of(boxes), size, dragged) == first
    # One box a row taller than the rest does not give another region (four lanes or more).
    taller = list(boxes)
    taller[2] = (boxes[2][0], boxes[2][1] - 1.0, boxes[2][2], boxes[2][3] + 1.0)
    assert region_of(frames_of(taller), size, QRectF(10, 40, 230, 40)) == first
    # Nor do the outer sides of the first and the last box, or how wide the boxes are.
    for left, right in ((-5.0, 0.0), (3.0, -2.0), (0.0, 6.0)):
        outer = list(boxes)
        outer[0] = (boxes[0][0] + left, boxes[0][1], boxes[0][2] - left, boxes[0][3])
        outer[-1] = (boxes[-1][0], boxes[-1][1], boxes[-1][2] + right, boxes[-1][3])
        assert region_of(frames_of(outer), size, QRectF(10, 40, 230, 40)) == first
    wider = [boxes[0]] + [(x - 2.0, y, width + 4.0, height) for x, y, width, height in boxes[1:-1]] + [boxes[-1]]
    assert region_of(frames_of(wider), size, QRectF(10, 40, 230, 40)) == first
    # Two boxes have no lane between them to go by: their own sides, hardly wider than what was dragged.
    pair = region_of(frames_of(boxes[:2]), size, QRectF(boxes[0][0] + 6, 40, 60, 40))
    assert pair.left() == boxes[0][0] + 6 - 4 and pair.right() == boxes[1][0] + boxes[1][2] + 4
    # Boxes of two band rows give no region.
    two = frames_of(boxes) + frames_of(at_rows(boxes, 90, 97), row=2)
    assert region_of(two, size, QRectF(10, 40, 230, 80)) is None


def wide_and_narrow_bands(seed=0):
    """Three bands that run into each other: the first and the last wider than the middle one.

    Returns the image and the first and the last column of every band.
    """
    rng = np.random.default_rng(seed)
    spans = ((20, 53), (56, 81), (84, 119))
    image = np.full((90, 150), 3000.0)
    for first, last in spans:
        image[BAND_Y - 5:BAND_Y + 5, first:last + 1] += 6000.0
    # Blurred a little, as bands are.
    for _again in range(2):
        image[:, 1:-1] = (image[:, :-2] + 2.0 * image[:, 1:-1] + image[:, 2:]) / 4.0
        image[1:-1, :] = (image[:-2, :] + 2.0 * image[1:-1, :] + image[2:, :]) / 4.0
    image += rng.normal(0.0, NOISE, image.shape)
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), spans


def test_the_region_of_a_band_row_reaches_the_end_of_an_outermost_band_wider_than_a_lane():
    image, ((first, _a), (second, second_end), (_b, last)) = wide_and_narrow_bands()
    rows_read = (BAND_Y - 9.0, BAND_Y + 9.0)
    how = dict(room=2.0, noise=NOISE)
    # The lane is as wide as the middle band (28 columns).  A lane and four
    # columns beyond the inner side of the first box ends inside the first
    # band, and of the last box inside the last band.
    lane = 28.0
    left = to_the_end_of_the_band(image, rows_read, (54.0, 54.0 - lane), 22.0, **how)
    right = to_the_end_of_the_band(image, rows_read, (83.0, 83.0 + lane), 115.0, **how)
    # The region reaches two columns beyond the end of each band (their
    # sides are blurred by a column or two).
    assert first - 5 <= left <= first - 2, left
    assert last + 1 + 2 <= right <= last + 1 + 5, right
    # A region that holds the band already is left as it is.
    assert to_the_end_of_the_band(image, rows_read, (54.0, 54.0 - lane), 12.0, **how) == 12.0
    assert to_the_end_of_the_band(image, rows_read, (83.0, 83.0 + lane), 128.0, **how) == 128.0
    # So is one that ends on the last faint columns of the band, and a lane without a band.
    for far in (first - 2.0, first - 1.0):
        assert to_the_end_of_the_band(image, rows_read, (54.0, 54.0 - lane), far, **how) == far
    below = (BAND_Y + 12.0, BAND_Y + 28.0)
    assert to_the_end_of_the_band(image, below, (54.0, 54.0 - lane), 22.0, **how) == 22.0
    # The band of the next lane is not followed: where the line rises again, the band has ended.
    inside = to_the_end_of_the_band(image, rows_read, (83.0, 83.0 - lane), second + 6.0, **how)
    assert second - 4 <= inside <= second, inside
    # Dark bands on a light membrane read the same way.
    dark = (65535 - image.astype(np.int64)).astype(np.uint16)
    assert to_the_end_of_the_band(
        dark, rows_read, (54.0, 54.0 - lane), 22.0, light_on_dark=False, **how) == left


def test_the_region_round_a_band_row_holds_its_outermost_bands_to_their_ends():
    image, ((first, first_end), (second, second_end), (third, last)) = wide_and_narrow_bands()
    size = Size(image.shape[1], image.shape[0])
    region_of = QuantifyMixin._region_round_the_row
    boxes = [
        (first - 2.0, BAND_Y - 6.0, 57.0 - first, 12.0),
        (55.0, BAND_Y - 6.0, 28.0, 12.0),
        (83.0, BAND_Y - 6.0, last - 80.0, 12.0),
    ]
    dragged = QRectF(first - 6, BAND_Y - 10, last - first + 12, 20)
    plain = region_of(frames_of(boxes), size, dragged)
    # By the lanes alone the region would end inside the first and the last band.
    assert plain.left() > first and plain.right() < last
    read = region_of(frames_of(boxes), size, dragged, pixels=image, noise=NOISE)
    assert read.left() <= first - 2 and read.right() >= last + 3, read
    assert read.top() == plain.top() and read.bottom() == plain.bottom()
    # The outer sides of the outermost boxes do not count: the same region.
    narrower = [
        (first + 4.0, BAND_Y - 6.0, 51.0 - first, 12.0), boxes[1],
        (83.0, BAND_Y - 6.0, last - 86.0, 12.0),
    ]
    assert region_of(frames_of(narrower), size, dragged, pixels=image, noise=NOISE) == read


def test_the_region_round_some_lanes_of_a_band_row_keeps_to_those_lanes():
    image = row_of_bands((5000.0, 5000.0, 5000.0, 1800.0, 6500.0, 5000.0))
    size = Size(image.shape[1], image.shape[0])
    region_of = QuantifyMixin._region_round_the_row
    boxes = [
        (LEFT + index * PITCH + 1.0, BAND_Y - 5.0, PITCH - 2.0, 10.0) for index in range(4)
    ]
    dragged = QRectF(LEFT - 3, BAND_Y - 9, 4 * PITCH + 6, 18)
    plain = region_of(frames_of(boxes), size, dragged)
    assert plain.right() == boxes[-1][0] + PITCH + 4
    read = region_of(frames_of(boxes), size, dragged, pixels=image, noise=NOISE)
    # The left side has nothing beside it; the right side ends in the valley
    # before the fifth band, which the plain region would have reached into.
    assert read.left() == plain.left() and read.top() == plain.top() and read.bottom() == plain.bottom()
    line = image[BAND_Y - 8:BAND_Y + 8].astype(float).mean(axis=0)
    fourth = int(LEFT + 3.5 * PITCH)
    valley = fourth + int(np.argmin(line[fourth:fourth + PITCH]))
    assert valley <= read.right() <= valley + 2 < plain.right()
    # The last box a few columns nearer the fifth band: the same region.
    nearer = boxes[:-1] + [(boxes[-1][0] + 3.0, boxes[-1][1], boxes[-1][2], boxes[-1][3])]
    assert region_of(frames_of(nearer), size, dragged, pixels=image, noise=NOISE) == read


def test_two_sets_of_boxes_are_on_the_same_bands_when_most_lanes_agree():
    _image, boxes = blot(WITH_A_STEP)
    same = QuantifyMixin._same_band_row
    assert same(frames_of(boxes), frames_of(boxes))
    assert same(frames_of(boxes), frames_of(at_rows(boxes, BAND_Y - 2, BAND_Y + 5)))
    # On the next band down, or the lanes moved over by half a lane: other bands.
    assert not same(frames_of(boxes), frames_of(at_rows(boxes, BAND_Y + 6, BAND_Y + 13)))
    shifted = [(x + LANE_WIDTH * 0.75, y, width, height) for x, y, width, height in boxes]
    assert not same(frames_of(boxes), frames_of(shifted))
    # One lane of six elsewhere is still the same band row; another number of lanes is not.
    one_off = list(boxes)
    one_off[0] = (boxes[0][0], boxes[0][1] + 9.0, boxes[0][2], boxes[0][3])
    assert same(frames_of(boxes), frames_of(one_off))
    assert not same(frames_of(boxes), frames_of(boxes[:-1]))


# ── In the window ─────────────────────────────────────────────────────────────


def slanted(slant=0.7, seed=0, gap=6):
    """The band row of ``blot`` (a faint band with a step under a strong band), lower from lane to lane."""
    rng = np.random.default_rng(seed)
    heights = (1500.0, 2400.0, 5200.0, 3000.0, 4400.0, 3600.0)
    width = LEFT + LANES * (LANE_WIDTH + gap) + 10
    image = 3000.0 + rng.normal(0.0, NOISE, (130, width))
    at = np.arange(image.shape[0], dtype=float)[:, None]
    for index, height in enumerate(heights):
        left = LEFT + index * (LANE_WIDTH + gap)
        top = BAND_Y + int(round(slant * index))
        for offset, share in WITH_A_STEP.items():
            image[top + offset, left:left + LANE_WIDTH] += share * height
        image[:, left:left + LANE_WIDTH] += 30000.0 * np.exp(-0.5 * ((at - (top - 14)) / 2.2) ** 2)
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), LEFT + LANES * (LANE_WIDTH + gap)


def as_placed(self, slot_index, pixels, placed, kept, roi):
    """``_read_with_its_row`` left out: the boxes as the steps before it placed them.

    For the tests below that follow those steps by the regions in which the
    boxes are placed and by made-up answers of ``_cut_off_at_an_edge``: the
    step that reads the band row as a whole places boxes too, and asks too
    (its own tests: ``test_a_band_row_is_read_as_a_whole``).
    """
    return placed


class SameBoxesHoweverDraggedFlowTests(FlowCase):
    def _boxes(self, window) -> list[tuple]:
        return [
            (m["box_x"], m["box_y"], m["box_width"], m["box_height"], round(m["Net IntDen"]),
             m["Background from"])
            for row in self._rows(window) for m in row.measurements
        ]

    def _drag(self, window, region: QRectF) -> list[tuple]:
        window._clear_quant_boxes()
        self._pump(0.05)
        window.param_panel.lane_count.setValue(LANES)
        window._on_quant_region_drawn(window._active_slot_index, region)
        self._pump(0.1)
        return self._boxes(window)

    def test_a_faint_row_under_a_strong_band_is_boxed_the_same_however_it_is_dragged(self) -> None:
        for slant in (0.0, 0.7):
            image, right = slanted(slant)
            window = self._open(image, detect=False)
            seen = []
            for left, top, height in (
                (12, 55, 16), (16, 55, 18), (12, 56, 14), (16, 56, 16), (12, 57, 14), (14, 57, 18),
                (10, 55, 20), (16, 56, 20),
            ):
                placed = self._drag(window, QRectF(left, top, right + 4 - left, height))
                self.assertEqual(len(placed), LANES, (slant, left, top, height))
                seen.append(placed)
            self.assertTrue(all(placed == seen[0] for placed in seen), (slant, seen))
            # Every lane from the valley above its band to the step below it,
            # its value read between the lows of the lane curve itself.
            self.assertEqual(
                {box[5] for box in seen[0]},
                {"lane profile: valley above, step below, between the lows of the lane curve"},
            )
            tops = [box[1] for box in seen[0]]
            self.assertEqual(tops, sorted(tops))
            self.assertEqual(tops[-1] - tops[0], float(round(slant * (LANES - 1))))

    def test_a_row_dragged_for_some_of_its_lanes_keeps_to_those_lanes(self) -> None:
        # Six bands that run into each other; the fourth is faint, the fifth the strongest.
        image = row_of_bands((5000.0, 5000.0, 5000.0, 1800.0, 6500.0, 5000.0))
        window = self._open(image, detect=False)
        line = image[BAND_Y - 8:BAND_Y + 8].astype(float).mean(axis=0)
        fourth = int(LEFT + 3.5 * PITCH)
        valley = fourth + int(np.argmin(line[fourth:fourth + PITCH]))
        seen = []
        for right, top, height in (
            (valley - 1, BAND_Y - 9, 18), (valley + 1, BAND_Y - 9, 18), (valley + 4, BAND_Y - 8, 17),
            (valley + 2, BAND_Y - 10, 20), (valley, BAND_Y - 8, 16),
        ):
            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(4)
            window._on_quant_region_drawn(
                window._active_slot_index, QRectF(LEFT - 3, top, right - (LEFT - 3), height),
            )
            self._pump(0.1)
            placed = self._boxes(window)
            self.assertEqual(len(placed), 4, (right, top, height))
            seen.append(placed)
            # The fourth box stays on the faint fourth band, inside its lane:
            # it does not go over to the stronger band of the fifth lane.
            x, _y, width = placed[3][:3]
            self.assertGreaterEqual(x, LEFT + 3 * PITCH - 4, (right, top, height, placed))
            self.assertLessEqual(x + width, LEFT + 4 * PITCH + 1, (right, top, height, placed))
            self.assertLess(x + width / 2.0, valley - 5, (right, top, height, placed))
        self.assertTrue(all(placed == seen[0] for placed in seen), seen)

    def test_a_region_that_begins_on_the_tail_of_a_strong_band_is_boxed_for_the_band_inside_it(
        self,
    ) -> None:
        image, strong_tops = faint_row_on_a_long_tail()
        window = self._open(image, detect=False)
        # The regions begin on the tail of the strong band, above the low
        # between that band and the faint one.  The tail is higher there than
        # the faint bands, and Detect Band takes it for the main band.
        seen = []
        for top, height in ((162, 16), (161, 17), (163, 15)):
            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(8)
            region = QRectF(52, top, 592, height)
            window._on_quant_region_drawn(window._active_slot_index, region)
            self._pump(0.1)
            placed = self._boxes(window)
            self.assertEqual(len(placed), 8, region)
            for (_x, y, _width, tall, net, background), strong in zip(placed, strong_tops):
                # Every box holds the top of the faint band of its lane,
                # between two ends of its own: none lies on the tail, cut off
                # at the top of the region, and none has gone up to the strong band.
                self.assertLessEqual(y, strong + 15, (region, placed))
                self.assertGreaterEqual(y + tall - 1, strong + 15, (region, placed))
                self.assertGreater(y, strong + 5, (region, placed))
                self.assertLessEqual(tall, 14, (region, placed))
                self.assertNotIn("box edge", background, (region, placed))
                self.assertGreater(net, 0, (region, placed))
            seen.append(placed)
        self.assertTrue(all(placed == seen[0] for placed in seen), seen)

    def test_boxes_on_a_tail_stay_where_the_region_from_the_low_on_gives_no_better_ones(self) -> None:
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        region = QRectF(12, 55, right - 8, 16)
        in_region = QuantifyMixin._boxes_in_region

        def dragged(low, cut_off: list[bool]) -> tuple[list[QRectF], list[tuple]]:
            regions: list[QRectF] = []

            def placing(self, slot_index, pixels, roi, *more):
                regions.append(QRectF(roi))
                placed = in_region(self, slot_index, pixels, roi, *more)
                if len(regions) == 1:
                    # As if Detect Band had told of an adjacent band below.
                    placed["result"]["adjacent_rows"] = [{"row_index": 1, "side": "below"}]
                return placed

            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(LANES)
            with (
                patch.object(QuantifyMixin, "_boxes_in_region", placing),
                patch.object(QuantifyMixin, "_read_with_its_row", as_placed),
                patch("core.box_fit.where_the_tail_ends", return_value=low),
                patch.object(QuantifyMixin, "_cut_off_at_an_edge", side_effect=cut_off),
                patch.object(QuantifyMixin, "_settled_on_the_row", lambda self, i, p, placed, *m: placed),
            ):
                window._on_quant_region_drawn(index, region)
                self._pump(0.1)
            return regions, self._boxes(window)

        # The boxes lie on no tail: the region is read once.
        regions, first = dragged(None, [])
        self.assertEqual(regions, [region])
        # They lie on a tail that ends at row 58: the region is read again from there on.
        regions, again = dragged(58, [False])
        self.assertEqual(regions, [region, QRectF(12, 58, right - 8, 13)])
        # The boxes that gives are cut off as well: the first ones are kept.
        regions, kept = dragged(58, [True])
        self.assertEqual(len(regions), 2)
        self.assertEqual(kept, first)
        # Too little would be left of the region: it is not read again.
        regions, kept = dragged(66, [])
        self.assertEqual(regions, [region])
        self.assertEqual(kept, first)

    def test_boxes_that_are_cut_off_at_an_edge_are_not_placed_again(self) -> None:
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        region = QRectF(12, 55, right - 8, 16)
        in_region = QuantifyMixin._boxes_in_region

        def dragged(cut_off: list[bool]) -> tuple[list[QRectF], list[float]]:
            """The regions the boxes were placed in, and the tops of the boxes that were kept."""
            regions: list[QRectF] = []

            def placing(self, slot_index, pixels, roi, *more):
                regions.append(QRectF(roi))
                placed = in_region(self, slot_index, pixels, roi, *more)
                if len(regions) > 1:
                    # Placed again, the boxes come out a row lower (to tell them apart).
                    for frame in placed["frames"]:
                        for band in frame["bands"]:
                            band["band_rect"] = band["band_rect"].translated(0.0, 1.0)
                return placed

            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(LANES)
            with (
                patch.object(QuantifyMixin, "_boxes_in_region", placing),
                patch.object(QuantifyMixin, "_read_with_its_row", as_placed),
                patch.object(QuantifyMixin, "_cut_off_at_an_edge", side_effect=cut_off),
            ):
                window._on_quant_region_drawn(index, region)
                self._pump(0.1)
            return regions, [box[1] for box in self._boxes(window)]

        # The first boxes are cut off: they are kept, in the region as it was dragged.
        regions, first = dragged([True])
        self.assertEqual(regions, [region])
        self.assertEqual(len(first), LANES)
        # The boxes of the second placing are cut off: the first ones are kept.
        regions, kept = dragged([False, True])
        self.assertEqual(len(regions), 2)
        self.assertEqual(kept, first)
        # Boxes that hold their bands are placed again, and those boxes are taken.
        regions, again = dragged([False] * 8)
        self.assertGreaterEqual(len(regions), 3)
        self.assertTrue(all(now > was for now, was in zip(again, first)), (first, again))
        # The boxes of the third placing are cut off: the region round the
        # second ones did not give them back, so the first ones are kept.
        regions, kept = dragged([False, False, True])
        self.assertEqual(len(regions), 3)
        self.assertEqual(kept, first)

    def test_boxes_stay_where_the_region_round_them_reaches_a_second_band_row(self) -> None:
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        region = QRectF(12, 55, right - 8, 16)
        in_region = QuantifyMixin._boxes_in_region

        def dragged(third: str) -> tuple[list[QRectF], list[float]]:
            """The regions the boxes were placed in, and the tops of the boxes that were kept."""
            regions: list[QRectF] = []

            def placing(self, slot_index, pixels, roi, *more):
                regions.append(QRectF(roi))
                placed = in_region(self, slot_index, pixels, roi, *more)
                for frame in placed["frames"]:
                    for band in frame["bands"]:
                        # Each placing gives boxes a row lower (to tell them apart).
                        band["band_rect"] = band["band_rect"].translated(0.0, len(regions) - 1.0)
                if len(regions) == 3 and third == "two rows":
                    # The region round the second boxes holds another row of bands as well.
                    for frame in placed["frames"]:
                        frame["bands"].append(dict(
                            frame["bands"][0], row_index=2,
                            band_rect=frame["bands"][0]["band_rect"].translated(0.0, 20.0),
                        ))
                return placed

            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(LANES)
            with (
                patch.object(QuantifyMixin, "_boxes_in_region", placing),
                patch.object(QuantifyMixin, "_read_with_its_row", as_placed),
                patch("core.box_fit.where_the_tail_ends", return_value=None),
                patch.object(
                    QuantifyMixin, "_cut_off_at_an_edge",
                    side_effect=[False, False] + [third == "cut off"] * 6,
                ),
            ):
                window._on_quant_region_drawn(index, region)
                self._pump(0.1)
            return regions, [box[1] for box in self._boxes(window)]

        # The third boxes are cut off: the region round the second ones did
        # not give them back, and the first ones are kept.
        regions, first = dragged("cut off")
        self.assertEqual(len(regions), 3)
        self.assertEqual(len(first), LANES)
        # The region round the second boxes reaches a second row of bands:
        # that says nothing against them, and they are the ones kept.
        regions, kept = dragged("two rows")
        self.assertEqual(len(regions), 3)
        self.assertEqual(kept, [top + 1 for top in first])

    def test_a_region_with_two_rows_of_boxes_and_a_tail_is_read_again_from_the_low_on(self) -> None:
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        region = QRectF(12, 55, right - 8, 16)
        in_region = QuantifyMixin._boxes_in_region

        def dragged(adjacent: list[dict]) -> tuple[list[QRectF], int]:
            regions: list[QRectF] = []

            def placing(self, slot_index, pixels, roi, *more):
                regions.append(QRectF(roi))
                placed = in_region(self, slot_index, pixels, roi, *more)
                if len(regions) == 1:
                    # As if Detect Band had boxed the tail that the region
                    # begins on as a row of its own, above the band row.
                    for frame in placed["frames"]:
                        band = {k: v for k, v in frame["bands"][0].items() if k != "group_top"}
                        frame["bands"].append(dict(
                            band, row_index=2, band_rect=band["band_rect"].translated(0.0, -8.0),
                        ))
                    placed["result"]["adjacent_rows"] = adjacent
                return placed

            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(LANES)
            with (
                patch.object(QuantifyMixin, "_boxes_in_region", placing),
                patch.object(QuantifyMixin, "_read_with_its_row", as_placed),
                patch(
                    "core.box_fit.where_the_tail_ends",
                    side_effect=lambda *given, side, **how: 58 if side == 0 else None,
                ),
                patch.object(QuantifyMixin, "_cut_off_at_an_edge", return_value=False),
                patch.object(QuantifyMixin, "_settled_on_the_row", lambda self, i, p, placed, *m: placed),
            ):
                window._on_quant_region_drawn(index, region)
                self._pump(0.1)
            return regions, len(self._boxes(window))

        # The topmost of two rows of boxes lies on a tail that ends at row 58:
        # the region is read again from there on, and one row of boxes is left,
        # whether or not Detect Band also saw a faint band next to a row.
        for adjacent in ([], [{"row_index": 1, "side": "below"}]):
            regions, boxes = dragged(adjacent)
            self.assertEqual(regions, [region, QRectF(12, 58, right - 8, 13)], adjacent)
            self.assertEqual(boxes, LANES, adjacent)

    def test_a_faint_band_next_to_the_row_is_told_of_the_boxes_that_are_kept(self) -> None:
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        region = QRectF(12, 55, right - 8, 16)
        beside = [{"row_index": 1, "side": "below"}]

        def dragged(in_the_drag: bool, in_the_row: bool) -> tuple[bool, str]:
            in_region = QuantifyMixin._boxes_in_region

            def placing(self, slot_index, pixels, roi, *more):
                placed = in_region(self, slot_index, pixels, roi, *more)
                placed["result"]["adjacent_rows"] = list(beside) if in_the_drag else []
                return placed

            def settled(self, slot_index, pixels, placed, *more):
                return dict(placed, result=dict(
                    placed["result"], adjacent_rows=list(beside) if in_the_row else []))

            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(LANES)
            with (
                patch.object(QuantifyMixin, "_boxes_in_region", placing),
                patch.object(QuantifyMixin, "_off_the_tail", lambda self, i, p, placed, *m: placed),
                patch.object(QuantifyMixin, "_settled_on_the_row", settled),
            ):
                window._on_quant_region_drawn(index, region)
                self._pump(0.1)
            return (
                bool(window._quant_state(index)["adjacent"]),
                window._image_panels[index].canvas.notice().text(),
            )

        self.assertEqual(dragged(False, False), (False, ""))
        told = dragged(True, True)
        self.assertTrue(told[0])
        self.assertIn("faint band", told[1])
        # What is told goes by the region that gave the boxes that are kept
        # (the region of the row), not by the region as it was dragged: the
        # same row is told of the same way, and of the boxes that are shown.
        self.assertEqual(dragged(False, True), told)
        self.assertEqual(dragged(True, False), (False, ""))

    def test_a_region_dragged_tightly_gives_the_boxes_of_one_dragged_with_room(self) -> None:
        from test_box_fit import TALL, low_boxes, shares
        from test_known_answer import known_blot
        from core.box_fit import TARGET_SHARE

        image, boxes, _truth = known_blot(**TALL)
        window = self._open(image, detect=False)

        def drag(region: QRectF) -> list[tuple]:
            window._clear_quant_boxes()
            self._pump(0.05)
            window.param_panel.lane_count.setValue(6)
            with patch("core.lane_auto_detect.detect_lanes_in_roi", low_boxes):
                window._on_quant_region_drawn(window._active_slot_index, region)
            self._pump(0.1)
            return [box[:4] for box in self._boxes(window)]

        with_room = drag(QRectF(14, 30, 215, 70))
        self.assertEqual(len(with_room), 6)
        # The band is taller than the region that was dragged: the boxes hold the band.
        for region in (QRectF(14, 53, 215, 14), QRectF(14, 50, 215, 24), QRectF(14, 40, 215, 40)):
            self.assertEqual(drag(region), with_room)
        held = shares(image, with_room)
        self.assertGreaterEqual(float(np.median(held)), TARGET_SHARE - 0.03)

    def _steps_of_a_drag(self, sides) -> list[list[str]]:
        """What a dragged region did to its boxes, pass by pass: "rows", "sides moved", "sides at rest".

        ``sides`` stands in for ``meet_in_the_valley`` (the last step that
        moves the sides of the boxes); "rows" is ``from_low_to_low``, which
        every finding of top and bottom goes through.
        """
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        window.param_panel.lane_count.setValue(LANES)
        passes: list[list[str]] = []
        held = window._hold_the_bands

        def one_pass(*args, **kwargs):
            passes.append([])
            return held(*args, **kwargs)

        def met(pixels, rects, rows_of, **kwargs):
            after = sides(pixels, rects, rows_of, **kwargs)
            moved = [tuple(box) for box in after] != [tuple(box) for box in rects]
            passes[-1].append("sides moved" if moved else "sides at rest")
            return after

        def reached(*args, **kwargs):
            passes[-1].append("rows")
            return from_low_to_low(*args, **kwargs)

        with (
            patch.object(window, "_hold_the_bands", side_effect=one_pass),
            patch("core.box_fit.meet_in_the_valley", side_effect=met),
            patch("core.box_fit.from_low_to_low", side_effect=reached),
        ):
            window._on_quant_region_drawn(window._active_slot_index, QRectF(12, 55, right - 8, 16))
            self._pump(0.1)
        self.assertEqual(len(self._rows(window)[0].measurements), LANES)
        return passes

    def test_top_and_bottom_are_found_once_more_where_the_sides_were_moved_last(self) -> None:
        # A baseline is found in the columns of its box.  Where the sides of
        # the boxes were still moved in the last round, the ends of a
        # baseline may lie a row from where its box ends: top and bottom are
        # found once more, for the sides the boxes then have.
        def never_at_rest(pixels, rects, rows_of, **kwargs):
            return [(x + 0.5, y, width - 1.0, height) for x, y, width, height in rects]

        passes = self._steps_of_a_drag(never_at_rest)
        self.assertTrue(passes)
        for steps in passes:
            self.assertEqual(
                steps,
                ["sides moved", "rows", "sides moved", "rows", "sides moved", "rows"],
            )

    def test_boxes_whose_sides_came_to_rest_are_left_as_they_are(self) -> None:
        passes = self._steps_of_a_drag(meet_in_the_valley)
        self.assertTrue(passes)
        for steps in passes:
            # No pass ends with sides that were moved and rows that were not looked at again.
            self.assertIn(steps[-1], ("rows", "sides at rest"))
            if steps[-1] == "sides at rest":
                self.assertLessEqual(steps.count("rows"), 2)

    def test_include_adjacent_band_keeps_the_boxes_of_the_region_as_it_was_dragged(self) -> None:
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        window.param_panel.lane_count.setValue(LANES)
        with (
            patch.object(QuantifyMixin, "_settled_on_the_row") as settled,
            patch.object(window.param_panel, "include_adjacent_band", return_value=True),
        ):
            window._on_quant_region_drawn(index, QRectF(12, 55, right - 8, 16))
            self._pump(0.1)
            settled.assert_not_called()
