"""Band rows panel: what each measured row of bands is, with its numbers.

One table.  Every band row on the open images has the name of its protein,
typed here once and used by the chart, the figure and the exports; its role
(target, loading control or ignore); what a target is divided by, shown as
soon as there is more than one answer; and its replicate.  The cross in front
of a row removes the row and its boxes.  Beside that stands one line per box
with everything that was measured in it.  The table scrolls sideways when the
panel is narrower than its columns.
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pandas as pd
from PySide6.QtCore import QSize, Qt, Signal
from shiboken6 import isValid
from PySide6.QtWidgets import (
    QComboBox, QHeaderView, QLabel, QLineEdit, QStyledItemDelegate,
    QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from config.settings import (
    COLOR_BORDER,
    COLOR_BORDER_LIGHT,
    COLOR_RESULTS_HD,
    COLOR_SURFACE,
    COLOR_TEXT,
    COLOR_TEXT_MUTED,
)
from core.quant_session import (
    QuantSession, REFERENCE_NONE, ROLE_IGNORE, ROLE_LOADING, ROLE_TARGET,
)
from gui import theming
from gui.icons import _remove_circle_icon
from utils.i18n import LANG_EN, tr

_ROLE_LABELS = (
    (ROLE_TARGET, "Target"),
    (ROLE_LOADING, "Loading"),
    (ROLE_IGNORE, "Ignore"),
)
_DELETE_COLUMN = 0
_ROW_COLUMN = 1
_PROTEIN_COLUMN = 2
_ROLE_COLUMN = 3
_REFERENCE_COLUMN = 4
_REPLICATE_COLUMN = 5
_BAND_COLUMN = 6
# What was measured in each box: column title, and its key in a measurement.
_VALUE_COLUMNS = (
    ("Area (px)", "Area"),
    ("Mean", "Mean"),
    ("Min", "Min"),
    ("Max", "Max"),
    ("Raw volume", "IntDen"),
    ("Background", "Background"),
    ("Net volume", "Net IntDen"),
    ("Saturated pixels", "Saturated"),
)
_FIRST_VALUE_COLUMN = _BAND_COLUMN + 1
_HEADERS = (
    ["", "Band row", "Protein", "Role", "Divide by", "Replicate", "Band"]
    + [title for title, _key in _VALUE_COLUMNS]
)
_LINE_HEIGHT = 24
# Columns holding a button or a field: their width does not follow a text.
_WIDGET_COLUMN_WIDTHS = {
    _DELETE_COLUMN: 26, _ROW_COLUMN: 80, _PROTEIN_COLUMN: 112,
    _ROLE_COLUMN: 100, _REFERENCE_COLUMN: 124,
}
# The name of a band row ("Row 1 · file name") is cut off at this width; the
# whole name is in its tooltip, and the column edge can be dragged wider.
_ROW_NAME_WIDTH = 170
_WARNING_COLOR = "#B4532A"


class _WholeCellDelegate(QStyledItemDelegate):
    """Gives a cell's widget the whole cell, not the cell minus the text padding."""

    def updateEditorGeometry(self, editor, option, index) -> None:
        editor.setGeometry(option.rect)


