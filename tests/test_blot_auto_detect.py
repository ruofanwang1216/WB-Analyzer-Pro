"""Whole-image band row detection (core.blot_auto_detect)."""
from __future__ import annotations

import numpy as np
import pytest

from core import blot_auto_detect as bad


def _blot(rows, lanes, *, width=348, height=260, blank_lanes=(), seed=1):
    """Light-on-dark 16-bit blot: ``rows`` are band centre ys, one band per lane."""
    rng = np.random.default_rng(seed)
    image = rng.normal(900.0, 25.0, size=(height, width))
    yy, xx = np.mgrid[0:height, 0:width]
    pitch = 34.0
    left = (width - pitch * (lanes - 1)) / 2.0
    for row_number, centre_y in enumerate(rows):
        for lane in range(lanes):
            if lane in blank_lanes:
                continue
            centre_x = left + lane * pitch
            strength = 22000.0 * (0.6 + 0.4 * ((lane + row_number) % 3) / 2.0)
            image += strength * np.exp(
                -(((xx - centre_x) / 9.0) ** 4) - (((yy - centre_y) / 3.5) ** 2)
            )
    return np.clip(image, 0, 65535).astype(np.uint16)


@pytest.mark.parametrize("lanes", [4, 6, 8])
def test_lane_count_is_estimated(lanes):
    assert bad.estimate_lane_count(_blot([80], lanes)) == lanes


def test_two_rows_are_boxed_separately():
    result = bad.detect_blot(_blot([60, 170], 6))
    assert result["estimated"] is True
    assert result["lane_count"] == 6
    assert [row["row_index"] for row in result["rows"]] == [1, 2]
    for row, centre_y in zip(result["rows"], (60, 170)):
        assert len(row["lanes"]) == 6
        for lane in row["lanes"]:
            assert len(lane["bands"]) == 1
            x, y, w, h = lane["bands"][0]["band_rect"]
            assert y < centre_y < y + h
            assert lane["bands"][0]["row_index"] == row["row_index"]
        xs = [lane["bands"][0]["band_rect"][0] for lane in row["lanes"]]
        assert xs == sorted(xs)
        sizes = {tuple(round(v, 3) for v in lane["bands"][0]["band_rect"][2:]) for lane in row["lanes"]}
        assert len(sizes) == 1, "boxes in one row share one size"


def test_given_lane_count_is_used_as_is():
    result = bad.detect_blot(_blot([80], 6), lane_count=3)
    assert result["estimated"] is False
    assert result["lane_count"] == 3
    assert len(result["rows"][0]["lanes"]) == 3


def test_dark_on_light_image_is_handled():
    image = 65535 - _blot([90], 5)
    result = bad.detect_blot(image)
    assert result["light_on_dark"] is False
    assert result["lane_count"] == 5


def test_blank_image_gives_no_rows():
    flat = np.full((200, 300), 1000, dtype=np.uint16)
    result = bad.detect_blot(flat)
    assert result["rows"] == []
    assert bad.estimate_lane_count(flat) is None


def test_tiny_image_is_rejected():
    assert bad.detect_blot(np.zeros((10, 10), dtype=np.uint16))["rows"] == []


def test_faint_extra_row_is_left_out():
    image = _blot([70], 6).astype(np.float64)
    faint = _blot([190], 6, seed=2).astype(np.float64) - 900.0
    image = np.clip(image + 0.04 * faint, 0, 65535).astype(np.uint16)
    result = bad.detect_blot(image)
    assert len(result["rows"]) == 1


# ── Separate groups of bands in one row ──────────────────────────────────────


