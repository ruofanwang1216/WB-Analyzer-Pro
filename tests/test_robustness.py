"""Regression tests for crash-safety and error-path fixes."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QEventLoop, QTimer
from PySide6.QtGui import QImage
from PySide6.QtWidgets import QApplication

from core.export_engine import _qimage_to_png_bytes
from gui.main_window import MainWindow
from utils.persistence import AppPersistence


class PersistenceFallbackTests(unittest.TestCase):
    def test_unwritable_project_dir_falls_back_instead_of_crashing(self) -> None:
        with tempfile.TemporaryDirectory() as tmpdir:
            blocked = Path(tmpdir) / "blocked"
            fallback_cwd = Path(tmpdir) / "cwd"
            fallback_cwd.mkdir()
            original_mkdir = Path.mkdir

            def mkdir(self, *args, **kwargs):
                if self == blocked.resolve():
                    raise PermissionError("read-only location")
                return original_mkdir(self, *args, **kwargs)

            with (
                patch.object(Path, "mkdir", mkdir),
                patch.object(Path, "cwd", return_value=fallback_cwd),
            ):
                persistence = AppPersistence(blocked)

            self.assertEqual(persistence.project_dir.parent, fallback_cwd.resolve())
            self.assertTrue((persistence.project_dir / "config.json").exists())


class PngEncodingTests(unittest.TestCase):
    def test_in_memory_png_round_trips_pixels(self) -> None:
        image = QImage(5, 3, QImage.Format.Format_RGB32)
        image.fill(0xFF336699)
        data = _qimage_to_png_bytes(image)
        self.assertIsNotNone(data)
        decoded = QImage.fromData(data, "PNG")
        self.assertEqual((decoded.width(), decoded.height()), (5, 3))
        self.assertEqual(decoded.pixel(2, 1), image.pixel(2, 1))
        self.assertIsNone(_qimage_to_png_bytes(QImage()))


class MainWindowRobustnessTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _window(self) -> MainWindow:
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch("gui.main_window.AppPersistence.read_config", return_value={"ui": {}}),
        ):
            return MainWindow()

    def _wait_until(self, predicate, timeout_ms: int = 5000) -> None:
        loop = QEventLoop()
        poll = QTimer()
        poll.timeout.connect(lambda: predicate() and loop.quit())
        poll.start(10)
        QTimer.singleShot(timeout_ms, loop.quit)
        loop.exec()
        poll.stop()
        self.assertTrue(predicate())

    def test_failed_conversion_still_opens_directly_selected_tiffs(self) -> None:
        window = self._window()
        tiff = Path("/tmp/direct.tif")
        doc = Path("/tmp/document.scn")
        window._pending_upload = {
            "selected_paths": [doc, tiff],
            "direct_tiffs": [tiff],
            "unsupported": [],
        }
        with (
            patch("gui.localization.QMessageBox.critical"),
            patch.object(window, "_complete_upload") as complete,
        ):
            window._on_upload_conversion_error("conversion failed")

        complete.assert_called_once_with(
            results=[],
            selected_paths=[tiff],
            direct_tiffs=[tiff],
            unsupported=[],
        )
        self.assertIsNone(window._pending_upload)
        window.close()

    def test_tiff_export_reports_copy_failure(self) -> None:
        window = self._window()
        with tempfile.TemporaryDirectory() as tmpdir:
            missing = Path(tmpdir) / "gone.tif"
            window._converted_documents["gone"] = {
                "source": missing,
                "tiffs": [missing],
                "display_tiff": missing,
            }
            destination = Path(tmpdir) / "out"
            with (
                patch(
                    "gui.main_window_upload.QFileDialog.getExistingDirectory",
                    return_value=str(destination),
                ),
                patch.object(window._persistence, "remember_tiff_export_dir"),
                patch("gui.localization.QMessageBox.critical") as critical,
                patch("gui.localization.QMessageBox.information") as information,
            ):
                window._export_all_tiffs()

            critical.assert_called_once()
            information.assert_not_called()
        window.close()


if __name__ == "__main__":
    unittest.main()
