"""Rows boxed by hand: a region drawn round one row of bands, on made-up blots.

A drawn region is small, so three things that hold for a whole image do not
hold in it: the darker half of its pixels need not be membrane, its bands may
be fainter than the grain from pixel to pixel, and its own brightness does not
tell whether bands are light or dark.  Whole-image Detect Band is not changed
by any of this (see ``test_blot_auto_detect``).
"""
from __future__ import annotations

import unittest
from unittest.mock import patch

import numpy as np
from PySide6.QtCore import QRectF
from scipy.ndimage import gaussian_filter

from core import lane_auto_detect
from core.blot_auto_detect import image_light_on_dark
from core.lane_auto_detect import detect_lanes_in_roi
from test_lane_auto_detect import _synthetic_blot
from test_quantify_flow import FlowCase

LEFTS = (30, 62, 94)      # where the three bands of a row begin
LENGTH = 26               # how long a band is; 6 px of membrane between two
FAINT_ROW, STRONG_ROW = 40, 54


def _long_exposure(
    seed: int = 0, *, faint: float = 1700.0, strong: float = 12000.0, grain: float = 1300.0,
    two_ends: bool = False,
) -> np.ndarray:
    """A grainy long exposure: a faint row of three bands above a strong one.

    The grain from pixel to pixel is about as high as the faint bands.  With
    ``two_ends`` every strong band is strong at its left end, weak in the
    middle (still well above the membrane) and stronger again at its right
    end, as unevenly loaded or unevenly transferred bands are.
    """
    h, w = 90, 200
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    image = np.zeros((h, w))
    for left in LEFTS:
        inside = (xx >= left) & (xx < left + LENGTH)
        image += faint * inside * np.exp(-0.5 * ((yy - FAINT_ROW) / 2.2) ** 2)
        level = inside.astype(np.float64)
        if two_ends:
            level = np.where(inside & (xx >= left + 13), 0.45, level)
            level = np.where(inside & (xx >= left + 17), 0.6, level)
        image += strong * level * np.exp(-0.5 * ((yy - STRONG_ROW) / 2.2) ** 2)
    image = 8000.0 + gaussian_filter(image, 0.8)
    image += np.random.default_rng(seed).normal(0.0, grain, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


def _rects(result: dict) -> list[tuple[float, float, float, float]]:
    return sorted(band["band_rect"] for lane in result["lanes"] for band in lane["bands"])


# Three bands of unequal length with 4 and 3 px of membrane between them.
CLOSE_BANDS = ((40, 69), (73, 99), (102, 135))   # first column, one past the last
CLOSE_ROW = 45
# Regions as one would draw them round that row, more or less closely.
CLOSE_REGIONS = (
    (34.0, 36.0, 107.0, 20.0), (31.0, 34.0, 109.0, 21.0), (36.0, 36.0, 109.0, 20.0),
    (34.0, 34.0, 103.0, 23.0), (33.0, 36.0, 106.0, 20.0), (30.0, 38.0, 113.0, 19.0),
)


def _close_bands(seed: int = 0) -> np.ndarray:
    """Three strong bands that almost touch, the last one the longest.

    The first is strongest at its left end, the last one faint on the left
    and strongest at its right end.  The blur of the image fills the narrow
    strips of membrane between them, so the line along the row only dips
    there (to about a fifth of the bands' height) and never reaches the
    membrane.
    """
    h, w = 90, 180
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    image = np.zeros((h, w))
    for index, (left, right) in enumerate(CLOSE_BANDS):
        inside = (xx >= left) & (xx < right)
        level = inside.astype(np.float64)
        if index == 0:
            level = np.where(inside & (xx >= left + 8), 0.65, level)
        if index == 2:
            level = np.where(inside & (xx < right - 8), 0.6, level)
        image += 12000.0 * level * np.exp(-0.5 * ((yy - CLOSE_ROW) / 2.4) ** 2)
    image = 8000.0 + gaussian_filter(image, 1.3)
    image += np.random.default_rng(seed).normal(0.0, 500.0, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


class FaintRowTests(unittest.TestCase):
    REGION = (24.0, 33.0, 104.0, 14.0)    # round the faint row

    def test_a_row_fainter_than_the_grain_reads_as_nothing_pixel_by_pixel(self) -> None:
        # The rule that keeps whole-image detection from boxing plain grain.
        for seed in range(4):
            result = detect_lanes_in_roi(_long_exposure(seed), self.REGION, 3, light_on_dark=True)
            self.assertEqual(_rects(result), [], seed)

    def test_drawn_by_hand_the_faint_row_is_boxed_band_by_band(self) -> None:
        for seed in range(4):
            result = detect_lanes_in_roi(
                _long_exposure(seed), self.REGION, 3, light_on_dark=True, drawn_by_hand=True,
            )
            rects = _rects(result)
            self.assertEqual(len(rects), 3, seed)
            self.assertEqual(len(result["rows"]), 1, seed)
            for (x, y, width, height), left in zip(rects, LEFTS):
                # Each box holds its own band and is not the drawn box cut in three.
                self.assertLessEqual(x, left + 2, (seed, rects))
                self.assertGreaterEqual(x + width, left + LENGTH - 2, (seed, rects))
                self.assertLess(width, 104.0 / 3.0, (seed, rects))
                self.assertLess(height, 14.0, (seed, rects))
                self.assertLess(abs(y + height / 2.0 - (FAINT_ROW + 0.5)), 2.5, (seed, rects))

    def test_a_dip_along_the_faint_row_does_not_make_two_rows_of_it(self) -> None:
        # Drawn very closely, top and bottom: still one row of three boxes.
        for seed in range(4):
            result = detect_lanes_in_roi(
                _long_exposure(seed), (26.0, 35.0, 98.0, 10.0), 3, light_on_dark=True, drawn_by_hand=True,
            )
            self.assertLessEqual(len(result["rows"]), 1, seed)
            self.assertIn(len(_rects(result)), (0, 3), seed)

    def test_plain_grain_drawn_by_hand_is_still_not_boxed(self) -> None:
        boxed = 0
        for seed in range(8):
            image = _long_exposure(seed)
            result = detect_lanes_in_roi(image, (24.0, 8.0, 104.0, 14.0), 3, light_on_dark=True, drawn_by_hand=True)
            boxed += bool(_rects(result))
        self.assertEqual(boxed, 0)


# Three lanes, 2 px of membrane between them, for a faint row under a strong band.
TAIL_LANES = ((30, 60), (62, 92), (94, 124))    # first column, one past the last
TAIL_STRONG, TAIL_FAINT = 30, 50
TAIL_REGIONS = ((26.0, 44.0, 102.0, 13.0), (27.0, 45.0, 100.0, 11.0), (24.0, 44.0, 106.0, 12.0))


def _under_a_strong_band(seed: int = 0) -> np.ndarray:
    """A faint row of three bands on the smear under a strong band.

    The smear runs down every lane and is highest in the middle of the lane,
    falling to half of that at its two sides, as under bands that are
    strongest in the middle.  The faint bands are as wide as their lanes.
    Measured from the lines above and below the row (the smear), the sides
    of every faint band are lower than the middle of the smear.
    """
    h, w = 90, 160
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    image = np.zeros((h, w))
    smear = ((yy >= TAIL_STRONG + 6) & (yy < TAIL_STRONG + 45)).astype(np.float64)
    for left, right in TAIL_LANES:
        inside = ((xx >= left) & (xx < right)).astype(np.float64)
        middle, half = (left + right - 1) / 2.0, (right - left) / 2.0
        dome = 0.5 + 0.5 * np.cos(0.5 * np.pi * np.clip((xx - middle) / half, -1.0, 1.0))
        image += 50000.0 * inside * np.exp(-0.5 * ((yy - TAIL_STRONG) / 2.5) ** 2)
        image += 8000.0 * dome * inside * smear
        image += 1500.0 * inside * np.exp(-0.5 * ((yy - TAIL_FAINT) / 2.2) ** 2)
    image = 6000.0 + gaussian_filter(image, (0.9, 1.2))
    image += np.random.default_rng(seed).normal(0.0, 700.0, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


class FaintRowUnderAStrongBandTests(unittest.TestCase):
    def test_each_box_covers_its_band_from_side_to_side(self) -> None:
        # Read from the lines above and below the row, the bands lost their
        # sides: the boxes were 26 wide and left 4 px of each 30 px band out.
        for region in TAIL_REGIONS:
            for seed in range(6):
                result = detect_lanes_in_roi(
                    _under_a_strong_band(seed), region, 3, light_on_dark=True, drawn_by_hand=True,
                )
                rects = _rects(result)
                self.assertEqual(len(rects), 3, (region, seed))
                for (x, _y, width, _height), (left, right) in zip(rects, TAIL_LANES):
                    self.assertLessEqual(x, left + 1, (region, seed, rects))
                    self.assertGreaterEqual(x + width, right - 1, (region, seed, rects))
                # Still one box per lane: equally wide, beside each other,
                # and none much wider than its lane with the gap beside it.
                self.assertEqual(len({rect[2] for rect in rects}), 1, (region, seed, rects))
                self.assertLessEqual(rects[0][2], 34.0, (region, seed, rects))
                for one, other in zip(rects, rects[1:]):
                    self.assertLessEqual(one[0] + one[2], other[0] + 1e-6, (region, seed, rects))

    def test_the_sides_are_read_across_the_lanes_and_only_for_a_faint_row(self) -> None:
        image = _under_a_strong_band(0).astype(np.float64)
        x, y, w, h = (int(value) for value in TAIL_REGIONS[0])
        region = image[y:y + h, x:x + w]
        across = lane_auto_detect._faint_row_across_the_lanes(region, True, 2, h - 2)
        faint = lane_auto_detect._faint_row_signal(region, True)
        self.assertIsNotNone(faint)
        along_the_row = faint.sum(axis=0)
        for left, right in TAIL_LANES:
            lane = slice(left - x + 1, right - x - 1)
            # Across the lanes the band stands above its foot from side to
            # side; measured from the smear, its sides are gone.
            self.assertGreater(
                across[lane].min(), lane_auto_detect._BAND_FOOT * across[lane].max(), (left, right),
            )
            self.assertLess(
                along_the_row[lane].min(), lane_auto_detect._BAND_FOOT * along_the_row[lane].max(),
                (left, right),
            )
        # Outside the lanes there is nothing.
        self.assertLess(across[:2].max(), lane_auto_detect._BAND_FOOT * across.max())
        # A row that stands out pixel by pixel is boxed as before, without it.
        with patch.object(
            lane_auto_detect, "_faint_row_across_the_lanes", side_effect=AssertionError("not for this row"),
        ):
            result = detect_lanes_in_roi(
                _close_bands(0), CLOSE_REGIONS[0], 3, light_on_dark=True, drawn_by_hand=True,
            )
        self.assertEqual(len(_rects(result)), 3)


# A faint row on the falling flank of a strong band, and a second row under it.
FLANK_STRONG, FLANK_FAINT, FLANK_LOWER = 30, 50, 57
FLANK_VALLEY = 53    # the line between the two rows


def _two_rows_on_a_flank(seed: int = 0) -> np.ndarray:
    """A faint row where the lane profile still falls from a strong band, and a stronger row below it.

    Down every lane: the strong band, its flank falling for some twenty
    lines, the faint row as a bump on that slope, a valley, and a second row
    twice as high.  The highest line of a region round the faint row is its
    first line (the flank) or its last (the second row).
    """
    h, w = 100, 160
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    image = np.zeros((h, w))
    for left, right in TAIL_LANES:
        inside = ((xx >= left) & (xx < right)).astype(np.float64)
        image += 50000.0 * inside * np.exp(-0.5 * ((yy - FLANK_STRONG) / 2.5) ** 2)
        image += 30000.0 * inside * (yy > FLANK_STRONG) * np.exp(-(yy - FLANK_STRONG) / 6.0)
        image += 1500.0 * inside * np.exp(-0.5 * ((yy - FLANK_FAINT) / 1.5) ** 2)
        image += 3500.0 * inside * np.exp(-0.5 * ((yy - FLANK_LOWER) / 1.5) ** 2)
    image = 6000.0 + gaussian_filter(image, (0.9, 1.2))
    image += np.random.default_rng(seed).normal(0.0, 700.0, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


class FaintRowOnAFlankTests(unittest.TestCase):
    """A dragged region whose highest line is at its edge: the flank above, or the row below."""

    # Reaching up the flank, ending in the valley under the faint row.
    ON_THE_FLANK = ((26.0, 44.0, 102.0, 9.0), (26.0, 40.0, 102.0, 14.0), (26.0, 42.0, 102.0, 12.0))
    # Holding both rows, the faint one nearest the middle of the region.
    BOTH_FAINT_NEAREST = ((26.0, 44.0, 102.0, 16.0), (26.0, 42.0, 102.0, 20.0))
    # Holding both rows, the lower one nearest the middle.
    BOTH_LOWER_NEAREST = ((26.0, 47.0, 102.0, 16.0), (26.0, 48.0, 102.0, 18.0))

    def _detect(self, region, seed: int) -> dict:
        return detect_lanes_in_roi(
            _two_rows_on_a_flank(seed), region, 3, light_on_dark=True, drawn_by_hand=True,
        )

    def _assert_boxes_on(self, rects, row: int, note) -> None:
        self.assertEqual(len(rects), 3, note)
        for (x, y, width, height), (left, right) in zip(rects, TAIL_LANES):
            self.assertLessEqual(y, row - 1, note)
            self.assertGreaterEqual(y + height - 1, row + 1, note)
            # From side to side of its lane, and not into the next one.
            self.assertLessEqual(x, left + 1, note)
            self.assertGreaterEqual(x + width, right - 1, note)
            self.assertLessEqual(width, 34.0, note)

    def test_a_region_that_reaches_up_the_flank_finds_the_faint_row(self) -> None:
        # The highest line of such a region is its first: no band was
        # recognised, and the region was cut into equal boxes.
        for region in self.ON_THE_FLANK:
            for seed in range(6):
                result = self._detect(region, seed)
                rects = _rects(result)
                self._assert_boxes_on(rects, FLANK_FAINT, (region, seed, rects))
                self.assertEqual(result["rows_not_boxed"], 0, (region, seed))

    def test_of_two_rows_the_one_nearest_the_middle_is_boxed_and_the_other_is_counted(self) -> None:
        for regions, row in ((self.BOTH_FAINT_NEAREST, FLANK_FAINT), (self.BOTH_LOWER_NEAREST, FLANK_LOWER)):
            for region in regions:
                for seed in range(6):
                    result = self._detect(region, seed)
                    rects = _rects(result)
                    self._assert_boxes_on(rects, row, (region, seed, rects))
                    self.assertEqual(result["rows_not_boxed"], 1, (region, seed))

    def test_the_boxes_stay_between_the_valleys_of_their_row(self) -> None:
        # A box that reached past the valley would hold part of the other
        # row, and be measured as two bands together.
        for region in self.BOTH_FAINT_NEAREST + self.ON_THE_FLANK:
            for seed in range(6):
                for _x, y, _width, height in _rects(self._detect(region, seed)):
                    self.assertLessEqual(y + height - 1, FLANK_VALLEY + 1, (region, seed))
                    self.assertGreaterEqual(y, FLANK_FAINT - 5, (region, seed))
        for region in self.BOTH_LOWER_NEAREST:
            for seed in range(6):
                for _x, y, _width, _height in _rects(self._detect(region, seed)):
                    self.assertGreaterEqual(y, FLANK_VALLEY - 1, (region, seed))

    def test_a_row_whose_valley_lies_just_outside_the_region_is_still_found(self) -> None:
        # Drawn closely, a region may end on the row itself.
        image = _two_rows_on_a_flank(0).astype(np.float64)
        context = lane_auto_detect.FAINT_ROW_CONTEXT
        first, count = 44, 8      # lines 44 to 51: the valley under the row (53) is outside
        signal, rows, within = lane_auto_detect._faint_rows_between_valleys(
            image[first - context:first + count + context, 26:128], context, count, True,
        )
        self.assertIsNotNone(signal)
        self.assertEqual(signal.shape, (count, 102))
        self.assertEqual(rows, 1)
        self.assertEqual(within[1], count - 1)
        # The strongest lines of the signal are those of the row.
        self.assertLessEqual(abs(int(np.argmax(signal.sum(axis=1))) + first - FLANK_FAINT), 1)

    def test_a_slope_without_a_bump_is_no_row(self) -> None:
        # The flank alone, well above the faint row, without noise: no top between two valleys.
        yy = np.arange(40.0)[:, None]
        flank = np.repeat(6000.0 + 30000.0 * np.exp(-yy / 6.0), 102, axis=1)
        flank[:, ::2] += 40.0     # some grain, for the noise level
        self.assertEqual(
            lane_auto_detect._faint_rows_between_valleys(flank, 8, 24, True), (None, 0, None),
        )

    def test_one_row_in_the_region_is_boxed_as_before_and_none_is_counted(self) -> None:
        for region in TAIL_REGIONS:
            result = detect_lanes_in_roi(
                _under_a_strong_band(0), region, 3, light_on_dark=True, drawn_by_hand=True,
            )
            self.assertEqual(len(_rects(result)), 3)
            self.assertEqual(result["rows_not_boxed"], 0)
        with patch.object(
            lane_auto_detect, "_faint_rows_between_valleys", side_effect=AssertionError("not for this row"),
        ):
            result = detect_lanes_in_roi(
                _close_bands(0), CLOSE_REGIONS[0], 3, light_on_dark=True, drawn_by_hand=True,
            )
        self.assertEqual(len(_rects(result)), 3)
        self.assertEqual(result["rows_not_boxed"], 0)


class ClosePackedRegionTests(unittest.TestCase):
    """A region drawn closely round strong bands has no membrane of its own."""

    CENTRES = (50.0, 84.0, 118.0)
    REGION = (33.0, 32.0, 102.0, 16.0)

    @classmethod
    def _blot(cls, seed: int = 0) -> np.ndarray:
        # Long, tall bands that nearly touch: inside REGION most pixels are band.
        return _synthetic_blot(
            list(cls.CENTRES), [18000.0, 24000.0, 20000.0], lane_width=30.0, band_height=6.0, seed=seed,
        )

    def test_the_noise_read_from_the_darker_half_is_the_flanks_of_the_bands(self) -> None:
        region = lane_auto_detect._to_float_gray(self._blot())[32:48, 33:135]
        plain = lane_auto_detect._signal_and_grain(region, True)[0]
        by_steps = lane_auto_detect._signal_and_grain(region, True, noise_from_steps=True)[0]
        self.assertFalse(plain.any())
        self.assertTrue(by_steps.any())

    def test_drawn_by_hand_the_bands_are_boxed(self) -> None:
        for seed in range(4):
            result = detect_lanes_in_roi(self._blot(seed), self.REGION, 3, light_on_dark=True, drawn_by_hand=True)
            rects = _rects(result)
            self.assertEqual(len(rects), 3, seed)
            for (x, _y, width, _height), centre in zip(rects, self.CENTRES):
                self.assertLess(abs(x + width / 2.0 - centre), 3.0, (seed, rects))


class BandEndsTests(unittest.TestCase):
    REGION = (24.0, 47.0, 104.0, 14.0)    # round the strong row

    def test_a_band_weak_in_its_middle_keeps_both_ends(self) -> None:
        for seed in range(4):
            result = detect_lanes_in_roi(
                _long_exposure(seed, two_ends=True), self.REGION, 3, light_on_dark=True, drawn_by_hand=True,
            )
            rects = _rects(result)
            self.assertEqual(len(rects), 3, seed)
            for (x, _y, width, _height), left in zip(rects, LEFTS):
                self.assertLessEqual(x, left + 1, (seed, rects))
                self.assertGreaterEqual(x + width, left + LENGTH - 1, (seed, rects))
            # ... and no box reaches into its neighbour.
            for first, second in zip(rects, rects[1:]):
                self.assertLessEqual(first[0] + first[2], second[0] + 1e-6, (seed, rects))

    def test_the_last_band_keeps_its_far_end_at_the_edge_of_the_row(self) -> None:
        # The region ends right after the last band: nothing lies beyond it.
        result = detect_lanes_in_roi(
            _long_exposure(1, two_ends=True), (24.0, 47.0, 100.0, 14.0), 3, light_on_dark=True, drawn_by_hand=True,
        )
        x, _y, width, _height = _rects(result)[-1]
        self.assertGreaterEqual(x + width, LEFTS[-1] + LENGTH - 1)

    def test_bands_that_touch_are_parted_half_way_between_the_lanes_as_before(self) -> None:
        # No gap between these bands: where one ends is not read off a dip.
        centres = [40.0, 64.0, 88.0, 112.0, 136.0, 160.0]
        image = _synthetic_blot(centres, [20000.0] * 6, lane_width=23.0)
        region = (10.0, 10.0, 240.0, 70.0)
        plain = detect_lanes_in_roi(image, region, 6, light_on_dark=True)
        by_hand = detect_lanes_in_roi(image, region, 6, light_on_dark=True, drawn_by_hand=True)
        self.assertEqual(
            [(rect[0], rect[2]) for rect in _rects(by_hand)], [(rect[0], rect[2]) for rect in _rects(plain)],
        )


class TouchingBandsTests(unittest.TestCase):
    """Bands of unequal length that almost touch: no place holds them all foot to foot."""

    @staticmethod
    def _boxes(image: np.ndarray, region: tuple[float, float, float, float]) -> list[tuple]:
        return _rects(detect_lanes_in_roi(image, region, 3, light_on_dark=True, drawn_by_hand=True))

    def test_every_band_is_inside_its_own_box(self) -> None:
        for seed in range(4):
            image = _close_bands(seed)
            for region in CLOSE_REGIONS:
                rects = self._boxes(image, region)
                self.assertEqual(len(rects), 3, (seed, region))
                for (x, _y, width, _height), (left, right) in zip(rects, CLOSE_BANDS):
                    # The edge between two boxes lies on the strip of membrane
                    # between their bands, not on the end of one of them.
                    self.assertLessEqual(x, left + 1.5, (seed, region, rects))
                    self.assertGreaterEqual(x + width, right - 1.5, (seed, region, rects))

    def test_the_boxes_stay_equally_wide_and_beside_each_other(self) -> None:
        for seed in range(4):
            rects = self._boxes(_close_bands(seed), CLOSE_REGIONS[0])
            self.assertEqual(len({rect[2] for rect in rects}), 1, rects)
            for first, second in zip(rects, rects[1:]):
                self.assertLessEqual(first[0] + first[2], second[0] + 1e-6, (seed, rects))

    def test_sharing_the_misfit_out_evenly_left_the_last_band_cut(self) -> None:
        # What the step is for: without it the long last band loses its left end.
        image = _close_bands(0)
        with patch.object(lane_auto_detect, "_place_boxes_on_touching_bands", return_value=None):
            without = self._boxes(image, CLOSE_REGIONS[0])
        self.assertGreater(without[2][0], CLOSE_BANDS[2][0] + 1.5, without)
        self.assertLessEqual(self._boxes(image, CLOSE_REGIONS[0])[2][0], CLOSE_BANDS[2][0] + 1.5)

    def test_boxes_that_hold_their_bands_already_are_not_moved(self) -> None:
        # Bands with room between them never come to this step.
        image = _long_exposure(0)
        with patch.object(
            lane_auto_detect, "_place_boxes_on_touching_bands", side_effect=AssertionError("not needed"),
        ):
            rects = _rects(detect_lanes_in_roi(
                image, (24.0, 47.0, 104.0, 14.0), 3, light_on_dark=True, drawn_by_hand=True,
            ))
        self.assertEqual(len(rects), 3)

    def test_bands_that_run_into_each_other_have_no_end_to_hold(self) -> None:
        # Two bands with no dip between them: the line never comes down, so
        # there is nothing to tell where one ends, and nothing is changed.
        line = np.concatenate([np.zeros(4), np.full(12, 100.0), np.full(12, 60.0), np.zeros(4)])
        placed = lane_auto_detect._place_boxes_on_touching_bands(
            [3.0, 15.0], line, [(4.0, 16.0), (16.0, 28.0)], [(4.0, 16.0), (16.0, 28.0)], [8, 20], 11.0,
            [(0.0, 32.0)],
        )
        self.assertIsNone(placed)

    def test_the_boxes_get_no_wider_than_the_room_between_the_bands(self) -> None:
        # Bands of 10, 6 and 10 px with 2 px between them, and boxes of 11 px
        # asked for: the box in the middle has only 10 px between its neighbours' bands.
        line = np.zeros(40)
        for left, right in ((4, 14), (16, 22), (24, 34)):
            line[left:right] = 100.0
        spans = [(4.0, 14.0), (16.0, 22.0), (24.0, 34.0)]
        placed = lane_auto_detect._place_boxes_on_touching_bands(
            [2.5, 13.5, 24.5], line, spans, spans, [9, 19, 29], 11.0, [(0.0, 40.0)],
        )
        self.assertIsNotNone(placed)
        lefts, width = placed
        self.assertEqual(width, 10.0)
        for left, (first, last) in zip(lefts, spans):
            self.assertLessEqual(left, first)
            self.assertGreaterEqual(left + width, last)

    def test_whole_image_detection_does_not_use_it(self) -> None:
        image = _close_bands(0)
        with patch.object(
            lane_auto_detect, "_place_boxes_on_touching_bands", side_effect=AssertionError("drawn regions only"),
        ):
            result = detect_lanes_in_roi(image, CLOSE_REGIONS[0], 3, light_on_dark=True, whole_bands=True)
        self.assertEqual(len(_rects(result)), 3)


class BandInTheMiddleTests(unittest.TestCase):
    def test_each_box_has_its_band_in_the_middle(self) -> None:
        # Drawn with much more room below the row than above it.
        off = []
        for seed in range(6):
            result = detect_lanes_in_roi(
                _long_exposure(seed), (24.0, 49.0, 104.0, 17.0), 3, light_on_dark=True, drawn_by_hand=True,
            )
            rects = _rects(result)
            self.assertEqual(len(rects), 3, seed)
            off += [abs(y + height / 2.0 - (STRONG_ROW + 0.5)) for _x, y, _w, height in rects]
        self.assertLessEqual(max(off), 1.0, off)

    def test_the_box_is_not_moved_off_a_part_of_its_band(self) -> None:
        # A band with a faint second band right above it: centring on the
        # main band must not push the other one out of the box by more than
        # the share that counts as nothing.
        column = np.zeros(40)
        column[18:24] = 1.0
        column[12:18] = 0.25
        box_h, base_top = 14, 10
        sums = {off: float(column[base_top + off:base_top + off + box_h].sum()) for off in range(-4, 5)}
        best = max(sums, key=lambda off: (sums[off], -abs(off)))
        chosen = lane_auto_detect._offset_with_band_in_the_middle(column, base_top, box_h, sums, best, 4)
        self.assertGreaterEqual(sums[chosen], (1.0 - lane_auto_detect.BOX_SAME_SUM) * sums[best])


    def test_with_two_rows_in_the_region_each_box_stays_where_it_holds_most(self) -> None:
        # Drawn round both rows of the strong made-up blot: the largest sum
        # is what keeps a box of one row off the bands of the other.
        image = _long_exposure(0, faint=9000.0)
        region = (24.0, 33.0, 104.0, 30.0)
        plain = detect_lanes_in_roi(image, region, 3, light_on_dark=True)
        by_hand = detect_lanes_in_roi(image, region, 3, light_on_dark=True, drawn_by_hand=True)
        self.assertEqual(len(plain["rows"]), 2)
        self.assertEqual(
            [(rect[1], rect[3]) for rect in _rects(by_hand)], [(rect[1], rect[3]) for rect in _rects(plain)],
        )


class PolarityTests(unittest.TestCase):
    def test_the_whole_image_tells_light_bands_from_dark(self) -> None:
        image = _long_exposure(0)
        self.assertTrue(image_light_on_dark(image))
        self.assertFalse(image_light_on_dark(65535 - image))

    def test_a_region_filled_by_its_bands_reads_the_wrong_way_round_by_itself(self) -> None:
        # Why the window passes the whole image's answer: most of this region
        # is band, so its "background" is the band and the membrane looks like signal.
        image = np.full((90, 200), 3000.0)
        image[38:52, 30:170] = 30000.0
        image = np.clip(image + np.random.default_rng(1).normal(0, 60, image.shape), 0, 65535).astype(np.uint16)
        self.assertTrue(image_light_on_dark(image))
        region = lane_auto_detect._to_float_gray(image)[36:54, 28:172]
        self.assertFalse(lane_auto_detect.infer_light_on_dark(region))


class HandDrawnFlowTests(FlowCase):
    def test_a_faint_row_boxed_by_hand_gets_boxes_on_its_bands(self) -> None:
        window = self._open(_long_exposure(2), detect=False, tiff_compression="tiff_lzw")
        window.param_panel.set_lane_count_quietly(3)

        window.canvas.roi_changed.emit(QRectF(24, 33, 104, 14))
        self._pump(0.1)

        rows = window.canvas.ordered_auto_band_rows()
        self.assertEqual([len(row) for row in rows], [3])
        for (rect, _lane), left in zip(rows[0], LEFTS):
            self.assertLessEqual(rect.x(), left + 2)
            self.assertGreaterEqual(rect.right(), left + LENGTH - 2)
            # Round the faint band, from the low above it to the low before
            # the strong row (this row lies beside a stronger band), and
            # not into that row.
            self.assertLessEqual(rect.top(), FAINT_ROW - 3)
            self.assertGreaterEqual(rect.bottom(), FAINT_ROW + 3)
            self.assertGreaterEqual(rect.top(), FAINT_ROW - 9)
            self.assertLessEqual(rect.bottom(), STRONG_ROW - 6)
        self.assertIn("3 lane(s)", window._status_bar.currentMessage())

    def test_figure_layout_boxes_a_drawn_region_the_way_quantify_does(self) -> None:
        # A strip of the figure is cut round the same boxes as the ones measured.
        image = _close_bands(1)
        window = self._open(image, detect=False, tiff_compression="tiff_lzw")
        region = CLOSE_REGIONS[0]

        found = window._layout_auto_fit_detections(QRectF(*region), 3)

        self.assertIsNotNone(found)
        detections, _metadata = found
        got = sorted(
            (band["band_rect"].x(), band["band_rect"].y(), band["band_rect"].width(), band["band_rect"].height())
            for lane in detections for band in lane["bands"]
        )
        want = _rects(detect_lanes_in_roi(
            image, region, 3, light_on_dark=image_light_on_dark(image), drawn_by_hand=True,
        ))
        self.assertEqual(len(got), 3)
        for a, b in zip(got, want):
            for value, expected in zip(a, b):
                self.assertAlmostEqual(value, expected, places=6)
        for (x, _y, width, _height), (left, right) in zip(got, CLOSE_BANDS):
            self.assertLessEqual(x, left + 1.5, got)
            self.assertGreaterEqual(x + width, right - 1.5, got)

    def test_the_polarity_of_the_whole_image_goes_with_every_drawn_region(self) -> None:
        window = self._open(_long_exposure(2), detect=False, tiff_compression="tiff_lzw")
        window.param_panel.set_lane_count_quietly(3)
        seen: list[dict] = []
        real = lane_auto_detect.detect_lanes_in_roi

        def spy(*args, **kwargs):
            seen.append(kwargs)
            return real(*args, **kwargs)

        with patch("core.lane_auto_detect.detect_lanes_in_roi", side_effect=spy):
            window.canvas.roi_changed.emit(QRectF(24, 47, 104, 14))
        self._pump(0.1)

        # The region as it was dragged, and every time its row is boxed again.
        self.assertTrue(seen)
        for asked in seen:
            self.assertIs(asked["light_on_dark"], True)
            self.assertIs(asked["drawn_by_hand"], True)
        self.assertTrue(window._quant_state(window._active_slot_index)["light_on_dark"])


if __name__ == "__main__":
    unittest.main()