def _grouped_blot(groups, rows=(80,), *, width=348, height=260, pitch=28.0, seed=1,
                  saturated=(), skip=()):
    """Blot whose rows hold separate groups: ``groups`` is [(first lane centre x, lanes)].

    Groups listed in ``saturated`` are blown out: their bands bloom into one
    clipped blob.  ``skip`` holds (row, group, lane) triples left without a band.
    """
    rng = np.random.default_rng(seed)
    image = rng.normal(900.0, 25.0, size=(height, width))
    yy, xx = np.mgrid[0:height, 0:width]
    for row_number, centre_y in enumerate(rows):
        for group_number, (first_x, lanes) in enumerate(groups):
            blown = group_number in saturated
            for lane in range(lanes):
                if (row_number, group_number, lane) in skip:
                    continue
                centre_x = first_x + lane * pitch
                if blown:
                    image += 400000.0 * np.exp(
                        -(((xx - centre_x) / 15.0) ** 2) - (((yy - centre_y) / 9.0) ** 2)
                    )
                else:
                    strength = (45000.0 if saturated else 20000.0) * (0.7 + 0.15 * (lane % 3))
                    image += strength * np.exp(
                        -(((xx - centre_x) / 9.0) ** 4) - (((yy - centre_y) / 3.5) ** 2)
                    )
    return np.clip(image, 0, 65535).astype(np.uint16)


def _box_spans(row):
    return [
        (lane["bands"][0]["band_rect"][0],
         lane["bands"][0]["band_rect"][0] + lane["bands"][0]["band_rect"][2])
        for lane in row["lanes"]
    ]


def test_two_equal_groups_become_two_rows_of_boxes():
    result = bad.detect_blot(_grouped_blot([(50, 3), (200, 3)]))
    assert result["lane_count"] == 3
    assert [len(row["lanes"]) for row in result["rows"]] == [3, 3]
    assert [row["line"] for row in result["rows"]] == [1, 1]
    for row, first_x in zip(result["rows"], (50, 200)):
        for (left, right), lane in zip(_box_spans(row), range(3)):
            assert left < first_x + lane * 28 < right


def test_saturated_group_does_not_spoil_the_clean_one():
    """Like sample 09: a blown-out group beside three clear bands."""
    image = _grouped_blot([(60, 3), (210, 3)], saturated=(0,))
    assert int((image >= 65535).sum()) > 500
    result = bad.detect_blot(image)
    assert [len(row["lanes"]) for row in result["rows"]] == [3, 3]
    blob, clean = result["rows"]
    # The clean group: one box on each band, no wider than a lane.
    for (left, right), lane in zip(_box_spans(clean), range(3)):
        assert left < 210 + lane * 28 < right
        assert right - left < 34
    _x, _y, _w, clean_h = clean["lanes"][0]["bands"][0]["band_rect"]
    assert clean_h < 20, "the blob must not set the height of the clean boxes"
    # The blob: three equal shares, side by side, one lane centre in each.
    spans = _box_spans(blob)
    widths = [right - left for left, right in spans]
    assert max(widths) - min(widths) < 0.01
    for (left, right), (next_left, _next_right) in zip(spans, spans[1:]):
        assert abs(right - next_left) < 0.01
    for (left, right), lane in zip(spans, range(3)):
        assert left < 60 + lane * 28 < right
    assert spans[-1][1] < 210 - 28, "blob boxes stay clear of the clean group"


def test_groups_of_unequal_size_stay_one_row():
    result = bad.detect_blot(_grouped_blot([(40, 6), (250, 2)]))
    assert [len(row["lanes"]) for row in result["rows"]] == [8]


def test_empty_lane_inside_a_row_does_not_split_it():
    result = bad.detect_blot(_blot([80], 6, blank_lanes=(2,)), lane_count=6)
    assert [len(row["lanes"]) for row in result["rows"]] == [6]


def test_asking_for_the_total_lane_count_keeps_the_groups_in_one_row():
    image = _grouped_blot([(50, 3), (200, 3)])
    result = bad.detect_blot(image, lane_count=6)
    assert [len(row["lanes"]) for row in result["rows"]] == [6]
    assert [lane["lane_index"] for lane in result["rows"][0]["lanes"]] == [1, 2, 3, 4, 5, 6]
    for (left, right), centre in zip(_box_spans(result["rows"][0]), (50, 78, 106, 200, 228, 256)):
        assert left < centre < right


def test_row_with_empty_lanes_takes_the_groups_of_the_row_above():
    image = _grouped_blot(
        [(50, 3), (200, 3)], rows=(70, 170),
        skip={(1, 0, 0), (1, 0, 1), (1, 1, 0)},   # lower row: bands in lanes 3 | 2, 3 only
    )
    result = bad.detect_blot(image)
    assert [(row["line"], len(row["lanes"])) for row in result["rows"]] == [
        (1, 3), (1, 3), (2, 3), (2, 3),
    ]


