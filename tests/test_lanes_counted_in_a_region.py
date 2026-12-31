"""The lanes of a region dragged round a row of bands are counted from the picture.

``core.lane_count`` counts the bands along the clearest band row of the region
and listens to a clearer band row beside it that has the same lanes.  A lane
count the user typed into Lanes is used as it is.

The blots here are made up.
"""
from __future__ import annotations

import unittest

import numpy as np
from PySide6.QtCore import QRectF
from scipy.ndimage import gaussian_filter, gaussian_filter1d

from core.lane_count import bands_along, lanes_in_region
from test_lane_auto_detect import _synthetic_blot
from test_quantify_flow import FlowCase

# ── Lines across one band row ────────────────────────────────────────────────

PITCH, LENGTH = 28, 22          # from the start of one band to the next; how long a band is


def _line(spans, tops=None, *, width: int = 260, blur: float = 1.2) -> np.ndarray:
    """The line across a made-up band row: one level stretch for each (first, last) span."""
    line = np.zeros(width)
    for number, (first, last) in enumerate(spans):
        line[first:last + 1] += 1.0 if tops is None else tops[number]
    return gaussian_filter1d(line, blur) if blur else line


def _even(count: int, start: int = 10) -> list[tuple[int, int]]:
    """``count`` bands of one length, a lane apart."""
    return [(start + lane * PITCH, start + lane * PITCH + LENGTH - 1) for lane in range(count)]


def _darker_at_its_ends(first: int, last: int, middle: float = 0.55) -> np.ndarray:
    """One band that is darker at its two ends than in its middle."""
    line = np.zeros(260)
    line[first:last + 1] = middle
    line[first:first + 4] = 1.0
    line[last - 3:last + 1] = 1.0
    return gaussian_filter1d(line, 1.2)


