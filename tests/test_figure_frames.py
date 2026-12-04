"""Blot frames of a figure: one size in every panel, and emptied with Delete."""
from __future__ import annotations

from PySide6.QtCore import QEvent, Qt
from PySide6.QtGui import QKeyEvent

from core.figure_project import ImageBBox
from core.layout_engine import scene_to_pt
from test_quantify_flow import FlowCase


def _key(panel: int, slot: int) -> tuple:
    return (panel, slot, None, None, None, "blot")


class FigureFrameTests(FlowCase):
    def _two_panels(self):
        """Two panels of three frames; five are filled, as Auto fill fills them."""
        window = self._open(self._two_row_blot())
        image_path = window._slot_states[0]["path"]
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window
        figure._panels_spin.setValue(2)
        figure._blots_spin.setValue(3)
        figure._lanes_spin.setValue(3)
        figure._on_apply_structure(confirm=False)
        self._pump(0.3)
        crops = {
            (0, 0): (30, 16, 70, 22), (0, 1): (30, 50, 70, 14), (0, 2): (30, 16, 70, 18),
            (1, 0): (110, 16, 70, 26), (1, 1): (110, 50, 70, 12),
        }
        for (panel, index), (x, y, w, h) in crops.items():
            slot = figure._project.get_slot(panel, index)
            box = ImageBBox(x, y, w, h)
            slot.source_image_path = image_path
            slot.bounding_box = box
            slot.fit_box = box
            slot.preserve_image_aspect = True
            width_pt = scene_to_pt(figure._canvas._blot_frames[_key(panel, index)].rect().width())
            slot.display_height_pt = width_pt * h / w
            figure._level_strip_heights(width_pt)
        figure._recompute_and_refresh()
        self._pump(0.3)
        return figure

    @staticmethod
    def _frame_sizes(figure) -> set[tuple[float, float]]:
        return {
            (round(frame.rect().width(), 2), round(frame.rect().height(), 2))
            for frame in figure._canvas._blot_frames.values()
        }

    def _press_delete(self, figure, key: tuple) -> None:
        canvas = figure._canvas
        canvas._selected_blot_keys = {key}
        canvas._blot_frames[key].setSelected(True)
        canvas.keyPressEvent(
            QKeyEvent(QEvent.Type.KeyPress, Qt.Key.Key_Delete, Qt.KeyboardModifier.NoModifier)
        )
        self._pump(0.3)

    def test_the_frames_of_all_panels_have_one_size_also_the_empty_one(self) -> None:
        figure = self._two_panels()

        sizes = self._frame_sizes(figure)

        self.assertEqual(len(figure._canvas._blot_frames), 6)
        self.assertEqual(len(sizes), 1, sizes)
        # The tallest strip (26 rows on 70 columns) sets the height of all six.
        width, height = next(iter(sizes))
        self.assertAlmostEqual(height / width, 26 / 70, places=3)
        # Rows of the two panels stand at the same height on the page.
        tops = {
            index: {
                round(figure._canvas._blot_frames[_key(panel, index)].scenePos().y(), 1)
                for panel in (0, 1)
            }
            for index in range(3)
        }
        self.assertTrue(all(len(values) == 1 for values in tops.values()), tops)

    def test_delete_on_a_selected_strip_empties_its_frame(self) -> None:
        figure = self._two_panels()
        figure._project.get_slot(0, 2).label = "IB: SMYD3"
        before = self._frame_sizes(figure)

        self._press_delete(figure, _key(0, 2))

        slot = figure._project.get_slot(0, 2)
        self.assertEqual((slot.source_image_path, slot.bounding_box), ("", None))
        self.assertFalse(slot.preserve_image_aspect)
        self.assertEqual(slot.label, "IB: SMYD3")                 # the frame itself stays
        self.assertEqual(len(figure._canvas._blot_frames), 6)
        self.assertEqual(self._frame_sizes(figure), before)       # and keeps its size
        self.assertIsNone(figure._canvas._blot_layout_items[_key(0, 2)].image_path)
        # The other strips are untouched.
        self.assertTrue(figure._project.get_slot(0, 1).source_image_path)
        self.assertTrue(figure._project.get_slot(1, 0).source_image_path)

        # One step back brings the strip back.
        figure._undo_canvas_state()
        self._pump(0.3)
        self.assertTrue(figure._project.get_slot(0, 2).source_image_path)

    def test_delete_on_an_empty_frame_changes_nothing(self) -> None:
        figure = self._two_panels()
        undo_steps = len(figure._canvas_undo_stack)

        self._press_delete(figure, _key(1, 2))

        self.assertEqual(len(figure._canvas._blot_frames), 6)
        self.assertEqual(len(figure._canvas_undo_stack), undo_steps)
