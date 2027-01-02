"""Copying cells of the Data table to a spreadsheet."""
from __future__ import annotations

import unittest

from PySide6.QtCore import Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QTableWidgetSelectionRange

from gui.figure_generation import ColumnTableWindow


class DataTableCopyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _table(self, replicates: int = 1):
        window = ColumnTableWindow(samples=3, replicates=replicates)
        self.addCleanup(window.close)
        table = window._table
        values = {0: ["69188", "294950.27", "271356"], 1: ["722271.45", "846347.14", "1143589.5"]}
        for rep in range(replicates):
            for offset, texts in values.items():
                for group, text in enumerate(texts):
                    table.item(rep * 3 + offset, 2 + group).setText(text)
        self._app.processEvents()
        return window, table

    def _select(self, table, top, left, bottom, right) -> None:
        table.clearSelection()
        table.setRangeSelected(QTableWidgetSelectionRange(top, left, bottom, right), True)

    def test_whole_table_is_copied_with_names_and_full_values(self) -> None:
        _window, table = self._table()
        table.setColumnWidth(3, 40)  # too narrow to show the value in full
        table.selectAll()
        QTest.keySequence(table, QKeySequence(QKeySequence.StandardKey.Copy))
        lines = QApplication.clipboard().text().split("\n")
        self.assertEqual(lines[0].split("\t"), ["Replicate", "Role", "Group A", "Group B", "Group C"])
        self.assertEqual(
            lines[1].split("\t"), ["Replicate 1", "Target", "69188", "294950.27", "271356"]
        )
        self.assertEqual(
            lines[2].split("\t"), ["Replicate 1", "Loading", "722271.45", "846347.14", "1143589.5"]
        )
        ratio = lines[3].split("\t")
        self.assertEqual(ratio[:2], ["Replicate 1", table.item(2, 1).text()])
        self.assertEqual(ratio[2:], [table.item(2, c).text() for c in (2, 3, 4)])
        self.assertEqual(len(lines), 4)

    def test_part_of_the_table_keeps_its_labels(self) -> None:
        _window, table = self._table(replicates=2)
        self._select(table, 4, 3, 4, 4)  # Loading of replicate 2, groups B and C
        table.copy_selection()
        self.assertEqual(
            QApplication.clipboard().text(),
            "Replicate\tRole\tGroup B\tGroup C\nReplicate 2\tLoading\t846347.14\t1143589.5",
        )

    def test_one_cell_is_copied_alone(self) -> None:
        _window, table = self._table()
        self._select(table, 0, 3, 0, 3)
        table.copy_selection()
        self.assertEqual(QApplication.clipboard().text(), "294950.27")

    def test_copy_changes_nothing_in_the_table(self) -> None:
        window, table = self._table()
        before = [[table.item(r, c).text() for c in range(2, 5)] for r in range(3)]
        table.selectAll()
        table.copy_selection()
        self.assertEqual(before, [[table.item(r, c).text() for c in range(2, 5)] for r in range(3)])


if __name__ == "__main__":
    unittest.main()
