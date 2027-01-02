"""The same band reads the same whichever lanes of its band row were dragged with it.

Detect Band splits the region it is given evenly into its lanes before it
fits the boxes.  The same band dragged with two of its neighbours and with
eight could therefore get a box that begins a column or two further on and a
baseline that ends a row further on, and read a few percent apart (on a real
faint row 5 to 19 %).  The window now reads the band row that the boxes lie
on as a whole, across the whole width of the image
(``lane_count.runs_of_the_row``), boxes each run of lanes of it as if that
run had been dragged, and puts those boxes on the lanes that were dragged
(``QuantifyMixin._read_with_its_row``).
"""
from __future__ import annotations

from unittest.mock import patch

import numpy as np

from PySide6.QtCore import QRectF

from core import lane_count
from core.lane_count import LOW_ROOM, SIDE_ROOM, runs_of_the_row
from gui.main_window_quantify import QuantifyMixin
from test_quantify_flow import FlowCase

BAND_Y, NOISE = 60, 10.0
#: Eight lanes that are not quite evenly spaced, as on a real gel.
CENTRES = (40.0, 71.0, 99.0, 131.0, 160.0, 192.0, 221.0, 250.0)
HEIGHTS = (5200.0, 2600.0, 4100.0, 1500.0, 6000.0, 3300.0, 2200.0, 4600.0)
HALF_BAND = 10.5


def band_row(heights=HEIGHTS, *, strong_above=False, second_row=0.0, seed=0) -> np.ndarray:
    """A band row at ``BAND_Y``, a band in every lane that has a height.

    ``strong_above`` puts a strong band 15 rows above every band,
    ``second_row`` a band row of that height 30 rows below.
    """
    rng = np.random.default_rng(seed)
    image = 3000.0 + rng.normal(0.0, NOISE, (130, 290))
    yy, xx = np.mgrid[0:image.shape[0], 0:image.shape[1]].astype(float)
    for centre, height in zip(CENTRES, heights):
        across = np.clip((HALF_BAND - np.abs(xx - centre)) / 2.0, 0.0, 1.0)
        image += height * np.exp(-0.5 * ((yy - BAND_Y) / 2.6) ** 2) * across
        if strong_above and height:
            image += 30000.0 * np.exp(-0.5 * ((yy - (BAND_Y - 15)) / 2.2) ** 2) * across
        if second_row:
            image += second_row * np.exp(-0.5 * ((yy - (BAND_Y + 30)) / 2.6) ** 2) * across
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16)


def columns_of(first: int, last: int) -> tuple[float, float]:
    """The columns of a region dragged round lanes ``first`` to ``last`` (counted from 1)."""
    return CENTRES[first - 1] - 15.0, CENTRES[last - 1] + 15.0


# ── The band row, read across the whole image ────────────────────────────────


def test_the_runs_of_a_band_row_do_not_go_by_the_region_that_was_dragged():
    image = band_row()
    seen = []
    for (first, last), (top, bottom) in (
        ((1, 8), (BAND_Y - 8, BAND_Y + 9)), ((1, 3), (BAND_Y - 7, BAND_Y + 9)),
        ((2, 5), (BAND_Y - 10, BAND_Y + 8)), ((6, 8), (BAND_Y - 6, BAND_Y + 11)),
        ((4, 4), (BAND_Y - 9, BAND_Y + 7)),
    ):
        row = runs_of_the_row(image, (top, bottom), columns_of(first, last))
        assert row is not None and len(row["runs"]) == 1
        run = dict(row["runs"][0])
        # As many of its lanes as the region holds have their middle in it.
        assert run.pop("inside") == last - first + 1
        seen.append((row["row"], row["lane"], run))
    assert all(one == seen[0] for one in seen)
    rows, lane, run = seen[0]
    assert run["count"] == len(CENTRES)
    assert rows[0] <= BAND_Y <= rows[1]
    # The middle column of the band of each lane, left to right.
    assert len(run["middles"]) == len(CENTRES)
    assert all(abs(middle - centre) <= 1.5 for middle, centre in zip(run["middles"], CENTRES))
    assert 28.0 <= lane <= 32.0
    # The region of the run: half a lane and some room beyond its outermost
    # bands, and the rows from the low above the bands to the low below them.
    assert abs(run["left"] - (CENTRES[0] - 0.5 * lane - SIDE_ROOM)) <= 2.0
    assert abs(run["right"] - (CENTRES[-1] + 0.5 * lane + SIDE_ROOM)) <= 2.0
    assert run["top"] < rows[0] - LOW_ROOM and run["bottom"] > rows[1] + LOW_ROOM
    assert run["bottom"] - run["top"] < 40


