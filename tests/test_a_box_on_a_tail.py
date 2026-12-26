"""A box on the tail of a stronger band is measured over a line that follows the tail.

A band that leans on a stronger band is cut off at the edge of its box: the
strongest row of the box is its first or last one.  Over a level line from
the other end, everything of the tail that stands above that level is
counted as band, so that a faint band on a steep tail reads several times
what it holds, and the fainter the band, the more of its reading is tail.

Where the top that the box leans on lies well outside the box (the lane
curve keeps rising for ``TAIL_ROWS`` rows beyond the box edge) the baseline
is the lowest line under the lane curve between the two ends, a string drawn
taut under it: a tail alone measures nothing, and a band on it measures what
stands above the string.  A box that cuts off a band of its own (the top at
the box edge, or just outside it) keeps the level line.
"""
from __future__ import annotations

from unittest.mock import patch

import numpy as np

from PySide6.QtCore import QRectF

from core import blank, box_fit, box_notes, measure
from core.measure import (
    ALONG_THE_TAIL, ANCHOR_SHOULDER, ANCHOR_TANGENT, ANCHOR_VALLEY, PROFILE_SOURCE, TAIL_ROWS,
    lane_curve, profile_background,
)
from test_quantify_flow import FlowCase

LEFT, WIDTH = 20, 24
MEMBRANE = 3000.0
STRONG_Y, BAND_Y = 30, 46
#: The box round the faint band: rows 43 to 50.
BOX = (float(LEFT), 43.0, float(WIDTH), 8.0)
SIGMA = 1.6


def lane_rows(weak=0.0, below=0.0, rows=110):
    """Counts of every row of a lane: a strong band, its long tail, and what stands on the tail.

    The tail is 2500 counts above the membrane at the row of the faint band
    and falls to 1/e in 7 rows.  ``weak`` is the height of the faint band 16
    rows under the strong one, ``below`` that of a second band 9 rows further
    down (it leaves a valley under the faint band).
    """
    at = np.arange(rows, dtype=float)
    tail = np.where(at >= STRONG_Y, 2500.0 * np.exp(-(at - BAND_Y) / 7.0), 0.0)
    return (
        MEMBRANE + 30000.0 * np.exp(-0.5 * ((at - STRONG_Y) / 2.2) ** 2) + tail
        + weak * np.exp(-0.5 * ((at - BAND_Y) / SIGMA) ** 2)
        + below * np.exp(-0.5 * ((at - (BAND_Y + 9)) / SIGMA) ** 2)
    )


def lane(weak=0.0, below=0.0, lanes=1, gap=6, noise=0.0, seed=0):
    """An image of ``lanes`` such lanes side by side (``weak`` one value, or one for each lane)."""
    heights = np.broadcast_to(np.asarray(weak, dtype=float), (lanes,))
    width = 2 * LEFT + lanes * WIDTH + (lanes - 1) * gap
    image = np.full((110, width), MEMBRANE)
    for index, height in enumerate(heights):
        left = LEFT + index * (WIDTH + gap)
        image[:, left:left + WIDTH] = lane_rows(float(height), below)[:, None]
    if noise:
        image = image + np.random.default_rng(seed).normal(0.0, noise, image.shape)
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16)


def true_volume(height: float) -> float:
    """What a faint band of this height holds, over the width of the lane."""
    return height * SIGMA * np.sqrt(2.0 * np.pi) * WIDTH


def over_a_level_line(image, box, last_row: int) -> float:
    """What the box reads over a level line at the height of the lane curve in ``last_row``."""
    left, top, width, height = (int(value) for value in box)
    profile = image[:, left:left + width].astype(float).mean(axis=1)
    level = measure._smoothed(profile)[last_row]
    return float((profile[top:top + height] - level).sum() * width)


def lowest_line_under(values) -> np.ndarray:
    """The string under ``values`` worked out the long way: the lowest chord over every point."""
    values = np.asarray(values, dtype=float)
    count = len(values)
    out = values.copy()
    for first in range(count):
        for last in range(first + 1, count):
            for index in range(first, last + 1):
                on_the_chord = values[first] + (values[last] - values[first]) * (index - first) / (last - first)
                out[index] = min(out[index], on_the_chord)
    return out


