"""The About window: which version runs, how to cite it, where newer versions are.

The citation is written in four places (the About window, CITATION.cff, the
README and CHANGELOG.md); they must say the same.  The DOI of a version is
issued only when that version is published: until then it is left out of all
four, and never stands in one of them alone.  The window also tells the user
that the app does not go online by itself, so the source is checked for that
too.
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QApplication, QLabel

from config.settings import (
    APP_LICENSE, APP_NAME, APP_URL, CITATION, CITED_DOI, CITED_VERSION, CITED_YEAR,
    RELEASES_URL, VERSION,
)
from core import provenance
from gui.about_dialog import AboutDialog, environment_text
from gui.main_window import MainWindow
from utils.i18n import LANG_EN, LANG_ZH_CN, tr

ROOT = Path(__file__).resolve().parent.parent


class AboutDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _texts(self, dialog: AboutDialog) -> list[str]:
        return [label.text() for label in dialog.findChildren(QLabel)]

    def test_shows_the_running_version_with_its_build(self) -> None:
        dialog = AboutDialog()
        self.assertEqual(
            dialog._version_lbl.text(), f"Version {provenance.version_text(VERSION)}"
        )
        self.assertEqual(dialog.windowTitle(), f"About {APP_NAME}")
        # The system and every library the measurement runs on, for a problem report.
        self.assertEqual(dialog._environment_lbl.text(), environment_text())
        for name, version in provenance.library_versions().items():
            if name != "python":
                self.assertIn(f"{name} {version}", dialog._environment_lbl.text())
        self.assertIn(provenance.system_text(), dialog._environment_lbl.text())

    def test_shows_the_citation_and_the_licence(self) -> None:
        dialog = AboutDialog()
        texts = self._texts(dialog)
        self.assertIn(CITATION, texts)
        self.assertIn(f"Released under the {APP_LICENSE}.", texts)

    def test_says_which_release_is_cited_only_when_the_build_is_another(self) -> None:
        dialog = AboutDialog()
        self.assertEqual(dialog._cited_version_lbl.isHidden(), CITED_VERSION == VERSION)
        with patch("gui.about_dialog.CITED_VERSION", VERSION):
            same = AboutDialog()
        self.assertTrue(same._cited_version_lbl.isHidden())
        with patch("gui.about_dialog.CITED_VERSION", "0.0.1"):
            other = AboutDialog()
        self.assertFalse(other._cited_version_lbl.isHidden())
        self.assertIn("v0.0.1", other._cited_version_lbl.text())
        self.assertIn(VERSION, other._cited_version_lbl.text())

    def test_says_where_the_doi_is_only_while_the_build_has_none(self) -> None:
        dialog = AboutDialog()
        self.assertEqual(dialog._doi_pending_lbl.isHidden(), bool(CITED_DOI))
        with patch("gui.about_dialog.CITED_DOI", "10.5281/zenodo.1"):
            with_doi = AboutDialog()
        self.assertTrue(with_doi._doi_pending_lbl.isHidden())
        with patch("gui.about_dialog.CITED_DOI", ""):
            without = AboutDialog()
            in_chinese = AboutDialog(language=LANG_ZH_CN)
        self.assertFalse(without._doi_pending_lbl.isHidden())
        self.assertEqual(
            without._doi_pending_lbl.text(),
            f"v{CITED_VERSION} had no DOI yet when this build was made. "
            "Its DOI is given on the Releases page.",
        )
        self.assertEqual(
            in_chinese._doi_pending_lbl.text(),
            f"制作这个版本时，v{CITED_VERSION} 还没有 DOI。它的 DOI 见发布页面。",
        )

    def test_citation_has_a_doi_link_only_when_the_doi_is_known(self) -> None:
        start = f"Wang, R. ({CITED_YEAR}). {APP_NAME} (v{CITED_VERSION}). Zenodo."
        if CITED_DOI:
            self.assertEqual(CITATION, f"{start} https://doi.org/{CITED_DOI}")
        else:
            self.assertEqual(CITATION, start)
            self.assertNotIn("doi", CITATION.lower())

    def test_copy_citation_puts_the_citation_on_the_clipboard(self) -> None:
        dialog = AboutDialog()
        QGuiApplication.clipboard().setText("something else")
        self.assertEqual(dialog._copied_lbl.text(), "")
        dialog._copy_btn.click()
        self.assertEqual(QGuiApplication.clipboard().text(), CITATION)
        self.assertEqual(dialog._copied_lbl.text(), "Citation copied.")

    def test_releases_page_opens_in_the_browser_only_on_a_click(self) -> None:
        with patch("gui.about_dialog.QDesktopServices.openUrl") as open_url:
            dialog = AboutDialog()
            open_url.assert_not_called()
            dialog._releases_btn.click()
        open_url.assert_called_once()
        self.assertEqual(open_url.call_args.args[0].toString(), RELEASES_URL)
        self.assertEqual(RELEASES_URL, APP_URL + "/releases")
        self.assertEqual(dialog._releases_btn.toolTip(), RELEASES_URL)

    def test_window_is_in_chinese_when_the_app_is(self) -> None:
        dialog = AboutDialog(language=LANG_ZH_CN)
        self.assertEqual(dialog.windowTitle(), f"关于 {APP_NAME}")
        self.assertEqual(dialog._copy_btn.text(), "复制引用信息")
        self.assertEqual(dialog._close_btn.text(), "关闭")
        # The citation itself is not translated: it is pasted into a paper.
        self.assertIn(CITATION, self._texts(dialog))

    def test_no_line_is_cut_off_in_either_language(self) -> None:
        for language in (LANG_EN, LANG_ZH_CN):
            # The window with every line it can have.
            with patch("gui.about_dialog.CITED_VERSION", "0.0.1"), patch(
                "gui.about_dialog.CITED_DOI", ""
            ):
                dialog = AboutDialog(language=language)
            dialog.show()
            self._app.processEvents()
            wrapped = [label for label in dialog.findChildren(QLabel) if label.wordWrap()]
            self.assertGreaterEqual(len(wrapped), 7)
            for label in wrapped:
                with self.subTest(language=language, text=label.text()[:30]):
                    self.assertGreaterEqual(label.height(), label.heightForWidth(label.width()))
                    self.assertLessEqual(
                        label.mapTo(dialog, label.rect().bottomLeft()).y(), dialog.height()
                    )
            # Buttons stay inside the window too.
            self.assertLessEqual(
                dialog._close_btn.mapTo(dialog, dialog._close_btn.rect().bottomRight()).x(),
                dialog.width(),
            )
            dialog.close()

    def test_close_button_closes_the_window(self) -> None:
        dialog = AboutDialog()
        dialog.show()
        dialog._close_btn.click()
        self.assertFalse(dialog.isVisible())


class AboutButtonTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _window(self) -> MainWindow:
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch("gui.main_window.AppPersistence.read_config", return_value={"ui": {}}),
        ):
            window = MainWindow()
        self.addCleanup(window.close)
        return window

    def test_top_bar_button_opens_the_about_window_in_the_app_language(self) -> None:
        window = self._window()
        self.assertEqual(
            window._about_btn.toolTip(), "About this app: version, how to cite, newer versions"
        )
        self.assertFalse(window._about_btn.icon().isNull())
        opened: list[AboutDialog] = []
        with patch.object(AboutDialog, "exec", lambda dialog: opened.append(dialog)):
            window._about_btn.click()
            window._set_language(LANG_ZH_CN, persist=False)
            window._about_btn.click()
        self.assertEqual(len(opened), 2)
        self.assertEqual(opened[0].windowTitle(), f"About {APP_NAME}")
        self.assertEqual(opened[1].windowTitle(), f"关于 {APP_NAME}")
        self.assertEqual(
            window._about_btn.toolTip(),
            tr("About this app: version, how to cite, newer versions", LANG_ZH_CN),
        )
        window._set_language(LANG_EN, persist=False)

    def test_button_sits_between_the_tutorial_and_the_language(self) -> None:
        window = self._window()
        window.resize(1440, 900)
        window.show()
        self._app.processEvents()
        tutorial = window._tutorial_btn.mapTo(window, window._tutorial_btn.rect().topLeft()).x()
        about = window._about_btn.mapTo(window, window._about_btn.rect().topLeft()).x()
        language = window._language_combo.mapTo(
            window, window._language_combo.rect().topLeft()
        ).x()
        self.assertLess(tutorial, about)
        self.assertLess(about, language)


class CitationInOnePieceTests(unittest.TestCase):
    """The About window, CITATION.cff, the README and the changelog name the same release."""

    # The DOI of each archived version.  Numbers differ between versions, so a
    # version is never cited with the DOI of another one.
    ARCHIVED = {"1.0.0": "10.5281/zenodo.24988538"}

    def test_citation_file_names_the_same_release(self) -> None:
        cff = (ROOT / "CITATION.cff").read_text(encoding="utf-8")
        self.assertIn(f"\nversion: {CITED_VERSION}\n", cff)
        self.assertIn(f'repository-code: "{APP_URL}"', cff)
        self.assertIn(f'title: "{APP_NAME}"', cff)
        # A DOI that is not known yet is left out, not filled with another one.
        dois = re.findall(r"^doi:\s*(\S*)\s*$", cff, re.MULTILINE)
        self.assertEqual(dois, [CITED_DOI] if CITED_DOI else [])
        # The day of the release: there once the DOI is, and in the year the
        # citation gives.
        days = [
            day.strip("'\"")
            for day in re.findall(r"^date-released:\s*(.*?)\s*$", cff, re.MULTILINE)
        ]
        self.assertLessEqual(len(days), 1)
        if CITED_DOI:
            self.assertEqual(len(days), 1)
        for day in days:
            self.assertRegex(day, r"^\d{4}-\d{2}-\d{2}$")
            self.assertEqual(day[:4], CITED_YEAR)

    def test_readme_gives_the_same_citation(self) -> None:
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        section = readme.split("## How to cite", 1)[1].split("\n## ", 1)[0]
        quoted = " ".join(
            line.lstrip("> ").strip() for line in section.splitlines() if line.startswith(">")
        )
        self.assertEqual(quoted, CITATION)
        # It says that the DOI is still to come exactly as long as that is so.
        self.assertEqual(
            f"The DOI of version {CITED_VERSION} is not known yet" in section, not CITED_DOI
        )
        # The badge at the top is the DOI of the cited version, or is not there.
        badges = re.findall(r"zenodo\.org/badge/DOI/([^)\s]+?)\.svg", readme)
        self.assertEqual(badges, [CITED_DOI] if CITED_DOI else [])

    def test_a_version_is_never_cited_with_the_doi_of_another(self) -> None:
        if CITED_DOI:
            self.assertRegex(CITED_DOI, r"^10\.5281/zenodo\.\d+$")
        for version, doi in self.ARCHIVED.items():
            if version == CITED_VERSION:
                self.assertEqual(CITED_DOI, doi)
            else:
                self.assertNotEqual(CITED_DOI, doi)

    def test_changelog_names_the_running_version_first_and_the_same_doi(self) -> None:
        log = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
        versions = re.findall(r"^## (\d+\.\d+\.\d+)\b", log, re.MULTILINE)
        self.assertEqual(versions[0], VERSION)
        numbers = [tuple(int(part) for part in version.split(".")) for version in versions]
        self.assertEqual(numbers, sorted(numbers, reverse=True))
        section = log.split(f"\n## {CITED_VERSION}", 1)[1].split("\n## ", 1)[0]
        if CITED_DOI:
            self.assertIn(f"https://doi.org/{CITED_DOI}", section)
            self.assertNotIn("not known yet", section)
            self.assertNotIn("not released yet", section.splitlines()[0])
        else:
            self.assertIn("DOI: not known yet", section)
        for version, doi in self.ARCHIVED.items():
            archived = log.split(f"\n## {version}", 1)[1].split("\n## ", 1)[0]
            self.assertIn(f"https://doi.org/{doi}", archived)

    def test_licence_named_is_the_licence_shipped(self) -> None:
        self.assertTrue((ROOT / "LICENSE").read_text(encoding="utf-8").startswith(APP_LICENSE))


class StaysOfflineTests(unittest.TestCase):
    """The About window says the app does not go online by itself."""

    NETWORK = re.compile(
        r"^\s*(?:import|from)\s+(?:urllib\.request|requests|http\.client|httpx|socket|ftplib"
        r"|smtplib|webbrowser|PySide6\.QtNetwork)\b"
        r"|QNetworkAccessManager",
        re.MULTILINE,
    )

    def test_no_module_of_the_app_reaches_for_the_network(self) -> None:
        sources = [ROOT / "main.py", ROOT / "batch.py"]
        for folder in ("gui", "core", "utils", "config", "vendor"):
            sources.extend(sorted((ROOT / folder).rglob("*.py")))
        found = [
            path.relative_to(ROOT).as_posix()
            for path in sources
            if self.NETWORK.search(path.read_text(encoding="utf-8"))
        ]
        self.assertEqual(found, [])

    def test_a_browser_is_opened_from_one_place_only(self) -> None:
        # Opening a web address is the user's click in the About window; the
        # export opens its own folder on this computer.
        users = sorted(
            path.relative_to(ROOT).as_posix()
            for path in (ROOT / "gui").glob("*.py")
            if "QDesktopServices.openUrl" in path.read_text(encoding="utf-8")
        )
        self.assertEqual(users, ["gui/about_dialog.py", "gui/main_window_export.py"])


if __name__ == "__main__":
    unittest.main()
