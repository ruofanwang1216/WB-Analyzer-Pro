"""Quantify & Plot from import to chart: boxes, live numbers, roles and edits."""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np
import pandas as pd
from PIL import Image
from PySide6.QtCore import QEvent, QPoint, QPointF, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import (
    QApplication, QGraphicsItem, QGraphicsRectItem, QGraphicsSceneMouseEvent,
)

from core.quant_session import ROLE_IGNORE, ROLE_LOADING, ROLE_TARGET
from gui.main_window import MainWindow
from test_lane_auto_detect import _synthetic_blot

CENTRES = [40.0, 64.0, 88.0, 112.0, 136.0, 160.0]
AMPLITUDES = [20000.0, 24000.0, 28000.0, 32000.0, 36000.0, 40000.0]


class FlowCase(unittest.TestCase):
    """A window with blots imported the way a user does (shared with other test modules)."""

    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    # ── Helpers ────────────────────────────────────────────────────────────────

    def _pump(self, seconds: float = 0.2) -> None:
        end = time.time() + seconds
        while time.time() < end:
            self._app.processEvents()
            time.sleep(0.005)

    def _open(
        self, *images: np.ndarray, detect: bool = True, tiff_compression: str | None = None,
    ) -> MainWindow:
        """Open Quantify & Plot, import the images and click Detect Band on each.

        ``detect=False`` stops after the import, where nothing is boxed yet.
        ``tiff_compression`` (such as "tiff_lzw") writes a blot that is read
        into memory; an uncompressed 16-bit TIFF is read straight from its
        file, which Windows then does not let anyone move or delete.
        """
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch("gui.main_window.AppPersistence.read_config", return_value={"ui": {}}),
        ):
            window = MainWindow()
        window._persistence.remember_ui_state = Mock()
        window._persistence.update_config = Mock()
        self.addCleanup(window.close)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        window.resize(1300, 850)
        window.show()
        window._open_quantify_workspace()
        paths = []
        for index, image in enumerate(images, start=1):
            path = str(Path(folder.name) / f"blot{index}.tif")
            if tiff_compression:
                Image.fromarray(image).save(path, compression=tiff_compression)
            else:
                Image.fromarray(image).save(path)
            paths.append(path)
        if paths:
            window._import_paths(paths)
            deadline = time.time() + 20
            while time.time() < deadline:
                self._app.processEvents()
                loaded = window._loaded_slot_indices()
                if len(loaded) == len(paths) and all(
                    window._image_panels[i].canvas.raw_pixels_for_estimation() is not None
                    and not window._image_panels[i].canvas.is_loading()
                    for i in loaded
                ):
                    break
                time.sleep(0.01)
            self._pump()
            if detect:
                self._detect_all(window)
        return window

    def _detect_all(self, window: MainWindow) -> None:
        """Select every open image in turn and click Detect Band."""
        for index in window._loaded_slot_indices():
            window._set_active_slot(index)
            window.param_panel._auto_lane_btn.click()
        loaded = window._loaded_slot_indices()
        if loaded:
            window._set_active_slot(loaded[0])
        self._pump(0.05)

    @staticmethod
    def _two_row_blot(**kwargs) -> np.ndarray:
        return _synthetic_blot(CENTRES, AMPLITUDES, rows=(30, 62), **kwargs)

    @staticmethod
    def _one_row_blot(amplitudes=AMPLITUDES, **kwargs) -> np.ndarray:
        return _synthetic_blot(CENTRES, amplitudes, **kwargs)

    @staticmethod
    def _cell(window: MainWindow, row: int, group: int) -> str:
        item = window._embedded_column_table._table.item(row, 2 + group)
        return item.text() if item is not None else ""

    def _rows(self, window: MainWindow):
        return window._quant_session.rows()


