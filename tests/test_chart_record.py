"""The numbers of the chart: groups without a ratio, the control group, table size, the record.

What the chart shows, what the workbook says and what the analysis record
holds have to be the same numbers, and none of them may depend on which
blot was open before.
"""
from __future__ import annotations

import math
import tempfile
import unittest
from pathlib import Path

import pandas as pd
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QWidget

from gui.figure_generation import (
    CONTROL_AUTOMATIC, CONTROL_CHOSEN, NO_VALID_RATIO_NOTE, NO_VALUE_MARK,
    TYPED_GROUPS_MAX, TYPED_REPLICATES_MAX, ColumnTableWindow,
)
from test_densitometry_workbook import sheet_table


def _cell(table: ColumnTableWindow, row: int, group: int) -> str:
    item = table._table.item(row, 2 + group)
    return item.text() if item is not None else ""


def _measured(target: list, loading: list) -> dict:
    lanes = max((len(line) for line in target + loading if line), default=0)
    return {"lanes": lanes, "replicates": len(target), "target": target, "loading": loading}


class TableCase(unittest.TestCase):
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

    def _fill(self, table: ColumnTableWindow, target: list, loading: list) -> None:
        """Measured rows arrive, and the chart is drawn at once."""
        table.set_measured_rows(_measured(target, loading))
        table._auto_figure_timer.stop()
        table.auto_generate_figure()

    @staticmethod
    def _choose_control(table: ColumnTableWindow, group: int) -> None:
        """The way a user does it: the button, then a click on the group's header."""
        table._negative_btn.click()
        table._on_group_header_clicked(group)

    @staticmethod
    def _summary(table: ColumnTableWindow) -> pd.DataFrame:
        _detail, summary = table._build_figure_export_frames()
        return summary.set_index("Group")


class EmptyGroupTests(TableCase):
    """A group in which no replicate has a valid ratio has no mean: not a mean of 0."""

    def test_a_group_without_a_valid_ratio_has_no_mean(self) -> None:
        table = self._table(samples=2)
        self._fill(table, [[10, 20]], [[10, None]])

        summary = self._summary(table)

        self.assertEqual(int(summary.loc["Group B", "Valid Replicates"]), 0)
        self.assertTrue(math.isnan(summary.loc["Group B", "Normalized Mean"]))
        self.assertEqual(summary.loc["Group B", "Note"], NO_VALID_RATIO_NOTE)
        self.assertEqual(float(summary.loc["Group A", "Normalized Mean"]), 1.0)
        self.assertEqual(summary.loc["Group A", "Note"], "")
        self.assertEqual(table._preview_plot._means, [1.0, None])

    def test_the_workbook_cell_of_such_a_mean_is_empty(self) -> None:
        table = self._table(samples=2)
        self._fill(table, [[10, 20]], [[10, 0]])   # nothing can be divided by zero

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.xlsx"
            table.export_table_xlsx(path)
            summary = sheet_table(path, "Chart summary").set_index("Group")

        self.assertTrue(pd.isna(summary.loc["Lane 2 (Group B)", "Mean"]))
        self.assertEqual(int(summary.loc["Lane 2 (Group B)", "n"]), 0)
        self.assertEqual(summary.loc["Lane 2 (Group B)", "Note"], "No valid ratio")

    def test_a_measured_zero_is_a_mean_of_zero(self) -> None:
        # A target that measures nothing over a good loading band is a real 0.
        table = self._table(samples=2)
        self._fill(table, [[10, 0]], [[10, 10]])

        summary = self._summary(table)

        self.assertEqual(int(summary.loc["Group B", "Valid Replicates"]), 1)
        self.assertEqual(float(summary.loc["Group B", "Normalized Mean"]), 0.0)
        self.assertEqual(summary.loc["Group B", "Note"], "")
        self.assertEqual(table._preview_plot._means, [1.0, 0.0])

    def test_only_the_valid_replicates_of_a_group_are_counted(self) -> None:
        table = self._table(samples=2, replicates=2)
        self._fill(table, [[10, 20], [10, 40]], [[10, 10], [10, None]])

        summary = self._summary(table)

        self.assertEqual(int(summary.loc["Group A", "Valid Replicates"]), 2)
        self.assertEqual(int(summary.loc["Group B", "Valid Replicates"]), 1)
        self.assertEqual(float(summary.loc["Group B", "Normalized Mean"]), 2.0)

    def test_the_chart_draws_no_bar_for_such_a_group(self) -> None:
        table = self._table(samples=3)
        self._fill(table, [[10, 20, 0]], [[10, None, 10]])
        plot = table._preview_plot
        plot.resize(plot.preferred_size())

        plot.grab()

        bars = plot._bar_hit_rects
        self.assertEqual(len(bars), 3)
        self.assertTrue(bars[0].isValid())
        self.assertTrue(bars[1].isNull())        # no valid ratio: nothing to click, "NA" is drawn
        self.assertFalse(bars[2].isNull())       # a real zero keeps its place on the axis
        self.assertEqual(NO_VALUE_MARK, "NA")


