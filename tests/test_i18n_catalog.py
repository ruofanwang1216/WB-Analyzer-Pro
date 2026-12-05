"""The translation catalog covers the interface, and holds nothing unused.

The source is read, not run: every sentence shown in a message box, in the
status bar or passed to ``tr`` must have a Chinese entry, and every entry
must still be used somewhere.
"""
from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

from utils.i18n import LANG_ZH_CN, _ZH_CN, tr, tr_display, tr_rendered

ROOT = Path(__file__).resolve().parent.parent
GUI_FILES = sorted((ROOT / "gui").glob("*.py")) + [ROOT / "main.py"]
SOURCE_FILES = GUI_FILES + sorted((ROOT / "core").glob("*.py"))

BOX_FUNCTIONS = {"information", "warning", "critical", "question"}
TRANSLATORS = {"tr", "tr_display"}
# Texts that are values, units or names rather than sentences.
NOT_TRANSLATED = {
    "English", "中文", "PDF", "TIFF", "PPTX", " px", "px", "pt", "Arial",
    "default", "custom", "left", "center", "right", "solid", "dashed", "dotted",
    "auto", "top", "bottom",
}
WIDGET_CLASSES = {
    "QPushButton", "QLabel", "QCheckBox", "QRadioButton", "QGroupBox", "QToolButton",
    "QAction", "QMenu", "_CollapseGroup",
}
WIDGET_SETTERS = {
    "setText", "setToolTip", "setTitle", "setWindowTitle", "setPlaceholderText", "addItem",
    "addItems", "setSuffix", "setPrefix", "setHorizontalHeaderLabels", "addAction", "addTab",
    "setInformativeText", "addButton",
}
_SENTINEL = "⁣{}⁣"


def _templates(node: ast.AST):
    """The catalog keys a string expression can produce.

    A constant is its own key; an f-string becomes a template with one
    placeholder per value; ``a if c else b`` yields both.
    """
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        yield node.value, False
    elif isinstance(node, ast.JoinedStr):
        parts, count = [], 0
        for value in node.values:
            if isinstance(value, ast.Constant):
                parts.append(value.value)
            else:
                parts.append(_SENTINEL.format(count))
                count += 1
        yield "".join(parts), True
    elif isinstance(node, ast.IfExp):
        yield from _templates(node.body)
        yield from _templates(node.orelse)
    elif isinstance(node, (ast.List, ast.Tuple)):
        for element in node.elts:
            yield from _templates(element)


def _is_translated_call(node: ast.AST) -> bool:
    return (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in TRANSLATORS
    )


def _scan() -> dict[str, list[tuple[str, bool, str]]]:
    """Strings of the interface by kind: (text, is a rendered f-string, where)."""
    found: dict[str, list[tuple[str, bool, str]]] = {
        "tr": [], "box": [], "status": [], "widget": [], "raw_box": [],
    }
    for path in GUI_FILES:
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            function = node.func
            name = function.id if isinstance(function, ast.Name) else getattr(function, "attr", "")
            owner = (
                function.value.id
                if isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name)
                else ""
            )
            where = f"{path.name}:{node.lineno}"
            if name in TRANSLATORS and isinstance(function, ast.Name) and node.args:
                found["tr"] += [(t, r, where) for t, r in _templates(node.args[0])]
            elif owner == "QMessageBox" and name in BOX_FUNCTIONS and path.name != "localization.py":
                found["raw_box"].append(("", False, where))
            elif owner == "MessageBox" and name in BOX_FUNCTIONS:
                for argument in node.args[1:3]:
                    if not _is_translated_call(argument):
                        found["box"] += [(t, r, where) for t, r in _templates(argument)]
            elif name == "showMessage" and node.args:
                if not _is_translated_call(node.args[0]):
                    found["status"] += [(t, r, where) for t, r in _templates(node.args[0])]
            elif name in WIDGET_CLASSES or name in WIDGET_SETTERS:
                for argument in node.args:
                    if not _is_translated_call(argument):
                        found["widget"] += [(t, r, where) for t, r in _templates(argument)]
    return found


def _needs_translation(text: str) -> bool:
    return bool(re.search(r"[A-Za-z]{2}", text)) and text.strip() not in NOT_TRANSLATED


def _is_translatable(text: str, rendered: bool) -> bool:
    if text in _ZH_CN:
        return True
    return rendered and tr_rendered(text, LANG_ZH_CN) != text


class CatalogCoverageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.found = _scan()

    def _missing(self, kind: str) -> list[str]:
        return sorted({
            f"{where}: {text!r}"
            for text, rendered, where in self.found[kind]
            if _needs_translation(text) and not _is_translatable(text, rendered)
        })

    def test_message_boxes_go_through_the_translating_box(self) -> None:
        self.assertEqual([where for _t, _r, where in self.found["raw_box"]], [])

    def test_every_message_box_sentence_has_a_translation(self) -> None:
        self.assertEqual(self._missing("box"), [])

    def test_every_status_message_has_a_translation(self) -> None:
        self.assertEqual(self._missing("status"), [])

    def test_every_tr_key_is_in_the_catalog(self) -> None:
        missing = sorted({
            f"{where}: {text!r}"
            for text, rendered, where in self.found["tr"]
            if not rendered and _needs_translation(text) and text not in _ZH_CN
        })
        self.assertEqual(missing, [])

    def test_every_widget_text_has_a_translation(self) -> None:
        missing = sorted({
            f"{where}: {text!r}"
            for text, rendered, where in self.found["widget"]
            # "&&" is how a button text spells a plain "&".
            if not rendered and _needs_translation(text) and text.replace("&&", "&") not in _ZH_CN
        })
        self.assertEqual(missing, [])

    def test_catalog_holds_no_unused_entry(self) -> None:
        constants: set[str] = set()
        for path in SOURCE_FILES:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.Constant) and isinstance(node.value, str):
                    constants.add(node.value)
        rendered = []
        for path in GUI_FILES:
            for node in ast.walk(ast.parse(path.read_text(encoding="utf-8"))):
                if isinstance(node, ast.JoinedStr):
                    rendered += [text for text, _is_rendered in _templates(node)]
        unused = []
        for key in _ZH_CN:
            if key in constants or key in _QT_BUTTONS:
                continue
            if "{" in key and any(_matches(key, text) for text in rendered):
                continue
            unused.append(key)
        self.assertEqual(unused, [])

    def test_translations_keep_the_placeholders_of_their_key(self) -> None:
        names = re.compile(r"\{(\w+)\}")
        wrong = [
            key for key, value in _ZH_CN.items()
            if set(names.findall(key)) != set(names.findall(value))
        ]
        self.assertEqual(wrong, [])


# Used when Qt's own translation file is not available.
_QT_BUTTONS = {"OK", "Cancel", "Yes", "No", "Save", "Discard", "Close", "Apply", "Reset", "Open"}


def _matches(key: str, rendered: str) -> bool:
    """True when the f-string template ``rendered`` is an instance of the catalog key."""
    pattern = re.escape(re.sub(r"\{\w+\}", "⁣", key)).replace("⁣", ".+?")
    return re.fullmatch(pattern, rendered, re.DOTALL) is not None


class RenderedTextTests(unittest.TestCase):
    def test_sentence_with_values_is_translated_with_its_values(self) -> None:
        self.assertEqual(tr_rendered("Loaded: 04 MEK (v2).tif", LANG_ZH_CN), "已载入 04 MEK (v2).tif")
        self.assertEqual(
            tr_rendered("Failed to flip image:\nboom\nsecond line", LANG_ZH_CN),
            "翻转图像失败：\nboom\nsecond line",
        )

    def test_unknown_text_english_and_chinese_pass_through(self) -> None:
        self.assertEqual(tr_rendered("Something new.", LANG_ZH_CN), "Something new.")
        self.assertEqual(tr_rendered("Ctrl: 10", LANG_ZH_CN), "Ctrl: 10")
        self.assertEqual(tr_rendered("已载入。", LANG_ZH_CN), "已载入。")
        self.assertEqual(tr_rendered("Loaded: blot.tif"), "Loaded: blot.tif")

    def test_tr_and_tr_display_translate_both_ways(self) -> None:
        self.assertEqual(tr("Band rows", LANG_ZH_CN), "条带行")
        self.assertEqual(tr("Row {row}", LANG_ZH_CN, row=2), "第 2 行")
        self.assertEqual(tr_display("条带行"), "Band rows")
        self.assertEqual(tr_display("Band rows", LANG_ZH_CN), "条带行")


class MessageBoxTests(unittest.TestCase):
    def tearDown(self) -> None:
        from gui.localization import set_dialog_language

        set_dialog_language("en")

    def test_message_box_is_shown_in_the_display_language(self) -> None:
        from unittest.mock import patch

        from gui.localization import MessageBox, set_dialog_language

        with patch("gui.localization.QMessageBox.critical") as critical:
            MessageBox.critical(None, "Rotation Error", "Failed to rotate image:\nboom")
            set_dialog_language(LANG_ZH_CN)
            MessageBox.critical(None, "Rotation Error", "Failed to rotate image:\nboom")

        self.assertEqual(
            [call.args[1:] for call in critical.call_args_list],
            [
                ("Rotation Error", "Failed to rotate image:\nboom"),
                ("旋转出错", "旋转图像失败：\nboom"),
            ],
        )


if __name__ == "__main__":
    unittest.main()
