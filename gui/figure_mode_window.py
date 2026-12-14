"""gui/figure_mode_window.py — Figure Layout workspace.

This widget fills stack[1] of the MainWindow mode-switcher.  It is
completely independent of the densitometry pipeline:

  • No import of param_panel, results_panel, image_canvas, band_detector,
    or measure.
  • No shared Qt signals with the densitometry stack.
  • No mutation of any densitometry object.

Layout:
  Left — scrollable workflow sidebar (4 collapsible step groups).
  Right — FigureCanvas live preview in a QScrollArea.

The sidebar is non-linear: every section remains available and can be
expanded/collapsed freely.  Step 1 contains frame, condition, and saved
template controls; Step 2 fills the selected blot frame from the active WB
ROI.  The remaining sections retain blot-file and export actions, while the
top toolbar controls annotations and text alignment.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import time
from dataclasses import asdict
from pathlib import Path
from statistics import median
from typing import Callable

from PySide6.QtCore import Qt, QRectF, QSize, QSizeF, QTimer
from PySide6.QtGui import (
    QFont, QFontMetricsF, QKeySequence, QShortcut,
)
from PySide6.QtWidgets import (
    QButtonGroup, QDialog, QDialogButtonBox, QFormLayout, QFrame, QCheckBox,
    QHBoxLayout, QLabel, QMessageBox, QPushButton, QInputDialog,
    QListWidget, QListWidgetItem, QComboBox,
    QScrollArea, QSizePolicy, QSplitter, QSpinBox, QToolButton, QToolTip, QVBoxLayout,
    QWidget,
)

from config.paths import blot_files_dir
from core.export_engine import (
    PPTX_AVAILABLE,
)
from core.band_auto_fit import (
    DEFAULT_AUTO_FIT_MARGIN_PX,
    calculate_band_auto_fit,
    equalize_strip_heights,
)
from core.image_transform import geometry_transform_from_dict
from core.condition_template import make_condition_table
from core.figure_project import (
    BlotSlot, ConditionTable, FigureProject,
    GlobalLayout, ImageBBox, LaneROI, Panel, SourceRef,
)
from core.layout_engine import (
    LayoutEngine,
    LayoutResult,
    scene_to_pt,
)
from core.template_engine import TemplateEngine
from gui import theming
from gui.condition_template_dialog import (
    ConditionPreviewWidget as _ConditionPreviewWidget,
    ConditionTemplateDialogController,
    request_custom_lane_ranges,
)
from gui.figure_canvas import FigureCanvas
from utils.i18n import LANG_EN, LANG_ZH_CN, tr
from gui.figure_mode_styles import (
    _APPLY_BTN_STYLE,
    _SECONDARY_EXPORT_BTN_STYLE,
)
from gui.figure_mode_widgets import (
    _CollapseGroup,
    _FramePreviewWidget,
    _InlineDisclosure,
    _TemplateNameLabel,
    _TemplatePreviewCanvas,
)
from gui.figure_mode_templates import TemplateLibraryMixin
from gui.figure_mode_toolbar import CanvasToolbarMixin
from gui.figure_mode_structure import FigureStructureMixin
from gui.figure_mode_export import FigureExportMixin
from gui.localization import MessageBox, translate_widget_tree

_FIXED_ROI_NAME_ROLE = int(Qt.ItemDataRole.UserRole) + 1

# Lane names under a blot: the usual size, and the smallest one a long name is
# shrunk to so that neighbouring names do not run into each other.
_DEFAULT_CONDITION_FONT_PT = GlobalLayout().condition_table_font_size_pt
_SMALLEST_LANE_NAME_PT = 6.0
USER_BLOT_FILES_DIR: Path = blot_files_dir()


# ── Collapsible group box ─────────────────────────────────────────────────────

# ── Main window widget ────────────────────────────────────────────────────────

class FigureModeWindow(FigureExportMixin, FigureStructureMixin, CanvasToolbarMixin, TemplateLibraryMixin, QWidget):
    """The Figure Layout workspace."""


    # The workflow panel needs enough room for the two-column detection and
    # template controls without clipping.  It remains substantially narrower
    # than the source-image and figure-canvas workspaces around it.
    _SIDEBAR_WIDTH = 248

    def __init__(self, parent=None, *, language: str = LANG_EN) -> None:
        super().__init__(parent)
        TemplateEngine.load_user_templates()

        self._project: FigureProject | None = None
        self._layout_engine = LayoutEngine()
        self._layout_result: LayoutResult | None = None
        self._active_image_provider: Callable[[], dict[str, object]] | None = None
        self._auto_fit_detection_handler: Callable[[int | None, bool], dict[str, object]] | None = None
        self._auto_fit_overlay_handler: Callable[[QRectF | None], None] | None = None
        self._same_size_crops_handler: Callable[[bool], None] | None = None
        self._measured_rows_provider: Callable[[], dict] | None = None
        self._focus_requested: Callable[[], None] | None = None
        self._context_controls_widget: QWidget | None = None
        self._template_preview_canvas: FigureCanvas | None = None
        self._template_browser_dialog: QDialog | None = None
        self._text_style_overrides: dict[tuple, dict] = {}
        self._active_slot_ref: SourceRef | None = None
        self._active_template_id: str | None = None
        self._active_blot_file_id: str | None = None
        self._active_table_style: str = "none"
        self._canvas_undo_stack: list[dict] = []
        self._measured_figure_offered = False
        self._fit_when_shown = False
        self._restoring_canvas_undo = False
        self._canvas_undo_queued = False
        self._roi_fill_mode = "auto"
        self._auto_fit_review_pending = False
        self._language = language if language in {LANG_EN, LANG_ZH_CN} else LANG_EN
        self._current_step = 1

        # Dynamic sidebar sub-widgets rebuilt when project structure changes
        self._fill_slot_widgets: list[QWidget] = []

        self._build_ui()
        # Build directly in the requested display language. This prevents a
        # lazily-created Figure Layout workspace from falling back to English.
        self.set_language(self._language)
        self._undo_shortcut = QShortcut(QKeySequence.StandardKey.Undo, self)
        self._undo_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._undo_shortcut.activated.connect(self._queue_canvas_undo)

    def set_active_image_provider(self, provider: Callable[[], dict[str, object]]) -> None:
        self._active_image_provider = provider

    def set_auto_fit_detection_handler(
        self,
        handler: Callable[[int | None, bool], dict[str, object]],
    ) -> None:
        self._auto_fit_detection_handler = handler

    def set_auto_fit_overlay_handler(
        self,
        handler: Callable[[QRectF | None], None],
    ) -> None:
        self._auto_fit_overlay_handler = handler

    def set_same_size_crops_handler(self, handler: Callable[[bool], None]) -> None:
        """``handler(enabled)`` makes every hand-drawn crop box the same size."""
        self._same_size_crops_handler = handler

    def set_measured_rows_provider(self, provider: Callable[[], dict]) -> None:
        """``provider()`` → ``{"rows": [...], "lane_names": [...]}`` from Quantify & Plot.

        Each row: ``image_path``, ``name``, ``boxes``
        (QRectF per lane, in the image as shown), ``image_size``,
        ``image_transform``, ``geometry_transform``.
        """
        self._measured_rows_provider = provider

    # ── Figure from the measured band rows ────────────────────────────────

    def _on_use_measured_bands(self) -> None:
        measured = self._measured_rows_provider() if self._measured_rows_provider else {}
        rows = list(measured.get("rows") or [])
        if not rows:
            MessageBox.information(
                self,
                tr("Use Measured Bands", self._language),
                tr(
                    "There are no measured band rows yet. In Quantify & Plot, "
                    "select a blot and click Detect Band: the boxes it places "
                    "become the strips of the figure.",
                    self._language,
                ),
            )
            return
        self.build_from_measured_rows(rows, list(measured.get("lane_names") or []))

    def build_from_measured_rows(self, rows: list[dict], lane_names: list[str]) -> bool:
        """One blot strip per measured row, cropped the way Auto fill crops.

        The lanes of the strips sit exactly under each other and every strip
        is shown at the same size (``_aligned_sides``): rows of one image are
        cut from the same columns, so their bands stand as they do on the
        membrane, and rows of different images (separately cut strips of
        membrane, a loading control on its own image) are cut so that their
        first and last lane fall on the same places of the frame.  Where a
        band is wider than its box (``band_sides``) the strips take it in.
        The height is set by the bands themselves (``band_spans``), not by
        the roomier measuring boxes.  The H and V margins are added round that.
        """
        rows = rows[: self._blots_spin.maximum()]
        if not rows:
            return False
        lane_count = max(len(row["boxes"]) for row in rows)
        lane_count = max(self._lanes_spin.minimum(), min(self._lanes_spin.maximum(), lane_count))
        if self._project is not None:
            self._remember_canvas_undo_state()
        self._panels_spin.setValue(1)
        self._blots_spin.setValue(len(rows))
        self._lanes_spin.setValue(lane_count)
        self._on_apply_structure(confirm=False)
        if self._project is None or not self._project.panels:
            return False
        panel = self._project.panels[0]

        h_margin = float(self._auto_fit_h_margin.value())
        v_margin = float(self._auto_fit_v_margin.value())
        frame_width_pt = 0.0
        aligned = self._aligned_sides(rows[: len(panel.blot_slots)], lane_count, h_margin)
        for slot_index, (slot, row) in enumerate(zip(panel.blot_slots, rows)):
            size = row.get("image_size")
            image_h = float(size.height()) if size is not None else float("inf")
            spans = row.get("band_spans") or [(box.top(), box.bottom()) for box in row["boxes"]]
            left, right = aligned[slot_index]
            top = min(span[0] for span in spans)
            bottom = max(span[1] for span in spans)
            top = max(0.0, top - v_margin)
            bottom = min(image_h, bottom + v_margin)
            if right - left < 1.0 or bottom - top < 1.0:
                continue
            crop = ImageBBox(left, top, right - left, bottom - top)
            geometry = row.get("geometry_transform")
            geometry = dict(geometry) if isinstance(geometry, dict) else None
            if geometry_transform_from_dict(geometry).is_identity():
                geometry = None
            transform = row.get("image_transform")
            slot.source_image_path = str(row["image_path"])
            slot.bounding_box = crop
            slot.fit_box = crop
            slot.image_transform = dict(transform) if isinstance(transform, dict) else None
            slot.geometry_transform = geometry
            slot.preserve_image_aspect = True
            slot.saved_preview_path = ""
            if len(row["boxes"]) == lane_count:
                # Lane names sit over the measured lanes, also when they are unevenly spaced.
                slot.lane_rois = self._lane_rois_for_crop(
                    tuple(sorted(box.center().x() for box in row["boxes"])), crop
                )
            if row.get("name"):
                slot.label = str(row["name"])
            # No size marks until "kDa Marks" is switched on.
            slot.mw_marker = ""
            frame = self._canvas._blot_frames.get(
                SourceRef(panel_idx=0, slot_idx=slot_index, field="blot").key()
            )
            if frame is not None:
                frame_width_pt = scene_to_pt(frame.rect().width())
                slot.display_height_pt = frame_width_pt / (crop.w / crop.h)
        if frame_width_pt > 0:
            self._level_strip_heights(frame_width_pt)
        self._project.global_layout.show_mw_labels = False
        self._sync_size_marks_button()

        if lane_names:
            # One row of lane names above the strips, the same names as the chart.
            names = [str(name) for name in lane_names[:lane_count]]
            names += [""] * (lane_count - len(names))
            panel.condition_table = ConditionTable(
                headers=[f"Lane {index + 1}" for index in range(lane_count)],
                rows=[[""] + names],
            )
            self._active_table_style = "custom"
            layout = self._project.global_layout
            layout.show_condition_table = True
            layout.condition_table_row_height_pt = 13.0
            layout.condition_table_font_size_pt = self._lane_name_font_size_pt(
                names, panel.blot_slots[0], frame_width_pt, layout.font_family
            )

        self._rebuild_fill_step()
        self._recompute_and_refresh(fit_view=False)
        self._canvas.fit_frame_content_to_view()
        self.go_to_step(2)
        return True

    @staticmethod
    def _aligned_sides(rows: list[dict], lane_count: int, h_margin: float) -> list[tuple[float, float]]:
        """Left and right edge of the strip of every measured row, lanes under each other.

        Each row needs the columns from its first box to its last one (or its
        bands, where one is wider than its box) and the H margin.  Then:

        - rows of one image (shown the same way) whose lanes stand under each
          other get the same columns, the widest any of them needs: same
          scale, bands as on the membrane;
        - rows that do not share their lanes (other images, or two strips of
          membrane laid side by side on one image) are fitted to each other
          by their lanes: every strip is cut the same share of its lane span
          (middle of the first lane to middle of the last) beyond its first
          and its last lane, the largest share any of them needs.  First and
          last lane then fall on the same places of the frame in every strip.

        A row with another number of boxes than the figure has lanes, or with
        one lane only, cannot be fitted to the others and keeps its own edges.
        A strip never leaves its image: at an image edge it ends there.
        """
        needed: list[tuple[float, float]] = []
        for row in rows:
            sides = row.get("band_sides") or [(0, 0)] * len(row["boxes"])
            left = min(box.left() - float(side[0]) for box, side in zip(row["boxes"], sides))
            right = max(box.right() + float(side[1]) for box, side in zip(row["boxes"], sides))
            needed.append((left - h_margin, right + h_margin))

        def image_of(row: dict) -> tuple:
            geometry = row.get("geometry_transform")
            return (
                str(row.get("image_path")),
                repr(sorted(geometry.items())) if isinstance(geometry, dict) else "",
            )

        # One entry per set of rows that share an image and their lanes:
        # its rows, the columns they need, and its lane span.
        sets: list[dict] = []
        for index, row in enumerate(rows):
            if len(row["boxes"]) != lane_count or lane_count < 2:
                continue
            centres = sorted(box.center().x() for box in row["boxes"])
            first, last = centres[0], centres[-1]
            if last - first < 1.0:
                continue
            # "Under each other": first and last lane within a quarter of the
            # distance between two lanes.
            near = 0.25 * (last - first) / (lane_count - 1)
            image = image_of(row)
            entry = next(
                (
                    e
                    for e in sets
                    if e["image"] == image
                    and abs(e["first"][0] - first) <= near
                    and abs(e["last"][0] - last) <= near
                ),
                None,
            )
            if entry is None:
                entry = {"image": image, "rows": [], "first": [], "last": []}
                sets.append(entry)
            entry["rows"].append(index)
            entry["first"].append(first)
            entry["last"].append(last)
        for entry in sets:
            entry["left"] = min(needed[index][0] for index in entry["rows"])
            entry["right"] = max(needed[index][1] for index in entry["rows"])
            entry["a"] = sum(entry["first"]) / len(entry["first"])
            entry["b"] = sum(entry["last"]) / len(entry["last"])
            entry["span"] = entry["b"] - entry["a"]
        before = max(((e["a"] - e["left"]) / e["span"] for e in sets), default=0.0)
        after = max(((e["right"] - e["b"]) / e["span"] for e in sets), default=0.0)

        out = list(needed)
        for entry in sets:
            left = entry["a"] - before * entry["span"]
            right = entry["b"] + after * entry["span"]
            for index in entry["rows"]:
                out[index] = (left, right)
        clipped: list[tuple[float, float]] = []
        for row, (left, right) in zip(rows, out):
            size = row.get("image_size")
            image_w = float(size.width()) if size is not None else float("inf")
            clipped.append((max(0.0, left), min(image_w, right)))
        return clipped

    def build_from_measured_rows_once(self) -> bool:
        """Build the figure from the measured rows the first time the workspace opens.

        Only when nothing is on the page yet, and only once: after Reset the
        page stays empty for a figure made from scratch.
        """
        if self._measured_figure_offered or self._project is not None:
            return False
        measured = self._measured_rows_provider() if self._measured_rows_provider else {}
        rows = list(measured.get("rows") or [])
        if not rows:
            return False
        self._measured_figure_offered = True
        return self.build_from_measured_rows(rows, list(measured.get("lane_names") or []))

    def fit_figure_to_view(self) -> None:
        if self._project is not None:
            self._canvas.fit_frame_content_to_view()

    def fit_figure_if_waiting(self) -> None:
        """Fit a figure that was put on the page while the workspace was not shown."""
        if self._fit_when_shown:
            self._fit_when_shown = False
            self.fit_figure_to_view()

    def forget_measured_figure_offer(self) -> None:
        """Another experiment is open: its figure may be built on entry again."""
        self._measured_figure_offered = False

    # ── Size marks ────────────────────────────────────────────────────────

    def _sync_size_marks_button(self) -> None:
        shown = self._project is not None and bool(self._project.global_layout.show_mw_labels)
        self._size_marks_btn.blockSignals(True)
        self._size_marks_btn.setChecked(shown)
        self._size_marks_btn.blockSignals(False)

    def _on_size_marks_toggled(self, shown: bool) -> None:
        """"kDa Marks": a size mark to the left of every strip, or none."""
        if self._project is None or not self._project.panels:
            self._sync_size_marks_button()
            MessageBox.information(
                self,
                tr("kDa Marks", self._language),
                tr(
                    "Build the figure first: choose Use Measured Bands or New Blot Frames.",
                    self._language,
                ),
            )
            return
        self._remember_canvas_undo_state()
        self._project.global_layout.show_mw_labels = bool(shown)
        if shown:
            for panel in self._project.panels:
                for slot in panel.blot_slots:
                    if not slot.mw_marker.strip():
                        # Something to double-click: the size is typed in its place.
                        slot.mw_marker = "kDa"
        self._recompute_and_refresh(fit_view=False)
        self._canvas.fit_frame_content_to_view()

    @staticmethod
    def _lane_name_font_size_pt(names: list[str], slot, frame_width_pt: float, family: str) -> float:
        """The largest lane-name size at which neighbouring names do not run together.

        Eight lanes named "Group A" to "Group H" do not fit over a strip at the
        usual size; rather than print them over each other they are set smaller.
        """
        usual = _DEFAULT_CONDITION_FONT_PT
        names = [name for name in names if name]
        if not names or frame_width_pt <= 0:
            return usual
        centres = sorted(lane.x_offset + lane.width / 2.0 for lane in slot.lane_rois)
        if len(centres) >= 2:
            pitch = min(b - a for a, b in zip(centres, centres[1:])) * frame_width_pt
        else:
            pitch = frame_width_pt / max(1, len(names))
        font = QFont(family or "Arial")
        font.setPixelSize(100)
        metrics = QFontMetricsF(font)
        widest_per_pt = max(metrics.horizontalAdvance(name) for name in names) / 100.0
        if widest_per_pt <= 0 or pitch <= 0:
            return usual
        fitting = 0.9 * pitch / widest_per_pt   # a tenth of the lane stays free between names
        return max(_SMALLEST_LANE_NAME_PT, min(usual, int(fitting * 2) / 2.0))

    def set_focus_request_handler(self, handler: Callable[[], None]) -> None:
        self._focus_requested = handler

    def set_context_controls_widget(self, widget: QWidget | None) -> None:
        if self._context_controls_widget is widget:
            return
        if self._context_controls_widget is not None:
            self._context_controls_widget.setParent(None)
        self._context_controls_widget = widget
        if widget is not None:
            self._sidebar_layout.insertWidget(1, widget)

    def set_language(self, language: str) -> None:
        """Refresh the WB image-layout workspace without touching project data."""
        self._language = language
        self._retranslate_widget_tree(self)

        # Template names that encode layout counts are rendered naturally in
        # Chinese; the stored name is never modified.
        for index in range(self._template_list.count()):
            item = self._template_list.item(index)
            template_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
            try:
                template = TemplateEngine.get_template(template_id)
            except KeyError:
                continue
            row = self._template_list.itemWidget(item)
            label = row.findChild(_TemplateNameLabel) if row is not None else None
            if label is not None:
                label.setText(self._localized_template_name(template.display_name, template.is_user_template))

        # The selected target is regenerated as the user interacts with the
        # canvas, so refresh it through its source-aware helper as well.
        self._refresh_selected_slot_label()
        self._refresh_step_panel_texts()

    def _retranslate_widget_tree(self, root: QWidget) -> None:
        """Translate an existing widget tree in either direction."""
        translate_widget_tree(root, self._language)

    def _localized_template_name(self, name: str, _is_user_template: bool) -> str:
        if self._language != "zh_CN":
            return name
        translated = re.sub(r"\b(\d+) panels?\b", r"\1 个版面", name, flags=re.IGNORECASE)
        translated = re.sub(r"\b(\d+) blots?\b", r"\1 张印迹图", translated, flags=re.IGNORECASE)
        return re.sub(r"\b(\d+) lanes?\b", r"\1 条泳道", translated, flags=re.IGNORECASE)

    # ── UI construction ───────────────────────────────────────────────────

    def _build_ui(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(8)

        # ── Centre: slim canvas bar + figure canvas ───────────────────────
        self._canvas = FigureCanvas(self)
        self._canvas.on_text_edited = self._on_canvas_text_edited
        self._canvas.on_text_rotation_changed = self._on_canvas_text_rotation_changed
        self._canvas.on_blot_resized = self._on_canvas_blot_resized
        self._canvas.on_blot_selected = self._on_canvas_blot_selected
        self._canvas.on_blot_clear_requested = self._on_canvas_blot_clear_requested
        self._canvas.on_blot_selection_cleared = self._on_canvas_blot_selection_cleared
        self._canvas.on_view_interacted = self._on_canvas_view_interacted
        self._canvas.on_state_about_to_change = self._remember_canvas_undo_state
        self._canvas.on_undo_requested = self._queue_canvas_undo

        canvas_scroll = QScrollArea()
        canvas_scroll.setWidgetResizable(True)
        canvas_scroll.setStyleSheet(
            "QScrollArea { border: none; background: #FFFFFF; }"
        )
        canvas_scroll.setWidget(self._canvas)

        canvas_card = QFrame()
        canvas_card.setObjectName("figureCanvasCard")
        canvas_card.setStyleSheet(
            "QFrame#figureCanvasCard { background: #FFFFFF; "
            "border: 1px solid #D9E0DC; border-radius: 10px; }"
        )
        canvas_vbox = QVBoxLayout(canvas_card)
        canvas_vbox.setContentsMargins(1, 1, 1, 1)
        canvas_vbox.setSpacing(0)
        # The white page sits inside the card with a margin, like the image well.
        canvas_scroll.setContentsMargins(0, 0, 0, 0)
        page_holder = QWidget()
        page_holder.setObjectName("figurePageHolder")
        page_holder.setStyleSheet("QWidget#figurePageHolder { background: transparent; }")
        page_holder_box = QVBoxLayout(page_holder)
        page_holder_box.setContentsMargins(2, 0, 2, 2)
        page_holder_box.addWidget(canvas_scroll)
        # The bar carries the annotation tools; building it also creates
        # the save panel that is placed on the last step page below.
        canvas_vbox.addWidget(self._build_canvas_toolbar())
        canvas_vbox.addWidget(page_holder, 1)
        root.addWidget(canvas_card, 1)

        # ── Right: fixed-width panel, all three stages on one screen ──────
        # Each stage needs only a few controls, so they are stacked instead
        # of paged: nothing to click through and no empty space.
        panel = QFrame()
        panel.setObjectName("workflowStepPanel")
        panel.setFixedWidth(self._SIDEBAR_WIDTH)
        panel.setStyleSheet(
            "QFrame#workflowStepPanel { background: #FFFFFF; "
            "border: 1px solid #D9E0DC; border-radius: 10px; }"
        )
        self._step_panel = panel
        panel_outer = QVBoxLayout(panel)
        panel_outer.setContentsMargins(1, 1, 1, 1)
        panel_outer.setSpacing(0)

        self._layout_group = self._build_layout_step()
        self._fill_group = self._build_apply_roi_step()
        self._saved_blots_group = self._build_saved_blot_files_step()
        self._export_group = self._build_export_step()
        for grp in (self._layout_group, self._fill_group, self._saved_blots_group, self._export_group):
            grp.set_flat(True)
        # Saved Blot Files open from a button, like Saved Templates.
        self._saved_blots_group.setParent(self)
        self._saved_blots_group.hide()

        # The Fill how-to lives behind a "?" next to the heading, like the
        # ROI card in Quantify & Plot.  The hidden label only holds the text.
        self._step_desc_lbl = QLabel("")
        self._step_desc_lbl.setParent(self)
        self._step_desc_lbl.hide()
        self._fill_help_btn = QToolButton()
        self._fill_help_btn.setObjectName("fill_help_btn")
        self._fill_help_btn.setText("?")
        self._fill_help_btn.setFixedSize(16, 16)
        self._fill_help_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._fill_help_btn.setStyleSheet(
            "QToolButton#fill_help_btn { background:transparent; "
            "border:1px solid #C9D3CE; border-radius:8px; /* exact */ "
            "color:#5A6B63; font-size:10px; font-weight:600; padding:0px; }"
            "QToolButton#fill_help_btn:hover { border-color:#1F6B4A; color:#134A32; }"
        )
        self._fill_help_btn.clicked.connect(self._show_fill_help)
        # The hint above already says it; drop the repeated wording.
        for label in self._fill_group.findChildren(QLabel):
            if label.text() in {"Detection", "select then hit Enter/Return"}:
                label.setParent(self)
                label.hide()

        page = QWidget()
        page.setObjectName("workflowStepPage")
        page.setStyleSheet("QWidget#workflowStepPage { background: transparent; }")
        page_layout = QVBoxLayout(page)
        page_layout.setContentsMargins(12, 12, 12, 12)
        page_layout.setSpacing(16)
        self._sidebar_layout = page_layout

        self._step_headings: list[QLabel] = []
        self._step_badges: list[QLabel] = []
        self._step_pages: list[QWidget] = []
        section_contents: list[list[QWidget]] = [
            [self._layout_group],
            [self._fill_group],
            [self._export_group, self._save_panel],
        ]
        for number, widgets in enumerate(section_contents, start=1):
            section = QWidget()
            section.setObjectName("workflowStepSection")
            section.setStyleSheet(
                "QWidget#workflowStepSection { background: transparent; }"
            )
            section_layout = QVBoxLayout(section)
            section_layout.setContentsMargins(0, 0, 0, 0)
            section_layout.setSpacing(8)
            heading_row = QHBoxLayout()
            heading_row.setContentsMargins(0, 0, 0, 0)
            heading_row.setSpacing(8)
            badge = QLabel(str(number))
            badge.setObjectName("workflowStepBadge")
            badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
            badge.setFixedSize(20, 20)
            badge.setStyleSheet(
                "QLabel#workflowStepBadge { background:#1F6B4A; color:#FEFEFE; "
                "border-radius:10px; /* exact */ font-size:11px; font-weight:700; }"
            )
            heading = QLabel("")
            heading.setObjectName("workflowStepHeading")
            heading.setFixedHeight(22)
            heading.setStyleSheet(
                "QLabel#workflowStepHeading { background:transparent; color:#1C2622; "
                "font-size:13px; font-weight:700; }"
            )
            heading_row.addWidget(badge)
            heading_row.addWidget(heading)
            if number == 2:
                heading_row.addWidget(self._fill_help_btn)
            heading_row.addStretch(1)
            section_layout.addLayout(heading_row)
            for widget in widgets:
                section_layout.addWidget(widget)
            page_layout.addWidget(section)
            self._step_headings.append(heading)
            self._step_badges.append(badge)
            self._step_pages.append(section)
        page_layout.addStretch(1)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setStyleSheet(
            "QScrollArea { border: none; background: transparent; }"
        )
        scroll.viewport().setObjectName("workflowStepViewport")
        scroll.viewport().setStyleSheet(
            "QWidget#workflowStepViewport { background: transparent; }"
        )
        scroll.setWidget(page)
        self._step_scroll = scroll
        panel_outer.addWidget(scroll, 1)
        root.addWidget(panel)

        # Wire scene selection → font/line controls
        self._canvas._scene.selectionChanged.connect(self._on_canvas_selection_changed)
        self.go_to_step(1)

    # ── Step panel ────────────────────────────────────────────────────────

    # Short on purpose: the panel should read at a glance.
    _STEP_TITLES = ("Layout", "Fill", "Export")
    _STEP_DESCRIPTIONS = (
        "",
        "How to fill a blot frame:\n"
        "1. Click a blot frame in the Figure Preview\n"
        "2. Draw a box around the band on the image\n"
        "3. Press Enter/Return to fill the frame",
        "",
    )

    def current_step(self) -> int:
        return self._current_step

    def go_to_step(self, number: int) -> None:
        """Bring one stage into view; all stages stay on screen together."""
        number = max(1, min(int(number), len(self._STEP_TITLES)))
        self._current_step = number
        self._refresh_step_panel_texts()
        self._step_scroll.ensureWidgetVisible(self._step_pages[number - 1], 0, 12)

    def reveal_widget(self, widget: QWidget | None) -> None:
        """Scroll to the stage that holds a control."""
        if widget is None:
            return
        for index, section in enumerate(self._step_pages, start=1):
            if section is widget or section.isAncestorOf(widget):
                self._current_step = index
                self._step_scroll.ensureWidgetVisible(widget, 0, 12)
                return

    def _refresh_step_panel_texts(self) -> None:
        for index, heading in enumerate(self._step_headings, start=1):
            heading.setText(tr(self._STEP_TITLES[index - 1], self._language))
        self._step_desc_lbl.setText(tr(self._STEP_DESCRIPTIONS[1], self._language))
        self._fill_help_btn.setToolTip(self._step_desc_lbl.text())
        self._saved_blot_files_btn.setText(tr("Open a Saved Blot", self._language))
        self._saved_templates_btn.setText(tr("Open a Saved Template", self._language))

    def _show_fill_help(self) -> None:
        QToolTip.showText(
            self._fill_help_btn.mapToGlobal(self._fill_help_btn.rect().bottomLeft()),
            self._fill_help_btn.toolTip(),
            self._fill_help_btn,
        )

    def _show_saved_blot_files_dialog(self) -> None:
        """Pick a saved Blot File, with a preview, the way Saved Templates works."""
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Open a Saved Blot", self._language))
        dialog.setModal(True)
        dialog.resize(720, 440)
        dialog.setMinimumSize(560, 360)
        dialog.setStyleSheet(
            "QDialog { background:#FFFFFF; }"
            "QLabel#templateBrowserTitle { color:#26382F; font-size:12px; font-weight:700; }"
        )
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(7)

        self._blot_file_list.setMaximumHeight(16777215)
        self._saved_blots_group.setParent(splitter)
        splitter.addWidget(self._saved_blots_group)
        self._saved_blots_group.show()

        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(5)
        preview_title = QLabel(tr("Preview", self._language))
        preview_title.setObjectName("templateBrowserTitle")
        preview_layout.addWidget(preview_title)
        preview_canvas = _TemplatePreviewCanvas(preview_panel)
        preview_canvas.setInteractive(False)
        preview_canvas.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        preview_canvas.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        preview_canvas.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        preview_canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_canvas.setStyleSheet(
            "QGraphicsView { background:#FFFFFF; border:1px solid #D1DDD7; border-radius:7px; }"
        )
        preview_layout.addWidget(preview_canvas, 1)
        splitter.addWidget(preview_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([240, 460])
        layout.addWidget(splitter, 1)

        self._blot_file_preview_canvas = preview_canvas
        preview_on_select = lambda current, _previous: self._refresh_blot_file_preview(current)
        self._blot_file_list.currentItemChanged.connect(preview_on_select)
        self._populate_blot_file_list()
        self._refresh_blot_file_preview(self._blot_file_list.currentItem())

        def close_if_opened() -> None:
            selected = self._current_blot_file_selection()
            if selected and self._active_blot_file_id == selected:
                dialog.accept()

        open_btn = self._blot_file_open_btn
        open_btn.clicked.connect(close_if_opened)
        self._blot_file_dialog = dialog
        self._retranslate_widget_tree(dialog)
        try:
            dialog.exec()
        finally:
            open_btn.clicked.disconnect(close_if_opened)
            self._blot_file_list.currentItemChanged.disconnect(preview_on_select)
            self._blot_file_preview_canvas = None
            # Hand the list back before the dialog is destroyed.
            self._saved_blots_group.setParent(self)
            self._saved_blots_group.hide()
            self._blot_file_dialog = None
            dialog.deleteLater()

    def _refresh_blot_file_preview(self, item: QListWidgetItem | None) -> None:
        """Draw the selected saved Blot File, images included, in the preview."""
        canvas = getattr(self, "_blot_file_preview_canvas", None)
        if canvas is None:
            return
        canvas.clear_all()
        canvas.setToolTip("")
        if item is None:
            return
        blot_file_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not blot_file_id:
            return
        try:
            data = json.loads(self._blot_file_path(blot_file_id).read_text(encoding="utf-8"))
            if data.get("format") != "wb_blot_file":
                raise ValueError("not a Blot File")
            project = self._project_from_blot_file_data(data.get("project", {}))
            styles = TemplateEngine._decode_text_style_overrides(
                data.get("text_style_overrides", [])
            )
            canvas_state = data.get("canvas_state") or {}
            if canvas_state:
                canvas.restore_state_snapshot(canvas_state, repopulate_scene=False)
            layout = LayoutEngine().compute(project)
            self._apply_text_styles_to_layout(layout, styles)
            hidden = canvas.hidden_text_keys()
            if hidden:
                layout.items = [
                    layout_item
                    for layout_item in layout.items
                    if layout_item.source_ref is None
                    or layout_item.source_ref.key() not in hidden
                ]
            canvas.render(layout, project)
            self._fit_template_preview(canvas)
            QTimer.singleShot(0, lambda: self._fit_template_preview(canvas))
        except Exception as exc:
            canvas.clear_all()
            canvas.setToolTip(f"Unable to preview this Blot File: {exc}")

    # ── Saved template library ────────────────────────────────────────────

    # ── Create template structure ─────────────────────────────────────────

    @staticmethod
    def _make_structure_spin(minimum: int, maximum: int, value: int) -> QSpinBox:
        spin = QSpinBox()
        spin.setRange(minimum, maximum)
        spin.setValue(value)
        return spin

    def _on_create_template(self) -> None:
        dialog = QDialog(self)
        dialog.setWindowTitle("Create Blot Frame Template")
        dialog.setModal(True)
        dialog.setMinimumSize(420, 420)

        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(20, 18, 20, 16)
        outer.setSpacing(14)

        heading = QLabel("Create a new layout")
        heading.setStyleSheet("font-size:14px; font-weight:600; color:#1E3D2F;")
        outer.addWidget(heading)

        form = QFormLayout()
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(18)
        form.setVerticalSpacing(10)
        panels_spin = self._make_structure_spin(1, 15, self._panels_spin.value())
        blots_spin = self._make_structure_spin(1, 15, self._blots_spin.value())
        lanes_spin = self._make_structure_spin(2, 12, self._lanes_spin.value())
        panels_spin.setObjectName("frameTemplatePanelsSpin")
        blots_spin.setObjectName("frameTemplateBlotsSpin")
        lanes_spin.setObjectName("frameTemplateLanesSpin")
        form.addRow("Panels:", panels_spin)
        form.addRow("Blot Frames:", blots_spin)
        form.addRow("Lanes:", lanes_spin)
        outer.addLayout(form)

        preview_label = QLabel("Frame Preview")
        preview_label.setStyleSheet(
            "font-size:12px; font-weight:600; color:#5C7167;"
        )
        outer.addWidget(preview_label)

        preview = _FramePreviewWidget(dialog)
        preview.set_structure(
            panels_spin.value(), blots_spin.value(), lanes_spin.value()
        )
        outer.addWidget(preview, 1)

        def refresh_preview() -> None:
            preview.set_structure(
                panels_spin.value(), blots_spin.value(), lanes_spin.value()
            )

        panels_spin.valueChanged.connect(refresh_preview)
        blots_spin.valueChanged.connect(refresh_preview)
        lanes_spin.valueChanged.connect(refresh_preview)

        buttons = QDialogButtonBox()
        cancel_btn = buttons.addButton(
            QDialogButtonBox.StandardButton.Cancel
        )
        apply_btn = buttons.addButton(
            "Apply Frame", QDialogButtonBox.ButtonRole.AcceptRole
        )
        apply_btn.setObjectName("frameTemplateApplyButton")
        apply_btn.setStyleSheet(_APPLY_BTN_STYLE)
        cancel_btn.clicked.connect(dialog.reject)
        apply_btn.clicked.connect(dialog.accept)
        outer.addWidget(buttons)

        self._retranslate_widget_tree(dialog)
        dialog_result = dialog.exec()
        if dialog_result == QDialog.DialogCode.Accepted:
            self._panels_spin.setValue(panels_spin.value())
            self._blots_spin.setValue(blots_spin.value())
            self._lanes_spin.setValue(lanes_spin.value())
            self._on_apply_structure()

    def _current_condition_targets(self) -> list[tuple[int, int]]:
        if self._project is None:
            return []
        return [
            (panel_index, max(1, panel.blot_slots[0].lane_count))
            for panel_index, panel in enumerate(self._project.panels)
            if panel.blot_slots
        ]

    def _on_create_condition_template(self) -> None:
        """Open the condition-template workflow and apply its model result."""
        targets = self._current_condition_targets()
        if not targets:
            MessageBox.information(
                self,
                "Create Blot Condition Template",
                "No Western panel with detected lanes is available.",
            )
            return

        controller = ConditionTemplateDialogController(
            self,
            targets,
            self._project,
            self._language,
            preview_factory=_ConditionPreviewWidget,
            make_spin=self._make_structure_spin,
            request_custom_ranges=self._request_custom_lane_ranges,
            retranslate=self._retranslate_widget_tree,
        )
        result = controller.exec()
        if result is None:
            return

        self._apply_condition_templates_to_panels(result)

    def _request_custom_lane_ranges(
        self,
        lane_count: int,
        group_count: int,
        defaults: list[tuple[int, int]],
    ) -> list[tuple[int, int]] | None:
        return request_custom_lane_ranges(
            self,
            self._language,
            self._make_structure_spin,
            self._retranslate_widget_tree,
            lane_count,
            group_count,
            defaults,
        )

    @staticmethod
    def _make_custom_condition_table(
        lane_count: int,
        condition_rows: int,
        group_ranges: object,
    ) -> ConditionTable:
        """Compatibility wrapper for the extracted model converter."""
        return make_condition_table(lane_count, condition_rows, group_ranges)

    def _apply_condition_templates_to_panels(
        self,
        panel_settings: list[
            tuple[int, int, int, object]
        ],
    ) -> None:
        if self._project is None or not panel_settings:
            return
        valid_settings = [
            setting
            for setting in panel_settings
            if 0 <= setting[0] < len(self._project.panels)
        ]
        if not valid_settings:
            return

        blot_view_state = self._canvas.capture_blot_view_state()
        self._remember_canvas_undo_state()
        for panel_index, lane_count, condition_rows, group_ranges in valid_settings:
            self._project.panels[panel_index].condition_table = (
                self._make_custom_condition_table(
                    lane_count,
                    condition_rows,
                    group_ranges,
                )
            )

        self._active_table_style = "custom"
        self._project.global_layout.show_condition_table = True
        self._project.global_layout.condition_table_row_height_pt = 13.0
        # Lane names from the measured bands may have been set smaller to fit.
        self._project.global_layout.condition_table_font_size_pt = _DEFAULT_CONDITION_FONT_PT
        self._rebuild_fill_step()
        # Preserve the user's current zoom/pan while the horizontal layout
        # aligns every blot stack below the tallest condition table.
        self._recompute_and_refresh(fit_view=False)
        self._canvas.restore_blot_view_state(blot_view_state)

    # ── Draw band with ROI ────────────────────────────────────────────────

    def _build_apply_roi_step(self) -> _CollapseGroup:
        grp = _CollapseGroup("Step 2: Fill Blot Frames", step_number=2)
        self._selected_slot_lbl = QLabel("Selected target: none")
        self._selected_slot_lbl.hide()

        detection_lbl = QLabel("Detection")
        detection_lbl.setStyleSheet(
            "font-size:12px; font-weight:600; color:#3A4B43; padding:1px;"
        )
        grp.body_layout().addWidget(detection_lbl)

        # Auto | Manual as one segmented pill.
        mode_track = QFrame()
        mode_track.setObjectName("fillModeTrack")
        mode_track.setFixedHeight(36)
        mode_track.setStyleSheet(
            "QFrame#fillModeTrack { background:#E9EEEB; border:none; "
            "border-radius:18px; /* exact */ }"
        )
        mode_row = QHBoxLayout(mode_track)
        mode_row.setContentsMargins(3, 3, 3, 3)
        mode_row.setSpacing(2)
        self._roi_mode_group = QButtonGroup(self)
        self._roi_mode_group.setExclusive(True)
        # Checkable buttons (not radio buttons) so the text can be centred.
        self._auto_detect_radio = QPushButton("Auto")
        self._manual_detect_radio = QPushButton("Manual")
        for button in (self._auto_detect_radio, self._manual_detect_radio):
            button.setCheckable(True)
        self._auto_detect_radio.setChecked(True)
        for button in (self._auto_detect_radio, self._manual_detect_radio):
            button.setObjectName("fillModeSegment")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setFixedHeight(30)
            button.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            button.setStyleSheet(
                "QPushButton#fillModeSegment { background:transparent; color:#3B4A43; "
                "border:none; border-radius:15px; /* exact */ font-size:13px; "
                "padding:0px; }"
                f"QPushButton#fillModeSegment:checked {{ background:{theming.SEGMENT_SOURCE}; "
                f"color:{theming.SEGMENT_TEXT_SOURCE}; font-weight:600; }}"
            )
            self._roi_mode_group.addButton(button)
            mode_row.addWidget(button, 1)
        self._auto_detect_radio.toggled.connect(self._on_roi_fill_mode_changed)
        grp.body_layout().addWidget(mode_track)

        enter_hint = QLabel("select then hit Enter/Return")
        enter_hint.setStyleSheet(
            "font-size:11px; color:#73867D; padding:0 1px 2px 1px;"
        )
        grp.body_layout().addWidget(enter_hint)

        self._auto_disclosure = _InlineDisclosure("Advanced")
        grp.body_layout().addWidget(self._auto_disclosure)

        self._auto_fit_options = QWidget()
        options_layout = QFormLayout(self._auto_fit_options)
        options_layout.setContentsMargins(0, 0, 0, 0)
        options_layout.setHorizontalSpacing(5)
        options_layout.setVerticalSpacing(2)
        self._auto_fit_h_margin = QSpinBox()
        self._auto_fit_h_margin.setRange(0, 200)
        self._auto_fit_h_margin.setValue(DEFAULT_AUTO_FIT_MARGIN_PX)
        self._auto_fit_h_margin.setSingleStep(1)
        self._auto_fit_h_margin.setAccelerated(True)
        self._auto_fit_h_margin.setSuffix(" px")
        self._auto_fit_h_margin.setFixedHeight(28)
        self._auto_fit_h_margin.setStyleSheet(
            "QSpinBox { background:#FFFFFF; border:1px solid #C7D6CE; "
            "border-radius:4px; padding:1px 3px; font-size:12px; }"
        )
        self._auto_fit_h_margin.setToolTip(
            "Membrane kept to the left and right of the bands in each strip, "
            "in pixels of the original image."
        )
        self._auto_fit_v_margin = QSpinBox()
        self._auto_fit_v_margin.setRange(0, 200)
        self._auto_fit_v_margin.setValue(DEFAULT_AUTO_FIT_MARGIN_PX)
        self._auto_fit_v_margin.setSingleStep(1)
        self._auto_fit_v_margin.setAccelerated(True)
        self._auto_fit_v_margin.setSuffix(" px")
        self._auto_fit_v_margin.setFixedHeight(28)
        self._auto_fit_v_margin.setStyleSheet(self._auto_fit_h_margin.styleSheet())
        self._auto_fit_v_margin.setToolTip(
            "Membrane kept above and below the bands in each strip, "
            "in pixels of the original image."
        )
        self._auto_fit_alignment = QComboBox()
        self._auto_fit_alignment.addItem("Auto (Smear-resistant)", "auto")
        self._auto_fit_alignment.addItem("Band Center", "center")
        self._auto_fit_alignment.addItem("Band Top", "top")
        self._auto_fit_alignment.addItem("Band Bottom", "bottom")
        self._auto_fit_alignment.setCurrentIndex(0)
        self._auto_fit_alignment.setParent(self)
        self._auto_fit_alignment.hide()
        self._auto_fit_alignment.setToolTip(
            "Auto uses the more stable band edge when one-sided trailing is detected. "
            "No band pixels are redrawn, stretched, or erased."
        )
        margin_label_style = "font-size:12px; color:#3A4B43; background:transparent;"
        h_margin_lbl = QLabel("H margin")
        h_margin_lbl.setStyleSheet(margin_label_style)
        v_margin_lbl = QLabel("V margin")
        v_margin_lbl.setStyleSheet(margin_label_style)
        options_layout.addRow(h_margin_lbl, self._auto_fit_h_margin)
        options_layout.addRow(v_margin_lbl, self._auto_fit_v_margin)
        self._auto_disclosure.body_layout().addWidget(self._auto_fit_options)
        # The H/V margins are adjusted often enough to be shown from the start.
        self._auto_disclosure.set_expanded(True)

        # Manual: crops drawn by hand can all share the size of the first one,
        # so every blot strip of the figure shows the same area.
        self._same_size_check = QCheckBox("Same-size crops")
        self._same_size_check.setObjectName("sameSizeCropsCheck")
        self._same_size_check.setToolTip(
            "Draw the first crop box; after that a click on any blot places a "
            "box of exactly the same size."
        )
        self._same_size_check.setVisible(False)
        self._same_size_check.toggled.connect(self._on_same_size_crops_toggled)
        grp.body_layout().addWidget(self._same_size_check)
        return grp

    def _on_roi_fill_mode_changed(self, auto_enabled: bool) -> None:
        self._roi_fill_mode = "auto" if auto_enabled else "manual"
        self._auto_fit_review_pending = False
        self._auto_disclosure.setVisible(auto_enabled)
        self._same_size_check.setVisible(not auto_enabled)
        if auto_enabled and self._same_size_check.isChecked():
            self._same_size_check.setChecked(False)
        if self._auto_fit_overlay_handler is not None:
            self._auto_fit_overlay_handler(None)

    def _on_same_size_crops_toggled(self, enabled: bool) -> None:
        if self._same_size_crops_handler is not None:
            self._same_size_crops_handler(bool(enabled))

    def _rebuild_fill_step(self) -> None:
        """Refresh the active target label after project structure changes."""
        self._fill_slot_widgets.clear()
        if self._project is None:
            self._active_slot_ref = None
        elif self._active_slot_ref is not None:
            slot = self._get_slot(
                self._active_slot_ref.panel_idx or -1,
                self._active_slot_ref.slot_idx or -1,
            )
            if slot is None:
                self._active_slot_ref = None
        self._refresh_selected_slot_label()

    # ── Saved blot files ─────────────────────────────────────────────────

    def _build_saved_blot_files_step(self) -> _CollapseGroup:
        grp = _CollapseGroup("Saved Blot Files", step_number=3)
        bl = grp.body_layout()

        self._blot_file_list = QListWidget()
        self._blot_file_list.setMaximumHeight(200)
        self._blot_file_list.setStyleSheet(
            "QListWidget { background:#FFFFFF; border:1px solid #C9B6B6; border-radius:6px; font-size:12px; }"
            "QListWidget::item { padding:2px 4px; }"
            "QListWidget::item:selected { background:#E6CACA; color:#4A2428; }"
        )
        self._blot_file_list.itemClicked.connect(self._on_blot_file_list_clicked)
        self._blot_file_list.itemDoubleClicked.connect(
            lambda item: self._on_rename_blot_file(
                str(item.data(Qt.ItemDataRole.UserRole) or "")
            )
        )
        bl.addWidget(self._blot_file_list)

        open_btn = QPushButton("Open Blot File")
        open_btn.setStyleSheet(_APPLY_BTN_STYLE)
        open_btn.setFixedHeight(36)
        open_btn.clicked.connect(self._on_open_blot_file)
        bl.addWidget(open_btn)
        self._blot_file_open_btn = open_btn

        self._populate_blot_file_list()
        return grp

    def _load_blot_file_summaries(self) -> list[dict]:
        if not USER_BLOT_FILES_DIR.exists():
            return []
        def modified_time(path: Path) -> float:
            try:
                return path.stat().st_mtime
            except OSError:
                return 0.0

        summaries: list[dict] = []
        for path in sorted(USER_BLOT_FILES_DIR.glob("*.json"), key=modified_time, reverse=True):
            try:
                data = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(data, dict) or data.get("format") != "wb_blot_file":
                continue
            summaries.append({
                "id": str(data.get("id") or path.stem),
                "name": str(data.get("name") or path.stem),
                "path": path,
            })
        return summaries

    def _populate_blot_file_list(self) -> None:
        self._blot_file_list.clear()
        for summary in self._load_blot_file_summaries():
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, summary["id"])
            item.setSizeHint(QSize(0, 24))
            self._blot_file_list.addItem(item)
            self._install_blot_file_list_item(item, summary)
        if self._blot_file_list.count():
            self._blot_file_list.setCurrentRow(0)

    def _install_blot_file_list_item(self, item: QListWidgetItem, summary: dict) -> None:
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(6, 0, 4, 0)
        row_layout.setSpacing(4)
        lbl = _TemplateNameLabel(str(summary["name"]), str(summary["id"]))
        lbl.setStyleSheet("font-size:12px; color:#4A2428;")
        lbl.setCursor(Qt.CursorShape.IBeamCursor)
        lbl.setToolTip("Double-click to rename this saved Blot File")
        lbl.doubleClicked.connect(self._on_rename_blot_file)
        row_layout.addWidget(lbl, 1)
        del_btn = QToolButton()
        del_btn.setText("×")
        del_btn.setFixedSize(20, 20)
        del_btn.setToolTip(f'Delete Blot File "{summary["name"]}"')
        del_btn.setStyleSheet(
            "QToolButton { border:1px solid #BCA0A0; border-radius:8px; "
            "background:#FDF8F8; color:#7A5B5B; font-size:12px; }"
            "QToolButton:hover { background:#F0D7D7; color:#8A3B3B; border-color:#C99595; }"
        )
        del_btn.clicked.connect(lambda _=False, bid=summary["id"]: self._on_delete_blot_file(bid))
        row_layout.addWidget(del_btn)
        self._blot_file_list.setItemWidget(item, row_widget)

    def _on_blot_file_list_clicked(self, item: QListWidgetItem) -> None:
        self._blot_file_list.setCurrentItem(item)

    def _on_rename_blot_file(self, blot_file_id: str) -> None:
        if not blot_file_id:
            return
        path = self._blot_file_path(blot_file_id)
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception as exc:
            MessageBox.critical(
                self,
                "Rename Blot File",
                f"Failed to read the Blot File:\n{exc}",
            )
            return
        old_name = str(data.get("name") or blot_file_id)
        new_name, ok = QInputDialog.getText(
            self,
            "Rename Blot File",
            "Blot file name:",
            text=old_name,
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name or new_name == old_name:
            return

        data["name"] = new_name
        USER_BLOT_FILES_DIR.mkdir(parents=True, exist_ok=True)
        fd, staged_value = tempfile.mkstemp(
            prefix=f".{blot_file_id}-rename-",
            suffix=".json",
            dir=str(USER_BLOT_FILES_DIR),
        )
        os.close(fd)
        staged_path = Path(staged_value)
        try:
            staged_path.write_text(json.dumps(data, indent=2), encoding="utf-8")
            json.loads(staged_path.read_text(encoding="utf-8"))
            os.replace(staged_path, path)
        except Exception as exc:
            staged_path.unlink(missing_ok=True)
            MessageBox.critical(
                self,
                "Rename Blot File",
                f"Failed to rename the Blot File:\n{exc}",
            )
            return

        self._populate_blot_file_list()
        self._select_blot_file_id(blot_file_id)

    def _current_blot_file_selection(self) -> str | None:
        current = self._blot_file_list.currentItem()
        if current is None:
            return None
        return str(current.data(Qt.ItemDataRole.UserRole) or "")

    def _blot_file_path(self, blot_file_id: str) -> Path:
        return USER_BLOT_FILES_DIR / f"{blot_file_id}.json"

    def _on_delete_blot_file(self, blot_file_id: str) -> None:
        path = self._blot_file_path(blot_file_id)
        name = blot_file_id
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            name = str(data.get("name") or blot_file_id)
        except Exception:
            pass
        reply = MessageBox.question(
            self,
            "Delete Blot File",
            f'Delete Blot File "{name}"?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if path.exists():
            path.unlink()
        assets_dir = USER_BLOT_FILES_DIR / f"{blot_file_id}_assets"
        if assets_dir.exists() and assets_dir.is_dir():
            shutil.rmtree(assets_dir)
        if self._active_blot_file_id == blot_file_id:
            self._active_blot_file_id = None
        self._populate_blot_file_list()

    def _on_open_blot_file(self) -> None:
        blot_file_id = self._current_blot_file_selection()
        if not blot_file_id:
            MessageBox.warning(self, "Open Blot File", "Select a saved Blot File first.")
            return
        try:
            self._load_blot_file(blot_file_id)
        except Exception as exc:
            MessageBox.critical(self, "Open Blot File", f"Failed:\n{exc}")

    def _load_blot_file(self, blot_file_id: str) -> None:
        path = self._blot_file_path(blot_file_id)
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("format") != "wb_blot_file":
            raise ValueError(f"Not a blot file: {blot_file_id!r}")
        self._project = self._project_from_blot_file_data(data.get("project", {}))
        self._show_exact_crops_of_older_blot_file(self._project)
        self._active_blot_file_id = blot_file_id
        self._active_template_id = str(data.get("active_template_id") or self._project.template_type or "normal_wb")
        self._active_table_style = str(data.get("active_table_style") or "none")
        self._text_style_overrides = TemplateEngine._decode_text_style_overrides(
            data.get("text_style_overrides", [])
        )
        self._canvas.restore_state_snapshot(data.get("canvas_state", {}), repopulate_scene=False)
        if self._project.panels:
            for spin, val in [
                (self._panels_spin, len(self._project.panels)),
                (self._blots_spin, len(self._project.panels[0].blot_slots)),
                (
                    self._lanes_spin,
                    self._project.panels[0].blot_slots[0].lane_count
                    if self._project.panels[0].blot_slots else 4,
                ),
            ]:
                spin.blockSignals(True)
                spin.setValue(val)
                spin.blockSignals(False)
        self._active_slot_ref = None
        self._rebuild_fill_step()
        self._recompute_and_refresh()
        self._select_blot_file_id(blot_file_id)

    # ── The figure inside an experiment file ──────────────────────────────

    def saved_state(self) -> dict | None:
        """The figure as plain data, for an experiment file; None when the page is empty."""
        if self._project is None:
            return None
        return {
            "active_template_id": self._active_template_id,
            "active_table_style": self._active_table_style,
            "project": asdict(self._project),
            "canvas_state": self._canvas.state_snapshot(),
            "text_style_overrides": TemplateEngine._encode_text_style_overrides(
                self._text_style_overrides
            ),
        }

    def restore_saved_state(self, state: dict | None) -> None:
        """Show the figure ``saved_state`` gave (None: an empty page)."""
        self._on_reset_figure()
        if not isinstance(state, dict) or not isinstance(state.get("project"), dict):
            return
        self._project = self._project_from_blot_file_data(state["project"])
        self._active_template_id = str(
            state.get("active_template_id") or self._project.template_type or "normal_wb"
        )
        self._active_table_style = str(state.get("active_table_style") or "none")
        self._text_style_overrides = TemplateEngine._decode_text_style_overrides(
            state.get("text_style_overrides", [])
        )
        self._canvas.restore_state_snapshot(state.get("canvas_state", {}), repopulate_scene=False)
        if self._project.panels:
            slots = self._project.panels[0].blot_slots
            for spin, value in (
                (self._panels_spin, len(self._project.panels)),
                (self._blots_spin, len(slots)),
                (self._lanes_spin, slots[0].lane_count if slots else 4),
            ):
                spin.blockSignals(True)
                spin.setValue(value)
                spin.blockSignals(False)
        # The figure of the experiment is there: nothing is built in its place.
        self._measured_figure_offered = True
        # Drawn while the workspace may be hidden: fitted when it is next shown.
        self._fit_when_shown = True
        self._rebuild_fill_step()
        self._recompute_and_refresh()
        if self._project.panels:
            self.go_to_step(2)

    @staticmethod
    def _show_exact_crops_of_older_blot_file(project: FigureProject) -> None:
        """Strips of a Blot File saved before 0.5 fill their frames again.

        Those files hold each strip rounded to whole pixels, which no longer
        has the proportions of its frame: the strip stood a little short of
        the frame on two sides.  Where the saved image file still gives
        exactly the saved pixels, the strip is drawn from the image file and
        its crop box instead; the next save stores it in the new form.
        """
        from PySide6.QtGui import QImage

        from core.export_engine import _crop_qimage

        for panel in project.panels:
            for slot in panel.blot_slots:
                if (
                    not slot.preserve_image_aspect
                    or slot.saved_preview_view is not None
                    or slot.bounding_box is None
                    or not slot.saved_preview_path
                    or not Path(slot.saved_preview_path).exists()
                    or not slot.source_image_path
                    or not Path(slot.source_image_path).exists()
                ):
                    continue
                saved = QImage(slot.saved_preview_path)
                again = _crop_qimage(
                    slot.source_image_path,
                    slot.bounding_box.to_dict(),
                    slot.image_transform,
                    geometry_transform=slot.geometry_transform,
                )
                if saved.isNull() or again.isNull():
                    continue
                gray = QImage.Format.Format_Grayscale8
                if saved.convertToFormat(gray) == again.convertToFormat(gray):
                    slot.saved_preview_path = ""

    def _select_blot_file_id(self, blot_file_id: str) -> None:
        for row in range(self._blot_file_list.count()):
            item = self._blot_file_list.item(row)
            if str(item.data(Qt.ItemDataRole.UserRole)) == blot_file_id:
                self._blot_file_list.setCurrentItem(item)
                return

    @staticmethod
    def _project_from_blot_file_data(data: dict) -> FigureProject:
        base_gl = GlobalLayout()
        gl_raw = data.get("global_layout", {})
        gl = GlobalLayout(**{k: v for k, v in gl_raw.items() if hasattr(base_gl, k)})
        panels: list[Panel] = []
        for pd in data.get("panels", []):
            blots: list[BlotSlot] = []
            for bd in pd.get("blot_slots", []):
                bbox = bd.get("bounding_box")
                slot = BlotSlot(
                    label=str(bd.get("label", "IB: Protein")),
                    mw_marker=str(bd.get("mw_marker", "50 kDa")),
                    source_image_path=str(bd.get("source_image_path", "")),
                    bounding_box=ImageBBox.from_dict(bbox) if isinstance(bbox, dict) else None,
                    lane_count=int(bd.get("lane_count", 4)),
                    lane_rois=[
                        LaneROI(
                            lane_index=int(lr.get("lane_index", idx)),
                            x_offset=float(lr.get("x_offset", 0.0)),
                            width=float(lr.get("width", 1.0)),
                        )
                        for idx, lr in enumerate(bd.get("lane_rois", []))
                        if isinstance(lr, dict)
                    ],
                    # Files saved by old versions marked Auto-Fit strips with
                    # per-lane crops; they are shown from their one crop box now.
                    preserve_image_aspect=bool(
                        bd.get("preserve_image_aspect", bd.get("lane_crops"))
                    ),
                    display_width_pt=bd.get("display_width_pt"),
                    display_height_pt=bd.get("display_height_pt"),
                    image_transform=dict(bd.get("image_transform")) if isinstance(bd.get("image_transform"), dict) else None,
                    geometry_transform=dict(bd.get("geometry_transform")) if isinstance(bd.get("geometry_transform"), dict) else None,
                    saved_preview_path=str(bd.get("saved_preview_path", "")),
                    saved_preview_view=(
                        [float(value) for value in bd["saved_preview_view"]]
                        if isinstance(bd.get("saved_preview_view"), list)
                        and len(bd["saved_preview_view"]) == 4 else None
                    ),
                )
                if not slot.lane_rois:
                    slot.reset_equal_lanes()
                blots.append(slot)
            ct = None
            ct_data = pd.get("condition_table")
            if isinstance(ct_data, dict):
                ct = ConditionTable(
                    headers=list(ct_data.get("headers", [])),
                    rows=[list(row) for row in ct_data.get("rows", [])],
                )
            panels.append(Panel(
                panel_letter=str(pd.get("panel_letter", "A")),
                title=str(pd.get("title", "")),
                blot_slots=blots,
                condition_table=ct,
            ))
        return FigureProject(
            template_type=str(data.get("template_type", "normal_wb")),
            global_layout=gl,
            panels=panels,
            metadata=dict(data.get("metadata", {})),
        )

    def _refresh_selected_slot_label(self) -> None:
        if self._active_slot_ref is None or self._active_slot_ref.panel_idx is None or self._active_slot_ref.slot_idx is None:
            self._selected_slot_lbl.setText(tr("Selected target: none", self._language))
            self._update_roi_step_visibility()
            return
        slot = self._get_slot(self._active_slot_ref.panel_idx, self._active_slot_ref.slot_idx)
        if slot is None:
            self._selected_slot_lbl.setText(tr("Selected target: none", self._language))
            self._update_roi_step_visibility()
            return
        panel_label = ""
        if self._project is not None and len(self._project.panels) > 1:
            panel = self._project.panels[self._active_slot_ref.panel_idx]
            panel_label = f"Panel {panel.panel_letter} - "
        target = f"{panel_label}[{self._active_slot_ref.slot_idx + 1}] {slot.label}"
        self._selected_slot_lbl.setText(tr("Selected target: {target}", self._language, target=target))
        self._update_roi_step_visibility()

    def _update_roi_step_visibility(self) -> None:
        has_structured_slot = (
            self._active_slot_ref is not None
            and self._active_slot_ref.panel_idx is not None
            and self._active_slot_ref.slot_idx is not None
        )
        has_floating_slot = bool(self._canvas.selected_overlay_blot_items())
        has_target = has_structured_slot or has_floating_slot
        self._fill_group.setVisible(True)
        self._fill_group.set_expanded(has_target)

    def _on_canvas_blot_selected(self, ref: SourceRef) -> None:
        if ref.panel_idx is None or ref.slot_idx is None:
            return
        self._active_slot_ref = ref
        self._refresh_selected_slot_label()
        self._on_canvas_selection_changed()
        if self._current_step == 1:
            # Picking a frame is the start of filling it.
            self.go_to_step(2)

    def _on_canvas_blot_selection_cleared(self) -> None:
        self._active_slot_ref = None
        self._refresh_selected_slot_label()
        self._on_canvas_selection_changed()

    def _on_add_blot_frame(self) -> None:
        default_lane_count = max(1, int(self._lanes_spin.value()))
        lane_count, accepted = QInputDialog.getInt(
            self,
            "Add Extra Blot Frame",
            "Lane number:",
            default_lane_count,
            1,
            24,
            1,
        )
        if not accepted:
            return
        item = self._canvas.add_overlay_blot_frame(lane_count)
        item.setFocus()
        self._active_slot_ref = None
        self._selected_slot_lbl.setText(tr("Selected target: added blot frame", self._language))
        self._update_roi_step_visibility()
        self._on_canvas_selection_changed()

    def _on_canvas_view_interacted(self) -> None:
        if self._focus_requested is not None:
            self._focus_requested()

    def apply_roi_to_selected_slot(self) -> bool:
        if self._roi_fill_mode == "auto":
            applied = self._auto_fit_active_roi_to_selected_slot()
        else:
            if self._auto_fit_overlay_handler is not None:
                self._auto_fit_overlay_handler(None)
            applied = self._apply_manual_roi_to_selected_slot()
        return applied

    def _apply_manual_roi_to_selected_slot(self) -> bool:
        floating_blots = self._canvas.selected_overlay_blot_items()
        if floating_blots:
            return self._on_use_active_image_roi_for_overlay(floating_blots)

        ref = self._active_slot_ref
        if ref is None:
            refs = self._canvas.selected_blot_refs()
            ref = refs[0] if refs else None
        if ref is None or ref.panel_idx is None or ref.slot_idx is None:
            MessageBox.warning(
                self,
                "No Target",
                "Select a Blot Frame in the preview before pressing Enter/Return.",
            )
            return False
        return self._on_use_active_image_roi(ref.panel_idx, ref.slot_idx)

    def _selected_auto_fit_target(
        self,
    ) -> tuple[list, SourceRef | None, int] | None:
        floating_blots = self._canvas.selected_overlay_blot_items()
        if floating_blots:
            return (
                floating_blots,
                None,
                max(1, int(getattr(floating_blots[0], "lane_count", 1))),
            )

        ref = self._active_slot_ref
        if ref is None:
            refs = self._canvas.selected_blot_refs()
            ref = refs[0] if refs else None
        if ref is None or ref.panel_idx is None or ref.slot_idx is None:
            MessageBox.warning(
                self,
                "No Target",
                "Select a Blot Frame in the preview before pressing Enter/Return.",
            )
            return None
        slot = self._get_slot(ref.panel_idx, ref.slot_idx)
        if slot is None:
            MessageBox.warning(
                self,
                "No Blot Frame",
                "Build the figure first, then select a Blot Frame.",
            )
            return None
        return [], ref, max(1, int(slot.lane_count))

    def _auto_fit_active_roi_to_selected_slot(self) -> bool:
        target = self._selected_auto_fit_target()
        if target is None:
            return False
        floating_blots, ref, expected_lane_count = target
        if self._auto_fit_detection_handler is None:
            MessageBox.warning(
                self,
                "Band Auto-Fit",
                "The active WB image detector is not connected.",
            )
            return False

        source = self._auto_fit_detection_handler(
            expected_lane_count,
            self._auto_fit_review_pending,
        )
        error = source.get("error")
        if error:
            MessageBox.warning(self, "Band Auto-Fit", str(error))
            return False

        image_path = str(source.get("image_path", ""))
        search_roi = source.get("roi")
        detections = source.get("auto_detections")
        image_size = source.get("image_size")
        if (
            not image_path
            or search_roi is None
            or not isinstance(detections, list)
            or not detections
        ):
            metadata = source.get("metadata")
            detail = ""
            if isinstance(metadata, dict):
                detail = str(metadata.get("message") or metadata.get("failure_stage") or "")
            MessageBox.warning(
                self,
                "Nothing Detected",
                f"No bands were found inside the box.\n\n{detail}" if detail
                else "No bands were found inside the box.",
            )
            return False

        if isinstance(image_size, QSizeF):
            image_width = int(round(image_size.width()))
            image_height = int(round(image_size.height()))
        else:
            from PIL import Image
            with Image.open(image_path) as image:
                image_width, image_height = image.size

        try:
            result = calculate_band_auto_fit(
                detections,
                search_roi=search_roi,
                image_width=image_width,
                image_height=image_height,
                horizontal_margin_px=self._auto_fit_h_margin.value(),
                vertical_margin_px=self._auto_fit_v_margin.value(),
                alignment=str(self._auto_fit_alignment.currentData() or "auto"),
                expected_lane_count=expected_lane_count,
            )
        except (TypeError, ValueError) as exc:
            MessageBox.warning(self, "Band Auto-Fit", str(exc))
            return False

        crop = result.crop_box
        crop_rect = QRectF(crop.x, crop.y, crop.w, crop.h)
        if self._auto_fit_overlay_handler is not None:
            self._auto_fit_overlay_handler(crop_rect)

        reused_review = bool(source.get("reused")) and self._auto_fit_review_pending
        if result.low_confidence and not reused_review:
            self._auto_fit_review_pending = True
            MessageBox.warning(
                self,
                "Low-confidence detection",
                "Detection confidence is low. Review or resize the orange band boxes, "
                "then press Enter/Return again to confirm this crop.",
            )
            return False

        transform = source.get("image_transform")
        image_transform = dict(transform) if isinstance(transform, dict) else None
        geometry_value = source.get("geometry_transform")
        geometry_transform = (
            dict(geometry_value) if isinstance(geometry_value, dict) else None
        )
        if geometry_transform_from_dict(geometry_transform).is_identity():
            # Preserve the legacy identity representation while retaining all
            # non-identity presentation geometry with its presentation crop.
            geometry_transform = None
        roi = crop.to_dict()
        crop_aspect_ratio = crop.w / crop.h
        blot_view_state = self._canvas.capture_blot_view_state()
        self._remember_canvas_undo_state()
        if floating_blots:
            for item in floating_blots:
                frame_width = item.rect().width()
                item.resize_to_local_size(
                    frame_width,
                    frame_width / crop_aspect_ratio,
                )
                item.image_path = image_path
                item.roi = dict(roi)
                item.transform = dict(image_transform or {})
                item.geometry_transform = dict(geometry_transform or {})
                item.preserve_aspect = True
                item.update()
            self._canvas.viewport().update()
        elif ref is not None and ref.panel_idx is not None and ref.slot_idx is not None:
            slot = self._get_slot(ref.panel_idx, ref.slot_idx)
            if slot is None:
                return False
            slot.source_image_path = image_path
            slot.bounding_box = crop
            slot.fit_box = crop
            slot.image_transform = image_transform
            slot.geometry_transform = geometry_transform
            slot.preserve_image_aspect = True
            slot.saved_preview_path = ""
            frame = self._canvas._blot_frames.get(ref.key())
            if frame is not None:
                frame_width_pt = scene_to_pt(frame.rect().width())
                slot.display_height_pt = frame_width_pt / crop_aspect_ratio
                # The strips of the figure are shown at one height: shorter
                # crops are widened vertically to match the tallest strip.
                self._level_strip_heights(frame_width_pt)
            # Keep lane definitions and frame width unchanged. Only Auto-Fit
            # height follows the tight crop so contain-scaling fills the frame.
            self._rebuild_fill_step()
            self._recompute_and_refresh(fit_view=False)
            self._canvas.restore_blot_view_state(blot_view_state)

        self._auto_fit_review_pending = False
        if result.margin_clipped:
            MessageBox.information(
                self,
                "Band Auto-Fit",
                "The Blot Frame was filled successfully. Part of the requested margin "
                "was clipped by the source-image boundary.",
            )
        return True

    def _level_strip_heights(self, default_width_pt: float) -> None:
        """Give the blot frames of the whole figure one height, without stretching.

        Every panel counts, not each panel for itself: in a figure of several
        panels the frames stand side by side and are compared with each other.
        The tallest filled strip sets the height.  Shorter strips get more
        membrane above and below, and frames that are still empty take the
        same height, so that all frames of the figure have one size.  A frame
        filled by hand from a drawn region keeps the size it was given.
        """
        if self._project is None:
            return
        every_slot = [slot for panel in self._project.panels for slot in panel.blot_slots]
        slots = [
            slot
            for slot in every_slot
            if slot.source_image_path
            and slot.bounding_box is not None
            and slot.preserve_image_aspect
        ]
        if not slots:
            return
        strips = []
        for slot in slots:
            # Always start from the crop as chosen, so the figure can also get
            # shorter again when its tallest strip is re-fitted more tightly.
            box = slot.fit_box or slot.bounding_box
            strips.append({
                "crop": (box.x, box.y, box.w, box.h),
                "frame_width": float(slot.display_width_pt or default_width_pt),
                "image_height": self._presentation_image_height(slot),
            })
        fitted_strips = equalize_strip_heights(strips)
        for slot, fitted in zip(slots, fitted_strips):
            x, y, w, h = fitted["crop"]
            current = slot.bounding_box
            if (
                abs(h - current.h) > 1e-6 or abs(y - current.y) > 1e-6
                or abs(x - current.x) > 1e-6 or abs(w - current.w) > 1e-6
            ):
                slot.bounding_box = ImageBBox(x, y, w, h)
                slot.saved_preview_path = ""
        height = max(fitted["frame_height"] for fitted in fitted_strips)
        if height <= 0:
            return
        fitted_ids = {id(slot) for slot in slots}
        for slot in every_slot:
            # A strip whose image is too short to be grown that far keeps its
            # proportions inside the frame; the frame itself has the one height.
            if id(slot) in fitted_ids or not slot.source_image_path:
                slot.display_height_pt = height

    @staticmethod
    def _presentation_image_height(slot: BlotSlot) -> float | None:
        """Height of the slot's source image as displayed (after rotate/flip)."""
        try:
            from PIL import Image

            with Image.open(slot.source_image_path) as image:
                width, height = image.size
            transform = geometry_transform_from_dict(slot.geometry_transform)
            if not transform.is_identity():
                _matrix, (_out_w, out_h) = transform.affine(width, height)
                return float(out_h)
            return float(height)
        except Exception:
            return None

    @staticmethod
    def _lane_rois_for_crop(
        source_centers_x: tuple[float, ...],
        crop: ImageBBox,
    ) -> list[LaneROI]:
        """Keep condition cells centred over lanes in a continuous crop."""
        if crop.w <= 0 or not source_centers_x:
            return []
        centers = [
            min(1.0, max(0.0, (float(center) - crop.x) / crop.w))
            for center in source_centers_x
        ]
        if len(centers) >= 2:
            spacings = [
                right - left
                for left, right in zip(centers, centers[1:])
                if right - left > 1e-6
            ]
            width = median(spacings) if spacings else 1.0 / len(centers)
        else:
            width = 1.0
        width = min(1.0, max(1e-6, width))
        rois: list[LaneROI] = []
        for index, center in enumerate(centers):
            half_width = min(width / 2.0, center, 1.0 - center)
            half_width = max(5e-7, half_width)
            left = max(0.0, center - half_width)
            right = min(1.0, center + half_width)
            rois.append(LaneROI(
                lane_index=index,
                x_offset=round(left, 8),
                width=round(max(1e-6, right - left), 8),
            ))
        return rois

    def _active_image_roi_payload(
        self,
    ) -> tuple[str, dict[str, float], dict | None, dict | None] | None:
        if self._active_image_provider is None:
            MessageBox.warning(self, "No Active Image", "The main WB image viewer is not connected.")
            return None

        source = self._active_image_provider()
        error = source.get("error")
        if error:
            MessageBox.warning(self, "No Active ROI", str(error))
            return None

        image_path = str(source.get("image_path", ""))
        roi = source.get("roi")
        if not image_path or roi is None:
            MessageBox.warning(self, "No Active ROI", "Draw a box on the blot image first.")
            return None

        image_transform = source.get("image_transform")
        transform = dict(image_transform) if isinstance(image_transform, dict) else None
        geometry_value = source.get("geometry_transform")
        geometry_transform = (
            dict(geometry_value) if isinstance(geometry_value, dict) else None
        )
        return (
            image_path,
            {
                "x": float(roi.x()),
                "y": float(roi.y()),
                "w": float(roi.width()),
                "h": float(roi.height()),
            },
            transform,
            geometry_transform,
        )

    def _on_use_active_image_roi_for_overlay(self, items: list) -> bool:
        payload = self._active_image_roi_payload()
        if payload is None:
            return False
        image_path, roi, transform, geometry_transform = payload
        self._remember_canvas_undo_state()
        for item in items:
            item.image_path = image_path
            item.roi = dict(roi)
            item.transform = dict(transform or {})
            item.geometry_transform = dict(geometry_transform or {})
            item.preserve_aspect = False
            item.update()
        self._canvas.viewport().update()
        return True

    def _on_use_active_image_roi(self, pi: int, si: int) -> bool:
        slot = self._get_slot(pi, si)
        if slot is None:
            MessageBox.warning(
                self,
                "No Blot Frame",
                "Build the figure first, then select a Blot Frame.",
            )
            return False
        payload = self._active_image_roi_payload()
        if payload is None:
            return False
        image_path, roi, image_transform, geometry_transform = payload

        blot_view_state = self._canvas.capture_blot_view_state()
        self._remember_canvas_undo_state()
        was_auto_fitted = bool(slot.preserve_image_aspect)
        slot.source_image_path = image_path
        slot.bounding_box = ImageBBox(
            x=roi["x"],
            y=roi["y"],
            w=roi["w"],
            h=roi["h"],
        )
        slot.fit_box = ImageBBox(x=roi["x"], y=roi["y"], w=roi["w"], h=roi["h"])
        slot.image_transform = image_transform
        slot.geometry_transform = geometry_transform
        slot.saved_preview_path = ""
        # Preserve lane_count, lane_rois, display width and all canvas offsets.
        # A frame that still has its layout size keeps it: the selected ROI only
        # changes the pixels inside the frame.  A frame whose height was set by
        # an earlier Auto-Fit no longer has a size the user chose, so stretching
        # a manual ROI into it would distort the blot; there the height follows
        # the ROI's proportions, like Auto-Fit, and the panel is re-levelled.
        frame = self._canvas._blot_frames.get((pi, si, None, None, None, "blot"))
        if was_auto_fitted and frame is not None and roi["w"] > 0 and roi["h"] > 0:
            frame_width_pt = scene_to_pt(frame.rect().width())
            slot.preserve_image_aspect = True
            slot.display_height_pt = frame_width_pt * roi["h"] / roi["w"]
            self._level_strip_heights(frame_width_pt)
        else:
            slot.preserve_image_aspect = False

        self._rebuild_fill_step()
        self._recompute_and_refresh(fit_view=False)
        self._canvas.restore_blot_view_state(blot_view_state)
        return True

    # ── Step 4: Export ────────────────────────────────────────────────────

    def _build_export_step(self) -> _CollapseGroup:
        grp = _CollapseGroup("Export Figure", step_number=4)
        bl = grp.body_layout()

        formats_row = QHBoxLayout()
        formats_row.setContentsMargins(0, 0, 0, 0)
        formats_row.setSpacing(5)

        self._export_pdf_btn = QPushButton("PDF")
        self._export_pdf_btn.setObjectName("exportFormatButton")
        self._export_pdf_btn.setFixedHeight(32)
        self._export_pdf_btn.setStyleSheet(_SECONDARY_EXPORT_BTN_STYLE)
        self._export_pdf_btn.setToolTip("Export Figure as PDF")
        self._export_pdf_btn.clicked.connect(self._on_export_pdf)
        formats_row.addWidget(self._export_pdf_btn)

        self._export_tiff_btn = QPushButton("TIFF")
        self._export_tiff_btn.setObjectName("exportFormatButton")
        self._export_tiff_btn.setFixedHeight(32)
        self._export_tiff_btn.setStyleSheet(_SECONDARY_EXPORT_BTN_STYLE)
        self._export_tiff_btn.setToolTip("Export Figure as TIFF")
        self._export_tiff_btn.clicked.connect(self._on_export_tiff)
        formats_row.addWidget(self._export_tiff_btn)

        self._export_pptx_btn = QPushButton("PPTX")
        self._export_pptx_btn.setObjectName("exportFormatButton")
        self._export_pptx_btn.setFixedHeight(32)
        self._export_pptx_btn.setStyleSheet(_SECONDARY_EXPORT_BTN_STYLE)
        self._export_pptx_btn.setToolTip("Export Figure as PPTX")
        if not PPTX_AVAILABLE:
            self._export_pptx_btn.setEnabled(False)
            self._export_pptx_btn.setToolTip(
                "python-pptx is not installed.\n"
                "Run:  pip install python-pptx"
            )
        self._export_pptx_btn.clicked.connect(self._on_export_pptx)
        formats_row.addWidget(self._export_pptx_btn)
        bl.addLayout(formats_row)

        if not PPTX_AVAILABLE:
            note = QLabel(
                "PPTX export requires python-pptx.\n"
                "pip install python-pptx"
            )
            note.setStyleSheet("color:#A66; font-size:12px;")
            bl.addWidget(note)

        for button in (self._export_pdf_btn, self._export_tiff_btn, self._export_pptx_btn):
            button.setFixedHeight(34)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
        return grp

    # ── Canvas annotation toolbar ─────────────────────────────────────────

    def _on_save_template(self) -> bool:
        if self._project is None:
            MessageBox.warning(
                self, "No Figure",
                "Build the figure first: choose Use Measured Bands or New Blot Frames.",
            )
            return False
        active_template_id = self._active_template_id
        active_template = None
        can_update_current = bool(
            active_template_id and not TemplateEngine.is_builtin(active_template_id)
        )
        if can_update_current:
            try:
                active_template = TemplateEngine.get_template(active_template_id)
            except KeyError:
                can_update_current = False

        choice = QMessageBox(self)
        choice.setWindowTitle("Save Figure Template")
        choice.setText("How would you like to save this Figure Template?")
        if can_update_current and active_template is not None:
            choice.setInformativeText(
                f'Choose whether to create a new Figure Template or update "{active_template.display_name}".'
            )
        else:
            choice.setInformativeText(
                "Update Current Figure Template is available after applying an item from Saved Templates."
            )
        new_btn = choice.addButton(
            "Save as New Figure Template",
            QMessageBox.ButtonRole.AcceptRole,
        )
        current_btn = choice.addButton(
            "Update Current Figure Template",
            QMessageBox.ButtonRole.ActionRole,
        )
        current_btn.setEnabled(can_update_current)
        choice.addButton(QMessageBox.StandardButton.Cancel)
        self._retranslate_widget_tree(choice)
        choice.exec()

        clicked = choice.clickedButton()
        if clicked is current_btn and active_template_id:
            return self._save_to_current_template(active_template_id)
        if clicked is new_btn:
            return self._save_as_new_template()
        return False

    def _save_as_new_template(self) -> bool:
        name, ok = QInputDialog.getText(
            self, "Save Figure Template", "Figure Template name:",
        )
        if not ok or not name.strip():
            return False
        name = name.strip()
        try:
            overlay_data = self._canvas.overlay_items_as_json_data()
            canvas_state = self._canvas.state_snapshot()
            TemplateEngine.save_user_template(
                name,
                self._project,
                overlay_data,
                canvas_state=canvas_state,
                text_style_overrides=self._text_style_overrides,
            )
            self._populate_template_list()
            MessageBox.information(
                self, "Figure Template Saved",
                f'Figure Template \u201c{name}\u201d was added to Saved Templates.',
            )
            return True
        except Exception as exc:
            MessageBox.critical(self, "Save Figure Template", f"Failed:\n{exc}")
            return False

    def _save_to_current_template(self, template_id: str) -> bool:
        try:
            tmpl = TemplateEngine.get_template(template_id)
            overlay_data = self._canvas.overlay_items_as_json_data()
            canvas_state = self._canvas.state_snapshot()
            TemplateEngine.update_user_template(
                template_id,
                self._project,
                overlay_data,
                canvas_state=canvas_state,
                text_style_overrides=self._text_style_overrides,
            )
            self._populate_template_list()
            self._select_template_id(template_id)
            MessageBox.information(
                self, "Figure Template Saved",
                f'Figure Template \u201c{tmpl.display_name}\u201d updated.',
            )
            return True
        except Exception as exc:
            MessageBox.critical(self, "Save Figure Template", f"Failed:\n{exc}")
            return False

    def _on_save_blot_file(self) -> bool:
        if self._project is None:
            MessageBox.warning(
                self,
                "No Figure",
                "Build the figure first: choose Use Measured Bands or New Blot Frames.",
            )
            return False

        active_blot_file_id = self._active_blot_file_id
        active_name = None
        can_update_current = bool(active_blot_file_id and self._blot_file_path(active_blot_file_id).exists())
        if can_update_current and active_blot_file_id:
            try:
                data = json.loads(self._blot_file_path(active_blot_file_id).read_text(encoding="utf-8"))
                active_name = str(data.get("name") or active_blot_file_id)
            except Exception:
                can_update_current = False

        choice = QMessageBox(self)
        choice.setWindowTitle("Save Blot File")
        choice.setText("How would you like to save this Blot File?")
        if can_update_current and active_name:
            choice.setInformativeText(
                f'Choose whether to create a new Blot File or update "{active_name}".'
            )
        else:
            choice.setInformativeText(
                "Update Current Blot File is available after opening a saved Blot File."
            )
        new_btn = choice.addButton(
            "Save as New Blot File",
            QMessageBox.ButtonRole.AcceptRole,
        )
        current_btn = choice.addButton(
            "Update Current Blot File",
            QMessageBox.ButtonRole.ActionRole,
        )
        current_btn.setEnabled(can_update_current)
        choice.addButton(QMessageBox.StandardButton.Cancel)
        self._retranslate_widget_tree(choice)
        choice.exec()

        clicked = choice.clickedButton()
        if clicked is current_btn and active_blot_file_id:
            return self._save_to_current_blot_file(active_blot_file_id)
        if clicked is new_btn:
            return self._save_as_new_blot_file()
        return False

    def _save_as_new_blot_file(self) -> bool:
        name, ok = QInputDialog.getText(
            self,
            "Save Blot File",
            "Blot File name:",
        )
        if not ok or not name.strip():
            return False
        name = name.strip()
        slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") or "blot_file"
        blot_file_id = f"blot_{slug}_{int(time.time())}"
        try:
            self._write_blot_file(blot_file_id, name)
            self._active_blot_file_id = blot_file_id
            self._populate_blot_file_list()
            self._select_blot_file_id(blot_file_id)
            MessageBox.information(
                self,
                "Blot File Saved",
                f'Blot file "{name}" saved and added to the Saved Blot Files section.',
            )
            return True
        except Exception as exc:
            MessageBox.critical(self, "Save Blot File", f"Failed:\n{exc}")
            return False

    def _save_to_current_blot_file(self, blot_file_id: str) -> bool:
        try:
            path = self._blot_file_path(blot_file_id)
            data = json.loads(path.read_text(encoding="utf-8"))
            name = str(data.get("name") or blot_file_id)
            self._write_blot_file(blot_file_id, name, created=str(data.get("created", time.strftime("%Y-%m-%d"))))
            self._populate_blot_file_list()
            self._select_blot_file_id(blot_file_id)
            MessageBox.information(
                self,
                "Blot File Saved",
                f'Blot file "{name}" updated.',
            )
            return True
        except Exception as exc:
            MessageBox.critical(self, "Save Blot File", f"Failed:\n{exc}")
            return False

    def _write_blot_file(
        self,
        blot_file_id: str,
        name: str,
        *,
        created: str | None = None,
    ) -> None:
        if self._project is None:
            raise ValueError("No project to save.")
        USER_BLOT_FILES_DIR.mkdir(parents=True, exist_ok=True)
        project_data = asdict(self._project)
        canvas_state = self._canvas.state_snapshot()
        assets_dir, staging_dir = self._copy_blot_file_assets(
            blot_file_id,
            project_data,
            canvas_state,
        )
        payload = {
            "format": "wb_blot_file",
            "version": 2,
            "id": blot_file_id,
            "name": name,
            "created": created or time.strftime("%Y-%m-%d"),
            "active_template_id": self._active_template_id,
            "active_table_style": self._active_table_style,
            "project": project_data,
            "canvas_state": canvas_state,
            "text_style_overrides": TemplateEngine._encode_text_style_overrides(
                self._text_style_overrides
            ),
        }
        payload_text = json.dumps(payload, indent=2)
        target_path = self._blot_file_path(blot_file_id)
        backup_dir = staging_dir.with_name(f"{staging_dir.name}-previous")
        fd, staged_json_value = tempfile.mkstemp(
            prefix=f".{blot_file_id}-",
            suffix=".json",
            dir=str(USER_BLOT_FILES_DIR),
        )
        os.close(fd)
        staged_json = Path(staged_json_value)
        try:
            staged_json.write_text(payload_text, encoding="utf-8")
            json.loads(staged_json.read_text(encoding="utf-8"))
            if assets_dir.exists():
                os.replace(assets_dir, backup_dir)
            try:
                os.replace(staging_dir, assets_dir)
                os.replace(staged_json, target_path)
            except Exception:
                if assets_dir.exists():
                    shutil.rmtree(assets_dir)
                if backup_dir.exists():
                    os.replace(backup_dir, assets_dir)
                raise
            if backup_dir.exists():
                shutil.rmtree(backup_dir, ignore_errors=True)
            if self._active_blot_file_id == blot_file_id:
                self._rebase_live_blot_asset_paths(project_data, canvas_state)
        finally:
            if staged_json.exists():
                staged_json.unlink()
            if staging_dir.exists():
                shutil.rmtree(staging_dir)
            if backup_dir.exists() and not assets_dir.exists():
                os.replace(backup_dir, assets_dir)

    def _copy_blot_file_assets(
        self,
        blot_file_id: str,
        project_data: dict,
        canvas_state: dict,
    ) -> tuple[Path, Path]:
        assets_dir = USER_BLOT_FILES_DIR / f"{blot_file_id}_assets"
        USER_BLOT_FILES_DIR.mkdir(parents=True, exist_ok=True)
        # Loaded blot files read their images from assets_dir itself. Copy every
        # source into an isolated directory before replacing any live image_N;
        # otherwise renumbering frames can overwrite a source not yet copied.
        staging_dir = Path(tempfile.mkdtemp(
            prefix=f".{blot_file_id}_assets-",
            dir=str(USER_BLOT_FILES_DIR),
        ))
        copied: dict[str, str] = {}

        def copy_path(path_value) -> str:
            if not path_value:
                return ""
            source = Path(str(path_value)).expanduser()
            if not source.exists() or not source.is_file():
                raise FileNotFoundError(
                    f"Cannot save the Blot File because a source image is missing: {source}"
                )
            source_key = str(source.resolve())
            if source_key in copied:
                return copied[source_key]
            suffix = source.suffix or ".img"
            filename = f"image_{len(copied) + 1}{suffix}"
            staged_asset_path = staging_dir / filename
            final_asset_path = assets_dir / filename
            shutil.copy2(source, staged_asset_path)
            copied[source_key] = str(final_asset_path)
            return str(final_asset_path)

        try:
            for panel_idx, panel in enumerate(project_data.get("panels", [])):
                for slot_idx, blot in enumerate(panel.get("blot_slots", [])):
                    had_visible_source = bool(
                        blot.get("source_image_path")
                        or blot.get("saved_preview_path")
                    )
                    blot["source_image_path"] = copy_path(
                        blot.get("source_image_path")
                    )
                    preview = self._canvas.blot_preview_image((
                        panel_idx,
                        slot_idx,
                        None,
                        None,
                        None,
                        "blot",
                    ))
                    if preview is not None and not preview.isNull():
                        preview_name = (
                            f"preview_panel_{panel_idx + 1}_blot_{slot_idx + 1}.png"
                        )
                        staged_preview = staging_dir / preview_name
                        if not preview.save(str(staged_preview), "PNG"):
                            raise RuntimeError(
                                "Cannot save the lossless preview for "
                                f"panel {panel_idx + 1}, blot {slot_idx + 1}."
                            )
                        blot["saved_preview_path"] = str(
                            assets_dir / preview_name
                        )
                        blot["saved_preview_view"] = self._canvas.blot_preview_view((
                            panel_idx, slot_idx, None, None, None, "blot",
                        ))
                    elif had_visible_source:
                        raise RuntimeError(
                            "Cannot save the Blot File because the visible "
                            f"pixels for panel {panel_idx + 1}, blot "
                            f"{slot_idx + 1} could not be captured."
                        )
                    else:
                        blot["saved_preview_path"] = copy_path(
                            blot.get("saved_preview_path")
                        )

            saved_overlay_blots = [
                item
                for item in canvas_state.get("overlay_items", [])
                if item.get("type") == "blot"
            ]
            live_overlay_blots = [
                item
                for item in self._canvas._overlay_items
                if getattr(item, "TypeName", "") == "blot"
            ]
            for overlay_idx, item in enumerate(saved_overlay_blots):
                had_visible_source = bool(item.get("image_path"))
                original_path = copy_path(item.get("image_path"))
                live_item = (
                    live_overlay_blots[overlay_idx]
                    if overlay_idx < len(live_overlay_blots)
                    else None
                )
                preview = (
                    live_item.preview_image()
                    if live_item is not None
                    and hasattr(live_item, "preview_image")
                    else None
                )
                if preview is not None and not preview.isNull():
                    preview_name = f"preview_overlay_{overlay_idx + 1}.png"
                    if not preview.save(str(staging_dir / preview_name), "PNG"):
                        raise RuntimeError(
                            "Cannot save the lossless preview for added blot "
                            f"frame {overlay_idx + 1}."
                        )
                    item["original_image_path"] = original_path
                    item["image_path"] = str(assets_dir / preview_name)
                    item["roi"] = {}
                    item["transform"] = {
                        "low": 0,
                        "high": 65535,
                        "gamma": 1.0,
                        "inverted": False,
                    }
                elif had_visible_source:
                    raise RuntimeError(
                        "Cannot save the Blot File because the visible pixels "
                        f"for added blot frame {overlay_idx + 1} could not be "
                        "captured."
                    )
                else:
                    item["image_path"] = original_path
        except Exception:
            shutil.rmtree(staging_dir, ignore_errors=True)
            raise

        # The caller commits the staged directory together with the JSON file.
        # This keeps both halves of a blot file on the same saved version.
        return assets_dir, staging_dir

    def _rebase_live_blot_asset_paths(
        self,
        project_data: dict,
        canvas_state: dict,
    ) -> None:
        """Keep an opened blot file bound to its newly committed assets."""
        if self._project is not None:
            for live_panel, saved_panel in zip(
                self._project.panels,
                project_data.get("panels", []),
            ):
                for live_slot, saved_slot in zip(
                    live_panel.blot_slots,
                    saved_panel.get("blot_slots", []),
                ):
                    live_slot.source_image_path = str(
                        saved_slot.get("source_image_path", "")
                    )
                    live_slot.saved_preview_path = str(
                        saved_slot.get("saved_preview_path", "")
                    )
                    live_slot.saved_preview_view = saved_slot.get("saved_preview_view")

        saved_overlay_blots = [
            item
            for item in canvas_state.get("overlay_items", [])
            if item.get("type") == "blot"
        ]
        live_overlay_blots = [
            item
            for item in self._canvas._overlay_items
            if getattr(item, "TypeName", "") == "blot"
        ]
        for live_item, saved_item in zip(live_overlay_blots, saved_overlay_blots):
            live_item.image_path = saved_item.get("image_path")
            live_item.roi = dict(saved_item.get("roi") or {})
            live_item.transform = dict(saved_item.get("transform") or {})

    def _on_reset_figure(self) -> None:
        self._project = None
        self._layout_result = None
        self._active_slot_ref = None
        self._active_template_id = None
        self._active_blot_file_id = None
        self._active_table_style = "none"
        self._text_style_overrides.clear()
        self._canvas_undo_stack.clear()
        self._canvas_undo_queued = False
        self._restoring_canvas_undo = False
        self._roi_fill_mode = "auto"
        self._auto_fit_review_pending = False
        self._auto_detect_radio.setChecked(True)
        self._auto_disclosure.setVisible(True)
        self._auto_disclosure.set_expanded(True)
        self._same_size_check.setChecked(False)
        self._same_size_check.setVisible(False)
        if self._auto_fit_overlay_handler is not None:
            self._auto_fit_overlay_handler(None)
        self._canvas.clear_all()

        for spin, value in (
            (self._panels_spin, 1),
            (self._blots_spin, 2),
            (self._lanes_spin, 4),
        ):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)
        if self._template_list.count():
            self._template_list.setCurrentRow(0)

        self._rebuild_fill_step()
        self._sync_size_marks_button()
        self._annot_undo_btn.setEnabled(False)
        self._on_canvas_selection_changed()

    # ── Structural actions ────────────────────────────────────────────────

    # ── Live re-render ────────────────────────────────────────────────────

    def _recompute_and_refresh(self, *, fit_view: bool = True) -> None:
        self._sync_size_marks_button()
        if self._project is None:
            return
        self._layout_result = self._layout_engine.compute(self._project)
        self._apply_text_style_overrides_to_layout()
        hidden = self._canvas.hidden_text_keys()
        if hidden:
            self._layout_result.items = [
                item for item in self._layout_result.items
                if item.source_ref is None or item.source_ref.key() not in hidden
            ]
        self._canvas.render(self._layout_result, self._project)
        if fit_view:
            self._canvas.fit_frame_content_to_view()

    def _apply_text_style_overrides_to_layout(self) -> None:
        if self._layout_result is None:
            return
        self._apply_text_styles_to_layout(
            self._layout_result,
            self._text_style_overrides,
        )

    @staticmethod
    def _apply_text_styles_to_layout(
        layout: LayoutResult,
        styles: dict[tuple, dict],
    ) -> None:
        for item in layout.items:
            if item.source_ref is None:
                continue
            style = styles.get(item.source_ref.key())
            if not style:
                continue
            if "font_family" in style:
                item.font_family = str(style["font_family"])
            if "font_size_pt" in style:
                item.font_size_pt = float(style["font_size_pt"])
            if "bold" in style:
                item.bold = bool(style["bold"])
            if "italic" in style:
                item.italic = bool(style["italic"])
            if "underline" in style:
                item.underline = bool(style["underline"])
            if "align" in style:
                item.align = str(style["align"])
            if "rotation" in style:
                item.rotation = float(style["rotation"])

    def zoom_in(self) -> None:
        self._canvas.zoom_in()

    def zoom_out(self) -> None:
        self._canvas.zoom_out()

    def reset_zoom(self) -> None:
        self._canvas.reset_zoom()

    # ── Canvas text edit callback ─────────────────────────────────────────

    def _on_canvas_text_edited(self, ref: SourceRef, new_text: str) -> None:
        if self._project is not None:
            self._project.apply_edit(ref, new_text)
        # The layout that is exported holds the text too: an edit that is not
        # followed by a new layout would otherwise be missing from the PPTX.
        if self._layout_result is not None:
            key = ref.key()
            for item in self._layout_result.items:
                if (
                    item.source_ref is not None
                    and item.source_ref.key() == key
                    and item.kind != "line"
                ):
                    item.text = new_text

    def _on_canvas_text_rotation_changed(self, styles: dict[tuple, dict]) -> None:
        """Persist a completed on-canvas rotation for built-in text items."""
        if not styles:
            return
        self._text_style_overrides.update(styles)
        self._apply_text_style_overrides_to_layout()

    def _on_canvas_blot_resized(
        self,
        refs: list[SourceRef],
        width_pt: float,
        height_pt: float,
    ) -> None:
        if self._project is None:
            return
        width_pt = max(40.0, min(520.0, float(width_pt)))
        height_pt = max(10.0, min(160.0, float(height_pt)))
        for ref in refs:
            if ref.panel_idx is None or ref.slot_idx is None:
                continue
            slot = self._project.get_slot(ref.panel_idx, ref.slot_idx)
            if slot is None:
                continue
            slot.display_width_pt = width_pt
            slot.display_height_pt = height_pt
        self._recompute_and_refresh()

    def _on_canvas_blot_clear_requested(self, refs: list[SourceRef]) -> None:
        """Delete on selected blot frames: take the strips out, keep the frames.

        A frame filled with the wrong bands goes back to "no image", with its
        label, its lanes and its place in the figure, ready to be filled again.
        """
        if self._project is None:
            return
        emptied = False
        frame_width_pt = 0.0
        for ref in refs:
            if ref.panel_idx is None or ref.slot_idx is None:
                continue
            slot = self._project.get_slot(ref.panel_idx, ref.slot_idx)
            if slot is None or not (slot.source_image_path or slot.saved_preview_path):
                continue
            frame = self._canvas._blot_frames.get(ref.key())
            if frame is not None:
                frame_width_pt = scene_to_pt(frame.rect().width())
            slot.source_image_path = ""
            slot.bounding_box = None
            slot.fit_box = None
            slot.image_transform = None
            slot.geometry_transform = None
            slot.preserve_image_aspect = False
            slot.saved_preview_path = ""
            slot.saved_preview_view = None
            emptied = True
        if not emptied:
            return
        blot_view_state = self._canvas.capture_blot_view_state()
        if frame_width_pt > 0:
            self._level_strip_heights(frame_width_pt)
        self._rebuild_fill_step()
        self._recompute_and_refresh(fit_view=False)
        self._canvas.restore_blot_view_state(blot_view_state)

    # ── Export actions ────────────────────────────────────────────────────

    # ── Helpers ───────────────────────────────────────────────────────────

    def _get_slot(self, pi: int, si: int) -> BlotSlot | None:
        if self._project is None:
            return None
        return self._project.get_slot(pi, si)


# ── Shared button stylesheets ─────────────────────────────────────────────────
