"""Detect Band makes the boxes of a row tall enough to hold their bands."""
from __future__ import annotations

import numpy as np

from core import measure
from core.box_fit import TARGET_SHARE, fit_boxes_to_bands, rows_needed, share_held
from test_known_answer import BAND_Y, known_blot

#: Half-height of a band that a 12 px box holds about two thirds of.
TALL = {"band_sigma": 6.0, "height": 160}


def fitted(image, boxes, rows_of=None, **kwargs):
    rows_of = [1] * len(boxes) if rows_of is None else rows_of
    kwargs.setdefault("noise", 60.0)
    kwargs.setdefault("image_height", float(image.shape[0]))
    return fit_boxes_to_bands(image, boxes, rows_of, **kwargs)


def shares(image, boxes, rows_of=None):
    """The share of its band that each box holds, measured the way the window does."""
    rows_of = [1] * len(boxes) if rows_of is None else rows_of
    rois = [{"profile": {"rect": box}, "band": row} for box, row in zip(boxes, rows_of)]
    measure.set_baseline_reach(image, rois, noise=60.0)
    return [share_held(measure.lane_curve(image, roi["profile"])) for roi in rois]


def test_boxes_on_the_flanks_of_their_bands_are_made_taller():
    image, boxes, _truth = known_blot(**TALL)
    assert max(shares(image, boxes)) < 0.75
    taller = fitted(image, boxes)
    # One height for the row, the sides as they were, tops and bottoms on whole rows.
    assert len({(box[1], box[3]) for box in taller}) == 1
    assert [(box[0], box[2]) for box in taller] == [(box[0], box[2]) for box in boxes]
    assert all(float(value).is_integer() for box in taller for value in box)
    assert taller[0][3] > boxes[0][3]
    # The band is in the middle of its box: as much is added above as below.
    assert abs((taller[0][1] + taller[0][3] / 2.0) - BAND_Y) <= 1.0
    held = shares(image, taller)
    assert np.median(held) >= TARGET_SHARE - 0.03
    # Not much more than was asked for.
    assert np.median(held) < TARGET_SHARE + 0.06


def test_boxes_that_hold_their_bands_stay_as_they_are():
    image, boxes, _truth = known_blot(band_sigma=1.5)
    assert min(shares(image, boxes)) > 0.95
    assert fitted(image, boxes) == [tuple(float(value) for value in box) for box in boxes]


def test_a_higher_share_asks_for_a_taller_box():
    image, boxes, _truth = known_blot(**TALL)
    heights = [fitted(image, boxes, target=target)[0][3] for target in (0.80, 0.90, 0.95)]
    assert heights[0] < heights[1] < heights[2]
    curve = measure.lane_curve(image, {"rect": boxes[-1]})
    assert sum(rows_needed(curve, 0.80)) < sum(rows_needed(curve, 0.95))


def test_a_box_does_not_run_into_the_band_of_another_row():
    # A second band row 14 px under the first: the valley between them ends the boxes.
    def second_row(yy, xx):
        return sum(
            amount * np.exp(-0.5 * ((yy - (BAND_Y + 14)) / 4.0) ** 2)
            * ((xx >= left + 2) & (xx < left + 22))
            for amount, left in zip([2000.0] * 6, range(20, 20 + 6 * 34, 34))
        )

    image, boxes, _truth = known_blot([2000.0] * 6, band_sigma=4.0, extra=second_row)
    lower = [(x, y + 14.0, w, h) for x, y, w, h in boxes]
    both = fitted(image, list(boxes) + lower, [1] * 6 + [2] * 6)
    upper_after, lower_after = both[:6], both[6:]
    for above, below in zip(upper_after, lower_after):
        assert above[1] + above[3] <= below[1]
    # Neither row reaches the middle of the other band.
    assert all(box[1] + box[3] <= BAND_Y + 14 - 4 for box in upper_after)
    assert all(box[1] >= BAND_Y + 4 for box in lower_after)


def test_rows_that_are_fixed_and_limits_are_kept():
    image, boxes, _truth = known_blot(**TALL)
    as_given = [tuple(float(value) for value in box) for box in boxes]
    assert fitted(image, boxes, fixed_rows=[1]) == as_given
    top, bottom = boxes[0][1] - 1.0, boxes[0][1] + boxes[0][3] + 2.0
    held_in = fitted(image, boxes, limits=(top, bottom))
    assert {(box[1], box[1] + box[3]) for box in held_in} == {(top, bottom)}


