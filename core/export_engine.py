"""core/export_engine.py — PDF, TIFF, and PPTX figure export.

PDF export: the figure is painted on a one-page PDF (QPdfWriter): text as
text, lines as lines, every blot strip as its own picture.

PPTX export: uses python-pptx (OPTIONAL).  If the library is unavailable the
module still loads cleanly; only PPTX_AVAILABLE is set to False and callers
must check it before calling PPTXExporter.export().

TIFF export: writes an exact FigureCanvas snapshot as lossless LZW-compressed
RGB TIFF at 1200 dpi (600 for a figure too large for that), with the
resolution written into the file.

Image cropping for PPTX is performed in Python (via QImage) BEFORE the image
is inserted into the presentation.  PowerPoint's crop tool is NOT used.
"""
from __future__ import annotations

import io
import math
import os
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import numpy as np
from PIL import Image
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF
from PySide6.QtGui import (
    QColor, QImage, QPainter,
)

from core.image_transform import (
    ImageTransformParams,
    apply_geometry_to_display,
    default_display_params,
    geometry_transform_from_dict,
    image_array_to_uint16_luminance,
    image_transform_from_dict,
    transform_pixels_16_to_8,
)
from core.band_auto_fit import aspect_fit_placement
from core.layout_engine import (
    EXPORT_DPI, LayoutItem, LayoutResult, SCREEN_DPI, SCREEN_SCALE,
    emu_to_pt, pt_to_emu, pt_to_px,
)

# ── Optional python-pptx dependency ──────────────────────────────────────────
try:
    from pptx import Presentation as _Presentation
    from pptx.util import Emu as _Emu, Pt as _Pt
    from pptx.enum.text import (
        MSO_AUTO_SIZE as _MSO_AUTO_SIZE,
        MSO_VERTICAL_ANCHOR as _MSO_VERTICAL_ANCHOR,
        PP_ALIGN as _PP_ALIGN,
    )
    from pptx.dml.color import RGBColor as _RGBColor
    PPTX_AVAILABLE = True
except ImportError:
    PPTX_AVAILABLE = False


def _require_pptx() -> None:
    if not PPTX_AVAILABLE:
        raise RuntimeError(
            "python-pptx is not installed.  Run: pip install python-pptx"
        )


# ── Shared image utilities ────────────────────────────────────────────────────

# PowerPoint and Qt use different text rasterizers. These constants bias the
# editable PPTX output toward the live FigureCanvas preview.
_PPTX_FONT_SCALE = ((SCREEN_DPI / 72.0) / SCREEN_SCALE) * 0.78

# New presentations use the same 16:9 canvas as a standard widescreen
# PowerPoint slide. The figure is enlarged until it covers half of the slide;
# a long, flat one, which cannot, goes from margin to margin.
_PPTX_SLIDE_WIDTH_PT = 960.0
_PPTX_SLIDE_HEIGHT_PT = 540.0
_PPTX_LEFT_MARGIN_PT = 36.0
_PPTX_TOP_MARGIN_PT = 54.0
_PPTX_EDGE_MARGIN_PT = 36.0
_PPTX_FIGURE_AREA_RATIO = 0.5


@dataclass(frozen=True)
class _PPTXPlacement:
    """Uniform PT-space transform that fits a figure on a slide."""

    scale: float
    offset_x_pt: float
    offset_y_pt: float

    def x(self, value_pt: float) -> float:
        return self.offset_x_pt + value_pt * self.scale

    def y(self, value_pt: float) -> float:
        return self.offset_y_pt + value_pt * self.scale


