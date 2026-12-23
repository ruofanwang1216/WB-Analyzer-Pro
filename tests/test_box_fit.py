"""Detect Band makes the boxes of a row tall enough to hold their bands."""
from __future__ import annotations

import numpy as np

import pytest

from core import box_fit, measure
from core.box_fit import (
    TARGET_SHARE, end_where_counting_ends, fit_boxes_to_bands, off_the_flank, rows_needed,
    share_held,
)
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


# ── A box does not begin on the flank of a stronger band ─────────────────────


def strong_row_above(yy, xx):
    """A strong band 14 rows above every band of ``known_blot``: its flank reaches their boxes."""
    return sum(
        30000.0 * np.exp(-0.5 * ((yy - (BAND_Y - 14)) / 3.0) ** 2) * ((xx >= left + 2) & (xx < left + 22))
        for left in range(20, 20 + 6 * 34, 34)
    )


def kinds_and_errors(image, boxes, truth):
    """How each end of the baseline was found, and the value against the amount put in (%)."""
    rois = [{"profile": {"rect": box}, "band": 1} for box in boxes]
    measure.set_baseline_reach(image, rois, noise=60.0)
    found = [measure.profile_background(image, roi["profile"]) for roi in rois]
    return (
        [one["kinds"] for one in found],
        [100.0 * (one["net"] / amount - 1.0) for one, amount in zip(found, truth)],
    )


def test_a_box_that_begins_on_the_flank_of_a_stronger_band_is_moved_to_the_valley():
    readings = []
    for shift in (-2.0, -1.0, 0.0):
        image, boxes, truth = known_blot(extra=strong_row_above)
        boxes = [(x, y + shift, width, height) for x, y, width, height in boxes]
        kinds, errors = kinds_and_errors(image, boxes, truth)
        on_the_flank = [kind[0] == measure.ANCHOR_SHOULDER for kind in kinds]
        # The weakest bands: the first row of the box, on the flank, is its strongest.
        assert on_the_flank[0] and not on_the_flank[-1]
        moved = off_the_flank(image, boxes, [1] * 6, noise=60.0)
        kinds_after, errors_after = kinds_and_errors(image, moved, truth)
        for before, after, was_on, kind in zip(boxes, moved, on_the_flank, kinds_after):
            assert kind[0] == measure.ANCHOR_VALLEY
            # Rows are taken off the top only, and only of the boxes that were on the flank.
            assert (after != before) == was_on
            assert (after[0], after[2], after[1] + after[3]) == (before[0], before[2], before[1] + before[3])
            assert after[1] >= before[1]
        # The other boxes read what they read.
        assert [e for e, was_on in zip(errors_after, on_the_flank) if not was_on] == [
            e for e, was_on in zip(errors, on_the_flank) if not was_on
        ]
        readings.append((errors[0], errors_after[0]))
    # Cut off at the box edge, the weakest band read 54 to 292% too high, by
    # where the box began; from the valley it reads the same wherever it began
    # (low, as every band under a strong one: see Known limits).
    at_the_edge = [reading[0] for reading in readings]
    from_the_valley = [reading[1] for reading in readings]
    assert max(at_the_edge) - min(at_the_edge) > 100.0
    assert max(from_the_valley) - min(from_the_valley) < 5.0
    assert -60.0 < min(from_the_valley) and max(from_the_valley) < 0.0


def strong_rows_above_and_below(yy, xx):
    """A strong band 14 rows above and another 14 rows below every band of ``known_blot``."""
    return strong_row_above(yy, xx) + sum(
        30000.0 * np.exp(-0.5 * ((yy - (BAND_Y + 14)) / 3.0) ** 2) * ((xx >= left + 2) & (xx < left + 22))
        for left in range(20, 20 + 6 * 34, 34)
    )