class BandsAlongTests(unittest.TestCase):
    def test_separate_bands_are_counted_one_each(self) -> None:
        for count in (1, 2, 3, 6, 9):
            found = bands_along(_line(_even(count)))
            self.assertEqual(found["count"], count)
            self.assertAlmostEqual(found["width"], LENGTH, delta=3)
            self.assertEqual([held for _first, _last, held, _whole in found["bands"]], [1] * count)

    def test_faint_bands_beside_strong_ones_count_too(self) -> None:
        tops = [1.0, 0.9, 0.2, 0.12, 0.8, 0.08]
        self.assertEqual(bands_along(_line(_even(6), tops))["count"], 6)

    def test_a_band_shorter_than_the_others_is_still_one_band(self) -> None:
        # The lanes of a blot are equally wide, a band may fill less of its lane.
        spans = [(30, 42), (64, 107), (123, 169)]
        found = bands_along(_line(spans))
        self.assertEqual(found["count"], 3)
        self.assertGreater(found["width"], 40)
        # ... and a short strong one beside two weaker ones of the usual length.
        self.assertEqual(bands_along(_line([(7, 18), (41, 62), (71, 92)], [1.0, 0.6, 0.2]))["count"], 3)

    def test_bands_that_touch_are_counted_by_their_width(self) -> None:
        # Five bands apart, and three that run into each other without a dip.
        spans = _even(3) + [(10 + 3 * PITCH, 10 + 5 * PITCH + LENGTH - 1)] + _even(2, 10 + 6 * PITCH)
        found = bands_along(_line(spans))
        self.assertEqual(found["count"], 8)
        self.assertEqual(sorted(held for _first, _last, held, _whole in found["bands"]), [1] * 5 + [3])

    def test_an_empty_lane_between_bands_is_not_counted(self) -> None:
        spans = _even(5) + _even(2, 10 + 6 * PITCH)
        self.assertEqual(bands_along(_line(spans))["count"], 7)

    def test_a_band_darker_at_its_two_ends_is_one_band(self) -> None:
        line = _line(_even(2))
        line += _darker_at_its_ends(10 + 2 * PITCH, 10 + 2 * PITCH + LENGTH - 1)
        line += _darker_at_its_ends(10 + 3 * PITCH, 10 + 3 * PITCH + LENGTH - 1)
        self.assertEqual(bands_along(line)["count"], 4)
        # Such a band tells the width of one band as well as a plain one does:
        # a short band beside it is one band, not a guide to the lanes.
        line = _line([(30, 42)]) + _darker_at_its_ends(64, 107) + _line([(123, 169)])
        self.assertEqual(bands_along(line)["count"], 3)

    def test_two_level_bands_that_touch_are_two(self) -> None:
        # One stretch, two tops, a short dip between them: not a band darker at its ends.
        line = np.zeros(120)
        line[10:40] = 1.0
        line[40:43] = 0.35
        line[43:72] = 0.85
        line[10:14] = 1.15            # a top near the left end ...
        line[66:72] = 0.95            # ... and one near the right end
        found = bands_along(gaussian_filter1d(line, 1.2))
        self.assertEqual(found["count"], 2)

    def test_strong_bands_that_touch_are_parted_by_shallow_dips_at_even_distances(self) -> None:
        line = np.zeros(120)
        line[8:35], line[35:39], line[39:63], line[63:67], line[67:92] = 0.9, 0.62, 0.88, 0.6, 0.95
        self.assertEqual(bands_along(gaussian_filter1d(line, 1.0))["count"], 3)
        # A shallow dip that leaves a narrow piece beside a wide one parts nothing.
        line = np.zeros(120)
        line[8:20], line[20:24], line[24:92] = 0.9, 0.62, 0.95
        self.assertEqual(bands_along(gaussian_filter1d(line, 1.0))["count"], 1)

    def test_a_speck_is_no_band_and_a_faint_piece_in_a_free_lane_is_one(self) -> None:
        clear = _even(4, 40)
        after = 40 + 4 * PITCH                      # where the next lane begins
        speck = _line([(after + 9, after + 10)], [0.5])
        self.assertEqual(bands_along(_line(clear) + speck)["count"], 4)
        piece = _line([(after + 6, after + 12)], [0.15])
        self.assertEqual(bands_along(_line(clear) + piece)["count"], 5)
        # Two pieces in one lane are one band; pieces in two lanes are two.
        ends = _line([(after + 1, after + 5), (after + 15, after + 20)], [0.15, 0.2])
        self.assertEqual(bands_along(_line(clear) + ends)["count"], 5)
        before = _line([(40 - PITCH + 8, 40 - PITCH + 13)], [0.2])
        self.assertEqual(bands_along(_line(clear) + piece + before)["count"], 6)

    def test_a_piece_cut_off_by_the_side_of_the_region_is_no_band(self) -> None:
        clear = _even(4, 30)
        cut = np.zeros(260)
        cut[0:5] = 0.3
        self.assertEqual(bands_along(_line(clear) + gaussian_filter1d(cut, 1.0))["count"], 4)
        # A whole band that touches the side is one.
        self.assertEqual(bands_along(_line(_even(4, 0)))["count"], 4)

    def test_a_smudge_at_the_end_of_a_band_is_no_band_of_its_own(self) -> None:
        # The line dips after the band and rises once more, a third as high and
        # a third as wide as a band: one stretch with two tops, and one band.
        for low, wide, high, dip in ((3, 6, 0.3, 0.1), (3, 7, 0.3, 0.12), (4, 6, 0.25, 0.1), (3, 8, 0.35, 0.12)):
            line = _line(_even(4), blur=0.0)
            end = _even(4)[-1][1]
            line[end + 1:end + 1 + low] = dip
            line[end + 1 + low:end + 1 + low + wide] = high
            found = bands_along(gaussian_filter1d(line, 1.2))
            self.assertEqual(found["count"], 4, (low, wide, high, dip))
            self.assertEqual(found["bands"][-1][2], 1)
        # A short band that touches a band of the usual length is a band.
        for short in (10, 11, 12, 13):
            line = _line(_even(3), blur=0.0)
            end = _even(3)[-1][1]
            line[end + 1:end + 4] = 0.35
            line[end + 4:end + 4 + short] = 0.9
            found = bands_along(gaussian_filter1d(line, 1.2))
            self.assertEqual(found["count"], 4, short)
            self.assertEqual(found["bands"][-1][2], 2)

    def test_a_grainy_row_is_counted_by_its_stretches_not_its_tops(self) -> None:
        # Every band shows three tops of its own, as a faint band does in grain.
        line = np.zeros(140)
        for first in (10, 46, 82):
            line[first:first + 26] = 0.6
            for bump in (3, 12, 21):
                line[first + bump:first + bump + 3] = 1.0
        line = gaussian_filter1d(line, 1.0)
        self.assertEqual(bands_along(line, grainy=True)["count"], 3)
        self.assertGreater(bands_along(line)["count"], 3)

    def test_nothing_on_the_line_is_no_band(self) -> None:
        self.assertEqual(bands_along(np.zeros(100)), {"count": 0, "bands": [], "width": 0.0})