def _item_bounds_pt(item: LayoutItem) -> tuple[float, float, float, float]:
    """Return the visible axis-aligned bounds of one exported item in PT."""
    if item.kind == "line":
        x2 = item.x_pt + item.w_pt
        y2 = item.y_pt + item.h_pt
        inset = max(0.0, item.line_width_pt) / 2.0
        return (
            min(item.x_pt, x2) - inset,
            min(item.y_pt, y2) - inset,
            max(item.x_pt, x2) + inset,
            max(item.y_pt, y2) + inset,
        )

    left = min(item.x_pt, item.x_pt + item.w_pt)
    top = min(item.y_pt, item.y_pt + item.h_pt)
    width = abs(item.w_pt)
    height = abs(item.h_pt)
    if not item.rotation:
        return left, top, left + width, top + height

    radians = math.radians(item.rotation)
    rotated_w = abs(width * math.cos(radians)) + abs(height * math.sin(radians))
    rotated_h = abs(width * math.sin(radians)) + abs(height * math.cos(radians))
    center_x = left + width / 2.0
    center_y = top + height / 2.0
    return (
        center_x - rotated_w / 2.0,
        center_y - rotated_h / 2.0,
        center_x + rotated_w / 2.0,
        center_y + rotated_h / 2.0,
    )


def _slide_fit(
    content_width_pt: float,
    content_height_pt: float,
    slide_width_pt: float,
    slide_height_pt: float,
) -> tuple[float, float, float]:
    """Return (left margin, top margin, scale) for content placed on a slide.

    Small content is enlarged, in proportion, to half of the slide's area or
    as far as the margins allow; only content too large for them is reduced.
    """
    left_margin = min(_PPTX_LEFT_MARGIN_PT, slide_width_pt * 0.04)
    top_margin = min(_PPTX_TOP_MARGIN_PT, slide_height_pt * 0.10)
    right_margin = min(_PPTX_EDGE_MARGIN_PT, slide_width_pt * 0.04)
    bottom_margin = min(_PPTX_EDGE_MARGIN_PT, slide_height_pt * 0.07)
    available_width = max(1.0, slide_width_pt - left_margin - right_margin)
    available_height = max(1.0, slide_height_pt - top_margin - bottom_margin)
    content_width_pt = max(1.0, content_width_pt)
    content_height_pt = max(1.0, content_height_pt)
    half_slide = math.sqrt(
        _PPTX_FIGURE_AREA_RATIO * slide_width_pt * slide_height_pt
        / (content_width_pt * content_height_pt)
    )
    scale = min(
        max(1.0, half_slide),
        available_width / content_width_pt,
        available_height / content_height_pt,
    )
    return left_margin, top_margin, scale


def _fit_layout_to_slide(
    layout: LayoutResult,
    slide_width_pt: float,
    slide_height_pt: float,
) -> _PPTXPlacement:
    """Place content at the upper-left margins of a slide, sized by ``_slide_fit``."""
    exported_items = [item for item in layout.items if item.kind != "divider"]
    if exported_items:
        bounds = [_item_bounds_pt(item) for item in exported_items]
        left = min(value[0] for value in bounds)
        top = min(value[1] for value in bounds)
        right = max(value[2] for value in bounds)
        bottom = max(value[3] for value in bounds)
    else:
        left = top = 0.0
        right = max(1.0, layout.canvas_width_pt)
        bottom = max(1.0, layout.canvas_height_pt)

    left_margin, top_margin, scale = _slide_fit(
        right - left,
        bottom - top,
        slide_width_pt,
        slide_height_pt,
    )
    return _PPTXPlacement(
        scale=scale,
        offset_x_pt=left_margin - left * scale,
        offset_y_pt=top_margin - top * scale,
    )


def _fit_rect_to_slide(
    content_width_pt: float,
    content_height_pt: float,
    slide_width_pt: float,
    slide_height_pt: float,
) -> tuple[float, float, float, float]:
    """Return the upper-left rectangle of a raster export, sized by ``_slide_fit``."""
    left, top, scale = _slide_fit(
        content_width_pt,
        content_height_pt,
        slide_width_pt,
        slide_height_pt,
    )
    width = max(1.0, content_width_pt) * scale
    height = max(1.0, content_height_pt) * scale
    return (
        left,
        top,
        width,
        height,
    )


