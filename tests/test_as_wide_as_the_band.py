"""A box of Detect Band is as wide as its band: a side goes out to the end of a band that goes on past it.

A box that ends on the flank of its band reads the band low by the part
outside, and the note "Band wider than its box" names it.  Detect Band moves
such a side out to the end of the band (``box_fit.as_wide_as_the_band``),
by the test the note itself makes (``box_notes.goes_on_past``): on the line
across the band, over the baseline the box is measured with.
"""
from __future__ import annotations

import unittest

import numpy as np
from PySide6.QtCore import QRectF
from scipy.ndimage import gaussian_filter

from core import box_notes
from core.band_clarity import pixel_noise
from core.box_fit import END_SHARE, as_wide_as_the_band
from core.measure import profile_background
from test_quantify_flow import FlowCase

BAND_ROWS = (36, 42)
TOP = 30000.0
# One band, and a box that ends four columns before the band does.
BAND = (40, 80)
HELD = (30.0, 33.0, 60.0, 12.0)         # holds the band from foot to foot
CUT = (30.0, 33.0, 46.0, 12.0)          # its right side at column 76
SEEDS = range(6)
# Three bands that run into each other (the row of test_meet_in_the_valley).
SPANS = ((20, 53), (55, 81), (84, 118))
TOPS = (30000.0, 34000.0, 38000.0)


def _blot(
    spans=(BAND,), tops=(TOP,), *, seed: int = 0, dark: bool = False, width: int = 140,
    blur=(1.5, 2.2), more=None,
) -> np.ndarray:
    """A 16-bit blot with one row of bands; ``more(image)`` adds anything else before the noise."""
    height = 80
    image = np.zeros((height, width))
    for (left, right), top in zip(spans, tops):
        image[BAND_ROWS[0]:BAND_ROWS[1], left:right] += top
    image = gaussian_filter(image, blur)
    if more is not None:
        more(image)
    image = (60000.0 - image) if dark else (5000.0 + image)
    image += np.random.default_rng(seed).normal(0.0, 300.0, size=(height, width))
    return np.clip(image, 0, 65535).astype(np.uint16)


def _widened(image: np.ndarray, boxes, rows=None, **more):
    rows = [1] * len(boxes) if rows is None else list(rows)
    return as_wide_as_the_band(image, image, boxes, rows, noise=pixel_noise(image), **more)


def _baselines(image: np.ndarray, boxes, light_on_dark: bool = True):
    """What each box is measured with: the level of its baseline and its two rows."""
    found = [profile_background(image, {"rect": box}, light_on_dark=light_on_dark) for box in boxes]
    return [(one["level"], one["rows"]) for one in found]


def _note(image: np.ndarray, boxes, light_on_dark: bool = True):
    return box_notes.bands_wider(
        image, [boxes], light_on_dark=light_on_dark,
        baselines=[_baselines(image, boxes, light_on_dark)],
    )[0]


