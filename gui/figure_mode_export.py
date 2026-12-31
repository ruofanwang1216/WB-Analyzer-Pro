"""PDF, TIFF and PPTX export actions.

Mixed into FigureModeWindow (gui.figure_mode_window); methods rely on its attributes.
"""
from __future__ import annotations

from functools import partial
from pathlib import Path

from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QLabel,
    QPushButton,
    QVBoxLayout,
)

from core.export_engine import PPTX_AVAILABLE, PDFExporter, PPTXExporter, TIFFExporter
from core.layout_engine import LayoutResult
from gui.localization import MessageBox


class FigureExportMixin:
    """PDF, TIFF and PPTX export actions."""

    def _layout_with_annotations(self) -> LayoutResult:
        """Return LayoutResult with overlay annotations appended for export."""
        base = self._layout_result
        self._apply_text_style_overrides_to_layout()
        hidden = self._canvas.hidden_text_keys()
        base_items = [
            item for item in base.items
            if item.source_ref is None or item.source_ref.key() not in hidden
        ]
        base_items = self._canvas.adjusted_layout_items_for_export(base_items)
        extra = self._canvas.overlay_as_layout_items()
        if not extra:
            return LayoutResult(
                items=base_items,
                canvas_width_pt=base.canvas_width_pt,
                canvas_height_pt=base.canvas_height_pt,
            )
        return LayoutResult(
            items=base_items + extra,
            canvas_width_pt=base.canvas_width_pt,
            canvas_height_pt=base.canvas_height_pt,
        )

    # ── Used by the app-wide Export ───────────────────────────────────────────

    def figure_crops(self) -> list[dict]:
        """Every placed blot: its image file, what the figure names it and the cropped region."""
        crops: list[dict] = []
        if self._project is None:
            return crops
        hidden = self._canvas.hidden_text_keys()
        for panel_index, panel in enumerate(self._project.panels):
            headings = self._project.panel_headings(panel_index, hidden)
            for slot_index, slot in enumerate(panel.blot_slots):
                box = slot.bounding_box
                if not slot.source_image_path or box is None:
                    continue
                crops.append({
                    "image_path": slot.source_image_path,
                    "label": self._project.shown_label(panel_index, slot_index),
                    "headings": headings,
                    "box": (float(box.x), float(box.y), float(box.w), float(box.h)),
                    "image_transform": slot.image_transform,
                    "geometry_transform": slot.geometry_transform,
                })
        return crops

    def has_figure(self) -> bool:
        """True once the layout holds at least one blot."""
        return bool(self._layout_result and self._layout_result.items and self.figure_crops())

    def figure_tiff_dpi(self) -> float:
        """The resolution the figure is exported at as a picture (1200 dpi unless very large)."""
        return TIFFExporter.dpi_for_size(*self._canvas.page_size_pt(include_overflow=True))

    def _write_figure_pdf(self, path: str) -> None:
        """The figure as a page with real text and lines, and the blot strips as pictures.

        The page is as large as everything on and beside the figure page: a
        long row name of the condition table starts left of the page, and was
        cut there while the PDF showed the bare page.
        """
        PDFExporter().export_painted(
            partial(self._canvas.render_page, include_overflow=True),
            *self._canvas.page_size_pt(include_overflow=True),
            path,
        )

    def _write_figure_tiff(self, path: str) -> None:
        """The figure, with everything on and beside the page, as one picture."""
        dpi = self.figure_tiff_dpi()
        TIFFExporter().export_image(
            self._canvas.render_page_image(
                scale=TIFFExporter.render_scale_for_dpi(dpi),
                include_overflow=True,
                opaque=True,
            ),
            path,
            dpi=dpi,
        )

    def export_figure_files(self, folder: Path, stem: str = "figure") -> list[Path]:
        """Write the figure as PDF, TIFF and editable PPTX into ``folder``; the files written."""
        if not self.has_figure():
            return []
        layout = self._layout_with_annotations()
        pdf_path = folder / f"{stem}.pdf"
        self._write_figure_pdf(str(pdf_path))
        tiff_path = folder / f"{stem}.tiff"
        self._write_figure_tiff(str(tiff_path))
        written = [pdf_path, tiff_path]
        if PPTX_AVAILABLE:
            pptx_path = folder / f"{stem}.pptx"
            PPTXExporter().export(layout, str(pptx_path))
            written.append(pptx_path)
        return written

    def _on_export_pdf(self) -> None:
        if not self._check_export_ready():
            return
        path, _ = QFileDialog.getSaveFileName(
            self, "Export PDF", str(Path.home() / "wb_figure.pdf"),
            "PDF (*.pdf)"
        )
        if not path:
            return
        try:
            self._write_figure_pdf(path)
            MessageBox.information(self, "Export PDF", f"Saved to:\n{path}")
        except Exception as exc:
            MessageBox.critical(self, "Export PDF", f"Export failed:\n{exc}")

    def _on_export_tiff(self) -> None:
        if not self._check_export_ready():
            return
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Export TIFF",
            str(Path.home() / "wb_figure.tiff"),
            "TIFF Image (*.tif *.tiff)",
        )
        if not path:
            return
        if Path(path).suffix.lower() not in {".tif", ".tiff"}:
            path = f"{path}.tiff"
        try:
            self._write_figure_tiff(path)
            MessageBox.information(self, "Export TIFF", f"Saved to:\n{path}")
        except Exception as exc:
            MessageBox.critical(self, "Export TIFF", f"Export failed:\n{exc}")

    def _on_export_pptx(self) -> None:
        if not PPTX_AVAILABLE:
            MessageBox.warning(
                self,
                "PPTX Unavailable",
                "python-pptx is not installed.\n\nRun:  pip install python-pptx",
            )
            return
        if not self._check_export_ready():
            return

        # Ask user how to save
        dlg = QDialog(self)
        dlg.setWindowTitle("Export PPTX")
        dlg.setMinimumWidth(340)
        vl = QVBoxLayout(dlg)
        vl.setSpacing(12)
        vl.addWidget(QLabel("How would you like to save the slide?"))
        btn_new = QPushButton("Save as a new file")
        btn_new.setStyleSheet("QPushButton { padding: 8px 16px; text-align: left; }")
        btn_append = QPushButton("Save as a slide in an existing file")
        btn_append.setStyleSheet("QPushButton { padding: 8px 16px; text-align: left; }")
        btn_cancel = QPushButton("Cancel")
        vl.addWidget(btn_new)
        vl.addWidget(btn_append)
        vl.addWidget(btn_cancel)
        choice = [None]

        def _pick(val):
            choice[0] = val
            dlg.accept()

        btn_new.clicked.connect(lambda: _pick("new"))
        btn_append.clicked.connect(lambda: _pick("append"))
        btn_cancel.clicked.connect(dlg.reject)
        self._retranslate_widget_tree(dlg)
        if dlg.exec() != QDialog.DialogCode.Accepted or choice[0] is None:
            return

        layout = self._layout_with_annotations()
        if choice[0] == "new":
            path, _ = QFileDialog.getSaveFileName(
                self, "Export PPTX", str(Path.home() / "wb_figure.pptx"),
                "PowerPoint (*.pptx)"
            )
            if not path:
                return
            try:
                PPTXExporter().export(layout, path)
                MessageBox.information(self, "Export PPTX", f"Saved to:\n{path}")
            except Exception as exc:
                MessageBox.critical(self, "Export PPTX", f"Export failed:\n{exc}")
        else:
            existing, _ = QFileDialog.getOpenFileName(
                self, "Select Existing PPTX", str(Path.home()),
                "PowerPoint (*.pptx)"
            )
            if not existing:
                return
            try:
                PPTXExporter().export_append_slide(layout, existing)
                MessageBox.information(self, "Export PPTX", f"Slide appended to:\n{existing}")
            except Exception as exc:
                MessageBox.critical(self, "Export PPTX", f"Export failed:\n{exc}")

    def _check_export_ready(self) -> bool:
        if self._layout_result is None or not self._layout_result.items:
            MessageBox.warning(
                self, "Nothing to Export",
                "Build the figure first: choose Use Measured Bands or New Blot Frames.",
            )
            return False
        return True