def _crop_bounds(
    shape: tuple[int, int], crop_px: dict | None, *, whole_pixels_around: bool = False
) -> tuple[int, int, int, int]:
    """The pixel columns and rows (left, top, right, bottom) a crop box takes.

    A crop box may end between two pixels.  Usually it is rounded to the
    nearest pixel; with ``whole_pixels_around`` every pixel it touches is kept.
    """
    img_h, img_w = shape
    if not crop_px:
        return 0, 0, img_w, img_h
    x = float(crop_px.get("x", 0.0))
    y = float(crop_px.get("y", 0.0))
    w = float(crop_px.get("w", img_w - x))
    h = float(crop_px.get("h", img_h - y))
    if whole_pixels_around:
        # A box that ends a hair past a pixel edge does not take the next pixel.
        left, top = math.floor(x + 1e-6), math.floor(y + 1e-6)
        right, bottom = math.ceil(x + w - 1e-6), math.ceil(y + h - 1e-6)
    else:
        left, top = int(round(x)), int(round(y))
        right, bottom = left + max(1, int(round(w))), top + max(1, int(round(h)))
    left = max(0, min(img_w - 1, left))
    top = max(0, min(img_h - 1, top))
    right = max(left + 1, min(img_w, right))
    bottom = max(top + 1, min(img_h, bottom))
    return left, top, right, bottom


def _crop_array(
    pixels: np.ndarray, crop_px: dict | None, *, whole_pixels_around: bool = False
) -> np.ndarray:
    if not crop_px:
        return pixels
    img_h, img_w = pixels.shape
    if img_w <= 0 or img_h <= 0:
        return pixels[0:0, 0:0]
    left, top, right, bottom = _crop_bounds(
        (img_h, img_w), crop_px, whole_pixels_around=whole_pixels_around
    )
    return pixels[top:bottom, left:right]


def crop_box_in_whole_pixels(
    image_size: tuple[int, int], crop_px: dict | None
) -> tuple[float, float, float, float]:
    """Where a crop box lies inside the whole pixels cut out around it.

    ``image_size`` is (width, height) of the image the box was cut from.
    Returns (x, y, width, height) inside the image ``crop_qimage_around``
    gives: showing just that part shows the crop box exactly, also when it
    ends between two pixels.
    """
    img_w, img_h = image_size
    left, top, right, bottom = _crop_bounds(
        (img_h, img_w), crop_px, whole_pixels_around=True
    )
    if not crop_px:
        return 0.0, 0.0, float(right - left), float(bottom - top)
    x = float(crop_px.get("x", 0.0))
    y = float(crop_px.get("y", 0.0))
    w = float(crop_px.get("w", img_w - x))
    h = float(crop_px.get("h", img_h - y))
    view_left = min(max(x, left), right - 1e-6)
    view_top = min(max(y, top), bottom - 1e-6)
    view_right = max(view_left + 1e-6, min(x + w, right))
    view_bottom = max(view_top + 1e-6, min(y + h, bottom))
    return view_left - left, view_top - top, view_right - view_left, view_bottom - view_top


def _open_for_display(
    image_path: str, image_transform: dict | None
) -> tuple[np.ndarray, ImageTransformParams]:
    """The pixels of an image file, and the display settings to show them with.

    Without saved settings the image is shown the way the Quantify view first
    shows it (Image Lab's stored settings, or an auto scale).
    """
    with Image.open(image_path) as img:
        source = np.array(img)
        default_tone = default_display_params(img, source)
        pixels = image_array_to_uint16_luminance(source)
    tone = (
        image_transform_from_dict(image_transform, default_inverted=default_tone.inverted)
        if image_transform
        else default_tone
    )
    return pixels, tone


def whole_blot_as_shown(
    image_path: str,
    image_transform: dict | None = None,
    geometry_transform: dict | None = None,
) -> tuple[np.ndarray, ImageTransformParams]:
    """A whole image file with the display and geometry a figure strip was cut with."""
    pixels, tone = _open_for_display(image_path, image_transform)
    display = transform_pixels_16_to_8(pixels, tone)
    return apply_geometry_to_display(
        display, geometry_transform_from_dict(geometry_transform)
    ), tone


