"""An edit of a box that is taken back by hand leaves every number as it was.

Found while the tutorial video was made: after the bottom edge of a box was
dragged down and back to the same place, a box of its row read 3,072,038
where it had read 3,090,700, with a baseline two rows shorter.  Two causes:

- a box made lower keeps the baseline of "the box as it was", and the taller
  box of the way there had become that box;
- the other boxes of the row took the whole size of the box that was touched,
  also its width when only its top or bottom was dragged, or when it was only
  moved or clicked.  Detect Band gives every box of a row its own sides, so
  those boxes lost theirs and did not get them back.
"""
from __future__ import annotations

import unittest

from PySide6.QtCore import QEvent, QRectF, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QGraphicsSceneMouseEvent

from gui.image_canvas import EditableBandRectItem
from test_quantify_flow import FlowCase


class EditTakenBackTests(FlowCase):
    def _items(self, window):
        return window.canvas._ordered_auto_band_items_row_major()

    def _records(self, window) -> list[dict]:
        """Every column of the "Band measurements" sheet, for every box."""
        return [dict(record) for record in window._quant_session.records()]

    def _drag(self, window, item, edge: str, by: float) -> None:
        """Drag the top, bottom or right edge of ``item`` by ``by`` pixels and let go."""
        for other in self._items(window):
            other.setSelected(other is item)
        rect = item.scene_rect()
        item._active_handle, item._start_scene_rect = edge, item.scene_rect()
        if edge == "bottom":
            rect.setBottom(rect.bottom() + by)
        elif edge == "right":
            rect.setRight(rect.right() + by)
        else:
            rect.setTop(rect.top() + by)
        item._set_scene_rect(rect)
        item.mouseReleaseEvent(QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease))
        self._pump(0.4)

    def _nudge(self, window, items, key, shift: bool = False) -> None:
        for item in self._items(window):
            item.setSelected(item in items)
        window.canvas.setFocus()
        QTest.keyClick(
            window.canvas, key,
            Qt.KeyboardModifier.ShiftModifier if shift else Qt.KeyboardModifier.NoModifier,
        )
        self._pump(0.4)

    def _places(self, window) -> list[tuple]:
        return [
            (rect.x(), rect.y(), rect.width(), rect.height())
            for rect in (item.scene_rect() for item in self._items(window))
        ]

    def _own_sides(self, window) -> None:
        """Give the boxes of the first row sides of their own, as Detect Band does on a real blot.

        Each box is another width, the third stands a row lower and the fifth
        is a row shorter (a box that was cut back).
        """
        for number, item in enumerate(self._items(window)[:6]):
            rect = item.scene_rect()
            rect.setLeft(rect.left() + number % 3)
            rect.setRight(rect.right() - number)
            if number == 2:
                rect.translate(0.0, 1.0)
            if number == 4:
                rect.setBottom(rect.bottom() - 1.0)
            item.setRect(QRectF(0, 0, rect.width(), rect.height()))
            item.setPos(rect.topLeft())
            item.setSelected(False)
        window.canvas._emit_auto_rois_changed()
        self._pump(0.4)
        self.assertEqual(len({place[2] for place in self._places(window)[:6]}), 6)

    # ── The case of the video: an edge out and back ───────────────────────────

    def test_an_edge_dragged_out_and_back_leaves_every_number_as_it_was(self) -> None:
        window = self._open(self._two_row_blot())
        before, places = self._records(window), self._places(window)
        self.assertEqual(len(before), 12)

        for edge, out in (("bottom", 6.0), ("top", -5.0)):
            with self.subTest(edge=edge):
                self._drag(window, self._items(window)[1], edge, out)
                during = self._records(window)
                # The boxes of its row follow the edge: their numbers are other numbers now.
                self.assertNotEqual(
                    [record["Band intensity (net volume)"] for record in during[:6]],
                    [record["Band intensity (net volume)"] for record in before[:6]],
                )
                self._drag(window, self._items(window)[1], edge, -out)

                self.assertEqual(self._places(window), places)
                self.assertEqual(self._records(window), before)
                self.assertEqual({item.group_rows() for item in self._items(window)}, {None})

    def test_out_in_two_steps_and_back_in_one(self) -> None:
        window = self._open(self._two_row_blot())
        before = self._records(window)

        self._drag(window, self._items(window)[3], "bottom", 4.0)
        self._drag(window, self._items(window)[3], "bottom", 5.0)
        self._drag(window, self._items(window)[3], "bottom", -9.0)

        self.assertEqual(self._records(window), before)

    # ── A row whose boxes have their own sides ────────────────────────────────

    def test_a_top_or_bottom_edge_leaves_the_widths_of_the_row_as_they_are(self) -> None:
        window = self._open(self._two_row_blot())
        self._own_sides(window)
        places = self._places(window)

        self._drag(window, self._items(window)[1], "bottom", 6.0)

        tall = places[1][3] + 6.0
        for number, (now, was) in enumerate(zip(self._places(window)[:6], places[:6])):
            self.assertEqual((now[0], now[2]), (was[0], was[2]), number)     # its own sides
            self.assertEqual((now[1], now[3]), (was[1], tall), number)       # the edge of the row
        self.assertEqual(self._places(window)[6:], places[6:])

    def test_a_box_that_is_moved_or_only_clicked_leaves_its_row_alone(self) -> None:
        window = self._open(self._two_row_blot())
        self._own_sides(window)
        places, before = self._places(window), self._records(window)

        self._drag(window, self._items(window)[1], "bottom", 0.0)            # a click on its edge
        self.assertEqual(self._places(window), places)
        self.assertEqual(self._records(window), before)

        self._nudge(window, [self._items(window)[1]], Qt.Key.Key_Right)
        now = self._places(window)
        self.assertEqual(now[1], (places[1][0] + 1.0, *places[1][1:]))
        self.assertEqual(now[:1] + now[2:], places[:1] + places[2:])
        self._nudge(window, [self._items(window)[1]], Qt.Key.Key_Left)
        self.assertEqual(self._places(window), places)
        self.assertEqual(self._records(window), before)

    def test_a_row_of_boxes_with_their_own_sides_comes_back_as_it_was(self) -> None:
        window = self._open(self._two_row_blot())
        self._own_sides(window)
        places, before = self._places(window), self._records(window)

        for edge, out in (("bottom", 6.0), ("top", -5.0), ("right", 4.0)):
            with self.subTest(edge=edge):
                self._drag(window, self._items(window)[1], edge, out)
                during = self._places(window)
                self.assertTrue(all(now != was for now, was in zip(during[:6], places[:6])))
                if edge == "right":
                    # A new width is the width of the row, about the middle of each box.
                    self.assertEqual({place[2] for place in during[:6]}, {places[1][2] + out})
                else:
                    # A new height is the height of the row, also of the box that was shorter.
                    self.assertEqual({place[3] for place in during[:6]}, {places[1][3] + abs(out)})
                self.assertNotEqual(self._records(window), before)
                self._drag(window, self._items(window)[1], edge, -out)

                self.assertEqual(self._places(window), places)
                self.assertEqual(self._records(window), before)

    def test_two_boxes_changed_and_both_taken_back(self) -> None:
        window = self._open(self._two_row_blot())
        self._own_sides(window)
        places, before = self._places(window), self._records(window)

        self._drag(window, self._items(window)[1], "right", 4.0)
        self._drag(window, self._items(window)[4], "bottom", 5.0)
        self._drag(window, self._items(window)[4], "bottom", -5.0)
        self._drag(window, self._items(window)[1], "right", -4.0)

        self.assertEqual(self._places(window), places)
        self.assertEqual(self._records(window), before)

    def test_a_box_the_user_set_meanwhile_is_not_put_back(self) -> None:
        window = self._open(self._two_row_blot())
        self._own_sides(window)
        places = self._places(window)

        self._drag(window, self._items(window)[1], "right", 4.0)
        for _step in range(2):
            self._nudge(window, [self._items(window)[3]], Qt.Key.Key_Down)   # set by hand meanwhile
        self._drag(window, self._items(window)[1], "right", -4.0)

        now = self._places(window)
        # The box that was set by hand follows as any box does: the width of the row, where it stands.
        self.assertEqual((now[3][1], now[3][2]), (places[3][1] + 2.0, places[1][2]))
        # The others are back where they stood.
        self.assertEqual(now[:3] + now[4:], places[:3] + places[4:])

    def test_undo_of_a_later_change_does_not_make_the_row_forget(self) -> None:
        window = self._open(self._two_row_blot())
        self._own_sides(window)
        places, before = self._places(window), self._records(window)

        self._drag(window, self._items(window)[1], "right", 4.0)
        self._nudge(window, self._items(window)[6:], Qt.Key.Key_Down)    # the other row, one row down
        self.assertTrue(window._quant_undo())                             # the boxes are put on the image anew
        self._pump(0.4)
        self._drag(window, self._items(window)[1], "right", -4.0)

        self.assertEqual(self._places(window), places)
        self.assertEqual(self._records(window), before)

    # ── A box moved away and back ─────────────────────────────────────────────

    def test_a_row_moved_away_and_back_with_the_arrow_keys(self) -> None:
        window = self._open(self._two_row_blot())
        before = self._records(window)
        row = self._items(window)[:6]

        for _step in range(3):
            self._nudge(window, row, Qt.Key.Key_Down)
        self._nudge(window, row, Qt.Key.Key_Right, shift=True)
        self.assertNotEqual(self._records(window), before)
        self._nudge(window, row, Qt.Key.Key_Left, shift=True)
        for _step in range(3):
            self._nudge(window, row, Qt.Key.Key_Up)

        self.assertEqual(self._records(window), before)

    # ── A place a box comes back to reads as it did there ─────────────────────

    def test_a_lower_box_reads_the_same_each_time_it_is_made_that_low(self) -> None:
        window = self._open(self._two_row_blot())
        whole = self._records(window)

        self._drag(window, self._items(window)[2], "bottom", -4.0)       # made lower
        lower = self._records(window)
        kept = {item.group_rows() for item in self._items(window)[:6]}
        self.assertNotIn(None, kept)                                      # the baseline of the box as it was
        self.assertNotEqual(lower, whole)
        self._drag(window, self._items(window)[2], "bottom", 10.0)       # taller than it ever was
        self._drag(window, self._items(window)[2], "bottom", -10.0)      # and as low as before

        self.assertEqual(self._records(window), lower)
        self.assertEqual({item.group_rows() for item in self._items(window)[:6]}, kept)
        self._drag(window, self._items(window)[2], "bottom", 4.0)        # and whole again
        self.assertEqual(self._records(window), whole)

    # ── What a box remembers stays with it ────────────────────────────────────

    def test_undo_of_a_later_change_does_not_make_the_box_forget(self) -> None:
        window = self._open(self._two_row_blot())
        before = self._records(window)

        self._drag(window, self._items(window)[1], "bottom", 6.0)
        self._nudge(window, self._items(window)[6:], Qt.Key.Key_Down)    # the other row, one row down
        self.assertTrue(window._quant_undo())                             # the boxes are put on the image anew
        self._pump(0.4)
        self._drag(window, self._items(window)[1], "bottom", -6.0)

        self.assertEqual(self._records(window), before)

    def test_it_is_saved_with_the_experiment(self) -> None:
        window = self._open(self._two_row_blot())
        before = self._records(window)
        index = window._active_slot_index

        self._drag(window, self._items(window)[1], "bottom", 6.0)
        saved = window._saved_quant_state(window._quant_state(index))
        held = [band.get("held") for frame in saved["detections"] for band in frame["bands"]]
        self.assertEqual(sum(1 for text in held if text), 6)             # the six boxes of the row
        # Opened again (the boxes are put on the image from what was saved), then dragged back.
        window._slot_states[index]["quant"] = window._restored_quant_state(saved)
        window._quant_show_slot(index)
        window._quant_measure_slot(index)
        self._pump(0.2)
        self._drag(window, self._items(window)[1], "bottom", -6.0)

        self.assertEqual(self._records(window), before)

    def test_a_move_taken_back_is_no_unsaved_work(self) -> None:
        window = self._open(self._two_row_blot())
        row = self._items(window)[:6]
        self._nudge(window, row, Qt.Key.Key_Down)        # boxes moved by hand, and then saved
        signature = window._experiment_signature()

        self._nudge(window, row, Qt.Key.Key_Down)
        self.assertNotEqual(window._experiment_signature(), signature)
        self._nudge(window, row, Qt.Key.Key_Up)

        # The boxes are where they were when it was saved: nothing to ask about on closing.
        self.assertEqual(window._experiment_signature(), signature)
        self.assertTrue(any(item.held_places() for item in row))


class PlacesOfABoxTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def _box(self, rect=(10.0, 20.0, 30.0, 12.0)) -> EditableBandRectItem:
        return EditableBandRectItem(QRectF(*rect), QRectF(0, 0, 400, 300), lambda: None)

    def _resize(self, box, top: float, bottom: float) -> None:
        before = box.scene_rect()
        box.setPos(before.x(), top)
        box.setRect(QRectF(0, 0, before.width(), bottom - top))
        box.keep_group(before, resized=True)

    def test_out_and_back_keeps_nothing_and_lower_keeps_the_box_as_it_was(self) -> None:
        box = self._box()
        self._resize(box, 20.0, 40.0)            # bottom edge down
        self.assertIsNone(box.group_rows())
        self._resize(box, 20.0, 32.0)            # and back
        self.assertIsNone(box.group_rows())
        self._resize(box, 20.0, 28.0)            # lower than it was made
        self.assertEqual(box.group_rows(), (20.0, 32.0))

    def test_a_box_that_was_never_there_follows_the_old_rule(self) -> None:
        box = self._box()
        self._resize(box, 20.0, 40.0)
        self._resize(box, 20.0, 36.0)            # lower than the taller box, a place it never had
        self.assertEqual(box.group_rows(), (20.0, 40.0))

    def test_the_places_are_text_that_comes_back_and_bad_text_is_left_out(self) -> None:
        box = self._box()
        self._resize(box, 20.0, 28.0)
        self._resize(box, 20.0, 40.0)
        text = box.held_places()
        self.assertEqual(text, "10,20,30,12:;10,20,30,8:20,32")

        other = self._box((10.0, 20.0, 30.0, 20.0))
        other.set_held_places(text + ";nonsense;1,2,3:;5,5,5,5:9,3")
        self.assertEqual(other.held_places(), text)
        self._resize(other, 20.0, 28.0)
        self.assertEqual(other.group_rows(), (20.0, 32.0))
        self.assertEqual(self._box().held_places(), "")

    def test_where_a_box_stood_for_its_row_is_text_too(self) -> None:
        box = self._box()
        box.remember_standing((50, 20, 30, 12), QRectF(10.5, 20.0, 29.0, 12.0))
        self.assertEqual(box.stood_when((50, 20, 30, 12)), QRectF(10.5, 20.0, 29.0, 12.0))
        self.assertIsNone(box.stood_when((50, 20, 30, 13)))
        text = box.held_places()
        self.assertEqual(text, "|50,20,30,12>10.5,20.0,29.0,12.0")

        other = self._box()
        other.set_held_places("10,20,30,8:20,32" + text + ";nonsense;1,2,3,4>5,6;1,2,3,4>5,6,0,7")
        self.assertEqual(other.held_places(), "10,20,30,8:20,32" + text)
        self.assertEqual(other.stood_when((50, 20, 30, 12)), QRectF(10.5, 20.0, 29.0, 12.0))

    def test_a_box_knows_what_it_was_before_the_user_changed_it_not_when_it_followed(self) -> None:
        box = self._box()
        before = box.scene_rect()
        box.setPos(before.x(), before.y() + 2.0)
        box.keep_group(before, resized=False, with_its_row=True)
        self.assertIsNone(box.changed_from)
        box.keep_group(before, resized=False)
        self.assertEqual(box.changed_from, before)

    def test_only_so_many_places_are_kept_and_the_first_always(self) -> None:
        box = self._box()
        for bottom in range(40, 40 + 3 * EditableBandRectItem._PLACES_KEPT):
            self._resize(box, 20.0, float(bottom))
        places = box.held_places().split(";")
        self.assertEqual(len(places), EditableBandRectItem._PLACES_KEPT)
        self.assertEqual(places[0], "10,20,30,12:")      # where it was made
        self._resize(box, 20.0, 32.0)
        self.assertIsNone(box.group_rows())


if __name__ == "__main__":
    unittest.main()
