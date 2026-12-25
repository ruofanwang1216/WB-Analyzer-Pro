"""About: which version is running, how to cite the app, where newer versions are."""
from __future__ import annotations

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication
from PySide6.QtWidgets import (
    QDialog, QFrame, QHBoxLayout, QLabel, QLayout, QPushButton, QVBoxLayout,
)

from config.settings import (
    APP_LICENSE, APP_NAME, CITATION, CITED_DOI, CITED_VERSION, COLOR_BORDER,
    COLOR_TEXT_MUTED, RELEASES_URL, VERSION,
)
from core import provenance
from utils.i18n import LANG_EN, tr

# Shown as they are named on their own pages; "python" is the interpreter.
_LIBRARY_NAMES = {"python": "Python"}
# Written in the source palette; gui.theming gives each theme its own colours.
_SMALL = f"font-size: 11px; color: {COLOR_TEXT_MUTED};"
# The window has one width.  Every wrapped line is given the width between
# the margins, so its height is that of its text at this width on any system
# and the window is as tall as its lines: no line is ever cut off.
_WIDTH = 460
_MARGIN = 22


def environment_text() -> str:
    """The system and libraries this build runs on, for a problem report."""
    libraries = " · ".join(
        f"{_LIBRARY_NAMES.get(name, name)} {version}"
        for name, version in provenance.library_versions().items()
    )
    return f"{provenance.system_text()} · {libraries}"


class AboutDialog(QDialog):
    """The running version and build, the citation, and the way to newer versions.

    The app never goes online by itself: the Releases page is opened in the
    user's browser, and only on a click.
    """

    def __init__(self, parent=None, language: str = LANG_EN) -> None:
        super().__init__(parent)
        self._language = language
        self.setObjectName("about_dialog")
        self.setWindowTitle(tr("About {name}", language, name=APP_NAME))

        root = QVBoxLayout(self)
        root.setContentsMargins(_MARGIN, 20, _MARGIN, 16)
        root.setSpacing(6)
        root.setSizeConstraint(QLayout.SizeConstraint.SetFixedSize)

        self._name_lbl = QLabel(APP_NAME)
        self._name_lbl.setObjectName("about_name")
        self._name_lbl.setStyleSheet("font-size: 19px; font-weight: 600;")
        root.addWidget(self._name_lbl)

        self._purpose_lbl = QLabel(
            tr("Western blot quantification and figure layout", language)
        )
        self._purpose_lbl.setObjectName("about_purpose")
        self._purpose_lbl.setStyleSheet(f"color: {COLOR_TEXT_MUTED};")
        root.addWidget(self._purpose_lbl)
        root.addSpacing(6)

        self._version_lbl = self._text(
            tr("Version {version}", language, version=provenance.version_text(VERSION))
        )
        self._version_lbl.setObjectName("about_version")
        self._version_lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
        root.addWidget(self._version_lbl)

        self._environment_lbl = self._text(environment_text())
        self._environment_lbl.setObjectName("about_environment")
        self._environment_lbl.setStyleSheet(_SMALL)
        root.addWidget(self._environment_lbl)

        root.addSpacing(6)
        root.addWidget(self._rule())
        root.addSpacing(6)

        self._cite_title_lbl = QLabel(tr("How to cite", language))
        self._cite_title_lbl.setStyleSheet("font-size: 13px; font-weight: 600;")
        root.addWidget(self._cite_title_lbl)

        self._citation_lbl = self._text(CITATION)
        self._citation_lbl.setObjectName("about_citation")
        root.addWidget(self._citation_lbl)

        self._cited_version_lbl = self._text(tr(
            "The citation names the archived release, v{cited}. This build is "
            "{running}: give that version in your methods.",
            language, cited=CITED_VERSION, running=VERSION,
        ))
        self._cited_version_lbl.setObjectName("about_cited_version")
        self._cited_version_lbl.setStyleSheet(_SMALL)
        # A released build is the archived release: there is nothing to add.
        self._cited_version_lbl.setVisible(CITED_VERSION != VERSION)
        root.addWidget(self._cited_version_lbl)

        # Zenodo issues the DOI of a version when that version is published,
        # so a build can be older than its DOI: it then says where to find it.
        self._doi_pending_lbl = self._text(tr(
            "v{cited} had no DOI yet when this build was made. Its DOI is "
            "given on the Releases page.",
            language, cited=CITED_VERSION,
        ))
        self._doi_pending_lbl.setObjectName("about_doi_pending")
        self._doi_pending_lbl.setStyleSheet(_SMALL)
        self._doi_pending_lbl.setVisible(not CITED_DOI)
        root.addWidget(self._doi_pending_lbl)

        root.addSpacing(6)
        root.addWidget(self._rule())
        root.addSpacing(6)

        self._license_lbl = self._text(
            tr("Released under the {license}.", language, license=APP_LICENSE)
        )
        root.addWidget(self._license_lbl)

        self._releases_lbl = self._text(tr(
            "Newer versions are listed on the Releases page. The app does not go "
            "online by itself; the button opens the page in your browser.",
            language,
        ))
        self._releases_lbl.setStyleSheet(_SMALL)
        root.addWidget(self._releases_lbl)
        root.addSpacing(10)

        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        self._copy_btn = QPushButton(tr("Copy Citation", language))
        self._copy_btn.clicked.connect(self._copy_citation)
        buttons.addWidget(self._copy_btn)
        self._releases_btn = QPushButton(tr("Releases Page", language))
        self._releases_btn.setToolTip(RELEASES_URL)
        self._releases_btn.clicked.connect(self._open_releases)
        buttons.addWidget(self._releases_btn)
        self._copied_lbl = QLabel("")
        self._copied_lbl.setObjectName("about_copied")
        self._copied_lbl.setStyleSheet(_SMALL)
        buttons.addWidget(self._copied_lbl)
        buttons.addStretch(1)
        self._close_btn = QPushButton(tr("Close", language))
        self._close_btn.setDefault(True)
        self._close_btn.clicked.connect(self.accept)
        buttons.addWidget(self._close_btn)
        root.addLayout(buttons)

    @staticmethod
    def _text(text: str) -> QLabel:
        """A wrapped line the user can select and copy."""
        label = QLabel(text)
        label.setWordWrap(True)
        label.setFixedWidth(_WIDTH - 2 * _MARGIN)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        return label

    @staticmethod
    def _rule() -> QFrame:
        rule = QFrame()
        rule.setObjectName("about_rule")
        rule.setFixedHeight(1)
        rule.setStyleSheet(f"background-color: {COLOR_BORDER}; border: none;")
        return rule

    def _copy_citation(self) -> None:
        QGuiApplication.clipboard().setText(CITATION)
        self._copied_lbl.setText(tr("Citation copied.", self._language))

    def _open_releases(self) -> None:
        QDesktopServices.openUrl(QUrl(RELEASES_URL))
