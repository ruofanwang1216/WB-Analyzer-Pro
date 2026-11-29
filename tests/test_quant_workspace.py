"""Quantify & Plot workspace: the data table, its chart and window-level behaviour."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
from PySide6.QtCore import QMimeData, QUrl
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget

from gui.figure_generation import ColumnTableWindow
from gui.main_window import MainWindow


def _cell(table: ColumnTableWindow, row: int, group: int) -> str:
    item = table._table.item(row, 2 + group)
    return item.text() if item is not None else ""


def _measured(target: list[list[float | None] | None], loading: list[list[float | None] | None]) -> dict:
    lanes = max((len(line) for line in target + loading if line), default=0)
    return {"lanes": lanes, "replicates": len(target), "target": target, "loading": loading}


class DataTableTests(unittest.TestCase):
    """The data table follows the measured band rows and redraws its chart."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _table(self, samples: int = 3, replicates: int = 1) -> ColumnTableWindow:
        table = ColumnTableWindow(samples=samples, replicates=replicates)
        host = QWidget()
        table.set_figure_preview_host(host)
        self.addCleanup(host.close)
        self.addCleanup(table.close)
        return table

    def test_table_takes_the_size_of_the_measured_rows(self) -> None:
        table = self._table()

        table.set_measured_rows(_measured(
            [[10, 20, 30, 40], [12, 18, 33, 41]], [[5, 5, 5, 5], [6, 6, 6, 6]],
        ))

        self.assertEqual(table.table_dimensions(), (4, 2))
        self.assertEqual([_cell(table, 0, g) for g in range(4)], ["10", "20", "30", "40"])
        self.assertEqual([_cell(table, 1, g) for g in range(4)], ["5", "5", "5", "5"])
        self.assertEqual([_cell(table, 3, g) for g in range(4)], ["12", "18", "33", "41"])
        self.assertEqual([_cell(table, 4, g) for g in range(4)], ["6", "6", "6", "6"])

    def test_chart_appears_once_a_target_and_loading_pair_exists(self) -> None:
        table = self._table()

        table.set_measured_rows(_measured([[10, 20, 30]], [None]))
        self.assertFalse(table.has_generated_figure())

        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]))
        self.assertTrue(table.has_generated_figure())
        # The first lane is the baseline until another one is chosen.
        self.assertEqual(table._negative_control_group_index, 0)
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "2", "3"])

    def test_chart_and_ratios_go_when_the_pair_goes(self) -> None:
        table = self._table()
        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]))

        table.set_measured_rows(_measured([[10, 20, 30]], [None]))

        self.assertFalse(table.has_generated_figure())
        self.assertEqual([_cell(table, 1, g) for g in range(3)], ["", "", ""])
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["", "", ""])

    def test_missing_box_leaves_its_cell_empty(self) -> None:
        table = self._table()

        table.set_measured_rows(_measured([[10, None, 30]], [[5, 5, 5]]))

        self.assertEqual([_cell(table, 0, g) for g in range(3)], ["10", "", "30"])
        self.assertEqual(_cell(table, 2, 1), "")

    def test_values_are_shown_without_noise_digits(self) -> None:
        table = self._table()

        table.set_measured_rows(_measured([[1234567.0, 0.125, 2.5]], [[1, 1, 1]]))

        self.assertEqual([_cell(table, 0, g) for g in range(3)], ["1234567", "0.12", "2.5"])

    def test_lane_names_and_baseline_survive_a_new_lane_count(self) -> None:
        table = self._table()
        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]))
        table._group_names[1] = "Drug"
        table._negative_control_group_index = 1

        table.set_measured_rows(_measured([[10, 20, 30, 40]], [[5, 5, 5, 5]]))

        self.assertEqual(table.group_names()[:2], ["Group A", "Drug"])
        self.assertEqual(table._negative_control_group_index, 1)
        self.assertEqual(_cell(table, 2, 1), "1")

    def test_renaming_a_lane_is_announced(self) -> None:
        table = self._table()
        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]))
        seen: list[bool] = []
        table.groupNamesChanged.connect(lambda: seen.append(True))

        table._begin_inline_header_edit(2)
        table._header_editor.setText("siRNA")
        table._commit_header_edit()

        self.assertEqual(table.group_names(), ["Group A", "Group B", "siRNA"])
        self.assertEqual(seen, [True])

    def test_value_choice_is_net_by_default_and_reports_a_change(self) -> None:
        table = self._table()
        seen: list[str] = []
        table.metricChanged.connect(seen.append)

        self.assertEqual(table.value_metric(), "net")
        table._metric_combo.setCurrentIndex(1)

        self.assertEqual(seen, ["raw"])
        self.assertEqual(table.value_metric(), "raw")

    def test_following_the_images_locks_size_and_hides_clear(self) -> None:
        table = self._table()

        self.assertTrue(table.auto_fill_enabled())
        self.assertFalse(table._samples_spin.isEnabled())
        self.assertTrue(table._reset_btn.isHidden())

        table._auto_fill_checkbox.setChecked(False)

        self.assertFalse(table.auto_fill_enabled())
        self.assertTrue(table._samples_spin.isEnabled())
        self.assertFalse(table._reset_btn.isHidden())

    def test_hand_typed_values_redraw_the_chart(self) -> None:
        table = self._table(samples=2)
        table._auto_fill_checkbox.setChecked(False)
        for row, values in ((0, ("10", "30")), (1, ("5", "5"))):
            for group, text in enumerate(values):
                table._table.item(row, 2 + group).setText(text)

        table._auto_figure_timer.stop()
        self.assertTrue(table.auto_generate_figure())

        self.assertEqual([_cell(table, 2, g) for g in range(2)], ["1", "3"])

    def test_clear_table_empties_a_hand_typed_table_after_asking(self) -> None:
        table = self._table(samples=2)
        table._auto_fill_checkbox.setChecked(False)
        table._table.item(0, 2).setText("7")

        with patch("gui.figure_generation.QMessageBox.question", return_value=QMessageBox.StandardButton.No):
            table._on_reset_table_clicked()
        self.assertEqual(_cell(table, 0, 0), "7")

        with patch("gui.figure_generation.QMessageBox.question", return_value=QMessageBox.StandardButton.Yes):
            table._on_reset_table_clicked()
        self.assertEqual(_cell(table, 0, 0), "")
        self.assertEqual(table.table_dimensions(), (2, 1))

    def test_export_adds_the_measurement_sheets(self) -> None:
        table = self._table()
        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]))
        table.set_export_sheets_provider(lambda: {
            "Band measurements": pd.DataFrame([{"Image": "a.tif", "Lane": 1}]),
            "Method": pd.DataFrame([{"Item": "Software", "Value": "test"}]),
        })

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.xlsx"
            table.export_table_xlsx(path)
            book = pd.ExcelFile(path)
            sheets = book.sheet_names
            summary = book.parse("Figure Summary")
            book.close()

        self.assertEqual(
            sheets,
            ["Data table", "Figure Calculations", "Figure Summary", "Band measurements", "Method"],
        )
        self.assertEqual(list(summary["Normalized Mean"]), [1.0, 2.0, 3.0])


