"""Scroll moves the picture, pinch or Ctrl + scroll zooms, in the blot canvas."""
from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import numpy as np
import pytest
from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QImage, QPixmap
from PySide6.QtWidgets import QApplication

from gui.image_canvas import ImageCanvas
from gui.view_navigation import handle_native_gesture, handle_wheel, zoom_view


class _Wheel:
    def __init__(self, *, angle=(0, 0), pixel=(0, 0), modifiers=Qt.KeyboardModifier.NoModifier):
        self._angle, self._pixel, self._modifiers = angle, pixel, modifiers
        self.accepted = False

    def angleDelta(self):
        return QPoint(*self._angle)

    def pixelDelta(self):
        return QPoint(*self._pixel)

    def modifiers(self):
        return self._modifiers

    def accept(self):
        self.accepted = True

    def ignore(self):
        self.accepted = False


class _Pinch:
    def __init__(self, value, kind=Qt.NativeGestureType.ZoomNativeGesture):
        self._value, self._kind = value, kind

    def type(self):
        return QEvent.Type.NativeGesture

    def gestureType(self):
        return self._kind

    def value(self):
        return self._value


@pytest.fixture()
def canvas():
    app = QApplication.instance() or QApplication([])
    view = ImageCanvas()
    view.resize(300, 200)
    image = QImage(np.full((400, 600), 200, np.uint8).tobytes(), 600, 400, 600,
                   QImage.Format.Format_Grayscale8).copy()
    view._pixmap_item = view._scene.addPixmap(QPixmap.fromImage(image))
    view._scene.setSceneRect(view._pixmap_item.sceneBoundingRect())
    view.resetTransform()
    view.scale(2.0, 2.0)
    view.horizontalScrollBar().setValue(view.horizontalScrollBar().maximum() // 2)
    view.verticalScrollBar().setValue(view.verticalScrollBar().maximum() // 2)
    yield view
    view.deleteLater()
    app.processEvents()


def _where(view):
    return view.horizontalScrollBar().value(), view.verticalScrollBar().value()


def test_two_finger_scroll_moves_the_picture_in_both_directions(canvas):
    x0, y0 = _where(canvas)
    event = _Wheel(pixel=(-30, -20))
    canvas.wheelEvent(event)
    assert event.accepted
    assert _where(canvas) == (x0 + 30, y0 + 20)
    assert canvas.transform().m11() == pytest.approx(2.0)


def test_mouse_wheel_moves_the_picture_up_and_down_and_does_not_zoom(canvas):
    x0, y0 = _where(canvas)
    canvas.wheelEvent(_Wheel(angle=(0, -120)))
    assert _where(canvas) == (x0, y0 + 60)
    assert canvas.transform().m11() == pytest.approx(2.0)


def test_shift_wheel_moves_the_picture_sideways(canvas):
    x0, y0 = _where(canvas)
    canvas.wheelEvent(_Wheel(angle=(0, -120), modifiers=Qt.KeyboardModifier.ShiftModifier))
    assert _where(canvas) == (x0 + 60, y0)


def test_ctrl_wheel_zooms_in_and_out(canvas):
    canvas.wheelEvent(_Wheel(angle=(0, 120), modifiers=Qt.KeyboardModifier.ControlModifier))
    zoomed_in = canvas.transform().m11()
    assert 2.0 < zoomed_in <= 2.4 + 1e-9
    canvas.wheelEvent(_Wheel(angle=(0, -120), modifiers=Qt.KeyboardModifier.ControlModifier))
    assert canvas.transform().m11() == pytest.approx(2.0)


def test_pinch_zooms_and_stays_inside_the_limits(canvas):
    assert handle_native_gesture(canvas, _Pinch(0.1), 0.1, 8.0)
    assert canvas.transform().m11() == pytest.approx(2.2)
    for _ in range(40):
        handle_native_gesture(canvas, _Pinch(0.5), 0.1, 8.0)
    assert canvas.transform().m11() == pytest.approx(8.0)
    for _ in range(80):
        handle_native_gesture(canvas, _Pinch(-0.5), 0.1, 8.0)
    assert canvas.transform().m11() == pytest.approx(0.1)


def test_other_gestures_and_empty_events_are_left_alone(canvas):
    assert not handle_native_gesture(
        canvas, _Pinch(0.3, Qt.NativeGestureType.RotateNativeGesture), 0.1, 8.0)
    assert not handle_wheel(canvas, _Wheel(), 0.1, 8.0)
    assert not zoom_view(canvas, float("nan"), 0.1, 8.0)
    assert canvas.transform().m11() == pytest.approx(2.0)


def test_nothing_moves_while_an_image_is_loading(canvas):
    canvas._image_loading = True
    before = _where(canvas)
    canvas.wheelEvent(_Wheel(pixel=(-30, -20)))
    assert _where(canvas) == before
