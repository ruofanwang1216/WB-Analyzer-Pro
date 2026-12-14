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
