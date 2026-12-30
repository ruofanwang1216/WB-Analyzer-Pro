"""The audit pages of the export: every measured box, as it was measured.

One panel per box: the blot around the box (the box and the two ends of its
baseline drawn on it), the lane curve with the baseline and what is counted
(the card the window shows for a box that is clicked), and the numbers.  A
reader of the paper, or a reviewer, sees on these pages how each number came
about without opening the app.

Display only: nothing is measured here.  The curve, the baseline and the
numbers are those of the measurement that is on screen.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from PySide6.QtCore import QMarginsF, QPoint, QPointF, QRectF, QSizeF, Qt
from PySide6.QtGui import (
    QColor, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen, QRegion,
)
from PySide6.QtWidgets import QWidget

from core.blank import TIER_CAUTION, TIER_NOT_ABOVE
from gui.lane_curve_inset import BOX_COLOR, LaneCurveInset

AUDIT_FILE = "band_audit.pdf"
#: Title of the file and head of every page (the pages are in English, like
#: the other files of the export).
TITLE = "Band audit"

PAGE_DPI = 300
COLUMNS, ROWS = 2, 4
NOTE_COLOR = "#B3261E"
MUTED_COLOR = "#5F6B66"


@dataclass
class AuditBox:
    """One measured box, with what a panel shows of it."""

    label: str                                    # "#7"
    where: str                                    # "Row 1 · pERK · lane 3"
    rect: tuple[float, float, float, float]       # on the image as shown
    curve: dict | None                            # core.measure.lane_curve, or None
    facts: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass
class AuditImage:
    """One blot with its measured boxes."""

    name: str
    image: QImage                                 # the blot as shown (display settings applied)
    scene_size: QSizeF                            # its size in the coordinates of the boxes
    boxes: list[AuditBox] = field(default_factory=list)


def number(value, decimals: int = 0) -> str:
    """A measured value as it is printed: thousands apart, "–" when there is none."""
    if value is None or value == "":
        return "–"
    try:
        return f"{float(value):,.{decimals}f}"
    except (TypeError, ValueError):
        return str(value)


def box_from_record(label: str, record: dict, curve: dict | None) -> AuditBox:
    """The panel of one box, from its line of the "Band measurements" sheet."""
    protein = str(record.get("Protein") or "").strip()
    where = " · ".join(part for part in (
        f"Row {record.get('Row')}", protein, f"lane {record.get('Lane')}",
    ) if part)
    spread = record.get("Band intensity range (±%)")
    net = number(record.get("Band intensity (net volume)"))
    facts = [
        f"Band intensity {net}" + (f" (±{spread:g}% when the box is redrawn)" if spread is not None else ""),
        f"Raw volume {number(record.get('Raw volume (IntDen)'))} · "
        f"background {number(record.get('Background (per px)'), 1)} per pixel · "
        f"{number(record.get('Area (px)'))} px",
    ]
    first, last = record.get("Baseline first row"), record.get("Baseline last row")
    source = str(record.get("Background from") or "").strip()
    if first is not None and last is not None:
        facts.append(f"Baseline rows {int(first)} to {int(last)}" + (f" ({source})" if source else ""))
    elif source:
        facts.append(f"Background from {source}")
    found_on = str(record.get("Baseline found on box") or "").strip()
    if found_on:
        facts.append(f"Baseline found on the box as it was: {found_on}")

    notes: list[str] = []
    if record.get("Band seen") == "no":
        notes.append("no band seen in this box")
    if record.get("Box cuts band") == "yes":
        notes.append("the box cuts its band")
    if record.get("Two bands in box") == "yes":
        notes.append("two bands in the box, measured together")
    if record.get("Second band") == "yes":
        notes.append("a second band lies close to this one")
    if record.get("Band wider than box") == "yes":
        notes.append("the band is wider than the box")
    saturated = record.get("Saturated pixels") or 0
    if saturated:
        notes.append(f"{int(saturated)} saturated pixels")
    blank = str(record.get("Blank") or "").strip()
    if blank in (TIER_NOT_ABOVE, TIER_CAUTION):
        notes.append(f"against the blank: {blank}")
    return AuditBox(
        label=label,
        where=where,
        rect=tuple(float(record.get(key) or 0.0) for key in (
            "Box x", "Box y", "Box width", "Box height",
        )),
        curve=curve,
        facts=facts,
        notes=notes,
    )


class _Page:
    """Sizes of one A4 page, in the dots of the PDF."""

    def __init__(self, painter: QPainter) -> None:
        self.point = PAGE_DPI / 72.0
        self.area = QRectF(painter.viewport())
        point = self.point
        self.header = 20 * point
        self.caption = 22 * point
        self.footer = 12 * point
        self.gap = 8 * point
        grid_top = self.area.top() + self.header + self.caption
        grid_height = self.area.bottom() - self.footer - grid_top
        self.panel_width = (self.area.width() - (COLUMNS - 1) * self.gap) / COLUMNS
        self.panel_height = (grid_height - (ROWS - 1) * self.gap) / ROWS
        self.grid_top = grid_top

    def panel(self, index: int) -> QRectF:
        row, column = divmod(index, COLUMNS)
        return QRectF(
            self.area.left() + column * (self.panel_width + self.gap),
            self.grid_top + row * (self.panel_height + self.gap),
            self.panel_width, self.panel_height,
        )


def _font(point: float, size: float, *, bold: bool = False) -> QFont:
    font = QFont("Arial")
    font.setPixelSize(max(1, round(size * point)))
    font.setBold(bold)
    return font


def _shown_rows(box: AuditBox, card: LaneCurveInset) -> tuple[float, float]:
    """Top and bottom (image rows, edge to edge) of the part of the lane the panel shows."""
    x, y, width, height = box.rect
    if box.curve is not None:
        first = float(box.curve["first_row"])
        return first, first + len(box.curve["values"])
    margin = max(3.0, height / 2.0)
    return y - margin, y + height + margin


def _paint_blot(
    painter: QPainter, target: QRectF, image: AuditImage, box: AuditBox,
    card: LaneCurveInset, point: float, line_rgb: tuple[int, int, int],
) -> None:
    """The blot around the box: the box, and the two ends of its baseline."""
    x, y, width, height = box.rect
    top, bottom = _shown_rows(box, card)
    beside = max(4.0, 0.35 * width)
    region = QRectF(x - beside, top, width + 2 * beside, bottom - top).intersected(
        QRectF(0.0, 0.0, image.scene_size.width(), image.scene_size.height())
    )
    if region.isEmpty():
        return
    # The picture may be coarser than the coordinates of the boxes (a large blot).
    per_x = image.image.width() / image.scene_size.width()
    per_y = image.image.height() / image.scene_size.height()
    source = QRectF(region.x() * per_x, region.y() * per_y, region.width() * per_x, region.height() * per_y)
    scale = min(target.width() / region.width(), target.height() / region.height())
    shown = QRectF(0.0, 0.0, region.width() * scale, region.height() * scale)
    shown.moveCenter(target.center())
    painter.drawImage(shown, image.image, source)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(QColor("#808080"), 0.4 * point))
    painter.drawRect(shown)

    def at(column: float, row: float) -> QPointF:
        return QPointF(
            shown.left() + (column - region.x()) * scale, shown.top() + (row - region.y()) * scale,
        )

    painter.save()
    painter.setClipRect(shown)
    marks = card.end_marks() if box.curve is not None and card.curve() is not None else None
    if marks is not None:
        # On the card a row lies at its number, edge to edge half a row each
        # way; on the image row r runs from r to r + 1.
        pen = QPen(QColor(*line_rgb), 0.9 * point, Qt.PenStyle.DashLine)
        painter.setPen(pen)
        for mark in marks:
            row = float(mark) + 0.5
            painter.drawLine(at(x - beside, row), at(x + width + beside, row))
    painter.setPen(QPen(QColor(BOX_COLOR), 1.0 * point))
    painter.drawRect(QRectF(at(x, y), at(x + width, y + height)))
    painter.restore()


TITLE_HEIGHT = 12.0     # of a panel, in points
LINE_HEIGHT = 8.6       # of its lines of numbers
NOTE_LINES_MOST = 3


def _note(box: AuditBox) -> str:
    return "Note: " + "; ".join(box.notes) + "." if box.notes else ""


def _note_height(painter: QPainter, box: AuditBox, width: float, point: float) -> float:
    """The room the note of ``box`` takes below its numbers (whole lines)."""
    text = _note(box)
    if not text:
        return 0.0
    painter.setFont(_font(point, 7))
    needed = painter.boundingRect(
        QRectF(0.0, 0.0, width, 100 * LINE_HEIGHT * point),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap, text,
    ).height()
    lines = max(1, min(NOTE_LINES_MOST, -(-int(round(needed)) // int(round(LINE_HEIGHT * point)))))
    return lines * LINE_HEIGHT * point


def _card_height(painter: QPainter, page: "_Page", images: list[AuditImage], card: LaneCurveInset) -> float:
    """How tall the lane curve is drawn: the same in every panel of the file.

    As tall as leaves room, in the fullest panel, for its numbers and its note.
    """
    point = page.point
    text = max(
        len(box.facts) * LINE_HEIGHT * point + _note_height(painter, box, page.panel_width, point)
        for image in images for box in image.boxes
    )
    room = page.panel_height - (TITLE_HEIGHT + 2 + 3) * point - text
    widest = page.panel_width * 0.70 * card.height() / card.width()
    return max(40 * point, min(widest, room))


def _paint_panel(
    painter: QPainter, frame: QRectF, image: AuditImage, box: AuditBox,
    card: LaneCurveInset, point: float, line_rgb: tuple[int, int, int],
    card_height: float,
) -> None:
    title_height = TITLE_HEIGHT * point
    painter.setPen(QColor("#000000"))
    painter.setFont(_font(point, 9, bold=True))
    painter.drawText(
        QRectF(frame.left(), frame.top(), frame.width(), title_height),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
        f"{box.label}   {box.where}",
    )

    # The card keeps its proportions; the blot stands beside it, as tall.
    card_width = card_height * card.width() / card.height()
    top = frame.top() + title_height + 2 * point
    card_rect = QRectF(frame.right() - card_width, top, card_width, card_height)
    blot_rect = QRectF(frame.left(), top, frame.width() - card_width - 6 * point, card_height)
    card.set_curve(box.curve, f"Lane curve of {box.label}")
    _paint_blot(painter, blot_rect, image, box, card, point, line_rgb)
    if card.curve() is not None:
        painter.save()
        painter.translate(card_rect.topLeft())
        painter.scale(card_rect.width() / card.width(), card_rect.height() / card.height())
        card.render(painter, QPoint(0, 0), QRegion(), QWidget.RenderFlag.DrawChildren)
        painter.restore()
    else:
        painter.setPen(QColor(MUTED_COLOR))
        painter.setFont(_font(point, 7))
        painter.drawText(
            card_rect, Qt.AlignmentFlag.AlignCenter | Qt.TextFlag.TextWordWrap,
            "No lane curve for this box\n(its background was not taken from the lane profile).",
        )

    line_height = LINE_HEIGHT * point
    text_top = top + card_height + 3 * point
    painter.setFont(_font(point, 7))
    painter.setPen(QColor("#000000"))
    for line in box.facts:
        painter.drawText(
            QRectF(frame.left(), text_top, frame.width(), line_height),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, line,
        )
        text_top += line_height
    if box.notes:
        painter.setPen(QColor(NOTE_COLOR))
        painter.drawText(
            QRectF(frame.left(), text_top, frame.width(), _note_height(painter, box, frame.width(), point)),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            _note(box),
        )


def write_band_audit(
    path: Path, images: list[AuditImage], *,
    line_rgb: tuple[int, int, int], software: str = "",
) -> int:
    """Write the audit pages of ``images`` to ``path``.  Returns the pages written (0: no file)."""
    images = [image for image in images if image.boxes and not image.image.isNull()]
    per_page = COLUMNS * ROWS
    total = sum(-(-len(image.boxes) // per_page) for image in images)
    if not total:
        return 0

    writer = QPdfWriter(str(path))
    writer.setResolution(PAGE_DPI)
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
    writer.setTitle(TITLE)
    painter = QPainter()
    if not painter.begin(writer):
        raise OSError(f"Cannot write {path}")
    # The card of the window, painted on paper: never shown on screen.
    card = LaneCurveInset(None, line_rgb=line_rgb)
    card.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    card.on_paper = True
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.setRenderHint(QPainter.RenderHint.LosslessImageRendering, True)
        page = _Page(painter)
        point = page.point
        card_height = _card_height(painter, page, images, card)
        number_of_page = 0
        for image in images:
            for start in range(0, len(image.boxes), per_page):
                if number_of_page:
                    writer.newPage()
                number_of_page += 1
                painter.setPen(QColor("#000000"))
                painter.setFont(_font(point, 11, bold=True))
                painter.drawText(
                    QRectF(page.area.left(), page.area.top(), page.area.width(), page.header),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                    f"{TITLE}: {image.name}",
                )
                painter.setFont(_font(point, 7))
                painter.setPen(QColor(MUTED_COLOR))
                painter.drawText(
                    QRectF(page.area.left(), page.area.top() + page.header, page.area.width(), page.caption),
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
                    "Every measured box as it was measured. Left: the blot around the box (orange: "
                    "the box; dashed: the two ends of its baseline). Right: the mean of each row "
                    "across the box, along the lane, with the straight baseline under the band. "
                    "The band intensity is what stands above the baseline inside the box.",
                )
                for index, box in enumerate(image.boxes[start:start + per_page]):
                    _paint_panel(
                        painter, page.panel(index), image, box, card, point, line_rgb, card_height,
                    )
                painter.setFont(_font(point, 7))
                painter.setPen(QColor(MUTED_COLOR))
                foot = QRectF(
                    page.area.left(), page.area.bottom() - page.footer, page.area.width(), page.footer,
                )
                painter.drawText(foot, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, software)
                painter.drawText(
                    foot, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom,
                    f"page {number_of_page} of {total}",
                )
    finally:
        painter.end()
        card.hide()
        card.deleteLater()
    return total