class ControlGroupTests(TableCase):
    """The first group with a valid ratio, unless the user chose one; never the last blot's."""

    def test_the_first_group_is_the_control_group_and_the_export_says_how(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])

        detail, summary = table._build_figure_export_frames()

        self.assertEqual(table.baseline_group_name(), "Group A")
        self.assertFalse(table.control_group_chosen())
        self.assertEqual(table.control_group_note(), "")
        self.assertEqual(set(detail["Control group"]), {"Group A"})
        self.assertEqual(set(detail["Control group is"]), {CONTROL_AUTOMATIC})
        self.assertEqual(set(summary["Control group is"]), {CONTROL_AUTOMATIC})
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "2", "3"])

    def test_a_group_that_stood_in_for_an_empty_first_group_is_not_kept(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[None, 10, 10]])
        self.assertEqual(table.baseline_group_name(), "Group B")
        self.assertEqual(
            table.control_group_note(),
            "No valid ratio in Group A: Group B, the first group that has one, is the control group.",
        )
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["", "1", "1.5"])

        # The next blot: every group has a ratio, so the first is the control group again.
        self._fill(table, [None], [None])
        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])

        self.assertEqual(table.baseline_group_name(), "Group A")
        self.assertEqual(table.control_group_note(), "")
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "2", "3"])

    def test_the_note_stands_under_the_chart(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[None, 10, 10]])

        notes = [
            label.text() for label in table._figure_preview_host.findChildren(QLabel)
            if label.objectName() == "controlGroupNote"
        ]

        self.assertEqual(notes, [table.control_group_note()])

    def test_a_chosen_control_group_is_kept(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])

        self._choose_control(table, 2)

        self.assertTrue(table.control_group_chosen())
        self.assertEqual(table.baseline_group_name(), "Group C")
        self.assertEqual(table.control_group_source(), CONTROL_CHOSEN)
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["0.333333", "0.666667", "1"])
        # New measurements of the same experiment: the choice stays.
        self._fill(table, [[10, 20, 40]], [[10, 10, 10]])
        self.assertEqual(table.baseline_group_name(), "Group C")
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["0.25", "0.5", "1"])

    def test_a_chosen_group_without_a_ratio_is_stood_in_for_and_comes_back(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])
        self._choose_control(table, 2)

        self._fill(table, [[10, 20, 30]], [[10, 10, None]])   # its loading box is gone

        self.assertEqual(table.baseline_group_name(), "Group A")
        self.assertFalse(table.control_group_chosen())        # the group in use is not the chosen one
        self.assertEqual(
            table.control_group_note(),
            "No valid ratio in the chosen control group (Group C): Group A, the first "
            "group that has one, is used instead.",
        )
        self.assertEqual(table.control_group_source(), CONTROL_AUTOMATIC)

        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])     # the box is back

        self.assertEqual(table.baseline_group_name(), "Group C")
        self.assertTrue(table.control_group_chosen())
        self.assertEqual(table.control_group_note(), "")

    def test_a_new_experiment_starts_from_the_default(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])
        table._group_names[0] = "Ctrl"
        self._choose_control(table, 1)
        table._auto_fill_checkbox.setChecked(False)
        table._table.item(0, 2).setText("77")

        table.start_fresh()
        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])

        self.assertTrue(table.auto_fill_enabled())
        self.assertFalse(table.control_group_chosen())
        self.assertEqual(table.group_names(), ["Group A", "Group B", "Group C"])
        self.assertEqual(table.baseline_group_name(), "Group A")
        self.assertEqual([_cell(table, 0, g) for g in range(3)], ["10", "20", "30"])

    def test_a_saved_table_keeps_a_choice_and_only_a_choice(self) -> None:
        chosen = self._table()
        self._fill(chosen, [[10, 20, 30]], [[10, 10, 10]])
        self._choose_control(chosen, 1)
        state = chosen.state()
        self.assertEqual((state["baseline"], state["baseline_chosen"]), (1, True))

        automatic = self._table()
        self._fill(automatic, [[10, 20, 30]], [[None, 10, 10]])
        state_automatic = automatic.state()
        self.assertEqual(
            (state_automatic["baseline"], state_automatic["baseline_chosen"]), (1, False)
        )

        opened = self._table()
        opened.restore_state(state)
        self._fill(opened, [[10, 20, 30]], [[10, 10, 10]])
        self.assertTrue(opened.control_group_chosen())
        self.assertEqual(opened.baseline_group_name(), "Group B")

        opened_automatic = self._table()
        opened_automatic.restore_state(state_automatic)
        self._fill(opened_automatic, [[10, 20, 30]], [[10, 10, 10]])
        self.assertFalse(opened_automatic.control_group_chosen())
        self.assertEqual(opened_automatic.baseline_group_name(), "Group A")

    def test_a_file_saved_before_keeps_its_control_group(self) -> None:
        # Files written before the choice was stored say only which group it was.
        state = self._table().state()
        state.pop("baseline_chosen")
        state["baseline"] = 2

        opened = self._table()
        opened.restore_state(state)
        self._fill(opened, [[10, 20, 30]], [[10, 10, 10]])

        self.assertTrue(opened.control_group_chosen())
        self.assertEqual(opened.baseline_group_name(), "Group C")


