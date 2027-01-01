"""Neighbouring boxes of a row meet at the lowest point between two bands that run into each other.

Detect Band gives the boxes of a row one width.  Bands of unequal length
that run into each other cannot all be held from side to side by such boxes:
the side two boxes share then lies off the lowest point between the bands
(``box_fit.meet_in_the_valley``).
"""
from __future__ import annotations

import unittest

import numpy as np
from PySide6.QtCore import QRectF
from scipy.ndimage import gaussian_filter

from core.band_clarity import pixel_noise
from core.box_fit import meet_in_the_valley
from test_quantify_flow import FlowCase

# Three bands of unequal length, two columns of membrane between the first
# two and three between the last two: blurred, they run into each other.
SPANS = ((20, 53), (55, 81), (84, 118))
VALLEYS = (54.0, 82.5)          # the middle of each gap
TOPS = (30000.0, 34000.0, 38000.0)
BAND_ROWS = (36, 42)
# What Detect Band places: one width, side by side.
EQUAL = [(20.0, 33.0, 33.0, 12.0), (53.0, 33.0, 33.0, 12.0), (86.0, 33.0, 33.0, 12.0)]
SEEDS = range(6)


def _row(seed: int = 0, spans=SPANS, tops=TOPS, dark: bool = False) -> np.ndarray:
    h, w = 80, 140
    image = np.zeros((h, w))
    for (left, right), top in zip(spans, tops):
        image[BAND_ROWS[0]:BAND_ROWS[1], left:right] += top
    image = gaussian_filter(image, (1.5, 2.2))
    image = (60000.0 - image) if dark else (5000.0 + image)
    image += np.random.default_rng(seed).normal(0.0, 300.0, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


def _met(image: np.ndarray, boxes=EQUAL, rows=(1, 1, 1), **more):
    return meet_in_the_valley(image, boxes, list(rows), noise=pixel_noise(image), **more)


class MeetInTheValleyTests(unittest.TestCase):
    def test_the_shared_sides_go_to_the_lowest_point_between_the_bands(self) -> None:
        for seed in SEEDS:
            boxes = _met(_row(seed))
            first, second, third = boxes
            # The boxes still touch, at the valleys (within a column).
            self.assertEqual(first[0] + first[2], second[0], seed)
            self.assertEqual(second[0] + second[2], third[0], seed)
            self.assertLessEqual(abs(second[0] - VALLEYS[0]), 1.0, (seed, boxes))
            self.assertLessEqual(abs(third[0] - VALLEYS[1]), 1.0, (seed, boxes))
            # The outer sides, and every top and bottom, are as they were.
            self.assertEqual(first[0], EQUAL[0][0], seed)
            self.assertEqual(third[0] + third[2], EQUAL[2][0] + EQUAL[2][2], seed)
            self.assertEqual([(box[1], box[3]) for box in boxes], [(box[1], box[3]) for box in EQUAL], seed)

    def test_every_band_is_then_in_its_own_box(self) -> None:
        # Before, the box of the middle band held the first columns of the third band.
        image = _row(0)
        for (left, right), (x, _y, width, _height) in zip(SPANS, _met(image)):
            self.assertLessEqual(x, left)
            self.assertGreaterEqual(x + width, right)
        self.assertGreater(EQUAL[1][0] + EQUAL[1][2], SPANS[2][0])     # the fault that is put right

    def test_dark_bands_on_a_light_ground(self) -> None:
        image = _row(0, dark=True)
        self.assertEqual(_met(image, light_on_dark=False), _met(_row(0)))

    def test_bands_with_membrane_between_them_keep_their_boxes(self) -> None:
        apart = ((20, 48), (56, 78), (88, 118))
        for seed in SEEDS:
            self.assertEqual(_met(_row(seed, spans=apart)), EQUAL, seed)

    def test_one_smear_without_a_dip_is_not_parted(self) -> None:
        for seed in SEEDS:
            self.assertEqual(_met(_row(seed, spans=((20, 118),), tops=(30000.0,))), EQUAL, seed)

    def test_boxes_that_lie_apart_are_not_drawn_together(self) -> None:
        # The bands run into each other, but the boxes were set apart (by
        # hand, say): nothing is known of what the gap is for.
        apart = [(20.0, 33.0, 24.0, 12.0), (56.0, 33.0, 22.0, 12.0), (92.0, 33.0, 26.0, 12.0)]
        self.assertEqual(_met(_row(0), boxes=apart), apart)

    def test_a_box_without_a_band_keeps_its_sides(self) -> None:
        # Nothing is parted from an empty box: only the side between the two
        # boxes with a band moves.
        boxes = _met(_row(0), seen=[True, True, False])
        self.assertLessEqual(abs(boxes[1][0] - VALLEYS[0]), 1.0, boxes)
        self.assertEqual(boxes[2], EQUAL[2])
        self.assertEqual(boxes[1][0] + boxes[1][2], EQUAL[1][0] + EQUAL[1][2])
        self.assertEqual(_met(_row(0), seen=[True, False, True]), EQUAL)

    def test_bands_that_end_before_they_meet_keep_their_boxes(self) -> None:
        # The line between the two bands falls under a quarter of the lower
        # top: each band has an end there, and the boxes are left alone.
        nearly = ((20, 50), (57, 79), (86, 118))
        for seed in SEEDS:
            self.assertEqual(_met(_row(seed, spans=nearly)), EQUAL, seed)

    def test_a_row_that_is_kept_as_it_is_stays(self) -> None:
        self.assertEqual(_met(_row(0), fixed_rows=[1]), EQUAL)

    def test_boxes_of_different_rows_are_not_neighbours(self) -> None:
        self.assertEqual(_met(_row(0), rows=(1, 2, 3)), EQUAL)

    def test_no_box_is_left_narrower_than_half_of_what_it_was(self) -> None:
        # Boxes placed far off their bands: the valley lies deep inside one of them.
        off = [(20.0, 33.0, 60.0, 12.0), (80.0, 33.0, 20.0, 12.0), (100.0, 33.0, 19.0, 12.0)]
        for before, after in zip(off, _met(_row(0), boxes=off)):
            self.assertGreaterEqual(after[2], before[2] / 2.0)


class MeetInTheValleyFlowTests(FlowCase):
    def test_a_region_round_joined_bands_gives_boxes_that_meet_in_the_valleys(self) -> None:
        window = self._open(_row(0), detect=False)
        window.param_panel.lane_count.setValue(3)
        index = window._active_slot_index
        window._on_quant_region_drawn(index, QRectF(14, 30, 112, 18))
        self._pump(0.1)

        boxes = sorted(
            (m["box_x"], m["box_y"], m["box_width"], m["box_height"])
            for row in window._quant_session.rows() for m in row.measurements
        )
        self.assertEqual(len(boxes), 3)
        self.assertLessEqual(abs(boxes[1][0] - VALLEYS[0]), 1.0, boxes)
        self.assertLessEqual(abs(boxes[2][0] - VALLEYS[1]), 1.0, boxes)
        self.assertEqual(boxes[0][0] + boxes[0][2], boxes[1][0], boxes)
        self.assertEqual(boxes[1][0] + boxes[1][2], boxes[2][0], boxes)
        for (left, right), (x, _y, width, _height) in zip(SPANS, boxes):
            self.assertLessEqual(x, left + 1)
            self.assertGreaterEqual(x + width, right - 1)
        # The export does not call boxes of different widths "of the same size".
        self.assertNotEqual(boxes[0][2], boxes[1][2])


if __name__ == "__main__":
    unittest.main()