# ── The string under a curve ─────────────────────────────────────────────────


def test_the_string_under_a_curve_that_only_bends_upwards_is_the_curve():
    tail = 2500.0 * np.exp(-np.arange(12) / 7.0)
    assert np.allclose(measure._string_under(tail), tail)


def test_the_string_runs_straight_under_a_band_from_one_foot_to_the_other():
    values = np.array([900.0, 700.0, 520.0, 560.0, 610.0, 480.0, 300.0, 240.0, 200.0])
    string = measure._string_under(values)
    assert np.allclose(string, lowest_line_under(values))
    assert string[0] == values[0] and string[-1] == values[-1]
    assert np.all(string <= values + 1e-9)
    # Under the band (rows 3 and 4) the string is the chord from row 2 to row 7.
    assert np.allclose(string[2:8], np.interp(np.arange(2, 8), (2, 7), (520.0, 240.0)))


def test_a_curve_rises_beyond_the_box_edge_for_three_rows_or_it_does_not():
    assert TAIL_ROWS == 3
    falling = np.array([900.0, 800.0, 700.0, 600.0, 500.0, 400.0])
    assert measure._rises_beyond(falling, 3, -1)          # rows 2, 1, 0 each higher
    assert not measure._rises_beyond(falling, 2, -1)      # the rows read end before
    top_two_rows_out = np.array([500.0, 800.0, 700.0, 600.0, 500.0, 400.0])
    assert not measure._rises_beyond(top_two_rows_out, 3, -1)
    assert measure._rises_beyond(falling[::-1], 2, 1)     # the same below a box
    assert not measure._rises_beyond(falling[::-1], 3, 1)


# ── What a box on a tail measures ────────────────────────────────────────────


def test_a_tail_alone_measures_nothing():
    image = lane(weak=0.0)
    found = profile_background(image, {"rect": BOX})
    assert found["kinds"] == (ANCHOR_SHOULDER, ANCHOR_TANGENT)
    assert found["tail"]
    assert found["source"] == PROFILE_SOURCE.format(above="box edge", below="foot") + ALONG_THE_TAIL
    level = over_a_level_line(image, BOX, found["rows"][1])
    assert level > 250_000                                  # what a level line would count
    assert -0.02 * level < found["net"] <= 0.0


def test_a_band_on_a_tail_measures_what_stands_above_the_string():
    image = lane(weak=1000.0, below=1500.0)
    found = profile_background(image, {"rect": BOX})
    # No top of its own is left on the curve: the strongest row of the box is its first.
    assert found["kinds"] == (ANCHOR_SHOULDER, ANCHOR_VALLEY)
    assert found["tail"] and found["source"].endswith(ALONG_THE_TAIL)
    first, last = found["rows"]
    assert first == 43
    profile = image[:, LEFT:LEFT + WIDTH].astype(float).mean(axis=1)
    string = lowest_line_under(measure._smoothed(profile[39:55])[first - 39:last - 39 + 1])
    counted = slice(43, 51)
    expected = float((profile[counted] - string[43 - first:51 - first]).sum() * WIDTH)
    assert abs(found["net"] - expected) < 1e-6 * abs(expected) + 1.0
    assert found["baseline"] is not None and len(found["baseline"]) == last - first + 1
    assert found["line"] == (found["baseline"][0], found["baseline"][-1])
    # Over a level line the box read over three times the band; now it reads low,
    # as the other bands of such a row do.
    assert over_a_level_line(image, BOX, last) / true_volume(1000.0) > 3.0
    assert 0.3 < found["net"] / true_volume(1000.0) < 0.7


def test_a_stronger_band_on_the_same_tail_reads_more():
    values = [
        profile_background(lane(weak=height, below=1500.0), {"rect": BOX})["net"]
        for height in (600.0, 1000.0, 1500.0)
    ]
    assert 0 < values[0] < values[1] < values[2]


