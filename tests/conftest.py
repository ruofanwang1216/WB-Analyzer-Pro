"""Shared pytest setup for the Qt test suite."""
from __future__ import annotations

import gc

import pytest


@pytest.fixture(autouse=True)
def _settle_app_after_each_test():
    """Leave nothing behind that a later test's event loop would trip over.

    Tests keep their windows alive.  An image still loading when its test
    ends (and its temporary file is removed) would report a load error, as a
    modal dialog, in the middle of a later test.  The dialog language is
    app-wide and must not leak either.
    """
    yield
    # Windows and canvases a test let go of are destroyed here, in the main
    # thread and before Qt is asked for its windows.  Left to the collector's
    # own timing they were destroyed in the middle of that question and the
    # whole run crashed (Python 3.11, on all three systems).
    gc.collect()
    try:
        from PySide6.QtWidgets import QApplication

        from gui.localization import set_dialog_language
    except ImportError:
        return
    if QApplication.instance() is not None:
        for widget in QApplication.topLevelWidgets():
            for panel in getattr(widget, "_image_panels", []):
                panel.canvas.cancel_image_load(wait=True)
    set_dialog_language("en")


@pytest.fixture(autouse=True, scope="session")
def _no_question_on_closing_windows():
    """Closing a window with measured bands asks whether to save; tests close many."""
    try:
        from gui.main_window import MainWindow
    except ImportError:
        yield
        return
    # Not put back: the windows still open are closed after the last test.
    MainWindow.ask_before_discarding = False
    yield


def pytest_sessionfinish(session, exitstatus) -> None:
    """Tear Qt down in a defined order before the interpreter exits.

    Tests leave top-level windows alive. Letting Python's shutdown destroy
    them in arbitrary order after the QApplication intermittently crashed or
    hung the process once every test had already passed.
    """
    try:
        from PySide6.QtCore import QCoreApplication, QEvent
        from PySide6.QtWidgets import QApplication
    except ImportError:
        return
    app = QApplication.instance()
    if app is None:
        return
    for widget in QApplication.topLevelWidgets():
        widget.close()
        widget.deleteLater()
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
