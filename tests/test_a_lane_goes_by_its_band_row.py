"""A lane that shows the end of its band less clearly than the lanes beside it is boxed as its band row shows.

The lanes of a band row hold the same band: its top lies on a line across
the lanes, and it ends about as many rows from that top in every lane.  On
the tail of a strong band one lane of a row may not show this by itself: the
low under its band is too small to stand clear of the grain, and the curve
falls on after it (what follows has no top of its own there).  Read lane by
lane, its box runs on to the end of that fall: twice as tall as the boxes
beside it, and its value several times theirs.

In a region dragged by hand such a box goes by its band row: it is ended at
the row where its own curve stops falling, where the other lanes end their
band.
"""
from __future__ import annotations

from unittest.mock import patch

import numpy as np

from PySide6.QtCore import QRectF

from core import box_fit, measure
from core.box_fit import one_band_in_the_box
from test_band_ends_at_the_nearest_low import BAND_Y, LANE_GAP, LANE_WIDTH, LEFT
from test_quantify_flow import FlowCase
from test_same_boxes_however_dragged import slanted

LANES = 6
#: The noise of a pixel that the rules are told of: that of a grainy scan.
#: The made-up image itself is less grainy, so that a low or a top too small
#: for the grain of the scan is not lost in the grain of the test.
NOISE = 40.0
IMAGE_NOISE = 4.0


def by_rows(first: int, values) -> dict[int, float]:
    """Counts above the membrane, row by row from ``first`` (rows from the top of the band)."""
    return {first + number: float(value) for number, value in enumerate(values)}


#: A band on the tail of a strong band: a low 2 rows above its top, one 4
#: rows below it, and a smaller top after that.
BAND = by_rows(-9, (
    2000, 1800, 1620, 1460, 1320, 1200, 1110, 1060, 1150, 1260, 1130, 930, 800, 760,
    820, 870, 810, 700, 560, 420, 290, 180, 90, 30, 0,
))
#: The same band where nothing with a top of its own follows: 4 rows below
#: the top the fall stops for a row (a rise of a count on the smoothed
#: curve) and then goes on down to the membrane.
FALLS_ON = {**BAND, **by_rows(4, (740, 770, 775, 700, 600, 480, 360, 250, 150, 70, 20, 0))}
#: That stop 3 rows further from the top: not where the other lanes end.
FALLS_ON_LATER = {**BAND, **by_rows(3, (810, 790, 770, 750, 720, 745, 748, 640, 500, 350, 200, 80, 0))}
STRENGTHS = (1.0, 0.8, 1.3, 0.9, 1.15, 0.7)


def band_row(shapes, *, strong_above=True, seed=0, lanes=LANES):
    """Lanes under a strong band, each with the shape given for it; where each lane begins.

    Without the strong band the tail it leaves is taken away too: above the
    band the lane is as high as at the low before the band, and no higher.
    """
    rng = np.random.default_rng(seed)
    width = LEFT + lanes * (LANE_WIDTH + LANE_GAP) + 10
    image = 3000.0 + rng.normal(0.0, IMAGE_NOISE, (130, width))
    at = np.arange(image.shape[0], dtype=float)[:, None]
    lefts = []
    for index in range(lanes):
        left = LEFT + index * (LANE_WIDTH + LANE_GAP)
        shape = shapes[index]
        strength = STRENGTHS[index] if shape is BAND else 1.0
        for offset, value in shape.items():
            if not strong_above and offset < -2:
                value = shape[-2]
            image[BAND_Y + offset, left:left + LANE_WIDTH] += strength * value
        if strong_above:
            image[:, left:left + LANE_WIDTH] += 30000.0 * np.exp(-0.5 * ((at - (BAND_Y - 14)) / 2.2) ** 2)
        lefts.append(float(left))
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), lefts


def boxes_at(lefts, spans) -> list[tuple]:
    """A box in every lane, from the first to the last of the rows given (from the top of the band)."""
    return [
        (left, float(BAND_Y + first), float(LANE_WIDTH), float(last - first + 1))
        for left, (first, last) in zip(lefts, spans)
    ]