# ── Regions on a blot ────────────────────────────────────────────────────────

CENTRES = [40.0, 68.0, 96.0, 124.0, 152.0, 180.0]


def _two_rows(
    faint: tuple[float, ...] = (0.0, 0.0, 900.0, 1100.0, 1000.0, 1200.0), *, shift: float = 0.0,
    strong: float = 30000.0, seed: int = 3,
) -> np.ndarray:
    """A strong row of six bands at line 34 and a faint row at line 52.

    ``faint`` is how strong the faint band of each lane is (0 = none);
    ``shift`` moves the faint row sideways, off the lanes of the strong one.
    """
    h, w = 90, 230
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    image = np.zeros((h, w))
    for centre, level in zip(CENTRES, faint):
        image += strong * (np.abs(xx - centre) <= 10) * np.exp(-0.5 * ((yy - 34) / 2.2) ** 2)
        image += level * (np.abs(xx - centre - shift) <= 10) * np.exp(-0.5 * ((yy - 52) / 2.2) ** 2)
    image = 6000.0 + gaussian_filter(image, 1.0)
    image += np.random.default_rng(seed).normal(0.0, 90.0, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


def _row_bent_up_at_its_weak_end(seed: int = 2) -> np.ndarray:
    """Nine lanes: six strong bands that lie level at line 50, and three weak ones that run up at the left."""
    h, w = 100, 300
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float64)
    image = np.zeros((h, w))
    higher, weaker = (6.0, 4.0, 2.0), (0.2, 0.25, 0.4)
    for lane in range(9):
        centre = 40.0 + 26.0 * lane
        line = 50.0 - (higher[lane] if lane < 3 else 0.0)
        share = weaker[lane] if lane < 3 else 1.0
        image += 30000.0 * share * (np.abs(xx - centre) <= 9) * np.exp(-0.5 * ((yy - line) / 1.2) ** 2)
    image = 6000.0 + gaussian_filter(image, 0.8)
    image += np.random.default_rng(seed).normal(0.0, 90.0, size=(h, w))
    return np.clip(image, 0, 65535).astype(np.uint16)


FAINT_REGION = (24.0, 45.0, 176.0, 14.0)
STRONG_REGION = (24.0, 26.0, 176.0, 16.0)