class TableSizeTests(TableCase):
    """Every measured row and lane is in the table: nothing is left out without a word."""

    def test_a_thirteenth_replicate_row_is_counted(self) -> None:
        rows = TYPED_REPLICATES_MAX + 1
        target = [[10, 10]] * (rows - 1) + [[10, 100]]     # the last row differs
        loading = [[10, 10]] * rows
        table = self._table()

        self._fill(table, target, loading)

        self.assertEqual(table.table_dimensions(), (2, rows))
        summary = self._summary(table)
        self.assertEqual(int(summary.loc["Group B", "Valid Replicates"]), rows)
        self.assertAlmostEqual(
            float(summary.loc["Group B", "Normalized Mean"]), (rows - 1 + 10) / rows, places=12
        )
        self.assertEqual(_cell(table, (rows - 1) * 3, 1), "100")
        # The size fields show the real size, also when it is above what can be typed.
        self.assertEqual(table._replicates_spin.value(), rows)
        self.assertEqual(table._samples_spin.value(), 2)

    def test_a_twenty_fifth_lane_is_a_group(self) -> None:
        lanes = TYPED_GROUPS_MAX + 1
        table = self._table()

        self._fill(table, [[float(index + 1) for index in range(lanes)]], [[1.0] * lanes])

        self.assertEqual(table.table_dimensions(), (lanes, 1))
        summary = self._summary(table)
        self.assertEqual(len(summary), lanes)
        self.assertEqual(float(summary["Normalized Mean"].iloc[-1]), float(lanes))
        self.assertEqual(table._samples_spin.value(), lanes)

    def test_a_saved_table_comes_back_whole(self) -> None:
        rows = TYPED_REPLICATES_MAX + 3
        table = self._table()
        self._fill(table, [[10, 20]] * rows, [[10, 10]] * rows)
        table._auto_fill_checkbox.setChecked(False)     # the values are now the table's own
        state = table.state()

        opened = self._table()
        opened.restore_state(state)

        self.assertEqual(opened.table_dimensions(), (2, rows))
        self.assertEqual(_cell(opened, (rows - 1) * 3, 1), "20")

    def test_a_table_typed_by_hand_is_sized_as_before(self) -> None:
        table = self._table()

        self.assertEqual(table._samples_spin.maximum(), TYPED_GROUPS_MAX)
        self.assertEqual(table._replicates_spin.maximum(), TYPED_REPLICATES_MAX)


