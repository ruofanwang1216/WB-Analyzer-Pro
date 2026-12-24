"""Band rows panel: each row of bands with its role, and what was measured in its boxes."""
from __future__ import annotations

import unittest

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit

from core.quant_session import (
    REFERENCE_NONE, ROLE_IGNORE, ROLE_LOADING, ROLE_TARGET, QuantSession, protein_id,
)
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
        combo = self.panel.role_combo(row)
        self.assertIsInstance(combo, QComboBox)
        return combo.currentData()

    def _headers(self) -> list[str]:
        table = self.panel._rows_table
        return [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]

    def _column(self, title: str) -> int:
        return self._headers().index(title)

    def test_empty_panel_explains_what_will_happen(self) -> None:
        self.assertEqual(self.panel.row_count(), 0)
        self.assertFalse(self.panel._empty_label.isHidden())
        self.assertTrue(self.panel._rows_table.isHidden())

    def test_each_band_row_stands_once_with_its_role_and_replicate(self) -> None:
        self.panel.show_session(self.session)

        table = self.panel._rows_table
        self.assertEqual(self.panel.row_count(), 2)
        # One line per box; the name, role and replicate run down beside them.
        self.assertEqual(table.rowCount(), 6)
        self.assertEqual([self.panel.first_line(0), self.panel.first_line(1)], [0, 3])
        role, replicate = self._column("Role"), self._column("Replicate")
        self.assertEqual(
            (table.rowSpan(0, 1), table.rowSpan(3, role), table.rowSpan(3, replicate)), (3, 3, 3)
        )
        # The name is short: the row number, nothing else.
        self.assertEqual([self.panel.row_label(0), self.panel.row_label(1)], ["Row 1", "Row 2"])
        self.assertIn("blot.tif", table.item(0, 1).toolTip())
        self.assertEqual([self._role(0), self._role(1)], [ROLE_TARGET, ROLE_LOADING])
        self.assertEqual(
            [table.item(0, replicate).text(), table.item(3, replicate).text()], ["1", "1"]
        )
        self.assertTrue(self.panel._empty_label.isHidden())

    def test_the_list_has_no_check_column_and_no_details_button(self) -> None:
        self.panel.show_session(self.session)

        headers = self._headers()

        self.assertEqual(headers[1:6], ["Band row", "Protein", "Role", "Divide by", "Replicate"])
        self.assertNotIn("kDa", headers)
        self.assertNotIn("Check", headers)
        self.assertFalse(hasattr(self.panel, "_details_btn"))
        self.assertFalse(any(
            self.panel._rows_table.item(0, column).flags() & Qt.ItemFlag.ItemIsEditable
            for column in range(1, len(headers)) if self.panel._rows_table.item(0, column)
        ))

    def test_each_row_has_a_field_for_the_name_of_its_protein(self) -> None:
        self.panel.show_session(self.session)
        seen: list[tuple[str, int, str]] = []

        def named(image: str, row: int, name: str) -> None:
            # What the window does with it: keep the name, show the rows again.
            seen.append((image, row, name))
            self.session.set_name(image, row, name)
            self.panel.show_session(self.session)

        self.panel.nameChanged.connect(named)

        edit = self.panel.name_edit(0)
        self.assertIsInstance(edit, QLineEdit)
        self.assertEqual((edit.text(), edit.placeholderText()), ("", "name"))
        edit.setText("  pERK ")
        edit.editingFinished.emit()

        self.assertEqual(seen, [("/data/blot.tif", 1, "pERK")])
        self.assertEqual(self.panel.name_edit(0).text(), "pERK")
        # Leaving the field without a change says nothing.
        self.panel.name_edit(0).editingFinished.emit()
        self.assertEqual(len(seen), 1)

    def test_divide_by_is_asked_only_when_there_is_more_than_one_answer(self) -> None:
        self.panel.show_session(self.session)
        table = self.panel._rows_table
        column = self._column("Divide by")
        # One target and one loading control: nothing to choose.
        self.assertTrue(table.isColumnHidden(column))
        self.assertIsNone(self.panel.reference_combo(0))

        session = QuantSession()
        session.set_image_rows(
            "/data/blot.tif", "blot.tif", [_row([10, 20, 30]), _row([8, 8, 8]), _row([5, 5, 5])]
        )
        session.set_role("/data/blot.tif", 2, ROLE_TARGET)
        session.set_role("/data/blot.tif", 3, ROLE_LOADING)
        for number, name in enumerate(["pERK", "ERK", "Vinculin"], start=1):
            session.set_name("/data/blot.tif", number, name)
        self.panel.show_session(session)

        self.assertFalse(table.isColumnHidden(column))
        combo = self.panel.reference_combo(0)
        self.assertEqual(
            [combo.itemText(i) for i in range(combo.count())], ["Vinculin", "ERK", "Nothing"]
        )
        self.assertEqual(combo.currentText(), "Vinculin")
        self.assertIsNone(self.panel.reference_combo(2))   # a loading control is not divided
        seen: list[tuple[str, str]] = []
        self.panel.referenceChanged.connect(lambda *args: seen.append(args))
        combo.setCurrentIndex(1)
        combo.setCurrentIndex(2)
        self.assertEqual(seen, [
            (protein_id(ROLE_TARGET, "pERK"), protein_id(ROLE_TARGET, "ERK")),
            (protein_id(ROLE_TARGET, "pERK"), REFERENCE_NONE),
        ])

    def test_a_target_with_nothing_to_divide_it_by_is_explained(self) -> None:
        session = QuantSession()
        session.set_image_rows(
            "/data/blot.tif", "blot.tif", [_row([10, 20, 30]), _row([8, 8, 8]), _row([5, 5, 5])]
        )
        session.set_role("/data/blot.tif", 2, ROLE_TARGET)
        session.set_role("/data/blot.tif", 3, ROLE_LOADING)

        self.panel.show_session(session)

        self.assertIn("<b>Nothing to divide by</b>: “<i><u>blot.tif</u></i>” row 2",
                      self.panel._warning_label.text())
        self.assertIn("nothing to divide this target by", self.panel._warning_label.toolTip())

    def test_every_box_shows_what_was_measured_in_it_beside_its_row(self) -> None:
        self.panel.show_session(self.session)

        table = self.panel._rows_table
        headers = self._headers()
        first = headers.index("Band")
        self.assertEqual(headers[first:], [
            "Band", "Area (px)", "Mean", "Min", "Max",
            "Raw volume", "Background", "Net volume", "Saturated pixels",
        ])
        # Shown at once, without a click.
        self.assertFalse(table.isHidden())
        values = {
            title: [table.item(line, headers.index(title)).text() for line in range(6)]
            for title in headers[first:]
        }
        self.assertEqual(values["Band"], ["1", "2", "3", "1", "2", "3"])
        self.assertEqual(values["Net volume"], ["10", "20", "30", "5", "5", "5"])
        self.assertEqual(values["Raw volume"], ["90", "100", "110", "85", "85", "85"])
        self.assertEqual(values["Background"], ["2"] * 6)
        self.assertEqual(values["Area (px)"], ["40"] * 6)
        self.assertEqual(values["Mean"][:2], ["0.25", "0.5"])
        self.assertEqual(values["Saturated pixels"], ["0", "0", "0", "0", "4", "1"])
        self.assertEqual([record["Lane"] for record in self.panel._records], [1, 2, 3, 1, 2, 3])

    def _numbered_session(self) -> QuantSession:
        """Two rows of nine boxes, numbered #1–#18 like the labels on the image."""
        session = QuantSession()
        rows = []
        for first in (1, 10):
            row = _row([10.0] * 9, {4: 2, 6: 1, 7: 1} if first == 10 else None)
            rows.append([dict(m, band=f"#{first + i}") for i, m in enumerate(row)])
        session.set_image_rows("/data/long_file_name_of_a_blot.tif", "long_file_name_of_a_blot.tif", rows)
        return session

    def test_each_box_line_carries_the_number_the_box_has_on_the_image(self) -> None:
        self.panel.show_session(self._numbered_session())

        table = self.panel._rows_table
        self.assertEqual([table.item(line, self._column("Band")).text() for line in range(18)],
                         [f"#{number}" for number in range(1, 19)])
        self.assertEqual([self.panel.row_label(0), self.panel.row_label(1)], ["Row 1", "Row 2"])
        self.assertIn("#10–#18", table.item(9, 1).toolTip())
        self.assertIn("long_file_name_of_a_blot.tif", table.item(9, 1).toolTip())

        self.panel.set_language(LANG_ZH_CN)
        self.assertEqual(self.panel.row_label(1), "第 2 行")

    def test_rows_of_several_images_say_which_image_they_are_on(self) -> None:
        self.session.set_image_rows("/data/vinculin.tif", "vinculin.tif", [_row([7, 7, 7])])

        self.panel.show_session(self.session)

        labels = [self.panel.row_label(index) for index in range(3)]
        self.assertEqual(labels, ["Row 1 · blot", "Row 2 · blot", "Row 1 · vinculin"])
        table = self.panel._rows_table
        self.assertGreaterEqual(
            table.columnWidth(1), table.fontMetrics().horizontalAdvance("Row 1 · vinculin")
        )

    def test_a_wide_table_scrolls_sideways_instead_of_cutting_its_columns(self) -> None:
        self.panel.show_session(self._numbered_session())
        table = self.panel._rows_table

        self.panel.resize(520, 300)
        self.panel.show()
        self._app.processEvents()

        total = sum(table.columnWidth(column) for column in range(table.columnCount()))
        self.assertGreater(total, table.viewport().width())
        self.assertGreater(table.horizontalScrollBar().maximum(), 0)
        metrics = table.fontMetrics()
        for column, title in enumerate(self._headers()):
            if not table.isColumnHidden(column):
                self.assertGreaterEqual(table.columnWidth(column), metrics.horizontalAdvance(title))

    def test_saturated_boxes_are_marked_on_their_line_and_not_listed_below(self) -> None:
        from core.notice_text import notice_lines
        from utils.i18n import LANG_EN

        self.panel.show_session(self.session)

        table = self.panel._rows_table
        saturated = self._headers().index("Saturated pixels")
        plain = table.item(0, saturated).foreground().color()
        self.assertEqual(table.item(4, saturated).text(), "4")
        self.assertNotEqual(table.item(4, saturated).foreground().color(), plain)
        # Saturation asks nothing of the user: it is not in the list under
        # the rows, and the export still says it.
        self.assertIn("saturated", [code for code, _details in self.session.warnings()])
        self.assertNotIn("Saturated", self.panel._warning_label.text())
        self.assertNotIn("shorter exposure", self.panel._warning_label.toolTip())
        self.assertEqual(self.panel.notice_lines(), [])
        self.assertTrue(self.panel._notice_header.isHidden())
        exported = notice_lines(self.session.warnings(), LANG_EN)
        self.assertTrue(any(
            "\u201cblot.tif\u201d row 2 (lanes 2\u20133)" in line and "shorter exposure" in line
            for line in exported
        ), exported)

    def test_picking_a_role_reports_the_row(self) -> None:
        self.panel.show_session(self.session)
        seen: list[tuple[str, int, str]] = []
        self.panel.roleChanged.connect(lambda *args: seen.append(args))

        self.panel.role_combo(1).setCurrentIndex(2)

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

    def test_showing_the_rows_again_leaves_no_old_chooser_behind(self) -> None:
        self.panel.show_session(self.session)
        self.panel.show()
        self._app.processEvents()

        self.panel.show_session(self.session)
        self._app.processEvents()

        shown = [combo for combo in self.panel.findChildren(QComboBox) if combo.isVisible()]
        self.assertEqual(len(shown), 2)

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
        self.assertNotEqual(self.panel.role_combo(0).itemText(0), "Target")
        self.assertNotIn("Net volume", self._headers())
        self.assertNotIn("Saturated", self.panel._warning_label.text())


if __name__ == "__main__":
    unittest.main()
