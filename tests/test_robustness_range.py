"""Robustness range: the band intensity of a box measured again a little beside it.

Each box is measured at 26 places and sizes next to the drawn one (moved by
2 px, every side 1 px out or in).  The lowest and highest band intensity go into
the exported table, so a reader sees how far a number depends on where the
box was drawn.  The measured number itself is not changed.
"""
from __future__ import annotations

from core import measure
from core.measure import background_profile, measure_all_lanes_in_array, robustness_boxes
from core.quant_session import QuantSession, net_range_percent
from test_known_answer import known_blot, measured


def _roi(box, others, size):
    return {
        "x": box[0], "y": box[1], "width": box[2], "height": box[3],
        "background_profile": [
            {
                "roi": dict(zip(("x", "y", "width", "height"), entry["rect"])),
                "offset": entry["offset"], "near": entry["near"],
            }
            for entry in background_profile(box, others, size)
        ],
    }


def with_range(image, boxes, *, light_on_dark=True):
    """Measure the boxes the way the window does, range included."""
    size = (image.shape[1], image.shape[0])
    rois = []
    for index, box in enumerate(boxes):
        others = boxes[:index] + boxes[index + 1:]
        rois.append({
            **_roi(box, others, size),
            "lane": index + 1, "band": 1, "light_on_dark": light_on_dark,
            "robustness": [_roi(near, others, size) for near in robustness_boxes(box, size)],
        })
    return measure_all_lanes_in_array(image, rois)


def test_the_boxes_beside_a_box_are_26_and_stay_inside_the_image():
    boxes = robustness_boxes((50.0, 40.0, 30.0, 12.0), (400.0, 300.0))
    assert len(boxes) == 26 and len(set(boxes)) == 26
    assert (50.0, 40.0, 30.0, 12.0) not in boxes
    assert {box[2] for box in boxes} == {28.0, 30.0, 32.0}
    assert {box[0] - 50.0 for box in boxes if box[2] == 30.0} == {-2.0, 0.0, 2.0}
    at_the_corner = robustness_boxes((0.0, 0.0, 30.0, 12.0), (400.0, 300.0))
    assert at_the_corner and all(box[0] >= 0 and box[1] >= 0 for box in at_the_corner)
    assert all(box[2] >= 3 and box[3] >= 3 for box in robustness_boxes((9.0, 9.0, 4.0, 4.0), (99.0, 99.0)))


def test_the_range_does_not_change_the_measured_numbers():
    image, boxes, _truth = known_blot()
    plain = measured(image, boxes)
    ranged = with_range(image, boxes)
    for before, after in zip(plain, ranged):
        assert {key: after[key] for key in before} == before


def test_the_range_holds_the_net_volume_and_is_narrow_for_a_band_well_inside_its_box():
    image, boxes, _truth = known_blot()
    for row in with_range(image, boxes):
        assert row["Net low"] <= row["Net IntDen"] <= row["Net high"]
    strongest = max(with_range(image, boxes), key=lambda row: row["Net IntDen"])
    assert net_range_percent(strongest) < 10.0


def test_a_band_cut_by_its_box_has_a_wider_range_than_one_that_fits():
    fits, boxes, _truth = known_blot()
    cut, cut_boxes, _truth = known_blot(band_sigma=4.0)
    wide = net_range_percent(max(with_range(cut, cut_boxes), key=lambda row: row["Net IntDen"]))
    narrow = net_range_percent(max(with_range(fits, boxes), key=lambda row: row["Net IntDen"]))
    assert wide > 2 * narrow


def test_dark_bands_on_a_light_ground_have_the_same_range():
    image, boxes, _truth = known_blot()
    light = with_range(image, boxes)
    dark = with_range((65535 - image.astype("int64")).astype("uint16"), boxes, light_on_dark=False)
    for first, second in zip(light, dark):
        assert abs(first["Net low"] - second["Net low"]) < 1e-6 * abs(first["Net IntDen"]) + 1
        assert abs(first["Net high"] - second["Net high"]) < 1e-6 * abs(first["Net IntDen"]) + 1


def test_a_box_without_a_net_volume_has_no_range():
    image, boxes, _truth = known_blot()
    box = boxes[0]
    # Boxes right above and below take both background strips.
    above = (box[0], box[1] - 6.0, box[2], 6.0)
    below = (box[0], box[1] + box[3], box[2], 6.0)
    row = with_range(image, [box, above, below])[0]
    assert row["Net IntDen"] is None
    assert row["Net low"] is None and row["Net high"] is None
    assert net_range_percent(row) is None


def test_the_percentage_is_left_empty_for_a_net_volume_of_zero_or_less():
    assert net_range_percent({"Net IntDen": 0.0, "Net low": -5.0, "Net high": 5.0}) is None
    assert net_range_percent({"Net IntDen": -3.0, "Net low": -5.0, "Net high": 5.0}) is None
    assert net_range_percent({"Net IntDen": 200.0, "Net low": 180.0, "Net high": 230.0}) == 12.5
    assert net_range_percent({"Net IntDen": 200.0}) is None


def test_the_range_is_in_the_table_of_every_box():
    image, boxes, _truth = known_blot()
    rows = with_range(image, boxes)
    for roi, row in zip(boxes, rows):
        row.update(box_x=roi[0], box_y=roi[1], box_width=roi[2], box_height=roi[3], band_seen=True)
    session = QuantSession()
    session.set_image_rows("blot.tif", "blot.tif", [rows])
    record = session.records()[0]
    assert record["Band intensity low"] == rows[0]["Net low"]
    assert record["Band intensity high"] == rows[0]["Net high"]
    assert record["Band intensity range (±%)"] == net_range_percent(rows[0])
    assert measure.ROBUST_SHIFT_PX == 2 and measure.ROBUST_GROW_PX == 1
