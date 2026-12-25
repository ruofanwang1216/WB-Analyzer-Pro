"""A band that is darker at its two ends than in its middle is one lane (core.blot_auto_detect).

Such a band shows two tops along its row.  Counted as two bands, it gave the
first click on Detect Band one lane too many: four boxes on the three bands
of each group of the app's own example target blot.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
from PIL import Image

from core import blot_auto_detect as bad

EXAMPLES = Path(__file__).resolve().parent.parent / "assets" / "tutorial"


def _along(columns, centre, half, dip, tilt):
    """A flat-topped band along its row.

    ``dip`` is how much weaker the middle of the band is than its ends (0: a
    flat top), ``tilt`` which end is the darker one (above 0: the right one).
    """
    x = (columns - centre) / half
    return (
        np.exp(-(x ** 8))
        * (1.0 - dip * np.exp(-((x / 0.45) ** 2)))
        * (1.0 + tilt * np.clip(x, -1.0, 1.0))
    )


def _line(bands, width=340):
    """A row line: (centre, height, half width, dip, tilt) per band."""
    columns = np.arange(width, dtype=float)
    line = np.zeros(width)
    for centre, height, half, dip, tilt in bands:
        line += height * _along(columns, centre, half, dip, tilt)
    return np.clip(line - 0.05, 0.0, None)      # like the prepared signal: nothing under the floor


def _bumps(bumps, width=340):
    """A row line of round bumps: (centre, height, half width) each."""
    columns = np.arange(width, dtype=float)
    line = np.zeros(width)
    for centre, height, half in bumps:
        line += height * np.exp(-(((columns - centre) / half) ** 2))
    return np.clip(line - 0.05, 0.0, None)


def _blot(bands, *, row=80, width=348, height=260, seed=1):
    """Light-on-dark 16-bit blot with one row of bands: (centre, strength, half width, dip, tilt) each."""
    rng = np.random.default_rng(seed)
    image = rng.normal(900.0, 25.0, size=(height, width))
    yy, xx = np.mgrid[0:height, 0:width]
    for centre, strength, half, dip, tilt in bands:
        image += strength * _along(xx, centre, half, dip, tilt) * np.exp(-(((yy - row) / 3.5) ** 2))
    return np.clip(image, 0, 65535).astype(np.uint16)


def _group(first, shapes, pitch=40.0, half=17.0):
    """Bands one lane apart: (strength, dip, tilt) per band, the first centred on ``first``."""
    return [
        (first + lane * pitch, strength, half, dip, tilt)
        for lane, (strength, dip, tilt) in enumerate(shapes)
    ]


#: Three bands, each a little weaker in its middle.  Only the last shows two
#: tops; the first has its top at its left end, the second at its right end.
LAST_WITH_TWO_TOPS = [(20000, 0.2, -0.15), (18000, 0.2, 0.15), (16000, 0.45, -0.05)]
FIRST_WITH_TWO_TOPS = [(20000, 0.45, 0.05), (18000, 0.2, -0.15), (16000, 0.2, 0.15)]
ALL_WITH_ONE_TOP = [(20000, 0.2, -0.15), (18000, 0.2, 0.15), (16000, 0.2, -0.15)]
ALL_WITH_TWO_TOPS = [(20000, 0.45, 0.05), (18000, 0.45, -0.05), (16000, 0.45, 0.05)]


def _box_spans(row):
    return [
        (lane["bands"][0]["band_rect"][0],
         lane["bands"][0]["band_rect"][0] + lane["bands"][0]["band_rect"][2])
        for lane in row["lanes"]
    ]


# ── Along one row line ───────────────────────────────────────────────────────


def test_a_band_with_two_tops_as_wide_as_its_neighbours_is_one_band():
    line = _line([(60, 10, 17, 0.2, -0.15), (100, 9, 17, 0.2, 0.15), (140, 8, 17, 0.45, -0.05)])
    tops = [column for column, _ in bad._significant_peaks(line)]
    assert len(tops) == 4                                     # the third band shows two

    width = bad._one_band_width(line)
    one_band = bad._bands_with_several_tops(line, width)

    assert 30 <= width <= 36                                  # the bands are 34 wide
    assert list(one_band) == [2]                              # the third stretch
    assert one_band[2] in tops[2:]
    assert len(bad._band_peaks(line)) == 3


def test_tops_at_the_ends_that_face_each_other_stay_two_bands():
    # The top of the second band sits at its right end, 18 columns from the
    # top that stands for the third: closer than tops of one band usually lie.
    line = _line([(60, 10, 17, 0.2, -0.15), (100, 9, 17, 0.2, 0.15), (140, 8, 17, 0.45, -0.05)])

    found = bad._band_peaks(line)

    assert len(found) == 3
    assert 100 < found[1] < 117 and 123 < found[2] < 157      # one in the second band, one in the third


def test_the_band_with_two_tops_may_be_any_of_the_row():
    line = _line([(60, 10, 17, 0.45, 0.05), (100, 9, 17, 0.2, -0.15), (140, 8, 17, 0.2, 0.15)])

    found = bad._band_peaks(line)

    assert len(found) == 3
    assert 43 < found[0] < 77 and 83 < found[1] < 117 and 123 < found[2] < 157


def test_a_band_with_a_much_lower_second_top_is_one_band_too():
    # As wide as its neighbours: it cannot hold two lanes, whatever its tops.
    line = _line([(60, 10, 17, 0.0, 0.0), (100, 9, 17, 0.0, 0.0), (140, 8, 17, 0.75, -0.6)])
    assert len(bad._significant_peaks(line)) == 4

    assert len(bad._band_peaks(line)) == 3


def test_two_bands_that_touch_are_still_two_bands():
    # Two bands, an empty lane, and two stronger bands that run together:
    # their stretch is more than twice as wide as one band.
    line = _bumps([(40, 8, 11), (76, 7, 11), (148, 10, 16), (184, 11, 16)])
    stretches = bad._band_clusters(line)
    assert [len(stretch["peaks"]) for stretch in stretches] == [1, 1, 2]

    width = bad._one_band_width(line)

    assert stretches[2]["right"] - stretches[2]["left"] + 1 > 2 * width
    assert bad._bands_with_several_tops(line, width) == {}
    assert len(bad._band_peaks(line)) == 4


def test_without_a_band_with_one_top_the_width_of_a_band_is_not_known():
    # Every band shows two tops: three bands with two ends, or six lanes that
    # touch in pairs?  The row does not tell, and it is counted as before.
    line = _line([(60, 10, 17, 0.45, 0.05), (100, 9, 17, 0.45, -0.05), (140, 8, 17, 0.45, 0.05)])

    assert bad._one_band_width(line) == 0.0
    assert bad._bands_with_several_tops(line, 0.0) == {}
    assert len(bad._band_peaks(line)) == 6


def test_a_speck_does_not_tell_how_wide_a_band_is():
    specks = [(20, 1.0, 3), (200, 1.2, 3), (300, 0.9, 3)]
    # Two bands that touch: the specks are the only stretches with one top.
    assert bad._one_band_width(_bumps(specks + [(80, 10, 13), (110, 9, 13)])) == 0.0
    # With a band that stands alone, its width counts and theirs do not.
    assert 20 <= bad._one_band_width(_bumps(specks + [(80, 10, 13), (110, 9, 13), (160, 9, 13)])) <= 24


def test_a_row_without_a_band_with_several_tops_is_counted_as_before():
    # Tops 20 columns apart on two bands, the third 60 away: without a band
    # with several tops beside them the old rule holds and they count as one.
    line = _line([(60, 10, 17, 0.2, -0.15), (100, 9, 17, 0.2, 0.15), (140, 8, 17, 0.2, -0.15)])
    tops = [column for column, _ in bad._significant_peaks(line)]
    assert len(tops) == 3 and tops[2] - tops[1] < 0.55 * (tops[1] - tops[0])

    assert bad._bands_with_several_tops(line, bad._one_band_width(line)) == {}
    assert len(bad._band_peaks(line)) == 2


def test_flat_bands_are_counted_as_before():
    line = _line([(60, 10, 17, 0.0, 0.0), (100, 9, 17, 0.0, 0.0), (140, 8, 17, 0.0, 0.0)])

    assert bad._bands_with_several_tops(line, bad._one_band_width(line)) == {}
    assert [abs(column - centre) <= 1 for column, centre in zip(bad._band_peaks(line), (60, 100, 140))] == [True] * 3


# ── The first click on Detect Band: the whole image, lanes estimated ─────────


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("shapes", [LAST_WITH_TWO_TOPS, FIRST_WITH_TWO_TOPS])
def test_three_bands_with_two_ends_get_three_boxes(shapes, seed):
    bands = _group(110, shapes)

    result = bad.detect_blot(_blot(bands, seed=seed))

    assert result["estimated"] is True
    assert result["lane_count"] == 3
    assert [len(row["lanes"]) for row in result["rows"]] == [3]
    for (left, right), (centre, *_rest) in zip(_box_spans(result["rows"][0]), bands):
        assert left < centre - 12 and centre + 12 < right, (left, right, centre)    # both ends of its band


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_two_groups_of_bands_with_two_ends_get_three_boxes_each(seed):
    # As on the example target blot: only one band of the six shows two tops.
    first, second = _group(60, ALL_WITH_ONE_TOP), _group(215, LAST_WITH_TWO_TOPS)

    result = bad.detect_blot(_blot(first + second, seed=seed))

    assert result["lane_count"] == 3
    assert [len(row["lanes"]) for row in result["rows"]] == [3, 3]
    for row, bands in zip(result["rows"], (first, second)):
        for (left, right), (centre, *_rest) in zip(_box_spans(row), bands):
            assert left < centre - 12 and centre + 12 < right, (left, right, centre)


def test_when_every_band_shows_two_tops_the_count_is_still_a_guess():
    # Known limit: nothing in the row tells how wide one band is.  The user
    # sets Lanes, and the boxes follow.
    bands = _group(110, ALL_WITH_TWO_TOPS)
    image = _blot(bands)

    assert bad.detect_blot(image)["lane_count"] == 6

    asked = bad.detect_blot(image, lane_count=3)
    assert [len(row["lanes"]) for row in asked["rows"]] == [3]


# ── The example blots that come with the app ─────────────────────────────────


def _example(name):
    return np.asarray(Image.open(EXAMPLES / name))


def test_the_example_target_blot_gets_three_boxes_a_group():
    pixels = _example("tutorial_target_protein.tif")

    result = bad.detect_blot(pixels)

    assert result["estimated"] is True
    assert result["lane_count"] == 3
    assert [len(row["lanes"]) for row in result["rows"]] == [3, 3]
    # The same boxes as when the user sets Lanes to 3.
    asked = bad.detect_blot(pixels, lane_count=3)
    assert [_box_spans(row) for row in result["rows"]] == [_box_spans(row) for row in asked["rows"]]


def test_the_example_loading_control_keeps_three_boxes_a_group():
    result = bad.detect_blot(_example("tutorial_loading_control.tif"))

    assert result["lane_count"] == 3
    assert [len(row["lanes"]) for row in result["rows"]] == [3, 3]
