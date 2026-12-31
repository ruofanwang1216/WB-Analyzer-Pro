"""The audit pages of the export (band_audit.pdf): every measured box as it was measured."""
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np
from PySide6.QtCore import QSize, QSizeF
from PySide6.QtGui import QColor, QImage, QPainter
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QApplication

from gui import theming
from gui.band_audit import (
    AUDIT_FILE, COLUMNS, LINE_HEIGHT, ROWS, TITLE_HEIGHT, AuditBox, AuditImage, _card_height,
    _note_height, _Page, box_from_record, number, write_band_audit,
)
from gui.lane_curve_inset import LaneCurveInset
from tests.test_quantify_flow import FlowCase

TEAL = (38, 166, 154)


def _letters(path: Path) -> list[str]:
    """The text of every page, without the gaps a PDF reader puts between letters."""
    document = QPdfDocument()
    document.load(str(path))
    return ["".join(document.getAllText(page).text().split()) for page in range(document.pageCount())]


def _page_picture(path: Path, page: int = 0, scale: float = 2.0) -> np.ndarray:
    """A page as a reader shows it, on white paper."""
    document = QPdfDocument()
    document.load(str(path))
    size = document.pagePointSize(page)
    rendered = document.render(page, QSize(int(size.width() * scale), int(size.height() * scale)))
    paper = QImage(rendered.size(), QImage.Format.Format_RGB32)
    paper.fill(QColor("white"))
    painter = QPainter(paper)
    painter.drawImage(0, 0, rendered)
    painter.end()
    paper = paper.convertToFormat(QImage.Format.Format_RGB888)
    rows = np.frombuffer(paper.constBits(), dtype=np.uint8).reshape(paper.height(), paper.bytesPerLine())
    return rows[:, :paper.width() * 3].reshape(paper.height(), paper.width(), 3).copy()


def _curve(first_row: int = 20) -> dict:
    """A lane curve as ``core.measure.lane_curve`` gives it: a band on a flat floor."""
    rows = np.arange(40)
    values = 100.0 + 900.0 * np.exp(-((rows - 20) ** 2) / 30.0)
    return {
        "first_row": first_row,
        "values": [float(value) for value in values],
        "box": (first_row + 12, first_row + 28),
        "ends": (first_row + 6, first_row + 34),
        "line": (100.0, 100.0),
    }


def _picture(width: int = 200, height: int = 120) -> QImage:
    picture = QImage(width, height, QImage.Format.Format_Grayscale8)
    picture.fill(230)
    return picture


def _box(index: int, *, curve: dict | None = None, notes: list[str] | None = None) -> AuditBox:
    return AuditBox(
        label=f"#{index}",
        where=f"Row 1 · pERK · lane {index}",
        rect=(10.0 + 12 * (index % 12), 32.0, 10.0, 17.0),
        curve=_curve() if curve is None else curve,
        facts=[f"Band intensity {1000 + index:,}", "Raw volume 5,000 · background 100.0 per pixel · 170 px"],
        notes=notes or [],
    )


def _image(count: int, name: str = "blot.tif", **kwargs) -> AuditImage:
    return AuditImage(
        name=name, image=_picture(), scene_size=QSizeF(200, 120),
        boxes=[_box(index, **kwargs) for index in range(1, count + 1)],
    )


class AuditPagesTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / AUDIT_FILE

    def test_one_panel_for_every_box_eight_to_a_page(self) -> None:
        pages = write_band_audit(
            self.path, [_image(9, "first.tif"), _image(3, "second.tif")], line_rgb=TEAL,
            software="WB Analyzer Pro test",
        )

        self.assertEqual(COLUMNS * ROWS, 8)
        self.assertEqual(pages, 3)          # 8 + 1 boxes of the first blot, then the second
        first, second, third = _letters(self.path)
        for index in range(1, 9):
            self.assertIn(f"Lanecurveof#{index}", first)
            self.assertIn(f"Bandintensity{1000 + index:,}", first)
        self.assertNotIn("Lanecurveof#9", first)
        self.assertIn("Bandaudit:first.tif", second)
        self.assertIn("Lanecurveof#9", second)
        self.assertIn("Bandaudit:second.tif", third)
        self.assertIn("Row1·pERK·lane3", third)
        self.assertIn("page3of3", third)
        self.assertIn("WBAnalyzerProtest", third)

    def test_the_blots_are_kept_without_loss_and_the_curve_as_lines(self) -> None:
        write_band_audit(self.path, [_image(8)], line_rgb=TEAL)
        data = self.path.read_bytes()

        self.assertNotIn(b"DCTDecode", data)                 # no JPEG
        self.assertEqual(data.count(b"/Subtype /Image"), 8)  # the blot beside each box, nothing else
        self.assertLess(len(data), 400_000)

    def test_nothing_measured_leaves_no_file(self) -> None:
        empty = AuditImage(name="blot.tif", image=_picture(), scene_size=QSizeF(200, 120))

        self.assertEqual(write_band_audit(self.path, [], line_rgb=TEAL), 0)
        self.assertEqual(write_band_audit(self.path, [empty], line_rgb=TEAL), 0)
        self.assertFalse(self.path.exists())

    def test_a_box_without_a_lane_curve_still_has_its_panel(self) -> None:
        image = _image(1)
        image.boxes[0].curve = None

        self.assertEqual(write_band_audit(self.path, [image], line_rgb=TEAL), 1)
        text = _letters(self.path)[0]
        self.assertIn("Nolanecurveforthisbox", text)
        self.assertIn("Bandintensity1,001", text)

    def test_the_page_is_light_whatever_theme_the_window_wears(self) -> None:
        before = theming.current()
        self.addCleanup(theming.set_theme, before)
        pictures = []
        for theme in (theming.THEME_LIGHT, theming.THEME_DARK):
            theming.set_theme(theme)
            write_band_audit(self.path, [_image(8)], line_rgb=TEAL)
            pictures.append(_page_picture(self.path))
        light, dark = pictures

        self.assertEqual(light.shape, dark.shape)
        self.assertLess(float(np.abs(light.astype(int) - dark.astype(int)).mean()), 0.5)
        # Mostly paper: a dark card would cover a third of the page.
        self.assertGreater(float((dark.mean(axis=2) > 200).mean()), 0.85)

    def test_the_fullest_panel_keeps_its_numbers_and_its_note_inside(self) -> None:
        long_note = [
            "two bands in the box, measured together", "the band is wider than the box",
            "a second band lies close to this one", "656 saturated pixels",
        ]
        image = _image(8)
        image.boxes[4].notes = long_note
        image.boxes[4].facts = image.boxes[4].facts + ["Baseline rows 102 to 180", "Baseline found on the box as it was: 3"]
        write_band_audit(self.path, [image], line_rgb=TEAL)

        # The same sizes as the file was laid out with.
        from PySide6.QtCore import QMarginsF
        from PySide6.QtGui import QPageLayout, QPageSize, QPdfWriter
        writer = QPdfWriter(str(self.path.with_name("sizes.pdf")))
        writer.setResolution(300)
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
        painter = QPainter(writer)
        card = LaneCurveInset(None, line_rgb=TEAL)
        try:
            page = _Page(painter)
            point = page.point
            height = _card_height(painter, page, [image], card)
            fullest = image.boxes[4]
            used = (
                (TITLE_HEIGHT + 2 + 3) * point + height + len(fullest.facts) * LINE_HEIGHT * point
                + _note_height(painter, fullest, page.panel_width, point)
            )
            self.assertLessEqual(used, page.panel_height + 0.5)
            self.assertGreaterEqual(height, 40 * point)
            # A panel with little to say would have let the curve be taller.
            self.assertLess(height, _card_height(painter, page, [_image(8)], card))
        finally:
            painter.end()
            card.deleteLater()

    def test_a_record_becomes_the_lines_of_its_panel(self) -> None:
        record = {
            "Row": 2, "Protein": "GAPDH", "Lane": 3,
            "Box x": 40.0, "Box y": 60.0, "Box width": 30.0, "Box height": 18.0,
            "Band intensity (net volume)": 123456.4, "Band intensity range (±%)": 6.5,
            "Raw volume (IntDen)": 654321.0, "Background (per px)": 248.04, "Area (px)": 540,
            "Baseline first row": 51, "Baseline last row": 88,
            "Background from": "lane profile: valley above, foot below",
            "Band seen": "yes", "Box cuts band": "yes", "Band wider than box": "yes",
            "Saturated pixels": 12,
        }

        box = box_from_record("#7", record, None)

        self.assertEqual(box.label, "#7")
        self.assertEqual(box.where, "Row 2 · GAPDH · lane 3")
        self.assertEqual(box.rect, (40.0, 60.0, 30.0, 18.0))
        self.assertEqual(box.facts, [
            "Band intensity 123,456 (±6.5% when the box is redrawn)",
            "Raw volume 654,321 · background 248.0 per pixel · 540 px",
            "Baseline rows 51 to 88 (lane profile: valley above, foot below)",
        ])
        self.assertEqual(box.notes, [
            "the box cuts its band", "the band is wider than the box", "12 saturated pixels",
        ])

    def test_a_box_with_nothing_to_remark_has_no_note_and_no_band_is_said(self) -> None:
        plain = box_from_record("#1", {"Row": 1, "Lane": 1, "Band seen": "yes"}, None)
        empty = box_from_record("#2", {"Row": 1, "Lane": 2, "Band seen": "no"}, None)

        self.assertEqual(plain.where, "Row 1 · lane 1")
        self.assertEqual(plain.notes, [])
        self.assertEqual(empty.notes, ["no band seen in this box"])
        self.assertEqual(number(None), "–")
        self.assertEqual(number(1234.56, 1), "1,234.6")