def _haze(image, top, bottom, left, right, lift):
    """Lift a patch of the image by a little: haze beside the bands."""
    hazy = image.astype(np.float64)
    hazy[top:bottom, left:right] += lift
    return np.clip(hazy, 0, 65535).astype(np.uint16)


def test_haze_beside_the_bands_does_not_keep_a_row_from_taking_the_groups():
    # Lower row: three bands | one band, and a long low patch of haze further
    # right.  The haze is no third group; the row is two groups of three like
    # the row above, and the haze is not boxed.
    image = _grouped_blot(
        [(50, 3), (190, 3)], rows=(70, 170), skip={(1, 1, 1), (1, 1, 2)},
    )
    image = _haze(image, 166, 175, 285, 335, 1500.0)
    signal, rows = bad._prepare(image)[:2]
    line = bad._row_line(signal, rows[1])
    assert any(cluster["left"] > 270 for cluster in bad._band_clusters(line)), "the haze counts as a stretch"

    result = bad.detect_blot(image, lane_count=3)

    assert [(row["line"], len(row["lanes"])) for row in result["rows"]] == [
        (1, 3), (1, 3), (2, 3), (2, 3),
    ]
    for row in result["rows"]:
        assert max(end for _start, end in _box_spans(row)) < 280


def test_a_row_mostly_outside_the_groups_does_not_take_them():
    groups = [(40, 140), (180, 280)]
    bands = [(60, 10, 12), (90, 8, 12), (120, 9, 12), (200, 9, 12)]
    assert bad._fits_groups(_line(bands), groups)
    assert bad._fits_groups(_line(bands + [(318, 1.2, 14)]), groups)       # haze: a tenth of a band
    assert not bad._fits_groups(_line(bands + [(318, 9, 12)]), groups)     # a band of its own


def test_a_band_weak_in_its_middle_keeps_both_ends_in_whole_image_detection():
    # Each band of the second group is strong at its left end, weak in its
    # middle and stronger again at its right end.
    image = _grouped_blot([(50, 3), (200, 3)], pitch=34.0).astype(np.float64)
    yy, xx = np.mgrid[0:image.shape[0], 0:image.shape[1]]
    for lane in range(3):
        centre = 200 + lane * 34.0
        dip = np.exp(-(((xx - (centre + 1.0)) / 2.5) ** 2) - (((yy - 80) / 6.0) ** 2))
        image -= 0.55 * (image - 900.0) * dip
    image = np.clip(image, 0, 65535).astype(np.uint16)

    result = bad.detect_blot(image, lane_count=3)

    assert [len(row["lanes"]) for row in result["rows"]] == [3, 3]
    for lane, (start, end) in enumerate(_box_spans(result["rows"][1])):
        centre = 200 + lane * 34.0
        assert start <= centre - 9.0 and end >= centre + 9.0, (lane, start, end)


# ── Grainy images: a long exposure of faint bands ────────────────────────────


def _grainy_blot(seed=0):
    """Two groups of three faint bands on a noisy image.

    Each band lifts its pixels by three to four times the pixel noise.  Beside
    the groups lie three patches of haze well under one noise level, and the
    bottom right corner of the image is bright right up to the border.
    """
    sigma = 1500.0
    image = np.random.default_rng(seed).normal(11000.0, sigma, size=(260, 348))
    for left, lift in zip((50, 82, 113, 166, 198, 229), (2.6, 3.6, 3.0, 3.0, 4.2, 3.4)):
        image[200:207, left:left + 26] += lift * sigma
    for left in (8, 24, 272):
        image[199:208, left:left + 12] += 0.6 * sigma
    yy, xx = np.mgrid[0:260, 0:348]
    corner = np.hypot(348 - xx, (260 - yy) * 0.6)
    image += 7.0 * sigma * np.clip(1.0 - corner / 45.0, 0.0, None)
    return image


def _box_lefts(result):
    return [
        [round(lane["bands"][0]["band_rect"][0]) for lane in row["lanes"]]
        for row in result["rows"]
    ]


