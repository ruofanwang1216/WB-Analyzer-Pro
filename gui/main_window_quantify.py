"""The Quantify workspace: band boxes, live measurement, rows and their roles.

Mixed into MainWindow (gui.main_window); methods rely on its attributes.

Flow: the user selects an image and clicks Detect Band.  Its band rows are
found on the whole image and boxed (core.blot_auto_detect); separate groups of
bands in one row become rows of their own.  The boxes are measured straight
away and every change to them — moving, resizing, deleting, another lane
count, a region drawn by hand — is measured again at once.  The measured rows
feed the Band rows list, the data table and the chart; nothing else has to be
confirmed.  Nothing is detected when an image is merely opened.
"""
from __future__ import annotations

from pathlib import Path

import numpy as np
from PIL import Image
from PySide6.QtCore import QRectF, Qt, QTimer
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import QApplication

from core.quant_session import ROLE_TARGET, QuantSession
from utils.i18n import tr
from utils.logger import get_logger

log = get_logger(__name__)


def _presentation_pixels(raw: np.ndarray, transform) -> np.ndarray:
    """Native-depth pixels resampled into presentation (canvas) geometry."""
    value = transform.sanitized()
    pixels = np.asarray(raw)
    if pixels.ndim == 3:
        rgb = pixels[:, :, :3].astype(np.float32)
        pixels = 0.299 * rgb[:, :, 0] + 0.587 * rgb[:, :, 1] + 0.114 * rgb[:, :, 2]
    if value.is_identity():
        return pixels
    height, width = pixels.shape
    matrix, output_size = value.affine(width, height)
    inverse = np.linalg.inv(matrix)
    coefficients = tuple(float(v) for v in (*inverse[0], *inverse[1]))
    source = np.ascontiguousarray(pixels, dtype=np.float32)
    border = np.concatenate([source[0], source[-1], source[:, 0], source[:, -1]])
    image = Image.fromarray(source, mode="F").transform(
        output_size,
        Image.Transform.AFFINE,
        coefficients,
        resample=Image.Resampling.BILINEAR,
        fillcolor=float(np.median(border)),
    )
    return np.asarray(image, dtype=np.float32)


def _snapped(rect: QRectF) -> tuple[float, float, float, float]:
    """A box on whole pixels, so equal boxes cover equal numbers of pixels."""
    return (
        float(round(rect.x())),
        float(round(rect.y())),
        float(max(1, round(rect.width()))),
        float(max(1, round(rect.height()))),
    )


