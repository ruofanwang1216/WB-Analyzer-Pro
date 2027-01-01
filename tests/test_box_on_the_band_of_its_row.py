"""Detect Band puts the box of a lane on the band of its row, not on a speck beside it."""
from __future__ import annotations

import unittest
from functools import lru_cache

import numpy as np

from core.lane_auto_detect import _band_of_the_row, detect_lanes_in_roi

LANES = 9
BAND_ROW = 60


#: How strong the nine bands of the row are, over a membrane of 9,500: unequal, as on a real blot.
STRENGTHS = (4500.0, 3000.0, 4300.0, 4900.0, 3850.0, 7300.0, 5600.0, 5800.0, 7500.0)
#: The region dragged round the row: x, y, width, height.
REGION = (40.0, 48.0, 282.0, 24.0)


def _row_of_faint_bands(hot: tuple[tuple[int, int], ...] = (), *, seed: int = 3) -> np.ndarray:
    """A grainy long exposure: one row of nine faint bands; ``hot`` = (lane, rows below its band).

    A hot pixel is one pixel near the top of the range, as a long exposure
    has a few dozen of: across a lane it reads like a small second band.
    """
    height, width = 120, 348
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    image = np.full((height, width), 9500.0)
    centres = [62.5 + 29.8 * lane for lane in range(LANES)]
    for centre, strength in zip(centres, STRENGTHS):
        across = 1.0 / (1.0 + np.exp((np.abs(xx - centre) - 12.5) / 1.5))
        image += strength * across * np.exp(-0.5 * ((yy - BAND_ROW) / 1.6) ** 2)
    image += np.random.default_rng(seed).normal(0.0, 1460.0, size=image.shape)
    for lane, below in hot:
        image[BAND_ROW + below, int(round(centres[lane - 1])) + 3] = 61000.0
    return np.clip(image, 0, 65535).astype(np.uint16)


def _box_rows(image: np.ndarray) -> list[tuple[int, int]]:
    """First and last row of the box of each lane, for the region dragged round the row."""
    result = detect_lanes_in_roi(image, REGION, LANES, light_on_dark=True, drawn_by_hand=True)
    rows = []
    for lane in result["lanes"]:
        _x, top, _w, height = lane["bands"][0]["band_rect"]
        rows.append((int(top), int(top + height) - 1))
    return rows


class TheBandOfTheRowTest(unittest.TestCase):
    def test_a_top_beyond_the_foot_of_the_band_is_taken_out(self) -> None:
        column = np.array([0, 0, .02, .05, .19, .43, .42, .11, .03, .01, .01, .09, .15, .07, 0.0])
        own = _band_of_the_row(column, 3, 8)
        np.testing.assert_array_equal(own[:11], column[:11])
        self.assertTrue((own[11:] == 0).all())

    def test_a_top_above_the_band_is_taken_out_too(self) -> None:
        column = np.array([0, .12, .2, .02, 0, .01, .05, .2, .45, .4, .1, .02, 0, 0.0])
        own = _band_of_the_row(column, 6, 10)
        self.assertTrue((own[:3] == 0).all())
        np.testing.assert_array_equal(own[3:], column[3:])

    def test_two_bands_in_the_lines_of_the_row_stay_together(self) -> None:
        # A doublet: both tops lie in the lines of the band row.
        column = np.array([0, 0, .1, .4, .1, .02, .1, .35, .1, 0, 0.0])
        np.testing.assert_array_equal(_band_of_the_row(column, 2, 8), column)

    def test_what_runs_into_the_band_without_a_low_stays(self) -> None:
        # A shoulder below the band: the lane never comes down to the foot between them.
        column = np.array([0, 0, .1, .5, .3, .15, .2, .22, .1, .02, 0.0])
        np.testing.assert_array_equal(_band_of_the_row(column, 2, 4), column)

    def test_a_ripple_at_the_foot_is_not_another_top(self) -> None:
        column = np.array([0, .01, .1, .5, .45, .1, .01, .03, .02, 0.0])
        np.testing.assert_array_equal(_band_of_the_row(column, 2, 5), column)

    def test_a_lane_without_signal_is_left_as_it_is(self) -> None:
        column = np.zeros(12)
        np.testing.assert_array_equal(_band_of_the_row(column, 3, 8), column)


@lru_cache(maxsize=None)
def _plain_and_spotted(rows_below: int, seed: int, lanes: tuple[int, ...]):
    """The boxes of the row without hot pixels, and with one beside the band of each of ``lanes``."""
    plain = _box_rows(_row_of_faint_bands(seed=seed))
    spotted = _box_rows(_row_of_faint_bands(tuple((lane, rows_below) for lane in lanes), seed=seed))
    return plain, spotted


class BoxOnTheBandBesideAHotPixelTest(unittest.TestCase):
    """A hot pixel seven rows from the band used to draw the box two rows towards it."""

    SPOTTED = (3, 5, 8)

    def _plain_and_spotted(self, rows_below: int, seed: int):
        plain, spotted = _plain_and_spotted(rows_below, seed, self.SPOTTED)
        self.assertEqual(len(plain), LANES)
        self.assertEqual(len(spotted), LANES)
        return plain, spotted

    def _stays_on_the_band(self, rows_below: int) -> None:
        for seed in range(3, 13):
            plain, spotted = self._plain_and_spotted(rows_below, seed)
            for lane in range(1, LANES + 1):
                without, with_it = plain[lane - 1], spotted[lane - 1]
                if lane not in self.SPOTTED:
                    self.assertEqual(with_it, without, f"seed {seed}, lane {lane}")
                    continue
                # The grain may still settle a tie one row apart; the box is
                # not drawn the two rows towards the hot pixel.
                self.assertLessEqual(abs(with_it[0] - without[0]), 1, f"seed {seed}, lane {lane}")
                self.assertLessEqual(
                    abs((with_it[0] + with_it[1]) / 2.0 - BAND_ROW), 1.0, f"seed {seed}, lane {lane}"
                )

    def test_a_hot_pixel_below_a_band_does_not_draw_the_box_down(self) -> None:
        self._stays_on_the_band(7)

    def test_a_hot_pixel_above_a_band_does_not_draw_the_box_up(self) -> None:
        self._stays_on_the_band(-7)

    def test_most_boxes_stand_where_they_stand_without_the_hot_pixel(self) -> None:
        same = total = 0
        for rows_below in (7, -7):
            for seed in range(3, 13):
                plain, spotted = self._plain_and_spotted(rows_below, seed)
                for lane in self.SPOTTED:
                    total += 1
                    same += spotted[lane - 1] == plain[lane - 1]
        self.assertGreaterEqual(same, 0.75 * total, f"{same} of {total}")


if __name__ == "__main__":
    unittest.main()
