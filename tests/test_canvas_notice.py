"""The notice over the image: what Detect Band did with a region the user dragged."""
from __future__ import annotations

from unittest.mock import patch

from PySide6.QtCore import QRect, QRectF

from gui.canvas_notice import CanvasNotice
from test_hand_drawn_rows import FLANK_FAINT, FLANK_VALLEY, _two_rows_on_a_flank
from test_quantify_flow import FlowCase
from utils.i18n import LANG_ZH_CN, tr

TWO_ROWS = "2 rows of bands lie in this region."
NOT_FITTED = "No band was recognised in this region, so it was cut into 3 equal boxes."


class CanvasNoticeCardTests(FlowCase):
    def test_the_card_shows_a_text_and_goes_away_with_an_empty_one(self) -> None:
        card = CanvasNotice()
        self.addCleanup(card.deleteLater)
        self.assertEqual(card.text(), "")
        self.assertTrue(card.isHidden())
        card.say("Two rows of bands lie in this region.")
        self.assertFalse(card.isHidden())
        self.assertEqual(card.text(), "Two rows of bands lie in this region.")
        self.assertTrue(card._timer.isActive())
        card.say("")
        self.assertTrue(card.isHidden())
        self.assertEqual(card.text(), "")
        self.assertFalse(card._timer.isActive())

    def test_a_long_text_is_wrapped_and_the_card_grows_with_it(self) -> None:
        card = CanvasNotice()
        self.addCleanup(card.deleteLater)
        card.say("Short.")
        short = card.height()
        card.say("A box holds two bands, measured together. " * 6)
        self.assertLessEqual(card.width(), CanvasNotice.MAX_WIDTH)
        self.assertGreater(card.height(), short)

    def test_the_card_sits_at_the_top_and_moves_down_where_something_is_there(self) -> None:
        card = CanvasNotice()
        self.addCleanup(card.deleteLater)
        card.say("Two rows of bands lie in this region.")
        card.place_in(900, 600)
        self.assertEqual(card.y(), CanvasNotice.MARGIN)
        self.assertLess(abs(card.x() + card.width() / 2 - 450), 2)
        card.place_in(900, 600, QRect(300, 0, 300, 200))
        self.assertEqual(card.y(), 600 - card.height() - CanvasNotice.MARGIN)

    def test_the_card_goes_away_by_itself(self) -> None:
        card = CanvasNotice()
        self.addCleanup(card.deleteLater)
        with patch.object(CanvasNotice, "SHOWN_MS", 30):
            card.say("Two rows of bands lie in this region.")
            self._pump(0.2)
        self.assertTrue(card.isHidden())
        self.assertEqual(card.text(), "")


class RegionNoticeFlowTests(FlowCase):
    def _window(self):
        window = self._open(_two_rows_on_a_flank(0), detect=False)
        window.param_panel.lane_count.setValue(3)
        return window, window._active_slot_index

    def _boxes(self, window) -> list[tuple[float, float, float, float]]:
        return [
            (m["box_x"], m["box_y"], m["box_width"], m["box_height"])
            for row in window._quant_session.rows() for m in row.measurements
        ]

    def test_a_region_with_two_rows_says_so_on_the_image_and_boxes_one(self) -> None:
        window, index = self._window()
        window._on_quant_region_drawn(index, QRectF(26, 44, 102, 16))
        self._pump(0.1)
        notice = window._image_panels[index].canvas.notice()
        self.assertFalse(notice.isHidden())
        self.assertTrue(notice.text().startswith(TWO_ROWS), notice.text())
        self.assertIn(TWO_ROWS, window._status_bar.currentMessage())
        boxes = self._boxes(window)
        self.assertEqual(len(boxes), 3)
        for _x, y, _width, height in boxes:
            # Round the faint row, and not past the valley under it.
            self.assertLessEqual(y, FLANK_FAINT - 1)
            self.assertGreaterEqual(y + height - 1, FLANK_FAINT + 1)
            self.assertLessEqual(y + height - 1, FLANK_VALLEY + 1)
        # No box holds two bands.
        codes = [code for code, _details in window._quant_session.warnings()]
        self.assertNotIn("joined_bands", codes)

    def test_a_region_round_one_row_says_nothing_on_the_image(self) -> None:
        window, index = self._window()
        window._on_quant_region_drawn(index, QRectF(26, 44, 102, 9))
        self._pump(0.1)
        notice = window._image_panels[index].canvas.notice()
        self.assertTrue(notice.isHidden())
        self.assertEqual(notice.text(), "")
        self.assertEqual(len(self._boxes(window)), 3)

    def test_the_next_region_and_clear_boxes_take_the_notice_away(self) -> None:
        window, index = self._window()
        notice = window._image_panels[index].canvas.notice()
        window._on_quant_region_drawn(index, QRectF(26, 44, 102, 16))
        self.assertTrue(notice.text())
        window._clear_quant_boxes()
        self.assertEqual(notice.text(), "")
        window._on_quant_region_drawn(index, QRectF(26, 44, 102, 16))
        self.assertTrue(notice.text())
        window._clear_quant_boxes()
        window._on_quant_region_drawn(index, QRectF(26, 44, 102, 9))
        self.assertEqual(notice.text(), "")

    def test_equal_boxes_say_that_they_are_not_fitted_to_bands(self) -> None:
        # Nothing recognised: the region is cut into equal boxes, which look
        # like boxes placed on bands.
        window, index = self._window()
        nothing = {"lanes": [], "rows": [], "adjacent_rows": [], "message": "No band rows found in the ROI."}
        with patch("core.lane_auto_detect.detect_lanes_in_roi", return_value=nothing):
            window._on_quant_region_drawn(index, QRectF(26, 70, 102, 16))
        self._pump(0.1)
        notice = window._image_panels[index].canvas.notice()
        self.assertFalse(notice.isHidden())
        self.assertTrue(notice.text().startswith(NOT_FITTED), notice.text())
        boxes = self._boxes(window)
        self.assertEqual([(box[1], box[3]) for box in boxes], [(70.0, 16.0)] * 3)

    def test_boxes_ended_between_two_bands_are_said_on_the_image_too(self) -> None:
        window, index = self._window()
        canvas = window._image_panels[index].canvas
        window._status_bar.showMessage("Measured.")
        window._quant_state(index)["cut_rows"] = 1
        window._quant_say_two_bands()
        said = canvas.notice().text()
        self.assertTrue(said.startswith("Two bands lay in the boxes"), said)
        # Said once, however often it is asked.
        window._quant_say_two_bands()
        self.assertEqual(canvas.notice().text(), said)

    def test_the_notice_is_in_the_language_of_the_window(self) -> None:
        window, index = self._window()
        window._language = LANG_ZH_CN
        window._on_quant_region_drawn(index, QRectF(26, 44, 102, 16))
        notice = window._image_panels[index].canvas.notice().text()
        expected = tr(
            "{count} rows of bands lie in this region. The row nearest its middle was "
            "boxed: drag a region round another row to box it too.",
            LANG_ZH_CN, count=2,
        )
        self.assertIn("2 行条带", expected)
        self.assertTrue(notice.startswith(expected), notice)