class QuantifyFlowTests(FlowCase):
    # ── Import ─────────────────────────────────────────────────────────────────

    def test_import_alone_detects_nothing(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)

        self.assertFalse(window.canvas._auto_band_items)
        self.assertFalse(window._quant_session.has_rows())
        self.assertEqual(window.results_panel.row_count(), 0)
        self.assertFalse(window._embedded_column_table.has_generated_figure())
        self.assertEqual(window.param_panel._auto_lane_btn.text(), "Detect Band")
        self.assertIn("click Detect Band", window._status_bar.currentMessage())

    def test_lanes_set_before_detect_band_are_used(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)

        window.param_panel.lane_count.setValue(2)
        self.assertFalse(window.canvas._auto_band_items)   # still nothing detected

        window.param_panel._auto_lane_btn.click()

        self.assertEqual([len(row) for row in window.canvas.ordered_auto_band_rows()], [2, 2])

    def test_detect_band_works_on_the_selected_image_only(self) -> None:
        window = self._open(
            self._one_row_blot(), self._one_row_blot([15000.0] * 6, seed=3), detect=False,
        )

        window._set_active_slot(1)
        window.param_panel._auto_lane_btn.click()

        self.assertFalse(window._image_panels[0].canvas._auto_band_items)
        self.assertEqual(len(window._image_panels[1].canvas._auto_band_items), 6)
        self.assertEqual([r.image_name for r in self._rows(window)], ["blot2.tif"])

    def test_detect_band_boxes_measures_and_plots(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)

        window.param_panel._auto_lane_btn.click()

        canvas = window.canvas
        self.assertTrue(canvas.is_quant_auto_review())
        self.assertEqual([len(row) for row in canvas.ordered_auto_band_rows()], [6, 6])
        self.assertEqual(window.param_panel.get_lane_count(), 6)
        rows = self._rows(window)
        self.assertEqual([(r.role, r.replicate, r.lane_count) for r in rows],
                         [(ROLE_TARGET, 1, 6), (ROLE_LOADING, 1, 6)])
        table = window._embedded_column_table
        self.assertEqual(table.table_dimensions(), (6, 1))
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(window.results_panel.row_count(), 2)
        # Brighter lanes measure more; the default value is the band intensity.
        values = list(rows[0].values().values())
        self.assertEqual(values, sorted(values))
        self.assertEqual(self._cell(window, 0, 0), f"{values[0]:.2f}".rstrip("0").rstrip("."))
        self.assertIn("2 band row(s) × 6 lane(s)", window._status_bar.currentMessage())

    def test_separate_groups_of_bands_become_their_own_rows(self) -> None:
        from test_blot_auto_detect import _grouped_blot

        window = self._open(_grouped_blot([(50, 3), (200, 3)], rows=(70, 170)))

        canvas = window.canvas
        rows = canvas.ordered_auto_band_rows()
        self.assertEqual([len(row) for row in rows], [3, 3, 3, 3])
        # Numbered along each line: upper left, upper right, lower left, lower right.
        lefts = [row[0][0].left() for row in rows]
        tops = [row[0][0].top() for row in rows]
        self.assertLess(lefts[0], lefts[1])
        self.assertLess(lefts[2], lefts[3])
        self.assertLess(tops[1], tops[2])
        self.assertEqual([[lane for _rect, lane in row] for row in rows], [[1, 2, 3]] * 4)
        # Groups on one line show the same protein: replicates of each other.
        self.assertEqual(
            [(r.role, r.replicate, r.lane_count) for r in self._rows(window)],
            [(ROLE_TARGET, 1, 3), (ROLE_TARGET, 2, 3), (ROLE_LOADING, 1, 3), (ROLE_LOADING, 2, 3)],
        )
        self.assertEqual(window._embedded_column_table.table_dimensions(), (3, 2))
        self.assertEqual(window.param_panel.get_lane_count(), 3)
        self.assertEqual(window.results_panel.row_count(), 4)

        # Asking for all six lanes puts each line back into one row.
        window.param_panel.lane_count.setValue(6)
        self.assertEqual([len(row) for row in canvas.ordered_auto_band_rows()], [6, 6])
        self.assertEqual(window._embedded_column_table.table_dimensions(), (6, 1))

    def test_boxes_of_a_row_measure_the_same_area_with_local_background(self) -> None:
        window = self._open(self._two_row_blot())

        for row in self._rows(window):
            self.assertEqual(len({m["Area"] for m in row.measurements}), 1)
            for m in row.measurements:
                self.assertIsNotNone(m["Background"])
                self.assertLess(m["Net IntDen"], m["IntDen"])
                self.assertEqual(m["box_width"] * m["box_height"], m["Area"])
        # Two lines for each box that is selected: the two ends of its baseline.
        self.assertEqual(len(window.canvas._auto_bg_strip_items), 0)
        for item in window.canvas._ordered_auto_band_items_row_major():
            item.setSelected(True)
        self.assertEqual(len(window.canvas._auto_bg_strip_items), 24)

    def test_target_image_then_loading_image_make_one_replicate(self) -> None:
        window = self._open(
            self._one_row_blot(), self._one_row_blot([15000.0] * 6, seed=3),
        )

        rows = self._rows(window)
        self.assertEqual([(r.image_name, r.role, r.replicate) for r in rows],
                         [("blot1.tif", ROLE_TARGET, 1), ("blot2.tif", ROLE_LOADING, 1)])
        table = window._embedded_column_table
        self.assertEqual(table.table_dimensions(), (6, 1))
        self.assertTrue(table.has_generated_figure())

    def test_images_opened_before_quantify_wait_for_detect_band(self) -> None:
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch("gui.main_window.AppPersistence.read_config", return_value={"ui": {}}),
        ):
            window = MainWindow()
        self.addCleanup(window.close)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = str(Path(folder.name) / "blot.tif")
        Image.fromarray(self._one_row_blot()).save(path)
        window.show()
        window._open_layout_workspace()
        window._slot_states[0]["path"] = path
        window._image_panels[0].canvas.load_image_blocking(path)
        window._refresh_image_panel_layout()
        self.assertFalse(window._quant_session.has_rows())

        window._open_quantify_workspace()
        self.assertFalse(window._quant_session.has_rows())

        window.param_panel._auto_lane_btn.click()

        self.assertEqual(len(self._rows(window)), 1)
        self.assertEqual(len(window.canvas._auto_band_items), 6)

    # ── Lane count ─────────────────────────────────────────────────────────────

    def test_changing_lanes_places_and_measures_the_boxes_again(self) -> None:
        window = self._open(self._two_row_blot())

        window.param_panel.lane_count.setValue(3)

        self.assertEqual([len(row) for row in window.canvas.ordered_auto_band_rows()], [3, 3])
        self.assertEqual([r.lane_count for r in self._rows(window)], [3, 3])
        self.assertEqual(window._embedded_column_table.table_dimensions(), (3, 1))

    def test_lane_count_follows_the_selected_image(self) -> None:
        four = _synthetic_blot([50.0, 90.0, 130.0, 170.0], [25000.0] * 4)
        window = self._open(self._one_row_blot(), four)
        self.assertEqual([window._quant_state(i)["lane_count"] for i in (0, 1)], [6, 4])

        window._set_active_slot(1)
        self.assertEqual(window.param_panel.get_lane_count(), 4)
        window._set_active_slot(0)
        self.assertEqual(window.param_panel.get_lane_count(), 6)
        # Showing the count of another image must not re-detect anything.
        self.assertEqual([r.lane_count for r in self._rows(window)], [6, 4])

    # ── Drawing and editing boxes ──────────────────────────────────────────────

    def test_drawn_region_replaces_the_row_it_touches_and_leaves_the_others(self) -> None:
        window = self._open(self._two_row_blot())
        canvas = window.canvas
        lower_before = [QRectF(rect) for rect, _lane in canvas.ordered_auto_band_rows()[1]]
        window.param_panel.set_lane_count_quietly(3)

        # Round the first three lanes of the top row only.
        canvas.roi_changed.emit(QRectF(28, 18, 72, 26))

        rows = canvas.ordered_auto_band_rows()
        self.assertEqual([len(row) for row in rows], [3, 6])
        self.assertTrue(all(rect.center().x() < 100 for rect, _lane in rows[0]))
        self.assertEqual([rect for rect, _lane in rows[1]], lower_before)
        self.assertIsNone(canvas.get_roi())
        self.assertIn("3 lane(s)", window._status_bar.currentMessage())
        self.assertEqual([r.lane_count for r in self._rows(window)], [3, 6])

    def test_rows_are_numbered_in_the_order_they_were_boxed(self) -> None:
        # The target protein is the lower row here and is boxed first; its
        # loading control is the upper row and is boxed second.
        window = self._open(self._two_row_blot(), detect=False)
        canvas = window.canvas
        window.param_panel.set_lane_count_quietly(6)

        canvas.roi_changed.emit(QRectF(20, 50, 180, 26))      # the lower row
        self._pump(0.05)
        lower = self._rows(window)
        self.assertEqual([(r.row_number, r.role) for r in lower], [(1, ROLE_TARGET)])
        target_values = [m["Net IntDen"] for m in lower[0].measurements]
        window._on_quant_row_name_changed(lower[0].key[0], 1, "pERK")

        canvas.roi_changed.emit(QRectF(20, 18, 180, 26))      # the upper row
        self._pump(0.05)

        # The row boxed first is still Row 1 with boxes #1 to #6; the row
        # above it came second and counts on from there.
        rows = self._rows(window)
        self.assertEqual(
            [(r.row_number, r.role, r.name, r.band_span) for r in rows],
            [(1, ROLE_TARGET, "pERK", "#1–#6"), (2, ROLE_LOADING, "", "#7–#12")],
        )
        self.assertEqual([m["Net IntDen"] for m in rows[0].measurements], target_values)
        boxes = canvas.ordered_auto_band_rows()
        self.assertGreater(boxes[0][0][0].center().y(), boxes[1][0][0].center().y())
        panel = window.results_panel
        self.assertEqual([panel.row_label(0), panel.row_label(1)], ["Row 1", "Row 2"])
        self.assertEqual(self._band_numbers(window), [f"#{n}" for n in range(1, 13)])
        self.assertEqual(panel.role_combo(0).currentData(), ROLE_TARGET)
        self.assertEqual(panel.role_combo(1).currentData(), ROLE_LOADING)
        self.assertTrue(window._embedded_column_table.has_generated_figure())

        # Boxing a row once more, or another lane count, keeps the numbers.
        canvas.roi_changed.emit(QRectF(20, 49, 180, 28))      # the lower row again
        self._pump(0.05)
        self.assertEqual(
            [(r.row_number, r.name, r.band_span) for r in self._rows(window)],
            [(1, "pERK", "#1–#6"), (2, "", "#7–#12")],
        )
        window.param_panel.set_lane_count_quietly(5)
        window._on_quant_lane_count_changed()
        self._pump(0.05)
        self.assertEqual(
            [(r.row_number, r.name, r.band_span) for r in self._rows(window)],
            [(1, "pERK", "#1–#5"), (2, "", "#6–#10")],
        )
        lower_now = canvas.ordered_auto_band_rows()[0]
        self.assertGreater(lower_now[0][0].center().y(), 45)

    def test_roles_swapped_by_hand_stay_when_a_row_is_boxed_once_more(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)
        canvas = window.canvas
        window.param_panel.set_lane_count_quietly(6)
        canvas.roi_changed.emit(QRectF(20, 50, 180, 26))      # the lower row: Row 1
        canvas.roi_changed.emit(QRectF(20, 18, 180, 26))      # the upper row: Row 2
        self._pump(0.05)

        window.results_panel.role_combo(0).setCurrentIndex(1)     # Row 1: Loading
        window.results_panel.role_combo(1).setCurrentIndex(0)     # Row 2: Target
        canvas.roi_changed.emit(QRectF(20, 17, 180, 28))
        self._pump(0.05)

        self.assertEqual([r.role for r in self._rows(window)], [ROLE_LOADING, ROLE_TARGET])

    def test_the_rows_after_a_deleted_row_move_up_in_the_order_they_were_boxed(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)
        canvas = window.canvas
        window.param_panel.set_lane_count_quietly(6)
        canvas.roi_changed.emit(QRectF(20, 50, 180, 26))      # the lower row: Row 1
        canvas.roi_changed.emit(QRectF(20, 18, 180, 26))      # the upper row: Row 2
        self._pump(0.05)
        image_key = self._rows(window)[0].key[0]

        window.results_panel.rowDeleteRequested.emit(image_key, 1)
        self._pump(0.05)

        rows = self._rows(window)
        self.assertEqual([(r.row_number, r.role, r.band_span) for r in rows],
                         [(1, ROLE_LOADING, "#1–#6")])
        self.assertLess(canvas.ordered_auto_band_rows()[0][0][0].center().y(), 45)

    def test_blank_region_is_split_evenly_into_the_lanes(self) -> None:
        window = self._open(self._one_row_blot())
        window._clear_quant_boxes()
        window.param_panel.set_lane_count_quietly(4)

        window.canvas.roi_changed.emit(QRectF(180.0, 60.0, 60.0, 20.0))   # no bands here

        rects = [item.scene_rect() for item in window.canvas._auto_band_items]
        self.assertEqual(len(rects), 4)
        self.assertEqual({(r.width(), r.height(), r.y()) for r in rects}, {(15.0, 20.0, 60.0)})
        self.assertEqual(sorted(r.x() for r in rects), [180.0, 195.0, 210.0, 225.0])
        self.assertEqual([r.lane_count for r in self._rows(window)], [4])

    def test_dragging_on_the_image_draws_a_region(self) -> None:
        window = self._open(self._one_row_blot())
        canvas = window.canvas
        window._clear_quant_boxes()
        self._pump(0.05)
        seen: list[QRectF] = []
        canvas.roi_changed.connect(seen.append)

        start = canvas.mapFromScene(QPointF(20.0, 26.0))
        end = canvas.mapFromScene(QPointF(180.0, 54.0))
        viewport = canvas.viewport()
        QTest.mousePress(viewport, Qt.MouseButton.LeftButton, pos=start)
        for step in range(1, 5):
            QTest.mouseMove(viewport, QPoint(
                start.x() + (end.x() - start.x()) * step // 4,
                start.y() + (end.y() - start.y()) * step // 4,
            ))
        QTest.mouseRelease(viewport, Qt.MouseButton.LeftButton, pos=end)
        self._pump(0.05)

        self.assertEqual(len(seen), 1)
        self.assertEqual(len(canvas._auto_band_items), 6)
        self.assertEqual([r.lane_count for r in self._rows(window)], [6])

    def test_a_drag_the_size_of_one_band_adds_a_single_box(self) -> None:
        window = self._open(self._one_row_blot())
        canvas = window.canvas
        width = canvas._auto_band_items[0].rect().width()

        self.assertTrue(canvas._is_single_band_drag(QRectF(200, 60, width, 8)))
        self.assertFalse(canvas._is_single_band_drag(QRectF(20, 20, width * 4, 8)))
        canvas._add_band_box(QRectF(200, 60, width, 8))
        self._pump()

        self.assertEqual(len(canvas._auto_band_items), 7)
        self.assertEqual(sum(r.lane_count for r in self._rows(window)), 7)

    def test_resizing_one_box_resizes_its_whole_row_only(self) -> None:
        window = self._open(self._two_row_blot())
        canvas = window.canvas
        top, bottom = canvas._auto_band_item_rows()
        bottom_size = bottom[0].rect().size()
        before = self._rows(window)[0].measurements[0]["Area"]
        item = top[2]
        rect = item.scene_rect()
        item.setSelected(True)

        # The bottom edge is dragged four rows down and let go.
        item._active_handle, item._start_scene_rect = "bottom", item.scene_rect()
        item._set_scene_rect(QRectF(rect.x(), rect.y(), rect.width(), rect.height() + 4))
        item.mouseReleaseEvent(QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease))
        self._pump()

        top, bottom = canvas._auto_band_item_rows()
        self.assertEqual({(i.rect().width(), i.rect().height()) for i in top},
                         {(rect.width(), rect.height() + 4)})
        self.assertEqual({(i.rect().width(), i.rect().height()) for i in bottom},
                         {(bottom_size.width(), bottom_size.height())})
        areas = {m["Area"] for m in self._rows(window)[0].measurements}
        self.assertEqual(len(areas), 1)
        self.assertGreater(areas.pop(), before)

    def test_deleting_a_box_leaves_its_lane_empty_in_the_table(self) -> None:
        window = self._open(self._two_row_blot())
        canvas = window.canvas
        victim = canvas._auto_band_item_rows()[0][1]
        canvas._auto_band_items.remove(victim)
        canvas._scene.removeItem(victim)

        canvas._emit_auto_rois_changed()
        self._pump()

        self.assertEqual(sorted(self._rows(window)[0].values()), [1, 3, 4, 5, 6])
        self.assertEqual(self._cell(window, 0, 1), "")
        self.assertNotEqual(self._cell(window, 0, 2), "")
        self.assertEqual(self._cell(window, 2, 1), "")

    def test_small_box_moves_from_its_middle_and_resizes_from_its_edge(self) -> None:
        window = self._open(self._one_row_blot())
        item = window.canvas._auto_band_items[0]
        rect = item.rect()

        self.assertIsNone(item._handle_for_pos(rect.center()))
        self.assertEqual(item._handle_for_pos(QPointF(rect.right(), rect.center().y())), "right")

    def test_arrow_keys_nudge_the_selected_box_without_resizing(self) -> None:
        window = self._open(self._one_row_blot())
        item = window.canvas._auto_band_items[0]
        before = item.scene_rect()
        item.setSelected(True)

        QTest.keyClick(window.canvas, Qt.Key.Key_Right)
        QTest.keyClick(window.canvas, Qt.Key.Key_Down)

        after = item.scene_rect()
        self.assertEqual((after.x(), after.y()), (before.x() + 1.0, before.y() + 1.0))
        self.assertEqual((after.width(), after.height()), (before.width(), before.height()))

    def test_no_lane_frames_are_drawn_round_the_boxes(self) -> None:
        # Only the boxes are drawn: a frame round each lane is not measured
        # from, and it does not lie on the sides of boxes that meet between
        # two bands.  The lanes themselves are still known.
        window = self._open(self._one_row_blot())
        canvas = window.canvas

        self.assertEqual(canvas._lane_items, [])
        self.assertEqual(len(canvas._auto_lane_frames), 6)
        self.assertEqual(len(canvas._auto_band_items), 6)
        boxes = set(map(id, canvas._auto_band_items))
        outlines = [
            item for item in canvas._scene.items()
            if isinstance(item, QGraphicsRectItem) and id(item) not in boxes
            and item.pen().style() == Qt.PenStyle.DotLine
        ]
        self.assertEqual(outlines, [])
        for label in canvas._auto_band_labels:
            self.assertTrue(label.flags() & QGraphicsItem.GraphicsItemFlag.ItemIgnoresTransformations)

    def test_a_region_dragged_by_hand_gets_no_lane_frames_either(self) -> None:
        window = self._open(self._one_row_blot(), detect=False)
        canvas = window.canvas
        window._on_quant_region_drawn(window._active_slot_index, QRectF(20, 20, 200, 40))
        self._pump(0.1)

        self.assertTrue(canvas._auto_band_items)
        self.assertEqual(canvas._lane_items, [])
        self.assertTrue(canvas._auto_lane_frames)

    def test_clear_boxes_and_detect_again(self) -> None:
        window = self._open(self._two_row_blot())

        window.param_panel._clear_boxes_btn.click()

        self.assertFalse(window.canvas._auto_band_items)
        self.assertFalse(window._quant_session.has_rows())
        self.assertFalse(window._embedded_column_table.has_generated_figure())
        self.assertEqual(self._cell(window, 0, 0), "")

        window.param_panel._auto_lane_btn.click()

        self.assertEqual(len(window.canvas._auto_band_items), 12)
        self.assertTrue(window._embedded_column_table.has_generated_figure())

    def test_buttons_without_an_image_only_say_so(self) -> None:
        window = self._open()

        window.param_panel._auto_lane_btn.click()
        self.assertEqual(window._status_bar.currentMessage(), "Import an image first.")
        window.param_panel._clear_boxes_btn.click()
        self.assertEqual(window._status_bar.currentMessage(), "Import an image first.")

    # ── Adjacent band ──────────────────────────────────────────────────────────

    def test_adjacent_band_choice_appears_only_when_found_and_reruns_detection(self) -> None:
        window = self._open(self._one_row_blot([20000.0] * 6, adjacent=((8.0, 0.25, 2.5),)))
        panel = window.param_panel

        self.assertTrue(panel.adjacent_band_option_available())
        self.assertFalse(panel.include_adjacent_band())
        main_height = window.canvas._auto_band_items[0].scene_rect().height()

        panel._adjacent_band_check.setChecked(True)

        self.assertTrue(window.canvas.is_quant_auto_review())
        self.assertGreater(window.canvas._auto_band_items[0].scene_rect().height(), main_height + 3.0)

    def test_clean_blot_shows_no_adjacent_band_choice(self) -> None:
        window = self._open(self._one_row_blot())
        self.assertFalse(window.param_panel.adjacent_band_option_available())

    # ── Roles, values, cautions ────────────────────────────────────────────────

    def test_role_choice_moves_the_row_in_the_table(self) -> None:
        window = self._open(self._two_row_blot())
        key = self._rows(window)[1].key

        window.results_panel.roleChanged.emit(key[0], key[1], ROLE_IGNORE)

        self.assertEqual([r.role for r in self._rows(window)], [ROLE_TARGET, ROLE_IGNORE])
        self.assertEqual(self._cell(window, 1, 0), "")
        # The target alone is charted as measured: nothing is left to divide it by.
        table = window._embedded_column_table
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(table._table.item(2, 1).text(), "Relative")
        self.assertEqual(self._cell(window, 2, 0), "1")

        window.results_panel.roleChanged.emit(key[0], key[1], ROLE_LOADING)
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(table._table.item(2, 1).text(), "Ratio")
        self.assertNotEqual(self._cell(window, 1, 0), "")

    @staticmethod
    def _band_numbers(window) -> list[str]:
        """The "#N" of every box line in the Band rows table, top to bottom."""
        table = window.results_panel._rows_table
        headers = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
        band = headers.index("Band")
        return [table.item(line, band).text() for line in range(table.rowCount())]

    def test_band_rows_list_names_the_boxes_of_each_row(self) -> None:
        window = self._open(self._two_row_blot())

        panel = window.results_panel
        self.assertEqual([len(row) for row in window.canvas.ordered_auto_band_rows()], [6, 6])
        self.assertEqual([panel.row_label(0), panel.row_label(1)], ["Row 1", "Row 2"])
        # Each box has its line, under the number it carries on the image.
        self.assertEqual(self._band_numbers(window), [f"#{n}" for n in range(1, 13)])
        self.assertEqual([panel.first_line(0), panel.first_line(1)], [0, 6])

        # Once the first row is gone, the row that is left is numbered from #1,
        # like its labels on the image.
        window.results_panel._delete_button(0).click()
        self._pump(0.05)

        self.assertEqual(
            [label.toPlainText() for label in window.canvas._auto_band_labels
             if label.data(0) != "row"],
            [f"#{n}" for n in range(1, 7)],
        )
        self.assertEqual(window.canvas.auto_row_label_texts(), ["R1"])
        self.assertEqual(panel.row_count(), 1)
        self.assertEqual(panel.row_label(0), "Row 1")
        self.assertEqual(self._band_numbers(window), [f"#{n}" for n in range(1, 7)])

    def test_each_row_is_marked_on_the_image_beside_its_first_box(self) -> None:
        window = self._open(self._two_row_blot())
        canvas = window.canvas

        self.assertEqual(canvas.auto_row_label_texts(), ["R1", "R2"])
        marks = [label for label in canvas._auto_band_labels if label.data(0) == "row"]
        boxes = canvas.ordered_auto_band_rows()
        for mark, row in zip(marks, boxes):
            # At the height of its row, and left of the first box: on no band of it.
            area = mark.sceneBoundingRect()
            first = row[0][0]
            self.assertLessEqual(area.right(), first.left() + 0.5)
            self.assertLess(abs(area.center().y() - first.center().y()), first.height())
        # The "#N" marks are all still there.
        self.assertEqual(self._band_numbers(window), [f"#{n}" for n in range(1, 13)])

    def test_rows_boxed_by_hand_are_marked_in_the_order_of_the_list(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)
        canvas = window.canvas
        window.param_panel.set_lane_count_quietly(6)
        canvas.roi_changed.emit(QRectF(20, 50, 180, 26))      # the lower row first
        self._pump(0.05)
        canvas.roi_changed.emit(QRectF(20, 18, 180, 26))      # then the upper row
        self._pump(0.05)

        marks = {
            label.toPlainText(): label.sceneBoundingRect().center().y()
            for label in canvas._auto_band_labels if label.data(0) == "row"
        }
        # Row 1 of the list is the row boxed first, the lower one.
        self.assertGreater(marks["R1"], marks["R2"])

    def test_marks_of_rows_that_lie_close_together_stay_off_the_other_boxes(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)
        canvas = window.canvas
        window.param_panel.set_lane_count_quietly(3)
        # Three rows boxed by hand, one right under the other.
        for top in (18, 40, 62):
            canvas.roi_changed.emit(QRectF(20, top, 90, 20))
            self._pump(0.05)
        rows = canvas.ordered_auto_band_rows()
        self.assertEqual([len(row) for row in rows], [3, 3, 3])
        boxes = [rect for row in rows for rect, _lane in row]

        texts = [label.toPlainText() for label in canvas._auto_band_labels]
        # Every row is named, and every box number is on the image once:
        # beside its box, or in the mark of a row with no room for numbers.
        row_marks = canvas.auto_row_label_texts()
        self.assertEqual([text.split()[0] for text in row_marks], ["R1", "R2", "R3"])
        named = {text for text in texts if text.startswith("#")}
        for mark in row_marks:
            if "#" in mark:
                first, last = mark.split("#")[1].split("–")
                named |= {f"#{n}" for n in range(int(first), int(last) + 1)}
        self.assertEqual(named, {f"#{n}" for n in range(1, 10)})
        scale = canvas.transform().m11()
        for label in canvas._auto_band_labels:
            if label.data(0) == "row":
                continue
            size = label.boundingRect()
            origin = label.pos() + label.transform().map(size.topLeft()) / scale
            letters = QRectF(
                origin.x() + 4 / scale, origin.y() + 4 / scale,
                (size.width() - 8) / scale, (size.height() - 8) / scale,
            )
            self.assertFalse(
                any(box.intersects(letters) for box in boxes), label.toPlainText()
            )

        # Zoomed far out the marks are large beside the boxes: the row in the
        # middle, with a row above and one below, then names its boxes in its
        # row mark instead of laying numbers on its neighbours.
        while canvas.transform().m11() > 0.6:
            canvas.zoom_out()
        middle = next(text for text in canvas.auto_row_label_texts() if text.startswith("R2"))
        self.assertEqual(middle, "R2 #4–6")

    def test_a_long_file_name_does_not_widen_the_list_and_its_edges_can_be_dragged(self) -> None:
        from gui import results_panel

        window = self._open(self._two_row_blot(), self._one_row_blot())
        # The list names the file as the title above the image does.
        second = window._loaded_slot_indices()[-1]
        window._image_panels[second].filename_label.setText(
            "a very long file name of a second blot_Exposure_35.0sec.tif"
        )
        window._quant_measure_slot(second)
        panel = window.results_panel
        table = panel._rows_table
        row_column = results_panel._ROW_COLUMN

        self.assertIn("a very long file name", panel.row_label(panel.row_count() - 1))
        self.assertLessEqual(panel.column_width(row_column), results_panel._ROW_NAME_WIDTH)
        # The whole name is still in the tooltip.
        last = table.item(panel.first_line(panel.row_count() - 1), row_column)
        self.assertIn("a very long file name of a second blot_Exposure_35.0sec", last.toolTip())

        # A width set by dragging stays when the list is rebuilt.
        header = table.horizontalHeader()
        self.assertEqual(header.sectionResizeMode(row_column), header.ResizeMode.Interactive)
        header.resizeSection(row_column, 320)
        panel.show_session(window._quant_session)
        self.assertEqual(panel.column_width(row_column), 320)

    def test_deleting_a_band_row_removes_its_boxes_and_keeps_the_other_rows(self) -> None:
        window = self._open(self._two_row_blot())
        first, second = self._rows(window)
        window._on_quant_row_name_changed(second.key[0], second.key[1], "GAPDH")
        loading_y = second.measurements[0]["box_y"]

        window.results_panel._delete_button(0).click()
        self._pump(0.05)

        rows = self._rows(window)
        self.assertEqual(len(rows), 1)
        # The loading control stays a loading control and keeps its name.
        self.assertEqual((rows[0].row_number, rows[0].role, rows[0].name), (1, ROLE_LOADING, "GAPDH"))
        self.assertEqual(rows[0].measurements[0]["box_y"], loading_y)
        boxes = window.canvas.ordered_auto_band_rows()
        self.assertEqual([len(row) for row in boxes], [6])
        self.assertEqual(len(window.canvas._auto_band_items), 6)
        self.assertEqual(window.results_panel.row_count(), 1)
        self.assertEqual(self._cell(window, 0, 0), "")       # no target left
        self.assertNotEqual(self._cell(window, 1, 0), "")    # the loading values stay
        self.assertFalse(window._embedded_column_table.has_generated_figure())
        self.assertIn("deleted", window._status_bar.currentMessage())

    def test_deleting_the_last_band_row_empties_the_image(self) -> None:
        window = self._open(self._one_row_blot())

        window.results_panel._delete_button(0).click()
        self._pump(0.05)

        self.assertFalse(window.canvas._auto_band_items)
        self.assertFalse(window._quant_session.has_rows())
        self.assertEqual(window.results_panel.row_count(), 0)
        # Detect Band finds the row again.
        window.param_panel._auto_lane_btn.click()
        self.assertEqual(len(window.canvas._auto_band_items), 6)

    def test_ignored_row_can_be_brought_back_but_a_deleted_one_is_gone(self) -> None:
        window = self._open(self._two_row_blot(), self._one_row_blot([15000.0] * 6, seed=3))
        keys = [row.key for row in self._rows(window)]

        window.results_panel.roleChanged.emit(keys[1][0], keys[1][1], ROLE_IGNORE)
        self.assertEqual(len(self._rows(window)), 3)
        window.results_panel.rowDeleteRequested.emit(keys[2][0], keys[2][1])

        self.assertEqual([row.key for row in self._rows(window)], keys[:2])
        self.assertFalse(window._image_panels[1].canvas._auto_band_items)
        self.assertEqual(len(window._image_panels[0].canvas._auto_band_items), 12)

    def test_the_table_holds_the_band_intensity_and_offers_no_other_value(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        first = self._rows(window)[0].measurements[0]

        self.assertEqual(float(self._cell(window, 0, 0)), round(first["Net IntDen"], 2))
        self.assertEqual(table._metric_combo.count(), 1)
        self.assertFalse(table._metric_combo.isVisible())
        self.assertEqual(table._values_label.text(), "Band intensity")

    def test_unticking_fill_from_the_images_leaves_the_table_alone(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        table._auto_fill_checkbox.setChecked(False)
        table._table.item(0, 2).setText("123")

        window.param_panel.lane_count.setValue(3)

        self.assertEqual(self._cell(window, 0, 0), "123")
        self.assertEqual(table.table_dimensions(), (6, 1))
        table._auto_fill_checkbox.setChecked(True)
        self.assertEqual(table.table_dimensions(), (3, 1))
        self.assertNotEqual(self._cell(window, 0, 0), "123")

    def test_saturated_band_is_flagged(self) -> None:
        image = self._two_row_blot()
        image[28:32, 150:170] = 65535
        window = self._open(image)

        codes = [(code, details["row"], details["lanes"])
                 for code, details in window._quant_session.warnings()]
        self.assertEqual(codes, [("saturated", 1, "6")])
        # Saturation asks nothing of the user: the list under the rows does
        # not name it (the image shows it in red), the export does.
        self.assertTrue(window.results_panel._warning_label.isHidden())
        exported = list(window._quant_export_sheets()["Notices"]["Notice"])
        self.assertTrue(any("Saturated pixels" in line and "lane 6" in line for line in exported), exported)
        # The box itself shows how many of its pixels are saturated.
        table = window.results_panel._rows_table
        saturated = [int(table.item(line, table.columnCount() - 1).text()) for line in range(12)]
        self.assertGreater(saturated[5], 0)
        self.assertEqual(sum(saturated) - saturated[5], 0)

    def test_protein_name_is_kept_with_the_row(self) -> None:
        window = self._open(self._two_row_blot())
        key = self._rows(window)[0].key

        window._on_quant_row_name_changed(key[0], key[1], "pERK")
        window.param_panel.lane_count.setValue(5)

        self.assertEqual(self._rows(window)[0].name, "pERK")

    # ── Image changes ──────────────────────────────────────────────────────────

    def test_flipping_the_image_places_the_boxes_again(self) -> None:
        window = self._open(self._one_row_blot())
        before = list(self._rows(window)[0].values().values())

        window._on_flip_image_requested(vertical=False)
        self._pump()

        after = list(self._rows(window)[0].values().values())
        self.assertEqual(len(after), 6)
        self.assertEqual(after, sorted(after, reverse=True))
        for got, want in zip(after, reversed(before)):
            self.assertAlmostEqual(got, want, delta=0.05 * want)

    def test_removing_an_image_removes_its_rows(self) -> None:
        window = self._open(self._one_row_blot(), self._one_row_blot([15000.0] * 6, seed=3))

        window._on_panel_remove_requested(1)
        self._pump()

        rows = self._rows(window)
        self.assertEqual([(r.image_name, r.role) for r in rows], [("blot1.tif", ROLE_TARGET)])
        # The loading control went with its image: the target is charted as measured.
        table = window._embedded_column_table
        self.assertEqual(self._cell(window, 1, 0), "")
        self.assertTrue(table.has_generated_figure())
        self.assertEqual(table._table.item(2, 1).text(), "Relative")
        self.assertFalse(table._divide_combo.isEnabled())

    # ── Export ─────────────────────────────────────────────────────────────────

    def test_exported_workbook_traces_every_number_to_its_box(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table

        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "results.xlsx"
            table.export_table_xlsx(path)
            book = pd.ExcelFile(path)
            boxes = book.parse("Band measurements")
            method = book.parse("Method")
            book.close()

        self.assertEqual(len(boxes), 12)
        for column in ("Image", "Row", "Role", "Replicate", "Lane", "Box x", "Box y", "Box width",
                       "Box height", "Area (px)", "Raw volume (IntDen)", "Background (per px)",
                       "Band intensity (net volume)", "Saturated pixels"):
            self.assertIn(column, boxes.columns)
        self.assertEqual(set(boxes["Image"]), {"blot1.tif"})
        self.assertEqual(sorted(set(boxes["Role"])), ["Loading control", "Target"])
        items = dict(zip(method["Item"], method["Value"]))
        self.assertIn("WB Analyzer Pro", items["Software"])
        self.assertEqual(items["Value in the table and chart"], "Band intensity (net volume)")
        self.assertIn("Lane profile", items["Background (per px)"])

    # ── Figure Layout Auto-Fit keeps using the same detector ───────────────────

    def test_auto_fit_detection_finds_the_bands_inside_a_region(self) -> None:
        window = self._open(self._one_row_blot())

        found = window._layout_auto_fit_detections(QRectF(10, 10, 240, 70), 6)

        self.assertIsNotNone(found)
        detections, metadata = found
        self.assertEqual(metadata["mode"], "lane_fit")
        self.assertEqual([lane["lane_index"] for lane in detections], [1, 2, 3, 4, 5, 6])
        centres = [lane["bands"][0]["band_rect"].center().x() for lane in detections]
        for got, want in zip(centres, CENTRES):
            self.assertLess(abs(got - want), 4.0)
        self.assertIsNone(window._layout_auto_fit_detections(QRectF(10, 10, 240, 70), None))
        self.assertIsNone(window._layout_auto_fit_detections(None, 6))


if __name__ == "__main__":
    unittest.main()
