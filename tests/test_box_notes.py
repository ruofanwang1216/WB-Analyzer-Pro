"""Notices about the boxes: a band left without a box, two bands in one lane.

These are remarks for the person reading the numbers; none of them changes
a measured value.
"""
from __future__ import annotations

import numpy as np

from core import box_notes
from core.blot_auto_detect import detect_blot
from core.notice_text import notice_lines
from core.quant_session import QuantSession
from test_lane_auto_detect import _synthetic_blot
from utils.i18n import LANG_EN, LANG_ZH_CN

CENTRES = [40.0, 64.0, 88.0, 112.0, 136.0, 160.0]
AMPLITUDES = [20000.0, 24000.0, 28000.0, 32000.0, 36000.0, 40000.0]


def _boxes(pixels: np.ndarray) -> tuple[list[list[tuple]], bool]:
    found = detect_blot(pixels)
    rows = [
        [tuple(lane["bands"][0]["band_rect"]) for lane in row["lanes"]]
        for row in found["rows"]
    ]
    return rows, bool(found["light_on_dark"])


def test_fully_boxed_blot_gives_no_note() -> None:
    pixels = _synthetic_blot(CENTRES, AMPLITUDES, rows=(30, 62))
    rows, light = _boxes(pixels)
    assert [len(row) for row in rows] == [6, 6]
    assert box_notes.unboxed_bands(pixels, rows, light_on_dark=light) == []
    assert not any(any(row) for row in box_notes.second_bands(pixels, rows, light_on_dark=light))


def test_band_beside_the_boxes_is_reported_with_its_side() -> None:
    pixels = _synthetic_blot(CENTRES, AMPLITUDES, rows=(30, 62))
    rows, light = _boxes(pixels)
    rows = [rows[0][:-1], rows[1][1:]]
    notes = box_notes.unboxed_bands(pixels, rows, light_on_dark=light)
    assert {"row": 1, "side": "right"} in notes
    assert {"row": 2, "side": "left"} in notes


def test_band_in_a_gap_between_boxes_is_reported() -> None:
    pixels = _synthetic_blot(CENTRES, AMPLITUDES)
    rows, light = _boxes(pixels)
    rows = [rows[0][:2] + rows[0][3:]]
    assert box_notes.unboxed_bands(pixels, rows, light_on_dark=light) == [
        {"row": 1, "side": "gap"}
    ]


def test_empty_membrane_beside_the_boxes_gives_no_note() -> None:
    pixels = _synthetic_blot(CENTRES[:4], AMPLITUDES[:4])
    rows, light = _boxes(pixels)
    assert len(rows[0]) == 4
    assert box_notes.unboxed_bands(pixels, rows, light_on_dark=light) == []


def test_two_similar_bands_in_one_lane_are_marked() -> None:
    # The boxes of a single band, on a blot where each lane holds a second
    # band of nearly the same strength just below (left to itself, Detect
    # Band gives such a second band a row of its own, and then nothing is said).
    rows, light = _boxes(_synthetic_blot(CENTRES, AMPLITUDES))
    pixels = _synthetic_blot(CENTRES, AMPLITUDES, adjacent=((11.0, 0.9, 3.0),))
    marks = box_notes.second_bands(pixels, rows, light_on_dark=light)
    assert marks == [[True] * 6]


def test_second_band_with_a_box_of_its_own_is_not_marked() -> None:
    pixels = _synthetic_blot(CENTRES, AMPLITUDES, adjacent=((11.0, 0.9, 3.0),))
    rows, light = _boxes(pixels)
    assert len(rows) == 2
    assert not any(any(row) for row in box_notes.second_bands(pixels, rows, light_on_dark=light))


def test_faint_neighbour_band_is_not_called_a_second_band() -> None:
    rows, light = _boxes(_synthetic_blot(CENTRES, AMPLITUDES))
    pixels = _synthetic_blot(CENTRES, AMPLITUDES, adjacent=((11.0, 0.2, 3.0),))
    assert not any(any(row) for row in box_notes.second_bands(pixels, rows, light_on_dark=light))


def _measurement(net: float, **extra) -> dict:
    values = {
        "IntDen": net + 100.0, "Net IntDen": net, "Mean": 10.0, "Area": 100.0,
        "Background": 1.0, "saturated": False,
    }
    values.update(extra)
    return values