def _render_crop(
    image_path: str,
    crop_px: dict | None,
    image_transform: dict | None = None,
    geometry_transform: dict | None = None,
    *,
    whole_pixels_around: bool = False,
) -> tuple[QImage, tuple[int, int]]:
    """The cropped image, and the (width, height) of the image it was cut from."""
    try:
        pixels, tone = _open_for_display(image_path, image_transform)
    except Exception:
        return QImage(), (0, 0)
    geometry = geometry_transform_from_dict(geometry_transform)
    if geometry.is_identity():
        full_size = (int(pixels.shape[1]), int(pixels.shape[0]))
        if crop_px:
            pixels = _crop_array(pixels, crop_px, whole_pixels_around=whole_pixels_around)
        if pixels.size == 0:
            return QImage(), (0, 0)
        display = transform_pixels_16_to_8(pixels, tone)
    else:
        # Geometry belongs to presentation. Render it over the full immutable
        # source first, then apply the Canvas-space crop saved by the project.
        display = transform_pixels_16_to_8(pixels, tone)
        display = apply_geometry_to_display(display, geometry)
        full_size = (int(display.shape[1]), int(display.shape[0]))
        display = _crop_array(display, crop_px, whole_pixels_around=whole_pixels_around)
        if display.size == 0:
            return QImage(), (0, 0)
    display = np.ascontiguousarray(display)
    height, width = display.shape
    return QImage(
        display.data,
        width,
        height,
        display.strides[0],
        QImage.Format.Format_Grayscale8,
    ).copy(), full_size


def _crop_qimage(
    image_path: str,
    crop_px: dict | None,
    image_transform: dict | None = None,
    geometry_transform: dict | None = None,
) -> QImage:
    """Load *image_path* and crop to *crop_px* (IMAGE_PX coordinates).

    Returns a null QImage if the file is missing or unreadable.
    The crop rect is applied in the source image's own pixel space, rounded
    to whole pixels.  No coordinate-space conversion is performed here.
    """
    return _render_crop(image_path, crop_px, image_transform, geometry_transform)[0]


def crop_qimage_around(
    image_path: str,
    crop_px: dict | None,
    image_transform: dict | None = None,
    geometry_transform: dict | None = None,
) -> tuple[QImage, tuple[float, float, float, float]]:
    """The whole pixels round a crop box, and where the box lies in them.

    A crop box seldom ends on a pixel edge.  Rounded to whole pixels it no
    longer has the proportions of its frame, and a strip that keeps its
    proportions then stands a little short of the frame on two sides.  Draw
    the returned (x, y, width, height) part of the image instead: that is the
    crop box itself.
    """
    image, full_size = _render_crop(
        image_path, crop_px, image_transform, geometry_transform,
        whole_pixels_around=True,
    )
    if image.isNull():
        return image, (0.0, 0.0, 0.0, 0.0)
    return image, crop_box_in_whole_pixels(full_size, crop_px)


def _qimage_to_png_bytes(image: QImage) -> bytes | None:
    if image.isNull():
        return None
    # Encode in memory; no temp file is needed just to obtain PNG bytes.
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    try:
        if not image.save(buffer, "PNG"):
            return None
    finally:
        buffer.close()
    return bytes(data.data())


def _overwrite_file_contents(source_path: str, target_path: Path) -> None:
    """Copy file data into an existing inode and durably flush it.

    Keeping the inode preserves the target's permissions, ownership, Finder
    information, extended attributes, and resource forks. This also prevents
    Finder from briefly treating an updated PPTX as a deleted/recreated file.
    """
    with open(source_path, "rb") as source, open(target_path, "r+b") as target:
        target.seek(0)
        shutil.copyfileobj(source, target, length=1024 * 1024)
        target.truncate()
        target.flush()
        os.fsync(target.fileno())


