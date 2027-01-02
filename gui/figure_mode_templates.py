"""Step 1 sidebar and the saved figure-template library.

Mixed into FigureModeWindow (gui.figure_mode_window); methods rely on its attributes.
"""
from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtWidgets import (
    QDialog,
    QGridLayout,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from core.figure_project import FigureProject
from core.layout_engine import LayoutEngine
from core.template_engine import TemplateEngine
from gui.figure_canvas import FigureCanvas
from gui.figure_mode_styles import _APPLY_BTN_STYLE, _SMALL_BTN_STYLE
from gui.figure_mode_widgets import (
    _CollapseGroup,
    _TemplateNameLabel,
    _TemplatePreviewCanvas,
)
from utils.i18n import tr
from gui.localization import MessageBox


class TemplateLibraryMixin:
    """Step 1 sidebar and the saved figure-template library."""

    def _build_layout_step(self) -> _CollapseGroup:
        grp = _CollapseGroup("Step 1: Choose Layout", step_number=1)
        bl = grp.body_layout()
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(0)

        # Keep the existing list as the source of template selection state,
        # but host it only inside the Saved Templates browser dialog.
        self._template_list = QListWidget()
        self._template_list.setMinimumWidth(180)
        self._template_list.setStyleSheet(
            "QListWidget { background:#FFFFFF; border:1px solid #D1DDD7; "
            "border-radius:7px; font-size:13px; outline:none; }"
            "QListWidget::item { padding:4px 5px; border-bottom:1px solid #EEF3F0; }"
            "QListWidget::item:selected { background:#E5F1EB; color:#183B2B; }"
        )
        self._template_list.itemClicked.connect(self._on_template_list_clicked)
        self._template_list.currentItemChanged.connect(
            lambda current, _previous: self._refresh_template_browser_preview(current)
        )
        self._populate_template_list()
        self._template_list.setParent(self)
        self._template_list.hide()

        # Full-width buttons: three that start a layout, then the two that
        # open saved work.  Under them + Frame and kDa Marks side by side.
        actions = QWidget()
        actions.setObjectName("step1Flow")
        actions.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        actions.setStyleSheet("QWidget#step1Flow { background:transparent; }")
        actions_layout = QGridLayout(actions)
        actions_layout.setContentsMargins(0, 0, 0, 0)
        actions_layout.setHorizontalSpacing(6)
        actions_layout.setVerticalSpacing(8)
        for column in range(2):
            actions_layout.setColumnStretch(column, 1)

        def styled(
            button: QPushButton, name: str, kind: str, tooltip: str, height: int
        ) -> QPushButton:
            button.setObjectName(name)
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setToolTip(tooltip)
            button.setFixedHeight(height)
            button.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            radius = height // 2
            if kind == "primary":
                sheet = (
                    f"QPushButton#{name} {{ background:#1F6B4A; color:#FEFEFE; "
                    f"border:1px solid #1F6B4A; border-radius:{radius}px; /* exact */ "
                    "font-size:13px; font-weight:600; padding:0px 4px; }}"
                    f"QPushButton#{name}:hover {{ background:#134A32; border-color:#134A32; }}"
                )
            elif kind == "outline":
                sheet = (
                    f"QPushButton#{name} {{ background:#FFFFFF; color:#134A32; "
                    f"border:1px solid #1F6B4A; border-radius:{radius}px; /* exact */ "
                    "font-size:13px; font-weight:500; padding:0px 4px; }}"
                    f"QPushButton#{name}:hover {{ background:#E3EFE8; }}"
                )
            else:
                sheet = (
                    f"QPushButton#{name} {{ background:#FFFFFF; color:#1C2622; "
                    f"border:1px solid #C9D3CE; border-radius:{radius}px; /* exact */ "
                    "font-size:12px; font-weight:500; padding:0px 2px; }}"
                    f"QPushButton#{name}:hover {{ background:#E3EFE8; border-color:#1F6B4A; }}"
                )
            button.setStyleSheet(sheet.replace("{{", "{").replace("}}", "}"))
            return button

        # The shortest way to a figure: the rows already boxed in Quantify.
        self._measured_btn = styled(
            QPushButton("Use Measured Bands"), "step1MeasuredButton", "primary",
            "Build the figure from the band rows measured in Quantify & Plot: "
            "one strip per target and loading row, cropped round its boxes, "
            "with the lane names from the data table.", 36,
        )
        self._measured_btn.clicked.connect(self._on_use_measured_bands)
        actions_layout.addWidget(self._measured_btn, 0, 0, 1, 2)

        # One of the densitometries saved under a name in Quantify & Plot
        # (several experiments on one blot): its band rows become the figure.
        self._saved_densitometry_btn = styled(
            QPushButton("Open a Saved Densitometry"), "step1SavedDensitometryButton", "plain",
            "Build the figure from a densitometry saved with Save Densitometry in "
            "Quantify & Plot: its boxes go back on the blots and become the strips.", 30,
        )
        self._saved_densitometry_btn.clicked.connect(self._on_open_saved_densitometry)
        self._saved_densitometry_btn.setVisible(bool(self._saved_densitometry_names))
        actions_layout.addWidget(self._saved_densitometry_btn, 1, 0, 1, 2)

        create_btn = styled(
            QPushButton("New Blot Frames"), "step1PrimaryButton", "outline",
            "Empty layout: choose how many blot frames and lanes", 36,
        )
        create_btn.clicked.connect(self._on_create_template)
        actions_layout.addWidget(create_btn, 2, 0, 1, 2)

        create_condition_btn = styled(
            QPushButton("Add Conditions"), "step1SecondaryButton", "outline",
            "Add the +/− condition labels above the lanes", 36,
        )
        create_condition_btn.clicked.connect(self._on_create_condition_template)
        actions_layout.addWidget(create_condition_btn, 3, 0, 1, 2)

        self._saved_templates_btn = styled(
            QPushButton("Open a Saved Template"), "step1SavedTemplatesButton", "plain",
            "Reuse a saved layout", 30,
        )
        self._saved_templates_btn.clicked.connect(self._show_saved_templates_dialog)
        actions_layout.addWidget(self._saved_templates_btn, 5, 0, 1, 2)

        add_blot_btn = styled(
            QPushButton("+ Frame"), "step1TextButton", "plain",
            "Add a free-position Blot Frame. Select it, draw a WB ROI, then press Enter/Return to fill it.",
            30,
        )
        add_blot_btn.clicked.connect(self._on_add_blot_frame)
        actions_layout.addWidget(add_blot_btn, 6, 0)

        # Size marks ("42 kDa") to the left of every strip, on or off.
        self._size_marks_btn = styled(
            QPushButton("kDa Marks"), "step1SizeMarksButton", "plain",
            "Show a size mark (for example 42 kDa) to the left of every strip. "
            "Double-click a mark to type its size.", 30,
        )
        self._size_marks_btn.setCheckable(True)
        self._size_marks_btn.setStyleSheet(
            self._size_marks_btn.styleSheet()
            + "QPushButton#step1SizeMarksButton:checked { background:#E3EFE8; "
              "border-color:#1F6B4A; color:#134A32; font-weight:600; }"
        )
        self._size_marks_btn.clicked.connect(self._on_size_marks_toggled)
        actions_layout.addWidget(self._size_marks_btn, 6, 1)

        self._saved_blot_files_btn = styled(
            QPushButton("Open a Saved Blot"), "step1SavedBlotFilesButton", "plain",
            "Reopen a figure you saved earlier", 30,
        )
        self._saved_blot_files_btn.clicked.connect(self._show_saved_blot_files_dialog)
        actions_layout.addWidget(self._saved_blot_files_btn, 4, 0, 1, 2)
        bl.addWidget(actions)

        # Hidden state controls keep structure values in sync with loaded or
        # applied projects.  The dialog uses temporary controls so closing it
        # never leaves this window holding deleted Qt children.
        self._panels_spin = self._make_structure_spin(1, 15, 1)
        self._blots_spin = self._make_structure_spin(1, 15, 2)
        self._lanes_spin = self._make_structure_spin(1, 24, 4)
        for spin in (self._panels_spin, self._blots_spin, self._lanes_spin):
            spin.setParent(self)
            spin.hide()

        return grp

    def _populate_template_list(self) -> None:
        self._template_list.clear()
        for tmpl in TemplateEngine.all_templates():
            item = QListWidgetItem()
            item.setData(Qt.ItemDataRole.UserRole, tmpl.id)
            item.setSizeHint(QSize(0, 23))
            self._template_list.addItem(item)
            self._install_template_list_item(item, tmpl)
        if self._template_list.count():
            self._template_list.setCurrentRow(0)

    def _install_template_list_item(self, item: QListWidgetItem, tmpl) -> None:
        row_widget = QWidget()
        row_layout = QHBoxLayout(row_widget)
        row_layout.setContentsMargins(6, 0, 4, 0)
        row_layout.setSpacing(4)
        lbl = _TemplateNameLabel(
            self._localized_template_name(tmpl.display_name, tmpl.is_user_template), tmpl.id
        )
        lbl.setStyleSheet("font-size:12px; color:#1E2D3F;")
        if tmpl.is_user_template:
            lbl.setCursor(Qt.CursorShape.IBeamCursor)
            lbl.setToolTip("Double-click to rename this Figure Template")
            lbl.doubleClicked.connect(self._on_rename_template)
        row_layout.addWidget(lbl, 1)
        del_btn = QToolButton()
        del_btn.setText("×")
        del_btn.setFixedSize(20, 20)
        del_btn.setStyleSheet(
            "QToolButton { border:1px solid #9EB3A8; border-radius:8px; "
            "background:#F7FAF8; color:#6A7A72; font-size:12px; }"
            "QToolButton:hover { background:#F0D7D7; color:#8A3B3B; border-color:#C99595; }"
        )
        del_btn.setToolTip(f'Delete template "{tmpl.display_name}"')
        del_btn.clicked.connect(
            lambda _=False, tid=tmpl.id: self._on_delete_template(tid)
        )
        row_layout.addWidget(del_btn)
        self._template_list.setItemWidget(item, row_widget)

    def _on_template_list_clicked(self, item: QListWidgetItem) -> None:
        self._template_list.setCurrentItem(item)

    def _show_saved_templates_dialog(self) -> None:
        """Browse saved templates with a true FigureCanvas preview."""
        dialog = QDialog(self)
        dialog.setWindowTitle(tr("Open a Saved Template", self._language))
        dialog.setModal(True)
        dialog.setFixedSize(680, 420)
        dialog.setStyleSheet(
            "QDialog { background:#F5F8F6; }"
            "QLabel#templateBrowserTitle { color:#26382F; font-size:12px; font-weight:700; }"
        )
        self._template_browser_dialog = dialog

        root = QVBoxLayout(dialog)
        root.setContentsMargins(10, 10, 10, 9)
        root.setSpacing(8)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(7)

        list_panel = QWidget()
        list_layout = QVBoxLayout(list_panel)
        list_layout.setContentsMargins(0, 0, 0, 0)
        list_layout.setSpacing(5)
        list_title = QLabel(tr("Saved Templates", self._language))
        list_title.setObjectName("templateBrowserTitle")
        list_layout.addWidget(list_title)
        self._template_list.setParent(list_panel)
        self._template_list.show()
        list_layout.addWidget(self._template_list, 1)
        splitter.addWidget(list_panel)

        preview_panel = QWidget()
        preview_layout = QVBoxLayout(preview_panel)
        preview_layout.setContentsMargins(0, 0, 0, 0)
        preview_layout.setSpacing(5)
        preview_title = QLabel(tr("Template Preview", self._language))
        preview_title.setObjectName("templateBrowserTitle")
        preview_layout.addWidget(preview_title)
        preview_canvas = _TemplatePreviewCanvas(preview_panel)
        preview_canvas.setInteractive(False)
        preview_canvas.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        preview_canvas.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        preview_canvas.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff
        )
        preview_canvas.setAlignment(Qt.AlignmentFlag.AlignCenter)
        preview_canvas.setStyleSheet(
            "QGraphicsView { background:#FFFFFF; border:1px solid #D1DDD7; border-radius:7px; }"
        )
        preview_layout.addWidget(preview_canvas, 1)
        splitter.addWidget(preview_panel)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([200, 460])
        root.addWidget(splitter, 1)

        action_row = QHBoxLayout()
        action_row.addStretch(1)
        cancel_btn = QPushButton(tr("Cancel", self._language))
        cancel_btn.setStyleSheet(_SMALL_BTN_STYLE)
        cancel_btn.setFixedHeight(25)
        cancel_btn.clicked.connect(dialog.reject)
        action_row.addWidget(cancel_btn)
        apply_btn = QPushButton(tr("Apply", self._language))
        apply_btn.setFixedSize(86, 25)
        apply_btn.setStyleSheet(_APPLY_BTN_STYLE)
        apply_btn.clicked.connect(lambda: self._apply_template_from_browser(dialog))
        action_row.addWidget(apply_btn)
        root.addLayout(action_row)

        self._template_preview_canvas = preview_canvas
        self._refresh_template_browser_preview(self._template_list.currentItem())
        self._retranslate_widget_tree(dialog)
        QTimer.singleShot(0, lambda: self._fit_template_preview(preview_canvas))
        try:
            dialog.exec()
        finally:
            self._template_preview_canvas = None
            self._template_browser_dialog = None
            self._template_list.setParent(self)
            self._template_list.hide()

    def _apply_template_from_browser(self, dialog: QDialog) -> None:
        if self._template_list.currentItem() is None:
            return
        if self._on_apply_template():
            dialog.accept()

    def _refresh_template_browser_preview(
        self,
        item: QListWidgetItem | None,
    ) -> None:
        canvas = self._template_preview_canvas
        if canvas is None or item is None:
            return
        template_id = str(item.data(Qt.ItemDataRole.UserRole) or "")
        if not template_id:
            return
        try:
            project, canvas_state, overlay_data, styles = (
                self._template_preview_payload(template_id)
            )
            canvas.clear_all()
            if canvas_state:
                canvas.restore_state_snapshot(canvas_state, repopulate_scene=False)
            elif overlay_data:
                canvas._restore_overlay_from_data(overlay_data)

            layout = LayoutEngine().compute(project)
            self._apply_text_styles_to_layout(layout, styles)
            hidden = canvas.hidden_text_keys()
            if hidden:
                layout.items = [
                    layout_item
                    for layout_item in layout.items
                    if (
                        layout_item.source_ref is None
                        or layout_item.source_ref.key() not in hidden
                    )
                ]
            canvas.render(layout, project)
            self._fit_template_preview(canvas)
            QTimer.singleShot(0, lambda: self._fit_template_preview(canvas))
        except Exception as exc:
            canvas.clear_all()
            canvas.setToolTip(f"Unable to preview this Figure Template: {exc}")

    @staticmethod
    def _fit_template_preview(canvas: FigureCanvas) -> None:
        if canvas._background_item is None:
            return
        # Fit the actual template rather than the surrounding white page.
        # The fixed fill ratio makes the preview large and stable while still
        # leaving breathing room around every condition and blot label.
        canvas.fit_frame_content_to_view(fill_ratio=0.76)

    def _template_preview_payload(
        self,
        template_id: str,
    ) -> tuple[FigureProject, dict, list[dict], dict[tuple, dict]]:
        if not TemplateEngine.is_builtin(template_id):
            project, overlay_data = TemplateEngine.restore_user_project(template_id)
            format_state = TemplateEngine.restore_user_template_format_state(template_id)
            return (
                project,
                dict(format_state.get("canvas_state") or {}),
                list(overlay_data or []),
                dict(format_state.get("text_style_overrides") or {}),
            )

        template = TemplateEngine.get_template(template_id)
        table_style = self._default_table_style_for_template(template_id)
        project = TemplateEngine.build_project(template_id)
        for panel in project.panels:
            panel.condition_table = TemplateEngine.make_condition_table(
                table_style,
                template.default_lane_count,
            )
        project.global_layout.show_condition_table = table_style != "none"
        return project, {}, [], {}

    def _on_delete_template(self, template_id: str) -> None:
        tmpl = TemplateEngine.get_template(template_id)
        reply = MessageBox.question(
            self, "Delete Figure Template",
            f'Hide built-in Figure Template "{tmpl.display_name}"?'
            if TemplateEngine.is_builtin(template_id)
            else f'Delete Figure Template "{tmpl.display_name}"?',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        if TemplateEngine.is_builtin(template_id):
            TemplateEngine.hide_builtin_template(template_id)
        else:
            TemplateEngine.delete_user_template(template_id)
        self._populate_template_list()

    def _on_rename_template(self, template_id: str) -> None:
        if TemplateEngine.is_builtin(template_id):
            return
        try:
            tmpl = TemplateEngine.get_template(template_id)
        except KeyError:
            return
        name, ok = QInputDialog.getText(
            self,
            "Rename Figure Template",
            "Figure Template name:",
            text=tmpl.display_name,
        )
        if not ok:
            return
        name = name.strip()
        if not name or name == tmpl.display_name:
            return
        try:
            TemplateEngine.rename_user_template(template_id, name)
        except Exception as exc:
            MessageBox.critical(self, "Rename Figure Template", f"Failed:\n{exc}")
            return
        self._populate_template_list()
        self._select_template_id(template_id)

    def _select_template_id(self, template_id: str) -> None:
        for row in range(self._template_list.count()):
            item = self._template_list.item(row)
            if str(item.data(Qt.ItemDataRole.UserRole)) == template_id:
                self._template_list.setCurrentItem(item)
                return

    def _current_template_selection(self) -> tuple[str, str]:
        current = self._template_list.currentItem()
        if current is None:
            return "normal_wb", "none"
        tid = str(current.data(Qt.ItemDataRole.UserRole) or "normal_wb")
        if not TemplateEngine.is_builtin(tid):
            return tid, "none"
        return tid, self._default_table_style_for_template(tid)

    def _default_table_style_for_template(self, template_id: str) -> str:
        if not TemplateEngine.is_builtin(template_id):
            return "none"
        tmpl = TemplateEngine.get_template(template_id)
        if not tmpl.has_condition_table:
            return "none"
        if template_id == "dose_response":
            return "group_dose"
        if template_id == "ip_coip":
            return "ip_input"
        return "vector_matrix"