class MainWindowFactory:
    @staticmethod
    def make(ui: dict | None = None) -> MainWindow:
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch(
                "gui.main_window.AppPersistence.read_config",
                return_value={"ui": dict(ui or {})},
            ),
        ):
            window = MainWindow()
        window._persistence.remember_ui_state = Mock()
        window._persistence.update_config = Mock()
        return window


class QuantWorkspaceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    @staticmethod
    def _change_first_label(figure, text: str) -> None:
        """Make one undoable Figure Layout change."""
        figure._remember_canvas_undo_state()
        figure._project.panels[0].blot_slots[0].label = text

    @staticmethod
    def _first_label(figure) -> str:
        return figure._project.panels[0].blot_slots[0].label

    def _press_undo(self, widget) -> None:
        QTest.keySequence(widget, QKeySequence(QKeySequence.StandardKey.Undo))
        self._app.processEvents()

    def test_command_z_undoes_figure_layout_from_anywhere_in_the_window(self) -> None:
        window = MainWindowFactory.make()
        window.show()
        window._open_layout_workspace()
        figure = window._figure_mode_window
        figure._on_apply_structure()
        original = self._first_label(figure)
        # Put an image panel on screen, as after importing a blot.
        window._slot_states[0]["path"] = "first.tif"
        window._slot_states[0]["selected"] = True
        window._refresh_image_panel_layout()
        self._app.processEvents()
        self.assertTrue(window._image_panels[0].canvas.isVisible())

        # With the source image, the sidebar or the window itself in focus.
        for widget in (
            window._image_panels[0].canvas,
            window._files_list,
            window,
        ):
            self._change_first_label(figure, "Changed")
            self._press_undo(widget)
            # The undo runs a couple of event-loop turns after the key.
            for _ in range(5):
                self._app.processEvents()
            self.assertEqual(
                self._first_label(figure), original, type(widget).__name__
            )
            self.assertFalse(figure._canvas_undo_stack)
        window.close()

    def test_command_z_in_a_text_field_keeps_its_own_undo(self) -> None:
        window = MainWindowFactory.make()
        window.show()
        window._open_layout_workspace()
        figure = window._figure_mode_window
        figure._on_apply_structure()
        self._change_first_label(figure, "Changed")

        self._press_undo(window.param_panel.lane_count)
        for _ in range(5):
            self._app.processEvents()

        self.assertEqual(self._first_label(figure), "Changed")
        self.assertTrue(figure._canvas_undo_stack)
        window.close()

    def test_command_z_leaves_figure_layout_alone_in_quantify(self) -> None:
        window = MainWindowFactory.make()
        window.show()
        window._open_layout_workspace()
        figure = window._figure_mode_window
        figure._on_apply_structure()
        self._change_first_label(figure, "Changed")
        window._open_quantify_workspace()

        self._press_undo(window._image_panels[0].canvas)
        for _ in range(5):
            self._app.processEvents()

        # The Figure Layout history is untouched.
        self.assertEqual(self._first_label(figure), "Changed")
        self.assertTrue(figure._canvas_undo_stack)
        window.close()

    def test_dropped_images_are_imported(self) -> None:
        window = MainWindowFactory.make()
        mime = QMimeData()
        mime.setUrls([
            QUrl.fromLocalFile("/tmp/a.scn"),
            QUrl.fromLocalFile("/tmp/b.TIF"),
            QUrl.fromLocalFile("/tmp/notes.txt"),
        ])
        event = Mock()
        event.mimeData.return_value = mime

        with patch.object(window, "_import_paths") as import_paths:
            window.dropEvent(event)

        import_paths.assert_called_once_with(["/tmp/a.scn", "/tmp/b.TIF"])
        event.acceptProposedAction.assert_called_once()

    def test_divider_positions_are_remembered_per_workspace(self) -> None:
        window = MainWindowFactory.make()
        window.resize(1400, 900)
        window.show()
        self._app.processEvents()
        window._open_quantify_workspace()
        self._app.processEvents()
        window._workspace_splitter.setSizes([500, 600])
        self._app.processEvents()
        chosen = window._workspace_splitter.sizes()

        window._open_layout_workspace()
        self._app.processEvents()
        window._open_quantify_workspace()
        self._app.processEvents()

        restored = window._workspace_splitter.sizes()
        self.assertAlmostEqual(restored[0], chosen[0], delta=4)
        self.assertEqual(window._layout_memory["workspace_quant"], chosen)

        # Tests never write the user's real settings.
        window._save_layout_state()
        window._persistence.update_config.assert_not_called()
        window._persist_layout_on_close = True
        window._save_layout_state()
        window._persistence.update_config.assert_called_once()


if __name__ == "__main__":
    unittest.main()
