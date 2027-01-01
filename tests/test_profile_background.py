"""The background from the lane profile: a baseline under the band.

The cases the strips above and below a box cannot measure (a band on the tail
of a stronger band, a band leaning on a stronger band, a band taller than its
box), the cases they could and that must not get worse, and that the way of
version 1.0 can still be chosen and gives the numbers it gave.
"""
from __future__ import annotations

import numpy as np
import pytest

from core import measure
from core.image_transform import GeometryTransform
from core.measure import (
    ANCHOR_SHOULDER, ANCHOR_TANGENT, ANCHOR_VALLEY, METHOD_PROFILE, METHOD_STRIPS,
    lane_profile, measure_all_lanes_in_array, profile_background, profile_reach, roi_pixels,
)
from core.quant_session import QuantSession, background_method_text
from test_known_answer import AMOUNTS, BAND_Y, LANE_GAP, LANE_WIDTH, known_blot, measured


def profiled(image, boxes, *, light_on_dark=True):
    return [
        profile_background(image, {"rect": box}, light_on_dark=light_on_dark) for box in boxes
    ]


def accuracy(repeats=10, **blot):
    ratios = []
    for seed in range(repeats):
        image, boxes, truth = known_blot(seed=seed, **blot)
        ratios.append(np.array([row["net"] for row in profiled(image, boxes)]) / truth)
    return np.mean(ratios, axis=0)


def tail_of_a_strong_band(yy, xx):
    """A strong band 14 px above every band, with a long tail, inside a lane smear."""
    out = np.zeros_like(yy)
    top = BAND_Y - 14
    for index in range(len(AMOUNTS)):
        centre = 20 + index * (LANE_WIDTH + LANE_GAP) + LANE_WIDTH / 2
        across = np.exp(-0.5 * ((xx - centre) / (LANE_WIDTH / 2.6)) ** 4)
        main = 40000 * np.exp(-0.5 * ((yy - top) / 2.0) ** 2)
        tail = np.where(yy > top, 9000 * np.exp(-(yy - top) / 9.0), 3000 * np.exp((yy - top) / 6.0))
        out += across * (main + tail)
    return out


# ── Against the truth ────────────────────────────────────────────────────────


def test_flat_membrane_is_within_three_percent():
    assert np.all(np.abs(accuracy() - 1.0) < 0.03)


@pytest.mark.parametrize("slope", [6.0, 20.0])
def test_a_sloped_membrane_does_not_change_the_bands(slope):
    result = accuracy(slope=slope)
    assert np.all(np.abs(result - 1.0) < 0.08), result
    assert np.all(np.abs(result[1:] - 1.0) < 0.03), result


def test_a_weak_band_on_a_very_steep_slope_reads_low():
    # Known limit, as for a baseline drawn by hand: where the membrane gets
    # brighter by more than the band's own height across the box, the line
    # under the band cuts off its skirts.  The weakest band (height 500 on a
    # rise of 720) reads a fifth low; from four times that height on, right.
    result = accuracy(slope=60.0)
    assert 0.70 < result[0] < 1.0, result
    assert np.all(np.abs(result[2:] - 1.0) < 0.04), result


def test_real_pixel_noise_leaves_clear_bands_right():
    # Noise of 15% of the background, as on raw ChemiDoc blots.
    result = accuracy(repeats=20, noise=450.0)
    assert np.all(np.abs(result[1:] - 1.0) < 0.06), result


def test_a_band_taller_than_its_box_is_still_measured():
    # The strips read two thirds of such a band.  The baseline follows it out
    # of the box, and the rows of the box are summed: the part of the band
    # that the box holds (87% of a band of sigma 4 in a 12 px box), no more.
    from math import erf, sqrt

    image, boxes, truth = known_blot(band_sigma=4.0)
    strips = np.array([row["Net IntDen"] for row in measured(image, boxes)]) / truth
    found = profiled(image, boxes)
    profile = np.array([row["net"] for row in found]) / truth
    held = erf(boxes[0][3] / 2.0 / (sqrt(2.0) * 4.0))
    assert np.all(strips < 0.72)
    assert np.all((profile > held - 0.05) & (profile <= held + 0.01)), (profile, held)
    for row, box in zip(found, boxes):
        assert row["rows"][0] < box[1] and row["rows"][1] > box[1] + box[3] - 1   # the baseline ends outside
        assert row["area"] == int(box[2] * box[3])                                 # the box is what is summed


