"""The second range: the band intensity when only the sides of the box are moved.

The full range (26 boxes beside the drawn one, each with its own baseline)
also holds what the top and bottom of the box do.  The sideways range lays
the baseline of the drawn box under the columns of the moved boxes, so it
shows only how far the number depends on the left and right edge.
"""
from __future__ import annotations

import numpy as np
import pytest

from core.measure import as_measured, measure_all_lanes_in_array, profile_background, robustness_boxes
from core.quant_session import net_range_percent


def measure(image, box, *, limited=False):
    size = (image.shape[1], image.shape[0])
    roi = {
        "profile": {"rect": box, "limited": limited},
        "x": box[0], "y": box[1], "width": box[2], "height": box[3],
        "lane": 1, "band": 1,
        "robustness": [
            {"profile": {"rect": near, "limited": limited}}
            for near in robustness_boxes(box, size)
        ],
    }
    return measure_all_lanes_in_array(image, [roi])[0]


def wide_band(height=120, width=200, amount=5000.0, tail=None):
    """A band that is the same in every column (wider than any box on it)."""
    yy = np.arange(height, dtype=float)[:, None] * np.ones((1, width))
    image = 1000.0 + amount * np.exp(-0.5 * ((yy - 60.0) / 2.0) ** 2)
    if tail is not None:
        image += tail(yy)
    return image


def test_a_band_that_is_the_same_in_every_column_scales_with_the_box_width():
    # Known answer: the boxes beside are 28, 30 and 32 px wide, nothing else changes.
    image = wide_band()
    m = measure(image, (80.0, 54.0, 30.0, 12.0))
    net = m["Net IntDen"]
    assert m["Net side low"] == pytest.approx(net * 28 / 30, rel=1e-6)
    assert m["Net side high"] == pytest.approx(net * 32 / 30, rel=1e-6)
    assert net_range_percent(m, "Net side low", "Net side high") == pytest.approx(6.7, abs=0.05)


def test_the_sideways_range_holds_the_measured_value_and_lies_inside_the_data():
    rng = np.random.default_rng(3)
    image = wide_band() + rng.normal(0.0, 40.0, (120, 200))
    m = measure(image, (80.0, 54.0, 30.0, 12.0))
    assert m["Net side low"] <= m["Net IntDen"] <= m["Net side high"]
    assert m["Net low"] <= m["Net IntDen"] <= m["Net high"]


def test_the_net_volume_and_the_full_range_are_what_they_were():
    rng = np.random.default_rng(4)
    image = wide_band() + rng.normal(0.0, 40.0, (120, 200))
    box = (80.0, 54.0, 30.0, 12.0)
    m = measure(image, box)
    # The values of the table are read as ``as_measured`` reads them (a valley
    # at the level of the membrane beside it).
    with as_measured():
        alone = profile_background(image, {"rect": box})
        beside = [
            profile_background(image, {"rect": near})["net"]
            for near in robustness_boxes(box, (200, 120))
        ]
    assert m["Net IntDen"] == round(alone["net"], 3)
    assert m["Net low"] == pytest.approx(min(beside + [alone["net"]]), abs=0.01)
    assert m["Net high"] == pytest.approx(max(beside + [alone["net"]]), abs=0.01)


def test_a_faint_band_under_a_strong_one_depends_on_top_and_bottom_not_on_the_sides():
    # The case that was found on a real blot: a faint band 13 px under a
    # strong one, on its tail, with a second faint band right below.
    def tail(yy):
        strong = 40000.0 * np.exp(-0.5 * ((yy - 47.0) / 2.5) ** 2)
        skirt = np.where(yy > 47.0, 9000.0 * np.exp(-(yy - 47.0) / 7.0), 0.0)
        second = 1500.0 * np.exp(-0.5 * ((yy - 66.0) / 1.5) ** 2)
        return strong + skirt + second

    image = wide_band(amount=3000.0, tail=tail)
    m = measure(image, (80.0, 55.0, 30.0, 10.0))
    full = net_range_percent(m)
    sides = net_range_percent(m, "Net side low", "Net side high")
    # Sideways it is the box width alone (28 to 32 px on a band 30 px was measured on) ...
    assert sides == pytest.approx(6.7, abs=0.05)
    # ... while a box 2 px higher or lower gives a very different number.
    assert full > 3 * sides


def test_boxes_whose_top_and_bottom_were_set_by_hand_get_the_sideways_range_too():
    image = wide_band()
    m = measure(image, (80.0, 54.0, 30.0, 12.0), limited=True)
    net = m["Net IntDen"]
    assert m["Net side low"] == pytest.approx(net * 28 / 30, rel=1e-6)
    assert m["Net side high"] == pytest.approx(net * 32 / 30, rel=1e-6)


def test_a_box_at_the_side_of_the_image_uses_the_boxes_that_fit():
    image = wide_band()
    m = measure(image, (0.0, 54.0, 30.0, 12.0))
    # Boxes that would leave the image are left out; the ones that fit are
    # still 28 to 32 px wide.
    assert m["Net side low"] == pytest.approx(m["Net IntDen"] * 28 / 30, rel=1e-6)
    assert m["Net side high"] == pytest.approx(m["Net IntDen"] * 32 / 30, rel=1e-6)


def test_the_strips_of_version_one_have_no_sideways_range():
    from test_robustness_range import with_range
    from test_known_answer import known_blot

    image, boxes, _truth = known_blot()
    for m in with_range(image, boxes):
        assert "Net side low" not in m
