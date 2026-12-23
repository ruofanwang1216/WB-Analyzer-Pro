"""A short notice over the image, right where the user has just dragged a region.

What Detect Band did with the region is said in the status line too, but the
eye is on the image then: a region in which no band was recognised is cut
into equal boxes that look like boxes placed on bands, and a region that
holds two rows of bands has only one of them boxed.  The card says so for a
few seconds and goes away by itself.  Display only.
"""
from __future__ import annotations

from PySide6.QtCore import Qt, QRect, QRectF, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetrics, QPainter, QPen
from PySide6.QtWidgets import QWidget

from config.settings import COLOR_BORDER, COLOR_SURFACE, COLOR_TEXT
from gui import theming


class CanvasNotice(QWidget):
    """One or two sentences on a card at the top of the image view."""

    MAX_WIDTH = 460
    MARGIN = 12      # from the edge of the image view
    PAD = 12         # round the words
    SHOWN_MS = 15000

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        # Clicks and drags go through to the image under the card.
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self._text = ""
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self.clear)
        theming.on_change(self.update)
        self.hide()

    def text(self) -> str:
        """What the card says now ("" when it is hidden)."""
        return self._text

    def say(self, text: str) -> None:
        """Show ``text`` for a while; an empty text hides the card."""
        self._text = str(text or "").strip()
        if not self._text:
            self.clear()
            return
        self._fit()
        self.show()
        self.raise_()
        self.update()
        self._timer.start(self.SHOWN_MS)

    def clear(self) -> None:
        self._timer.stop()
        self._text = ""
        self.hide()

    def _font(self) -> QFont:
        font = QFont(self.font())
        font.setPixelSize(13)
        return font

    def _fit(self) -> None:
        parent = self.parentWidget()
        room = (parent.width() if parent is not None else self.MAX_WIDTH) - 2 * self.MARGIN
        width = max(160, min(self.MAX_WIDTH, room))
        words = QFontMetrics(self._font()).boundingRect(
            QRect(0, 0, width - 2 * self.PAD, 10000),
            int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft), self._text,
        )
        self.setFixedSize(width, words.height() + 2 * self.PAD)

    def place_in(self, width: int, height: int, avoid: QRect | None = None) -> None:
        """Sit at the top of a view of this size, in the middle; at the bottom when ``avoid`` is there."""
        if not self._text:
            return
        self._fit()
        x = max(self.MARGIN, (int(width) - self.width()) // 2)
        top = QRect(x, self.MARGIN, self.width(), self.height())
        if avoid is not None and top.intersects(avoid):
            top.moveTop(max(self.MARGIN, int(height) - self.height() - self.MARGIN))
        self.move(top.topLeft())

    def paintEvent(self, _event) -> None:  # noqa: N802 - Qt API
        if not self._text:
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        surface = QColor(theming.color(COLOR_SURFACE))
        surface.setAlpha(242)
        painter.setPen(QPen(QColor(theming.color(COLOR_BORDER)), 1.0))
        painter.setBrush(surface)
        painter.drawRoundedRect(card, 10, 10)
        painter.setFont(self._font())
        painter.setPen(QColor(theming.color(COLOR_TEXT)))
        painter.drawText(
            self.rect().adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD),
            int(Qt.TextFlag.TextWordWrap | Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            self._text,
        )
        painter.end()
