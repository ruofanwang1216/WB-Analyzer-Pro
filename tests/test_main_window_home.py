from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
from PIL import Image
from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QToolButton

from gui.main_window import MainWindow
from gui.figure_generation import ColumnTableWindow
from utils.i18n import LANG_EN, LANG_ZH_CN


class MainWindowHomePageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _make_window(self, ui: dict | None = None) -> MainWindow:
        saved_ui = dict(ui or {})
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch(
                "gui.main_window.AppPersistence.read_config",
                return_value={"ui": saved_ui},
            ),
        ):
            window = MainWindow()
        window._persistence.remember_ui_state = Mock()
        return window

    def test_home_is_blank_canvas_with_tools_and_top_right_language(self) -> None:
        window = self._make_window()
        window.resize(1200, 800)
        window.show()
        self._app.processEvents()

        self.assertIs(window._mode_container.currentWidget(), window._main_splitter)
        self.assertTrue(window._home_mode_active)
        # Home shows the file sidebar and an import hint; nothing else yet.
        self.assertFalse(window._files_panel_collapsed)
        self.assertFalse(window._files_list.isHidden())
        self.assertFalse(window._empty_state.isHidden())
        self.assertTrue(window._viewer_container.isHidden())
        # Home carries one line of text and no status prompt.
        self.assertNotIn("1.", window._empty_state.text())
        self.assertEqual(window._status_bar.currentMessage(), "")
        self.assertTrue(window._param_panel_host.isHidden())
        self.assertTrue(window._figure_workspace.isHidden())
        self.assertTrue(window._results_dock.isHidden())
        self.assertTrue(window._open_toolbar_action.isVisible())
        self.assertTrue(window._workspace_toolbar_action.isVisible())
        self.assertFalse(window._quantify_tab_btn.isChecked())
        self.assertFalse(window._layout_tab_btn.isChecked())
        self.assertLess(
            window._open_toolbar_btn.geometry().left(),
            window._workspace_toolbar_group.geometry().left(),
        )
        self.assertGreater(
            window._language_combo.geometry().left(),
            window._workspace_toolbar_group.geometry().right(),
        )
        self.assertFalse(window._act_open.icon().isNull())
        self.assertEqual(
            window._open_toolbar_btn.toolButtonStyle(),
            Qt.ToolButtonStyle.ToolButtonTextOnly,
        )
        self.assertFalse(hasattr(window, "_act_export_all"))
        self.assertFalse(hasattr(window, "_act_reset"))

    def test_top_tools_open_their_existing_workspaces(self) -> None:
        window = self._make_window()
        window._open_quantify_workspace()
        # The workspace opens ready to use: no dialogs, table already there.
        self.assertFalse(window._home_mode_active)
        self.assertFalse(window._files_panel_collapsed)
        self.assertFalse(window._figure_workspace.isHidden())
        self.assertFalse(window._param_panel_host.isHidden())
        self.assertFalse(window._results_dock.isHidden())
        self.assertIsNotNone(window._embedded_column_table)
        self.assertEqual(
            window._embedded_column_table.table_dimensions(), (3, 1)
        )
        self.assertIn("Import a blot image", window._status_bar.currentMessage())
        self.assertTrue(window._quantify_tab_btn.isChecked())
        self.assertFalse(window._layout_tab_btn.isChecked())

        wb_figure = self._make_window()
        wb_figure._open_layout_workspace()
        self.assertFalse(wb_figure._home_mode_active)
        self.assertTrue(wb_figure._layout_tab_btn.isChecked())
        self.assertFalse(wb_figure._quantify_tab_btn.isChecked())
        self.assertFalse(wb_figure._figure_workspace.isHidden())
        self.assertIs(
            wb_figure._figure_workspace_stack.currentWidget(),
            wb_figure._layout_workspace_host,
        )

    def test_detect_band_sits_in_a_bar_above_the_image(self) -> None:
        window = self._make_window()
        window.resize(1200, 800)
        window.show()
        self._app.processEvents()
        window._open_quantify_workspace()
        self._app.processEvents()

        self.assertIs(window._main_splitter.widget(0), window._files_panel)
        self.assertIs(window._main_splitter.widget(1), window._workspace_splitter)
        # The bar is the first thing in the image column, not part of the sidebar.
        bar = window._param_panel_host
        self.assertIs(bar.parentWidget(), window._viewer_column)
        self.assertIs(window._viewer_column.layout().itemAt(0).widget(), bar)
        self.assertFalse(bar.isHidden())
        self.assertFalse(window._files_list.isHidden())
        self.assertFalse(hasattr(window.param_panel, "_rotate_group"))
        image_area = (
            window._empty_state if not window._empty_state.isHidden()
            else window._viewer_container
        )
        self.assertLessEqual(bar.geometry().bottom(), image_area.geometry().top())
        self.assertLess(bar.height(), 60)

        # One line, with Detect Band first: it is the first thing to click.
        panel = window.param_panel
        in_order = [
            panel._auto_lane_btn, panel._lanes_label, panel.lane_count,
            panel._undo_btn, panel._clear_boxes_btn, panel._help_btn,
        ]
        lefts = [widget.mapTo(panel, QPoint()).x() for widget in in_order]
        self.assertEqual(lefts, sorted(lefts))
        tops = [widget.mapTo(panel, QPoint()).y() for widget in in_order]
        self.assertLess(max(tops) - min(tops), 12)
        self.assertGreaterEqual(panel._auto_lane_btn.height(), panel._undo_btn.height())

    def test_collapsed_sidebar_is_a_rail_in_every_workspace(self) -> None:
        window = self._make_window()
        window.resize(1200, 800)
        window.show()
        self._app.processEvents()
        rail = window._files_panel_collapsed_width

        window._set_files_panel_collapsed(True)
        self._app.processEvents()
        self.assertEqual(window._files_panel.width(), rail)  # Home
        self.assertEqual(window._files_toggle_btn.property("arrow"), "right")

        window._open_quantify_workspace()
        self._app.processEvents()
        # The sidebar holds the files only; Detect Band stays with the image.
        self.assertEqual(window._files_panel.width(), rail)
        self.assertTrue(window._files_list.isHidden())
        self.assertFalse(window._param_panel_host.isHidden())

        window._open_layout_workspace()
        self._app.processEvents()
        self.assertEqual(window._files_panel.width(), rail)
        self.assertTrue(window._param_panel_host.isHidden())

        window._set_files_panel_collapsed(False)
        self._app.processEvents()
        self.assertGreater(window._files_panel.width(), rail)
        self.assertFalse(window._files_list.isHidden())
        self.assertEqual(window._files_toggle_btn.property("arrow"), "left")

    def test_tool_switches_preserve_sidebar_state(self) -> None:
        window = self._make_window()
        window._open_quantify_workspace()
        self.assertFalse(window._files_panel_collapsed)

        window._set_files_panel_collapsed(True)
        window._open_layout_workspace()
        self.assertTrue(window._files_panel_collapsed)

        window._set_files_panel_collapsed(False)
        window._open_quantify_workspace()
        self.assertFalse(window._files_panel_collapsed)
        self.assertFalse(window._param_panel_host.isHidden())

    def test_saved_uploaded_files_panel_state_is_restored_on_startup(self) -> None:
        expanded = self._make_window({"sidebar_collapsed": False})
        self.assertFalse(expanded._files_panel_collapsed)
        self.assertFalse(expanded._files_list.isHidden())

        collapsed = self._make_window({"sidebar_collapsed": True})
        self.assertTrue(collapsed._files_panel_collapsed)
        self.assertTrue(collapsed._files_list.isHidden())

    def test_import_on_home_opens_the_quantify_workspace(self) -> None:
        window = self._make_window()
        with tempfile.TemporaryDirectory() as tmpdir:
            image_path = Path(tmpdir) / "home-import.tif"
            Image.fromarray(np.zeros((12, 18), dtype=np.uint16)).save(image_path)
            with (
                patch.object(window._persistence, "remember_open_dir", return_value=None),
                patch(
                    "gui.main_window_upload.QFileDialog.getOpenFileNames",
                    return_value=([str(image_path)], ""),
                ),
            ):
                window._upload_files()

        # Importing from Home lands in the Quantify workspace, ready to analyze.
        self.assertFalse(window._home_mode_active)
        self.assertIs(window._mode_container.currentWidget(), window._main_splitter)
        self.assertEqual(window._slot_states[0]["path"], str(image_path.resolve()))
        self.assertFalse(window._param_panel_host.isHidden())
        self.assertFalse(window._figure_workspace.isHidden())
        self.assertFalse(window._results_dock.isHidden())
        self.assertIsNotNone(window._embedded_column_table)
        self.assertTrue(window._quantify_tab_btn.isChecked())

    def test_top_tabs_have_room_for_their_text_when_selected(self) -> None:
        from PySide6.QtGui import QFont, QFontMetrics

        window = self._make_window()
        window.resize(1200, 800)
        window.show()
        for language in (LANG_EN, LANG_ZH_CN):
            window._set_language(language, persist=False)
            for select in (window._open_quantify_workspace, window._open_layout_workspace):
                select()
                self._app.processEvents()
                for button in (window._quantify_tab_btn, window._layout_tab_btn):
                    font = QFont(button.font())
                    font.setPixelSize(14)
                    font.setBold(True)
                    needed = QFontMetrics(font).horizontalAdvance(
                        button.text().replace("&&", "&")
                    )
                    # Text plus the 16px padding on each side fits the button.
                    self.assertGreaterEqual(button.width(), needed + 32, button.text())
        window.close()

    def test_drop_down_lists_show_every_entry_in_full(self) -> None:
        window = self._make_window()
        window.resize(1300, 850)
        window.show()
        self._app.processEvents()
        window._open_layout_workspace()
        figure = window._figure_mode_window
        combos = {
            "language": window._language_combo,
            "align boxes": figure._align_text_boxes_combo,
        }
        for name, combo in combos.items():
            combo.setEnabled(True)
            combo.showPopup()
            self._app.processEvents()
            view = combo.view()
            viewport = view.viewport().rect()
            for row in range(combo.count()):
                rect = view.visualRect(combo.model().index(row, 0))
                self.assertGreaterEqual(rect.top(), viewport.top(), name)
                self.assertLessEqual(rect.bottom(), viewport.bottom(), name)
                text_width = view.fontMetrics().horizontalAdvance(combo.itemText(row))
                self.assertLessEqual(text_width + 16, viewport.width(), (name, combo.itemText(row)))
            combo.hidePopup()
            self._app.processEvents()
        window.close()

    def test_home_controls_switch_between_english_and_chinese(self) -> None:
        window = self._make_window()

        window._set_language(LANG_ZH_CN, persist=False)
        self.assertEqual(window._act_open.text(), "导入图像")
        self.assertEqual(window._quantify_tab_btn.text(), "① 定量与作图")
        self.assertEqual(window._layout_tab_btn.text(), "② 图像排版")
        self.assertEqual(window._language_combo.currentData(), LANG_ZH_CN)

        window._set_language(LANG_EN, persist=False)
        self.assertEqual(window._act_open.text(), "Import Images")
        self.assertEqual(window._quantify_tab_btn.text(), "① Quantify && Plot")
        self.assertEqual(window._layout_tab_btn.text(), "② Figure Layout")

    def test_image_rotation_menu_uses_compact_icon_actions(self) -> None:
        window = self._make_window()
        panel = window._image_panels[0]

        action_texts = [action.text() for action in panel.rotate_menu.actions()]
        self.assertEqual(action_texts, [
            "Auto Straighten", "", "Horizontal", "Vertical", "", "Custom", "", "Undo",
        ])
        self.assertEqual(
            panel.rotate_btn.popupMode(),
            QToolButton.ToolButtonPopupMode.MenuButtonPopup,
        )
        self.assertFalse(panel.flip_horizontal_action.icon().isNull())
        self.assertFalse(panel.flip_vertical_action.icon().isNull())
        self.assertFalse(panel.rotate_custom_action.icon().isNull())
        self.assertEqual(panel.rotate_custom_action.toolTip(), "Press Enter/Return to apply")

        window._set_language(LANG_ZH_CN, persist=False)
        self.assertEqual(panel.auto_straighten_action.text(), "自动调正")
        self.assertEqual(panel.flip_horizontal_action.text(), "水平")
        self.assertEqual(panel.flip_vertical_action.text(), "垂直")
        self.assertEqual(panel.rotate_custom_action.text(), "自定义")
        self.assertEqual(panel.rotate_custom_action.toolTip(), "按 Enter/Return 应用")
        self.assertEqual(panel.undo_image_operation_action.text(), "撤销")

    def test_wb_figure_workspace_fully_tracks_language_before_and_after_entry(self) -> None:
        before_entry = self._make_window()
        before_entry._language_combo.setCurrentIndex(
            before_entry._language_combo.findData(LANG_ZH_CN)
        )
        before_entry._open_layout_workspace()
        figure = before_entry._figure_mode_window
        self.assertEqual(figure._layout_group.title_text(), "步骤 1：选择布局")
        self.assertEqual(figure._fill_group.title_text(), "步骤 2：填充印迹图框")
        self.assertEqual(figure._saved_templates_btn.text(), "打开已保存的模板")
        self.assertEqual(figure._annot_undo_btn.text(), "撤销")
        self.assertEqual(figure._fit_center_btn.text(), "适应")

        after_entry = self._make_window()
        after_entry._open_layout_workspace()
        after_entry._language_combo.setCurrentIndex(
            after_entry._language_combo.findData(LANG_ZH_CN)
        )
        figure = after_entry._figure_mode_window
        self.assertEqual(figure._saved_blots_group.title_text(), "已保存印迹图文件")
        self.assertEqual(figure._export_group.title_text(), "导出图形")
        self.assertEqual(figure._export_pdf_btn.toolTip(), "将图形导出为 PDF")
        self.assertEqual(figure._align_text_boxes_combo.currentText(), "对齐文本框")
        self.assertEqual(after_entry._status_bar.currentMessage(), "已进入图像排版。")

        after_entry._language_combo.setCurrentIndex(
            after_entry._language_combo.findData(LANG_EN)
        )
        self.assertEqual(figure._layout_group.title_text(), "Step 1: Choose Layout")
        self.assertEqual(figure._annot_undo_btn.text(), "Undo")

    def test_restored_chinese_language_constructs_wb_figure_in_chinese(self) -> None:
        window = self._make_window({"language": LANG_ZH_CN})

        self.assertEqual(window._language_combo.currentData(), LANG_ZH_CN)
        window._open_layout_workspace()

        figure = window._figure_mode_window
        self.assertEqual(figure._language, LANG_ZH_CN)
        self.assertEqual(figure._layout_group.title_text(), "步骤 1：选择布局")
        self.assertEqual(figure._saved_templates_btn.text(), "打开已保存的模板")
        self.assertEqual(figure._annot_undo_btn.text(), "撤销")

    def test_language_switch_refreshes_all_created_tools_in_both_directions(self) -> None:
        window = self._make_window()
        table = ColumnTableWindow(samples=2, replicates=2, parent=window)
        window._mount_column_table_in_workspace(table)
        window._open_layout_workspace()

        window._language_combo.setCurrentIndex(
            window._language_combo.findData(LANG_ZH_CN)
        )

        self.assertEqual(table.windowTitle(), "数据表")
        self.assertEqual(window.param_panel._roi_group.title(), "条带框")
        self.assertEqual(window.results_panel._title.text(), "条带行")
        self.assertEqual(window._export_btn.text(), "导出")
        self.assertEqual(window._figure_mode_window._layout_group.title_text(), "步骤 1：选择布局")
        self.assertEqual(window._figure_mode_window._annot_undo_btn.text(), "撤销")
        self.assertEqual(window._status_bar.currentMessage(), "已进入图像排版。")
        self.assertEqual(window._files_toggle_btn.toolTip(), "收起已上传文件面板")

        window._language_combo.setCurrentIndex(
            window._language_combo.findData(LANG_EN)
        )

        self.assertEqual(table.windowTitle(), "Data table")
        self.assertEqual(window.param_panel._roi_group.title(), "Band boxes")
        self.assertEqual(window.results_panel._title.text(), "Band rows")
        self.assertEqual(window._export_btn.text(), "Export")
        self.assertEqual(window._figure_mode_window._layout_group.title_text(), "Step 1: Choose Layout")
        self.assertEqual(window._figure_mode_window._annot_undo_btn.text(), "Undo")
        self.assertEqual(window._status_bar.currentMessage(), "Opened Figure Layout.")
        self.assertEqual(window._files_toggle_btn.toolTip(), "Collapse Uploaded Files panel")

    def test_no_english_sentence_is_left_on_screen_in_chinese(self) -> None:
        import re

        from PySide6.QtWidgets import (
            QAbstractButton, QFontComboBox, QGroupBox, QLabel, QWidget,
        )

        from core.template_engine import TemplateEngine

        window = self._make_window()
        window._open_quantify_workspace()
        window._open_layout_workspace()
        window._language_combo.setCurrentIndex(window._language_combo.findData(LANG_ZH_CN))

        names = {template.display_name for template in TemplateEngine.all_templates()}
        allowed = names | {"English", "PDF", "TIFF", "PPTX", "Group A", "Group B", "Group C"}
        english = re.compile(r"[A-Za-z]{3,}")
        chinese = re.compile(r"[\u4e00-\u9fff]")
        left: set[str] = set()
        for widget in window.findChildren(QWidget):
            if isinstance(widget, QFontComboBox) or isinstance(widget.parent(), QFontComboBox):
                continue
            texts = [widget.toolTip()]
            if isinstance(widget, (QLabel, QAbstractButton)):
                texts.append(widget.text())
            elif isinstance(widget, QGroupBox):
                texts.append(widget.title())
            for text in texts:
                if text and english.search(text) and not chinese.search(text) and text not in allowed:
                    left.add(text)

        self.assertEqual(sorted(left), [])

    def test_one_tool_translation_failure_does_not_block_other_tools(self) -> None:
        window = self._make_window()
        table = ColumnTableWindow(samples=1, replicates=1, parent=window)
        window._mount_column_table_in_workspace(table)
        window._open_layout_workspace()

        with patch.object(
            table,
            "set_language",
            side_effect=RuntimeError("simulated translation failure"),
        ):
            window._language_combo.setCurrentIndex(
                window._language_combo.findData(LANG_ZH_CN)
            )

        self.assertEqual(window.param_panel._roi_group.title(), "条带框")
        self.assertEqual(window.results_panel._title.text(), "条带行")
        self.assertEqual(window._figure_mode_window._layout_group.title_text(), "步骤 1：选择布局")
        self.assertEqual(window._figure_mode_window._annot_undo_btn.text(), "撤销")


if __name__ == "__main__":
    unittest.main()
