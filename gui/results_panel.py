"""Band rows panel: what each measured row of bands is, with its numbers.

One line per band row on the open images.  The role (target, loading control
or ignore) decides where the row goes in the data table; the name is used for
the figure label.  The cross in front of a row removes the row and its boxes.
"Details" shows every measured box with all its values.
"""
from __future__ import annotations

from typing import Any

import pandas as pd
from PySide6.QtCore import QEvent, QSize, Qt, Signal
from PySide6.QtWidgets import (
    QComboBox, QHBoxLayout, QHeaderView, QLabel, QPushButton, QStyledItemDelegate,
    QTableWidget, QTableWidgetItem, QToolButton, QVBoxLayout, QWidget,
)

from config.settings import (
    COLOR_ACCENT,
    COLOR_ACCENT_LIGHT,
    COLOR_ACCENT_TEXT,
    COLOR_BORDER,
    COLOR_BORDER_LIGHT,
    COLOR_RESULTS_HD,
    COLOR_SURFACE,
    COLOR_TEXT,
    COLOR_TEXT_MUTED,
)
from core.quant_session import (
    QuantSession, ROLE_IGNORE, ROLE_LOADING, ROLE_TARGET, lane_ranges,
)
from gui import theming
from gui.icons import _remove_circle_icon
from utils.i18n import LANG_EN, tr

_ROLE_LABELS = (
    (ROLE_TARGET, "Target"),
    (ROLE_LOADING, "Loading"),
    (ROLE_IGNORE, "Ignore"),
)
_ROW_HEADERS = ["", "Band row", "Role", "Replicate", "Protein", "Check"]
_DELETE_COLUMN = 0
_ROW_COLUMN = 1
_ROLE_COLUMN = 2
_REPLICATE_COLUMN = 3
_NAME_COLUMN = 4
_CHECK_COLUMN = 5
_DETAIL_COLUMNS = [
    "Image", "Row", "Role", "Replicate", "Lane",
    "Area (px)", "Mean", "Min", "Max",
    "Raw volume (IntDen)", "Background (per px)", "Net volume (Net IntDen)",
    "Saturated pixels",
]
_WARNING_COLOR = "#B4532A"


class _WholeCellDelegate(QStyledItemDelegate):
    """Gives a cell's widget the whole cell, not the cell minus the text padding."""

    def updateEditorGeometry(self, editor, option, index) -> None:
        editor.setGeometry(option.rect)


