"""Moving round a picture with a trackpad or a mouse, the same in every canvas.

Two fingers moved on a trackpad  -> the picture moves with them, in any direction.
Two fingers pinched              -> zoom, at the pointer.
Mouse wheel                      -> the picture moves up and down (Shift: sideways).
Ctrl (Cmd on a Mac) + wheel      -> zoom, at the pointer.

A pinch arrives in two ways: macOS sends a native zoom gesture, and Windows
precision touchpads send a wheel event with Ctrl held, so the Ctrl + wheel rule
serves both the mouse and the Windows pinch.
"""
from __future__ import annotations

import math

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import QGraphicsView

# One notch of a usual mouse wheel is 120 angle units.
_PAN_PIXELS_PER_ANGLE_UNIT = 0.5        # one notch moves the picture 60 px
_ZOOM_PER_ANGLE_UNIT = 0.0012           # one notch zooms about 15%
_ZOOM_PER_PIXEL = 0.01
_MAX_ZOOM_STEP = 1.2                    # no single event zooms more than this


def _delta(event, name: str):
    getter = getattr(event, name, None)
    if getter is None:
        return 0, 0
    point = getter()
    return point.x(), point.y()


def _modifiers(event):
    getter = getattr(event, "modifiers", None)
    return getter() if getter is not None else Qt.KeyboardModifier.NoModifier


def zoom_view(view: QGraphicsView, factor: float, lowest: float, highest: float) -> bool:
    """Zoom *view* by *factor* at the pointer, kept between *lowest* and *highest*."""
    if not math.isfinite(factor) or factor <= 0:
        return False
    factor = max(1.0 / _MAX_ZOOM_STEP, min(_MAX_ZOOM_STEP, factor))
    current = max(abs(view.transform().m11()), 1e-9)
    target = max(lowest, min(highest, current * factor))
    factor = target / current
    if abs(factor - 1.0) < 1e-6:
        return False
    view.scale(factor, factor)
    return True


def handle_wheel(view: QGraphicsView, event, lowest: float, highest: float) -> bool:
    """Act on a wheel or two-finger scroll event. True when the view took it."""
    pixel_x, pixel_y = _delta(event, "pixelDelta")
    angle_x, angle_y = _delta(event, "angleDelta")
    modifiers = _modifiers(event)

    if modifiers & Qt.KeyboardModifier.ControlModifier:
        if pixel_y:
            factor = math.exp(pixel_y * _ZOOM_PER_PIXEL)
        elif angle_y:
            factor = math.exp(angle_y * _ZOOM_PER_ANGLE_UNIT)
        else:
            return False
        zoom_view(view, factor, lowest, highest)
        return True

    if pixel_x or pixel_y:
        move_x, move_y = float(pixel_x), float(pixel_y)
    elif angle_x or angle_y:
        move_x = angle_x * _PAN_PIXELS_PER_ANGLE_UNIT
        move_y = angle_y * _PAN_PIXELS_PER_ANGLE_UNIT
    else:
        return False
    if modifiers & Qt.KeyboardModifier.ShiftModifier and not move_x:
        move_x, move_y = move_y, 0.0     # Shift + wheel moves sideways
    horizontal = view.horizontalScrollBar()
    vertical = view.verticalScrollBar()
    horizontal.setValue(horizontal.value() - int(round(move_x)))
    vertical.setValue(vertical.value() - int(round(move_y)))
    return True


def handle_native_gesture(view: QGraphicsView, event, lowest: float, highest: float) -> bool:
    """Act on a trackpad pinch (macOS). True when the view took it."""
    if event.type() != QEvent.Type.NativeGesture:
        return False
    if event.gestureType() != Qt.NativeGestureType.ZoomNativeGesture:
        return False
    zoom_view(view, 1.0 + float(event.value()), lowest, highest)
    return True
