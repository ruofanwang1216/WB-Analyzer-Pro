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


def test_empty_membrane_measures_above_zero_before_the_correction():
    # The finding this module answers: noise alone gives a positive net volume.
    image, boxes, _truth = blot([8000.0] * LANES)
    places = blank.blank_places(blank.occupied(image), [boxes], (BOX_W, BOX_H))
    values = np.array([profile_background(image, {"rect": place})["net"] for place in places])
    assert (values > 0).mean() > 0.85
    found = blank.blank_of_row(image, blank.occupied(image), boxes, [boxes])
    assert found[blank.KIND_OPEN]["median"] > 0
    assert found[blank.KIND_OPEN]["limit"] > found[blank.KIND_OPEN]["median"]


def test_a_truly_empty_lane_gets_no_number():
    amounts = [8000.0, 6000.0, 0.0, 4000.0, 8000.0, 6000.0, 4000.0, 8000.0]
    hits = 0
    for seed in range(20):
        image, boxes, _truth = blot(amounts, seed=seed)
        measured, found = measure_row(image, boxes)
        empty = measured[2]
        assert empty["Blank correction"] == blank.CORRECTED
        # What was measured is kept, with the blank beside it.
        assert empty["Net uncorrected"] is not None
        assert empty["Blank median"] == found[blank.box_kind(empty["Background from"])]["median"]
        if empty["Below blank"]:
            hits += 1
            assert empty["Net IntDen"] is None and empty["Net Mean"] is None
            assert empty["Net low"] is None and empty["Net high"] is None
        assert not any(m["Below blank"] for index, m in enumerate(measured) if index != 2)
    # The limit is the 95th percentile of blank boxes: about 19 of 20 empty lanes.
    assert hits >= 17


def test_the_correction_can_be_undone():
    image, boxes, _truth = blot([8000.0, 4000.0, 2000.0, 1000.0, 500.0, 8000.0, 4000.0, 2000.0])
    measured, found = measure_row(image, boxes)
    for m in measured:
        assert m["Net IntDen"] is not None
        assert m["Net IntDen"] + m["Blank median"] == pytest.approx(m["Net uncorrected"], abs=0.01)
        assert m["Net Mean"] == pytest.approx(m["Net IntDen"] / m["Area"], abs=0.01)


def test_strong_bands_hardly_change():
    image, boxes, truth = blot([8000.0] * LANES)
    measured, _found = measure_row(image, boxes)
    net = np.array([m["Net IntDen"] for m in measured])
    raw = np.array([m["Net uncorrected"] for m in measured])
    np.testing.assert_allclose(net / truth, 1.0, atol=0.03)
    assert np.all((raw - net) / raw < 0.02)


def test_a_dilution_series_down_to_the_noise():
    # Two-fold steps from a strong band (100 times the faintest) into the noise.
    amounts = [6400.0 / 2 ** step for step in range(LANES)]     # 6400 … 50
    corrected, uncorrected, below = [], [], []
    for seed in range(40):
        image, boxes, truth = blot(amounts, seed=seed, noise=150.0)
        measured, _found = measure_row(image, boxes)
        # Every band, also the ones that got no number (what they measured
        # less the blank), so that the faint end is not judged on its
        # luckiest copies only.
        corrected.append([
            (m["Net uncorrected"] - m["Blank median"]) / true for m, true in zip(measured, truth)
        ])
        uncorrected.append([m["Net uncorrected"] / true for m, true in zip(measured, truth)])
        below.append([bool(m["Below blank"]) for m in measured])
    corrected = np.median(np.array(corrected), axis=0)
    uncorrected = np.median(np.array(uncorrected), axis=0)
    below = np.mean(np.array(below), axis=0)
    # The strong steps are right either way and are never called blank.
    np.testing.assert_allclose(corrected[:4], 1.0, atol=0.05)
    np.testing.assert_allclose(uncorrected[:4], 1.0, atol=0.05)
    assert np.all(below[:5] == 0)
    # Uncorrected, the faint end bends upwards, more with every step ...
    assert uncorrected[6] > 1.2 and uncorrected[7] > 1.5
    assert uncorrected[7] > uncorrected[6] > uncorrected[4]
    # ... corrected, it does not, and the two faintest steps are much closer to the truth.
    assert np.all(corrected[4:] < 1.05)
    for step in (6, 7):
        assert abs(corrected[step] - 1.0) < abs(uncorrected[step] - 1.0)
    # Known limit: an empty box is pushed up more than a box with a faint band
    # in it, so the faint steps read somewhat low after the correction.
    assert np.all(corrected[4:] > 0.78)
    # At the noise the bands are reported as not above the blank.
    assert below[7] > 0.5 and below[6] > 0.1


# ── Too few blank boxes ──────────────────────────────────────────────────────


def test_with_fewer_than_fifty_blank_boxes_nothing_is_corrected():
    # A strip of membrane hardly taller than the bands: no room for blank boxes.
    image, boxes, _truth = blot([8000.0] * LANES)
    strip = image[BAND_Y - 14:BAND_Y + 14, :].copy()
    boxes = [(x, 14.0 - BOX_H // 2, w, h) for x, _y, w, h in boxes]
    measured, found = measure_row(strip, boxes)
    for kind in (blank.KIND_OPEN, blank.KIND_EDGE):
        assert found[kind]["count"] < blank.MIN_BLANK_BOXES
        assert found[kind]["median"] is None and found[kind]["limit"] is None
    for m in measured:
        assert m["Net IntDen"] == m["Net uncorrected"]
        assert m["Blank median"] is None
        assert m["Below blank"] is None
        assert m["Blank correction"].startswith("not made")
        assert str(m["Blank boxes"]) in m["Blank correction"]


def test_dark_bands_on_a_light_ground_are_corrected_the_same_way():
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
        assert m["Blank correction"].startswith("not made")
        assert m["Net IntDen"] == m["Net uncorrected"]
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
    assert empty["Net uncorrected"] > 0
    assert empty["Blank median"] == pytest.approx(empty["Net uncorrected"], rel=0.25)