class QuantifyMixin:
    """Band boxes and live measurement of the Quantify workspace."""

    # ── State ─────────────────────────────────────────────────────────────────

    def _init_quantify_state(self) -> None:
        self._quant_session = QuantSession()
        self._quant_measure_timer = QTimer(self)
        self._quant_measure_timer.setSingleShot(True)
        self._quant_measure_timer.setInterval(120)
        self._quant_measure_timer.timeout.connect(self._quant_measure_dirty_slots)
        self._quant_dirty_slots: set[int] = set()
        self._quant_pixel_cache: dict[int, tuple[tuple, np.ndarray]] = {}
        self._quant_noise_cache: dict[int, tuple[np.ndarray, float]] = {}
        self._quant_blank_cache: dict[int, tuple[np.ndarray, np.ndarray]] = {}
        # Whether the bands of each image are brighter than its membrane.
        self._quant_polarity_cache: dict[int, tuple[np.ndarray, bool]] = {}
        # What the boxes were before each change, newest last (see _quant_remember).
        self._quant_undo_stack: list[dict] = []
        self._quant_gesture_slot: int | None = None
        # A lane count typed while no image was selected: it goes with the
        # image the next region is dragged on.
        self._quant_lanes_typed_unplaced = False

    @staticmethod
    def _new_quant_state() -> dict:
        return {
            "detections": [],        # lane frames with their band boxes
            "lane_count": None,      # lanes on this image (None until detected)
            "light_on_dark": True,
            "whole_image": True,     # boxes still come from whole-image detection
            "regions": [],           # regions the user drew, in drawing order
            "adjacent": False,       # a faint adjacent band was seen
            "cut_rows": 0,           # rows whose boxes the last Detect ended between two bands
            "detected": False,       # detection has run for this image
            "lanes_chosen": False,   # the user set Lanes before the first detection
            "lanes_typed": False,    # the user gave this image's lane count in the Lanes field
            "lanes_from": None,      # "estimated" by Detect Band, or "set" in the Lanes field
        }

    def _quant_state(self, slot_index: int) -> dict:
        slot = self._slot_states[slot_index]
        state = slot.get("quant")
        if state is None:
            state = self._new_quant_state()
            slot["quant"] = state
        return state

    def _reset_quant_slot(self, slot_index: int, *, forget_image: str | None = None) -> None:
        """Forget the boxes of one image (it was removed, replaced or transformed)."""
        self._slot_states[slot_index]["quant"] = self._new_quant_state()
        self._quant_dirty_slots.discard(slot_index)
        self._quant_pixel_cache.pop(slot_index, None)
        self._quant_noise_cache.pop(slot_index, None)
        self._quant_blank_cache.pop(slot_index, None)
        self._quant_polarity_cache.pop(slot_index, None)
        self._quant_forget_undo(slot_index)
        if forget_image:
            self._quant_session.remove_image(forget_image)
            self._refresh_quant_results()

    def _quant_image_changed(self, slot_index: int) -> None:
        """The image was rotated or flipped: its old boxes no longer fit."""
        previous = self._quant_state(slot_index)
        had_boxes = bool(previous["detected"] and previous["detections"])
        lane_count = previous["lane_count"] if previous["detected"] else None
        self._slot_states[slot_index]["quant"] = self._new_quant_state()
        # A lane count the user typed is still theirs for the image as it is turned now.
        self._slot_states[slot_index]["quant"]["lanes_typed"] = bool(
            lane_count and previous.get("lanes_typed")
        )
        self._quant_dirty_slots.discard(slot_index)
        # Boxes of the image as it was turned before would not fit it now.
        self._quant_forget_undo(slot_index)
        if had_boxes and self._quantify_on_screen():
            # The user had asked for this image's bands: find them again.
            self._quant_detect_slot(slot_index, lane_count=lane_count)
        else:
            self._image_panels[slot_index].canvas.clear_auto_overlays()
            self._quant_measure_slot(slot_index)

    # ── Undo ──────────────────────────────────────────────────────────────────

    _QUANT_UNDO_STEPS = 30

    @staticmethod
    def _quant_boxes_signature(state: dict) -> list[tuple]:
        return [
            (
                band.get("row_index"),
                round(band["band_rect"].x(), 2), round(band["band_rect"].y(), 2),
                round(band["band_rect"].width(), 2), round(band["band_rect"].height(), 2),
            )
            for frame in state["detections"]
            for band in frame["bands"]
        ]

    def _quant_remember(self, slot_index: int, *, gesture: bool = False) -> None:
        """Keep the boxes of one image as they are now, so Undo can bring them back.

        Called before anything that changes them.  A box that is dragged
        changes many times on its way: with ``gesture`` only the state before
        the first of those changes is kept.
        """
        path = self._slot_states[slot_index].get("path")
        if not path:
            return
        if gesture and self._quant_gesture_slot == slot_index:
            return
        state = self._quant_state(slot_index)
        snapshot = dict(state)
        snapshot["detections"] = self._clone_auto_detections(state["detections"])
        snapshot["regions"] = [QRectF(region) for region in state["regions"]]
        self._quant_undo_stack.append({
            "slot": slot_index,
            "path": path,
            "quant": snapshot,
            "choices": self._quant_session.choices(path),
        })
        del self._quant_undo_stack[:-self._QUANT_UNDO_STEPS]
        self._quant_gesture_slot = slot_index if gesture else None
        self._sync_quant_undo()

    def _quant_same_boxes(self, slot_index: int, kept: dict) -> bool:
        current = self._quant_state(slot_index)
        return (
            self._quant_boxes_signature(current) == self._quant_boxes_signature(kept)
            and current["lane_count"] == kept["lane_count"]
        )

    def _quant_drop_empty_step(self, slot_index: int) -> None:
        """Forget the state kept last when the change left the boxes as they were."""
        stack = self._quant_undo_stack
        if stack and stack[-1]["slot"] == slot_index and self._quant_same_boxes(
            slot_index, stack[-1]["quant"]
        ):
            stack.pop()
            self._sync_quant_undo()

    def _quant_forget_undo(self, slot_index: int | None = None) -> None:
        """Drop the kept states of one image, or of all (the image is no longer the same)."""
        self._quant_undo_stack = [
            entry for entry in self._quant_undo_stack
            if slot_index is not None and entry["slot"] != slot_index
        ]
        self._quant_gesture_slot = None
        self._sync_quant_undo()

    def _sync_quant_undo(self) -> None:
        self.param_panel.set_undo_available(bool(self._quant_undo_stack))

    def _quant_undo(self) -> bool:
        """Put the boxes back as they were before the last change.  True when something was undone."""
        if self._quant_dirty_slots:
            # A box is still on its way: settle it first.
            self._quant_measure_timer.stop()
            self._quant_measure_dirty_slots()
        self._quant_gesture_slot = None
        while self._quant_undo_stack:
            entry = self._quant_undo_stack.pop()
            slot_index = entry["slot"]
            if self._slot_states[slot_index].get("path") != entry["path"]:
                continue   # that image was closed
            if self._quant_same_boxes(slot_index, entry["quant"]):
                continue   # that step changed nothing
            self._slot_states[slot_index]["quant"] = entry["quant"]
            self._quant_show_slot(slot_index)
            self._quant_measure_slot(slot_index, refresh=False)
            # Roles and names as they were with those boxes.
            self._quant_session.restore_choices(entry["path"], entry["choices"])
            self._refresh_quant_results()
            self._sync_quant_undo()
            self._status_bar.showMessage(tr(
                "Undone: the boxes of {name} are as they were before the last change.",
                self._language, name=self._source_file_for(entry["path"]).name,
            ), 6000)
            return True
        self._sync_quant_undo()
        self._status_bar.showMessage(tr("Nothing to undo.", self._language), 4000)
        return False

    def _quantify_on_screen(self) -> bool:
        return (
            not self._home_mode_active
            and not self._figure_workspace.isHidden()
            and not self._layout_workspace_active()
        )

    # ── Detection ─────────────────────────────────────────────────────────────

    def _quant_pixels(self, slot_index: int) -> np.ndarray | None:
        """The image as shown (after rotation and flips), at native depth.

        Kept until the image or its geometry changes: every edit of a box
        looks at these pixels again.
        """
        canvas = self._image_panels[slot_index].canvas
        raw = canvas.raw_pixels_for_estimation()
        if raw is None:
            return None
        geometry = canvas.get_geometry_transform().sanitized()
        key = (
            self._slot_states[slot_index].get("path"), id(raw),
            geometry.rotation, geometry.flip_x, geometry.flip_y,
        )
        cached = self._quant_pixel_cache.get(slot_index)
        if cached is not None and cached[0] == key:
            return cached[1]
        pixels = _presentation_pixels(raw, geometry)
        self._quant_pixel_cache[slot_index] = (key, pixels)
        return pixels

    def _quant_to_canvas(self, slot_index: int) -> list[list[float]] | None:
        """How the raw image lies on the image as shown; None where they are the same."""
        canvas = self._image_panels[slot_index].canvas
        transform = canvas.get_geometry_transform()
        raw_size = canvas.raw_image_size()
        if raw_size is None or transform.is_identity():
            return None
        matrix, _shown_size = transform.affine(int(raw_size.width()), int(raw_size.height()))
        return [[float(value) for value in line] for line in matrix[:2]]

    @staticmethod
    def _lane_frames(lanes: list[dict], row_base: int = 0) -> list[dict]:
        """Detector lanes → canvas lane frames, boxes snapped to whole pixels."""
        frames: list[dict] = []
        for lane in lanes:
            bands = []
            rows = set()
            for band in lane["bands"]:
                row_index = row_base + int(band.get("row_index", 1))
                rows.add(row_index)
                bands.append({
                    "band_rect": QRectF(*_snapped(QRectF(*band["band_rect"]))),
                    "band_index": band.get("band_index", 1),
                    "row_index": row_index,
                })
            frames.append({
                "lane_index": lane["lane_index"],
                "lane_rect": QRectF(*lane["lane_rect"]),
                "row_index": next(iter(rows)) if len(rows) == 1 else None,
                "bands": bands,
            })
        return frames

    @staticmethod
    def _one_band_per_box(
        frames: list[dict], pixels, light_on_dark: bool, prefer_row: float | None = None,
        leave_rows: set | frozenset = frozenset(),
    ) -> int:
        """End the boxes of a row between two bands found in them; the rows changed.

        Detect Band only: every lane of the row is cut at the same row, and a
        box holds one band (``band_surface.one_band_boxes``).  The band rows
        in ``leave_rows`` are left as they are.
        """
        from core import band_clarity, band_surface

        by_row: dict[int, list[dict]] = {}
        for frame in frames:
            for band in frame["bands"]:
                if band.get("row_index") is not None and int(band["row_index"]) not in leave_rows:
                    by_row.setdefault(int(band["row_index"]), []).append(band)
        if not by_row:
            return 0
        gray = band_clarity.to_gray(pixels)
        changed = 0
        for bands in by_row.values():
            bands.sort(key=lambda band: band["band_rect"].x())
            rects = [band["band_rect"] for band in bands]
            try:
                cut = band_surface.one_band_boxes(
                    gray, [(r.x(), r.y(), r.width(), r.height()) for r in rects],
                    light_on_dark=light_on_dark, prefer_row=prefer_row,
                )
            except Exception:  # placing boxes must never take the window down
                log.exception("Ending the boxes between two bands failed")
                cut = None
            if not cut:
                continue
            for band, box in zip(bands, cut):
                # The baseline stays that of the box as it was: under the
                # whole group of bands.  Only the rows of the box are summed.
                whole = band["band_rect"]
                band["group_top"], band["group_bottom"] = float(whole.top()), float(whole.bottom())
                band["band_rect"] = QRectF(*box)
            changed += 1
        return changed

    def _rows_beside_a_stronger_band(
        self, slot_index: int, frames: list[dict], light_on_dark: bool,
    ) -> set[int]:
        """The band rows of ``frames`` whose bands stand beside a stronger band."""
        from core.box_fit import beside_a_stronger_band

        raw = self._image_panels[slot_index].canvas.raw_pixels_for_estimation()
        bands = [
            band for frame in frames for band in frame["bands"]
            if band.get("row_index") is not None
        ]
        if raw is None or not bands:
            return set()
        try:
            return beside_a_stronger_band(
                raw, [_snapped(band["band_rect"]) for band in bands],
                [int(band["row_index"]) for band in bands],
                noise=self._quant_pixel_noise(slot_index), light_on_dark=light_on_dark,
                to_canvas=self._quant_to_canvas(slot_index),
            )
        except Exception:  # placing boxes must never take the window down
            log.exception("Telling the band rows beside a stronger band failed")
            return set()

    def _hold_the_bands(
        self, slot_index: int, frames: list[dict], pixels, light_on_dark: bool, *,
        kept: list[dict] | None = None, limits: tuple[float, float] | None = None,
        low_to_low: bool = False,
    ) -> int:
        """Make the boxes of each row tall enough to hold their bands; the rows changed.

        Detect Band only (``core.box_fit``): a box is measured over its own
        rows, so a box that ends on the flank of its band reads it low.  The
        boxes of ``kept`` lane frames stay as they are: a taller box must not
        run into them, and they count when a faint band is told from the
        strongest one.  ``limits`` are the top and bottom of the region the
        boxes were asked for: a box is not made taller than that.

        Neighbouring boxes whose bands run into each other are then made to
        meet at the lowest point between the two bands (the boxes of such a
        row then differ in width), and a side with room beside it, past
        which its band goes on, is moved out to the end of the band.

        A box that begins on the flank of a stronger band is then moved off
        it, to the valley inside the box, and a box that reaches past the
        rows that are counted is cut back to them (no value changes by
        that), so that what a box frames is what was measured.

        With ``low_to_low`` (a region dragged by hand) the boxes are seated
        on their bands, so that the same band gets the same box however the
        region was dragged round it: a box on another band than the rest of
        its band row is put back on the line of the row, a box is made to
        hold the top of its band where that lies a row or two outside it, and
        boxes meet in the valley also where they stood further apart.  In a
        band row beside a stronger band every lane is treated alike, also
        the faintest: a box ends at the foot of its own band, and runs from
        the low above its band to the low below it (of a flat low the row
        nearest the band), also where that low lies outside ``limits``.
        """
        from core import band_clarity
        from core.box_fit import (
            MEETING_GAP, MEETING_GAP_BY_HAND, as_wide_as_the_band, beside_a_stronger_band,
            end_where_counting_ends, fit_boxes_to_bands, from_low_to_low, hold_the_top,
            meet_in_the_valley, off_the_flank, off_the_flat, on_the_line_of_the_row,
            one_band_in_the_box,
        )

        canvas = self._image_panels[slot_index].canvas
        raw = canvas.raw_pixels_for_estimation()
        size = canvas.image_scene_size()
        new = [
            band for frame in frames for band in frame["bands"]
            if band.get("row_index") is not None
        ]
        if raw is None or size is None or not new:
            return 0
        old = [band for frame in (kept or []) for band in frame["bands"]]
        rects = [_snapped(band["band_rect"]) for band in new + old]
        rows_of = [("new", int(band["row_index"])) for band in new] + [
            ("kept", band.get("row_index")) for band in old
        ]
        # A row whose boxes were ended between two bands keeps them, like the rows that stay.
        fixed = {row for band, row in zip(new, rows_of) if "group_top" in band}
        fixed.update(rows_of[len(new):])
        try:
            noise = self._quant_pixel_noise(slot_index)
            placed_at = list(rects)
            if low_to_low:
                # No box on another band than the rest of its band row.
                placed_at = on_the_line_of_the_row(
                    raw, rects, rows_of, noise=noise, light_on_dark=light_on_dark,
                    to_canvas=self._quant_to_canvas(slot_index), fixed_rows=fixed,
                )
            has_band = band_clarity.boxes_seen(
                pixels, placed_at, light_on_dark=light_on_dark, noise=noise,
            )
            fitted = fit_boxes_to_bands(
                raw, placed_at, rows_of,
                noise=noise, image_height=float(size.height()),
                light_on_dark=light_on_dark, to_canvas=self._quant_to_canvas(slot_index),
                counts=has_band, fixed_rows=fixed, limits=limits,
            )
            # Then side to side: two bands that run into each other are
            # parted at the lowest point between them.
            fitted = meet_in_the_valley(
                pixels, fitted, rows_of,
                noise=noise, light_on_dark=light_on_dark, fixed_rows=fixed, seen=has_band,
                gap=MEETING_GAP_BY_HAND if low_to_low else MEETING_GAP,
            )
            placed = dict(
                noise=noise, light_on_dark=light_on_dark,
                to_canvas=self._quant_to_canvas(slot_index), fixed_rows=fixed,
            )
            # ... and a band that goes on past a side with room beside it is
            # held to its end.
            fitted = as_wide_as_the_band(raw, pixels, fitted, rows_of, seen=has_band, **placed)
            fitted = off_the_flank(raw, fitted, rows_of, **placed)
            if low_to_low:
                # The top of a band a row or two outside its box is taken in.
                held = hold_the_top(
                    raw, fitted, rows_of, image_height=float(size.height()), **placed,
                )
                if held != fitted:
                    fitted = held
                    has_band = band_clarity.boxes_seen(
                        pixels, fitted, light_on_dark=light_on_dark, noise=noise,
                    )
            def top_and_bottom(boxes):
                # A box that reaches onto the next band ends at the foot of its own.
                # (In a dragged region every lane of the row alike, also the
                # faintest, and only where the lanes of the row show that foot together.)
                boxes = one_band_in_the_box(
                    raw, boxes, rows_of, seen=None if low_to_low else has_band,
                    row_agrees=low_to_low, **placed,
                )
                boxes = end_where_counting_ends(raw, boxes, rows_of, **placed)
                if not low_to_low:
                    return boxes
                # Beside a stronger band: from the low above the band to the low
                # below it, and of a flat low the row nearest the band.
                boxes = off_the_flat(raw, boxes, rows_of, **placed)
                reached = from_low_to_low(
                    raw, boxes, rows_of, image_height=float(size.height()), **placed,
                )
                if reached != boxes:
                    boxes = end_where_counting_ends(raw, reached, rows_of, **placed)
                return boxes

            for _round in range(2 if low_to_low else 1):
                fitted = top_and_bottom(fitted)
                if not low_to_low:
                    break
                # The sides once more, now that every box sits on its own band
                # (a box that began on the flank of the band above was taken
                # for an empty one, and kept the side Detect Band gave it).
                # Beside a stronger band every lane of the row alike: its
                # faintest band is not told from the tail it stands on.
                beside = beside_a_stronger_band(
                    raw, fitted, rows_of, noise=noise, light_on_dark=light_on_dark,
                    to_canvas=self._quant_to_canvas(slot_index),
                )
                has_band = [
                    bool(seen) or row in beside
                    for seen, row in zip(band_clarity.boxes_seen(
                        pixels, fitted, light_on_dark=light_on_dark, noise=noise,
                    ), rows_of)
                ]
                met = meet_in_the_valley(
                    pixels, fitted, rows_of, noise=noise, light_on_dark=light_on_dark,
                    fixed_rows=fixed, seen=has_band, gap=MEETING_GAP_BY_HAND,
                )
                if met == fitted:
                    break
                fitted = met
            else:
                # The sides were moved last: a baseline is found in the columns
                # of its box, so its ends may now lie a row from where the box
                # ends.  Top and bottom once more, for the sides the boxes have.
                fitted = top_and_bottom(fitted)
        except Exception:  # placing boxes must never take the window down
            log.exception("Making the boxes hold their bands failed")
            return 0
        changed = set()
        for band, row, before, after in zip(new, rows_of, rects, fitted):
            if tuple(after) != tuple(before):
                band["band_rect"] = QRectF(*after)
                changed.add(row)
        return len(changed)

    @staticmethod
    def _renumber_rows(frames: list[dict]) -> list[dict]:
        """Number the band rows 1..n: top of the image down, side-by-side groups left to right."""
        spans: dict[int, QRectF] = {}
        for frame in frames:
            for band in frame["bands"]:
                row = band.get("row_index")
                if row is not None:
                    rect = QRectF(band["band_rect"])
                    spans[int(row)] = rect if int(row) not in spans else spans[int(row)].united(rect)

        def side_by_side(a: QRectF, b: QRectF) -> bool:
            shared = min(a.bottom(), b.bottom()) - max(a.top(), b.top())
            if shared < 0.5 * min(a.height(), b.height()):
                return False
            return a.right() <= b.left() + 1e-6 or b.right() <= a.left() + 1e-6

        lines: list[list[int]] = []
        for row in sorted(spans, key=lambda r: spans[r].center().y()):
            if lines and all(side_by_side(spans[other], spans[row]) for other in lines[-1]):
                lines[-1].append(row)
            else:
                lines.append([row])
        order = [row for line in lines for row in sorted(line, key=lambda r: spans[r].left())]
        new_number = {row: position for position, row in enumerate(order, start=1)}
        for frame in frames:
            for band in frame["bands"]:
                row = band.get("row_index")
                if row is not None:
                    band["row_index"] = new_number[int(row)]
            if frame.get("row_index") is not None:
                frame["row_index"] = new_number.get(int(frame["row_index"]))
        return frames

    @staticmethod
    def _close_row_numbers(frames: list[dict]) -> list[dict]:
        """Number the band rows 1..n in the order they already have.

        Rows boxed one after the other keep the order they were boxed in,
        wherever they sit on the image; this only closes gaps in the numbers.
        """
        numbers = sorted({
            int(band["row_index"])
            for frame in frames for band in frame["bands"]
            if band.get("row_index") is not None
        })
        new_number = {row: position for position, row in enumerate(numbers, start=1)}
        for frame in frames:
            for band in frame["bands"]:
                if band.get("row_index") is not None:
                    band["row_index"] = new_number[int(band["row_index"])]
            if frame.get("row_index") is not None:
                frame["row_index"] = new_number.get(int(frame["row_index"]))
        return frames

    def _quant_detect_slot(self, slot_index: int, *, lane_count: int | None = None) -> bool:
        """Find and box the band rows of a whole image.  True when boxes were placed."""
        from core.blot_auto_detect import detect_blot

        slot = self._slot_states[slot_index]
        if not slot.get("path"):
            return False
        pixels = self._quant_pixels(slot_index)
        if pixels is None:
            return False
        state = self._quant_state(slot_index)
        include_adjacent = (
            slot_index == self._active_slot_index and self.param_panel.include_adjacent_band()
        )
        try:
            result = detect_blot(pixels, lane_count, include_adjacent=include_adjacent)
        except Exception:  # detection must never take the window down
            log.exception("Whole-image band detection failed")
            result = {"rows": [], "lane_count": 0, "light_on_dark": True, "adjacent_rows": [],
                      "declined": None, "rows_left_out": 0}
        state["detected"] = True
        state["whole_image"] = True
        state["regions"] = []
        state["lanes_from"] = "set" if lane_count else "estimated"
        state["light_on_dark"] = bool(result.get("light_on_dark", True))
        state["adjacent"] = bool(result.get("adjacent_rows"))
        frames: list[dict] = []
        for row in result["rows"]:
            frames.extend(self._lane_frames(row["lanes"]))
        state["cut_rows"] = 0
        if not include_adjacent:
            # One band per box: where a row's boxes hold two bands, they end
            # between them and keep the stronger.  "Include adjacent band"
            # asks for both, so nothing is cut then.
            state["cut_rows"] = self._one_band_per_box(frames, pixels, state["light_on_dark"])
        # A box holds its band: where the boxes of a row end on the flanks of
        # their bands, the row is made taller.
        self._hold_the_bands(slot_index, frames, pixels, state["light_on_dark"])
        state["detections"] = self._renumber_rows(frames)
        if result["rows"]:
            state["lane_count"] = int(result["lane_count"])
        elif lane_count:
            state["lane_count"] = int(lane_count)
        self._quant_show_slot(slot_index)
        self._quant_measure_slot(slot_index)
        name = self._source_file_for(slot["path"]).name
        if result["rows"] and result.get("rows_left_out"):
            self._status_bar.showMessage(tr(
                "{name}: {rows} band row(s) × {lanes} lane(s) found and measured. "
                "{left_out} more row(s) held no clear band and were left out: "
                "drag a box round them if they are bands.",
                self._language, name=name, rows=len(result["rows"]),
                lanes=result["lane_count"], left_out=result["rows_left_out"],
            ))
        elif result["rows"]:
            self._status_bar.showMessage(tr(
                "{name}: {rows} band row(s) × {lanes} lane(s) found and measured. "
                "Wrong count? Change Lanes. Wrong place? Drag a box round the bands.",
                self._language, name=name, rows=len(result["rows"]), lanes=result["lane_count"],
            ))
        elif result.get("declined") == "single_spot":
            self._status_bar.showMessage(tr(
                "{name}: only one spot was found, which may not be a band, so nothing was "
                "boxed. Set Lanes, then drag a box round a row of bands.",
                self._language, name=name,
            ))
        else:
            self._status_bar.showMessage(tr(
                "{name}: no clear band row was found. Set Lanes, then drag a box round a row of bands.",
                self._language, name=name,
            ))
        return bool(result["rows"])

    def _quant_show_open_slots(self) -> None:
        """Draw the boxes the open images already have.  Nothing is detected here."""
        if not self._quantify_on_screen():
            return
        waiting = False
        for slot_index in self._loaded_slot_indices():
            canvas = self._image_panels[slot_index].canvas
            if canvas.is_loading() or canvas.raw_pixels_for_estimation() is None:
                continue
            state = self._quant_state(slot_index)
            self._quant_show_slot(slot_index)
            waiting = waiting or not (state["detected"] or state["detections"])
        self._sync_quant_controls()
        if waiting:
            self._status_bar.showMessage(tr(
                "Select a blot and click Detect Band to box and measure its bands.",
                self._language,
            ))

    def _quant_show_slot(self, slot_index: int) -> None:
        """Draw one image's boxes and keep the mirrors of the active image current."""
        state = self._quant_state(slot_index)
        canvas = self._image_panels[slot_index].canvas
        canvas.clear_region()
        if state["detections"]:
            canvas.set_auto_detect_overlays(
                self._clone_auto_detections(state["detections"]), quiet_lanes=True
            )
            canvas.set_quant_auto_review(True)
        else:
            canvas.set_quant_auto_review(False)
            canvas.clear_auto_overlays()
        if slot_index == self._active_slot_index:
            self._auto_detections = self._clone_auto_detections(state["detections"])
            self._sync_quant_controls()

    def _sync_quant_controls(self) -> None:
        """Show the active image's lane count and adjacent-band choice."""
        index = self._active_slot_index
        if index is None or not self._slot_states[index].get("path"):
            self.param_panel.set_adjacent_band_option(False)
            return
        state = self._quant_state(index)
        if state["lane_count"]:
            self.param_panel.set_lane_count_quietly(int(state["lane_count"]))
        if self.param_panel.adjacent_band_option_available() != bool(state["adjacent"]):
            self.param_panel.set_adjacent_band_option(bool(state["adjacent"]))

    def _run_quant_auto_lane_detect(self) -> None:
        """"Detect Band": find and box the bands of the selected image.

        The first time the lane count is estimated, unless the user has set
        Lanes for this image; after that the count shown is used.
        """
        if self._layout_workspace_active():
            return
        index = self._quant_require_active_slot()
        if index is None:
            return
        state = self._quant_state(index)
        self._quant_remember(index)
        self._image_panels[index].canvas.say_notice("")
        known = state["detected"] or state["lanes_chosen"] or bool(state["detections"])
        self._quant_detect_slot(
            index, lane_count=self.param_panel.get_lane_count() if known else None
        )
        self._quant_say_two_bands()
        self._quant_drop_empty_step(index)

    def _quant_require_active_slot(self) -> int | None:
        loaded = self._loaded_slot_indices()
        if not loaded:
            self._status_bar.showMessage(tr("Import an image first.", self._language), 4000)
            return None
        if self._active_slot_index is None:
            if len(loaded) > 1:
                self._status_bar.showMessage(
                    tr("Click an image to select it first.", self._language), 4000
                )
                return None
            self._set_active_slot(loaded[0])
        return self._active_slot_index

    def _set_background_method(self, method: str, *, measure: bool = True) -> None:
        """Choose how the background of every box is found; measure all boxes again."""
        from core.measure import BACKGROUND_METHODS, METHOD_PROFILE

        if method not in BACKGROUND_METHODS:
            method = METHOD_PROFILE
        changed = method != self._quant_session.background_method
        self._quant_session.background_method = method
        for chosen, action in getattr(self, "_background_method_actions", {}).items():
            action.setChecked(chosen == method)
        self.param_panel.set_background_method(method)
        if changed and measure:
            for slot_index in self._loaded_slot_indices():
                self._quant_measure_slot(slot_index, refresh=False)
            self._refresh_quant_results()

    def _show_background_strips(self, visible: bool) -> None:
        """Show or hide the background strips on every image (display only)."""
        for panel in self._image_panels:
            panel.canvas.set_background_strips_visible(visible)

    def _clear_quant_boxes(self) -> None:
        """"Clear boxes": remove every box of the active image."""
        index = self._quant_require_active_slot()
        if index is None:
            return
        state = self._quant_state(index)
        had_boxes = bool(state["detections"])
        if had_boxes:
            self._quant_remember(index)
        state["detections"] = []
        state["regions"] = []
        state["whole_image"] = False
        state["adjacent"] = False
        self._image_panels[index].canvas.say_notice("")
        self._quant_show_slot(index)
        self._quant_measure_slot(index)
        if had_boxes:
            self._status_bar.showMessage(tr(
                "Boxes cleared. Undo ({key}) brings them back; or drag a box round a row of "
                "bands to measure it.",
                self._language, key=self._quant_undo_key(),
            ))
        else:
            self._status_bar.showMessage(tr(
                "Boxes cleared. Drag a box round a row of bands to measure it.", self._language,
            ))

    def _on_quant_lane_count_changed(self) -> None:
        """Another lane count for the active image: place the boxes again."""
        index = self._active_slot_index
        if index is None:
            # With one image open there is no doubt which one is meant.
            loaded = self._loaded_slot_indices()
            index = loaded[0] if len(loaded) == 1 else None
        if index is None or not self._slot_states[index].get("path"):
            self._quant_lanes_typed_unplaced = True
            return
        state = self._quant_state(index)
        lane_count = self.param_panel.get_lane_count()
        self._quant_lanes_typed_unplaced = False
        if not state["detected"] and not state["detections"]:
            # Nothing was asked for yet: remember the count for Detect Band.
            state["lane_count"] = lane_count
            state["lanes_chosen"] = True
            state["lanes_typed"] = True
            return
        self._quant_remember(index)
        # From here on the regions dragged on this image take the count typed,
        # and are not counted from the picture.
        state["lanes_typed"] = True
        if state["whole_image"] or not state["regions"]:
            self._quant_detect_slot(index, lane_count=lane_count)
            self._quant_drop_empty_step(index)
            return
        state["lane_count"] = lane_count
        state["lanes_from"] = "set"
        regions = [QRectF(region) for region in state["regions"]]
        state["detections"] = []
        state["regions"] = []
        for region in regions:
            self._quant_detect_region(index, region, announce=False)
        self._quant_show_slot(index)
        self._quant_measure_slot(index)

    def _on_quant_region_drawn(self, slot_index: int, roi: QRectF) -> None:
        """The user dragged a box round some bands: detect the lanes inside it.

        The lanes are counted from the picture, unless the user has typed a
        lane count for this image: a typed count is used as it is.
        """
        if not self._slot_states[slot_index].get("path"):
            return
        self._quant_remember(slot_index)
        state = self._quant_state(slot_index)
        if self._quant_lanes_typed_unplaced:
            state["lanes_typed"] = True
            self._quant_lanes_typed_unplaced = False
        counted = None if state["lanes_typed"] else self._lanes_counted_in(slot_index, roi)
        if counted:
            state["lane_count"] = int(counted["count"])
            state["lanes_from"] = "estimated"
        else:
            state["lane_count"] = self.param_panel.get_lane_count()
            state["lanes_from"] = "set"
        self._quant_detect_region(slot_index, roi, announce=True, counted=counted)
        self._quant_show_slot(slot_index)
        self._quant_measure_slot(slot_index)
        self._quant_say_two_bands()

    def _lanes_counted_in(self, slot_index: int, roi: QRectF) -> dict | None:
        """The lanes of a dragged region, counted from the picture; None when none could be."""
        from core.lane_count import lanes_in_region

        pixels = self._quant_pixels(slot_index)
        if pixels is None:
            return None
        try:
            counted = lanes_in_region(
                pixels,
                (roi.x(), roi.y(), roi.width(), roi.height()),
                light_on_dark=self._quant_image_polarity(slot_index, pixels),
            )
        except Exception:  # counting must never take the window down
            log.exception("Counting the lanes inside the drawn box failed")
            return None
        return counted if counted["count"] else None

    def _quant_say_two_bands(self) -> None:
        """Say that boxes were ended between two bands, or still hold two.

        In the status line, and on the image, where the eye is after Detect Band.
        """
        index = self._active_slot_index
        added: list[str] = []
        if index is not None and self._quant_state(index).get("cut_rows"):
            cut = tr(
                "Two bands lay in the boxes: the boxes were ended between them and hold one "
                "band each. Drag the top or bottom of a box to change that.",
                self._language,
            )
            self._quant_state(index)["cut_rows"] = 0
            now = self._status_bar.currentMessage()
            self._status_bar.showMessage((now + " " + cut).strip())
            added.append(cut)
        if any(code == "joined_bands" for code, _details in self._quant_session.warnings()):
            said = tr(
                "A box holds two bands, measured together: see the notices under Band rows.",
                self._language,
            )
            now = self._status_bar.currentMessage()
            if said not in now:
                self._status_bar.showMessage((now + " " + said).strip())
            added.append(said)
        if index is None or not added:
            return
        canvas = self._image_panels[index].canvas
        shown = canvas.notice().text()
        new = [text for text in added if text not in shown]
        if new:
            canvas.say_notice(" ".join([shown, *new]).strip())

    def _quant_image_polarity(self, slot_index: int, pixels: np.ndarray) -> bool:
        """Whether the bands of this image are brighter than its membrane.

        Told from the whole image, once: the box drawn round one faint row is
        too small to tell it, and every box of an image is measured the same way.
        """
        from core.blot_auto_detect import image_light_on_dark

        cached = self._quant_polarity_cache.get(slot_index)
        if cached is None or cached[0] is not pixels:
            cached = (pixels, image_light_on_dark(pixels))
            self._quant_polarity_cache[slot_index] = cached
        return cached[1]

    def _boxes_in_region(
        self, slot_index: int, pixels, roi: QRectF, lane_count: int, include_adjacent: bool,
        kept: list[dict], prefer_row: float,
    ) -> dict:
        """Detect Band inside one region: what was found, and its boxes fitted to their bands."""
        from core.lane_auto_detect import detect_lanes_in_roi

        state = self._quant_state(slot_index)
        result: dict = {"lanes": [], "rows": [], "adjacent_rows": []}
        try:
            result = detect_lanes_in_roi(
                pixels,
                (roi.x(), roi.y(), roi.width(), roi.height()),
                lane_count,
                light_on_dark=self._quant_image_polarity(slot_index, pixels),
                include_adjacent=include_adjacent,
                # Drawn by hand round one row: a faint row is boxed too, each
                # band is held from end to end and sits in the middle of its box.
                drawn_by_hand=True,
            )
        except Exception:  # detection must never take the window down
            log.exception("Band detection inside the drawn box failed")
        lanes = result.get("lanes") or []
        found = sum(len(lane["bands"]) for lane in lanes)
        light_on_dark = bool(state["light_on_dark"])
        if not found:
            # Nothing recognised: still give boxes to work with, by splitting
            # the drawn box evenly into the requested lanes.
            lanes = self._equal_split_lanes(roi, lane_count)
        else:
            light_on_dark = bool(result.get("light_on_dark", light_on_dark))
        frames = self._lane_frames(lanes, row_base=0)
        cut_rows = 0
        if found and not include_adjacent:
            # One band per box: the band nearest the middle of what was dragged
            # is kept.  Not in a band row beside a stronger band: there every
            # box is ended at the foot of its own band, lane by lane
            # (``_hold_the_bands``), and not all lanes at one row.
            cut_rows = self._one_band_per_box(
                frames, pixels, light_on_dark, prefer_row=prefer_row,
                leave_rows=self._rows_beside_a_stronger_band(slot_index, frames, light_on_dark),
            )
        if found:
            # A box holds its band, and is seated on it.
            self._hold_the_bands(
                slot_index, frames, pixels, light_on_dark,
                kept=kept, limits=(float(roi.top()), float(roi.bottom())),
                low_to_low=not include_adjacent,
            )
        return {
            "result": result, "lanes": lanes, "found": found, "frames": frames,
            "cut_rows": cut_rows, "light_on_dark": light_on_dark, "region": QRectF(roi),
        }

    # A box that the whole row gives and a box that was placed are on the same
    # band only where the narrower is at least this share of the wider.
    SAME_LANE_WIDTH = 0.6
    # How often the boxes of a dragged region are placed again in the region
    # that their own row gives (``_settled_on_the_row``).
    SETTLE_PASSES = 4
    # Columns that the region of a band row has to spare at each side.
    ROW_SIDE_ROOM = 4.0
    # Columns that it has to spare beyond the end of the band of an outermost
    # lane, where that band is wider than a lane.
    BAND_END_ROOM = 2.0

    @staticmethod
    def _region_round_the_row(
        frames: list[dict], image_size, dragged: QRectF, *,
        pixels=None, noise: float = 0.0, light_on_dark: bool = True,
    ) -> QRectF | None:
        """The region that the boxes of one band row would be dragged with, or None.

        Rows: from the top of the highest box to the bottom of the lowest one
        (the boxes as they were before any was ended between two bands), with
        a good third of the box height to spare above and below.  In a band
        row of four lanes or more the highest top and the lowest bottom do
        not count, so that one box a row taller or lower than the rest does
        not give another region.

        Columns: a lane and ``ROW_SIDE_ROOM`` columns beyond the inner side
        of the first and of the last box.  A lane is the usual distance from
        the middle of a box to the middle of the next, among the boxes
        between those two.  Neither the outer sides of the first and the last
        box nor the width of the boxes count: Detect Band sets both by the
        region it is given, and a region that went by them would not come to
        rest.  Two boxes have no lane between them to go by: the region then
        has that room beyond the boxes, and no more than that beyond
        ``dragged``, what the user dragged.

        With ``pixels`` (the image as shown, ``noise`` its pixel noise) the
        region reaches further at a side where the band of the outermost
        lane is wider than a lane, to ``BAND_END_ROOM`` columns beyond its
        end (``box_fit.to_the_end_of_the_band``): no band of the row is cut
        off by its region.  And it ends sooner at a side where a band of the
        next lane begins (``box_fit.before_the_next_band``): a row dragged
        for some of its lanes keeps to those lanes.

        None when the boxes are not those of one band row.
        """
        bands = [band for frame in frames for band in frame["bands"]]
        rows = {band.get("row_index") for band in bands}
        if not bands or len(rows) != 1 or None in rows:
            return None
        lefts, rights, tops, bottoms, middles = [], [], [], [], []
        for band in bands:
            rect = band["band_rect"]
            lefts.append(rect.left())
            rights.append(rect.right())
            tops.append(min(rect.top(), float(band.get("group_top", rect.top()))))
            bottoms.append(max(rect.bottom(), float(band.get("group_bottom", rect.bottom()))))
            middles.append(rect.center().x())
        margin = max(3.0, float(round(0.35 * float(np.median(np.subtract(bottoms, tops))))))
        if len(bands) >= 4:
            tops, bottoms = sorted(tops)[1:], sorted(bottoms)[:-1]
        top = max(0.0, float(np.floor(min(tops) + 0.5)) - margin)
        bottom = min(float(image_size.height()), float(np.floor(max(bottoms) + 0.5)) + margin)
        room = QuantifyMixin.ROW_SIDE_ROOM
        order = sorted(range(len(bands)), key=lambda index: lefts[index])
        # The outermost lanes, each from its inner side to its outer side.
        if len(order) >= 3:
            between = [middles[index] for index in order[1:-1]]
            lane = (
                float(np.median(np.diff(between))) if len(between) >= 2
                else lefts[order[-1]] - rights[order[0]]
            )
            first_lane = (rights[order[0]], rights[order[0]] - lane)
            last_lane = (lefts[order[-1]], lefts[order[-1]] + lane)
        else:
            first_lane = (rights[order[0]], max(float(dragged.left()), min(lefts)))
            last_lane = (lefts[order[-1]], min(float(dragged.right()), max(rights)))
        left = max(0.0, float(np.floor(first_lane[1] - room)))
        right = min(float(image_size.width()), float(np.ceil(last_lane[1] + room)))
        if pixels is not None:
            from core.box_fit import before_the_next_band, to_the_end_of_the_band

            read = dict(noise=noise, light_on_dark=light_on_dark)
            spare = QuantifyMixin.BAND_END_ROOM
            left = to_the_end_of_the_band(
                pixels, (top, bottom), first_lane, left, room=spare, **read)
            right = to_the_end_of_the_band(
                pixels, (top, bottom), last_lane, right, room=spare, **read)
            left = before_the_next_band(pixels, (top, bottom), first_lane, left, **read)
            right = before_the_next_band(pixels, (top, bottom), last_lane, right, **read)
        if right - left < 6 or bottom - top < 6:
            return None
        return QRectF(left, top, right - left, bottom - top)

    def _settled_on_the_row(
        self, slot_index: int, pixels, placed: dict, lane_count: int, include_adjacent: bool,
        kept: list[dict],
    ) -> dict:
        """The boxes of a dragged region, placed again until they no longer depend on the drag.

        Detect Band reads the dragged region itself (how bright its membrane
        is, where its lines rise and fall), so the same row dragged a pixel
        taller can be boxed differently.  Where the region holds one band row,
        the boxes are therefore placed again in the region that this row
        itself gives (``_region_round_the_row``), and again, until that
        region stays the same: what is kept is then a result that the row
        gives back, whichever way it was first dragged.

        Where the regions do not come to rest, the boxes that are kept are
        the last ones that the region round them gave back on the same bands.
        Boxes whose own region gives other bands, no bands, or boxes cut off
        at an edge, are not kept: Detect Band placed them by the region it
        was given and not by the bands, as it does in a row too grainy to
        tell where its bands end, and the boxes before them stay.  Where the
        region round the boxes reaches a second row of bands, it is no longer
        the region of one row: the boxes stay as they are.

        Not boxes that are cut off at an edge (``_cut_off_at_an_edge``): they
        hold no band of their own, the region round them is not that of a
        band row, and placed again in it they would follow what they lean on.
        """
        canvas = self._image_panels[slot_index].canvas
        size = canvas.image_scene_size()
        if size is None or not placed["found"]:
            return placed
        if self._cut_off_at_an_edge(slot_index, placed, kept):
            return placed
        lanes_found = len(placed["frames"])
        dragged = QRectF(placed["region"])
        # The regions the boxes were placed in, and the boxes each gave.
        passed: list[tuple[QRectF, dict]] = [(QRectF(placed["region"]), placed)]
        for _pass in range(self.SETTLE_PASSES + 1):
            region = self._region_round_the_row(
                placed["frames"], size, dragged, pixels=pixels,
                noise=self._quant_pixel_noise(slot_index),
                light_on_dark=bool(placed["light_on_dark"]),
            )
            if region is None:
                break
            earlier = [index for index, (other, _boxes) in enumerate(passed) if other == region]
            if earlier:
                # The same region again.  The last one: its boxes give it
                # back, and they are kept.  An earlier one: the regions go
                # round in a ring, and the boxes of its topmost (then
                # leftmost, then smallest) region are kept, whichever region
                # of the ring was reached first.
                ring = passed[earlier[0]:]
                return min(ring, key=lambda one: (
                    one[0].top(), one[0].left(), one[0].height(), one[0].width(),
                ))[1]
            if _pass == self.SETTLE_PASSES:
                break       # still wandering, on the same bands
            if any(
                region.contains(band["band_rect"].center())
                for frame in kept for band in frame["bands"]
            ):
                break       # it would reach into a band row that stays
            # The band that was taken stays the one that is taken.
            middles = [
                band["band_rect"].center().y()
                for frame in placed["frames"] for band in frame["bands"]
            ]
            again = self._boxes_in_region(
                slot_index, pixels, region, lane_count, include_adjacent, kept,
                float(np.median(middles)),
            )
            if not include_adjacent:
                # The region round a band under a strong one begins on the
                # tail of that band, as the dragged one may.
                again = self._off_the_tail(slot_index, pixels, again, lane_count, kept)
            rows = {
                band.get("row_index") for frame in again["frames"] for band in frame["bands"]
            }
            if again["found"] and len(rows) > 1:
                # The region round these boxes reaches a second row of bands:
                # it is no longer the region of one row, and says nothing
                # against the boxes, which stay.
                break
            if (
                not again["found"] or len(again["frames"]) != lanes_found
                or not self._same_band_row(placed["frames"], again["frames"])
                or self._cut_off_at_an_edge(slot_index, again, kept)
            ):
                # The region round these boxes does not give them back: the
                # boxes before them are the last that their region did.
                return passed[-2][1] if len(passed) >= 2 else placed
            if not self._same_band_row(passed[0][1]["frames"], again["frames"]):
                break       # other bands than those that were dragged round
            passed.append((region, again))
            placed = again
        return placed

    @staticmethod
    def _on_the_bands_of_the_run(frames: list[dict], middles: list[float]) -> bool:
        """Whether the boxes placed on a run of lanes are on the bands of their own lanes.

        The band row is read first (``lane_count.runs_of_the_row``: where its
        bands are, and so how many lanes a run has), and the run is then boxed
        with that lane count in a region of its own.  Detect Band places as
        many boxes as it is told, evenly apart, and in a region that also
        holds something that is no band of the row (a dark patch at the edge
        of the membrane that was read as two more lanes, the haze above the
        bands) the boxes can come to lie a lane off: one band without a box,
        the boxes after it each on the band of the lane before, another band
        with two.  Such boxes were not placed on the run that was read.

        ``middles`` holds the middle column of the band of each lane of the
        run.  The boxes, left to right, are the lanes, left to right: no box
        may hold the middle of the band of another lane.  A box that only
        misses the middle of its own band (a faint band that is wider than
        its lane, or lies to one side of it) is not a lane off and passes.
        """
        rects = sorted(
            (frame["bands"][0]["band_rect"] for frame in frames), key=lambda rect: rect.left(),
        )
        middles = sorted(middles)
        if len(rects) != len(middles):
            return False
        return not any(
            rect.left() <= middle < rect.right()
            for lane, rect in enumerate(rects)
            for other, middle in enumerate(middles) if other != lane
        )

    def _read_with_its_row(
        self, slot_index: int, pixels, placed: dict, kept: list[dict], roi: QRectF,
    ) -> dict:
        """The boxes of a dragged region, as the whole band row they lie on gives them.

        Detect Band splits the region it is given evenly into its lanes
        before it fits the boxes, so the same band dragged with two of its
        neighbours and with eight could get a box that begins a column or two
        further on, and a baseline that ends a row further on.  The band row
        that the boxes just placed lie on is therefore read as a whole
        (``lane_count.runs_of_the_row``): each of its runs of lanes that the
        region holds a band of is boxed as if it had been dragged
        (``_boxes_in_region``, ``_off_the_tail``, ``_settled_on_the_row``),
        in the region that the row itself gives (its columns, and the rows
        from the low above its bands to the low below them) and with the
        lane count that it gives.
        What comes of it does not go by where the dragged region begins and
        ends, nor by how many lanes of the row it holds.

        The boxes that this places on bands inside the dragged region (a box
        in each of the columns from ``roi`` and the boxes that were placed)
        take the place of the boxes that were placed: lane for lane where
        there are as many, and on the rows of those that were placed;
        otherwise each takes the place of the one box that is on its band
        (each holds the middle column of the other, the narrower is at least
        ``SAME_LANE_WIDTH`` of the wider, and they share half their rows),
        and a box that was placed on a lane in which the row shows no band
        stays as it is.  As many boxes as were placed are kept, in the same
        lanes: the lane count, typed or counted, stays what it was.

        All boxes stay as they were placed where the dragged region does not
        hold the middle of the band row (it was dragged through the bands or
        beside them: what it holds is the say of the user), where the row
        cannot be read,
        where a run of it does not give one box for each of its lanes,
        gives a box that lies on the band of another lane
        (``_on_the_bands_of_the_run``), or gives boxes cut off at an edge, where a box of the row inside the
        region is on the band of no box that was placed, or of two, and
        where a box of the row would reach more than a column further into
        the box beside it than the placed boxes did (the row then shows one
        band where two lanes were boxed).
        """
        from core.lane_count import runs_of_the_row

        canvas = self._image_panels[slot_index].canvas
        size = canvas.image_scene_size()
        frames = sorted(
            placed["frames"],
            key=lambda frame: frame["bands"][0]["band_rect"].left() if frame["bands"] else 0.0,
        )
        if size is None or not placed["found"] or any(len(f["bands"]) != 1 for f in frames):
            return placed
        how = dict(
            pixels=pixels, noise=self._quant_pixel_noise(slot_index),
            light_on_dark=bool(placed["light_on_dark"]),
        )
        region = self._region_round_the_row(frames, size, QRectF(placed["region"]), **how)
        if region is None:
            return placed
        rects = [frame["bands"][0]["band_rect"] for frame in frames]
        columns = (min(roi.left(), rects[0].left()), max(roi.right(), rects[-1].right()))
        try:
            row = runs_of_the_row(
                pixels, (region.top(), region.bottom()), columns,
                lane=float(np.median([rect.width() for rect in rects])),
                at=float(np.median([rect.center().y() for rect in rects])),
                light_on_dark=self._quant_image_polarity(slot_index, pixels),
            )
        except Exception:  # placing boxes must never take the window down
            log.exception("Reading the whole band row failed")
            return placed
        if row is None:
            return placed
        # The row at which the boxes are placed: the middle of the band row.
        middle = 0.5 * (row["row"][0] + row["row"][1] + 1)
        if not roi.top() <= middle <= roi.bottom():
            return placed       # the region was dragged through the bands, or beside them
        given: list[dict] = []
        cut_rows, light_on_dark = 0, placed["light_on_dark"]
        for run in row["runs"]:
            whole = QRectF(
                run["left"], run["top"], run["right"] - run["left"], run["bottom"] - run["top"],
            )
            others = [
                frame for frame in kept
                if not any(whole.contains(band["band_rect"].center()) for band in frame["bands"])
            ]
            count = int(run["count"])
            again = self._boxes_in_region(slot_index, pixels, whole, count, False, others, middle)
            again = self._off_the_tail(slot_index, pixels, again, count, others)
            again = self._settled_on_the_row(slot_index, pixels, again, count, False, others)
            if not again["found"] or len(again["frames"]) != count:
                return placed
            if any(len(frame["bands"]) != 1 for frame in again["frames"]):
                return placed
            if self._cut_off_at_an_edge(slot_index, again, others):
                return placed
            if not self._on_the_bands_of_the_run(again["frames"], run["middles"]):
                return placed
            given += [
                frame for frame in again["frames"]
                if columns[0] <= frame["bands"][0]["band_rect"].center().x() <= columns[1]
            ]
            cut_rows += int(again["cut_rows"])
            light_on_dark = again["light_on_dark"]

        given.sort(key=lambda frame: frame["bands"][0]["band_rect"].left())

        def same_band(mine: QRectF, theirs: QRectF) -> bool:
            rows = min(mine.bottom(), theirs.bottom()) - max(mine.top(), theirs.top())
            return (
                mine.left() <= theirs.center().x() <= mine.right()
                and theirs.left() <= mine.center().x() <= theirs.right()
                and self.SAME_LANE_WIDTH * theirs.width() <= mine.width()
                <= theirs.width() / self.SAME_LANE_WIDTH
                and rows >= 0.5 * min(mine.height(), theirs.height())
            )
        # Every box that the row gives inside the region takes the place of
        # the one box that was placed on its band.
        taken: dict[int, dict] = {}
        if len(given) == len(frames):
            # As many as were placed: lane for lane, where they are on the
            # rows of the boxes that were placed.
            shared = [
                min(rect.bottom(), frame["bands"][0]["band_rect"].bottom())
                - max(rect.top(), frame["bands"][0]["band_rect"].top())
                >= 0.5 * min(rect.height(), frame["bands"][0]["band_rect"].height())
                for rect, frame in zip(rects, given)
            ]
            if 4 * sum(shared) < 3 * len(shared):
                return placed
            taken = dict(enumerate(given))
        else:
            for frame in given:
                on = [
                    position for position, rect in enumerate(rects)
                    if same_band(rect, frame["bands"][0]["band_rect"])
                ]
                if len(on) != 1 or on[0] in taken:
                    return placed
                taken[on[0]] = frame
        if not taken:
            return placed
        # No box that the row gives may reach into the box beside it further
        # than the two boxes that were placed there did: the row then shows
        # one band where two lanes were boxed, and the placed boxes stay.
        for position in range(len(frames) - 1):
            if position not in taken and position + 1 not in taken:
                continue
            left = taken.get(position, frames[position])["bands"][0]["band_rect"]
            right = taken.get(position + 1, frames[position + 1])["bands"][0]["band_rect"]
            if left.right() - right.left() > max(0.0, rects[position].right() - rects[position + 1].left()) + 1.0:
                return placed
        chosen = []
        for position, frame in enumerate(frames):
            new = taken.get(position)
            if new is None:
                chosen.append(frame)
                continue
            # The band row is numbered as the boxes that were placed.
            for band, old in zip(new["bands"], frame["bands"]):
                band["row_index"] = old["row_index"]
            new["row_index"] = frame.get("row_index")
            new["lane_index"] = frame["lane_index"]
            chosen.append(new)
        return dict(
            placed, frames=chosen, cut_rows=max(int(placed["cut_rows"]), cut_rows),
            light_on_dark=light_on_dark,
        )

    def _off_the_tail(
        self, slot_index: int, pixels, placed: dict, lane_count: int, kept: list[dict],
    ) -> dict:
        """The boxes of a dragged region, on the bands inside it and not on a tail it begins on.

        A region dragged round a faint band under a strong one may begin on
        the tail of the strong band, above the low between the two.  Detect
        Band then takes the tail for a band of the region: for its main band,
        with the faint band as an adjacent one, where the tail is the higher
        of the two, or for a row of bands of its own above the faint row.
        Either way boxes come to lie on the tail, cut off at the edge of the
        region.  Such boxes hold no band: the band that was dragged round is
        the other one.  The region is then read again from the low between
        the two on (``box_fit.where_the_tail_ends``), and the boxes it then
        gives are taken where they hold their bands.  The same for a region
        that ends on the rise of a band below it.
        """
        from core.box_fit import where_the_tail_ends

        if not placed["found"]:
            return placed
        adjacent = placed["result"].get("adjacent_rows") or []
        bands = [
            band for frame in placed["frames"] for band in frame["bands"]
            if band.get("row_index") is not None
        ]
        rows = sorted({int(band["row_index"]) for band in bands})
        if len(rows) == 1 and len(adjacent) == 1:
            # The adjacent band lies below the main one: the boxes are cut
            # off at their first rows.
            tails = [(rows[0], 0 if adjacent[0].get("side") == "below" else 1)]
        elif len(rows) >= 2:
            # The topmost row of boxes may lie on a tail that the region
            # begins on, the lowest on the rise of a band that it ends on
            # (whether or not a faint band is seen next to one of the rows).
            middle = {
                row: float(np.median([
                    band["band_rect"].center().y() for band in bands
                    if int(band["row_index"]) == row
                ]))
                for row in rows
            }
            tails = [(min(rows, key=middle.get), 0), (max(rows, key=middle.get), 1)]
        else:
            return placed
        for row, side in tails:
            try:
                given = self._measured_as_placed(slot_index, placed, kept)
                if given is None:
                    return placed
                raw, rects, rows_of, asked, how = given
                if ("new", row) not in asked:
                    continue
                low = where_the_tail_ends(
                    raw, rects, rows_of, side=side, of_rows={("new", row)}, **how)
            except Exception:  # placing boxes must never take the window down
                log.exception("Telling whether the boxes lie on a tail failed")
                return placed
            if low is None:
                continue
            region = QRectF(placed["region"])
            if side == 0:
                region.setTop(max(region.top(), float(low)))
            else:
                region.setBottom(min(region.bottom(), float(low) + 1.0))
            if region.height() < 6 or region == placed["region"]:
                continue
            again = self._boxes_in_region(
                slot_index, pixels, region, lane_count, False, kept, region.center().y(),
            )
            left = {
                band.get("row_index") for frame in again["frames"] for band in frame["bands"]
            }
            if (
                again["found"] and len(left) == max(1, len(rows) - 1)
                and len(again["frames"]) == len(placed["frames"])
                and not self._cut_off_at_an_edge(slot_index, again, kept)
            ):
                return again
        return placed

    def _measured_as_placed(self, slot_index: int, placed: dict, kept: list[dict]):
        """What ``core.box_fit`` needs to measure the boxes just placed, or None.

        ``(raw image, boxes, band rows, the band rows just placed, how to
        measure)``, with the boxes of ``kept`` along as in ``_hold_the_bands``.
        """
        raw = self._image_panels[slot_index].canvas.raw_pixels_for_estimation()
        new = [
            band for frame in placed["frames"] for band in frame["bands"]
            if band.get("row_index") is not None
        ]
        if raw is None or not new:
            return None
        old = [band for frame in kept for band in frame["bands"]]
        rects = [_snapped(band["band_rect"]) for band in new + old]
        rows_of = [("new", int(band["row_index"])) for band in new] + [
            ("kept", band.get("row_index")) for band in old
        ]
        # A row whose boxes were ended at one row for all its lanes is not asked about.
        asked = {row for band, row in zip(new, rows_of) if "group_top" not in band}
        how = dict(
            noise=self._quant_pixel_noise(slot_index),
            light_on_dark=bool(placed["light_on_dark"]),
            to_canvas=self._quant_to_canvas(slot_index),
        )
        return raw, rects, rows_of, asked, how

    def _cut_off_at_an_edge(self, slot_index: int, placed: dict, kept: list[dict]) -> bool:
        """Whether the boxes just placed are cut off at an edge (``box_fit.cut_off_at_an_edge``)."""
        from core.box_fit import cut_off_at_an_edge

        try:
            given = self._measured_as_placed(slot_index, placed, kept)
            if given is None:
                return False
            raw, rects, rows_of, asked, how = given
            return bool(asked) and cut_off_at_an_edge(raw, rects, rows_of, of_rows=asked, **how)
        except Exception:  # placing boxes must never take the window down
            log.exception("Telling whether the boxes are cut off at an edge failed")
            return False

    @staticmethod
    def _same_band_row(before: list[dict], after: list[dict]) -> bool:
        """Whether two sets of boxes, lane for lane, are on the same bands.

        They are when in three of four lanes each of the two boxes holds the
        middle column of the other, and they share at least half the rows
        of the lower one.
        """
        if len(before) != len(after) or not before:
            return False
        same = 0
        for one, other in zip(before, after):
            if len(one["bands"]) != 1 or len(other["bands"]) != 1:
                return False
            a, b = one["bands"][0]["band_rect"], other["bands"][0]["band_rect"]
            rows = min(a.bottom(), b.bottom()) - max(a.top(), b.top())
            if (
                a.left() <= b.center().x() <= a.right()
                and b.left() <= a.center().x() <= b.right()
                and rows >= 0.5 * min(a.height(), b.height())
            ):
                same += 1
        return same >= int(np.ceil(0.75 * len(before)))

    def _quant_detect_region(
        self, slot_index: int, roi: QRectF, *, announce: bool, counted: dict | None = None,
    ) -> None:
        """Box the bands of one region with the lane count of its image.

        ``counted`` is what ``_lanes_counted_in`` gave where the lanes were
        counted from the picture (it is told in the status bar).
        """
        state = self._quant_state(slot_index)
        pixels = self._quant_pixels(slot_index)
        if pixels is None:
            return
        lane_count = int(state["lane_count"] or self.param_panel.get_lane_count())
        include_adjacent = (
            slot_index == self._active_slot_index and self.param_panel.include_adjacent_band()
        )
        # A band row the new region reaches into is replaced as a whole, so no
        # half row is left behind; rows it does not touch stay as they are.
        touched = {
            band.get("row_index")
            for frame in state["detections"]
            for band in frame["bands"]
            if roi.contains(band["band_rect"].center())
        }
        kept: list[dict] = []
        for frame in state["detections"]:
            frame["bands"] = [
                band for band in frame["bands"]
                if band.get("row_index") not in touched
                and not roi.contains(band["band_rect"].center())
            ]
            if frame["bands"]:
                kept.append(frame)
        placed_boxes = self._boxes_in_region(
            slot_index, pixels, roi, lane_count, include_adjacent, kept, roi.center().y(),
        )
        if not include_adjacent:
            placed_boxes = self._off_the_tail(slot_index, pixels, placed_boxes, lane_count, kept)
        # What is said about the region (how many rows of bands it holds) is
        # what Detect Band found in the region as it was dragged; the boxes
        # are those that their row gives back.
        result = placed_boxes["result"]
        if not include_adjacent:
            placed_boxes = self._settled_on_the_row(
                slot_index, pixels, placed_boxes, lane_count, include_adjacent, kept,
            )
            # A faint band left out next to the main one is said of the boxes
            # that are kept: of the region that gave them, so that the same
            # row is told of the same way however it was dragged.
            result = dict(
                result, adjacent_rows=list(placed_boxes["result"].get("adjacent_rows") or []),
            )
            placed_boxes = self._read_with_its_row(
                slot_index, pixels, placed_boxes, kept, QRectF(roi),
            )
        lanes, found = placed_boxes["lanes"], placed_boxes["found"]
        if found:
            state["light_on_dark"] = placed_boxes["light_on_dark"]
        # The new region takes the place of the first one it covers, so that
        # placing the boxes again (another lane count) keeps the same order.
        regions: list[QRectF] = []
        placed = False
        for region in state["regions"]:
            if not roi.intersects(region):
                regions.append(region)
            elif not placed:
                regions.append(QRectF(roi))
                placed = True
        state["regions"] = regions if placed else regions + [QRectF(roi)]
        # Rows are numbered in the order they were boxed, not by where they sit
        # on the image: the rows that stay keep their numbers, a row boxed again
        # keeps its own, and a new row comes after the others.
        new_frames = placed_boxes["frames"]
        state["cut_rows"] = placed_boxes["cut_rows"]
        new_rows = sorted({
            int(band["row_index"]) for frame in new_frames for band in frame["bands"]
        })
        used = [
            int(band["row_index"]) for frame in kept for band in frame["bands"]
            if band.get("row_index") is not None
        ]
        free = sorted(int(row) for row in touched if row is not None)
        after = max(used + free, default=0)
        number_for: dict[int, int] = {}
        for position, row in enumerate(new_rows):
            number_for[row] = free[position] if position < len(free) else after + 1 + position
        for frame in new_frames:
            for band in frame["bands"]:
                band["row_index"] = number_for[int(band["row_index"])]
            if frame.get("row_index") is not None:
                frame["row_index"] = number_for[int(frame["row_index"])]
        state["detections"] = self._close_row_numbers(kept + new_frames)
        state["whole_image"] = False
        state["adjacent"] = bool(result.get("adjacent_rows"))
        if not announce:
            return
        canvas = self._image_panels[slot_index].canvas
        canvas.say_notice("")
        passed_over = int(result.get("rows_not_boxed") or 0) if found else 0
        # How the lanes were counted, said after what was found.
        if not counted:
            how_counted = ""
        elif counted.get("from") != "region" and counted["count"] != counted.get("own"):
            how_counted = " " + tr(
                "The lanes were counted on the clearer band row beside this one. "
                "Wrong count? Change Lanes.",
                self._language,
            )
        else:
            how_counted = " " + tr(
                "The lanes were counted from the picture. Wrong count? Change Lanes.",
                self._language,
            )
        if not found:
            self._status_bar.showMessage(tr(
                "No bands were recognised, so the box was split into {count} equal lanes. "
                "Drag the boxes onto the bands.",
                self._language, count=lane_count,
            ))
            # The equal boxes look like boxes placed on bands: said on the image too.
            canvas.say_notice(tr(
                "No band was recognised in this region, so it was cut into {count} equal boxes. "
                "These boxes are not fitted to bands: drag a region round one row of bands, "
                "or move the boxes by hand.",
                self._language, count=lane_count,
            ))
        elif passed_over:
            said = tr(
                "{count} rows of bands lie in this region. The row nearest its middle was "
                "boxed: drag a region round another row to box it too.",
                self._language, count=passed_over + 1,
            )
            self._status_bar.showMessage(tr(
                "{lanes} lane(s) × {rows} band row(s) found in the box and measured.",
                self._language, lanes=len(lanes), rows=max(1, len(result.get("rows") or [])),
            ) + " " + said + how_counted)
            canvas.say_notice(said)
        elif state["adjacent"] and result.get("include_adjacent"):
            self._status_bar.showMessage(tr(
                "A faint band next to the main band is INCLUDED in the boxes. "
                "Untick “Include adjacent band” to measure the main band only.",
                self._language,
            ))
        elif state["adjacent"]:
            said = tr(
                "A faint band sits right next to the main band: boxes cover the MAIN band only. "
                "Tick “Include adjacent band” to measure both together.",
                self._language,
            )
            self._status_bar.showMessage(said)
            canvas.say_notice(said)
        else:
            self._status_bar.showMessage(tr(
                "{lanes} lane(s) × {rows} band row(s) found in the box and measured.",
                self._language, lanes=len(lanes), rows=max(1, len(result.get("rows") or [])),
            ) + how_counted)

    @staticmethod
    def _equal_split_lanes(roi: QRectF, lane_count: int) -> list[dict]:
        """One box per lane: the drawn box divided evenly, at its full height."""
        count = max(1, int(lane_count))
        width = roi.width() / count
        return [
            {
                "lane_index": index + 1,
                "lane_rect": (roi.x() + index * width, roi.y(), width, roi.height()),
                "bands": [
                    {
                        "band_rect": (roi.x() + index * width, roi.y(), width, roi.height()),
                        "band_index": 1,
                        "row_index": 1,
                    }
                ],
            }
            for index in range(count)
        ]

    def _on_quant_boxes_edited(self, slot_index: int, detections: list[dict]) -> None:
        """Boxes were moved / resized / added / deleted on the image."""
        self._quant_remember(slot_index, gesture=True)
        state = self._quant_state(slot_index)
        state["detections"] = self._clone_auto_detections(detections)
        state["whole_image"] = False
        canvas = self._image_panels[slot_index].canvas
        canvas.refresh_auto_band_labels()
        if slot_index == self._active_slot_index:
            self._auto_detections = self._clone_auto_detections(detections)
        # Dragging fires many changes; measure once the box comes to rest.
        self._quant_dirty_slots.add(slot_index)
        self._quant_measure_timer.start()

    # ── Measurement ───────────────────────────────────────────────────────────

    def _quant_band_rois(self, slot_index: int) -> list[dict]:
        """Band boxes of one image in "#N" order, ready to measure."""
        from core.measure import background_profile, robustness_boxes

        canvas = self._image_panels[slot_index].canvas
        size = canvas.image_scene_size()
        if size is None:
            return []
        light_on_dark = bool(self._quant_state(slot_index)["light_on_dark"])
        rows = canvas.ordered_auto_band_rows()
        boxes = [_snapped(rect) for row in rows for rect, _lane in row]
        # A box whose top or bottom the user set is measured like any other:
        # the baseline is found as for the row, and the rows of the box are
        # summed.  (``limited`` in ``profile_background``, a baseline that
        # ends inside the box, is no longer asked for by the app.)
        limited = [False] * len(boxes)
        # A box ended between two bands, or shortened by hand, keeps the
        # baseline of the box as it was (top and bottom of that box).
        groups = [group for row in canvas.ordered_auto_band_groups() for group in row]
        if len(groups) != len(boxes):
            groups = [None] * len(boxes)

        def grouped(rect: tuple, group) -> dict:
            if group is None:
                return {}
            top = min(float(round(group[0])), rect[1])
            bottom = max(float(round(group[1])), rect[1] + rect[3])
            return {"group": (top, bottom)} if bottom - top > rect[3] else {}
        rois: list[dict] = []
        image_size = (size.width(), size.height())

        def strips(rect: tuple, others: list) -> list[dict]:
            # Already mapped to raw-image space for the measurement.
            return [
                {
                    "roi": canvas.map_canvas_roi_to_raw(QRectF(*entry["rect"])),
                    "offset": entry["offset"],
                    "near": entry["near"],
                }
                for entry in background_profile(rect, others, image_size)
            ]

        from core.measure import METHOD_PROFILE

        profiled = self._quant_session.background_method == METHOD_PROFILE
        to_canvas = self._quant_to_canvas(slot_index)

        def near_box(near: tuple, others: list, by_hand: bool, group=None) -> dict:
            """One of the boxes a little beside the drawn one, ready to measure."""
            if profiled:
                # Measured on the lane profile: nothing to map, the profile does it.
                return {"profile": {
                    "rect": near, "to_canvas": to_canvas, "limited": by_hand,
                    **grouped(near, group),
                }}
            return canvas.map_canvas_roi_to_raw({
                "x": near[0], "y": near[1], "width": near[2], "height": near[3],
                "background_profile": strips(near, others),
            })

        for row_number, row in enumerate(rows, start=1):
            for _rect, lane in row:
                position = len(rois)
                box = boxes[position]
                others = boxes[:position] + boxes[position + 1:]
                rois.append({
                    # The baseline under the band on the lane profile (the
                    # default way to find the background).
                    # With the strips, the lane profile is measured too, for the
                    # comparison column of the export only.
                    ("profile" if profiled else "compare_profile"): {
                        "rect": box, "to_canvas": to_canvas, "limited": limited[position],
                        **grouped(box, groups[position]),
                    },
                    "x": box[0], "y": box[1], "width": box[2], "height": box[3],
                    "lane": lane,
                    "band": row_number,
                    # Same "#N" as the label drawn above the box on the image.
                    "band_label": f"#{position + 1}",
                    # Local background: the thin strips right above / below the
                    # box and the ones beyond them (which tell a sloped membrane
                    # from signal beside the box), already mapped to raw-image
                    # space for the measurement.
                    "background_profile": strips(box, others),
                    # The same box a little moved, larger and smaller: how far
                    # its net volume depends on where exactly it was drawn.
                    "robustness": [
                        near_box(near, others, limited[position], groups[position])
                        for near in robustness_boxes(box, image_size)
                    ],
                    "light_on_dark": light_on_dark,
                })
        return rois

    def _quant_bands_seen(self, slot_index: int, band_rois: list[dict]) -> list[bool]:
        """For each box, whether a band stands out of the background inside it."""
        from core import band_clarity

        pixels = self._quant_pixels(slot_index)
        if pixels is None or not band_rois:
            return [True] * len(band_rois)
        try:
            # The noise of an image does not change with its boxes: work it out once.
            cached = self._quant_noise_cache.get(slot_index)
            if cached is None or cached[0] is not pixels:
                cached = (pixels, band_clarity.pixel_noise(pixels))
                self._quant_noise_cache[slot_index] = cached
            return band_clarity.boxes_seen(
                pixels,
                [(roi["x"], roi["y"], roi["width"], roi["height"]) for roi in band_rois],
                light_on_dark=bool(self._quant_state(slot_index)["light_on_dark"]),
                noise=cached[1],
            )
        except Exception:  # a check must never stop the measurement
            log.exception("Checking the boxes for bands failed")
            return [True] * len(band_rois)

    def _quant_seen_on_the_curve(
        self, slot_index: int, raw: np.ndarray, band_rois: list[dict],
        results: list[dict], seen: list[bool],
    ) -> list[bool]:
        """``seen`` with the boxes beside a stronger band judged on their lane curve.

        Beside a stronger band the strips above and below a box lie on that
        band, so ``_quant_bands_seen`` finds no band in a box whose lane curve
        shows one (``band_clarity.seen_on_the_lane_curve``).  A box that
        measures no more than an empty one stays without a band.
        """
        from core import band_clarity
        from core.blank import TIER_NOT_ABOVE
        from core.measure import METHOD_PROFILE

        if (
            all(seen) or len(results) != len(band_rois)
            or self._quant_session.background_method != METHOD_PROFILE
        ):
            return seen
        try:
            return band_clarity.seen_on_the_lane_curve(
                raw, band_rois, seen,
                noise=self._quant_pixel_noise(slot_index),
                never=[m.get("Blank tier") == TIER_NOT_ABOVE for m in results],
            )
        except Exception:  # a check must never stop the measurement
            log.exception("Checking the lane curves for bands failed")
            return seen

    def _quant_pixel_noise(self, slot_index: int) -> float:
        """The pixel noise of one image as shown (worked out once per image)."""
        from core import band_clarity

        pixels = self._quant_pixels(slot_index)
        if pixels is None:
            return 0.0
        cached = self._quant_noise_cache.get(slot_index)
        if cached is None or cached[0] is not pixels:
            cached = (pixels, band_clarity.pixel_noise(pixels))
            self._quant_noise_cache[slot_index] = cached
        return float(cached[1])

    def _quant_box_notes(
        self, slot_index: int, band_rois: list[dict],
    ) -> tuple[list[bool], list[dict], list[list[int]]]:
        """What the notices say about the boxes of one image, beyond their numbers.

        For each box whether a second band of similar strength lies in or
        beside it, and the places beside the rows where a band is seen but
        nothing is boxed; and for each box the image rows on which two close
        bands inside it part, found on the surface of the lanes of its row
        (``core.band_surface``).  None of these changes a measurement.
        """
        from core import band_clarity, band_surface, box_notes

        unboxed: list[dict] = []
        pixels = self._quant_pixels(slot_index)
        nothing: list[list[int]] = [[] for _roi in band_rois]
        if pixels is None or not band_rois:
            return [False] * len(band_rois), unboxed, nothing
        state = self._quant_state(slot_index)
        try:
            cached = self._quant_noise_cache.get(slot_index)
            noise = cached[1] if cached is not None and cached[0] is pixels else None
            by_row: dict[int, list[tuple]] = {}
            for roi in band_rois:
                by_row.setdefault(int(roi["band"]), []).append(
                    (roi["x"], roi["y"], roi["width"], roi["height"])
                )
            numbers = sorted(by_row)
            rows = [by_row[number] for number in numbers]
            light_on_dark = bool(state["light_on_dark"])
            flags = box_notes.second_bands(pixels, rows, light_on_dark=light_on_dark, noise=noise)
            flag_of = {
                (number, position): flag
                for number, row_flags in zip(numbers, flags)
                for position, flag in enumerate(row_flags)
            }
            counted: dict[int, int] = {}
            second: list[bool] = []
            for roi in band_rois:
                number = int(roi["band"])
                second.append(bool(flag_of.get((number, counted.get(number, 0)), False)))
                counted[number] = counted.get(number, 0) + 1
            # A typed lane count and a region drawn by hand are the user's own
            # choice of what belongs to the row: what lies beside those boxes
            # was left out on purpose and is not remarked on.  Only when the
            # app itself counted the lanes of the whole image may it have
            # missed one.
            chosen = state.get("lanes_from") == "set" or not state.get("whole_image", True)
            if not chosen:
                for note in box_notes.unboxed_bands(
                    pixels, rows, light_on_dark=light_on_dark, noise=noise,
                ):
                    unboxed.append({"row": numbers[note["row"] - 1], "side": note["side"]})
            gray = band_clarity.to_gray(pixels)
            parts = {
                number: band_surface.bands_in_row(gray, by_row[number], light_on_dark=light_on_dark)
                for number in numbers
            }
            divides = [
                [int(round(roi["y"])) + row for row in parts[int(roi["band"])]["divides"]]
                for roi in band_rois
            ]
            return second, unboxed, divides
        except Exception:  # a note must never stop the measurement
            log.exception("Looking beside the boxes failed")
            return [False] * len(band_rois), [], nothing

    def _quant_bands_wider(
        self, slot_index: int, band_rois: list[dict], results: list[dict] | None = None,
    ) -> list[tuple[int, int]]:
        """For each box, the columns its band goes on past its left and right edge.

        ``results`` are the measurements of the boxes, in the same order: the
        membrane beside a box is taken at the baseline the box was measured
        with.
        """
        from core import box_notes

        nothing = [(0, 0)] * len(band_rois)
        try:
            pixels = self._quant_pixels(slot_index)
            if pixels is None or not band_rois:
                return nothing
            cached = self._quant_noise_cache.get(slot_index)
            noise = cached[1] if cached is not None and cached[0] is pixels else None
            measured = results if results is not None and len(results) == len(band_rois) else None
            by_row: dict[int, list[tuple]] = {}
            baselines: dict[int, list] = {}
            for position, roi in enumerate(band_rois):
                by_row.setdefault(int(roi["band"]), []).append(
                    (roi["x"], roi["y"], roi["width"], roi["height"])
                )
                one = measured[position] if measured is not None else {}
                baselines.setdefault(int(roi["band"]), []).append(
                    None if one.get("Background") is None
                    else (
                        one["Background"], one.get("Baseline rows"),
                        box_notes.ends_named(one.get("Background from")),
                    )
                )
            numbers = sorted(by_row)
            found = box_notes.bands_wider(
                pixels, [by_row[number] for number in numbers],
                light_on_dark=bool(self._quant_state(slot_index)["light_on_dark"]), noise=noise,
                baselines=[baselines[number] for number in numbers],
            )
            of = {
                (number, position): sides
                for number, row in zip(numbers, found) for position, sides in enumerate(row)
            }
            counted: dict[int, int] = {}
            out = []
            for roi in band_rois:
                number = int(roi["band"])
                out.append(of.get((number, counted.get(number, 0)), (0, 0)))
                counted[number] = counted.get(number, 0) + 1
            return out
        except Exception:  # a note must never stop the measurement
            log.exception("Looking for bands wider than their boxes failed")
            return nothing

    def _quant_correct_for_blank(
        self, slot_index: int, raw: np.ndarray, band_rois: list[dict], results: list[dict],
    ) -> None:
        """Say how the boxes of one image stand to what an empty box measures.

        Each row of boxes gets its own blank, from blank boxes of its size on
        the membrane beside the rows of the image, measured with the
        background method in use (``core.blank``).  Nothing is subtracted.
        """
        from core import blank
        from core.measure import (
            METHOD_PROFILE, background_profile, baseline_reach_of, group_box, local_background,
            profile_reach, quantify_roi, wide_reach,
        )

        if len(results) != len(band_rois) or not band_rois:
            return
        profiled = self._quant_session.background_method == METHOD_PROFILE
        shown = self._quant_pixels(slot_index)
        if shown is None or (profiled and not all("profile" in roi for roi in band_rois)):
            return
        try:
            cached = self._quant_blank_cache.get(slot_index)
            if cached is None or cached[0] is not shown:
                cached = (shown, blank.occupied(shown))
                self._quant_blank_cache[slot_index] = cached
            taken = cached[1]
            canvas = self._image_panels[slot_index].canvas
            numbers = sorted({int(roi["band"]) for roi in band_rois})
            boxes = {
                number: [
                    (float(roi["x"]), float(roi["y"]), float(roi["width"]), float(roi["height"]))
                    for roi in band_rois if int(roi["band"]) == number
                ]
                for number in numbers
            }
            every = [box for number in numbers for box in boxes[number]]
            size = canvas.image_scene_size()
            image_size = (
                (size.width(), size.height()) if size is not None
                else (float(shown.shape[1]), float(shown.shape[0]))
            )

            def by_strips(place: tuple, light_on_dark: bool) -> tuple[float | None, str | None]:
                # A blank box measured as version 1.0 measures a band: the
                # strips above and below it, clear of every box.
                roi = canvas.map_canvas_roi_to_raw({
                    "x": place[0], "y": place[1], "width": place[2], "height": place[3],
                    "background_profile": [
                        {
                            "roi": canvas.map_canvas_roi_to_raw(QRectF(*entry["rect"])),
                            "offset": entry["offset"],
                            "near": entry["near"],
                        }
                        for entry in background_profile(place, every, image_size)
                    ],
                })
                box = quantify_roi(raw, roi, light_on_dark=light_on_dark)
                background = local_background(
                    raw, roi["background_profile"], light_on_dark=light_on_dark
                )
                if background["level"] is None or not box.get("Area"):
                    return None, None
                sign = 1.0 if light_on_dark else -1.0
                net = sign * (float(box["IntDen"]) - background["level"] * float(box["Area"]))
                return net, background["source"]

            # How far the baseline of each box reaches (set by the width of its
            # row's bands): blank boxes keep clear of it, and those of a row
            # are measured with the reach of that row.
            reaches = {
                (float(roi["x"]), float(roi["y"]), float(roi["width"]), float(roi["height"])):
                    baseline_reach_of(roi["profile"])
                for roi in band_rois if profiled
            }
            for number in numbers:
                members = [
                    (roi, measured) for roi, measured in zip(band_rois, results)
                    if int(roi["band"]) == number
                ]
                first = members[0][0]
                row_reach = None
                # Boxes ended between two bands, or shortened by hand: the
                # blank boxes too are summed over the baseline of a box that
                # is as much taller.
                taller = None
                if profiled:
                    wholes = [
                        (group_box(roi["profile"]), roi["profile"]["rect"]) for roi, _m in members
                    ]
                    if any(whole is not None for whole, _rect in wholes):
                        taller = (
                            float(np.median([r[1] - (w or r)[1] for w, r in wholes])),
                            float(np.median([
                                (w or r)[1] + (w or r)[3] - r[1] - r[3] for w, r in wholes
                            ])),
                        )
                if profiled and any(roi["profile"].get("reach") for roi, _m in members):
                    width = next((roi.get("band_width") for roi, _m in members if roi.get("band_width")), None)
                    tall = float(np.median([box[3] for box in boxes[number]])) + sum(taller or (0, 0))
                    row_reach = wide_reach(int(round(tall)), width) if width else None
                light_on_dark = bool(first.get("light_on_dark", True))
                found = blank.blank_of_row(
                    raw, taken, boxes[number], [boxes[other] for other in numbers],
                    to_canvas=first["profile"].get("to_canvas") if profiled else None,
                    limited=profiled and any(roi["profile"].get("limited") for roi, _m in members),
                    light_on_dark=light_on_dark,
                    measure=None if profiled else (
                        lambda place, light=light_on_dark: by_strips(place, light)
                    ),
                    reach=row_reach,
                    group=taller,
                    # A row read between the lows of the lane curve (it stands
                    # beside a stronger band): its blank boxes are read so too.
                    between_the_lows=profiled and any(
                        roi["profile"].get("beside_stronger") or roi["profile"].get("row_beside_stronger")
                        for roi, _m in members
                    ),
                    reach_of=(lambda box: reaches.get(tuple(float(v) for v in box), profile_reach(box[3])))
                    if profiled else None,
                )
                blank.apply_blank([measured for _roi, measured in members], found)
        except Exception:  # the measured values stay as they are
            log.exception("The blank of the image could not be worked out")

    def _quant_measure_dirty_slots(self) -> None:
        for slot_index in sorted(self._quant_dirty_slots):
            self._quant_measure_slot(slot_index, refresh=False)
        self._quant_dirty_slots.clear()
        self._refresh_quant_results()
        if QApplication.mouseButtons() == Qt.MouseButton.NoButton:
            # The box was let go: the next change is a step of its own for Undo.
            self._quant_gesture_slot = None

    def _quant_measure_slot(self, slot_index: int, *, refresh: bool = True) -> None:
        """Measure every box of one image and hand the rows to the session."""
        from core.measure import (
            METHOD_PROFILE, as_measured, lane_curve, measure_all_lanes_in_array, set_baseline_reach,
        )

        slot = self._slot_states[slot_index]
        path = slot.get("path")
        if not path:
            return
        canvas = self._image_panels[slot_index].canvas
        raw = canvas.raw_pixels_for_estimation()
        rows: list[list[dict]] = []
        if raw is not None and self._quant_state(slot_index)["detections"]:
            band_rois = self._quant_band_rois(slot_index)
            try:
                # How far each baseline may reach: by the width of the bands
                # of its row, and no further than before beside a stronger band.
                set_baseline_reach(raw, band_rois, noise=self._quant_pixel_noise(slot_index))
            except Exception:
                log.exception("Setting the reach of the baselines failed")
            mapped = canvas.map_canvas_rois_to_raw(band_rois)
            try:
                results = measure_all_lanes_in_array(raw, mapped)
            except Exception:
                log.exception("Band measurement failed")
                results = []
            self._quant_correct_for_blank(slot_index, raw, band_rois, results)
            seen = self._quant_bands_seen(slot_index, band_rois)
            seen = self._quant_seen_on_the_curve(slot_index, raw, band_rois, results, seen)
            if (
                self._quant_session.background_method == METHOD_PROFILE
                and len(results) == len(seen)
            ):
                # A box with nothing above its baseline holds no band, however
                # its pixels stand out of what lies above and below it (the
                # tail of a stronger band does).
                seen = [
                    bool(one) and not (
                        m.get("Net IntDen") is not None and float(m["Net IntDen"]) <= 0
                    )
                    for one, m in zip(seen, results)
                ]
            canvas.set_auto_bands_seen(seen)
            canvas.baseline_tip = tr(
                "Click the box to see its baseline: its two ends as teal dashed lines, and "
                "the lane curve in the corner. Only what stands above the baseline inside "
                "the box is counted.",
                self._language,
            )
            canvas.set_auto_band_baselines(
                [m.get("Baseline rows") for m in results]
                if self._quant_session.background_method == METHOD_PROFILE else None
            )
            # The lane curve of each box with its baseline, for the box that is clicked.
            curves: list = []
            if results and self._quant_session.background_method == METHOD_PROFILE:
                for roi in mapped:
                    try:
                        # As the value in the table was read (``as_measured``).
                        with as_measured():
                            curves.append(
                                lane_curve(
                                    raw, roi["profile"],
                                    light_on_dark=bool(roi.get("light_on_dark", True)),
                                ) if "profile" in roi else None
                            )
                    except Exception:
                        log.exception("The lane curve of a box could not be drawn")
                        curves.append(None)
            canvas.lane_curve_title = tr("Lane curve of {box}", self._language)
            canvas.lane_curve_inset().texts = {
                "counted": tr("counted", self._language),
                "baseline": tr("baseline", self._language),
                "box": tr("box edges", self._language),
                "above": tr("above the band", self._language),
                "below": tr("below the band", self._language),
            }
            canvas.set_auto_band_curves(curves)
            if results and self._quant_session.background_method == METHOD_PROFILE:
                # The ends marked on the image are those drawn on the card: the
                # baseline of a box on a tail from the low where the band begins.
                from gui.lane_curve_inset import shown_baseline_rows

                marked = []
                for m, curve in zip(results, curves):
                    rows = m.get("Baseline rows")
                    if rows and curve and curve.get("ends") and list(curve["ends"]) == [int(r) for r in rows]:
                        rows = list(shown_baseline_rows(curve))
                    marked.append(rows)
                canvas.set_auto_band_baselines(marked)
            second, unboxed, divides = self._quant_box_notes(slot_index, band_rois)
            canvas.set_auto_band_divides(divides)
            wider = self._quant_bands_wider(slot_index, band_rois, results)
            by_row: dict[int, list[dict]] = {}
            for roi, measured, band_seen, doubled, parted, sides in zip(
                band_rois, results, seen, second, divides, wider,
            ):
                # The band goes on past the left or right edge of the box.  A
                # box in which no band is seen has no band to be wider.
                measured["Band wider"] = (
                    [int(sides[0]), int(sides[1])] if band_seen else [0, 0]
                )
                # Two close bands in the box: seen on the lane profile of this
                # box, or on the surface of the lanes of its row.
                measured["Joined bands"] = bool(measured.get("Joined bands") or parted)
                measured["band_divides"] = list(parted)
                if "profile" in roi:
                    # A stronger band close above or below: the band stands on its tail.
                    measured["Near stronger"] = bool(band_seen) and bool(roi.get("near_stronger"))
                    measured["Baseline reach"] = roi["profile"].get("reach")
                    measured["Band width"] = roi.get("band_width")
                measured.update(
                    box_x=roi["x"], box_y=roi["y"],
                    box_width=roi["width"], box_height=roi["height"],
                    band_seen=band_seen,
                    second_band=doubled,
                    # Bands brighter than the membrane, or darker (a chart of
                    # box means says so: a darker band has a lower mean).
                    light_on_dark=bool(roi.get("light_on_dark", True)),
                )
                by_row.setdefault(int(roi["band"]), []).append(measured)
            rows = [by_row[key] for key in sorted(by_row)]
        self._quant_session.set_image_rows(
            path,
            self._image_panels[slot_index].filename_label.text() or Path(path).name,
            rows,
            order=slot_index,
            unboxed=unboxed if rows else None,
        )
        if refresh:
            self._refresh_quant_results()

    def _refresh_quant_results(self) -> None:
        """Band rows list, data table and chart follow the session."""
        session = self._quant_session
        self.results_panel.show_session(session)
        table = self._embedded_column_table
        if table is not None:
            table.set_notice_count(len(self.results_panel.notice_lines()))
        if table is not None and table.auto_fill_enabled():
            targets = session.proteins(ROLE_TARGET)
            shown = table.set_proteins([(protein.id, protein.name) for protein in targets])
            # With one target protein the table also lists loading rows that
            # nothing is divided by yet, as it always did.
            key = shown if len(targets) > 1 else None
            table.set_measured_rows(
                {**session.table(key), **session.box_values(key)}, session.describe(key)
            )

    def _quant_export_sheets(self) -> dict:
        """Extra sheets of the exported workbook: every box, and how it was measured."""
        import datetime

        import pandas as pd

        from config.settings import APP_NAME, VERSION
        from core import provenance
        from core.measure import ROBUST_GROW_PX, ROBUST_SHIFT_PX
        from core.measure import METHOD_PROFILE
        from core.quant_session import (
            METRIC_MEAN, METRIC_NET, METRIC_RAW, METRIC_TEXT, OTHER_METHOD_COLUMN,
            background_method_text,
        )

        from core.normalization import error_label

        session = self._quant_session
        profiled = session.background_method == METHOD_PROFILE
        table = self._embedded_column_table
        used = {
            METRIC_NET: "Band intensity (net volume)",
            METRIC_RAW: "Raw volume (IntDen)",
            METRIC_MEAN: "Mean pixel value of the box (raw volume ÷ box area; the background "
                         "is not subtracted)",
        }[session.metric]
        volume = METRIC_TEXT[session.metric]
        # Not one target is divided (no loading control was measured, or every
        # target is set to "Divide by: Nothing"): the sheet does not speak of
        # a ratio that was never calculated.  A table typed by hand is divided
        # by the row typed under the target, whatever the images hold.
        targets = session.proteins(ROLE_TARGET)
        divided = (
            (table is not None and not table.auto_fill_enabled())
            or not targets
            or any(session.describe(protein.id)["reference"] for protein in targets)
        )
        # What the bars of a target that is not divided are.
        from gui.figure_generation import CHART_RELATIVE

        alone = [p for p in targets if not session.describe(p.id)["reference"]]
        shows = CHART_RELATIVE
        if alone and table is not None and table.auto_fill_enabled():
            shows = table.undivided_chart()
        not_divided = {
            METRIC_MEAN: "mean pixel value of each target box (raw volume ÷ box area; the "
                         "background is not subtracted), as measured",
            METRIC_NET: "target band intensity as measured",
            METRIC_RAW: "target raw volume as measured",
            CHART_RELATIVE: f"target {volume} ÷ mean target {volume} of the control group",
        }[shows]
        dark_note = " (dark bands on a light membrane: a stronger band has a lower mean)"
        if METRIC_MEAN in (shows, session.metric if shows == CHART_RELATIVE else shows) and any(
            session.box_values(p.id)["dark_bands"] for p in alone
        ):
            not_divided += dark_note
        if not divided:
            chart_shows = not_divided[0].upper() + not_divided[1:]
        else:
            chart_shows = "Ratio ÷ mean ratio of the control group"
            if session.metric == METRIC_MEAN and any(
                session.box_values(p.id)["dark_bands"] for p in targets if p not in alone
            ):
                chart_shows += dark_note
            if alone and shows != CHART_RELATIVE:
                chart_shows += f" (a target that is not divided: {not_divided})"
        method = [
            ("Software", f"{APP_NAME} {provenance.version_text(VERSION)}"),
            ("Libraries", ", ".join(
                f"{name} {version}" for name, version in provenance.library_versions().items()
            )),
            ("Exported", datetime.datetime.now().strftime("%Y-%m-%d %H:%M")),
            ("Value in the table and chart" if shows in (session.metric, CHART_RELATIVE)
             else "Value in the table", used),
            ("Raw volume (IntDen)", "Sum of the pixel values inside the band box"),
            ("Background (per px)", background_method_text(session.background_method)),
            ("Band intensity (net volume)",
             "The value the app shows as Band intensity: the area of the band's peak above "
             "the baseline on the lane curve (with the lane profile background, the same "
             "quantity as Area in the Gel Analyzer of ImageJ). "
             "What stands above the baseline, summed over the rows of the box only (the "
             "baseline itself may end outside the box; a band that reaches past its box is "
             "counted only as far as the box goes). A box that Detect Band ended between two "
             "bands, or that was made lower by hand, keeps the baseline of the box as it was "
             "(Baseline found on box)"
             if profiled else "Raw volume minus background per pixel × box area"),
            ("Ratio", f"Target {volume} ÷ loading-control {volume} of the same lane and replicate"
                      if divided else
                      f"Not calculated: no target is divided by a loading control. The data table "
                      f"holds the target {volume} as measured"),
            *[
                (f"Ratio: {protein.name}",
                 f"÷ {session.describe(protein.id)['reference_name']}"
                 if session.describe(protein.id)["reference"] else "not divided")
                for protein in session.proteins(ROLE_TARGET) if protein.name
            ],
            ("Chart", chart_shows
                      + "; bars show the mean, error bars the "
                      + error_label(table.error_kind() if table is not None else "sd")
                      + " (sample SD, n − 1; SEM = SD ÷ √n; 95% CI = SEM × t)"),
            ("Pixel data", "Measured on the unmodified image file; display contrast, "
                           "rotation and flips do not change the pixel values"),
            ("Background from", "how each end of the baseline was found. valley: the lowest "
                                "point between the band and what lies beside it (beside bare "
                                "membrane the baseline takes the level of that membrane, the mean "
                                "of up to 5 rows from the valley outwards, not of the low "
                                "itself, which is a low of the noise; the low itself where that "
                                "mean lies further than 1.25 times the noise of the profile from "
                                "it, because those rows are then not level membrane); step: beside a "
                                "stronger band, the row where the fall of the profile stops and "
                                "then goes on, at the same distance from the band in the lanes of "
                                "its row (a second band follows with no dip); foot: no valley, "
                                "the point where a line from the other end touches the profile; "
                                "box edge: the band leans on a stronger band and is cut off at "
                                "the edge of its box, or the top or bottom of the box was set by "
                                "hand and there is no valley inside it on that side; along the "
                                "tail: the box stands on the tail of a stronger band whose top "
                                "lies 3 rows or more outside the box, and its baseline is not a "
                                "level line but follows the lane curve from below, so that the "
                                "tail itself is not counted"
             if profiled else   "both strips: the two agree; slope between the strips: the "
                                "membrane gets brighter across the box and the level at the middle "
                                "of the box is used; cleaner strip: the other strip touches other "
                                "signal; one strip: the other side is at the image border or "
                                "another box"),
            ("Box cuts band", "yes: the band reaches past the top and bottom of its box; what "
                              "lies outside the box is not counted, so the band intensity is of "
                              "part of the band"
             if profiled else "yes: the band reaches past the top and bottom of its box, so the "
                              "background strips lie on the band and the band intensity is too low"),
            ("Band intensity low / high", f"Lowest and highest band intensity when the box is measured again "
                                      f"moved by {ROBUST_SHIFT_PX} px left, right, up and down and "
                                      f"with every side {ROBUST_GROW_PX} px further out or in "
                                      f"(26 boxes beside the drawn one, each with its own "
                                      + ("baseline)" if profiled else "background strips)")),
            ("Band intensity range (±%)", "Half of high − low, as a percentage of the band intensity: how "
                                      "far the number depends on where exactly the box was drawn"),
            *([
                ("Band intensity low / high (sides only)",
                 "Lowest and highest band intensity when only the left and right edge of the box "
                 "are moved: the boxes beside the drawn one are measured over the baseline of "
                 "the drawn box (the same first and last row), with their own columns. Where "
                 "the full range is much wider than this one, the value depends on where the "
                 "top and bottom of the box sit"),
            ] if profiled else []),
            (OTHER_METHOD_COLUMN[session.background_method],
             "The band intensity of the same box by the other background method ("
             + ("the strips above and below the box, as in version 1.0; empty where no strip is free"
                if profiled else "a baseline under the band on the lane profile")
             + "). For comparison only: nothing else in this export is worked out from it"),
            ("Blank", "not above blank: the box measures no more than the blank limit, it "
                      "cannot be told from empty membrane (its value is kept, but nothing is divided "
                      "by it); detected, "
                      "quantify with caution: above the blank limit but under 4 times the "
                      "limit; above blank: 4 times the limit or more; or why there is no "
                      "blank limit (fewer than 50 blank boxes)"),
            ("Blank limit (95th percentile)", "The 95th percentile of the band intensities of the "
                                              "blank boxes of this row"),
            ("Blank median", "What an empty box measures: the median band intensity of the blank "
                             "boxes of this row. For information; it is not subtracted"),
            ("Blank boxes", "How many blank boxes of the kind of this box were measured for the row (at "
                            "most 1000 together): "
                            "boxes of the row's box size on bare membrane, in the columns of "
                            "the rows of boxes of the image, within 5 box heights above or "
                            "below a row and no further than the first thing that crosses "
                            "the lane, clear of every box and of everything that stands out "
                            "of the ground by more than 3 robust standard deviations, "
                            "measured with the background method of the row. "
                            + ("A box whose baseline "
                               "ends at an edge of the box (Background from: box edge) is "
                               "compared with blank boxes that ended the same way, every "
                               "other box with the others" if profiled else
                               "Blank boxes without a free strip are left out")),
            *([
                ("Ratio left empty", "No ratio is calculated for a lane whose loading-control box "
                                     "holds no band or measures zero or less"),
            ] if divided else []),
            ("Saturated pixels", "Pixels clipped at the signal end of the image's range inside the "
                                 "box (the largest value for bright bands, 0 for dark bands on a "
                                 "light ground); a band with saturated pixels is under-estimated"),
            ("Band seen", "no: the strongest third of the box's lines stands less than 2 pixel-noise "
                          "levels above the background strips, and the box is either within the "
                          "noise of a box of its size or under a quarter of the strongest band "
                          "of its image, so it holds no visible band"
                          + (". With a stronger band within 15 pixels (the strips then lie on "
                             "that band) a box is yes all the same when its lane profile has a "
                             "peak of its own: a valley on each side and the top 5 times the "
                             "noise of a row of the box above the baseline. A box that is not "
                             "above blank stays no, and a box whose band intensity is zero or less "
                             "is no: nothing stands above its baseline" if profiled else "")),
            ("Box coordinates", "x, y, width, height in pixels of the image as shown "
                                "(after any rotation or flip)"),
        ]
        from utils.i18n import LANG_EN
        from core.notice_text import notice_lines

        if profiled:
            method += [
                ("Baseline first row, last row",
                 "The two ends of the baseline, rows of the image as shown. Rows of the box "
                 "above the first or below the last are not under the baseline and are not "
                 "counted: for such a box the band intensity is not the raw volume minus "
                 "background per pixel × area"),
                ("Baseline found on box",
                 "First and last row (of the image as shown) of the taller box on which the "
                 "two ends of the baseline were found: the box as it was before Detect Band "
                 "ended it between two bands, or before it was made lower by hand. Empty "
                 "for a box that was measured as it stands"),
            ]
        method += [
            ("Band wider than box", "yes: on the mean of the rows of the box the band still "
                                    "stands a quarter of its top above the membrane two or more "
                                    "columns past the left or right edge of the box, where no "
                                    "other box of the row lies right beside it; what lies outside "
                                    "the box is not counted. Never yes for a box in which no "
                                    "band is seen"),
            ("Second band", "yes: down the lane, inside the box or within one box height of it, "
                            "a second band at least 60% as strong as the boxed one, with a dip "
                            "between the two; the box was measured as it stands"),
            ("Two bands in box", "yes: the box holds two bands close together and both were "
                                 "measured as one. Seen on the lane profile of the box (two tops, "
                                 "the lower at least 20% as high above the baseline as the higher), "
                                 "or on the surface of the lanes of its row: every three-column "
                                 "strip of every lane is read on its own, and a band is a row that "
                                 "at least 40% of the strips mark with a top or a step"),
            ("Notices", "Everything that was noted about the measured rows when this was "
                        "exported: boxes without a band, saturation, a band cut by its box, two "
                        "bands at one box, a band left without a box, a value that changes by "
                        "20% or more when the box is redrawn a pixel or two away, lanes without "
                        "a ratio. The list under Band rows shows only what is left to decide "
                        "or to put right: two bands at one box, a band without a box, a band "
                        "wider than its box, a ratio that cannot be worked out"),
        ]
        from core.report_text import chart_facts

        # What the charts of this export were made from (written a moment ago
        # with the sheets of the data table): the control group and how it was
        # arrived at, groups without a valid ratio, values typed by hand.
        method += chart_facts(table.last_chart_records() if table is not None else [])
        notices = notice_lines(session.warnings(), LANG_EN)
        boxes = session.records()
        kept_boxes = self._kept_boxes()
        if kept_boxes:
            # The boxes of the densitometries kept from closed blots, as they were then.
            boxes = [{**box, "Measured": "open at export"} for box in boxes] + kept_boxes
        return {
            "Band measurements": pd.DataFrame(boxes),
            "Notices": pd.DataFrame(
                [(number, line) for number, line in enumerate(notices, start=1)]
                or [("", "No notice: nothing to check was found.")],
                columns=["No.", "Notice"],
            ),
            "Method": pd.DataFrame(method, columns=["Item", "Value"]),
        }

    def _on_quant_role_changed(self, image_key: str, row_number: int, role: str) -> None:
        self._quant_session.set_role(image_key, row_number, role)
        self._refresh_quant_results()

    def _on_quant_row_name_changed(self, image_key: str, row_number: int, name: str) -> None:
        """A protein name was typed on a band row: table, chart and figure follow."""
        self._quant_session.set_name(image_key, row_number, name)
        self._refresh_quant_results()

    def _on_quant_reference_changed(self, target: str, reference: str) -> None:
        """Another "Divide by" was picked for a target protein."""
        self._quant_session.set_reference(target, reference)
        self._refresh_quant_results()

    def _on_quant_row_delete_requested(self, image_key: str, row_number: int) -> None:
        """The cross in front of a band row: remove the row and its boxes."""
        slot_index = next(
            (index for index in self._loaded_slot_indices()
             if self._slot_states[index].get("path") == image_key),
            None,
        )
        if slot_index is None:
            # The image is gone; only the session still lists the row.
            if self._quant_session.remove_row(image_key, row_number):
                self._refresh_quant_results()
            return
        canvas = self._image_panels[slot_index].canvas
        rows = canvas.ordered_auto_band_rows()
        if not 1 <= row_number <= len(rows):
            return
        doomed = [rect for rect, _lane in rows[row_number - 1]]

        def is_doomed(rect: QRectF) -> bool:
            return any(
                abs(rect.x() - other.x()) < 0.5 and abs(rect.y() - other.y()) < 0.5
                and abs(rect.width() - other.width()) < 0.5
                and abs(rect.height() - other.height()) < 0.5
                for other in doomed
            )

        self._quant_remember(slot_index)
        state = self._quant_state(slot_index)
        kept: list[dict] = []
        for frame in state["detections"]:
            before = len(frame["bands"])
            frame["bands"] = [band for band in frame["bands"] if not is_doomed(band["band_rect"])]
            # A lane frame goes with its last box, so no empty outline stays behind.
            if frame["bands"] or not before:
                kept.append(frame)
        # Changing Lanes must not bring the row back from the region it was drawn in.
        state["regions"] = [
            region for region in state["regions"]
            if not any(region.contains(rect.center()) for rect in doomed)
        ]
        state["detections"] = self._close_row_numbers(kept)
        state["whole_image"] = False
        # Roles and names of the rows after it move up with them.
        self._quant_session.remove_row(image_key, row_number)
        self._quant_show_slot(slot_index)
        self._quant_measure_slot(slot_index)
        self._status_bar.showMessage(tr(
            "Band row {row} deleted. Undo ({key}) brings it back.",
            self._language, row=row_number, key=self._quant_undo_key(),
        ), 6000)

    @staticmethod
    def _quant_undo_key() -> str:
        """The Undo key as this computer writes it ("Ctrl+Z", "⌘Z")."""
        keys = QKeySequence.keyBindings(QKeySequence.StandardKey.Undo)
        sequence = keys[0] if keys else QKeySequence("Ctrl+Z")
        return sequence.toString(QKeySequence.SequenceFormat.NativeText)

    def _on_quant_metric_changed(self, metric: str) -> None:
        self._quant_session.metric = metric
        self._refresh_quant_results()

    # ── Figure Layout: Auto-Fit detection ─────────────────────────────────────

    def _layout_auto_fit_detections(
        self, search_roi, expected_lane_count: int | None
    ) -> tuple[list[dict], dict] | None:
        """Bands inside a drawn region for Figure Layout Auto-Fit, or None.

        Called the way Quantify calls it for a row boxed by hand (band and
        membrane told apart from the whole image, the rules for a drawn
        region), so a strip of the figure is cut round the same boxes as the
        ones that would be measured.
        """
        from core.blot_auto_detect import image_light_on_dark
        from core.lane_auto_detect import detect_lanes_in_roi

        if not expected_lane_count or not isinstance(search_roi, QRectF):
            return None
        raw = self.canvas.current_analysis_pixels()
        if raw is None:
            return None
        try:
            pixels = _presentation_pixels(raw, self.canvas.get_geometry_transform())
            result = detect_lanes_in_roi(
                pixels,
                (search_roi.x(), search_roi.y(), search_roi.width(), search_roi.height()),
                int(expected_lane_count),
                light_on_dark=image_light_on_dark(pixels),
                drawn_by_hand=True,
            )
        except Exception:
            log.exception("Figure Layout Auto-Fit detection failed")
            return None
        detections = [
            {
                "lane_index": lane["lane_index"],
                "lane_rect": QRectF(*lane["lane_rect"]),
                "bands": [
                    {
                        "band_rect": QRectF(*band["band_rect"]),
                        # The figure crop is built from the band itself plus the
                        # Auto-Fit margins, not from the roomier measuring box.
                        "signal_rect": QRectF(*band["signal_rect"]),
                        "band_index": band["band_index"],
                        "row_index": band["row_index"],
                    }
                    for band in lane["bands"]
                ],
            }
            for lane in result["lanes"]
        ]
        if not detections or not any(lane["bands"] for lane in detections):
            return None
        metadata = {
            "failure_stage": None,
            "message": result.get("message", ""),
            "mode": "lane_fit",
            "retained_lanes": len(detections),
            "retained_bands": sum(len(lane["bands"]) for lane in detections),
            "detected_polarity": "light_on_dark" if result.get("light_on_dark", True) else "dark_on_light",
        }
        return detections, metadata