def test_a_box_that_cuts_off_its_own_band_keeps_the_level_line():
    # A weak band 6 rows under a strong one, no dip between them.  The box
    # begins two rows under the top of the strong band: it cuts that band.
    yy, xx = np.mgrid[0:80, 0:60].astype(float)
    inside = (xx >= 20) & (xx < 44)
    weak = 3000.0 * np.exp(-0.5 * ((yy - 46) / 2.0) ** 2) * inside
    strong = 30000.0 * np.exp(-0.5 * ((yy - 40) / 2.5) ** 2) * inside
    image = np.rint(2000.0 + weak + strong).astype(np.uint16)
    box = (20.0, 42.0, 24.0, 10.0)
    found = profile_background(image, {"rect": box})
    assert found["kinds"][0] == ANCHOR_SHOULDER
    assert not found["tail"] and found["baseline"] is None
    assert ALONG_THE_TAIL not in found["source"]
    assert abs(found["net"] - over_a_level_line(image, box, found["rows"][1])) < 1.0


def test_a_box_whose_top_and_bottom_were_set_by_hand_is_measured_as_before():
    image = lane(weak=1000.0, below=1500.0)
    found = profile_background(image, {"rect": BOX, "limited": True})
    assert not found["tail"] and found["baseline"] is None
    assert ALONG_THE_TAIL not in found["source"]


def test_a_shorter_box_cut_from_a_box_on_a_tail_keeps_the_string():
    image = lane(weak=1000.0, below=1500.0)
    whole = profile_background(image, {"rect": BOX})
    shorter = (BOX[0], 44.0, BOX[2], 5.0)
    part = profile_background(image, {"rect": shorter, "group": (BOX[1], BOX[1] + BOX[3])})
    assert part["tail"] and part["source"].endswith(ALONG_THE_TAIL)
    assert part["rows"] == whole["rows"]
    assert part["net"] > 0
    # Rows 44 to 48 over the string of the whole box.
    profile = image[:, LEFT:LEFT + WIDTH].astype(float).mean(axis=1)
    string = np.array(whole["baseline"])
    first = whole["rows"][0]
    expected = float((profile[44:49] - string[44 - first:49 - first]).sum() * WIDTH)
    assert abs(part["net"] - expected) < 0.02 * expected


def test_the_boxes_a_little_beside_are_measured_over_the_string_too():
    image = lane(weak=1000.0, below=1500.0)
    spec = {"rect": BOX}
    found = profile_background(image, spec)
    beside = [
        {"profile": {"rect": (BOX[0] + shift, BOX[1], BOX[2] - grow, BOX[3])}}
        for shift, grow in ((1.0, 2.0), (2.0, 4.0))
    ]
    low, high = measure._sideways_range(image, spec, found, beside, True)
    # Narrower boxes inside the lane hold less of the same band, in proportion.
    assert 0.8 * found["net"] < low < found["net"] == high


# ── What goes with the measurement ───────────────────────────────────────────


def test_the_lane_curve_of_a_box_on_a_tail_gives_its_baseline_row_by_row():
    image = lane(weak=1000.0, below=1500.0)
    curve = lane_curve(image, {"rect": BOX})
    first, last = curve["ends"]
    assert curve["kinds"] == (ANCHOR_SHOULDER, ANCHOR_VALLEY)
    assert len(curve["baseline"]) == last - first + 1
    smooth = curve["smooth"][first - curve["first_row"]:last - curve["first_row"] + 1]
    assert np.all(np.array(curve["baseline"]) <= np.array(smooth) + 1e-6)
    # The share of the band that the box holds is read over that baseline,
    # not over a straight line between its two ends (which runs above it).
    share = box_fit.share_held(curve)
    assert share is not None and 0.95 < share <= 1.0
    _rows, above = box_fit._above_the_baseline(curve)
    _rows, above_straight = box_fit._above_the_baseline({**curve, "baseline": None})
    assert above.sum() > above_straight.sum()
    # Every other box says nothing of it: its baseline is the straight line.
    assert lane_curve(lane(weak=4000.0, below=1500.0), {"rect": (BOX[0], 42.0, BOX[2], 9.0)})["baseline"] is None