class AsWideAsTheBandTests(unittest.TestCase):
    def test_a_side_goes_out_to_the_end_of_the_band(self) -> None:
        for seed in SEEDS:
            image = _blot(seed=seed)
            (x, y, width, height), = _widened(image, [CUT])
            # The band ends at column 80, its foot two or three columns on.
            self.assertTrue(BAND[1] <= x + width <= BAND[1] + 4, (seed, x, width))
            # The side that held its band, the top and the bottom are as they were.
            self.assertEqual((x, y, height), (CUT[0], CUT[1], CUT[3]), seed)

    def test_the_note_names_the_box_before_and_not_after(self) -> None:
        for seed in SEEDS:
            image = _blot(seed=seed)
            left, right = _note(image, [CUT])[0]
            self.assertEqual(left, 0, seed)
            self.assertGreaterEqual(right, box_notes.WIDER_PX, seed)
            self.assertEqual(_note(image, _widened(image, [CUT])), [(0, 0)], seed)

    def test_the_wider_box_reads_what_a_box_round_the_whole_band_reads(self) -> None:
        for seed in SEEDS:
            image = _blot(seed=seed)
            true = TOP * (BAND_ROWS[1] - BAND_ROWS[0]) * (BAND[1] - BAND[0])
            net = lambda box: profile_background(image, {"rect": box})["net"]  # noqa: E731
            self.assertLess(net(CUT), 0.93 * true, seed)
            wider, = _widened(image, [CUT])
            self.assertLessEqual(abs(net(wider) - true), 0.02 * true, (seed, wider))
            self.assertLessEqual(abs(net(wider) - net(HELD)), 0.01 * true, (seed, wider))

    def test_a_side_half_way_down_the_flank_goes_out_to_the_foot(self) -> None:
        # A box from the first to the last column of the band: either side lies where the
        # band is half way down, and one or two columns of flank lie past it.
        nominal = (float(BAND[0]), 33.0, float(BAND[1] - BAND[0]), 12.0)
        true = TOP * (BAND_ROWS[1] - BAND_ROWS[0]) * (BAND[1] - BAND[0])
        net = lambda image, box: profile_background(image, {"rect": box})["net"]  # noqa: E731
        for seed in SEEDS:
            image = _blot(seed=seed)
            self.assertLess(net(image, nominal), 0.965 * true, seed)
            (x, y, width, height), = _widened(image, [nominal])
            self.assertTrue(BAND[0] - 4 <= x <= BAND[0] - 2, (seed, x))
            self.assertTrue(BAND[1] + 2 <= x + width <= BAND[1] + 4, (seed, x, width))
            self.assertEqual((y, height), nominal[1::2], seed)
            self.assertLessEqual(abs(net(image, (x, y, width, height)) - true), 0.015 * true, seed)

    def test_both_sides_of_one_box(self) -> None:
        both = (44.0, 33.0, 32.0, 12.0)     # four columns short at either end
        for seed in SEEDS:
            (x, _y, width, _h), = _widened(_blot(seed=seed), [both])
            self.assertTrue(BAND[0] - 4 <= x <= BAND[0], (seed, x))
            self.assertTrue(BAND[1] <= x + width <= BAND[1] + 4, (seed, x, width))

    def test_dark_bands_on_a_light_ground(self) -> None:
        for seed in SEEDS:
            image = _blot(seed=seed, dark=True)
            (x, _y, width, _h), = _widened(image, [CUT], light_on_dark=False)
            self.assertTrue(BAND[1] <= x + width <= BAND[1] + 4, (seed, x, width))
            self.assertEqual(_note(image, [(x, CUT[1], width, CUT[3])], light_on_dark=False), [(0, 0)], seed)

    def test_a_box_that_holds_its_band_stays(self) -> None:
        for seed in SEEDS:
            image = _blot(seed=seed)
            self.assertEqual(_widened(image, [HELD]), [HELD], seed)
            self.assertEqual(_note(image, [HELD]), [(0, 0)], seed)

    def test_a_side_goes_to_the_end_of_its_band_also_past_half_the_way_to_the_next_box(self) -> None:
        spans, tops = ((20, 60), (76, 110)), (TOP, TOP)
        first = (12.0, 33.0, 44.0, 12.0)            # ends at 56, four columns short
        second = (64.0, 33.0, 54.0, 12.0)           # eight columns on: its band begins at 76
        for seed in SEEDS:
            image = _blot(spans, tops, seed=seed)
            self.assertGreaterEqual(_note(image, [first, second])[0][1], box_notes.WIDER_PX, seed)
            one, other = _widened(image, [first, second])
            self.assertEqual(other, second, seed)
            self.assertEqual(one[0], first[0], seed)
            # The band ends at column 60, its foot two or three columns on: more than
            # half of the eight columns between the two boxes, and no more than those.
            self.assertTrue(62.0 <= one[0] + one[2] <= 64.0, (seed, one))
            self.assertEqual(_note(image, [one, other]), [(0, 0), (0, 0)], seed)

    def test_a_band_still_coming_down_at_the_next_box_goes_as_far_as_that_box(self) -> None:
        spans, tops = ((20, 60), (76, 110)), (TOP, TOP)
        first = (12.0, 33.0, 44.0, 12.0)            # ends at 56, four columns short
        second = (62.0, 33.0, 56.0, 12.0)           # begins on the flank of the first band
        for seed in SEEDS:
            image = _blot(spans, tops, seed=seed)
            # Whether the line in the last column before the next box is a little over or
            # under a quarter of the top is a matter of the noise: the answer is not.
            self.assertEqual(_widened(image, [first, second]), [(12.0, 33.0, 50.0, 12.0), second], seed)

    def test_too_little_room_before_the_next_box_says_nothing(self) -> None:
        spans, tops = ((20, 60), (76, 110)), (TOP, TOP)
        first = (12.0, 33.0, 44.0, 12.0)            # ends at 56, four columns short
        second = (59.0, 33.0, 59.0, 12.0)           # three columns on
        for seed in SEEDS:
            self.assertEqual(_widened(_blot(spans, tops, seed=seed), [first, second]), [first, second], seed)

    def test_two_boxes_with_a_gap_meet_at_the_lowest_point_between_their_bands(self) -> None:
        # Two bands that run into each other (the valley at column 54), a box on each that
        # ends well before it: both sides go to the valley, and the boxes do not overlap.
        first, second = (14.0, 33.0, 34.0, 12.0), (60.0, 33.0, 26.0, 12.0)
        for seed in SEEDS:
            image = _blot(SPANS[:2], TOPS[:2], seed=seed)
            one, other = _widened(image, [first, second])
            self.assertEqual((one[0], other[0] + other[2]), (first[0], second[0] + second[2]), seed)
            self.assertLessEqual(one[0] + one[2], other[0], (seed, one, other))
            self.assertLessEqual(abs(one[0] + one[2] - 54.0), 1.5, (seed, one))
            self.assertLessEqual(abs(other[0] - 54.0), 1.5, (seed, other))

    def test_two_sides_that_find_ends_past_each_other_meet_half_way(self) -> None:
        # Between the two bands a level stretch at half their height, twelve columns long:
        # each band is followed down to the lowest column of it, and neither box may hold
        # a column the other holds.
        def between(image: np.ndarray) -> None:
            image[BAND_ROWS[0]:BAND_ROWS[1], 50:62] += 0.5 * TOP

        spans, tops = ((20, 50), (62, 92)), (TOP, TOP)
        first, second = (14.0, 33.0, 32.0, 12.0), (66.0, 33.0, 32.0, 12.0)
        for seed in SEEDS:
            image = _blot(spans, tops, seed=seed, more=between)
            one, other = _widened(image, [first, second])
            self.assertLessEqual(one[0] + one[2], other[0], (seed, one, other))
            self.assertEqual(_widened(image, [second, first]), [other, one], seed)
            for box, was in ((one, first), (other, second)):
                self.assertGreaterEqual(box[2], was[2], seed)

    def test_a_side_on_a_level_stretch_before_a_stronger_band_stays(self) -> None:
        # A smear at six tenths of the band from its end to a stronger band.  The line turns
        # up there, but it has not come down from the side of the box to any point on the
        # way: which column of the stretch is the lowest is a matter of the noise.
        def smear(image: np.ndarray) -> None:
            image[BAND_ROWS[0]:BAND_ROWS[1], 50:72] += 0.6 * TOP

        spans, tops = ((20, 50), (72, 104)), (TOP, 1.6 * TOP)
        first, second = (14.0, 33.0, 42.0, 12.0), (76.0, 33.0, 34.0, 12.0)    # the first ends at 56
        for seed in SEEDS:
            image = _blot(spans, tops, seed=seed, more=smear)
            self.assertEqual(_widened(image, [first, second])[0], first, seed)

    def test_a_box_of_another_row_in_its_rows_is_in_the_way_too(self) -> None:
        beside = (80.0, 36.0, 20.0, 12.0)           # another band row, four columns from the side
        apart = (80.0, 60.0, 20.0, 12.0)            # the same box below the rows of the first
        for seed in SEEDS:
            image = _blot(seed=seed)
            # The band is still coming down where that box begins: as far as it, and no further.
            boxes = _widened(image, [CUT, beside], rows=[1, 2], seen=[True, False])
            self.assertEqual(boxes, [(30.0, 33.0, 50.0, 12.0), beside], seed)
            # Past it to the foot of the band where the other box does not share its rows.
            wider = _widened(image, [CUT, apart], rows=[1, 2], seen=[True, False])[0]
            self.assertGreater(wider[0] + wider[2], 80.0, seed)

    def test_never_off_the_image(self) -> None:
        for seed in SEEDS:
            image = _blot(((4, 60),), seed=seed)
            (x, _y, width, _h), = _widened(image, [(6.0, 33.0, 60.0, 12.0)])
            self.assertTrue(0.0 <= x < 6.0, (seed, x))
            self.assertEqual(x + width, 66.0, seed)

    def test_a_band_that_does_not_end_in_the_room_beside_the_box_is_left(self) -> None:
        # A box on the left third of a long band: what goes on beside it is the band itself.
        box = (34.0, 33.0, 20.0, 12.0)
        for seed in SEEDS:
            image = _blot(((40, 110),), seed=seed)
            self.assertEqual(_widened(image, [box]), [box], seed)

    def test_a_flank_that_is_still_coming_down_where_the_room_ends_is_named(self) -> None:
        # A band with long flanks (blurred across), and a box that ends high on the right
        # one: half a box width on, the band has not ended.  Where it ends is not seen, so
        # the side stays, and the note names it, as it did before the boxes were widened.
        box = (54.0, 33.0, 20.0, 12.0)
        for seed in SEEDS:
            image = _blot(seed=seed, blur=(1.5, 8.0))
            self.assertEqual(_widened(image, [box]), [box], seed)
            _left, right = _note(image, [box])[0]
            self.assertGreaterEqual(right, box_notes.WIDER_PX, seed)
            self.assertLess(right, box[2] / 2.0, seed)

    def test_what_stays_level_to_the_end_of_the_room_is_not_named(self) -> None:
        # A smear at four tenths of the band, from the end of the band on along its rows.
        # It stands above the baseline all the way, and never comes down: not this band
        # going on (it could as well be a neighbour without a box).
        def smear(image: np.ndarray) -> None:
            image[BAND_ROWS[0]:BAND_ROWS[1], 76:] += 0.4 * TOP

        for seed in SEEDS:
            image = _blot(seed=seed, more=smear)
            self.assertEqual(_note(image, [HELD]), [(0, 0)], seed)
            self.assertEqual(_widened(image, [HELD]), [HELD], seed)

    def test_a_box_that_holds_three_quarters_of_its_band_is_made_to_hold_it_all(self) -> None:
        # Eight columns of the band and its flank lie past the right side: a third of
        # what the box holds, and so the rest of its band.
        box = (34.0, 33.0, 32.0, 12.0)
        true = TOP * (BAND_ROWS[1] - BAND_ROWS[0]) * 34
        for seed in SEEDS:
            image = _blot(((40, 74),), seed=seed)
            (x, y, width, height), = _widened(image, [box])
            self.assertEqual((x, y, height), (box[0], box[1], box[3]), seed)
            self.assertTrue(74.0 <= x + width <= 78.0, (seed, x, width))
            net = profile_background(image, {"rect": (x, y, width, height)})["net"]
            self.assertLessEqual(abs(net - true), 0.02 * true, seed)

    def test_more_than_the_box_holds_half_of_is_not_added(self) -> None:
        # The box lies beside its band and holds the first six of its sixteen columns: the
        # band ends within reach, but what lies past the side is the band, not the rest of
        # one.  The note says so.
        box = (20.0, 33.0, 36.0, 12.0)
        for seed in SEEDS:
            image = _blot(((50, 66),), seed=seed)
            self.assertEqual(_widened(image, [box]), [box], seed)
            self.assertGreaterEqual(_note(image, [box])[0][1], box_notes.WIDER_PX, seed)
        self.assertEqual(END_SHARE, 0.5)

    def test_another_band_half_in_the_box_is_left_to_the_user(self) -> None:
        # Membrane between the band of the box and the next one, whose start the box holds.
        spans, tops = ((30, 60), (72, 104)), (TOP, TOP)
        box = (24.0, 33.0, 52.0, 12.0)              # ends at 76, four columns into the second band
        for seed in SEEDS:
            image = _blot(spans, tops, seed=seed)
            self.assertEqual(_widened(image, [box]), [box], seed)

    def test_a_band_that_runs_into_one_without_a_box_goes_to_the_lowest_point_between_them(self) -> None:
        box = (14.0, 33.0, 36.0, 12.0)              # ends at 50, the band at 53, the valley at 54
        for seed in SEEDS:
            image = _blot(SPANS[:2], TOPS[:2], seed=seed)
            (x, _y, width, _h), = _widened(image, [box])
            self.assertEqual(x, box[0], seed)
            self.assertLessEqual(abs(x + width - 54.0), 1.5, (seed, x, width))

    def test_membrane_darker_than_the_baseline_beside_the_box_is_not_the_band(self) -> None:
        # A lane with a ground of its own (a smear down the lane), a faint band in it, and
        # beside the lane first the membrane, then its edge as a light line, then nothing.
        def lane(image: np.ndarray) -> None:
            image[:, 36:84] += 6000.0       # the lane
            image[:, 96:98] += 20000.0      # the edge of the membrane
            image[:, 98:] -= 3000.0         # beyond it

        box = (44.0, 33.0, 32.0, 12.0)      # inside the lane, the band from foot to foot
        for seed in SEEDS:
            image = _blot(((46, 74),), (4000.0,), seed=seed, more=lane)
            # Told from the lowest place beside the box, the ground of the lane looks like band ...
            old = box_notes.bands_wider(image, [[box]])[0][0]
            self.assertGreaterEqual(max(old), box_notes.WIDER_PX, seed)
            # ... over the baseline the box is measured with, it is not.
            self.assertEqual(_note(image, [box]), [(0, 0)], seed)
            self.assertEqual(_widened(image, [box]), [box], seed)

    def test_a_box_without_a_band_and_a_row_that_is_kept_stay(self) -> None:
        image = _blot(seed=0)
        self.assertEqual(_widened(image, [CUT], seen=[False]), [CUT])
        self.assertEqual(_widened(image, [CUT], fixed_rows=[1]), [CUT])
        self.assertNotEqual(_widened(image, [CUT], seen=[True]), [CUT])

    def test_the_order_of_the_boxes_does_not_matter(self) -> None:
        spans, tops = ((20, 60), (76, 110)), (TOP, TOP)
        first, second = (12.0, 33.0, 44.0, 12.0), (68.0, 33.0, 38.0, 12.0)
        image = _blot(spans, tops, seed=0)
        one, other = _widened(image, [first, second])
        self.assertEqual(_widened(image, [second, first]), [other, one])