class ChartRecordTests(TableCase):
    """The analysis record holds the values the chart was made from, typed ones included."""

    def test_the_record_holds_the_numbers_of_the_workbook(self) -> None:
        table = self._table(samples=3, replicates=2)
        self._fill(table, [[10, 21, 30], [12, 18, 0]], [[10, 10, None], [11, 9, 10]])

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.xlsx"
            table.export_table_xlsx(path)
            tables = {
                key: sheet_table(path, title) for key, title in (
                    ("target", "Target band intensity"), ("divided_by", "Divided by: "),
                    ("ratio", "Ratio: "), ("relative_to_control", "Chart values"),
                )
            }
            groups = sheet_table(path, "Chart summary")
        records = table.last_chart_records()

        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["control_group"], "Group A")
        self.assertEqual(record["control_group_is"], CONTROL_AUTOMATIC)
        self.assertEqual(record["groups"], ["Group A", "Group B", "Group C"])
        self.assertEqual(record["target"], [[10.0, 21.0, 30.0], [12.0, 18.0, 0.0]])
        self.assertEqual(record["divided_by_values"], [[10.0, 10.0, None], [11.0, 9.0, 10.0]])
        self.assertEqual(record["typed_over"], [])
        # Every point of the chart is in the sheet, and no other ratio is.
        self.assertEqual(len(record["points"]), int(tables["ratio"].iloc[:, 1:].notna().values.sum()))
        for point in record["points"]:
            column = 1 + record["groups"].index(point["group"])
            for key, frame in tables.items():
                self.assertAlmostEqual(
                    point[key], float(frame.iloc[point["replicate"] - 1, column]), delta=1e-12, msg=key
                )
        self.assertEqual(len(record["summary"]), len(groups))
        for group, (_index, row) in zip(record["summary"], groups.iterrows()):
            self.assertIn(group["group"], row["Group"])
            self.assertEqual(group["n"], row["n"])
            for key, column in (
                ("mean", "Mean"), ("sd", "SD"), ("sem", "SEM"),
            ):
                if group[key] is None:
                    self.assertTrue(pd.isna(row[column]), key)
                else:
                    self.assertAlmostEqual(group[key], float(row[column]), delta=1e-12, msg=key)
        # Every relative value can be worked out again from the record alone.
        control = record["control_group_mean_ratio"]
        for point in record["points"]:
            self.assertAlmostEqual(point["ratio"], point["target"] / point["divided_by"], places=12)
            self.assertAlmostEqual(point["relative_to_control"], point["ratio"] / control, places=12)

    def test_a_group_without_a_ratio_is_in_the_record_with_no_mean(self) -> None:
        table = self._table(samples=2)
        self._fill(table, [[10, 20]], [[10, None]])

        record = table.chart_record()

        self.assertEqual(
            [(group["group"], group["n"], group["mean"]) for group in record["summary"]],
            [("Group A", 1, 1.0), ("Group B", 0, None)],
        )
        self.assertEqual(record["summary"][1]["note"], NO_VALID_RATIO_NOTE)
        self.assertIsNone(record["summary"][0]["note"])
        self.assertEqual([point["group"] for point in record["points"]], ["Group A"])

    def test_cells_can_still_be_typed_in_while_the_table_follows_the_images(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[10, 10, 10]])

        self.assertTrue(table.auto_fill_enabled())
        self.assertTrue(table._table.item(0, 3).flags() & Qt.ItemFlag.ItemIsEditable)

    def test_a_value_typed_over_a_measured_one_is_named_with_both_values(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20.456, 30]], [[10, 10, 10]])
        self.assertEqual(table.typed_over(), [])

        table._table.item(0, 3).setText("50")
        table._auto_figure_timer.stop()
        table.auto_generate_figure()

        self.assertEqual(table.typed_over(), [{
            "replicate": 1, "group": "Group B", "row": "target", "measured": 20.456, "used": 50.0,
        }])
        record = table.chart_record()
        self.assertTrue(record["values_from"].startswith("the images"))
        self.assertEqual(record["target"], [[10.0, 50.0, 30.0]])
        self.assertEqual(record["points"][1]["relative_to_control"], 5.0)
        self.assertEqual(record["typed_over"], table.typed_over())

        # As before, the next measurement writes the measured value back.
        self._fill(table, [[10, 20.456, 30]], [[10, 10, 10]])
        self.assertEqual(table.typed_over(), [])
        self.assertEqual(_cell(table, 0, 1), "20.46")

    def test_an_emptied_cell_and_a_filled_gap_are_typed_over_too(self) -> None:
        table = self._table()
        self._fill(table, [[10, 20, 30]], [[10, None, 10]])

        table._table.item(0, 2).setText("")      # a measured value taken out
        table._table.item(1, 3).setText("4")     # a value put where no box was

        self.assertEqual(
            [(cell["group"], cell["row"], cell["measured"], cell["used"]) for cell in table.typed_over()],
            [("Group A", "target", 10.0, None), ("Group B", "divided by", None, 4.0)],
        )

    def test_a_table_typed_by_hand_says_so(self) -> None:
        table = self._table(samples=2)
        table._auto_fill_checkbox.setChecked(False)
        for row, values in ((0, ("10", "30")), (1, ("5", "5"))):
            for group, text in enumerate(values):
                table._table.item(row, 2 + group).setText(text)
        table._auto_figure_timer.stop()
        table.auto_generate_figure()

        record = table.chart_record()

        self.assertTrue(record["values_from"].startswith("typed by hand"))
        self.assertEqual(record["typed_over"], [])
        self.assertEqual(record["target"], [[10.0, 30.0]])
        self.assertEqual([group["mean"] for group in record["summary"]], [1.0, 3.0])


if __name__ == "__main__":
    unittest.main()
