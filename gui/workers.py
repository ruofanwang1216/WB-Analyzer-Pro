"""Background QObject workers used by the main window."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QObject, Signal

from utils.logger import get_logger

log = get_logger(__name__)


class UploadConversionWorker(QObject):
    """Convert Image Lab documents without blocking the Qt event loop."""

    progress = Signal(str)
    finished = Signal(list)
    error = Signal(str)

    def __init__(
        self,
        exporter,
        document_paths: list[Path],
        output_dir: Path,
    ) -> None:
        super().__init__()
        self.exporter = exporter
        self.document_paths = list(document_paths)
        self.output_dir = output_dir

    def run(self) -> None:
        try:
            results = self.exporter.export_documents(
                self.document_paths,
                self.output_dir,
                debug=False,
                log=self.progress.emit,
            )
            self.finished.emit(results)
        except Exception as exc:
            log.exception("Background upload conversion failed")
            self.error.emit(str(exc))
