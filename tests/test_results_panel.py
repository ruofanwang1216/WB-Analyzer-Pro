"""Band rows panel: one line per measured row of bands, with its role and cautions."""
from __future__ import annotations

import unittest

from PySide6.QtWidgets import QApplication, QComboBox

from core.quant_session import ROLE_IGNORE, ROLE_LOADING, ROLE_TARGET, QuantSession
from gui.results_panel import ResultsPanel
from utils.i18n import LANG_ZH_CN


def _row(values: list[float], saturated: dict[int, int] | None = None) -> list[dict]:
    saturated = saturated or {}
    return [
        {
            "lane": lane, "Area": 40, "Mean": value / 40, "Min": 1, "Max": 9,
            "IntDen": value + 80.0, "Net IntDen": value, "Background": 2.0,
            "Saturated": saturated.get(lane, 0),
        }
        for lane, value in enumerate(values, start=1)
    ]


class ResultsPanelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.panel = ResultsPanel()
        self.addCleanup(self.panel.close)
        self.session = QuantSession()
        self.session.set_image_rows(
            "/data/blot.tif", "blot.tif", [_row([10, 20, 30]), _row([5, 5, 5], {2: 4, 3: 1})]
        )

    def _role(self, row: int) -> str:
        combo = self.panel._rows_table.cellWidget(row, 2)
        self.assertIsInstance(combo, QComboBox)
        return combo.currentData()

    def test_empty_panel_explains_what_will_happen(self) -> None:
        self.assertEqual(self.panel.row_count(), 0)
        self.assertFalse(self.panel._empty_label.isHidden())
        self.assertTrue(self.panel._rows_table.isHidden())
        self.assertFalse(self.panel._details_btn.isEnabled())

    def test_each_band_row_gets_one_line_with_role_and_replicate(self) -> None:
        self.panel.show_session(self.session)

        table = self.panel._rows_table
        self.assertEqual(table.rowCount(), 2)
        self.assertTrue(table.item(0, 1).text().startswith("Row 1"))
        self.assertIn("blot.tif", table.item(0, 1).text())
        self.assertEqual([self._role(0), self._role(1)], [ROLE_TARGET, ROLE_LOADING])
        self.assertEqual([table.item(0, 3).text(), table.item(1, 3).text()], ["1", "1"])
        self.assertTrue(self.panel._empty_label.isHidden())

    def _numbered_session(self) -> QuantSession:
        """Two rows of nine boxes, numbered #1–#18 like the labels on the image."""
        session = QuantSession()
        rows = []
        for first in (1, 10):
            row = _row([10.0] * 9, {4: 2, 6: 1, 7: 1} if first == 10 else None)
            rows.append([dict(m, band=f"#{first + i}") for i, m in enumerate(row)])
        session.set_image_rows("/data/long_file_name_of_a_blot.tif", "long_file_name_of_a_blot.tif", rows)
        return session

    def test_each_line_says_which_boxes_on_the_image_are_its_row(self) -> None:
        self.panel.show_session(self._numbered_session())

        table = self.panel._rows_table
        self.assertEqual(table.item(0, 1).text(), "Row 1 (#1–#9) · long_file_name_of_a_blot.tif")
        self.assertEqual(table.item(1, 1).text(), "Row 2 (#10–#18) · long_file_name_of_a_blot.tif")
        self.assertIn("#10–#18", table.item(1, 1).toolTip())
        self.assertIn("long_file_name_of_a_blot.tif", table.item(1, 1).toolTip())

        self.panel.set_language(LANG_ZH_CN)
        self.assertEqual(table.item(1, 1).text(), "第 2 行（#10–#18）· long_file_name_of_a_blot.tif")

    def test_the_box_numbers_stay_readable_in_a_narrow_list(self) -> None:
        self.panel.show_session(self._numbered_session())
        table = self.panel._rows_table
        metrics = table.fontMetrics()

        self.panel.resize(600, 300)
        self.panel.show()
        self._app.processEvents()

        # The file name is cut short, never the numbers.
        self.assertGreaterEqual(
            table.columnWidth(1), metrics.horizontalAdvance("Row 2 (#10–#18) …")
        )
        # No sideways scrolling: the columns share the width that is there.
        total = sum(table.columnWidth(column) for column in range(table.columnCount()))
        self.assertLessEqual(total, table.viewport().width())
        # Check says it shorter; its tooltip has it in full.
        self.assertEqual(table.item(1, 5).text(), "Sat. lanes 4, 6–7")
        self.assertEqual(table.item(1, 5).toolTip(), "Saturated: lanes 4, 6–7")

        self.panel.resize(1100, 300)
        self._app.processEvents()

        self.assertEqual(table.item(1, 5).text(), "Saturated: lanes 4, 6–7")
        self.assertGreaterEqual(
            table.columnWidth(1), metrics.horizontalAdvance(table.item(1, 1).text())
        )

    def test_saturated_lanes_are_flagged_on_the_row_and_explained_below(self) -> None:
        self.panel.show_session(self.session)

        table = self.panel._rows_table
        self.assertEqual(table.item(0, 5).text(), "")
        self.assertEqual(table.item(1, 5).text(), "Saturated: lanes 2–3")
        self.assertFalse(self.panel._warning_label.isHidden())
        self.assertIn("blot.tif row 2 (lanes 2–3)", self.panel._warning_label.text())
        self.assertIn("shorter exposure", self.panel._warning_label.text())

    def test_picking_a_role_reports_the_row(self) -> None:
        self.panel.show_session(self.session)
        seen: list[tuple[str, int, str]] = []
        self.panel.roleChanged.connect(lambda *args: seen.append(args))

        self.panel._rows_table.cellWidget(1, 2).setCurrentIndex(2)

        self.assertEqual(seen, [("/data/blot.tif", 2, ROLE_IGNORE)])

    def test_the_cross_in_front_of_a_row_asks_for_that_row_to_be_deleted(self) -> None:
        self.panel.show_session(self.session)
        seen: list[tuple[str, int]] = []
        self.panel.rowDeleteRequested.connect(lambda *args: seen.append(args))

        button = self.panel._delete_button(1)
        self.assertFalse(button.icon().isNull())
        self.assertIn("Delete this band row", button.toolTip())
        button.click()

        self.assertEqual(seen, [("/data/blot.tif", 2)])

    def test_typing_a_protein_name_reports_the_row_and_refresh_does_not(self) -> None:
        self.panel.show_session(self.session)
        seen: list[tuple[str, int, str]] = []
        self.panel.nameChanged.connect(lambda *args: seen.append(args))

        self.panel._rows_table.item(0, 4).setText("  pERK ")
        self.session.set_name("/data/blot.tif", 1, "pERK")
        self.panel.show_session(self.session)

        self.assertEqual(seen, [("/data/blot.tif", 1, "pERK")])
        self.assertEqual(self.panel._rows_table.item(0, 4).text(), "pERK")

    def test_details_show_every_box_with_raw_background_and_net(self) -> None:
        self.panel.show_session(self.session)
        self.assertTrue(self.panel._details_table.isHidden())

        self.panel._details_btn.setChecked(True)

        details = self.panel._details_table
        self.assertFalse(details.isHidden())
        self.assertEqual(details.rowCount(), 6)
        headers = [details.horizontalHeaderItem(c).text() for c in range(details.columnCount())]
        for wanted in ("Raw volume (IntDen)", "Background (per px)", "Net volume (Net IntDen)", "Saturated pixels"):
            self.assertIn(wanted, headers)
        self.assertEqual(details.item(0, headers.index("Net volume (Net IntDen)")).text(), "10")
        frame = self.panel.records_dataframe()
        self.assertEqual(list(frame["Lane"]), [1, 2, 3, 1, 2, 3])

    def test_clear_returns_to_the_empty_state(self) -> None:
        self.panel.show_session(self.session)

        self.panel.clear()

        self.assertEqual(self.panel.row_count(), 0)
        self.assertTrue(self.panel._warning_label.isHidden())
        self.assertFalse(self.panel._empty_label.isHidden())

    def test_panel_is_translated(self) -> None:
        self.panel.show_session(self.session)

        self.panel.set_language(LANG_ZH_CN)

        self.assertNotEqual(self.panel._title.text(), "Band rows")
        self.assertNotEqual(self.panel._rows_table.cellWidget(0, 2).itemText(0), "Target")
        self.assertNotIn("Saturated", self.panel._warning_label.text())


if __name__ == "__main__":
    unittest.main()