def rows(boxes) -> list[tuple[int, int]]:
    """First and last row of every box, from the top of the band."""
    return [(int(box[1]) - BAND_Y, int(box[1] + box[3]) - 1 - BAND_Y) for box in boxes]


def measured(image, boxes, rows_of=None) -> list[dict]:
    rows_of = [1] * len(boxes) if rows_of is None else rows_of
    found, _specs = box_fit._measured(
        image, boxes, rows_of, noise=NOISE, light_on_dark=True, to_canvas=None,
    )
    return found


def with_one(odd, lane: int, lanes=LANES) -> list:
    """``BAND`` in every lane but one."""
    return [odd if index == lane else BAND for index in range(lanes)]


# ── A low too small for the grain ────────────────────────────────────────────


def test_a_box_is_ended_at_a_low_too_small_for_the_grain_where_its_band_row_ends():
    alike = dict(noise=NOISE, row_agrees=True)
    for seed in range(4):
        for lane in (0, 2, LANES - 1):
            image, lefts = band_row(with_one(FALLS_ON, lane), seed=seed)
            # As Detect Band leaves them, lane by lane: every box from low to
            # low, and that of the odd lane down to where its fall ends.
            spans = [(-2, 15) if index == lane else (-2, 4) for index in range(LANES)]
            boxes = boxes_at(lefts, spans)
            before = measured(image, boxes)
            assert all(one["kinds"] == (measure.ANCHOR_VALLEY, measure.ANCHOR_VALLEY) for one in before)
            # The stop is too small to be named as the place where the band ends.
            assert before[lane]["inner"] == (None, None)
            assert before[lane]["rows"][1] >= BAND_Y + 15

            cut = one_band_in_the_box(image, boxes, [1] * LANES, **alike)
            assert rows(cut) == [(-2, 4)] * LANES, (seed, lane)
            assert [(box[0], box[2]) for box in cut] == [(box[0], box[2]) for box in boxes]
            after = measured(image, cut)
            assert after[lane]["kinds"] == (measure.ANCHOR_VALLEY, measure.ANCHOR_VALLEY)
            assert after[lane]["rows"] == (BAND_Y - 2, BAND_Y + 4)
            assert after[lane]["net"] > 0
            # The other boxes are as they were, and nothing changes when it is done again.
            assert [cut[index] for index in range(LANES) if index != lane] == [
                boxes[index] for index in range(LANES) if index != lane
            ]
            assert one_band_in_the_box(image, cut, [1] * LANES, **alike) == cut


def test_the_box_then_reads_what_the_boxes_beside_it_read():
    image, lefts = band_row(with_one(FALLS_ON, 2))
    boxes = boxes_at(lefts, [(-2, 4), (-2, 4), (-2, 15), (-2, 4), (-2, 4), (-2, 4)])
    cut = one_band_in_the_box(image, boxes, [1] * LANES, noise=NOISE, row_agrees=True)
    after = measured(image, cut)
    # The band of the odd lane is as strong as that of the first lane.
    assert 0.9 < after[2]["net"] / after[0]["net"] < 1.25
    # Over the taller box the same band read half as much again, or nothing
    # at all (the line to the far low lying above the curve), by the grain.
    by_seed = []
    for seed in range(6):
        image, lefts = band_row(with_one(FALLS_ON, 2), seed=seed)
        by_seed.append(measured(image, boxes_at(lefts, [(-2, 4), (-2, 4), (-2, 15), (-2, 4), (-2, 4), (-2, 4)]))[2]["net"])
    assert max(by_seed) > 1.4 * after[2]["net"] and min(by_seed) < 0.7 * after[2]["net"]


