"""Use Measured Bands: every strip at one scale, the lanes of the strips under each other."""
from __future__ import annotations

from PySide6.QtCore import QRectF, QSize

from gui.figure_mode_window import FigureModeWindow
from test_one_band_per_box import LANES, two_band_blot
from test_quantify_flow import FlowCase


def row(lefts, *, width=20.0, top=50.0, image="a.tif", size=(400, 200), sides=None, geometry=None) -> dict:
    out = {
        "boxes": [QRectF(left, top, width, 12.0) for left in lefts],
        "image_path": image,
        "image_size": QSize(*size),
        "geometry_transform": geometry,
    }
    if sides is not None:
        out["band_sides"] = sides
    return out


def lane_places(row_: dict, sides: tuple[float, float]) -> list[float]:
    """Where the middle of each lane falls in the strip: 0 its left edge, 1 its right edge."""
    left, right = sides
    return [(box.center().x() - left) / (right - left) for box in row_["boxes"]]


def aligned(rows: list[dict], lanes: int, margin: float = 3.0):
    return FigureModeWindow._aligned_sides(rows, lanes, margin)


# ── Rows of one image ───────────────────────────────────────────────────────

def test_rows_of_one_image_are_cut_from_the_same_columns():
    upper = row([40, 80, 120, 160])                      # boxes 40 to 180
    lower = row([37, 79, 121, 164], width=22.0, top=90)  # boxes 37 to 186: a little wider
    sides = aligned([upper, lower], 4)
    assert sides[0] == sides[1] == (34.0, 189.0)


def test_a_band_wider_than_its_box_widens_every_strip_of_the_image():
    upper = row([40, 80, 120, 160])
    lower = row([40, 80, 120, 160], top=90, sides=[(0, 0), (0, 0), (0, 0), (0, 6)])
    sides = aligned([upper, lower], 4)
    assert sides[0] == sides[1] == (37.0, 189.0)


def test_one_row_is_cut_as_before():
    assert aligned([row([40, 80, 120, 160])], 4, margin=5.0) == [(35.0, 185.0)]


# ── Rows that do not share their lanes ──────────────────────────────────────

def test_rows_of_two_images_have_their_lanes_at_the_same_places():
    target = row([40, 80, 120, 160])                                       # 40 px from lane to lane
    loading = row([30, 90, 150, 210], width=36.0, image="b.tif")           # 60 px, wider bands
    rows = [target, loading]
    sides = aligned(rows, 4)
    first, second = (lane_places(r, s) for r, s in zip(rows, sides))
    for one, other in zip(first, second):
        assert abs(one - other) < 1e-9
    # No strip loses what it needs: its boxes and the margin.
    for r, (left, right) in zip(rows, sides):
        assert left <= r["boxes"][0].left() - 3.0 + 1e-9
        assert right >= r["boxes"][-1].right() + 3.0 - 1e-9


def test_two_strips_of_membrane_side_by_side_on_one_image_are_fitted_by_their_lanes():
    left_strip = row([20, 50, 80, 110])
    right_strip = row([220, 250, 280, 310], top=52)
    sides = aligned([left_strip, right_strip], 4)
    assert sides[0] == (17.0, 133.0)          # not from 17 to 333
    assert sides[1] == (217.0, 333.0)


def test_the_same_file_shown_another_way_is_another_image():
    upright = row([40, 80, 120, 160])
    turned = row([60, 110, 160, 210], geometry={"rotation": 90})
    sides = aligned([upright, turned], 4)
    assert sides[0] != sides[1]
    for one, other in zip(lane_places(upright, sides[0]), lane_places(turned, sides[1])):
        assert abs(one - other) < 1e-9


def test_a_row_with_another_number_of_lanes_keeps_its_own_edges():
    four = row([40, 80, 120, 160])
    again = row([36, 80, 120, 166], top=90)
    three = row([60, 100, 140], top=130)
    sides = aligned([four, again, three], 4)
    assert sides[0] == sides[1] == (33.0, 189.0)
    assert sides[2] == (57.0, 163.0)


def test_a_strip_ends_at_the_edge_of_its_image():
    sides = aligned([row([1, 41, 81, 121], size=(142, 100))], 4, margin=5.0)
    assert sides == [(0.0, 142.0)]


# ── In the window ───────────────────────────────────────────────────────────

class StripsAlignedFlowTests(FlowCase):
    def test_two_measured_rows_of_one_blot_give_strips_with_the_lanes_under_each_other(self) -> None:
        window = self._open(two_band_blot(apart=40.0, second=0.8), detect=False)
        window.param_panel.lane_count.setValue(LANES)
        index = window._active_slot_index
        window._on_quant_region_drawn(index, QRectF(14, 50, 190, 22))
        self._pump(0.1)
        window._on_quant_region_drawn(index, QRectF(14, 90, 190, 22))
        self._pump(0.1)
        # The first box of the upper row is drawn 5 px further left, as by hand.
        first = window.canvas._ordered_auto_band_items_row_major()[0]
        first.setPos(first.pos().x() - 5.0, first.pos().y())
        window._quant_measure_slot(index)
        self._pump(0.05)
        rows = window._measured_rows_for_figure()["rows"]
        self.assertEqual(len(rows), 2)
        own_left = [min(box.left() for box in r["boxes"]) for r in rows]
        self.assertNotEqual(own_left[0], own_left[1])

        window._ensure_figure_window()
        figure = window._figure_mode_window
        self.assertTrue(figure.build_from_measured_rows(rows, []))
        slots = figure._project.panels[0].blot_slots[:2]
        crops = [slot.bounding_box for slot in slots]
        self.assertEqual((crops[0].x, crops[0].w), (crops[1].x, crops[1].w))
        margin = figure._auto_fit_h_margin.value()
        self.assertAlmostEqual(crops[0].x, max(0.0, min(own_left) - margin))
        # Same columns, so each lane of the lower strip is where it is on the blot.
        for upper, lower in list(zip(rows[0]["boxes"], rows[1]["boxes"]))[1:]:
            self.assertAlmostEqual(upper.center().x(), lower.center().x(), delta=2.0)
