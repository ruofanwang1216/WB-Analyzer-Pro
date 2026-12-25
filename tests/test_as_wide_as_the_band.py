"""A box of Detect Band is as wide as its band: a side goes out to the end of a band that goes on past it.

A box that ends on the flank of its band reads the band low by the part
outside, and the note "Band wider than its box" names it.  Detect Band moves
such a side out to the end of the band (``box_fit.as_wide_as_the_band``),
by the test the note itself makes (``box_notes.goes_on_past``): on the line
across the band, over the baseline the box is measured with.
"""
from __future__ import annotations

import unittest
from unittest import mock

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
    """What each box is measured with: the level of its baseline, its two rows, how each was found."""
    found = [profile_background(image, {"rect": box}, light_on_dark=light_on_dark) for box in boxes]
    return [(one["level"], one["rows"], one["kinds"]) for one in found]


def _line_of_the_rows(image: np.ndarray, box, rows) -> np.ndarray:
    """The mean of the rows of ``box`` that lie between the two ends of its baseline, column by column."""
    first = max(int(box[1]), int(rows[0]))
    after = min(int(box[1] + box[3]), int(rows[1]) + 1)
    return image[first:after].astype(np.float64).mean(axis=0)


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


class TheMembraneBesideTheBoxTests(unittest.TestCase):
    """Membrane that is lighter beside a box than under it is not the band going on.

    A box is measured over a baseline between two rows, and a band goes on
    past a side of its box where the line across it stands above that
    baseline.  Where the membrane beside the box clearly lies higher than
    under it (a background that gets lighter to one side, a light stripe),
    the line is read a second time, each column over its own membrane, and
    the band goes on only as far as it does on both.  So the second reading
    can hold a side back, or keep a box from being named, and never the
    other way round.  Where the membrane beside the box lies lower than
    under it, or no higher than the noise takes it, there is no second
    reading.
    """

    @staticmethod
    def _over_the_baseline_alone(asked):
        """What ``asked()`` answers when no membrane is read beside a box (the builds before this one)."""
        with mock.patch.object(box_notes, "MEMBRANE_CLEAR", float("inf")):
            return asked()

    def test_a_side_on_the_flank_does_not_go_into_a_light_stripe_that_begins_there(self) -> None:
        # A stripe down the whole membrane (the track of a lane, a fold, an edge), eight
        # columns wide from the side of the box on, four tenths as high as the band on the
        # line across it.  The side does not go to the end of the stripe.
        box = (30.0, 33.0, 50.0, 12.0)          # its right side at column 80, on the flank

        def stripe(image: np.ndarray) -> None:
            image[:, 80:88] += 0.2 * TOP

        for seed in SEEDS:
            (x, y, width, height), = _widened(_blot(seed=seed, more=stripe), [box])
            self.assertTrue(box[0] + box[2] <= x + width <= BAND[1] + 4, (seed, x, width))
            self.assertEqual((x, y, height), (box[0], box[1], box[3]), seed)

    def test_a_light_stripe_at_the_foot_of_the_band_is_not_counted_with_it(self) -> None:
        # A lower stripe (two tenths of the band on the line across it) that begins where
        # the flank of the band has come down.  Over the baseline of the box alone the
        # flank can run on into the stripe (to column 86 on one of these blots); with the
        # membrane read beside the box the side ends on the flank on all of them.
        box = (30.0, 33.0, 50.0, 12.0)

        def stripe(image: np.ndarray) -> None:
            image[:, 82:91] += 0.1 * TOP

        into_the_stripe = 0
        for seed in range(12):
            image = _blot(seed=seed, more=stripe)
            (x, y, width, height), = _widened(image, [box])
            self.assertTrue(BAND[1] + 1 <= x + width <= BAND[1] + 3, (seed, x, width))
            alone, = self._over_the_baseline_alone(lambda: _widened(image, [box]))
            self.assertLessEqual(x + width, alone[0] + alone[2], seed)
            into_the_stripe += alone[0] + alone[2] > BAND[1] + 4
        self.assertGreaterEqual(into_the_stripe, 1)

    def test_the_note_does_not_name_a_box_for_a_stripe_beside_it(self) -> None:
        def stripe(image: np.ndarray) -> None:
            image[:, 86:94] += 0.2 * TOP

        box = (34.0, 33.0, 52.0, 12.0)          # the band from foot to foot, the stripe at its side
        for seed in SEEDS:
            image = _blot(seed=seed, more=stripe)
            self.assertEqual(_note(image, [box]), [(0, 0)], seed)
            self.assertEqual(_widened(image, [box]), [box], seed)

    def test_a_dark_stripe_beside_a_dark_band_on_a_light_ground_is_not_the_band(self) -> None:
        def stripe(image: np.ndarray) -> None:
            image[:, 86:94] += 0.2 * TOP        # before the picture is turned: darker there

        box = (34.0, 33.0, 52.0, 12.0)
        for seed in SEEDS:
            image = _blot(seed=seed, dark=True, more=stripe)
            self.assertEqual(_note(image, [box], light_on_dark=False), [(0, 0)], seed)
            self.assertEqual(_widened(image, [box], light_on_dark=False), [box], seed)

    def test_a_membrane_that_gets_lighter_to_one_side_is_not_the_band(self) -> None:
        # The membrane rises by 30 a column.  Beside a box round a faint band it stands a
        # good part of the band above the baseline of the box, on its lighter side, with
        # no band there; read over the membrane of each column it does not stand.
        def slope(image: np.ndarray) -> None:
            image += 30.0 * (np.arange(image.shape[1], dtype=np.float64) - 60.0)[None, :]

        for seed in SEEDS:
            image = _blot(tops=(2500.0,), seed=seed, more=slope)
            found = profile_background(image, {"rect": HELD})
            baseline = (found["level"], found["rows"], found["kinds"])
            beside = slice(int(HELD[0] + HELD[2]), int(HELD[0] + HELD[2]) + 14)
            plain, x0, x1, rows, floor = box_notes.line_across(image, HELD, baseline=baseline)
            top = float(plain[x0:x1].max()) - floor
            self.assertGreater(float(plain[beside].mean()) - floor, 0.5 * top, seed)
            self.assertGreater(float(plain[x1 - 1]) - floor, box_notes.WIDER_SHARE * top, seed)
            np.testing.assert_allclose(plain, _line_of_the_rows(image, HELD, found["rows"]))
            line, x0, x1, counted, floor = box_notes.line_across(
                image, HELD, baseline=baseline, noise=pixel_noise(image),
            )
            self.assertLess(float(line[beside].max()) - floor, box_notes.WIDER_SHARE * top, seed)
            # So does the last column of the box on that side, which they are compared with.
            self.assertLess(float(line[x1 - 1]) - floor, box_notes.WIDER_SHARE * top, seed)
            # In the other columns of the box, and on its darker side, the line is that
            # of the rows counted.
            np.testing.assert_allclose(line[:x1 - 1], plain[:x1 - 1])
            self.assertEqual(counted, rows, seed)
            self.assertEqual(_widened(image, [HELD]), [HELD], seed)
            self.assertEqual(_note(image, [HELD]), [(0, 0)], seed)

    def test_a_faint_band_on_a_membrane_that_rises_gently_is_not_named(self) -> None:
        # A rise of 18 a column, to the right or to the left, under a band of 4000 in a
        # box that holds it from foot to foot: at the side of the box the membrane stands
        # a quarter of the band above the baseline of the box and goes on rising, and
        # the noise makes it fall for a column or two here and there, as the flank of a
        # band falls.  Read over the baseline of the box alone, one such box in seven
        # was named "Band wider than its box".
        named = 0
        for per in (18.0, -18.0):
            def slope(image: np.ndarray, per: float = per) -> None:
                image += per * (np.arange(image.shape[1], dtype=np.float64) - 60.0)[None, :]

            for seed in range(60):
                image = _blot(tops=(4000.0,), seed=seed, more=slope)
                self.assertEqual(_note(image, [HELD]), [(0, 0)], (per, seed))
                self.assertEqual(_widened(image, [HELD]), [HELD], (per, seed))
                named += self._over_the_baseline_alone(lambda: _note(image, [HELD])) != [(0, 0)]
        self.assertGreaterEqual(named, 8)

    def test_a_band_on_a_membrane_that_gets_lighter_is_still_followed_to_its_foot(self) -> None:
        # The same slope under a strong band that goes on four columns past its box, on
        # the lighter side: the side goes to the foot of the band, as on a level membrane.
        def slope(image: np.ndarray) -> None:
            image += 30.0 * (np.arange(image.shape[1], dtype=np.float64) - 60.0)[None, :]

        true = TOP * (BAND_ROWS[1] - BAND_ROWS[0]) * (BAND[1] - BAND[0])
        for seed in SEEDS:
            image = _blot(seed=seed, more=slope)
            (x, y, width, height), = _widened(image, [CUT])
            self.assertTrue(BAND[1] <= x + width <= BAND[1] + 4, (seed, x, width))
            net = profile_background(image, {"rect": (x, y, width, height)})["net"]
            self.assertLessEqual(abs(net - true), 0.02 * true, (seed, x, width))
            self.assertEqual(_note(image, [(x, y, width, height)]), [(0, 0)], seed)

    @staticmethod
    def _stretch_beside_the_band(seed: int) -> np.ndarray:
        """A faint band; beside it a stretch six tenths as high in the same rows, on a smear down the lane.

        The stretch runs from the band to a stronger band; the smear lies
        under the stretch and the stronger band at every row, so the
        membrane of those columns reads lighter than under the faint band.
        """
        top = 3000.0
        image = np.zeros((80, 150))
        image[BAND_ROWS[0]:BAND_ROWS[1], 40:80] += top
        image[BAND_ROWS[0]:BAND_ROWS[1], 80:98] += 0.6 * top
        image[BAND_ROWS[0]:BAND_ROWS[1], 98:125] += 1.6 * top
        image = gaussian_filter(image, (1.5, 2.2))
        image[:, 81:125] += 0.125 * top
        image = 5000.0 + image
        image += np.random.default_rng(seed).normal(0.0, 300.0, size=image.shape)
        return np.clip(image, 0, 65535).astype(np.uint16)

    def test_a_stretch_that_is_no_band_going_on_over_the_baseline_is_none_over_the_membrane(self) -> None:
        # Beside the box the line stays level at three quarters of the band and then
        # rises into the next band: over the baseline of the box the side lies in the
        # low between two bands already, and stays.  Over the membrane of those columns
        # the same stretch lies lower than the side of the box, as if the band came down
        # to it, and that reading alone would move the side out on some of these blots
        # (by 8 and by 13 columns).  It is asked second, and the side stays.
        box = (36.0, 33.0, 44.0, 12.0)          # columns 36 to 79
        alone = 0
        for seed in range(10):
            image = self._stretch_beside_the_band(seed)
            self.assertEqual(_widened(image, [box]), [box], seed)
            self.assertEqual(_note(image, [box]), [(0, 0)], seed)
            self.assertEqual(self._over_the_baseline_alone(lambda: _widened(image, [box])), [box], seed)
            found = profile_background(image, {"rect": box})
            noise = pixel_noise(image)
            baseline = (found["level"], found["rows"], found["kinds"])
            plain, x0, x1, count, floor = box_notes.line_across(image, box, baseline=baseline)
            line = box_notes.line_across(image, box, baseline=baseline, noise=noise)[0]
            columns = list(range(x1, x1 + int(box[2] / 2)))
            asked = (columns, float(plain[x0:x1].max()), noise / np.sqrt(count), floor)
            self.assertEqual(
                box_notes.goes_on_past(plain, *asked, float(plain[x1 - 1]), from_the_side=True)[1], None, seed,
            )
            alone += box_notes.goes_on_past(line, *asked, float(line[x1 - 1]), from_the_side=True)[1] is not None
        self.assertGreaterEqual(alone, 1)

    def test_a_side_never_goes_further_than_over_the_baseline_of_the_box_alone(self) -> None:
        # Bands strong and faint, boxes that end on the band, on its flank and past its
        # foot, on membranes that rise or fall across the lane, with and without a
        # light stripe: no side lies further out than it does when no membrane is read
        # beside the box, and no box is named that is not named then.
        held_back = no_longer_named = moved = 0
        for seed in range(160):
            chance = np.random.default_rng(5000 + seed)
            top = float(chance.choice([2500.0, 4000.0, 9000.0, TOP]))
            per = float(chance.choice([-30.0, -18.0, 0.0, 18.0, 30.0]))
            high = float(chance.choice([0.0, 0.05, 0.1, 0.2])) * top
            at = int(chance.integers(72, 100))
            left, right = int(chance.integers(30, 46)), int(chance.integers(72, 92))

            def more(image: np.ndarray, per=per, high=high, at=at) -> None:
                image += per * (np.arange(image.shape[1], dtype=np.float64) - 60.0)[None, :]
                image[:, at:at + 9] += high

            image = _blot(tops=(top,), seed=seed, more=more)
            box = (float(left), 33.0, float(right - left), 12.0)
            (x, _y, width, _height), = _widened(image, [box])
            (ax, _ay, awidth, _aheight), = self._over_the_baseline_alone(lambda: _widened(image, [box]))
            self.assertGreaterEqual(x, ax, (seed, box))
            self.assertLessEqual(x + width, ax + awidth, (seed, box))
            moved += (ax, awidth) != (box[0], box[2])
            held_back += (x, width) != (ax, awidth)
            note, = _note(image, [box])
            alone, = self._over_the_baseline_alone(lambda: _note(image, [box]))
            self.assertLessEqual(note[0], alone[0], (seed, box))
            self.assertLessEqual(note[1], alone[1], (seed, box))
            no_longer_named += any(alone) and not any(note)
        # The blots do ask the question: sides are moved, some less far than before.
        self.assertGreaterEqual(moved, 40)
        self.assertGreaterEqual(held_back, 5)
        self.assertGreaterEqual(no_longer_named, 3)

    def test_where_the_membrane_beside_the_box_is_darker_the_line_is_as_it_was(self) -> None:
        # A smear down the lane as far as the sides of the box: the membrane beside the
        # box lies lower than under it, and nothing is taken off the line there.
        def lane(image: np.ndarray) -> None:
            image[:, int(CUT[0]):int(CUT[0] + CUT[2])] += 0.15 * TOP

        for seed in SEEDS:
            image = _blot(seed=seed, more=lane)
            found = profile_background(image, {"rect": CUT})
            line, x0, x1, _rows, _floor = box_notes.line_across(
                image, CUT, baseline=(found["level"], found["rows"], found["kinds"]),
                noise=pixel_noise(image),
            )
            self.assertEqual((x0, x1), (int(CUT[0]), int(CUT[0] + CUT[2])))
            np.testing.assert_allclose(line, _line_of_the_rows(image, CUT, found["rows"]))

    def test_a_membrane_no_higher_than_the_noise_takes_it_changes_nothing(self) -> None:
        # A level membrane: the membrane of a column is read from six pixels of three
        # rows at either end, and lies above that under the box as often as below it.
        # A side is read over its own membrane only where it clearly lies higher as a
        # whole, so on a level membrane the line beside the box is that of the rows
        # counted: on each of the 600 sides here.
        for seed in range(300):
            image = _blot(seed=seed)
            found = profile_background(image, {"rect": HELD})
            line, _x0, _x1, _rows, _floor = box_notes.line_across(
                image, HELD, baseline=(found["level"], found["rows"], found["kinds"]),
                noise=pixel_noise(image),
            )
            np.testing.assert_allclose(line, _line_of_the_rows(image, HELD, found["rows"]), err_msg=str(seed))

    def test_the_membrane_is_read_where_the_baseline_ends(self) -> None:
        # Nothing in the rows that are counted; at the upper end of the baseline the
        # membrane rises by 10 a column, at the lower end by 30.  Next to no noise.
        image = np.zeros((60, 80))
        columns = np.arange(80, dtype=np.float64)
        image[9:12] = 10.0 * columns
        image[39:42] = 30.0 * columns
        box = (20.0, 16.0, 30.0, 19.0)          # rows 16 to 34, half way between rows 10 and 40
        still = 1e-9

        def read(kinds, noise: float | None = still) -> float:
            """By how much a column the line falls on the lighter side of the box."""
            line, x0, x1, rows, floor = box_notes.line_across(
                image, box, baseline=(0.0, (10, 40), kinds), noise=noise,
            )
            self.assertEqual((floor, rows), (0.0, 19.0))
            # In the box (but for its last column on the lighter side) and on its darker
            # side nothing is taken off, nor past the fifteen columns that are looked at
            # (half the width of the box).
            self.assertEqual(float(np.abs(line[:x1 - 1]).max()), 0.0)
            self.assertEqual(float(np.abs(line[x1 + 15:]).max()), 0.0)
            return float(line[62] - line[52]) / 10.0

        # A straight line between the two ends, at the rows of the box: half of each.
        self.assertAlmostEqual(read(("valley", "valley")), -20.0, places=6)
        self.assertAlmostEqual(read(None), -20.0, places=6)
        # Cut off at the edge of the box at one end: level, at the height of the other.
        self.assertAlmostEqual(read((box_notes.CUT_AT_THE_BOX, "valley")), -30.0, places=6)
        self.assertAlmostEqual(read(("foot", box_notes.CUT_AT_THE_BOX)), -10.0, places=6)
        # Cut off at both: no membrane is read, the line is that of the rows.
        self.assertEqual(read((box_notes.CUT_AT_THE_BOX, box_notes.CUT_AT_THE_BOX)), 0.0)
        # Without the noise of the image (or with a noise of nought: none could be told),
        # or without the rows of the baseline, no membrane is read.
        self.assertEqual(read(("valley", "valley"), noise=None), 0.0)
        self.assertEqual(read(("valley", "valley"), noise=0.0), 0.0)
        line, _x0, _x1, rows, _floor = box_notes.line_across(image, box, baseline=(0.0, None), noise=still)
        self.assertEqual((float(np.abs(line).max()), rows), (0.0, 19.0))
        # What is taken off a column is how far its membrane lies above that under the
        # box (at the middle of the box, column 34.5, it is 20 a column), over the
        # columns within two of it on that side: at the two ends of the side over the
        # three there are, and off the last column of the box over the last five of
        # the box.
        line, _x0, x1, _rows, _floor = box_notes.line_across(image, box, baseline=(0.0, (10, 40), None), noise=still)
        self.assertAlmostEqual(float(line[60]), -20.0 * (60 - 34.5), places=6)
        self.assertAlmostEqual(float(line[50]), -20.0 * (51 - 34.5), places=6)
        self.assertAlmostEqual(float(line[51]), -20.0 * (51.5 - 34.5), places=6)
        self.assertAlmostEqual(float(line[64]), -20.0 * (63 - 34.5), places=6)
        self.assertAlmostEqual(float(line[49]), -20.0 * (47 - 34.5), places=6)
        # With six columns of room on that side (the next box begins there), those six;
        # with three, none: nothing is asked about a side with so little room.
        line, _x0, x1, _rows, _floor = box_notes.line_across(
            image, box, baseline=(0.0, (10, 40), None), noise=still, room=(30.0, 6.0),
        )
        self.assertAlmostEqual(float(line[53]), -20.0 * (53 - 34.5), places=6)
        self.assertEqual(float(np.abs(line[x1 + 6:]).max()), 0.0)
        line, _x0, x1, _rows, _floor = box_notes.line_across(
            image, box, baseline=(0.0, (10, 40), None), noise=still, room=(30.0, 3.0),
        )
        self.assertEqual(float(np.abs(line).max()), 0.0)
        # A side is read so when its membrane clearly lies higher than under the box:
        # the fifteen columns beside the box against its thirty, by more than four
        # times the noise of that comparison.  Three rows weighted 1-2-1 at either
        # end, half of each: 3/16 of the variance of one pixel a column.
        self.assertEqual(box_notes.MEMBRANE_CLEAR, 4.0)
        higher = 20.0 * (57 - 34.5)             # the mean of columns 50 to 64
        of_noise = box_notes.MEMBRANE_CLEAR * np.sqrt((3.0 / 16.0) * (1.0 / 15.0 + 1.0 / 30.0))
        for noise, read_so in ((0.9 * higher / of_noise, True), (1.1 * higher / of_noise, False)):
            line, _x0, x1, _rows, _floor = box_notes.line_across(
                image, box, baseline=(0.0, (10, 40), None), noise=noise,
            )
            self.assertAlmostEqual(float(line[60]), -20.0 * (60 - 34.5) if read_so else 0.0, places=6)
            self.assertAlmostEqual(float(line[49]), -20.0 * (47 - 34.5) if read_so else 0.0, places=6)
            self.assertEqual(float(np.abs(line[:x1 - 1]).max()), 0.0)

    def test_the_ends_of_a_baseline_are_read_from_what_the_measurement_says(self) -> None:
        from core import measure

        for above in (measure.ANCHOR_VALLEY, measure.ANCHOR_STEP, measure.ANCHOR_TANGENT, measure.ANCHOR_SHOULDER):
            for below in (measure.ANCHOR_VALLEY, measure.ANCHOR_SHOULDER):
                text = measure.PROFILE_SOURCE.format(above=above, below=below)
                self.assertEqual(box_notes.ends_named(text), (above, below))
        self.assertEqual(box_notes.CUT_AT_THE_BOX, measure.ANCHOR_SHOULDER)
        self.assertIsNone(box_notes.ends_named("strips: both sides"))
        self.assertIsNone(box_notes.ends_named(None))
        image = _blot(seed=0)
        found = profile_background(image, {"rect": HELD})
        self.assertEqual(box_notes.ends_named(found["source"]), tuple(found["kinds"]))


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