def test_a_box_between_two_stronger_bands_is_taken_off_both_flanks():
    image, boxes, truth = known_blot(extra=strong_rows_above_and_below)
    tall = [(x, y - 2.0, width, height + 4.0) for x, y, width, height in boxes]
    kinds, _errors = kinds_and_errors(image, tall, truth)
    # The box of the weakest band has its strongest row at an edge, on a flank.
    assert measure.ANCHOR_SHOULDER in kinds[0]
    moved = off_the_flank(image, tall, [1] * 6, noise=60.0)
    kinds_after, errors_after = kinds_and_errors(image, moved, truth)
    for before, after, kind in zip(tall, moved, kinds_after):
        assert kind == (measure.ANCHOR_VALLEY, measure.ANCHOR_VALLEY)
        # Rows are only taken off: the box stays inside the one it was.
        assert (after[0], after[2]) == (before[0], before[2])
        assert after[1] >= before[1] and after[1] + after[3] <= before[1] + before[3]
    assert moved[0] != tall[0]
    assert all(-70.0 < error < 0.0 for error in errors_after)


def test_a_box_whose_profile_only_falls_from_its_edge_stays_on_it():
    # A box on the lower flank of its band (the band is cut by the box): no valley inside.
    image, boxes, _truth = known_blot(band_sigma=4.0)
    low = [(x, 62.0, width, 10.0) for x, _y, width, _height in boxes]
    kinds, _errors = kinds_and_errors(image, low, _truth)
    assert all(kind[0] == measure.ANCHOR_SHOULDER for kind in kinds)
    assert off_the_flank(image, low, [1] * 6, noise=60.0) == low
    # A bump of the grain beyond a dip is not a band (it does not stand out).
    image, boxes, truth = known_blot(extra=strong_row_above)
    assert off_the_flank(image, boxes, [1] * 6, noise=60.0) != boxes
    with patch.object(box_fit, "STANDS_OUT", 1e6):
        assert off_the_flank(image, boxes, [1] * 6, noise=60.0) == boxes
    # Rows that are fixed are left alone.
    assert off_the_flank(image, boxes, [1] * 6, noise=60.0, fixed_rows=[1]) == boxes


# ── A box ends where counting ends ───────────────────────────────────────────


def measured_rows(image, boxes, rows_of=None):
    """Net volume and the two ends of the baseline of each box, as the window measures them."""
    rows_of = [1] * len(boxes) if rows_of is None else rows_of
    rois = [{"profile": {"rect": box}, "band": row} for box, row in zip(boxes, rows_of)]
    measure.set_baseline_reach(image, rois, noise=60.0)
    found = [measure.profile_background(image, roi["profile"]) for roi in rois]
    return [one["net"] for one in found], [one["rows"] for one in found]


def box_rows(box):
    return int(box[1]), int(box[1] + box[3]) - 1


def too_tall(**kwargs):
    """Boxes of 24 rows round bands a few rows tall: some baselines end inside their box."""
    image, boxes, _truth = known_blot(band_sigma=1.5, **kwargs)
    return image, [(x, y - 6.0, width, height + 12.0) for x, y, width, height in boxes]


def test_a_box_that_reaches_past_what_is_counted_is_cut_back_to_it():
    image, boxes = too_tall()
    nets, ends = measured_rows(image, boxes)
    cut = end_where_counting_ends(image, boxes, [1] * 6, noise=60.0)
    reached_past = [
        first < above or last > below
        for (first, last), (above, below) in zip(map(box_rows, boxes), ends)
    ]
    assert any(reached_past) and not all(reached_past)
    for before, after, (above, below), past in zip(boxes, cut, ends, reached_past):
        first, last = box_rows(before)
        # Each end of the box: where it was, or at the end of the baseline inside it.
        assert box_rows(after) == (max(first, above), min(last, below))
        assert (after != before) == past
        assert (after[0], after[2]) == (before[0], before[2])
    # No value changes, and the baselines are where they were.
    nets_after, ends_after = measured_rows(image, cut)
    assert nets_after == pytest.approx(nets, rel=1e-12)
    assert ends_after == ends
    # Cut once, the boxes stay.
    assert end_where_counting_ends(image, cut, [1] * 6, noise=60.0) == cut


