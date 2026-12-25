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


class WithAndWithoutLoadingControlTests(FlowCase):
    """One band row is enough for a chart; a loading control can be left out of it."""

    @staticmethod
    def _labels(table) -> list[str]:
        return [table._table.item(row, 1).text() for row in range(3)]

    def test_one_target_row_alone_gets_its_table_and_chart(self) -> None:
        window = self._open(self._one_row_blot())
        table = window._embedded_column_table

        self.assertEqual([row.role for row in self._rows(window)], [ROLE_TARGET])
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(self._labels(table), ["Target", "—", "Relative"])
        # The values as measured, and each relative to the control group (the first group).
        measured = [float(self._cell(window, 0, group)) for group in range(6)]
        relative = [float(self._cell(window, 2, group)) for group in range(6)]
        self.assertEqual([self._cell(window, 1, group) for group in range(6)], [""] * 6)
        for value, shown in zip(measured, relative):
            self.assertAlmostEqual(shown, value / measured[0], delta=1e-4)
        # Nothing to divide by: the chooser under the table is greyed and says why.
        combo = table._divide_combo
        self.assertFalse(combo.isHidden())
        self.assertFalse(combo.isEnabled())
        self.assertEqual(combo.currentText(), "Nothing")
        self.assertFalse(table._divide_note.isHidden())

    def test_one_target_row_alone_is_charted_as_measured_or_by_the_mean_of_each_box(self) -> None:
        window = self._open(self._one_row_blot())
        table = window._embedded_column_table

        # The bars are the net volumes of the data table.
        self.assertEqual(table.chart_shows(), "net")
        self.assertEqual(table._y_axis_combo.currentText(), "Net volume")
        measured = [float(self._cell(window, 0, group)) for group in range(6)]
        bars = [row["mean"] for row in table.chart_record()["summary"]]
        for bar, value in zip(bars, measured):
            self.assertAlmostEqual(bar, value, delta=0.006)
        self.assertEqual(table._figure_style_config.y_title, "Net volume (a.u.)")

        # Mean instead: the Mean column of the Band rows list.
        table._y_axis_combo.setCurrentIndex(table._y_axis_combo.findText("Mean"))
        self._pump(0.05)
        means = [m["Mean"] for m in self._rows(window)[0].measurements]
        self.assertEqual(table.chart_shows(), "mean")
        bars = [row["mean"] for row in table.chart_record()["summary"]]
        self.assertEqual(len(bars), 6)
        for bar, mean in zip(bars, means):
            self.assertAlmostEqual(bar, mean, places=9)
        self.assertEqual(table._figure_style_config.y_title, "Mean pixel intensity (a.u.)")

        # Relative instead: the third row of the data table.
        table._y_axis_combo.setCurrentIndex(table._y_axis_combo.findText("Relative"))
        self._pump(0.05)
        relative = [float(self._cell(window, 2, group)) for group in range(6)]
        bars = [row["mean"] for row in table.chart_record()["summary"]]
        for bar, shown in zip(bars, relative):
            self.assertAlmostEqual(bar, shown, delta=1e-4)
        self.assertEqual(table._figure_style_config.y_title, "Relative Protein Level")

    def test_mean_in_the_table_is_the_mean_of_each_box_and_so_is_its_ratio(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table

        table._metric_combo.setCurrentIndex(table._metric_combo.findText("Mean"))
        self._pump(0.05)

        target, loading = ([m["Mean"] for m in row.measurements] for row in self._rows(window))
        ratios = [a / b for a, b in zip(target, loading)]
        for group in range(6):
            self.assertAlmostEqual(float(self._cell(window, 0, group)), target[group], delta=0.006)
            self.assertAlmostEqual(float(self._cell(window, 1, group)), loading[group], delta=0.006)
            self.assertAlmostEqual(
                float(self._cell(window, 2, group)), ratios[group] / ratios[0], delta=1e-4
            )

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertTrue(
                method["Value in the table and chart"].startswith("Mean pixel value of the box")
            )
            self.assertTrue(method["Ratio"].startswith("Target mean pixel value ÷ loading-control"))
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            self.assertEqual(record["value_used"], "mean")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertIn("the mean pixel value of", methods)
            self.assertIn("its raw volume divided by its area", methods)
            self.assertIn("No background was subtracted.", methods)

    def test_a_chart_of_net_volumes_beside_a_table_of_means_is_exported_as_such(self) -> None:
        window = self._open(self._one_row_blot())
        table = window._embedded_column_table
        table._y_axis_combo.setCurrentIndex(table._y_axis_combo.findText("Net volume"))
        self._pump(0.05)
        table.set_undivided_chart("net")
        table._metric_combo.setCurrentIndex(table._metric_combo.findText("Mean"))
        self._pump(0.05)

        boxes = self._rows(window)[0].measurements
        bars = [row["mean"] for row in table.chart_record()["summary"]]
        for bar, box in zip(bars, boxes):
            self.assertAlmostEqual(bar, box["Net IntDen"], places=6)
        self.assertAlmostEqual(
            float(self._cell(window, 2, 1)), boxes[1]["Mean"] / boxes[0]["Mean"], delta=1e-4
        )

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertIn("Value in the table", method)
            self.assertTrue(method["Chart"].startswith("Target net volume as measured; "))
            self.assertIn("Net volume of the box", sheets["Figure Calculations"].columns)
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertIn("The chart shows the net volume of each box.", methods)
            self.assertNotIn("No background was subtracted.", methods)

    def test_a_loading_control_brings_the_ratio_back_onto_the_chart(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table

        self.assertIsNone(table._y_axis_combo)
        self.assertEqual(table.chart_shows(), "relative")
        combo = table._divide_combo
        combo.setCurrentIndex(combo.findText("Nothing"))
        self._pump(0.05)
        self.assertEqual(table.chart_shows(), "net")
        self.assertEqual(table._y_axis_combo.currentText(), "Net volume")
        combo = table._divide_combo
        combo.setCurrentIndex(combo.findText("Loading control"))
        self._pump(0.05)
        self.assertIsNone(table._y_axis_combo)
        self.assertEqual(table._figure_style_config.y_title, "Relative Protein Level")

    def test_the_loading_control_can_be_left_out_and_taken_back(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        image = self._rows(window)[0].image_key
        combo = table._divide_combo

        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())], ["Loading control", "Nothing"]
        )
        self.assertEqual(combo.currentText(), "Loading control")
        self.assertTrue(table._divide_note.isHidden())
        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])
        ratios = [self._cell(window, 2, group) for group in range(6)]
        measured = [float(self._cell(window, 0, group)) for group in range(6)]

        combo.setCurrentIndex(combo.findText("Nothing"))
        self._pump(0.05)

        self.assertIsNone(self._rows(window)[0].divided_by)
        self.assertEqual(self._labels(table), ["Target", "—", "Relative"])
        self.assertEqual(self._cell(window, 1, 0), "")
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(table._divide_combo.currentText(), "Nothing")
        for group, value in enumerate(measured):
            self.assertAlmostEqual(
                float(self._cell(window, 2, group)), value / measured[0], delta=1e-4
            )

        combo = table._divide_combo
        combo.setCurrentIndex(combo.findText("Loading control"))
        self._pump(0.05)

        self.assertEqual(self._rows(window)[0].divided_by, (image, 2))
        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])
        self.assertEqual([self._cell(window, 2, group) for group in range(6)], ratios)
        self.assertTrue(table.has_generated_figure())

    def test_a_loading_control_measured_later_is_divided_by_at_once(self) -> None:
        window = self._open(self._one_row_blot(), self._one_row_blot([15000.0] * 6, seed=3))
        table = window._embedded_column_table

        # The second image is taken for the loading control of the first.
        self.assertEqual([row.role for row in self._rows(window)], [ROLE_TARGET, ROLE_LOADING])
        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])
        self.assertEqual(table._divide_combo.currentText(), "Loading control")
        self.assertTrue(table._divide_combo.isEnabled())
        self.assertTrue(table._divide_note.isHidden())

    def test_the_export_of_a_target_alone_speaks_of_no_ratio(self) -> None:
        window = self._open(self._one_row_blot())

        with tempfile.TemporaryDirectory() as parent:
            folder, written, _skipped = window.export_package(Path(parent))
            self.assertIn("chart.pdf", [name for name, _what in written])
            self.assertGreater((folder / "chart.pdf").stat().st_size, 0)
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            self.assertEqual(
                list(sheets["Data table"]["Role"]), ["Target band", "Not divided", "Relative"]
            )
            self.assertEqual(set(sheets["Figure Calculations"]["Divided by"]), {"Nothing"})
            self.assertEqual(len(sheets["Figure Summary"]), 6)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertTrue(method["Ratio"].startswith(
                "Not calculated: no target is divided by a loading control."
            ))
            self.assertTrue(method["Chart"].startswith("Target net volume as measured; "))
            self.assertIn("Shown on the chart", sheets["Figure Summary"].columns)
            self.assertNotIn("Ratio left empty", method)
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertIn("is reported without normalization to a loading control", methods)
            self.assertNotIn("The chart shows the mean pixel value", methods)
            self.assertIn("not normalized to a loading control, as measured", methods)

        # The mean of each box instead.
        table = window._embedded_column_table
        table._y_axis_combo.setCurrentIndex(table._y_axis_combo.findText("Mean"))
        self._pump(0.05)
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertTrue(method["Chart"].startswith(
                "Mean pixel value of each target box (raw volume ÷ box area; the background "
                "is not subtracted), as measured"
            ))
            self.assertIn("Mean pixel value of the box", sheets["Figure Calculations"].columns)
            self.assertEqual(method["Value in the table"], "Net volume (Net IntDen)")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertIn("The chart shows the mean pixel value of each box", methods)

        # Relative to the control group instead: the wording of before.
        table._y_axis_combo.setCurrentIndex(table._y_axis_combo.findText("Relative"))
        self._pump(0.05)
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertTrue(method["Chart"].startswith(
                "Target net volume ÷ mean target net volume of the control group; "
            ))
            self.assertIn("Normalized Mean", sheets["Figure Summary"].columns)
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertNotIn("The chart shows the mean pixel value", methods)
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            self.assertEqual([p["divided_by"] for p in record["proteins"]], [None])

    def test_a_table_typed_by_hand_keeps_the_wording_of_the_ratio(self) -> None:
        window = self._open(self._one_row_blot())
        table = window._embedded_column_table
        # Loading values from elsewhere, typed under the measured target row.
        table._auto_fill_checkbox.setChecked(False)
        for group in range(6):
            table._table.item(1, 2 + group).setText("5")
        table.auto_generate_figure()

        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])
        self.assertTrue(table.has_generated_figure())
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertEqual(
                method["Ratio"],
                "Target net volume ÷ loading-control net volume of the same lane and replicate",
            )
            self.assertIn("Ratio left empty", method)
            self.assertEqual(
                list(sheets["Data table"]["Role"]), ["Target band", "Loading control", "Ratio"]
            )

    def test_the_export_of_a_divided_target_describes_the_ratio(self) -> None:
        window = self._open(self._two_row_blot())

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
            self.assertEqual(
                method["Ratio"],
                "Target net volume ÷ loading-control net volume of the same lane and replicate",
            )
            self.assertTrue(method["Chart"].startswith("Ratio ÷ mean ratio of the control group; "))
            self.assertIn("Ratio left empty", method)
            self.assertNotIn("Divided by", sheets["Figure Calculations"].columns)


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
