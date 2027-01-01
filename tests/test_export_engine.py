import unittest
import os
import stat
import sys
import zipfile
from tempfile import TemporaryDirectory

import numpy as np
from PIL import Image
from PySide6.QtGui import QColor, QImage

from core.export_engine import (
    PDFExporter,
    PPTX_AVAILABLE,
    PPTXExporter,
    TIFFExporter,
    _crop_qimage,
    _fit_layout_to_slide,
    _fit_rect_to_slide,
    _PPTX_SLIDE_HEIGHT_PT,
    _PPTX_SLIDE_WIDTH_PT,
)
from core.figure_project import SourceRef
from core.layout_engine import EMU_PER_PT, LayoutItem, LayoutResult, SCREEN_DPI, SCREEN_SCALE


if PPTX_AVAILABLE:
    from pptx import Presentation


class CropExportTests(unittest.TestCase):
    def test_geometry_is_rendered_before_canvas_space_crop(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/source.png"
            pixels = np.array([[10, 20, 200, 240], [11, 21, 201, 241]], dtype=np.uint8)
            Image.fromarray(pixels).save(path)
            image = _crop_qimage(
                path,
                {"x": 0, "y": 0, "w": 2, "h": 2},
                {"low": 0, "high": 65535, "gamma": 1.0, "inverted": False},
                geometry_transform={"rotation": 0.0, "flip_x": True, "flip_y": False},
            )

        self.assertEqual(image.width(), 2)
        self.assertEqual(image.height(), 2)
        self.assertEqual(
            [[image.pixelColor(x, y).red() for x in range(2)] for y in range(2)],
            [[240, 200], [241, 201]],
        )


class PPTXExporterTests(unittest.TestCase):
    _expected_font_scale = ((SCREEN_DPI / 72.0) / SCREEN_SCALE) * 0.78

    def _layout(self, text: str = "HEK293T") -> LayoutResult:
        return LayoutResult(
            canvas_width_pt=456.0,
            canvas_height_pt=220.0,
            items=[
                LayoutItem(
                    kind="title",
                    x_pt=160.0,
                    y_pt=20.0,
                    w_pt=42.0,
                    h_pt=18.0,
                    text=text,
                    font_size_pt=16.0,
                    bold=True,
                    align="center",
                    z_order=2,
                ),
                LayoutItem(
                    kind="table_cell",
                    x_pt=40.0,
                    y_pt=50.0,
                    w_pt=48.0,
                    h_pt=17.0,
                    text="pcDNA-SMYD3",
                    font_size_pt=13.0,
                    bold=True,
                    align="right",
                    z_order=2,
                    source_ref=SourceRef(panel_idx=0, table_row=1, table_col=0, field="condition_cell"),
                ),
                LayoutItem(
                    kind="table_cell",
                    x_pt=210.0,
                    y_pt=56.0,
                    w_pt=18.0,
                    h_pt=30.0,
                    text="1000",
                    font_size_pt=13.0,
                    align="center",
                    z_order=2,
                    source_ref=SourceRef(panel_idx=0, table_row=1, table_col=1, field="condition_cell"),
                ),
                LayoutItem(
                    kind="blot",
                    x_pt=96.0,
                    y_pt=80.0,
                    w_pt=240.0,
                    h_pt=18.0,
                    z_order=1,
                ),
                LayoutItem(
                    kind="line",
                    x_pt=110.0,
                    y_pt=42.0,
                    w_pt=180.0,
                    h_pt=0.0,
                    line_color="#222222",
                    line_width_pt=1.0,
                    z_order=3,
                ),
            ],
        )

    def test_export_text_boxes_do_not_wrap(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/figure.pptx"

            PPTXExporter().export(self._layout(), path)

            prs = Presentation(path)
            text_shapes = [
                shape for shape in prs.slides[0].shapes
                if getattr(shape, "has_text_frame", False) and shape.text
            ]
            table_shapes = [
                shape for shape in prs.slides[0].shapes
                if getattr(shape, "has_table", False)
            ]
            self.assertEqual(len(text_shapes), 3)
            self.assertEqual(len(table_shapes), 0)
            self.assertTrue(all(shape.text_frame.word_wrap is False for shape in text_shapes))
            self.assertEqual([shape.text for shape in text_shapes], ["HEK293T", "pcDNA-SMYD3", "1000"])
            self.assertAlmostEqual(
                text_shapes[0].text_frame.paragraphs[0].runs[0].font.size.pt,
                16.0
                * self._expected_font_scale
                * _fit_layout_to_slide(
                    self._layout(),
                    _PPTX_SLIDE_WIDTH_PT,
                    _PPTX_SLIDE_HEIGHT_PT,
                ).scale,
                places=1,
            )
            placement = _fit_layout_to_slide(
                self._layout(),
                _PPTX_SLIDE_WIDTH_PT,
                _PPTX_SLIDE_HEIGHT_PT,
            )
            self.assertEqual(
                text_shapes[0].top,
                int(placement.y(20.0) * EMU_PER_PT),
            )
            self.assertEqual(
                text_shapes[1].top,
                int(placement.y(50.0) * EMU_PER_PT),
            )
            self.assertEqual(
                text_shapes[2].top,
                int(placement.y(56.0) * EMU_PER_PT),
            )
            line_shape = next(
                shape for shape in prs.slides[0].shapes
                if hasattr(shape, "line")
                and str(getattr(shape.line.color, "rgb", "")) == "222222"
            )
            self.assertEqual(str(line_shape.line.color.rgb), "222222")
            self.assertFalse(line_shape.shadow.inherit)
            blot_shape = prs.slides[0].shapes[0]
            self.assertEqual(str(blot_shape.line.color.rgb), "000000")

    def test_condition_cells_export_at_layout_item_positions(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/figure.pptx"

            PPTXExporter().export(self._layout(), path)

            prs = Presentation(path)
            self.assertEqual(
                sum(1 for shape in prs.slides[0].shapes if getattr(shape, "has_table", False)),
                0,
            )
            table_text_shapes = [
                shape for shape in prs.slides[0].shapes
                if getattr(shape, "has_text_frame", False)
                and shape.text in {"pcDNA-SMYD3", "1000"}
            ]
            self.assertEqual(len(table_text_shapes), 2)
            placement = _fit_layout_to_slide(
                self._layout(),
                _PPTX_SLIDE_WIDTH_PT,
                _PPTX_SLIDE_HEIGHT_PT,
            )
            self.assertEqual(
                table_text_shapes[0].left,
                int(placement.x(40.0) * EMU_PER_PT),
            )
            self.assertEqual(
                table_text_shapes[1].left,
                int(placement.x(210.0) * EMU_PER_PT),
            )
            self.assertEqual(
                table_text_shapes[0].top,
                int(placement.y(50.0) * EMU_PER_PT),
            )
            self.assertEqual(
                table_text_shapes[1].top,
                int(placement.y(56.0) * EMU_PER_PT),
            )

    def test_new_slide_is_widescreen_and_the_figure_covers_half_of_it(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/centred.pptx"
            layout = self._layout()
            layout.items.append(
                LayoutItem(
                    kind="title",
                    x_pt=120.0,
                    y_pt=-24.0,
                    w_pt=110.0,
                    h_pt=18.0,
                    text="48h",
                    font_size_pt=15.0,
                    align="center",
                    z_order=4,
                )
            )

            PPTXExporter().export(layout, path)

            prs = Presentation(path)
            slide = prs.slides[0]
            shapes = list(slide.shapes)
            left = min(shape.left for shape in shapes)
            top = min(shape.top for shape in shapes)
            right = max(shape.left + shape.width for shape in shapes)
            bottom = max(shape.top + shape.height for shape in shapes)
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(right, prs.slide_width)
            self.assertLessEqual(bottom, prs.slide_height)
            self.assertEqual(prs.slide_width, int(_PPTX_SLIDE_WIDTH_PT * EMU_PER_PT))
            self.assertEqual(prs.slide_height, int(_PPTX_SLIDE_HEIGHT_PT * EMU_PER_PT))
            placement = _fit_layout_to_slide(layout, 960.0, 540.0)
            self.assertGreater(placement.scale, 1.0)
            covered = (right - left) * (bottom - top) / (prs.slide_width * prs.slide_height)
            self.assertAlmostEqual(covered, 0.5, places=2)
            self.assertAlmostEqual(left, 36.0 * EMU_PER_PT, delta=2.0 * EMU_PER_PT)
            self.assertAlmostEqual(top, 54.0 * EMU_PER_PT, delta=2.0 * EMU_PER_PT)

    def test_append_slide_preserves_existing_file_identity_and_metadata(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/existing.pptx"
            exporter = PPTXExporter()
            exporter.export(self._layout("Original"), path)
            os.chmod(path, 0o640)
            inode_before = os.stat(path).st_ino
            mode_before = stat.S_IMODE(os.stat(path).st_mode)
            xattr_name = (
                b"com.wb-analyzer.export-test"
                if sys.platform == "darwin"
                else b"user.wb-analyzer.export-test"
            )
            xattr_supported = hasattr(os, "setxattr")
            if xattr_supported:
                try:
                    os.setxattr(path, xattr_name, b"keep-me")
                except OSError:
                    xattr_supported = False

            exporter.export_append_slide(self._layout("Appended"), path)

            self.assertTrue(zipfile.is_zipfile(path))
            self.assertEqual(os.stat(path).st_ino, inode_before)
            self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), mode_before)
            if xattr_supported:
                self.assertEqual(os.getxattr(path, xattr_name), b"keep-me")
            prs = Presentation(path)
            self.assertEqual(len(prs.slides), 2)
            slide_text = "\n".join(shape.text for shape in prs.slides[-1].shapes if getattr(shape, "has_text_frame", False))
            self.assertIn("Appended", slide_text)

    def test_append_slide_preserves_existing_format_parts_byte_for_byte(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/formatted.pptx"
            prs = Presentation()
            prs.slide_width = int(720.0 * EMU_PER_PT)
            prs.slide_height = int(405.0 * EMU_PER_PT)
            slide = prs.slides.add_slide(prs.slide_layouts[5])
            slide.shapes.title.text = "Existing formatted slide"
            prs.save(path)

            required_package_updates = {
                "[Content_Types].xml",
                "ppt/presentation.xml",
                "ppt/_rels/presentation.xml.rels",
            }
            with zipfile.ZipFile(path) as archive:
                before = {
                    name: archive.read(name)
                    for name in archive.namelist()
                    if name not in required_package_updates
                }

            PPTXExporter().export_append_slide(self._layout(), path)

            with zipfile.ZipFile(path) as archive:
                after = {
                    name: archive.read(name)
                    for name in before
                }
            self.assertEqual(after, before)
            result = Presentation(path)
            self.assertEqual(result.slide_width, int(720.0 * EMU_PER_PT))
            self.assertEqual(result.slide_height, int(405.0 * EMU_PER_PT))

    def test_the_figure_of_an_appended_slide_is_sized_by_that_slide(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/existing-wide.pptx"
            prs = Presentation()
            prs.slide_width = int(720.0 * EMU_PER_PT)
            prs.slide_height = int(405.0 * EMU_PER_PT)
            prs.slides.add_slide(prs.slide_layouts[6])
            prs.save(path)
            layout = self._layout()
            layout.items[0].y_pt = -30.0

            PPTXExporter().export_append_slide(layout, path)

            result = Presentation(path)
            shapes = list(result.slides[-1].shapes)
            left = min(shape.left for shape in shapes)
            top = min(shape.top for shape in shapes)
            right = max(shape.left + shape.width for shape in shapes)
            bottom = max(shape.top + shape.height for shape in shapes)
            self.assertGreaterEqual(left, 0)
            self.assertGreaterEqual(top, 0)
            self.assertLessEqual(right, result.slide_width)
            self.assertLessEqual(bottom, result.slide_height)
            placement = _fit_layout_to_slide(layout, 720.0, 405.0)
            covered = (right - left) * (bottom - top) / (result.slide_width * result.slide_height)
            self.assertAlmostEqual(covered, 0.5, places=2)
            self.assertGreater(placement.scale, 1.0)
            self.assertAlmostEqual(left, 28.8 * EMU_PER_PT, delta=2.0 * EMU_PER_PT)
            self.assertAlmostEqual(top, 40.5 * EMU_PER_PT, delta=2.0 * EMU_PER_PT)

    def test_export_image_writes_single_exact_snapshot_picture(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/snapshot.pptx"
            image = QImage(200, 100, QImage.Format.Format_ARGB32)
            image.fill(QColor("#FFFFFF"))

            PPTXExporter().export_image(image, 456.0, 220.0, path)

            prs = Presentation(path)
            self.assertEqual(prs.slide_width, int(round(_PPTX_SLIDE_WIDTH_PT * EMU_PER_PT)))
            self.assertEqual(prs.slide_height, int(round(_PPTX_SLIDE_HEIGHT_PT * EMU_PER_PT)))
            shapes = list(prs.slides[0].shapes)
            self.assertEqual(len(shapes), 1)
            left, top, width, height = _fit_rect_to_slide(
                456.0,
                220.0,
                _PPTX_SLIDE_WIDTH_PT,
                _PPTX_SLIDE_HEIGHT_PT,
            )
            self.assertEqual(shapes[0].left, int(left * EMU_PER_PT))
            self.assertEqual(shapes[0].top, int(top * EMU_PER_PT))
            self.assertEqual(shapes[0].width, int(width * EMU_PER_PT))
            self.assertEqual(shapes[0].height, int(height * EMU_PER_PT))
            self.assertAlmostEqual(
                shapes[0].width * shapes[0].height / (prs.slide_width * prs.slide_height),
                0.5,
                places=3,
            )

    def test_a_long_flat_figure_goes_from_margin_to_margin(self) -> None:
        """Skye, Dec 31 2026: five time points side by side took a third of the slide's width."""
        left, _top, width, height = _fit_rect_to_slide(620.0, 95.0, 960.0, 540.0)
        self.assertAlmostEqual(left, 960.0 - left - width)
        self.assertGreater(width / 960.0, 0.9)
        self.assertAlmostEqual(width / height, 620.0 / 95.0)

    def test_a_figure_larger_than_the_slide_is_reduced_to_its_margins(self) -> None:
        _left, top, _width, height = _fit_rect_to_slide(500.0, 1500.0, 960.0, 540.0)
        self.assertLess(top + height, 540.0)
        self.assertGreater(height / 540.0, 0.8)


class PDFExporterTests(unittest.TestCase):
    def test_the_page_is_painted_with_text_and_lines_and_has_the_size_of_the_figure(self) -> None:
        from PySide6.QtCore import QLineF, QRectF
        from PySide6.QtGui import QGuiApplication, QPen

        _app = QGuiApplication.instance() or QGuiApplication([])
        seen = {}

        def paint(painter, target):
            seen["target"] = QRectF(target)
            seen["pdf"] = painter.paintEngine().type().name
            painter.setPen(QPen(QColor("#000000"), 2.0))
            painter.drawLine(QLineF(target.topLeft(), target.bottomRight()))
            painter.drawText(target, "Vinculin")

        with TemporaryDirectory() as tmp:
            path = f"{tmp}/figure.pdf"
            PDFExporter().export_painted(paint, 456.0, 220.0, path)

            with open(path, "rb") as handle:
                data = handle.read()
            self.assertEqual(os.listdir(tmp), ["figure.pdf"])
        self.assertEqual(data[:5], b"%PDF-")
        self.assertEqual(seen["pdf"], "Pdf")
        # The whole page, whatever dots per inch the page counts.
        self.assertAlmostEqual(seen["target"].width() / seen["target"].height(), 456.0 / 220.0)
        self.assertIn(b"/MediaBox [0 0 456", data)
        # A font is in the file (the text is text), and no picture is.
        self.assertIn(b"/Font", data)
        self.assertNotIn(b"/Subtype /Image", data)

    def test_a_picture_on_the_page_is_never_stored_as_jpeg(self) -> None:
        from PySide6.QtGui import QGuiApplication

        _app = QGuiApplication.instance() or QGuiApplication([])
        picture = QImage(64, 32, QImage.Format.Format_RGB32)
        picture.fill(QColor("#7A7A7A"))

        with TemporaryDirectory() as tmp:
            path = f"{tmp}/figure.pdf"
            PDFExporter().export_painted(
                lambda painter, target: painter.drawImage(target, picture), 200.0, 100.0, path,
            )
            with open(path, "rb") as handle:
                data = handle.read()
        self.assertIn(b"/Subtype /Image", data)
        self.assertNotIn(b"DCTDecode", data)

    def test_nothing_to_paint_is_an_error_and_leaves_no_file(self) -> None:
        from PySide6.QtGui import QGuiApplication

        _app = QGuiApplication.instance() or QGuiApplication([])
        with TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                PDFExporter().export_painted(
                    lambda painter, target: False, 200.0, 100.0, f"{tmp}/figure.pdf",
                )
            self.assertEqual(os.listdir(tmp), [])


class TIFFExporterTests(unittest.TestCase):
    def test_export_image_writes_lossless_1200_dpi_tiff(self) -> None:
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/figure.tiff"
            image = QImage(200, 100, QImage.Format.Format_ARGB32)
            image.fill(QColor("#F4F4F4"))
            image.setPixelColor(3, 2, QColor(10, 120, 230))

            TIFFExporter().export_image(image, path)

            with Image.open(path) as exported:
                exported.load()
                self.assertEqual(exported.format, "TIFF")
                self.assertEqual(exported.mode, "RGB")
                self.assertEqual(exported.size, (200, 100))
                self.assertEqual(exported.tag_v2.get(259), 5)  # LZW
                self.assertAlmostEqual(float(exported.tag_v2.get(282)), 1200.0)
                self.assertAlmostEqual(float(exported.tag_v2.get(283)), 1200.0)
                self.assertEqual(exported.tag_v2.get(296), 2)  # inches
                # Every dot as it was painted, in the right place and colour.
                self.assertEqual(exported.getpixel((3, 2)), (10, 120, 230))
                self.assertEqual(exported.getpixel((0, 0)), (244, 244, 244))
                self.assertEqual(exported.getpixel((199, 99)), (244, 244, 244))

    def test_a_picture_without_alpha_and_with_an_odd_width_is_written_dot_for_dot(self) -> None:
        # Three bytes a dot: a line of 201 dots is padded in memory, not in the file.
        with TemporaryDirectory() as tmp:
            path = f"{tmp}/figure.tiff"
            image = QImage(201, 3, QImage.Format.Format_RGB888)
            image.fill(QColor("#FFFFFF"))
            image.setPixelColor(200, 0, QColor(1, 2, 3))
            image.setPixelColor(0, 1, QColor(4, 5, 6))

            TIFFExporter().export_image(image, path, dpi=600.0)

            with Image.open(path) as exported:
                self.assertEqual(exported.size, (201, 3))
                self.assertAlmostEqual(float(exported.tag_v2.get(282)), 600.0)
                self.assertEqual(exported.getpixel((200, 0)), (1, 2, 3))
                self.assertEqual(exported.getpixel((0, 1)), (4, 5, 6))
                self.assertEqual(exported.getpixel((1, 1)), (255, 255, 255))

    def test_render_scale_matches_figure_canvas_scene_units(self) -> None:
        self.assertAlmostEqual(
            TIFFExporter.render_scale_for_dpi(300.0),
            300.0 / (72.0 * SCREEN_SCALE),
        )
        self.assertAlmostEqual(
            TIFFExporter.render_scale_for_dpi(), 1200.0 / (72.0 * SCREEN_SCALE)
        )

    def test_a_figure_is_1200_dpi_unless_it_is_too_large_for_that(self) -> None:
        inch = 72.0
        # The usual figure, and a figure as wide and as tall as a text column is wide.
        self.assertEqual(TIFFExporter.dpi_for_size(6.5 * inch, 2.8 * inch), 1200.0)
        self.assertEqual(TIFFExporter.dpi_for_size(7.0 * inch, 7.0 * inch), 1200.0)
        # A whole letter page would be 135 million dots at 1200 dpi.
        self.assertEqual(TIFFExporter.dpi_for_size(8.5 * inch, 11.0 * inch), 600.0)
        self.assertEqual(TIFFExporter.dpi_for_size(30.0 * inch, 30.0 * inch), 300.0)
        self.assertEqual(TIFFExporter.dpi_for_size(100.0 * inch, 100.0 * inch), 300.0)

    def test_export_rejects_null_image(self) -> None:
        with TemporaryDirectory() as tmp:
            with self.assertRaises(RuntimeError):
                TIFFExporter().export_image(QImage(), f"{tmp}/empty.tiff")


if __name__ == "__main__":
    unittest.main()


class CropBoxBetweenPixelsTests(unittest.TestCase):
    """A crop box that ends between two pixels is shown as it is, not rounded."""

    def test_every_pixel_the_box_touches_is_kept_and_the_box_is_found_in_them(self) -> None:
        from core.export_engine import crop_qimage_around

        with TemporaryDirectory() as tmp:
            path = f"{tmp}/source.png"
            Image.fromarray(np.arange(200, dtype=np.uint8).reshape(10, 20)).save(path)
            tone = {"low": 0, "high": 65535, "gamma": 1.0, "inverted": False}
            crop = {"x": 2.0, "y": 3.4, "w": 12.0, "h": 4.2}

            image, view = crop_qimage_around(path, crop, tone)
            rounded = _crop_qimage(path, crop, tone)

        # Rows 3 to 7 are touched (3.4 to 7.6); rounding keeps rows 3 to 6 only.
        self.assertEqual((image.width(), image.height()), (12, 5))
        self.assertEqual((rounded.width(), rounded.height()), (12, 4))
        for got, wanted in zip(view, (0.0, 0.4, 12.0, 4.2)):
            self.assertAlmostEqual(got, wanted, places=6)
        # The box keeps its own proportions, whatever the pixel grid.
        self.assertAlmostEqual(view[2] / view[3], crop["w"] / crop["h"], places=6)

    def test_a_box_on_pixel_edges_or_past_the_image_stays_inside_it(self) -> None:
        from core.export_engine import crop_box_in_whole_pixels

        self.assertEqual(
            crop_box_in_whole_pixels((20, 10), {"x": 2, "y": 3, "w": 12, "h": 4}),
            (0.0, 0.0, 12.0, 4.0),
        )
        x, y, w, h = crop_box_in_whole_pixels((20, 10), {"x": 15.5, "y": 8.5, "w": 10, "h": 10})
        self.assertEqual((x, y), (0.5, 0.5))
        self.assertAlmostEqual(w, 4.5)
        self.assertAlmostEqual(h, 1.5)
        self.assertEqual(crop_box_in_whole_pixels((20, 10), None), (0.0, 0.0, 20.0, 10.0))