def test_a_band_on_the_tail_of_a_strong_band_keeps_its_fold_change():
    image, boxes, truth = known_blot(extra=tail_of_a_strong_band)
    strips = np.array([row["Net IntDen"] for row in measured(image, boxes)]) / truth
    profile = np.array([row["net"] for row in profiled(image, boxes)]) / truth
    # The four bands that stand out of the tail (4- to 32-fold the weakest).
    assert np.all(strips[2:] > 1.15)                      # the tail is counted as band
    assert strips[2] / strips[5] > 1.9                    # an 8-fold step reads as 4-fold
    assert np.all((profile[3:] > 0.72) & (profile[3:] < 1.0)), profile
    assert profile[3] / profile[5] > 0.8                  # and here as 7-fold or more


def test_a_band_leaning_on_a_stronger_one_is_cut_at_the_box_edge():
    # A weak band 6 px under a strong one: no dip between them.
    yy, xx = np.mgrid[0:80, 0:60].astype(float)
    inside = (xx >= 20) & (xx < 44)
    weak = 3000.0 * np.exp(-0.5 * ((yy - 46) / 2.0) ** 2) * inside
    strong = 30000.0 * np.exp(-0.5 * ((yy - 40) / 2.5) ** 2) * inside
    image = np.rint(2000.0 + weak + strong).astype(np.uint16)
    # A box that begins two rows under the top of the strong band cuts that band.
    box = (20.0, 42.0, 24.0, 10.0)
    result = profile_background(image, {"rect": box})
    assert result["source"] == measure.PROFILE_SOURCE.format(
        above=ANCHOR_SHOULDER, below=ANCHOR_TANGENT,
    ) or result["source"].startswith("lane profile: box edge above")
    assert not result["source"].endswith(measure.ALONG_THE_TAIL)
    assert result["rows"][0] == 42
    assert result["net"] > 0
    # Taking the level between the two strips, as on a slope, would make it negative.
    rows = measured(image, [box])
    assert rows[0]["Background from"] == measure.BACKGROUND_CLEANER
    # A box that begins four rows under that top stands on the flank of the
    # strong band, well outside it.  The weak band leaves no rise on that
    # flank, so nothing stands above the line that follows it: the box reads
    # nothing, where a level line counted the flank of the strong band.
    lower = (20.0, 44.0, 24.0, 8.0)
    on_the_flank = profile_background(image, {"rect": lower})
    assert on_the_flank["source"].startswith("lane profile: box edge above")
    assert on_the_flank["source"].endswith(measure.ALONG_THE_TAIL)
    assert on_the_flank["rows"][0] == 44
    assert on_the_flank["net"] <= 0


def test_dark_bands_on_a_light_ground_measure_the_same():
    image, boxes, truth = known_blot()
    turned = (65535 - image.astype(np.int64)).astype(np.uint16)
    bright = [row["net"] for row in profiled(image, boxes)]
    dark = [row["net"] for row in profiled(turned, boxes, light_on_dark=False)]
    np.testing.assert_allclose(dark, bright, rtol=1e-9)
    assert profiled(turned, boxes, light_on_dark=False)[0]["level"] > 60000


def test_the_ends_of_the_baseline_are_named():
    image, boxes, _truth = known_blot()
    sources = {row["source"] for row in profiled(image, boxes)}
    kinds = {ANCHOR_VALLEY, ANCHOR_TANGENT}
    for source in sources:
        above, below = source.removeprefix("lane profile: ").split(", ")
        assert above.removesuffix(" above") in kinds and below.removesuffix(" below") in kinds


def test_a_box_at_the_image_border_is_measured_with_the_rows_there_are():
    image, boxes, _truth = known_blot(height=BAND_Y + 8)      # the image ends 2 px under the box
    rows = profiled(image, boxes)
    assert all(row["net"] is not None and row["net"] > 0 for row in rows)
    assert all(row["rows"][1] <= BAND_Y + 7 for row in rows)
    outside = profile_background(image, {"rect": (20.0, 400.0, 24.0, 12.0)})
    assert outside["net"] is None


# ── The rows of the profile ──────────────────────────────────────────────────


def test_reach_is_half_the_box_height_and_never_under_three_rows():
    assert [profile_reach(h) for h in (4, 6, 7, 10, 19)] == [3, 3, 4, 5, 10]


def test_profile_rows_hold_exactly_the_pixels_of_the_box():
    rng = np.random.default_rng(3)
    image = rng.integers(0, 60000, (90, 120)).astype(np.uint16)
    box = (30.0, 40.0, 25.0, 11.0)
    sums, counts, first = lane_profile(image, box)
    inside = slice(40 - first, 51 - first)
    assert sums[inside].sum() == image[40:51, 30:55].sum()
    assert counts[inside].sum() == 25 * 11


