"""The lane curve of the box that was clicked, with the baseline under its band.

What the measurement did, shown the way a user of ImageJ's gel plot knows it:
the lane as a curve (the rows above the band on the left), the baseline
under the band (a straight line; for a box on the tail of a stronger band a
line that follows the curve from below), and the part that is counted, above
the baseline inside the box.  Display only: nothing is measured here.
"""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import Qt, QPointF, QRectF
from PySide6.QtGui import QBrush, QColor, QFont, QPainter, QPainterPath, QPen, QPolygonF
from PySide6.QtWidgets import QWidget

from config.settings import COLOR_BORDER, COLOR_SURFACE, COLOR_TEXT, COLOR_TEXT_MUTED
from core.measure import ANCHOR_SHOULDER
from gui import theming

BOX_COLOR = "#D9773C"            # a selected band box on the image
COUNTED_RGBA = (232, 168, 124, 150)


def shown_baseline_rows(curve: dict, drawn: list | None = None) -> tuple[int, int]:
    """First and last row of the baseline of ``curve`` as it is drawn.

    The baseline of a box on the tail of a stronger band begins at the edge
    of the box and lies on the curve of the tail itself as far as the low
    before the band, and it may lie on the curve again after the band has
    come back down to it: nothing is counted there.  It is drawn between the
    two rows where it leaves the curve, so that its ends are seen where the
    band begins and ends.  The value is not changed by it.  Every other
    baseline is drawn between its two ends.
    """
    end_above, end_below = (int(row) for row in curve["ends"])
    bent = curve.get("baseline")
    kinds = curve.get("kinds")
    if not bent or len(bent) < 3 or not kinds:
        return end_above, end_below
    if drawn is None:
        drawn = curve["values"] if curve.get("lows") else (curve.get("smooth") or curve["values"])
    first_row = int(curve["first_row"])

    def touches(row: int) -> bool:
        value = drawn[row - first_row] if 0 <= row - first_row < len(drawn) else None
        line = float(bent[row - end_above])
        return value is not None and abs(float(value) - line) <= 1e-6 * max(1.0, abs(line))

    # At either end: also below the band, where the curve goes on falling a
    # little after the band has come back down to its baseline.
    above, below = end_above, end_below
    while above + 1 < below and touches(above) and touches(above + 1):
        above += 1
    while below - 1 > above and touches(below) and touches(below - 1):
        below -= 1
    return above, below


