from __future__ import annotations

import unittest
from unittest.mock import patch

from PySide6.QtCore import QPoint
from PySide6.QtGui import QColor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from gui.main_window import MainWindow, _ImagePanelWidget


class ImagePanelControlTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    @staticmethod
    def _red_pixels(widget) -> str:
        """Where the widget is drawn in red: "" when nowhere, else what and where."""
        image = widget.grab().toImage()
        found = []
        for y in range(image.height()):
            for x in range(image.width()):
                color = QColor(image.pixel(x, y))
                # Red as the app draws it (#C0504A).  Where the system
                # smooths letters per colour channel, grey text has orange
                # edges (red about 1.35 times green): those are not counted.
                if (
                    color.red() > 150
                    and color.red() > color.green() * 1.6
                    and color.red() > color.blue() * 1.6
                ):
                    found.append((x, y, color.name()))
        if not found:
            return ""
        xs = [x for x, _y, _c in found]
        ys = [y for _x, y, _c in found]
        child = widget.childAt(QPoint(xs[len(xs) // 2], ys[len(ys) // 2]))
        what = "no child" if child is None else (
            f"{type(child).__name__} {child.objectName()!r} "
            f"text={getattr(child, 'text', lambda: '')()!r} "
            f"underMouse={child.underMouse()} focus={child.hasFocus()}"
        )
        return (
            f"{len(found)} red pixels in x {min(xs)}-{max(xs)}, y {min(ys)}-{max(ys)} "
            f"of {image.width()}x{image.height()}, colours {sorted({c for _x, _y, c in found})[:6]}, on {what}"
        )

    def _make_window(self) -> MainWindow:
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch("gui.main_window.AppPersistence.read_config", return_value={"ui": {}}),
        ):
            return MainWindow()

    def test_selected_panel_is_framed_and_shows_no_tick(self) -> None:
        panel = _ImagePanelWidget()
        try:
            panel.resize(420, 260)
            panel.show()
            # The pointer rests where an earlier test left it; over the remove
            # button it would turn that button red.
            QTest.mouseMove(panel, QPoint(panel.width() // 2, panel.height() // 2))
            self._app.processEvents()

            # The tick box is gone from view; the frame carries the state.
            self.assertTrue(panel.select_checkbox.isHidden())
            self.assertFalse(panel.is_shown_selected())
            self.assertEqual(self._red_pixels(panel), "")

            panel.select_checkbox.setChecked(True)
            self._app.processEvents()
            self.assertTrue(panel.is_shown_selected())
            framed = panel.grab().toImage()
            edge = framed.pixelColor(framed.width() // 2, 1)
            self.assertGreater(edge.green(), edge.red() + 40)
            self.assertEqual(self._red_pixels(panel), "")

            # Also when the window sets it with signals blocked.
            panel.select_checkbox.blockSignals(True)
            panel.select_checkbox.setChecked(False)
            panel.select_checkbox.blockSignals(False)
            self.assertFalse(panel.is_shown_selected())
        finally:
            panel.close()

    def test_clicking_a_panel_selects_it_and_moves_the_frame(self) -> None:
        window = self._make_window()
        try:
            window._slot_states[0]["path"] = "first.tif"
            window._slot_states[0]["selected"] = True
            window._slot_states[1]["path"] = "second.tif"
            window._refresh_image_panel_layout()
            first, second = window._image_panels[0], window._image_panels[1]
            self.assertTrue(first.is_shown_selected())
            self.assertFalse(second.is_shown_selected())

            second.canvas.panel_interacted.emit()

            self.assertEqual(window._active_slot_index, 1)
            self.assertTrue(second.is_shown_selected())
            self.assertFalse(first.is_shown_selected())
        finally:
            window.close()

    def test_file_name_moves_to_its_own_line_in_a_narrow_panel(self) -> None:
        panel = _ImagePanelWidget()
        try:
            panel.set_filename("04_MEK_vinculin_two_strips.tif")
            for width, two_lines in ((290, True), (900, False)):
                panel.resize(width, 320)
                panel.show()
                self._app.processEvents()
                # Every control stays inside the panel.
                for widget in (panel.remove_btn, panel.fit_btn):
                    right = widget.mapTo(panel, widget.rect().topRight()).x()
                    self.assertLessEqual(right, panel.width(), (width, widget.objectName()))
                self.assertEqual(panel.name_on_own_line(), two_lines, width)
            # Back to narrow and wide again: the layout switches both ways.
            panel.resize(290, 320)
            self._app.processEvents()
            self.assertTrue(panel.name_on_own_line())
            panel.resize(900, 320)
            self._app.processEvents()
            self.assertFalse(panel.name_on_own_line())
            self.assertEqual(panel.filename_label.shown_text(), "04_MEK_vinculin_two_strips.tif")
        finally:
            panel.close()

    def test_long_file_name_is_shortened_in_the_middle_not_cut_off(self) -> None:
        panel = _ImagePanelWidget()
        try:
            panel.resize(360, 240)
            panel.show()
            name = "2026-11-14_HeLa_MEK_vinculin_replicate_3_long_exposure.tif"
            panel.set_filename(name)
            self._app.processEvents()

            label = panel.filename_label
            # The full name is kept for code and for the tooltip.
            self.assertEqual(label.text(), name)
            self.assertEqual(label.toolTip(), name)
            shown = label.shown_text()
            self.assertIn("…", shown)
            self.assertTrue(shown.startswith("2026"))
            self.assertTrue(shown.endswith(".tif"))
            self.assertLessEqual(
                label.fontMetrics().horizontalAdvance(shown), label.width()
            )

            panel.set_filename("short.tif")
            self._app.processEvents()
            self.assertEqual(label.shown_text(), "short.tif")
        finally:
            panel.close()

    def test_fit_button_refits_the_image_and_activates_its_panel(self) -> None:
        window = self._make_window()
        try:
            window._slot_states[0]["path"] = "first.tif"
            window._slot_states[0]["selected"] = True
            window._slot_states[1]["path"] = "second.tif"
            window._refresh_image_panel_layout()
            second_panel = window._image_panels[1]
            self.assertEqual(second_panel.fit_btn.text(), "Fit")

            with patch.object(second_panel.canvas, "reset_zoom") as reset_zoom:
                second_panel.fit_btn.click()

            reset_zoom.assert_called_once_with()
            self.assertEqual(window._active_slot_index, 1)
            self.assertTrue(second_panel.is_shown_selected())

            # An empty panel ignores the button.
            with patch.object(window._image_panels[2].canvas, "reset_zoom") as unused:
                window._on_panel_fit_requested(2)
            unused.assert_not_called()

            window._set_language("zh_CN", persist=False)
            self.assertEqual(second_panel.fit_btn.text(), "适应")
        finally:
            window.close()

    def test_each_panel_has_working_zoom_buttons_that_activate_its_image(self) -> None:
        window = self._make_window()
        try:
            window._slot_states[0]["path"] = "first.tif"
            window._slot_states[0]["selected"] = True
            window._slot_states[1]["path"] = "second.tif"
            window._refresh_image_panel_layout()

            second_panel = window._image_panels[1]
            self.assertFalse(second_panel.zoom_in_btn.icon().isNull())
            self.assertFalse(second_panel.zoom_out_btn.icon().isNull())
            self.assertTrue(second_panel.zoom_in_btn.isEnabled())
            self.assertEqual(window._active_slot_index, 0)

            scale_before = second_panel.canvas.transform().m11()
            second_panel.zoom_in_btn.click()

            self.assertEqual(window._active_slot_index, 1)
            self.assertTrue(second_panel.select_checkbox.isChecked())
            self.assertFalse(window._image_panels[0].select_checkbox.isChecked())
            self.assertAlmostEqual(
                second_panel.canvas.transform().m11(),
                scale_before * 1.2,
            )

            second_panel.zoom_out_btn.click()
            self.assertAlmostEqual(second_panel.canvas.transform().m11(), scale_before)
        finally:
            window.close()


if __name__ == "__main__":
    unittest.main()
