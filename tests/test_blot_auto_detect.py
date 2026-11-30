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