def test_such_a_low_ends_a_box_only_where_its_band_row_shows_it_together():
    alike = dict(noise=NOISE, row_agrees=True)
    tall = [(-2, 4), (-2, 4), (-2, 15), (-2, 4), (-2, 4), (-2, 4)]

    # Whole-image Detect Band does not ask the row: the box stays.
    image, lefts = band_row(with_one(FALLS_ON, 2))
    boxes = boxes_at(lefts, tall)
    assert one_band_in_the_box(image, boxes, [1] * LANES, noise=NOISE) == boxes
    # A band row that is fixed stays as it is.
    assert one_band_in_the_box(image, boxes, [1] * LANES, fixed_rows=[1], **alike) == boxes
    # Every box a band row of its own: no row to go by.
    assert one_band_in_the_box(image, boxes, list(range(LANES)), **alike) == boxes

    # Half of the lanes fall on like this one: the row does not show one low together.
    image, lefts = band_row([FALLS_ON, BAND, FALLS_ON, BAND, FALLS_ON, BAND])
    boxes = boxes_at(lefts, [(-2, 15), (-2, 4), (-2, 15), (-2, 4), (-2, 15), (-2, 4)])
    assert one_band_in_the_box(image, boxes, [1] * LANES, **alike) == boxes

    # The fall stops, but not where the other lanes end their band.
    image, lefts = band_row(with_one(FALLS_ON_LATER, 2))
    boxes = boxes_at(lefts, tall)
    assert rows(one_band_in_the_box(image, boxes, [1] * LANES, **alike))[2] == (-2, 15)

    # A band row that is not beside a stronger band keeps the line under all that a box holds.
    image, lefts = band_row(with_one(FALLS_ON, 2), strong_above=False)
    boxes = boxes_at(lefts, tall)
    assert measured(image, boxes)[2]["rows"][1] >= BAND_Y + 15
    assert one_band_in_the_box(image, boxes, [1] * LANES, **alike) == boxes


def test_a_box_a_row_past_its_low_is_not_ended_by_the_row_where_the_curve_does_not_fall_on():
    # The rule is for a curve that stops falling and then falls on.  A box
    # that only reaches a row past the low of its band, onto the rise that
    # follows it (the tail of the strong band above, or the next band below),
    # ends in a valley: nothing follows inside it that could be measured
    # together with its band.  It is left to the rules that hold a box to
    # its baseline (cutting it back may move the baseline of a short box).
    alike = dict(noise=NOISE, row_agrees=True)
    for lane in (0, 3):
        image, lefts = band_row([BAND] * LANES)
        above = boxes_at(lefts, [(-3, 4) if index == lane else (-2, 4) for index in range(LANES)])
        assert one_band_in_the_box(image, above, [1] * LANES, **alike) == above
        below = boxes_at(lefts, [(-2, 5) if index == lane else (-2, 4) for index in range(LANES)])
        assert one_band_in_the_box(image, below, [1] * LANES, **alike) == below
    # ... and a stop after which the curve comes down by less than its grain
    # can tell (``measure.STEP_GRAIN`` times the grain) is no place to end a
    # box either: inside the box nothing clear follows it.
    clear = measure.STEP_GRAIN * measure.profile_grain(
        np.empty(0), np.empty(0), noise=NOISE, width=float(LANE_WIDTH),
    )
    others = [(2, 4)] * (LANES - 1)
    for after_the_stop, ended in (
        ((770, 775, 765, 760), None),            # stays level
        ((770, 775, 750, 745), None),            # comes down 8 counts: less than the grain can tell
        ((770, 775, 700, 600), BAND_Y + 4),      # falls on
    ):
        shape = {**BAND, **by_rows(4, (740,) + after_the_stop)}
        image, lefts = band_row(with_one(shape, 2))
        box = boxes_at(lefts, [(-2, 7)] * LANES)[2]
        rows_of_box, smooth = box_fit._smoothed_lane(image, box, None, True, 1)
        level = dict(zip((int(row) for row in rows_of_box), smooth))
        fall = level[BAND_Y + 4] - min(level[BAND_Y + offset] for offset in (5, 6, 7))
        assert (fall >= clear) == (ended is not None), (after_the_stop, fall, clear)
        found = box_fit._low_with_the_row(image, box, None, True, others, LANES, noise=NOISE)
        assert found == (None, ended), after_the_stop