def test_lanes_without_a_band_do_not_set_the_height_but_are_resized_with_the_row():
    image, boxes, _truth = known_blot([4000.0, 4000.0, 0.0, 4000.0, 4000.0, 0.0], **TALL)
    counts = [True, True, False, True, True, False]
    taller = fitted(image, boxes, counts=counts)
    assert len({(box[1], box[3]) for box in taller}) == 1
    assert taller[0][3] > boxes[0][3]
    # With no lane that counts, nothing is known about the band: the row stays.
    assert fitted(image, boxes, counts=[False] * 6) == [tuple(float(v) for v in box) for box in boxes]


def test_dark_bands_on_a_light_ground_are_held_the_same_way():
    image, boxes, _truth = known_blot(**TALL)
    top = int(np.iinfo(image.dtype).max)
    dark = (top - image).astype(image.dtype)
    assert fitted(dark, boxes, light_on_dark=False) == fitted(image, boxes)


# ── In the window ─────────────────────────────────────────────────────────────

from unittest.mock import patch  # noqa: E402

from PySide6.QtCore import QRectF  # noqa: E402

from test_quantify_flow import FlowCase  # noqa: E402


def low_boxes(*_args, **_kwargs) -> dict:
    """As when the detector ends the boxes on the flanks of tall bands: 12 rows for a band of 6 rows half-height."""
    _image, boxes, _truth = known_blot(**TALL)
    lanes = [
        {"lane_index": lane + 1, "lane_rect": box,
         "bands": [{"band_rect": box, "band_index": 1, "row_index": 1}]}
        for lane, box in enumerate(boxes)
    ]
    return {"lanes": lanes, "rows": [1], "adjacent_rows": [], "light_on_dark": True}


class BoxesHoldTheirBandsFlowTests(FlowCase):
    def _boxes(self, window) -> list[tuple]:
        return [
            (m["box_x"], m["box_y"], m["box_width"], m["box_height"])
            for row in self._rows(window) for m in row.measurements
        ]

    def _drag(self, window, region: QRectF) -> list[tuple]:
        window.param_panel.lane_count.setValue(6)
        with patch("core.lane_auto_detect.detect_lanes_in_roi", low_boxes):
            window._on_quant_region_drawn(window._active_slot_index, region)
        self._pump(0.1)
        return self._boxes(window)

    def test_a_dragged_region_gives_boxes_that_hold_their_bands(self) -> None:
        image, boxes, _truth = known_blot(**TALL)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        placed = self._drag(window, QRectF(14, 30, 215, 70))
        self.assertEqual(len(placed), 6)
        self.assertEqual(len({(box[1], box[3]) for box in placed}), 1)
        self.assertGreater(placed[0][3], boxes[0][3])
        # What the window places is what the rule says for these boxes.
        raw = window.canvas.raw_pixels_for_estimation()
        self.assertEqual(placed, fit_boxes_to_bands(
            raw, boxes, [1] * 6, noise=window._quant_pixel_noise(index),
            image_height=float(image.shape[0]), limits=(30.0, 100.0),
        ))
        held = shares(image, placed)
        self.assertGreaterEqual(float(np.median(held)), TARGET_SHARE - 0.03)

    def test_the_boxes_stay_inside_what_was_dragged(self) -> None:
        image, boxes, _truth = known_blot(**TALL)
        window = self._open(image, detect=False)
        placed = self._drag(window, QRectF(14, 53, 215, 14))       # rows 53 to 67 only
        self.assertEqual({(box[1], box[1] + box[3]) for box in placed}, {(53.0, 67.0)})

    def test_detect_band_on_the_whole_image_does_the_same_and_leaves_other_rows(self) -> None:
        image, boxes, _truth = known_blot(**TALL)
        window = self._open(image, detect=False)
        index = window._active_slot_index
        found = {
            "rows": [{"lanes": low_boxes()["lanes"]}], "lane_count": 6, "light_on_dark": True,
            "adjacent_rows": [], "declined": None, "rows_left_out": 0,
        }
        with patch("core.blot_auto_detect.detect_blot", lambda *_a, **_k: found):
            self.assertTrue(window._quant_detect_slot(index, lane_count=6))
        self._pump(0.1)
        placed = self._boxes(window)
        self.assertEqual(len({(box[1], box[3]) for box in placed}), 1)
        self.assertGreater(placed[0][3], boxes[0][3])
        # A second row boxed by hand below: the first row keeps its boxes.
        window.param_panel.lane_count.setValue(6)
        window._on_quant_region_drawn(index, QRectF(14, 120, 215, 20))
        self._pump(0.1)
        self.assertEqual(len(self._boxes(window)), 12)
        self.assertEqual(self._boxes(window)[:6], placed)
