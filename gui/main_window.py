"""Main application window: the Quantify & Plot and Figure Layout workspaces."""
from __future__ import annotations

import shutil
import sys
import tempfile
from pathlib import Path

from PySide6.QtCore import Qt, QObject, QThread, QRectF, QSize, QEvent, QTimer
from core.measure import BACKGROUND_METHODS, METHOD_PROFILE
from core.quant_session import BACKGROUND_METHOD_NAME
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QCloseEvent,
    QFont,
    QFontMetrics,
    QKeySequence,
    QShortcut,
)
from PySide6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QSplitter, QVBoxLayout, QStackedWidget,
    QToolBar,
    QHBoxLayout, QToolButton, QPushButton, QFrame, QSizePolicy, QLabel, QListWidget, QGridLayout, QComboBox,
    QMenu,
    QSpacerItem,
)

from config.settings import (
    APP_NAME,
    COLOR_ACCENT,
    COLOR_ACCENT_DARK,
    COLOR_ACCENT_LIGHT,
    COLOR_ACCENT_TEXT,
    COLOR_BORDER,
    COLOR_BORDER_LIGHT,
    COLOR_SURFACE,
    COLOR_TEXT,
    COLOR_TEXT_HINT,
    COLOR_TEXT_MUTED,
)
from core.image_transform import (
    ImageTransformParams,
    geometry_transform_to_dict,
    image_transform_to_dict,
)
from gui.figure_generation import ColumnTableWindow
from gui.image_canvas import ImageCanvas
from gui.image_transform_dialog import ImageTransformDialog
from gui.param_panel import ParamPanel
from gui.results_panel import ResultsPanel
from gui.redesign_styles import restyle_param_panel
from gui.status_messages import LocalizedStatusBar
from gui.theme import install_combo_popup_fix
from utils.logger import get_logger
from utils.persistence import AppPersistence
from utils.i18n import LANG_EN, LANG_ZH_CN, tr
from gui import theming
from gui.icons import (
    _folder_open_icon,
    _panel_arrow_icon,
    _about_icon,
    _theme_toggle_icon,
)
from gui.workers import UploadConversionWorker
from gui.image_panel_widgets import (
    AUTO_STRAIGHTEN_TOOLTIP,
    _ImagePanelWidget,
)
from gui.main_window_upload import UploadMixin
from gui.main_window_image_ops import ImageOperationsMixin
from gui.main_window_quantify import QuantifyMixin
from gui.main_window_export import ExportMixin
from gui.main_window_experiment import ExperimentMixin
from gui.main_window_densitometry import DensitometryMixin
from gui.main_window_saved import SavedDensitometryMixin
from core import experiment_file
from gui.localization import MessageBox, set_dialog_language

log = get_logger(__name__)

_MAX_IMAGE_PANELS = 4