class ResultsPanel(QWidget):
    """The measured band rows, their roles and (on request) every value."""

    roleChanged = Signal(str, int, str)   # image key, row number, role
    nameChanged = Signal(str, int, str)   # image key, row number, name
    rowDeleteRequested = Signal(str, int)  # image key, row number

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._language = LANG_EN
        self._records: list[dict[str, Any]] = []
        self._row_keys: list[tuple[str, int]] = []
        self._warnings: list[tuple[str, dict[str, Any]]] = []
        self._session: QuantSession | None = None
        self._updating = False
        self._build_ui()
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
                padding: 3px 7px;
                border-bottom: 1px solid {COLOR_BORDER_LIGHT};
            }}
            QHeaderView::section {{
                background-color: {COLOR_RESULTS_HD};
                color: {COLOR_TEXT_MUTED};
                font-size: 12px;
                font-weight: 600;
                padding: 5px 10px;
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
            QToolButton#row_delete_btn {{
                background: transparent;
                border: none;
                border-radius: 8px;
            }}
            QToolButton#row_delete_btn:hover {{
                background-color: #F3DDD5;
            }}
            QPushButton#details_btn {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 8px;
                color: #3B4A43;
                padding: 5px 12px;
                font-size: 12px;
            }}
            QPushButton#details_btn:checked {{
                background-color: {COLOR_ACCENT_LIGHT};
                border-color: {COLOR_ACCENT};
                color: {COLOR_ACCENT_TEXT};
            }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(12, 10, 12, 10)
        root.setSpacing(8)

        bar = QHBoxLayout()
        self._title = QLabel("Band rows")
        self._title.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {COLOR_TEXT};")
        bar.addWidget(self._title)
        bar.addStretch()
        self._details_btn = QPushButton("Details")
        self._details_btn.setObjectName("details_btn")
        self._details_btn.setCheckable(True)
        self._details_btn.setEnabled(False)
        self._details_btn.toggled.connect(self._on_details_toggled)
        bar.addWidget(self._details_btn)
        root.addLayout(bar)

        self._empty_label = QLabel()
        self._empty_label.setWordWrap(True)
        self._empty_label.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; padding: 6px 2px;")
        root.addWidget(self._empty_label)

        self._rows_table = QTableWidget(0, len(_ROW_HEADERS))
        self._rows_table.setObjectName("band_rows_table")
        self._rows_table.verticalHeader().setVisible(False)
        self._rows_table.setSelectionMode(QTableWidget.SelectionMode.NoSelection)
        self._rows_table.setFocusPolicy(Qt.FocusPolicy.ClickFocus)
        header = self._rows_table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        # The row and Check columns share what the others leave: _fit_row_columns.
        self._row_label_widths: list[int] = []
        self._check_texts: list[tuple[str, str]] = []   # per row: in full, and short
        self._rows_table.viewport().installEventFilter(self)
        self._rows_table.setWordWrap(False)   # cut a long file name mid-word, not at the row number
        # The delete column is only as wide as its button needs.
        self._rows_table.setItemDelegateForColumn(
            _DELETE_COLUMN, _WholeCellDelegate(self._rows_table)
        )
        # Before the widths: a column cannot be set narrower than this minimum.
        header.setMinimumSectionSize(20)
        for column, width in (
            (_DELETE_COLUMN, 26), (_ROW_COLUMN, 120), (_ROLE_COLUMN, 106),
            (_NAME_COLUMN, 86), (_CHECK_COLUMN, 120),
        ):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self._rows_table.setColumnWidth(column, width)
        self._rows_table.itemChanged.connect(self._on_item_changed)
        self._rows_table.setVisible(False)
        root.addWidget(self._rows_table, 1)

        self._warning_label = QLabel()
        self._warning_label.setObjectName("band_rows_warning")
        self._warning_label.setWordWrap(True)
        self._warning_label.setVisible(False)
        root.addWidget(self._warning_label)

        self._details_table = QTableWidget(0, len(_DETAIL_COLUMNS))
        self._details_table.setObjectName("band_details_table")
        self._details_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._details_table.verticalHeader().setVisible(False)
        self._details_table.horizontalHeader().setSectionResizeMode(
            QHeaderView.ResizeMode.ResizeToContents
        )
        self._details_table.setVisible(False)
        root.addWidget(self._details_table, 2)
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
        self._details_btn.setText(tr("Details", language))
        self._details_btn.setToolTip(tr(
            "Show every measured box: area, mean, raw volume, background, net volume, saturated pixels.",
            language,
        ))
        self._empty_label.setText(tr(
            "Open a blot, select it and click Detect Band. Each row of bands that is found appears here.",
            language,
        ))
        self._rows_table.setHorizontalHeaderLabels([tr(text, language) for text in _ROW_HEADERS])
        self._details_table.setHorizontalHeaderLabels(
            [tr(text, language) for text in _DETAIL_COLUMNS]
        )
        if self._session is not None:
            self.show_session(self._session)

    def show_session(self, session: QuantSession) -> None:
        """Rebuild the list from the session's current rows."""
        self._session = session
        rows = session.rows()
        self._records = session.records()
        self._warnings = session.warnings()
        self._row_keys = [row.key for row in rows]
        self._updating = True
        try:
            self._rows_table.setRowCount(len(rows))
            delete_icon = _remove_circle_icon()
            self._rows_table.ensurePolished()
            metrics = self._rows_table.fontMetrics()
            self._row_label_widths = []
            self._check_texts = []
            delete_tip = tr(
                "Delete this band row: its boxes are removed from the image.", self._language
            )
            for index, row in enumerate(rows):
                self._set_text(index, _DELETE_COLUMN, "")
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
                holder = QWidget()
                holder.setStyleSheet("background: transparent;")
                holder_layout = QHBoxLayout(holder)
                holder_layout.setContentsMargins(0, 0, 0, 0)
                holder_layout.addWidget(button, 0, Qt.AlignmentFlag.AlignCenter)
                self._rows_table.setCellWidget(index, _DELETE_COLUMN, holder)
                # Row number first, so it stays readable when the file name is cut
                # short; then the "#N" numbers of its boxes, which say where on the
                # image this row is.
                bands = row.band_span
                short = tr("Row {row}", self._language, row=row.row_number)
                if bands:
                    label = tr(
                        "Row {row} ({bands}) · {image}", self._language,
                        row=row.row_number, bands=bands, image=row.image_name,
                    )
                    short = label.split(" · ")[0]
                    tip = tr(
                        "{image}: the boxes numbered {bands} on the image", self._language,
                        image=row.image_name, bands=bands,
                    )
                else:
                    label = tr(
                        "Row {row} · {image}", self._language,
                        row=row.row_number, image=row.image_name,
                    )
                    tip = row.image_name
                self._set_text(index, _ROW_COLUMN, label).setToolTip(tip)
                # With room for the "…" that stands for a file name cut short.
                self._row_label_widths.append(
                    metrics.horizontalAdvance(short + ("" if short == label else " …"))
                )
                combo = QComboBox()
                for role, label in _ROLE_LABELS:
                    combo.addItem(tr(label, self._language), role)
                combo.setCurrentIndex([role for role, _ in _ROLE_LABELS].index(row.role))
                # A bound method, not a lambda: Qt deletes these combos itself when
                # rows go, and a closure over the panel would outlive them.
                combo.currentIndexChanged.connect(self._on_role_picked)
                self._rows_table.setCellWidget(index, _ROLE_COLUMN, combo)
                self._set_text(
                    index, _REPLICATE_COLUMN,
                    "" if row.replicate is None else str(row.replicate), centre=True,
                )
                name_item = QTableWidgetItem(row.name)
                name_item.setToolTip(tr(
                    "Type the protein of this row, for example pERK. It labels the row in the figure.",
                    self._language,
                ))
                self._rows_table.setItem(index, _NAME_COLUMN, name_item)
                saturated = row.saturated_lanes
                check = short_check = ""
                if saturated:
                    check = tr(
                        "Saturated: lanes {lanes}" if len(saturated) > 1 else "Saturated: lane {lanes}",
                        self._language, lanes=lane_ranges(saturated),
                    )
                    short_check = tr(
                        "Sat. lanes {lanes}" if len(saturated) > 1 else "Sat. lane {lanes}",
                        self._language, lanes=lane_ranges(saturated),
                    )
                self._check_texts.append((check, short_check))
                item = self._set_text(index, _CHECK_COLUMN, check)
                item.setToolTip(check)
                if saturated:
                    item.setForeground(theming.color(_WARNING_COLOR))
                self._rows_table.setRowHeight(index, 30)
        finally:
            self._updating = False
        self._fill_details()
        has_rows = bool(rows)
        self._empty_label.setVisible(not has_rows)
        self._rows_table.setVisible(has_rows)
        self._details_btn.setEnabled(has_rows)
        self._details_table.setVisible(has_rows and self._details_btn.isChecked())
        self._show_warnings()
        self._fit_row_columns()

    def clear(self) -> None:
        self.show_session(QuantSession())
        self._session = None

    def records_dataframe(self) -> pd.DataFrame:
        """Every measured box as one row (what Details shows, plus box positions)."""
        return pd.DataFrame(self._records)

    def row_count(self) -> int:
        return len(self._row_keys)

    # ── Internals ──────────────────────────────────────────────────────────────

    def eventFilter(self, watched, event) -> bool:  # noqa: N802
        if watched is self._rows_table.viewport() and event.type() == QEvent.Type.Resize:
            self._fit_row_columns()
        return super().eventFilter(watched, event)

    def _fit_row_columns(self) -> None:
        """Share the free width between the row column and the Check column.

        "Row 1 (#1–#9)" is always shown in full, because it says which boxes on
        the image the row is.  The file name after it gets what is left once
        Check shows its text; when it is tight, Check writes "Sat." for
        "Saturated:" (the full text is in its tooltip and in the note under the list).
        """
        table = self._rows_table
        header = table.horizontalHeader()
        table.ensurePolished()
        metrics = table.fontMetrics()

        def cell_width(row: int, column: int) -> int:
            """What the cell needs to show its text in full, as the view draws it.

            A few pixels more than the size hint: at exactly the hinted width
            the view still cuts the last letters.
            """
            return table.sizeHintForIndex(table.model().index(row, column)).width() + 4

        was_updating, self._updating = self._updating, True
        try:
            # Measured with the texts in full: what the view itself asks for.
            for index, (text, _short) in enumerate(self._check_texts):
                item = table.item(index, _CHECK_COLUMN)
                if item is not None and item.text() != text:
                    item.setText(text)
            check_widths = [cell_width(index, _CHECK_COLUMN) for index in range(table.rowCount())]
            # Around a text: the item padding of the stylesheet plus the cell margin.
            padding = 20
            first = table.item(0, _ROW_COLUMN)
            if first is not None:
                padding = max(
                    padding, cell_width(0, _ROW_COLUMN) - metrics.horizontalAdvance(first.text())
                )
            others = sum(
                header.sectionSize(column) for column in range(table.columnCount())
                if column not in (_ROW_COLUMN, _CHECK_COLUMN)
            )
            available = table.viewport().width() - others
            needed = max(self._row_label_widths, default=0) + padding
            needed = max(needed, header.sectionSizeHint(_ROW_COLUMN))
            full = max(needed, table.sizeHintForColumn(_ROW_COLUMN))
            check_wanted = max(max(check_widths, default=0), header.sectionSizeHint(_CHECK_COLUMN))
            row_width = min(full, max(needed, available - check_wanted))
            check_width = max(header.sectionSizeHint(_CHECK_COLUMN), available - row_width)
            if header.sectionSize(_ROW_COLUMN) != row_width:
                table.setColumnWidth(_ROW_COLUMN, row_width)
            if header.sectionSize(_CHECK_COLUMN) != check_width:
                table.setColumnWidth(_CHECK_COLUMN, check_width)
            for index, (_text, short) in enumerate(self._check_texts):
                item = table.item(index, _CHECK_COLUMN)
                if item is not None and check_widths[index] > check_width:
                    item.setText(short)
        finally:
            self._updating = was_updating

    def _set_text(self, row: int, column: int, text: str, *, centre: bool = False) -> QTableWidgetItem:
        item = QTableWidgetItem(text)
        item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
        if centre:
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
        self._rows_table.setItem(row, column, item)
        return item

    def _fill_details(self) -> None:
        self._details_table.setRowCount(len(self._records))
        for row_index, record in enumerate(self._records):
            for column, key in enumerate(_DETAIL_COLUMNS):
                value = record.get(key)
                text = "" if value is None or (isinstance(value, float) and pd.isna(value)) else str(value)
                item = QTableWidgetItem(text)
                item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                if key == "Saturated pixels" and value:
                    item.setForeground(theming.color(_WARNING_COLOR))
                self._details_table.setItem(row_index, column, item)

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
        mismatched = [
            str(details["replicate"]) for code, details in self._warnings if code == "lane_mismatch"
        ]
        lines: list[str] = []
        if saturated:
            lines.append(tr(
                "Saturated pixels in {where}. A saturated band is underestimated: "
                "use a shorter exposure for quantification.",
                self._language, where="; ".join(saturated),
            ))
        if mismatched:
            lines.append(tr(
                "Replicate {replicates}: the target row and its loading control have "
                "different numbers of lanes.",
                self._language, replicates=", ".join(mismatched),
            ))
        self._warning_label.setText("\n".join(lines))
        self._warning_label.setVisible(bool(lines))

    def _on_details_toggled(self, checked: bool) -> None:
        self._details_table.setVisible(bool(checked) and bool(self._row_keys))

    def _delete_button(self, index: int) -> QToolButton | None:
        holder = self._rows_table.cellWidget(index, _DELETE_COLUMN)
        return holder.findChild(QToolButton) if holder is not None else None

    def _on_delete_clicked(self) -> None:
        if self._updating:
            return
        button = self.sender()
        for index, key in enumerate(self._row_keys):
            if self._delete_button(index) is button:
                self.rowDeleteRequested.emit(key[0], key[1])
                return

    def _on_role_picked(self, picked: int) -> None:
        if self._updating or not 0 <= picked < len(_ROLE_LABELS):
            return
        combo = self.sender()
        for index, key in enumerate(self._row_keys):
            if self._rows_table.cellWidget(index, _ROLE_COLUMN) is combo:
                self.roleChanged.emit(key[0], key[1], _ROLE_LABELS[picked][0])
                return

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._updating or item.column() != _NAME_COLUMN:
            return
        if 0 <= item.row() < len(self._row_keys):
            key = self._row_keys[item.row()]
            self.nameChanged.emit(key[0], key[1], item.text().strip())