class ResultsPanel(QWidget):
    """The measured band rows: their roles, and every value measured in their boxes."""

    roleChanged = Signal(str, int, str)   # image key, row number, role
    nameChanged = Signal(str, int, str)   # image key, row number, protein name
    referenceChanged = Signal(str, str)   # target protein id, protein id or REFERENCE_NONE
    rowDeleteRequested = Signal(str, int)  # image key, row number

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._language = LANG_EN
        self._records: list[dict[str, Any]] = []
        self._row_keys: list[tuple[str, int]] = []
        self._row_proteins: list[str] = []    # per band row: the id of its protein
        self._first_lines: list[int] = []     # per band row: its first line in the table
        self._holders: list[QWidget] = []     # the cell widgets now in the table
        self._warnings: list[tuple[str, dict[str, Any]]] = []
        self._session: QuantSession | None = None
        self._widths_set_by_hand: set[int] = set()   # columns whose edge the user dragged
        self._updating = True
        self._build_ui()
        self._updating = False
        theming.on_change(self._on_theme_changed)

    # ── Build ──────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setObjectName("results_panel_card")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setStyleSheet(f"""
            QWidget {{
                background-color: {COLOR_SURFACE};
            }}
            QWidget#results_panel_card {{
                border: 1px solid #D9E0DC;
                border-radius: 10px;
            }}
            QLabel {{
                background: transparent;
            }}
            QTableWidget {{
                background-color: {COLOR_SURFACE};
                gridline-color: {COLOR_BORDER_LIGHT};
                border: none;
                font-size: 13px;
                color: {COLOR_TEXT};
            }}
            QTableWidget::item {{
                padding: 3px 5px;
                border-bottom: 1px solid {COLOR_BORDER_LIGHT};
            }}
            QHeaderView::section {{
                background-color: {COLOR_RESULTS_HD};
                color: {COLOR_TEXT_MUTED};
                font-size: 12px;
                font-weight: 600;
                padding: 5px 6px;
                border: none;
                border-bottom: 1px solid {COLOR_BORDER};
                border-right: 1px solid {COLOR_BORDER_LIGHT};
            }}
            QComboBox {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                padding: 2px 8px;
                font-size: 12px;
                color: {COLOR_TEXT};
            }}
            QLineEdit#row_protein_edit {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                padding: 2px 6px;
                font-size: 12px;
                color: {COLOR_TEXT};
            }}
            QToolButton#row_delete_btn {{
                background: transparent;
                border: none;
                border-radius: 8px;
            }}
            QToolButton#row_delete_btn:hover {{
                background-color: #F3DDD5;
            }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        self._title = QLabel("Band rows")
        self._title.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {COLOR_TEXT};")
        root.addWidget(self._title)

        self._empty_label = QLabel()
        self._empty_label.setWordWrap(True)
        self._empty_label.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; padding: 6px 2px;")
        root.addWidget(self._empty_label)

        self._rows_table = QTableWidget(0, len(_HEADERS))
        self._rows_table.setObjectName("band_rows_table")
        self._rows_table.verticalHeader().setVisible(False)
        self._rows_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self._rows_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._rows_table.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        self._rows_table.setWordWrap(False)
        # Wider than the panel: it scrolls sideways, a little at a time.
        self._rows_table.setHorizontalScrollMode(QTableWidget.ScrollMode.ScrollPerPixel)
        header = self._rows_table.horizontalHeader()
        # Every column edge can be dragged; a width set by hand is kept.
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setSectionsMovable(False)
        self._rows_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        # The delete column is only as wide as its button needs.
        self._rows_table.setItemDelegateForColumn(
            _DELETE_COLUMN, _WholeCellDelegate(self._rows_table)
        )
        # Before the widths: a column cannot be set narrower than this minimum.
        header.setMinimumSectionSize(20)
        header.setSectionResizeMode(_DELETE_COLUMN, QHeaderView.ResizeMode.Fixed)
        for column, width in _WIDGET_COLUMN_WIDTHS.items():
            self._rows_table.setColumnWidth(column, width)
        header.sectionResized.connect(self._on_column_resized)
        self._rows_table.setVisible(False)
        root.addWidget(self._rows_table, 1)

        self._warning_label = QLabel()
        self._warning_label.setObjectName("band_rows_warning")
        self._warning_label.setWordWrap(True)
        self._warning_label.setVisible(False)
        root.addWidget(self._warning_label)
        root.addStretch(0)

        self._refresh_warning_style()
        self.set_language(self._language)

    def _refresh_warning_style(self) -> None:
        self._warning_label.setStyleSheet(
            f"color: {theming.color(_WARNING_COLOR).name()}; font-size: 12px; padding: 2px;"
        )

    def _on_theme_changed(self) -> None:
        self._refresh_warning_style()
        icon = _remove_circle_icon()
        for index in range(self._rows_table.rowCount()):
            button = self._delete_button(index)
            if button is not None:
                button.setIcon(icon)

    # ── Public API ─────────────────────────────────────────────────────────────

    def set_language(self, language: str) -> None:
        self._language = language
        self._title.setText(tr("Band rows", language))
        self._empty_label.setText(tr(
            "Open a blot, select it and click Detect Band. Each row of bands that is found appears here.",
            language,
        ))
        self._rows_table.setHorizontalHeaderLabels([tr(text, language) for text in _HEADERS])
        if self._session is not None:
            self.show_session(self._session)

    def show_session(self, session: QuantSession) -> None:
        """Rebuild the table from the session's current rows."""
        self._session = session
        rows = session.rows()
        self._records = session.records()
        self._warnings = session.warnings()
        self._row_keys = [row.key for row in rows]
        self._row_proteins = [row.protein for row in rows]
        self._first_lines = []
        several_images = len({row.image_key for row in rows}) > 1
        # "Divide by" is a question only when there is more than one answer.
        proteins = session.proteins()
        choosing = (
            sum(protein.role == ROLE_TARGET for protein in proteins) > 1
            or sum(protein.role == ROLE_LOADING for protein in proteins) > 1
        )
        name_tip = tr(
            "The protein in this row. Rows with the same name are replicates of one protein.",
            self._language,
        )
        table = self._rows_table
        self._updating = True
        try:
            replaced, self._holders = self._holders, []
            table.clearSpans()
            table.setRowCount(sum(max(1, len(row.measurements)) for row in rows))
            table.ensurePolished()
            label_width = 0
            delete_icon = _remove_circle_icon()
            delete_tip = tr(
                "Delete this band row: its boxes are removed from the image.", self._language
            )
            line = 0
            for row in rows:
                first = line
                lines = max(1, len(row.measurements))
                self._first_lines.append(first)

                # What belongs to the whole band row stands once, beside its boxes.
                self._set_text(first, _DELETE_COLUMN, "")
                button = QToolButton()
                button.setObjectName("row_delete_btn")
                button.setIcon(delete_icon)
                button.setIconSize(QSize(10, 10))
                button.setFixedSize(16, 16)
                button.setCursor(Qt.CursorShape.PointingHandCursor)
                button.setToolTip(delete_tip)
                button.setAccessibleName(delete_tip)
                # A bound method, for the same reason as the role combo below.
                button.clicked.connect(self._on_delete_clicked)
                table.setCellWidget(first, _DELETE_COLUMN, self._at_the_top(button))
                self._holders.append(table.cellWidget(first, _DELETE_COLUMN))

                # Just "Row 1": the boxes beside it say where on the image it is.
                # The file is named only when rows of several images are listed.
                label = tr("Row {row}", self._language, row=row.row_number)
                if several_images:
                    label = f"{label} · {Path(row.image_name).stem}"
                bands = row.band_span
                tip = tr(
                    "{image}: the boxes numbered {bands} on the image", self._language,
                    image=row.image_name, bands=bands,
                ) if bands else row.image_name
                self._set_text(first, _ROW_COLUMN, label, top=True).setToolTip(tip)
                label_width = max(label_width, table.fontMetrics().horizontalAdvance(label))

                edit = QLineEdit(row.name)
                edit.setObjectName("row_protein_edit")
                edit.setPlaceholderText(tr("name", self._language))
                edit.setToolTip(name_tip)
                edit.setAccessibleName(tr("Protein", self._language))
                # A bound method, for the same reason as the role combo below.
                edit.editingFinished.connect(self._on_name_typed)
                table.setCellWidget(
                    first, _PROTEIN_COLUMN, self._at_the_top(edit, margin=2, fill=True)
                )
                self._holders.append(table.cellWidget(first, _PROTEIN_COLUMN))

                combo = QComboBox()
                for role, role_label in _ROLE_LABELS:
                    combo.addItem(tr(role_label, self._language), role)
                combo.setCurrentIndex([role for role, _ in _ROLE_LABELS].index(row.role))
                # A bound method, not a lambda: Qt deletes these combos itself when
                # rows go, and a closure over the panel would outlive them.
                combo.currentIndexChanged.connect(self._on_role_picked)
                table.setCellWidget(first, _ROLE_COLUMN, self._at_the_top(combo, margin=2))
                self._holders.append(table.cellWidget(first, _ROLE_COLUMN))

                self._set_text(first, _REFERENCE_COLUMN, "")
                if choosing and row.role == ROLE_TARGET:
                    reference = QComboBox()
                    for other in session.reference_choices(row.protein):
                        reference.addItem(self._protein_label(other.role, other.name), other.id)
                    reference.addItem(tr("Nothing", self._language), REFERENCE_NONE)
                    current = session.reference(row.protein) or REFERENCE_NONE
                    reference.setCurrentIndex(max(0, reference.findData(current)))
                    reference.setToolTip(tr(
                        "What this protein is divided by in the data table and the chart.",
                        self._language,
                    ))
                    reference.currentIndexChanged.connect(self._on_reference_picked)
                    table.setCellWidget(
                        first, _REFERENCE_COLUMN, self._at_the_top(reference, margin=2)
                    )
                    self._holders.append(table.cellWidget(first, _REFERENCE_COLUMN))
                self._set_text(
                    first, _REPLICATE_COLUMN,
                    "" if row.replicate is None else str(row.replicate), centre=True, top=True,
                )
                if lines > 1:
                    for column in range(_DELETE_COLUMN, _BAND_COLUMN):
                        table.setSpan(first, column, lines, 1)

                # One line per box, with everything measured in it.
                for position, measurement in enumerate(row.measurements, start=1):
                    band = str(measurement.get("band") or measurement.get("lane", position))
                    self._set_text(line, _BAND_COLUMN, band, centre=True)
                    for offset, (_title, key) in enumerate(_VALUE_COLUMNS):
                        value = measurement.get(key)
                        item = self._set_text(
                            line, _FIRST_VALUE_COLUMN + offset, self._value_text(value), centre=True
                        )
                        if key == "Saturated" and value:
                            item.setForeground(theming.color(_WARNING_COLOR))
                    table.setRowHeight(line, _LINE_HEIGHT)
                    line += 1
                if not row.measurements:
                    for column in range(_BAND_COLUMN, len(_HEADERS)):
                        self._set_text(line, column, "")
                    table.setRowHeight(line, _LINE_HEIGHT)
                    line += 1
            # The choosers and crosses of the list as it was: Qt deletes them
            # only later, and until then they would show through the new ones.
            for holder in replaced:
                if isValid(holder):
                    holder.hide()
            # A cell that runs down several lines is not counted when Qt fits
            # a column to its contents: the name column is given its width here.
            header = table.horizontalHeader()
            if _ROW_COLUMN not in self._widths_set_by_hand:
                table.setColumnWidth(_ROW_COLUMN, max(
                    header.sectionSizeHint(_ROW_COLUMN), min(label_width + 24, _ROW_NAME_WIDTH),
                ))
            # The measured columns are as wide as their numbers need.
            for column in range(_REPLICATE_COLUMN, len(_HEADERS)):
                if column not in self._widths_set_by_hand:
                    table.resizeColumnToContents(column)
            table.setColumnHidden(_REFERENCE_COLUMN, not choosing)
        finally:
            self._updating = False
        has_rows = bool(rows)
        self._empty_label.setVisible(not has_rows)
        table.setVisible(has_rows)
        self._show_warnings()

    def _on_column_resized(self, column: int, _old: int, _new: int) -> None:
        """A column edge dragged by the user: that width stays as it was set."""
        if not self._updating:
            self._widths_set_by_hand.add(column)

    def column_width(self, column: int) -> int:
        return self._rows_table.columnWidth(column)

    def clear(self) -> None:
        self.show_session(QuantSession())
        self._session = None

    def row_count(self) -> int:
        return len(self._row_keys)

    # ── Internals ──────────────────────────────────────────────────────────────

    def _protein_label(self, role: str, name: str) -> str:
        """A protein as it is offered under "Divide by": its name, or what it is."""
        if name:
            return name
        return tr("Loading control" if role == ROLE_LOADING else "Target", self._language)

    def name_edit(self, row_index: int) -> QLineEdit | None:
        """The protein name field of the band row at ``row_index`` in the list."""
        if not 0 <= row_index < len(self._first_lines):
            return None
        holder = self._rows_table.cellWidget(self._first_lines[row_index], _PROTEIN_COLUMN)
        return holder.findChild(QLineEdit) if holder is not None else None

    def reference_combo(self, row_index: int) -> QComboBox | None:
        """The "Divide by" chooser of the band row at ``row_index`` (None when it has none)."""
        if not 0 <= row_index < len(self._first_lines):
            return None
        holder = self._rows_table.cellWidget(self._first_lines[row_index], _REFERENCE_COLUMN)
        return holder.findChild(QComboBox) if holder is not None else None

    def role_combo(self, row_index: int) -> QComboBox | None:
        """The role chooser of the band row at ``row_index`` in the list."""
        if not 0 <= row_index < len(self._first_lines):
            return None
        holder = self._rows_table.cellWidget(self._first_lines[row_index], _ROLE_COLUMN)
        return holder.findChild(QComboBox) if holder is not None else None

    def row_label(self, row_index: int) -> str:
        """The name shown for the band row at ``row_index`` in the list."""
        item = self._rows_table.item(self._first_lines[row_index], _ROW_COLUMN)
        return item.text() if item is not None else ""

    def first_line(self, row_index: int) -> int:
        """The line of the table where the band row at ``row_index`` begins."""
        return self._first_lines[row_index]

    @staticmethod
    def _at_the_top(widget: QWidget, *, margin: int = 5, fill: bool = False) -> QWidget:
        """A holder that keeps ``widget`` on the first line of a band row.

        The cell runs down beside all the boxes of the row; a role chooser
        stretched over that height, or centred far from the row's name, would
        be hard to read.  ``fill`` gives the widget the whole width of the cell
        (a text field), instead of its own width in the middle (a chooser).
        """
        holder = QWidget()
        holder.setStyleSheet("background: transparent;")
        layout = QVBoxLayout(holder)
        layout.setContentsMargins(2, margin, 2, 0)
        layout.setSpacing(0)
        across = Qt.AlignmentFlag(0) if fill else Qt.AlignmentFlag.AlignHCenter
        layout.addWidget(widget, 0, Qt.AlignmentFlag.AlignTop | across)
        layout.addStretch(1)
        return holder

    @staticmethod
    def _value_text(value: Any) -> str:
        if value is None or (isinstance(value, float) and pd.isna(value)):
            return ""
        if isinstance(value, float) and value.is_integer():
            return str(int(value))
        return str(value)

    def _set_text(
        self, row: int, column: int, text: str, *, centre: bool = False, top: bool = False,
    ) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        horizontal = Qt.AlignmentFlag.AlignHCenter if centre else Qt.AlignmentFlag.AlignLeft
        vertical = Qt.AlignmentFlag.AlignTop if top else Qt.AlignmentFlag.AlignVCenter
        item.setTextAlignment(horizontal | vertical)
        self._rows_table.setItem(row, column, item)
        return item

    def _show_warnings(self) -> None:
        """One short caution line per kind of problem, under the list."""
        saturated = [
            tr(
                "{image} row {row} (lanes {lanes})"
                if any(mark in details["lanes"] for mark in "–,")
                else "{image} row {row} (lane {lanes})",
                self._language, **details,
            )
            for code, details in self._warnings if code == "saturated"
        ]
        def replicate(details: dict[str, Any]) -> str:
            protein = details.get("protein")
            return f"{protein} {details['replicate']}" if protein else str(details["replicate"])

        mismatched = [replicate(d) for code, d in self._warnings if code == "lane_mismatch"]
        apart = [replicate(d) for code, d in self._warnings if code == "separate_images"]
        alone = [
            tr("{image} row {row}", self._language, image=d["image"], row=d["row"])
            for code, d in self._warnings if code == "no_partner"
        ]
        empty = [
            tr("{image} row {row} ({bands})", self._language, **d)
            for code, d in self._warnings if code == "no_band"
        ]
        cut = [
            tr("{image} row {row} ({bands})", self._language, **d)
            for code, d in self._warnings if code == "cut_band"
        ]
        no_ratio = [
            tr(
                "{image} row {row} (lanes {lanes})"
                if any(mark in d["lanes"] for mark in "–,")
                else "{image} row {row} (lane {lanes})",
                self._language, **d,
            )
            for code, d in self._warnings if code == "no_ratio"
        ]
        lines: list[str] = []
        if empty:
            lines.append(tr(
                "No band is seen in {where}. If a lane is empty that is as it should be; "
                "otherwise move the box onto its band, or delete the row.",
                self._language, where="; ".join(empty),
            ))
        if saturated:
            lines.append(tr(
                "Saturated pixels in {where}. A saturated band is underestimated: "
                "use a shorter exposure for quantification.",
                self._language, where="; ".join(saturated),
            ))
        if cut:
            lines.append(tr(
                "The band reaches past its box in {where}. Part of the band is then "
                "subtracted as background: make the box taller.",
                self._language, where="; ".join(cut),
            ))
        if no_ratio:
            lines.append(tr(
                "No ratio is calculated for {where}: there is no band to divide by.",
                self._language, where="; ".join(no_ratio),
            ))
        if mismatched:
            lines.append(tr(
                "Replicate {replicates}: the target row and its loading control have "
                "different numbers of lanes.",
                self._language, replicates=", ".join(mismatched),
            ))
        if alone:
            lines.append(tr(
                "{where}: nothing to divide this target by. If it is another protein, "
                "type the protein names; a target without a loading control can be set "
                "to Divide by: Nothing.",
                self._language, where="; ".join(alone),
            ))
        if apart:
            lines.append(tr(
                "Replicate {replicates}: the target and what it is divided by are on "
                "different images. A loading control should come from the same membrane.",
                self._language, replicates=", ".join(apart),
            ))
        self._warning_label.setText("\n".join(lines))
        self._warning_label.setVisible(bool(lines))

    def _delete_button(self, index: int) -> QToolButton | None:
        """The cross of the band row at ``index`` in the list."""
        if not 0 <= index < len(self._first_lines):
            return None
        holder = self._rows_table.cellWidget(self._first_lines[index], _DELETE_COLUMN)
        return holder.findChild(QToolButton) if holder is not None else None

    def _on_delete_clicked(self) -> None:
        if self._updating:
            return
        button = self.sender()
        for index, key in enumerate(self._row_keys):
            if self._delete_button(index) is button:
                self.rowDeleteRequested.emit(key[0], key[1])
                return

    def _on_name_typed(self) -> None:
        if self._updating:
            return
        edit = self.sender()
        for index, key in enumerate(self._row_keys):
            if self.name_edit(index) is edit:
                name = " ".join(edit.text().split())
                shown = self._session.rows()[index].name if self._session is not None else ""
                if name != shown:
                    self.nameChanged.emit(key[0], key[1], name)
                return

    def _on_reference_picked(self, picked: int) -> None:
        if self._updating or picked < 0:
            return
        combo = self.sender()
        for index, protein in enumerate(self._row_proteins):
            if self.reference_combo(index) is combo:
                self.referenceChanged.emit(protein, str(combo.itemData(picked)))
                return

    def _on_role_picked(self, picked: int) -> None:
        if self._updating or not 0 <= picked < len(_ROLE_LABELS):
            return
        combo = self.sender()
        for index, key in enumerate(self._row_keys):
            if self.role_combo(index) is combo:
                self.roleChanged.emit(key[0], key[1], _ROLE_LABELS[picked][0])
                return
