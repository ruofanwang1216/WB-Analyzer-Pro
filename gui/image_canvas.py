"""Zoomable image canvas with rectangular ROI drawing and lane overlays."""
from __future__ import annotations

from pathlib import Path
from math import atan2, degrees

import numpy as np
from PIL import Image
from PySide6.QtCore import (
    Qt, QCoreApplication, QEvent, QObject, QThread, Signal, Slot,
    QRectF, QPointF, QSizeF, QPoint,
)
from PySide6.QtGui import (
    QPixmap, QPen, QBrush, QColor, QPainter, QWheelEvent, QImage,
    QMouseEvent, QKeyEvent, QTransform,
)
from PySide6.QtWidgets import (
    QGraphicsTextItem,
    QGraphicsView, QGraphicsScene, QGraphicsPixmapItem,
    QGraphicsRectItem, QGraphicsItem, QGraphicsLineItem, QGraphicsSimpleTextItem,
)

from gui import theming
from gui.canvas_notice import CanvasNotice
from gui.lane_curve_inset import LaneCurveInset
from config.settings import (
    COLOR_ACCENT,
    COLOR_ACCENT_LIGHT,
    COLOR_ACCENT_TEXT,
    COLOR_BAND_ROI,
)
from core.image_transform import (
    GeometryTransform,
    ImageTransformParams,
    apply_geometry_to_display,
    auto_scale_range_16,
    default_display_params,
    display_histogram,
    saturated_mask,
    image_array_to_raw_luminance,
    image_array_to_uint16_luminance,
    transform_pixels_16_to_8,
)

# Image Lab paints saturated pixels pure red.
SATURATED_HIGHLIGHT_RGB = (255, 0, 0)
MAX_SATURATED_HIGHLIGHT_FRACTION = 0.25

_MAX_DESKEW_ANGLE_DEG = 45.0
_MAX_PREVIEW_EDGE_PX = 4096


def _readonly(array: np.ndarray) -> np.ndarray:
    """Return *array* as a read-only ndarray without copying when possible."""
    result = np.ascontiguousarray(np.asarray(array))
    result.setflags(write=False)
    return result


def _uncompressed_uint16_tiff_memmap(
    path: Path,
    image: Image.Image,
) -> np.ndarray | None:
    """Map a simple, contiguous uncompressed 16-bit grayscale TIFF.

    Pillow itself maps a subset of these files internally, but exporting that
    image through ``np.asarray`` materializes a bytes object.  Mapping the
    contiguous strip payload directly keeps the quantitative buffer zero-copy.
    TIFF layouts that are tiled, oriented, planar, compressed, or non-contiguous
    deliberately fall back to Pillow's fully-tested decoder.
    """
    if path.suffix.lower() not in {".tif", ".tiff"}:
        return None
    tags = getattr(image, "tag_v2", None)
    if tags is None or image.mode not in {"I;16", "I;16L", "I;16B"}:
        return None

    try:
        width, height = image.size
        bits = tags.get(258, (16,))
        if isinstance(bits, int):
            bits = (bits,)
        compression = int(tags.get(259, 1))
        samples_per_pixel = int(tags.get(277, 1))
        planar_configuration = int(tags.get(284, 1))
        orientation = int(tags.get(274, 1))
        sample_format = tags.get(339, (1,))
        if isinstance(sample_format, int):
            sample_format = (sample_format,)
        if (
            tuple(int(value) for value in bits) != (16,)
            or compression != 1
            or samples_per_pixel != 1
            or planar_configuration != 1
            or orientation != 1
            or tuple(int(value) for value in sample_format) != (1,)
            or tags.get(324) is not None  # tiled TIFF
        ):
            return None

        offsets = tags.get(273)
        byte_counts = tags.get(279)
        if isinstance(offsets, int):
            offsets = (offsets,)
        if isinstance(byte_counts, int):
            byte_counts = (byte_counts,)
        if not offsets or not byte_counts or len(offsets) != len(byte_counts):
            return None

        rows_per_strip = max(1, int(tags.get(278, height)))
        row_bytes = width * 2
        expected_offset = int(offsets[0])
        rows_remaining = height
        for offset, byte_count in zip(offsets, byte_counts):
            strip_rows = min(rows_per_strip, rows_remaining)
            expected_bytes = strip_rows * row_bytes
            if int(offset) != expected_offset or int(byte_count) < expected_bytes:
                return None
            expected_offset += expected_bytes
            rows_remaining -= strip_rows
        if rows_remaining != 0:
            return None

        endian = getattr(tags, "_endian", "<")
        dtype = np.dtype(">u2" if endian == ">" else "<u2")
        mapped = np.memmap(
            path,
            dtype=dtype,
            mode="r",
            offset=int(offsets[0]),
            shape=(height, width),
            order="C",
        )
        return _readonly(mapped)
    except (OSError, TypeError, ValueError, OverflowError):
        return None


def _preview_stride(width: int, height: int) -> int:
    return max(1, int(np.ceil(max(width, height) / _MAX_PREVIEW_EDGE_PX)))


def _render_default_preview(
    quantitative_pixels: np.ndarray,
    stride: int,
    params: ImageTransformParams,
) -> np.ndarray:
    sampled = quantitative_pixels[::stride, ::stride]
    display_source = image_array_to_uint16_luminance(sampled)
    return _readonly(transform_pixels_16_to_8(display_source, params))


class ImageLoadWorker(QObject):
    """Decode and prepare an image without touching GUI-owned Qt objects."""

    preview_ready = Signal(int, str, object)
    finished = Signal(int, str, object)
    error = Signal(int, str, str)
    cancelled = Signal(int)

    def __init__(self, request_id: int, path: str) -> None:
        super().__init__()
        self.request_id = request_id
        self.path = path
        self.failure_message: str | None = None

    def _interrupted(self) -> bool:
        return QThread.currentThread().isInterruptionRequested()

    @Slot()
    def run(self) -> None:
        path = Path(self.path)
        try:
            with Image.open(path) as image:
                width, height = image.size
                if width <= 0 or height <= 0:
                    raise ValueError(f"Image has invalid dimensions: {image.size}")
                stride = _preview_stride(width, height)
                quantitative = _uncompressed_uint16_tiff_memmap(path, image)

                if quantitative is not None:
                    default_params = default_display_params(image, quantitative)
                    preview = _render_default_preview(
                        quantitative, stride, default_params
                    )
                    self.preview_ready.emit(
                        self.request_id,
                        self.path,
                        {
                            "pixels": preview,
                            "raw_shape": (height, width),
                            "stride": stride,
                            "default_params": default_params,
                            "memory_mapped": True,
                        },
                    )
                    if self._interrupted():
                        self.cancelled.emit(self.request_id)
                        return
                    self.finished.emit(
                        self.request_id,
                        self.path,
                        {
                            "quantitative_pixels": quantitative,
                            "raw_shape": (height, width),
                            "stride": stride,
                            "default_params": default_params,
                            "memory_mapped": True,
                        },
                    )
                    return

                # Pillow is the compatibility decoder for compressed, tiled,
                # multichannel, or otherwise non-trivial TIFF layouts.  The
                # decoded source is retained only until native-depth scalar
                # quantitative pixels have been prepared.
                decoded = np.asarray(image)
                if decoded.ndim not in {2, 3} or decoded.size == 0:
                    raise ValueError(f"Unexpected image shape: {decoded.shape}")
                default_params = default_display_params(image, decoded)

                # Prepare and emit the sampled preview before the potentially
                # expensive full-resolution RGB -> luminance conversion.
                sampled_quantitative = image_array_to_raw_luminance(
                    decoded[::stride, ::stride]
                )
                preview = _render_default_preview(
                    sampled_quantitative, 1, default_params
                )
                self.preview_ready.emit(
                    self.request_id,
                    self.path,
                    {
                        "pixels": preview,
                        "raw_shape": (height, width),
                        "stride": stride,
                        "default_params": default_params,
                        "memory_mapped": False,
                    },
                )
                if self._interrupted():
                    self.cancelled.emit(self.request_id)
                    return

                quantitative = _readonly(
                    image_array_to_raw_luminance(decoded)
                )
                self.finished.emit(
                    self.request_id,
                    self.path,
                    {
                        "quantitative_pixels": quantitative,
                        "raw_shape": (height, width),
                        "stride": stride,
                        "default_params": default_params,
                        "memory_mapped": False,
                    },
                )
        except Exception as exc:
            self.failure_message = str(exc)
            self.error.emit(self.request_id, self.path, self.failure_message)


# Colours of the legend in the bar above the image: a band box and the
# strips its local background is read from.
BAND_BOX_HEX = "#E8A87C"
BACKGROUND_STRIP_RGB = (46, 184, 178)
BACKGROUND_STRIP_HEX = "#2EB8B2"


def _same_rect(one: QRectF, other: QRectF, *, within: float = 1e-3) -> bool:
    return all(abs(a - b) < within for a, b in zip(one.getRect(), other.getRect()))


def _place(rect: QRectF) -> tuple[int, int, int, int]:
    """Where a box is, on the whole pixels it is measured on."""
    return (
        round(rect.x()), round(rect.y()),
        max(1, round(rect.width())), max(1, round(rect.height())),
    )


