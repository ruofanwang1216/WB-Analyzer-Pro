"""Band box settings for the Quantify workspace: lane count and re-detection."""
from __future__ import annotations

from PySide6.QtCore import QEvent, QSize, Signal, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QGroupBox,
    QSpinBox, QAbstractSpinBox, QPushButton,
    QHBoxLayout, QLabel, QSizePolicy,
    QToolButton, QCheckBox, QToolTip,
)
from config.settings import (
    COLOR_ACCENT,
    COLOR_ACCENT_DARK,
    COLOR_ACCENT_LIGHT,
    COLOR_ACCENT_TEXT,
    COLOR_BORDER,
    COLOR_BORDER_LIGHT,
    COLOR_SIDEBAR,
    COLOR_SURFACE,
    COLOR_TEXT,
    COLOR_TEXT_HINT,
    COLOR_TEXT_MUTED,
)
from gui.image_canvas import BACKGROUND_STRIP_HEX, BAND_BOX_HEX
from utils.i18n import LANG_EN, tr


_HELP_TEXT = (
    "Select an image and click Detect Band: a box appears on every band and is measured.\n"
    "The numbers update as you change the boxes.\n"
    "Wrong number of boxes: change Lanes. Wrong place: drag a box round the bands yourself.\n"
    "Drag a box to move it, drag an edge to resize the whole row, arrow keys nudge, Delete removes.\n"
    "Scroll, or hold Space + drag, to move the picture. Pinch, or hold Ctrl (Cmd on a Mac) and scroll, to zoom."
)


def _strip_swatch() -> QIcon:
    """A background strip in small: teal dashes round a faint teal fill."""
    pixmap = QPixmap(28, 20)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    colour = QColor(BACKGROUND_STRIP_HEX)
    fill = QColor(colour)
    fill.setAlpha(70)
    pen = QPen(colour, 2.0, Qt.PenStyle.DashLine)
    painter.setPen(pen)
    painter.setBrush(fill)
    painter.drawRect(2, 2, 24, 16)
    painter.end()
    return QIcon(pixmap)


