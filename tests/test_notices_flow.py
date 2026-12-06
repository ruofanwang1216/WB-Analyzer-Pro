"""The notices in the window: the list under Band rows, the chart note, the export, the strips."""
from __future__ import annotations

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

    def test_lane_left_out_by_a_typed_lane_count_is_named(self) -> None:
        window = self._open(self._one_row_blot(), detect=False)
        self._detect_with_lanes(window, 5)
        panel = window.results_panel
        codes = [code for code, _ in window._quant_session.warnings()]
        self.assertIn("unboxed_band", codes)
        lines = panel.notice_lines()
        self.assertTrue(any("Lanes was set" in line for line in lines), lines)
        self.assertFalse(panel._notice_header.isHidden())
        self.assertIn(f"{len(lines)} notice", panel._notice_header.text())
        self.assertTrue(panel._warning_label.text().startswith("1. "))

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
        self.assertIn("Local background", legend.text())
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
