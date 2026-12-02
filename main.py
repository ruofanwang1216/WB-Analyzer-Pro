from __future__ import annotations
import sys

from PySide6.QtWidgets import QApplication
from PySide6.QtCore import Qt

from config.paths import migrate_legacy_data
from config.settings import APP_NAME, VERSION
from gui import theming
from gui.theme import APP_STYLESHEET
from utils.logger import get_logger

log = get_logger(__name__)


def main() -> None:
    # Must run before anything reads settings, templates or Blot Files.
    for note in migrate_legacy_data():
        log.info("%s", note)

    if "--batch" in sys.argv[1:]:
        # Experiments and blots are run without the window (see batch.py).
        import batch

        sys.exit(batch.run([argument for argument in sys.argv[1:] if argument != "--batch"]))

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    app.setOrganizationName("WB-Lab")

    # Stylesheets are routed through the theme so dark / light can be switched.
    theming.install(APP_STYLESHEET)

    # Import here so Qt app exists before any widget is constructed
    from gui.main_window import MainWindow

    log.info("Starting %s v%s", APP_NAME, VERSION)
    window = MainWindow()
    # Remember dragged panel dividers between launches (off in tests).
    window._persist_layout_on_close = True
    window.show()
    # An experiment file given on the command line (or opened with the app).
    for argument in app.arguments()[1:]:
        if argument.lower().endswith(".wbexp"):
            window.open_experiment(argument)
            break

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
