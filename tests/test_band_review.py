"""The check after Detect Band: is there a band in each box, and undo of box changes."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QKeyEvent, QKeySequence
from PySide6.QtWidgets import QApplication

from core import band_clarity
from core import blot_auto_detect as bad
from core.quant_session import ROLE_LOADING, ROLE_TARGET, QuantSession
from test_blot_auto_detect import _blot
from test_quantify_flow import FlowCase


# ── core.band_clarity ────────────────────────────────────────────────────────


def _membrane(sigma: float = 25.0, *, shape=(200, 300), seed: int = 3) -> np.ndarray:
    return np.random.default_rng(seed).normal(900.0, sigma, size=shape)


def test_pixel_noise_is_the_spread_of_the_membrane():
    assert abs(band_clarity.pixel_noise(_membrane(25.0)) - 25.0) < 2.0
    assert abs(band_clarity.pixel_noise(_membrane(60.0)) - 60.0) < 5.0


def test_pixel_noise_is_not_fooled_by_bands_or_an_enlarged_image():
    blot = _blot([90, 170], 6)
    assert abs(band_clarity.pixel_noise(blot) - 25.0) < 4.0
    enlarged = np.repeat(np.repeat(_membrane(25.0), 2, axis=0), 2, axis=1)
    assert band_clarity.pixel_noise(enlarged) > 15.0


def test_pixel_noise_of_a_colour_image_is_taken_from_its_grey_values():
    colour = np.dstack([_membrane(25.0)] * 3)
    assert abs(band_clarity.pixel_noise(colour) - 25.0) < 2.0


def test_box_on_a_band_stands_out_and_a_box_on_membrane_does_not():
    blot = _blot([90], 6)
    left = (348 - 34.0 * 5) / 2.0
    on_band = (left - 14, 80, 28, 20)
    on_membrane = (left - 14, 180, 28, 20)

    assert band_clarity.box_contrast(blot, on_band, []) > 20
    assert abs(band_clarity.box_contrast(blot, on_membrane, [])) < band_clarity.SEEN_CONTRAST
    assert band_clarity.boxes_seen(blot, [on_band, on_membrane]) == [True, False]


def test_noise_worked_out_before_gives_the_same_answer():
    blot = _blot([90], 6)
    left = (348 - 34.0 * 5) / 2.0
    boxes = [(left - 14, 80, 28, 20), (left - 14, 180, 28, 20)]
    noise = band_clarity.pixel_noise(blot)
    assert band_clarity.boxes_seen(blot, boxes, noise=noise) == band_clarity.boxes_seen(blot, boxes)


def test_dark_bands_on_a_light_image_are_seen_when_told_so():
    blot = 65535 - _blot([90], 6)
    left = (348 - 34.0 * 5) / 2.0
    box = (left - 14, 80, 28, 20)

    assert band_clarity.boxes_seen(blot, [box], light_on_dark=False) == [True]
    assert band_clarity.boxes_seen(blot, [box], light_on_dark=True) == [False]


def test_faint_band_is_still_seen():
    image = _membrane(25.0)
    image[95:101, 100:130] += 90.0     # under four noise levels, six lines high
    assert band_clarity.boxes_seen(image, [(100, 88, 30, 20)]) == [True]


def _noisy_blot(lifts, *, sigma: float = 1500.0, seed: int = 5) -> tuple[np.ndarray, list]:
    """A long exposure of a weak signal: bands that lift each pixel by about the noise."""
    image = np.random.default_rng(seed).normal(11000.0, sigma, size=(260, 348))
    boxes = []
    for lane, lift in enumerate(lifts):
        left = 40 + 34 * lane
        image[205:209, left + 1:left + 27] += lift * sigma     # four lines high, 26 px wide
        boxes.append((float(left), 201.0, 28.0, 11.0))
    return image, boxes


def test_faint_bands_on_a_noisy_blot_are_seen():
    # No pixel of these bands stands two noise levels out, yet each band is a
    # mean over a hundred pixels and plain to the eye.
    image, boxes = _noisy_blot([1.7, 1.9, 2.3, 2.0, 1.8, 4.0])
    contrasts = [band_clarity.box_contrast(image, box, []) for box in boxes]
    assert min(contrasts) < band_clarity.SEEN_CONTRAST

    assert band_clarity.boxes_seen(image, boxes) == [True] * 6


def test_an_empty_box_on_a_noisy_blot_is_still_not_seen():
    image, boxes = _noisy_blot([1.7, 1.9, 2.3, 0.0, 1.8, 4.0])

    assert band_clarity.boxes_seen(image, boxes) == [True, True, True, False, True, True]
    # Noise alone, wherever the boxes are put, is not taken for bands.
    empty, boxes = _noisy_blot([0.0] * 6)
    assert band_clarity.boxes_seen(empty, boxes) == [False] * 6


def test_uneven_background_beside_strong_bands_is_not_a_faint_band():
    # On a quiet image a box reads a little above its strips where the
    # background is uneven: far beyond chance, but a few percent of the bands.
    image, boxes = _noisy_blot([40.0, 45.0, 1.4, 50.0], sigma=300.0)

    assert band_clarity.boxes_seen(image, boxes) == [True, True, False, True]


def test_what_cannot_be_told_counts_as_seen():
    flat = np.full((100, 100), 500, dtype=np.uint16)        # no noise to compare with
    assert band_clarity.box_contrast(flat, (20, 20, 30, 20), []) is None
    assert band_clarity.boxes_seen(flat, [(20, 20, 30, 20)]) == [True]
    # No background strip above or below: the box is as high as the image.
    assert band_clarity.box_contrast(_membrane(), (20, 0, 30, 200), []) is None
    # A box outside the image.
    assert band_clarity.box_contrast(_membrane(), (400, 20, 30, 20), []) is None


# ── The detector's review of its own boxes ───────────────────────────────────


def _row_of_boxes(row_index: int, y: float, lanes: int = 6, *, width: int = 348) -> dict:
    left = (width - 34.0 * (lanes - 1)) / 2.0
    return {
        "row_index": row_index,
        "roi": (left - 14, y, 34.0 * (lanes - 1) + 28, 20),
        "lanes": [
            {
                "lane_index": lane + 1,
                "lane_rect": (left + lane * 34.0 - 14, y, 28, 20),
                "bands": [{
                    "band_rect": (left + lane * 34.0 - 14, y, 28, 20),
                    "band_index": 1, "row_index": row_index,
                }],
            }
            for lane in range(lanes)
        ],
    }


def test_clean_blot_passes_the_review_untouched():
    result = bad.detect_blot(_blot([70, 170], 6))
    assert result["declined"] is None
    assert result["rows_left_out"] == 0
    assert [len(row["lanes"]) for row in result["rows"]] == [6, 6]


def test_row_of_boxes_on_empty_membrane_is_left_out_and_the_rest_renumbered():
    blot = _blot([170], 6)
    found = [_row_of_boxes(1, 60), _row_of_boxes(2, 160)]

    kept, adjacent, review = bad._reviewed(blot, found, [{"row_index": 2}], True, True)

    assert review == {"declined": None, "rows_left_out": 1}
    assert [row["row_index"] for row in kept] == [1]
    assert kept[0]["lanes"][0]["bands"][0]["row_index"] == 1
    assert kept[0]["roi"][1] == 160
    assert adjacent == [{"row_index": 1}]


def test_boxes_on_noise_are_not_placed_at_all():
    found = [_row_of_boxes(1, 60), _row_of_boxes(2, 160)]

    kept, adjacent, review = bad._reviewed(
        _membrane(shape=(260, 348)), found, [{"row_index": 1}], True, True
    )

    assert (kept, adjacent) == ([], [])
    assert review == {"declined": "noise", "rows_left_out": 0}


def test_row_with_some_empty_lanes_is_kept_whole():
    blot = _blot([90], 6, blank_lanes=(1, 4))
    kept, _adjacent, review = bad._reviewed(blot, [_row_of_boxes(1, 80)], [], True, True)
    assert review == {"declined": None, "rows_left_out": 0}
    assert len(kept[0]["lanes"]) == 6


def test_single_spot_is_not_boxed_unless_the_user_gave_the_lane_count():
    blot = _blot([90], 1)
    spot = [_row_of_boxes(1, 80, lanes=1)]

    kept, _adjacent, review = bad._reviewed(blot, spot, [], True, True)
    assert (kept, review["declined"]) == ([], "single_spot")

    spot = [_row_of_boxes(1, 80, lanes=1)]
    kept, _adjacent, review = bad._reviewed(blot, spot, [], True, False)
    assert (len(kept), review["declined"]) == (1, None)


def test_noise_image_gives_no_rows():
    noise = np.clip(_membrane(40.0, shape=(260, 348)), 0, 65535).astype(np.uint16)
    result = bad.detect_blot(noise)
    assert result["rows"] == []
    assert result["rows_left_out"] == 0


# ── The session: boxes without a band ────────────────────────────────────────


def _measurement(lane: int, value: float, *, seen: bool | None, y: float = 10.0) -> dict:
    return {
        "lane": lane, "band": f"#{lane}", "Area": 100, "IntDen": value, "Net IntDen": value,
        "Background": 0.0, "Saturated": 0, "box_x": 20.0 * lane, "box_y": y,
        "box_width": 16.0, "box_height": 8.0, "band_seen": seen,
    }


def test_session_names_the_boxes_in_which_no_band_is_seen():
    session = QuantSession()
    session.set_image_rows("a.tif", "a.tif", [
        [_measurement(1, 10.0, seen=True), _measurement(2, 1.0, seen=False),
         _measurement(3, 1.0, seen=False)],
        [_measurement(4, 5.0, seen=True, y=40.0), _measurement(5, 5.0, seen=None, y=40.0),
         _measurement(6, 5.0, seen=True, y=40.0)],
    ])

    rows = session.rows()
    assert rows[0].empty_bands == ["#2", "#3"]
    assert rows[1].empty_bands == []
    notes = [details for code, details in session.warnings() if code == "no_band"]
    assert notes == [{"image": "a.tif", "row": 1, "bands": "#2, #3"}]
    seen = [record["Band seen"] for record in session.records()]
    assert seen == ["yes", "no", "no", "yes", "", "yes"]


def test_choices_of_an_image_can_be_taken_back():
    session = QuantSession()
    rows = [[_measurement(1, 10.0, seen=True)], [_measurement(2, 5.0, seen=True, y=40.0)]]
    session.set_image_rows("a.tif", "a.tif", rows)
    session.set_image_rows("b.tif", "b.tif", [[_measurement(1, 7.0, seen=True)]])
    session.set_role("a.tif", 1, ROLE_LOADING)
    session.set_role("a.tif", 2, ROLE_TARGET)
    session.set_name("a.tif", 2, "pERK")
    kept = session.choices("a.tif")

    session.set_name("a.tif", 2, "something else")
    session.set_role("a.tif", 1, ROLE_TARGET)
    session.set_name("b.tif", 1, "ERK")
    session.restore_choices("a.tif", kept)

    by_key = {row.key: row for row in session.rows()}
    assert by_key[("a.tif", 1)].role == ROLE_LOADING
    assert (by_key[("a.tif", 2)].role, by_key[("a.tif", 2)].name) == (ROLE_TARGET, "pERK")
    assert by_key[("b.tif", 1)].name == "ERK"       # another image is left alone


# ── In the window ────────────────────────────────────────────────────────────


class BandReviewFlowTests(FlowCase):
    def _boxes(self, window) -> list[tuple[float, float, float, float]]:
        return [
            (round(rect.x(), 1), round(rect.y(), 1), round(rect.width(), 1), round(rect.height(), 1))
            for row in window.canvas.ordered_auto_band_rows() for rect, _lane in row
        ]

    def _move_first_box(self, window, dy: float) -> None:
        index = window._active_slot_index
        moved = window._clone_auto_detections(window.canvas.get_auto_detections())
        rect = moved[0]["bands"][0]["band_rect"]
        moved[0]["bands"][0]["band_rect"] = QRectF(
            rect.x(), rect.y() + dy, rect.width(), rect.height()
        )
        window.canvas.set_auto_detect_overlays(moved, quiet_lanes=True)
        window._on_quant_boxes_edited(index, moved)
        self._pump(0.3)

    def test_detected_boxes_all_hold_a_band_and_nothing_is_said(self) -> None:
        window = self._open(self._two_row_blot())

        self.assertEqual([row.empty_bands for row in self._rows(window)], [[], []])
        self.assertFalse([code for code, _ in window._quant_session.warnings() if code == "no_band"])
        self.assertTrue(window.results_panel._warning_label.isHidden())

    def test_box_moved_off_its_band_is_named_until_it_is_moved_back(self) -> None:
        window = self._open(self._one_row_blot(shape=(140, 260)))

        self._move_first_box(window, 60)

        notes = [details for code, details in window._quant_session.warnings() if code == "no_band"]
        self.assertEqual([(note["row"], note["bands"]) for note in notes], [(1, "#1")])
        # A box without a band asks nothing of the user (an empty lane is as
        # it should be): it is not in the list under the rows.  The export
        # names it.
        label = window.results_panel._warning_label
        self.assertNotIn("No band", label.text())
        exported = list(window._quant_export_sheets()["Notices"]["Notice"])
        self.assertTrue(any("No band is seen in" in line and "(#1)" in line for line in exported), exported)
        # On the image that box is drawn dashed, the others as before.
        items = window.canvas._ordered_auto_band_items_row_major()
        self.assertEqual([item.band_seen() for item in items], [False] + [True] * 5)

        self._move_first_box(window, -60)

        self.assertFalse([code for code, _ in window._quant_session.warnings() if code == "no_band"])
        self.assertTrue(label.isHidden())
        items = window.canvas._ordered_auto_band_items_row_major()
        self.assertTrue(all(item.band_seen() for item in items))

    def test_the_warning_is_translated(self) -> None:
        from core.notice_text import notice_lines

        window = self._open(self._one_row_blot(shape=(140, 260)))
        self._move_first_box(window, 60)

        warnings = window._quant_session.warnings()
        self.assertIn("没有条带", " ".join(notice_lines(warnings, "zh_CN", short=True)))
        self.assertIn("没有看到条带", " ".join(notice_lines(warnings, "zh_CN")))

    def test_box_drawn_on_empty_membrane_is_named(self) -> None:
        window = self._open(self._one_row_blot(shape=(140, 260)))

        window._on_quant_region_drawn(window._active_slot_index, QRectF(30, 90, 140, 20))
        self._pump(0.1)

        notes = [details for code, details in window._quant_session.warnings() if code == "no_band"]
        self.assertEqual(len(notes), 1)
        self.assertEqual(notes[0]["row"], 2)
        self.assertEqual(len(notes[0]["bands"].split(", ")), 6)

    def test_exported_sheets_say_whether_a_band_was_seen(self) -> None:
        window = self._open(self._one_row_blot(shape=(140, 260)))
        self._move_first_box(window, 60)

        sheets = window._quant_export_sheets()

        self.assertEqual(
            list(sheets["Band measurements"]["Band seen"]), ["no"] + ["yes"] * 5
        )
        method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
        self.assertIn("2 pixel-noise levels", method["Band seen"])
        self.assertIn("a quarter of the strongest band", method["Band seen"])

    def test_noise_is_not_boxed_and_the_message_says_what_to_do(self) -> None:
        noise = np.clip(
            np.random.default_rng(5).normal(3000.0, 60.0, size=(140, 260)), 0, 65535
        ).astype(np.uint16)
        window = self._open(noise)

        self.assertFalse(window.canvas._auto_band_items)
        self.assertFalse(window._quant_session.has_rows())
        self.assertIn("drag a box round a row of bands", window._status_bar.currentMessage())
        # Nothing changed, so there is nothing to undo.
        self.assertFalse(window.param_panel._undo_btn.isEnabled())


class QuantifyUndoTests(FlowCase):
    _boxes = BandReviewFlowTests._boxes
    _move_first_box = BandReviewFlowTests._move_first_box

    def _summary(self, window) -> list[tuple]:
        return [
            (row.row_number, row.role, row.name, row.lane_count,
             [round(float(m["Net IntDen"]), 1) for m in row.measurements])
            for row in self._rows(window)
        ]

    def test_nothing_to_undo_on_a_fresh_window(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)

        self.assertFalse(window.param_panel._undo_btn.isEnabled())
        self.assertFalse(window._quant_undo())
        self.assertIn("Nothing to undo", window._status_bar.currentMessage())

    def test_undo_brings_back_a_deleted_row_with_its_name_and_role(self) -> None:
        window = self._open(self._two_row_blot())
        first, second = self._rows(window)
        window._on_quant_row_name_changed(first.key[0], first.key[1], "pERK")
        window._on_quant_row_name_changed(second.key[0], second.key[1], "Vinculin")
        before, boxes = self._summary(window), self._boxes(window)

        window.results_panel._delete_button(0).click()
        self._pump(0.05)
        self.assertEqual(len(self._rows(window)), 1)
        self.assertIn("Undo", window._status_bar.currentMessage())

        window.param_panel._undo_btn.click()
        self._pump(0.05)

        self.assertEqual(self._summary(window), before)
        self.assertEqual(self._boxes(window), boxes)
        self.assertEqual(window.results_panel.row_count(), 2)
        self.assertNotEqual(self._cell(window, 0, 0), "")
        self.assertIn("Undone", window._status_bar.currentMessage())

    def test_undo_brings_back_cleared_boxes(self) -> None:
        window = self._open(self._two_row_blot())
        before, boxes = self._summary(window), self._boxes(window)

        window.param_panel._clear_boxes_btn.click()
        self.assertFalse(window.canvas._auto_band_items)
        self.assertIn("Undo", window._status_bar.currentMessage())
        self.assertTrue(window._quant_undo())

        self.assertEqual(self._summary(window), before)
        self.assertEqual(self._boxes(window), boxes)

    def test_undo_puts_a_moved_box_back_in_one_step(self) -> None:
        window = self._open(self._one_row_blot(shape=(140, 260)))
        before, boxes = self._summary(window), self._boxes(window)
        steps = len(window._quant_undo_stack)

        # A drag reports the box many times on its way.
        index = window._active_slot_index
        for dy in (10, 20, 30, 40, 50, 60):
            moved = window._clone_auto_detections(window.canvas.get_auto_detections())
            rect = moved[0]["bands"][0]["band_rect"]
            moved[0]["bands"][0]["band_rect"] = QRectF(
                rect.x(), boxes[0][1] + dy, rect.width(), rect.height()
            )
            window.canvas.set_auto_detect_overlays(moved, quiet_lanes=True)
            window._on_quant_boxes_edited(index, moved)
        self._pump(0.3)
        self.assertEqual(len(window._quant_undo_stack), steps + 1)
        self.assertNotEqual(self._boxes(window), boxes)
        self.assertTrue(self._rows(window)[0].empty_bands)

        self.assertTrue(window._quant_undo())

        self.assertEqual(self._boxes(window), boxes)
        self.assertEqual(self._summary(window), before)
        self.assertFalse(self._rows(window)[0].empty_bands)

    def test_two_moves_are_two_steps(self) -> None:
        window = self._open(self._one_row_blot(shape=(140, 260)))
        boxes = self._boxes(window)

        self._move_first_box(window, 20)
        once = self._boxes(window)
        self._move_first_box(window, 20)

        window._quant_undo()
        self.assertEqual(self._boxes(window), once)
        window._quant_undo()
        self.assertEqual(self._boxes(window), boxes)

    def test_undo_takes_back_another_lane_count(self) -> None:
        window = self._open(self._two_row_blot())
        before, boxes = self._summary(window), self._boxes(window)

        window.param_panel.lane_count.setValue(5)
        self._pump(0.05)
        self.assertEqual(self._rows(window)[0].lane_count, 5)
        window._quant_undo()

        self.assertEqual(self._boxes(window), boxes)
        self.assertEqual(self._summary(window), before)
        self.assertEqual(window.param_panel.get_lane_count(), 6)

    def test_undo_takes_back_a_drawn_region_and_then_the_detection(self) -> None:
        window = self._open(self._two_row_blot())
        boxes = self._boxes(window)

        window._on_quant_region_drawn(window._active_slot_index, QRectF(30, 22, 140, 16))
        self._pump(0.05)
        window._quant_undo()
        self.assertEqual(self._boxes(window), boxes)

        # One more step back: the image as it was before Detect Band.
        self.assertTrue(window._quant_undo())
        self.assertFalse(window.canvas._auto_band_items)
        self.assertFalse(window._quant_session.has_rows())
        self.assertFalse(window.param_panel._undo_btn.isEnabled())

    def test_detect_band_that_changes_nothing_is_not_a_step(self) -> None:
        window = self._open(self._two_row_blot())
        boxes = self._boxes(window)

        window.param_panel._auto_lane_btn.click()
        window.param_panel._auto_lane_btn.click()
        self.assertEqual(self._boxes(window), boxes)
        self.assertEqual(len(window._quant_undo_stack), 1)

        # One Undo goes back to before the first detection.
        self.assertTrue(window._quant_undo())
        self.assertFalse(window.canvas._auto_band_items)

    def test_undo_works_on_the_image_that_was_changed_last(self) -> None:
        window = self._open(self._two_row_blot(), self._one_row_blot([15000.0] * 6, seed=3))
        first = window._loaded_slot_indices()[0]
        second = window._loaded_slot_indices()[1]

        window._set_active_slot(second)
        window.param_panel._clear_boxes_btn.click()
        window._set_active_slot(first)
        self.assertEqual(len(self._rows(window)), 2)

        window._quant_undo()

        self.assertEqual(len(self._rows(window)), 3)
        self.assertEqual(len(window._image_panels[second].canvas._auto_band_items), 6)
        self.assertEqual(len(window._image_panels[first].canvas._auto_band_items), 12)

    def test_turning_the_image_forgets_its_steps(self) -> None:
        window = self._open(self._two_row_blot())
        window.param_panel._clear_boxes_btn.click()
        self.assertTrue(window.param_panel._undo_btn.isEnabled())

        window._quant_image_changed(window._active_slot_index)

        self.assertFalse(window.param_panel._undo_btn.isEnabled())
        self.assertFalse(window._quant_undo())

    def test_removing_the_image_forgets_its_steps(self) -> None:
        window = self._open(self._two_row_blot())
        index = window._active_slot_index
        path = window._slot_states[index]["path"]

        window._reset_quant_slot(index, forget_image=path)

        self.assertFalse(window._quant_undo_stack)
        self.assertFalse(window.param_panel._undo_btn.isEnabled())

    def test_the_undo_key_undoes_in_quantify(self) -> None:
        window = self._open(self._two_row_blot())
        boxes = self._boxes(window)
        window.param_panel._clear_boxes_btn.click()

        binding = QKeySequence.keyBindings(QKeySequence.StandardKey.Undo)[0][0]
        event = QKeyEvent(
            QKeyEvent.Type.KeyPress, binding.key(), binding.keyboardModifiers()
        )
        QApplication.sendEvent(window, event)
        self._pump(0.05)

        self.assertEqual(self._boxes(window), boxes)

    def test_undo_button_is_translated(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)
        window.param_panel.set_language("zh_CN")
        self.assertEqual(window.param_panel._undo_btn.text(), "撤销")
        self.assertEqual(window.param_panel._undo_btn.cursor().shape(), Qt.CursorShape.PointingHandCursor)