def test_a_box_whose_top_is_not_on_the_line_of_its_row_is_not_ended_by_the_row():
    # The box of the odd lane lies 5 rows lower, on what follows the band:
    # its top is not that of the band row, so the rows of the others say
    # nothing of where it ends.
    image, lefts = band_row(with_one(BAND, 2))
    boxes = boxes_at(lefts, [(-2, 4), (-2, 4), (4, 15), (-2, 4), (-2, 4), (-2, 4)])
    off = box_fit._off_the_line_of_the_row(image, boxes, [1] * LANES, None, True)
    assert abs(off[2]) >= box_fit.OFF_THE_LINE_ROWS and all(abs(off[index]) < 1 for index in (0, 1, 3, 4, 5))
    assert one_band_in_the_box(image, boxes, [1] * LANES, noise=NOISE, row_agrees=True) == boxes


def test_a_band_row_of_three_lanes_goes_by_the_tops_of_the_other_two():
    image, lefts = band_row(with_one(FALLS_ON, 1, lanes=3), lanes=3)
    boxes = boxes_at(lefts, [(-2, 4), (-2, 15), (-2, 4)])
    cut = one_band_in_the_box(image, boxes, [1] * 3, noise=NOISE, row_agrees=True)
    assert rows(cut) == [(-2, 4)] * 3
    # Two lanes are no row to go by.
    image, lefts = band_row(with_one(FALLS_ON, 1, lanes=2), lanes=2)
    boxes = boxes_at(lefts, [(-2, 4), (-2, 15)])
    assert one_band_in_the_box(image, boxes, [1] * 2, noise=NOISE, row_agrees=True) == boxes


# ── The line of a band row ───────────────────────────────────────────────────


def test_the_line_through_the_tops_is_the_one_that_puts_boxes_back_on_their_row():
    image, lefts = band_row([BAND] * LANES)
    boxes = boxes_at(lefts, [(-2, 4)] * LANES)
    line = box_fit._line_through_the_tops(image, boxes, list(range(LANES)), None, True)
    assert line["tops"] == [float(BAND_Y)] * LANES and all(line["holds"])
    assert line["slope"] == 0.0 and line["level"] == float(BAND_Y)
    assert line["on_the_line"] == list(range(LANES)) and line["off"] == [0.0] * LANES
    # Fewer than four boxes that hold their top: no line.
    assert box_fit._line_through_the_tops(image, boxes[:3], [0, 1, 2], None, True) is None
    on_a_flank = boxes_at(lefts, [(-2, 4), (-2, 4), (-2, 4), (0, 4), (0, 4), (0, 4)])
    assert box_fit._line_through_the_tops(image, on_a_flank, list(range(LANES)), None, True) is None


# ── In the window ────────────────────────────────────────────────────────────


class ALaneGoesByItsBandRowFlowTests(FlowCase):
    def test_only_a_region_dragged_by_hand_is_boxed_by_its_band_row(self) -> None:
        image, right = slanted(0.0)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        window.param_panel.lane_count.setValue(LANES)
        with patch("core.box_fit.one_band_in_the_box", wraps=one_band_in_the_box) as ended:
            window._on_quant_region_drawn(index, QRectF(12, 55, right - 8, 16))
            self._pump(0.1)
            self.assertTrue(ended.called)
            self.assertTrue(all(call.kwargs.get("row_agrees") for call in ended.call_args_list))
            self.assertEqual(len(self._rows(window)[0].measurements), LANES)

            ended.reset_mock()
            window._clear_quant_boxes()
            self._pump(0.05)
            self._detect_all(window)
            self._pump(0.2)
            # Whole-image Detect Band reads every lane by itself, as before.
            self.assertTrue(ended.called)
            self.assertFalse(any(call.kwargs.get("row_agrees") for call in ended.call_args_list))