class LanesInRegionTests(unittest.TestCase):
    def test_a_row_of_bands_is_counted_however_the_region_is_dragged(self) -> None:
        for lanes in (3, 5, 6):
            centres = CENTRES[:lanes]
            blot = _synthetic_blot(centres, [26000.0] * lanes)
            for dx, dy, wider, taller in ((0, 0, 0, 0), (-3, 1, 5, 0), (2, -2, 0, 3), (-6, 2, 14, -2)):
                roi = (24.0 + dx, 30.0 + dy, centres[-1] + 16.0 - 24.0 + wider, 20.0 + taller)
                found = lanes_in_region(blot, roi)
                self.assertEqual(found["count"], lanes, (lanes, roi))
                self.assertEqual(found["from"], "region")

    def test_a_row_that_runs_up_at_its_weak_end_is_counted_to_that_end(self) -> None:
        # The rows of the band row are found where its strong bands lie; the
        # weak bands at the other end lie higher, and are lanes all the same.
        for seed in range(3):
            blot = _row_bent_up_at_its_weak_end(seed)
            for dx, dy in ((0, 0), (-3, 1), (2, -1), (0, 2), (4, -2)):
                found = lanes_in_region(blot, (26.0 + dx, 39.0 + dy, 236.0, 17.0))
                self.assertEqual(found["count"], 9, (seed, dx, dy))

    def test_dark_bands_on_a_light_membrane_are_counted_the_same(self) -> None:
        blot = (65535 - _synthetic_blot(CENTRES[:4], [26000.0] * 4).astype(np.int64)).astype(np.uint16)
        self.assertEqual(lanes_in_region(blot, (24.0, 30.0, 116.0, 20.0))["count"], 4)

    def test_a_faint_row_takes_the_lanes_of_the_clear_row_beside_it(self) -> None:
        for seed in range(4):
            found = lanes_in_region(_two_rows(seed=seed), FAINT_REGION)
            # Two of its lanes show nothing: it has six lanes all the same.
            self.assertEqual(found["count"], 6, seed)
            self.assertLess(found["own"], 6, seed)
            self.assertEqual(found["from"], "row above", seed)

    def test_the_clear_row_is_listened_to_where_it_shows_fewer_bands_too(self) -> None:
        # In grain a faint band shows several tops; the clear row tells its lanes.
        grainy = _two_rows((1500.0,) * 6, seed=1).astype(np.float64)
        grainy += np.random.default_rng(5).normal(0.0, 900.0, size=grainy.shape)
        blot = np.clip(grainy, 0, 65535).astype(np.uint16)
        self.assertEqual(lanes_in_region(blot, FAINT_REGION)["count"], 6)

    def test_a_row_with_other_lanes_is_not_listened_to(self) -> None:
        # The faint bands lie between the lanes of the strong row: another membrane.
        blot = _two_rows((0.0, 0.0, 2500.0, 2500.0, 2500.0, 0.0), shift=14.0)
        found = lanes_in_region(blot, FAINT_REGION)
        self.assertEqual(found["count"], 3)
        self.assertEqual(found["from"], "region")

    def test_a_clear_row_keeps_its_own_count_beside_a_fainter_one(self) -> None:
        found = lanes_in_region(_two_rows(), STRONG_REGION)
        self.assertEqual((found["count"], found["own"], found["from"]), (6, 6, "region"))

    def test_a_region_too_small_or_empty_counts_nothing(self) -> None:
        blot = _synthetic_blot(CENTRES, [26000.0] * 6)
        self.assertEqual(lanes_in_region(blot, (30.0, 36.0, 4.0, 8.0))["count"], 0)
        self.assertEqual(lanes_in_region(blot, (30.0, 36.0, 60.0, 3.0))["count"], 0)
        for grain in (60.0, 300.0):
            empty = 5000.0 + np.random.default_rng(1).normal(0.0, grain, size=(90, 260))
            empty = np.clip(empty, 0, 65535).astype(np.uint16)
            self.assertEqual(lanes_in_region(empty, (24.0, 30.0, 170.0, 20.0))["count"], 0, grain)


# ── In the window ────────────────────────────────────────────────────────────

FIVE = [40.0, 68.0, 96.0, 124.0, 152.0]
ROW = QRectF(24, 30, 144, 20)


