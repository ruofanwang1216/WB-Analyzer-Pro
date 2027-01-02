"""Data table and bar chart of the Quantify & Plot workspace."""
from __future__ import annotations

from collections.abc import Callable
import base64
import copy
from dataclasses import dataclass, field
import math
from pathlib import Path
import re

from PySide6.QtCore import Qt, Signal, QBuffer, QByteArray, QEvent, QIODevice, QLineF, QMarginsF, QPoint, QPointF, QRect, QRectF, QSize, QSizeF, QTimer
from PySide6.QtGui import (
    QBrush,
    QColor,
    QFont,
    QFontMetrics,
    QImage,
    QKeySequence,
    QPageLayout,
    QPageSize,
    QPainter,
    QPdfWriter,
    QPen,
    QPolygonF,
    QTransform,
)
from PySide6.QtWidgets import (
    QAbstractItemView,
    QMenu,
    QApplication,
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDialog,
    QFontComboBox,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QDoubleSpinBox,
    QStackedWidget,
    QScrollArea,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
import numpy as np
import pandas as pd
from shiboken6 import isValid

from config.settings import (
    COLOR_ACCENT,
    COLOR_ACCENT_DARK,
    COLOR_ACCENT_LIGHT,
    COLOR_ACCENT_TEXT,
    COLOR_BG,
    COLOR_BORDER,
    COLOR_BORDER_LIGHT,
    COLOR_SURFACE,
    COLOR_RESULTS_HD,
    COLOR_TEXT,
    COLOR_TEXT_MUTED,
)
from gui import theming
from core import densitometry_workbook, normalization
from core.normalization import ERROR_KINDS, ERROR_SD
from core.quant_session import (
    METRIC_LABEL, METRIC_MEAN, METRIC_NET, METRIC_RAW, METRICS,
    REFERENCE_NONE, ROLE_LOADING,
)
from utils.i18n import LANG_EN, LANG_ZH_CN, tr
from gui.localization import MessageBox, translate_widget_tree


class _DSpin(QDoubleSpinBox):
    """QDoubleSpinBox that selects all text on click for easy replacement."""
    def mousePressEvent(self, event):
        super().mousePressEvent(event)
        self.lineEdit().selectAll()
    def focusInEvent(self, event):
        super().focusInEvent(event)
        self.lineEdit().selectAll()


def _index_to_group_label(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA, 27 -> AB ..."""
    n = index + 1
    chars: list[str] = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        chars.append(chr(ord("A") + rem))
    return "".join(reversed(chars))


class _ColumnTableWidget(QTableWidget):
    deleteRequested = Signal()

    copy_label: Callable[[], str] = staticmethod(lambda: "Copy")

    def _label_text(self, row: int, column: int) -> str:
        """Text of a label cell; a row inside a merged cell reads the cell above."""
        while row >= 0:
            item = self.item(row, column)
            if item is not None:
                return item.text()
            row -= 1
        return ""

    def selection_as_text(self) -> str:
        """The selected cells as tab-separated lines, for a spreadsheet.

        One cell gives its own text.  Several cells give a rectangle: the
        values in full (not as the narrow column shows them), with the group
        names above and the Replicate and Role labels on the left.
        """
        cells = {
            (index.row(), index.column()) for index in self.selectedIndexes()
            if not self.isRowHidden(index.row()) and not self.isColumnHidden(index.column())
        }
        if not cells:
            return ""
        if len(cells) == 1:
            row, column = next(iter(cells))
            return self._label_text(row, column)
        rows = sorted({row for row, _ in cells})
        columns = sorted({column for _, column in cells if column >= 2})
        head = [0, 1] + columns

        def header(column: int) -> str:
            item = self.horizontalHeaderItem(column)
            return item.text() if item is not None else ""

        def cell(row: int, column: int) -> str:
            if column < 2:
                return self._label_text(row, column)
            item = self.item(row, column)
            return item.text() if item is not None and (row, column) in cells else ""

        lines = ["\t".join(header(column) for column in head)]
        lines += ["\t".join(cell(row, column) for column in head) for row in rows]
        return "\n".join(line.replace("\r", " ") for line in lines)

    def copy_selection(self) -> None:
        text = self.selection_as_text()
        if text:
            QApplication.clipboard().setText(text)

    def contextMenuEvent(self, event) -> None:
        if self.state() == QAbstractItemView.State.EditingState:
            super().contextMenuEvent(event)
            return
        index = self.indexAt(event.pos())
        if index.isValid() and not self.selectionModel().isSelected(index):
            self.setCurrentCell(index.row(), index.column())
        menu = QMenu(self)
        action = menu.addAction(self.copy_label())
        action.setShortcut(QKeySequence.StandardKey.Copy)
        action.setEnabled(bool(self.selectedIndexes()))
        action.triggered.connect(self.copy_selection)
        menu.exec(event.globalPos())

    def keyPressEvent(self, event) -> None:
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_selection()
            event.accept()
            return
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self.deleteRequested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _ValueHelpButton(QToolButton):
    """A small "?": a click shows how each value is calculated, until the next click."""

    def __init__(self, language: Callable[[], str], parent=None) -> None:
        super().__init__(parent)
        self._language = language
        self._popup: QLabel | None = None
        self.setObjectName("value_help_btn")
        self.setText("?")
        self.setFixedSize(16, 16)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet(
            "QToolButton#value_help_btn { background: transparent; "
            f"border: 1px solid {COLOR_BORDER}; border-radius: 8px; /* exact */ color: {COLOR_TEXT_MUTED}; "
            "font-size: 10px; font-weight: 600; padding: 0px; }"
            f"QToolButton#value_help_btn:hover {{ border-color: {COLOR_ACCENT}; "
            f"color: {COLOR_ACCENT}; }}"
        )
        self.clicked.connect(self.show_help)

    def help_html(self) -> str:
        language = self._language()
        lines = "".join(
            f"<p style='margin:0 0 6px 0'><b>{tr(name, language)}</b><br>{tr(text, language)}</p>"
            for name, text in VALUE_HELP
        )
        return f"{lines}<p style='margin:0'><i>{tr(VALUE_HELP_NOTE, language)}</i></p>"

    def help_is_open(self) -> bool:
        return self._popup is not None

    def show_help(self) -> None:
        """Open the note, or close it when it is open."""
        if self._popup is not None:
            self.close_help()
            return
        # A label inside the app's own window, not a window of its own: a
        # separate popup window takes every click for itself and, on macOS,
        # stayed open with the app not answering.  It stays until the next
        # click or Esc, so it can be read.
        window = self.window()
        popup = QLabel(self.help_html(), window)
        popup.setObjectName("valueHelpPopup")
        popup.setTextFormat(Qt.TextFormat.RichText)
        popup.setWordWrap(True)
        popup.setFixedWidth(330)
        popup.setStyleSheet(
            f"QLabel#valueHelpPopup {{ background-color: {COLOR_SURFACE}; color: {COLOR_TEXT}; "
            f"border: 1px solid {COLOR_BORDER}; padding: 10px 12px; font-size: 12px; }}"
        )
        popup.adjustSize()
        corner = self.mapTo(window, self.rect().bottomLeft()) + QPoint(0, 4)
        popup.move(
            max(0, min(corner.x(), window.width() - popup.width())),
            max(0, min(corner.y(), window.height() - popup.height())),
        )
        popup.raise_()
        popup.show()
        self._popup = popup
        self.destroyed.connect(popup.deleteLater)
        QApplication.instance().installEventFilter(self)

    def close_help(self) -> None:
        popup, self._popup = self._popup, None
        if popup is None:
            return
        app = QApplication.instance()
        if app is not None:
            app.removeEventFilter(self)
        popup.hide()
        popup.deleteLater()

    def eventFilter(self, watched, event) -> bool:
        # Only installed while the note is open.  A click anywhere closes the
        # note and still does what it would have done; Esc only closes it.
        if self._popup is None:
            return False
        kind = event.type()
        if kind == QEvent.Type.MouseButtonPress:
            # Widgets only: the same press also passes the window object first.
            # A press on the "?" itself closes through clicked.
            if isinstance(watched, QWidget) and watched is not self:
                self.close_help()
        elif kind == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape:
            self.close_help()
            return True
        elif kind in (QEvent.Type.WindowDeactivate, QEvent.Type.Resize) and watched is self.window():
            self.close_help()
        return False

    def hideEvent(self, event) -> None:
        self.close_help()
        super().hideEvent(event)


class _PreviewScrollArea(QScrollArea):
    clicked = Signal()
    resized = Signal()

    def mousePressEvent(self, event) -> None:
        self.clicked.emit()
        super().mousePressEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self.resized.emit()


class _GroupHeaderView(QHeaderView):
    groupRenameRequested = Signal(int)
    groupClicked = Signal(int)

    def __init__(self, orientation: Qt.Orientation, parent=None) -> None:
        super().__init__(orientation, parent)
        self.setSectionsClickable(True)
        self.setHighlightSections(False)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_custom_context_menu)
        self.sectionClicked.connect(self._on_section_clicked)

    def _on_custom_context_menu(self, pos) -> None:
        section = self.logicalIndexAt(pos)
        if section >= 2:
            self.groupRenameRequested.emit(section - 2)

    def _on_section_clicked(self, section: int) -> None:
        if section >= 2:
            self.groupClicked.emit(section - 2)


DEFAULT_Y_TITLE = "Relative Protein Level"
ERROR_KIND_TOOLTIP = (
    "What the error bars show. SD: the spread of the replicates. "
    "SEM: SD ÷ √n. 95% CI: SEM × t. A group with one replicate has no error bar."
)
NO_SPREAD_TOOLTIP = (
    "Every group has one replicate, so no error bar can be drawn: SD, SEM and 95% CI "
    "all need at least two replicates of the protein."
)
DATA_POINTS_TOOLTIP = "Show every replicate as a point on its bar."
# Why the chart is empty.  A table that follows the images draws a target row
# also when nothing was measured to divide it by; a table typed by hand needs
# the two rows, as it always did.
CHART_NEEDS_A_TARGET = "The chart appears here once a target row is measured."
CHART_NEEDS_TYPED_PAIR = (
    "The chart appears here once a target row and its loading control are measured."
)
CHART_NEEDS_A_PARTNER = (
    "No chart yet: no lane has both a target value and a value to divide it by. "
    "To chart the target alone, set Divide by to Nothing."
)
CHART_NEEDS_A_CONTROL_ABOVE_ZERO = (
    "No chart: the values of the control group average 0, so nothing can be shown "
    "relative to it. Choose another control group."
)
# What the bars of a target that is not divided show (kept in the experiment
# file): one of METRICS as measured, or the value of the data table ÷ the mean
# of the control group.
CHART_RELATIVE = "relative"
CHART_KINDS = METRICS + (CHART_RELATIVE,)
# Behind the "?" beside the name of the value and beside Y axis: how each
# value is made.
VALUE_HELP = (
    ("Band intensity", "Area of the band's peak above the baseline on the lane curve. "
                       "Background removed."),
    ("Relative", "Band intensity (÷ loading control, if there is one) "
                 "÷ mean of the control group."),
)
VALUE_HELP_NOTE = "Band intensity is the same quantity as Area in the ImageJ Gel Analyzer."
# The column of the exported points when the bars show another value than the table.
CHART_COLUMN = {
    METRIC_NET: "Band intensity of the box",
    METRIC_RAW: "Raw volume of the box",
    METRIC_MEAN: "Mean pixel value of the box",
}
# Every kind of value keeps its own axis range: a range set for one means
# nothing on another.
_AXIS_RANGE_FIELDS = ("y_auto", "y_min", "y_max", "y_major_interval", "y_minor_interval")
_AXIS_RANGE_DEFAULT = (True, None, None, None, None)
DIVIDE_BY_TOOLTIP = "What this protein is divided by in the data table and the chart."
NOTHING_TO_DIVIDE_BY_TOOLTIP = (
    "No loading control was measured for this protein, so it is shown as it was measured. "
    "Measure a loading control row to divide by it."
)
BLANK_MARK_TOOLTIP = (
    "Mark lanes that are not above blank with a dagger in the table and the chart. "
    "Untick to use the table and chart without the mark; the workbook still says which they are."
)


@dataclass
class FigureStyleConfig:
    """Visual style of the quantification bar graph.

    The defaults follow GraphPad Prism's "Column bar, mean with SD" look:
    bold Arial, heavy black axes with outward ticks, gray bars with a black
    outline, black SD error bars, 45 degree group labels.
    """

    font_family: str = "Arial"
    plot_width: int = 320
    # Prism keeps each column the same width, so the x axis grows with the
    # number of groups until the user sets a width by hand.
    plot_width_auto: bool = True
    plot_height: int = 340
    title: str = ""
    title_font_size: int = 16
    title_bold: bool = True
    title_alignment: str = "center"  # left, center, right
    title_offset_x: int = 0
    title_offset_y: int = 0
    x_title: str = ""
    x_title_font_size: int = 14
    x_title_bold: bool = True
    x_title_offset_x: int = 0
    x_title_offset_y: int = 0
    y_title: str = DEFAULT_Y_TITLE
    y_title_font_size: int = 17
    y_title_bold: bool = True
    y_title_offset_x: int = 0
    y_title_offset_y: int = 0
    y_auto: bool = True
    y_min: float | None = None
    y_max: float | None = None
    y_major_interval: float | None = None
    y_minor_interval: float | None = None
    tick_label_font_size: int = 16
    tick_label_bold: bool = True
    frame_style: str = "left_bottom"  # no_frame, left_bottom, box_frame
    show_major_grid: bool = False
    major_grid_color: QColor = field(default_factory=lambda: QColor("#E0E0E0"))
    major_grid_width: float = 1.0
    major_grid_style: str = "solid"  # solid, dashed, dotted
    show_minor_grid: bool = False
    minor_grid_color: QColor = field(default_factory=lambda: QColor("#F0F0F0"))
    minor_grid_width: float = 0.8
    minor_grid_style: str = "dotted"  # solid, dashed, dotted
    show_x_tick_labels: bool = True
    x_tick_rotation: int = 45
    x_axis_thickness: float = 3.0
    y_axis_thickness: float = 3.0
    show_minor_tick_labels: bool = False
    bar_width: float = 0.62
    bar_border_width: float = 3.0
    bar_palette: str = "single"  # key of BAR_PALETTES, or "single"
    show_error: bool = True
    error_kind: str = ERROR_SD  # sd, sem or ci95 (core.normalization.ERROR_KINDS)
    error_thickness: float = 1.5
    show_scatter: bool = False
    # The dagger on a lane that is not above blank (table, chart and legend).
    show_blank_mark: bool = True
    scatter_size: float = 6.0
    colors: dict[str, QColor] = field(
        default_factory=lambda: {
            "bar": QColor("#A6A6A6"),
            "border": QColor("#000000"),
            "error": QColor("#000000"),
            "scatter": QColor("#000000"),
        }
    )


# Per-group bar fills. "prism" follows the light blue / indigo / crimson
# scheme of a typical Prism figure; the others are common journal choices.
BAR_PALETTES: dict[str, tuple[str, list[str]]] = {
    "prism": ("Prism Colors", ["#7EA2F5", "#3A4BB5", "#A51C29", "#F2A541", "#5DAE8B", "#8C6BC0", "#E27D9E", "#9AA5B1"]),
    "grayscale": ("Grayscale", ["#FFFFFF", "#BDBDBD", "#7A7A7A", "#3C3C3C", "#E3E3E3", "#9E9E9E", "#5C5C5C", "#1E1E1E"]),
    "colorblind": ("Colorblind Safe", ["#56B4E9", "#E69F00", "#009E73", "#CC79A7", "#0072B2", "#D55E00", "#F0E442", "#999999"]),
    "pastel": ("Soft Pastel", ["#A9C5EB", "#F4B6B0", "#B5DCC0", "#F7D59C", "#CDB8E0", "#9FD4D6", "#F2C1D9", "#CFCFCF"]),
    "single": ("Single Color", []),
}


def bar_fill_color(cfg: "FigureStyleConfig", index: int) -> QColor:
    palette = BAR_PALETTES.get(cfg.bar_palette, ("", []))[1]
    if not palette:
        return QColor(cfg.colors.get("bar", QColor("#A6A6A6")))
    return QColor(palette[index % len(palette)])


def _copy_style_config_into(target: FigureStyleConfig, source: FigureStyleConfig) -> None:
    for key, value in source.__dict__.items():
        if key == "colors":
            setattr(target, key, {k: QColor(v) for k, v in value.items()})
        elif isinstance(value, QColor):
            setattr(target, key, QColor(value))
        else:
            setattr(target, key, copy.deepcopy(value))


def _clone_style_config(source: FigureStyleConfig) -> FigureStyleConfig:
    target = FigureStyleConfig()
    _copy_style_config_into(target, source)
    return target


def style_config_to_dict(cfg: FigureStyleConfig) -> dict:
    """The look of the chart as plain data (colours as "#AARRGGBB")."""
    out: dict = {}
    for key, value in cfg.__dict__.items():
        if key == "colors":
            out[key] = {k: QColor(v).name(QColor.NameFormat.HexArgb) for k, v in value.items()}
        elif isinstance(value, QColor):
            out[key] = value.name(QColor.NameFormat.HexArgb)
        else:
            out[key] = copy.deepcopy(value)
    return out


def style_config_from_dict(data: dict | None) -> FigureStyleConfig:
    """A chart look read back; anything missing or unreadable keeps its default."""
    cfg = FigureStyleConfig()
    for key, value in (data or {}).items():
        if key not in cfg.__dict__:
            continue
        default = getattr(cfg, key)
        if key == "colors":
            if isinstance(value, dict):
                for name, colour in value.items():
                    if QColor(str(colour)).isValid():
                        cfg.colors[str(name)] = QColor(str(colour))
        elif isinstance(default, QColor):
            if QColor(str(value)).isValid():
                setattr(cfg, key, QColor(str(value)))
        elif isinstance(default, bool):
            setattr(cfg, key, bool(value))
        elif isinstance(default, (int, float)) and not isinstance(value, (int, float)):
            continue
        elif isinstance(default, str) and not isinstance(value, str):
            continue
        elif isinstance(default, int) and not isinstance(default, bool):
            setattr(cfg, key, int(value))
        else:
            setattr(cfg, key, value)
    if cfg.error_kind not in dict(ERROR_KINDS):
        cfg.error_kind = ERROR_SD
    return cfg


def _style_config_signature(cfg: FigureStyleConfig) -> tuple:
    parts: list[tuple[str, object]] = []
    for key in sorted(cfg.__dict__.keys()):
        value = getattr(cfg, key)
        if key == "colors":
            colors = tuple(sorted((k, QColor(v).name()) for k, v in value.items()))
            parts.append((key, colors))
        elif isinstance(value, QColor):
            parts.append((key, value.name()))
        else:
            parts.append((key, value))
    return tuple(parts)


# The chart style window in the look of the rest of the app (source palette;
# the theme translates it for dark mode).  Number fields are plain pills like
# the Groups and Replicates fields: type, scroll or use the arrow keys.
_CHART_STYLE_DIALOG_CSS = (
    f"QDialog {{ background-color: {COLOR_BG}; }}"
    f"QLabel {{ background: transparent; color: {COLOR_TEXT_MUTED}; font-size: 12px; }}"
    f"QCheckBox {{ background: transparent; color: {COLOR_TEXT}; font-size: 13px; }}"
    "QListWidget {"
    f"background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER};"
    "border-radius: 8px; padding: 4px; outline: none; font-size: 13px;"
    "}"
    f"QListWidget::item {{ padding: 6px 10px; border-radius: 6px; color: {COLOR_TEXT}; }}"
    "QListWidget::item:selected {"
    f"background-color: {COLOR_ACCENT_LIGHT}; color: {COLOR_ACCENT_TEXT};"
    "}"
    "QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {"
    f"background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER};"
    f"border-radius: 6px; padding: 3px 8px; min-height: 20px; color: {COLOR_TEXT};"
    "font-size: 13px;"
    "}"
    "QLineEdit:focus, QSpinBox:focus, QDoubleSpinBox:focus, QComboBox:focus {"
    f"border: 1px solid {COLOR_ACCENT};"
    "}"
    "QSpinBox::up-button, QDoubleSpinBox::up-button,"
    "QSpinBox::down-button, QDoubleSpinBox::down-button"
    "{ subcontrol-origin: border; width: 0px; }"
    "QComboBox::drop-down { border: none; width: 22px; }"
    "QComboBox::down-arrow {"
    "image: url(theme:chevron-down); width: 10px; height: 10px; margin-right: 8px;"
    "}"
    "QPushButton {"
    f"background-color: {COLOR_SURFACE}; border: 1px solid {COLOR_BORDER};"
    f"border-radius: 7px; color: {COLOR_TEXT}; padding: 5px 14px;"
    "font-size: 13px; font-weight: 600;"
    "}"
    f"QPushButton:hover {{ background-color: {COLOR_ACCENT_LIGHT}; }}"
    "QPushButton#chartStyleOkButton {"
    f"background-color: {COLOR_ACCENT}; border: 1px solid {COLOR_ACCENT_DARK};"
    f"color: {COLOR_SURFACE};"
    "}"
    f"QPushButton#chartStyleOkButton:hover {{ background-color: {COLOR_ACCENT_DARK}; }}"
)


class FigureControlDialog(QDialog):
    styleChanged = Signal()
    confirmRequested = Signal()
    undoRequested = Signal()
    cancelRequested = Signal()

    _SECTIONS: list[tuple[str, str]] = [
        ("General", "general"),
        ("Axis", "axis"),
        ("Frame", "frame"),
        ("Style", "style"),
    ]

    def __init__(
        self,
        style_config: FigureStyleConfig,
        *,
        initial_section: str = "general",
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Chart Style")
        self.setStyleSheet(_CHART_STYLE_DIALOG_CSS)
        self.resize(640, 420)
        self._cfg = style_config
        self._language = LANG_EN
        self._color_buttons: dict[str, QPushButton] = {}
        self._build_ui(initial_section)

    def set_language(self, language: str) -> None:
        self._language = language
        self.setWindowTitle(tr("Chart Style", language))
        translate_widget_tree(self, language, combo_items=False)

    def _build_ui(self, initial_section: str) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(12)

        self._sidebar = QListWidget()
        self._sidebar.setFixedWidth(130)
        for label, _key in self._SECTIONS:
            self._sidebar.addItem(label)
        root.addWidget(self._sidebar, 0)

        right = QVBoxLayout()
        right.setContentsMargins(0, 0, 0, 0)
        right.setSpacing(8)
        self._stack = QStackedWidget()
        right.addWidget(self._stack, 1)
        button_row = QHBoxLayout()
        button_row.setContentsMargins(0, 0, 0, 0)
        button_row.setSpacing(8)
        button_row.addStretch(1)

        apply_btn = QPushButton("Apply")
        apply_btn.setToolTip("Apply all parameter changes to the figure")
        apply_btn.clicked.connect(self.confirmRequested.emit)
        button_row.addWidget(apply_btn)

        cancel_btn = QPushButton("Cancel")
        cancel_btn.setToolTip("Discard changes and close")
        cancel_btn.clicked.connect(self.cancelRequested.emit)
        button_row.addWidget(cancel_btn)

        ok_btn = QPushButton("OK")
        ok_btn.setObjectName("chartStyleOkButton")
        ok_btn.setToolTip("Apply changes, save, and close")
        ok_btn.clicked.connect(lambda: (self.confirmRequested.emit(), self.accept()))
        button_row.addWidget(ok_btn)
        right.addLayout(button_row)
        root.addLayout(right, 1)

        self._stack.addWidget(self._build_general_panel())
        self._stack.addWidget(self._build_axis_panel())
        self._stack.addWidget(self._build_frame_panel())
        self._stack.addWidget(self._build_style_panel())

        self._sidebar.currentRowChanged.connect(self._stack.setCurrentIndex)
        keys = [key for _label, key in self._SECTIONS]
        index = keys.index(initial_section) if initial_section in keys else 0
        self._sidebar.setCurrentRow(index)

    def keyPressEvent(self, event) -> None:
        """Pressing Return/Enter triggers Apply (confirms current parameters)."""
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.confirmRequested.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def switch_to_section(self, section: str) -> None:
        aliases = {
            "title": "general",
            "x_axis": "axis",
            "y_axis": "axis",
            "bars_style": "style",
            "colors": "style",
        }
        section = aliases.get(section, section)
        keys = [key for _label, key in self._SECTIONS]
        if section in keys:
            self._sidebar.setCurrentRow(keys.index(section))
            self.raise_()
            self.activateWindow()

    def _emit_changed(self) -> None:
        self.styleChanged.emit()

    def _apply_defaults(self) -> None:
        _copy_style_config_into(self._cfg, FigureStyleConfig())

    def _build_general_panel(self) -> QWidget:
        panel = QWidget()
        form = QFormLayout(panel)
        form.setContentsMargins(6, 6, 6, 6)
        form.setSpacing(8)

        plot_width_spin = _DSpin()
        plot_width_spin.setRange(120, 4000)
        plot_width_spin.setDecimals(0)
        plot_width_spin.setValue(float(self._cfg.plot_width))
        plot_width_spin.valueChanged.connect(
            lambda value: (
                setattr(self._cfg, "plot_width", int(value)),
                setattr(self._cfg, "plot_width_auto", False),
                self._emit_changed(),
            )
        )
        form.addRow("Plot Width", plot_width_spin)

        plot_height_spin = _DSpin()
        plot_height_spin.setRange(200, 3000)
        plot_height_spin.setDecimals(0)
        plot_height_spin.setValue(float(self._cfg.plot_height))
        plot_height_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "plot_height", int(value)), self._emit_changed())
        )
        form.addRow("Plot Height", plot_height_spin)

        title_edit = QLineEdit(self._cfg.title)
        title_edit.textChanged.connect(lambda text: (setattr(self._cfg, "title", text), self._emit_changed()))
        form.addRow("Figure Title", title_edit)

        size_spin = _DSpin()
        size_spin.setRange(8, 48)
        size_spin.setDecimals(0)
        size_spin.setValue(float(self._cfg.title_font_size))
        size_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "title_font_size", int(value)), self._emit_changed())
        )
        form.addRow("Font Size", size_spin)

        bold_chk = QCheckBox("Bold")
        bold_chk.setChecked(self._cfg.title_bold)
        bold_chk.toggled.connect(
            lambda checked: (setattr(self._cfg, "title_bold", bool(checked)), self._emit_changed())
        )
        form.addRow("", bold_chk)

        font_combo = QFontComboBox()
        font_combo.setCurrentFont(QFont(self._cfg.font_family))
        font_combo.currentFontChanged.connect(
            lambda font: (setattr(self._cfg, "font_family", font.family()), self._emit_changed())
        )
        form.addRow("Font", font_combo)

        align_combo = QComboBox()
        align_combo.addItems(["left", "center", "right"])
        align_combo.setCurrentText(self._cfg.title_alignment)
        align_combo.currentTextChanged.connect(
            lambda text: (setattr(self._cfg, "title_alignment", text), self._emit_changed())
        )
        form.addRow("Alignment", align_combo)

        reset_btn = QPushButton("Reset Visual Style")
        reset_btn.clicked.connect(lambda: (self._apply_defaults(), self._emit_changed()))
        form.addRow("", reset_btn)
        return panel

    def _build_axis_panel(self) -> QWidget:
        panel = QWidget()
        root = QVBoxLayout(panel)
        root.setContentsMargins(6, 6, 6, 6)
        root.setSpacing(10)

        x_label = QLabel("X Axis")
        x_label.setStyleSheet("font-weight: 700; color: #3A4A56;")
        root.addWidget(x_label)

        x_form = QFormLayout()
        x_form.setContentsMargins(0, 0, 0, 0)
        x_form.setSpacing(8)

        x_title_edit = QLineEdit(self._cfg.x_title)
        x_title_edit.textChanged.connect(lambda text: (setattr(self._cfg, "x_title", text), self._emit_changed()))
        x_form.addRow("Title", x_title_edit)

        x_size_spin = _DSpin()
        x_size_spin.setRange(8, 48)
        x_size_spin.setDecimals(0)
        x_size_spin.setValue(float(self._cfg.x_title_font_size))
        x_size_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "x_title_font_size", int(value)), self._emit_changed())
        )
        x_form.addRow("Font Size", x_size_spin)

        show_ticks_chk = QCheckBox("Show tick labels")
        show_ticks_chk.setChecked(self._cfg.show_x_tick_labels)
        show_ticks_chk.toggled.connect(
            lambda checked: (setattr(self._cfg, "show_x_tick_labels", bool(checked)), self._emit_changed())
        )
        x_form.addRow("", show_ticks_chk)

        rotation_spin = _DSpin()
        rotation_spin.setRange(-180, 180)
        rotation_spin.setSingleStep(15)
        rotation_spin.setSuffix("°")
        rotation_spin.setDecimals(0)
        rotation_spin.setValue(float(self._cfg.x_tick_rotation))
        rotation_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "x_tick_rotation", int(value)), self._emit_changed())
        )
        x_form.addRow("Title Rotation", rotation_spin)

        x_thick_spin = _DSpin()
        x_thick_spin.setRange(0.5, 5.0)
        x_thick_spin.setSingleStep(0.25)
        x_thick_spin.setDecimals(1)
        x_thick_spin.setValue(float(self._cfg.x_axis_thickness))
        x_thick_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "x_axis_thickness", float(value)), self._emit_changed())
        )
        x_form.addRow("Axis Thickness", x_thick_spin)
        root.addLayout(x_form)

        y_label = QLabel("Y Axis")
        y_label.setStyleSheet("font-weight: 700; color: #3A4A56;")
        root.addWidget(y_label)

        y_form = QFormLayout()
        y_form.setContentsMargins(0, 0, 0, 0)
        y_form.setSpacing(8)

        y_title_edit = QLineEdit(self._cfg.y_title)
        y_title_edit.textChanged.connect(lambda text: (setattr(self._cfg, "y_title", text), self._emit_changed()))
        y_form.addRow("Title", y_title_edit)

        y_size_spin = _DSpin()
        y_size_spin.setRange(8, 48)
        y_size_spin.setDecimals(0)
        y_size_spin.setValue(float(self._cfg.y_title_font_size))
        y_size_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "y_title_font_size", int(value)), self._emit_changed())
        )
        y_form.addRow("Font Size", y_size_spin)

        auto_chk = QCheckBox("Auto range")
        auto_chk.setChecked(self._cfg.y_auto)
        y_form.addRow("", auto_chk)

        min_spin = _DSpin()
        min_spin.setDecimals(4)
        min_spin.setRange(-1e9, 1e9)
        min_spin.setValue(0.0 if self._cfg.y_min is None else float(self._cfg.y_min))
        y_form.addRow("Min", min_spin)

        max_spin = _DSpin()
        max_spin.setDecimals(4)
        max_spin.setRange(-1e9, 1e9)
        max_spin.setValue(1.0 if self._cfg.y_max is None else float(self._cfg.y_max))
        y_form.addRow("Max", max_spin)

        major_spin = _DSpin()
        major_spin.setDecimals(4)
        major_spin.setRange(0.0, 1e9)
        major_spin.setValue(0.0 if self._cfg.y_major_interval is None else float(self._cfg.y_major_interval))
        y_form.addRow("Major Interval", major_spin)

        minor_spin = _DSpin()
        minor_spin.setDecimals(4)
        minor_spin.setRange(0.0, 1e9)
        minor_spin.setValue(0.0 if self._cfg.y_minor_interval is None else float(self._cfg.y_minor_interval))
        y_form.addRow("Minor Interval", minor_spin)

        y_thick_spin = _DSpin()
        y_thick_spin.setRange(0.5, 5.0)
        y_thick_spin.setSingleStep(0.25)
        y_thick_spin.setDecimals(1)
        y_thick_spin.setValue(float(self._cfg.y_axis_thickness))
        y_thick_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "y_axis_thickness", float(value)), self._emit_changed())
        )
        y_form.addRow("Axis Thickness", y_thick_spin)

        tick_size_spin = _DSpin()
        tick_size_spin.setRange(6, 32)
        tick_size_spin.setSingleStep(1)
        tick_size_spin.setDecimals(0)
        tick_size_spin.setValue(float(self._cfg.tick_label_font_size))
        tick_size_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "tick_label_font_size", int(value)), self._emit_changed())
        )
        y_form.addRow("Tick Font Size", tick_size_spin)

        minor_labels_chk = QCheckBox("Show minor tick labels")
        minor_labels_chk.setChecked(self._cfg.show_minor_tick_labels)
        minor_labels_chk.toggled.connect(
            lambda checked: (setattr(self._cfg, "show_minor_tick_labels", bool(checked)), self._emit_changed())
        )
        y_form.addRow("", minor_labels_chk)

        def _update_enabled() -> None:
            manual = not auto_chk.isChecked()
            min_spin.setEnabled(manual)
            max_spin.setEnabled(manual)

        def _apply() -> None:
            self._cfg.y_auto = bool(auto_chk.isChecked())
            self._cfg.y_min = float(min_spin.value())
            self._cfg.y_max = float(max_spin.value())
            self._cfg.y_major_interval = None if major_spin.value() <= 0 else float(major_spin.value())
            self._cfg.y_minor_interval = None if minor_spin.value() <= 0 else float(minor_spin.value())
            _update_enabled()
            self._emit_changed()

        auto_chk.toggled.connect(lambda _checked: _apply())
        min_spin.valueChanged.connect(lambda _value: _apply())
        max_spin.valueChanged.connect(lambda _value: _apply())
        major_spin.valueChanged.connect(lambda _value: _apply())
        minor_spin.valueChanged.connect(lambda _value: _apply())
        _update_enabled()
        root.addLayout(y_form)
        return panel

    def _build_frame_panel(self) -> QWidget:
        panel = QWidget()
        form = QFormLayout(panel)
        form.setContentsMargins(6, 6, 6, 6)
        form.setSpacing(8)

        # Frame style is fixed to "left_bottom" (Left and Bottom axes) — no selector shown.
        self._cfg.frame_style = "left_bottom"

        major_enable = QCheckBox("Show major grid")
        major_enable.setChecked(self._cfg.show_major_grid)
        form.addRow("Major Grid", major_enable)

        major_color_btn = QPushButton("Major Grid Color")
        self._color_buttons["major_grid_color"] = major_color_btn
        self._update_color_button("major_grid_color")
        major_color_btn.clicked.connect(lambda: self._pick_color("major_grid_color"))
        form.addRow("", major_color_btn)

        major_width_spin = _DSpin()
        major_width_spin.setRange(0.1, 5.0)
        major_width_spin.setSingleStep(0.1)
        major_width_spin.setDecimals(1)
        major_width_spin.setValue(float(self._cfg.major_grid_width))
        major_width_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "major_grid_width", float(value)), self._emit_changed())
        )
        form.addRow("Major Width", major_width_spin)

        major_style = QComboBox()
        major_style.addItem("Solid", "solid")
        major_style.addItem("Dashed", "dashed")
        major_style.addItem("Dotted", "dotted")
        major_style.setCurrentIndex(max(0, major_style.findData(self._cfg.major_grid_style)))
        major_style.currentIndexChanged.connect(
            lambda _i: (setattr(self._cfg, "major_grid_style", str(major_style.currentData())), self._emit_changed())
        )
        form.addRow("Major Style", major_style)

        minor_enable = QCheckBox("Show minor grid")
        minor_enable.setChecked(self._cfg.show_minor_grid)
        form.addRow("Minor Grid", minor_enable)

        minor_color_btn = QPushButton("Minor Grid Color")
        self._color_buttons["minor_grid_color"] = minor_color_btn
        self._update_color_button("minor_grid_color")
        minor_color_btn.clicked.connect(lambda: self._pick_color("minor_grid_color"))
        form.addRow("", minor_color_btn)

        minor_width_spin = _DSpin()
        minor_width_spin.setRange(0.1, 5.0)
        minor_width_spin.setSingleStep(0.1)
        minor_width_spin.setDecimals(1)
        minor_width_spin.setValue(float(self._cfg.minor_grid_width))
        minor_width_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "minor_grid_width", float(value)), self._emit_changed())
        )
        form.addRow("Minor Width", minor_width_spin)

        minor_style = QComboBox()
        minor_style.addItem("Solid", "solid")
        minor_style.addItem("Dashed", "dashed")
        minor_style.addItem("Dotted", "dotted")
        minor_style.setCurrentIndex(max(0, minor_style.findData(self._cfg.minor_grid_style)))
        minor_style.currentIndexChanged.connect(
            lambda _i: (setattr(self._cfg, "minor_grid_style", str(minor_style.currentData())), self._emit_changed())
        )
        form.addRow("Minor Style", minor_style)

        def _set_major_controls_enabled(enabled: bool) -> None:
            major_color_btn.setEnabled(enabled)
            major_width_spin.setEnabled(enabled)
            major_style.setEnabled(enabled)

        def _set_minor_controls_enabled(enabled: bool) -> None:
            minor_color_btn.setEnabled(enabled)
            minor_width_spin.setEnabled(enabled)
            minor_style.setEnabled(enabled)

        def _on_major_toggle(checked: bool) -> None:
            self._cfg.show_major_grid = bool(checked)
            _set_major_controls_enabled(bool(checked))
            self._emit_changed()

        def _on_minor_toggle(checked: bool) -> None:
            self._cfg.show_minor_grid = bool(checked)
            _set_minor_controls_enabled(bool(checked))
            self._emit_changed()

        major_enable.toggled.connect(_on_major_toggle)
        minor_enable.toggled.connect(_on_minor_toggle)
        _set_major_controls_enabled(self._cfg.show_major_grid)
        _set_minor_controls_enabled(self._cfg.show_minor_grid)
        return panel

    def _build_style_panel(self) -> QWidget:
        panel = QWidget()
        form = QFormLayout(panel)
        form.setContentsMargins(6, 6, 6, 6)
        form.setSpacing(8)

        width_spin = _DSpin()
        width_spin.setRange(0.1, 0.95)
        width_spin.setSingleStep(0.02)
        width_spin.setDecimals(2)
        width_spin.setValue(float(self._cfg.bar_width))
        width_spin.valueChanged.connect(lambda value: (setattr(self._cfg, "bar_width", float(value)), self._emit_changed()))
        form.addRow("Bar Width", width_spin)

        palette_combo = QComboBox()
        for key, (label, _colors) in BAR_PALETTES.items():
            palette_combo.addItem(label, key)
        palette_index = palette_combo.findData(self._cfg.bar_palette)
        palette_combo.setCurrentIndex(max(0, palette_index))
        palette_combo.currentIndexChanged.connect(
            lambda _i: (
                setattr(self._cfg, "bar_palette", str(palette_combo.currentData())),
                self._emit_changed(),
            )
        )
        form.addRow("Bar Colors", palette_combo)
        self._palette_combo = palette_combo

        border_spin = _DSpin()
        border_spin.setRange(0.0, 6.0)
        border_spin.setSingleStep(0.5)
        border_spin.setDecimals(1)
        border_spin.setValue(float(self._cfg.bar_border_width))
        border_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "bar_border_width", float(value)), self._emit_changed())
        )
        form.addRow("Bar Border", border_spin)

        tick_bold_chk = QCheckBox("Bold axis labels")
        tick_bold_chk.setChecked(self._cfg.tick_label_bold)
        tick_bold_chk.toggled.connect(
            lambda checked: (setattr(self._cfg, "tick_label_bold", bool(checked)), self._emit_changed())
        )
        form.addRow("", tick_bold_chk)

        err_chk = QCheckBox("Show error bars")
        err_chk.setChecked(self._cfg.show_error)
        err_chk.toggled.connect(lambda checked: (setattr(self._cfg, "show_error", bool(checked)), self._emit_changed()))
        form.addRow("", err_chk)

        err_kind_combo = QComboBox()
        for kind, label in ERROR_KINDS:
            err_kind_combo.addItem(label, kind)
        err_kind_combo.setCurrentIndex(max(0, err_kind_combo.findData(self._cfg.error_kind)))
        err_kind_combo.setToolTip(ERROR_KIND_TOOLTIP)
        err_kind_combo.currentIndexChanged.connect(
            lambda _index: (
                setattr(self._cfg, "error_kind", err_kind_combo.currentData() or ERROR_SD),
                self._emit_changed(),
            )
        )
        form.addRow("Error Bars", err_kind_combo)

        err_thick_spin = _DSpin()
        err_thick_spin.setRange(0.5, 4.0)
        err_thick_spin.setSingleStep(0.1)
        err_thick_spin.setDecimals(1)
        err_thick_spin.setValue(float(self._cfg.error_thickness))
        err_thick_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "error_thickness", float(value)), self._emit_changed())
        )
        form.addRow("Error Thickness", err_thick_spin)

        scatter_chk = QCheckBox("Show data points")
        scatter_chk.setChecked(self._cfg.show_scatter)
        scatter_chk.toggled.connect(lambda checked: (setattr(self._cfg, "show_scatter", bool(checked)), self._emit_changed()))
        form.addRow("", scatter_chk)

        scatter_size_spin = _DSpin()
        scatter_size_spin.setRange(2.0, 14.0)
        scatter_size_spin.setSingleStep(0.5)
        scatter_size_spin.setDecimals(1)
        scatter_size_spin.setValue(float(self._cfg.scatter_size))
        scatter_size_spin.valueChanged.connect(
            lambda value: (setattr(self._cfg, "scatter_size", float(value)), self._emit_changed())
        )
        form.addRow("Point Size", scatter_size_spin)

        def _mk_button(key: str, label: str) -> None:
            btn = QPushButton(label)
            self._color_buttons[key] = btn
            self._update_color_button(key)
            btn.clicked.connect(lambda: self._pick_color(key))
            form.addRow(label, btn)

        _mk_button("bar", "Bar Color")
        _mk_button("border", "Border Color")
        _mk_button("error", "Error Color")
        _mk_button("scatter", "Point Color")
        return panel

    def _update_color_button(self, key: str) -> None:
        btn = self._color_buttons.get(key)
        if key in self._cfg.colors:
            color = self._cfg.colors.get(key, QColor("#000000"))
        else:
            color = getattr(self._cfg, key, QColor("#000000"))
        if btn is not None:
            btn.setStyleSheet(
                "QPushButton {"
                f"background-color: {color.name()};"
                "border: 1px solid #9FB1BF;"
                "border-radius: 5px;"
                "min-height: 26px;"
                "}"
            )

    def _pick_color(self, key: str) -> None:
        if key in self._cfg.colors:
            current = self._cfg.colors.get(key, QColor("#000000"))
        else:
            current = getattr(self._cfg, key, QColor("#000000"))
        chosen = QColorDialog.getColor(current, self, "Select Color")
        if not chosen.isValid():
            return
        if key in self._cfg.colors:
            self._cfg.colors[key] = QColor(chosen)
        else:
            setattr(self._cfg, key, QColor(chosen))
        if key == "bar" and self._cfg.bar_palette != "single":
            # Choosing one bar colour means every bar uses it.
            self._cfg.bar_palette = "single"
            combo = getattr(self, "_palette_combo", None)
            if combo is not None:
                combo.blockSignals(True)
                combo.setCurrentIndex(max(0, combo.findData("single")))
                combo.blockSignals(False)
        self._update_color_button(key)
        self._emit_changed()


class _InlineTextEdit(QLineEdit):
    """The one-line editor that opens over a text of the chart; Esc leaves it unchanged."""

    cancelled = Signal()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.cancelled.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class _PrismBarPlotWidget(QWidget):
    """Column bar graph drawn in the GraphPad Prism look.

    All geometry is computed in *figure units* (1 unit = 1 pt in the exported
    PDF).  The on-screen widget is the figure scaled by ``display_scale``, so
    zooming the preview never changes the figure's proportions.

    As in Prism, double-clicking a text (the figure title, an axis title or a
    group name under a bar) edits it where it stands.
    """

    clicked = Signal()
    openControlPanel = Signal(str)
    styleEdited = Signal()
    textEdited = Signal()                 # a title was retyped on the chart
    groupNameEdited = Signal(int, str)    # group position, new name

    _TITLE_TARGETS = ("title", "x_title", "y_title")

    _TICK_LEN = 9.0
    _TICK_GAP = 5.0
    _EDGE = 14.0

    def __init__(
        self,
        *,
        group_names: list[str],
        grouped_values: list[list[float]],
        means: list[float | None],
        errors: list[float],
        blank_marks: list[str] | None = None,
        blank_note: str = "",
        style_config: FigureStyleConfig | None = None,
        title_hints: dict[str, str] | None = None,
        parent=None,
    ) -> None:
        super().__init__(parent)
        # A mean of None is a group without a single value: it gets no bar
        # (a bar of height 0 would read as "no signal"), only NO_VALUE_MARK.
        # Per group "all" / "some" / "": target values that are not above blank.
        self._blank_marks = list(blank_marks or [])
        self._blank_note = blank_note
        # Faint on-screen stand-ins for an empty axis title, so there is
        # something to double-click.  They are never exported.
        self._title_hints = dict(title_hints or {})
        self._edit_tip = self._title_hints.pop("tip", "")
        self._group_label_polys: list[QPolygonF] = []
        self._group_label_anchors: list[QPointF] = []
        self._text_editor: _InlineTextEdit | None = None
        self._text_edit_target: tuple[str, int] | None = None
        self._group_names = group_names
        self._grouped_values = grouped_values
        self._means = means
        self._errors = errors
        self._style_config = style_config or FigureStyleConfig()
        self._display_scale = 1.0
        self._title_hit_rect = QRect()
        self._x_title_hit_rect = QRect()
        self._y_title_hit_rect = QRect()
        self._x_axis_hit_rect = QRect()
        self._y_axis_hit_rect = QRect()
        self._bar_hit_rects: list[QRect] = []
        self._selected_text_object: str | None = None
        # Axis resize handle state (Prism-style)
        self._axis_handle_mode: str | None = None   # "x" or "y"
        self._axis_drag_active = False
        self._axis_drag_handle: str | None = None   # "start" or "end"
        self._axis_drag_start_pos: QPoint | None = None
        self._axis_drag_start_size: int = 0
        self._x_handle_rects: list[QRect] = [QRect(), QRect()]  # left, right
        self._y_handle_rects: list[QRect] = [QRect(), QRect()]  # top, bottom
        self._plot_rect_cache: QRect = QRect()  # cached plot area for immediate handle calc
        self.setMinimumSize(80, 80)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setMouseTracking(True)

    def shown_errors(self) -> list[float]:
        """Half the height of each group's error bar, for the kind chosen in the style.

        Calculated from the replicate values, so another choice (SD, SEM, 95%
        CI) redraws at once; 0 for a group with fewer than two values.  A
        chart built without replicate values keeps the errors it was given.
        """
        if not any(self._grouped_values):
            return list(self._errors)
        kind = self._style_config.error_kind
        return [
            normalization.error_bar([float(v) for v in values], kind) or 0.0
            for values in self._grouped_values
        ]

    # ------------------------------------------------------------------ scale
    def set_display_scale(self, scale: float) -> None:
        self._display_scale = max(0.05, float(scale))
        self.update()

    def display_scale(self) -> float:
        return self._display_scale

    def _logical_size(self) -> QSize:
        s = self._display_scale
        return QSize(max(1, int(round(self.width() / s))), max(1, int(round(self.height() / s))))

    def _to_logical(self, pos) -> QPoint:
        s = self._display_scale
        return QPoint(int(round(pos.x() / s)), int(round(pos.y() / s)))

    def _update_handle_rects(self) -> None:
        """Compute handle positions via a fresh compute_layout call."""
        _y_min, _y_max, major_ticks, _minor = self._axis_ticks()
        layout = self.compute_layout(
            self._style_config, self._logical_size(), major_ticks, hints=True
        )
        p = layout["plot"]
        if p.isNull() or p.width() <= 10 or p.height() <= 10:
            return
        _HS = 8
        self._x_handle_rects[0] = QRect(p.left() - _HS // 2,  p.bottom() - _HS // 2, _HS, _HS)
        self._x_handle_rects[1] = QRect(p.right() - _HS // 2, p.bottom() - _HS // 2, _HS, _HS)
        self._y_handle_rects[0] = QRect(p.left() - _HS // 2,  p.top()    - _HS // 2, _HS, _HS)
        self._y_handle_rects[1] = QRect(p.left() - _HS // 2,  p.bottom() - _HS // 2, _HS, _HS)
        self._plot_rect_cache = QRect(p)

    # ------------------------------------------------------------------ mouse
    def mousePressEvent(self, event) -> None:
        self.clicked.emit()

        if event.button() == Qt.MouseButton.LeftButton:
            pos = self._to_logical(event.position())

            # 1. If handles are already visible, check for drag-start on a handle first.
            if self._axis_handle_mode == "x":
                for i, r in enumerate(self._x_handle_rects):
                    if r.adjusted(-5, -5, 5, 5).contains(pos):
                        self._axis_drag_active = True
                        self._axis_drag_handle = "start" if i == 0 else "end"
                        self._axis_drag_start_pos = pos
                        self._axis_drag_start_size = int(self._style_config.plot_width)
                        event.accept()
                        return
            elif self._axis_handle_mode == "y":
                for i, r in enumerate(self._y_handle_rects):
                    if r.adjusted(-5, -5, 5, 5).contains(pos):
                        self._axis_drag_active = True
                        self._axis_drag_handle = "start" if i == 0 else "end"
                        self._axis_drag_start_pos = pos
                        self._axis_drag_start_size = int(self._style_config.plot_height)
                        event.accept()
                        return

            # 2. A title lies inside its axis area, so it is tried first: a click
            #    selects it (arrow keys then nudge it).
            for name, rect in (
                ("title", self._title_hit_rect),
                ("x_title", self._x_title_hit_rect),
                ("y_title", self._y_title_hit_rect),
            ):
                if rect.contains(pos):
                    self.setFocus(Qt.FocusReason.MouseFocusReason)
                    self._axis_handle_mode = None
                    self._selected_text_object = name
                    self.update()
                    event.accept()
                    return

            # 3. Left-click on the Y axis area → show Y handles (check Y before X to
            #    avoid the corner ambiguity at plot.left(), plot.bottom()).
            if self._y_axis_hit_rect.contains(pos):
                new_mode = "y" if self._axis_handle_mode != "y" else None
                self._axis_handle_mode = new_mode
                if new_mode:
                    self._update_handle_rects()
                self.update()
                event.accept()
                return

            # 4. Left-click on the X axis area → show X handles.
            if self._x_axis_hit_rect.contains(pos):
                new_mode = "x" if self._axis_handle_mode != "x" else None
                self._axis_handle_mode = new_mode
                if new_mode:
                    self._update_handle_rects()
                self.update()
                event.accept()
                return

            # 5. Click elsewhere → dismiss handles.
            if self._axis_handle_mode is not None:
                self._axis_handle_mode = None
                self.update()

            # 6. Bars open their style settings.
            self.setFocus(Qt.FocusReason.MouseFocusReason)
            for bar_rect in self._bar_hit_rects:
                if bar_rect.contains(pos):
                    self.openControlPanel.emit("style")
                    self._selected_text_object = None
                    self.update()
                    event.accept()
                    return
            self._selected_text_object = None
            self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._axis_drag_active and self._axis_drag_start_pos is not None:
            pos = self._to_logical(event.position())
            if self._axis_handle_mode == "x":
                delta = pos.x() - self._axis_drag_start_pos.x()
                # right handle → drag right = wider; left handle → drag left = wider
                if self._axis_drag_handle == "end":
                    new_size = max(80, self._axis_drag_start_size + delta)
                else:
                    new_size = max(80, self._axis_drag_start_size - delta)
                self._style_config.plot_width = int(new_size)
                self._style_config.plot_width_auto = False
                self.update()
                self.styleEdited.emit()
            elif self._axis_handle_mode == "y":
                delta = pos.y() - self._axis_drag_start_pos.y()
                # bottom handle → drag down = taller; top handle → drag up = taller
                if self._axis_drag_handle == "end":
                    new_size = max(80, self._axis_drag_start_size + delta)
                else:
                    new_size = max(80, self._axis_drag_start_size - delta)
                self._style_config.plot_height = int(new_size)
                self.update()
                self.styleEdited.emit()
            event.accept()
            return
        target = self._text_target_at(self._to_logical(event.position()))
        tip = self._edit_tip if target is not None and self._text_editor is None else ""
        if tip != self.toolTip():
            self.setToolTip(tip)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self._axis_drag_active:
            self._axis_drag_active = False
            self._axis_drag_handle = None
            self._axis_drag_start_pos = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self.clicked.emit()
        pos = self._to_logical(event.position())
        target = self._text_target_at(pos)
        if target is not None:
            self.begin_text_edit(*target)
            event.accept()
            return
        if self._y_axis_hit_rect.contains(pos):
            self.openControlPanel.emit("axis")
        elif self._x_axis_hit_rect.contains(pos):
            self.openControlPanel.emit("axis")
        else:
            self.openControlPanel.emit("general")
        event.accept()
        super().mouseDoubleClickEvent(event)

    # ------------------------------------------------------------------ text editing
    def _text_target_at(self, pos: QPoint) -> tuple[str, int] | None:
        """The editable text under a point (figure units): a title or a group name."""
        for name, rect in (
            ("title", self._title_hit_rect),
            ("x_title", self._x_title_hit_rect),
            ("y_title", self._y_title_hit_rect),
        ):
            if rect.contains(pos):
                return name, -1
        point = QPointF(pos)
        for index, polygon in enumerate(self._group_label_polys):
            if polygon.containsPoint(point, Qt.FillRule.OddEvenFill):
                return "group", index
        return None

    def is_editing_text(self) -> bool:
        return self._text_editor is not None

    def begin_text_edit(self, target: str, index: int = -1) -> bool:
        """Open the editor over a title ("title", "x_title", "y_title") or a group name."""
        self._finish_text_edit(commit=True)
        cfg = self._style_config
        if target == "group":
            if not (0 <= index < len(self._group_names) and index < len(self._group_label_anchors)):
                return False
            text = self._group_names[index]
            anchor = self._group_label_anchors[index]
            font_size = cfg.tick_label_font_size
            centred_on_anchor = False
        elif target in self._TITLE_TARGETS:
            rect = {
                "title": self._title_hit_rect,
                "x_title": self._x_title_hit_rect,
                "y_title": self._y_title_hit_rect,
            }[target]
            if rect.isNull():
                return False
            text = str(getattr(cfg, target))
            anchor = QPointF(rect.center())
            font_size = int(getattr(cfg, f"{target}_font_size"))
            centred_on_anchor = True
        else:
            return False

        scale = self._display_scale
        editor = _InlineTextEdit(self)
        editor.setObjectName("chart_text_editor")
        font = QFont(cfg.font_family)
        font.setPixelSize(int(max(12, min(22, round(font_size * scale)))))
        editor.setFont(font)
        editor.setAlignment(Qt.AlignmentFlag.AlignCenter)
        # The figure page is white in both themes, and so is its editor.
        editor.setProperty("_theme_static", True)
        editor.setStyleSheet(
            "QLineEdit { background: #FFFFFF; color: #000000; border: 1px solid #4A6A8A;"
            " border-radius: 3px; padding: 1px 4px; selection-background-color: #B8D0E8;"
            " selection-color: #000000; }"
        )
        editor.setText(text)
        metrics = QFontMetrics(font)
        width = min(self.width(), max(150, metrics.horizontalAdvance(text) + 44))
        height = metrics.height() + 8
        x = anchor.x() * scale - width / 2.0
        y = anchor.y() * scale - (height / 2.0 if centred_on_anchor else 0.0)
        x = max(0.0, min(float(self.width() - width), x))
        y = max(0.0, min(float(self.height() - height), y))
        editor.setGeometry(int(round(x)), int(round(y)), int(width), int(height))
        editor.editingFinished.connect(self._commit_text_edit)
        editor.cancelled.connect(self._cancel_text_edit)
        self._text_editor = editor
        self._text_edit_target = (target, index)
        self._axis_handle_mode = None
        self._selected_text_object = None
        editor.show()
        editor.selectAll()
        editor.setFocus(Qt.FocusReason.MouseFocusReason)
        self.update()
        return True

    def _commit_text_edit(self) -> None:
        self._finish_text_edit(commit=True)

    def _cancel_text_edit(self) -> None:
        self._finish_text_edit(commit=False)

    def _finish_text_edit(self, *, commit: bool) -> None:
        editor = self._text_editor
        target = self._text_edit_target
        if editor is None or target is None:
            return
        # Cleared first: hiding the editor takes its focus, which reports
        # "editing finished" once more.
        self._text_editor = None
        self._text_edit_target = None
        text = editor.text().strip()
        editor.hide()
        editor.deleteLater()
        self.update()
        if not commit:
            return
        name, index = target
        if name == "group":
            # A group cannot be nameless; an emptied field keeps the old name.
            if text and 0 <= index < len(self._group_names) and text != self._group_names[index]:
                self.groupNameEdited.emit(index, text)
        elif text != str(getattr(self._style_config, name)).strip():
            setattr(self._style_config, name, text)
            self.textEdited.emit()

    def keyPressEvent(self, event) -> None:
        if self._selected_text_object is None:
            super().keyPressEvent(event)
            return
        step = 2
        dx = 0
        dy = 0
        if event.key() == Qt.Key.Key_Left:
            dx = -step
        elif event.key() == Qt.Key.Key_Right:
            dx = step
        elif event.key() == Qt.Key.Key_Up:
            dy = -step
        elif event.key() == Qt.Key.Key_Down:
            dy = step
        else:
            super().keyPressEvent(event)
            return
        if self._selected_text_object == "title":
            self._style_config.title_offset_x += dx
            self._style_config.title_offset_y += dy
        elif self._selected_text_object == "x_title":
            self._style_config.x_title_offset_x += dx
            self._style_config.x_title_offset_y += dy
        elif self._selected_text_object == "y_title":
            self._style_config.y_title_offset_x += dx
            self._style_config.y_title_offset_y += dy
        self.update()
        self.styleEdited.emit()
        event.accept()

    _AUTO_WIDTH_PER_GROUP = 80

    def apply_auto_width(self) -> None:
        """Size the x axis from the number of groups while width is automatic."""
        cfg = self._style_config
        if cfg.plot_width_auto:
            cfg.plot_width = max(160, self._AUTO_WIDTH_PER_GROUP * max(1, len(self._group_names)))

    # ------------------------------------------------------------------ scale maths
    @staticmethod
    def _nice_interval(span: float, target: int = 5) -> float:
        """Prism-like tick step: 1, 2, 2.5 or 5 × 10^n giving about `target` steps."""
        if not math.isfinite(span) or span <= 0:
            return 1.0
        raw = span / max(1, target)
        magnitude = 10 ** math.floor(math.log10(raw))
        for step in (1.0, 2.0, 2.5, 5.0, 10.0):
            if step * magnitude >= raw * 0.999:
                return step * magnitude
        return 10.0 * magnitude

    def _data_values(self) -> list[float]:
        cfg = self._style_config
        values: list[float] = [0.0]
        for mean, err in zip(self._means, self.shown_errors()):
            if mean is None:
                continue
            values.append(float(mean))
            if cfg.show_error:
                values.extend((float(mean) + float(err), float(mean) - float(err)))
        if cfg.show_scatter:
            for vals in self._grouped_values:
                values.extend(float(v) for v in vals)
        return [v for v in values if math.isfinite(v)]

    def _resolve_axis(self) -> tuple[float, float, float]:
        cfg = self._style_config
        values = self._data_values()
        lo, hi = min(values), max(values)
        if not cfg.y_auto:
            min_v = 0.0 if cfg.y_min is None else float(cfg.y_min)
            if cfg.y_max is None:
                interval = cfg.y_major_interval or self._nice_interval(max(hi - min_v, 1e-9))
                max_v = math.ceil(hi / interval - 1e-9) * interval
            else:
                max_v = float(cfg.y_max)
            if max_v <= min_v:
                min_v, max_v = 0.0, max(1.0, hi)
            interval = cfg.y_major_interval or self._nice_interval(max_v - min_v)
            return min_v, max_v, interval
        if hi <= lo:
            hi = lo + 1.0
        interval = cfg.y_major_interval or self._nice_interval(hi - lo)
        y_max = math.ceil(hi / interval - 1e-9) * interval if hi > 0 else 0.0
        y_min = math.floor(lo / interval + 1e-9) * interval if lo < 0 else 0.0
        if y_max <= y_min:
            y_max = y_min + interval
        return y_min, y_max, interval

    def _axis_ticks(self) -> tuple[float, float, list[float], list[float]]:
        cfg = self._style_config
        y_min, y_max, interval = self._resolve_axis()
        major = self._generate_ticks(y_min, y_max, interval)
        if not major:
            major = [y_min, y_max]
        minor = self._generate_minor_ticks(y_min, y_max, cfg.y_minor_interval, major, interval)
        return y_min, y_max, major, minor

    @staticmethod
    def _tick_labels(ticks: list[float]) -> list[str]:
        if not ticks:
            return []
        decimals = 6
        for d in range(0, 7):
            if all(abs(round(t, d) - t) <= 1e-9 * max(1.0, abs(t)) for t in ticks):
                decimals = d
                break
        # Measured volumes run into the millions: 1,500,000 can be read.
        grouping = "," if max(abs(t) for t in ticks) >= 10000 else ""
        labels = []
        for t in ticks:
            text = f"{t:{grouping}.{decimals}f}"
            if text.startswith("-") and float(text.replace(",", "")) == 0:
                text = text[1:]
            labels.append(text)
        return labels

    @staticmethod
    def _pen_style(name: str) -> Qt.PenStyle:
        if name == "dashed":
            return Qt.PenStyle.DashLine
        if name == "dotted":
            return Qt.PenStyle.DotLine
        return Qt.PenStyle.SolidLine

    def _generate_ticks(self, y_min: float, y_max: float, interval: float | None) -> list[float]:
        if interval is None or interval <= 0:
            return []
        ticks: list[float] = []
        eps = max(1e-12, abs(interval) * 1e-9)
        start = math.ceil((y_min - eps) / interval)
        index = start
        guard = 0
        while index * interval <= y_max + eps:
            value = index * interval
            if value >= y_min - eps:
                ticks.append(float(round(value, 12)))
            index += 1
            guard += 1
            if guard > 2000:
                break
        return ticks

    def _generate_minor_ticks(
        self,
        y_min: float,
        y_max: float,
        minor_interval: float | None,
        major_ticks: list[float],
        major_interval: float | None,
    ) -> list[float]:
        if minor_interval is None or minor_interval <= 0:
            return []
        if major_interval is not None and major_interval > 0 and minor_interval >= major_interval:
            return []
        minor_ticks = self._generate_ticks(y_min, y_max, minor_interval)
        major_set = {round(v, 10) for v in major_ticks}
        return [v for v in minor_ticks if round(v, 10) not in major_set]

    @staticmethod
    def _align_for(text_align: str) -> Qt.AlignmentFlag:
        return {
            "left": Qt.AlignmentFlag.AlignLeft,
            "center": Qt.AlignmentFlag.AlignHCenter,
            "right": Qt.AlignmentFlag.AlignRight,
        }.get(text_align, Qt.AlignmentFlag.AlignHCenter)

    def _font(self, size: int, bold: bool = False) -> QFont:
        # Pixel sizes keep the figure identical on every screen DPI; in the
        # exported PDF one pixel becomes one point.
        font = QFont(self._style_config.font_family or "Arial")
        font.setPixelSize(max(6, int(size)))
        font.setBold(bool(bold))
        return font

    # ------------------------------------------------------------------ layout
    def _title_text(self, config: FigureStyleConfig, name: str, hints: bool) -> str:
        """An axis title, or on screen (``hints``) its grey stand-in when it is empty."""
        text = str(getattr(config, name))
        if text.strip() or not hints:
            return text
        return self._title_hints.get(name, "")

    def _margins(
        self,
        config: FigureStyleConfig,
        major_ticks: list[float],
        plot_w: float,
        *,
        hints: bool = False,
    ) -> dict[str, float]:
        tick_font = self._font(config.tick_label_font_size, config.tick_label_bold)
        fm = QFontMetrics(tick_font)
        labels = self._tick_labels(major_ticks) or ["0"]
        max_y_label_w = max(fm.horizontalAdvance(label) for label in labels)
        y_axis_w = float(config.y_axis_thickness)
        x_axis_w = float(config.x_axis_thickness)

        y_title_w = 0.0
        if self._title_text(config, "y_title", hints).strip():
            y_title_w = QFontMetrics(self._font(config.y_title_font_size, config.y_title_bold)).height() + 10.0

        left = self._EDGE + y_title_w + max_y_label_w + self._TICK_GAP + self._TICK_LEN + y_axis_w / 2.0
        title_h = 0.0
        if config.title.strip():
            title_h = QFontMetrics(self._font(config.title_font_size, config.title_bold)).height() + 10.0
        top = self._EDGE + title_h + fm.height() / 2.0
        right = 16.0

        x_tick_h = 0.0
        names = self._group_names
        if config.show_x_tick_labels and names:
            rot = max(0, min(90, int(config.x_tick_rotation)))
            rad = math.radians(rot)
            h = float(fm.height())
            widths = [float(fm.horizontalAdvance(name)) for name in names]
            slot = plot_w / max(1, len(names))
            if rot == 0:
                x_tick_h = h
                overflow_left = max(w / 2.0 - (i + 0.5) * slot for i, w in enumerate(widths))
                overflow_right = max((i + 0.5) * slot + w / 2.0 - plot_w for i, w in enumerate(widths))
                right = max(right, overflow_right + self._EDGE)
            else:
                x_tick_h = max(widths) * math.sin(rad) + h * math.cos(rad)
                overflow_left = max(
                    w * math.cos(rad) + h * math.sin(rad) / 2.0 - (i + 0.5) * slot for i, w in enumerate(widths)
                )
            left = max(left, overflow_left + self._EDGE)

        x_title_h = 0.0
        if self._title_text(config, "x_title", hints).strip():
            x_title_h = QFontMetrics(self._font(config.x_title_font_size, config.x_title_bold)).height() + 10.0

        bottom = self._EDGE + x_axis_w / 2.0 + self._TICK_LEN + self._TICK_GAP + x_tick_h + x_title_h
        if any(self._blank_marks):
            # One line under the chart says what the dagger means.
            bottom += fm.height() + 4.0
        return {
            "left": math.ceil(left),
            "top": math.ceil(top),
            "right": math.ceil(right),
            "bottom": math.ceil(bottom),
            "y_label_w": float(max_y_label_w),
            "x_tick_h": float(x_tick_h),
        }

    def preferred_size(self, *, for_export: bool = False) -> QSize:
        """Figure size (in figure units) that fits the plot area and all labels.

        On screen an empty axis title keeps its place, shown as a grey stand-in
        to double-click; the exported page has no such room.
        """
        cfg = self._style_config
        _y_min, _y_max, major, _minor = self._axis_ticks()
        plot_w = max(20, int(cfg.plot_width))
        plot_h = max(20, int(cfg.plot_height))
        m = self._margins(cfg, major, plot_w, hints=not for_export)
        return QSize(int(m["left"] + plot_w + m["right"]), int(m["top"] + plot_h + m["bottom"]))

    def compute_layout(
        self,
        config: FigureStyleConfig,
        size: QSize,
        major_ticks: list[float] | None = None,
        *,
        hints: bool = False,
    ) -> dict[str, QRect]:
        major_ticks = major_ticks or []
        desired_w = max(20, int(config.plot_width))
        desired_h = max(20, int(config.plot_height))
        m = self._margins(config, major_ticks, desired_w, hints=hints)
        left, top, right, bottom = int(m["left"]), int(m["top"]), int(m["right"]), int(m["bottom"])

        available_w = max(20, size.width() - left - right)
        available_h = max(20, size.height() - top - bottom)
        plot_w = min(available_w, desired_w)
        plot_h = min(available_h, desired_h)
        plot_left = left + max(0, (available_w - plot_w) // 2)
        plot_top = top + max(0, (available_h - plot_h) // 2)

        plot = QRect(plot_left, plot_top, plot_w, plot_h)
        if plot.width() < 20 or plot.height() < 20:
            return {
                "plot": QRect(),
                "title_rect": QRect(),
                "x_title_rect": QRect(),
                "y_title_rect": QRect(),
                "x_axis_hit_rect": QRect(),
                "y_axis_hit_rect": QRect(),
            }

        title_h = QFontMetrics(self._font(config.title_font_size, config.title_bold)).height()
        title_rect = QRect(plot.left(), int(self._EDGE), plot.width(), max(18, title_h))
        title_rect.translate(int(config.title_offset_x), int(config.title_offset_y))

        x_label_bottom = (
            plot.bottom() + config.x_axis_thickness / 2.0 + self._TICK_LEN + self._TICK_GAP + m["x_tick_h"]
        )
        x_title_h = QFontMetrics(self._font(config.x_title_font_size, config.x_title_bold)).height()
        x_title_rect = QRect(plot.left(), int(x_label_bottom + 6), plot.width(), max(18, x_title_h))
        x_title_rect.translate(int(config.x_title_offset_x), int(config.x_title_offset_y))

        y_title_metrics = QFontMetrics(self._font(config.y_title_font_size, config.y_title_bold))
        y_label_left = (
            plot.left() - config.y_axis_thickness / 2.0 - self._TICK_LEN - self._TICK_GAP - m["y_label_w"]
        )
        text_h = y_title_metrics.height()
        text_w = y_title_metrics.horizontalAdvance(self._title_text(config, "y_title", hints))
        y_title_center_x = y_label_left - 10 - text_h / 2.0
        y_title_center_y = plot.center().y()
        y_title_rect = QRect(
            int(y_title_center_x - text_h / 2.0),
            int(y_title_center_y - max(10, text_w // 2)),
            max(16, text_h),
            max(20, text_w),
        )
        y_title_rect.translate(int(config.y_title_offset_x), int(config.y_title_offset_y))

        return {
            "plot": plot,
            "title_rect": title_rect,
            "x_title_rect": x_title_rect,
            "y_title_rect": y_title_rect,
            "x_axis_hit_rect": QRect(plot.left(), plot.bottom() - 2, plot.width(), max(1, size.height() - plot.bottom() + 2)),
            "y_axis_hit_rect": QRect(0, plot.top(), max(1, plot.left() + 10), plot.height()),
        }

    # ------------------------------------------------------------------ painting
    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.fillRect(self.rect(), QColor("#FFFFFF"))
        painter.scale(self._display_scale, self._display_scale)
        self.paint_figure(painter, self._logical_size(), editing=True)
        painter.end()

    def paint_figure(self, painter: QPainter, size: QSize, *, editing: bool = False) -> None:
        """Draw the whole figure into `painter` using figure units."""
        cfg = self._style_config
        y_min, y_max, major_ticks, minor_ticks = self._axis_ticks()
        y_range = max(1e-9, y_max - y_min)

        layout = self.compute_layout(cfg, size, major_ticks, hints=editing)
        plot = layout["plot"]
        if plot.isNull() or plot.width() <= 10 or plot.height() <= 10:
            return

        ink = QColor("#000000")
        left = float(plot.left())
        right = float(plot.right())
        top = float(plot.top())
        bottom = float(plot.bottom())
        y_axis_w = max(0.5, float(cfg.y_axis_thickness))
        x_axis_w = max(0.5, float(cfg.x_axis_thickness))

        def y_to_px(value: float) -> float:
            clamped = max(y_min, min(float(value), y_max))
            return bottom - ((clamped - y_min) / y_range) * (bottom - top)

        def flat_pen(color: QColor, width: float) -> QPen:
            pen = QPen(color, width)
            pen.setCapStyle(Qt.PenCapStyle.FlatCap)
            pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
            return pen

        # Grid lines sit behind everything else.
        if cfg.show_minor_grid and minor_ticks:
            minor_color = QColor(cfg.minor_grid_color)
            minor_color.setAlpha(150)
            minor_pen = QPen(minor_color, max(0.1, float(cfg.minor_grid_width)))
            minor_pen.setStyle(self._pen_style(cfg.minor_grid_style))
            painter.setPen(minor_pen)
            for tick_val in minor_ticks:
                y = y_to_px(tick_val)
                painter.drawLine(QLineF(left, y, right, y))
        if cfg.show_major_grid:
            major_pen = QPen(cfg.major_grid_color, max(0.1, float(cfg.major_grid_width)))
            major_pen.setStyle(self._pen_style(cfg.major_grid_style))
            painter.setPen(major_pen)
            for tick_val in major_ticks:
                y = y_to_px(tick_val)
                painter.drawLine(QLineF(left, y, right, y))

        n_groups = len(self._group_names)
        slot_w = (right - left) / max(n_groups, 1)
        bar_w = slot_w * max(0.1, min(0.95, float(cfg.bar_width)))
        baseline = y_to_px(max(y_min, min(0.0, y_max)))
        border_w = max(0.0, float(cfg.bar_border_width))
        border_color = QColor(cfg.colors.get("border", ink))
        error_color = QColor(cfg.colors.get("error", ink))
        scatter_color = QColor(cfg.colors.get("scatter", ink))

        # Bars, error bars and replicate points.
        errors = self.shown_errors()
        self._bar_hit_rects = []
        centers: list[float] = []
        for idx in range(n_groups):
            cx = left + (idx + 0.5) * slot_w
            centers.append(cx)
            given = self._means[idx] if idx < len(self._means) else 0.0
            if given is None:
                # Nothing was measured for this group: no bar, no error bar,
                # and a mark in the place of the bar so that it is not read
                # as a value of zero.
                self._bar_hit_rects.append(QRect())
                painter.setPen(QPen(ink, 1.0))
                painter.setFont(self._font(cfg.tick_label_font_size, cfg.tick_label_bold))
                painter.drawText(
                    QRectF(cx - slot_w / 2.0, baseline - 44.0, slot_w, 40.0),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                    NO_VALUE_MARK,
                )
                continue
            mean = float(given)
            err = float(errors[idx]) if idx < len(errors) else 0.0
            bar_top = y_to_px(mean)
            rect = QRectF(cx - bar_w / 2.0, min(bar_top, baseline), bar_w, abs(baseline - bar_top))
            painter.setBrush(QBrush(bar_fill_color(cfg, idx)))
            painter.setPen(flat_pen(border_color, border_w) if border_w > 0 else Qt.PenStyle.NoPen)
            painter.drawRect(rect)
            self._bar_hit_rects.append(rect.toAlignedRect())

            if cfg.show_error and err > 0:
                y_low = y_to_px(mean - err)
                y_high = y_to_px(mean + err)
                err_w = max(0.5, float(cfg.error_thickness))
                painter.setPen(flat_pen(error_color, err_w))
                painter.drawLine(QLineF(cx, y_low, cx, y_high))
                cap = max(4.0, bar_w * 0.22)
                painter.drawLine(QLineF(cx - cap, y_high, cx + cap, y_high))
                painter.drawLine(QLineF(cx - cap, y_low, cx + cap, y_low))

            points = self._grouped_values[idx] if idx < len(self._grouped_values) else []
            if cfg.show_scatter and points:
                if len(points) == 1:
                    offsets = [0.0]
                else:
                    spread = bar_w * 0.42
                    offsets = np.linspace(-spread / 2.0, spread / 2.0, num=len(points)).tolist()
                point_d = max(2.0, float(cfg.scatter_size))
                painter.setPen(QPen(scatter_color, 0.8))
                painter.setBrush(QBrush(scatter_color))
                for off, val in zip(offsets, points):
                    painter.drawEllipse(QPointF(cx + off, y_to_px(val)), point_d / 2.0, point_d / 2.0)

            mark = self._blank_marks[idx] if idx < len(self._blank_marks) else ""
            if mark:
                # A lane that is not above blank keeps its bar: the bar is
                # hatched when none of its values is above blank, and a dagger
                # stands above it.
                if mark == "all":
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QBrush(QColor("#FFFFFF")))
                    painter.drawRect(rect.adjusted(border_w / 2.0, border_w / 2.0, -border_w / 2.0, 0.0))
                    painter.setBrush(QBrush(ink, Qt.BrushStyle.BDiagPattern))
                    painter.setPen(flat_pen(border_color, border_w) if border_w > 0 else Qt.PenStyle.NoPen)
                    painter.drawRect(rect)
                tops = [mean, mean + (err if cfg.show_error else 0.0)]
                if cfg.show_scatter:
                    tops += list(points)
                mark_y = y_to_px(max(tops)) - 3.0
                painter.setPen(QPen(ink, 1.0))
                painter.setFont(self._font(cfg.tick_label_font_size, cfg.tick_label_bold))
                painter.drawText(
                    QRectF(cx - bar_w, mark_y - 40.0, 2.0 * bar_w, 40.0),
                    Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignBottom,
                    BLANK_MARK,
                )

        # Axes are drawn over the bars so the bar bases merge into the x axis.
        painter.setBrush(Qt.BrushStyle.NoBrush)
        frame_style = cfg.frame_style
        if frame_style == "box_frame":
            painter.setPen(flat_pen(ink, x_axis_w))
            painter.drawRect(QRectF(left, top, right - left, bottom - top))
        elif frame_style == "left_bottom":
            painter.setPen(flat_pen(ink, y_axis_w))
            painter.drawLine(QLineF(left, top, left, bottom + x_axis_w / 2.0))
            painter.setPen(flat_pen(ink, x_axis_w))
            painter.drawLine(QLineF(left - y_axis_w / 2.0, bottom, right, bottom))
        if y_min < 0 < y_max:
            zero_y = y_to_px(0.0)
            painter.setPen(flat_pen(ink, x_axis_w))
            painter.drawLine(QLineF(left, zero_y, right, zero_y))

        # Y ticks (outward) and labels.
        tick_font = self._font(cfg.tick_label_font_size, cfg.tick_label_bold)
        tick_metrics = QFontMetrics(tick_font)
        tick_x0 = left - y_axis_w / 2.0
        painter.setPen(flat_pen(ink, y_axis_w))
        for tick_val in major_ticks:
            y = y_to_px(tick_val)
            painter.drawLine(QLineF(tick_x0, y, tick_x0 - self._TICK_LEN, y))
        for tick_val in minor_ticks:
            y = y_to_px(tick_val)
            painter.drawLine(QLineF(tick_x0, y, tick_x0 - self._TICK_LEN * 0.55, y))
        painter.setFont(tick_font)
        painter.setPen(QPen(ink, 1.0))
        label_right = tick_x0 - self._TICK_LEN - self._TICK_GAP
        label_h = float(tick_metrics.height())
        for tick_val, label in zip(major_ticks, self._tick_labels(major_ticks)):
            y = y_to_px(tick_val)
            painter.drawText(
                QRectF(label_right - 400.0, y - label_h / 2.0, 400.0, label_h),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                label,
            )
        if cfg.show_minor_tick_labels and minor_ticks:
            minor_font = self._font(max(6, int(cfg.tick_label_font_size) - 2), cfg.tick_label_bold)
            minor_h = float(QFontMetrics(minor_font).height())
            painter.setFont(minor_font)
            for tick_val, label in zip(minor_ticks, self._tick_labels(minor_ticks)):
                y = y_to_px(tick_val)
                painter.drawText(
                    QRectF(label_right - 400.0, y - minor_h / 2.0, 400.0, minor_h),
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                    label,
                )

        # X ticks (outward, one per column) and group labels.
        self._group_label_polys = []
        self._group_label_anchors = []
        tick_y0 = bottom + x_axis_w / 2.0
        painter.setPen(flat_pen(ink, x_axis_w))
        for cx in centers:
            painter.drawLine(QLineF(cx, tick_y0, cx, tick_y0 + self._TICK_LEN))
        if cfg.show_x_tick_labels and n_groups:
            painter.setFont(tick_font)
            painter.setPen(QPen(ink, 1.0))
            rotation = max(0, min(90, int(cfg.x_tick_rotation)))
            rad = math.radians(rotation)
            label_top = tick_y0 + self._TICK_LEN + self._TICK_GAP
            for cx, name in zip(centers, self._group_names):
                text_w = float(tick_metrics.horizontalAdvance(name)) + 2.0
                self._group_label_anchors.append(QPointF(cx, label_top))
                if rotation == 0:
                    painter.drawText(
                        QRectF(cx - max(slot_w, text_w) / 2.0, label_top, max(slot_w, text_w), label_h),
                        Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignHCenter,
                        name,
                    )
                    self._group_label_polys.append(QPolygonF(
                        QRectF(cx - text_w / 2.0, label_top, text_w, label_h).adjusted(-3, -2, 3, 2)
                    ))
                else:
                    # Prism style: the end of the label sits under its tick and
                    # the text runs down to the left.
                    origin = QPointF(cx, label_top + label_h * math.sin(rad) / 2.0)
                    text_rect = QRectF(-text_w, -label_h / 2.0, text_w, label_h)
                    painter.save()
                    painter.translate(origin)
                    painter.rotate(-rotation)
                    painter.drawText(
                        text_rect,
                        Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                        name,
                    )
                    painter.restore()
                    turned = QTransform().translate(origin.x(), origin.y()).rotate(-rotation)
                    self._group_label_polys.append(
                        turned.map(QPolygonF(text_rect.adjusted(-3, -2, 3, 2)))
                    )

        hint_ink = QColor("#A3ABA8")
        x_title = self._title_text(cfg, "x_title", editing)
        if x_title.strip():
            is_hint = not cfg.x_title.strip()
            painter.setFont(self._font(cfg.x_title_font_size, cfg.x_title_bold and not is_hint))
            painter.setPen(QPen(hint_ink if is_hint else ink, 1.0))
            painter.drawText(
                layout["x_title_rect"],
                Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter,
                x_title,
            )
            self._x_title_hit_rect = layout["x_title_rect"].adjusted(-6, -4, 6, 4)
        else:
            self._x_title_hit_rect = QRect()

        y_title = self._title_text(cfg, "y_title", editing)
        if y_title.strip():
            is_hint = not cfg.y_title.strip()
            y_font = self._font(cfg.y_title_font_size, cfg.y_title_bold and not is_hint)
            y_metrics = QFontMetrics(y_font)
            span = max(float(plot.height()), float(y_metrics.horizontalAdvance(y_title)) + 10.0)
            painter.save()
            painter.setFont(y_font)
            painter.setPen(QPen(hint_ink if is_hint else ink, 1.0))
            y_title_rect = layout["y_title_rect"]
            painter.translate(QPointF(y_title_rect.center().x() + 0.5, y_title_rect.center().y() + 0.5))
            painter.rotate(-90)
            painter.drawText(
                QRectF(-span / 2.0, -y_metrics.height() / 2.0, span, float(y_metrics.height())),
                Qt.AlignmentFlag.AlignCenter,
                y_title,
            )
            painter.restore()
            self._y_title_hit_rect = y_title_rect.adjusted(-6, -4, 6, 4)
        else:
            self._y_title_hit_rect = QRect()

        title_text = cfg.title.strip()
        if title_text:
            painter.setFont(self._font(cfg.title_font_size, cfg.title_bold))
            painter.setPen(QPen(ink, 1.0))
            title_rect = layout["title_rect"]
            painter.drawText(
                title_rect,
                self._align_for(cfg.title_alignment) | Qt.AlignmentFlag.AlignVCenter,
                title_text,
            )
            self._title_hit_rect = title_rect.adjusted(-8, -4, 8, 4)
        else:
            self._title_hit_rect = QRect()

        if any(self._blank_marks) and self._blank_note:
            note_font = self._font(cfg.tick_label_font_size, cfg.tick_label_bold)
            note_h = float(QFontMetrics(note_font).height())
            painter.setFont(note_font)
            painter.setPen(QPen(ink, 1.0))
            painter.drawText(
                QRectF(self._EDGE / 2.0, float(size.height()) - self._EDGE / 2.0 - note_h,
                       float(size.width()) - self._EDGE, note_h),
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                self._blank_note,
            )

        self._y_axis_hit_rect = layout["y_axis_hit_rect"]
        self._x_axis_hit_rect = layout["x_axis_hit_rect"]
        self._plot_rect_cache = QRect(plot)

        if not editing:
            return

        # --- Axis resize handles and text selection (screen only) ---
        _HS = 8
        _handle_pen = QPen(QColor("#4A6A8A"), 1.5)
        _handle_brush = QBrush(QColor("#B8D0E8"))
        if self._axis_handle_mode == "x":
            lx, rx, ay = plot.left(), plot.right(), plot.bottom()
            self._x_handle_rects[0] = QRect(lx - _HS // 2, ay - _HS // 2, _HS, _HS)
            self._x_handle_rects[1] = QRect(rx - _HS // 2, ay - _HS // 2, _HS, _HS)
            painter.setPen(_handle_pen)
            painter.setBrush(_handle_brush)
            for r in self._x_handle_rects:
                painter.drawRect(r)
        elif self._axis_handle_mode == "y":
            ax, ty, by = plot.left(), plot.top(), plot.bottom()
            self._y_handle_rects[0] = QRect(ax - _HS // 2, ty - _HS // 2, _HS, _HS)
            self._y_handle_rects[1] = QRect(ax - _HS // 2, by - _HS // 2, _HS, _HS)
            painter.setPen(_handle_pen)
            painter.setBrush(_handle_brush)
            for r in self._y_handle_rects:
                painter.drawRect(r)

        if self._text_editor is not None:
            return
        selected_rect = {
            "title": self._title_hit_rect,
            "x_title": self._x_title_hit_rect,
            "y_title": self._y_title_hit_rect,
        }.get(self._selected_text_object or "", QRect())
        if not selected_rect.isNull():
            sel_pen = QPen(QColor("#D87093"), 1.0)
            sel_pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(sel_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(selected_rect)


_BTN_SECONDARY_STYLE = (
    "QPushButton {"
    f"background-color: {COLOR_SURFACE};"
    f"border: 1px solid {COLOR_BORDER};"
    "border-radius: 8px;"
    "color: #3B4A43;"
    "padding: 6px 12px;"
    "font-size: 12px;"
    "}"
    "QPushButton:hover {"
    f"background-color: {COLOR_ACCENT_LIGHT};"
    f"border-color: {COLOR_ACCENT};"
    "}"
)
_SIZE_SPIN_STYLE = (
    "QSpinBox {"
    f"background-color: {COLOR_SURFACE};"
    f"border: 1px solid {COLOR_BORDER};"
    "border-radius: 6px;"
    "padding: 3px 6px;"
    "font-size: 13px;"
    "font-weight: 600;"
    "min-width: 34px;"
    "max-width: 46px;"
    "}"
    # A plain number pill: type, scroll or use the arrow keys to change it.
    "QSpinBox::up-button { subcontrol-origin: border; width: 0px; }"
    "QSpinBox::down-button { subcontrol-origin: border; width: 0px; }"
)
# The Values chooser stands in one line with the two number pills above and
# is drawn like them: same surface, border, corners, height and type.
_VALUES_COMBO_STYLE = (
    "QComboBox {"
    f"background-color: {COLOR_SURFACE};"
    f"border: 1px solid {COLOR_BORDER};"
    "border-radius: 6px;"
    "padding: 3px 4px 3px 8px;"
    "font-size: 13px;"
    "font-weight: 600;"
    f"color: {COLOR_TEXT};"
    "}"
    "QComboBox::drop-down { border: none; width: 22px; }"
    "QComboBox::down-arrow {"
    "image: url(theme:chevron-down); width: 10px; height: 10px; margin-right: 8px;"
    "}"
)


# Set after the value of a target lane that is not above blank (it cannot be
# told from empty membrane), and above its bar in the chart.
BLANK_MARK = "†"
# The largest table the size fields offer for values typed by hand.  A table
# that follows the images is as large as what was measured.
TYPED_GROUPS_MAX = 24
TYPED_REPLICATES_MAX = 12
_TABLE_SIDE_BELIEVED = 2000


def _table_side(saved, current: int) -> int:
    """A saved number of groups or replicates, or ``current`` when it cannot be one."""
    try:
        side = int(saved or current)
    except (TypeError, ValueError):
        return max(1, int(current))
    if not 1 <= side <= _TABLE_SIDE_BELIEVED:
        return max(1, int(current))
    return side


# How the control group in use was arrived at (workbook, analysis record).
CONTROL_CHOSEN = "chosen by the user"
CONTROL_AUTOMATIC = "automatic: the first group with a valid ratio"


def _axis_range(saved) -> tuple:
    """A saved axis range (see _AXIS_RANGE_FIELDS), or the automatic one."""
    if not isinstance(saved, (list, tuple)) or len(saved) != len(_AXIS_RANGE_FIELDS):
        return _AXIS_RANGE_DEFAULT
    numbers = [
        float(value) if isinstance(value, (int, float)) and not isinstance(value, bool)
        and math.isfinite(value) else None
        for value in saved[1:]
    ]
    return (saved[0] is not False, *numbers)


def join_group_names(names: list[str]) -> str:
    """"A", "A and B", "A, B and C"."""
    names = [str(name) for name in names]
    if len(names) <= 1:
        return "".join(names)
    return ", ".join(names[:-1]) + " and " + names[-1]


# Stands in the chart where a group has no valid ratio at all (n = 0).
NO_VALUE_MARK = "NA"
NO_VALUE_NOTE = (
    "No value (n = 0): no replicate of this group was measured. No mean is given; "
    "the chart shows NA, not a bar."
)
# The same in the workbook (Chart summary per group) and the analysis record.
NO_VALID_RATIO_NOTE = (
    "No valid ratio (n = 0): no replicate of this group has both a target value and a "
    "value above zero to divide it by. No mean is given; the chart shows NA, not a bar."
)
BLANK_MARK_NOTE = "† not above blank (cannot be told from empty membrane)"
# The chart is drawn large (one replicate of six groups is about 8 x 6 inches),
# so at the width of a journal column this is well over 1000 dpi.
CHART_TIFF_DPI = 600.0


def _format_value(value: float) -> str:
    """A measured value as table text: two decimals at most, no trailing zeros."""
    text = f"{float(value):.2f}".rstrip("0").rstrip(".")
    return text if text not in ("", "-0") else "0"


class ColumnTableWindow(QMainWindow):
    """Data table (target, what it is divided by, ratio per replicate) with its chart.

    In the workspace the table follows the band boxes on the images
    ("Fill from the images"); untick that to type or paste values by hand.
    The chart redraws whenever the table changes.  With several target
    proteins the table and the chart show one of them at a time, picked in the
    chooser beside the title; each protein keeps its own chart titles.
    """
    panelFocusRequested = Signal(str)
    metricChanged = Signal(str)       # one of METRICS
    groupNamesChanged = Signal()      # a lane / group was renamed
    proteinChanged = Signal(str)      # another target protein was picked (its id)
    referenceChanged = Signal(str, str)   # target protein id, protein id or REFERENCE_NONE
    errorKindChanged = Signal(str)    # sd, sem or ci95
    saveDensitometryRequested = Signal()          # "Save Densitometry" was clicked
    savedDensitometryChosen = Signal(int)         # place of a saved one; -1: the one not saved yet
    removeSavedDensitometryRequested = Signal()
    _ROWS_PER_REPLICATE = 3

    def __init__(self, samples: int, replicates: int, parent=None) -> None:
        super().__init__(parent)
        self._language = LANG_EN
        self._first_size = (samples, replicates)    # the size a new experiment starts with
        self._samples = samples
        self._replicates = replicates
        self._table: QTableWidget | None = None
        self._content_widget: QWidget | None = None
        self._group_names: list[str] = [f"Group {_index_to_group_label(i)}" for i in range(samples)]
        # The control group in use, and the one the user chose (None: nobody
        # chose, and the first group with a valid ratio is the control group).
        self._negative_control_group_index: int | None = None
        self._control_choice: int | None = None
        # What was measured for each data cell of a table that follows the
        # images: (replicate, 0 target / 1 divided by, group) → value.
        self._measured_cells: dict[tuple[int, int, int], float | None] = {}
        # The numbers of every chart of the last workbook export (see chart_record).
        self._last_chart_records: list[dict] = []
        self._negative_control_selection_mode = False
        self._figure_preview_host: QWidget | None = None
        self._negative_btn: QPushButton | None = None
        self._header_view: _GroupHeaderView | None = None
        self._header_editor: QLineEdit | None = None
        self._editing_group_index: int | None = None
        self._table_zoom_factor = 1.0
        self._figure_zoom_factor = 1.0
        # While True the figure preview is re-fitted whenever its panel changes
        # size; zooming by hand turns it off, Fit turns it back on.
        self._figure_fit_mode = True
        self._preview_plot: _PrismBarPlotWidget | None = None
        self._preview_plot_base_size: tuple[int, int] | None = None
        self._preview_scroll_area: _PreviewScrollArea | None = None
        self._figure_style_config = FigureStyleConfig()
        self._figure_style_history: list[FigureStyleConfig] = []
        self._figure_style_last_snapshot: FigureStyleConfig = _clone_style_config(self._figure_style_config)
        self._figure_style_before_dialog: FigureStyleConfig | None = None
        self._figure_control_dialog: FigureControlDialog | None = None
        self._auto_fill_checkbox: QCheckBox | None = None
        self._auto_fill_checked = True
        self._metric = METRIC_NET
        self._metric_combo: QComboBox | None = None
        self._reset_btn: QPushButton | None = None
        # Target proteins on offer (id, name) and the one shown.
        self._proteins: list[tuple[str, str]] = []
        self._protein_id: str | None = None
        self._protein_combo: QComboBox | None = None
        # The densitometries saved under a name (the window keeps them; see
        # gui.main_window_saved) and which of them is shown: None, one not saved yet.
        self._saved_names: list[str] = []
        self._saved_shown: int | None = None
        self._saved_combo: QComboBox | None = None
        self._saved_remove_btn: QPushButton | None = None
        self._target_name = ""
        self._reference_name = ""
        self._divided = True          # False: the target is reported without dividing
        # The protein shown as the session names it, what it can be divided by
        # (protein id, role, name), what it is divided by, and whether
        # "Divide by: Nothing" was chosen for it.
        self._target_id: str | None = None
        self._reference_id: str | None = None
        self._reference_choices: list[tuple[str, str, str]] = []
        self._unnormalized = False
        # What the bars of a target that is not divided show: one of CHART_KINDS
        # (None: not chosen, the net volume).
        self._undivided_chart: str | None = None
        # The mean pixel value of the target boxes, per replicate and lane, and
        # whether a target row lies on an image with dark bands.
        # Metric → one line per replicate, whatever the table shows.
        self._box_values: dict[str, list] = {}
        self._net_below_blank: list = []
        self._dark_bands = False
        # The kind of value the axis range of the style belongs to, and the
        # ranges set for the other kinds.
        self._axis_scale = CHART_RELATIVE
        self._axis_ranges: dict[str, tuple] = {}
        self._y_axis_combo: QComboBox | None = None
        self._y_axis_label: QLabel | None = None
        self._divide_combo: QComboBox | None = None
        self._divide_label: QLabel | None = None
        self._divide_note: QLabel | None = None
        self._titles_by_protein: dict[str, dict[str, str]] = {}
        self._auto_y_title = DEFAULT_Y_TITLE
        self._error_combo: QComboBox | None = None
        self._points_check: QCheckBox | None = None
        # Per replicate, per lane: target values that are not above blank.
        self._below_blank: list = []
        self._export_sheets_provider = None
        self._densitometry_provider = None
        self._samples_spin: QSpinBox | None = None
        self._replicates_spin: QSpinBox | None = None
        self._suppress_item_changed = False
        self._auto_figure_timer = QTimer(self)
        self._auto_figure_timer.setSingleShot(True)
        self._auto_figure_timer.setInterval(250)
        self._auto_figure_timer.timeout.connect(self.auto_generate_figure)
        self.setWindowTitle("Data table")
        self.resize(840, 520)
        self._build_ui()

    def set_language(self, language: str) -> None:
        """Update visible table terminology while retaining the underlying data."""
        self._language = language
        self.setWindowTitle(tr("Data table", language))
        root = self._content_widget or self.centralWidget()
        if root is not None:
            translate_widget_tree(root, language, combo_items=False)
        if self._figure_preview_host is not None:
            translate_widget_tree(self._figure_preview_host, language, combo_items=False)
        self._refresh_table_language()
        self._sync_divide_by()
        self._fill_saved_combo()
        combo = self._y_axis_combo
        if combo is not None and isValid(combo):
            for index in range(combo.count()):
                combo.setItemText(index, self._y_axis_text(str(combo.itemData(index))))
            if self._y_axis_label is not None and isValid(self._y_axis_label):
                self._y_axis_label.setText(tr("Y axis", language))
        if self._figure_control_dialog is not None:
            self._figure_control_dialog.set_language(language)

    def _display_group_name(self, name: str) -> str:
        if self._language != LANG_ZH_CN:
            return name
        match = re.fullmatch(r"Group\s+(.+)", name)
        return tr("Group {name}", self._language, name=match.group(1)) if match else name

    def _refresh_table_language(self) -> None:
        if self._table is None:
            return
        headers = [tr("Replicate", self._language), tr("Role", self._language)]
        headers.extend(self._display_group_name(name) for name in self._group_names)
        self._table.setHorizontalHeaderLabels(headers)
        for rep_index in range(self._replicates):
            top_row = rep_index * self._ROWS_PER_REPLICATE
            labels = (
                (top_row, 0, tr("Replicate {number}", self._language, number=rep_index + 1)),
                (top_row, 1, self._target_name or tr("Target", self._language)),
                (top_row + 1, 1, self._reference_label()),
                (top_row + 2, 1, tr("Ratio" if self._divided else "Relative", self._language)),
            )
            for row, column, text in labels:
                item = self._table.item(row, column)
                if item is not None:
                    item.setText(text)

    def _reference_label(self) -> str:
        """The row label of what the target is divided by."""
        if not self._divided:
            return "—"
        return self._reference_name or tr("Loading", self._language)

    def _build_ui(self) -> None:
        central = QWidget(self)
        central.setObjectName("column_table_root")
        central.setStyleSheet(
            "QWidget#column_table_root { background-color: transparent; }"
            "QWidget#column_table_root QLabel { background: transparent; }"
            "QWidget#column_table_root QCheckBox { background: transparent; "
            "font-size: 12px; color: #3B4A43; }"
        )
        root = QVBoxLayout(central)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.setSpacing(6)
        title = QLabel("Data table")
        title.setStyleSheet(f"font-size: 14px; font-weight: 600; color: {COLOR_TEXT};")
        top_row.addWidget(title)
        # Which target protein the table and the chart show (only with several).
        protein_combo = QComboBox()
        protein_combo.setObjectName("columnTableProteinCombo")
        protein_combo.setStyleSheet(_VALUES_COMBO_STYLE)
        protein_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        protein_combo.setToolTip(
            "The target protein shown in the table and the chart. "
            "Every protein is exported."
        )
        protein_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        protein_combo.currentIndexChanged.connect(self._on_protein_combo_changed)
        top_row.addWidget(protein_combo)
        self._protein_combo = protein_combo
        self._fill_protein_combo()
        top_row.addStretch(1)

        # The measured value that fills the table and the chart.  There is one,
        # so it is named and not chosen; the chooser stays for the code that
        # reads it, out of sight.
        values_label = QLabel(METRIC_LABEL[METRIC_NET])
        values_label.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED};")
        top_row.addWidget(values_label)
        self._values_label = values_label
        values_label.setVisible(len(self._proteins) <= 1)
        top_row.addWidget(_ValueHelpButton(lambda: self._language))
        metric_combo = QComboBox()
        metric_combo.setObjectName("columnTableMetricCombo")
        for metric in METRICS:
            metric_combo.addItem(METRIC_LABEL[metric], metric)
        metric_combo.setCurrentIndex(max(0, metric_combo.findData(self._metric)))
        metric_combo.setStyleSheet(_VALUES_COMBO_STYLE)
        # Never cut short by the protein chooser that joins this line.
        metric_combo.setMinimumWidth(114)
        metric_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        metric_combo.currentIndexChanged.connect(self._on_metric_combo_changed)
        top_row.addWidget(metric_combo)
        metric_combo.setVisible(len(METRICS) > 1)
        self._metric_combo = metric_combo

        # Table size is edited in place; no setup dialog needed.
        groups_label = QLabel("Groups")
        groups_label.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED};")
        top_row.addWidget(groups_label)
        samples_spin = QSpinBox()
        samples_spin.setObjectName("columnTableGroupsSpin")
        # The fields offer up to 24 groups and 12 replicates for a table typed
        # by hand.  A table that holds more measured rows than that shows its
        # real size: no measured row or lane is ever left out to fit the field.
        samples_spin.setRange(1, max(TYPED_GROUPS_MAX, self._samples))
        samples_spin.setValue(self._samples)
        samples_spin.setStyleSheet(_SIZE_SPIN_STYLE)
        samples_spin.setToolTip("Number of sample groups (columns)")
        samples_spin.valueChanged.connect(self._on_size_spin_changed)
        top_row.addWidget(samples_spin)
        self._samples_spin = samples_spin
        replicates_label = QLabel("Replicates")
        replicates_label.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED};")
        top_row.addWidget(replicates_label)
        replicates_spin = QSpinBox()
        replicates_spin.setObjectName("columnTableReplicatesSpin")
        replicates_spin.setRange(1, max(TYPED_REPLICATES_MAX, self._replicates))
        replicates_spin.setValue(self._replicates)
        replicates_spin.setStyleSheet(_SIZE_SPIN_STYLE)
        replicates_spin.setToolTip("Number of replicates (row blocks)")
        replicates_spin.valueChanged.connect(self._on_size_spin_changed)
        top_row.addWidget(replicates_spin)
        self._replicates_spin = replicates_spin
        # One height for the fields of this line.
        metric_combo.setFixedHeight(samples_spin.sizeHint().height())
        protein_combo.setFixedHeight(samples_spin.sizeHint().height())

        self._negative_btn = QPushButton("Choose control group")
        self._negative_btn.setObjectName("selectNegativeControlButton")
        self._negative_btn.setStyleSheet(_BTN_SECONDARY_STYLE)
        self._negative_btn.clicked.connect(self._on_select_negative_control_clicked)
        root.addLayout(top_row)

        # One membrane can hold several experiments: each is measured, saved
        # under a name here, and opened again from the chooser.
        saved_row = QHBoxLayout()
        saved_row.setContentsMargins(0, 0, 0, 0)
        saved_row.setSpacing(6)
        save_btn = QPushButton("Save Densitometry")
        save_btn.setObjectName("saveDensitometryButton")
        save_btn.setStyleSheet(_BTN_SECONDARY_STYLE)
        save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        save_btn.setToolTip(
            "Keep what is measured now (Data table, chart and boxes) under a name and start "
            "the next one empty: for a blot that holds several experiments. Replicates of "
            "one experiment are measured without saving in between."
        )
        save_btn.clicked.connect(self.saveDensitometryRequested.emit)
        saved_row.addWidget(save_btn)
        saved_combo = QComboBox()
        saved_combo.setObjectName("savedDensitometryCombo")
        saved_combo.setStyleSheet(_VALUES_COMBO_STYLE)
        saved_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        saved_combo.setToolTip(
            "The saved densitometries. Pick one to put its boxes, its table and its chart "
            "back. Every one of them is exported."
        )
        saved_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        saved_combo.setMinimumWidth(150)
        saved_combo.activated.connect(self._on_saved_combo_activated)
        saved_row.addWidget(saved_combo)
        remove_btn = QPushButton("Remove")
        remove_btn.setObjectName("removeSavedDensitometryButton")
        remove_btn.setStyleSheet(_BTN_SECONDARY_STYLE)
        remove_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        remove_btn.setToolTip("Take the saved densitometry shown now off this list.")
        remove_btn.clicked.connect(self.removeSavedDensitometryRequested.emit)
        saved_row.addWidget(remove_btn)
        saved_row.addStretch(1)
        root.addLayout(saved_row)
        self._saved_combo = saved_combo
        self._saved_remove_btn = remove_btn
        self._fill_saved_combo()

        total_rows = self._replicates * self._ROWS_PER_REPLICATE
        total_cols = self._samples + 2  # Replicate label + sub-row label + sample columns
        table = _ColumnTableWidget(total_rows, total_cols, self)
        table.setObjectName("prism_table")
        table.copy_label = lambda: tr("Copy", self._language)
        table.setAlternatingRowColors(False)
        table.verticalHeader().setVisible(False)
        table.horizontalHeader().setStretchLastSection(False)
        table.setStyleSheet(
            "QTableWidget#prism_table {"
            f"background-color: {COLOR_SURFACE};"
            f"gridline-color: {COLOR_BORDER_LIGHT};"
            f"border: 1px solid {COLOR_BORDER_LIGHT};"
            "border-radius: 8px;"
            "font-size: 13px;"
            f"color: {COLOR_TEXT};"
            "}"
            "QHeaderView::section {"
            f"background-color: {COLOR_RESULTS_HD};"
            f"color: {COLOR_TEXT};"
            "font-size: 12px;"
            "font-weight: 600;"
            "padding: 6px;"
            "border: none;"
            f"border-right: 1px solid {COLOR_BORDER_LIGHT};"
            f"border-bottom: 1px solid {COLOR_BORDER_LIGHT};"
            "}"
            "QTableWidget::item {"
            "padding: 4px 4px;"
            "}"
        )

        headers = ["Replicate", "Role"] + list(self._group_names)
        table.setHorizontalHeaderLabels(headers)
        header = _GroupHeaderView(Qt.Orientation.Horizontal, table)
        header.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        header.setMinimumSectionSize(60)
        header.groupRenameRequested.connect(self._on_group_rename_requested)
        header.groupClicked.connect(self._on_group_header_clicked)
        table.setHorizontalHeader(header)
        self._header_view = header

        for rep_index in range(self._replicates):
            top_row = rep_index * self._ROWS_PER_REPLICATE
            bottom_row = top_row + 1
            normalized_row = top_row + 2

            # Replicate label spans Target, Loading, and Ratio.
            table.setSpan(top_row, 0, self._ROWS_PER_REPLICATE, 1)
            replicate_item = QTableWidgetItem(f"Replicate {rep_index + 1}")
            replicate_item.setFlags(replicate_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            replicate_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            replicate_item.setBackground(theming.color("#FFFFFF"))
            table.setItem(top_row, 0, replicate_item)

            target_item = QTableWidgetItem("Target")
            target_item.setFlags(target_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            target_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            target_item.setBackground(theming.color("#FFFFFF"))
            table.setItem(top_row, 1, target_item)

            control_item = QTableWidgetItem("Loading")
            control_item.setFlags(control_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            control_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            control_item.setBackground(theming.color("#FFFFFF"))
            table.setItem(bottom_row, 1, control_item)

            normalized_item = QTableWidgetItem("Ratio")
            normalized_item.setFlags(normalized_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            normalized_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            normalized_item.setBackground(theming.color("#EEF5F0"))
            table.setItem(normalized_row, 1, normalized_item)

            for c in range(2, total_cols):
                top_data = QTableWidgetItem("")
                top_data.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(top_row, c, top_data)

                bottom_data = QTableWidgetItem("")
                bottom_data.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                table.setItem(bottom_row, c, bottom_data)

                normalized_data = QTableWidgetItem("")
                normalized_data.setFlags(normalized_data.flags() & ~Qt.ItemFlag.ItemIsEditable)
                normalized_data.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                normalized_data.setBackground(theming.color("#EEF5F0"))
                table.setItem(normalized_row, c, normalized_data)

            # Keep the pair visually grouped.
            table.setRowHeight(top_row, 30)
            table.setRowHeight(bottom_row, 30)
            table.setRowHeight(normalized_row, 30)

        table.resizeColumnsToContents()
        table.setColumnWidth(0, 88)
        table.setColumnWidth(1, 78)
        table.cellClicked.connect(self._on_table_cell_clicked)
        table.deleteRequested.connect(self._on_delete_requested)
        root.addWidget(table, 1)
        self._table = table
        theming.on_change(self._retint_table_for_theme)
        self._apply_table_zoom()

        table.itemChanged.connect(self._on_table_item_changed)

        # Two short rows so nothing is clipped when the panel is narrow.
        options_row = QHBoxLayout()
        options_row.setContentsMargins(0, 0, 0, 0)
        options_row.setSpacing(8)
        bottom_row = QHBoxLayout()
        bottom_row.setContentsMargins(0, 0, 0, 0)
        bottom_row.setSpacing(8)
        auto_fill = QCheckBox("Fill from the images")
        auto_fill.setObjectName("columnTableAutoFillCheck")
        auto_fill.setToolTip(
            "The table follows the band boxes on the images: one column per lane, "
            "one block per replicate. Untick to type or paste your own values."
        )
        auto_fill.setChecked(self._auto_fill_checked)
        auto_fill.toggled.connect(self._on_auto_fill_toggled)
        options_row.addWidget(auto_fill)
        self._auto_fill_checkbox = auto_fill
        options_row.addStretch(1)
        options_row.addWidget(self._negative_btn)
        root.addLayout(options_row)
        # With or without the loading control: what the target is divided by.
        divide_label = QLabel("Divide by")
        divide_label.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED};")
        bottom_row.addWidget(divide_label)
        self._divide_label = divide_label
        divide_combo = QComboBox()
        divide_combo.setObjectName("columnTableDivideByCombo")
        # Greyed when there is nothing to choose from.
        divide_combo.setStyleSheet(
            _VALUES_COMBO_STYLE + f"QComboBox:disabled {{ color: {COLOR_TEXT_MUTED}; }}"
        )
        divide_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        divide_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToContents)
        divide_combo.setFixedHeight(samples_spin.sizeHint().height())
        divide_combo.currentIndexChanged.connect(self._on_divide_combo_changed)
        bottom_row.addWidget(divide_combo)
        self._divide_combo = divide_combo
        divide_note = QLabel("No loading control measured")
        divide_note.setObjectName("columnTableDivideByNote")
        divide_note.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED};")
        divide_note.setToolTip(NOTHING_TO_DIVIDE_BY_TOOLTIP)
        bottom_row.addWidget(divide_note)
        self._divide_note = divide_note
        bottom_row.addStretch(1)
        reset_btn = QPushButton("Clear table")
        reset_btn.setObjectName("columnTableClearButton")
        reset_btn.setStyleSheet(_BTN_SECONDARY_STYLE)
        reset_btn.setToolTip("Empty every cell of a hand-typed table.")
        reset_btn.clicked.connect(self._on_reset_table_clicked)
        bottom_row.addWidget(reset_btn)
        self._reset_btn = reset_btn
        root.addLayout(bottom_row)
        self._sync_fill_controls()

        self._install_content_widget(central)
        self._refresh_header_visuals()
        self._refresh_row_and_column_highlights()

    def take_content_widget(self) -> QWidget | None:
        widget = self.takeCentralWidget()
        if widget is not None:
            self._content_widget = widget
        return widget

    def _install_content_widget(self, widget: QWidget) -> None:
        old = self._content_widget
        if old is not None:
            parent = old.parentWidget()
            if parent is self or self.centralWidget() is old:
                taken = self.takeCentralWidget()
                if taken is not None:
                    taken.deleteLater()
                self.setCentralWidget(widget)
                self._content_widget = widget
                return
            layout = parent.layout() if parent is not None else None
            if layout is not None:
                for index in range(layout.count()):
                    if layout.itemAt(index).widget() is old:
                        layout.takeAt(index)
                        break
                old.setParent(None)
                old.deleteLater()
                widget.setParent(parent)
                layout.addWidget(widget)
                self._content_widget = widget
                return
        self.setCentralWidget(widget)
        self._content_widget = widget

    def set_figure_preview_host(self, host: QWidget | None) -> None:
        self._figure_preview_host = host

    @staticmethod
    def _replace_host_widget(host: QWidget, widget: QWidget) -> None:
        layout = host.layout()
        if layout is None:
            layout = QVBoxLayout(host)
            layout.setContentsMargins(0, 0, 0, 0)
            layout.setSpacing(0)
        while layout.count():
            item = layout.takeAt(0)
            old = item.widget()
            if old is not None:
                old.setParent(None)
                old.deleteLater()
        layout.addWidget(widget)

    def _build_figure_preview_widget(
        self,
        *,
        grouped_values: list[list[float]],
        means: list[float | None],
        errors: list[float],
        baseline_mean: float,
    ) -> QWidget:
        panel = QWidget()
        panel.setObjectName("figure_preview_root")
        panel.setStyleSheet("QWidget#figure_preview_root { background: transparent; }")
        root = QVBoxLayout(panel)
        root.setContentsMargins(12, 12, 12, 12)
        root.setSpacing(8)
        shows = self.chart_shows()
        relative = shows == CHART_RELATIVE
        muted = f"font-size: 12px; color: {COLOR_TEXT_MUTED}; background: transparent;"
        control_name = self._group_names[self._negative_control_group_index] if self._negative_control_group_index is not None else "N/A"
        note = QLabel(
            tr(
                "Control group: {name} (mean target ÷ loading = {value})"
                if self._divided else "Control group: {name} (mean = {value})",
                self._language,
                name=self._display_group_name(control_name),
                value=f"{baseline_mean:.4g}",
            )
        )
        note.setStyleSheet(muted)
        self._y_axis_combo = None
        self._y_axis_label = None
        if self._can_show_measured():
            # Not divided: any value of the boxes as measured, or the value of
            # the table relative to the control group.
            axis_row = QHBoxLayout()
            axis_row.setContentsMargins(0, 0, 0, 0)
            axis_row.setSpacing(6)
            axis_label = QLabel(tr("Y axis", self._language))
            axis_label.setObjectName("chartYAxisLabel")
            axis_label.setStyleSheet(muted)
            self._y_axis_label = axis_label
            axis_row.addWidget(axis_label)
            axis_row.addWidget(_ValueHelpButton(lambda: self._language))
            axis_combo = QComboBox()
            axis_combo.setObjectName("chartYAxisCombo")
            for kind in self._y_axis_kinds():
                axis_combo.addItem(self._y_axis_text(kind), kind)
            axis_combo.setCurrentIndex(max(0, axis_combo.findData(shows)))
            axis_combo.setStyleSheet(_VALUES_COMBO_STYLE)
            axis_combo.setCursor(Qt.CursorShape.PointingHandCursor)
            axis_combo.currentIndexChanged.connect(self._on_y_axis_combo_changed)
            axis_row.addWidget(axis_combo)
            self._y_axis_combo = axis_combo
            axis_row.addSpacing(10)
            if relative:
                beside = note
            else:
                # Which group is the control says nothing about measured values.
                beside = QLabel("")
                beside.setStyleSheet(muted)
            # A long line takes a second line rather than widen the panel.
            beside.setWordWrap(True)
            axis_row.addWidget(beside, 1)
            root.addLayout(axis_row)
        else:
            root.addWidget(note)
        why = self.control_group_note(self._language) if relative else ""
        if why:
            # The control group is not the first group, or not the chosen one: say why.
            why_label = QLabel(why)
            why_label.setObjectName("controlGroupNote")
            why_label.setWordWrap(True)
            why_label.setStyleSheet(
                f"font-size: 12px; color: {COLOR_TEXT_MUTED}; background: transparent;"
            )
            root.addWidget(why_label)
        # The choices for this chart on a line of their own, so none is cut short.
        note_row = QHBoxLayout()
        note_row.setContentsMargins(0, 0, 0, 0)
        note_row.setSpacing(6)
        # What the error bars show: chosen on the chart, written into every export.
        # A spread needs two values: with one replicate there is nothing to choose.
        has_spread = any(len(values) >= 2 for values in grouped_values)
        error_label = QLabel("Error bars" if has_spread else "Error bars (need 2 replicates)")
        error_label.setStyleSheet(f"font-size: 12px; color: {COLOR_TEXT_MUTED}; background: transparent;")
        note_row.addWidget(error_label)
        error_combo = QComboBox()
        error_combo.setObjectName("chartErrorBarCombo")
        for kind, label in ERROR_KINDS:
            error_combo.addItem(label, kind)
        error_combo.setCurrentIndex(
            max(0, error_combo.findData(self._figure_style_config.error_kind))
        )
        error_combo.setStyleSheet(_VALUES_COMBO_STYLE)
        error_combo.setCursor(Qt.CursorShape.PointingHandCursor)
        error_combo.setToolTip(ERROR_KIND_TOOLTIP if has_spread else NO_SPREAD_TOOLTIP)
        error_combo.setEnabled(has_spread)
        error_combo.currentIndexChanged.connect(self._on_error_combo_changed)
        note_row.addWidget(error_combo)
        self._error_combo = error_combo
        # Every replicate as a point on its bar, beside the mean and its error bar.
        points_check = QCheckBox("Data points")
        points_check.setObjectName("chartDataPointsCheck")
        points_check.setChecked(bool(self._figure_style_config.show_scatter))
        points_check.setToolTip(DATA_POINTS_TOOLTIP)
        points_check.toggled.connect(self.set_data_points_shown)
        note_row.addSpacing(10)
        note_row.addWidget(points_check)
        charted_net = self._net_below_blank if shows == METRIC_NET else []
        if any(any(line or ()) for line in [*self._below_blank, *charted_net]):
            # Only when a lane is not above blank: its dagger can be left out.
            mark_check = QCheckBox("Blank mark")
            mark_check.setObjectName("chartBlankMarkCheck")
            mark_check.setChecked(bool(self._figure_style_config.show_blank_mark))
            mark_check.setToolTip(BLANK_MARK_TOOLTIP)
            mark_check.toggled.connect(self.set_blank_mark_shown)
            note_row.addSpacing(10)
            note_row.addWidget(mark_check)
        note_row.addStretch(1)
        self._points_check = points_check
        root.addLayout(note_row)
        scroll = _PreviewScrollArea(panel)
        scroll.setWidgetResizable(False)
        scroll.setAlignment(Qt.AlignmentFlag.AlignCenter)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        scroll.clicked.connect(lambda: self.panelFocusRequested.emit("figure"))
        scroll.resized.connect(self._on_preview_viewport_resized)
        # The well matches the image well; the figure page itself stays white
        # because that page is exactly what gets exported.
        scroll.setObjectName("figure_preview_well")
        scroll.setFrameShape(scroll.Shape.NoFrame)
        scroll.setStyleSheet(
            "QScrollArea#figure_preview_well {"
            f" background-color: {theming.WELL_SOURCE}; border: none; border-radius: 12px; }}"
        )
        scroll.viewport().setStyleSheet("background: transparent;")
        plot = _PrismBarPlotWidget(
            group_names=[self._display_group_name(name) for name in self._group_names],
            grouped_values=grouped_values,
            means=means,
            errors=errors,
            blank_marks=getattr(self, "_blank_marks", None),
            blank_note=tr(BLANK_MARK_NOTE, self._language),
            style_config=self._figure_style_config,
            title_hints={
                "x_title": tr("X axis title", self._language),
                "y_title": tr("Y axis title", self._language),
                "tip": tr("Double-click to edit", self._language),
            },
            parent=scroll,
        )
        plot.clicked.connect(lambda: self.panelFocusRequested.emit("figure"))
        plot.openControlPanel.connect(self._on_plot_open_control_panel)
        plot.styleEdited.connect(self._on_style_config_changed)
        plot.textEdited.connect(self._on_plot_text_edited)
        plot.groupNameEdited.connect(self._on_plot_group_renamed)
        plot.apply_auto_width()
        preferred = plot.preferred_size()
        self._preview_plot = plot
        self._preview_plot_base_size = (preferred.width(), preferred.height())
        self._preview_scroll_area = scroll
        self._apply_figure_zoom()
        scroll.setWidget(plot)
        root.addWidget(scroll, 1)
        # Under the chart: how many notices hang on these numbers (see Band rows).
        notice = QLabel()
        notice.setObjectName("chartNoticeNote")
        notice.setWordWrap(True)
        notice.setStyleSheet("font-size: 12px; color: #B4532A; background: transparent;")
        root.addWidget(notice)
        self._chart_notice_label = notice
        self._show_chart_notice()
        return panel

    def set_notice_count(self, count: int) -> None:
        """How many notices the Band rows list shows for the measured rows."""
        self._chart_notice_count = max(0, int(count))
        self._show_chart_notice()

    def _show_chart_notice(self) -> None:
        label = getattr(self, "_chart_notice_label", None)
        if label is None or not isValid(label):
            return
        count = getattr(self, "_chart_notice_count", 0)
        label.setText(
            tr("1 notice about these numbers: see the list under Band rows.", self._language)
            if count == 1 else
            tr("{count} notices about these numbers: see the list under Band rows.",
               self._language, count=count)
        )
        label.setVisible(count > 0)


    def _refresh_figure_control_dialog(self) -> None:
        if self._figure_control_dialog is None:
            return
        self._figure_control_dialog.close()
        self._figure_control_dialog.deleteLater()
        self._figure_control_dialog = None

    def _sync_plot_widget_size(self) -> None:
        """Resize the figure canvas to the figure's own size (plot area plus labels).

        The plot widget draws in figure units scaled by the zoom factor, so the
        canvas is simply the preferred figure size times the zoom.
        """
        if self._preview_plot is None or self._preview_plot_base_size is None:
            return
        self._preview_plot.apply_auto_width()
        preferred = self._preview_plot.preferred_size()
        needed = (preferred.width(), preferred.height())
        if self._preview_plot_base_size != needed:
            self._preview_plot_base_size = needed
            if self._figure_fit_mode:
                self._fit_figure_to_viewport()
            else:
                self._apply_figure_zoom()

    def _on_style_config_changed(self, *, push_history: bool = True) -> None:
        if push_history:
            new_sig = _style_config_signature(self._figure_style_config)
            last_sig = _style_config_signature(self._figure_style_last_snapshot)
            if new_sig != last_sig:
                self._figure_style_history.append(_clone_style_config(self._figure_style_last_snapshot))
                if len(self._figure_style_history) > 100:
                    self._figure_style_history = self._figure_style_history[-100:]
                self._figure_style_last_snapshot = _clone_style_config(self._figure_style_config)
        if self._preview_plot is not None:
            try:
                self._sync_plot_widget_size()
                self._preview_plot.update()
            except RuntimeError:
                self._preview_plot = None
        self._sync_error_combo()
        self._sync_points_check()

    def data_points_shown(self) -> bool:
        """Whether every replicate is drawn as a point on its bar."""
        return bool(self._figure_style_config.show_scatter)

    def blank_mark_shown(self) -> bool:
        """Whether a lane that is not above blank carries its dagger."""
        return bool(self._figure_style_config.show_blank_mark)

    def set_blank_mark_shown(self, shown: bool) -> None:
        if bool(shown) == bool(self._figure_style_config.show_blank_mark):
            return
        self._figure_style_config.show_blank_mark = bool(shown)
        self._write_blank_marks()
        self._on_style_config_changed()
        self.auto_generate_figure()

    def _write_blank_marks(self) -> None:
        """Set or take away the dagger after the marked target values of the table."""
        if self._table is None:
            return
        shown = self.blank_mark_shown()
        self._suppress_item_changed = True
        try:
            for rep_index in range(self._replicates):
                marked = self._below_blank[rep_index] if rep_index < len(self._below_blank) else None
                for group in range(self._samples):
                    item = self._table.item(rep_index * self._ROWS_PER_REPLICATE, 2 + group)
                    if item is None:
                        continue
                    text = item.text().replace(BLANK_MARK, "").strip()
                    below = bool(text) and bool(marked) and group < len(marked) and bool(marked[group])
                    item.setText(text + (f" {BLANK_MARK}" if below and shown else ""))
                    item.setToolTip(tr(BLANK_MARK_NOTE, self._language) if below else "")
        finally:
            self._suppress_item_changed = False

    def set_data_points_shown(self, shown: bool) -> None:
        if bool(shown) == bool(self._figure_style_config.show_scatter):
            return
        self._figure_style_config.show_scatter = bool(shown)
        self._on_style_config_changed()

    def _sync_points_check(self) -> None:
        """The box on the chart follows "Show data points" in the Chart Style window."""
        check = self._points_check
        if check is None or not isValid(check):
            self._points_check = None
            return
        shown = bool(self._figure_style_config.show_scatter)
        if check.isChecked() != shown:
            check.blockSignals(True)
            check.setChecked(shown)
            check.blockSignals(False)

    def error_kind(self) -> str:
        """What the error bars of the chart show: sd, sem or ci95."""
        return self._figure_style_config.error_kind

    def set_error_kind(self, kind: str) -> None:
        if kind not in dict(ERROR_KINDS) or kind == self._figure_style_config.error_kind:
            return
        self._figure_style_config.error_kind = kind
        self._on_style_config_changed()
        self.errorKindChanged.emit(kind)

    def _on_error_combo_changed(self, _index: int) -> None:
        combo = self._error_combo
        if combo is not None and isValid(combo):
            self.set_error_kind(combo.currentData() or ERROR_SD)

    # ── What the bars show ────────────────────────────────────────────────────

    def _can_show_measured(self) -> bool:
        """Only a target that is not divided can be charted as it was measured.

        A ratio is shown relative to the control group, and so is a table
        typed by hand.
        """
        return self._auto_fill_checked and not self._divided

    def _box_value(self, metric: str, rep_index: int, group: int) -> float | None:
        """A value of the target box of one replicate and lane, whatever the table shows."""
        lines = self._box_values.get(metric) or []
        line = lines[rep_index] if rep_index < len(lines) else None
        return line[group] if line and group < len(line) else None

    def _y_axis_kinds(self) -> list[str]:
        """What the bars can show now, in the order of the chooser.

        A value the table does not show is known from the boxes only: not
        while a value is typed over a measured one (no box has that value).
        """
        typed = bool(self._typed_cells())
        return [
            metric for metric in METRICS
            if metric == self._metric or (not typed and any(
                value is not None
                for line in self._box_values.get(metric) or [] if line for value in line
            ))
        ] + [CHART_RELATIVE]

    def chart_shows(self) -> str:
        """What the bars are: one of METRICS (as measured), or CHART_RELATIVE."""
        if not self._can_show_measured():
            return CHART_RELATIVE
        return self.undivided_chart()

    def undivided_chart(self) -> str:
        """What the chart of a target that is not divided is set to show (for the exports)."""
        choice = self._undivided_chart or METRIC_NET
        return choice if choice in self._y_axis_kinds() else self._metric

    def _y_axis_text(self, kind: str) -> str:
        return tr(METRIC_LABEL.get(kind, "Relative"), self._language)

    def set_undivided_chart(self, choice: str) -> None:
        """Choose what the bars of a target that is not divided show (one of CHART_KINDS)."""
        if choice not in CHART_KINDS:
            return
        before, shown = self._undivided_chart, self.chart_shows()
        self._undivided_chart = choice
        if self.chart_shows() == shown:
            return
        if not self.auto_generate_figure():
            # Nothing can be shown relative to a control group that averages 0:
            # the chart, and this choice with it, stays.
            self._undivided_chart = before
            if not self.auto_generate_figure():
                self._clear_chart()

    def _on_y_axis_combo_changed(self, index: int) -> None:
        combo = self._y_axis_combo
        if combo is None or not isValid(combo) or index < 0:
            return
        choice = str(combo.itemData(index))
        # The chart is built again, and this chooser with it: only once it is done.
        QTimer.singleShot(0, self, lambda: self.set_undivided_chart(choice))

    def _collect_box_values(self, metric: str) -> list[list[float]]:
        """Per group, that value of the box of every replicate that has a target value."""
        target, _reference = self._table_lines()
        return [
            [
                float(value) for rep_index in range(len(target))
                if target[rep_index][group] is not None
                and (value := self._box_value(metric, rep_index, group)) is not None
            ]
            for group in range(self._samples)
        ]

    def _axis_range_for_scale(self) -> None:
        """Bring the axis range that belongs to the kind of value the bars show now."""
        scale = self.chart_shows()
        if scale == self._axis_scale:
            return
        cfg = self._figure_style_config
        now = tuple(getattr(cfg, name) for name in _AXIS_RANGE_FIELDS)
        if now != _AXIS_RANGE_DEFAULT:
            self._axis_ranges[self._axis_scale] = now
        self._axis_scale = scale
        wanted = self._axis_ranges.pop(scale, _AXIS_RANGE_DEFAULT)
        if wanted == now:
            return
        for name, value in zip(_AXIS_RANGE_FIELDS, wanted):
            setattr(cfg, name, value)
        # Undo must not bring back the range of another kind of value.
        self._figure_style_history.clear()
        self._figure_style_last_snapshot = _clone_style_config(cfg)
        self._refresh_figure_control_dialog()

    def _sync_divide_by(self) -> None:
        """ "Divide by" under the table: a loading control, another protein, or nothing.

        Offered for the protein a table that follows the images shows.  It is
        the choice of the Band rows list (kept by the session), so the table
        and the chart can be had with and without the loading control also
        when there is one target and one loading control.  With nothing to
        divide by, the chooser is greyed and the line says why.
        """
        combo, label, note = self._divide_combo, self._divide_label, self._divide_note
        if combo is None or not isValid(combo):
            return
        shown = self._auto_fill_checked and self._target_id is not None
        choosing = bool(self._reference_choices)
        for widget in (label, combo):
            if widget is not None and isValid(widget):
                widget.setVisible(shown)
        if note is not None and isValid(note):
            note.setVisible(shown and not choosing)
        if not shown:
            return
        # Written here in the language shown, not looked up backwards from the
        # other language: "Divide by" shares its Chinese with "Divided by".
        if label is not None and isValid(label):
            label.setText(tr("Divide by", self._language))
        if note is not None and isValid(note):
            note.setText(tr("No loading control measured", self._language))
            note.setToolTip(tr(NOTHING_TO_DIVIDE_BY_TOOLTIP, self._language))
        entries = [
            (
                name or tr("Loading control" if role == ROLE_LOADING else "Target", self._language),
                key,
            )
            for key, role, name in self._reference_choices
        ]
        entries.append((tr("Nothing", self._language), REFERENCE_NONE))
        current = self._reference_id if self._divided and self._reference_id else REFERENCE_NONE
        combo.blockSignals(True)
        try:
            if entries != [(combo.itemText(i), combo.itemData(i)) for i in range(combo.count())]:
                combo.clear()
                for text, key in entries:
                    combo.addItem(text, key)
            combo.setCurrentIndex(max(0, combo.findData(current)))
        finally:
            combo.blockSignals(False)
        combo.setEnabled(choosing)
        combo.setToolTip(tr(
            DIVIDE_BY_TOOLTIP if choosing else NOTHING_TO_DIVIDE_BY_TOOLTIP, self._language
        ))

    def _on_divide_combo_changed(self, index: int) -> None:
        combo = self._divide_combo
        if (
            combo is None or not isValid(combo) or index < 0
            or self._target_id is None or not self._auto_fill_checked
        ):
            return
        target, choice = self._target_id, str(combo.itemData(index))
        # What follows fills the table again, and may rebuild it with this
        # chooser: only once the chooser is done with this change.
        QTimer.singleShot(0, self, lambda: self.referenceChanged.emit(target, choice))

    def _sync_error_combo(self) -> None:
        """The chooser on the chart follows a choice made in the settings window."""
        combo = self._error_combo
        if combo is None or not isValid(combo):
            self._error_combo = None
            return
        index = combo.findData(self._figure_style_config.error_kind)
        if index >= 0 and index != combo.currentIndex():
            combo.blockSignals(True)
            combo.setCurrentIndex(index)
            combo.blockSignals(False)

    # ── Target proteins ───────────────────────────────────────────────────────

    def proteins(self) -> list[tuple[str, str]]:
        return list(self._proteins)

    def current_protein(self) -> str | None:
        return self._protein_id

    def set_proteins(self, proteins: list[tuple[str, str]], current: str | None = None) -> str | None:
        """Offer these target proteins (id, name) and return the one now shown.

        The one shown stays when it is still on offer; else ``current``, else
        the first.  No signal is sent: the caller fills the table next.
        """
        self._proteins = [(str(key), str(name)) for key, name in proteins]
        keys = [key for key, _name in self._proteins]
        chosen = self._protein_id if self._protein_id in keys else None
        if chosen is None:
            chosen = current if current in keys else (keys[0] if keys else None)
        self._switch_protein(chosen)
        self._fill_protein_combo()
        return self._protein_id

    def select_protein(self, protein: str) -> None:
        """Show another target protein, as if it had been picked in the chooser."""
        if protein == self._protein_id or protein not in [key for key, _n in self._proteins]:
            return
        self._switch_protein(protein)
        self._fill_protein_combo()
        self.proteinChanged.emit(protein)

    def _switch_protein(self, protein: str | None) -> None:
        """Each protein keeps the chart titles typed for it; the look is shared."""
        if protein == self._protein_id:
            return
        cfg = self._figure_style_config
        if self._protein_id is not None:
            self._titles_by_protein[self._protein_id] = {
                "title": cfg.title, "x_title": cfg.x_title, "y_title": cfg.y_title,
                "auto_y": self._auto_y_title,
            }
        self._protein_id = protein
        kept = self._titles_by_protein.get(protein or "")
        if kept is not None:
            cfg.title, cfg.x_title, cfg.y_title = kept["title"], kept["x_title"], kept["y_title"]
            self._auto_y_title = kept["auto_y"]
        elif self._titles_by_protein:
            # A protein seen for the first time starts without the other one's
            # titles; the X title (the treatment) is the same for all of them.
            cfg.title = ""
            cfg.y_title = DEFAULT_Y_TITLE
            self._auto_y_title = DEFAULT_Y_TITLE
        self._figure_style_history.clear()
        self._figure_style_last_snapshot = _clone_style_config(cfg)

    def set_saved_densitometries(self, names: list[str], shown: int | None) -> None:
        """The densitometries saved under a name, and the place of the one on screen (None: not saved)."""
        self._saved_names = [str(name) for name in names]
        self._saved_shown = shown if shown is not None and 0 <= shown < len(names) else None
        self._fill_saved_combo()

    def _fill_saved_combo(self) -> None:
        combo, remove = self._saved_combo, self._saved_remove_btn
        if combo is None or not isValid(combo):
            return
        combo.blockSignals(True)
        combo.clear()
        for place, name in enumerate(self._saved_names):
            combo.addItem(name, place)
        combo.addItem(tr("New (not saved)", self._language), -1)
        combo.setCurrentIndex(max(0, combo.findData(-1 if self._saved_shown is None else self._saved_shown)))
        combo.blockSignals(False)
        # Nothing saved yet: only the button is there.
        combo.setVisible(bool(self._saved_names))
        if remove is not None and isValid(remove):
            remove.setVisible(self._saved_shown is not None)

    def _on_saved_combo_activated(self, index: int) -> None:
        combo = self._saved_combo
        if combo is None or index < 0:
            return
        place = int(combo.itemData(index))
        QTimer.singleShot(0, self, lambda: self.savedDensitometryChosen.emit(place))

    def set_group_names(self, names: list[str]) -> None:
        """Name the groups as a saved densitometry had them (those the table has)."""
        changed = False
        for index, name in enumerate(names[: self._samples]):
            name = str(name).strip()
            if name and name != self._group_names[index]:
                self._group_names[index] = name
                changed = True
        if changed:
            self._refresh_header_visuals()
            self.auto_generate_figure()
            self.groupNamesChanged.emit()

    def _fill_protein_combo(self) -> None:
        combo = self._protein_combo
        if combo is None or not isValid(combo):
            return
        combo.blockSignals(True)
        combo.clear()
        for position, (key, name) in enumerate(self._proteins, start=1):
            combo.addItem(name or tr("Target {number}", self._language, number=position), key)
        index = combo.findData(self._protein_id)
        combo.setCurrentIndex(max(0, index))
        combo.blockSignals(False)
        combo.setVisible(len(self._proteins) > 1)
        # The line has no room for both: the chooser beside it says "… volume".
        label = getattr(self, "_values_label", None)
        if label is not None and isValid(label):
            label.setVisible(len(self._proteins) <= 1)

    def _on_protein_combo_changed(self, index: int) -> None:
        combo = self._protein_combo
        if combo is None or index < 0:
            return
        self.select_protein(str(combo.itemData(index)))

    def _apply_auto_y_title(self) -> None:
        """Name the protein on the Y axis until the user types a title of their own."""
        cfg = self._figure_style_config
        shows = self.chart_shows()
        if shows != CHART_RELATIVE:
            wanted = (
                f"{self._target_name} {METRIC_LABEL[shows].lower()} (a.u.)" if self._target_name
                else f"{METRIC_LABEL[shows]} (a.u.)"
            )
        elif not self._target_name:
            wanted = DEFAULT_Y_TITLE
        elif self._divided and self._reference_name:
            wanted = f"{self._target_name} / {self._reference_name} (relative)"
        else:
            wanted = f"{self._target_name} (relative)"
        if cfg.y_title == self._auto_y_title and wanted != cfg.y_title:
            cfg.y_title = wanted
            self._figure_style_last_snapshot = _clone_style_config(cfg)
        if cfg.y_title == wanted:
            self._auto_y_title = wanted

    def _on_plot_text_edited(self) -> None:
        """A title was retyped on the chart: resize the page, keep the settings window in step."""
        self._on_style_config_changed()
        dialog = self._figure_control_dialog
        if dialog is None:
            return
        # Its text fields still show the old title; build it again where it was.
        section = "general"
        row = dialog._sidebar.currentRow()
        if 0 <= row < len(dialog._SECTIONS):
            section = dialog._SECTIONS[row][1]
        reopen = dialog.isVisible()
        before = self._figure_style_before_dialog
        self._refresh_figure_control_dialog()
        if reopen:
            self._show_figure_control_dialog(section)
            self._figure_style_before_dialog = before

    def _on_plot_group_renamed(self, group_index: int, name: str) -> None:
        """A group name was retyped under its bar: the table header follows."""
        self._rename_group(group_index, name)

    def _rename_group(self, group_index: int, name: str) -> bool:
        """Give a group another name everywhere: table header, chart and figure."""
        name = str(name).strip()
        if not name or not 0 <= group_index < self._samples:
            return False
        if name == self._group_names[group_index]:
            return False
        self._group_names[group_index] = name
        self._refresh_header_visuals()
        # The chart and the figure take their lane names from here.
        self.auto_generate_figure()
        self.groupNamesChanged.emit()
        return True

    def _on_figure_style_undo_clicked(self) -> None:
        if not self._figure_style_history:
            return
        section = "general"
        reopen_dialog = False
        if self._figure_control_dialog is not None:
            try:
                row = self._figure_control_dialog._sidebar.currentRow()
                if 0 <= row < len(self._figure_control_dialog._SECTIONS):
                    section = self._figure_control_dialog._SECTIONS[row][1]
                reopen_dialog = self._figure_control_dialog.isVisible()
            except Exception:
                section = "general"
        previous = self._figure_style_history.pop()
        _copy_style_config_into(self._figure_style_config, previous)
        self._figure_style_last_snapshot = _clone_style_config(self._figure_style_config)
        self._refresh_figure_control_dialog()
        self._on_style_config_changed(push_history=False)
        if reopen_dialog:
            self._show_figure_control_dialog(section)

    def _on_figure_style_confirm_clicked(self) -> None:
        self._figure_style_history.clear()
        self._figure_style_last_snapshot = _clone_style_config(self._figure_style_config)
        self._on_style_config_changed(push_history=False)

    def _on_figure_style_cancel_clicked(self) -> None:
        """Cancel: revert style to the snapshot taken when the dialog was opened, then close."""
        if self._figure_style_before_dialog is not None:
            _copy_style_config_into(self._figure_style_config, self._figure_style_before_dialog)
            self._figure_style_last_snapshot = _clone_style_config(self._figure_style_config)
        self._refresh_figure_control_dialog()
        self._on_style_config_changed(push_history=False)

    def _show_figure_control_dialog(self, section: str = "general") -> None:
        if self._preview_plot is None:
            return
        # Snapshot state for Cancel-revert only when dialog is not already visible
        if self._figure_control_dialog is None or not self._figure_control_dialog.isVisible():
            self._figure_style_before_dialog = _clone_style_config(self._figure_style_config)
        if self._figure_control_dialog is None:
            self._figure_control_dialog = FigureControlDialog(
                self._figure_style_config,
                initial_section=section,
                parent=self,
            )
            self._figure_control_dialog.set_language(self._language)
            self._figure_control_dialog.styleChanged.connect(self._on_style_config_changed)
            self._figure_control_dialog.undoRequested.connect(self._on_figure_style_undo_clicked)
            self._figure_control_dialog.confirmRequested.connect(self._on_figure_style_confirm_clicked)
            self._figure_control_dialog.cancelRequested.connect(self._on_figure_style_cancel_clicked)
        else:
            self._figure_control_dialog.switch_to_section(section)
        self._figure_control_dialog.show()
        self._figure_control_dialog.raise_()
        self._figure_control_dialog.activateWindow()

    def _on_plot_open_control_panel(self, section: str) -> None:
        self.panelFocusRequested.emit("figure")
        self._show_figure_control_dialog(section)

    def _apply_table_zoom(self) -> None:
        if self._table is None:
            return
        scale = max(0.7, min(2.4, self._table_zoom_factor))
        self._table_zoom_factor = scale
        font = self._table.font()
        font.setPointSizeF(max(8.0, 12.0 * scale))
        self._table.setFont(font)
        header = self._table.horizontalHeader()
        hfont = header.font()
        hfont.setPointSizeF(max(7.0, 11.0 * scale))
        header.setFont(hfont)
        # Narrow columns: six lanes should fit beside the image without scrolling.
        header.setMinimumSectionSize(max(48, int(60 * scale)))
        self._table.setColumnWidth(0, max(68, int(88 * scale)))
        self._table.setColumnWidth(1, max(60, int(78 * scale)))
        for column in range(2, self._table.columnCount()):
            self._table.setColumnWidth(column, max(60, int(84 * scale)))
        row_h = max(22, int(30 * scale))
        for row in range(self._table.rowCount()):
            self._table.setRowHeight(row, row_h)

    def _apply_figure_zoom(self) -> None:
        if self._preview_plot is None or self._preview_plot_base_size is None:
            return
        scale = max(0.1, min(4.0, self._figure_zoom_factor))
        self._figure_zoom_factor = scale
        bw, bh = self._preview_plot_base_size
        target_w, target_h = int(bw * scale), int(bh * scale)
        # Lower the old minimum first; otherwise QWidget clamps resize() to the
        # previous (larger) minimum and a Fit View request cannot shrink it.
        self._preview_plot.setMinimumSize(target_w, target_h)
        self._preview_plot.resize(target_w, target_h)
        self._preview_plot.set_display_scale(scale)

    def zoom_table(self, zoom_in: bool) -> None:
        self._table_zoom_factor *= 1.12 if zoom_in else 1.0 / 1.12
        self._apply_table_zoom()
        self.panelFocusRequested.emit("table")

    def zoom_figure_preview(self, zoom_in: bool) -> None:
        self._figure_fit_mode = False
        self._figure_zoom_factor *= 1.12 if zoom_in else 1.0 / 1.12
        self._apply_figure_zoom()
        self.panelFocusRequested.emit("figure")

    def fit_table_view(self) -> None:
        if self._table is None:
            return
        viewport = self._table.viewport().size()
        content_w = 120 + 130 + (self._samples * 105)
        content_h = (self._replicates * self._ROWS_PER_REPLICATE * 30) + self._table.horizontalHeader().height() + 6
        if viewport.width() <= 0 or viewport.height() <= 0:
            return
        scale_w = max(0.1, float(viewport.width() - 8) / float(max(1, content_w)))
        scale_h = max(0.1, float(viewport.height() - 8) / float(max(1, content_h)))
        self._table_zoom_factor = min(scale_w, scale_h)
        self._apply_table_zoom()
        self.panelFocusRequested.emit("table")

    def fit_figure_preview(self) -> None:
        self._figure_fit_mode = True
        if self._fit_figure_to_viewport():
            self.panelFocusRequested.emit("figure")

    def _on_preview_viewport_resized(self) -> None:
        if self._figure_fit_mode:
            self._fit_figure_to_viewport()

    def _fit_figure_to_viewport(self) -> bool:
        """Scale the figure so it fills the panel's width or height."""
        if self._preview_scroll_area is None or self._preview_plot_base_size is None:
            return False
        try:
            viewport = self._preview_scroll_area.viewport().size()
        except RuntimeError:
            self._preview_scroll_area = None
            return False
        if viewport.width() <= 0 or viewport.height() <= 0:
            return False
        bw, bh = self._preview_plot_base_size
        # A thin frame keeps the white page visibly inside the well.
        scale_w = max(0.1, float(viewport.width() - 8) / float(max(1, bw)))
        scale_h = max(0.1, float(viewport.height() - 8) / float(max(1, bh)))
        self._figure_zoom_factor = min(scale_w, scale_h)
        self._apply_figure_zoom()
        return True

    def export_densitometries(self) -> list[dict]:
        """Per target protein, its densitometry as plain data (see core.densitometry_workbook).

        A table typed by hand, or a session with one target protein, is one
        densitometry.  With several proteins each is shown in turn (the
        chooser ends where it was), so what is written is what the screen
        showed.  The numbers of each chart are kept at the same moment
        (``last_chart_records``), so the analysis record says exactly what
        the workbook says.  Which file and band row each replicate is, and
        the blots, are added by the window (it knows the images).
        """
        self._last_chart_records = []
        if not self._auto_fill_checked or len(self._proteins) <= 1:
            return [self._densitometry(self._target_name)]
        shown = self._protein_id
        # Showing another protein writes the measured values back; a value
        # typed over one of the shown protein is put back when its turn comes
        # and at the end, so the export changes nothing on screen.
        typed = self._typed_cells()
        sections = []
        for key, name in self._proteins:
            self.select_protein(key)
            if key == shown:
                self._retype(typed)
            sections.append(self._densitometry(self._target_name or name))
        if shown is not None:
            self.select_protein(shown)
            self._retype(typed)
        return sections

    def _densitometry(self, name: str) -> dict:
        """The protein shown now: its values, its chart numbers and a picture of its chart."""
        frames = self._build_figure_export_frames()
        record = self.chart_record(frames, name=name)
        self._last_chart_records.append(record)
        target, reference = self._table_lines()
        divided = bool(self._divided)
        ratios = [
            [normalization.ratio(t, r, divided=divided) for t, r in zip(t_line, r_line)]
            for t_line, r_line in zip(target, reference)
        ]
        shows = self.chart_shows()
        control = record.get("control_group_mean_ratio")
        chart_values = None
        if frames is not None:
            chart_values = []
            for rep_index, line in enumerate(ratios):
                values = []
                for group, ratio in enumerate(line):
                    if ratio is None:
                        values.append(None)
                    elif shows == CHART_RELATIVE:
                        values.append(ratio / control if control else None)
                    elif shows == self._metric:
                        values.append(ratio)
                    else:
                        values.append(self._box_value(shows, rep_index, group))
                chart_values.append(values)
        volume = METRIC_LABEL[self._metric].lower()
        if shows == CHART_RELATIVE:
            control_name = record.get("control_group") or ""
            chart_text = (
                f"Ratio ÷ mean ratio of the control group ({control_name})" if divided
                else f"Target {volume} ÷ mean target {volume} of the control group ({control_name})"
            )
        else:
            chart_text = f"{METRIC_LABEL[shows]} of each target band, as measured"
        value_name = {
            METRIC_NET: "Band intensity (net volume)",
            METRIC_RAW: "Raw volume (IntDen)",
            METRIC_MEAN: "Mean pixel value of the box (raw volume ÷ box area)",
        }[self._metric]
        return {
            "protein": self._target_name or name,
            "protein_id": self._target_id if self._auto_fill_checked else None,
            "divided": divided,
            "divided_by": (self._reference_name or "") if divided else "",
            "groups": list(self._group_names),
            "target": target,
            "divided_by_values": reference if divided else None,
            "ratio": ratios if divided else None,
            "chart_values": chart_values,
            # The third row of each replicate as the table shows it, not rounded.
            "result": [
                [None if ratio is None or not control else ratio / control for ratio in line]
                for line in ratios
            ],
            "chart_shows_text": chart_text if frames is not None else "",
            "control_group": record.get("control_group") or "",
            "control_group_is": record.get("control_group_is") or "",
            "control_group_note": record.get("control_group_note") or "",
            "error_bars": normalization.error_label(self._figure_style_config.error_kind)
            if frames is not None else "",
            "summary": record.get("summary") or [],
            "typed_over": record.get("typed_over") or [],
            "values_from": "typed" if not self._auto_fill_checked else "images",
            "value_name": value_name,
            "chart_png": self._base64(self.chart_png()),       # for the workbook
            # The figure files of the export, also of a densitometry kept from closed blots.
            "chart_pdf": self._base64(self.chart_pdf()),
            "chart_print": self._base64(self.chart_png(CHART_TIFF_DPI / 72.0)),
            "replicates": [],
            "blots": [],
        }

    @staticmethod
    def _base64(data: bytes | None) -> str | None:
        return base64.b64encode(data).decode("ascii") if data else None

    def chart_png(self, scale: float = 2.0) -> bytes | None:
        """The chart as shown, as a PNG picture; one point becomes ``scale`` dots."""
        if self._preview_plot is None:
            return None
        size = self._preview_plot.preferred_size(for_export=True)
        if size.width() <= 0 or size.height() <= 0:
            return None
        image = QImage(
            int(math.ceil(size.width() * scale)), int(math.ceil(size.height() * scale)),
            QImage.Format.Format_RGB32,
        )
        image.fill(Qt.GlobalColor.white)
        painter = QPainter(image)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            painter.scale(scale, scale)
            self._preview_plot.paint_figure(painter, size, editing=False)
        except Exception:
            return None
        finally:
            painter.end()
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        image.save(buffer, "PNG", 85)       # lossless; packed quickly rather than tightly
        buffer.close()
        return bytes(data)

    def last_chart_records(self) -> list[dict]:
        """The numbers of every chart as the last workbook export wrote them."""
        return list(self._last_chart_records)

    def typed_over(self) -> list[dict]:
        """Cells of a table that follows the images whose value is not the measured one.

        A value typed into such a table changes the chart and the workbook
        until the next measurement writes the measured value back.  Each one
        is listed with what was measured and what was used.
        """
        return [
            {
                "replicate": rep_index + 1,
                "group": self._group_names[group],
                "row": "target" if kind == 0 else "divided by",
                "measured": measured,
                "used": used,
            }
            for rep_index, kind, group, measured, used, _text in self._typed_cells()
        ]

    def _typed_cells(self) -> list[tuple[int, int, int, float | None, float | None, str]]:
        """(replicate, 0 target / 1 divided by, group, measured, used, cell text) of typed-over cells."""
        if self._table is None or not self._auto_fill_checked:
            return []
        out = []
        for (rep_index, kind, group), measured in sorted(self._measured_cells.items()):
            if rep_index >= self._replicates or group >= self._samples:
                continue
            item = self._table.item(rep_index * self._ROWS_PER_REPLICATE + kind, 2 + group)
            used = self._parse_float_from_item(item)
            shown = None if measured is None else float(_format_value(measured))
            if used != shown:
                out.append((rep_index, kind, group, measured, used, item.text() if item else ""))
        return out

    def _retype(self, cells: list[tuple[int, int, int, float | None, float | None, str]]) -> None:
        """Put typed-over values back after the measured ones were written again."""
        if not cells or self._table is None:
            return
        self._suppress_item_changed = True
        try:
            for rep_index, kind, group, _measured, _used, text in cells:
                item = self._table.item(rep_index * self._ROWS_PER_REPLICATE + kind, 2 + group)
                if item is not None:
                    item.setText(text)
        finally:
            self._suppress_item_changed = False
        self._auto_figure_timer.stop()
        self.auto_generate_figure()

    def chart_record(
        self, frames: tuple[pd.DataFrame, pd.DataFrame] | None = None, *, name: str = "",
    ) -> dict:
        """The table and the chart as shown now, as plain data for the analysis record.

        The values the chart was made from (measured or typed), each point
        and each group with its n, mean and spread: the same numbers as the
        workbook sheet of the densitometry, so every
        number of the chart can be worked out again from the record alone.
        ``frames`` is ``_build_figure_export_frames()`` when the caller has it.
        """
        if frames is None:
            frames = self._build_figure_export_frames()
        target, reference = self._table_lines()
        shows = self.chart_shows()

        def plain(value):
            if value is None or (isinstance(value, float) and math.isnan(value)):
                return None
            if isinstance(value, (np.floating, np.integer)):
                value = value.item()
                return None if isinstance(value, float) and math.isnan(value) else value
            return value

        points: list[dict] = []
        summary: list[dict] = []
        control_mean = None
        if frames is not None:
            detail_df, summary_df = frames
            for row in detail_df.to_dict("records"):
                control_mean = plain(row.get("Control group mean (Target/Loading)"))
                points.append({
                    "group": row.get("Group"),
                    "replicate": plain(row.get("Replicate")),
                    "target": plain(row.get("Target Band Intensity")),
                    "divided_by": plain(row.get("Loading Control Intensity")),
                    "ratio": plain(row.get("Target/Loading Ratio")),
                    "relative_to_control": plain(row.get("Normalized Value")),
                })
                if shows != CHART_RELATIVE and CHART_COLUMN[shows] in row:
                    points[-1]["charted_value"] = plain(row.get(CHART_COLUMN[shows]))
            for row in summary_df.to_dict("records"):
                summary.append({
                    "group": row.get("Group"),
                    "n": plain(row.get("Valid Replicates")),
                    # None without a valid ratio (n = 0): see "note".
                    "mean": plain(row.get("Normalized Mean", row.get("Mean"))),
                    "sd": plain(row.get("Normalized SD", row.get("SD"))),
                    "sem": plain(row.get("Normalized SEM", row.get("SEM"))),
                    "ci95_half_width": plain(row.get("95% CI half-width")),
                    "note": row.get("Note") or None,
                })
        following = self._auto_fill_checked
        return {
            "protein": self._target_name or name,
            "divided_by": (self._reference_name or None) if self._divided else None,
            "divided": bool(self._divided),
            # What the bars, and the summary below, are: "relative" (to the
            # control group), or "net", "raw" or "mean": that value of each box
            # as measured (points[]["charted_value"] when the table, whose
            # values "target" holds, shows another one: "table_values").
            "chart_shows": shows,
            "table_values": self._metric,
            "values_from": (
                "the images (the table follows the boxes)" if following
                else "typed by hand (the table does not follow the images)"
            ),
            # Only for a table that follows the images: the cells whose value
            # was typed over the measured one.
            "typed_over": self.typed_over(),
            "groups": list(self._group_names),
            # As used for the chart: per replicate, one value per group.
            "target": target,
            "divided_by_values": reference,
            "control_group": self.baseline_group_name() if frames is not None else None,
            "control_group_is": self.control_group_source() if frames is not None else None,
            "control_group_note": (self.control_group_note() or None) if frames is not None else None,
            "control_group_mean_ratio": control_mean,
            "points": points,
            "summary": summary,
        }

    def densitometries_to_export(self) -> list[dict]:
        """Every densitometry of an export, with the name of its sheet and figure files.

        The window adds to those of the table where each value comes from,
        the blots, and the densitometries kept from closed blots
        (``set_densitometry_provider``).
        """
        sections = self.export_densitometries()
        if self._densitometry_provider is not None:
            sections = self._densitometry_provider(sections)
        return densitometry_workbook.name_sheets(sections)

    def export_table_xlsx(self, path: Path, sections: list[dict] | None = None) -> None:
        """The densitometry workbook: one sheet per densitometry, then every box and the method."""
        if sections is None:
            sections = self.densitometries_to_export()
        # Every measured box and how it was measured, so each number in
        # the table can be traced back to its image.
        extra = self._export_sheets_provider() if self._export_sheets_provider else {}
        densitometry_workbook.write_workbook(Path(path), sections, extra)

    def set_export_sheets_provider(self, provider) -> None:
        """``provider()`` → ``{sheet name: DataFrame}`` added to the exported workbook."""
        self._export_sheets_provider = provider

    def set_densitometry_provider(self, provider) -> None:
        """``provider(densitometries)`` → the densitometries to write, completed and added to."""
        self._densitometry_provider = provider

    def baseline_group_name(self) -> str:
        """The group every ratio is expressed relative to ("" before a chart exists)."""
        index = self._negative_control_group_index
        if index is None or not 0 <= index < len(self._group_names):
            return ""
        return self._group_names[index]

    def control_group_chosen(self) -> bool:
        """True when the user chose the control group in use."""
        return (
            self._control_choice is not None
            and self._control_choice == self._negative_control_group_index
        )

    def control_group_source(self) -> str:
        """How the control group in use was arrived at, for the exports."""
        if self._negative_control_group_index is None:
            return ""
        if self.control_group_chosen():
            return CONTROL_CHOSEN
        return CONTROL_AUTOMATIC

    def control_group_note(self, language: str = LANG_EN) -> str:
        """Why the control group is not the expected one ("" when it is).

        Nobody chose and the first group has no valid ratio, or the chosen
        group has none: the first group that has one is used, and said (under
        the chart in ``language``, in English in the exports).
        """
        used = self._negative_control_group_index
        if used is None or not 0 <= used < len(self._group_names):
            return ""
        choice = self._control_choice
        if choice is not None and choice != used and 0 <= choice < len(self._group_names):
            return tr(
                "No valid ratio in the chosen control group ({chosen}): {name}, the first "
                "group that has one, is used instead.",
                language,
                chosen=self._display_group_name(self._group_names[choice]),
                name=self._display_group_name(self._group_names[used]),
            )
        if choice is None and used > 0:
            return tr(
                "No valid ratio in {skipped}: {name}, the first group that has one, is the "
                "control group.",
                language,
                skipped=join_group_names(
                    [self._display_group_name(name) for name in self._group_names[:used]]
                ),
                name=self._display_group_name(self._group_names[used]),
            )
        return ""

    def start_fresh(self) -> None:
        """The table of a new experiment: nothing of the one before is kept.

        Group names, the control group, values typed by hand, the value
        choice and the chart style all go back to how a new window has them,
        so that what one blot or experiment left behind cannot change the
        numbers or the labels of the next.
        """
        self._samples, self._replicates = self._first_size
        self.restore_state({"follow_images": True, "metric": METRIC_NET})

    def has_data(self) -> bool:
        return self._table is not None and self._table_has_data()

    def has_generated_figure(self) -> bool:
        return self._preview_plot is not None

    def chart_pdf(self) -> bytes | None:
        """The chart as a vector PDF whose page is exactly the figure.

        One figure unit becomes one point, so text and lines stay editable and
        sharp in Illustrator or when placed in a manuscript.
        """
        if self._preview_plot is None:
            return None
        size = self._preview_plot.preferred_size(for_export=True)
        if size.width() <= 0 or size.height() <= 0:
            return None
        resolution = 300
        data = QByteArray()
        buffer = QBuffer(data)
        buffer.open(QIODevice.OpenModeFlag.WriteOnly)
        writer = QPdfWriter(buffer)
        writer.setResolution(resolution)
        writer.setPageSize(
            QPageSize(
                QSizeF(float(size.width()), float(size.height())),
                QPageSize.Unit.Point,
                "WB figure",
                QPageSize.SizeMatchPolicy.ExactMatch,
            )
        )
        writer.setPageMargins(QMarginsF(0, 0, 0, 0), QPageLayout.Unit.Point)
        painter = QPainter()
        try:
            if not painter.begin(writer):
                return None
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
            factor = resolution / 72.0
            painter.scale(factor, factor)
            painter.fillRect(QRectF(0, 0, size.width(), size.height()), Qt.GlobalColor.white)
            self._preview_plot.paint_figure(painter, size, editing=False)
        except Exception:
            return None
        finally:
            if painter.isActive():
                painter.end()
            buffer.close()
        return bytes(data)

    def _on_reset_table_clicked(self) -> None:
        """Empty the table (after asking, since it cannot be undone)."""
        if self._table_has_data():
            answer = MessageBox.question(
                self,
                tr("Clear table", self._language),
                tr("Clear every value in the data table?", self._language),
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._reset_to_column_table(self._samples, self._replicates)

    def _reset_to_column_table(self, samples: int, replicates: int) -> None:
        if self._header_editor is not None:
            self._header_editor.deleteLater()
            self._header_editor = None
            self._editing_group_index = None
        self._refresh_figure_control_dialog()

        self._samples = int(samples)
        self._replicates = int(replicates)
        self._table = None
        self._group_names = [f"Group {_index_to_group_label(i)}" for i in range(self._samples)]
        self._negative_control_group_index = None
        self._control_choice = None
        self._measured_cells = {}
        self._negative_control_selection_mode = False
        self._negative_btn = None
        self._divide_combo = None
        self._divide_label = None
        self._divide_note = None
        self._header_view = None
        self._table_zoom_factor = 1.0
        self._figure_zoom_factor = 1.0
        self._preview_plot = None
        self._preview_plot_base_size = None
        self._preview_scroll_area = None
        self._figure_style_config = FigureStyleConfig()
        self._auto_y_title = DEFAULT_Y_TITLE
        self._error_combo = None
        self._points_check = None
        self._figure_style_history.clear()
        self._figure_style_last_snapshot = _clone_style_config(self._figure_style_config)
        self._figure_style_before_dialog = None

        self._show_chart_placeholder()

        self._build_ui()
        self.set_language(self._language)
        self.panelFocusRequested.emit("table")

    def _on_select_negative_control_clicked(self) -> None:
        self._negative_control_selection_mode = True
        if self._negative_btn is not None:
            self._negative_btn.setText("Click a group header…")

    def _on_group_header_clicked(self, group_index: int) -> None:
        self.panelFocusRequested.emit("table")
        if self._header_editor is not None:
            self._commit_header_edit()
        if not self._negative_control_selection_mode:
            self._begin_inline_header_edit(group_index)
        else:
            if group_index < 0 or group_index >= self._samples:
                return
            # The user's choice: kept until another group is chosen.
            self._control_choice = group_index
            self._negative_control_group_index = group_index
            self._negative_control_selection_mode = False
            if self._negative_btn is not None:
                self._negative_btn.setText("Choose control group")
            self._refresh_header_visuals()
            self._refresh_row_and_column_highlights()
            self.auto_generate_figure()

    def _on_group_rename_requested(self, group_index: int) -> None:
        self._begin_inline_header_edit(group_index)

    def _begin_inline_header_edit(self, group_index: int) -> None:
        if self._header_view is None:
            return
        if group_index < 0 or group_index >= self._samples:
            return
        if self._header_editor is not None:
            self._commit_header_edit()
        section = group_index + 2
        x = self._header_view.sectionViewportPosition(section)
        width = self._header_view.sectionSize(section)
        if width <= 6:
            return
        editor = QLineEdit(self._header_view.viewport())
        editor.setText(self._group_names[group_index])
        editor.selectAll()
        editor.setFrame(False)
        editor.setStyleSheet(
            "QLineEdit {"
            "background: #FFFFFF;"
            "border: 1px solid #B7C7D2;"
            "border-radius: 3px;"
            "padding: 1px 4px;"
            "font-size: 11px;"
            "color: #2E3B45;"
            "}"
        )
        editor.setGeometry(x + 2, 2, max(20, width - 4), max(16, self._header_view.height() - 4))
        editor.returnPressed.connect(self._commit_header_edit)
        editor.editingFinished.connect(self._commit_header_edit)
        editor.show()
        editor.setFocus()
        self._header_editor = editor
        self._editing_group_index = group_index

    def _commit_header_edit(self) -> None:
        editor = self._header_editor
        group_index = self._editing_group_index
        if editor is None:
            return
        self._header_editor = None
        self._editing_group_index = None
        updated = editor.text().strip()
        editor.deleteLater()
        if group_index is not None:
            self._rename_group(group_index, updated)

    def _refresh_header_visuals(self) -> None:
        if self._table is None:
            return
        for group_index in range(self._samples):
            col = 2 + group_index
            item = self._table.horizontalHeaderItem(col)
            if item is None:
                item = QTableWidgetItem("")
                self._table.setHorizontalHeaderItem(col, item)
            item.setText(self._display_group_name(self._group_names[group_index]))
            if group_index == self._negative_control_group_index:
                item.setData(Qt.ItemDataRole.BackgroundRole, theming.color(QColor(250, 222, 230)))
                item.setData(Qt.ItemDataRole.ForegroundRole, theming.color("#743448"))
            else:
                item.setData(Qt.ItemDataRole.BackgroundRole, None)
                item.setData(Qt.ItemDataRole.ForegroundRole, None)

    def _on_table_cell_clicked(self, _row: int, _column: int) -> None:
        self.panelFocusRequested.emit("table")

    def _clear_single_data_cell(self, row: int, col: int) -> bool:
        if self._table is None:
            return False
        if row < 0 or row >= self._table.rowCount():
            return False
        if col < 2 or col >= self._table.columnCount():
            return False
        item = self._table.item(row, col)
        if item is None:
            item = QTableWidgetItem("")
            item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            self._table.setItem(row, col, item)
        item.setText("")
        return True

    def _clear_row_data_cells(self, row: int) -> bool:
        if self._table is None:
            return False
        if row < 0 or row >= self._table.rowCount():
            return False
        for col in range(2, self._table.columnCount()):
            self._clear_single_data_cell(row, col)
        return True

    def _on_delete_requested(self) -> None:
        if self._table is None:
            return
        selected = self._table.selectedIndexes()
        if not selected:
            return

        # Case A: exactly one data cell selected -> clear only that cell.
        if len(selected) == 1:
            idx = selected[0]
            row = idx.row()
            col = idx.column()
            if self._clear_single_data_cell(row, col):
                return
            # Single selected label cell means row-target delete.
            if col in (0, 1):
                self._clear_row_data_cells(row)
            return

        # Case B: one selected row target/range -> clear whole row data cells.
        rows = {idx.row() for idx in selected}
        if len(rows) == 1:
            row = next(iter(rows))
            self._clear_row_data_cells(row)

    def _retint_table_for_theme(self) -> None:
        if self._table is not None:
            theming.retint_items(self._table)

    def _set_cell_background(self, row: int, col: int, color: QColor | None) -> None:
        if self._table is None:
            return
        item = self._table.item(row, col)
        if item is None:
            return
        item.setData(Qt.ItemDataRole.BackgroundRole, color if color is not None else None)

    def _refresh_row_and_column_highlights(self) -> None:
        """Tint the column of the control group."""
        if self._table is None:
            return
        col_color = theming.color(QColor(253, 236, 240))
        neg_col = None if self._negative_control_group_index is None else 2 + self._negative_control_group_index
        for row in range(self._table.rowCount()):
            for col in range(1, self._table.columnCount()):
                self._set_cell_background(row, col, col_color if col == neg_col else None)

    @staticmethod
    def _parse_float_from_item(item: QTableWidgetItem | None) -> float | None:
        if item is None:
            return None
        text = item.text().replace(BLANK_MARK, "").strip()
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None

    def _table_lines(self) -> tuple[list[list[float | None]], list[list[float | None]]]:
        """The typed or measured values: per replicate, the target and the reference line."""
        target: list[list[float | None]] = []
        reference: list[list[float | None]] = []
        if self._table is None:
            return target, reference
        for rep_index in range(self._replicates):
            row = rep_index * self._ROWS_PER_REPLICATE
            target.append([
                self._parse_float_from_item(self._table.item(row, 2 + group))
                for group in range(self._samples)
            ])
            reference.append([
                self._parse_float_from_item(self._table.item(row + 1, 2 + group))
                for group in range(self._samples)
            ])
        return target, reference

    def _collect_blank_marks(self) -> list[str]:
        """Per group: "all" when every target value is marked not above blank, "some", or ""."""
        out: list[str] = []
        if self._table is None:
            return out
        if self.chart_shows() == METRIC_NET and self._metric != METRIC_NET:
            # Net volumes on the chart only: the table holds another value,
            # and no dagger.
            if not self.blank_mark_shown():
                return [""] * self._samples
            for group in range(self._samples):
                marked = [
                    bool(line) and group < len(line) and bool(line[group])
                    for rep_index, line in enumerate(self._net_below_blank[: self._replicates])
                    if self._box_value(METRIC_NET, rep_index, group) is not None
                ]
                out.append("all" if marked and all(marked) else "some" if any(marked) else "")
            return out
        for group in range(self._samples):
            texts = [
                item.text() for rep_index in range(self._replicates)
                if (item := self._table.item(rep_index * self._ROWS_PER_REPLICATE, 2 + group)) is not None
                and item.text().strip()
            ]
            marked = [BLANK_MARK in text for text in texts]
            out.append("all" if marked and all(marked) else "some" if any(marked) else "")
        return out

    def _collect_target_loading_ratios(self) -> list[list[float]]:
        """Per group, target ÷ reference of every replicate that has both values."""
        if self._table is None:
            return []
        target, reference = self._table_lines()
        ratios = normalization.group_ratios(target, reference, divided=self._divided)
        return ratios + [[] for _ in range(self._samples - len(ratios))]

    def _populate_normalized_result_rows(self, baseline_mean: float) -> None:
        """Write each replicate's (target ÷ reference) ÷ baseline value into the table."""
        if self._table is None:
            return
        target, reference = self._table_lines()
        for rep_index in range(self._replicates):
            normalized_row = rep_index * self._ROWS_PER_REPLICATE + 2
            for group_index in range(self._samples):
                col = 2 + group_index
                result_item = self._table.item(normalized_row, col)
                if result_item is None:
                    result_item = QTableWidgetItem("")
                    result_item.setFlags(result_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    result_item.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                    self._table.setItem(normalized_row, col, result_item)
                value = normalization.ratio(
                    target[rep_index][group_index], reference[rep_index][group_index],
                    divided=self._divided,
                )
                result_item.setText(
                    "" if value is None or not baseline_mean else f"{value / baseline_mean:.6g}"
                )

    def _build_figure_export_frames(self) -> tuple[pd.DataFrame, pd.DataFrame] | None:
        if self._table is None or self._negative_control_group_index is None:
            return None

        detail_rows: list[dict[str, float | int | str | None]] = []
        ratios_by_group: list[list[float]] = [[] for _ in range(self._samples)]
        target, reference = self._table_lines()
        shows = self.chart_shows()
        # The bars show another value of the boxes than the table does.
        other_value = shows not in (self._metric, CHART_RELATIVE)

        for group_index in range(self._samples):
            group_name = self._group_names[group_index]
            for rep_index in range(self._replicates):
                target_val = target[rep_index][group_index]
                loading_val = reference[rep_index][group_index]
                ratio = normalization.ratio(target_val, loading_val, divided=self._divided)
                if ratio is None:
                    continue
                ratios_by_group[group_index].append(ratio)
                row: dict[str, float | int | str | None] = {}
                if self._target_name:
                    row["Protein"] = self._target_name
                    row["Divided by"] = self._reference_name if self._divided else "Nothing"
                elif not self._divided:
                    # Not named, and not divided: the sheet says so all the same.
                    row["Divided by"] = "Nothing"
                row.update({
                    "Group": group_name,
                    "Replicate": rep_index + 1,
                    "Target Band Intensity": target_val,
                    "Loading Control Intensity": loading_val if self._divided else None,
                    "Target/Loading Ratio": ratio,
                })
                if other_value:
                    row[CHART_COLUMN[shows]] = self._box_value(shows, rep_index, group_index)
                detail_rows.append(row)

        if not detail_rows:
            return None

        control_group_name = self._group_names[self._negative_control_group_index]
        control_ratios = ratios_by_group[self._negative_control_group_index]
        if not control_ratios:
            return None

        baseline_mean = float(np.mean(control_ratios))
        relative = shows == CHART_RELATIVE
        if baseline_mean == 0 and relative:
            return None
        shown_by_group = self._collect_box_values(shows) if other_value else ratios_by_group
        shown_as = "" if relative else (
            f"{CHART_COLUMN[METRIC_MEAN]} (raw volume ÷ area), as measured"
            if shows == METRIC_MEAN else f"{METRIC_LABEL[shows]}, as measured"
        )

        detail_df = pd.DataFrame(detail_rows)
        detail_df["Control group"] = control_group_name
        detail_df["Control group is"] = self.control_group_source()
        detail_df["Control group mean (Target/Loading)"] = baseline_mean
        detail_df["Normalized Value"] = (
            detail_df["Target/Loading Ratio"] / baseline_mean if baseline_mean else None
        )

        shown = normalization.error_label(self._figure_style_config.error_kind)
        summary_rows: list[dict[str, float | int | str | None]] = []
        for group_index, group_name in enumerate(self._group_names):
            if not relative:
                # The bars are measured values: so is the summary.
                stats = normalization.summary(shown_by_group[group_index])
                row = {"Protein": self._target_name} if self._target_name else {}
                row.update({
                    "Group": group_name,
                    "Shown on the chart": shown_as,
                    "Mean": stats["mean"],
                    "SD": stats["sd"],
                    "SEM": stats["sem"],
                    "95% CI half-width": stats["ci95"],
                    "Valid Replicates": int(stats["n"] or 0),
                    "Error bars on the chart": shown,
                    "Note": "" if stats["n"] else NO_VALUE_NOTE,
                })
                summary_rows.append(row)
                continue
            values = [value / baseline_mean for value in ratios_by_group[group_index]]
            stats = normalization.summary(values)
            row = {"Protein": self._target_name} if self._target_name else {}
            row.update({
                "Group": group_name,
                # Empty without a valid ratio (n = 0): there is no mean, and 0
                # would be read as "no signal".
                "Normalized Mean": stats["mean"],
                # Empty with one replicate: a spread cannot be calculated from one value.
                "Normalized SD": stats["sd"],
                "Normalized SEM": stats["sem"],
                "95% CI half-width": stats["ci95"],
                "Valid Replicates": int(stats["n"] or 0),
                "Error bars on the chart": shown,
                "Control group": control_group_name,
                "Control group is": self.control_group_source(),
                "Control group mean (Target/Loading)": baseline_mean,
                "Note": "" if stats["n"] else NO_VALID_RATIO_NOTE,
            })
            summary_rows.append(row)

        summary_df = pd.DataFrame(summary_rows)
        return detail_df, summary_df

    # ── Saved with an experiment ──────────────────────────────────────────────

    def state(self) -> dict:
        """The table and the chart as plain data, for an experiment file.

        Measured values are not part of it while the table follows the
        images (they are measured again from the boxes); values typed by hand
        are.
        """
        cfg = self._figure_style_config
        titles = {key: dict(kept) for key, kept in self._titles_by_protein.items()}
        if self._protein_id is not None:
            titles[self._protein_id] = {
                "title": cfg.title, "x_title": cfg.x_title, "y_title": cfg.y_title,
                "auto_y": self._auto_y_title,
            }
        values: list[list] = []
        if self._table is not None and not self._auto_fill_checked:
            for rep_index in range(self._replicates):
                for kind in (0, 1):
                    row = rep_index * self._ROWS_PER_REPLICATE + kind
                    for group in range(self._samples):
                        item = self._table.item(row, 2 + group)
                        text = item.text().strip() if item is not None else ""
                        if text:
                            values.append([rep_index, kind, group, text])
        return {
            "groups": self._samples,
            "replicates": self._replicates,
            "group_names": list(self._group_names),
            # The group the user chose, else the one in use; "baseline_chosen"
            # tells the two apart, so that a control group nobody chose is
            # worked out again from the data when the file is opened.
            "baseline": (
                self._control_choice if self._control_choice is not None
                else self._negative_control_group_index
            ),
            "baseline_chosen": self._control_choice is not None,
            "follow_images": self._auto_fill_checked,
            "metric": self._metric,
            "undivided_chart": self._undivided_chart or METRIC_NET,
            "axis_scale": self._axis_scale,
            "axis_ranges": {key: list(kept) for key, kept in sorted(self._axis_ranges.items())},
            "style": style_config_to_dict(cfg),
            "auto_y_title": self._auto_y_title,
            "protein": self._protein_id,
            "titles_by_protein": titles,
            "values": values,
        }

    def restore_state(self, state: dict) -> None:
        """Take back what ``state`` gave.  The caller fills in measured values next."""
        if self._table is None or not isinstance(state, dict):
            return
        self._auto_fill_checked = bool(state.get("follow_images", True))
        # What a target is divided by comes with the measured rows
        # (set_measured_rows), never from the table shown before: a table
        # typed by hand is divided by the row typed under the target.
        self._target_id = None
        self._reference_id = None
        self._reference_choices = []
        self._unnormalized = False
        self._divided = True
        if state.get("metric") in METRICS:
            self._metric = state["metric"]
        choice = state.get("undivided_chart")
        if choice in CHART_KINDS:
            self._undivided_chart = choice
        elif "undivided_chart" in state:
            # Saved by a build of Dec 25 2026 without a choice: its bars went
            # with the value of the table, and stay so.
            self._undivided_chart = self._metric
        else:
            # A table saved before this choice existed showed a target that is
            # not divided relative to the control group, and stays so.
            self._undivided_chart = CHART_RELATIVE if "groups" in state else None
        scale = state.get("axis_scale")
        self._axis_scale = scale if scale in CHART_KINDS else CHART_RELATIVE
        ranges = state.get("axis_ranges")
        self._axis_ranges = {
            key: _axis_range(kept)
            for key, kept in (ranges.items() if isinstance(ranges, dict) else ())
            if key in CHART_KINDS
        }
        self._box_values = {}
        self._net_below_blank = []
        self._dark_bands = False
        # The size the table had, whatever it was: cutting it to the size of
        # the fields would drop the values beyond it without a word.  (A size
        # no table of this app can have is not believed.)
        samples = _table_side(state.get("groups"), self._samples)
        replicates = _table_side(state.get("replicates"), self._replicates)
        # Builds the table again at this size, with the choosers showing the
        # values set above.
        self._reset_to_column_table(samples, replicates)
        for index, name in enumerate(list(state.get("group_names") or [])[: self._samples]):
            if str(name).strip():
                self._group_names[index] = str(name).strip()
        baseline = state.get("baseline")
        if isinstance(baseline, int) and not isinstance(baseline, bool) and 0 <= baseline < self._samples:
            self._negative_control_group_index = baseline
            # A file saved before "baseline_chosen" existed keeps its control
            # group, as it did then.
            if state.get("baseline_chosen", True):
                self._control_choice = baseline
        _copy_style_config_into(
            self._figure_style_config, style_config_from_dict(state.get("style"))
        )
        self._auto_y_title = str(state.get("auto_y_title") or DEFAULT_Y_TITLE)
        self._titles_by_protein = {
            str(key): {
                "title": str(kept.get("title", "")), "x_title": str(kept.get("x_title", "")),
                "y_title": str(kept.get("y_title", DEFAULT_Y_TITLE)),
                "auto_y": str(kept.get("auto_y", DEFAULT_Y_TITLE)),
            }
            for key, kept in (state.get("titles_by_protein") or {}).items()
            if isinstance(kept, dict)
        }
        # The protein to show; it stays when the caller offers it again.
        self._protein_id = state.get("protein") or None
        self._figure_style_history.clear()
        self._figure_style_last_snapshot = _clone_style_config(self._figure_style_config)
        self._suppress_item_changed = True
        try:
            for entry in state.get("values") or []:
                try:
                    rep_index, kind, group, text = entry
                    row = int(rep_index) * self._ROWS_PER_REPLICATE + int(kind)
                    item = self._table.item(row, 2 + int(group))
                except (TypeError, ValueError):
                    continue
                if item is not None and int(kind) in (0, 1):
                    item.setText(str(text))
        finally:
            self._suppress_item_changed = False
        self._refresh_table_language()
        self._refresh_header_visuals()
        self._refresh_row_and_column_highlights()
        self._sync_error_combo()
        if not self.auto_generate_figure():
            self._clear_chart()
        self.groupNamesChanged.emit()

    # ── Filled from the images ────────────────────────────────────────────────

    def auto_fill_enabled(self) -> bool:
        return self._auto_fill_checked

    def _on_auto_fill_toggled(self, checked: bool) -> None:
        self._auto_fill_checked = bool(checked)
        self._sync_fill_controls()
        if checked:
            # Ask for the measured values again.
            self.metricChanged.emit(self._metric)
            return
        # Typed by hand, a target is divided by the values typed under it, as
        # it always was: only "Divide by: Nothing" leaves them out.
        # It is shown relative to the control group, too.
        self._divided = not self._unnormalized
        self._apply_auto_y_title()
        self._refresh_table_language()
        if not self.auto_generate_figure():
            self._clear_chart()

    def _sync_fill_controls(self) -> None:
        """A table that follows the images sizes itself and is not cleared by hand."""
        following = self._auto_fill_checked
        for spin in (self._samples_spin, self._replicates_spin):
            if spin is not None:
                spin.setEnabled(not following)
        if self._reset_btn is not None:
            self._reset_btn.setVisible(not following)
        self._sync_divide_by()

    def value_metric(self) -> str:
        return self._metric

    def _on_metric_combo_changed(self, _index: int) -> None:
        if self._metric_combo is None:
            return
        metric = self._metric_combo.currentData() or METRIC_NET
        if metric != self._metric:
            self._metric = metric
            self.metricChanged.emit(metric)

    def group_names(self) -> list[str]:
        """Lane / group names as typed in the table header (left to right)."""
        return list(self._group_names)

    def set_measured_rows(self, measured: dict, names: dict | None = None) -> None:
        """Show the measured band rows: one column per lane, one block per replicate.

        ``measured`` is ``QuantSession.table()`` with ``box_values()`` and
        ``names`` its ``describe()``: the protein, what it is divided by, and whether it is
        divided at all.  The table takes the size of the data, every data
        cell is rewritten, and the chart is redrawn.
        """
        if self._table is None:
            return
        names = names or {}
        self._target_name = str(names.get("name") or "")
        self._reference_name = str(names.get("reference_name") or "")
        self._target_id = str(names["id"]) if names.get("id") else None
        self._reference_id = str(names["reference"]) if names.get("reference") else None
        self._reference_choices = [
            (str(key), str(role), str(name)) for key, role, name in names.get("choices") or []
        ]
        self._unnormalized = bool(names.get("unnormalized", False))
        # A target with nothing to divide it by (no loading control was
        # measured) is shown as it was measured, like one set to
        # "Divide by: Nothing".
        self._divided = bool(names.get("divided", not self._unnormalized))
        self._apply_auto_y_title()
        lanes = int(measured.get("lanes") or 0)
        replicates = int(measured.get("replicates") or 0)
        if lanes and replicates:
            # Every measured row and lane: the mean of a group is taken over
            # all its replicates, also when there are more than the size
            # fields offer for a table typed by hand.
            self.resize_table(lanes, replicates, redraw=False)
        self._measured_cells = {}
        self._box_values = {
            metric: [list(line) if line else None for line in lines or []]
            for metric, lines in (measured.get("box_values") or {}).items() if metric in METRICS
        }
        self._net_below_blank = [
            list(line or ()) for line in measured.get("net_below_blank") or []
        ]
        self._dark_bands = bool(measured.get("dark_bands"))
        self._suppress_item_changed = True
        try:
            for rep_index in range(self._replicates):
                for kind, key in ((0, "target"), (1, "loading")):
                    lines = measured.get(key) or []
                    line = lines[rep_index] if rep_index < len(lines) else None
                    row = rep_index * self._ROWS_PER_REPLICATE + kind
                    for group in range(self._samples):
                        value = line[group] if line is not None and group < len(line) else None
                        self._measured_cells[(rep_index, kind, group)] = (
                            None if value is None else float(value)
                        )
                        item = self._table.item(row, 2 + group)
                        if item is not None:
                            item.setText("" if value is None else _format_value(value))
        finally:
            self._suppress_item_changed = False
        self._below_blank = [list(line or ()) for line in (measured.get("below_blank") or [])]
        self._write_blank_marks()
        self._refresh_table_language()
        self._sync_divide_by()
        if not self.auto_generate_figure():
            self._clear_chart()

    def _show_chart_placeholder(self) -> None:
        if self._figure_preview_host is None:
            return
        placeholder = QLabel(tr(self._chart_placeholder_text(), self._language))
        placeholder.setObjectName("chartPlaceholder")
        placeholder.setWordWrap(True)
        placeholder.setStyleSheet(
            f"color: {COLOR_TEXT_MUTED}; font-size: 12px; padding: 10px; background: transparent;"
        )
        placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._replace_host_widget(self._figure_preview_host, placeholder)

    def _chart_placeholder_text(self) -> str:
        """Why there is no chart, and what brings one."""
        if any(self._collect_target_loading_ratios()):
            return CHART_NEEDS_A_CONTROL_ABOVE_ZERO
        if not self._auto_fill_checked:
            return CHART_NEEDS_TYPED_PAIR
        measured = self._table is not None and any(
            not self._row_is_empty(row)
            for row in range(0, self._table.rowCount(), self._ROWS_PER_REPLICATE)
        )
        # A target that is divided, without one lane that has both values.
        return CHART_NEEDS_A_PARTNER if measured else CHART_NEEDS_A_TARGET

    def _clear_chart(self) -> None:
        """Nothing is left to draw: empty the ratio rows and the chart."""
        if self._table is not None:
            self._suppress_item_changed = True
            try:
                for row in range(2, self._table.rowCount(), self._ROWS_PER_REPLICATE):
                    for col in range(2, self._table.columnCount()):
                        item = self._table.item(row, col)
                        if item is not None:
                            item.setText("")
            finally:
                self._suppress_item_changed = False
        if self._preview_plot is not None:
            self._preview_plot = None
            self._preview_plot_base_size = None
            self._preview_scroll_area = None
            self._refresh_figure_control_dialog()
        # Shown again each time: what the placeholder says goes by the rows
        # that are measured now.
        self._show_chart_placeholder()

    def table_dimensions(self) -> tuple[int, int]:
        return self._samples, self._replicates

    def _data_rows(self) -> list[int]:
        if self._table is None:
            return []
        return [
            row
            for row in range(self._table.rowCount())
            if row % self._ROWS_PER_REPLICATE != 2
        ]

    def _row_is_empty(self, row: int) -> bool:
        if self._table is None:
            return True
        for col in range(2, self._table.columnCount()):
            item = self._table.item(row, col)
            if item is not None and item.text().strip():
                return False
        return True

    def _table_has_data(self) -> bool:
        return any(not self._row_is_empty(row) for row in self._data_rows())

    def resize_table(self, samples: int, replicates: int, *, redraw: bool = True) -> None:
        """Change the table size in place, keeping every value that still fits."""
        samples = max(1, int(samples))
        replicates = max(1, int(replicates))
        if self._table is None or (samples == self._samples and replicates == self._replicates):
            return
        kept: dict[tuple[int, int, int], str] = {}
        for rep_index in range(self._replicates):
            for kind in (0, 1):
                row = rep_index * self._ROWS_PER_REPLICATE + kind
                for group in range(self._samples):
                    item = self._table.item(row, 2 + group)
                    text = item.text().strip() if item is not None else ""
                    if text:
                        kept[(rep_index, kind, group)] = text
        names = list(self._group_names)
        negative = self._negative_control_group_index
        choice = self._control_choice
        style = _clone_style_config(self._figure_style_config)
        auto_y_title = self._auto_y_title

        self._reset_to_column_table(samples, replicates)
        _copy_style_config_into(self._figure_style_config, style)
        self._auto_y_title = auto_y_title
        self._figure_style_last_snapshot = _clone_style_config(self._figure_style_config)

        for index, name in enumerate(names[: self._samples]):
            self._group_names[index] = name
        if negative is not None and negative < self._samples:
            self._negative_control_group_index = negative
        if choice is not None and choice < self._samples:
            self._control_choice = choice
        self._suppress_item_changed = True
        try:
            for (rep_index, kind, group), text in kept.items():
                if rep_index >= self._replicates or group >= self._samples:
                    continue
                row = rep_index * self._ROWS_PER_REPLICATE + kind
                item = self._table.item(row, 2 + group)
                if item is not None:
                    item.setText(text)
        finally:
            self._suppress_item_changed = False
        self._refresh_table_language()
        self._refresh_header_visuals()
        self._refresh_row_and_column_highlights()
        if redraw:
            self.auto_generate_figure()

    def _on_size_spin_changed(self, _value: int) -> None:
        if self._samples_spin is None or self._replicates_spin is None:
            return
        samples = self._samples_spin.value()
        replicates = self._replicates_spin.value()
        # Rebuilding destroys the spin box that is emitting; do it afterwards.
        QTimer.singleShot(0, lambda: self.resize_table(samples, replicates))

    def _on_table_item_changed(self, item: QTableWidgetItem) -> None:
        if self._suppress_item_changed:
            return
        if item.column() < 2 or item.row() % self._ROWS_PER_REPLICATE == 2:
            return
        self._auto_figure_timer.start()

    def auto_generate_figure(self) -> bool:
        """Redraw the chart from the table.  False when there is nothing to plot."""
        if self._table is None or self._figure_preview_host is None:
            return False
        ratios_by_group = self._collect_target_loading_ratios()
        if not any(ratios_by_group):
            return False
        # The group the user chose; without a choice, or while that group has
        # no valid ratio, the first group that has one.  This is worked out
        # from the values each time, so a group that stood in for an empty
        # first group on one blot is not carried over to the next, and a
        # choice of the user comes back as soon as its group has a ratio again.
        baseline = self._control_choice
        if baseline is None or baseline >= len(ratios_by_group) or not ratios_by_group[baseline]:
            baseline = next(index for index, values in enumerate(ratios_by_group) if values)
        if baseline != self._negative_control_group_index:
            self._negative_control_group_index = baseline
            self._refresh_header_visuals()
            self._refresh_row_and_column_highlights()
        baseline_mean = float(np.mean(ratios_by_group[baseline]))
        shows = self.chart_shows()
        if baseline_mean == 0 and shows == CHART_RELATIVE:
            return False
        self._apply_auto_y_title()
        self._axis_range_for_scale()

        self._suppress_item_changed = True
        try:
            self._populate_normalized_result_rows(baseline_mean)
        finally:
            self._suppress_item_changed = False

        # Another value of the boxes than the table shows, the values of the
        # table as they are, or these relative to the control group.
        if shows not in (self._metric, CHART_RELATIVE):
            shown_by_group = self._collect_box_values(shows)
        else:
            scale = baseline_mean if shows == CHART_RELATIVE else 1.0
            shown_by_group = [
                [float(value / scale) for value in values] for values in ratios_by_group
            ]
        means: list[float | None] = []
        errors: list[float] = []
        for values in shown_by_group:
            if not values:
                # No replicate of this group has a valid ratio: there is no
                # mean, and 0 would be read as "no signal".
                means.append(None)
                errors.append(0.0)
                continue
            means.append(float(np.mean(np.array(values, dtype=np.float64))))
            errors.append(
                normalization.error_bar(values, self._figure_style_config.error_kind) or 0.0
            )

        self._blank_marks = self._collect_blank_marks()
        preview = self._build_figure_preview_widget(
            grouped_values=shown_by_group,
            means=means,
            errors=errors,
            baseline_mean=baseline_mean,
        )
        self._replace_host_widget(self._figure_preview_host, preview)
        translate_widget_tree(preview, self._language, combo_items=False)
        # Geometry is only reliable after the new preview has entered the
        # layout, so fit on the next event-loop turn.
        QTimer.singleShot(0, self.fit_figure_preview)
        return True