def _save_presentation_safely(prs, output_path: str) -> None:  # type: ignore[no-untyped-def]
    """Save through a verified temp file while preserving an existing file.

    A new destination is installed atomically. For an existing destination,
    validated bytes are written into the original inode so filesystem metadata
    and Finder identity remain intact; a same-directory backup permits recovery
    if that final write or verification fails.
    """
    target = Path(output_path)
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(
        prefix=f".{target.stem}-",
        suffix=".pptx",
        dir=str(target.parent),
    )
    os.close(fd)
    backup: str | None = None
    try:
        prs.save(tmp)
        if not zipfile.is_zipfile(tmp):
            raise RuntimeError("PPTX export produced an invalid PowerPoint package.")
        _Presentation(tmp)

        if not target.exists():
            os.replace(tmp, target)
            return

        backup_fd, backup = tempfile.mkstemp(
            prefix=f".{target.stem}-backup-",
            suffix=target.suffix,
            dir=str(target.parent),
        )
        os.close(backup_fd)
        shutil.copyfile(target, backup)
        try:
            _overwrite_file_contents(tmp, target)
            if not zipfile.is_zipfile(target):
                raise RuntimeError(
                    "PPTX export produced an invalid PowerPoint package."
                )
            _Presentation(target)
        except Exception:
            _overwrite_file_contents(backup, target)
            raise
    finally:
        for temporary_path in (tmp, backup):
            if not temporary_path:
                continue
            try:
                if Path(temporary_path).exists():
                    os.unlink(temporary_path)
            except OSError:
                pass


# ── PDF exporter ──────────────────────────────────────────────────────────────

class PDFExporter:
    """Writes the figure to a one-page PDF of the figure's size.

    The page is painted, not photographed: text stays text, lines stay lines
    and every blot strip is put in as its own picture with the pixels it has,
    so the page is sharp at any size and its text can be selected.
    """

    def export_painted(
        self,
        paint_page: Callable[[QPainter, QRectF], object],
        canvas_width_pt: float,
        canvas_height_pt: float,
        output_path: str,
    ) -> None:
        """Write a one-page PDF; ``paint_page(painter, target)`` paints the figure.

        ``target`` is the whole page in the painter's units.  Whatever
        ``paint_page`` returns, False means that there was nothing to paint.
        """
        if canvas_width_pt <= 0.0 or canvas_height_pt <= 0.0:
            raise RuntimeError("PDF export could not render the figure.")

        from PySide6.QtCore import QMarginsF, QSizeF
        from PySide6.QtGui import QPageSize, QPdfWriter

        target_path = Path(output_path)
        target_path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            prefix=f".{target_path.stem}-", suffix=".pdf", dir=str(target_path.parent),
        )
        os.close(fd)
        try:
            writer = QPdfWriter(tmp)
            # Text is set for the dots per inch of the page it is painted on.
            # With the dots per inch of the screen, every letter lands where
            # it is on screen; lines and pictures do not depend on this number.
            resolution = max(1, int(QImage(1, 1, QImage.Format.Format_RGB32).logicalDpiY()))
            writer.setResolution(resolution)
            writer.setPageSize(QPageSize(
                QSizeF(canvas_width_pt, canvas_height_pt), QPageSize.Unit.Point,
            ))
            writer.setPageMargins(QMarginsF(0.0, 0.0, 0.0, 0.0))

            painter = QPainter(writer)
            painted: object = None
            try:
                painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                # Blot pictures go in as they are, never as JPEG.
                painter.setRenderHint(QPainter.RenderHint.LosslessImageRendering, True)
                target = QRectF(
                    0.0, 0.0,
                    pt_to_px(canvas_width_pt, resolution),
                    pt_to_px(canvas_height_pt, resolution),
                )
                painted = paint_page(painter, target)
            finally:
                painter.end()
            del writer
            if painted is False:
                raise RuntimeError("PDF export could not render the figure.")
            os.replace(tmp, target_path)
        finally:
            try:
                if Path(tmp).exists():
                    os.unlink(tmp)
            except OSError:
                pass


# ── TIFF exporter ─────────────────────────────────────────────────────────────

