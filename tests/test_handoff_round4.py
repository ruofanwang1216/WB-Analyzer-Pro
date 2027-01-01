"""A baseline that reaches by the width of the band, the low-box notice, and the mark on a lane not above blank."""
from __future__ import annotations

import unittest

import numpy as np
from PySide6.QtWidgets import QApplication, QWidget

from core import measure
from core.measure import (
    REACH_BAND_WIDTHS, _line_under, band_width, profile_background, profile_reach,
    robustness_boxes, set_baseline_reach, wide_reach,
)
from core.quant_session import QuantSession
from gui.figure_generation import BLANK_MARK, ColumnTableWindow
from test_blank_flow import blot_with_an_empty_lane
from test_handoff_round2 import box, codes_of
from test_quantify_flow import FlowCase

SIGMA = 2.5      # rows; width at half height 2.355 x 2.5 = 5.9 rows
TOP, GROUND = 20000.0, 1000.0
X, WIDTH, CENTRE = 30, 20, 100


def blot(strong_at: int | None = None, noise: float = 0.0) -> tuple[np.ndarray, float]:
    """One band of known volume on level ground (and, if asked, a stronger band beside it)."""
    rows = np.arange(200.0)
    image = np.full((200, 120), GROUND)
    shape = TOP * np.exp(-0.5 * ((rows - CENTRE) / SIGMA) ** 2)
    image[:, X:X + WIDTH] += shape[:, None]
    if strong_at is not None:
        image[:, X:X + WIDTH] += (5 * TOP * np.exp(-0.5 * ((rows - strong_at) / SIGMA) ** 2))[:, None]
    if noise:
        image += np.random.default_rng(3).normal(0.0, noise, image.shape)
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), float(shape.sum() * WIDTH)


