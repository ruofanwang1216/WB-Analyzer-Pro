"""Display-language helpers shared by every window.

``translate_widget_tree`` re-labels the fixed texts of an existing widget tree
in either direction.  ``MessageBox`` shows the standard message boxes in the
display language, so call sites keep writing plain English sentences.
"""
from __future__ import annotations

from PySide6.QtCore import QCoreApplication, QLibraryInfo, QTranslator
from PySide6.QtGui import QAction
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDoubleSpinBox, QGroupBox, QLabel, QListWidget, QMessageBox,
    QPushButton, QRadioButton, QSpinBox, QToolButton, QWidget,
)

from utils.i18n import LANG_EN, LANG_ZH_CN, tr_display, tr_rendered

_dialog_language = LANG_EN
_qt_translator: QTranslator | None = None


def translate_widget_tree(root: QWidget, language: str, *, combo_items: bool = True) -> None:
    """Translate the fixed texts of ``root`` and its children, in either direction.

    With ``combo_items=False`` a combo box entry is only translated when it
    carries its own data; entries whose visible text is the stored value keep it.
    """
    for widget in (root, *root.findChildren(QWidget)):
        if widget.windowTitle():
            widget.setWindowTitle(tr_display(widget.windowTitle(), language))
    for label in root.findChildren(QLabel):
        label.setText(tr_display(label.text(), language))
        label.setToolTip(tr_display(label.toolTip(), language))
    for button_type in (QPushButton, QToolButton, QRadioButton, QCheckBox):
        for button in root.findChildren(button_type):
            button.setText(tr_display(button.text(), language))
            button.setToolTip(tr_display(button.toolTip(), language))
    for group_box in root.findChildren(QGroupBox):
        group_box.setTitle(tr_display(group_box.title(), language))
    for combo in root.findChildren(QComboBox):
        for index in range(combo.count()):
            if combo_items or combo.itemData(index) is not None:
                combo.setItemText(index, tr_display(combo.itemText(index), language))
        combo.setToolTip(tr_display(combo.toolTip(), language))
    for list_widget in root.findChildren(QListWidget):
        for index in range(list_widget.count()):
            item = list_widget.item(index)
            item.setText(tr_display(item.text(), language))
    for spin_type in (QSpinBox, QDoubleSpinBox):
        for spin in root.findChildren(spin_type):
            spin.setPrefix(tr_display(spin.prefix(), language))
            spin.setSuffix(tr_display(spin.suffix(), language))
            spin.setToolTip(tr_display(spin.toolTip(), language))
    for action in root.findChildren(QAction):
        action.setText(tr_display(action.text(), language))
        action.setToolTip(tr_display(action.toolTip(), language))


def set_dialog_language(language: str) -> None:
    """Language of message boxes and of Qt's own buttons (OK, Cancel, Yes, No)."""
    global _dialog_language, _qt_translator
    _dialog_language = language
    app = QCoreApplication.instance()
    if app is None:
        return
    if _qt_translator is not None:
        app.removeTranslator(_qt_translator)
        _qt_translator = None
    if language == LANG_ZH_CN:
        translator = QTranslator(app)
        folder = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
        if translator.load("qtbase_zh_CN", folder):
            app.installTranslator(translator)
            _qt_translator = translator


def _shown(text: str) -> str:
    return tr_rendered(text, _dialog_language) if isinstance(text, str) else text


class MessageBox(QMessageBox):
    """QMessageBox whose ready-made boxes speak the display language.

    Title and text are written in English at the call site, also when they
    are built with values (f-strings); they are translated as they are shown.
    """

    @staticmethod
    def information(parent, title, text, *args, **kwargs):
        return QMessageBox.information(parent, _shown(title), _shown(text), *args, **kwargs)

    @staticmethod
    def warning(parent, title, text, *args, **kwargs):
        return QMessageBox.warning(parent, _shown(title), _shown(text), *args, **kwargs)

    @staticmethod
    def critical(parent, title, text, *args, **kwargs):
        return QMessageBox.critical(parent, _shown(title), _shown(text), *args, **kwargs)

    @staticmethod
    def question(parent, title, text, *args, **kwargs):
        return QMessageBox.question(parent, _shown(title), _shown(text), *args, **kwargs)