@pytest.mark.parametrize("rotation", [1.35, -2.4, 90.0, 180.0])
@pytest.mark.parametrize("flip_x", [False, True])
def test_profile_rows_of_a_turned_image_hold_the_pixels_of_the_turned_box(rotation, flip_x):
    # The box is drawn on the image as shown; measured are the raw pixels
    # whose centre lies in it, each once, as for the raw volume.
    rng = np.random.default_rng(5)
    image = rng.integers(0, 60000, (90, 120)).astype(np.uint16)
    transform = GeometryTransform(rotation=rotation, flip_x=flip_x)
    matrix, _size = transform.affine(120, 90)
    box = (40.0, 35.0, 25.0, 11.0)
    sums, counts, first = lane_profile(image, box, matrix[:2].tolist())
    corners = np.array(((40.0, 35.0), (65.0, 35.0), (65.0, 46.0), (40.0, 46.0)))
    raw_corners = transform.map_points_to_raw(corners, 120, 90)
    polygon = {"points": [{"x": float(x), "y": float(y)} for x, y in raw_corners]}
    expected = roi_pixels(image, polygon).astype(np.float64)
    inside = slice(35 - first, 46 - first)
    assert counts[inside].sum() == expected.size
    assert sums[inside].sum() == expected.sum()


# ── In a measurement ─────────────────────────────────────────────────────────


def _roi(box, **extra):
    return {"x": box[0], "y": box[1], "width": box[2], "height": box[3], "lane": 1, "band": 1, **extra}


def test_a_measurement_with_a_profile_reports_the_baseline():
    image, boxes, truth = known_blot()
    box = boxes[3]
    row = measure_all_lanes_in_array(image, [_roi(
        box,
        profile={"rect": box, "to_canvas": None},
        robustness=[
            {"profile": {"rect": near, "to_canvas": None}}
            for near in measure.robustness_boxes(box, (image.shape[1], image.shape[0]))
        ],
    )])[0]
    assert row["Background from"].startswith("lane profile: ")
    assert abs(row["Net IntDen"] / truth[3] - 1.0) < 0.03
    assert abs(row["Background"] - 3000.0) < 40.0
    assert row["Baseline rows"][0] <= box[1] and row["Baseline rows"][1] >= box[1] + box[3] - 1
    assert row["Net low"] <= row["Net IntDen"] <= row["Net high"]
    # Only the rows of the box are summed, so a box drawn up to 3 px off or
    # smaller loses a slice of the band (here up to 15%), and never gains.
    assert (row["Net high"] - row["Net low"]) / row["Net IntDen"] < 0.20
    assert row["Net high"] / row["Net IntDen"] < 1.01


def test_the_method_is_kept_with_the_choices_of_an_experiment():
    session = QuantSession()
    assert session.background_method == METHOD_PROFILE
    session.background_method = METHOD_STRIPS
    state = session.export_state()
    other = QuantSession()
    other.import_state(state)
    assert other.background_method == METHOD_STRIPS
    # A state without the key leaves the session as it is.
    other.import_state({"metric": "net"})
    assert other.background_method == METHOD_STRIPS
    assert "Lane profile" in background_method_text(METHOD_PROFILE)
    assert "version 1.0" in background_method_text(METHOD_STRIPS)


def test_a_box_whose_edge_lies_on_the_stronger_band_does_not_take_that_band_in():
    # Seen on a real blot: the top row of the box sat on the peak of the
    # strong band above, so the profile fell away from the box upwards.
    profile = [8449, 12437, 17376, 22134, 22632, 18584, 14729, 15536, 14371, 11179, 8883,
               7600, 6688, 6747, 6503]
    image = np.repeat(np.array(profile, dtype=np.uint16)[:, None], 30, axis=1)
    result = profile_background(image, {"rect": (2.0, 4.0, 27.0, 7.0)})
    assert result["source"].startswith("lane profile: box edge above")
    assert result["rows"][0] == 4                      # nothing above the box is counted
    level = result["level"]
    assert 6000 < level < 8000                         # the foot under the band, not the peak above


# ── Two bands close together in one box ──────────────────────────────────────


def _lane(*bands, rows=120, ground=1000.0, slope=0.0):
    """One lane 30 px wide: ``bands`` are (row, height, sigma)."""
    yy = np.arange(rows, dtype=float)[:, None] * np.ones((1, 30))
    image = ground + slope * yy
    for centre, height, sigma in bands:
        image = image + height * np.exp(-0.5 * ((yy - centre) / sigma) ** 2)
    return image


