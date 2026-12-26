"""The value of a band of a band row beside a stronger band is read between the lows of the lane curve.

Such a band stands on the tail of the stronger band and is a few rows high.
Smoothing the lane profile over three rows lifts the lows beside it and takes
from its top, so a baseline between the smoothed lows reads the band at about
half of what it holds.  A person who closes that peak by hand on a gel plot
draws the line from low to low on the lane curve itself.  The value of such a
band is read that way (``measure.as_measured``): each end of the baseline on
the curve is moved to the lowest row of the lane curve within a row of where
the smoothed profile has it, the baseline takes the height of the lane curve
there, and a baseline along a tail lies under the lane curve itself.

Where boxes are placed the ends stay on the smoothed profile, and so does
every band that is not beside a stronger one.
"""
from __future__ import annotations

import numpy as np

from core import box_notes, measure
from core.measure import (
    ALONG_THE_TAIL, BETWEEN_THE_LOWS, LOW_WITHIN_ROWS, ON_THE_CURVE, as_measured, lane_curve,
    measure_all_lanes_in_array, profile_background,
)
from test_a_box_on_a_tail import BOX, LEFT, WIDTH, lane, lowest_line_under, true_volume

WEAK, BELOW = 2500.0, 2500.0


def spec_of(box=BOX, **more):
    return {"rect": box, "beside_stronger": True, **more}


def curve_of(image, box=BOX):
    left, _top, width, _height = (int(value) for value in box)
    return image[:, left:left + width].astype(float).mean(axis=1)


def test_outside_the_block_a_band_is_read_as_before():
    image = lane(WEAK, BELOW)
    found = profile_background(image, spec_of())
    assert found["lows"] is False
    assert BETWEEN_THE_LOWS not in found["source"]
    above, below = found["rows"]
    smooth = measure._smoothed(curve_of(image))
    assert found["levels"] == (smooth[above], smooth[below])


def test_the_ends_lie_on_the_lows_of_the_lane_curve():
    image = lane(WEAK, BELOW, noise=20.0, seed=3)
    before = profile_background(image, spec_of())
    assert before["kinds"][0] in ON_THE_CURVE and before["kinds"][1] in ON_THE_CURVE
    with as_measured():
        found = profile_background(image, spec_of())
    assert found["lows"] is True
    assert found["kinds"] == before["kinds"]
    assert found["source"].endswith(BETWEEN_THE_LOWS)
    curve = curve_of(image)
    for end, was, level in zip(found["rows"], before["rows"], found["levels"]):
        assert abs(end - was) <= LOW_WITHIN_ROWS
        near = range(was - LOW_WITHIN_ROWS, was + LOW_WITHIN_ROWS + 1)
        assert curve[end] == min(curve[row] for row in near)
        assert level == curve[end]


def test_it_reads_nearer_to_what_the_band_holds():
    image = lane(WEAK, BELOW)
    truth = true_volume(WEAK)
    before = profile_background(image, spec_of())["net"]
    with as_measured():
        found = profile_background(image, spec_of())["net"]
    # Still under the line a hand would draw is part of the band: it stays below the truth.
    assert 1.1 * before < found < truth


def test_a_band_that_is_not_beside_a_stronger_one_is_read_as_before():
    image = lane(WEAK, BELOW, noise=20.0, seed=3)
    plain = {"rect": BOX}
    before = profile_background(image, plain)
    with as_measured():
        found = profile_background(image, plain)
    assert found == before
    assert found["lows"] is False


def test_a_box_whose_top_or_bottom_the_user_set_is_read_as_before():
    image = lane(WEAK, BELOW, noise=20.0, seed=3)
    limited = spec_of(limited=True)
    before = profile_background(image, limited)
    with as_measured():
        found = profile_background(image, limited)
    assert found == before


def test_the_line_along_a_tail_lies_under_the_lane_curve_itself():
    # No dip above the faint band: it leans on the tail (a box edge above).
    image = lane(600.0, BELOW, noise=20.0, seed=5)
    with as_measured():
        found = profile_background(image, spec_of())
    assert found["tail"] and found["lows"]
    assert found["source"].endswith(BETWEEN_THE_LOWS + ALONG_THE_TAIL)
    above, below = found["rows"]
    curve = curve_of(image)
    np.testing.assert_allclose(found["baseline"], lowest_line_under(curve[above:below + 1]))
    assert min(curve[above:below + 1] - np.asarray(found["baseline"])) >= -1e-9


def test_the_block_ends_with_it():
    image = lane(WEAK, BELOW)
    with as_measured():
        pass
    assert profile_background(image, spec_of())["lows"] is False


def test_the_table_reads_the_value_so_and_the_notes_read_its_text():
    image = lane(WEAK, BELOW)
    roi = {
        "lane": 1, "band": 1, "rect": BOX, "light_on_dark": True,
        "profile": spec_of(), "background_method": measure.METHOD_PROFILE,
    }
    with as_measured():
        expected = profile_background(image, spec_of())
    rows = measure_all_lanes_in_array(image, [roi])
    assert rows[0]["Net IntDen"] == expected["net"]
    assert rows[0]["Background from"] == expected["source"]
    assert rows[0]["Background from"].endswith(BETWEEN_THE_LOWS)
    assert box_notes._ENDS_NAMED.match(rows[0]["Background from"])
    assert box_notes._ENDS_NAMED.match(rows[0]["Background from"] + ALONG_THE_TAIL)


def test_the_lane_curve_card_gets_the_line_that_was_measured():
    image = lane(WEAK, BELOW, noise=20.0, seed=3)
    assert lane_curve(image, spec_of())["lows"] is False
    with as_measured():
        found = profile_background(image, spec_of())
        curve = lane_curve(image, spec_of())
    assert curve["lows"] is True
    assert curve["ends"] == found["rows"]
    values = curve["values"]
    first = curve["first_row"]
    assert curve["line"] == (values[found["rows"][0] - first], values[found["rows"][1] - first])


def test_the_columns_beside_the_box_are_read_as_the_box_itself():
    image = lane(WEAK, BELOW, noise=20.0, seed=3)
    with as_measured():
        found = profile_background(image, spec_of())
        moved = (BOX[0] + 2.0, BOX[1], BOX[2] - 4.0, BOX[3])
        beside = profile_background(image, spec_of(moved, ends={
            "rows": found["rows"], "kinds": found["kinds"], "tail": found["tail"], "lows": found["lows"],
        }))
    assert beside["lows"] is True and beside["rows"] == found["rows"]
    curve = curve_of(image, moved)
    assert beside["levels"] == (curve[found["rows"][0]], curve[found["rows"][1]])