class MainWindow(
    QuantifyMixin, ExportMixin, ExperimentMixin, DensitometryMixin, SavedDensitometryMixin,
    ImageOperationsMixin,
    UploadMixin, QMainWindow
):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.resize(1200, 800)
        self.setMinimumSize(900, 600)

        self._image_path: str | None = None
        self._auto_detections: list[dict] = []
        self._active_slot_index: int | None = None
        self._slot_states: list[dict] = [
            {
                "path": None,
                "selected": False,
                "auto_detections": [],
                "image_operation_history": [],
                "quant": None,
            }
            for _ in range(_MAX_IMAGE_PANELS)
        ]
        self._persistence = AppPersistence()
        self._persistence.update_config()
        saved_language = self._persistence.read_config().get("ui", {}).get("language", LANG_EN)
        self._language = saved_language if saved_language in {LANG_EN, LANG_ZH_CN} else LANG_EN
        # Set the theme before any widget is built so each one starts in it.
        saved_theme = self._persistence.read_config().get("ui", {}).get("theme")
        theming.install()
        install_combo_popup_fix()
        self._theme = theming.set_theme(
            saved_theme if saved_theme in theming.THEMES else theming.THEME_LIGHT
        )

        # Worker thread references (kept to avoid GC)
        self._upload_worker: UploadConversionWorker | None = None
        self._upload_thread: QThread | None = None
        self._pending_upload: dict[str, list[Path]] | None = None
        self._direct_exporter = None
        self._supported_upload_exts: set[str] = {".scn", ".sscn", ".mscn", ".smscn"}
        self._direct_tiff_exts: set[str] = {".tif", ".tiff"}
        self._conversion_cache_dir = Path(tempfile.mkdtemp(prefix="wb_analyzer_tiff_cache_"))
        self._converted_documents: dict[str, dict] = {}
        # Taken off Uploaded Files: a figure strip or an open window may still
        # show one, and Export then needs the file it was imported from.
        self._unlisted_documents: dict[str, dict] = {}
        self._main_splitter: QSplitter | None = None
        self._viewer_splitters: list[QSplitter] = []
        self._files_panel_collapsed = False
        self._files_panel_last_width = 236
        self._files_panel_min_width = 190
        self._files_panel_max_width = 460
        self._files_panel_collapsed_width = 40
        self._figure_windows: list[ColumnTableWindow] = []
        self._embedded_column_table: ColumnTableWindow | None = None
        self._figure_mode_window = None
        self._workspace_focus_target: str = "image"
        self._home_mode_active = True
        self._return_shortcuts: list[QShortcut] = []
        self._same_size_crops = False
        self._init_quantify_state()
        self._init_experiment_state()
        self._init_saved_densitometries()
        self._image_transform_dialog: ImageTransformDialog | None = None

        self._persist_layout_on_close = False
        self._layout_memory: dict[str, list[int]] = self._load_layout_memory()
        saved_files_width = self._layout_memory.get("files_width")
        if saved_files_width:
            self._files_panel_last_width = max(
                self._files_panel_min_width,
                min(saved_files_width[0], self._files_panel_max_width),
            )
        self._build_ui()
        self._video_tutorial_window = None
        self._apply_persisted_ui_preferences()
        self._connect_signals()
        self._register_shortcuts()
        self._set_language(self._language, persist=False)

    # ── UI construction ────────────────────────────────────────────────────────

    def _build_ui(self) -> None:
        self.setObjectName(theming.WINDOW_NAME)
        # ── Top bar: Import · workspace tabs · tutorial · language ────────────
        tb = QToolBar("Main", self)
        tb.setMovable(False)
        tb.setFloatable(False)
        tb.setStyleSheet(f"""
            QToolBar {{
                background: transparent;
                border: none;
            }}
            QToolButton#tb_open_btn {{
                background-color: {COLOR_TEXT};
                border: 1px solid {COLOR_TEXT};
                border-radius: 17px; /* exact */
                color: #FEFEFE;
                padding: 0px 20px;
                font-size: 14px;
                font-weight: 600;
            }}
            QToolButton#tb_open_btn:hover {{
                background-color: #3B4A43;
                border-color: #3B4A43;
            }}
            QToolButton#tb_open_btn:disabled {{
                background-color: #9AA8A1;
                border-color: #9AA8A1;
            }}
            QFrame#section2_group {{
                background-color: #E9EEEB;
                border: 1px solid {COLOR_BORDER};
                border-radius: 18px; /* exact */
            }}
            QPushButton#quantify_tab_btn, QPushButton#layout_tab_btn {{
                background-color: transparent;
                border: none;
                border-radius: 14px; /* exact */
                color: #3B4A43;
                padding: 0px 16px;
                font-size: 13px;
            }}
            QPushButton#quantify_tab_btn:hover, QPushButton#layout_tab_btn:hover {{
                background-color: rgba(255, 255, 255, 0.6);
            }}
            QPushButton#quantify_tab_btn:checked, QPushButton#layout_tab_btn:checked {{
                background-color: {COLOR_ACCENT};
                color: #FEFEFE;
                font-weight: 600;
            }}
            QComboBox#language_selector {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 15px; /* exact */
                color: #3B4A43;
                padding: 0px 12px;
                min-width: 80px;
                font-size: 13px;
            }}
            QComboBox#language_selector::drop-down {{
                border: none;
                width: 24px;
            }}
            QComboBox#language_selector::down-arrow {{
                image: url(theme:chevron-down);
                width: 11px;
                height: 11px;
                margin-right: 8px;
            }}
            QPushButton#export_btn {{
                background-color: {COLOR_ACCENT};
                border: 1px solid {COLOR_ACCENT};
                border-radius: 15px; /* exact */
                color: #FEFEFE;
                padding: 0px 18px;
                font-size: 13px;
                font-weight: 600;
            }}
            QPushButton#export_btn:hover {{
                background-color: {COLOR_ACCENT_DARK};
                border-color: {COLOR_ACCENT_DARK};
            }}
            QPushButton#tutorial_btn, QPushButton#reset_all_btn {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 15px; /* exact */
                color: #3B4A43;
                padding: 0px 14px;
                font-size: 13px;
            }}
            QPushButton#tutorial_btn:hover, QPushButton#reset_all_btn:hover {{
                background-color: {COLOR_ACCENT_LIGHT};
                border-color: {COLOR_ACCENT};
            }}
            QToolBar QToolButton#experiment_btn {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 17px; /* exact */
                color: #3B4A43;
                padding: 0px 16px;
                font-size: 13px;
            }}
            QToolBar QToolButton#experiment_btn:hover {{
                background-color: {COLOR_ACCENT_LIGHT};
                border-color: {COLOR_ACCENT};
            }}
            QToolBar QToolButton#experiment_btn::menu-indicator {{
                image: none;
            }}
            QToolBar QToolButton#theme_toggle_btn, QToolBar QToolButton#about_btn {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 15px; /* exact */
                padding: 0px;
            }}
            QToolBar QToolButton#theme_toggle_btn:hover, QToolBar QToolButton#about_btn:hover {{
                background-color: {COLOR_ACCENT_LIGHT};
                border-color: {COLOR_ACCENT};
            }}
        """)
        self.addToolBar(tb)

        self._act_open = QAction("Import Images", self)
        self._act_open.setIcon(_folder_open_icon())
        self._act_open.setShortcut(QKeySequence.StandardKey.Open)

        def _make_action_button(action: QAction, name: str) -> QToolButton:
            btn = QToolButton()
            btn.setDefaultAction(action)
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
            btn.setObjectName(name)
            btn.setAutoRaise(False)
            return btn

        open_btn = _make_action_button(self._act_open, "tb_open_btn")
        self._open_toolbar_btn = open_btn
        open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        open_btn.setFixedHeight(34)
        self._open_toolbar_action = tb.addWidget(open_btn)

        # An experiment as one file: the blots, their boxes, the names and the chart.
        self._act_open_experiment = QAction("Open Experiment…", self)
        self._act_save_experiment = QAction("Save Experiment", self)
        self._act_save_experiment.setShortcut(QKeySequence.StandardKey.Save)
        self._act_save_experiment_as = QAction("Save Experiment As…", self)
        self._act_save_experiment_as.setShortcut(QKeySequence.StandardKey.SaveAs)
        self._act_recent_experiments = QAction("Recent Experiments…", self)
        self._experiment_menu = QMenu(self)
        self._experiment_menu.addAction(self._act_open_experiment)
        self._experiment_menu.addAction(self._act_recent_experiments)
        self._experiment_menu.addSeparator()
        self._experiment_menu.addAction(self._act_save_experiment)
        self._experiment_menu.addAction(self._act_save_experiment_as)
        # How the background under each band is found.  The lane profile is
        # the default; the strips are kept so that results of version 1.0
        # can be repeated.
        self._experiment_menu.addSeparator()
        self._background_menu = self._experiment_menu.addMenu("Background method")
        self._background_method_group = QActionGroup(self)
        self._background_method_actions: dict[str, QAction] = {}
        for method in BACKGROUND_METHODS:
            action = QAction(BACKGROUND_METHOD_NAME[method], self)
            action.setCheckable(True)
            action.setChecked(method == METHOD_PROFILE)
            action.triggered.connect(
                lambda _checked=False, chosen=method: self._set_background_method(chosen)
            )
            self._background_method_group.addAction(action)
            self._background_menu.addAction(action)
            self._background_method_actions[method] = action
        self._experiment_btn = QToolButton()
        self._experiment_btn.setObjectName("experiment_btn")
        self._experiment_btn.setText("Experiment")
        self._experiment_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextOnly)
        self._experiment_btn.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self._experiment_btn.setMenu(self._experiment_menu)
        self._experiment_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._experiment_btn.setFixedHeight(34)
        self._experiment_toolbar_action = tb.addWidget(self._experiment_btn)
        # On the window too, so the shortcuts work while the menu is closed.
        self.addActions([self._act_save_experiment, self._act_save_experiment_as])

        # The two workspaces as a segmented control.  The attribute names are
        # kept from the earlier toolbar so the tutorial keeps finding them.
        self._workspace_toolbar_group = QFrame()
        self._workspace_toolbar_group.setObjectName("section2_group")
        workspace_layout = QHBoxLayout(self._workspace_toolbar_group)
        workspace_layout.setContentsMargins(4, 4, 4, 4)
        workspace_layout.setSpacing(2)
        self._workspace_toolbar_group.setFixedHeight(36)
        self._quantify_tab_btn = QPushButton("① Quantify && Plot")
        self._quantify_tab_btn.setObjectName("quantify_tab_btn")
        self._quantify_tab_btn.setCheckable(True)
        self._quantify_tab_btn.setFixedHeight(28)
        self._quantify_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._quantify_tab_btn.clicked.connect(self._open_quantify_workspace)
        workspace_layout.addWidget(self._quantify_tab_btn)
        self._layout_tab_btn = QPushButton("② Figure Layout")
        self._layout_tab_btn.setObjectName("layout_tab_btn")
        self._layout_tab_btn.setCheckable(True)
        self._layout_tab_btn.setFixedHeight(28)
        self._layout_tab_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._layout_tab_btn.clicked.connect(self._open_layout_workspace)
        workspace_layout.addWidget(self._layout_tab_btn)
        self._workspace_toolbar_action = tb.addWidget(self._workspace_toolbar_group)
        self._workspace_toolbar_action.setVisible(True)

        # Keep tutorial and language anchored at the far right.
        stretch = QWidget()
        stretch.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        stretch.setStyleSheet("background: transparent;")
        tb.addWidget(stretch)

        # One export for both workspaces: data, chart, figure, uncropped blots, original files, methods.
        self._export_btn = QPushButton("Export")
        self._export_btn.setObjectName("export_btn")
        self._export_btn.setFixedHeight(30)
        self._export_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._export_btn.setToolTip(
            "Save everything for the paper into one folder: results workbook, chart, "
            "blot figure, uncropped blots, original image files, methods text and the "
            "analysis record."
        )
        self._export_btn.clicked.connect(self._on_export_requested)
        self._export_toolbar_action = tb.addWidget(self._export_btn)

        # Ends this experiment and starts the next with an empty app.  "All"
        # tells it from the Reset of the figure in Figure Layout.
        self._reset_all_btn = QPushButton("Reset All")
        self._reset_all_btn.setObjectName("reset_all_btn")
        self._reset_all_btn.setFixedHeight(30)
        self._reset_all_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reset_all_btn.clicked.connect(lambda _checked=False: self._on_reset_all())
        self._reset_all_toolbar_action = tb.addWidget(self._reset_all_btn)

        # Sun while dark (click for light), moon while light (click for dark).
        self._theme_toggle_btn = QToolButton()
        self._theme_toggle_btn.setObjectName("theme_toggle_btn")
        self._theme_toggle_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._theme_toggle_btn.setIconSize(QSize(16, 16))
        self._theme_toggle_btn.setFixedSize(30, 30)
        self._theme_toggle_btn.clicked.connect(self._toggle_theme)
        self._theme_toolbar_action = tb.addWidget(self._theme_toggle_btn)
        self._refresh_theme_toggle()

        self._tutorial_btn = QPushButton("User Tutorial")
        self._tutorial_btn.setObjectName("tutorial_btn")
        self._tutorial_btn.setFixedHeight(30)
        self._tutorial_toolbar_action = tb.addWidget(self._tutorial_btn)

        # Which version is running, how to cite it, where newer versions are.
        self._about_btn = QToolButton()
        self._about_btn.setObjectName("about_btn")
        self._about_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._about_btn.setIconSize(QSize(16, 16))
        self._about_btn.setFixedSize(30, 30)
        self._about_btn.clicked.connect(self._show_about)
        self._about_toolbar_action = tb.addWidget(self._about_btn)
        self._refresh_about_button()

        self._language_combo = QComboBox()
        self._language_combo.setObjectName("language_selector")
        self._language_combo.setFixedHeight(30)
        self._language_combo.addItem("English", LANG_EN)
        self._language_combo.addItem("中文", LANG_ZH_CN)
        self._language_combo.setToolTip("Language")
        self._language_toolbar_action = tb.addWidget(self._language_combo)

        # ── Left sidebar: files on top, lane settings below (both visible) ────
        self._main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._main_splitter.setChildrenCollapsible(False)
        self._main_splitter.setHandleWidth(7)

        self._files_panel = QFrame()
        self._files_panel.setObjectName("uploaded_files_panel")
        self._files_panel.setStyleSheet(f"""
            QFrame#uploaded_files_panel {{
                background-color: transparent;
                border: none;
            }}
            QFrame#files_card {{
                background-color: {COLOR_SURFACE};
                border: 1px solid #D9E0DC;
                border-radius: 10px;
            }}
            QLabel#files_panel_title {{
                background: transparent;
                color: {COLOR_TEXT_MUTED};
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#files_panel_toggle {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                color: #3B4A43;
                min-width: 22px;
                max-width: 22px;
                min-height: 22px;
                max-height: 22px;
                padding: 0px;
                font-size: 11px;
                font-weight: 700;
            }}
            QPushButton#files_panel_toggle:hover {{
                background-color: {COLOR_ACCENT_LIGHT};
                border-color: {COLOR_ACCENT};
            }}
            QListWidget#uploaded_files_list {{
                background-color: {COLOR_SURFACE};
                border: none;
                color: {COLOR_TEXT};
                font-size: 13px;
                padding: 0px;
                outline: none;
            }}
            QListWidget#uploaded_files_list::item {{
                padding: 0px;
                border-radius: 6px;
            }}
            QListWidget#uploaded_files_list::item:selected {{
                background-color: {COLOR_ACCENT_LIGHT};
                color: {COLOR_ACCENT_TEXT};
            }}
            QLabel#files_drop_hint {{
                background: transparent;
                border: 1px dashed #B5C2BC;
                border-radius: 6px;
                color: {COLOR_TEXT_HINT};
                font-size: 11px;
                padding: 0px 4px;
            }}
            QPushButton#export_all_tiffs_btn {{
                background-color: {COLOR_SURFACE};
                border: 1px solid {COLOR_BORDER};
                border-radius: 6px;
                color: #3B4A43;
                padding: 0px 6px;
                font-size: 11px;
            }}
            QPushButton#export_all_tiffs_btn:hover {{
                background-color: {COLOR_ACCENT_LIGHT};
                border-color: {COLOR_ACCENT};
            }}
            QPushButton#export_all_tiffs_btn:disabled {{
                color: #9AA8A1;
                border-color: {COLOR_BORDER_LIGHT};
            }}
        """)
        # Sidebar = two separate cards: files on top, ROI settings below.
        files_layout = QVBoxLayout(self._files_panel)
        files_layout.setContentsMargins(8, 8, 2, 8)
        files_layout.setSpacing(8)
        self._files_card = QFrame()
        self._files_card.setObjectName("files_card")
        self._files_card_layout = QVBoxLayout(self._files_card)
        self._files_card_layout.setContentsMargins(8, 8, 8, 8)
        self._files_card_layout.setSpacing(6)
        files_header = QHBoxLayout()
        files_header.setContentsMargins(0, 0, 0, 0)
        files_header.setSpacing(6)
        # The panel folds away to the left, so the arrow points left.
        self._files_toggle_btn = QPushButton()
        self._files_toggle_btn.setObjectName("files_panel_toggle")
        self._files_toggle_btn.setIconSize(QSize(10, 10))
        self._set_files_toggle_arrow("left")
        self._files_toggle_btn.setToolTip("Collapse Uploaded Files panel")
        files_header.addWidget(self._files_toggle_btn)
        self._files_title = QLabel("Uploaded Files")
        self._files_title.setObjectName("files_panel_title")
        files_header.addWidget(self._files_title)
        files_header.addStretch(1)
        self._files_card_layout.addLayout(files_header)
        self._files_list = QListWidget()
        self._files_list.setObjectName("uploaded_files_list")
        self._files_list.setMinimumHeight(72)
        self._files_card_layout.addWidget(self._files_list, 1)
        # Files can be dropped anywhere on the window, so the row needs no
        # label saying so; it holds the TIFF export only.
        files_actions = QHBoxLayout()
        files_actions.setContentsMargins(0, 0, 0, 0)
        files_actions.setSpacing(6)
        self._export_all_tiffs_btn = QPushButton("Export Display TIFFs")
        self._export_all_tiffs_btn.setObjectName("export_all_tiffs_btn")
        self._export_all_tiffs_btn.setFixedHeight(24)
        self._export_all_tiffs_btn.setEnabled(False)
        self._export_all_tiffs_btn.setToolTip(
            "Copies of the converted images with the display contrast applied, for slides "
            "and other programs. Not for quantification: the original files stay untouched."
        )
        files_actions.addWidget(self._export_all_tiffs_btn, 1)
        self._files_card_layout.addLayout(files_actions)
        files_layout.addWidget(self._files_card, 1)

        # Takes up the slack when the file list is folded into a rail.
        self._files_bottom_spacer = QSpacerItem(
            0, 0, QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Minimum
        )
        files_layout.addSpacerItem(self._files_bottom_spacer)
        self._main_splitter.addWidget(self._files_panel)

        # ── Workspace: [image over results] | [data table over bar chart] ─────
        self._workspace_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._workspace_splitter.setChildrenCollapsible(False)
        self._workspace_splitter.setHandleWidth(7)
        self._workspace_splitter.setOpaqueResize(True)

        self._center_splitter = QSplitter(Qt.Orientation.Vertical)
        self._center_splitter.setChildrenCollapsible(False)
        self._center_splitter.setHandleWidth(7)
        self._center_splitter.setOpaqueResize(True)

        self._viewer_column = QWidget()
        self._viewer_column.setObjectName("viewer_column")
        viewer_column_layout = QVBoxLayout(self._viewer_column)
        viewer_column_layout.setContentsMargins(8, 8, 4, 4)
        viewer_column_layout.setSpacing(6)

        # Detect Band and the tools for the boxes: one bar above the image
        # they act on (Quantify & Plot only).
        self.param_panel = ParamPanel()
        restyle_param_panel(self.param_panel)
        self._param_panel_host = QWidget()
        self._param_panel_host.setObjectName("param_panel_host")
        self._param_panel_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._param_panel_host.setStyleSheet(
            "QWidget#param_panel_host {"
            f"background-color: {COLOR_SURFACE};"
            "border: 1px solid #D9E0DC;"
            "border-radius: 10px;"
            "}"
        )
        # The bar keeps its natural height; the image takes the rest.
        self._param_panel_host.setSizePolicy(
            QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum
        )
        self._param_panel_layout = QVBoxLayout(self._param_panel_host)
        self._param_panel_layout.setContentsMargins(8, 6, 10, 6)
        self._param_panel_layout.setSpacing(0)
        self._param_panel_layout.addWidget(self.param_panel)
        viewer_column_layout.addWidget(self._param_panel_host)

        self._viewer_container = QWidget()
        self._viewer_container.setObjectName("workspace_viewer_panel")
        self._viewer_layout = QGridLayout(self._viewer_container)
        self._viewer_layout.setContentsMargins(0, 0, 0, 0)
        self._viewer_layout.setSpacing(6)
        self._image_panels = [_ImagePanelWidget() for _ in range(_MAX_IMAGE_PANELS)]
        for panel in self._image_panels:
            panel.setVisible(False)
        viewer_column_layout.addWidget(self._viewer_container, 1)
        # Keep `self.canvas` alias for backward compatibility with existing methods.
        self.canvas = self._image_panels[0].canvas

        # Empty state shown until the first image is loaded.
        self._empty_state = QLabel()
        self._empty_state.setObjectName("viewer_empty_state")
        self._empty_state.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._empty_state.setWordWrap(True)
        self._empty_state.setTextFormat(Qt.TextFormat.RichText)
        self._empty_state.setStyleSheet(
            "QLabel#viewer_empty_state {"
            f"background-color: {COLOR_SURFACE};"
            "border: 1px dashed #B5C2BC;"
            "border-radius: 10px;"
            f"color: {COLOR_TEXT_MUTED};"
            "font-size: 14px;"
            "padding: 32px;"
            "}"
        )
        viewer_column_layout.addWidget(self._empty_state, 1)
        self._center_splitter.addWidget(self._viewer_column)

        # The measured band rows sit under the images.
        self.results_panel = ResultsPanel()
        self._results_dock = QFrame()
        self._results_dock.setObjectName("results_host")
        self._results_dock.setStyleSheet(
            "QFrame#results_host { background: transparent; border: none; }"
        )
        results_host_layout = QVBoxLayout(self._results_dock)
        results_host_layout.setContentsMargins(8, 4, 4, 8)
        results_host_layout.setSpacing(0)
        results_host_layout.addWidget(self.results_panel)
        self._results_dock.setMinimumHeight(170)
        self._results_dock.setVisible(False)
        self._center_splitter.addWidget(self._results_dock)
        self._center_splitter.setStretchFactor(0, 3)
        self._center_splitter.setStretchFactor(1, 1)
        self._center_splitter.setSizes([470, 300])
        self._workspace_splitter.addWidget(self._center_splitter)

        self._figure_workspace = QWidget()
        self._figure_workspace.setMinimumWidth(360)
        self._figure_workspace.setStyleSheet(
            "QWidget#figure_workspace { background-color: transparent; border: none; }"
        )
        self._figure_workspace.setObjectName("figure_workspace")
        figure_workspace_layout = QVBoxLayout(self._figure_workspace)
        figure_workspace_layout.setContentsMargins(4, 8, 8, 8)
        figure_workspace_layout.setSpacing(6)

        self._figure_right_splitter = QSplitter(Qt.Orientation.Vertical)
        self._figure_right_splitter.setChildrenCollapsible(False)
        self._figure_right_splitter.setHandleWidth(7)
        self._figure_right_splitter.setOpaqueResize(True)

        self._figure_table_host = QWidget()
        self._figure_table_host.setObjectName("workspace_table_panel")
        self._figure_table_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._figure_table_host_layout = QVBoxLayout(self._figure_table_host)
        self._figure_table_host_layout.setContentsMargins(0, 0, 0, 0)
        self._figure_table_host_layout.setSpacing(0)
        self._figure_table_placeholder = QLabel("The data table appears here.")
        self._figure_table_placeholder.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; padding: 10px; background: transparent;")
        self._figure_table_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._figure_table_host_layout.addWidget(self._figure_table_placeholder)

        self._figure_preview_host = QWidget()
        self._figure_preview_host.setObjectName("workspace_figure_panel")
        self._figure_preview_host.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._figure_preview_host_layout = QVBoxLayout(self._figure_preview_host)
        self._figure_preview_host_layout.setContentsMargins(0, 0, 0, 0)
        self._figure_preview_host_layout.setSpacing(0)
        self._figure_preview_placeholder = QLabel("Generated figure preview will appear here.")
        self._figure_preview_placeholder.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; padding: 10px; background: transparent;")
        self._figure_preview_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._figure_preview_host_layout.addWidget(self._figure_preview_placeholder)

        self._figure_right_splitter.addWidget(self._figure_table_host)
        self._figure_right_splitter.addWidget(self._figure_preview_host)
        self._figure_right_splitter.setStretchFactor(0, 1)
        self._figure_right_splitter.setStretchFactor(1, 1)
        self._figure_right_splitter.setSizes([420, 280])

        self._figure_workspace_stack = QStackedWidget()
        self._quantify_page = QWidget()
        quantify_layout = QVBoxLayout(self._quantify_page)
        quantify_layout.setContentsMargins(0, 0, 0, 0)
        quantify_layout.setSpacing(0)
        quantify_layout.addWidget(self._figure_right_splitter, 1)

        self._layout_workspace_host = QWidget()
        self._layout_workspace_layout = QVBoxLayout(self._layout_workspace_host)
        self._layout_workspace_layout.setContentsMargins(0, 0, 0, 0)
        self._layout_workspace_layout.setSpacing(0)
        self._layout_placeholder = QLabel("The figure appears here.")
        self._layout_placeholder.setStyleSheet(f"color: {COLOR_TEXT_MUTED}; font-size: 12px; padding: 10px; background: transparent;")
        self._layout_placeholder.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._layout_workspace_layout.addWidget(self._layout_placeholder)

        self._figure_workspace_stack.addWidget(self._quantify_page)
        self._figure_workspace_stack.addWidget(self._layout_workspace_host)
        figure_workspace_layout.addWidget(self._figure_workspace_stack, 1)

        self._figure_workspace.setVisible(False)
        self._workspace_splitter.addWidget(self._figure_workspace)
        self._workspace_splitter.setStretchFactor(0, 3)
        self._workspace_splitter.setStretchFactor(1, 2)
        self._workspace_splitter.setSizes([900, 0])
        self._viewer_container.installEventFilter(self)
        self._figure_table_host.installEventFilter(self)
        self._figure_preview_host.installEventFilter(self)
        self._apply_workspace_focus_styles()
        self._main_splitter.addWidget(self._workspace_splitter)

        self._main_splitter.setStretchFactor(0, 0)
        self._main_splitter.setStretchFactor(1, 1)
        self._files_panel.setMinimumWidth(self._files_panel_min_width)
        self._files_panel.setMaximumWidth(self._files_panel_max_width)
        self._main_splitter.setSizes([self._files_panel_last_width, 1140])

        # ── App shell ─────────────────────────────────────────────────────────
        self._mode_container = QStackedWidget()
        self._mode_container.addWidget(self._main_splitter)
        self._mode_container.setCurrentWidget(self._main_splitter)
        self.setCentralWidget(self._mode_container)
        # Containers that only group cards let the window gradient through.
        theming.mark_backdrop(
            self._mode_container,
            self._main_splitter,
            self._files_panel,
            self._workspace_splitter,
            self._center_splitter,
            self._viewer_column,
            self._viewer_container,
            self._results_dock,
            self._figure_workspace,
            self._figure_right_splitter,
            self._figure_workspace_stack,
            self._quantify_page,
            self._layout_workspace_host,
            stretch,
        )
        self.setAcceptDrops(True)

        # Home: sidebar with the file list, empty-state canvas, no analysis
        # or figure panels until images are imported or a workspace is chosen.
        self._param_panel_host.setVisible(False)

        # Status bar
        self._status_bar = LocalizedStatusBar(lambda: self._language)
        self.setStatusBar(self._status_bar)
        self._refresh_image_panel_layout()
        self._sync_workspace_tabs()
        self._status_bar.clearMessage()

    def _set_files_panel_collapsed(
        self,
        collapsed: bool,
        *,
        persist: bool = True,
    ) -> None:
        """Fold the file list away: the sidebar shrinks to a narrow rail."""
        if self._main_splitter is None:
            return
        if collapsed != self._files_panel_collapsed and collapsed:
            current_width = self._files_panel.width()
            if current_width > self._files_panel_collapsed_width:
                self._files_panel_last_width = max(
                    self._files_panel_min_width,
                    min(current_width, self._files_panel_max_width),
                )
        changed = collapsed != self._files_panel_collapsed
        self._files_panel_collapsed = collapsed
        self._sync_param_panel_visibility()
        if changed and persist:
            self._persistence.remember_ui_state(files_panel_collapsed=collapsed)

    def _lane_settings_belong_on_screen(self) -> bool:
        return not self._home_mode_active and not self._layout_workspace_active()

    def _sync_param_panel_visibility(self) -> None:
        """Lay the sidebar out for the current workspace and fold state."""
        collapsed = self._files_panel_collapsed
        # The sidebar holds the files only, so folded it is a rail everywhere.
        rail = collapsed

        # The bar with Detect Band belongs to Quantify & Plot.
        self._param_panel_host.setVisible(self._lane_settings_belong_on_screen())
        self._files_title.setVisible(not rail)
        self._files_list.setVisible(not collapsed)
        self._export_all_tiffs_btn.setVisible(not collapsed)
        self._files_bottom_spacer.changeSize(
            0,
            0,
            QSizePolicy.Policy.Minimum,
            QSizePolicy.Policy.Expanding if collapsed else QSizePolicy.Policy.Minimum,
        )
        sidebar_layout = self._files_panel.layout()
        sidebar_layout.setStretchFactor(self._files_card, 0 if collapsed else 1)
        self._files_card.setSizePolicy(
            QSizePolicy.Policy.Preferred,
            QSizePolicy.Policy.Maximum if collapsed else QSizePolicy.Policy.Expanding,
        )
        if rail:
            sidebar_layout.setContentsMargins(4, 8, 0, 8)
            self._files_card_layout.setContentsMargins(4, 6, 4, 6)
        else:
            sidebar_layout.setContentsMargins(8, 8, 2, 8)
            self._files_card_layout.setContentsMargins(8, 8, 8, 8)
        sidebar_layout.invalidate()
        # The arrow shows where the click sends the files: into a rail on the left.
        self._set_files_toggle_arrow("right" if collapsed else "left")
        self._files_toggle_btn.setToolTip(
            tr(
                "Expand Uploaded Files panel"
                if collapsed
                else "Collapse Uploaded Files panel",
                self._language,
            )
        )

        was_rail = self._files_panel.maximumWidth() <= self._files_panel_collapsed_width
        if rail:
            self._files_panel.setMinimumWidth(self._files_panel_collapsed_width)
            self._files_panel.setMaximumWidth(self._files_panel_collapsed_width)
            files_width = self._files_panel_collapsed_width
        else:
            self._files_panel.setMinimumWidth(self._files_panel_min_width)
            self._files_panel.setMaximumWidth(self._files_panel_max_width)
            files_width = max(
                self._files_panel_min_width,
                min(self._files_panel_last_width, self._files_panel_max_width),
            )
        if rail != was_rail:
            total = max(sum(self._main_splitter.sizes()), self._main_splitter.width(), 1)
            self._main_splitter.setSizes([files_width, max(200, total - files_width)])

    def _fit_workspace_tab_widths(self) -> None:
        """Size each top tab for its text in bold.

        The selected tab is drawn bold, which is wider than the regular
        weight the button measured itself with, so its text was cut off.
        """
        for button in (self._quantify_tab_btn, self._layout_tab_btn):
            font = QFont(button.font())
            font.setPixelSize(14)
            font.setBold(True)
            text = button.text().replace("&&", "&")
            text_width = QFontMetrics(font).horizontalAdvance(text)
            # 16px padding each side, 1px borders, and a little slack for
            # font differences between machines.
            button.setMinimumWidth(text_width + 2 * 16 + 2 + 10)

    def _sync_workspace_tabs(self) -> None:
        """Highlight the top tab of the workspace that is on screen."""
        quant = not self._home_mode_active and not self._layout_workspace_active()
        layout = not self._home_mode_active and self._layout_workspace_active()
        self._quantify_tab_btn.setChecked(quant)
        self._layout_tab_btn.setChecked(layout)

    def _sync_empty_state(self, has_images: bool) -> None:
        """Swap the image grid for the import hint while nothing is loaded."""
        self._empty_state.setVisible(not has_images)
        self._viewer_container.setVisible(has_images)

    def _apply_persisted_ui_preferences(self) -> None:
        config = self._persistence.read_config()
        ui = config.get("ui", {})
        collapsed = ui.get("sidebar_collapsed")
        if isinstance(collapsed, bool):
            self._set_files_panel_collapsed(collapsed, persist=False)
        self._sync_param_panel_visibility()

    def _set_files_toggle_arrow(self, direction: str) -> None:
        self._files_toggle_btn.setProperty("arrow", direction)
        self._files_toggle_btn.setIcon(_panel_arrow_icon(direction=direction))

    def _refresh_empty_state_text(self) -> None:
        language = getattr(self, "_language", LANG_EN)
        heading_color = theming.translate_hex(COLOR_TEXT)
        self._empty_state.setText(
            f"<div style='font-size:15px; font-weight:500; color:{heading_color};'>"
            + tr("Drop .scn or .tif files here, or click Import Images", language)
            + "</div>"
        )

    def _refresh_theme_toggle(self) -> None:
        dark = self._theme == theming.THEME_DARK
        language = getattr(self, "_language", LANG_EN)
        self._theme_toggle_btn.setIcon(_theme_toggle_icon(dark=dark))
        self._theme_toggle_btn.setToolTip(
            tr("Switch to light theme" if dark else "Switch to dark theme", language)
        )
        self._theme_toggle_btn.setAccessibleName(self._theme_toggle_btn.toolTip())

    def _refresh_about_button(self) -> None:
        language = getattr(self, "_language", LANG_EN)
        self._about_btn.setIcon(_about_icon())
        self._about_btn.setToolTip(
            tr("About this app: version, how to cite, newer versions", language)
        )
        self._about_btn.setAccessibleName(self._about_btn.toolTip())

    def _show_about(self) -> None:
        from gui.about_dialog import AboutDialog

        AboutDialog(self, self._language).exec()

    def _toggle_theme(self) -> None:
        self._set_theme(
            theming.THEME_LIGHT if self._theme == theming.THEME_DARK else theming.THEME_DARK
        )

    def _set_theme(self, theme: str, *, persist: bool = True) -> None:
        """Switch between the light and dark themes; layout stays the same."""
        self._theme = theming.set_theme(theme)
        self._act_open.setIcon(_folder_open_icon())
        self._refresh_theme_toggle()
        self._refresh_about_button()
        self._refresh_empty_state_text()
        if hasattr(self, "_files_toggle_btn"):
            self._set_files_toggle_arrow(self._files_toggle_btn.property("arrow") or "left")
        if persist:
            self._persistence.remember_ui_state(theme=self._theme)

    def _set_language(self, language: str, *, persist: bool = True) -> None:
        """Apply the display language while keeping analysis data untouched."""
        if language not in {LANG_EN, LANG_ZH_CN}:
            language = LANG_EN
        self._language = language
        set_dialog_language(language)
        combo_index = self._language_combo.findData(language)
        if combo_index >= 0 and self._language_combo.currentIndex() != combo_index:
            self._language_combo.blockSignals(True)
            self._language_combo.setCurrentIndex(combo_index)
            self._language_combo.blockSignals(False)

        self._language_combo.setToolTip(tr("Language", language))
        self._refresh_theme_toggle()
        self._refresh_about_button()
        self._act_open.setText(tr("Import Images", language))
        self._experiment_btn.setText(tr("Experiment", language) + " ▾")
        self._experiment_btn.setToolTip(tr(
            "Keep the open blots, their boxes, the protein names and the chart in one file, "
            "and open it again later.",
            language,
        ))
        self._act_open_experiment.setText(tr("Open Experiment…", language))
        self._act_recent_experiments.setText(tr("Recent Experiments…", language))
        self._background_menu.setTitle(tr("Background method", language))
        self._background_menu.setToolTip(tr(
            "How the background under each band is found. Lane profile: a baseline drawn "
            "under the band, as in gel analysis by lane plots. Strips: the way of version 1.0, "
            "kept so that older results can be repeated.",
            language,
        ))
        for method, action in self._background_method_actions.items():
            action.setText(tr(BACKGROUND_METHOD_NAME[method], language))
        self._act_save_experiment.setText(tr("Save Experiment", language))
        self._act_save_experiment_as.setText(tr("Save Experiment As…", language))
        # "&&" shows a literal ampersand instead of a keyboard mnemonic.
        self._quantify_tab_btn.setText(
            tr("① Quantify & Plot", language).replace("&", "&&")
        )
        self._layout_tab_btn.setText(tr("② Figure Layout", language))
        self._fit_workspace_tab_widths()
        self._refresh_empty_state_text()
        self._tutorial_btn.setText(tr("User Tutorial", language))
        self._refresh_uploaded_files_list()
        self._export_btn.setText(tr("Export", language))
        self._export_btn.setToolTip(tr(
            "Save everything for the paper into one folder: results workbook, chart, "
            "blot figure, uncropped blots, original image files, methods text and the "
            "analysis record.",
            language,
        ))
        self._reset_all_btn.setText(tr("Reset All", language))
        self._reset_all_btn.setToolTip(tr(
            "Clear everything and start a new experiment, as if the app was just opened. "
            "Asks to save first if something is not saved.",
            language,
        ))
        if self._video_tutorial_window is not None:
            self._video_tutorial_window.set_language(language)
        self._files_title.setText(tr("Uploaded Files", language))
        self._export_all_tiffs_btn.setText(tr("Export Display TIFFs", language))
        self._export_all_tiffs_btn.setToolTip(tr(
            "Copies of the converted images with the display contrast applied, for slides "
            "and other programs. Not for quantification: the original files stay untouched.",
            language,
        ))
        if self._embedded_column_table is None:
            self._figure_table_placeholder.setText(tr("The data table appears here.", language))
            self._figure_preview_placeholder.setText(tr("Generated figure preview will appear here.", language))
        self._layout_placeholder.setText(tr("The figure appears here.", language))
        self._refresh_language_targets(language)

        self._files_toggle_btn.setToolTip(tr(
            "Expand Uploaded Files panel"
            if self._files_panel_collapsed
            else "Collapse Uploaded Files panel",
            language,
        ))

        for panel in self._image_panels:
            panel.transform_btn.setToolTip(tr("Image Transform: Low / High / Gamma", language))
            panel.rotate_btn.setToolTip(tr(AUTO_STRAIGHTEN_TOOLTIP, language))
            panel.auto_straighten_action.setText(tr("Auto Straighten", language))
            panel.auto_straighten_action.setToolTip(
                tr("Detect how tilted the bands are and level them", language)
            )
            panel.select_checkbox.setToolTip(tr("Select this image", language))
            panel.zoom_out_btn.setToolTip(tr("Zoom out image", language))
            panel.zoom_in_btn.setToolTip(tr("Zoom in image", language))
            panel.fit_btn.setText(tr("Fit", language))
            # Button labels change width with the language.
            panel._update_toolbar_layout()
            panel.fit_btn.setToolTip(tr("Fit the whole image to this panel", language))
            panel.remove_btn.setToolTip(tr("Remove image", language))
            panel.rotate_custom_action.setText(tr("Custom", language))
            panel.rotate_custom_action.setToolTip(tr("Press Enter/Return to apply", language))
            panel.flip_vertical_action.setText(tr("Vertical", language))
            panel.flip_horizontal_action.setText(tr("Horizontal", language))
            panel.undo_image_operation_action.setText(tr("Undo", language))
        if self._home_mode_active:
            # Home needs no prompt; the empty canvas already says what to do.
            self._status_bar.clearMessage()
        elif self._layout_workspace_active():
            self._status_bar.showMessage(
                tr("Opened Figure Layout.", language)
            )
        else:
            self._status_bar.showMessage(tr("Opened Quantify & Plot.", language))
        if persist:
            self._persistence.remember_ui_state(language=language)

    def _refresh_language_targets(self, language: str) -> None:
        """Refresh every live tool independently so one failure cannot block others."""
        # The visible Figure Layout workspace is intentionally first. It is the
        # most time-sensitive target when the toolbar selector changes.
        candidates = [
            self._figure_mode_window,
            self._embedded_column_table,
            self.param_panel,
            self.results_panel,
            self._image_transform_dialog,
            *self._figure_windows,
        ]
        candidates.extend(
            widget
            for widget in QApplication.topLevelWidgets()
            if widget is not self
        )

        refreshed: set[int] = set()
        for target in candidates:
            if target is None or id(target) in refreshed:
                continue
            setter = getattr(target, "set_language", None)
            if not callable(setter):
                continue
            refreshed.add(id(target))
            try:
                setter(language)
            except Exception:
                log.exception(
                    "Failed to refresh %s to language %s",
                    type(target).__name__,
                    language,
                )

    def _on_language_changed(self, index: int) -> None:
        language = self._language_combo.itemData(index)
        self._set_language(str(language))

    def _show_video_tutorial(self) -> None:
        """Open the quick-start video with clickable steps."""
        try:
            from gui.video_tutorial import VideoTutorialWindow

            if self._video_tutorial_window is None:
                window = VideoTutorialWindow(self, language=self._language)
                window.exampleRequested.connect(self._load_example_blots)
                self._video_tutorial_window = window
            self._video_tutorial_window.start()
        except Exception:
            # Never leave the button dead: without the video player, open the
            # example blot instead and say why.
            log.exception("The tutorial video could not be opened")
            self._video_tutorial_window = None
            self._load_example_blots()
            self._status_bar.showMessage(
                tr(
                    "The tutorial video could not be opened on this computer. The example blot was opened instead.",
                    self._language,
                ),
                8000,
            )

    @staticmethod
    def _example_blot_paths() -> list[Path]:
        """The bundled example: a target protein blot and its loading control."""
        if getattr(sys, "frozen", False):
            root = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parents[1]))
        else:
            root = Path(__file__).resolve().parents[1]
        example_dir = root / "assets" / "tutorial"
        return [
            example_dir / "tutorial_target_protein.tif",
            example_dir / "tutorial_loading_control.tif",
        ]

    def _load_example_blots(self) -> bool:
        """Open the bundled example blots in the Quantify workspace."""
        paths = self._example_blot_paths()
        if any(not path.is_file() for path in paths):
            MessageBox.critical(
                self,
                tr("Example Blot Missing", self._language),
                tr(
                    "The built-in example blot could not be found. Please reinstall the application.",
                    self._language,
                ),
            )
            return False
        loaded_paths = {
            str(Path(state["path"]).expanduser().resolve())
            for state in self._slot_states
            if state.get("path")
        }
        new_paths = [path for path in paths if str(path.resolve()) not in loaded_paths]
        if len(new_paths) > self._available_image_slot_count():
            MessageBox.information(
                self,
                tr("Not Enough Free Image Windows", self._language),
                tr(
                    "The example needs two free image windows. Remove an open image first.",
                    self._language,
                ),
            )
            return False
        if self._home_mode_active or self._layout_workspace_active():
            self._open_quantify_workspace()
        if new_paths:
            self._complete_upload(
                results=[],
                selected_paths=new_paths,
                direct_tiffs=new_paths,
                unsupported=[],
            )
        self._status_bar.showMessage(
            tr("Opened the example blot: a target protein and its loading control.", self._language),
            5000,
        )
        return True

    def _toggle_files_panel(self) -> None:
        self._set_files_panel_collapsed(not self._files_panel_collapsed)

    def _on_main_splitter_moved(self, _pos: int, _index: int) -> None:
        if self._files_panel_collapsed:
            return
        current_width = self._files_panel.width()
        if current_width >= self._files_panel_min_width:
            self._files_panel_last_width = max(
                self._files_panel_min_width,
                min(current_width, self._files_panel_max_width),
            )

    @staticmethod
    def _clear_container_layout(container: QWidget) -> None:
        layout = container.layout()
        if layout is None:
            return
        while layout.count():
            item = layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.setParent(None)
                widget.deleteLater()

    def _restore_param_panel(self) -> None:
        self.param_panel.set_layout_simplified(False)
        self._set_crop_box_only(False)
        if self.param_panel.parentWidget() is not self._param_panel_host:
            self.param_panel.setParent(self._param_panel_host)
            self._param_panel_layout.addWidget(self.param_panel)
        self._sync_param_panel_visibility()

    def _dock_param_panel_in_layout(self) -> None:
        if self._figure_mode_window is None:
            return
        self.param_panel.set_layout_simplified(True)
        self._set_crop_box_only(True)
        self._figure_mode_window.set_context_controls_widget(None)
        self._sync_param_panel_visibility()

    def _set_crop_box_only(self, enabled: bool) -> None:
        for panel in self._image_panels:
            panel.canvas.set_crop_box_only(enabled)

    def _set_import_toolbar_visible(self, visible: bool) -> None:
        """Expose image import only inside a selected workspace."""
        self._open_toolbar_action.setVisible(visible)

    def _show_figure_workspace(self, page: str = "quantify") -> None:
        self._figure_workspace.setVisible(True)
        if page == "layout":
            self._figure_workspace_stack.setCurrentWidget(self._layout_workspace_host)
            self._results_dock.setVisible(False)
            self._dock_param_panel_in_layout()
        else:
            self._figure_workspace_stack.setCurrentWidget(self._quantify_page)
            if self._figure_mode_window is not None:
                self._figure_mode_window.set_context_controls_widget(None)
            self._restore_param_panel()
            self._results_dock.setVisible(True)
        total = max(sum(self._workspace_splitter.sizes()), 1)
        left = max(420, int(total * 0.50 if page == "layout" else total * 0.52))
        right = max(360, total - left)
        self._workspace_splitter.setSizes([left, right])
        if page != "layout":
            self._figure_right_splitter.setSizes([430, 290])
        self._apply_workspace_focus_styles()

    def _on_workspace_panel_focus_requested(self, panel: str) -> None:
        self._set_workspace_focus_target(panel)

    def _set_workspace_focus_target(self, panel: str) -> None:
        if panel not in {"image", "table", "figure"}:
            return
        self._workspace_focus_target = panel
        self._apply_workspace_focus_styles()

    def _apply_workspace_focus_styles(self) -> None:
        def _style(name: str, active: bool) -> str:
            border = COLOR_ACCENT if active else "#D9E0DC"
            return (
                f"QWidget#{name} {{ background-color: {COLOR_SURFACE}; "
                f"border: 1px solid {border}; border-radius: 10px; }}"
            )

        self._viewer_container.setStyleSheet(
            _style("workspace_viewer_panel", self._workspace_focus_target == "image")
        )
        self._figure_table_host.setStyleSheet(
            _style("workspace_table_panel", self._workspace_focus_target == "table")
        )
        self._figure_preview_host.setStyleSheet(
            _style("workspace_figure_panel", self._workspace_focus_target == "figure")
        )

    def eventFilter(self, watched: QObject, event) -> bool:
        if event.type() == QEvent.Type.MouseButtonPress:
            if watched is self._viewer_container:
                self._set_workspace_focus_target("image")
            elif watched is self._figure_table_host:
                self._set_workspace_focus_target("table")
            elif watched is self._figure_preview_host:
                self._set_workspace_focus_target("figure")
        return super().eventFilter(watched, event)

    def _mount_column_table_in_workspace(self, table_window: ColumnTableWindow) -> None:
        if self._embedded_column_table is not None and self._embedded_column_table is not table_window:
            self._embedded_column_table.deleteLater()
        content = table_window.take_content_widget()
        if content is None:
            raise RuntimeError("Figure table content is unavailable.")

        self._clear_container_layout(self._figure_table_host)
        self._clear_container_layout(self._figure_preview_host)

        content.setParent(self._figure_table_host)
        self._figure_table_host_layout.addWidget(content)

        table_window.setParent(self)
        table_window.set_figure_preview_host(self._figure_preview_host)
        table_window.panelFocusRequested.connect(self._on_workspace_panel_focus_requested)
        # The table follows the band boxes; its value choice and its export
        # come back to the measurements kept here.
        table_window.metricChanged.connect(self._on_quant_metric_changed)
        table_window.proteinChanged.connect(lambda _protein: self._refresh_quant_results())
        # "Divide by" under the data table is the choice of the Band rows list.
        table_window.referenceChanged.connect(self._on_quant_reference_changed)
        table_window.saveDensitometryRequested.connect(self._on_save_densitometry)
        table_window.savedDensitometryChosen.connect(self._on_saved_densitometry_chosen)
        table_window.removeSavedDensitometryRequested.connect(self._on_remove_saved_densitometry)
        table_window.set_saved_densitometries(self._saved_names(), self._saved_current)
        table_window.set_export_sheets_provider(self._quant_export_sheets)
        table_window.set_densitometry_provider(self._workbook_densitometries)
        self._embedded_column_table = table_window
        table_window.set_language(self._language)
        table_window._show_chart_placeholder()
        self._figure_windows = [table_window]
        self._remember_layout_sizes()
        self._show_figure_workspace("quantify")
        self._apply_layout_sizes()
        self._set_workspace_focus_target("table")

    def _open_quantify_workspace(self) -> None:
        """Open the Quantify & Plot workspace: image, results, table, chart."""
        self._home_mode_active = False
        self._set_import_toolbar_visible(True)
        self._workspace_toolbar_action.setVisible(True)
        self._mode_container.setCurrentWidget(self._main_splitter)
        self._remember_layout_sizes()
        self._show_figure_workspace("quantify")
        self._apply_layout_sizes()
        self._sync_workspace_tabs()

        if self._embedded_column_table is None:
            # The table takes the size of the measured data as soon as there is some.
            table_window = ColumnTableWindow(samples=3, replicates=1, parent=self)
            table_window.set_language(self._language)
            self._mount_column_table_in_workspace(table_window)
            self._sync_workspace_tabs()
        self._set_workspace_focus_target("image")
        if self._loaded_slot_indices():
            self._quant_show_open_slots()
            self._refresh_quant_results()
        else:
            self._status_bar.showMessage(tr(
                "Import a blot image, then click Detect Band to box and measure its bands.",
                self._language,
            ))

    def _loaded_slot_indices(self) -> list[int]:
        return [idx for idx, state in enumerate(self._slot_states) if state["path"]]

    def _available_image_slot_count(self) -> int:
        return sum(1 for state in self._slot_states if not state["path"])

    def _make_image_panel_splitter(self, orientation: Qt.Orientation) -> QSplitter:
        splitter = QSplitter(orientation)
        splitter.setChildrenCollapsible(False)
        splitter.setHandleWidth(8)
        splitter.setOpaqueResize(True)
        splitter.setStyleSheet("""
            QSplitter::handle {
                background-color: #D6E3ED;
                border: 1px solid #C4D4DF;
                border-radius: 3px;
            }
            QSplitter::handle:hover {
                background-color: #C7D8E4;
            }
        """)
        self._viewer_splitters.append(splitter)
        return splitter

    def _clear_image_panel_layout(self) -> None:
        for panel in self._image_panels:
            panel.setParent(None)

        for splitter in self._viewer_splitters:
            splitter.setParent(None)
            splitter.deleteLater()
        self._viewer_splitters.clear()

        while self._viewer_layout.count():
            item = self._viewer_layout.takeAt(0)
            widget = item.widget()
            if widget is not None and widget not in self._image_panels:
                widget.setParent(None)
                widget.deleteLater()
        for row in range(2):
            self._viewer_layout.setRowStretch(row, 0)
        for col in range(2):
            self._viewer_layout.setColumnStretch(col, 0)

    def _relayout_image_panels(self, loaded: list[int]) -> None:
        self._clear_image_panel_layout()

        for idx, panel in enumerate(self._image_panels):
            panel.setVisible(idx in loaded)

        if not loaded:
            return

        if len(loaded) == 1:
            self._viewer_layout.addWidget(self._image_panels[loaded[0]], 0, 0)
            self._viewer_layout.setRowStretch(0, 1)
            self._viewer_layout.setColumnStretch(0, 1)
            return

        if len(loaded) == 2:
            root = self._make_image_panel_splitter(Qt.Orientation.Vertical)
            for slot_index in loaded:
                root.addWidget(self._image_panels[slot_index])
            root.setSizes([1, 1])
        else:
            root = self._make_image_panel_splitter(Qt.Orientation.Horizontal)
            columns = [loaded[::2], loaded[1::2]]
            for column_slots in columns:
                column = self._make_image_panel_splitter(Qt.Orientation.Vertical)
                for slot_index in column_slots:
                    column.addWidget(self._image_panels[slot_index])
                if len(column_slots) > 1:
                    column.setSizes([1 for _ in column_slots])
                root.addWidget(column)
            root.setSizes([1, 1])

        self._viewer_layout.addWidget(root, 0, 0)
        self._viewer_layout.setRowStretch(0, 1)
        self._viewer_layout.setColumnStretch(0, 1)

    @staticmethod
    def _clone_auto_detections(detections: list[dict]) -> list[dict]:
        cloned: list[dict] = []
        for lane in detections:
            lane_copy = {
                "lane_index": lane["lane_index"],
                "lane_rect": QRectF(lane["lane_rect"]),
                "row_index": lane.get("row_index"),
                "bands": [],
            }
            for band in lane.get("bands", []):
                band_copy = dict(band)
                band_copy["band_rect"] = QRectF(band["band_rect"])
                lane_copy["bands"].append(band_copy)
            cloned.append(lane_copy)
        return cloned

    @staticmethod
    def _reset_canvas_widget(canvas: ImageCanvas) -> None:
        canvas.clear_image()

    def _save_active_slot_state(self) -> None:
        if self._active_slot_index is None:
            return
        slot = self._slot_states[self._active_slot_index]
        slot["path"] = self._image_path
        slot["auto_detections"] = self._clone_auto_detections(self._auto_detections)

    def _load_slot_state(self, slot_index: int) -> None:
        slot = self._slot_states[slot_index]
        self._image_path = slot["path"]
        self._auto_detections = self._clone_auto_detections(slot["auto_detections"])

    def _set_active_slot(self, slot_index: int | None) -> None:
        if self._active_slot_index == slot_index:
            return
        self._save_active_slot_state()
        self._active_slot_index = slot_index
        if slot_index is None:
            self._image_path = None
            self._auto_detections = []
            self.canvas = self._image_panels[0].canvas
            self._sync_image_transform_dialog()
            self._sync_quant_controls()
            return
        self.canvas = self._image_panels[slot_index].canvas
        self._load_slot_state(slot_index)
        self._sync_image_transform_dialog()
        self._sync_quant_controls()

    def _set_panel_checkbox(self, slot_index: int, checked: bool, enabled: bool) -> None:
        checkbox = self._image_panels[slot_index].select_checkbox
        checkbox.blockSignals(True)
        checkbox.setChecked(checked)
        checkbox.setEnabled(enabled)
        checkbox.blockSignals(False)
        self._slot_states[slot_index]["selected"] = checked

    def _set_panel_transform_enabled(self, slot_index: int, enabled: bool) -> None:
        panel = self._image_panels[slot_index]
        panel.transform_btn.setEnabled(enabled)
        panel.rotate_btn.setEnabled(enabled)
        panel.zoom_out_btn.setEnabled(enabled)
        panel.zoom_in_btn.setEnabled(enabled)

    def _refresh_image_panel_layout(self) -> None:
        loaded = self._loaded_slot_indices()
        self._sync_empty_state(bool(loaded))
        self._relayout_image_panels(loaded)

        if len(loaded) == 1:
            idx = loaded[0]
            for panel_idx in range(len(self._image_panels)):
                self._set_panel_checkbox(panel_idx, panel_idx == idx, False)
                self._set_panel_transform_enabled(
                    panel_idx,
                    panel_idx == idx and not self._image_panels[panel_idx].canvas.is_loading(),
                )
            self._set_active_slot(idx)
            return

        if len(loaded) > 1:
            selected = [idx for idx in loaded if self._slot_states[idx]["selected"]]
            if len(selected) > 1:
                keep = selected[-1]
                for idx in loaded:
                    self._set_panel_checkbox(idx, idx == keep, True)
                selected = [keep]
            for idx in loaded:
                self._set_panel_checkbox(idx, self._slot_states[idx]["selected"], True)
            for idx in range(len(self._image_panels)):
                if idx not in loaded:
                    self._set_panel_checkbox(idx, False, False)
                self._set_panel_transform_enabled(
                    idx,
                    idx in loaded and not self._image_panels[idx].canvas.is_loading(),
                )
            self._set_active_slot(selected[0] if selected else None)
            return

        for idx in range(len(self._image_panels)):
            self._set_panel_checkbox(idx, False, False)
            self._set_panel_transform_enabled(idx, False)
        self._set_active_slot(None)

    def _on_panel_checkbox_toggled(self, slot_index: int, checked: bool) -> None:
        loaded = self._loaded_slot_indices()
        if slot_index not in loaded:
            return

        if len(loaded) <= 1:
            self._set_panel_checkbox(slot_index, True, False)
            self._set_active_slot(slot_index)
            return

        if checked:
            for idx in loaded:
                self._set_panel_checkbox(idx, idx == slot_index, True)
            self._set_active_slot(slot_index)
        else:
            self._set_panel_checkbox(slot_index, False, True)
            self._set_active_slot(None)

    def _on_panel_remove_requested(self, slot_index: int) -> None:
        slot = self._slot_states[slot_index]
        if not slot["path"]:
            return

        was_active = self._active_slot_index == slot_index
        if was_active:
            self._save_active_slot_state()
        # Its boxes, roles and names come back when the blot is opened again.
        self._keep_closed_blot(slot_index)
        if was_active:
            self._active_slot_index = None
            self._image_path = None
            self._auto_detections = []

        removed_path = slot["path"]
        slot["path"] = None
        slot["selected"] = False
        slot["auto_detections"] = []
        slot["image_operation_history"] = []
        self._reset_quant_slot(slot_index, forget_image=removed_path)
        self._reset_canvas_widget(self._image_panels[slot_index].canvas)
        self._image_panels[slot_index].set_filename("")

        self._refresh_image_panel_layout()
        loaded = self._loaded_slot_indices()
        if not loaded:
            self.canvas.set_auto_edit_mode(False)
            self._status_bar.showMessage("No image loaded.")
        elif len(loaded) == 1:
            self._status_bar.showMessage("Image removed. Returned to single-image mode.")
        else:
            self._status_bar.showMessage("Image removed.")

    def _on_panel_transform_requested(self, slot_index: int) -> None:
        if slot_index not in self._loaded_slot_indices():
            return
        self._set_active_slot_from_interaction(slot_index)
        self._show_image_transform_dialog()

    def _on_panel_zoom_requested(self, slot_index: int, *, zoom_in: bool) -> None:
        """Zoom one image panel and make it the active image."""
        if slot_index not in self._loaded_slot_indices():
            return
        self._set_active_slot_from_interaction(slot_index)
        canvas = self._image_panels[slot_index].canvas
        if zoom_in:
            canvas.zoom_in()
        else:
            canvas.zoom_out()

    def _on_panel_fit_requested(self, slot_index: int) -> None:
        """Fit one image to its panel and make it the active image."""
        if slot_index not in self._loaded_slot_indices():
            return
        self._set_active_slot_from_interaction(slot_index)
        self._image_panels[slot_index].canvas.reset_zoom()

    def _on_panel_auto_straighten_requested(self, slot_index: int) -> None:
        if slot_index not in self._loaded_slot_indices():
            return
        self._set_active_slot_from_interaction(slot_index)
        self._on_auto_straighten_requested()

    def _on_panel_custom_rotate_requested(self, slot_index: int) -> None:
        if slot_index not in self._loaded_slot_indices():
            return
        self._set_active_slot_from_interaction(slot_index)
        self._on_custom_rotate_requested()

    def _on_panel_flip_requested(self, slot_index: int, *, vertical: bool) -> None:
        if slot_index not in self._loaded_slot_indices():
            return
        self._set_active_slot_from_interaction(slot_index)
        self._on_flip_image_requested(vertical=vertical)

    def _on_panel_undo_image_operation_requested(self, slot_index: int) -> None:
        if slot_index not in self._loaded_slot_indices():
            return
        self._set_active_slot_from_interaction(slot_index)
        self._on_undo_image_operation_requested()

    def _set_active_slot_from_interaction(self, slot_index: int) -> None:
        loaded = self._loaded_slot_indices()
        if slot_index not in loaded:
            return
        if len(loaded) > 1:
            for idx in loaded:
                self._set_panel_checkbox(idx, idx == slot_index, True)
        elif len(loaded) == 1:
            self._set_panel_checkbox(slot_index, True, False)
        self._set_active_slot(slot_index)
        self._set_workspace_focus_target("image")

    def _on_roi_changed_for_slot(self, slot_index: int, roi: QRectF) -> None:
        self._set_active_slot_from_interaction(slot_index)
        self._on_roi_changed(roi)

    def _on_auto_rois_changed_for_slot(self, slot_index: int, detections: list[dict]) -> None:
        self._set_active_slot_from_interaction(slot_index)
        self._on_auto_rois_changed(detections)

    def _reset_zoom_active(self) -> None:
        if self._layout_workspace_active() and self._workspace_focus_target == "figure":
            self._figure_mode_window.reset_zoom()
            return
        if self._embedded_column_table is not None and self._figure_workspace.isVisible():
            if self._workspace_focus_target == "table":
                self._embedded_column_table.fit_table_view()
                return
            if self._workspace_focus_target == "figure":
                self._embedded_column_table.fit_figure_preview()
                return
        loaded = self._loaded_slot_indices()
        if not loaded:
            return
        if self._active_slot_index is None:
            if len(loaded) == 1:
                self._set_active_slot(loaded[0])
            else:
                MessageBox.information(self, "Select Image", "Please select an image first.")
                return
        self.canvas.reset_zoom()

    def _zoom_in_active(self) -> None:
        if self._layout_workspace_active() and self._workspace_focus_target == "figure":
            self._figure_mode_window.zoom_in()
            return
        if self._embedded_column_table is not None and self._figure_workspace.isVisible():
            if self._workspace_focus_target == "table":
                self._embedded_column_table.zoom_table(True)
                return
            if self._workspace_focus_target == "figure":
                self._embedded_column_table.zoom_figure_preview(True)
                return
        loaded = self._loaded_slot_indices()
        if not loaded:
            return
        if self._active_slot_index is None:
            if len(loaded) == 1:
                self._set_active_slot(loaded[0])
            else:
                MessageBox.information(self, "Select Image", "Please select an image first.")
                return
        self.canvas.zoom_in()

    def _zoom_out_active(self) -> None:
        if self._layout_workspace_active() and self._workspace_focus_target == "figure":
            self._figure_mode_window.zoom_out()
            return
        if self._embedded_column_table is not None and self._figure_workspace.isVisible():
            if self._workspace_focus_target == "table":
                self._embedded_column_table.zoom_table(False)
                return
            if self._workspace_focus_target == "figure":
                self._embedded_column_table.zoom_figure_preview(False)
                return
        loaded = self._loaded_slot_indices()
        if not loaded:
            return
        if self._active_slot_index is None:
            if len(loaded) == 1:
                self._set_active_slot(loaded[0])
            else:
                MessageBox.information(self, "Select Image", "Please select an image first.")
                return
        self.canvas.zoom_out()

    def _active_image_transform_canvas(self) -> ImageCanvas | None:
        loaded = self._loaded_slot_indices()
        if not loaded:
            return None
        if self._active_slot_index is None:
            if len(loaded) == 1:
                self._set_active_slot(loaded[0])
            else:
                return None
        if self._active_slot_index is None:
            return None
        return self._image_panels[self._active_slot_index].canvas

    def _show_image_transform_dialog(self) -> None:
        canvas = self._active_image_transform_canvas()
        if canvas is None:
            loaded = self._loaded_slot_indices()
            if loaded:
                MessageBox.information(self, "Select Image", "Please select one image panel first.")
            else:
                MessageBox.information(self, "No Image", "Upload files first.")
            return

        if self._image_transform_dialog is None:
            self._image_transform_dialog = ImageTransformDialog(self)
            self._image_transform_dialog.set_language(self._language)
            self._image_transform_dialog.paramsChanged.connect(self._apply_image_transform_params)
            self._image_transform_dialog.autoScaleRequested.connect(self._auto_scale_image_transform)
            self._image_transform_dialog.resetRequested.connect(self._reset_image_transform)
            self._image_transform_dialog.applyToAllRequested.connect(self._apply_image_transform_to_all)
            self._image_transform_dialog.highlightSaturatedChanged.connect(self._set_highlight_saturated)

        self._sync_image_transform_dialog()
        self._image_transform_dialog.show()
        self._image_transform_dialog.raise_()
        self._image_transform_dialog.activateWindow()

    def _sync_image_transform_dialog(self) -> None:
        if self._image_transform_dialog is None:
            return
        canvas = self._active_image_transform_canvas() if self._loaded_slot_indices() else None
        has_source = canvas is not None and canvas.has_image_transform_source()
        self._image_transform_dialog.set_controls_enabled(has_source)
        if has_source and canvas is not None:
            self._image_transform_dialog.set_image_statistics(canvas.display_statistics())
            opened = canvas.default_image_transform_params()
            self._image_transform_dialog.set_reference_window(opened.low, opened.high)
            self._image_transform_dialog.set_highlight_saturated(canvas.highlight_saturated())
            self._image_transform_dialog.set_params(canvas.get_image_transform_params())
        else:
            self._image_transform_dialog.set_image_statistics(None)
            self._image_transform_dialog.set_reference_window(None)
            self._image_transform_dialog.set_params(ImageTransformParams())

    def _apply_image_transform_params(self, params: ImageTransformParams) -> None:
        canvas = self._active_image_transform_canvas()
        if canvas is None:
            return
        canvas.set_image_transform_params(params)
        self._status_bar.showMessage(
            f"Image Transform applied: Low {params.low}, High {params.high}, Gamma {params.gamma:.2f}.",
            3000,
        )

    def _auto_scale_image_transform(self) -> None:
        canvas = self._active_image_transform_canvas()
        if canvas is None:
            return
        params = canvas.auto_scale_image_transform()
        if self._image_transform_dialog is not None:
            self._image_transform_dialog.set_params(params)
        self._status_bar.showMessage(
            f"Auto Scale applied: Low {params.low}, High {params.high}, Gamma {params.gamma:.2f}.",
            3000,
        )

    def _apply_image_transform_to_all(self) -> None:
        """Copy the selected image's display settings to every open image."""
        canvas = self._active_image_transform_canvas()
        if canvas is None:
            return
        params = canvas.get_image_transform_params()
        count = 0
        for index in self._loaded_slot_indices():
            other = self._image_panels[index].canvas
            if other is canvas or not other.has_image_transform_source():
                continue
            other.set_image_transform_params(params)
            count += 1
        self._status_bar.showMessage(
            f"Image Transform copied to {count} other image(s).", 3000
        )

    def _set_highlight_saturated(self, enabled: bool) -> None:
        # A view option shared by every image panel, as in Image Lab.
        for panel in self._image_panels:
            panel.canvas.set_highlight_saturated(enabled)

    def _reset_image_transform(self) -> None:
        canvas = self._active_image_transform_canvas()
        if canvas is None:
            return
        params = canvas.reset_image_transform()
        if self._image_transform_dialog is not None:
            self._image_transform_dialog.set_params(params)
        self._status_bar.showMessage("Image Transform reset to the settings the image opened with.", 3000)

    def _normalize_auto_detections(self, detections: list[dict]) -> list[dict]:
        """Copy detections for Figure Layout review, with every band given a row."""
        normalized = self._clone_auto_detections(detections)
        for lane in normalized:
            counts: dict[int, int] = {}
            for band in lane["bands"]:
                row_index = int(band.get("row_index") or band.get("band_index") or 1)
                band["row_index"] = row_index
                counts[row_index] = counts.get(row_index, 0) + 1
                band["row_member_index"] = counts[row_index]
                band["global_band_index"] = row_index
                band["display_name"] = f"Row {row_index}"
        return normalized

    # ── Figure Layout ──────────────────────────────────────────────────────────

    def _ensure_figure_window(self):
        """The Figure Layout workspace, made the first time it is needed."""
        if self._figure_mode_window is None:
            from gui.figure_mode_window import FigureModeWindow

            self._clear_container_layout(self._layout_workspace_host)
            self._figure_mode_window = FigureModeWindow(
                self._layout_workspace_host,
                language=self._language,
            )
            self._figure_mode_window.set_active_image_provider(self._active_layout_source)
            self._figure_mode_window.set_auto_fit_detection_handler(
                self._run_layout_auto_fit_detection
            )
            self._figure_mode_window.set_auto_fit_overlay_handler(
                self._set_layout_auto_fit_overlay
            )
            self._figure_mode_window.set_same_size_crops_handler(self._set_same_size_crops)
            self._figure_mode_window.set_measured_rows_provider(self._measured_rows_for_figure)
            self._figure_mode_window.set_saved_densitometry_opener(self.open_saved_densitometry)
            self._figure_mode_window.set_saved_densitometries(self._saved_names())
            self._figure_mode_window.set_focus_request_handler(lambda: self._set_workspace_focus_target("figure"))
            self._layout_workspace_layout.addWidget(self._figure_mode_window, 1)
        return self._figure_mode_window

    def _open_layout_workspace(self) -> None:
        """Show Figure Layout beside the active image."""
        self._home_mode_active = False
        self._set_import_toolbar_visible(True)
        self._workspace_toolbar_action.setVisible(True)
        self._mode_container.setCurrentWidget(self._main_splitter)
        self._ensure_figure_window()
        # Always resynchronise on entry. This covers both a workspace created
        # after the language changed and an existing workspace shown again.
        self._figure_mode_window.set_language(self._language)
        self._remember_layout_sizes()
        self._show_figure_workspace("layout")
        self._apply_layout_sizes()
        self._set_workspace_focus_target("figure")
        self._sync_workspace_tabs()
        # The bands are boxed already: the figure is there on entry, to be edited.
        if self._figure_mode_window.build_from_measured_rows_once():
            # Once the panels have their sizes, so the figure fills its preview.
            QTimer.singleShot(0, self._figure_mode_window.fit_figure_to_view)
            self._status_bar.showMessage(tr(
                "The figure was built from the measured bands. After changes in "
                "Quantify & Plot, Use Measured Bands builds it again.",
                self._language,
            ), 9000)
        else:
            QTimer.singleShot(0, self._figure_mode_window.fit_figure_if_waiting)
            self._status_bar.showMessage(
                tr("Opened Figure Layout.", self._language),
                3000,
            )

    def _active_layout_source(self) -> dict[str, object]:
        if self._image_path is None:
            return {"error": "Upload or select a WB image first."}
        roi = self.canvas.get_roi()
        if roi is None:
            return {"error": "Draw a box on the blot image first."}
        return {
            "image_path": self._image_path,
            "roi": QRectF(roi),
            "lane_count": 1,
            "image_transform": image_transform_to_dict(self.canvas.get_image_transform_params()),
            "geometry_transform": geometry_transform_to_dict(
                self.canvas.get_geometry_transform()
            ),
            "auto_detections": self._clone_auto_detections(self._auto_detections),
            "image_size": self.canvas.image_scene_size(),
            "raw_image_size": self.canvas.raw_image_size(),
        }

    def _run_layout_auto_fit_detection(
        self,
        expected_lane_count: int | None,
        reuse_existing: bool,
    ) -> dict[str, object]:
        """Run/reuse guided detection without changing densitometry mode."""
        source = self._active_layout_source()
        if source.get("error"):
            return source

        if reuse_existing and self._auto_detections:
            source["reused"] = True
            return source

        search_roi = source["roi"]
        # The same native-depth lane-fitting detector as Quantify, so figure
        # crops get the same lane and band placement as the measured boxes.
        lane_fit = self._layout_auto_fit_detections(search_roi, expected_lane_count)
        if lane_fit is None:
            return {
                "error": tr(
                    "No bands were found inside the box. Draw the box closer round the row of bands, "
                    "or switch to Manual to use the box as drawn.",
                    self._language,
                )
            }
        detections, metadata = lane_fit

        self._auto_detections = self._normalize_auto_detections(detections)
        if self._active_slot_index is not None:
            self._slot_states[self._active_slot_index]["auto_detections"] = (
                self._clone_auto_detections(self._auto_detections)
            )
        self.canvas.set_auto_edit_mode(True)
        self.canvas.set_auto_detect_overlays(self._auto_detections, quiet_lanes=True)
        source["auto_detections"] = self._clone_auto_detections(self._auto_detections)
        source["metadata"] = metadata
        source["reused"] = False
        return source

    def _set_layout_auto_fit_overlay(self, crop: QRectF | None) -> None:
        """Show/clear Auto-Fit review overlays in the active source viewer."""
        if crop is None:
            self.canvas.clear_auto_overlays()
            self.canvas.set_auto_edit_mode(False)
            self._auto_detections = []
            if self._active_slot_index is not None:
                self._slot_states[self._active_slot_index]["auto_detections"] = []
            return
        self.canvas.set_final_crop_overlay(crop)

    def _layout_workspace_active(self) -> bool:
        return (
            not self._figure_workspace.isHidden()
            and self._figure_workspace_stack.currentWidget() is self._layout_workspace_host
            and self._figure_mode_window is not None
        )

    # ────────────────────────────────────────────────────────────────────────

    def _register_shortcuts(self) -> None:
        # macOS-first shortcuts (Command on macOS); keep Ctrl variants for compatibility.
        QShortcut(QKeySequence("Meta++"), self).activated.connect(self._zoom_in_active)
        QShortcut(QKeySequence("Meta+="), self).activated.connect(self._zoom_in_active)
        QShortcut(QKeySequence("Meta+-"), self).activated.connect(self._zoom_out_active)
        QShortcut(QKeySequence("Ctrl++"), self).activated.connect(self._zoom_in_active)
        QShortcut(QKeySequence("Ctrl+="), self).activated.connect(self._zoom_in_active)
        QShortcut(QKeySequence("Ctrl+-"), self).activated.connect(self._zoom_out_active)
        QShortcut(QKeySequence("Ctrl+0"), self).activated.connect(self._reset_zoom_active)
        # Enter / Return in an image confirms a rotation, or (in Figure
        # Layout) sends the drawn box to the selected blot frame.
        for panel in self._image_panels:
            for key in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                shortcut = QShortcut(QKeySequence(key), panel.canvas)
                shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
                shortcut.activated.connect(self._on_return_pressed_in_image)
                self._return_shortcuts.append(shortcut)

    def keyPressEvent(self, event) -> None:  # type: ignore[override]
        """Command+Z anywhere in the window undoes the last step.

        In Figure Layout that is the last change to the figure, in Quantify
        & Plot the last change to the band boxes.

        Key presses that the focused widget does not use travel up to the
        window, so this catches Undo pressed while, say, the source image has
        focus after drawing an ROI.  Text fields use the key themselves and
        the figure preview has its own handler, so neither reaches here.
        """
        figure = self._figure_mode_window
        if (
            figure is not None
            and self._layout_workspace_active()
            and event.matches(QKeySequence.StandardKey.Undo)
        ):
            figure._queue_canvas_undo()
            event.accept()
            return
        if self._quantify_on_screen() and event.matches(QKeySequence.StandardKey.Undo):
            self._quant_undo()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_return_pressed_in_image(self) -> None:
        if self.canvas.is_rotation_mode():
            self._on_rotate_requested()
            return
        if self._layout_workspace_active() and self._figure_mode_window is not None:
            if self._figure_mode_window.apply_roi_to_selected_slot():
                self._status_bar.showMessage(
                    tr("The box was applied to the selected blot frame.", self._language), 3000
                )

    def _connect_signals(self) -> None:
        self._act_open.triggered.connect(self._upload_files)
        self._act_open_experiment.triggered.connect(self._on_open_experiment)
        self._act_recent_experiments.triggered.connect(self._show_recent_experiments)
        self._act_save_experiment.triggered.connect(self._on_save_experiment)
        self._act_save_experiment_as.triggered.connect(self._on_save_experiment_as)
        self._tutorial_btn.clicked.connect(self._show_video_tutorial)
        self._language_combo.currentIndexChanged.connect(self._on_language_changed)

        for idx, panel in enumerate(self._image_panels):
            panel.canvas.image_preview_ready.connect(
                lambda path, i=idx: self._on_image_preview_ready_for_slot(i, path)
            )
            panel.canvas.image_load_finished.connect(
                lambda path, i=idx: self._on_image_load_finished_for_slot(i, path)
            )
            panel.canvas.image_load_failed.connect(
                lambda path, message, i=idx: self._on_image_load_failed_for_slot(i, path, message)
            )
            panel.canvas.roi_changed.connect(lambda roi, i=idx: self._on_roi_changed_for_slot(i, roi))
            panel.canvas.auto_rois_changed.connect(lambda detections, i=idx: self._on_auto_rois_changed_for_slot(i, detections))
            panel.canvas.panel_interacted.connect(lambda i=idx: self._set_active_slot_from_interaction(i))
            panel.select_checkbox.toggled.connect(lambda checked, i=idx: self._on_panel_checkbox_toggled(i, checked))
            panel.zoom_out_btn.clicked.connect(
                lambda _=False, i=idx: self._on_panel_zoom_requested(i, zoom_in=False)
            )
            panel.zoom_in_btn.clicked.connect(
                lambda _=False, i=idx: self._on_panel_zoom_requested(i, zoom_in=True)
            )
            panel.fit_btn.clicked.connect(
                lambda _=False, i=idx: self._on_panel_fit_requested(i)
            )
            panel.remove_btn.clicked.connect(lambda _, i=idx: self._on_panel_remove_requested(i))
            panel.transform_btn.clicked.connect(lambda _, i=idx: self._on_panel_transform_requested(i))
            panel.rotate_btn.clicked.connect(
                lambda _=False, i=idx: self._on_panel_auto_straighten_requested(i)
            )
            panel.auto_straighten_action.triggered.connect(
                lambda _=False, i=idx: self._on_panel_auto_straighten_requested(i)
            )
            panel.rotate_custom_action.triggered.connect(
                lambda _=False, i=idx: self._on_panel_custom_rotate_requested(i)
            )
            panel.flip_vertical_action.triggered.connect(
                lambda _=False, i=idx: self._on_panel_flip_requested(i, vertical=True)
            )
            panel.flip_horizontal_action.triggered.connect(
                lambda _=False, i=idx: self._on_panel_flip_requested(i, vertical=False)
            )
            panel.undo_image_operation_action.triggered.connect(
                lambda _=False, i=idx: self._on_panel_undo_image_operation_requested(i)
            )

        self._files_list.itemClicked.connect(self._on_uploaded_file_clicked)
        self._export_all_tiffs_btn.clicked.connect(self._export_all_tiffs)
        self._files_toggle_btn.clicked.connect(self._toggle_files_panel)
        if self._main_splitter is not None:
            self._main_splitter.splitterMoved.connect(self._on_main_splitter_moved)

        self.param_panel.params_changed.connect(self._on_params_changed)
        self.param_panel.auto_lane_detect_requested.connect(self._run_quant_auto_lane_detect)
        self.param_panel.clear_boxes_requested.connect(self._clear_quant_boxes)
        self.param_panel.undo_requested.connect(self._quant_undo)
        self.param_panel.background_strips_toggled.connect(self._show_background_strips)
        self.results_panel.roleChanged.connect(self._on_quant_role_changed)
        self.results_panel.nameChanged.connect(self._on_quant_row_name_changed)
        self.results_panel.referenceChanged.connect(self._on_quant_reference_changed)
        self.results_panel.rowDeleteRequested.connect(self._on_quant_row_delete_requested)

    # ── Boxes on the images ────────────────────────────────────────────────────

    def _on_roi_changed(self, roi: QRectF) -> None:
        """A box was drawn on the active image."""
        if self._layout_workspace_active():
            # Figure Layout: the box is the crop for the selected blot frame.
            self._auto_detections = []
            self.canvas.clear_auto_overlays()
            if self._same_size_crops:
                size = self.canvas.get_fixed_roi_viewport_size()
                if size is not None:
                    for panel in self._image_panels:
                        if panel.canvas is not self.canvas:
                            panel.canvas.set_fixed_roi_viewport_size(size, enabled=True)
            self._status_bar.showMessage(tr(
                "Box drawn ({width} × {height} px). Select a blot frame and press Return/Enter.",
                self._language, width=f"{roi.width():.0f}", height=f"{roi.height():.0f}",
            ))
            return
        if self._active_slot_index is not None:
            self._on_quant_region_drawn(self._active_slot_index, roi)

    def _on_auto_rois_changed(self, detections: list[dict]) -> None:
        """Band boxes were edited on the active image."""
        if not self._layout_workspace_active():
            if self._active_slot_index is not None:
                self._on_quant_boxes_edited(self._active_slot_index, detections)
            return
        # Figure Layout Auto-Fit review: keep the overlays in step with the edit.
        self._auto_detections = self._normalize_auto_detections(detections)
        self.canvas.set_auto_detect_overlays(self._auto_detections)
        total_bands = sum(len(lane["bands"]) for lane in self._auto_detections)
        self._status_bar.showMessage(tr(
            "{count} band box(es) on the image. Press Return/Enter to confirm the crop.",
            self._language, count=total_bands,
        ))

    def _on_params_changed(self) -> None:
        """The lane count changed."""
        if not self._layout_workspace_active():
            self._on_quant_lane_count_changed()

    def _set_same_size_crops(self, enabled: bool) -> None:
        """Figure Layout: every crop box keeps the size of the one drawn first."""
        self._same_size_crops = bool(enabled)
        if not enabled:
            for panel in self._image_panels:
                panel.canvas.cancel_fixed_roi_mode()
            return
        size = None
        if self.canvas.set_fixed_roi_mode(True):
            size = self.canvas.get_fixed_roi_viewport_size()
        for panel in self._image_panels:
            if panel.canvas is self.canvas:
                continue
            if size is not None:
                panel.canvas.set_fixed_roi_viewport_size(size, enabled=True)
            else:
                panel.canvas.set_fixed_roi_mode(True)
        self._status_bar.showMessage(tr(
            "Same-size crops on: draw one box, then click any blot to place a box of the same size.",
            self._language,
        ), 6000)

    def _measured_rows_for_figure(self) -> dict:
        """Target and loading rows, and the lane names, for Figure Layout."""
        rows: list[dict] = []
        path_to_slot = {
            state["path"]: index
            for index, state in enumerate(self._slot_states)
            if state.get("path")
        }
        pixels: dict[int, object] = {}
        for row in self._quant_session.rows():
            if row.role == "ignore":
                continue
            slot_index = path_to_slot.get(row.image_key)
            if slot_index is None:
                continue
            canvas = self._image_panels[slot_index].canvas
            boxes = [
                QRectF(m["box_x"], m["box_y"], m["box_width"], m["box_height"])
                for m in row.measurements
                if m.get("box_width")
            ]
            if not boxes:
                continue
            # Where a band goes on past the side of its box, the strip takes it in.
            sides = [
                tuple(m.get("Band wider") or (0, 0)) for m in row.measurements if m.get("box_width")
            ]
            if slot_index not in pixels:
                pixels[slot_index] = self._quant_pixels(slot_index)
            rows.append({
                "image_path": row.image_key,
                "image_name": row.image_name,
                "row_number": row.row_number,
                "role": row.role,
                "replicate": row.replicate,
                "name": row.name,
                "boxes": boxes,
                "band_sides": sides,
                "band_spans": self._band_spans(pixels[slot_index], boxes, slot_index),
                "image_size": canvas.image_scene_size(),
                "image_transform": image_transform_to_dict(canvas.get_image_transform_params()),
                "geometry_transform": geometry_transform_to_dict(canvas.get_geometry_transform()),
            })
        return {"rows": rows, "lane_names": self.lane_names()}

    def _band_spans(self, pixels, boxes: list[QRectF], slot_index: int) -> list[tuple[float, float]]:
        """Top and bottom of the band inside each box: what the figure crop is cut round."""
        from core.lane_auto_detect import band_spans_in_boxes

        own = [(box.top(), box.bottom()) for box in boxes]
        if pixels is None:
            return own
        try:
            return band_spans_in_boxes(
                pixels,
                [(box.x(), box.y(), box.width(), box.height()) for box in boxes],
                light_on_dark=bool(self._quant_state(slot_index)["light_on_dark"]),
            )
        except Exception:
            log.exception("Could not find the band extent inside the measured boxes")
            return own

    def lane_names(self) -> list[str]:
        """The lane names typed in the data table header (one list for chart and figure)."""
        table = self._embedded_column_table
        return list(table.group_names()) if table is not None else []

    # ── Drag & drop import ─────────────────────────────────────────────────────

    def _droppable_paths(self, event) -> list[str]:
        mime = event.mimeData()
        if mime is None or not mime.hasUrls():
            return []
        allowed = set(self._supported_upload_exts) | set(self._direct_tiff_exts)
        allowed.add(experiment_file.EXTENSION)
        return [
            url.toLocalFile()
            for url in mime.urls()
            if url.isLocalFile() and Path(url.toLocalFile()).suffix.lower() in allowed
        ]

    def dragEnterEvent(self, event) -> None:  # type: ignore[override]
        if self._droppable_paths(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dragMoveEvent(self, event) -> None:  # type: ignore[override]
        if self._droppable_paths(event):
            event.acceptProposedAction()
        else:
            event.ignore()

    def dropEvent(self, event) -> None:  # type: ignore[override]
        paths = self._droppable_paths(event)
        if not paths:
            event.ignore()
            return
        event.acceptProposedAction()
        experiments = [p for p in paths if Path(p).suffix.lower() == experiment_file.EXTENSION]
        if experiments:
            # An experiment replaces what is open; blots dropped with it are left out.
            self.open_experiment(experiments[0])
            return
        self._import_paths(paths)

    # ── Remembered layout ──────────────────────────────────────────────────────

    def _current_workspace_key(self) -> str | None:
        if self._home_mode_active or self._figure_workspace.isHidden():
            return None
        return "workspace_layout" if self._layout_workspace_active() else "workspace_quant"

    def _remember_layout_sizes(self) -> None:
        """Note where the dividers are before the workspace changes."""
        memory = self._layout_memory
        key = self._current_workspace_key()
        if key is not None:
            sizes = [int(v) for v in self._workspace_splitter.sizes()]
            if len(sizes) == 2 and all(v > 0 for v in sizes):
                memory[key] = sizes
        if key == "workspace_quant":
            for name, splitter in (
                ("center", self._center_splitter),
                ("figure", self._figure_right_splitter),
            ):
                sizes = [int(v) for v in splitter.sizes()]
                if len(sizes) == 2 and all(v > 0 for v in sizes):
                    memory[name] = sizes
        if not self._files_panel_collapsed:
            memory["files_width"] = [int(self._files_panel_last_width)]

    def _apply_layout_sizes(self) -> None:
        """Put the dividers back where the user last left them."""
        memory = self._layout_memory
        key = self._current_workspace_key()
        if key is None:
            return
        sizes = memory.get(key)
        total = max(sum(self._workspace_splitter.sizes()), 1)
        if sizes and len(sizes) == 2:
            scale = total / max(sum(sizes), 1)
            self._workspace_splitter.setSizes([max(1, int(v * scale)) for v in sizes])
        elif key == "workspace_layout":
            # The preview plus the fixed step panel need a little over half.
            left = max(360, int(total * 0.42))
            self._workspace_splitter.setSizes([left, max(360, total - left)])
        if key == "workspace_quant":
            for name, splitter in (
                ("center", self._center_splitter),
                ("figure", self._figure_right_splitter),
            ):
                sizes = memory.get(name)
                if sizes and len(sizes) == 2:
                    splitter.setSizes(sizes)

    def _load_layout_memory(self) -> dict[str, list[int]]:
        try:
            saved = self._persistence.read_config().get("ui", {}).get("splitters", {})
        except Exception:
            return {}
        if not isinstance(saved, dict):
            return {}
        return {
            str(name): [int(v) for v in sizes]
            for name, sizes in saved.items()
            if isinstance(sizes, list)
            and sizes
            and all(isinstance(v, int) and v > 0 for v in sizes)
        }

    def _save_layout_state(self) -> None:
        """Persist the divider positions for the next launch."""
        self._remember_layout_sizes()
        if not self._persist_layout_on_close or not self._layout_memory:
            return
        try:
            self._persistence.update_config(ui={"splitters": dict(self._layout_memory)})
        except Exception:
            log.exception("Could not save the panel layout")

    def closeEvent(self, event: QCloseEvent) -> None:  # type: ignore[override]
        if self._upload_thread is not None and self._upload_thread.isRunning():
            self._status_bar.showMessage("Upload is still finishing — close the app after it completes.")
            MessageBox.information(
                self,
                "Upload in Progress",
                "An upload is still being converted. Please wait for it to finish before closing the app.",
            )
            event.ignore()
            return
        if not self._confirm_discard_experiment():
            event.ignore()
            return
        self._experiment_timer.stop()
        self._pending_experiment = None
        for panel in self._image_panels:
            panel.canvas.cancel_image_load(wait=True)
        shutil.rmtree(self._conversion_cache_dir, ignore_errors=True)
        self._experiment_cleanup()
        self._save_layout_state()
        super().closeEvent(event)