class TIFFExporter:
    """Writes a lossless, publication-resolution raster snapshot as TIFF."""

    DEFAULT_DPI = int(EXPORT_DPI)
    # A figure is exported at the first of these at which it has no more dots
    # than MAX_PIXELS.  Journals ask for 500 to 600 dpi for a figure that
    # mixes a picture with text and lines, and 1000 to 1200 for line art.
    DPI_STEPS = (EXPORT_DPI, 600.0, 300.0)
    # 80 million dots are 240 MB while the file is written: a figure of up
    # to about 55 square inches (7.4 x 7.4 in) at 1200 dpi.
    MAX_PIXELS = 80_000_000

    @staticmethod
    def render_scale_for_dpi(dpi: float = EXPORT_DPI) -> float:
        """Return the FigureCanvas scene-render scale for the requested DPI."""
        dpi = float(dpi)
        if dpi <= 0.0:
            raise ValueError("TIFF DPI must be greater than zero.")
        return dpi / (72.0 * SCREEN_SCALE)

    @classmethod
    def dpi_for_size(cls, width_pt: float, height_pt: float) -> float:
        """The resolution a figure of this size (in points) is exported at."""
        square_inches = max(0.0, float(width_pt)) * max(0.0, float(height_pt)) / (72.0 * 72.0)
        for dpi in cls.DPI_STEPS:
            if square_inches * dpi * dpi <= cls.MAX_PIXELS:
                return float(dpi)
        return float(cls.DPI_STEPS[-1])

    def export_image(
        self,
        image: QImage,
        output_path: str,
        *,
        dpi: float = EXPORT_DPI,
    ) -> None:
        """Save *image* as an RGB TIFF with lossless LZW compression."""
        if image.isNull():
            raise RuntimeError("TIFF export could not render the figure snapshot.")
        dpi = float(dpi)
        if dpi <= 0.0:
            raise ValueError("TIFF DPI must be greater than zero.")

        # The dots go to the TIFF writer as they lie in memory: a large
        # figure is not packed into a PNG and unpacked again on the way.
        rgb = (
            image if image.format() == QImage.Format.Format_RGB888
            else image.convertToFormat(QImage.Format.Format_RGB888)
        )
        if rgb.isNull():
            raise RuntimeError("TIFF export could not encode the figure snapshot.")

        with Image.frombuffer(
            "RGB", (rgb.width(), rgb.height()), rgb.constBits(),
            "raw", "RGB", rgb.bytesPerLine(), 1,
        ) as source:
            self._save(source, Path(output_path), dpi)

    def export_png(self, data: bytes, output_path: str, *, dpi: float = EXPORT_DPI) -> None:
        """Save a picture held as PNG data as an RGB TIFF with lossless LZW compression."""
        with Image.open(io.BytesIO(data)) as picture:
            self._save(picture.convert("RGB"), Path(output_path), float(dpi))

    @staticmethod
    def _save(source: Image.Image, target: Path, dpi: float) -> None:
        target.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(
            prefix=f".{target.stem}-",
            suffix=".tiff",
            dir=str(target.parent),
        )
        os.close(fd)
        try:
            source.save(
                tmp,
                format="TIFF",
                compression="tiff_lzw",
                dpi=(dpi, dpi),
            )
            with Image.open(tmp) as check:
                check.load()
                if check.format != "TIFF" or check.size != source.size:
                    raise RuntimeError("TIFF export produced an invalid image.")
            os.replace(tmp, target)
        finally:
            try:
                if Path(tmp).exists():
                    os.unlink(tmp)
            except OSError:
                pass


# ── PPTX exporter ─────────────────────────────────────────────────────────────