def _near(found, wanted, slack=3):
    return len(found) == len(wanted) and all(
        len(row) == len(want) and all(abs(a - b) <= slack for a, b in zip(row, want))
        for row, want in zip(found, wanted)
    )


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_grainy_blot_with_two_groups_gives_two_rows_of_three(seed):
    # Haze beside the groups and the bright corner used to count as bands:
    # nine or ten boxes in one row, or three boxes each as wide as a group.
    image = _grainy_blot(seed)
    groups = [[47, 79, 111], [163, 195, 227]]

    estimated = bad.detect_blot(image)
    assert _near(_box_lefts(estimated), groups), _box_lefts(estimated)
    assert estimated["lane_count"] == 3

    typed = bad.detect_blot(image, lane_count=3)
    assert _near(_box_lefts(typed), groups), _box_lefts(typed)

    in_one_row = bad.detect_blot(image, lane_count=6)
    assert _near(_box_lefts(in_one_row), [groups[0] + groups[1]]), _box_lefts(in_one_row)


# ── Groups loaded close together ─────────────────────────────────────────────

CLOSE_GROUP_CENTRES = ((70, 103, 136), (184, 217, 250))
CLOSE_GROUP_ROW = 150


def _close_groups_blot(seed=0, between=48.0):
    """Two groups of three bands that all but touch, less than a lane apart.

    The bands of a group are 33 px apart and about 26 px long at half their
    height; the first band is shorter and stands a little apart from the
    second.  ``between`` is the distance from the last band of the first group
    to the first band of the second, centre to centre: at 48 the two groups
    are 24 px apart, three quarters of a lane.
    """
    image = np.random.default_rng(seed).normal(900.0, 25.0, size=(260, 348))
    yy, xx = np.mgrid[0:260, 0:348]
    first = CLOSE_GROUP_CENTRES[0]
    second = tuple(first[-1] + between + lane * 33.0 for lane in range(3))
    bands = zip(first + second, (11.0, 14.0, 14.0, 14.0, 14.0, 14.0), (0.5, 0.6, 0.55, 1.0, 0.9, 0.8))
    for centre, half, strength in bands:
        image += 20000.0 * strength * np.exp(
            -(((xx - centre) / half) ** 4) - (((yy - CLOSE_GROUP_ROW) / 3.5) ** 2)
        )
    return np.clip(image, 0, 65535).astype(np.uint16)


def _row_gaps(image):
    """Pitch of the one row of a blot, and the gaps between its stretches of bands."""
    signal, rows = bad._prepare(image)[:2]
    line = bad._row_line(signal, rows[0])
    clusters = bad._band_clusters(line)
    pitch = bad._lane_pitch(clusters)
    clusters = bad._without_specks(clusters, pitch, len(line))
    return pitch, [after["left"] - before["right"] for before, after in zip(clusters, clusters[1:])]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_groups_less_than_a_lane_apart_are_told_apart(seed):
    # Three boxes each as wide as a whole group, or six boxes of which one sat
    # on empty membrane: the two groups used to count as one row of bands.
    image = _close_groups_blot(seed)
    pitch, gaps = _row_gaps(image)
    assert max(gaps) < bad.GROUP_GAP_PITCHES * pitch, "no gap as wide as the first rule asks"

    for typed in (None, 3):
        result = bad.detect_blot(image, lane_count=typed)
        assert [len(row["lanes"]) for row in result["rows"]] == [3, 3], typed
        assert [row["line"] for row in result["rows"]] == [1, 1]
        assert result["lane_count"] == 3
        for row, centres in zip(result["rows"], CLOSE_GROUP_CENTRES):
            for (left, right), centre in zip(_box_spans(row), centres):
                assert left <= centre - 10 and centre + 10 <= right, (typed, left, centre, right)
                assert right - left < 40, "a box is no wider than a lane"

    in_one_row = bad.detect_blot(image, lane_count=6)
    assert [len(row["lanes"]) for row in in_one_row["rows"]] == [6]
    centres = CLOSE_GROUP_CENTRES[0] + CLOSE_GROUP_CENTRES[1]
    for (left, right), centre in zip(_box_spans(in_one_row["rows"][0]), centres):
        assert left <= centre - 10 and centre + 10 <= right, (left, centre, right)