class WalkAlongTheBandTests(unittest.TestCase):
    """``box_notes.goes_on_past``: how far a band stands past a side, and where it ends."""

    def _walk(self, values, top=100.0, floor=0.0, noise=1.0, edge=None):
        line = np.array(values, dtype=float)
        return box_notes.goes_on_past(line, list(range(len(line))), top, noise, floor, edge)

    def test_a_flank_is_followed_down_to_the_foot(self) -> None:
        # Two columns at a quarter of the top or more, then on down to 12%.
        self.assertEqual(self._walk([60, 30, 20, 13, 8, 2, 0, 0]), (2, 4))

    def test_it_ends_where_the_line_stops_falling(self) -> None:
        self.assertEqual(self._walk([60, 30, 20, 20, 20, 2, 0, 0]), (2, 3))

    def test_one_column_is_not_a_band_going_on(self) -> None:
        self.assertEqual(self._walk([60, 20, 10, 0, 0, 0]), (0, None))

    def test_membrane_at_the_baseline_or_below_it_is_not_the_band(self) -> None:
        self.assertEqual(self._walk([0, -40, -80, 300, 400, -200]), (0, None))

    def test_a_band_with_no_end_in_the_room_looked_at_has_none(self) -> None:
        self.assertEqual(self._walk([90, 80, 70, 60, 50, 40]), (6, None))

    def test_another_band_begins_at_the_lowest_point_before_a_clear_rise(self) -> None:
        self.assertEqual(self._walk([80, 60, 50, 55, 90, 100, 40, 0]), (3, 3))
        self.assertEqual(self._walk([60, 50, 55, 90, 100, 40, 0, 0], edge=80.0), (2, 2))
        # A rise right at the side: the valley is the side itself.
        self.assertEqual(self._walk([70, 90, 100, 40, 0, 0], edge=50.0), (0, None))

    def test_a_side_as_low_as_the_lowest_point_before_the_rise_is_at_the_end_already(self) -> None:
        # The line turns up clearly, but from the side to the lowest point before that it
        # falls by no more than the noise: the side lies in the low between the two bands.
        self.assertEqual(self._walk([52, 51, 50, 52, 90, 100, 40, 0], edge=53.0), (0, None))
        self.assertEqual(self._walk([52, 51, 50, 52, 90, 100, 40, 0]), (0, None))
        # Six times the noise lower than the side: a fall, and the band goes on down it.
        self.assertEqual(self._walk([52, 51, 50, 52, 90, 100, 40, 0], edge=56.5), (3, 3))

    def test_too_little_room_or_too_faint_a_band_says_nothing(self) -> None:
        self.assertEqual(self._walk([60, 30, 0]), (0, None))
        self.assertEqual(self._walk([60, 30, 20, 13, 8, 2], noise=30.0), (0, None))

    def test_a_side_on_the_flank_counts_with_the_columns_past_it(self) -> None:
        line = np.array([30.0, 13.0, 5.0, 0.0, 0.0, 0.0])
        walk = lambda edge, **more: box_notes.goes_on_past(  # noqa: E731
            line, list(range(len(line))), 100.0, 1.0, 0.0, edge, **more,
        )
        # The band stands in the last column of the box and in one column past it.
        self.assertEqual(walk(60.0, from_the_side=True), (1, 2))
        # A side at the foot of its band: one column past it is not the band going on.
        self.assertEqual(walk(10.0, from_the_side=True), (0, None))
        # The note counts the columns past the side only.
        self.assertEqual(walk(60.0), (0, None))

    def test_without_a_baseline_the_membrane_is_the_lowest_place_looked_at(self) -> None:
        line = np.array([160.0, 130.0, 105.0, 102.0, 100.0, 100.0])
        self.assertEqual(box_notes.goes_on_past(line, list(range(6)), 200.0, 1.0), (2, 2))


