"""Status bar that shows its messages in the display language.

Status messages are written in English all over the window code.  Rather than
touching every call site, the bar translates each message as it is shown:
fixed sentences through the shared catalog, and sentences with numbers or
file names through the catalog keys that carry placeholders.
"""
from __future__ import annotations

from typing import Callable

from PySide6.QtWidgets import QStatusBar

from utils.i18n import tr_rendered


def localize_status_message(text: str, language: str) -> str:
    """Translate one status message; unknown text is returned unchanged."""
    return tr_rendered(text, language)


class LocalizedStatusBar(QStatusBar):
    """QStatusBar whose messages follow the window's display language."""

    def __init__(self, language_provider: Callable[[], str], parent=None) -> None:
        super().__init__(parent)
        self._language_provider = language_provider

    def showMessage(self, text: str, timeout: int = 0) -> None:  # type: ignore[override]
        try:
            language = self._language_provider()
        except Exception:
            language = ""
        super().showMessage(localize_status_message(text, language), timeout)