def test_boxes_inside_their_baselines_and_rows_that_are_fixed_stay():
    image, boxes, _truth = known_blot()
    as_given = [tuple(float(value) for value in box) for box in boxes]
    assert end_where_counting_ends(image, boxes, [1] * 6, noise=60.0) == as_given
    image, tall = too_tall()
    assert end_where_counting_ends(image, tall, [1] * 6, noise=60.0, fixed_rows=[1]) == tall
    # Only the rows that are fixed: here the first three boxes.
    rows_of = [1, 1, 1, 2, 2, 2]
    partly = end_where_counting_ends(image, tall, rows_of, noise=60.0, fixed_rows=[1])
    assert partly[:3] == tall[:3]
    assert partly != tall


def test_a_cut_that_would_change_a_value_is_undone():
    image, boxes = too_tall()
    cut = end_where_counting_ends(image, boxes, [1] * 6, noise=60.0)
    changed = [index for index in range(6) if cut[index] != boxes[index]]
    odd = changed[0]
    real = box_fit.profile_background

    def moved_by_the_cut(raw, spec, **kwargs):
        found = dict(real(raw, spec, **kwargs))
        if tuple(spec["rect"]) == cut[odd]:
            found["net"] = found["net"] * 1.01
        return found

    with patch.object(box_fit, "profile_background", moved_by_the_cut):
        careful = end_where_counting_ends(image, boxes, [1] * 6, noise=60.0)
    assert careful[odd] == boxes[odd]
    assert [careful[index] for index in changed[1:]] == [cut[index] for index in changed[1:]]


def test_a_box_is_not_cut_to_fewer_than_three_rows_and_dark_bands_go_the_same_way():
    image, boxes = too_tall()
    real = box_fit.profile_background

    def two_rows(raw, spec, **kwargs):
        found = dict(real(raw, spec, **kwargs))
        found["rows"] = (BAND_Y, BAND_Y + 1)
        return found

    with patch.object(box_fit, "profile_background", two_rows):
        assert end_where_counting_ends(image, boxes, [1] * 6, noise=60.0) == boxes
    top = int(np.iinfo(image.dtype).max)
    dark = (top - image).astype(image.dtype)
    assert end_where_counting_ends(
        dark, boxes, [1] * 6, noise=60.0, light_on_dark=False,
    ) == end_where_counting_ends(image, boxes, [1] * 6, noise=60.0)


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

    def test_a_box_placed_by_detect_band_ends_where_counting_ends(self) -> None:
        image, tall = too_tall()

        def tall_boxes(*_args, **_kwargs) -> dict:
            lanes = [
                {"lane_index": lane + 1, "lane_rect": box,
                 "bands": [{"band_rect": box, "band_index": 1, "row_index": 1}]}
                for lane, box in enumerate(tall)
            ]
            return {"lanes": lanes, "rows": [1], "adjacent_rows": [], "light_on_dark": True}

        window = self._open(image, detect=False)
        window.param_panel.lane_count.setValue(6)
        with patch("core.lane_auto_detect.detect_lanes_in_roi", tall_boxes):
            window._on_quant_region_drawn(window._active_slot_index, QRectF(14, 40, 215, 40))
        self._pump(0.1)
        measured = [m for row in self._rows(window) for m in row.measurements]
        self.assertEqual(len(measured), 6)
        cut = 0
        for m, box in zip(measured, tall):
            first, last = int(m["box_y"]), int(m["box_y"] + m["box_height"]) - 1
            above, below = m["Baseline rows"]
            # No row of a box lies beyond an end of its baseline.
            self.assertGreaterEqual(first, above)
            self.assertLessEqual(last, below)
            cut += (first, last) != box_rows(box)
        self.assertGreater(cut, 0)
        # The values are those of the boxes as the detector gave them.
        nets, _ends = measured_rows(window.canvas.raw_pixels_for_estimation(), tall)
        for m, net in zip(measured, nets):
            self.assertAlmostEqual(m["Net IntDen"] / net, 1.0, places=6)   # written to three decimals
