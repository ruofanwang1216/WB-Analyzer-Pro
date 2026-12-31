"""The same band is ended at the same row whichever lanes were dragged with it.

Under a strong band the low at the foot of a faint band can be so shallow
that, after smoothing, the lane curve of one lane still dips there by a count
or two, or falls on by as little.  Which of the two goes by the columns the
box happens to take, and those go by the region that was dragged: with three
lanes dragged the box took 29 columns, with nine lanes 28.  Where the curve
dips, the band ends there; where it falls on, the box ran on to the end of
that fall, more than twice as tall, and read five times as much.

A lane whose own curve runs past the low that more than half of the lanes of
its band row show together now ends at its own step there (the fall slows to
under half of the falls beside it, and the lane curve itself stops), as the
lanes of a row that shows steps do.

And in a band row of four lanes, a box that Detect Band put on the flank of
the band above is put back on the line of the three others.
"""
from __future__ import annotations

from core import box_fit, measure
from core.box_fit import from_low_to_low, on_the_line_of_the_row, one_band_in_the_box
from test_a_lane_goes_by_its_band_row import (
    BAND, FALLS_ON, LANES, NOISE, band_row, boxes_at, by_rows, measured, rows, with_one,
)
from test_band_ends_at_the_nearest_low import BAND_Y
from test_same_boxes_however_dragged import ladder

#: The band of ``BAND`` where nothing with a top of its own follows, and the
#: smoothed curve shows no dip at its foot: 4 rows below the top the lane
#: curve itself stops falling for a row, the smoothed curve only slows.
NO_DIP = {**BAND, **by_rows(4, (730, 745, 700, 600, 480, 360, 250, 150, 70, 20, 0))}
#: That stop 4 rows further from the top: not where the other lanes end.
NO_DIP_LATER = {**BAND, **by_rows(3, (830, 760, 690, 620, 550, 500, 515, 470, 370, 250, 130, 50, 0))}


def specs_of(image, boxes):
    _found, specs = box_fit._measured(
        image, boxes, [1] * len(boxes), noise=NOISE, light_on_dark=True, to_canvas=None,
    )
    return specs


def tall(lane: int, lanes: int) -> list[tuple[int, int]]:
    """Every box from low to low, that of ``lane`` down to where its fall ends."""
    return [(-2, 15) if index == lane else (-2, 4) for index in range(lanes)]


def test_the_smoothed_curve_of_the_lane_shows_no_dip_at_the_foot_of_its_band():
    image, lefts = band_row(with_one(NO_DIP, 1, lanes=3), lanes=3)
    box = boxes_at(lefts, tall(1, 3))[1]
    lane_rows, smooth = box_fit._smoothed_lane(image, box, None, True, 0)
    level = dict(zip((int(row) for row in lane_rows), smooth))
    # From the top of the band down to the end of the box, row after row lower.
    assert all(level[BAND_Y + k + 1] < level[BAND_Y + k] for k in range(0, 15))
    # ... so the rule for a low too small for the grain finds no place to end it.
    others = [(2, 4)] * 2
    assert box_fit._low_with_the_row(image, box, None, True, others, 3, noise=NOISE) == (None, None)


def test_a_lane_that_runs_past_the_low_of_its_row_ends_at_its_own_step_there():
    alike = dict(noise=NOISE, row_agrees=True)
    for lanes in (3, 4, LANES):
        for lane in (0, 1, lanes - 1):
            for seed in range(3):
                image, lefts = band_row(with_one(NO_DIP, lane, lanes=lanes), seed=seed, lanes=lanes)
                boxes = boxes_at(lefts, tall(lane, lanes))
                found = measured(image, boxes)
                specs = specs_of(image, boxes)
                # Only the lane that runs past is told where its row ends.
                assert [spec.get("step_near") for spec in specs] == [
                    (None, 4) if index == lane else None for index in range(lanes)
                ], (lanes, lane, seed)
                assert found[lane]["inner"] == (None, BAND_Y + 4)
                cut = one_band_in_the_box(image, boxes, [1] * lanes, **alike)
                assert rows(cut) == [(-2, 4)] * lanes, (lanes, lane, seed)
                after = measured(image, cut)
                assert after[lane]["kinds"] == (measure.ANCHOR_VALLEY, measure.ANCHOR_STEP)
                assert after[lane]["rows"] == (BAND_Y - 2, BAND_Y + 4)
                # It stays so: the box is not made to reach the far low again.
                again = from_low_to_low(image, cut, [1] * lanes, noise=NOISE, image_height=float(image.shape[0]))
                assert again == cut
                assert one_band_in_the_box(image, again, [1] * lanes, **alike) == cut
                # The other boxes are read as they were.
                for index in range(lanes):
                    if index != lane:
                        assert after[index]["net"] == found[index]["net"]
                        assert after[index]["rows"] == found[index]["rows"]


