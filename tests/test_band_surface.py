"""Bands found on the surface of the lanes of a row (core.band_surface)."""
from __future__ import annotations

import numpy as np
import pytest

from core import band_surface
from core.band_surface import bands_in_row, lane_votes, row_votes, strip_marks

LANES, WIDTH, GAP = 6, 28, 4


def blot(*bands, slope=0.0, noise=60.0, seed=0, rows=70, uneven=False):
    """Six lanes; ``bands`` are (row, height, sigma).  Returns the image and a box maker."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:rows, 0:10 + LANES * (WIDTH + GAP)].astype(float)
    image = 2000.0 - slope * yy
    for lane in range(LANES):
        left = 10 + lane * (WIDTH + GAP)
        across = np.exp(-0.5 * ((xx - (left + WIDTH / 2)) / (WIDTH / 2.4)) ** 6)
        amount = 0.5 + 0.1 * lane
        for centre, height, sigma in bands:
            # A band that is sharp in the middle of the lane and smeared at its sides.
            spread = sigma * (1.0 + (1.2 * np.abs(xx - (left + WIDTH / 2)) / (WIDTH / 2) if uneven else 0.0))
            image = image + amount * height * across * np.exp(-0.5 * ((yy - centre) / spread) ** 2) * sigma / spread
    image = image + rng.normal(0.0, noise, image.shape)

    def boxes(top, height):
        return [(10 + lane * (WIDTH + GAP), top, WIDTH, height) for lane in range(LANES)]

    return image, boxes


def test_one_band_is_one_band():
    image, boxes = blot((30, 6000, 2.0))
    found = bands_in_row(image, boxes(22, 16))
    assert found["bands"] and abs(found["bands"][0] + 22 - 30) <= 1
    assert len(found["bands"]) == 1 and found["divides"] == []


def test_bare_membrane_holds_no_band():
    for seed in range(5):
        image, boxes = blot(seed=seed)
        assert bands_in_row(image, boxes(22, 16)) == {"bands": [], "divides": []}


def test_a_second_band_that_is_only_a_step_on_the_mean_curve_is_found():
    # The lower band sits on the flank of the upper one: the mean of the lane
    # falls, slows and falls on, and never rises again.
    image, boxes = blot((30, 6000, 2.0), (35, 2600, 1.6), slope=25.0)
    row = boxes(24, 16)
    x, y, width, height = row[3]
    mean = image[y:y + height, x:x + width].mean(axis=1)
    smooth = np.convolve(mean, [0.25, 0.5, 0.25], mode="valid")
    tops = [i for i in range(1, smooth.size - 1) if smooth[i] >= smooth[i - 1] and smooth[i] > smooth[i + 1]]
    assert len(tops) == 1                      # one top on the curve the band is measured on
    found = bands_in_row(image, row)
    assert [abs(band + 24 - centre) <= 1 for band, centre in zip(found["bands"], (30, 35))] == [True, True]
    assert 31 <= found["divides"][0] + 24 <= 34


def test_dark_bands_on_a_light_ground_are_found_the_same():
    image, boxes = blot((30, 6000, 2.0), (35, 2600, 1.6), slope=25.0)
    light = bands_in_row(image, boxes(24, 16))
    dark = bands_in_row(60000.0 - image, boxes(24, 16), light_on_dark=False)
    assert dark == light


def test_a_box_cut_to_one_band_holds_one_band():
    image, boxes = blot((30, 6000, 2.0), (35, 2600, 1.6), slope=25.0)
    assert len(bands_in_row(image, boxes(24, 9))["bands"]) == 1     # rows 24 to 32


def test_two_bands_well_apart_are_two_bands_with_the_divide_between():
    image, boxes = blot((28, 6000, 2.0), (40, 5000, 2.0))
    found = bands_in_row(image, boxes(22, 24))
    assert len(found["bands"]) == 2
    assert 31 <= found["divides"][0] + 22 <= 37


def test_the_votes_are_shares_of_the_strips():
    image, boxes = blot((30, 6000, 2.0))
    votes = lane_votes(image, boxes(22, 16)[2])
    assert votes.shape == (16,) and votes.max() <= 1.0 and votes[8] + votes[7] + votes[9] > 0.9
    assert row_votes(image, boxes(22, 16)).shape == (16,)
    # Boxes of unequal height share no rows: nothing is said.
    uneven = boxes(22, 16)[:3] + boxes(22, 14)[3:]
    assert bands_in_row(image, uneven) == {"bands": [], "divides": []}


def test_a_step_is_a_fall_that_almost_stops_and_goes_on():
    curve = np.array([10, 10, 10, 30, 60, 90, 60, 40, 39, 39, 39, 20, 8, 2, 2, 2], dtype=float) * 100
    marks = strip_marks(curve)
    assert 5 in marks                              # the top
    assert any(mark in (8, 9, 10) for mark in marks)   # the step
    assert strip_marks(np.linspace(9000, 100, 16)) == []   # a plain slope has neither