class EditableBandRectItem(QGraphicsRectItem):
    _HANDLE_MARGIN = 5.0
    _MIN_SIZE = 4.0
    #: How many places a box remembers (see ``keep_group``): the first, where
    #: it was made, and the latest.
    _PLACES_KEPT = 16

    def __init__(self, rect: QRectF, image_rect: QRectF, notify_change, parent=None) -> None:
        super().__init__(QRectF(0, 0, rect.width(), rect.height()), parent)
        self.setPos(rect.topLeft())
        self.setAcceptHoverEvents(True)
        self.setZValue(11)

        self._image_rect = QRectF(image_rect)
        self._notify_change = notify_change
        self._editing_enabled = False
        self._active_handle: str | None = None
        self._start_scene_rect = QRectF()
        self._start_pos = QPointF()
        self._hover_cursor_shape: Qt.CursorShape | None = None
        self._band_seen = True
        self._limits_by_hand = False
        self._group_rows: tuple[float, float] | None = None
        # Where this box has been, and what its baseline was found on there.
        self._held_at: dict[tuple[int, int, int, int], tuple[float, float] | None] = {}
        # Where this box stood while another box of its row, the one the user
        # was resizing, was at a given place (see ``stood_when``).
        self._stood_at: dict[tuple[int, int, int, int], tuple[float, float, float, float]] = {}
        # The box as it was before the user's last own change of it, until the
        # row has followed (``ImageCanvas._equalize_selected_row_size``).
        self.changed_from: QRectF | None = None
        # "top" or "bottom" while the change of a drag of that edge is told on.
        self.dragged_edge: str | None = None

    def limits_by_hand(self) -> bool:
        """Whether the user set the top or bottom of this box (or drew it)."""
        return self._limits_by_hand

    def set_limits_by_hand(self, by_hand: bool) -> None:
        self._limits_by_hand = bool(by_hand)

    def group_rows(self) -> tuple[float, float] | None:
        """Top and bottom of the taller box the baseline of this box is found on.

        Kept for a box that Detect Band ended between two bands, and for a box
        the user shortened: the baseline stays under the whole group of bands,
        and the rows of the box are summed.  None for any other box.
        """
        return self._group_rows

    def set_group_rows(self, rows) -> None:
        try:
            top, bottom = float(rows[0]), float(rows[1])
        except (TypeError, ValueError, IndexError):
            self._group_rows = None
            return
        self._group_rows = (top, bottom) if bottom > top else None

    def keep_group(self, before: QRectF, *, resized: bool, with_its_row: bool = False) -> None:
        """The box was moved or resized by hand: what its baseline is found on follows.

        A box that comes back to a place where it has been gets back what it
        had there.  So an edit that is taken back by hand (an edge dragged out
        and back, a box moved away and back) leaves no trace in the numbers.
        Without that, the taller box of the way there counted as "the box as
        it was" for a box made lower again, and the box and its row read a
        little differently than before the edit.

        ``with_its_row``: the box was not changed itself, it followed another
        box of its row.
        """
        from core.measure import group_after_edit

        if not with_its_row:
            self.changed_from = QRectF(before)
        now = self.scene_rect()
        self._remember_place(before, self._group_rows)
        here = _place(now)
        if here in self._held_at:
            self._group_rows = self._held_at[here]
            return
        self._group_rows = group_after_edit(
            (before.top(), before.bottom()), self._group_rows, (now.top(), now.bottom()),
            resized=resized,
        )

    def _remember_place(self, rect: QRectF, group: tuple[float, float] | None) -> None:
        place = _place(rect)
        self._held_at.pop(place, None)
        self._held_at[place] = group
        while len(self._held_at) > self._PLACES_KEPT:
            # The oldest goes, but never the first: where the box was made.
            del self._held_at[list(self._held_at)[1]]

    def stood_when(self, place: tuple[int, int, int, int]) -> QRectF | None:
        """Where this box stood while the resized box of its row was at ``place``."""
        stood = self._stood_at.get(place)
        return QRectF(*stood) if stood is not None else None

    def remember_standing(self, place: tuple[int, int, int, int], rect: QRectF) -> None:
        """This box stood at ``rect`` while the resized box of its row was at ``place``."""
        self._stood_at.pop(place, None)
        self._stood_at[place] = (rect.x(), rect.y(), rect.width(), rect.height())
        while len(self._stood_at) > self._PLACES_KEPT:
            # As in ``_remember_place``: the oldest goes, but never the first.
            del self._stood_at[list(self._stood_at)[1]]

    def held_places(self) -> str:
        """Where the box has been and what it had there, as text (kept with the box).

        ``x,y,width,height:top,bottom`` for each place, ``;`` between them;
        nothing after the colon where the baseline was found on the box itself.
        After a ``|``, where the box stood for a place of the resized box of
        its row: ``x,y,width,height>x,y,width,height``.  Empty for a box that
        was never moved or resized.
        """
        own = ";".join(
            "{},{},{},{}:{}".format(*place, "" if group is None else f"{group[0]:g},{group[1]:g}")
            for place, group in self._held_at.items()
        )
        followed = ";".join(
            "{},{},{},{}>{}".format(*place, ",".join(repr(round(value, 4)) for value in stood))
            for place, stood in self._stood_at.items()
        )
        return f"{own}|{followed}" if followed else own

    def set_held_places(self, text) -> None:
        own, _bar, followed = str(text or "").partition("|")
        self._held_at = {}
        for entry in own.split(";"):
            try:
                where, _colon, rows = entry.partition(":")
                x, y, width, height = (int(value) for value in where.split(","))
                group = tuple(float(value) for value in rows.split(",")) if rows else None
            except ValueError:
                continue
            if group is None or (len(group) == 2 and group[1] > group[0]):
                self._held_at[(x, y, width, height)] = group
        self._stood_at = {}
        for entry in followed.split(";"):
            try:
                where, _arrow, stood = entry.partition(">")
                x, y, width, height = (int(value) for value in where.split(","))
                left, top, wide, high = (float(value) for value in stood.split(","))
            except ValueError:
                continue
            if wide > 0 and high > 0:
                self._stood_at[(x, y, width, height)] = (left, top, wide, high)

    def set_band_seen(self, seen: bool) -> None:
        """False draws the box dashed: no band stands out of the background in it."""
        if self._band_seen != bool(seen):
            self._band_seen = bool(seen)
            self.update()

    def band_seen(self) -> bool:
        return self._band_seen

    def set_editing_enabled(self, enabled: bool) -> None:
        self._editing_enabled = enabled
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, enabled)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, enabled)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, enabled)
        if not enabled:
            self.setSelected(False)
            self._apply_hover_cursor(None)
        self.update()

    def scene_rect(self) -> QRectF:
        return QRectF(self.pos().x(), self.pos().y(), self.rect().width(), self.rect().height())

    def _handle_for_pos(self, pos: QPointF) -> str | None:
        if not self._editing_enabled:
            return None

        rect = self.rect()
        # The grab zone is a few *screen* pixels wide and never more than a
        # quarter of the box, so the middle of even a small box always moves
        # the whole box instead of resizing it.
        zoom = 1.0
        scene = self.scene()
        if scene is not None and scene.views():
            zoom = max(1e-6, abs(scene.views()[0].transform().m11()))
        margin_x = min(self._HANDLE_MARGIN / zoom, rect.width() * 0.2)
        margin_y = min(self._HANDLE_MARGIN / zoom, rect.height() * 0.2)
        left = abs(pos.x() - rect.left()) <= margin_x
        right = abs(pos.x() - rect.right()) <= margin_x
        top = abs(pos.y() - rect.top()) <= margin_y
        bottom = abs(pos.y() - rect.bottom()) <= margin_y

        if left and top:
            return "top_left"
        if right and top:
            return "top_right"
        if left and bottom:
            return "bottom_left"
        if right and bottom:
            return "bottom_right"
        if left:
            return "left"
        if right:
            return "right"
        if top:
            return "top"
        if bottom:
            return "bottom"
        return None

    def _cursor_for_handle(self, handle: str | None) -> Qt.CursorShape:
        # Only cursors backed by a native macOS cursor are used here.  Qt draws
        # the diagonal-resize and four-arrow cursors from bitmaps, and building
        # those while hovering crashed the app inside CoreGraphics on macOS.
        if handle in {"top_left", "bottom_right", "top_right", "bottom_left"}:
            return Qt.CursorShape.CrossCursor
        if handle in {"left", "right"}:
            return Qt.CursorShape.SplitHCursor
        if handle in {"top", "bottom"}:
            return Qt.CursorShape.SplitVCursor
        return Qt.CursorShape.OpenHandCursor

    def _apply_hover_cursor(self, shape: Qt.CursorShape | None) -> None:
        """Change the cursor only when it actually differs from the current one."""
        if shape == self._hover_cursor_shape:
            return
        self._hover_cursor_shape = shape
        if shape is None:
            self.unsetCursor()
        else:
            self.setCursor(shape)

    def hoverMoveEvent(self, event) -> None:
        if self._editing_enabled:
            self._apply_hover_cursor(self._cursor_for_handle(self._handle_for_pos(event.pos())))
        super().hoverMoveEvent(event)

    def hoverLeaveEvent(self, event) -> None:
        if self._editing_enabled and self._active_handle is None:
            self._apply_hover_cursor(None)
        super().hoverLeaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if not self._editing_enabled:
            event.ignore()
            return

        self._active_handle = self._handle_for_pos(event.pos())
        self._start_scene_rect = self.scene_rect()
        self._start_pos = QPointF(self.pos())
        if self._active_handle is not None:
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._active_handle is None:
            super().mouseMoveEvent(event)
            return

        delta = event.scenePos() - event.buttonDownScenePos(Qt.MouseButton.LeftButton)
        rect = QRectF(self._start_scene_rect)
        if "left" in self._active_handle:
            rect.setLeft(rect.left() + delta.x())
        if "right" in self._active_handle:
            rect.setRight(rect.right() + delta.x())
        if "top" in self._active_handle:
            rect.setTop(rect.top() + delta.y())
        if "bottom" in self._active_handle:
            rect.setBottom(rect.bottom() + delta.y())
        self._set_scene_rect(rect.normalized())
        event.accept()

    def mouseReleaseEvent(self, event) -> None:
        moved = self.pos() != self._start_pos
        if self._active_handle is not None:
            start, now = self._start_scene_rect, self.scene_rect()
            if ("top" in self._active_handle or "bottom" in self._active_handle) and (
                abs(now.top() - start.top()) > 1e-6 or abs(now.bottom() - start.bottom()) > 1e-6
            ):
                # The user chose where the band begins and ends.
                self._limits_by_hand = True
            self.keep_group(start, resized=True)
            self._active_handle = None
            # Which of the top and bottom edge was dragged (the row follows
            # with the same edge, see ``_equalize_selected_row_size``).
            self.dragged_edge = (
                "top" if abs(now.top() - start.top()) > 1e-6
                else "bottom" if abs(now.bottom() - start.bottom()) > 1e-6
                else None
            )
            try:
                self._notify_change()
            finally:
                self.dragged_edge = None
            event.accept()
            return

        super().mouseReleaseEvent(event)
        if moved:
            size = self.rect().size()
            self.keep_group(
                QRectF(self._start_pos.x(), self._start_pos.y(), size.width(), size.height()),
                resized=False,
            )
            self._notify_change()

    def _set_scene_rect(self, rect: QRectF) -> None:
        bounded = QRectF(rect)
        bounded.setWidth(max(self._MIN_SIZE, bounded.width()))
        bounded.setHeight(max(self._MIN_SIZE, bounded.height()))

        if bounded.left() < self._image_rect.left():
            bounded.moveLeft(self._image_rect.left())
        if bounded.top() < self._image_rect.top():
            bounded.moveTop(self._image_rect.top())
        if bounded.right() > self._image_rect.right():
            bounded.moveRight(self._image_rect.right())
        if bounded.bottom() > self._image_rect.bottom():
            bounded.moveBottom(self._image_rect.bottom())

        bounded.setWidth(min(bounded.width(), self._image_rect.width()))
        bounded.setHeight(min(bounded.height(), self._image_rect.height()))

        self.prepareGeometryChange()
        self.setPos(bounded.topLeft())
        self.setRect(0, 0, bounded.width(), bounded.height())
        self.update()

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self._editing_enabled and self.scene():
            rect = self.scene_rect()
            proposed = QPointF(value)
            max_x = self._image_rect.right() - rect.width()
            max_y = self._image_rect.bottom() - rect.height()
            return QPointF(
                max(self._image_rect.left(), min(max_x, proposed.x())),
                max(self._image_rect.top(), min(max_y, proposed.y())),
            )
        return super().itemChange(change, value)

    def paint(self, painter: QPainter, option, widget=None) -> None:
        rect = self.rect()
        # Cosmetic pen: a constant thin outline on screen, so the frame does
        # not hide the band edges on small (low-resolution) blots.
        selected = self._editing_enabled and self.isSelected()
        # A box in which no band is seen is drawn dashed and left unfilled.
        style = Qt.PenStyle.SolidLine if self._band_seen else Qt.PenStyle.DashLine
        pen = QPen(QColor("#D9773C" if selected else "#E8A87C"), 2.0 if selected else 1.5, style)
        pen.setCosmetic(True)
        pen.setJoinStyle(Qt.PenJoinStyle.MiterJoin)
        painter.setPen(pen)
        painter.setBrush(
            QBrush(QColor(232, 168, 124, 30)) if self._band_seen else Qt.BrushStyle.NoBrush
        )
        painter.drawRect(rect)

        center_pen = QPen(QColor(140, 79, 33, 160), 1, Qt.PenStyle.SolidLine)
        center_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        center_pen.setCosmetic(True)
        painter.setPen(center_pen)
        center_y = rect.center().y()
        painter.drawLine(QPointF(rect.left() + 2, center_y), QPointF(rect.right() - 2, center_y))

        if self._editing_enabled and self.isSelected():
            handle_pen = QPen(QColor(COLOR_ACCENT_TEXT), 1, Qt.PenStyle.SolidLine)
            painter.setPen(handle_pen)
            painter.setBrush(QBrush(QColor(COLOR_ACCENT_LIGHT)))
            for handle in self._handle_rects():
                painter.drawRect(handle)

    def _handle_rects(self) -> list[QRectF]:
        rect = self.rect()
        zoom = 1.0
        scene = self.scene()
        if scene is not None and scene.views():
            zoom = max(1e-6, abs(scene.views()[0].transform().m11()))
        size = min(6.0 / zoom, rect.width() * 0.2, rect.height() * 0.2)
        half = size / 2.0
        points = [
            rect.topLeft(),
            QPointF(rect.center().x(), rect.top()),
            rect.topRight(),
            QPointF(rect.left(), rect.center().y()),
            QPointF(rect.right(), rect.center().y()),
            rect.bottomLeft(),
            QPointF(rect.center().x(), rect.bottom()),
            rect.bottomRight(),
        ]
        return [QRectF(point.x() - half, point.y() - half, size, size) for point in points]


# A rotated preview is rendered 3x finer than the source so that it looks the
# same as the unrotated preview (see ``apply_geometry_to_display``); this caps
# the longest side of that render.  Larger previews are rotated at 1x.
_MAX_SUPERSAMPLED_PREVIEW_SIDE = 2400
_ROTATION_SUPERSAMPLE = 3