def test_the_band_then_reads_what_the_same_band_reads_where_the_curve_dips():
    # The same band with a dip of a count at its foot (``FALLS_ON``) and
    # without one (``NO_DIP``): the two differ by 10 to 30 counts in three
    # rows, and are ended at the same row.
    values = {}
    for name, shape in (("dips", FALLS_ON), ("falls on", NO_DIP)):
        image, lefts = band_row(with_one(shape, 1, lanes=3), lanes=3)
        boxes = boxes_at(lefts, tall(1, 3))
        over_the_tall_box = measured(image, boxes)[1]["net"]
        cut = one_band_in_the_box(image, boxes, [1] * 3, noise=NOISE, row_agrees=True)
        assert rows(cut)[1] == (-2, 4), name
        values[name] = measured(image, cut)[1]["net"]
        assert abs(over_the_tall_box / values[name] - 1.0) > 0.3, name
    assert abs(values["falls on"] / values["dips"] - 1.0) < 0.1


def test_a_lane_is_not_ended_so_where_its_row_does_not_show_the_low_together():
    alike = dict(noise=NOISE, row_agrees=True)
    # One lane by itself is no row to go by.
    image, lefts = band_row(with_one(NO_DIP, 1, lanes=2), lanes=2)
    boxes = boxes_at(lefts, tall(1, 2))
    assert specs_of(image, boxes[1:])[0].get("step_near") is None
    assert one_band_in_the_box(image, boxes[1:], [1], **alike) == boxes[1:]
    assert one_band_in_the_box(image, boxes, [1, 2], **alike) == boxes
    # The curve stops, but not where the other lanes end their band.
    image, lefts = band_row(with_one(NO_DIP_LATER, 2))
    boxes = boxes_at(lefts, tall(2, LANES))
    assert measured(image, boxes)[2]["inner"] == (None, None)
    assert rows(one_band_in_the_box(image, boxes, [1] * LANES, **alike))[2] == (-2, 15)
    # A band row that is not beside a stronger band keeps the line under all that a box holds.
    image, lefts = band_row(with_one(NO_DIP, 2), strong_above=False)
    boxes = boxes_at(lefts, tall(2, LANES))
    assert all(spec.get("step_near") is None for spec in specs_of(image, boxes))
    assert one_band_in_the_box(image, boxes, [1] * LANES, **alike) == boxes
    # Every box a band row of its own: no row to go by.
    image, lefts = band_row(with_one(NO_DIP, 2))
    boxes = boxes_at(lefts, tall(2, LANES))
    assert one_band_in_the_box(image, boxes, list(range(LANES)), **alike) == boxes


def test_two_lanes_go_by_each_other_where_the_step_stands_clear_of_the_grain():
    # The lane beside it ends its band in a valley 4 rows under its top, and
    # the step of this lane, as far under its own top, stands clear of the
    # grain by itself: the two show the same low.
    image, lefts = band_row(with_one(NO_DIP, 1, lanes=2), lanes=2)
    boxes = boxes_at(lefts, tall(1, 2))
    found = measured(image, boxes)
    assert found[1]["steps"] == (None, 4) and found[1]["rows"][1] >= BAND_Y + 15
    assert [spec.get("step_near") for spec in specs_of(image, boxes)] == [None, (None, 4)]
    cut = one_band_in_the_box(image, boxes, [1] * 2, noise=NOISE, row_agrees=True)
    assert rows(cut) == [(-2, 4)] * 2


def test_a_row_whose_lanes_all_show_their_low_is_read_as_before():
    image, lefts = band_row([BAND] * LANES)
    boxes = boxes_at(lefts, [(-2, 4)] * LANES)
    assert all(spec.get("step_near") is None for spec in specs_of(image, boxes))


def test_in_a_row_of_four_lanes_three_tops_put_the_fourth_box_back_on_its_band():
    args = dict(noise=NOISE)
    image, boxes = ladder(lanes=4)
    assert on_the_line_of_the_row(image, boxes, [1] * 4, **args) == boxes
    for lane in range(4):
        x, y, width, height = boxes[lane]
        # Between two bands: its strongest row is its last one, it holds no top.
        moved = list(boxes)
        moved[lane] = (x, y + 4.0, width, height)
        line = box_fit._line_through_the_tops(image, moved, [0, 1, 2, 3], None, True)
        assert line is not None and sum(line["holds"]) == 3
        assert on_the_line_of_the_row(image, moved, [1] * 4, **args) == boxes, lane
    # Two of four on a flank: two tops are no line.
    moved = [(x, y + 4.0, w, h) if lane < 2 else (x, y, w, h) for lane, (x, y, w, h) in enumerate(boxes)]
    assert on_the_line_of_the_row(image, moved, [1] * 4, **args) == moved
    # A longer row still needs four tops.
    image, boxes = ladder(lanes=6)
    moved = [(x, y + 4.0, w, h) if lane < 3 else (x, y, w, h) for lane, (x, y, w, h) in enumerate(boxes)]
    assert box_fit._line_through_the_tops(image, moved, list(range(6)), None, True) is None
    assert on_the_line_of_the_row(image, moved, [1] * 6, **args) == moved
