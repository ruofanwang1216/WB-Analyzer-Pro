"""The chart's numbers through the window: one blot after another, the export record."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import pandas as pd

from core.quant_session import METRIC_NET, METRIC_RAW, ROLE_LOADING, ROLE_TARGET
from gui.figure_generation import CONTROL_AUTOMATIC, CONTROL_CHOSEN
from test_densitometry_workbook import sheet_table
from test_lane_auto_detect import _synthetic_blot
from test_quantify_flow import AMPLITUDES, CENTRES, FlowCase


class OneBlotAfterAnotherTests(FlowCase):
    """What one blot (or experiment) needed is not what the next one gets."""

    def test_the_control_group_follows_the_boxes_as_they_are_now(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        canvas = window.canvas
        self.assertEqual(table.baseline_group_name(), "Group A")

        # The first loading box goes: Group A has no ratio, Group B stands in, and says so.
        victim = canvas._auto_band_item_rows()[1][0]
        canvas._auto_band_items.remove(victim)
        canvas._scene.removeItem(victim)
        canvas._emit_auto_rois_changed()
        self._pump()
        self.assertEqual(table.baseline_group_name(), "Group B")
        self.assertIn("No valid ratio in Group A", table.control_group_note())
        self.assertEqual(self._cell(window, 2, 1), "1")

        # Detect Band boxes the row again: the first group is the control group again.
        window.param_panel._auto_lane_btn.click()
        self._pump()
        self.assertEqual(table.baseline_group_name(), "Group A")
        self.assertEqual(table.control_group_note(), "")
        self.assertEqual(self._cell(window, 2, 0), "1")

    def test_closing_an_experiment_empties_the_data_table_of_its_choices(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        table._group_names[0] = "Ctrl"
        table._negative_btn.click()
        table._on_group_header_clicked(2)
        window._on_quant_metric_changed(METRIC_RAW)
        table._auto_fill_checkbox.setChecked(False)
        table._table.item(0, 2).setText("12345")
        self._pump(0.05)
        self.assertEqual(window._quant_session.metric, METRIC_RAW)

        window.ask_before_discarding = False
        window._close_experiment()
        self._pump(0.05)

        self.assertTrue(table.auto_fill_enabled())
        self.assertFalse(table.control_group_chosen())
        self.assertEqual(table.group_names()[0], "Group A")
        self.assertEqual(window._quant_session.metric, METRIC_NET)
        self.assertEqual(table.state()["metric"], METRIC_NET)
        self.assertEqual(self._cell(window, 0, 0), "")


class ExportRecordTests(FlowCase):
    """analysis_record.json holds the chart as the workbook has it, typed values included."""

    def _export(self, window):
        parent = tempfile.TemporaryDirectory()
        self.addCleanup(parent.cleanup)
        folder, _written, _skipped = window.export_package(Path(parent.name))
        record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
        return folder, record

    def test_the_record_and_the_workbook_agree_point_by_point(self) -> None:
        window = self._open(self._two_row_blot())

        folder, record = self._export(window)

        workbook = folder / "densitometry_results.xlsx"
        ratios = sheet_table(workbook, "Ratio: ").iloc[0, 1:]
        charted = sheet_table(workbook, "Chart values").iloc[0, 1:]
        groups = sheet_table(workbook, "Chart summary")
        self.assertEqual(len(record["chart"]), 1)
        chart = record["chart"][0]
        self.assertEqual(chart["control_group"], "Group A")
        self.assertEqual(chart["control_group_is"], CONTROL_AUTOMATIC)
        self.assertEqual(chart["typed_over"], [])
        self.assertEqual(len(chart["points"]), len(charted))
        self.assertEqual(len(charted), 6)
        for point, header, ratio, value in zip(chart["points"], charted.index, ratios, charted):
            self.assertIn(f"({point['group']})", header)
            self.assertAlmostEqual(point["ratio"], ratio, delta=1e-12)
            self.assertAlmostEqual(point["relative_to_control"], value, delta=1e-12)
        self.assertEqual(list(groups["Group"]), list(charted.index))
        self.assertEqual([group["n"] for group in chart["summary"]], list(groups["n"]))
        method = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Method")
        rows = dict(zip(method["Item"], method["Value"]))
        self.assertEqual(rows["Control group"], f"Group A ({CONTROL_AUTOMATIC}).")
        self.assertNotIn("Values typed by hand", rows)

    def test_a_typed_value_is_in_the_record_beside_the_measured_one(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        measured = self._rows(window)[0].values()[2]
        table._table.item(0, 3).setText("99999")
        self._pump(0.4)

        folder, record = self._export(window)

        chart = record["chart"][0]
        self.assertEqual(chart["typed_over"], [{
            "replicate": 1, "group": "Group B", "row": "target",
            "measured": measured, "used": 99999.0,
        }])
        self.assertEqual(chart["target"][0][1], 99999.0)
        workbook = folder / "densitometry_results.xlsx"
        self.assertEqual(float(sheet_table(workbook, "Target band intensity").iloc[0, 2]), 99999.0)
        self.assertAlmostEqual(
            chart["points"][1]["relative_to_control"],
            sheet_table(workbook, "Chart values").iloc[0, 2], delta=1e-12,
        )
        # What was measured is still there, under data_table and in the band records.
        self.assertEqual(record["data_table"]["target"][0][1], measured)
        methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertIn("1 value of the data table was typed over the measured value", methods)
        method = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Method")
        rows = dict(zip(method["Item"], method["Value"]))
        self.assertEqual(
            rows["Typed over"], f"Replicate 1, Group B, target: measured {measured}, used 99999.0"
        )
        # The export changes nothing on screen.
        self.assertEqual(self._cell(window, 0, 1), "99999")

    def test_a_chosen_control_group_is_said_to_be_chosen(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        table._negative_btn.click()
        table._on_group_header_clicked(3)

        folder, record = self._export(window)

        self.assertEqual(record["chart"][0]["control_group"], "Group D")
        self.assertEqual(record["chart"][0]["control_group_is"], CONTROL_CHOSEN)
        self.assertEqual(record["baseline"], "Group D")
        self.assertIn(
            "relative to the mean ratio of Group D",
            (folder / "methods.txt").read_text(encoding="utf-8"),
        )

    def test_a_typed_value_stays_through_an_export_with_two_proteins(self) -> None:
        blot = _synthetic_blot(CENTRES, AMPLITUDES, rows=(24, 50, 76), shape=(100, 260))
        window = self._open(blot)
        image = self._rows(window)[0].image_key
        panel = window.results_panel
        panel.roleChanged.emit(image, 2, ROLE_TARGET)
        panel.roleChanged.emit(image, 3, ROLE_LOADING)
        for index, name in enumerate(["pERK", "ERK", "Vinculin"]):
            edit = panel.name_edit(index)
            edit.setText(name)
            edit.editingFinished.emit()
        self._pump(0.05)
        table = window._embedded_column_table
        table._table.item(0, 3).setText("77777")        # pERK is shown
        self._pump(0.4)

        folder, record = self._export(window)

        self.assertEqual([chart["protein"] for chart in record["chart"]], ["pERK", "ERK"])
        perk, erk = record["chart"]
        self.assertEqual([cell["used"] for cell in perk["typed_over"]], [77777.0])
        self.assertEqual(erk["typed_over"], [])
        target = sheet_table(folder / "densitometry_results.xlsx", "Target band intensity", "pERK")
        self.assertEqual(float(target.iloc[0, 2]), 77777.0)
        self.assertEqual(perk["target"][0][1], 77777.0)
        # Still on screen for the chart files written after the workbook, and afterwards.
        self.assertEqual(self._cell(window, 0, 1), "77777")
        self.assertEqual([cell["used"] for cell in table.typed_over()], [77777.0])
