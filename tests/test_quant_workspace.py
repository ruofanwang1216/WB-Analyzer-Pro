"""Quantify & Plot workspace: the data table, its chart and window-level behaviour."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import pandas as pd
from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QKeySequence, QMouseEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QToolButton, QWidget

from core.quant_session import (
    METRIC_MEAN, METRIC_NET, METRIC_RAW, REFERENCE_NONE, ROLE_LOADING, ROLE_TARGET,
)
from utils.i18n import LANG_EN, LANG_ZH_CN
from gui.figure_generation import (
    CHART_NEEDS_A_CONTROL_ABOVE_ZERO, CHART_NEEDS_A_PARTNER,
    CHART_NEEDS_A_TARGET, CHART_NEEDS_TYPED_PAIR, CHART_RELATIVE, DARK_BANDS_MEAN_NOTE,
    ColumnTableWindow,
)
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

    # ── With and without the loading control ──────────────────────────────────

    @staticmethod
    def _names(
        *, reference: str | None = None, unnormalized: bool = False,
        choices: list[tuple[str, str, str]] | None = None,
    ) -> dict:
        """What ``QuantSession.describe()`` says of a target without a name."""
        return {
            "id": "target:", "name": "", "reference": reference, "reference_name": "",
            "reference_role": ROLE_LOADING if reference else None,
            "unnormalized": unnormalized, "divided": reference is not None,
            "choices": choices or [],
        }

    @staticmethod
    def _placeholder(table: ColumnTableWindow) -> str:
        return table._figure_preview_host.findChild(QLabel, "chartPlaceholder").text()

    @staticmethod
    def _labels(table: ColumnTableWindow) -> list[str]:
        return [table._table.item(row, 1).text() for row in range(3)]

    def test_a_target_row_alone_is_charted_as_measured(self) -> None:
        table = self._table()

        table.set_measured_rows(_measured([[10, 20, 30]], [None]), self._names())

        self.assertTrue(table.has_generated_figure())
        self.assertEqual(self._labels(table), ["Target", "—", "Relative"])
        # Relative to the control group (the first group): no loading control in it.
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "2", "3"])
        # Nothing to choose from: the chooser is greyed and the line says why.
        combo = table._divide_combo
        self.assertFalse(combo.isHidden())
        self.assertFalse(combo.isEnabled())
        self.assertEqual([combo.itemText(i) for i in range(combo.count())], ["Nothing"])
        self.assertFalse(table._divide_note.isHidden())
        self.assertEqual(table._divide_note.text(), "No loading control measured")

    def test_divide_by_under_the_table_offers_the_loading_control_and_nothing(self) -> None:
        table = self._table()
        loading = [("loading:", ROLE_LOADING, "")]
        table.set_measured_rows(
            _measured([[10, 20, 30]], [[5, 5, 5]]),
            self._names(reference="loading:", choices=loading),
        )
        combo = table._divide_combo

        self.assertTrue(combo.isEnabled())
        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())], ["Loading control", "Nothing"]
        )
        self.assertEqual(combo.currentText(), "Loading control")
        self.assertTrue(table._divide_note.isHidden())
        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])

        seen: list[tuple[str, str]] = []
        table.referenceChanged.connect(lambda *args: seen.append(args))
        combo.setCurrentIndex(combo.findText("Nothing"))
        QTest.qWait(20)

        # The session is asked; the table is filled again with what it then says.
        self.assertEqual(seen, [("target:", REFERENCE_NONE)])
        table.set_measured_rows(
            _measured([[10, 20, 30]], [None]), self._names(unnormalized=True, choices=loading)
        )
        QTest.qWait(20)
        combo = table._divide_combo
        self.assertEqual(combo.currentText(), "Nothing")
        self.assertTrue(combo.isEnabled())
        self.assertTrue(table._divide_note.isHidden())
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(self._labels(table), ["Target", "—", "Relative"])
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "2", "3"])
        self.assertEqual(seen, [("target:", REFERENCE_NONE)])     # filling asks nothing

    def test_divide_by_lists_proteins_by_their_names(self) -> None:
        table = self._table()
        names = self._names(reference="loading:gapdh", choices=[
            ("loading:gapdh", ROLE_LOADING, "GAPDH"), ("target:erk", ROLE_TARGET, "ERK"),
        ])
        names.update(name="pERK", reference_name="GAPDH")

        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]), names)
        combo = table._divide_combo

        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())], ["GAPDH", "ERK", "Nothing"]
        )
        self.assertEqual(combo.currentText(), "GAPDH")
        seen: list[tuple[str, str]] = []
        table.referenceChanged.connect(lambda *args: seen.append(args))
        combo.setCurrentIndex(1)
        QTest.qWait(20)
        self.assertEqual(seen, [("target:", "target:erk")])

    def test_divide_by_follows_the_display_language(self) -> None:
        table = self._table()
        loading = [("loading:", ROLE_LOADING, "")]
        table.set_measured_rows(
            _measured([[10, 20, 30]], [[5, 5, 5]]),
            self._names(reference="loading:", choices=loading),
        )

        table.set_language(LANG_ZH_CN)
        combo = table._divide_combo
        self.assertEqual(table._divide_label.text(), "除以")
        self.assertEqual([combo.itemText(i) for i in range(combo.count())], ["内参条带", "不除"])
        # Filled again in that language, the choice stays where it was.
        table.set_measured_rows(
            _measured([[10, 20, 30]], [[5, 5, 5]]),
            self._names(reference="loading:", choices=loading),
        )
        self.assertEqual(table._divide_combo.currentText(), "内参条带")

        table.set_language(LANG_EN)
        combo = table._divide_combo
        self.assertEqual(table._divide_label.text(), "Divide by")
        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())], ["Loading control", "Nothing"]
        )

    def test_a_table_typed_by_hand_has_no_divide_by_and_needs_both_rows(self) -> None:
        table = self._table()
        table.set_measured_rows(_measured([[10, 20, 30]], [None]), self._names())
        self.assertTrue(table.has_generated_figure())

        table._auto_fill_checkbox.setChecked(False)

        self.assertTrue(table._divide_combo.isHidden())
        self.assertTrue(table._divide_note.isHidden())
        # As it always was: typed by hand, a target is divided by the row under it.
        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])
        self.assertFalse(table.has_generated_figure())
        self.assertEqual(self._placeholder(table), CHART_NEEDS_TYPED_PAIR)

    def test_a_restored_hand_typed_table_is_divided_whatever_was_shown_before(self) -> None:
        table = self._table()
        table.set_measured_rows(_measured([[10, 20, 30]], [None]), self._names())
        self.assertEqual(self._labels(table), ["Target", "—", "Relative"])

        # An experiment with a table typed by hand is opened in the same window.
        table.restore_state({
            "follow_images": False, "groups": 3, "replicates": 1,
            "values": [[0, 0, 0, "10"], [0, 0, 1, "40"], [0, 1, 0, "5"], [0, 1, 1, "10"]],
        })

        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])
        self.assertTrue(table.has_generated_figure())
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "2", ""])
        self.assertTrue(table._divide_combo.isHidden())

    def test_measured_rows_without_a_description_are_divided_as_before(self) -> None:
        table = self._table()

        table.set_measured_rows(_measured([[10, 20, 30]], [None]))

        self.assertFalse(table.has_generated_figure())
        self.assertEqual(self._labels(table), ["Target", "Loading", "Ratio"])
        self.assertTrue(table._divide_combo.isHidden())

    def test_the_empty_chart_says_what_it_waits_for(self) -> None:
        table = self._table()
        loading = [("loading:", ROLE_LOADING, "")]

        # Nothing measured yet.
        table.set_measured_rows(_measured([None], [[5, 5, 5]]), self._names())
        self.assertEqual(self._placeholder(table), CHART_NEEDS_A_TARGET)

        # A target that is divided, and no lane with both values.
        table.set_measured_rows(
            _measured([[10, 20, 30]], [None]), self._names(reference="loading:", choices=loading)
        )
        self.assertFalse(table.has_generated_figure())
        self.assertEqual(self._placeholder(table), CHART_NEEDS_A_PARTNER)

        # Values to draw, and nothing to show them relative to.
        table.set_measured_rows(_measured([[10, 20, 30]], [None]), self._names())
        table.set_undivided_chart(CHART_RELATIVE)
        table.set_measured_rows(_measured([[0, 20, 30]], [None]), self._names())
        self.assertFalse(table.has_generated_figure())
        self.assertEqual(self._placeholder(table), CHART_NEEDS_A_CONTROL_ABOVE_ZERO)

    # ── What the bars of a target that is not divided show ───────────────────

    @staticmethod
    def _alone(means=((101.0, 102.0, 104.0),), *, dark: bool = False, target=((10, 20, 30),)) -> dict:
        """One target row and no loading control, with the mean of each of its boxes."""
        measured = _measured([list(line) for line in target], [None] * len(target))
        if means is not None:
            measured["box_values"] = {
                "net": [list(line) for line in target],
                "raw": [[v and v + 1000 for v in line] for line in target],
                "mean": [list(line) for line in means],
            }
        measured["dark_bands"] = dark
        return measured

    @staticmethod
    def _bars(table: ColumnTableWindow) -> list[float]:
        return [row["mean"] for row in table.chart_record()["summary"]]

    @staticmethod
    def _y_axis(table: ColumnTableWindow) -> list[str]:
        combo = table._y_axis_combo
        return [combo.itemText(i) for i in range(combo.count())]

    def _choose(self, table: ColumnTableWindow, text: str) -> None:
        combo = table._y_axis_combo
        combo.setCurrentIndex(combo.findText(text))
        QTest.qWait(20)

    def test_a_target_alone_is_charted_by_its_volume_as_measured(self) -> None:
        table = self._table()

        table.set_measured_rows(self._alone(), self._names())

        self.assertEqual(table.chart_shows(), METRIC_NET)
        self.assertEqual(self._y_axis(table), ["Net volume", "Raw volume", "Mean", "Relative"])
        self.assertEqual(table._y_axis_combo.currentText(), "Net volume")
        self.assertEqual(self._bars(table), [10.0, 20.0, 30.0])
        self.assertEqual(table._figure_style_config.y_title, "Net volume (a.u.)")
        self.assertEqual(table.chart_record()["chart_shows"], "net")

    def test_the_y_axis_can_show_the_mean_of_each_box(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())

        self._choose(table, "Mean")

        self.assertEqual(table.chart_shows(), METRIC_MEAN)
        self.assertEqual(table._y_axis_combo.currentText(), "Mean")
        self.assertEqual(self._bars(table), [101.0, 102.0, 104.0])
        self.assertEqual(table._figure_style_config.y_title, "Mean pixel intensity (a.u.)")
        self.assertEqual(table.chart_record()["chart_shows"], "mean")
        # The data table is what it was: the volume, and it relative to the control group.
        self.assertEqual([_cell(table, 0, g) for g in range(3)], ["10", "20", "30"])
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "2", "3"])
        # Light bands: nothing to warn of.
        self.assertIsNone(table._figure_preview_host.findChild(QLabel, "chartDarkBandsNote"))

    def test_the_y_axis_can_show_the_volume_or_relative_values_instead(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())

        self._choose(table, "Relative")
        self.assertEqual(table.chart_shows(), CHART_RELATIVE)
        self.assertEqual(self._bars(table), [1.0, 2.0, 3.0])
        self.assertEqual(table._figure_style_config.y_title, "Relative Protein Level")
        self.assertEqual(table._y_axis_combo.currentText(), "Relative")

        self._choose(table, "Mean")
        self.assertEqual(self._bars(table), [101.0, 102.0, 104.0])
        self._choose(table, "Net volume")
        self.assertEqual(self._bars(table), [10.0, 20.0, 30.0])
        # The choice outlives new measurements.
        self._choose(table, "Relative")
        table.set_measured_rows(self._alone(target=((10, 30, 50),)), self._names())
        self.assertEqual(self._bars(table), [1.0, 3.0, 5.0])

    def test_the_mean_of_replicates_is_the_mean_of_their_box_means(self) -> None:
        table = self._table()

        table.set_measured_rows(
            self._alone(((100.0, 110.0, 120.0), (104.0, 118.0, None)),
                        target=((10, 20, 30), (12, 22, None))),
            self._names(),
        )
        self._choose(table, "Mean")

        self.assertEqual(self._bars(table), [102.0, 114.0, 120.0])
        self.assertEqual([row["n"] for row in table.chart_record()["summary"]], [2, 2, 1])

    def test_a_chart_of_means_says_so_on_dark_bands(self) -> None:
        table = self._table()

        table.set_measured_rows(self._alone(dark=True), self._names())
        self._choose(table, "Mean")
        note = table._figure_preview_host.findChild(QLabel, "chartDarkBandsNote")
        self.assertEqual(note.text(), DARK_BANDS_MEAN_NOTE)

        self._choose(table, "Net volume")
        self.assertIsNone(table._figure_preview_host.findChild(QLabel, "chartDarkBandsNote"))

    def test_the_chart_and_the_table_choose_their_values_separately(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())
        self._choose(table, "Raw volume")
        self.assertEqual(self._bars(table), [1010.0, 1020.0, 1030.0])
        self.assertEqual(table._figure_style_config.y_title, "Raw volume (a.u.)")
        self.assertEqual([_cell(table, 0, g) for g in range(3)], ["10", "20", "30"])

        # The table goes over to Mean: the chart keeps its choice, Relative follows the table.
        seen: list[str] = []
        table.metricChanged.connect(seen.append)
        table._metric_combo.setCurrentIndex(table._metric_combo.findText("Mean"))
        self.assertEqual(seen, ["mean"])
        table.set_measured_rows(self._alone(target=((100, 150, 200),)), self._names())
        self.assertEqual(table.chart_shows(), METRIC_RAW)
        self.assertEqual([_cell(table, 2, g) for g in range(3)], ["1", "1.5", "2"])
        self._choose(table, "Relative")
        self.assertEqual(self._bars(table), [1.0, 1.5, 2.0])

    def test_net_volume_is_the_default_of_the_table_and_of_the_chart(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())
        self.assertEqual(table._metric_combo.currentText(), "Net volume")
        self.assertEqual(table._y_axis_combo.currentText(), "Net volume")
        # Another value in the table leaves the chart at its default.
        table._metric_combo.setCurrentIndex(table._metric_combo.findText("Mean"))
        means = self._alone()
        means["target"] = means["box_values"]["mean"]
        table.set_measured_rows(means, self._names())
        self.assertEqual(table._y_axis_combo.currentText(), "Net volume")
        self.assertEqual(self._bars(table), [10.0, 20.0, 30.0])

        state = table.state()
        self.assertEqual((state["metric"], state["undivided_chart"]), ("mean", "net"))
        # Saved by a build of Dec 25 2026 without a choice: the value of the table.
        for saved in ("measured", None):
            other = self._table()
            other.restore_state({**state, "undivided_chart": saved})
            other.set_measured_rows(means, self._names())
            self.assertEqual(other.chart_shows(), METRIC_MEAN)

    def test_a_typed_cell_takes_the_chart_and_its_export_to_the_value_of_the_table(self) -> None:
        table = self._table()
        table._metric_combo.setCurrentIndex(table._metric_combo.findText("Raw volume"))
        table.set_measured_rows(self._alone(), self._names())
        self.assertEqual(table.undivided_chart(), METRIC_NET)

        table._table.item(0, 2).setText("55")

        self.assertEqual(table.chart_shows(), METRIC_RAW)
        self.assertEqual(table.undivided_chart(), METRIC_RAW)

    def test_the_question_marks_explain_every_value(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())
        table.show()
        table._figure_preview_host.show()
        buttons = [
            place.findChild(QToolButton, "value_help_btn")
            for place in (table._metric_combo.parentWidget(), table._figure_preview_host)
        ]
        self.assertEqual(len(set(buttons) - {None}), 2)     # beside Values and beside Y axis

        for button in buttons:
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            popup = button._popup
            self.assertTrue(popup.isVisible())
            for name in self._y_axis(table):
                self.assertIn(f"<b>{name}</b>", popup.text())
            self.assertEqual(popup.text().count("Background included."), 2)
            self.assertEqual(popup.text().count("Background removed."), 1)
            button.close_help()

        table.set_language(LANG_ZH_CN)
        self.assertIn("<b>净体积</b>", buttons[0].help_html())
        self.assertNotIn("Background", buttons[0].help_html())
        self.assertEqual(table._metric_combo.toolTip(), "")

    def test_the_note_of_a_question_mark_closes_at_once(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())
        table.show()
        table._figure_preview_host.show()
        for place in (table._metric_combo.parentWidget(), table._figure_preview_host):
            button = place.findChild(QToolButton, "value_help_btn")

            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            popup = button._popup
            # Inside the app's window: a window of its own kept every click on macOS.
            self.assertFalse(popup.isWindow())
            self.assertTrue(popup.isVisible())
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)     # the "?" again
            self.assertFalse(button.help_is_open())

            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            QTest.keyClick(table, Qt.Key.Key_Escape)
            self.assertFalse(button.help_is_open())

            # A click elsewhere closes it, and that click still does its work.
            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            cells = table._table
            cells.setCurrentCell(-1, -1)
            QTest.mouseClick(
                cells.viewport(), Qt.MouseButton.LeftButton,
                pos=cells.visualItemRect(cells.item(0, 2)).center(),
            )
            self.assertFalse(button.help_is_open())
            self.assertEqual((cells.currentRow(), cells.currentColumn()), (0, 2))

            QTest.mouseClick(button, Qt.MouseButton.LeftButton)
            QTest.mouseClick(button._popup, Qt.MouseButton.LeftButton)   # on the note itself
            self.assertFalse(button.help_is_open())

    def test_a_ratio_of_means_on_dark_bands_says_so(self) -> None:
        table = self._table()
        measured = _measured([[10, 20, 30]], [[5, 5, 5]])
        measured["dark_bands"] = True
        names = self._names(reference="loading:", choices=[("loading:", ROLE_LOADING, "")])
        table.set_measured_rows(measured, names)
        self.assertIsNone(table._figure_preview_host.findChild(QLabel, "chartDarkBandsNote"))

        table._metric_combo.setCurrentIndex(table._metric_combo.findText("Mean"))
        table.set_measured_rows(measured, names)
        note = table._figure_preview_host.findChild(QLabel, "chartDarkBandsNote")
        self.assertEqual(note.text(), DARK_BANDS_MEAN_NOTE)

    def test_net_volumes_on_the_chart_keep_their_blank_mark(self) -> None:
        table = self._table()
        measured = {**self._alone(), "net_below_blank": [[True, False, False]]}
        table._metric_combo.setCurrentIndex(table._metric_combo.findText("Mean"))
        table.set_measured_rows(measured, self._names())
        self._choose(table, "Raw volume")
        self.assertFalse(any(table._blank_marks))

        self._choose(table, "Net volume")
        self.assertEqual(table._blank_marks, ["all", "", ""])
        table.set_blank_mark_shown(False)
        self.assertFalse(any(table._blank_marks))

    def test_without_box_means_the_volume_is_charted(self) -> None:
        table = self._table()

        table.set_measured_rows(self._alone(means=None), self._names())

        self.assertEqual(table.chart_shows(), METRIC_NET)
        self.assertEqual(self._y_axis(table), ["Net volume", "Relative"])
        self.assertEqual(self._bars(table), [10.0, 20.0, 30.0])

    def test_a_divided_target_has_no_y_axis_choice(self) -> None:
        table = self._table()
        measured = _measured([[10, 20, 30]], [[5, 5, 5]])
        measured["box_values"] = {"mean": [[101.0, 102.0, 104.0]]}

        table.set_measured_rows(
            measured, self._names(reference="loading:", choices=[("loading:", ROLE_LOADING, "")])
        )

        self.assertIsNone(table._y_axis_combo)
        self.assertEqual(table.chart_shows(), CHART_RELATIVE)
        self.assertEqual(self._bars(table), [1.0, 2.0, 3.0])
        self.assertEqual(table._figure_style_config.y_title, "Relative Protein Level")

    def test_relative_is_refused_when_the_control_group_is_zero(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(target=((0, 20, 30),)), self._names())
        self.assertTrue(table.has_generated_figure())

        self._choose(table, "Relative")

        self.assertTrue(table.has_generated_figure())
        self.assertEqual(table.chart_shows(), METRIC_NET)
        self.assertEqual(table._y_axis_combo.currentText(), "Net volume")

    def test_every_kind_of_value_keeps_its_own_axis_range(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())
        self._choose(table, "Mean")
        cfg = table._figure_style_config
        cfg.y_auto, cfg.y_min, cfg.y_max = False, 90.0, 110.0
        table._on_style_config_changed()

        self._choose(table, "Relative")
        cfg = table._figure_style_config
        self.assertTrue(cfg.y_auto)
        self.assertIsNone(cfg.y_max)

        self._choose(table, "Mean")
        cfg = table._figure_style_config
        self.assertEqual((cfg.y_auto, cfg.y_min, cfg.y_max), (False, 90.0, 110.0))

    def test_the_y_axis_choice_is_kept_with_the_table(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())
        self._choose(table, "Mean")
        state = table.state()
        self.assertEqual(state["undivided_chart"], "mean")

        other = self._table()
        other.restore_state(state)
        other.set_measured_rows(self._alone(), self._names())
        self.assertEqual(other.chart_shows(), METRIC_MEAN)

        # A table saved before the choice existed showed relative values, and still does.
        old = {key: value for key, value in state.items()
               if key not in ("undivided_chart", "axis_scale", "axis_ranges")}
        older = self._table()
        older.restore_state(old)
        older.set_measured_rows(self._alone(), self._names())
        self.assertEqual(older.chart_shows(), CHART_RELATIVE)
        self.assertEqual(self._bars(older), [1.0, 2.0, 3.0])

    def test_the_y_axis_chooser_follows_the_display_language(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())

        table.set_language(LANG_ZH_CN)
        self.assertEqual(self._y_axis(table), ["净体积", "原始体积", "平均灰度", "相对值"])
        table.set_language(LANG_EN)
        self.assertEqual(self._y_axis(table), ["Net volume", "Raw volume", "Mean", "Relative"])

    def test_the_workbook_of_a_chart_of_means_holds_the_means(self) -> None:
        table = self._table()
        table.set_measured_rows(self._alone(), self._names())
        self._choose(table, "Mean")

        detail, summary = table._build_figure_export_frames()

        self.assertEqual(list(detail["Mean pixel value of the box"]), [101.0, 102.0, 104.0])
        self.assertEqual(list(summary["Mean"]), [101.0, 102.0, 104.0])
        self.assertTrue(all(
            text.startswith("Mean pixel value of the box") for text in summary["Shown on the chart"]
        ))
        self.assertNotIn("Normalized Mean", summary.columns)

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
        table._negative_btn.click()            # Choose control group, then its header
        table._on_group_header_clicked(1)

        table.set_measured_rows(_measured([[10, 20, 30, 40]], [[5, 5, 5, 5]]))

        self.assertEqual(table.group_names()[:2], ["Group A", "Drug"])
        self.assertEqual(table._negative_control_group_index, 1)
        self.assertTrue(table.control_group_chosen())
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

    # ── Editing the chart's texts in place ────────────────────────────────────

    def _chart(self, table: ColumnTableWindow):
        """The drawn chart of a table with a target ÷ loading pair."""
        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]))
        plot = table._preview_plot
        plot.resize(plot.preferred_size())
        plot.grab()   # painting places the texts that can be clicked
        return plot

    @staticmethod
    def _double_click(plot, point: QPoint) -> None:
        scale = plot.display_scale()
        position = QPointF(point.x() * scale, point.y() * scale)
        plot.mouseDoubleClickEvent(QMouseEvent(
            QEvent.Type.MouseButtonDblClick, position, plot.mapToGlobal(position),
            Qt.MouseButton.LeftButton, Qt.MouseButton.LeftButton, Qt.KeyboardModifier.NoModifier,
        ))

    def test_double_click_on_a_group_name_renames_it_in_chart_and_table(self) -> None:
        table = self._table()
        plot = self._chart(table)
        seen: list[bool] = []
        table.groupNamesChanged.connect(lambda: seen.append(True))
        opened: list[str] = []
        plot.openControlPanel.connect(opened.append)

        centre = plot._group_label_polys[1].boundingRect().center().toPoint()
        self._double_click(plot, centre)

        self.assertTrue(plot.is_editing_text())
        self.assertEqual(plot._text_editor.text(), "Group B")
        self.assertEqual(opened, [])          # the settings window stays shut
        plot._text_editor.setText("Drug")
        plot._commit_text_edit()

        self.assertEqual(table.group_names(), ["Group A", "Drug", "Group C"])
        self.assertEqual(table._table.horizontalHeaderItem(3).text(), "Drug")
        self.assertEqual(table._preview_plot._group_names[1], "Drug")
        self.assertEqual(seen, [True])

    def test_renaming_in_the_table_header_renames_the_group_on_the_chart(self) -> None:
        table = self._table()
        self._chart(table)

        table._begin_inline_header_edit(0)
        table._header_editor.setText("Control")
        table._commit_header_edit()

        self.assertEqual(table._preview_plot._group_names, ["Control", "Group B", "Group C"])

    def test_double_click_on_the_y_title_edits_it_in_place(self) -> None:
        table = self._table()
        plot = self._chart(table)

        self._double_click(plot, plot._y_title_hit_rect.center())
        self.assertEqual(plot._text_editor.text(), "Relative Protein Level")
        plot._text_editor.setText("pERK / GAPDH")
        plot._commit_text_edit()

        self.assertFalse(plot.is_editing_text())
        self.assertEqual(table._figure_style_config.y_title, "pERK / GAPDH")
        # The title stays when the measurements are refreshed.
        table.set_measured_rows(_measured([[10, 20, 31]], [[5, 5, 5]]))
        self.assertEqual(table._figure_style_config.y_title, "pERK / GAPDH")

    def test_empty_x_title_shows_a_hint_that_can_be_double_clicked(self) -> None:
        table = self._table()
        plot = self._chart(table)
        self.assertEqual(table._figure_style_config.x_title, "")
        self.assertFalse(plot._x_title_hit_rect.isNull())
        # The stand-in keeps the title's place on screen only, never in the export.
        on_screen = plot.preferred_size()
        size_without_title = plot.preferred_size(for_export=True)
        self.assertGreater(on_screen.height(), size_without_title.height())

        self._double_click(plot, plot._x_title_hit_rect.center())
        self.assertEqual(plot._text_editor.text(), "")
        plot._text_editor.setText("Treatment")
        plot._commit_text_edit()

        self.assertEqual(table._figure_style_config.x_title, "Treatment")
        self.assertEqual(plot.preferred_size(for_export=True), on_screen)

    def test_escape_and_an_emptied_group_name_change_nothing(self) -> None:
        table = self._table()
        plot = self._chart(table)

        plot.begin_text_edit("y_title")
        plot._text_editor.setText("Something else")
        QTest.keyClick(plot._text_editor, Qt.Key.Key_Escape)
        self.assertFalse(plot.is_editing_text())
        self.assertEqual(table._figure_style_config.y_title, "Relative Protein Level")

        plot.begin_text_edit("group", 0)
        plot._text_editor.setText("   ")
        plot._commit_text_edit()
        self.assertEqual(table.group_names()[0], "Group A")

    def test_double_click_elsewhere_still_opens_the_chart_settings(self) -> None:
        table = self._table()
        plot = self._chart(table)
        opened: list[str] = []
        plot.openControlPanel.disconnect()
        plot.openControlPanel.connect(opened.append)

        self._double_click(plot, plot._plot_rect_cache.center())

        self.assertFalse(plot.is_editing_text())
        self.assertIn("general", opened)

    def test_value_choice_is_net_by_default_and_reports_a_change(self) -> None:
        table = self._table()
        seen: list[str] = []
        table.metricChanged.connect(seen.append)

        self.assertEqual(table.value_metric(), "net")
        table._metric_combo.setCurrentIndex(1)

        self.assertEqual(seen, ["raw"])
        self.assertEqual(table.value_metric(), "raw")

    def test_the_value_chooser_is_drawn_like_the_two_number_fields_beside_it(self) -> None:
        table = self._table()
        chooser, groups = table._metric_combo, table._samples_spin
        table.show()
        self._app.processEvents()

        self.assertEqual(chooser.height(), groups.height())
        self.assertEqual(chooser.height(), table._replicates_spin.height())
        for rule in ("background-color", "border: 1px solid", "border-radius", "font-size: 13px", "font-weight: 600"):
            self.assertIn(rule, chooser.styleSheet())
            self.assertIn(rule, groups.styleSheet())
        self.assertIn("chevron-down", chooser.styleSheet())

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

    def test_the_workbook_uses_the_names_shown_on_screen(self) -> None:
        # One name per thing: the second column is "Role" and the third row
        # "Ratio" as in the data table, and the group everything is divided by
        # is the "Control group" as on the chart.
        table = self._table()
        table.set_measured_rows(_measured([[10, 20, 30]], [[5, 5, 5]]))
        table._auto_figure_timer.stop()
        self.assertTrue(table.auto_generate_figure())

        self.assertEqual(table._table.horizontalHeaderItem(1).text(), "Role")
        self.assertEqual(table._negative_btn.text(), "Choose control group")

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "out.xlsx"
            table.export_table_xlsx(path)
            data = pd.read_excel(path, sheet_name="Data table")
            calculations = pd.read_excel(path, sheet_name="Figure Calculations")

        self.assertEqual(list(data.columns[:2]), ["Replicate", "Role"])
        self.assertEqual(
            list(data["Role"]), ["Target band", "Loading control", "Ratio"]
        )
        self.assertIn("Control group", calculations.columns)
        self.assertIn("Control group mean (Target/Loading)", calculations.columns)
        for old_name in ("Band Type", "Negative Control Group", "Baseline Mean (Target/Loading)"):
            self.assertNotIn(old_name, list(data.columns) + list(calculations.columns))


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