class AuditInTheExportTests(FlowCase):
    """The audit pages of a blot measured the way a user does."""

    def test_the_package_holds_the_audit_of_every_box_with_the_numbers_of_the_table(self) -> None:
        window = self._open(self._two_row_blot())
        records = window._quant_session.records()
        self.assertEqual(len(records), 12)

        with tempfile.TemporaryDirectory() as parent:
            folder, written, _skipped = window.export_package(Path(parent))
            names = [name for name, _what in written]
            pages = _letters(folder / AUDIT_FILE)
            data = (folder / AUDIT_FILE).read_bytes()
            methods = (folder / "methods.txt").read_text(encoding="utf-8")

        self.assertIn(AUDIT_FILE, names)
        self.assertLess(names.index("uncropped_blots_labeled.pdf"), names.index(AUDIT_FILE))
        self.assertLess(names.index(AUDIT_FILE), names.index("analysis_record.json"))
        self.assertIn(AUDIT_FILE, methods)
        self.assertEqual(len(pages), 2)                       # twelve boxes, eight to a page
        self.assertEqual(data.count(b"/Subtype /Image"), 12)
        self.assertNotIn(b"DCTDecode", data)
        text = "".join(pages)
        for index, record in enumerate(records, start=1):
            self.assertIn(f"Lanecurveof#{index}", text)       # the curve of the box is on its panel
            self.assertIn(f"Bandintensity{record['Band intensity (net volume)']:,.0f}", text)
            self.assertIn(
                f"Baselinerows{int(record['Baseline first row'])}to{int(record['Baseline last row'])}",
                text,
            )
        self.assertNotIn("Nolanecurve", text)

    def test_writing_the_audit_changes_nothing_on_screen_or_in_the_numbers(self) -> None:
        window = self._open(self._two_row_blot())
        canvas = window._image_panels[window._loaded_slot_indices()[0]].canvas
        before = [dict(record) for record in window._quant_session.records()]
        curves = canvas.auto_band_curves()

        with tempfile.TemporaryDirectory() as parent:
            window.export_package(Path(parent))

        self.assertEqual(window._quant_session.records(), before)
        self.assertEqual(canvas.auto_band_curves(), curves)
        self.assertEqual(len(curves), 12)
        self.assertFalse(canvas.lane_curve_inset().on_paper)   # the card of the window keeps its theme

    def test_boxes_measured_against_strips_have_panels_without_a_curve(self) -> None:
        window = self._open(self._two_row_blot())
        window._set_background_method("strips")
        self._pump()

        with tempfile.TemporaryDirectory() as parent:
            folder, written, _skipped = window.export_package(Path(parent))
            pages = _letters(folder / AUDIT_FILE)

        self.assertIn(AUDIT_FILE, [name for name, _what in written])
        text = "".join(pages)
        self.assertEqual(text.count("Nolanecurveforthisbox"), 12)
        self.assertNotIn("Lanecurveof#", text)
        self.assertIn("Bandintensity", text)

    def test_nothing_boxed_means_no_audit_file(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)

        with tempfile.TemporaryDirectory() as parent:
            folder, written, _skipped = window.export_package(Path(parent))
            self.assertFalse((folder / AUDIT_FILE).exists())
        self.assertNotIn(AUDIT_FILE, [name for name, _what in written])


if __name__ == "__main__":
    unittest.main()