class ImageCanvas(QGraphicsView):
    """
    Displays a WB image with zoom/pan, a drawn region and editable band boxes.

    Left-click + drag  → draw a region; the main window finds the bands in it.
    Drag a band box    → move it; drag an edge to resize it.
    Space + drag       → pan the view.
    Scroll wheel       → zoom (anchored at cursor).
    """

    roi_changed = Signal(QRectF)         # a region was drawn
    auto_rois_changed = Signal(list)     # edited auto detections
    panel_interacted = Signal()          # click/wheel/pan interaction for panel activation
    image_preview_ready = Signal(str)
    image_load_finished = Signal(str)
    image_load_failed = Signal(str, str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._scene = QGraphicsScene(self)
        self.setScene(self._scene)

        self._pixmap_item: QGraphicsPixmapItem | None = None
        self._pixmap_original_size: QSizeF | None = None  # Original image size before any scaling
        self._raw_quantification_pixels: np.ndarray | None = None
        self._display_source_pixels: np.ndarray | None = None
        self._raw_image_shape: tuple[int, int] | None = None
        self._display_preview_stride = 1
        self._image_memory_mapped = False
        self._image_load_request_id = 0
        self._image_load_jobs: dict[int, tuple[QThread, ImageLoadWorker]] = {}
        self._pending_image_load_results: dict[int, tuple[str, str, str | None]] = {}
        self._image_loading = False
        self._loading_item: QGraphicsSimpleTextItem | None = None
        self._geometry_transform = GeometryTransform()
        self._image_default_transform_params = self._default_image_transform_params()
        self._image_transform_params = self._image_default_transform_params
        self._display_stats_cache = None
        # A view option, like Image Lab's: it survives loading another image.
        self._highlight_saturated = True
        self._roi_item: QGraphicsRectItem | None = None
        self._lane_items: list[QGraphicsItem] = []
        self._auto_band_items: list[EditableBandRectItem] = []
        self._auto_band_labels: list[QGraphicsItem] = []
        self._auto_lane_frames: list[dict] = []
        self._final_crop_item: QGraphicsRectItem | None = None
        self._auto_edit_enabled = False
        # Quantify review: boxes are editable, a small drag adds one box and
        # a large drag asks for the bands inside it to be detected.
        self._quant_auto_review = False
        self._same_size_rows = True
        self._auto_bg_strip_items: list[QGraphicsRectItem] = []
        self._bg_strips_visible = True
        # Where the baseline of each box ends, as measured: (box, first row,
        # last row) per box.  None: the background is read from the strips.
        self._auto_band_baselines: list[tuple[tuple, int, int]] | None = []
        self._auto_band_divides: list[tuple[tuple, list[int]]] = []
        # The lane curve of each box, as measured (``core.measure.lane_curve``):
        # shown for the box that is clicked.
        self._auto_band_curves: list[tuple[tuple, dict]] = []
        self._auto_baseline_items: list = []
        self._auto_quiet_lanes = False
        self._rotation_mode = False
        self._rotation_dragging = False
        self._rotation_angle_deg = 0.0
        self._rotation_center = QPointF()
        self._rotation_h_line: QGraphicsLineItem | None = None
        self._rotation_v_line: QGraphicsLineItem | None = None
        self._rotation_angle_label: QGraphicsSimpleTextItem | None = None
        self._rotation_drag_start_mouse_angle_deg: float | None = None
        self._rotation_drag_start_crosshair_angle_deg: float = 0.0

        # ROI drawing state
        self._drawing = False
        self._draw_start = QPointF()
        self._right_panning = False
        self._pan_last_pos = QPoint()
        self._fixed_roi_enabled = False
        self._fixed_roi_size: QSizeF | None = None
        self._fixed_roi_viewport_size: QSizeF | None = None
        self._moving_fixed_roi = False
        self._fixed_roi_move_offset = QPointF()
        self._crop_box_only = False

        # High-quality rendering for both shapes and pixmaps
        self.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        self.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setResizeAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setDragMode(QGraphicsView.DragMode.NoDrag)
        self.setBackgroundBrush(theming.color(theming.WELL_SOURCE))
        theming.on_change(self._apply_theme_background)
        self.setMouseTracking(True)
        self.setFrameShape(QGraphicsView.Shape.NoFrame)
        # The baseline of a box is shown where the box is clicked: its two
        # ends on the image, and its lane curve on a card in the corner.
        self._lane_curve_inset = LaneCurveInset(self, line_rgb=BACKGROUND_STRIP_RGB)
        # What Detect Band did with a dragged region, said over the image.
        self._notice = CanvasNotice(self)
        self._scene.selectionChanged.connect(self._on_band_selection_changed)

    def resizeEvent(self, event) -> None:  # noqa: N802 - Qt API
        super().resizeEvent(event)
        self._place_lane_curve_inset()

    def _apply_theme_background(self) -> None:
        self.setBackgroundBrush(theming.color(theming.WELL_SOURCE))
        self.viewport().update()

    # ── Public API ─────────────────────────────────────────────────────────────

    @staticmethod
    def _default_image_transform_params() -> ImageTransformParams:
        # Bio-Rad/Image Lab-style WB viewing usually presents bright signal as
        # dark bands on a light background. This affects display only.
        return ImageTransformParams(inverted=True)

    def _reset_image_state(self) -> None:
        self._scene.clear()
        self._pixmap_item = None
        self._pixmap_original_size = None
        self._raw_quantification_pixels = None
        self._display_source_pixels = None
        self._raw_image_shape = None
        self._display_preview_stride = 1
        self._image_memory_mapped = False
        self._loading_item = None
        self._geometry_transform = GeometryTransform()
        self._image_default_transform_params = self._default_image_transform_params()
        self._image_transform_params = self._image_default_transform_params
        self._display_stats_cache = None
        self._roi_item = None
        self._lane_items.clear()
        self._auto_band_items.clear()
        self._auto_band_labels.clear()
        self._auto_lane_frames.clear()
        self._final_crop_item = None
        self._quant_auto_review = False
        self._auto_bg_strip_items = []
        self._auto_edit_enabled = False
        self._rotation_mode = False
        self._rotation_dragging = False
        self._rotation_angle_deg = 0.0
        self._rotation_center = QPointF()
        self._rotation_h_line = None
        self._rotation_v_line = None
        self._rotation_angle_label = None
        self._rotation_drag_start_mouse_angle_deg = None
        self._rotation_drag_start_crosshair_angle_deg = 0.0
        self._fixed_roi_enabled = False
        self._fixed_roi_size = None
        self._fixed_roi_viewport_size = None
        self._moving_fixed_roi = False

    def _show_loading_state(self, message: str) -> None:
        if self._loading_item is not None and self._loading_item.scene() is self._scene:
            self._loading_item.setText(message)
            return
        if self._pixmap_item is None:
            width = max(320, self.viewport().width())
            height = max(180, self.viewport().height())
            self._scene.setSceneRect(0, 0, width, height)
            position = QPointF(width / 2.0, height / 2.0)
        else:
            position = self._pixmap_item.sceneBoundingRect().center()
        item = self._scene.addSimpleText(message)
        item.setBrush(QBrush(QColor("#385161")))
        font = item.font()
        font.setBold(True)
        font.setPointSize(10)
        item.setFont(font)
        item.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        bounds = item.boundingRect()
        item.setPos(position.x() - bounds.width() / 2.0, position.y() - bounds.height() / 2.0)
        item.setZValue(10000)
        self._loading_item = item

    def load_image(self, path: str | Path) -> int:
        """Start two-stage image loading and return the request identifier.

        TIFF decode, native-depth quantitative data, and the sampled preview
        are prepared by :class:`ImageLoadWorker`.  This method returns before
        decoding finishes; only QPixmap creation and scene updates run here on
        the GUI thread.
        """
        normalized_path = str(Path(path).expanduser().resolve())
        if not Path(normalized_path).is_file():
            raise FileNotFoundError(normalized_path)

        self.cancel_image_load(wait=False)
        self._image_load_request_id += 1
        request_id = self._image_load_request_id
        self._reset_image_state()
        self._image_loading = True
        self._show_loading_state("Loading image…")

        thread = QThread(self)
        thread.setProperty("image_load_request_id", request_id)
        worker = ImageLoadWorker(request_id, normalized_path)
        worker.moveToThread(thread)
        self._image_load_jobs[request_id] = (thread, worker)

        thread.started.connect(worker.run)
        worker.preview_ready.connect(self._on_image_preview_ready)
        worker.finished.connect(self._on_image_load_finished)
        worker.error.connect(self._on_image_load_error)
        worker.cancelled.connect(self._on_image_load_cancelled)
        # The worker is not deleted in its own thread (no ``deleteLater``): it
        # is let go in ``_on_image_load_thread_destroyed``, in the thread of
        # the window, once its thread has ended.  Deleted in its own thread it
        # held one of Qt's signal locks while it waited for Python's lock; the
        # window, holding Python's lock, at times waited for that same signal
        # lock, and the app stood still for good.
        for terminal_signal in (worker.finished, worker.error, worker.cancelled):
            terminal_signal.connect(thread.quit, Qt.ConnectionType.DirectConnection)
        thread.finished.connect(thread.deleteLater)
        thread.destroyed.connect(self._on_image_load_thread_destroyed)
        thread.start()
        return request_id

    def load_image_blocking(self, path: str | Path) -> None:
        """Synchronous compatibility helper for scripts and deterministic tests."""
        normalized_path = str(Path(path).expanduser().resolve())
        if not Path(normalized_path).is_file():
            raise FileNotFoundError(normalized_path)
        self.cancel_image_load(wait=True)
        self._image_load_request_id += 1
        request_id = self._image_load_request_id
        self._reset_image_state()
        self._image_loading = True
        self._show_loading_state("Loading image…")
        worker = ImageLoadWorker(request_id, normalized_path)
        worker.preview_ready.connect(self._on_image_preview_ready)
        worker.finished.connect(self._on_image_load_finished)
        worker.error.connect(self._on_image_load_error)
        worker.run()
        if worker.failure_message is not None:
            raise ValueError(worker.failure_message)

    @Slot(int, str, object)
    def _on_image_preview_ready(self, request_id: int, path: str, payload: object) -> None:
        if request_id != self._image_load_request_id or not isinstance(payload, dict):
            return
        preview = np.asarray(payload["pixels"], dtype=np.uint8)
        height, width = payload["raw_shape"]
        self._raw_image_shape = (int(height), int(width))
        self._display_preview_stride = int(payload["stride"])
        self._image_default_transform_params = payload["default_params"]
        self._image_transform_params = self._image_default_transform_params
        self._image_memory_mapped = bool(payload["memory_mapped"])

        pixmap = self._pixmap_from_display_pixels(preview)
        if pixmap.isNull():
            self._on_image_load_error(request_id, path, f"Could not load image: {path}")
            return
        self._scene.clear()
        self._loading_item = None
        self._pixmap_item = QGraphicsPixmapItem(pixmap)
        self._pixmap_item.setTransformationMode(Qt.TransformationMode.SmoothTransformation)
        self._scene.addItem(self._pixmap_item)
        self._update_pixmap_scene_geometry()
        self.resetTransform()
        self.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)
        self._show_loading_state("Loading full-resolution data…")
        self.image_preview_ready.emit(path)

    @Slot(int, str, object)
    def _on_image_load_finished(self, request_id: int, path: str, payload: object) -> None:
        if request_id != self._image_load_request_id or not isinstance(payload, dict):
            return
        quantitative = _readonly(payload["quantitative_pixels"])
        self._raw_quantification_pixels = quantitative
        # Presentation conversion is now performed only on the sampled view;
        # retaining a separate full-resolution uint16 display buffer is wasteful.
        self._display_source_pixels = quantitative
        self._display_stats_cache = None
        height, width = payload["raw_shape"]
        self._raw_image_shape = (int(height), int(width))
        self._display_preview_stride = int(payload["stride"])
        self._image_memory_mapped = bool(payload["memory_mapped"])
        if self._highlight_saturated and self._pixmap_item is not None:
            # The quick preview is plain grey; add the saturation highlight
            # now that the full data is here.
            highlighted = self._with_saturation_highlight_for_current()
            if highlighted is not None:
                self._pixmap_item.setPixmap(highlighted)
        if self._loading_item is not None and self._loading_item.scene() is self._scene:
            self._scene.removeItem(self._loading_item)
        self._loading_item = None
        if request_id in self._image_load_jobs:
            self._pending_image_load_results[request_id] = ("finished", path, None)
        else:
            self._image_loading = False
            self.image_load_finished.emit(path)

    @Slot(int, str, str)
    def _on_image_load_error(self, request_id: int, path: str, message: str) -> None:
        if request_id != self._image_load_request_id:
            return
        self._reset_image_state()
        self._show_loading_state("Image load failed")
        if request_id in self._image_load_jobs:
            self._pending_image_load_results[request_id] = ("failed", path, message)
        else:
            self._image_loading = False
            self.image_load_failed.emit(path, message)

    @Slot(int)
    def _on_image_load_cancelled(self, request_id: int) -> None:
        if request_id == self._image_load_request_id:
            self._image_loading = False

    @Slot(QObject)
    def _on_image_load_thread_destroyed(self, thread_object: QObject | None = None) -> None:
        if thread_object is None:
            return
        request_id = int(thread_object.property("image_load_request_id") or -1)
        self._image_load_jobs.pop(request_id, None)
        result = self._pending_image_load_results.pop(request_id, None)
        if request_id != self._image_load_request_id or result is None:
            return
        self._image_loading = False
        status, path, message = result
        if status == "finished":
            self.image_load_finished.emit(path)
        else:
            self.image_load_failed.emit(path, message or "Unknown image load error")

    def cancel_image_load(self, *, wait: bool = False) -> None:
        for thread, _worker in tuple(self._image_load_jobs.values()):
            if thread.isRunning():
                thread.requestInterruption()
        if wait:
            for thread, _worker in tuple(self._image_load_jobs.values()):
                if thread.isRunning():
                    thread.wait()
                # ``wait`` does not run the GUI event queue, so explicitly
                # finish deferred QThread deletion before a canvas/window can
                # be destroyed. This prevents stale QObject ownership during
                # fast close/reload paths.
                thread.deleteLater()
                QCoreApplication.sendPostedEvents(
                    thread, QEvent.Type.DeferredDelete
                )

    def clear_image(self) -> None:
        self.cancel_image_load(wait=False)
        self._image_load_request_id += 1
        self._image_loading = False
        self._reset_image_state()

    def is_loading(self) -> bool:
        return self._image_loading

    def is_memory_mapped(self) -> bool:
        return self._image_memory_mapped

    def has_image_transform_source(self) -> bool:
        return self._display_source_pixels is not None

    def default_image_transform_params(self) -> ImageTransformParams:
        """The display settings the current image opened with (what Reset restores)."""
        return self._image_default_transform_params

    def get_image_transform_params(self) -> ImageTransformParams:
        return self._image_transform_params

    def set_image_transform_params(self, params: ImageTransformParams) -> None:
        """Apply display-only transform parameters without changing ROI geometry."""
        self._image_transform_params = params.sanitized()
        if self._pixmap_item is None or self._display_source_pixels is None:
            return
        self._pixmap_item.setPixmap(self._make_display_pixmap())
        self._update_pixmap_scene_geometry()

    def has_quantitative_image_transform(self) -> bool:
        """Compatibility API: display transforms are never quantitative."""
        return False

    def current_display_pixels(self, *, supersample: int = 1) -> np.ndarray | None:
        if self._display_source_pixels is None:
            return None
        preview_source = self._display_source_pixels[
            ::self._display_preview_stride,
            ::self._display_preview_stride,
        ]
        preview_source = image_array_to_uint16_luminance(preview_source)
        toned = transform_pixels_16_to_8(
            preview_source,
            self._image_transform_params,
        )
        return apply_geometry_to_display(
            toned, self._geometry_transform, scale=supersample
        )

    def _rotation_supersample(self) -> int:
        """Finer render grid for a rotated preview, bounded by its size."""
        if self._raw_image_shape is None or self._geometry_transform.is_axis_aligned():
            return 1
        longest = max(self._raw_image_shape) / max(1, self._display_preview_stride)
        if longest * _ROTATION_SUPERSAMPLE <= _MAX_SUPERSAMPLED_PREVIEW_SIDE:
            return _ROTATION_SUPERSAMPLE
        return 1

    def raw_pixels_for_estimation(self) -> np.ndarray | None:
        """Read-only view of the raw pixels for measurements that copy nothing."""
        return self._raw_quantification_pixels

    def current_analysis_pixels(self) -> np.ndarray | None:
        """Return a safe copy of native-depth raw quantification pixels."""
        if self._raw_quantification_pixels is None:
            return None
        return self._raw_quantification_pixels.copy()

    def get_geometry_transform(self) -> GeometryTransform:
        return self._geometry_transform

    def set_geometry_transform(self, transform: GeometryTransform) -> None:
        """Apply non-destructive presentation geometry to the preview only."""
        self._geometry_transform = transform.sanitized()
        if self._pixmap_item is None or self._display_source_pixels is None:
            return
        pixmap = self._make_display_pixmap()
        self._pixmap_item.setPixmap(pixmap)
        self._update_pixmap_scene_geometry()

    def raw_image_size(self) -> QSizeF | None:
        if self._raw_image_shape is None:
            return None
        height, width = self._raw_image_shape
        return QSizeF(width, height)

    def map_canvas_points_to_raw(self, points: np.ndarray) -> np.ndarray:
        size = self.raw_image_size()
        if size is None:
            raise ValueError("No raw image is loaded.")
        return self._geometry_transform.map_points_to_raw(
            points, int(size.width()), int(size.height())
        )

    def map_raw_points_to_canvas(self, points: np.ndarray) -> np.ndarray:
        size = self.raw_image_size()
        if size is None:
            raise ValueError("No raw image is loaded.")
        return self._geometry_transform.map_points_to_canvas(
            points, int(size.width()), int(size.height())
        )

    def map_canvas_roi_to_raw(self, roi) -> dict:
        """Inverse-map a Canvas rectangle/polygon to a raw-image polygon."""
        metadata: dict = {}
        if isinstance(roi, dict):
            metadata = {
                key: value
                for key, value in roi.items()
                if key not in {"x", "y", "width", "height", "w", "h", "points"}
            }
            if "points" in roi:
                canvas_points = np.asarray(
                    [
                        (point["x"], point["y"]) if isinstance(point, dict) else point
                        for point in roi["points"]
                    ],
                    dtype=np.float64,
                )
            else:
                x = float(roi.get("x", 0.0))
                y = float(roi.get("y", 0.0))
                width = float(roi.get("width", roi.get("w", 1.0)))
                height = float(roi.get("height", roi.get("h", 1.0)))
                canvas_points = np.array(
                    ((x, y), (x + width, y), (x + width, y + height), (x, y + height)),
                    dtype=np.float64,
                )
        else:
            x, y = float(roi.x()), float(roi.y())
            width, height = float(roi.width()), float(roi.height())
            canvas_points = np.array(
                ((x, y), (x + width, y), (x + width, y + height), (x, y + height)),
                dtype=np.float64,
            )
        raw_points = self.map_canvas_points_to_raw(canvas_points)
        return {
            **metadata,
            "points": [
                {"x": float(point[0]), "y": float(point[1])}
                for point in raw_points
            ],
        }

    def map_canvas_rois_to_raw(self, rois: list) -> list[dict]:
        return [self.map_canvas_roi_to_raw(roi) for roi in rois]

    def reset_image_transform(self) -> ImageTransformParams:
        params = self._image_default_transform_params
        self.set_image_transform_params(params)
        return params

    def _sampled_display_source_16(self) -> np.ndarray | None:
        """16-bit luminance of the preview-resolution source, or None."""
        if self._display_source_pixels is None:
            return None
        sampled = self._display_source_pixels[
            ::self._display_preview_stride,
            ::self._display_preview_stride,
        ]
        return image_array_to_uint16_luminance(sampled)

    def display_statistics(self) -> dict | None:
        """Histogram and value range of the image, on the 16-bit display scale.

        ``saturated`` is the share of pixels at the top of the pixel type.
        The result is cached until another image is loaded.
        """
        if self._display_stats_cache is not None:
            return self._display_stats_cache
        source = self._sampled_display_source_16()
        if source is None or source.size == 0:
            return None
        counts, data_min, data_max = display_histogram(source, bins=256)
        raw_sample = self._display_source_pixels[
            ::self._display_preview_stride,
            ::self._display_preview_stride,
        ]
        self._display_stats_cache = {
            "histogram": counts,
            "min": data_min,
            "max": data_max,
            "saturated": float(np.count_nonzero(saturated_mask(raw_sample))) / source.size,
        }
        return self._display_stats_cache

    def highlight_saturated(self) -> bool:
        return self._highlight_saturated

    def set_highlight_saturated(self, enabled: bool) -> None:
        """Paint saturated pixels red in the preview (never in exports)."""
        enabled = bool(enabled)
        if enabled == self._highlight_saturated:
            return
        self._highlight_saturated = enabled
        if self._pixmap_item is None or self._display_source_pixels is None:
            return
        self._pixmap_item.setPixmap(self._make_display_pixmap())
        self._update_pixmap_scene_geometry()

    def auto_scale_image_transform(self) -> ImageTransformParams:
        """Image Lab "Auto Scale": clip 0.1 % of the pixels at each end."""
        if self._display_source_pixels is None:
            params = self._image_default_transform_params
        else:
            source = self._display_source_pixels
            if source.dtype == np.uint8 and source.ndim == 2:
                low, high = auto_scale_range_16(source)
                low *= 257
                high *= 257
            else:
                low, high = auto_scale_range_16(
                    image_array_to_uint16_luminance(source)
                )
            params = ImageTransformParams(
                low=low,
                high=high,
                gamma=self._image_transform_params.gamma,
                inverted=self._image_transform_params.inverted,
            )
        self.set_image_transform_params(params)
        return params

    def _make_display_pixmap(self) -> QPixmap:
        supersample = self._rotation_supersample()
        display = self.current_display_pixels(supersample=supersample)
        if display is None:
            return QPixmap()
        if self._highlight_saturated:
            highlighted = self._with_saturation_highlight(display, supersample)
            if highlighted is not None:
                return highlighted
        return self._pixmap_from_display_pixels(display)

    def _with_saturation_highlight_for_current(self) -> QPixmap | None:
        supersample = self._rotation_supersample()
        display = self.current_display_pixels(supersample=supersample)
        if display is None:
            return None
        return self._with_saturation_highlight(display, supersample)

    def _with_saturation_highlight(
        self, display: np.ndarray, supersample: int = 1
    ) -> QPixmap | None:
        """Return the preview with saturated pixels in red, or None if there are none."""
        if self._display_source_pixels is None:
            return None
        mask = saturated_mask(
            self._display_source_pixels[
                ::self._display_preview_stride,
                ::self._display_preview_stride,
            ]
        )
        # Only raw 16-bit signal can be "saturated".  When a large share of the
        # image sits at the ceiling it is a display-ready picture with a
        # white or black background, not blown-out bands.
        if (
            self._display_source_pixels.dtype.itemsize != 2
            or not mask.any()
            or mask.mean() > MAX_SATURATED_HIGHLIGHT_FRACTION
        ):
            return None
        if not self._geometry_transform.is_identity():
            mask_image = np.zeros(mask.shape, dtype=np.uint8)
            mask_image[mask] = 255
            # A black frame keeps the fill colour of the rotated mask at zero.
            mask_image[0, :] = mask_image[-1, :] = 0
            mask_image[:, 0] = mask_image[:, -1] = 0
            mask = apply_geometry_to_display(
                mask_image, self._geometry_transform, scale=supersample
            ) > 127
        if mask.shape != display.shape:
            return None
        rgb = np.repeat(display[:, :, None], 3, axis=2)
        rgb[mask] = SATURATED_HIGHLIGHT_RGB
        rgb = np.ascontiguousarray(rgb)
        height, width, _ = rgb.shape
        qimage = QImage(
            rgb.data, width, height, rgb.strides[0], QImage.Format.Format_RGB888
        )
        return QPixmap.fromImage(qimage)

    @staticmethod
    def _pixmap_from_display_pixels(display: np.ndarray) -> QPixmap:
        display = np.ascontiguousarray(np.asarray(display, dtype=np.uint8))
        height, width = display.shape
        qimage = QImage(
            display.data,
            width,
            height,
            display.strides[0],
            QImage.Format.Format_Grayscale8,
        )
        # QPixmap.fromImage() takes its own native pixel storage synchronously;
        # copying QImage first only duplicates the full preview buffer.
        return QPixmap.fromImage(qimage)

    def _update_pixmap_scene_geometry(self) -> None:
        """Keep scene coordinates at full raw/presentation resolution.

        Large previews are sampled for responsive display, but the pixmap item
        is scaled back to the exact full-resolution presentation bounds.  ROI
        coordinates therefore remain independent of preview resolution.
        """
        if self._pixmap_item is None:
            return
        raw_size = self.raw_image_size()
        pixmap = self._pixmap_item.pixmap()
        if raw_size is None or pixmap.isNull():
            self._pixmap_original_size = None
            return
        _matrix, output_size = self._geometry_transform.affine(
            int(raw_size.width()),
            int(raw_size.height()),
        )
        scene_width, scene_height = output_size
        scale_x = scene_width / max(1, pixmap.width())
        scale_y = scene_height / max(1, pixmap.height())
        self._pixmap_item.setTransform(QTransform.fromScale(scale_x, scale_y))
        self._pixmap_original_size = QSizeF(scene_width, scene_height)
        self._scene.setSceneRect(self._pixmap_item.sceneBoundingRect())

    def get_roi(self) -> QRectF | None:
        """Return current main lane ROI in image/scene coordinates, or None.

        Converts from scene coordinates to original image pixel coordinates.
        """
        if self._roi_item is None or self._pixmap_original_size is None:
            return None

        scene_rect = self._roi_item.rect()
        # The preview pixmap may be sampled, but its item transform keeps scene
        # coordinates at full presentation resolution. Return the ROI as-is.
        return scene_rect

    def image_scene_size(self) -> QSizeF | None:
        """Return the loaded image size in scene/image coordinates."""
        if self._pixmap_item is None:
            return None
        rect = self._pixmap_item.sceneBoundingRect()
        return QSizeF(rect.width(), rect.height())

    def set_fixed_roi_mode(self, enabled: bool) -> bool:
        """Keep one box size for every crop (Figure Layout "same-size crops").

        If a box already exists its width/height become the locked size.
        Otherwise the next drawn box establishes the locked size.
        """
        self._fixed_roi_enabled = enabled
        self._moving_fixed_roi = False
        if enabled and self._roi_item is not None:
            rect = self._roi_item.rect()
            if rect.width() > 5 and rect.height() > 5:
                self._fixed_roi_size = QSizeF(rect.width(), rect.height())
                return True
        if not enabled:
            self._fixed_roi_size = None
            self._fixed_roi_viewport_size = None
        return False

    def cancel_fixed_roi_mode(self, *, clear_current_roi: bool = False) -> None:
        self._fixed_roi_enabled = False
        self._moving_fixed_roi = False
        self._fixed_roi_size = None
        self._fixed_roi_viewport_size = None
        if clear_current_roi:
            self.clear_roi()

    def get_fixed_roi_viewport_size(self) -> QSizeF | None:
        """Return the fixed ROI's current visual size in viewport pixels."""
        if self._roi_item is None:
            return None
        rect = self.transform().mapRect(self._roi_item.rect())
        if rect.width() <= 0 or rect.height() <= 0:
            return None
        return QSizeF(rect.width(), rect.height())

    def set_fixed_roi_viewport_size(self, size: QSizeF, *, enabled: bool = True) -> None:
        """Lock the ROI to a visual size, independent of source image dimensions."""
        if size.width() <= 0 or size.height() <= 0:
            return
        self._fixed_roi_viewport_size = QSizeF(size)
        self._fixed_roi_size = self._scene_size_for_viewport_size(size)
        self._fixed_roi_enabled = enabled
        self._moving_fixed_roi = False

    def set_crop_box_only(self, enabled: bool) -> None:
        """One crop box at a time, as Figure Layout needs."""
        self._crop_box_only = enabled
        if enabled:
            self.set_quant_auto_review(False)
            self.clear_auto_overlays()

    def clear_roi(self) -> None:
        """Remove the drawn region and every band box."""
        self.clear_region()
        self._moving_fixed_roi = False
        if not self._fixed_roi_enabled:
            self._fixed_roi_size = None
        self.set_quant_auto_review(False)
        self.clear_auto_overlays()

    def clear_region(self) -> None:
        """Remove only the drawn region rectangle; band boxes stay."""
        if self._roi_item:
            self._scene.removeItem(self._roi_item)
            self._roi_item = None

    def clear_auto_overlays(self) -> None:
        for item in self._lane_items:
            self._scene.removeItem(item)
        self._lane_items.clear()
        for item in self._auto_band_items:
            self._scene.removeItem(item)
        self._auto_band_items.clear()
        for label in self._auto_band_labels:
            self._scene.removeItem(label)
        self._auto_band_labels.clear()
        self._clear_auto_background_strips()
        self._auto_lane_frames.clear()
        if self._final_crop_item is not None:
            self._scene.removeItem(self._final_crop_item)
            self._final_crop_item = None

    def set_final_crop_overlay(self, rect: QRectF | None) -> None:
        """Show the source-pixel crop that Auto-Fit will apply to the figure."""
        if self._final_crop_item is not None:
            self._scene.removeItem(self._final_crop_item)
            self._final_crop_item = None
        if rect is None or rect.width() <= 0 or rect.height() <= 0:
            return
        pen = QPen(QColor("#9B6CC2"), 2.5, Qt.PenStyle.DashDotLine)
        pen.setCosmetic(True)
        brush = QBrush(QColor(155, 108, 194, 24))
        self._final_crop_item = self._scene.addRect(QRectF(rect), pen, brush)
        self._final_crop_item.setZValue(10.5)
        self._final_crop_item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)

    def set_auto_detect_overlays(
        self, detections: list[dict], *, quiet_lanes: bool | None = None
    ) -> None:
        """
        Draw lane frames (blue) and band boxes (orange) from auto_detect_all()
        results. Clears any previous overlays first.

        ``quiet_lanes`` (Quantify & Plot) draws the band boxes only: no lane
        frame and no "L" label, and the "#N" labels keep a constant on-screen
        size above their box, so nothing is drawn over or round the band being
        measured.  The lanes are still kept (``_auto_lane_frames``): a box
        belongs to its lane whether or not the lane is drawn.  Nothing is
        measured from a lane frame, and once the boxes of a row meet at the
        lowest point between two bands a frame no longer lies on their sides.
        """
        self.clear_auto_overlays()
        if quiet_lanes is None:
            # Redrawing after an edit keeps whatever style the review started in.
            quiet_lanes = self._auto_quiet_lanes
        self._auto_quiet_lanes = bool(quiet_lanes)
        self._auto_lane_frames = [
            {
                "lane_index": lane["lane_index"],
                "lane_rect": QRectF(lane["lane_rect"]),
                "row_index": lane.get("row_index"),
            }
            for lane in detections
        ]

        for lane in detections:
            lane_rect = lane["lane_rect"]

            if not quiet_lanes:
                pen = QPen(QColor(COLOR_BAND_ROI), 1.5, Qt.PenStyle.DashLine)
                item = self._scene.addRect(
                    lane_rect,
                    pen,
                    QBrush(QColor(138, 174, 196, 20)),
                )
                item.setZValue(8)
                self._lane_items.append(item)

                label = self._scene.addText(f"L{lane['lane_index']}")
                label.setDefaultTextColor(QColor(COLOR_ACCENT_TEXT))
                font = label.font()
                font.setPointSize(8)
                font.setBold(True)
                label.setFont(font)
                label.setPos(lane_rect.x() + 3, lane_rect.y() + 3)
                label.setZValue(9)
                self._lane_items.append(label)

            for band in lane["bands"]:
                item = EditableBandRectItem(
                    QRectF(band["band_rect"]),
                    self._pixmap_item.sceneBoundingRect() if self._pixmap_item else QRectF(),
                    self._emit_auto_rois_changed,
                )
                row_index = band.get("row_index")
                try:
                    if row_index is not None:
                        item.setData(0, int(row_index))
                except (TypeError, ValueError):
                    pass
                item.set_limits_by_hand(bool(band.get("limits_by_hand")))
                if band.get("group_top") is not None and band.get("group_bottom") is not None:
                    item.set_group_rows((band["group_top"], band["group_bottom"]))
                item.set_held_places(band.get("held"))
                item.set_editing_enabled(self._auto_edit_enabled)
                self._scene.addItem(item)
                self._auto_band_items.append(item)
        self._refresh_auto_band_labels()

    def is_rotation_mode(self) -> bool:
        return self._rotation_mode

    def get_rotation_angle(self) -> float:
        return float(self._rotation_angle_deg)

    def enter_rotation_mode(self) -> bool:
        if self._pixmap_item is None:
            return False
        if self._rotation_mode:
            return True
        self._rotation_mode = True
        self._rotation_dragging = False
        self._rotation_angle_deg = 0.0
        self._rotation_drag_start_mouse_angle_deg = None
        self._rotation_drag_start_crosshair_angle_deg = 0.0
        self._ensure_rotation_overlay()
        return True

    def cancel_rotation_mode(self) -> None:
        self._rotation_mode = False
        self._rotation_dragging = False
        self._rotation_drag_start_mouse_angle_deg = None
        self._rotation_drag_start_crosshair_angle_deg = 0.0
        self._remove_rotation_overlay()

    def set_auto_edit_mode(self, enabled: bool) -> None:
        self._auto_edit_enabled = enabled
        for item in self._auto_band_items:
            item.set_editing_enabled(enabled)
        if not enabled:
            self._quant_auto_review = False
            self._clear_auto_background_strips()
            self._scene.clearSelection()

    def set_quant_auto_review(self, enabled: bool) -> None:
        """Enter/leave Quantify review (editable boxes with background strips)."""
        self.set_auto_edit_mode(bool(enabled))
        self._quant_auto_review = bool(enabled)
        self._refresh_auto_background_strips()
        self._refresh_lane_curve_inset()

    def is_quant_auto_review(self) -> bool:
        return self._quant_auto_review

    def refresh_auto_band_labels(self) -> None:
        self._refresh_auto_band_labels()
        self._refresh_auto_background_strips()

    def auto_band_background_strips(self) -> list[tuple[QRectF, list[QRectF]]]:
        """Each band box (in #N label order) with the background strips it uses."""
        from core.measure import background_strips

        size = self.image_scene_size()
        if size is None:
            return []
        rects = [item.scene_rect() for item in self._ordered_auto_band_items_row_major()]
        as_tuples = [(r.x(), r.y(), r.width(), r.height()) for r in rects]
        result: list[tuple[QRectF, list[QRectF]]] = []
        for index, rect in enumerate(rects):
            others = as_tuples[:index] + as_tuples[index + 1:]
            strips = background_strips(as_tuples[index], others, (size.width(), size.height()))
            result.append((rect, [QRectF(*strip) for strip in strips]))
        return result

    def _clear_auto_background_strips(self) -> None:
        for item in self._auto_bg_strip_items:
            self._scene.removeItem(item)
        self._auto_bg_strip_items.clear()

    #: What the teal lines of a box are, in the language of the window (set by the window).
    baseline_tip = ""

    def set_auto_band_baselines(self, rows: list | None) -> None:
        """Where the baseline of each box ends, in "#N" order, as just measured.

        Each entry is the first and last row of the baseline on the image as
        shown, or None for a box that could not be measured.  ``None`` for the
        whole list means the background is read from the strips, which are
        then shown instead.
        """
        for item in self._ordered_auto_band_items_row_major():
            item.setToolTip("")
        if rows is None:
            self._auto_band_baselines = None
        else:
            marks = []
            for item, span in zip(self._ordered_auto_band_items_row_major(), rows):
                if not span:
                    continue
                # Said at the box itself: the legend above the image is often left out for room.
                item.setToolTip(self.baseline_tip)
                rect = item.scene_rect()
                box = (round(rect.x()), round(rect.y()), round(rect.width()), round(rect.height()))
                marks.append((box, int(span[0]), int(span[1])))
            self._auto_band_baselines = marks
        self._refresh_auto_background_strips()

    def set_auto_band_curves(self, rows: list | None) -> None:
        """The lane curve of each box with its baseline, in "#N" order, as just measured.

        Each entry is what ``core.measure.lane_curve`` gave for the box, or
        None.  The curve of the one box that is selected is shown on a card
        in the corner of the image (``lane_curve_inset``).
        """
        curves = []
        for item, curve in zip(self._ordered_auto_band_items_row_major(), rows or []):
            if not curve:
                continue
            rect = item.scene_rect()
            box = (round(rect.x()), round(rect.y()), round(rect.width()), round(rect.height()))
            curves.append((box, curve))
        self._auto_band_curves = curves
        self._refresh_lane_curve_inset()

    def auto_band_curves(self) -> dict[tuple, dict]:
        """The lane curve of every measured box, by its box as (x, y, width, height), rounded."""
        return dict(self._auto_band_curves)

    def lane_curve_inset(self) -> LaneCurveInset:
        """The card that shows the lane curve of the selected box."""
        return self._lane_curve_inset

    def _refresh_lane_curve_inset(self) -> None:
        """Show the lane curve of the one box that is selected, or hide the card.

        A box that was moved or resized since it was measured has no curve
        until it is measured again.
        """
        inset = self._lane_curve_inset
        shown = None
        if self._quant_auto_review and self._bg_strips_visible and self._auto_band_baselines is not None:
            ordered = self._ordered_auto_band_items_row_major()
            selected = [(number, item) for number, item in enumerate(ordered, start=1) if item.isSelected()]
            if len(selected) == 1:
                number, item = selected[0]
                rect = item.scene_rect()
                box = (round(rect.x()), round(rect.y()), round(rect.width()), round(rect.height()))
                curve = dict(self._auto_band_curves).get(box)
                if curve is not None:
                    shown = (curve, self.lane_curve_title.format(box=f"#{number}"))
        if shown is None:
            inset.set_curve(None)
            return
        inset.set_curve(*shown)
        self._place_lane_curve_inset()
        inset.raise_()

    def _place_lane_curve_inset(self) -> None:
        """Put the card in the corner of the view where it covers the fewest boxes."""
        ordered = sorted(self._auto_band_items, key=lambda item: not item.isSelected())
        boxes = [QRectF(self.mapFromScene(item.scene_rect()).boundingRect()) for item in ordered]
        self._lane_curve_inset.place_in(self.width(), self.height(), boxes)
        self._place_notice()

    def say_notice(self, text: str) -> None:
        """Say something over the image for a few seconds; ``""`` takes it away."""
        self._notice.say(text)
        self._place_notice()

    def notice(self) -> CanvasNotice:
        """The card that says what Detect Band did with a dragged region."""
        return self._notice

    def _place_notice(self) -> None:
        """The notice sits at the top of the view, or at the bottom when the lane curve is there."""
        inset = self._lane_curve_inset
        self._notice.place_in(
            self.width(), self.height(), inset.geometry() if inset.isVisible() else None,
        )

    #: The heading of the lane-curve card, in the language of the window (set by the window).
    lane_curve_title = "Lane curve of {box}"

    def _on_band_selection_changed(self) -> None:
        """Another box was clicked: its baseline is the one that is shown."""
        if not self._quant_auto_review:
            return
        self._refresh_auto_background_strips()
        self._refresh_lane_curve_inset()

    def set_auto_band_divides(self, rows: list | None) -> None:
        """Where two close bands inside a box part, in "#N" order.

        Each entry lists the image rows (as shown) between two bands found in
        the box, or is empty.  Drawn as a dotted line across the box, so the
        user sees where to drag its top or bottom to measure one band.
        """
        marks = []
        for item, divides in zip(self._ordered_auto_band_items_row_major(), rows or []):
            if not divides:
                continue
            rect = item.scene_rect()
            box = (round(rect.x()), round(rect.y()), round(rect.width()), round(rect.height()))
            marks.append((box, [int(row) for row in divides]))
        self._auto_band_divides = marks
        self._refresh_auto_background_strips()

    def auto_band_divide_marks(self) -> list[tuple[QRectF, list[int]]]:
        """Each box that holds two close bands, with the rows between them."""
        known = dict(self._auto_band_divides)
        out: list[tuple[QRectF, list[int]]] = []
        for item in self._ordered_auto_band_items_row_major():
            rect = item.scene_rect()
            box = (round(rect.x()), round(rect.y()), round(rect.width()), round(rect.height()))
            if box in known:
                out.append((rect, known[box]))
        return out

    def auto_band_baseline_marks(self, *, selected_only: bool = False) -> list[tuple[QRectF, int, int]]:
        """Each box whose baseline is known, with the first and last row of it.

        A box that was moved or resized since it was measured is left out
        until it is measured again.  ``selected_only``: the boxes that are
        selected, which are the ones whose two lines are drawn on the image.
        """
        if not self._auto_band_baselines:
            return []
        known = {box: (first, last) for box, first, last in self._auto_band_baselines}
        out: list[tuple[QRectF, int, int]] = []
        for item in self._ordered_auto_band_items_row_major():
            if selected_only and not item.isSelected():
                continue
            rect = item.scene_rect()
            box = (round(rect.x()), round(rect.y()), round(rect.width()), round(rect.height()))
            if box in known:
                out.append((rect, *known[box]))
        return out

    def set_background_strips_visible(self, visible: bool) -> None:
        """Show or hide the strips; what is measured stays the same."""
        self._bg_strips_visible = bool(visible)
        self._refresh_auto_background_strips()
        self._refresh_lane_curve_inset()

    def _refresh_auto_background_strips(self) -> None:
        """Outline the local-background strips of every box during auto review."""
        self._clear_auto_background_strips()
        if not self._quant_auto_review or not self._bg_strips_visible:
            return
        pen = QPen(QColor(*BACKGROUND_STRIP_RGB, 235), 1.2, Qt.PenStyle.DashLine)
        pen.setCosmetic(True)
        fill = QBrush(QColor(*BACKGROUND_STRIP_RGB, 46))
        # Two close bands in one box: a dotted line where they part.
        divide_pen = QPen(QColor(self._MARK_COLOR), 1.2, Qt.PenStyle.DotLine)
        divide_pen.setCosmetic(True)
        for rect, divides in self.auto_band_divide_marks():
            for row in divides:
                y = float(row) + 0.5
                item = self._scene.addLine(rect.x(), y, rect.x() + rect.width(), y, divide_pen)
                item.setZValue(10.9)
                item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                self._auto_bg_strip_items.append(item)
        if self._auto_band_baselines is not None:
            # Lane-profile background: a line where the baseline of a box
            # begins and one where it ends, for the boxes that are selected.
            # (At every box at once the lines of neighbouring boxes read as
            # one wide band of background, far from the bands.)
            for rect, first, last in self.auto_band_baseline_marks(selected_only=True):
                for y in (float(first), float(last + 1)):
                    item = self._scene.addLine(rect.x(), y, rect.x() + rect.width(), y, pen)
                    item.setZValue(10.8)
                    item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                    self._auto_bg_strip_items.append(item)
            return
        for _rect, strips in self.auto_band_background_strips():
            for strip in strips:
                item = self._scene.addRect(strip, pen, fill)
                item.setZValue(10.8)
                item.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
                self._auto_bg_strip_items.append(item)

    def _editable_band_item_at(self, viewport_pos: QPoint) -> EditableBandRectItem | None:
        for item in self.items(viewport_pos):
            if isinstance(item, EditableBandRectItem):
                return item
        return None

    def get_auto_detections(self) -> list[dict]:
        detections = [
            {
                "lane_index": lane["lane_index"],
                "lane_rect": QRectF(lane["lane_rect"]),
                "row_index": lane.get("row_index"),
                "bands": [],
            }
            for lane in self._auto_lane_frames
        ]
        if not detections:
            return []

        for item in self._auto_band_items:
            rect = item.scene_rect()
            position = self._lane_frame_position_for_rect(rect)
            if position is None:
                continue
            band = {"band_rect": rect}
            if item.limits_by_hand():
                band["limits_by_hand"] = True
            group = item.group_rows()
            if group is not None:
                band["group_top"], band["group_bottom"] = float(group[0]), float(group[1])
            held = item.held_places()
            if held:
                band["held"] = held
            row_index = self._item_row_index(item)
            if row_index is not None:
                band["row_index"] = row_index
            detections[position]["bands"].append(band)

        for lane in detections:
            lane["bands"].sort(key=lambda band: (band["band_rect"].y(), band["band_rect"].x()))
            for band_index, band in enumerate(lane["bands"], start=1):
                band["band_index"] = band_index
        return detections

    @staticmethod
    def _item_row_index(item: QGraphicsItem) -> int | None:
        try:
            value = item.data(0)
            return int(value) if value is not None else None
        except (TypeError, ValueError):
            return None

    def _emit_auto_rois_changed(self) -> None:
        if self._quant_auto_review and self._same_size_rows:
            self._equalize_selected_row_size()
        for item in self._auto_band_items:
            # The row has followed (or nothing follows: several boxes moved).
            item.changed_from = None
        self.auto_rois_changed.emit(self.get_auto_detections())

    def _equalize_selected_row_size(self) -> None:
        """The boxes of a row follow the one the user just resized.

        Where the user dragged the top or the bottom of a box, the other boxes
        of its row move the same edge: their other edge stays where it is and
        the dragged one is put a box height from it, so that in a row of
        boxes that began and ended on the same rows they still do.  (Shortening
        one box so that a second band falls outside then does so in every
        lane.)  A new width, or a height set in any other way, is taken about
        the middle of each box.

        Only what the user changed in the one box changes in the others: a box
        that is moved, or whose top or bottom is dragged, leaves the widths of
        its row as they are (Detect Band gives every box its own sides), and a
        box that is only moved leaves its row alone.

        A change that is taken back is taken back for the row: when the box
        comes to a place where it has been, the others go back to where they
        stood while it was there.  Following alone would not bring them back,
        for a box that took the height or the width of another has lost its
        own.  A box the user has set by hand since is not put back: it follows
        from where it stands.
        """
        selected = [item for item in self._auto_band_items if item.isSelected()]
        if len(selected) != 1:
            return
        source = selected[0]
        row_index = self._item_row_index(source)
        if row_index is None:
            return
        before, source.changed_from = source.changed_from, None
        if before is None:
            # Nothing was done to this box just now (a box was drawn elsewhere).
            return
        now = source.scene_rect()
        came_from, here = _place(before), _place(now)
        new_width = abs(now.width() - before.width()) >= 1e-6
        new_height = abs(now.height() - before.height()) >= 1e-6
        bounds = self._pixmap_item.sceneBoundingRect() if self._pixmap_item else QRectF()
        for item in self._auto_band_items:
            if item is source or self._item_row_index(item) != row_index:
                continue
            rect = item.scene_rect()
            # Is this box still where it stood for the box that is changed?
            # (Not when the user has set it by hand since.)
            known = item.stood_when(came_from)
            still_there = known is not None and _same_rect(known, rect)
            item.remember_standing(came_from, rect)
            target = item.stood_when(here) if still_there and came_from != here else None
            if target is None:
                width = now.width() if new_width else rect.width()
                height = now.height() if new_height else rect.height()
                centre = rect.center()
                x = centre.x() - width / 2.0 if new_width else rect.x()
                if not new_height or source.dragged_edge == "bottom":
                    y = rect.top()
                elif source.dragged_edge == "top":
                    y = rect.bottom() - height
                else:
                    y = centre.y() - height / 2.0
                if not bounds.isEmpty():
                    x = max(bounds.left(), min(bounds.right() - width, x))
                    y = max(bounds.top(), min(bounds.bottom() - height, y))
                target = QRectF(x, y, width, height)
            item.remember_standing(here, target)
            if _same_rect(target, rect, within=1e-6):
                continue
            if abs(rect.height() - target.height()) >= 1e-6 and source.limits_by_hand():
                # The height the user chose for one box is chosen for its row.
                item.set_limits_by_hand(True)
            item.setRect(QRectF(0, 0, target.width(), target.height()))
            item.setPos(target.topLeft())
            # A box made lower with its row keeps the baseline it had.
            item.keep_group(rect, resized=True, with_its_row=True)

    # Marks beside the boxes: "#N" of each box and "R1" of each row.
    _MARK_COLOR = "#8C4F21"
    _MARK_POINT_SIZE = 9

    def scale(self, sx: float, sy: float) -> None:  # noqa: D102 - Qt override
        super().scale(sx, sy)
        self._marks_follow_zoom()

    def fitInView(self, *args, **kwargs) -> None:  # noqa: N802, D102 - Qt override
        super().fitInView(*args, **kwargs)
        self._marks_follow_zoom()

    def _marks_follow_zoom(self) -> None:
        """The marks keep their size on screen, so their room changes with the zoom."""
        if getattr(self, "_auto_band_items", None) and self._auto_quiet_lanes:
            self._refresh_auto_band_labels()

    def _refresh_auto_band_labels(self) -> None:
        for label in self._auto_band_labels:
            self._scene.removeItem(label)
        self._auto_band_labels.clear()

        if not self._auto_band_items:
            return
        if not self._auto_quiet_lanes:
            self._add_plain_band_labels()
            return

        rows = self._auto_band_item_rows()
        boxes = [item.scene_rect() for row in rows for item in row]
        scale = abs(self.transform().m11()) or 1.0
        scene = self._scene.sceneRect()
        number = 0
        taken: list[QRectF] = []     # where marks already stand, in image pixels
        for row_number, row in enumerate(rows, start=1):
            if not row:
                continue
            first_number = number + 1
            marks = []
            for item in row:
                number += 1
                marks.append((item.scene_rect(), self._new_mark(f"#{number}")))
            # A whole row carries its numbers on one side: above when nothing
            # is in the way there, else below, else not at all (the row mark
            # then names them), so that no number lies on a neighbouring box.
            side = None
            for candidate in ("above", "below"):
                areas = [self._number_area(rect, mark, candidate, scale) for rect, mark in marks]
                apart = all(
                    left.right() <= right.left() for left, right in zip(areas, areas[1:])
                )
                if apart and all(
                    self._mark_is_free(area, rect, boxes + taken, scene)
                    for area, (rect, _mark) in zip(areas, marks)
                ):
                    side = candidate
                    taken.extend(areas)
                    break
            for rect, mark in marks:
                if side is None:
                    self._scene.removeItem(mark)
                    continue
                size = mark.boundingRect()
                clearance = min(4.0, max(2.0, round(rect.height() / 4.0)))
                if side == "above":
                    mark.setPos(rect.x(), rect.y() - clearance)
                    mark.setTransform(QTransform.fromTranslate(-4.0, 3.0 - size.height()))
                else:
                    mark.setPos(rect.x(), rect.bottom() + clearance)
                    mark.setTransform(QTransform.fromTranslate(-4.0, -3.0))
                self._auto_band_labels.append(mark)

            text = f"R{row_number}"
            if side is None:
                text += f" #{first_number}" if len(row) == 1 else f" #{first_number}–{number}"
            taken.append(self._add_row_mark(
                text, row[0].scene_rect(), row[-1].scene_rect(), scale, scene, boxes + taken,
            ))

    def _new_mark(self, text: str) -> QGraphicsTextItem:
        mark = self._scene.addText(text)
        mark.setDefaultTextColor(QColor(self._MARK_COLOR))
        font = mark.font()
        font.setBold(True)
        font.setPointSize(self._MARK_POINT_SIZE)
        mark.setFont(font)
        # Constant on-screen size, beside the box instead of on top of the band.
        mark.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations, True)
        mark.setAcceptedMouseButtons(Qt.MouseButton.NoButton)
        mark.setZValue(12)
        return mark

    @staticmethod
    def _number_area(rect: QRectF, mark: QGraphicsTextItem, side: str, scale: float) -> QRectF:
        """Where the letters of a "#N" mark would stand, in image pixels."""
        size = mark.boundingRect()
        width = max(1.0, size.width() - 8.0) / scale
        height = max(1.0, size.height() - 8.0) / scale
        clearance = min(4.0, max(2.0, round(rect.height() / 4.0)))
        if side == "above":
            return QRectF(rect.x(), rect.y() - clearance - height - 1.0 / scale, width, height)
        return QRectF(rect.x(), rect.bottom() + clearance + 1.0 / scale, width, height)

    @staticmethod
    def _mark_is_free(area: QRectF, own: QRectF, boxes: list[QRectF], scene: QRectF) -> bool:
        if area.top() < scene.top() or area.bottom() > scene.bottom():
            return False
        return not any(box != own and box.intersects(area) for box in boxes)

    def _add_row_mark(
        self, text: str, first: QRectF, last: QRectF, scale: float, scene: QRectF,
        occupied: list[QRectF],
    ) -> QRectF:
        """ "R1" left of the first box of a row: the Row of the Band rows list.

        It stands at the height of its boxes, so it lies on no band of that
        row; where the image ends there or another box or mark is in the way,
        it goes to the right of the last box instead.  Returns its place.
        """
        mark = self._new_mark(text)
        mark.setData(0, "row")
        size = mark.boundingRect()
        width = max(1.0, size.width() - 6.0) / scale
        height = max(1.0, size.height() - 8.0) / scale
        gap = 2.0 / scale

        def place(on_the_left: bool) -> QRectF:
            anchor = first if on_the_left else last
            x = anchor.left() - gap - width if on_the_left else anchor.right() + gap
            return QRectF(x, anchor.center().y() - height / 2.0, width, height)

        def free(area: QRectF) -> bool:
            return (
                area.left() >= scene.left() and area.right() <= scene.right()
                and not any(other.intersects(area) for other in occupied)
            )

        on_the_left = free(place(True)) or not free(place(False))
        anchor = first if on_the_left else last
        mark.setPos(anchor.left() if on_the_left else anchor.right(), anchor.center().y())
        mark.setTransform(QTransform.fromTranslate(
            -size.width() - 1.0 if on_the_left else 1.0, -size.height() / 2.0,
        ))
        self._auto_band_labels.append(mark)
        return place(on_the_left)

    def _add_plain_band_labels(self) -> None:
        """ "#N" above each box, in image pixels (the view with lane frames)."""
        scene_top = self._scene.sceneRect().top()
        for index, item in enumerate(self._ordered_auto_band_items_row_major(), start=1):
            rect = item.scene_rect()
            label = self._scene.addText(f"#{index}")
            label.setDefaultTextColor(QColor(self._MARK_COLOR))
            font = label.font()
            font.setPointSize(8)
            font.setBold(True)
            label.setFont(font)
            label.setPos(rect.x() + 2.0, max(scene_top + 2.0, rect.y() - 14.0))
            label.setZValue(12)
            self._auto_band_labels.append(label)

    def auto_row_label_texts(self) -> list[str]:
        """The row marks drawn beside the boxes ("R1", "R2", ...), in row order."""
        return [
            label.toPlainText() for label in self._auto_band_labels
            if label.data(0) == "row"
        ]

    def _auto_band_item_rows(self) -> list[list[EditableBandRectItem]]:
        """Band boxes grouped into rows (top row first), each left to right."""
        if not self._auto_band_items:
            return []
        indexed = [(item, self._item_row_index(item)) for item in self._auto_band_items]
        if all(row_index is not None for _item, row_index in indexed):
            by_row: dict[int, list[EditableBandRectItem]] = {}
            for item, row_index in indexed:
                by_row.setdefault(int(row_index), []).append(item)
            groups = [by_row[key] for key in sorted(by_row)]
        else:
            # Some boxes carry no row: group by height on the image instead.
            heights = sorted(max(1.0, item.rect().height()) for item in self._auto_band_items)
            tolerance = max(4.0, heights[len(heights) // 2] * 0.55)
            groups = []
            centre_y = 0.0
            for item in sorted(
                self._auto_band_items, key=lambda it: it.scene_rect().center().y()
            ):
                y = item.scene_rect().center().y()
                if groups and abs(y - centre_y) <= tolerance:
                    groups[-1].append(item)
                    centre_y = sum(
                        member.scene_rect().center().y() for member in groups[-1]
                    ) / len(groups[-1])
                else:
                    groups.append([item])
                    centre_y = y
        return [
            sorted(group, key=lambda it: (it.scene_rect().center().x(), it.scene_rect().center().y()))
            for group in groups
        ]

    def _ordered_auto_band_items_row_major(self) -> list[EditableBandRectItem]:
        return [item for row in self._auto_band_item_rows() for item in row]

    def set_auto_bands_seen(self, seen: list[bool]) -> None:
        """Which boxes hold a band, in "#N" order; the others are drawn dashed."""
        for item, flag in zip(self._ordered_auto_band_items_row_major(), seen):
            item.set_band_seen(flag)

    def ordered_auto_band_rows(self) -> list[list[tuple[QRectF, int]]]:
        """Band boxes row by row (top row first, left to right), as on the #N labels.

        Each box comes with its lane number.  That is the number of the lane
        frame it sits in, so a deleted box leaves a gap instead of shifting the
        lanes after it; when that is ambiguous the position in the row is used.
        """
        rows: list[list[tuple[QRectF, int]]] = []
        for row in self._auto_band_item_rows():
            rects = [item.scene_rect() for item in row]
            lanes = [self._lane_index_for_rect(rect) for rect in rects]
            if any(lane is None for lane in lanes) or len(set(lanes)) != len(lanes):
                lanes = list(range(1, len(rects) + 1))
            rows.append([(rect, int(lane)) for rect, lane in zip(rects, lanes)])
        return rows

    def ordered_auto_band_groups(self) -> list[list[tuple[float, float] | None]]:
        """For each box of ``ordered_auto_band_rows``: the taller box its baseline is found on."""
        return [[item.group_rows() for item in row] for row in self._auto_band_item_rows()]

    def ordered_auto_band_limits(self) -> list[list[bool]]:
        """For each box of ``ordered_auto_band_rows``: did the user set its top or bottom."""
        return [[item.limits_by_hand() for item in row] for row in self._auto_band_item_rows()]

    def _lane_frame_position_for_rect(self, rect: QRectF) -> int | None:
        """Position (in ``_auto_lane_frames``) of the lane frame a box belongs to.

        Rows of bands are detected separately, so two frames can share an x
        range; the frame is chosen by distance in both directions.
        """
        if not self._auto_lane_frames:
            return None
        centre = rect.center()
        best_position = 0
        best_distance = None
        for position, lane in enumerate(self._auto_lane_frames):
            lane_rect = lane["lane_rect"]
            dx = max(lane_rect.left() - centre.x(), 0.0, centre.x() - lane_rect.right())
            dy = max(lane_rect.top() - centre.y(), 0.0, centre.y() - lane_rect.bottom())
            if dx == 0.0 and dy == 0.0:
                return position
            distance = (dx * dx + dy * dy) ** 0.5
            if best_distance is None or distance < best_distance:
                best_distance = distance
                best_position = position
        return best_position

    def _lane_index_for_rect(self, rect: QRectF) -> int | None:
        position = self._lane_frame_position_for_rect(rect)
        if position is None:
            return None
        return self._auto_lane_frames[position]["lane_index"]

    def _ensure_rotation_overlay(self) -> None:
        if self._pixmap_item is None:
            return

        self._remove_rotation_overlay()
        bounds = self._pixmap_item.sceneBoundingRect()
        self._rotation_center = bounds.center()

        pen = QPen(QColor("#D84A4A"), 1.0, Qt.PenStyle.SolidLine)
        pen.setCosmetic(True)

        self._rotation_h_line = self._scene.addLine(
            bounds.left(),
            self._rotation_center.y(),
            bounds.right(),
            self._rotation_center.y(),
            pen,
        )
        self._rotation_h_line.setZValue(200)
        self._rotation_h_line.setTransformOriginPoint(self._rotation_center)

        self._rotation_v_line = self._scene.addLine(
            self._rotation_center.x(),
            bounds.top(),
            self._rotation_center.x(),
            bounds.bottom(),
            pen,
        )
        self._rotation_v_line.setZValue(200)
        self._rotation_v_line.setTransformOriginPoint(self._rotation_center)

        self._rotation_angle_label = self._scene.addSimpleText(self._angle_label_text())
        self._rotation_angle_label.setBrush(QBrush(QColor("#C73C3C")))
        self._rotation_angle_label.setPos(bounds.left() + 8.0, bounds.top() + 6.0)
        self._rotation_angle_label.setZValue(201)
        self._update_rotation_overlay()

    def _remove_rotation_overlay(self) -> None:
        for item in (self._rotation_h_line, self._rotation_v_line, self._rotation_angle_label):
            if item is not None:
                self._scene.removeItem(item)
        self._rotation_h_line = None
        self._rotation_v_line = None
        self._rotation_angle_label = None
        self._rotation_drag_start_mouse_angle_deg = None

    def _update_rotation_overlay(self) -> None:
        for line in (self._rotation_h_line, self._rotation_v_line):
            if line is not None:
                line.setRotation(self._rotation_angle_deg)
        if self._rotation_angle_label is not None:
            self._rotation_angle_label.setText(self._angle_label_text())

    def _mouse_angle_from_center(self, scene_pos: QPointF) -> float | None:
        dx = scene_pos.x() - self._rotation_center.x()
        dy = scene_pos.y() - self._rotation_center.y()
        if abs(dx) < 1e-6 and abs(dy) < 1e-6:
            return None
        return degrees(atan2(dy, dx))

    @staticmethod
    def _normalize_signed_angle(angle_deg: float) -> float:
        while angle_deg <= -180.0:
            angle_deg += 360.0
        while angle_deg > 180.0:
            angle_deg -= 360.0
        return angle_deg

    @staticmethod
    def _clamp_deskew_angle(angle_deg: float) -> float:
        return max(-_MAX_DESKEW_ANGLE_DEG, min(_MAX_DESKEW_ANGLE_DEG, angle_deg))

    def _begin_rotation_drag(self, scene_pos: QPointF) -> None:
        mouse_angle = self._mouse_angle_from_center(scene_pos)
        self._rotation_drag_start_mouse_angle_deg = mouse_angle
        self._rotation_drag_start_crosshair_angle_deg = self._rotation_angle_deg
        self._rotation_dragging = mouse_angle is not None

    def _update_rotation_drag(self, scene_pos: QPointF) -> None:
        current_mouse_angle = self._mouse_angle_from_center(scene_pos)
        if current_mouse_angle is None:
            return
        if self._rotation_drag_start_mouse_angle_deg is None:
            self._rotation_drag_start_mouse_angle_deg = current_mouse_angle
            self._rotation_drag_start_crosshair_angle_deg = self._rotation_angle_deg
            return

        delta = self._normalize_signed_angle(
            current_mouse_angle - self._rotation_drag_start_mouse_angle_deg
        )
        proposed = self._rotation_drag_start_crosshair_angle_deg + delta
        self._rotation_angle_deg = self._clamp_deskew_angle(self._normalize_signed_angle(proposed))
        self._update_rotation_overlay()

    def _end_rotation_drag(self) -> None:
        self._rotation_dragging = False
        self._rotation_drag_start_mouse_angle_deg = None
        self._rotation_drag_start_crosshair_angle_deg = self._rotation_angle_deg

    def _angle_label_text(self) -> str:
        return f"Angle: {self._rotation_angle_deg:+.2f}°"

    def zoom_in(self) -> None:
        """Zoom in 20%, centered on viewport center. Max 800%."""
        if self.transform().m11() < 8.0:
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
            self.scale(1.2, 1.2)
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

    def zoom_out(self) -> None:
        """Zoom out 20%, centered on viewport center. Min 10%."""
        if self.transform().m11() > 0.1:
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorViewCenter)
            self.scale(1 / 1.2, 1 / 1.2)
            self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)

    def reset_zoom(self) -> None:
        if self._pixmap_item:
            self.fitInView(self._pixmap_item, Qt.AspectRatioMode.KeepAspectRatio)

    # ── Mouse events ───────────────────────────────────────────────────────────

    def mousePressEvent(self, event: QMouseEvent) -> None:
        if self._image_loading:
            event.accept()
            return
        if self._pixmap_item and event.button() in (
            Qt.MouseButton.LeftButton, Qt.MouseButton.RightButton, Qt.MouseButton.MiddleButton
        ):
            self.panel_interacted.emit()

        if event.button() == Qt.MouseButton.RightButton and self._pixmap_item:
            self._right_panning = True
            self._pan_last_pos = event.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
            return

        if self._rotation_mode and self._pixmap_item and event.button() == Qt.MouseButton.LeftButton:
            scene_pos = self._clamp_to_image(self.mapToScene(event.pos()))
            self._begin_rotation_drag(scene_pos)
            event.accept()
            return

        if (
            event.button() != Qt.MouseButton.LeftButton
            or self._pixmap_item is None
            or self.dragMode() != QGraphicsView.DragMode.NoDrag
        ):
            super().mousePressEvent(event)
            return

        if self._auto_edit_enabled and self._editable_band_item_at(event.pos()) is not None:
            # Move / resize an existing band box.
            super().mousePressEvent(event)
            return

        if self._fixed_roi_enabled:
            # Same-size crops: a press places the box at the locked size.
            sp = self._clamp_to_image(self.mapToScene(event.pos()))
            current_fixed_size = self._current_fixed_roi_scene_size()
            if current_fixed_size is not None:
                self._fixed_roi_move_offset = QPointF(
                    current_fixed_size.width() / 2.0,
                    current_fixed_size.height() / 2.0,
                )
                self._set_fixed_roi_top_left(sp - self._fixed_roi_move_offset)
                self._moving_fixed_roi = True
                event.accept()
                return

        sp = self.mapToScene(event.pos())
        if not self._pixmap_item.sceneBoundingRect().contains(sp):
            super().mousePressEvent(event)
            return

        # Start a new region.  Figure Layout works with one region at a time,
        # so its old boxes go; in Quantify the boxes stay until the region is
        # finished and the main window decides what it replaces.
        self._scene.clearSelection()
        self.clear_region()
        if self._crop_box_only:
            self.clear_auto_overlays()
        self._drawing = True
        self._draw_start = sp
        event.accept()

    def mouseMoveEvent(self, event: QMouseEvent) -> None:
        if self._image_loading:
            event.accept()
            return
        if self._right_panning:
            delta = event.pos() - self._pan_last_pos
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - delta.y())
            self._pan_last_pos = event.pos()
            event.accept()
            return

        if self._rotation_mode and self._rotation_dragging and self._pixmap_item:
            scene_pos = self._clamp_to_image(self.mapToScene(event.pos()))
            self._update_rotation_drag(scene_pos)
            event.accept()
            return

        if self._fixed_roi_enabled and self._moving_fixed_roi and self._pixmap_item:
            sp = self._clamp_to_image(self.mapToScene(event.pos()))
            self._set_fixed_roi_top_left(sp - self._fixed_roi_move_offset)
            event.accept()
            return

        if self._drawing and self._pixmap_item:
            sp = self._clamp_to_image(self.mapToScene(event.pos()))
            rect = QRectF(self._draw_start, sp).normalized()
            if self._roi_item is None:
                pen = QPen(QColor(COLOR_ACCENT), 2, Qt.PenStyle.SolidLine)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                fill = QBrush(QColor(138, 180, 160, 38))  # 15% opacity
                self._roi_item = self._scene.addRect(rect, pen, fill)
                self._roi_item.setZValue(10)
            else:
                self._roi_item.setRect(rect)
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if self._image_loading:
            event.accept()
            return
        if event.button() == Qt.MouseButton.RightButton and self._right_panning:
            self._right_panning = False
            self.setCursor(Qt.CursorShape.CrossCursor)
            event.accept()
            return

        if self._rotation_mode and event.button() == Qt.MouseButton.LeftButton and self._rotation_dragging:
            self._end_rotation_drag()
            event.accept()
            return

        if self._fixed_roi_enabled and self._moving_fixed_roi and event.button() == Qt.MouseButton.LeftButton:
            self._moving_fixed_roi = False
            if self._roi_item is not None:
                self.roi_changed.emit(self._roi_item.rect())
            event.accept()
            return

        if self._drawing and event.button() == Qt.MouseButton.LeftButton:
            self._drawing = False
            if self._roi_item is not None:
                rect = self._roi_item.rect()
                if rect.width() <= 5 or rect.height() <= 5:
                    # Too small — a click, not a box.
                    self.clear_region()
                elif self._is_single_band_drag(rect):
                    self.clear_region()
                    self._add_band_box(rect)
                else:
                    if self._fixed_roi_enabled and self._fixed_roi_size is None:
                        self._fixed_roi_size = QSizeF(rect.width(), rect.height())
                        self._fixed_roi_viewport_size = None
                    self.roi_changed.emit(rect)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def _is_single_band_drag(self, rect: QRectF) -> bool:
        """A drag about the size of one band box adds a box by hand.

        Anything wider spans several lanes and is a region to detect in.
        """
        if not self._quant_auto_review or not self._auto_band_items:
            return False
        widths = sorted(item.rect().width() for item in self._auto_band_items)
        return rect.width() < 1.5 * widths[len(widths) // 2]

    def _add_band_box(self, rect: QRectF) -> None:
        if self._pixmap_item is None:
            return
        item = EditableBandRectItem(
            rect,
            self._pixmap_item.sceneBoundingRect(),
            self._emit_auto_rois_changed,
        )
        position = self._lane_frame_position_for_rect(rect)
        if position is not None:
            row_index = self._auto_lane_frames[position].get("row_index")
            if row_index is not None:
                item.setData(0, int(row_index))
        item.set_limits_by_hand(True)
        item.set_editing_enabled(True)
        self._scene.addItem(item)
        self._auto_band_items.append(item)
        # Not selected on purpose: a hand-drawn box keeps its own size.
        self._emit_auto_rois_changed()

    def wheelEvent(self, event: QWheelEvent) -> None:
        if self._image_loading:
            event.accept()
            return
        if self._pixmap_item is None:
            super().wheelEvent(event)
            return

        self.panel_interacted.emit()

        # Trackpad two-finger scroll usually provides pixelDelta -> pan.
        pixel_delta = event.pixelDelta()
        if not pixel_delta.isNull():
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - pixel_delta.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - pixel_delta.y())
            event.accept()
            return

        angle_y = event.angleDelta().y()
        if angle_y == 0:
            super().wheelEvent(event)
            return

        current_scale = self.transform().m11()
        zoom_factor = 1.15 if angle_y > 0 else 1.0 / 1.15
        next_scale = current_scale * zoom_factor
        if not (0.1 <= next_scale <= 8.0):
            event.accept()
            return
        self.scale(zoom_factor, zoom_factor)
        event.accept()

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if self._auto_edit_enabled and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            removed = False
            for item in list(self._auto_band_items):
                if item.isSelected():
                    self._scene.removeItem(item)
                    self._auto_band_items.remove(item)
                    removed = True
            if removed:
                self._emit_auto_rois_changed()
                event.accept()
                return
        nudges = {
            Qt.Key.Key_Left: (-1.0, 0.0),
            Qt.Key.Key_Right: (1.0, 0.0),
            Qt.Key.Key_Up: (0.0, -1.0),
            Qt.Key.Key_Down: (0.0, 1.0),
        }
        if self._auto_edit_enabled and event.key() in nudges:
            selected = [item for item in self._auto_band_items if item.isSelected()]
            if selected:
                dx, dy = nudges[event.key()]
                step = 5.0 if event.modifiers() & Qt.KeyboardModifier.ShiftModifier else 1.0
                for item in selected:
                    before = item.scene_rect()
                    # setPos runs through itemChange, which keeps the box inside the image.
                    item.setPos(item.pos() + QPointF(dx * step, dy * step))
                    item.keep_group(before, resized=False)
                self._emit_auto_rois_changed()
                event.accept()
                return
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.setDragMode(QGraphicsView.DragMode.ScrollHandDrag)
            self.setCursor(Qt.CursorShape.OpenHandCursor)
        super().keyPressEvent(event)

    def keyReleaseEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Space and not event.isAutoRepeat():
            self.setDragMode(QGraphicsView.DragMode.NoDrag)
            self.setCursor(Qt.CursorShape.CrossCursor)
        super().keyReleaseEvent(event)

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _clamp_to_image(self, pt: QPointF) -> QPointF:
        b = self._pixmap_item.sceneBoundingRect()
        return QPointF(
            max(b.left(), min(b.right(), pt.x())),
            max(b.top(), min(b.bottom(), pt.y())),
        )

    def _scene_size_for_viewport_size(self, size: QSizeF) -> QSizeF:
        transform = self.transform()
        sx = abs(transform.m11()) or 1.0
        sy = abs(transform.m22()) or 1.0
        return QSizeF(size.width() / sx, size.height() / sy)

    def _current_fixed_roi_scene_size(self) -> QSizeF | None:
        if self._fixed_roi_viewport_size is not None:
            self._fixed_roi_size = self._scene_size_for_viewport_size(self._fixed_roi_viewport_size)
        return QSizeF(self._fixed_roi_size) if self._fixed_roi_size is not None else None

    def _set_fixed_roi_top_left(self, top_left: QPointF) -> None:
        fixed_size = self._current_fixed_roi_scene_size()
        if self._pixmap_item is None or fixed_size is None:
            return
        bounds = self._pixmap_item.sceneBoundingRect()
        width = min(fixed_size.width(), bounds.width())
        height = min(fixed_size.height(), bounds.height())
        x = max(bounds.left(), min(bounds.right() - width, top_left.x()))
        y = max(bounds.top(), min(bounds.bottom() - height, top_left.y()))
        rect = QRectF(x, y, width, height)
        if self._roi_item is None:
            pen = QPen(QColor(COLOR_ACCENT), 2, Qt.PenStyle.SolidLine)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            fill = QBrush(QColor(138, 180, 160, 38))
            self._roi_item = self._scene.addRect(rect, pen, fill)
            self._roi_item.setZValue(10)
        else:
            self._roi_item.setRect(rect)