class PPTXExporter:
    """Renders a LayoutResult to a PPTX file.

    Each blot → add_picture() with Python-cropped image (no PowerPoint crop).
    Each label → add_textbox() (independently editable in PowerPoint).
    Each line  → add_connector().
    """

    def export(self, layout: LayoutResult, output_path: str) -> None:
        _require_pptx()

        prs = _Presentation()
        slide_w = pt_to_emu(_PPTX_SLIDE_WIDTH_PT)
        slide_h = pt_to_emu(_PPTX_SLIDE_HEIGHT_PT)
        prs.slide_width = slide_w
        prs.slide_height = slide_h

        layout_obj = prs.slide_layouts[6]   # blank layout
        slide = prs.slides.add_slide(layout_obj)

        self._add_layout_items(
            slide,
            layout,
            emu_to_pt(prs.slide_width),
            emu_to_pt(prs.slide_height),
        )

        _save_presentation_safely(prs, output_path)

    def export_append_slide(self, layout: LayoutResult, existing_path: str) -> None:
        """Append a new slide to an existing PPTX file and save in place."""
        _require_pptx()

        prs = _Presentation(existing_path)
        layout_obj = prs.slide_layouts[6]   # blank layout
        slide = prs.slides.add_slide(layout_obj)

        self._add_layout_items(
            slide,
            layout,
            emu_to_pt(prs.slide_width),
            emu_to_pt(prs.slide_height),
        )

        _save_presentation_safely(prs, existing_path)

    def export_image(
        self,
        image: QImage,
        canvas_width_pt: float,
        canvas_height_pt: float,
        output_path: str,
    ) -> None:
        """Export an exact raster snapshot of the figure as a PPTX slide."""
        _require_pptx()
        png_bytes = _qimage_to_png_bytes(image)
        if not png_bytes:
            raise RuntimeError("PPTX export could not render the figure snapshot.")

        prs = _Presentation()
        prs.slide_width = pt_to_emu(_PPTX_SLIDE_WIDTH_PT)
        prs.slide_height = pt_to_emu(_PPTX_SLIDE_HEIGHT_PT)
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        self._add_snapshot_picture(
            slide,
            png_bytes,
            canvas_width_pt,
            canvas_height_pt,
            emu_to_pt(prs.slide_width),
            emu_to_pt(prs.slide_height),
        )
        _save_presentation_safely(prs, output_path)

    @staticmethod
    def _add_snapshot_picture(
        slide,
        png_bytes: bytes,
        canvas_width_pt: float,
        canvas_height_pt: float,
        slide_width_pt: float,
        slide_height_pt: float,
    ):
        left, top, width, height = _fit_rect_to_slide(
            canvas_width_pt,
            canvas_height_pt,
            slide_width_pt,
            slide_height_pt,
        )
        return slide.shapes.add_picture(
            io.BytesIO(png_bytes),
            _Emu(pt_to_emu(left)),
            _Emu(pt_to_emu(top)),
            _Emu(pt_to_emu(width)),
            _Emu(pt_to_emu(height)),
        )

    # ── Item dispatch ──────────────────────────────────────────────────────

    def _add_layout_items(
        self,
        slide,
        layout: LayoutResult,
        slide_width_pt: float,
        slide_height_pt: float,
    ) -> None:  # type: ignore[type-arg]
        placement = _fit_layout_to_slide(layout, slide_width_pt, slide_height_pt)
        for item in sorted(layout.items, key=lambda i: i.z_order):
            self._add_item(slide, item, placement)

    def _add_item(  # type: ignore[type-arg,no-untyped-def]
        self,
        slide,
        item: LayoutItem,
        placement: _PPTXPlacement,
    ):
        left = _Emu(pt_to_emu(placement.x(item.x_pt)))
        top = _Emu(pt_to_emu(placement.y(item.y_pt)))
        width = _Emu(pt_to_emu(item.w_pt * placement.scale))
        height = _Emu(pt_to_emu(item.h_pt * placement.scale))

        if item.kind == "blot":
            return self._add_blot(
                slide,
                item,
                left,
                top,
                width,
                height,
                placement.scale,
            )

        elif item.kind in ("label", "mw", "title", "panel_letter", "table_cell"):
            return self._add_textbox(
                slide,
                item,
                left,
                top,
                width,
                height,
                placement.scale,
            )

        elif item.kind == "line":
            return self._add_line(slide, item, placement)

        # dividers are omitted from PPTX (visual noise at publication scale)
        return None

    def _add_blot(
        self,
        slide,
        item: LayoutItem,
        left,
        top,
        width,
        height,
        scale: float,
    ) -> None:
        if item.image_path and Path(item.image_path).exists():
            view = None
            if item.preserve_image_aspect:
                image, view = crop_qimage_around(
                    item.image_path,
                    item.image_crop_px,
                    item.image_transform,
                    geometry_transform=item.geometry_transform,
                )
            else:
                image = _crop_qimage(
                    item.image_path,
                    item.image_crop_px,
                    item.image_transform,
                    geometry_transform=item.geometry_transform,
                )
            png_bytes = _qimage_to_png_bytes(image)
            if png_bytes:
                buf = io.BytesIO(png_bytes)
                if view is not None:
                    view_x, view_y, view_w, view_h = view
                    placement = aspect_fit_placement(view_w, view_h, width, height)
                    picture_left = left + int(round(placement.x))
                    picture_top = top + int(round(placement.y))
                    picture_width = int(round(placement.width))
                    picture_height = int(round(placement.height))
                else:
                    picture_left = left
                    picture_top = top
                    picture_width = width
                    picture_height = height
                picture = slide.shapes.add_picture(
                    buf,
                    picture_left,
                    picture_top,
                    picture_width,
                    picture_height,
                )
                if view is not None:
                    # The picture holds the whole pixels round the crop box;
                    # PowerPoint's own crop shows the box itself, so the strip
                    # fills its frame as it does in the app.
                    picture.crop_left = view_x / image.width()
                    picture.crop_top = view_y / image.height()
                    picture.crop_right = max(0.0, 1.0 - (view_x + view_w) / image.width())
                    picture.crop_bottom = max(0.0, 1.0 - (view_y + view_h) / image.height())
                self._apply_blot_border(picture, scale)
                return picture
        # Placeholder rectangle when no image is available
        shape = slide.shapes.add_shape(
            1,  # MSO_SHAPE_TYPE.RECTANGLE
            left, top, width, height,
        )
        shape.fill.solid()
        shape.fill.fore_color.rgb = _RGBColor(0xD0, 0xD0, 0xD0)
        self._apply_blot_border(shape, scale)
        return shape

    @staticmethod
    def _apply_blot_border(shape, scale: float = 1.0) -> None:  # type: ignore[no-untyped-def]
        shape.line.color.rgb = _RGBColor(0x00, 0x00, 0x00)
        shape.line.width = _Pt(max(0.25, scale))

    def _add_textbox(
        self,
        slide,
        item: LayoutItem,
        left,
        top,
        width,
        height,
        scale: float,
    ) -> None:
        txb = slide.shapes.add_textbox(left, top, width, height)
        txb.rotation = item.rotation
        tf = txb.text_frame
        tf.word_wrap = False
        tf.auto_size = _MSO_AUTO_SIZE.NONE
        tf.vertical_anchor = _MSO_VERTICAL_ANCHOR.MIDDLE
        tf.margin_left = 0
        tf.margin_right = 0
        tf.margin_top = 0
        tf.margin_bottom = 0
        p = tf.paragraphs[0]
        p.space_before = _Pt(0)
        p.space_after = _Pt(0)
        p.line_spacing = 1.0

        # Alignment
        align_map = {
            "center": _PP_ALIGN.CENTER,
            "right":  _PP_ALIGN.RIGHT,
            "left":   _PP_ALIGN.LEFT,
        }
        p.alignment = align_map.get(item.align, _PP_ALIGN.LEFT)

        run = p.add_run()
        run.text = item.text
        run.font.name = item.font_family
        run.font.size = _Pt(item.font_size_pt * _PPTX_FONT_SCALE * scale)
        run.font.bold = item.bold
        run.font.italic = item.italic
        run.font.underline = item.underline
        run.font.color.rgb = _RGBColor(0x00, 0x00, 0x00)
        return txb

    def _add_line(
        self,
        slide,
        item: LayoutItem,
        placement: _PPTXPlacement,
    ) -> None:
        x1 = _Emu(pt_to_emu(placement.x(item.x_pt)))
        y1 = _Emu(pt_to_emu(placement.y(item.y_pt)))
        x2 = _Emu(pt_to_emu(placement.x(item.x_pt + item.w_pt)))
        y2 = _Emu(pt_to_emu(placement.y(item.y_pt + item.h_pt)))
        connector = slide.shapes.add_connector(1, x1, y1, x2, y2)
        color = QColor(item.line_color or "#AAAAAA")
        connector.line.color.rgb = _RGBColor(color.red(), color.green(), color.blue())
        connector.line.width = _Emu(
            pt_to_emu(item.line_width_pt * placement.scale)
        )
        # PowerPoint otherwise inherits the theme's effect reference, which can
        # render as a grey shadow below horizontal connector lines.
        connector.shadow.inherit = False
        return connector