def _volume(height, sigma, width=30):
    return height * sigma * np.sqrt(2 * np.pi) * width


def test_two_tops_inside_one_box_are_measured_together_and_named():
    image = _lane((50, 6000, 2.0), (57, 4000, 2.0))
    result = profile_background(image, {"rect": (0, 44, 30, 20)})
    truth = _volume(6000, 2.0) + _volume(4000, 2.0)
    assert result["joined"] is True
    assert result["net"] == pytest.approx(truth, rel=0.03)
    first, last = result["rows"]
    assert first < 46 and last > 61


def test_a_second_top_on_the_last_row_of_the_box_still_belongs_to_it():
    image = _lane((50, 6000, 2.0), (57, 4000, 2.0))
    result = profile_background(image, {"rect": (0, 44, 30, 14)})   # rows 44 to 57
    assert result["joined"] is True
    assert result["rows"][1] > 59


def test_the_skirt_of_a_band_beside_the_box_is_not_taken_in():
    image = _lane((50, 6000, 2.0), (62, 9000, 2.0))
    result = profile_background(image, {"rect": (0, 44, 30, 15)})   # rows 44 to 58, still rising
    assert result["joined"] is False
    assert result["net"] == pytest.approx(_volume(6000, 2.0), rel=0.08)
    assert result["rows"][1] <= 58


def test_a_small_shoulder_is_measured_with_the_band_without_a_notice():
    image = _lane((50, 6000, 2.0), (56, 500, 1.2))
    result = profile_background(image, {"rect": (0, 43, 30, 18)})
    assert result["joined"] is False
    assert result["net"] == pytest.approx(_volume(6000, 2.0) + _volume(500, 1.2), rel=0.04)


def test_a_box_set_by_hand_measures_one_band_of_the_two():
    image = _lane((50, 6000, 2.0), (57, 4000, 2.0))
    upper = profile_background(image, {"rect": (0, 43, 30, 11), "limited": True})   # rows 43 to 53
    lower = profile_background(image, {"rect": (0, 54, 30, 10), "limited": True})   # rows 54 to 63
    assert upper["joined"] is False and lower["joined"] is False
    assert upper["rows"][0] >= 43 and upper["rows"][1] <= 53
    assert lower["rows"][0] >= 54 and lower["rows"][1] <= 63
    # Known limit: the dip between two bands this close stands high, and what
    # lies under the line to it is not counted, so each band alone reads low.
    assert 0.4 < upper["net"] / _volume(6000, 2.0) < 1.0
    assert 0.4 < lower["net"] / _volume(4000, 2.0) < 1.0
    assert upper["net"] > lower["net"]


def test_a_loose_box_set_by_hand_ends_at_the_valleys_inside_it():
    image = _lane((50, 6000, 2.0), (30, 3000, 2.0), (70, 3000, 2.0))
    loose = profile_background(image, {"rect": (0, 37, 30, 26), "limited": True})
    looser = profile_background(image, {"rect": (0, 36, 30, 29), "limited": True})
    assert loose["source"] == measure.PROFILE_SOURCE.format(above=ANCHOR_VALLEY, below=ANCHOR_VALLEY)
    assert loose["net"] == pytest.approx(looser["net"], rel=0.01)
    assert loose["net"] == pytest.approx(_volume(6000, 2.0), rel=0.03)


def test_a_box_set_by_hand_through_a_band_ends_at_its_edges():
    image = _lane((50, 6000, 4.0))
    result = profile_background(image, {"rect": (0, 47, 30, 7), "limited": True})   # rows 47 to 53
    assert result["rows"] == (47, 53)
    assert result["source"] == measure.PROFILE_SOURCE.format(
        above=ANCHOR_SHOULDER, below=ANCHOR_SHOULDER,
    )
    free = profile_background(image, {"rect": (0, 47, 30, 7)})
    assert result["net"] < 0.3 * free["net"]


def test_the_measurement_says_when_a_box_holds_two_bands():
    image = _lane((50, 6000, 2.0), (57, 4000, 2.0)).astype(np.uint16)
    box = (0, 44, 30, 20)
    rows = measure_all_lanes_in_array(image, [_roi(box, profile={"rect": box})])
    assert rows[0]["Joined bands"] is True
    session = QuantSession()
    session.set_image_rows(1, "blot.tif", [[dict(rows[0], band="#1")]])
    assert ("joined_bands" in [code for code, _details in session.warnings()])
    assert [record["Two bands in box"] for record in session.records()] == ["yes"]