def test_a_row_loaded_a_little_unevenly_stays_one_row():
    # The fourth band sits 5 px further along than the spacing of the others:
    # a deeper dip between two bands, and no gap between two groups.
    image = _close_groups_blot(between=38.0)

    result = bad.detect_blot(image)

    assert [len(row["lanes"]) for row in result["rows"]] == [6]


def _stretches(*peak_lists):
    return [{"peaks": list(peaks)} for peaks in peak_lists]


def test_a_gap_parts_two_groups_when_it_stands_out_from_the_gaps_inside_them():
    stretches = _stretches([60], [95, 128], [176, 209, 242])             # bands 33 apart
    assert bad._close_group_gaps(stretches, [8, 25]) == [False, True]
    # Not twice the gap inside the first group: bands of one row, further apart.
    assert bad._close_group_gaps(stretches, [14, 25]) == [False, False]
    # Under half the distance between neighbouring bands: a dip, not a gap.
    assert bad._close_group_gaps(stretches, [5, 15]) == [False, False]
    # Three groups, both gaps alike.
    three = _stretches([60, 93], [140, 173], [220, 253])
    assert bad._close_group_gaps(three, [22, 23]) == [True, True]


def test_bands_that_all_stand_apart_give_no_close_groups():
    # No two bands touch, so nothing tells how far apart the bands of a group are.
    assert bad._close_group_gaps(_stretches([60], [95], [130], [190]), [18, 18, 40]) == [False, False, False]


def test_only_a_noisy_image_counts_as_grainy():
    assert bad._prepare(_grainy_blot())[4] is True
    assert bad._prepare(_blot([80], 6))[4] is False


def _line(bumps, width=340):
    """A row line: (centre, height, half width) per bump."""
    columns = np.arange(width, dtype=float)
    line = np.zeros(width)
    for centre, height, half in bumps:
        line += height * np.exp(-(((columns - centre) / half) ** 2))
    return np.clip(line - 0.05, 0.0, None)      # like the prepared signal: nothing under the floor


def test_signal_rising_to_the_border_is_cleared():
    line = _line([(60, 10, 8), (100, 9, 8), (345, 9, 14)])     # the last peaks beyond the border
    assert line[-1] > 0.25 * line.max()

    bad._clear_border_rise(line)

    assert line[-1] == 0 and line[320:].max() == 0
    assert line[60] > 9 and line[100] > 8                      # the bands are untouched


def test_a_band_close_to_the_border_is_kept():
    line = _line([(60, 10, 8), (100, 9, 8), (331, 9, 6)])      # turned down again at the border
    before = line.copy()

    bad._clear_border_rise(line)

    assert np.array_equal(line, before)


def test_low_haze_at_the_border_is_left_alone():
    line = _line([(60, 10, 8), (100, 9, 8), (345, 1.5, 14)])
    before = line.copy()

    bad._clear_border_rise(line)

    assert np.array_equal(line, before)


def test_grain_bumps_far_below_the_bands_are_cleared():
    line = _line([(20, 1.6, 5), (60, 6, 8), (95, 10, 8), (130, 8, 8), (200, 1.4, 5)])

    bad._clear_grain_bumps(line)

    assert line[20] == 0 and line[200] == 0
    assert line[60] > 5.9 and line[95] > 9.9 and line[130] > 7.9


def test_bands_of_gradually_falling_strength_are_all_kept():
    # No clear step between "bands" and "grain": nothing is cleared.
    line = _line([(40, 10, 8), (80, 6.5, 8), (120, 4.2, 8), (160, 2.8, 8), (200, 1.9, 8)])
    before = line.copy()

    bad._clear_grain_bumps(line)

    assert np.array_equal(line, before)


def test_a_faint_band_on_a_clean_image_is_not_taken_for_grain():
    # Lanes 2 and 5 are ten times weaker than the others; the image is not grainy.
    image = _blot([80], 6).astype(float)
    weak = _blot([80], 6, blank_lanes=(0, 2, 3, 5)).astype(float) - 900.0
    image -= 0.9 * np.clip(weak, 0.0, None)

    assert bad.detect_blot(image)["lane_count"] == 6