class AsWideAsTheBandFlowTests(FlowCase):
    def _boxes(self, window):
        return sorted(
            (m["box_x"], m["box_width"], m["Net IntDen"], tuple(m["Band wider"]))
            for row in window._quant_session.rows() for m in row.measurements
        )

    def _region(self, left: float, right: float, seed: int = 0):
        window = self._open(_blot(SPANS, TOPS, seed=seed), detect=False)
        window.param_panel.lane_count.setValue(3)
        window._on_quant_region_drawn(window._active_slot_index, QRectF(left, 30, right - left, 18))
        self._pump(0.1)
        return window

    def _true(self, band: int) -> float:
        return TOPS[band] * (BAND_ROWS[1] - BAND_ROWS[0]) * (SPANS[band][1] - SPANS[band][0])

    def test_a_region_that_stops_short_of_the_last_band_still_gives_a_box_that_holds_it(self) -> None:
        window = self._region(14, 112)          # six columns short of the end of the last band
        boxes = self._boxes(window)
        self.assertEqual(len(boxes), 3)
        x, width, net, wider = boxes[-1]
        self.assertGreaterEqual(x + width, SPANS[-1][1], boxes)
        self.assertEqual(wider, (0, 0))
        self.assertLessEqual(abs(net - self._true(2)), 0.02 * self._true(2), boxes)
        self.assertNotIn("wide_band", [code for code, _ in window._quant_session.warnings()])
        # The other two boxes are those of a region round the whole row.
        whole = self._boxes(self._region(14, 126))
        self.assertEqual([box[:2] for box in boxes[1:2]], [box[:2] for box in whole[1:2]])

    def test_a_region_that_begins_inside_the_first_band_does_so_too(self) -> None:
        window = self._region(24, 126)          # four columns inside the first band
        x, width, net, wider = self._boxes(window)[0]
        self.assertLessEqual(x, SPANS[0][0], (x, width))
        self.assertEqual(wider, (0, 0))
        self.assertLessEqual(abs(net - self._true(0)), 0.02 * self._true(0), (x, width, net))
        self.assertNotIn("wide_band", [code for code, _ in window._quant_session.warnings()])

    def test_the_edge_of_the_membrane_beside_the_last_lane_is_not_a_band_wider_than_its_box(self) -> None:
        # Three lanes with a ground of their own and a faint band each; right of the
        # last lane the membrane, darker than the lanes, then its edge as a light line.
        def lanes(image: np.ndarray) -> None:
            image[:, 20:124] += 6000.0
            image[:, 134:136] += 20000.0
            image[:, 136:] -= 3000.0

        image = _blot(((24, 52), (58, 86), (92, 120)), (4000.0, 5000.0, 4000.0), width=160, more=lanes)
        window = self._open(image, detect=False)
        window.param_panel.lane_count.setValue(3)
        window._on_quant_region_drawn(window._active_slot_index, QRectF(16, 30, 112, 18))
        self._pump(0.1)

        boxes = self._boxes(window)
        self.assertEqual(len(boxes), 3)
        self.assertEqual([box[3] for box in boxes], [(0, 0)] * 3)
        self.assertNotIn("wide_band", [code for code, _ in window._quant_session.warnings()])
        # No box was drawn out towards the edge of the membrane.
        self.assertLessEqual(boxes[-1][0] + boxes[-1][1], 127.0, boxes)

    def test_a_box_made_narrower_by_hand_stays_as_it_was_set_and_is_named(self) -> None:
        window = self._region(14, 126)
        index = window._active_slot_index
        before = self._boxes(window)
        moved = window._clone_auto_detections(window.canvas.get_auto_detections())
        bands = sorted(
            (band for frame in moved for band in frame["bands"]), key=lambda band: band["band_rect"].x(),
        )
        rect = bands[-1]["band_rect"]
        bands[-1]["band_rect"] = QRectF(rect.x(), rect.y(), rect.width() - 8, rect.height())
        window.canvas.set_auto_detect_overlays(moved, quiet_lanes=True)
        window._on_quant_boxes_edited(index, moved)
        self._pump(0.3)

        after = self._boxes(window)
        self.assertEqual(after[-1][1], before[-1][1] - 8)
        self.assertGreaterEqual(after[-1][3][1], 2)
        self.assertIn("wide_band", [code for code, _ in window._quant_session.warnings()])
        self.assertEqual(after[:2], before[:2])


if __name__ == "__main__":
    unittest.main()