class ParamPanel(QWidget):
    """Lane count and band detection controls beside the images."""

    params_changed = Signal()               # the lane count changed
    auto_lane_detect_requested = Signal()   # detect the bands of this image again
    clear_boxes_requested = Signal()        # remove every box from this image
    undo_requested = Signal()               # put the boxes back as they were
    background_strips_toggled = Signal(bool)  # show or hide the background strips

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setFixedWidth(150)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)
        self._language = LANG_EN
        self._adjacent_band_available = False
        self._build_ui()

    # ── Build ──────────────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setStyleSheet(f"""
            QWidget {{
                background-color: {COLOR_SIDEBAR};
            }}
            QLabel {{
                color: {COLOR_TEXT_MUTED};
                font-size: 9px;
            }}
            QGroupBox {{
                color: {COLOR_TEXT_HINT};
                font-size: 9px;
                font-weight: bold;
                letter-spacing: 1px;
                border: 1px solid {COLOR_BORDER_LIGHT};
                border-radius: 6px;
                margin-top: 8px;
                padding-top: 8px;
            }}
            QGroupBox::title {{
                subcontrol-origin: margin;
                left: 8px;
            }}
            QLineEdit, QSpinBox, QComboBox {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 5px;
                padding: 3px 4px;
                color: {COLOR_TEXT};
                font-size: 10px;
            }}
            QSpinBox::up-button, QSpinBox::down-button {{
                border: none;
                background: transparent;
                color: {COLOR_ACCENT};
            }}
            QComboBox::drop-down {{
                border: none;
                background: transparent;
            }}
            QComboBox::down-arrow {{
                image: none;
                width: 0;
            }}
            QPushButton {{
                background-color: {COLOR_ACCENT};
                border: 1px solid {COLOR_ACCENT_DARK};
                border-radius: 6px;
                color: {COLOR_SURFACE};
                padding: 4px 5px;
                font-size: 9px;
                font-weight: bold;
            }}
            QPushButton:hover {{
                background-color: {COLOR_ACCENT_DARK};
            }}
            QPushButton#lane_dec, QPushButton#lane_inc {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 5px;
                color: {COLOR_TEXT};
                font-size: 14px;
                font-weight: 400;
                padding: 0px;
            }}
            QPushButton#lane_dec:hover, QPushButton#lane_inc:hover {{
                background-color: {COLOR_ACCENT_LIGHT};
                border-color: {COLOR_ACCENT};
                color: {COLOR_ACCENT_TEXT};
            }}
            QPushButton#lane_dec:pressed, QPushButton#lane_inc:pressed {{
                background-color: {COLOR_ACCENT};
                color: {COLOR_SURFACE};
            }}
            QSlider::groove:horizontal {{
                height: 4px;
                background: {COLOR_BORDER};
                border-radius: 2px;
            }}
            QSlider::handle:horizontal {{
                background: {COLOR_ACCENT};
                border: 1px solid {COLOR_ACCENT_DARK};
                width: 14px;
                height: 14px;
                margin: -5px 0;
                border-radius: 7px;
            }}
            QSlider::sub-page:horizontal {{
                background: {COLOR_ACCENT};
                border-radius: 2px;
            }}
        """)

        root = QVBoxLayout(self)
        root.setContentsMargins(8, 8, 8, 8)
        root.setSpacing(6)

        # One bar above the image it acts on: the first thing to click after an
        # import comes first.  The group keeps its title for accessibility.
        self._roi_group = QGroupBox("Band boxes")
        self._roi_group.setFlat(True)
        layout = QHBoxLayout(self._roi_group)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)

        self._auto_lane_btn = QPushButton("Detect Band")
        self._auto_lane_btn.setObjectName("auto_lane_btn")
        self._auto_lane_btn.setFixedHeight(30)
        self._auto_lane_btn.setMinimumWidth(132)
        self._auto_lane_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._auto_lane_btn.clicked.connect(self.auto_lane_detect_requested)
        layout.addWidget(self._auto_lane_btn)
        layout.addSpacing(6)

        self.lane_count = QSpinBox()
        self.lane_count.setObjectName("lane_count")
        self.lane_count.setRange(1, 24)
        self.lane_count.setValue(3)
        self.lane_count.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.lane_count.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lane_count.setFixedSize(36, 26)
        self.lane_count.valueChanged.connect(self.params_changed)

        lane_dec = QPushButton("−")
        lane_dec.setObjectName("lane_dec")
        lane_dec.setFixedSize(26, 26)
        lane_dec.clicked.connect(lambda: self.lane_count.setValue(self.lane_count.value() - 1))

        lane_inc = QPushButton("+")
        lane_inc.setObjectName("lane_inc")
        lane_inc.setFixedSize(26, 26)
        lane_inc.clicked.connect(lambda: self.lane_count.setValue(self.lane_count.value() + 1))

        self._lanes_label = QLabel("Lanes")
        self._lanes_label.setObjectName("lanes_label")
        lanes_row = QHBoxLayout()
        lanes_row.setContentsMargins(0, 0, 0, 0)
        lanes_row.setSpacing(4)
        lanes_row.addWidget(self._lanes_label)
        lanes_row.addSpacing(2)
        lanes_row.addWidget(lane_dec)
        lanes_row.addWidget(self.lane_count)
        lanes_row.addWidget(lane_inc)
        layout.addLayout(lanes_row)
        layout.addSpacing(6)

        self._undo_btn = QPushButton("Undo")
        self._undo_btn.setObjectName("manual_roi_btn")
        self._undo_btn.setFixedHeight(26)
        self._undo_btn.setMinimumWidth(64)
        self._undo_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._undo_btn.setEnabled(False)
        self._undo_btn.clicked.connect(self.undo_requested)
        layout.addWidget(self._undo_btn)

        self._clear_boxes_btn = QPushButton("Clear boxes")
        self._clear_boxes_btn.setObjectName("manual_roi_btn")
        self._clear_boxes_btn.setFixedHeight(26)
        self._clear_boxes_btn.setMinimumWidth(96)
        self._clear_boxes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._clear_boxes_btn.clicked.connect(self.clear_boxes_requested)
        layout.addWidget(self._clear_boxes_btn)

        # Shown only when detection finds a faint band right next to a main
        # band.  Off: boxes wrap the main band only.  On: both bands together.
        self._adjacent_band_check = QCheckBox("Include adjacent band")
        self._adjacent_band_check.setStyleSheet(
            f"QCheckBox {{ color: {COLOR_TEXT}; font-size: 12px; background: transparent; }}"
        )
        self._adjacent_band_check.setVisible(False)
        self._adjacent_band_check.toggled.connect(
            lambda _checked: self.auto_lane_detect_requested.emit()
        )
        layout.addWidget(self._adjacent_band_check)

        # Display only: the strips are measured whether they are shown or not.
        self._marks_profiled = True   # the lane-profile baseline, not the strips of version 1.0
        self._bg_strips_check = QCheckBox("Baseline marks")
        self._bg_strips_check.setObjectName("background_strips_check")
        self._bg_strips_check.setStyleSheet(
            f"QCheckBox {{ color: {COLOR_TEXT}; font-size: 12px; background: transparent; }}"
        )
        self._bg_strips_check.setChecked(True)
        # Its icon is a strip as drawn on the image, so the switch names the
        # colour even when the bar has no room for the legend.
        self._bg_strips_check.setIcon(_strip_swatch())
        self._bg_strips_check.setIconSize(QSize(14, 10))
        self._bg_strips_check.toggled.connect(self._on_bg_strips_toggled)
        layout.addWidget(self._bg_strips_check)
        # The legend sits in a holder that asks for no width of its own, so it
        # never makes the image side of the window wider: in a narrow bar it
        # is left out (the switch's tooltip says the same).
        self._strips_holder = QWidget()
        self._strips_holder.setStyleSheet("background: transparent;")
        self._strips_holder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self._strips_holder.setMinimumWidth(0)
        self._strips_holder.setFixedHeight(26)
        legend_row = QHBoxLayout(self._strips_holder)
        legend_row.setContentsMargins(0, 0, 0, 0)
        self._strip_legend = QLabel()
        self._strip_legend.setObjectName("background_strips_legend")
        self._strip_legend.setTextFormat(Qt.TextFormat.RichText)
        self._strip_legend.setStyleSheet(
            f"QLabel {{ color: {COLOR_TEXT}; font-size: 11px; background: transparent; }}"
        )
        legend_row.addWidget(self._strip_legend)
        legend_row.addStretch(1)
        layout.addWidget(self._strips_holder, 100)
        self._strips_holder.installEventFilter(self)

        self._help_btn = QToolButton()
        self._help_btn.setObjectName("roi_help_btn")
        self._help_btn.setText("?")
        self._help_btn.setFixedSize(18, 18)
        self._help_btn.clicked.connect(self._show_help_tooltip)
        layout.addWidget(self._help_btn)

        root.addWidget(self._roi_group)
        self.set_language(self._language)

    def _show_help_tooltip(self) -> None:
        QToolTip.showText(
            self._help_btn.mapToGlobal(self._help_btn.rect().bottomLeft()),
            self._help_btn.toolTip(),
            self._help_btn,
        )

    def _on_bg_strips_toggled(self, checked: bool) -> None:
        self._fit_strips_controls()
        self.background_strips_toggled.emit(bool(checked))

    def _fit_strips_controls(self) -> None:
        """Show the legend when the strips are shown and the bar has room for it."""
        room = self._strips_holder.width()
        self._strip_legend.setVisible(
            self._bg_strips_check.isChecked()
            and room >= self._strip_legend.sizeHint().width()
        )

    def eventFilter(self, watched, event) -> bool:  # noqa: N802 - Qt name
        if watched is self._strips_holder and event.type() == QEvent.Type.Resize:
            self._fit_strips_controls()
        return super().eventFilter(watched, event)

    def set_background_method(self, method: str) -> None:
        """Name the marks switch after what it shows: a baseline, or the strips."""
        profiled = method != "strips"
        if profiled != self._marks_profiled:
            self._marks_profiled = profiled
            self.set_language(getattr(self, "_language", "en"))

    def set_language(self, language: str) -> None:
        """Refresh the wording without changing any setting."""
        self._language = language
        if self._marks_profiled:
            self._bg_strips_check.setText(tr("Baseline marks", language))
            self._bg_strips_check.setToolTip(tr(
                "Click a box to see its baseline: two teal dashed lines on the image for its two "
                "ends, and the lane curve of the box in the corner. Only what stands above the "
                "baseline inside the box is counted. Dotted line: where two bands in one box "
                "part. Hiding them changes nothing in the numbers.",
                language,
            ))
        else:
            self._bg_strips_check.setText(tr("Background strips", language))
            self._bg_strips_check.setToolTip(tr(
                "Show or hide the teal strips beside each box in which its background is read. "
                "Hiding them changes nothing in the numbers.",
                language,
            ))
        self._strip_legend.setText(
            f'<span style="color:{BAND_BOX_HEX}">\u25a0</span> {tr("Band", language)}'
            f'&nbsp;&nbsp;<span style="color:{BACKGROUND_STRIP_HEX}">\u25a0</span> '
            + (
                tr("Ends of the baseline", language)
                if self._marks_profiled else tr("Local background", language)
            )
        )
        self._strip_legend.setToolTip(self._bg_strips_check.toolTip())
        self._fit_strips_controls()
        self._roi_group.setTitle(tr("Band boxes", language))
        self._lanes_label.setText(tr("Lanes", language))
        self._auto_lane_btn.setText(tr("Detect Band", language))
        self._auto_lane_btn.setToolTip(tr(
            "Find, box and measure the bands of the selected image. "
            "Boxes you moved or drew are replaced.",
            language,
        ))
        self._clear_boxes_btn.setText(tr("Clear boxes", language))
        self._clear_boxes_btn.setToolTip(tr(
            "Remove every box from the selected image. Drag a box round a row of bands to add it back.",
            language,
        ))
        self._undo_btn.setText(tr("Undo", language))
        self._undo_btn.setToolTip(tr(
            "Put the boxes back as they were before the last change "
            "(Detect Band, Clear boxes, a deleted row, a moved box).",
            language,
        ))
        self._adjacent_band_check.setText(tr("Include adjacent band", language))
        self._adjacent_band_check.setToolTip(tr(
            "A faint second band was found right next to the main band. "
            "Unticked: measure the main band only. Ticked: measure both bands in one box.",
            language,
        ))
        self._help_btn.setToolTip(tr(_HELP_TEXT, language))

    # ── Public API ─────────────────────────────────────────────────────────────

    def set_undo_available(self, available: bool) -> None:
        self._undo_btn.setEnabled(bool(available))

    def set_layout_simplified(self, enabled: bool) -> None:
        """Hide the band box controls while Figure Layout is on screen."""
        self._roi_group.setVisible(not enabled)

    def get_lane_count(self) -> int:
        return self.lane_count.value()

    def set_lane_count_quietly(self, count: int) -> None:
        """Show another image's lane count without triggering a new detection."""
        blocked = self.lane_count.blockSignals(True)
        self.lane_count.setValue(int(count))
        self.lane_count.blockSignals(blocked)

    def include_adjacent_band(self) -> bool:
        """Whether boxes should also take in a faint adjacent band."""
        return self._adjacent_band_available and self._adjacent_band_check.isChecked()

    def adjacent_band_option_available(self) -> bool:
        return self._adjacent_band_available

    def set_adjacent_band_option(self, available: bool) -> None:
        """Show the main-only / include-adjacent choice only when it applies."""
        if not available and self._adjacent_band_check.isChecked():
            blocked = self._adjacent_band_check.blockSignals(True)
            self._adjacent_band_check.setChecked(False)
            self._adjacent_band_check.blockSignals(blocked)
        self._adjacent_band_available = bool(available)
        self._adjacent_band_check.setVisible(bool(available))
