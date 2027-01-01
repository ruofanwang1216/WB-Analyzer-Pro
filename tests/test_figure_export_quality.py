"""The exported blot figure: a PDF page with real text and lines, and a 1200 dpi TIFF.

Both must show what the figure shows on screen.  The PDF is read back and
drawn again here (with Qt's own PDF reader), and compared with the picture
the screen is drawn from.
"""
from __future__ import annotations

import re
import tempfile
from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QRectF, QSize
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtPdf import QPdfDocument

from core.export_engine import TIFFExporter
from gui.layout_editor_items import (
    VECTOR_PAGE_PICTURE_DPI, EditableTextItem, picture_for_vector_page,
)
from test_quantify_flow import FlowCase


def _grey(image: QImage) -> np.ndarray:
    grey = image.convertToFormat(QImage.Format.Format_Grayscale8)
    rows = np.frombuffer(grey.constBits(), dtype=np.uint8).reshape(grey.height(), grey.bytesPerLine())
    return rows[:, : grey.width()].astype(float)


def _blurred(pixels: np.ndarray, size: int = 9) -> np.ndarray:
    """Means over ``size`` x ``size`` dots: where the ink is, not how each edge is drawn."""
    height = pixels.shape[0] // size * size
    width = pixels.shape[1] // size * size
    return pixels[:height, :width].reshape(height // size, size, width // size, size).mean(axis=(1, 3))


class FigureExportQualityTests(FlowCase):
    def _figure(self):
        """A window whose Figure Layout holds the strips of two measured, named band rows."""
        window = self._open(self._two_row_blot())
        for index, name in enumerate(["pERK", "GAPDH"]):
            field = window.results_panel.name_edit(index)
            field.setText(name)
            field.editingFinished.emit()
        self._pump()
        table = window._embedded_column_table
        table._group_names[:] = ["Ctrl", "A", "B", "C", "D", "E"]
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window
        figure._on_use_measured_bands()
        self._pump(0.5)
        return window, figure

    def _export(self, figure, folder: Path) -> tuple[Path, Path]:
        written = {path.suffix: path for path in figure.export_figure_files(folder)}
        return written[".pdf"], written[".tiff"]

    def test_the_pdf_keeps_text_as_text_and_the_strips_as_fine_pictures(self) -> None:
        _window, figure = self._figure()
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path, _tiff = self._export(figure, Path(tmp))
            data = pdf_path.read_bytes()
            document = QPdfDocument()
            document.load(str(pdf_path))
            text = document.getAllText(0).text()
            page = document.pagePointSize(0)
            document.close()

        # The names typed in the app are in the PDF as letters, not as a picture
        # of letters.  (Qt places every letter by itself, so a reader may put
        # spaces or line ends between the letters of a word it gives back.)
        letters = "".join(text.split())
        for word in ("pERK", "GAPDH", "Ctrl"):
            self.assertIn(word, letters)
        layout = figure._layout_with_annotations()
        self.assertAlmostEqual(page.width(), layout.canvas_width_pt, delta=1.0)
        self.assertAlmostEqual(page.height(), layout.canvas_height_pt, delta=1.0)
        # One picture per strip and none of the whole page; never JPEG.
        pictures = re.findall(rb"/Width (\d+)\s*/Height (\d+)", data)
        strips = [item for item in layout.items if item.kind == "blot"]
        self.assertEqual(len(pictures), len(strips))
        self.assertEqual(len(strips), 2)
        self.assertNotIn(b"DCTDecode", data)
        # Each strip has the dots a journal asks for (600 to the inch of paper).
        for (width, _height), strip in zip(sorted(pictures), sorted(strips, key=lambda i: i.w_pt)):
            self.assertGreaterEqual(int(width), strip.w_pt / 72.0 * VECTOR_PAGE_PICTURE_DPI - 2)

    def test_the_pdf_page_looks_like_the_figure_on_screen(self) -> None:
        _window, figure = self._figure()
        scale = 6.0  # dots per point
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path, _tiff = self._export(figure, Path(tmp))
            document = QPdfDocument()
            document.load(str(pdf_path))
            page = document.pagePointSize(0)
            drawn = document.render(
                0, QSize(int(round(page.width() * scale)), int(round(page.height() * scale)))
            )
            document.close()
        on_white = QImage(drawn.size(), QImage.Format.Format_RGB32)
        on_white.fill(QColor("#FFFFFF"))
        painter = QPainter(on_white)
        painter.drawImage(0, 0, drawn)
        painter.end()
        from_pdf = _grey(on_white)

        layout = figure._layout_with_annotations()
        screen = figure._canvas.render_page_image(scale=scale / 1.5)
        from_screen = _grey(screen)
        # The page of the PDF is a whole number of points; the figure is not.
        height = min(from_pdf.shape[0], from_screen.shape[0], int(layout.canvas_height_pt * scale))
        width = min(from_pdf.shape[1], from_screen.shape[1], int(layout.canvas_width_pt * scale))
        a, b = _blurred(from_pdf[:height, :width]), _blurred(from_screen[:height, :width])

        # There is ink on the page, and it is where it is on screen: bands,
        # frames, lane names and protein names (a name moved by one letter,
        # or wrapped onto a second line, differs by far more than this).
        self.assertGreater(float((b < 200).mean()), 0.03)
        self.assertLess(float(np.abs(a - b).mean()), 2.0)
        self.assertLess(float(np.percentile(np.abs(a - b), 99.5)), 60.0)

    def test_a_row_name_that_starts_left_of_the_page_is_whole_in_the_pdf(self) -> None:
        """Skye, Dec 31 2026: "mRNA:" lost its first letters in figure.pdf, not in figure.tiff."""
        _window, figure = self._figure()
        canvas = figure._canvas
        note = canvas.add_overlay_text_box()
        note.setPlainText("mRNA:")
        page = canvas._background_item.sceneBoundingRect()
        note.setPos(page.left() - 40.0, page.center().y())
        self._pump(0.1)
        scale = 6.0
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path, _tiff = self._export(figure, Path(tmp))
            document = QPdfDocument()
            document.load(str(pdf_path))
            size = document.pagePointSize(0)
            drawn = document.render(
                0, QSize(int(round(size.width() * scale)), int(round(size.height() * scale)))
            )
            document.close()
        width_pt, height_pt = canvas.page_size_pt(include_overflow=True)
        self.assertGreater(width_pt, canvas.page_size_pt()[0] + 20.0)
        self.assertAlmostEqual(size.width(), width_pt, delta=1.0)
        self.assertAlmostEqual(size.height(), height_pt, delta=1.0)

        on_white = QImage(drawn.size(), QImage.Format.Format_RGB32)
        on_white.fill(QColor("#FFFFFF"))
        painter = QPainter(on_white)
        painter.drawImage(0, 0, drawn)
        painter.end()
        from_pdf = _grey(on_white)
        # The same picture as the TIFF is made from, which was whole.
        from_screen = _grey(canvas.render_page_image(scale=scale / 1.5, include_overflow=True))
        height = min(from_pdf.shape[0], from_screen.shape[0]) - int(scale)
        width = min(from_pdf.shape[1], from_screen.shape[1]) - int(scale)
        a, b = _blurred(from_pdf[:height, :width]), _blurred(from_screen[:height, :width])
        self.assertLess(float(np.abs(a - b).mean()), 2.0)
        self.assertLess(float(np.percentile(np.abs(a - b), 99.5)), 60.0)

    def test_a_turned_text_a_line_and_an_empty_frame_go_on_the_pdf_page_too(self) -> None:
        _window, figure = self._figure()
        canvas = figure._canvas
        note = canvas.add_overlay_text_box()
        note.setPlainText("Longer exposure")
        note.setRotation(37.0)
        canvas.add_overlay_line()
        canvas.add_overlay_blot_frame(4)
        self._pump(0.1)
        scale = 6.0
        with tempfile.TemporaryDirectory() as tmp:
            pdf_path, _tiff = self._export(figure, Path(tmp))
            document = QPdfDocument()
            document.load(str(pdf_path))
            letters = "".join(document.getAllText(0).text().split())
            page = document.pagePointSize(0)
            drawn = document.render(
                0, QSize(int(round(page.width() * scale)), int(round(page.height() * scale)))
            )
            document.close()
        self.assertIn("Longerexposure", letters)
        self.assertIn("pERK", letters)

        on_white = QImage(drawn.size(), QImage.Format.Format_RGB32)
        on_white.fill(QColor("#FFFFFF"))
        painter = QPainter(on_white)
        painter.drawImage(0, 0, drawn)
        painter.end()
        from_pdf = _grey(on_white)
        from_screen = _grey(canvas.render_page_image(scale=scale / 1.5, include_overflow=True))
        height = min(from_pdf.shape[0], from_screen.shape[0]) - int(scale)
        width = min(from_pdf.shape[1], from_screen.shape[1]) - int(scale)
        a, b = _blurred(from_pdf[:height, :width]), _blurred(from_screen[:height, :width])
        self.assertLess(float(np.abs(a - b).mean()), 2.0)
        self.assertLess(float(np.percentile(np.abs(a - b), 99.5)), 60.0)

    def test_the_tiff_is_the_whole_figure_at_1200_dpi_with_sharp_text(self) -> None:
        _window, figure = self._figure()
        self.assertEqual(figure.figure_tiff_dpi(), 1200.0)
        with tempfile.TemporaryDirectory() as tmp:
            _pdf, tiff_path = self._export(figure, Path(tmp))
            with Image.open(tiff_path) as exported:
                dpi = float(exported.tag_v2.get(282))
                fine = np.asarray(exported.convert("L"), dtype=float)
        self.assertEqual(dpi, 1200.0)
        width_pt, height_pt = figure._canvas.page_size_pt(include_overflow=True)
        self.assertAlmostEqual(fine.shape[1], width_pt / 72.0 * 1200.0, delta=1.0)
        self.assertAlmostEqual(fine.shape[0], height_pt / 72.0 * 1200.0, delta=1.0)

        # The same figure as the 300 dpi picture of it, four dots for one.
        coarse = _grey(figure._canvas.render_page_image(
            scale=TIFFExporter.render_scale_for_dpi(300.0), include_overflow=True,
        ))
        height = min(fine.shape[0] // 4, coarse.shape[0])
        width = min(fine.shape[1] // 4, coarse.shape[1])
        shrunk = fine[: height * 4, : width * 4].reshape(height, 4, width, 4).mean(axis=(1, 3))
        self.assertLess(float(np.abs(_blurred(shrunk, 3) - _blurred(coarse[:height, :width], 3)).mean()), 2.0)

    def test_text_in_a_fine_picture_is_drawn_at_the_fineness_of_the_picture(self) -> None:
        item = EditableTextItem("IB: Vinculin", QRectF(0.0, 0.0, 120.0, 30.0), font_size=12.0)

        def edge_width(scale: float) -> float:
            """How many dots the edge of a letter takes: few when the text is sharp."""
            image = QImage(int(120 * scale), int(30 * scale), QImage.Format.Format_RGB32)
            image.fill(QColor("#FFFFFF"))
            painter = QPainter(image)
            painter.scale(scale, scale)
            item.paint(painter, None, None)
            painter.end()
            pixels = _grey(image)
            between = ((pixels > 40) & (pixels < 215)).sum()
            ink = (pixels <= 40).sum()
            return float(between) / max(1.0, float(ink))

        # At 1200 dpi (11 dots a unit) the grey rim of the letters is thin
        # beside the ink; text blown up from the screen picture is not.
        self.assertEqual(_layer_scale(item, 11.11), 12.0)
        self.assertEqual(_layer_scale(item, 2.0), 4.0)
        self.assertLess(edge_width(11.11), 0.45)

    def test_a_coarse_strip_is_smoothed_for_the_page_and_a_fine_one_is_left_alone(self) -> None:
        strip = QImage(60, 20, QImage.Format.Format_RGB32)
        strip.fill(QColor("#FFFFFF"))
        for x in range(20, 40):
            for y in range(8, 12):
                strip.setPixelColor(x, y, QColor("#000000"))
        with tempfile.TemporaryDirectory() as tmp:
            from PySide6.QtGui import QPdfWriter

            writer = QPdfWriter(f"{tmp}/page.pdf")
            writer.setResolution(96)
            painter = QPainter(writer)
            try:
                # 60 pixels across two inches of paper: 30 to the inch.
                coarse = picture_for_vector_page(painter, strip, QRectF(0.0, 0.0, 192.0, 64.0))
                # The same pixels across a twentieth of an inch: 1200 to the inch.
                fine = picture_for_vector_page(painter, strip, QRectF(0.0, 0.0, 4.8, 1.6))
            finally:
                painter.end()
        self.assertIsNone(fine)
        self.assertEqual((coarse.width(), coarse.height()), (1200, 400))
        pixels = _grey(coarse)
        # Still the same band, in the same place.
        self.assertLess(pixels[200, 600], 5.0)
        self.assertGreater(pixels[40, 600], 250.0)
        self.assertGreater(pixels[200, 100], 250.0)


def _layer_scale(item: EditableTextItem, scale: float) -> float:
    """The fineness of the picture of ``item``'s text for a painter that enlarges by ``scale``."""
    image = QImage(8, 8, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    try:
        painter.scale(scale, scale)
        return item._layer_scale_for(painter, None)
    finally:
        painter.end()
