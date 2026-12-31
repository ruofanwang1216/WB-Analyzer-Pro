"""Shared pytest setup for the Qt test suite."""
from __future__ import annotations

import gc
import os
import sys
import tempfile
from unittest.mock import patch

import pytest

if sys.platform == "win32":
    # Without a screen Qt on Windows knows no fonts unless it is told where
    # they are: every letter then is a box one em wide, and no text fits.
    os.environ.setdefault(
        "QT_QPA_FONTDIR", os.path.join(os.environ.get("WINDIR", r"C:\Windows"), "Fonts")
    )

    # Windows does not delete a file that is still open, and a 16-bit TIFF
    # shown in a window is read straight from the file.  Tests keep their
    # windows alive, so their temporary folders may be left to the system.
    _temporary_directory_init = tempfile.TemporaryDirectory.__init__

    def _temporary_directory_that_may_stay(self, *args, **kwargs):
        kwargs.setdefault("ignore_cleanup_errors", True)
        _temporary_directory_init(self, *args, **kwargs)

    tempfile.TemporaryDirectory.__init__ = _temporary_directory_that_may_stay


def pytest_collection_modifyitems(config, items) -> None:
    """Run the theme tests first, while no window of another test is alive.

    A theme switch restyles every widget alive in the application, and tests
    keep their windows alive.  At their place in the alphabet the six theme
    tests restyled the windows of the eleven hundred tests before them: about
    five minutes of a run on Linux and on macOS, and on Windows six minutes
    and more for each test, which took the run past its time limit.  Alone
    they take a tenth of a second each.
    """
    def switches_the_theme(item) -> bool:
        return item.nodeid.split("::", 1)[0].endswith("test_theming.py")

    theme_tests = [item for item in items if switches_the_theme(item)]
    if theme_tests:
        items[:] = theme_tests + [item for item in items if not switches_the_theme(item)]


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
        from PySide6.QtWidgets import QApplication, QMessageBox

        from gui.localization import MessageBox, set_dialog_language
    except ImportError:
        return
    if QApplication.instance() is not None:
        stopped = False
        for widget in QApplication.topLevelWidgets():
            for panel in getattr(widget, "_image_panels", []):
                stopped = stopped or bool(getattr(panel.canvas, "_image_load_jobs", None))
                panel.canvas.cancel_image_load(wait=True)
        if stopped:
            # A load that was stopped may already have reported that its file
            # is gone.  That report is taken here, with its dialog answered,
            # and not in the middle of a later test, where the dialog waited
            # for a click for ever (the run hung on Linux and on macOS).
            with patch.object(
                MessageBox, "critical",
                staticmethod(lambda *_args, **_kwargs: QMessageBox.StandardButton.Ok),
            ):
                QApplication.processEvents()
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
        try:
            widget.close()
        except Exception:  # noqa: BLE001 - one window must not hide the test results
            pass
        widget.deleteLater()
    gc.collect()
    QCoreApplication.sendPostedEvents(None, QEvent.Type.DeferredDelete)
    app.processEvents()