def test_session_lists_the_new_notices_and_the_sentences_name_the_place() -> None:
    session = QuantSession()
    session.set_image_rows(
        1, "blot.tif",
        [[_measurement(100.0, second_band=False), _measurement(200.0, second_band=True),
          _measurement(300.0, **{"Net low": 180.0, "Net high": 420.0})]],
        unboxed=[{"row": 1, "side": "right"}],
    )
    warnings = session.warnings()
    codes = [code for code, _details in warnings]
    assert "second_band" in codes
    assert "wide_range" in codes
    assert "unboxed_band" in codes

    english = notice_lines(warnings, LANG_EN)
    assert any("Two bands" in line and "#2" in line for line in english)
    assert any("right of the boxes" in line and "may be without a box" in line for line in english)
    # A file name stands in quotation marks, so it is told from the sentence.
    assert all("\u201cblot.tif\u201d row 1" in line for line in english)
    assert any("20%" in line and "#3" in line for line in english)
    chinese = notice_lines(warnings, LANG_ZH_CN)
    assert len(chinese) == len(english)
    assert all(a != b for a, b in zip(english, chinese))

    records = session.records()
    assert [record["Second band"] for record in records] == ["no", "yes", ""]


def test_a_notice_is_listed_once_in_the_plain_list() -> None:
    session = QuantSession()
    session.set_image_rows(1, "blot.tif", [[_measurement(100.0), _measurement(200.0)]])
    assert notice_lines(session.warnings(), LANG_EN) == []


def test_the_panel_names_a_notice_in_a_few_words_and_a_run_of_boxes_by_its_ends() -> None:
    from core.notice_text import band_ranges

    assert band_ranges("#1, #2, #3, #4, #6, #7") == "#1–#4, #6, #7"
    assert band_ranges("#2") == "#2"
    session = QuantSession()
    session.set_image_rows(1, "blot.tif", [[
        _measurement(100.0 + n, band=f"#{n}", second_band=True, **{"Joined bands": True})
        for n in range(1, 10)
    ]])
    warnings = session.warnings()
    # Two close bands inside the box: not named again for a second band beside it.
    assert [code for code, _details in warnings if code in ("second_band", "joined_bands")] == [
        "joined_bands",
    ]
    brief = notice_lines(warnings, LANG_EN, short=True)
    whole = notice_lines(warnings, LANG_EN)
    assert len(brief) == len(whole)
    assert "One box holds two bands, measured together: “blot.tif” row 1 (#1–#9)" in brief
    assert any("its value is of both together" in line and "take in both wholly" in line for line in whole)
    assert all(len(a) < len(b) for a, b in zip(brief, whole))
    assert notice_lines(warnings, LANG_ZH_CN, short=True) != brief


def test_a_band_beside_boxes_of_unequal_width_is_still_reported() -> None:
    # Boxes that meet at the lowest point between two bands differ in width.
    # A first or last box wider than the lane spacing must not cover the
    # place beside it, where a band without a box is looked for.
    pixels = _synthetic_blot(CENTRES, AMPLITUDES, rows=(30, 62))
    rows, light = _boxes(pixels)

    def wider(row: list[tuple], at: int, by: float) -> list[tuple]:
        """The box at one end of a row made wider towards its neighbour, which gives way."""
        row = [tuple(box) for box in row]
        x, y, w, h = row[at]
        if at == 0:
            row[0] = (x, y, w + by, h)
            nx, ny, nw, nh = row[1]
            row[1] = (nx + by, ny, nw - by, nh)
        else:
            row[at] = (x - by, y, w + by, h)
            nx, ny, nw, nh = row[at - 1]
            row[at - 1] = (nx, ny, nw - by, nh)
        return row

    left_out = [rows[0][:-1], rows[1][1:]]
    uneven = [wider(left_out[0], -1, 4.0), wider(left_out[1], 0, 4.0)]
    notes = box_notes.unboxed_bands(pixels, uneven, light_on_dark=light)
    assert {"row": 1, "side": "right"} in notes
    assert {"row": 2, "side": "left"} in notes
    # And a fully boxed blot with such boxes gives no note.
    full = [wider(rows[0], 0, 4.0), wider(rows[1], -1, 4.0)]
    assert box_notes.unboxed_bands(pixels, full, light_on_dark=light) == []


def test_the_place_beside_a_row_does_not_reach_into_its_boxes() -> None:
    row = [(50.0, 10.0, 34.0, 8.0), (84.0, 10.0, 26.0, 8.0), (110.0, 10.0, 36.0, 8.0)]
    places = dict(box_notes._places_without_a_box(row, 400.0))
    assert places["left"][0] + places["left"][2] <= row[0][0]
    assert places["right"][0] >= row[-1][0] + row[-1][2]
    # Boxes of one width: the places are one lane spacing further, as wide as a box.
    even = [(50.0, 10.0, 30.0, 8.0), (80.0, 10.0, 30.0, 8.0), (110.0, 10.0, 30.0, 8.0)]
    places = dict(box_notes._places_without_a_box(even, 400.0))
    assert places["left"] == (20.0, 10.0, 30.0, 8.0)
    assert places["right"] == (140.0, 10.0, 30.0, 8.0)
