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
