"""One band per box in the window: Detect Band, hand-set boxes, the wide-band notice, the figure strip."""
from __future__ import annotations

from unittest.mock import patch

from PySide6.QtCore import QRectF

from test_one_band_per_box import LANES, two_band_blot
from test_quantify_flow import FlowCase


class OneBandPerBoxFlowTests(FlowCase):
    def _boxed(self, window, region: QRectF):
        window.param_panel.lane_count.setValue(LANES)
        window._on_quant_region_drawn(window._active_slot_index, region)
        self._pump(0.1)
        return [m for row in self._rows(window) for m in row.measurements]

    def _both_bands_boxed(self, *_args, **_kwargs) -> dict:
        """As when the detector takes two close bands for one: one row of boxes over both."""
        lanes = [
            {"lane_index": lane + 1, "lane_rect": (20.0 + lane * 30, 54.0, 24.0, 20.0),
             "bands": [{"band_rect": (20.0 + lane * 30, 54.0, 24.0, 20.0), "band_index": 1, "row_index": 1}]}
            for lane in range(LANES)
        ]
        return {"lanes": lanes, "rows": [1], "adjacent_rows": [], "light_on_dark": True}

    def test_a_region_over_two_bands_gives_boxes_that_hold_one_band(self) -> None:
        window = self._open(two_band_blot(), detect=False)
        with patch("core.lane_auto_detect.detect_lanes_in_roi", self._both_bands_boxed):
            measured = self._boxed(window, QRectF(14, 54, 190, 24))      # middle at row 66: the lower band
        self.assertEqual(len(measured), LANES)
        self.assertEqual({(m["box_y"], m["box_height"]) for m in measured}, {(measured[0]["box_y"], measured[0]["box_height"])})
        top, height = measured[0]["box_y"], measured[0]["box_height"]
        self.assertTrue(63 <= top <= 66 and top + height == 74, (top, height))   # the lower band (row 67) only
        self.assertNotIn("joined_bands", [code for code, _ in window._quant_session.warnings()])
        self.assertIn("ended between them", window._status_bar.currentMessage())
        # The same region with its middle on the upper band keeps that one.
        with patch("core.lane_auto_detect.detect_lanes_in_roi", self._both_bands_boxed):
            measured = self._boxed(window, QRectF(14, 50, 190, 20))
        self.assertEqual({m["box_y"] for m in measured}, {54.0})
        self.assertTrue(all(m["box_y"] + m["box_height"] <= 65 for m in measured))

    def test_a_region_over_one_band_is_boxed_as_before(self) -> None:
        window = self._open(two_band_blot(second=0.0), detect=False)
        measured = self._boxed(window, QRectF(14, 50, 190, 22))
        self.assertEqual(len(measured), LANES)
        self.assertNotIn("ended between them", window._status_bar.currentMessage())
        for m in measured:
            self.assertTrue(m["box_y"] <= 57 and m["box_y"] + m["box_height"] >= 63)

    def test_a_box_set_by_hand_is_measured_like_any_other(self) -> None:
        window = self._open(two_band_blot(second=0.0), detect=False)
        self._boxed(window, QRectF(14, 50, 190, 22))
        index = window._active_slot_index
        before = [m["Net IntDen"] for row in self._rows(window) for m in row.measurements]
        for item in window.canvas._ordered_auto_band_items_row_major():
            item.set_limits_by_hand(True)
        self.assertTrue(all(not roi["profile"]["limited"] for roi in window._quant_band_rois(index)))
        window._quant_measure_slot(index)
        after = [m["Net IntDen"] for row in self._rows(window) for m in row.measurements]
        self.assertEqual(before, after)

    def test_a_band_wider_than_its_box_is_named_and_the_figure_strip_takes_it_in(self) -> None:
        window = self._open(two_band_blot(second=0.0), detect=False)
        self._boxed(window, QRectF(14, 50, 190, 22))
        self.assertNotIn("wide_band", [code for code, _ in window._quant_session.warnings()])
        usual = window._measured_rows_for_figure()["rows"][0]
        self.assertTrue(all(tuple(side) == (0, 0) for side in usual["band_sides"]))
        # The last box made 7 px narrower on its right: the band goes on past it.
        last = window.canvas._ordered_auto_band_items_row_major()[-1]
        rect = last.scene_rect()
        last.setRect(QRectF(0, 0, rect.width() - 7, rect.height()))
        window._quant_measure_slot(window._active_slot_index)
        self._pump(0.05)
        named = [d["bands"] for code, d in window._quant_session.warnings() if code == "wide_band"]
        self.assertEqual(named, [f"#{LANES}"])
        self.assertTrue(any("past the left or right edge of its box" in line for line in window.results_panel.notice_lines()))
        row = window._measured_rows_for_figure()["rows"][0]
        self.assertGreaterEqual(row["band_sides"][-1][1], 2)
        window._ensure_figure_window()
        figure = window._figure_mode_window
        self.assertTrue(figure.build_from_measured_rows([row], []))
        crop = figure._project.panels[0].blot_slots[0].bounding_box
        margin = figure._auto_fit_h_margin.value()
        box_right = row["boxes"][-1].right()
        self.assertGreaterEqual(crop.x + crop.w, box_right + row["band_sides"][-1][1] + margin - 1e-6)

    # ── A shortened box keeps the baseline of the box as it was (handoff round 8) ──

    def _items(self, window):
        return window.canvas._ordered_auto_band_items_row_major()

    def _net(self, window) -> list[float]:
        return [m["Net IntDen"] for row in self._rows(window) for m in row.measurements]

    def _nudge(self, window, key) -> None:
        from PySide6.QtTest import QTest

        for item in self._items(window):
            item.setSelected(True)
        window.canvas.setFocus()
        QTest.keyClick(window.canvas, key)
        self._pump(0.4)

    def _drag_bottom(self, window, item, by: float) -> None:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QGraphicsSceneMouseEvent

        for other in self._items(window):
            other.setSelected(other is item)
        rect = item.scene_rect()
        item._active_handle, item._start_scene_rect = "bottom", item.scene_rect()
        rect.setBottom(rect.bottom() + by)
        item._set_scene_rect(rect)
        item.mouseReleaseEvent(QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease))
        self._pump(0.4)

    def test_boxes_ended_between_two_bands_keep_the_baseline_of_the_uncut_boxes(self) -> None:
        from PySide6.QtCore import Qt
        from core.measure import profile_background

        image = two_band_blot()
        window = self._open(image, detect=False)
        with patch("core.lane_auto_detect.detect_lanes_in_roi", self._both_bands_boxed):
            measured = self._boxed(window, QRectF(14, 50, 190, 20))       # the upper band
        self.assertTrue(all(m["box_y"] == 54.0 and m["box_height"] < 12 for m in measured))
        raw = window.canvas.raw_pixels_for_estimation()
        for lane, m in enumerate(measured):
            # The two ends are those of the box as Detect Band found it: rows 54 to 73.
            self.assertEqual(m["Baseline box"], [54.0, 74.0])
            uncut = profile_background(raw, {"rect": (20.0 + lane * 30, 54.0, 24.0, 20.0), "to_canvas": None})
            self.assertEqual(tuple(m["Baseline rows"]), tuple(uncut["rows"]))
            self.assertLess(m["Net IntDen"], uncut["net"])
            self.assertFalse(m["Joined bands"])
        # The workbook names the first and last row of that box.
        records = window._quant_session.records()
        self.assertEqual({record["Baseline found on box"] for record in records}, {"rows 54 to 73"})
        self.assertTrue(all(
            record["Baseline first row"] <= 54 and record["Baseline last row"] >= 73
            for record in records
        ))
        # One pixel up and back: the same values, the same baseline.
        before = self._net(window)
        self._nudge(window, Qt.Key.Key_Up)
        moved = self._net(window)
        self.assertNotEqual(moved, before)
        self.assertEqual({item.group_rows() for item in self._items(window)}, {(54.0, 74.0)})
        self._nudge(window, Qt.Key.Key_Down)
        self.assertEqual(self._net(window), before)
        # Undo brings the moved boxes back with what was kept for them.
        self.assertTrue(window._quant_undo())
        self._pump(0.4)
        self.assertEqual({item.group_rows() for item in self._items(window)}, {(54.0, 74.0)})
        # It is saved with the boxes and comes back.
        index = window._active_slot_index
        state = window._restored_quant_state(window._saved_quant_state(window._quant_state(index)))
        kept = {(band.get("group_top"), band.get("group_bottom"))
                for frame in state["detections"] for band in frame["bands"]}
        self.assertEqual(kept, {(54.0, 74.0)})
        # Moved off the rows it was cut from, a box is measured as it stands.
        for item in self._items(window):
            rect = item.scene_rect()
            item.setPos(rect.x(), 20.0)
            item.keep_group(rect, resized=False)
        self.assertEqual({item.group_rows() for item in self._items(window)}, {None})

    def test_a_box_made_lower_by_hand_keeps_the_baseline_it_had(self) -> None:
        window = self._open(two_band_blot(), detect=False)
        with patch("core.lane_auto_detect.detect_lanes_in_roi", self._both_bands_boxed), \
                patch("core.band_surface.one_band_boxes", lambda *args, **kwargs: None):
            measured = self._boxed(window, QRectF(14, 54, 190, 20))       # both bands in every box
        self.assertEqual({(m["box_y"], m["box_height"]) for m in measured}, {(54.0, 20.0)})
        self.assertEqual({m["Baseline box"] for m in measured}, {None})
        whole = [tuple(m["Baseline rows"]) for m in measured]
        # The bottom of the first box is dragged up so that the second band falls outside;
        # the boxes of its row follow, as always.
        self._drag_bottom(window, self._items(window)[0], -10.0)
        after = [m for row in self._rows(window) for m in row.measurements]
        # Every box of the row ends where the dragged one ends: rows 54 to 63.
        self.assertEqual({(m["box_y"], m["box_height"]) for m in after}, {(54.0, 10.0)})
        self.assertEqual([tuple(m["Baseline rows"]) for m in after], whole)
        self.assertEqual({tuple(m["Baseline box"]) for m in after}, {(54.0, 74.0)})
        self.assertTrue(all(a["Net IntDen"] < m["Net IntDen"] for a, m in zip(after, measured)))
        # The same boxes as Detect Band leaves when it ends them between the two bands.
        with patch("core.lane_auto_detect.detect_lanes_in_roi", self._both_bands_boxed):
            cut = self._boxed(window, QRectF(14, 50, 190, 20))
        height = cut[0]["box_height"]
        self.assertEqual({(m["box_y"], m["box_height"]) for m in cut}, {(54.0, height)})
        with patch("core.lane_auto_detect.detect_lanes_in_roi", self._both_bands_boxed), \
                patch("core.band_surface.one_band_boxes", lambda *args, **kwargs: None):
            self._boxed(window, QRectF(14, 54, 190, 20))
        self._drag_bottom(window, self._items(window)[0], height - 20.0)
        by_hand = [m for row in self._rows(window) for m in row.measurements]
        self.assertEqual({(m["box_y"], m["box_height"]) for m in by_hand}, {(54.0, height)})
        self.assertEqual([m["Net IntDen"] for m in by_hand], [m["Net IntDen"] for m in cut])
        # Dragged down again to where it was: every box is measured as it stands once more.
        with patch("core.lane_auto_detect.detect_lanes_in_roi", self._both_bands_boxed), \
                patch("core.band_surface.one_band_boxes", lambda *args, **kwargs: None):
            self._boxed(window, QRectF(14, 54, 190, 20))
        self._drag_bottom(window, self._items(window)[0], -10.0)
        self._drag_bottom(window, self._items(window)[0], 10.0)
        again = [m for row in self._rows(window) for m in row.measurements]
        self.assertEqual({(m["box_y"], m["box_height"]) for m in again}, {(54.0, 20.0)})
        self.assertEqual({m["Baseline box"] for m in again}, {None})
        for one, first in zip(again, measured):
            self.assertAlmostEqual(one["Net IntDen"], first["Net IntDen"], places=3)

    def test_dragging_the_top_of_one_box_moves_the_top_of_its_row(self) -> None:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QGraphicsSceneMouseEvent

        window = self._open(two_band_blot(second=0.0), detect=False)
        self._boxed(window, QRectF(14, 50, 190, 22))
        items = self._items(window)
        before = [item.scene_rect() for item in items]
        # One box of the row stands a row lower than the others, as on a tilted blot.
        items[1].setPos(before[1].x(), before[1].y() + 1)
        before[1] = items[1].scene_rect()
        dragged = items[2]
        for other in items:
            other.setSelected(other is dragged)
        rect = dragged.scene_rect()
        dragged._active_handle, dragged._start_scene_rect = "top", dragged.scene_rect()
        rect.setTop(rect.top() + 3)
        dragged._set_scene_rect(rect)
        dragged.mouseReleaseEvent(QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease))
        self._pump(0.4)
        for item, was in zip(self._items(window), before):
            now = item.scene_rect()
            self.assertEqual((now.top(), now.bottom()), (was.top() + 3, was.bottom()))
            self.assertEqual((now.x(), now.width()), (was.x(), was.width()))
        # A new width is still taken about the middle of each box.
        dragged._active_handle, dragged._start_scene_rect = "right", dragged.scene_rect()
        rect = dragged.scene_rect()
        rect.setRight(rect.right() - 4)
        dragged._set_scene_rect(rect)
        dragged.mouseReleaseEvent(QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease))
        self._pump(0.4)
        other = self._items(window)[0].scene_rect()
        self.assertEqual((other.x(), other.width()), (before[0].x() + 2, before[0].width() - 4))
        self.assertEqual((other.top(), other.bottom()), (before[0].top() + 3, before[0].bottom()))

    def test_a_box_without_a_band_is_not_said_to_have_a_band_wider_than_it(self) -> None:
        window = self._open(two_band_blot(second=0.0), detect=False)
        self._boxed(window, QRectF(14, 50, 190, 22))
        index = window._active_slot_index
        sides = [(3, 0)] + [(0, 0)] * (LANES - 1)
        with patch.object(type(window), "_quant_bands_wider", lambda self, *_a: sides), \
                patch.object(type(window), "_quant_bands_seen", lambda self, _i, rois: [False] + [True] * (len(rois) - 1)):
            window._quant_measure_slot(index)
        first = self._rows(window)[0].measurements[0]
        self.assertEqual(first["Band wider"], [0, 0])
        self.assertNotIn("wide_band", [code for code, _ in window._quant_session.warnings()])
        with patch.object(type(window), "_quant_bands_wider", lambda self, *_a: sides):
            window._quant_measure_slot(index)
        self.assertEqual(self._rows(window)[0].measurements[0]["Band wider"], [3, 0])
        self.assertIn("wide_band", [code for code, _ in window._quant_session.warnings()])
