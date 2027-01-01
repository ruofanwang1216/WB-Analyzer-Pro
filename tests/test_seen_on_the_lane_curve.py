"""A faint band close beside a stronger one is seen on its lane curve.

Beside a stronger band the strips above and below a box lie on the flank of
that band and on the next band, so the contrast against them finds no band
where the lane curve shows a peak of its own
(``band_clarity.seen_on_the_lane_curve``).
"""
from __future__ import annotations

import unittest

import numpy as np
from PySide6.QtCore import QRectF
from scipy.ndimage import gaussian_filter

from core import band_clarity
from core.measure import profile_background, set_baseline_reach
from test_hand_drawn_rows import FLANK_FAINT, FLANK_LOWER, FLANK_STRONG, TAIL_LANES
from test_quantify_flow import FlowCase

SEEDS = range(6)
# Rows of the boxes round the faint row (its top is line 50, the valley under it line 53).
BOX_TOP, BOX_HEIGHT = 47, 7


def _blot(seed: int = 0, faint: float = 1500.0) -> np.ndarray:
    """Three lanes: a strong band, its flank, a faint row on the flank, and a second row under it.

    As ``test_hand_drawn_rows._two_rows_on_a_flank`` with less noise, and with
    the faint row as high as asked (0: an empty place between the strong band
    and the second row).
    """
    h, w = 100, 160
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    image = np.zeros((h, w))
    for left, right in TAIL_LANES:
        inside = ((xx >= left) & (xx < right)).astype(np.float64)
        image += 50000.0 * inside * np.exp(-0.5 * ((yy - FLANK_STRONG) / 2.5) ** 2)
        image += 30000.0 * inside * (yy > FLANK_STRONG) * np.exp(-(yy - FLANK_STRONG) / 6.0)
        image += faint * inside * np.exp(-0.5 * ((yy - FLANK_FAINT) / 1.5) ** 2)
        image += 3500.0 * inside * np.exp(-0.5 * ((yy - FLANK_LOWER) / 1.5) ** 2)
    image = 6000.0 + gaussian_filter(image, (0.9, 1.2))
    image += np.random.default_rng(seed).normal(0.0, 400.0, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


def _boxes(top: int = BOX_TOP, height: int = BOX_HEIGHT) -> list[tuple[float, float, float, float]]:
    return [(float(left), float(top), float(right - left), float(height)) for left, right in TAIL_LANES]


def _rois(image: np.ndarray, boxes, noise: float) -> list[dict]:
    rois = [
        {"x": x, "y": y, "width": w, "height": h, "lane": lane, "band": 1,
         "profile": {"rect": (x, y, w, h)}}
        for lane, (x, y, w, h) in enumerate(boxes, start=1)
    ]
    set_baseline_reach(image, rois, noise=noise)
    return rois


class SeenOnTheLaneCurveTests(unittest.TestCase):
    def _judged(self, image: np.ndarray, boxes=None, **more) -> tuple[list[bool], list[bool], list[dict]]:
        boxes = boxes or _boxes()
        noise = band_clarity.pixel_noise(image)
        rois = _rois(image, boxes, noise)
        before = band_clarity.boxes_seen(image, boxes, noise=noise)
        after = band_clarity.seen_on_the_lane_curve(image, rois, before, noise=noise, **more)
        return before, after, rois

    def test_the_strips_find_no_band_and_the_lane_curve_does(self) -> None:
        for seed in SEEDS:
            before, after, rois = self._judged(_blot(seed))
            # The cause: the strips above and below lie on the strong band and on the second row.
            self.assertEqual(before, [False] * 3, seed)
            self.assertTrue(all(roi["near_stronger"] for roi in rois), seed)
            self.assertEqual(after, [True] * 3, seed)

    def test_an_empty_place_beside_the_strong_band_stays_without_a_band(self) -> None:
        for seed in SEEDS:
            before, after, _rois_ = self._judged(_blot(seed, faint=0.0))
            self.assertEqual(before, [False] * 3, seed)
            self.assertEqual(after, [False] * 3, seed)

    def test_a_box_on_the_flank_has_no_peak_of_its_own(self) -> None:
        # Higher up the flank of the strong band: the curve only falls there.
        for seed in SEEDS:
            image = _blot(seed)
            noise = band_clarity.pixel_noise(image)
            for roi in _rois(image, _boxes(top=37, height=7), noise):
                kinds = profile_background(image, roi["profile"])["kinds"]
                self.assertNotEqual(tuple(kinds), ("valley", "valley"), (seed, kinds))
                self.assertFalse(
                    band_clarity.peak_of_its_own(image, roi["profile"], noise=noise), seed,
                )

    def test_a_box_that_measures_no_more_than_an_empty_one_stays_without_a_band(self) -> None:
        _before, after, _rois_ = self._judged(_blot(0), never=[False, True, False])
        self.assertEqual(after, [True, False, True])

    def test_a_box_away_from_a_stronger_band_is_left_as_it_was(self) -> None:
        image = _blot(0)
        noise = band_clarity.pixel_noise(image)
        rois = _rois(image, _boxes(), noise)
        for roi in rois:
            roi["near_stronger"] = False
        self.assertEqual(
            band_clarity.seen_on_the_lane_curve(image, rois, [False] * 3, noise=noise), [False] * 3,
        )

    def test_a_box_in_which_a_band_was_seen_stays_seen(self) -> None:
        image = _blot(0, faint=0.0)
        noise = band_clarity.pixel_noise(image)
        rois = _rois(image, _boxes(), noise)
        self.assertEqual(
            band_clarity.seen_on_the_lane_curve(image, rois, [True] * 3, noise=noise), [True] * 3,
        )

    def test_boxes_measured_on_the_strips_are_not_judged(self) -> None:
        # Without a lane profile to measure on (the strips of version 1.0) nothing changes.
        image = _blot(0)
        noise = band_clarity.pixel_noise(image)
        rois = _rois(image, _boxes(), noise)
        for roi in rois:
            roi["compare_profile"] = roi.pop("profile")
        self.assertEqual(
            band_clarity.seen_on_the_lane_curve(image, rois, [False] * 3, noise=noise), [False] * 3,
        )


class SeenOnTheLaneCurveFlowTests(FlowCase):
    def test_a_faint_row_under_a_strong_band_is_not_called_empty(self) -> None:
        window = self._open(_blot(0), detect=False)
        window.param_panel.lane_count.setValue(3)
        index = window._active_slot_index
        window._on_quant_region_drawn(index, QRectF(26, 44, 102, 9))
        self._pump(0.1)

        measured = [m for row in window._quant_session.rows() for m in row.measurements]
        self.assertEqual(len(measured), 3)
        self.assertEqual([m["band_seen"] for m in measured], [True] * 3)
        self.assertEqual([m["Near stronger"] for m in measured], [True] * 3)
        codes = [code for code, _details in window._quant_session.warnings()]
        self.assertNotIn("no_band", codes)
        # The boxes are drawn as boxes with a band (not dashed).
        items = window._image_panels[index].canvas._ordered_auto_band_items_row_major()
        self.assertTrue(all(item.band_seen() for item in items))
        sheets = window._quant_export_sheets()
        self.assertEqual(list(sheets["Band measurements"]["Band seen"]), ["yes"] * 3)
        method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
        self.assertIn("a peak of its own", method["Band seen"])


if __name__ == "__main__":
    unittest.main()
