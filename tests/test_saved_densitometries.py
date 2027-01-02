"""Save Densitometry: several experiments on one blot, each kept under a name (Skye, Jan 2 2027).

A target blot and a loading blot of six lanes hold two experiments of three
lanes.  Measured one after the other they were replicates of one
densitometry; saved in between, each is a densitometry of its own with its
table, chart, sheet and figure.
"""
from __future__ import annotations

import tempfile
from pathlib import Path
from unittest.mock import patch

from openpyxl import load_workbook
from PySide6.QtCore import QRectF

from core.quant_session import ROLE_LOADING, ROLE_TARGET
import test_experiment_file
from test_quantify_flow import FlowCase

LEFT = QRectF(26, 20, 76, 24)       # lanes 1 to 3 of the blots of FlowCase
RIGHT = QRectF(98, 20, 76, 24)      # lanes 4 to 6


class SavedDensitometryTests(FlowCase):
    _wait_opened = test_experiment_file.ExperimentFlowTests._wait_opened

    def _window(self):
        target = self._one_row_blot()
        loading = self._one_row_blot([30000.0] * 6)
        window = self._open(target, loading, detect=False)
        self.target, self.loading = window._loaded_slot_indices()
        return window

    def _measure(self, window, region: QRectF) -> None:
        for slot in (self.target, self.loading):
            window._set_active_slot(slot)
            window.param_panel.lane_count.setValue(3)
            window._on_quant_region_drawn(slot, region)
        self._pump(0.1)

    def _save(self, window, name: str) -> bool:
        with patch("gui.main_window_saved.QInputDialog.getText", return_value=(name, True)):
            done = window._on_save_densitometry()
        self._pump(0.1)
        return done

    def _values(self, window) -> list[str]:
        return [self._cell(window, 0, group) for group in range(3)]

    def _two_saved(self):
        window = self._window()
        self._measure(window, LEFT)
        self.first = self._values(window)
        self.assertTrue(self._save(window, "24 h"))
        self._measure(window, RIGHT)
        self.second = self._values(window)
        self.assertTrue(self._save(window, "48 h"))
        return window

    def test_without_saving_the_second_group_is_a_replicate_as_before(self) -> None:
        window = self._window()
        self._measure(window, LEFT)
        self._measure(window, RIGHT)

        rows = self._rows(window)
        self.assertEqual([row.replicate for row in rows if row.role == ROLE_TARGET], [1, 2])
        self.assertEqual(window._saved_names(), [])
        self.assertTrue(window._embedded_column_table._saved_combo.isHidden())

    def test_saving_empties_the_table_and_the_next_group_is_its_own_densitometry(self) -> None:
        window = self._window()
        self._measure(window, LEFT)
        first = self._values(window)
        self.assertTrue(all(first))

        self.assertTrue(self._save(window, "24 h"))

        self.assertEqual(self._rows(window), [])
        self.assertEqual(self._values(window), ["", "", ""])
        self._measure(window, RIGHT)
        rows = self._rows(window)
        # One replicate, and the blots keep the roles they had.
        self.assertEqual(
            [(row.role, row.replicate) for row in rows], [(ROLE_TARGET, 1), (ROLE_LOADING, 1)]
        )
        self.assertNotEqual(self._values(window), first)
        combo = window._embedded_column_table._saved_combo
        self.assertFalse(combo.isHidden())
        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())], ["24 h", "New (not saved)"]
        )
        self.assertEqual(combo.currentText(), "New (not saved)")

    def test_nothing_measured_or_a_name_in_use_saves_nothing(self) -> None:
        window = self._window()
        self.assertFalse(self._save(window, "24 h"))
        self._measure(window, LEFT)
        self.assertTrue(self._save(window, "24 h"))
        self._measure(window, RIGHT)

        self.assertFalse(self._save(window, "24 H"))

        self.assertEqual(window._saved_names(), ["24 h"])
        self.assertTrue(self._rows(window))

    def test_a_saved_one_comes_back_with_its_boxes_and_what_was_on_screen_is_kept(self) -> None:
        window = self._window()
        self._measure(window, LEFT)
        first = self._values(window)
        self._save(window, "24 h")
        self._measure(window, RIGHT)
        second = self._values(window)

        window._on_saved_densitometry_chosen(0)
        self._pump(0.1)

        self.assertEqual(self._values(window), first)
        self.assertEqual(
            [(row.role, row.replicate) for row in self._rows(window)],
            [(ROLE_TARGET, 1), (ROLE_LOADING, 1)],
        )
        self.assertFalse(window._embedded_column_table._saved_remove_btn.isHidden())

        window._on_saved_densitometry_chosen(-1)
        self._pump(0.1)

        self.assertEqual(self._values(window), second)
        self.assertEqual(window._saved_names(), ["24 h"])

    def test_each_saved_densitometry_has_its_sheet_and_its_figure(self) -> None:
        window = self._two_saved()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        package, _written, _skipped = window.export_package(Path(folder.name), name="out")

        book = load_workbook(package / "densitometry_results.xlsx")
        self.assertEqual(book.sheetnames[:3], ["Contents", "24 h", "48 h"])
        self.assertEqual(book["24 h"]["A1"].value, "Densitometry: 24 h: Target ÷ loading control")
        values = [str(book["24 h"].cell(row, 3).value) for row in range(1, 12)]
        self.assertIn(self.first[0], values)
        figures = sorted(path.name for path in (package / "densitometry_figures").iterdir())
        self.assertEqual(figures, ["24 h.pdf", "24 h.tiff", "48 h.pdf", "48 h.tiff"])

    def test_the_one_on_screen_is_exported_once_under_its_name(self) -> None:
        window = self._two_saved()
        window._on_saved_densitometry_chosen(0)
        self._pump(0.1)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        package, _written, _skipped = window.export_package(Path(folder.name), name="out")

        book = load_workbook(package / "densitometry_results.xlsx")
        self.assertEqual(book.sheetnames[:4], ["Contents", "24 h", "48 h", "Calculations"])

    def test_with_saved_ones_the_export_holds_them_alone(self) -> None:
        # Skye, Jan 2 2027: a group measured and not saved is no sheet beside the saved ones.
        window = self._window()
        self._measure(window, LEFT)
        self.assertTrue(self._save(window, "24 h"))
        self._measure(window, RIGHT)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        package, _written, _skipped = window.export_package(Path(folder.name), name="out")

        book = load_workbook(package / "densitometry_results.xlsx")
        self.assertNotIn("Contents", book.sheetnames)
        self.assertEqual(book.sheetnames[0], "24 h")
        self.assertFalse([name for name in book.sheetnames if name.startswith("Target")])
        figures = sorted(path.name for path in (package / "densitometry_figures").iterdir())
        self.assertEqual(figures, ["24 h.pdf", "24 h.tiff"])

    def test_the_experiment_file_holds_them(self) -> None:
        window = self._two_saved()
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = window.save_experiment(Path(folder.name) / "two")
        self.assertFalse(window._experiment_has_unsaved_changes())

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        self.assertEqual(other._saved_names(), ["24 h", "48 h"])
        self.assertEqual(self._rows(other), [])
        other._on_saved_densitometry_chosen(1)
        self._pump(0.1)
        self.assertEqual(self._values(other), self.second)

    def test_use_measured_bands_takes_the_densitometry_shown(self) -> None:
        window = self._two_saved()
        window._on_saved_densitometry_chosen(0)
        self._pump(0.2)
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window

        def strips() -> list:
            return [
                slot for panel in figure.saved_state()["project"]["panels"]
                for slot in panel["blot_slots"]
            ]

        def build() -> dict:
            measured = figure._measured_rows_provider()
            figure.build_from_measured_rows(
                list(measured["rows"]), list(measured.get("lane_names") or [])
            )
            self._pump(0.2)
            return measured

        first = build()
        self.assertEqual(len(strips()), 2)

        # Back in Quantify & Plot the other one is picked: the figure is made of it.
        window._on_saved_densitometry_chosen(1)
        self._pump(0.2)
        second = build()
        self.assertEqual(window._saved_name_on_screen(), "48 h")
        self.assertEqual(len(strips()), 2)
        self.assertNotEqual(repr(first["rows"]), repr(second["rows"]))

    def test_removing_keeps_the_boxes_as_one_that_is_not_saved(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        window = self._two_saved()
        window._on_saved_densitometry_chosen(0)
        self._pump(0.1)

        with patch(
            "gui.main_window_saved.MessageBox.question",
            return_value=QMessageBox.StandardButton.Yes,
        ):
            window._on_remove_saved_densitometry()

        self.assertEqual(window._saved_names(), ["48 h"])
        self.assertEqual(self._values(window), self.first)
        self.assertIsNone(window._saved_name_on_screen())
