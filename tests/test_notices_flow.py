"""The notices in the window: the list under Band rows, the chart note, the export, the strips."""
from __future__ import annotations

from unittest.mock import patch

import numpy as np

import inspect
import re
import unittest

from core.notice_text import GOOD_TO_KNOW, TO_DECIDE, notice_lines, to_decide
from core.quant_session import QuantSession
from test_quantify_flow import AMPLITUDES, CENTRES, FlowCase
from utils.i18n import LANG_EN


class WhatTheListShowsTests(unittest.TestCase):
    """The list under Band rows names what is left to decide; the export names everything."""

    def test_every_notice_is_either_listed_or_written_to_the_export_only(self) -> None:
        # A new kind of notice must be put in one of the two sets.
        source = inspect.getsource(QuantSession.warnings)
        codes = set(re.findall(r'\(\s*"([a-z_]+)",\s*(?:\{|dict\(|missing)', source))
        self.assertGreaterEqual(len(codes), 16, codes)
        self.assertEqual(codes, TO_DECIDE | GOOD_TO_KNOW)
        self.assertFalse(TO_DECIDE & GOOD_TO_KNOW)

    def test_what_is_good_to_know_is_left_out_of_the_list(self) -> None:
        place = {"image": "blot.tif", "row": 1}
        warnings = [
            ("saturated", {**place, "lanes": "1\u20133"}),
            ("no_band", {**place, "bands": "#1, #2"}),
            ("second_band", {**place, "bands": "#3"}),
            ("separate_images", {"replicate": 1}),
            ("joined_bands", {**place, "bands": "#4"}),
        ]
        self.assertEqual([code for code, _details in to_decide(warnings)], ["second_band", "joined_bands"])
        # The export writes them all.
        self.assertEqual(len(notice_lines(warnings, LANG_EN)), 5)

    def test_two_bands_at_one_box_are_listed(self) -> None:
        for code in ("second_band", "joined_bands", "unboxed_band", "wide_band",
                     "no_ratio", "lane_mismatch", "no_partner"):
            self.assertIn(code, TO_DECIDE)
        for code in ("saturated", "no_band", "separate_images", "below_blank", "blank_caution",
                     "cut_band", "low_box", "wide_range", "on_slope"):
            self.assertIn(code, GOOD_TO_KNOW)