class LanesCountedFlowTests(FlowCase):
    def _five(self, **kwargs):
        return self._open(_synthetic_blot(FIVE, [26000.0] * 5, **kwargs), detect=False)

    def _boxes(self, window) -> list[int]:
        return [len(row) for row in window.canvas.ordered_auto_band_rows()]

    def test_a_dragged_region_counts_its_lanes(self) -> None:
        window = self._five()
        self.assertEqual(window.param_panel.get_lane_count(), 3)

        window._on_quant_region_drawn(window._active_slot_index, ROW)
        self._pump(0.1)

        self.assertEqual(self._boxes(window), [5])
        state = window._quant_state(window._active_slot_index)
        self.assertEqual((state["lane_count"], state["lanes_from"], state["lanes_typed"]), (5, "estimated", False))
        # The count is shown where the user can change it, and said.
        self.assertEqual(window.param_panel.get_lane_count(), 5)
        said = window._status_bar.currentMessage()
        self.assertIn("5 lane(s)", said)
        self.assertIn("counted from the picture", said)
        self.assertIn("Change Lanes", said)

    def test_a_typed_lane_count_is_used_as_it_is(self) -> None:
        window = self._five()
        window.param_panel.lane_count.setValue(4)

        window._on_quant_region_drawn(window._active_slot_index, ROW)
        self._pump(0.1)

        self.assertEqual(self._boxes(window), [4])
        state = window._quant_state(window._active_slot_index)
        self.assertEqual((state["lane_count"], state["lanes_from"], state["lanes_typed"]), (4, "set", True))
        self.assertNotIn("counted", window._status_bar.currentMessage())

    def test_typing_after_a_count_boxes_the_region_again_and_holds_for_the_next_one(self) -> None:
        window = self._open(_synthetic_blot(FIVE, [26000.0] * 5, rows=(30, 62)), detect=False)
        index = window._active_slot_index
        window._on_quant_region_drawn(index, QRectF(24, 20, 144, 20))
        self._pump(0.1)
        self.assertEqual(self._boxes(window), [5])

        window.param_panel.lane_count.setValue(4)
        self._pump(0.1)

        self.assertEqual(self._boxes(window), [4])
        self.assertEqual(window._quant_state(index)["lanes_from"], "set")
        # The next region on this image takes the typed count, not its own five bands.
        window._on_quant_region_drawn(index, QRectF(24, 52, 144, 20))
        self._pump(0.1)
        self.assertEqual(self._boxes(window), [4, 4])

    def test_every_region_is_counted_by_itself_until_a_count_is_typed(self) -> None:
        # Two rows on one image, five bands above and three below.
        blot = _synthetic_blot(FIVE, [26000.0] * 5, rows=(22,)).astype(np.int64)
        blot += _synthetic_blot(FIVE[:3], [26000.0] * 3, rows=(66,), background=0.0).astype(np.int64)
        window = self._open(np.clip(blot, 0, 65535).astype(np.uint16), detect=False)
        index = window._active_slot_index

        window._on_quant_region_drawn(index, QRectF(24, 12, 144, 20))
        window._on_quant_region_drawn(index, QRectF(24, 56, 88, 20))
        self._pump(0.1)

        self.assertEqual(self._boxes(window), [5, 3])
        self.assertEqual(window.param_panel.get_lane_count(), 3)

    def test_a_count_typed_with_no_image_selected_goes_with_the_next_region(self) -> None:
        five = _synthetic_blot(FIVE, [26000.0] * 5)
        window = self._open(five, five, detect=False)
        window._active_slot_index = None

        window.param_panel.lane_count.setValue(4)
        window._set_active_slot(1)
        window._on_quant_region_drawn(1, ROW)
        self._pump(0.1)

        self.assertEqual(self._boxes(window), [4])
        self.assertTrue(window._quant_state(1)["lanes_typed"])
        # The other image was not given a count: its region is counted.
        window._set_active_slot(0)
        window._on_quant_region_drawn(0, ROW)
        self._pump(0.1)
        self.assertEqual(self._boxes(window), [5])

    def test_undo_takes_back_the_count_with_the_boxes(self) -> None:
        window = self._five()
        index = window._active_slot_index
        window._on_quant_region_drawn(index, ROW)
        self._pump(0.1)
        window.param_panel.lane_count.setValue(4)
        self._pump(0.1)
        self.assertTrue(window._quant_state(index)["lanes_typed"])

        window._quant_undo()
        self._pump(0.1)

        self.assertEqual(self._boxes(window), [5])
        self.assertFalse(window._quant_state(index)["lanes_typed"])

    def test_a_saved_experiment_keeps_whose_count_it_is(self) -> None:
        window = self._five()
        index = window._active_slot_index
        window._on_quant_region_drawn(index, ROW)
        self._pump(0.1)

        saved = window._saved_quant_state(window._quant_state(index))
        self.assertIs(saved["lanes_typed"], False)
        self.assertFalse(window._restored_quant_state(saved)["lanes_typed"])
        saved["lanes_typed"] = True
        self.assertTrue(window._restored_quant_state(saved)["lanes_typed"])
        # A file saved before regions were counted: a count given then stays the user's.
        del saved["lanes_typed"]
        saved["lanes_from"] = "set"
        self.assertTrue(window._restored_quant_state(saved)["lanes_typed"])
        saved["lanes_from"] = "estimated"
        self.assertFalse(window._restored_quant_state(saved)["lanes_typed"])

    def test_a_faint_row_is_boxed_with_the_lanes_of_the_clear_row_and_says_so(self) -> None:
        window = self._open(_two_rows(), detect=False)
        index = window._active_slot_index

        window._on_quant_region_drawn(index, QRectF(*FAINT_REGION))
        self._pump(0.1)

        self.assertEqual(self._boxes(window), [6])
        self.assertIn("clearer band row", window._status_bar.currentMessage())
        self.assertEqual(window.param_panel.get_lane_count(), 6)


if __name__ == "__main__":
    unittest.main()
