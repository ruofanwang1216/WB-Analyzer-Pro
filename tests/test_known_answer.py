"""Blots with a known answer: is the measured volume the amount that was put in?

Every blot here is made with band amounts that are known, so the tests say how
far the measurement may be from the truth, not only that it has not changed.
They cover what a real membrane does to a measurement: a background that
slopes, signal beside a box, a band taller than its box, clipped bands (bright
or dark), and an empty lane in the loading control.
"""
from __future__ import annotations

import numpy as np
import pytest

from core import measure, normalization
from core.measure import (
    BACKGROUND_BOTH, BACKGROUND_CLEANER, BACKGROUND_ONE, BACKGROUND_SLOPE,
    background_profile, measure_all_lanes_in_array,
)
from core.quant_session import ROLE_LOADING, ROLE_TARGET, QuantSession
from test_quantify_flow import FlowCase

# True amounts in the ratio 1 : 2 : 4 : 8 : 16 : 32.
AMOUNTS = [500.0, 1000.0, 2000.0, 4000.0, 8000.0, 16000.0]
BOX_HEIGHT = 12
LANE_WIDTH = 24
LANE_GAP = 10
BAND_Y = 60


def known_blot(
    amounts=AMOUNTS, *, background=3000.0, band_sigma=2.0, noise=60.0, slope=0.0,
    height=120, seed=0, extra=None,
):
    """A 16-bit blot, its band boxes and the true volume of every band.

    ``slope`` is how much brighter the membrane gets per pixel down the
    image; ``band_sigma`` is the half-height of a band (2 fits a 12 px box,
    4 does not); ``extra(yy, xx)`` adds anything else.
    """
    rng = np.random.default_rng(seed)
    width = 20 + len(amounts) * (LANE_WIDTH + LANE_GAP) + 10
    yy, xx = np.mgrid[0:height, 0:width].astype(float)
    image = background + slope * yy + rng.normal(0.0, noise, (height, width))
    truth, boxes = [], []
    for index, amount in enumerate(amounts):
        left = 20 + index * (LANE_WIDTH + LANE_GAP)
        inside = (xx >= left + 2) & (xx < left + LANE_WIDTH - 2)
        band = np.exp(-0.5 * ((yy - BAND_Y) / band_sigma) ** 2) * inside
        image += amount * band
        truth.append(amount * band.sum())
        boxes.append((float(left), float(BAND_Y - BOX_HEIGHT // 2), float(LANE_WIDTH), float(BOX_HEIGHT)))
    if extra is not None:
        image += extra(yy, xx)
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), boxes, np.array(truth)


def measured(image, boxes, *, light_on_dark=True):
    """Measure the boxes the way the window does (strips and the strips beyond them)."""
    rois = []
    for index, box in enumerate(boxes):
        others = boxes[:index] + boxes[index + 1:]
        profile = background_profile(box, others, (image.shape[1], image.shape[0]))
        rois.append({
            "x": box[0], "y": box[1], "width": box[2], "height": box[3],
            "lane": index + 1, "band": 1,
            "background_profile": [
                {
                    "roi": dict(zip(("x", "y", "width", "height"), entry["rect"])),
                    "offset": entry["offset"], "near": entry["near"],
                }
                for entry in profile
            ],
            "light_on_dark": light_on_dark,
        })
    return measure_all_lanes_in_array(image, rois)


def accuracy(repeats=10, typical=False, **blot):
    """Measured ÷ true band intensity per band over several noise draws.

    The mean by default; ``typical`` gives the median, which one unlucky draw
    does not move.
    """
    ratios = []
    for seed in range(repeats):
        image, boxes, truth = known_blot(seed=seed, **blot)
        net = np.array([row["Net IntDen"] for row in measured(image, boxes)])
        ratios.append(net / truth)
    return np.median(ratios, axis=0) if typical else np.mean(ratios, axis=0)


# ── Band intensity against the truth ─────────────────────────────────────────────


def test_net_volume_on_a_flat_membrane_is_within_three_percent():
    assert np.all(np.abs(accuracy() - 1.0) < 0.03)


def test_raw_volume_hides_most_of_a_fold_change_and_net_volume_does_not():
    image, boxes, _truth = known_blot()
    rows = measured(image, boxes)
    raw_fold = rows[-1]["IntDen"] / rows[0]["IntDen"]
    net_fold = rows[-1]["Net IntDen"] / rows[0]["Net IntDen"]
    assert raw_fold < 4.0          # a true 32-fold difference
    assert 29.0 < net_fold < 35.0


@pytest.mark.parametrize("slope", [6.0, 20.0, 30.0, 60.0])
def test_a_clear_slope_does_not_inflate_the_bands(slope):
    # With the lower strip alone, as soon as the two differed, the weakest
    # band read 2.3 times its amount at slope 30 and a 32-fold difference read
    # as 14-fold.  A slope is accepted on strong evidence only (see
    # ``_strips_lie_on_a_slope``), so now and then a box still falls back to
    # the lower strip: the typical reading is right, the mean is close.
    assert np.all(np.abs(accuracy(slope=slope, typical=True) - 1.0) < 0.06)
    assert np.all(np.abs(accuracy(slope=slope) - 1.0) < 0.20)


def test_a_slope_close_to_the_noise_is_corrected_only_in_part():
    # At slope 10 the strips differ by little more than twice the noise and
    # the strips beyond cannot always confirm it.  Known limit: the weakest
    # band reads up to a fifth high on average (it read 1.37 before).
    result = accuracy(slope=10.0)
    assert np.all(np.abs(result - 1.0) < 0.20), result
    assert np.all(np.abs(result[1:] - 1.0) < 0.08), result


def test_a_slope_under_the_noise_of_a_real_blot_needs_no_correction():
    # Raw ChemiDoc blots have pixel noise of 10 to 20% of the background (the
    # 24 sample blots).  The strips then do not differ on a slope, both are
    # used, and the answer is right.
    for slope in (0.0, 20.0, 30.0):
        result = accuracy(noise=450.0, slope=slope)
        assert np.all(np.abs(result[1:] - 1.0) < 0.05), (slope, result)
    image, boxes, _truth = known_blot(noise=450.0, slope=20.0)
    assert {row["Background from"] for row in measured(image, boxes)} == {BACKGROUND_BOTH}


def test_a_slope_is_named_as_the_source_of_the_background():
    image, boxes, _truth = known_blot(slope=30.0)
    sources = [row["Background from"] for row in measured(image, boxes)]
    assert sources[:4] == [BACKGROUND_SLOPE] * 4
    assert set(sources) <= {BACKGROUND_SLOPE, BACKGROUND_CLEANER}
    flat, boxes, _truth = known_blot()
    assert {row["Background from"] for row in measured(flat, boxes)} == {BACKGROUND_BOTH}


def test_a_slope_towards_the_top_is_handled_like_one_towards_the_bottom():
    result = accuracy(slope=-20.0, background=6000.0, typical=True)
    assert np.all(np.abs(result - 1.0) < 0.05)


def test_signal_below_the_box_that_fades_beyond_it_is_not_a_slope():
    # What the raw sample blots show where the two strips differ: one strip
    # lies on other signal and the strip beyond it is lower again.  Taking
    # that for a slope lowered real bands by 15 to 115%.
    below = BAND_Y + BOX_HEIGHT / 2 + 1.0
    image, boxes, _truth = known_blot(
        extra=lambda yy, xx: 3000.0 * np.exp(-0.5 * ((yy - below) / 1.5) ** 2)
    )
    assert {row["Background from"] for row in measured(image, boxes)} == {BACKGROUND_CLEANER}


def test_strip_levels_of_a_real_box_beside_signal_are_not_a_slope():
    # Medians read on one of the raw sample blots (rows from above the box to
    # below it): 3512, 4234 | box | 15690, 11640.
    rng = np.random.default_rng(0)
    image = np.zeros((40, 40))
    for rows, level, spread in (
        ((10, 12), 3512, 528), ((12, 14), 4234, 528), ((14, 24), 9000, 800),
        ((24, 26), 15690, 2986), ((26, 28), 11640, 2010),
    ):
        image[rows[0]:rows[1], :] = level + rng.normal(0.0, spread, (rows[1] - rows[0], 40))
    image = np.clip(np.rint(image), 0, 65535).astype(np.uint16)
    rows = measured(image, [(5.0, 14.0, 29.0, 10.0)])
    assert rows[0]["Background from"] == BACKGROUND_CLEANER
    assert abs(rows[0]["Background"] - 4234) < 300


def test_dark_bands_on_a_sloped_light_membrane_are_measured_alike():
    image, boxes, truth = known_blot(slope=20.0)
    inverted = (65535 - image.astype(np.int64)).astype(np.uint16)
    rows = measured(inverted, boxes, light_on_dark=False)
    net = np.array([row["Net IntDen"] for row in rows])
    assert BACKGROUND_SLOPE in {row["Background from"] for row in rows}
    assert np.all(np.abs(net / truth - 1.0) < 0.06)


def test_signal_beside_the_box_is_still_kept_out_of_the_background():
    # A non-specific band right above the boxes is not a slope: the strips
    # beyond do not continue it, so the clean strip below is used alone.
    def band_above(yy, _xx):
        return 1500.0 * ((yy >= 51) & (yy < 54))

    image, boxes, truth = known_blot(extra=band_above)
    rows = measured(image, boxes)
    assert {row["Background from"] for row in rows} == {BACKGROUND_CLEANER}
    net = np.array([row["Net IntDen"] for row in rows])
    assert np.all(np.abs(net / truth - 1.0) < 0.06)


def test_one_free_strip_is_used_when_the_other_side_is_taken():
    image, boxes, _truth = known_blot()
    box = boxes[0]
    under = (box[0], box[1] + box[3], box[2], box[3])      # another box right below
    profile = background_profile(box, [under], (image.shape[1], image.shape[0]))
    assert all(entry["offset"] < 0 for entry in profile)
    row = measure_all_lanes_in_array(image, [{
        "x": box[0], "y": box[1], "width": box[2], "height": box[3], "lane": 1, "band": 1,
        "background_profile": [
            {"roi": dict(zip(("x", "y", "width", "height"), e["rect"])), "offset": e["offset"],
             "near": e["near"]}
            for e in profile
        ],
    }])[0]
    assert row["Background from"] == BACKGROUND_ONE
    assert abs(row["Background"] - 3000.0) < 30.0


def test_strips_beyond_lie_directly_outside_the_strips_at_the_box():
    near = measure.background_strips((20.0, 30.0, 24.0, 12.0), [], (100.0, 100.0))
    beyond = measure.outer_background_strips((20.0, 30.0, 24.0, 12.0), [], (100.0, 100.0))
    assert near == [(20.0, 27.0, 24.0, 3.0), (20.0, 42.0, 24.0, 3.0)]
    assert beyond == [(20.0, 24.0, 24.0, 3.0), (20.0, 45.0, 24.0, 3.0)]
    # At the image border, or against another box, a strip beyond is left out.
    assert measure.outer_background_strips((20.0, 4.0, 24.0, 12.0), [], (100.0, 100.0)) == [
        (20.0, 19.0, 24.0, 3.0)
    ]
    assert measure.outer_background_strips(
        (20.0, 30.0, 24.0, 12.0), [(20.0, 46.0, 24.0, 10.0)], (100.0, 100.0)
    ) == [(20.0, 24.0, 24.0, 3.0)]


# ── A band taller than its box ───────────────────────────────────────────────


def test_the_lane_curve_shows_what_was_measured():
    image, boxes, _truth = known_blot()
    spec = {"rect": tuple(float(value) for value in boxes[0])}
    found = measure.profile_background(image, spec)
    curve = measure.lane_curve(image, spec)
    assert curve["ends"] == found["rows"]
    assert curve["line"] == found["line"]
    assert curve["box"] == (int(boxes[0][1]), int(boxes[0][1] + boxes[0][3]) - 1)
    # Some rows are shown beyond both ends of the baseline.
    assert curve["first_row"] < curve["ends"][0]
    assert curve["first_row"] + len(curve["values"]) - 1 > curve["ends"][1]
    # What stands above the baseline inside the box is the band intensity.
    values = np.array(curve["values"], dtype=float)
    rows = curve["first_row"] + np.arange(len(values))
    baseline = np.interp(rows, curve["ends"], curve["line"])
    inside = (rows >= curve["box"][0]) & (rows <= curve["box"][1])
    assert float((values - baseline)[inside].sum() * boxes[0][2]) == pytest.approx(found["net"], rel=1e-9)
    # Dark bands on a light ground: the band points up all the same.
    top = int(np.iinfo(image.dtype).max)
    dark = measure.lane_curve((top - image).astype(image.dtype), spec, light_on_dark=False)
    assert np.argmax(dark["values"]) == np.argmax(curve["values"])
    assert dark["ends"] == curve["ends"]
    # A box outside the image has no curve.
    assert measure.lane_curve(image, {"rect": (5000.0, 5000.0, 20.0, 10.0)}) is None


def test_the_lane_curve_shows_no_more_beside_the_band_than_its_margin():
    # A box on the upper flank of its band: the baseline begins far above the
    # box and ends at its last row.
    image, boxes, _truth = known_blot(band_sigma=4.0, noise=20.0)
    x, y, width, _height = boxes[-1]
    spec = {"rect": (x, y - 2.0, width, 8.0), "reach": 16}
    curve = measure.lane_curve(image, spec)
    (box_first, box_last), (end_above, end_below) = curve["box"], curve["ends"]
    assert box_first - end_above > 10 and end_below == box_last
    # Four rows (half the box) beyond the box and the baseline on either
    # side, and not as many rows below the box as the baseline reaches above.
    first, last = curve["first_row"], curve["first_row"] + len(curve["values"]) - 1
    assert (first, last) == (end_above - 4, box_last + 4)
    wider = measure.lane_curve(image, spec, margin=6)
    assert (wider["first_row"], wider["first_row"] + len(wider["values"]) - 1) == (first - 2, last + 2)
    # The values are those of the same rows.
    assert wider["values"][2:-2] == curve["values"]


def test_a_band_that_fits_its_box_is_not_flagged():
    for kwargs in ({}, {"slope": 20.0}, {"noise": 300.0}):
        image, boxes, _truth = known_blot(**kwargs)
        assert not any(row["Cuts band"] for row in measured(image, boxes)), kwargs


def test_a_band_taller_than_its_box_is_flagged_and_its_loss_is_known():
    image, boxes, truth = known_blot(band_sigma=4.0)
    rows = measured(image, boxes)
    net = np.array([row["Net IntDen"] for row in rows])
    # About a third of the band is lost: the flag is what tells the user.
    assert np.all(net / truth < 0.75)
    assert all(row["Cuts band"] for row in rows[2:])


def test_a_cut_band_is_flagged_on_a_sloped_membrane_too():
    image, boxes, _truth = known_blot(band_sigma=4.0, slope=20.0)
    assert all(row["Cuts band"] for row in measured(image, boxes)[3:])


# ── Clipped bands ────────────────────────────────────────────────────────────


def test_clipped_bright_bands_are_counted():
    image, boxes, _truth = known_blot([20000.0, 70000.0, 90000.0])
    counts = [row["Saturated"] for row in measured(image, boxes)]
    assert counts[0] == 0 and counts[1] > 0 and counts[2] > counts[1]


def test_clipped_dark_bands_on_a_light_ground_are_counted_as_well():
    image, boxes, _truth = known_blot([20000.0, 70000.0, 90000.0])
    bright = [row["Saturated"] for row in measured(image, boxes)]
    inverted = (65535 - image.astype(np.int64)).astype(np.uint16)
    dark = [row["Saturated"] for row in measured(inverted, boxes, light_on_dark=False)]
    assert dark == bright
    # Read with the wrong polarity nothing is at the signal end of the range.
    assert [row["Saturated"] for row in measured(inverted, boxes)] == [0, 0, 0]


def test_clipped_pixels_of_an_eight_bit_image_are_counted():
    image = np.full((40, 60), 40, dtype=np.uint8)
    image[15:25, 10:30] = 255
    box = {"x": 10, "y": 13, "width": 20, "height": 14}
    assert measure_all_lanes_in_array(image, [box])[0]["Saturated"] == 200
    dark = 255 - image
    assert measure_all_lanes_in_array(dark, [dict(box, light_on_dark=False)])[0]["Saturated"] == 200
    # The white ground of a dark-band picture is not "saturated".
    assert measure_all_lanes_in_array(
        dark, [{"x": 35, "y": 13, "width": 20, "height": 14, "light_on_dark": False}]
    )[0]["Saturated"] == 0


# ── A loading control with an empty lane ─────────────────────────────────────


def test_no_ratio_is_made_from_a_reference_of_zero_or_less():
    assert normalization.ratio(1000.0, 500.0) == 2.0
    assert normalization.ratio(1000.0, 0.0) is None
    assert normalization.ratio(1000.0, -5.0) is None
    # Not divided: the value stands, whatever the reference.
    assert normalization.ratio(1000.0, -5.0, divided=False) == 1000.0


def _session_row(image, boxes, seen=None):
    rows = measured(image, boxes)
    for index, (row, box) in enumerate(zip(rows, boxes)):
        row.update(
            box_x=box[0], box_y=box[1], box_width=box[2], box_height=box[3],
            band=f"#{index + 1}", band_seen=True if seen is None else seen[index],
        )
    return rows


def test_an_empty_loading_lane_gives_no_ratio_and_is_named():
    target, boxes, _truth = known_blot([6000.0] * 4, noise=120.0, seed=5)
    loading, _boxes, _truth = known_blot([8000.0, 8000.0, 0.0, 8000.0], noise=120.0, seed=11)
    session = QuantSession()
    session.set_image_rows("target.tif", "target.tif", [_session_row(target, boxes)])
    session.set_image_rows(
        "loading.tif", "loading.tif",
        [_session_row(loading, boxes, seen=[True, True, False, True])],
    )
    session.set_role("loading.tif", 1, ROLE_LOADING)
    session.set_role("target.tif", 1, ROLE_TARGET)

    table = session.table()

    assert table["loading"][0][2] is None
    assert all(value is not None for value in table["target"][0])
    ratios = normalization.group_ratios(table["target"], table["loading"])
    assert [len(group) for group in ratios] == [1, 1, 0, 1]
    assert all(0.6 < group[0] < 0.9 for group in ratios if group)
    assert ("no_ratio", {"image": "loading.tif", "row": 1, "lanes": "3"}) in session.warnings()


def test_a_loading_box_that_measures_below_zero_gives_no_ratio_even_when_seen():
    target, boxes, _truth = known_blot([6000.0] * 3)
    session = QuantSession()
    rows = _session_row(target, boxes)
    loading = [dict(row) for row in rows]
    loading[1]["Net IntDen"] = -3608.0
    session.set_image_rows("blot.tif", "blot.tif", [rows, loading])

    assert session.table()["loading"][0][1] is None
    assert ("no_ratio", {"image": "blot.tif", "row": 2, "lanes": "2"}) in session.warnings()


def test_a_loading_row_shown_alone_keeps_all_its_values():
    image, boxes, _truth = known_blot([8000.0, 0.0, 8000.0])
    session = QuantSession()
    session.set_image_rows(
        "loading.tif", "loading.tif", [_session_row(image, boxes, seen=[True, False, True])]
    )
    session.set_role("loading.tif", 1, ROLE_LOADING)
    # Nothing is divided by it yet, so nothing is hidden.
    assert all(value is not None for value in session.table()["loading"][0])


def test_a_cut_band_is_reported_by_the_session():
    image, boxes, _truth = known_blot(band_sigma=4.0)
    session = QuantSession()
    session.set_image_rows("blot.tif", "blot.tif", [_session_row(image, boxes)])
    cut = [details for code, details in session.warnings() if code == "cut_band"]
    assert cut and cut[0]["image"] == "blot.tif" and "#6" in cut[0]["bands"]
    record = session.records()[-1]
    assert record["Box cuts band"] == "yes"
    assert record["Background from"] == BACKGROUND_BOTH


# ── Through the window ───────────────────────────────────────────────────────


class KnownAnswerInTheWindow(FlowCase):
    """The same answer through Import and Detect Band as from the measuring code."""

    def _blot(self, **kwargs):
        # Bands as the detector expects them: six lanes, wide and well apart.
        rng = np.random.default_rng(2)
        height, width = 200, 348
        yy, xx = np.mgrid[0:height, 0:width].astype(float)
        image = 3000.0 + kwargs.get("slope", 0.0) * yy + rng.normal(0.0, 40.0, (height, width))
        truth = []
        for lane, amount in enumerate([4000.0, 6000.0, 8000.0, 12000.0, 16000.0, 20000.0]):
            centre = 60.0 + 44.0 * lane
            band = np.exp(-(((xx - centre) / 11.0) ** 4) - 0.5 * ((yy - 100.0) / 2.0) ** 2)
            image += amount * band
            truth.append(amount * band.sum())
        return np.clip(np.rint(image), 0, 65535).astype(np.uint16), np.array(truth)

    def _net(self, window):
        rows = window._quant_session.rows()
        self.assertEqual(len(rows), 1)
        return rows[0].measurements

    def test_detect_band_on_a_sloped_membrane_measures_the_true_amounts(self) -> None:
        image, truth = self._blot(slope=25.0)
        window = self._open(image)
        measurements = self._net(window)
        self.assertEqual(len(measurements), 6)
        net = np.array([m["Net IntDen"] for m in measurements])
        np.testing.assert_allclose(net / truth, 1.0, atol=0.06)
        self.assertTrue(all(m["Background from"].startswith("lane profile") for m in measurements))
        self.assertFalse(any(m["Cuts band"] for m in measurements))

    def test_the_strips_of_version_one_still_find_the_slope(self) -> None:
        image, truth = self._blot(slope=25.0)
        window = self._open(image)
        window._set_background_method("strips")
        measurements = self._net(window)
        net = np.array([m["Net IntDen"] for m in measurements])
        np.testing.assert_allclose(net / truth, 1.0, atol=0.06)
        self.assertIn(BACKGROUND_SLOPE, {m["Background from"] for m in measurements})

    def test_flat_and_sloped_membranes_give_the_same_fold_change(self) -> None:
        flat, _truth = self._blot()
        sloped, _truth = self._blot(slope=25.0)
        folds = []
        for image in (flat, sloped):
            window = self._open(image)
            net = [m["Net IntDen"] for m in self._net(window)]
            folds.append(net[-1] / net[0])
            window.close()
        self.assertAlmostEqual(folds[0], folds[1], delta=0.05 * folds[0])


# ── The same boxes on every computer ─────────────────────────────────────────


def test_last_digit_noise_in_the_background_fit_does_not_change_the_plane():
    # The linear algebra library differs between computers in the last digits
    # of a least-squares fit.  On the raw sample blots that moved whole boxes
    # (Detect Band on samples 14 and 18) until the fit was rounded.
    from unittest.mock import patch

    from core import lane_auto_detect

    image, _boxes, _truth = known_blot(slope=4.0)
    pixels = image.astype(np.float64)
    plain = lane_auto_detect._fit_background_plane(pixels)
    exact = np.linalg.lstsq
    for seed in range(1, 6):
        rng = np.random.default_rng(seed)

        def noisy(a, b, rcond=None, _rng=rng):
            solution, *rest = exact(a, b, rcond=rcond)
            return (solution * (1.0 + _rng.normal(0.0, 1e-12, solution.shape)), *rest)

        with patch.object(np.linalg, "lstsq", noisy):
            assert np.array_equal(lane_auto_detect._fit_background_plane(pixels), plain)