class NoticesFlowTests(FlowCase):
    def _detect_with_lanes(self, window, lanes: int) -> None:
        window.param_panel.lane_count.setValue(lanes)
        window.param_panel._auto_lane_btn.click()
        self._pump(0.1)

    def test_clean_blot_shows_no_notice_and_no_chart_note(self) -> None:
        window = self._open(self._two_row_blot())
        panel = window.results_panel
        self.assertEqual(panel.notice_lines(), [])
        self.assertTrue(panel._notice_header.isHidden())
        self.assertTrue(panel._warning_label.isHidden())

    def test_typed_lane_count_is_taken_at_its_word(self) -> None:
        # Six lanes on the blot, Lanes set to 5: five boxes with five bands
        # is what was asked for, and the sixth lane is not remarked on.
        window = self._open(self._one_row_blot(), detect=False)
        self._detect_with_lanes(window, 5)
        self.assertEqual([len(row.measurements) for row in self._rows(window)], [5])
        codes = [code for code, _ in window._quant_session.warnings()]
        self.assertNotIn("unboxed_band", codes)
        self.assertTrue(window.results_panel._notice_header.isHidden())

    def test_band_missed_by_the_apps_own_count_is_named_with_its_file(self) -> None:
        from core import box_notes

        window = self._open(self._one_row_blot())
        panel = window.results_panel
        self.assertEqual(panel.notice_lines(), [])
        # As if the app's own count had missed a lane on the right.
        with patch.object(
            box_notes, "unboxed_bands", return_value=[{"row": 1, "side": "right"}],
        ):
            window._quant_measure_slot(window._loaded_slot_indices()[0])
            self._pump(0.05)
        lines = panel.notice_lines()
        self.assertEqual(len(lines), 1)
        self.assertIn("\u201cblot1.tif\u201d row 1 (right of the boxes)", lines[0])
        self.assertFalse(panel._notice_header.isHidden())
        self.assertIn("1 notice", panel._notice_header.text())
        shown = panel._warning_label.text()
        self.assertTrue(shown.startswith("1. "))
        self.assertIn("\u201c<i><u>blot1.tif</u></i>\u201d", shown)

        # Folding the list hides the lines and keeps the count.
        panel._notice_header.click()
        self.assertTrue(panel._warning_label.isHidden())
        self.assertFalse(panel._notice_header.isHidden())
        panel._notice_header.click()
        self.assertFalse(panel._warning_label.isHidden())

        sheets = window._quant_export_sheets()
        self.assertIn("Notices", sheets)
        self.assertEqual(
            list(sheets["Notices"]["Notice"]),
            notice_lines(window._quant_session.warnings(), LANG_EN),
        )

    def test_what_is_good_to_know_goes_to_the_export_and_not_to_the_list(self) -> None:
        # Saturated pixels: red on the image, counted on the line of the
        # row, written to the export; nothing for the user to decide.
        image = self._two_row_blot()
        image[28:32, 150:170] = 65535
        window = self._open(image)
        panel = window.results_panel
        self.assertIn("saturated", [code for code, _details in window._quant_session.warnings()])
        self.assertEqual(panel.notice_lines(), [])
        self.assertTrue(panel._notice_header.isHidden())
        self.assertTrue(panel._warning_label.isHidden())
        # The chart says nothing of a list that is empty.
        table = window._embedded_column_table
        if table is not None:
            self.assertEqual(getattr(table, "_chart_notice_count", 0), 0)
        sheets = window._quant_export_sheets()
        self.assertTrue(any("Saturated pixels" in line for line in sheets["Notices"]["Notice"]))
        method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
        self.assertIn("Everything that was noted", method["Notices"])
        self.assertIn("shows only what is left to decide", method["Notices"])

    def test_notices_never_change_a_number(self) -> None:
        full = self._open(self._one_row_blot())
        full_rows = [dict(m) for row in self._rows(full) for m in row.measurements]
        window = self._open(self._one_row_blot(), detect=False)
        self._detect_with_lanes(window, 6)
        rows = [dict(m) for row in self._rows(window) for m in row.measurements]
        self.assertEqual(
            [(m["IntDen"], m["Net IntDen"], m["Background"]) for m in rows],
            [(m["IntDen"], m["Net IntDen"], m["Background"]) for m in full_rows],
        )

    def test_background_strips_can_be_hidden_and_shown_again(self) -> None:
        window = self._open(self._two_row_blot())
        check = window.param_panel._bg_strips_check
        legend = window.param_panel._strip_legend
        self.assertTrue(check.isChecked())
        # The two lines of a box are drawn where the box is selected.
        self.assertEqual(len(window.canvas._auto_bg_strip_items), 0)
        for item in window.canvas._ordered_auto_band_items_row_major():
            item.setSelected(True)
        self.assertEqual(len(window.canvas._auto_bg_strip_items), 24)
        # The lane profile is the default: the legend and the tooltip say what the teal lines are.
        self.assertIn("Ends of the baseline", legend.text())
        self.assertIn("Only what stands above the baseline inside the box is counted", check.toolTip())
        window.param_panel.set_background_method("strips")
        self.assertIn("Local background", legend.text())
        window.param_panel.set_background_method("profile")
        window.resize(1700, 850)
        self._pump(0.05)
        self.assertFalse(legend.isHidden())
        before = [dict(m) for row in self._rows(window) for m in row.measurements]

        check.click()
        self.assertEqual(len(window.canvas._auto_bg_strip_items), 0)
        self.assertTrue(legend.isHidden())
        after = [dict(m) for row in self._rows(window) for m in row.measurements]
        self.assertEqual(before, after)

        check.click()
        self.assertEqual(len(window.canvas._auto_bg_strip_items), 24)
        self.assertFalse(legend.isHidden())

    def test_clicking_a_box_shows_its_two_lines_and_its_lane_curve(self) -> None:
        window = self._open(self._two_row_blot())
        canvas = window.canvas
        card = canvas.lane_curve_inset()
        items = canvas._ordered_auto_band_items_row_major()
        # Nothing is clicked yet: no lines on the blot, no card.
        self.assertTrue(card.isHidden())
        self.assertEqual(len(canvas._auto_bg_strip_items), 0)

        items[2].setSelected(True)
        self.assertFalse(card.isHidden())
        self.assertEqual(card.title(), "Lane curve of #3")
        self.assertEqual(len(canvas._auto_bg_strip_items), 2)
        # The card shows what was measured: the baseline has the two ends in
        # the export, and what stands above it inside the box is the band intensity.
        curve = card.curve()
        measured = [m for row in self._rows(window) for m in row.measurements][2]
        self.assertEqual(list(curve["ends"]), measured["Baseline rows"])
        values = np.array(curve["values"], dtype=float)
        rows = curve["first_row"] + np.arange(len(values))
        baseline = np.interp(rows, curve["ends"], curve["line"])
        inside = (rows >= curve["box"][0]) & (rows <= curve["box"][1])
        self.assertAlmostEqual(
            float((values - baseline)[inside].sum() * measured["box_width"]) / measured["Net IntDen"],
            1.0, places=6,
        )
        low, high = card.counted_span()
        self.assertEqual((low, high), (curve["box"][0] - 0.5, curve["box"][1] + 0.5))
        # The baseline ends at the middle of its first and its last row; the
        # curve that is drawn is the one the ends were found on (smoothed over
        # three rows).  Both ends are valleys: each lies at the height of the
        # membrane beside it, the mean of the curve over the rows beyond the
        # valley: close to the low of the curve itself, and not on it.
        self.assertEqual(card.end_marks(), (float(curve["ends"][0]), float(curve["ends"][1])))
        self.assertEqual(measured["Background from"], "lane profile: valley above, valley below")
        smooth = np.array(curve["smooth"], dtype=float)
        height = float(smooth.max() - min(curve["line"]))
        off = [
            level - float(smooth[end - curve["first_row"]])
            for end, level in zip(curve["ends"], curve["line"])
        ]
        self.assertLess(max(abs(one) for one in off), 0.02 * height)
        self.assertGreater(max(abs(one) for one in off), 0.0)
        # The two lines on the blot are at the outer edge of those two rows.
        lines = sorted(item.line().y1() for item in canvas._auto_bg_strip_items)
        self.assertEqual(lines, [curve["ends"][0], curve["ends"][1] + 1.0])
        # The card keeps clear of the box it belongs to.
        box = canvas.mapFromScene(items[2].scene_rect()).boundingRect()
        self.assertFalse(card.geometry().intersects(box))

        # Two boxes selected: their lines, and no card.  None selected: nothing.
        items[3].setSelected(True)
        self.assertTrue(card.isHidden())
        self.assertEqual(len(canvas._auto_bg_strip_items), 4)
        canvas.scene().clearSelection()
        self.assertTrue(card.isHidden())
        self.assertEqual(len(canvas._auto_bg_strip_items), 0)

        # The switch above the image hides both; the strips have no curve.
        items[2].setSelected(True)
        window.param_panel._bg_strips_check.click()
        self.assertTrue(card.isHidden())
        self.assertEqual(len(canvas._auto_bg_strip_items), 0)
        window.param_panel._bg_strips_check.click()
        self.assertFalse(card.isHidden())
        window._set_background_method("strips")
        self._pump(0.05)
        self.assertTrue(card.isHidden())

    def test_the_lane_curve_card_is_scaled_to_the_band_not_to_what_lies_beside_it(self) -> None:
        from gui.lane_curve_inset import LaneCurveInset

        card = LaneCurveInset(None, line_rgb=(46, 184, 178))
        # A faint band (200 high) at the foot of a strong one (rows 100 to 103).
        values = [9000.0, 6000.0, 3000.0, 1500.0, 1000.0, 1100.0, 1200.0, 1100.0, 1000.0, 990.0, 980.0]
        curve = {
            "first_row": 100, "values": values, "box": (104, 108), "ends": (104, 108),
            "line": (1000.0, 1000.0),
        }
        card.set_curve(curve, "Lane curve of #1")
        low, high = card.value_range()
        # The band takes most of the height of the card ...
        self.assertGreater(200.0 / (high - low), 0.5)
        self.assertLess(low, 980.0)
        # ... and the strong band beside it runs off the card.
        self.assertLess(high, 1500.0)
        # A box that ends where counting ends: its edges are on the two marks.
        self.assertEqual(card.end_marks(), card.counted_span())
        self.assertEqual(card.end_marks(), (103.5, 108.5))
        # With nothing higher beside the band the whole curve is shown, as before.
        alone = dict(curve, first_row=104, values=values[4:])
        card.set_curve(alone, "Lane curve of #1")
        low, high = card.value_range()
        self.assertLess(low, 980.0)
        self.assertGreater(high, 1200.0)
        self.assertLess(high, 1200.0 + 0.1 * 220.0)
        card.grab()     # drawing it does not fail
        card.set_curve(None)
        self.assertIsNone(card.value_range())
        self.assertIsNone(card.end_marks())
        self.assertIsNone(card.box_marks())

    def test_the_lane_curve_card_ends_the_baseline_on_the_curve(self) -> None:
        from gui.lane_curve_inset import LaneCurveInset

        card = LaneCurveInset(None, line_rgb=(46, 184, 178))
        self.addCleanup(card.deleteLater)
        values = [1500.0, 1100.0, 1000.0, 1300.0, 1900.0, 1400.0, 1050.0, 1040.0, 900.0, 700.0]
        smooth = [1400.0, 1175.0, 1100.0, 1375.0, 1625.0, 1437.5, 1135.0, 1007.5, 885.0, 750.0]
        curve = {
            "first_row": 100, "values": values, "smooth": smooth, "box": (102, 106),
            "ends": (102, 106), "line": (1100.0, 1135.0), "kinds": ("valley", "step"),
        }
        card.set_curve(curve, "Lane curve of #1")
        # A valley and a step lie on the curve, at the middle of their rows;
        # the box ends on those rows, so its edges are drawn on the two ends.
        self.assertEqual(card.end_marks(), (102.0, 106.0))
        self.assertEqual(card.box_marks(), (102.0, 106.0))
        self.assertEqual(card.counted_span(), (102.0, 106.0))
        # The curve that is drawn is the smoothed one: the card is scaled to it.
        low, high = card.value_range()
        self.assertLess(high, 1900.0)
        card.grab()
        # A foot lies on the curve as well.  An end at the edge of the box is
        # drawn out to the edge of its row, as the line on the image is.
        card.set_curve(dict(curve, kinds=("box edge", "foot")), "Lane curve of #1")
        self.assertEqual(card.end_marks(), (101.5, 106.0))
        self.assertEqual(card.box_marks(), (101.5, 106.0))
        # A box that reaches beyond the ends of its baseline keeps its own edges.
        card.set_curve(dict(curve, box=(101, 107)), "Lane curve of #1")
        self.assertEqual(card.box_marks(), (100.5, 107.5))
        self.assertEqual(card.counted_span(), (102.0, 106.0))
        card.grab()

    def test_the_lane_curve_card_takes_the_corner_that_covers_the_fewest_boxes(self) -> None:
        from PySide6.QtCore import QRectF

        from gui.lane_curve_inset import LaneCurveInset

        card = LaneCurveInset(None, line_rgb=(46, 184, 178))
        self.addCleanup(card.deleteLater)
        width, height = 900, 600
        right = width - card.WIDTH - card.MARGIN
        bottom = height - card.HEIGHT - card.MARGIN
        card.place_in(width, height)
        self.assertEqual((card.x(), card.y()), (right, bottom))
        # The selected box (the first) lies in the lower right corner: another corner is taken.
        card.place_in(width, height, [QRectF(right + 20, bottom + 20, 40, 12)])
        self.assertEqual((card.x(), card.y()), (card.MARGIN, bottom))
        # Other boxes in both lower corners, none above: the upper right corner.
        card.place_in(width, height, [
            QRectF(400, 300, 40, 12), QRectF(right + 20, bottom + 20, 40, 12), QRectF(40, bottom + 20, 40, 12),
        ])
        self.assertEqual((card.x(), card.y()), (right, card.MARGIN))
        # A curve that cannot be drawn hides the card.
        card.set_curve({"first_row": 0, "values": [None, None], "box": (0, 1), "ends": (0, 1), "line": (0.0, 0.0)})
        self.assertTrue(card.isHidden())

    def test_the_boxes_say_what_the_teal_lines_are(self) -> None:
        window = self._open(self._two_row_blot())
        items = window.canvas._ordered_auto_band_items_row_major()
        self.assertEqual(len(items), 12)
        for item in items:
            self.assertIn("Click the box to see its baseline", item.toolTip())
            self.assertIn("inside the box is counted", item.toolTip())
        window._set_background_method("strips")
        self._pump(0.05)
        for item in window.canvas._ordered_auto_band_items_row_major():
            self.assertEqual(item.toolTip(), "")

    def test_the_status_line_says_when_a_box_holds_two_bands(self) -> None:
        window = self._open(self._two_row_blot())
        window._status_bar.showMessage("Measured.")
        window._quant_say_two_bands()
        self.assertEqual(window._status_bar.currentMessage(), "Measured.")
        session = window._quant_session
        usual = session.warnings
        session.warnings = lambda: usual() + [("joined_bands", {"image": "a", "row": 1, "bands": "#1"})]
        try:
            window._quant_say_two_bands()
            window._quant_say_two_bands()
        finally:
            session.warnings = usual
        said = window._status_bar.currentMessage()
        self.assertTrue(said.startswith("Measured. A box holds two bands, measured together"))
        self.assertEqual(said.count("A box holds two bands"), 1)

    def test_legend_never_widens_the_image_side(self) -> None:
        from gui.param_panel import ParamPanel

        panel = ParamPanel()
        self.addCleanup(panel.close)
        panel.setMinimumWidth(0)       # the window lifts the panel's fixed width
        panel.setMaximumWidth(16777215)
        needed = panel.minimumSizeHint().width()
        legend = panel._strip_legend.sizeHint().width()
        panel._strips_holder.hide()
        self.assertEqual(panel.minimumSizeHint().width(), needed)
        panel._strips_holder.show()

        panel.resize(needed + legend + 60, panel.sizeHint().height())
        panel.show()
        self._pump(0.05)
        self.assertFalse(panel._strip_legend.isHidden())

        panel.resize(needed, panel.sizeHint().height())
        self._pump(0.05)
        self.assertTrue(panel._strip_legend.isHidden())
        self.assertFalse(panel._bg_strips_check.isHidden())
