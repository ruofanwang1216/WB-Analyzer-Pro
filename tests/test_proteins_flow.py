"""Named proteins from the Band rows list to the table, the chart and the export."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from PySide6.QtWidgets import QComboBox, QLabel

from core.normalization import ERROR_SEM
from core.quant_session import ROLE_LOADING, ROLE_TARGET, protein_id
from test_lane_auto_detect import _synthetic_blot
from test_quantify_flow import AMPLITUDES, CENTRES, FlowCase


class ProteinFlowTests(FlowCase):
    """A blot with pERK, ERK and vinculin: two targets and one loading control."""

    def _three_row_window(self):
        blot = _synthetic_blot(CENTRES, AMPLITUDES, rows=(24, 50, 76), shape=(100, 260))
        window = self._open(blot)
        rows = self._rows(window)
        self.assertEqual(len(rows), 3)
        self.image = rows[0].image_key
        panel = window.results_panel
        # The way a user does it: roles in the list, then a name on each row.
        panel.roleChanged.emit(self.image, 2, ROLE_TARGET)
        panel.roleChanged.emit(self.image, 3, ROLE_LOADING)
        for index, name in enumerate(["pERK", "ERK", "Vinculin"]):
            edit = window.results_panel.name_edit(index)
            edit.setText(name)
            edit.editingFinished.emit()
        self._pump(0.05)
        return window

    def test_typed_names_reach_the_session_and_stay_in_the_list(self) -> None:
        window = self._three_row_window()

        self.assertEqual(
            [(row.name, row.role, row.replicate) for row in self._rows(window)],
            [("pERK", ROLE_TARGET, 1), ("ERK", ROLE_TARGET, 1), ("Vinculin", ROLE_LOADING, 1)],
        )
        self.assertEqual(
            [window.results_panel.name_edit(i).text() for i in range(3)], ["pERK", "ERK", "Vinculin"]
        )
        self.assertTrue(window.results_panel._warning_label.isHidden())

    def test_each_target_protein_has_its_own_table_and_chart(self) -> None:
        window = self._three_row_window()
        table = window._embedded_column_table
        combo = table._protein_combo

        self.assertFalse(combo.isHidden())
        self.assertEqual([combo.itemText(i) for i in range(combo.count())], ["pERK", "ERK"])
        self.assertEqual(table.current_protein(), protein_id(ROLE_TARGET, "pERK"))
        labels = [table._table.item(row, 1).text() for row in range(3)]
        self.assertEqual(labels, ["pERK", "Vinculin", "Ratio"])
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(table._figure_style_config.y_title, "pERK / Vinculin (relative)")
        perk = self._cell(window, 0, 0)

        combo.setCurrentIndex(1)
        self._pump(0.05)

        self.assertEqual(table.current_protein(), protein_id(ROLE_TARGET, "ERK"))
        self.assertEqual([table._table.item(row, 1).text() for row in range(2)], ["ERK", "Vinculin"])
        self.assertEqual(table._figure_style_config.y_title, "ERK / Vinculin (relative)")
        self.assertNotEqual(self._cell(window, 0, 0), "")
        # Each protein reads its own row of boxes.
        rows = self._rows(window)
        self.assertEqual(self._cell(window, 0, 0), _text(rows[1].values()[1]))
        self.assertEqual(perk, _text(rows[0].values()[1]))

    def test_one_target_shows_no_protein_chooser(self) -> None:
        window = self._open(self._two_row_blot())

        self.assertTrue(window._embedded_column_table._protein_combo.isHidden())
        table = window.results_panel._rows_table
        divide_by = [
            table.horizontalHeaderItem(column).text() for column in range(table.columnCount())
        ].index("Divide by")
        self.assertTrue(table.isColumnHidden(divide_by))

    def test_divide_by_another_target_changes_that_proteins_table_only(self) -> None:
        window = self._three_row_window()
        table = window._embedded_column_table
        erk_values = [self._rows(window)[1].values()[lane] for lane in range(1, 7)]

        chooser = window.results_panel.reference_combo(0)
        self.assertIsInstance(chooser, QComboBox)
        chooser.setCurrentIndex(chooser.findText("ERK"))
        self._pump(0.05)

        self.assertEqual(self._rows(window)[0].divided_by, (self.image, 2))
        self.assertEqual(table._table.item(1, 1).text(), "ERK")
        self.assertEqual(
            [self._cell(window, 1, group) for group in range(6)], [_text(v) for v in erk_values]
        )
        self.assertEqual(table._figure_style_config.y_title, "pERK / ERK (relative)")

        chooser = window.results_panel.reference_combo(0)
        chooser.setCurrentIndex(chooser.findText("Nothing"))
        self._pump(0.05)
        self.assertEqual(table._table.item(1, 1).text(), "—")
        self.assertEqual(self._cell(window, 1, 0), "")
        # Reported as measured: the chart is still drawn, relative to the baseline lane.
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(self._cell(window, 2, 0), "1")

    def test_a_title_typed_for_one_protein_does_not_move_to_the_other(self) -> None:
        window = self._three_row_window()
        table = window._embedded_column_table
        table._figure_style_config.title = "Phospho-ERK"
        table._figure_style_config.y_title = "pERK, fold change"
        table._on_style_config_changed()

        table.select_protein(protein_id(ROLE_TARGET, "ERK"))
        self.assertEqual(table._figure_style_config.title, "")
        self.assertEqual(table._figure_style_config.y_title, "ERK / Vinculin (relative)")

        table.select_protein(protein_id(ROLE_TARGET, "pERK"))
        self.assertEqual(table._figure_style_config.title, "Phospho-ERK")
        self.assertEqual(table._figure_style_config.y_title, "pERK, fold change")

    def test_the_export_holds_every_protein(self) -> None:
        window = self._three_row_window()
        table = window._embedded_column_table
        table.select_protein(protein_id(ROLE_TARGET, "ERK"))

        with tempfile.TemporaryDirectory() as parent:
            folder, written, _skipped = window.export_package(Path(parent))
            names = [name for name, _what in written]
            self.assertIn("chart_pERK.pdf", names)
            self.assertIn("chart_ERK.pdf", names)
            self.assertNotIn("chart.pdf", names)
            for name in ("chart_pERK.pdf", "chart_ERK.pdf"):
                self.assertGreater((folder / name).stat().st_size, 0)

            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            self.assertEqual(list(sheets)[:6], [
                "Data table (pERK)", "Calculations (pERK)", "Summary (pERK)",
                "Data table (ERK)", "Calculations (ERK)", "Summary (ERK)",
            ])
            self.assertEqual(set(sheets["Calculations (pERK)"]["Divided by"]), {"Vinculin"})
            self.assertEqual(set(sheets["Summary (ERK)"]["Protein"]), {"ERK"})
            boxes = sheets["Band measurements"]
            self.assertEqual(list(boxes["Protein"].unique()), ["pERK", "ERK", "Vinculin"])
            self.assertEqual(set(boxes[boxes["Protein"] == "ERK"]["Divided by"]), {"Vinculin (row 3)"})

            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            self.assertEqual(
                [(p["name"], p["divided_by"], p["replicates"]) for p in record["proteins"]],
                [("pERK", "Vinculin", 1), ("ERK", "Vinculin", 1)],
            )
            self.assertEqual(record["images"][0]["band_rows"][0]["divided_by"],
                             {"file": "blot1.tif", "row": 3})

            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertIn("that of pERK by that of Vinculin and that of ERK by that of Vinculin", methods)
            self.assertIn("Western blot of pERK and ERK, with Vinculin as the loading control", methods)
        # The chooser ends on the protein it showed before the export.
        self.assertEqual(table.current_protein(), protein_id(ROLE_TARGET, "ERK"))


class _ReplicateCase(FlowCase):
    def _replicate_window(self):
        window = self._open(
            self._two_row_blot(),
            _synthetic_blot(CENTRES, [a * f for a, f in zip(AMPLITUDES, (1, 1.2, 0.9, 1.1, 1.3, 0.8))],
                            rows=(30, 62), seed=11),
            _synthetic_blot(CENTRES, [a * f for a, f in zip(AMPLITUDES, (1, 0.8, 1.2, 0.9, 1.1, 1.3))],
                            rows=(30, 62), seed=12),
        )
        self.assertEqual(max(row.replicate for row in self._rows(window)), 3)
        return window


class ErrorBarChoiceTests(_ReplicateCase):
    """SD, SEM or 95% CI: chosen on the chart, drawn at once, written into the export."""

    def test_the_chart_has_a_chooser_and_the_bars_follow_it(self) -> None:
        window = self._replicate_window()
        table = window._embedded_column_table
        combo = table._error_combo

        self.assertEqual([combo.itemText(i) for i in range(combo.count())], ["SD", "SEM", "95% CI"])
        self.assertEqual(combo.currentText(), "SD")
        sd = table._preview_plot.shown_errors()

        combo.setCurrentIndex(1)

        self.assertEqual(table.error_kind(), ERROR_SEM)
        sem = table._preview_plot.shown_errors()
        for whole, standard_error in zip(sd[1:], sem[1:]):
            self.assertAlmostEqual(standard_error, whole / 3 ** 0.5, places=9)

        combo.setCurrentIndex(2)
        interval = table._preview_plot.shown_errors()
        for standard_error, half_width in zip(sem[1:], interval[1:]):
            self.assertAlmostEqual(half_width, standard_error * 4.303, places=9)

    def test_the_choice_made_in_the_settings_window_shows_on_the_chart(self) -> None:
        window = self._replicate_window()
        table = window._embedded_column_table

        table._figure_style_config.error_kind = ERROR_SEM
        table._on_style_config_changed()

        self.assertEqual(table._error_combo.currentText(), "SEM")

    def test_the_export_says_which_error_bar_was_drawn(self) -> None:
        window = self._replicate_window()
        table = window._embedded_column_table
        table.set_error_kind(ERROR_SEM)

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            summary = sheets["Figure Summary"]
            self.assertEqual(set(summary["Error bars on the chart"]), {"SEM"})
            for sd, sem, n in zip(summary["Normalized SD"], summary["Normalized SEM"],
                                  summary["Valid Replicates"]):
                self.assertEqual(n, 3)
                self.assertAlmostEqual(sem, sd / 3 ** 0.5, places=9)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertIn("error bars the SEM", method["Chart"])
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            self.assertEqual(record["error_bars"], "SEM")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertIn("mean ± SEM of 3 replicates", methods)
            self.assertIn("(mean ± SEM, n = 3 replicates)", methods)

    def test_one_replicate_has_no_error_bar_and_the_chooser_says_so(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        combo = table._error_combo
        label = next(
            child for child in combo.parent().findChildren(QLabel)
            if child.text().startswith("Error bars")
        )

        self.assertFalse(combo.isEnabled())
        self.assertEqual(label.text(), "Error bars (need 2 replicates)")
        self.assertIn("at least two replicates", combo.toolTip())
        self.assertEqual(set(table._preview_plot.shown_errors()), {0.0})

    def test_with_replicates_the_chooser_is_open(self) -> None:
        table = self._replicate_window()._embedded_column_table
        label = next(
            child for child in table._error_combo.parent().findChildren(QLabel)
            if child.text().startswith("Error bars")
        )

        self.assertTrue(table._error_combo.isEnabled())
        self.assertEqual(label.text(), "Error bars")

    def test_one_replicate_has_no_spread_in_the_export(self) -> None:
        window = self._open(self._two_row_blot())

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            summary = pd.read_excel(folder / "results.xlsx", sheet_name="Figure Summary")

        self.assertTrue(summary["Normalized SD"].isna().all())
        self.assertTrue(summary["Normalized SEM"].isna().all())
        self.assertEqual(set(summary["Valid Replicates"]), {1})


class DataPointsTests(_ReplicateCase):
    """Every replicate as a point on its bar: a box on the chart, off until it is ticked."""

    @staticmethod
    def _picture(table):
        """The chart as it is drawn now."""
        return table._preview_plot.grab().toImage()

    def test_the_box_on_the_chart_draws_the_replicates(self) -> None:
        window = self._replicate_window()
        table = window._embedded_column_table
        # The chart is drawn once more a quarter of a second after the last
        # value entered the table, and its box with it: look at the box only
        # once that has happened.
        self._pump(0.4)
        check = table._points_check

        self.assertEqual(check.text(), "Data points")
        self.assertFalse(check.isChecked())
        self.assertFalse(table.data_points_shown())
        before = self._picture(table)
        self.assertEqual(self._picture(table), before)      # the same chart twice is the same picture

        check.click()
        self._pump(0.1)

        self.assertTrue(table.data_points_shown())
        self.assertTrue(table._figure_style_config.show_scatter)
        # The chart is drawn again, with the points on it (whatever the theme
        # an earlier test left behind: counting dark pixels did not hold there).
        self.assertNotEqual(self._picture(table), before)
        # One point per replicate in every group.
        self.assertEqual({len(values) for values in table._preview_plot._grouped_values}, {3})

    def test_the_box_follows_the_chart_style_window(self) -> None:
        table = self._replicate_window()._embedded_column_table

        table._figure_style_config.show_scatter = True
        table._on_style_config_changed()

        self.assertTrue(table._points_check.isChecked())

    def test_points_are_kept_when_the_chart_is_drawn_again_and_named_in_the_export(self) -> None:
        window = self._replicate_window()
        table = window._embedded_column_table
        table.set_data_points_shown(True)

        table.auto_generate_figure()
        self._pump(0.1)

        self.assertTrue(table._points_check.isChecked())
        info = window._export_info()
        self.assertTrue(info["data_points"])
        self.assertTrue(window._analysis_record(info)["data_points"])
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertIn("n = 3 replicates; points are the single replicates)", methods)

    def test_the_box_is_translated(self) -> None:
        window = self._open(self._two_row_blot())
        window._set_language("zh_CN", persist=False)
        self._pump(0.1)
        table = window._embedded_column_table
        self.assertEqual(table._points_check.text(), "数据点")
        self.assertEqual(
            [child.text() for child in table._points_check.parent().findChildren(QLabel)
             if "误差线" in child.text()],
            ["误差线（至少需要 2 个重复）"],
        )


def _text(value: float) -> str:
    from gui.figure_generation import _format_value

    return _format_value(value)


if __name__ == "__main__":
    unittest.main()