def test_a_lane_without_a_band_ends_a_run():
    heights = list(HEIGHTS)
    heights[3] = 0.0
    image = band_row(heights)
    rows = (BAND_Y - 8, BAND_Y + 9)
    both = runs_of_the_row(image, rows, columns_of(1, 8))
    assert [(run["count"], run["inside"]) for run in both["runs"]] == [(3, 3), (4, 4)]
    left, right = both["runs"]
    assert left["right"] < CENTRES[3] < right["left"]
    # Only the runs that the region holds a band of.
    first = runs_of_the_row(image, rows, columns_of(1, 2))
    assert [(run["count"], run["inside"]) for run in first["runs"]] == [(3, 2)]
    assert {k: v for k, v in first["runs"][0].items() if k != "inside"} == {
        k: v for k, v in left.items() if k != "inside"
    }
    across = runs_of_the_row(image, rows, columns_of(3, 6))
    assert [(run["count"], run["inside"]) for run in across["runs"]] == [(3, 1), (4, 2)]
    # A region on the empty lane alone holds no band of the row.
    assert runs_of_the_row(image, rows, (CENTRES[3] - 4.0, CENTRES[3] + 4.0)) is None


def test_the_band_row_at_the_boxes_is_read_and_not_a_stronger_one_beside_it():
    image = band_row(strong_above=True, second_row=9000.0)
    below = BAND_Y + 30
    # A region that holds both the row and the stronger row below it.
    rows = (BAND_Y - 7, below + 9)
    here = runs_of_the_row(image, rows, columns_of(1, 3), at=float(BAND_Y))
    there = runs_of_the_row(image, rows, columns_of(1, 3), at=float(below))
    assert here["row"][0] <= BAND_Y <= here["row"][1] < below - 8
    assert there["row"][0] <= below <= there["row"][1]
    assert here["runs"][0]["bottom"] <= there["row"][0]
    # Under a strong band the region of the row begins at the low between the two.
    assert BAND_Y - 15 < here["runs"][0]["top"] + LOW_ROOM < BAND_Y


def test_nothing_is_read_where_there_is_no_band_row():
    image = band_row()
    assert runs_of_the_row(image, (BAND_Y - 2, BAND_Y + 2), columns_of(1, 3)) is None
    empty = band_row([0.0] * len(HEIGHTS))
    assert runs_of_the_row(empty, (BAND_Y - 8, BAND_Y + 9), columns_of(1, 3)) is None


def test_the_lows_above_and_below_a_band_row():
    image = band_row(strong_above=True).astype(float)
    above, below = lane_count._from_low_to_low(image, (20, 270), (BAND_Y - 3, BAND_Y + 3), True)
    # Above: the low between the strong band and the row; below: the foot of the band.
    assert BAND_Y - 12 <= above <= BAND_Y - 5
    assert BAND_Y + 5 <= below <= BAND_Y + 3 * 7 + 3


# ── In the window ────────────────────────────────────────────────────────────


def boxes_at(*columns: tuple[float, float]) -> list[dict]:
    """Frames as Detect Band gives them, one box each, in the (left, right) columns given."""
    return [
        {"bands": [{"band_rect": QRectF(left, 50.0, right - left, 12.0)}]} for left, right in columns
    ]


def test_boxes_a_lane_off_are_not_on_the_bands_of_their_run():
    middles = [40.0, 71.0, 99.0, 131.0, 160.0, 192.0]
    on_the_bands = QuantifyMixin._on_the_bands_of_the_run
    own = [(26.0, 54.0), (57.0, 85.0), (85.0, 113.0), (117.0, 145.0), (146.0, 174.0), (178.0, 206.0)]
    assert on_the_bands(boxes_at(*own), middles)
    # The order in which the boxes come does not matter.
    assert on_the_bands(boxes_at(*reversed(own)), middles)
    # A box that only misses the middle of its own band (a faint band to one
    # side of its lane) is on no other lane: the boxes are not a lane off.
    beside = [own[0], (44.0, 70.0), *own[2:]]
    assert on_the_bands(boxes_at(*beside), middles)
    # The second band without a box, each box after it on the band of the
    # lane before, and the last band with two: a lane off.
    off = [own[0], own[2], own[3], own[4], (178.0, 192.0), (192.0, 206.0)]
    assert not on_the_bands(boxes_at(*off), middles)
    # One box for each lane of the run.
    assert not on_the_bands(boxes_at(*own[:5]), middles)


