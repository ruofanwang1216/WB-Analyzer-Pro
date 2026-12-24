"""A faint band beside a stronger one is measured between the two lows nearest to it.

On the tail of a strong band a faint band often has a second faint band close
under it, with only a low between the two that is too shallow to be left
after the lane profile is smoothed (a step), or a small top that the box of
the band still holds.  The baseline of such a band ends at that low, and a
box of Detect Band is ended there.  Bands that are not beside a stronger band
are measured as they were.
"""
from __future__ import annotations

import numpy as np

from core import box_fit, measure
from core.measure import ANCHOR_STEP, ANCHOR_VALLEY

BAND_Y = 60
LANE_WIDTH, LANE_GAP, LEFT = 24, 10, 20
#: The band (top at 0) and what follows it, by rows from its top, as shares of its height.
#: A step: the fall stops between +3 and +4 (a rise too small to be left after smoothing), then goes on.
WITH_A_STEP = {-4: 0.0, -3: 0.17, -2: 0.5, -1: 0.83, 0: 1.0, 1: 0.83, 2: 0.58, 3: 0.417, 4: 0.433, 5: 0.39, 6: 0.25, 7: 0.11, 8: 0.03}
#: The fall only slows there: the shoulder of one band.
WITH_A_SHOULDER = {**WITH_A_STEP, 3: 0.45, 4: 0.38, 5: 0.31, 6: 0.2}
#: A dip at +4 and a smaller top at +6.
WITH_A_SMALLER_TOP = {-4: 0.0, -3: 0.17, -2: 0.5, -1: 0.83, 0: 1.0, 1: 0.8, 2: 0.55, 3: 0.38, 4: 0.33, 5: 0.42, 6: 0.47, 7: 0.36, 8: 0.2, 9: 0.08, 10: 0.02}
#: A dip at +4 and a second top as high as the first.
WITH_A_TWIN = {**WITH_A_SMALLER_TOP, 3: 0.7, 4: 0.6, 5: 0.8, 6: 0.97, 7: 0.8, 8: 0.5, 9: 0.2, 10: 0.05}
HEIGHTS = (3600.0, 2400.0, 5200.0, 3000.0, 4400.0, 2000.0)


def blot(shape, *, strong_above=True, heights=HEIGHTS, noise=10.0, seed=0):
    """Lanes with a band of ``shape``; a strong band 14 rows above each when asked."""
    rng = np.random.default_rng(seed)
    width = LEFT + len(heights) * (LANE_WIDTH + LANE_GAP) + 10
    image = 3000.0 + rng.normal(0.0, noise, (130, width))
    boxes = []
    for index, height in enumerate(heights):
        left = LEFT + index * (LANE_WIDTH + LANE_GAP)
        for offset, share in shape.items():
            image[BAND_Y + offset, left:left + LANE_WIDTH] += share * height
        if strong_above:
            rows = np.arange(image.shape[0], dtype=float)[:, None]
            image[:, left:left + LANE_WIDTH] += 30000.0 * np.exp(-0.5 * ((rows - (BAND_Y - 14)) / 2.2) ** 2)
        boxes.append((float(left), float(BAND_Y - 4), float(LANE_WIDTH), 8.0))
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes


def measured(image, boxes, rows_of=None):
    """Every box as the window measures it, and the specs that were measured."""
    rows_of = [1] * len(boxes) if rows_of is None else rows_of
    rois = [{"profile": {"rect": box}, "band": row} for box, row in zip(boxes, rows_of)]
    measure.set_baseline_reach(image, rois, noise=10.0)
    return [measure.profile_background(image, roi["profile"]) for roi in rois], rois


# ── A step ───────────────────────────────────────────────────────────────────


def test_beside_a_stronger_band_the_baseline_ends_where_the_fall_stops():
    image, boxes = blot(WITH_A_STEP)
    found, rois = measured(image, boxes)
    assert all(roi["near_stronger"] and roi["profile"]["beside_stronger"] for roi in rois)
    # No dip is left on the smoothed profile, so it is not a valley: a step,
    # on the row where the lane curve itself stops falling.
    assert [one["kinds"][1] for one in found] == [ANCHOR_STEP] * len(boxes)
    assert [one["rows"][1] for one in found] == [BAND_Y + 3] * len(boxes)
    assert all(roi["profile"]["step_near"] == (None, 3) for roi in rois)
    # The baseline lies on the smoothed profile there, as at a valley.
    for one, box in zip(found, boxes):
        curve = measure.lane_curve(image, {"rect": box, **{k: v for k, v in rois[0]["profile"].items() if k != "rect"}})
        row = one["rows"][1] - curve["first_row"]
        assert abs(curve["line"][1] - curve["smooth"][row]) < 1e-6


def test_a_band_that_is_not_beside_a_stronger_one_is_measured_as_it_was():
    image, boxes = blot(WITH_A_STEP, strong_above=False)
    found, rois = measured(image, boxes)
    assert not any(roi["near_stronger"] for roi in rois)
    assert not any("beside_stronger" in roi["profile"] or "step_near" in roi["profile"] for roi in rois)
    assert not any(ANCHOR_STEP in one["kinds"] for one in found)
    # The line runs on under what follows the band.
    assert all(one["rows"][1] > BAND_Y + 5 for one in found)
    assert all(one["inner"] == (None, None) for one in found)