def test_the_text_of_a_box_on_a_tail_is_read_like_that_of_a_box_edge():
    text = PROFILE_SOURCE.format(above="box edge", below="valley") + ALONG_THE_TAIL
    assert box_notes.ends_named(text) == ("box edge", "valley")
    assert box_notes.ends_named("lane profile: valley above, foot below") == ("valley", "foot")
    assert blank.box_kind(text) == blank.KIND_EDGE


class ABoxOnATailFlowTests(FlowCase):
    def test_the_lane_curve_card_draws_the_bent_baseline_from_the_curve_at_both_ends(self) -> None:
        from gui.lane_curve_inset import LaneCurveInset

        card = LaneCurveInset(None, line_rgb=(46, 184, 178))
        self.addCleanup(card.deleteLater)
        curve = lane_curve(lane(weak=1000.0, below=1500.0), {"rect": BOX})
        card.set_curve(curve, "Lane curve of #1")
        first, last = curve["ends"]
        # The baseline lies on the curve of the tail from the box edge to the
        # low before the band, where nothing is counted: it is drawn from that
        # low on, and the box edge stays at the edge of its first row.
        from gui.lane_curve_inset import shown_baseline_rows

        shown = shown_baseline_rows(curve)
        self.assertEqual(shown[0], first)  # here the band begins at the box edge itself
        self.assertLessEqual(shown[1], last)
        self.assertEqual(card.end_marks(), (float(shown[0]), float(shown[1])))
        self.assertEqual(card.box_marks()[0], float(first))
        # A band that begins two rows inside the box (the faint lane of a row
        # on a tail): rows 10 and 11 are tail, the band stands on rows 12 to 14.
        values = [15000.0, 14000.0, 12400.0, 12000.0, 11600.0, 12100.0, 11800.0, 11200.0, 10500.0, 10300.0, 11300.0]
        from core.measure import _string_under

        tail = {
            "first_row": 8, "values": values, "smooth": values, "lows": True,
            "box": (10, 17), "ends": (10, 17), "kinds": ("box edge", "valley"),
            "baseline": [float(v) for v in _string_under(np.array(values[2:10]))],
            "line": (values[2], values[9]),
        }
        self.assertEqual(shown_baseline_rows(tail), (12, 16))
        card.set_curve(tail, "Lane curve of #8")
        self.assertEqual(card.end_marks(), (12.0, 16.0))
        self.assertEqual(card.box_marks()[0], 9.5)
        self.assertEqual(card.counted_span(), (12.0, 16.0))
        self.assertEqual(card.box_marks(), (9.5, 17.5))
        card.resize(card.WIDTH, card.HEIGHT)
        self.assertFalse(card.grab().toImage().isNull())
        card.set_curve(curve, "Lane curve of #1")
        card.resize(card.WIDTH, card.HEIGHT)
        picture = card.grab().toImage()
        self.assertFalse(picture.isNull())
        # The same curve without its baseline row by row is drawn as before:
        # the end at the box edge at the edge of its row.
        card.set_curve({**curve, "baseline": None}, "Lane curve of #1")
        self.assertEqual(card.end_marks()[0], float(first) - 0.5)

    def test_a_box_with_nothing_above_its_baseline_holds_no_band(self) -> None:
        from core import band_clarity

        # Four lanes on the same tail: a band in the first three, none in the last.
        image = lane(weak=(1500.0, 1200.0, 1800.0, 0.0), below=1500.0, lanes=4, noise=3.0)
        window = self._open(image, detect=False)
        window.param_panel.lane_count.setValue(4)
        with patch.object(band_clarity, "boxes_seen", lambda pixels, boxes, **_k: [True] * len(boxes)):
            window._on_quant_region_drawn(
                window._active_slot_index, QRectF(LEFT - 3, 42, 4 * WIDTH + 3 * 6 + 6, 10),
            )
            self._pump(0.1)
        measured = [m for row in self._rows(window) for m in row.measurements]
        self.assertEqual(len(measured), 4)
        nets = [m["Net IntDen"] for m in measured]
        self.assertTrue(all(value > 0 for value in nets[:3]), nets)
        self.assertLessEqual(nets[3], 0.0, nets)
        self.assertEqual([m["band_seen"] for m in measured], [True, True, True, False])