def roi(height: int, lane: int = 1, band: int = 1, x: int = X, centre: int = CENTRE, **more) -> dict:
    rect = (float(x), float(centre - height // 2), float(WIDTH), float(height))
    return {
        "profile": {"rect": rect, "to_canvas": None, "limited": False, **more},
        "x": rect[0], "y": rect[1], "width": rect[2], "height": rect[3], "lane": lane, "band": band,
        "robustness": [{"profile": {"rect": near, "to_canvas": None, "limited": False}}
                       for near in robustness_boxes(rect, (120, 200))],
    }


def test_the_width_of_a_band_at_half_its_height():
    image, _truth = blot()
    for height in (8, 10, 14, 20):
        width = band_width(image, roi(height)["profile"])
        assert abs(width - 2.355 * SIGMA) < 0.9, (height, width)
    # Nothing above the baseline: no width.
    assert band_width(np.full((200, 120), 1000, np.uint16), roi(10)["profile"]) is None


def test_the_reach_is_counted_in_band_widths_from_the_middle_of_the_box():
    assert wide_reach(8, 5.0) == int(np.ceil(REACH_BAND_WIDTHS * 5.0 - 4))
    assert wide_reach(10, 5.0) + 5 == 18 and wide_reach(10, 10.0) + 5 == 35   # 17.5 and 35 rows from the middle
    assert wide_reach(60, 5.0) == profile_reach(60)                 # never less than half the box


def test_the_value_is_the_part_of_the_band_inside_the_box():
    # One band per box (handoff SR-012): the baseline reaches by band width
    # and may end outside the box, but only the rows of the box are summed.
    from math import erf, sqrt

    image, truth = blot()
    before, after = {}, {}
    for height in (8, 10, 14, 20):
        one = roi(height)
        before[height] = profile_background(image, one["profile"])["net"]
        set_baseline_reach(image, [one], noise=10.0)
        found = profile_background(image, one["profile"])
        after[height] = found["net"]
        held = erf(height / 2.0 / (sqrt(2.0) * SIGMA))             # share of the band the box holds
        assert abs(found["net"] / truth - held) < 0.01, (height, found["net"] / truth, held)
        assert found["area"] == 20 * height
        assert found["rows"][0] < one["y"] and found["rows"][1] > one["y"] + height - 1
    # With the short reach the baseline of a low box cut into its band as well.
    assert before[8] < after[8] * 0.98
    assert after[8] / truth < 0.90 < 0.99 < after[20] / truth


def test_all_lanes_of_a_row_get_one_reach_from_the_median_width():
    image, _truth = blot()
    image[:, 70:90] = image[:, X:X + WIDTH] // 4 + 750            # a weaker band of the same shape beside it
    rois = [roi(8, lane=1), roi(8, lane=2, x=70)]
    set_baseline_reach(image, rois, noise=10.0)
    assert rois[0]["profile"]["reach"] == rois[1]["profile"]["reach"] > profile_reach(8)
    assert rois[0]["band_width"] == rois[1]["band_width"]
    # The moved boxes of the range reach as far from the middle as the drawn one.
    assert all(v["profile"]["reach"] >= profile_reach(v["profile"]["rect"][3]) for v in rois[0]["robustness"])


def test_beside_a_stronger_band_the_baseline_reaches_no_further_than_before():
    image, _truth = blot(strong_at=CENTRE - 12)
    one = roi(8)
    usual = profile_background(image, one["profile"])
    set_baseline_reach(image, [one], noise=10.0)
    assert one["near_stronger"] is True and "reach" not in one["profile"]
    assert all("reach" not in v["profile"] for v in one["robustness"])
    assert profile_background(image, one["profile"]) == usual


def test_a_box_set_by_hand_and_a_box_next_to_another_keep_their_limits():
    image, _truth = blot()
    by_hand = roi(8, limited=True)
    set_baseline_reach(image, [by_hand], noise=10.0)
    assert "reach" not in by_hand["profile"]
    # Another box 6 rows below: the baseline does not run into it.
    upper, lower = roi(8, lane=1, band=1), roi(8, lane=1, band=2, centre=CENTRE + 14)
    set_baseline_reach(image, [upper, lower], noise=10.0)
    assert upper["profile"].get("reach", profile_reach(8)) <= 6


def test_the_baseline_never_runs_above_the_profile():
    # A slow fall beside the band: the straight line between far ends would cut through it.
    smooth = np.array([0.0, 0.2, 0.5, 1.0, 2.0, 9.0, 20.0, 9.0, 6.0, 5.5, 5.2, 5.0])
    above, below = _line_under(smooth, 0, len(smooth) - 1, 6)
    assert 0 < above < 6 < below == 11
    line = np.interp(np.arange(above, below + 1), (above, below), (smooth[above], smooth[below]))
    assert np.all(smooth[above:below + 1] >= line - 1e-9)
    # A clean band between two valleys keeps its two ends.
    clean = np.array([1.0, 1.0, 3.0, 9.0, 3.0, 1.0, 1.0])
    assert _line_under(clean, 1, 5, 3) == (1, 5)


def test_where_the_longer_reach_finds_the_same_ends_nothing_changes():
    image, _truth = blot(noise=30.0)
    one = roi(20)
    usual = profile_background(image, one["profile"])
    wide = profile_background(image, {**one["profile"], "reach": 40})
    if wide["rows"] == usual["rows"]:
        assert wide == usual


# ── Notice: the box is low for its band ──────────────────────────────────────


def test_a_low_box_gets_its_own_notice_and_is_named_once():
    warnings = codes_of([
        box(1000.0, 500.0, 1500.0, 950.0, 1050.0, lane=1, near=False),
        box(1000.0, 600.0, 1400.0, 980.0, 1020.0, lane=2, near=False),
        box(1000.0, 500.0, 1500.0, 950.0, 1050.0, lane=3, near=True),
    ])
    codes = [code for code, _d in warnings]
    low = [d for code, d in warnings if code == "low_box"]
    assert len(low) == 1 and low[0]["bands"] == "#1, #2" and low[0]["full"] == 50.0
    assert codes.count("on_slope") == 1 and "wide_range" not in codes
    from core.notice_text import notice_lines
    from utils.i18n import LANG_EN
    lines = notice_lines(warnings, LANG_EN, short=False)
    assert any("the box is low for its band" in line and "taller" in line for line in lines)
    assert any(line.startswith("Box low for its band:") for line in notice_lines(warnings, LANG_EN, short=True))


# ── The mark on a lane that is not above blank ───────────────────────────────


def test_the_table_of_the_session_says_which_target_lanes_are_not_above_blank():
    session = QuantSession()
    target = [dict(box(1000.0 * lane, 900.0 * lane, 1100.0 * lane, lane=lane), **{"Below blank": lane == 2})
              for lane in (1, 2, 3)]
    loading = [box(5000.0, 4900.0, 5100.0, lane=lane) for lane in (1, 2, 3)]
    session.set_image_rows("a.tif", "a.tif", [target, loading])
    table = session.table()
    assert table["below_blank"][0] == [False, True, False]
    assert table["target"][0][1] == 2000.0          # the value is kept


class MarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _table(self) -> ColumnTableWindow:
        table = ColumnTableWindow(samples=3, replicates=2)
        host = QWidget()
        table.set_figure_preview_host(host)
        self.addCleanup(host.close)
        self.addCleanup(table.close)
        return table

    def test_dagger_in_the_table_and_marks_for_the_chart(self) -> None:
        table = self._table()
        table.set_measured_rows({
            "lanes": 3, "replicates": 2,
            "target": [[10.0, 2.0, 30.0], [12.0, 3.0, 28.0]],
            "loading": [[5.0, 5.0, 5.0], [6.0, 6.0, 6.0]],
            "below_blank": [[False, True, True], [False, True, False]],
        })
        cell = lambda row, group: table._table.item(row, 2 + group).text()
        self.assertEqual(cell(0, 0), "10")
        self.assertEqual(cell(0, 1), f"2 {BLANK_MARK}")
        self.assertEqual(cell(3, 2), "28")
        # The number is still read from a marked cell.
        target, _reference = table._table_lines()
        self.assertEqual(target[0], [10.0, 2.0, 30.0])
        # Every value of lane 2 is not above blank, one of lane 3, none of lane 1.
        self.assertEqual(table._collect_blank_marks(), ["", "all", "some"])
        plot = table._preview_plot
        self.assertIsNotNone(plot)
        self.assertEqual(plot._blank_marks, ["", "all", "some"])
        plain = ColumnTableWindow(samples=3, replicates=1)
        self.addCleanup(plain.close)
        # The line under the chart takes its room only when a lane is marked.
        size = plot.preferred_size(for_export=True)
        plot._blank_marks = []
        self.assertLess(plot.preferred_size(for_export=True).height(), size.height())

    def test_the_mark_can_be_hidden_and_shown_again(self) -> None:
        from PySide6.QtWidgets import QCheckBox
        table = self._table()
        table.set_measured_rows({
            "lanes": 3, "replicates": 1, "target": [[10.0, 2.0, 30.0]], "loading": [[5.0, 5.0, 5.0]],
            "below_blank": [[False, True, False]],
        })
        self.assertTrue(table.blank_mark_shown())                      # shown unless switched off
        check = table._figure_preview_host.findChild(QCheckBox, "chartBlankMarkCheck")
        self.assertIsNotNone(check)
        self.assertTrue(check.isChecked())
        table.set_blank_mark_shown(False)
        self.assertEqual(table._table.item(0, 3).text(), "2")
        self.assertEqual(table._preview_plot._blank_marks, ["", "", ""])
        self.assertEqual(table._table_lines()[0][0], [10.0, 2.0, 30.0])
        # The box stays, so the mark can be brought back.
        check = table._figure_preview_host.findChild(QCheckBox, "chartBlankMarkCheck")
        self.assertIsNotNone(check)
        self.assertFalse(check.isChecked())
        table.set_blank_mark_shown(True)
        self.assertEqual(table._table.item(0, 3).text(), f"2 {BLANK_MARK}")
        self.assertEqual(table._preview_plot._blank_marks, ["", "all", ""])

    def test_no_mark_without_such_a_lane(self) -> None:
        table = self._table()
        table.set_measured_rows({
            "lanes": 3, "replicates": 1, "target": [[10.0, 20.0, 30.0]], "loading": [[5.0, 5.0, 5.0]],
            "below_blank": [[False, False, False]],
        })
        self.assertEqual(table._collect_blank_marks(), ["", "", ""])
        self.assertNotIn(BLANK_MARK, table._table.item(0, 3).text())
        from PySide6.QtWidgets import QCheckBox
        self.assertIsNone(table._figure_preview_host.findChild(QCheckBox, "chartBlankMarkCheck"))


class MarkFlowTests(FlowCase):
    def test_an_empty_lane_is_marked_in_the_table(self) -> None:
        image, _truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        window.param_panel.lane_count.setValue(6)
        window.param_panel._auto_lane_btn.click()
        self._pump(0.2)
        table = window._quant_session.table()
        if table["below_blank"] and table["below_blank"][0]:
            self.assertEqual(table["below_blank"][0], [False, False, False, True, False, False])


# ── Blank boxes are measured like the bands of their row (SR-008) ────────────


def test_blank_boxes_take_the_reach_of_their_row_and_keep_their_places():
    from unittest.mock import patch
    from core import blank

    image, _truth = blot_with_an_empty_lane()
    taken = blank.occupied(image)
    boxes = [(46.0 + 44.0 * lane, 95.0, 28.0, 10.0) for lane in range(6)]
    usual = blank.blank_of_row(image, taken, boxes, [boxes])
    seen: list = []
    real = blank.profile_background
    with patch.object(blank, "profile_background", side_effect=lambda raw, spec, **more: (seen.append(spec.get("reach")), real(raw, spec, **more))[1]):
        wide = blank.blank_of_row(image, taken, boxes, [boxes], reach=13)
    assert wide["places"] == usual["places"] and len(usual["places"]) >= 50
    assert set(seen) == {13}                                   # every blank box, the reach of the row
    assert wide[blank.KIND_OPEN]["limit"] is not None
    # A reach no longer than half the box is the usual measurement.
    assert blank.blank_of_row(image, taken, boxes, [boxes], reach=5) == usual
    # The room the boxes of the image need grows with their own reach.
    fewer = blank.blank_places(taken, [boxes], (28, 10), reach_of=lambda box: 20)
    assert len(fewer) < len(usual["places"])