def as_placed(self, slot_index, pixels, placed, kept, roi):
    """``_read_with_its_row`` left out: the boxes as they were placed."""
    return placed


class ABandRowIsReadAsAWholeFlowTests(FlowCase):
    def _boxes(self, window) -> list[tuple]:
        return [
            (m["box_x"], m["box_y"], m["box_width"], m["box_height"], round(m["Net IntDen"]))
            for row in self._rows(window) for m in row.measurements
        ]

    def _drag(self, window, first: int, last: int, *, lanes=None, shift=(0, 0, 0, 0)) -> list[tuple]:
        """Drag a region round lanes ``first`` to ``last`` with Lanes typed."""
        left, right = columns_of(first, last)
        window._clear_quant_boxes()
        self._pump(0.05)
        window.param_panel.lane_count.setValue(last - first + 1 if lanes is None else lanes)
        window._on_quant_region_drawn(window._active_slot_index, QRectF(
            left + shift[0], BAND_Y - 8 + shift[1],
            right - left - shift[0] + shift[2], 17 - shift[1] + shift[3],
        ))
        self._pump(0.1)
        return self._boxes(window)

    #: Lanes dragged, and how far the region is from the usual one
    #: (left, top, right, bottom).
    DRAGS = (
        (1, 3, (0, 0, 0, 0)), (1, 3, (3, 1, -3, 0)), (2, 5, (0, 0, 0, 0)), (4, 8, (0, 1, 0, 1)),
        (6, 8, (2, 0, 0, -1)), (3, 4, (0, 0, 0, 0)), (3, 4, (1, -1, 2, 1)), (5, 6, (0, 0, 0, 0)),
    )

    def test_some_lanes_of_a_row_get_the_boxes_that_the_whole_row_gets(self) -> None:
        for strong_above in (False, True):
            window = self._open(band_row(strong_above=strong_above), detect=False)
            whole = self._drag(window, 1, 8)
            self.assertEqual(len(whole), 8)
            for first, last, shift in self.DRAGS:
                some = self._drag(window, first, last, shift=shift)
                self.assertEqual(some, whole[first - 1:last], (strong_above, first, last, shift))
            # Without the step the same bands were boxed and read otherwise.
            with patch.object(QuantifyMixin, "_read_with_its_row", as_placed):
                other = [
                    self._drag(window, first, last, shift=shift) != whole[first - 1:last]
                    for first, last, shift in self.DRAGS
                ]
            self.assertTrue(any(other), strong_above)

    def test_a_lane_with_no_band_keeps_the_box_that_was_placed_on_it(self) -> None:
        heights = list(HEIGHTS)
        heights[3] = 0.0
        window = self._open(band_row(heights), detect=False)
        whole = self._drag(window, 1, 8)
        self.assertEqual(len(whole), 8)
        # As many boxes as lanes were typed, the one on the empty lane too.
        some = self._drag(window, 3, 5)
        self.assertEqual(len(some), 3)
        self.assertEqual((some[0], some[2]), (whole[2], whole[4]))
        with patch.object(QuantifyMixin, "_read_with_its_row", as_placed):
            placed = self._drag(window, 3, 5)
        self.assertEqual(some[1], placed[1])

    def test_the_boxes_stay_as_placed_where_the_row_cannot_be_read(self) -> None:
        window = self._open(band_row(), detect=False)
        with patch.object(QuantifyMixin, "_read_with_its_row", as_placed):
            placed = self._drag(window, 3, 4)
        with patch("core.lane_count.runs_of_the_row", return_value=None):
            self.assertEqual(self._drag(window, 3, 4), placed)
        with patch("core.lane_count.runs_of_the_row", side_effect=ValueError("no row")):
            self.assertEqual(self._drag(window, 3, 4), placed)
        # A row that gives another number of boxes than it has lanes.
        row = runs_of_the_row(band_row(), (BAND_Y - 8, BAND_Y + 9), columns_of(3, 4))
        row["runs"][0]["count"] = 2
        with patch("core.lane_count.runs_of_the_row", return_value=row):
            self.assertEqual(self._drag(window, 3, 4), placed)

    def test_a_box_of_the_row_does_not_reach_into_the_box_beside_it(self) -> None:
        # On a real blot two lanes were boxed where the row showed one band:
        # the one box of the row took the place of the first placed box and
        # lay over the second (11 columns of it), and read a third more.
        window = self._open(band_row(), detect=False)
        with patch.object(QuantifyMixin, "_read_with_its_row", as_placed):
            placed = self._drag(window, 3, 4)
        in_region = QuantifyMixin._boxes_in_region

        def placing(self, slot_index, pixels, roi, *more):
            found = in_region(self, slot_index, pixels, roi, *more)
            if roi.width() > 200:
                # As if the row gave the third lane a box that reaches columns into the fourth.
                rect = found["frames"][2]["bands"][0]["band_rect"]
                found["frames"][2]["bands"][0]["band_rect"] = rect.adjusted(0.0, 0.0, 14.0, 0.0)
            return found

        with patch.object(QuantifyMixin, "_boxes_in_region", placing):
            some = self._drag(window, 3, 4)
        self.assertEqual(some, placed)
        self.assertLessEqual(some[0][0] + some[0][2], some[1][0] + 1.0)

    def test_boxes_of_the_row_that_are_a_lane_off_do_not_take_the_place_of_the_placed_ones(self) -> None:
        # On a real blot the row was read with two lanes more than it had (a
        # dark patch at the edge of the membrane), and the eight boxes placed
        # in the region of the row lay a lane off: the second band had no
        # box, the last band had two, and they took the place of six boxes
        # that had each been on its band.
        window = self._open(band_row(), detect=False)
        with patch.object(QuantifyMixin, "_read_with_its_row", as_placed):
            placed = self._drag(window, 1, 8)
        read, settled, row_was_read = lane_count.runs_of_the_row, QuantifyMixin._settled_on_the_row, []

        def reading(*given, **how):
            row_was_read.append(True)
            return read(*given, **how)

        def settling(self, *given):
            found = settled(self, *given)
            if row_was_read and len(found["frames"]) == len(CENTRES):
                # As if the boxes of the row came a lane off: none on the
                # second band, the last band split between two.
                bands = sorted(
                    (frame["bands"][0] for frame in found["frames"]),
                    key=lambda band: band["band_rect"].left(),
                )
                rects = [QRectF(band["band_rect"]) for band in bands]
                half = 0.5 * rects[-1].width()
                moved = [
                    rects[0], *rects[2:-1],
                    rects[-1].adjusted(0.0, 0.0, -half, 0.0), rects[-1].adjusted(half, 0.0, 0.0, 0.0),
                ]
                for band, rect in zip(bands, moved):
                    band["band_rect"] = rect
            return found

        def second_band_has_a_box(boxes) -> bool:
            return any(x <= CENTRES[1] <= x + width for x, _y, width, _height, *_more in boxes)

        with patch.object(lane_count, "runs_of_the_row", reading), \
                patch.object(QuantifyMixin, "_settled_on_the_row", settling):
            whole = self._drag(window, 1, 8)
            # Without the check these boxes did take the place of the placed ones.
            row_was_read.clear()
            with patch.object(
                QuantifyMixin, "_on_the_bands_of_the_run", staticmethod(lambda frames, middles: True),
            ):
                unchecked = self._drag(window, 1, 8)
        self.assertEqual(whole, placed)
        self.assertTrue(second_band_has_a_box(whole))
        self.assertFalse(second_band_has_a_box(unchecked))

    def test_the_lane_count_that_was_typed_stays(self) -> None:
        window = self._open(band_row(), detect=False)
        whole = self._drag(window, 1, 8)
        # Two lanes typed for a region round four bands: two boxes, as before.
        with patch.object(QuantifyMixin, "_read_with_its_row", as_placed):
            placed = self._drag(window, 1, 4, lanes=2)
        some = self._drag(window, 1, 4, lanes=2)
        self.assertEqual(len(some), 2)
        self.assertEqual(some, placed)
        self.assertEqual(len(whole), 8)