def test_one_lane_alone_does_not_end_at_a_step():
    image, boxes = blot(WITH_A_STEP)
    # Every box a band row of its own: no other lane shows the same.
    found, rois = measured(image, boxes, rows_of=list(range(len(boxes))))
    assert all(roi["profile"]["beside_stronger"] for roi in rois)
    assert not any(ANCHOR_STEP in one["kinds"] for one in found)
    assert not any("step_near" in roi["profile"] for roi in rois)


def test_a_fall_that_only_slows_is_the_shoulder_of_the_band_and_no_step():
    image, boxes = blot(WITH_A_SHOULDER)
    found, _rois = measured(image, boxes)
    assert not any(ANCHOR_STEP in one["kinds"] for one in found)


def test_a_faint_lane_ends_at_the_step_that_the_other_lanes_of_its_row_show():
    # In the last lane the band is as high as the noise of a row: its step
    # does not stand clear of the grain, but four of the five others do.
    heights = HEIGHTS[:5] + (60.0,)
    image, boxes = blot(WITH_A_STEP, heights=heights, noise=40.0, seed=3)
    rois = [{"profile": {"rect": box}, "band": 1} for box in boxes]
    measure.set_baseline_reach(image, rois, noise=40.0)
    found = [measure.profile_background(image, roi["profile"]) for roi in rois]
    assert rois[0]["profile"]["step_near"][1] in (3, 4)
    strong = [one["kinds"][1] for one in found[:5]]
    assert strong.count(ANCHOR_STEP) >= 4


# ── A smaller top in the box ─────────────────────────────────────────────────


def taller(boxes, rows=13.0):
    """The boxes made to reach over the dip onto the top that follows the band."""
    return [(x, y, w, rows) for x, y, w, _h in boxes]


def test_a_box_beside_a_stronger_band_is_ended_at_the_dip_before_a_smaller_top():
    image, boxes = blot(WITH_A_SMALLER_TOP)
    boxes = taller(boxes)
    found, _rois = measured(image, boxes)
    # The box holds both tops: its baseline runs under both, and the dip is named.
    assert all(one["rows"][1] > BAND_Y + 6 for one in found)
    assert [one["inner"] for one in found] == [(None, BAND_Y + 4)] * len(boxes)

    cut = box_fit.one_band_in_the_box(image, boxes, [1] * len(boxes), noise=10.0)
    assert [(box[1], box[1] + box[3] - 1.0) for box in cut] == [(BAND_Y - 4.0, BAND_Y + 4.0)] * len(boxes)
    assert [(box[0], box[2]) for box in cut] == [(box[0], box[2]) for box in boxes]
    after, _rois = measured(image, cut)
    # The band is now measured from valley to valley, and reads lower: what
    # lay beyond its foot is no longer counted.
    assert [one["kinds"][1] for one in after] == [ANCHOR_VALLEY] * len(boxes)
    assert [one["rows"][1] for one in after] == [BAND_Y + 4] * len(boxes)
    assert all(0 < new["net"] < old["net"] for new, old in zip(after, found))
    # Done once more, nothing changes.
    assert box_fit.one_band_in_the_box(image, cut, [1] * len(boxes), noise=10.0) == cut


def test_two_tops_of_one_height_stay_in_one_box():
    image, boxes = blot(WITH_A_TWIN)
    boxes = taller(boxes)
    found, _rois = measured(image, boxes)
    assert all(one["inner"] == (None, None) for one in found)
    assert all(one["joined"] for one in found)
    kept = box_fit.one_band_in_the_box(image, boxes, [1] * len(boxes), noise=10.0)
    assert kept == [tuple(float(value) for value in box) for box in boxes]


def test_boxes_that_are_not_beside_a_stronger_band_and_rows_that_are_fixed_stay():
    image, boxes = blot(WITH_A_SMALLER_TOP, strong_above=False)
    boxes = taller(boxes)
    found, _rois = measured(image, boxes)
    assert all(one["inner"] == (None, None) for one in found)
    same = [tuple(float(value) for value in box) for box in boxes]
    assert box_fit.one_band_in_the_box(image, boxes, [1] * len(boxes), noise=10.0) == same

    image, boxes = blot(WITH_A_SMALLER_TOP)
    boxes = taller(boxes)
    same = [tuple(float(value) for value in box) for box in boxes]
    rows_of = [1] * len(boxes)
    assert box_fit.one_band_in_the_box(image, boxes, rows_of, noise=10.0, fixed_rows=[1]) == same
    # A box in which no band is seen is left alone as well.
    seen = [True] * len(boxes)
    seen[2] = False
    cut = box_fit.one_band_in_the_box(image, boxes, rows_of, noise=10.0, seen=seen)
    assert cut[2] == same[2] and cut[0] != same[0]


# ── The curve that is shown ──────────────────────────────────────────────────


def test_the_lane_curve_has_the_smoothed_profile_on_which_the_baseline_ends():
    image, boxes = blot(WITH_A_STEP)
    found, rois = measured(image, boxes)
    curve = measure.lane_curve(image, rois[0]["profile"])
    values = np.array(curve["values"], dtype=float)
    smooth = np.array(curve["smooth"], dtype=float)
    assert len(values) == len(smooth)
    np.testing.assert_allclose(smooth[1:-1], (values[:-2] + 2 * values[1:-1] + values[2:]) / 4.0)
    assert curve["kinds"] == found[0]["kinds"]
    # Both ends of the baseline lie on that curve, at their rows.
    for end, level in zip(curve["ends"], curve["line"]):
        assert abs(smooth[end - curve["first_row"]] - level) < 1e-6