class LaneCurveInset(QWidget):
    """A small card over a corner of the image: one box, its lane curve and its baseline."""

    WIDTH, HEIGHT = 300, 196
    MARGIN = 12     # from the corner of the image view

    def __init__(self, parent: QWidget | None = None, *, line_rgb: tuple[int, int, int]) -> None:
        super().__init__(parent)
        # Clicks and drags go through to the image under the card.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setFixedSize(self.WIDTH, self.HEIGHT)
        self._line_rgb = tuple(int(value) for value in line_rgb)
        self._curve: dict | None = None
        self._title = ""
        #: Words on the card, in the language of the window (set by the window).
        self.texts = {
            "counted": "counted", "baseline": "baseline", "box": "box edges",
            "above": "above the band", "below": "below the band",
        }
        #: True for a card that is painted on a page of the export: it then
        #: has the colours of the light theme, whatever theme the window shows.
        self.on_paper = False
        theming.on_change(self.update)
        self.hide()

    def _color(self, value) -> QColor:
        return theming.paper_color(value) if self.on_paper else theming.color(value)

    def set_curve(self, curve: dict | None, title: str = "") -> None:
        """Show the curve of one box (``core.measure.lane_curve``), or hide the card."""
        self._curve = curve if curve and self._usable(curve) else None
        self._title = title
        self.setVisible(self._curve is not None)
        self.update()

    def curve(self) -> dict | None:
        return self._curve

    def title(self) -> str:
        return self._title

    @staticmethod
    def _usable(curve: dict) -> bool:
        values = [value for value in curve.get("values") or () if value is not None]
        return len(values) >= 3 and curve.get("ends") is not None and curve.get("line") is not None

    def place_in(self, width: int, height: int, avoid: list[QRectF] | None = None) -> None:
        """Sit in a corner of a view of this size: the one that covers the fewest boxes.

        ``avoid`` holds the band boxes as they lie in the view, the selected
        one first; the card never covers that one while another corner is
        free of it.  The lower right corner is taken where nothing decides.
        """
        right = max(0, int(width) - self.WIDTH - self.MARGIN)
        bottom = max(0, int(height) - self.HEIGHT - self.MARGIN)
        corners = ((right, bottom), (self.MARGIN, bottom), (right, self.MARGIN), (self.MARGIN, self.MARGIN))
        boxes = list(avoid or ())

        def covered(corner: tuple[int, int]) -> tuple[int, int]:
            card = QRectF(corner[0], corner[1], self.WIDTH, self.HEIGHT)
            hits = [card.intersects(box) for box in boxes]
            return (int(bool(hits and hits[0])), sum(hits))

        self.move(*min(corners, key=covered))

    # ----- drawing ----------------------------------------------------------

    def counted_span(self) -> tuple[float, float] | None:
        """First and last position along the lane (rows) of what is counted, edge to edge."""
        if self._curve is None:
            return None
        box_first, box_last = self._curve["box"]
        mark_above, mark_below = self.end_marks()
        low, high = max(box_first - 0.5, mark_above), min(box_last + 0.5, mark_below)
        return (low, high) if high > low else None

    @staticmethod
    def _drawn(curve: dict) -> list:
        """The curve that is drawn: the lane profile smoothed over three rows.

        That is the curve on which the app finds the top of a band and the
        valleys beside it, so the ends of the baseline lie on its rows (a
        valley at the height of the membrane beside it, a little above the
        low of the curve: ``measure.profile_background``).  (A curve without
        it, from an older caller, is drawn as it is.)
        """
        if curve.get("lows"):
            # A band read between the lows of the lane curve itself
            # (``measure.as_measured``): its baseline ends on that curve.
            return curve["values"]
        return curve.get("smooth") or curve["values"]

    def _on_the_curve(self) -> tuple[bool, bool]:
        """Whether each end of the baseline lies on the curve.

        A valley, a step and a foot do: the baseline ends at the middle of
        that row (a step and a foot at the point of the curve, a valley at
        the height of the membrane beside it, which is the mean of the curve
        over a few rows and so a little off the point of the curve for the
        one row).  Not an end at the edge of the box (the band
        leans on a stronger one and is cut off there), and not a curve that
        does not say how its ends were found.  The baseline of a box on the
        tail of a stronger band follows the curve from below and begins on
        it at both ends.
        """
        kinds = (self._curve or {}).get("kinds")
        if not kinds:
            return (False, False)
        if (self._curve or {}).get("baseline"):
            return (True, True)
        return (kinds[0] != ANCHOR_SHOULDER, kinds[1] != ANCHOR_SHOULDER)

    def _shown_ends(self) -> tuple[int, int]:
        """First and last row of the baseline as it is drawn (``shown_baseline_rows``)."""
        return shown_baseline_rows(self._curve or {}, self._drawn(self._curve or {}))

    def end_marks(self) -> tuple[float, float] | None:
        """Where the baseline begins and ends along the lane.

        At a valley, a step or a foot the baseline ends at the middle of
        that row, where the point of the curve is: next to nothing of that
        row stands above it.  An end at the edge of the box is drawn out to
        the edge of
        its row, as the line on the image is.
        """
        if self._curve is None:
            return None
        end_above, end_below = self._shown_ends()
        on_above, on_below = self._on_the_curve()
        return (
            float(end_above) - (0.0 if on_above else 0.5),
            float(end_below) + (0.0 if on_below else 0.5),
        )

    def box_marks(self) -> tuple[float, float] | None:
        """Where the two edges of the box are drawn along the lane.

        At the outer edge of its first and last row; and where that row is
        the one the baseline ends on (on the curve), on that end: the row
        holds nothing above the baseline, and the box ends where the band
        does.
        """
        if self._curve is None:
            return None
        box_first, box_last = self._curve["box"]
        end_above, end_below = self._shown_ends()
        on_above, on_below = self._on_the_curve()
        return (
            float(end_above) if on_above and box_first == end_above else box_first - 0.5,
            float(end_below) if on_below and box_last == end_below else box_last + 0.5,
        )

    #: How far beyond the band's own height the card shows what lies beside it.
    BESIDE_THE_BAND = 0.35

    def value_range(self) -> tuple[float, float] | None:
        """Lowest and highest value on the card: the scale is that of the band.

        The curve between the box and the ends of the baseline fills the
        card.  What lies beside the band is shown as far as
        ``BESIDE_THE_BAND`` of that height above and below it and runs off
        the card beyond: the tail of a strong band next to a faint one would
        otherwise flatten the faint band to a ripple.
        """
        curve = self._curve
        if curve is None:
            return None
        values = np.array(
            [np.nan if value is None else float(value) for value in self._drawn(curve)], dtype=float
        )
        rows = int(curve["first_row"]) + np.arange(len(values))
        finite = np.isfinite(values)
        line = [float(value) for value in curve["line"]]
        first = min(curve["box"][0], curve["ends"][0])
        last = max(curve["box"][1], curve["ends"][1])
        band = finite & (rows >= first) & (rows <= last)
        if not band.any():
            band = finite
        low = min(float(values[band].min()), *line)
        high = max(float(values[band].max()), *line)
        if high <= low:
            high = low + 1.0
        height = high - low
        low = max(float(values[finite].min()), low - self.BESIDE_THE_BAND * height)
        high = min(float(values[finite].max()), high + self.BESIDE_THE_BAND * height)
        return low - 0.04 * height, high + 0.06 * height

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        if self._curve is None:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        text = self._color(COLOR_TEXT)
        muted = self._color(COLOR_TEXT_MUTED)
        teal = QColor(*self._line_rgb)
        box = QColor(BOX_COLOR)

        card = QRectF(0.5, 0.5, self.width() - 1.0, self.height() - 1.0)
        surface = self._color(COLOR_SURFACE)
        painter.setPen(QPen(self._color(COLOR_BORDER), 1.0))
        painter.setBrush(QBrush(surface))
        painter.drawRoundedRect(card, 10.0, 10.0)

        title_font = QFont(self.font())
        title_font.setPixelSize(12)
        title_font.setWeight(QFont.Weight.DemiBold)
        small = QFont(self.font())
        small.setPixelSize(10)
        painter.setFont(title_font)
        painter.setPen(text)
        painter.drawText(QRectF(12, 8, self.width() - 24, 16), Qt.AlignmentFlag.AlignLeft, self._title)

        plot = QRectF(14, 30, self.width() - 28, self.height() - 30 - 44)
        curve = self._curve
        values = np.array(
            [np.nan if value is None else float(value) for value in self._drawn(curve)], dtype=float
        )
        rows = float(curve["first_row"]) + np.arange(len(values), dtype=float)
        finite = np.isfinite(values)
        end_above, end_below = (float(row) for row in curve["ends"])
        line_above, line_below = (float(value) for value in curve["line"])
        low, high = self.value_range()
        first_x, last_x = rows[0] - 0.5, rows[-1] + 0.5
        # What lies beside the band may run off the card (see ``value_range``).
        painter.setClipRect(plot.adjusted(-1.0, -1.0, 1.0, 1.0))

        def at(row: float, value: float) -> QPointF:
            return QPointF(
                plot.left() + (row - first_x) / (last_x - first_x) * plot.width(),
                plot.bottom() - (value - low) / (high - low) * plot.height(),
            )

        # A box on the tail of a stronger band: its baseline follows the
        # curve from below and is given row by row.
        bent = [float(value) for value in curve.get("baseline") or ()]
        bent_rows = end_above + np.arange(len(bent), dtype=float)

        def baseline(row):
            if len(bent) > 1:
                return np.interp(row, bent_rows, bent)
            if end_below > end_above:
                return np.interp(row, (end_above, end_below), (line_above, line_below))
            return np.full(np.shape(row), line_above) if np.ndim(row) else line_above

        # What is counted: above the baseline, inside the box.
        span = self.counted_span()
        if span is not None:
            along = np.linspace(span[0], span[1], 80)
            top = np.interp(along, rows[finite], values[finite])
            foot = baseline(along)
            polygon = QPolygonF(
                [at(row, value) for row, value in zip(along, top)]
                + [at(row, value) for row, value in zip(along[::-1], foot[::-1])]
            )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(QColor(*COUNTED_RGBA)))
            painter.drawPolygon(polygon)

        # The edges of the box, and the two ends of the baseline as on the image.
        painter.setPen(QPen(box, 1.2))
        for edge in self.box_marks():
            if first_x <= edge <= last_x:
                x = at(edge, low).x()
                painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))
        dashed = QPen(teal, 1.2, Qt.PenStyle.DashLine)
        painter.setPen(dashed)
        for end in self.end_marks():
            x = at(end, low).x()
            painter.drawLine(QPointF(x, plot.top()), QPointF(x, plot.bottom()))

        # The lane curve.
        path = QPainterPath()
        started = False
        for row, value in zip(rows, values):
            if not np.isfinite(value):
                started = False
                continue
            point = at(row, value)
            if started:
                path.lineTo(point)
            else:
                path.moveTo(point)
                started = True
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(text, 1.6))
        painter.drawPath(path)

        # The baseline under the band, between its two ends.
        step = (line_below - line_above) / (end_below - end_above) if end_below > end_above else 0.0
        mark_above, mark_below = self.end_marks()
        ends = (
            (mark_above, line_above + (mark_above - end_above) * step),
            (mark_below, line_below + (mark_below - end_below) * step),
        )
        painter.setPen(QPen(teal, 2.0))
        if len(bent) > 1:
            # Row by row between its two ends; out to the edge of the row at
            # an end that lies on the box edge.
            # (Drawn from where it leaves the curve of the tail: ``_shown_ends``.)
            shown_above, shown_below = self._shown_ends()
            ends = (
                (mark_above, float(baseline(float(shown_above)))),
                (mark_below, float(baseline(float(shown_below)))),
            )
            line = QPainterPath()
            line.moveTo(at(*ends[0]))
            for row, value in zip(bent_rows, bent):
                if not shown_above <= row <= shown_below:
                    continue
                line.lineTo(at(float(row), value))
            line.lineTo(at(*ends[1]))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawPath(line)
        else:
            painter.drawLine(at(*ends[0]), at(*ends[1]))
        painter.setBrush(QBrush(teal))
        for row, value in ends:
            painter.drawEllipse(at(row, value), 3.0, 3.0)

        painter.setClipping(False)

        # Which way the lane runs.
        painter.setFont(small)
        painter.setPen(muted)
        under = QRectF(plot.left(), plot.bottom() + 2, plot.width(), 13)
        painter.drawText(under, Qt.AlignmentFlag.AlignLeft, "\u2190 " + self.texts["above"])
        painter.drawText(under, Qt.AlignmentFlag.AlignRight, self.texts["below"] + " \u2192")

        # The key.
        y = self.height() - 15.0
        x = 14.0
        metrics = painter.fontMetrics()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor(*COUNTED_RGBA)))
        painter.drawRect(QRectF(x, y - 4, 12, 8))
        x += 16
        painter.setPen(text)
        painter.drawText(QPointF(x, y + 4), self.texts["counted"])
        x += metrics.horizontalAdvance(self.texts["counted"]) + 12
        painter.setPen(QPen(teal, 2.0))
        painter.drawLine(QPointF(x, y), QPointF(x + 12, y))
        x += 16
        painter.setPen(text)
        painter.drawText(QPointF(x, y + 4), self.texts["baseline"])
        x += metrics.horizontalAdvance(self.texts["baseline"]) + 12
        painter.setPen(QPen(box, 1.2))
        painter.drawLine(QPointF(x + 2, y - 5), QPointF(x + 2, y + 5))
        x += 8
        painter.setPen(text)
        painter.drawText(QPointF(x, y + 4), self.texts["box"])
        painter.end()
