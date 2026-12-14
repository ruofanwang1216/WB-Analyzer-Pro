"""The notices in the window: the list under Band rows, the chart note, the export, the strips."""
from __future__ import annotations

from unittest.mock import patch

from core.notice_text import notice_lines
from test_quantify_flow import AMPLITUDES, CENTRES, FlowCase
from utils.i18n import LANG_EN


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

    def test_the_boxes_say_what_the_teal_lines_are(self) -> None:
        window = self._open(self._two_row_blot())
        items = window.canvas._ordered_auto_band_items_row_major()
        self.assertEqual(len(items), 12)
        for item in items:
            self.assertIn("two ends of the baseline", item.toolTip())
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
