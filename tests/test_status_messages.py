"""Status bar messages follow the display language."""
from __future__ import annotations

import unittest

from PySide6.QtWidgets import QApplication

from gui.status_messages import LocalizedStatusBar, localize_status_message
from utils.i18n import LANG_EN, LANG_ZH_CN


class StatusMessageTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def test_english_and_unknown_text_pass_through(self) -> None:
        text = "Loaded: blot.tif"
        self.assertEqual(localize_status_message(text, LANG_EN), text)
        self.assertEqual(
            localize_status_message("Something new.", LANG_ZH_CN), "Something new."
        )
        self.assertEqual(localize_status_message("已载入。", LANG_ZH_CN), "已载入。")

    def test_fixed_sentences_use_the_catalog(self) -> None:
        self.assertEqual(
            localize_status_message("Auto-straighten: the bands are already level.", LANG_ZH_CN),
            "自动调正：条带已经是水平的。",
        )

    def test_sentences_with_values_keep_their_values(self) -> None:
        self.assertEqual(
            localize_status_message("Loaded: 04_MEK (v2).tif", LANG_ZH_CN),
            "已载入 04_MEK (v2).tif",
        )
        self.assertEqual(
            localize_status_message(
                "Auto-straightened by 1.2°. Use Rotate → Undo to revert.", LANG_ZH_CN,
            ),
            "已自动调正 1.2°。如需还原，请用“旋转 → 撤销”。",
        )
        self.assertEqual(
            localize_status_message(
                "Upload complete — opened 2 new image(s); 3 selected TIFF(s) are ready.",
                LANG_ZH_CN,
            ),
            "导入完成：新打开 2 张图像，共 3 张可用。",
        )

    def test_status_bar_translates_as_it_shows(self) -> None:
        language = [LANG_ZH_CN]
        bar = LocalizedStatusBar(lambda: language[0])
        bar.showMessage("Image removed.")
        self.assertEqual(bar.currentMessage(), "已移除图像。")
        language[0] = LANG_EN
        bar.showMessage("Image removed.", 3000)
        self.assertEqual(bar.currentMessage(), "Image removed.")


if __name__ == "__main__":
    unittest.main()
