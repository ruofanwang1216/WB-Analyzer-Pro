"""The blank of an image: what an empty box measures, and what is done about it.

A baseline between two low points of a noisy lane profile leaves a positive
value on empty membrane.  These tests use blots with a known answer: a lane
that is truly empty, and a two-fold dilution series that runs down into the
noise.
"""
from __future__ import annotations

import numpy as np
import pytest

from core import blank
from core.measure import measure_all_lanes_in_array, profile_background, robustness_boxes

HEIGHT, WIDTH = 200, 348
LANES = 8
LANE_PITCH = 40
BOX_W, BOX_H = 30, 12
BAND_Y = 100
NOISE = 60.0


def lane_x(lane: int) -> int:
    return 14 + LANE_PITCH * lane


def blot(amounts, *, seed=0, noise=NOISE, ground=3000.0):
    """Bands of known volume (one per lane; 0 = an empty lane) on noisy membrane."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:HEIGHT, 0:WIDTH].astype(float)
    image = ground + rng.normal(0.0, noise, (HEIGHT, WIDTH))
    truth = []
    for lane, amount in enumerate(amounts):
        centre = lane_x(lane) + BOX_W / 2.0
        band = np.exp(-(((xx - centre) / 11.0) ** 4) - 0.5 * ((yy - BAND_Y) / 2.0) ** 2)
        image += amount * band
        truth.append(amount * band.sum())
    boxes = [
        (float(lane_x(lane)), float(BAND_Y - BOX_H // 2), float(BOX_W), float(BOX_H))
        for lane in range(len(amounts))
    ]
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes, np.array(truth)


def measure_row(image, boxes):
    """Measure one row of boxes and correct it for the blank, as the window does."""
    size = (image.shape[1], image.shape[0])
    rois = [
        {
            "profile": {"rect": box},
            "x": box[0], "y": box[1], "width": box[2], "height": box[3],
            "lane": lane, "band": 1,
            "background_profile": [],
            "robustness": [{"profile": {"rect": near}} for near in robustness_boxes(box, size)],
        }
        for lane, box in enumerate(boxes, start=1)
    ]
    measured = measure_all_lanes_in_array(image, rois)
    found = blank.blank_of_row(image, blank.occupied(image), boxes, [boxes])
    blank.apply_blank(measured, found)
    return measured, found


# ── Where blank boxes may lie ────────────────────────────────────────────────


def test_blank_boxes_keep_clear_of_the_boxes_and_of_the_bands():
    image, boxes, _truth = blot([8000.0] * LANES)
    taken = blank.occupied(image)
    places = blank.blank_places(taken, [boxes], (BOX_W, BOX_H))
    assert len(places) >= blank.MIN_BLANK_BOXES
    for x, y, w, h in places:
        assert not taken[int(y):int(y + h), int(x):int(x + w)].any()
        for bx, by, bw, bh in boxes:
            apart = x + w <= bx or bx + bw <= x or y + h <= by or by + bh <= y
            assert apart


def test_blank_boxes_stay_in_the_lanes_near_the_bands():
    image, boxes, _truth = blot([8000.0] * LANES)
    places = blank.blank_places(blank.occupied(image), [boxes], (BOX_W, BOX_H))
    left, right = boxes[0][0], boxes[-1][0] + boxes[-1][2]
    near = max(blank.NEAR_MIN_PX, blank.NEAR_BOX_HEIGHTS * BOX_H)
    for x, y, w, h in places:
        assert left <= x and x + w <= right
        assert boxes[0][1] - near <= y and y + h <= boxes[0][1] + BOX_H + near


def test_no_blank_box_beyond_the_edge_of_the_membrane():
    # The membrane ends 24 px under the bands: a line, and a brighter tray beyond it.
    image, boxes, _truth = blot([8000.0] * LANES)
    image = image.astype(float)
    edge = BAND_Y + 24
    image[edge:edge + 3, :] += 1500.0
    places = blank.blank_places(blank.occupied(image), [boxes], (BOX_W, BOX_H))
    assert places
    assert all(y + h <= edge for _x, y, _w, h in places)


def test_no_blank_box_on_the_empty_area_beside_a_cut_membrane():
    image, boxes, _truth = blot([8000.0] * LANES)
    image = image.copy()
    image[BAND_Y + 30:, :] = 0          # nothing was imaged there
    places = blank.blank_places(blank.occupied(image), [boxes], (BOX_W, BOX_H))
    assert places
    assert all(y + h <= BAND_Y + 30 for _x, y, _w, h in places)


def test_the_same_image_gives_the_same_places():
    image, boxes, _truth = blot([8000.0] * LANES)
    first = blank.blank_places(blank.occupied(image), [boxes], (BOX_W, BOX_H))
    second = blank.blank_places(blank.occupied(image.copy()), [boxes], (BOX_W, BOX_H))
    assert first == second


# ── What an empty box measures ───────────────────────────────────────────────


def test_empty_membrane_measures_above_zero():
    # The finding this module answers: noise alone gives a positive band intensity.
    image, boxes, _truth = blot([8000.0] * LANES)
    places = blank.blank_places(blank.occupied(image), [boxes], (BOX_W, BOX_H))
    values = np.array([profile_background(image, {"rect": place})["net"] for place in places])
    assert (values > 0).mean() > 0.85
    found = blank.blank_of_row(image, blank.occupied(image), boxes, [boxes])
    assert found[blank.KIND_OPEN]["median"] > 0
    assert found[blank.KIND_OPEN]["limit"] > found[blank.KIND_OPEN]["median"]


def test_a_truly_empty_lane_is_not_above_the_blank_and_keeps_its_value():
    amounts = [8000.0, 6000.0, 0.0, 4000.0, 8000.0, 6000.0, 4000.0, 8000.0]
    hits = 0
    for seed in range(20):
        image, boxes, _truth = blot(amounts, seed=seed)
        measured, found = measure_row(image, boxes)
        empty = measured[2]
        assert empty["Blank note"] is None
        # What was measured is kept, with the blank beside it.
        assert empty["Net IntDen"] is not None and empty["Net Mean"] is not None
        assert empty["Net low"] is not None and empty["Net high"] is not None
        assert empty["Blank limit"] == found[blank.box_kind(empty["Background from"])]["limit"]
        if empty["Below blank"]:
            hits += 1
            assert empty["Blank tier"] == blank.TIER_NOT_ABOVE
            assert empty["Net IntDen"] <= empty["Blank limit"]
        for index, m in enumerate(measured):
            if index != 2:
                assert m["Blank tier"] == blank.TIER_ABOVE and not m["Below blank"]
    # The limit is the 95th percentile of blank boxes: about 19 of 20 empty lanes.
    assert hits >= 17


def test_nothing_is_subtracted():
    # Flag only: the band intensity of a band is what it measured, with or without a blank.
    image, boxes, truth = blot([8000.0, 4000.0, 2000.0, 1000.0, 500.0, 8000.0, 4000.0, 2000.0])
    from core.measure import measure_all_lanes_in_array

    plain = measure_all_lanes_in_array(image, [{"profile": {"rect": box}, "x": box[0], "y": box[1],
                                                "width": box[2], "height": box[3]} for box in boxes])
    measured, _found = measure_row(image, boxes)
    for m, before in zip(measured, plain):
        assert m["Net IntDen"] == before["Net IntDen"]
        assert m["Net low"] == before.get("Net low", m["Net low"])
        assert m["Net Mean"] == before["Net Mean"]
        assert m["Blank median"] > 0


def test_the_three_tiers_at_known_values():
    # Known answers: a limit of 100 puts 100 at "not above", 101 to 399 at
    # "caution" and 400 at "above".
    blank_row = {
        blank.KIND_OPEN: {"count": 60, "median": 40.0, "limit": 100.0},
        blank.KIND_EDGE: {"count": 0, "median": None, "limit": None},
    }
    values = [-5.0, 100.0, 100.5, 399.9, 400.0, 5000.0, None]
    measured = [
        {"Net IntDen": value, "Net Mean": None if value is None else value / 10.0, "Area": 10.0,
         "Net low": value, "Net high": value, "Background from": "lane profile: valley above, valley below"}
        for value in values
    ]
    blank.apply_blank(measured, blank_row)
    assert [m["Blank tier"] for m in measured] == [
        blank.TIER_NOT_ABOVE, blank.TIER_NOT_ABOVE, blank.TIER_CAUTION, blank.TIER_CAUTION,
        blank.TIER_ABOVE, blank.TIER_ABOVE, None,
    ]
    # No value is changed or taken away, also not the ones not above blank.
    assert [m["Net IntDen"] for m in measured] == values
    assert [m["Net low"] for m in measured] == values
    assert [m["Below blank"] for m in measured] == [True, True, False, False, False, False, None]
    # A box that ended at its edge has no blank boxes of its kind here: no limit, value kept.
    edge = [{"Net IntDen": 50.0, "Background from": "lane profile: box edge above, valley below"}]
    blank.apply_blank(edge, blank_row)
    assert edge[0]["Blank tier"] is None and edge[0]["Net IntDen"] == 50.0
    assert edge[0]["Blank note"].startswith("no blank limit")


def test_a_dilution_series_down_to_the_noise():
    # Two-fold steps from a strong band (100 times the faintest) into the noise.
    amounts = [6400.0 / 2 ** step for step in range(LANES)]     # 6400 … 50
    values, tiers = [], []
    for seed in range(40):
        image, boxes, truth = blot(amounts, seed=seed, noise=150.0)
        measured, _found = measure_row(image, boxes)
        values.append([m["Net IntDen"] / true for m, true in zip(measured, truth)])
        tiers.append([m["Blank tier"] for m in measured])
    values = np.median(np.array(values), axis=0)
    tiers = np.array(tiers)
    below = (tiers == blank.TIER_NOT_ABOVE).mean(axis=0)
    caution = (tiers == blank.TIER_CAUTION).mean(axis=0)
    # The strong steps are right, are never called blank and need no caution.
    np.testing.assert_allclose(values[:4], 1.0, atol=0.05)
    assert np.all(below[:5] == 0)
    assert np.all(caution[:3] == 0)
    # Down to a band as high as the pixel noise (the sixth step) the faint end no longer
    # bends upwards: a valley beside level membrane takes the level of that membrane, not of
    # its own low, which is a low of the noise.  Under the pixel noise the reading still
    # runs high (the seventh step read 1.2 times the truth and more before, the eighth 1.5
    # times): that is what the tiers are for ...
    assert np.all(np.abs(values[4:6] - 1.0) < 0.1)
    assert values[6] < 1.25
    # ... and the two faintest steps are flagged in nearly every copy, one way or the other.
    assert np.all((below + caution)[6:] > 0.9)
    assert below[7] > 0.5 and below[6] > 0.1


def test_blank_boxes_can_be_measured_another_way():
    # The strips of version 1.0: the caller measures each place; a place without a value is left out.
    image, boxes, _truth = blot([8000.0] * LANES)
    taken = blank.occupied(image)

    def by_strips(place):
        x, y, w, h = (int(v) for v in place)
        if x % 2:            # stands for a place without a free strip
            return None, None
        inside = image[y:y + h, x:x + w].astype(float)
        around = np.concatenate([image[y - 3:y, x:x + w].ravel(), image[y + h:y + h + 3, x:x + w].ravel()])
        return float(inside.sum() - np.median(around) * inside.size), "both strips"

    found = blank.blank_of_row(image, taken, boxes, [boxes], measure=by_strips)
    places = blank.blank_places(taken, [boxes], (BOX_W, BOX_H))
    assert found[blank.KIND_EDGE]["count"] == 0
    assert found[blank.KIND_OPEN]["count"] == sum(1 for place in places if not int(place[0]) % 2)
    # Strips on bare membrane measure about zero in the middle, unlike the lane profile.
    profile = blank.blank_of_row(image, taken, boxes, [boxes])
    assert abs(found[blank.KIND_OPEN]["median"]) < 0.5 * profile[blank.KIND_OPEN]["median"]
    assert found[blank.KIND_OPEN]["limit"] > 0


# ── Too few blank boxes ──────────────────────────────────────────────────────


def test_with_fewer_than_fifty_blank_boxes_there_is_no_limit():
    # A strip of membrane hardly taller than the bands: no room for blank boxes.
    image, boxes, _truth = blot([8000.0] * LANES)
    strip = image[BAND_Y - 14:BAND_Y + 14, :].copy()
    boxes = [(x, 14.0 - BOX_H // 2, w, h) for x, _y, w, h in boxes]
    measured, found = measure_row(strip, boxes)
    for kind in (blank.KIND_OPEN, blank.KIND_EDGE):
        assert found[kind]["count"] < blank.MIN_BLANK_BOXES
        assert found[kind]["median"] is None and found[kind]["limit"] is None
    for m in measured:
        assert m["Net IntDen"] is not None
        assert m["Blank median"] is None and m["Blank limit"] is None
        assert m["Below blank"] is None and m["Blank tier"] is None
        assert m["Blank note"].startswith("no blank limit")
        assert str(m["Blank boxes"]) in m["Blank note"]


def test_dark_bands_on_a_light_ground_get_the_same_blank():
    image, boxes, _truth = blot([8000.0, 6000.0, 0.0, 4000.0, 8000.0, 6000.0, 4000.0, 8000.0])
    turned = (65535 - image.astype(np.int64)).astype(np.uint16)
    taken = blank.occupied(turned)
    light = blank.blank_of_row(image, blank.occupied(image), boxes, [boxes])
    dark = blank.blank_of_row(turned, taken, boxes, [boxes], light_on_dark=False)
    for kind in (blank.KIND_OPEN, blank.KIND_EDGE):
        assert dark[kind]["count"] == light[kind]["count"]
    assert dark[blank.KIND_OPEN]["median"] == pytest.approx(light[blank.KIND_OPEN]["median"], abs=0.01)
    assert dark[blank.KIND_OPEN]["limit"] == pytest.approx(light[blank.KIND_OPEN]["limit"], abs=0.01)


# ── A sloped membrane ────────────────────────────────────────────────────────


def test_an_empty_box_on_a_slope_is_not_taken_for_the_blank_of_a_band():
    # On a steep slope every empty box ends at its own edge and measures the
    # slope, a large value.  A band on that slope has a top between two low
    # points and is measured right; taking the slope off it would be wrong.
    image, boxes, truth = blot([8000.0] * LANES, noise=40.0)
    yy = np.arange(HEIGHT, dtype=float)[:, None]
    sloped = np.clip(np.rint(image.astype(float) + 25.0 * yy), 0, 65535).astype(np.uint16)
    measured, found = measure_row(sloped, boxes)
    assert found[blank.KIND_EDGE]["count"] > found[blank.KIND_OPEN]["count"]
    for m, true in zip(measured, truth):
        assert blank.box_kind(m["Background from"]) == blank.KIND_OPEN
        # Too few blank boxes of the band's own kind: left as measured, and right.
        assert m["Blank note"].startswith("no blank limit")
        assert m["Net IntDen"] / true == pytest.approx(1.0, abs=0.06)


def test_an_empty_lane_on_a_slope_is_still_not_above_the_blank():
    amounts = [8000.0, 6000.0, 0.0, 4000.0, 8000.0, 6000.0, 4000.0, 8000.0]
    image, boxes, _truth = blot(amounts, noise=40.0)
    yy = np.arange(HEIGHT, dtype=float)[:, None]
    sloped = np.clip(np.rint(image.astype(float) + 25.0 * yy), 0, 65535).astype(np.uint16)
    measured, found = measure_row(sloped, boxes)
    empty = measured[2]
    assert blank.box_kind(empty["Background from"]) == blank.KIND_EDGE
    assert found[blank.KIND_EDGE]["count"] >= blank.MIN_BLANK_BOXES
    # It measures the slope, like the blank boxes around it: within their spread.
    assert empty["Net IntDen"] > 0
    assert empty["Blank median"] == pytest.approx(empty["Net IntDen"], rel=0.25)
