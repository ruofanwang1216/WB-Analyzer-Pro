"""The notice for a band on a slope, the other method's value in the export, and a stronger band nearby."""
from __future__ import annotations

import tempfile
from pathlib import Path

import numpy as np
import pandas as pd
import pytest

from core.measure import stronger_band_nearby
from core.notice_text import notice_lines
from core.quant_session import OTHER_METHOD_COLUMN, QuantSession
from test_blank_flow import blot_with_an_empty_lane
from test_quantify_flow import FlowCase
from utils.i18n import LANG_EN


def box(net, low, high, side_low=None, side_high=None, lane=1, near=True, source="lane profile: valley above, foot below"):
    m = {"lane": lane, "band": f"#{lane}", "Net IntDen": net, "Net low": low, "Net high": high,
         "IntDen": net, "Area": 100.0, "band_seen": True, "Near stronger": near, "Background from": source}
    if side_low is not None:
        m["Net side low"], m["Net side high"] = side_low, side_high
    return m


# ── The value depends on where the box begins and ends ───────────────────────


def codes_of(measurements):
    session = QuantSession()
    session.set_image_rows("a.tif", "a.tif", [measurements])
    return session.warnings()


def test_a_wide_range_with_narrow_sides_is_named_once_as_a_band_on_a_slope():
    # Known answers: full range ±50%, sides only ±5%: 50 >= 20 and 50 > 3 x 5.
    warnings = codes_of([
        box(1000.0, 500.0, 1500.0, 950.0, 1050.0, lane=1),
        box(1000.0, 980.0, 1020.0, 990.0, 1010.0, lane=2),    # steady: no notice
    ])
    found = [details for code, details in warnings if code == "on_slope"]
    assert len(found) == 1
    assert found[0]["bands"] == "#1" and found[0]["full"] == 50.0 and found[0]["sides"] == 5.0
    assert "wide_range" not in [code for code, _details in warnings]
    short = notice_lines(warnings, LANG_EN, short=True)
    assert any(line.startswith("Value depends on box top and bottom:") for line in short)
    whole = " ".join(notice_lines(warnings, LANG_EN))
    for part in ("±50%", "±5%", "tail of a stronger band", "within the row only", "do not report amounts"):
        assert part in whole
    assert "by hand" not in whole


@pytest.mark.parametrize("low, high, side_low, side_high, code", [
    (500.0, 1500.0, 800.0, 1200.0, "wide_range"),     # ±50% but sides ±20%: 50 is not > 60
    (850.0, 1150.0, 990.0, 1010.0, None),             # ±15%: under 20%, however narrow the sides
    (700.0, 1300.0, 900.0, 1100.0, "wide_range"),     # ±30% against ±10%: exactly 3 times, not more
    (700.0, 1300.0, 910.0, 1090.0, "on_slope"),       # ±30% against ±9%
])
def test_the_rule_at_its_edges(low, high, side_low, side_high, code):
    codes = [found for found, _d in codes_of([box(1000.0, low, high, side_low, side_high)])]
    assert [found for found in codes if found in ("wide_range", "on_slope")] == ([code] if code else [])


def test_a_low_box_on_a_band_of_its_own_is_not_called_a_band_on_a_slope():
    # The same ranges without a stronger band nearby (sample 02: tight boxes on clean bands).
    codes = [found for found, _d in codes_of([box(1000.0, 500.0, 1500.0, 950.0, 1050.0, near=False)])]
    assert "on_slope" not in codes and "wide_range" not in codes and "low_box" in codes
    # A baseline cut at the box edge counts as leaning on a stronger band.
    leaning = box(1000.0, 500.0, 1500.0, 950.0, 1050.0, near=False,
                  source="lane profile: box edge above, valley below")
    assert "on_slope" in [found for found, _d in codes_of([leaning])]


def test_without_a_sideways_range_the_old_notice_stays():
    # The strips have no sides-only range.
    codes = [found for found, _d in codes_of([box(1000.0, 500.0, 1500.0)])]
    assert "wide_range" in codes and "on_slope" not in codes


def test_one_notice_for_a_row_names_its_lanes_and_the_largest_ranges():
    warnings = codes_of([
        box(1000.0, 500.0, 1500.0, 950.0, 1050.0, lane=1),
        box(1000.0, 300.0, 1100.0, 980.0, 1000.0, lane=2),
    ])
    found = [details for code, details in warnings if code == "on_slope"]
    assert len(found) == 1 and found[0]["bands"] == "#1, #2"
    assert found[0]["full"] == 50.0 and found[0]["sides"] == 5.0


# ── A stronger band close by ─────────────────────────────────────────────────


def lane_image(weak_at=None, strong_at=60.0, noise=20.0, seed=0):
    rng = np.random.default_rng(seed)
    yy = np.arange(140, dtype=float)[:, None] * np.ones((1, 80))
    image = 1000.0 + rng.normal(0.0, noise, yy.shape)
    image += 6000.0 * np.exp(-0.5 * ((yy - strong_at) / 2.5) ** 2)
    if weak_at is not None:
        image += 600.0 * np.exp(-0.5 * ((yy - weak_at) / 2.0) ** 2)
    return image


@pytest.mark.parametrize("distance, near", [(10, True), (12, True), (15, True), (30, False)])
def test_a_weak_band_under_a_strong_one_is_found_by_its_distance(distance, near):
    image = lane_image(weak_at=60.0 + distance)
    spec = {"rect": (20.0, 60.0 + distance - 4.0, 40.0, 8.0)}
    assert stronger_band_nearby(image, spec, noise=20.0) is near


def test_a_band_on_its_own_and_the_strong_band_itself_have_none():
    image = lane_image(weak_at=100.0)
    assert stronger_band_nearby(image, {"rect": (20.0, 54.0, 40.0, 12.0)}, noise=20.0) is False
    alone = lane_image(strong_at=-100.0, weak_at=70.0)
    assert stronger_band_nearby(alone, {"rect": (20.0, 64.0, 40.0, 12.0)}, noise=20.0) is False
    # A tight box on a lone band: its own skirt outside the box is not a stronger band.
    assert stronger_band_nearby(alone, {"rect": (20.0, 68.0, 40.0, 4.0)}, noise=20.0) is False


def test_dark_bands_on_a_light_ground_are_read_the_same_way():
    image = 65535.0 - lane_image(weak_at=72.0)
    spec = {"rect": (20.0, 68.0, 40.0, 8.0)}
    assert stronger_band_nearby(image, spec, noise=20.0, light_on_dark=False) is True
    alone = 65535.0 - lane_image(strong_at=-100.0, weak_at=70.0)
    assert stronger_band_nearby(alone, {"rect": (20.0, 64.0, 40.0, 12.0)}, noise=20.0, light_on_dark=False) is False


# ── The other method's band intensity, in the export only ────────────────────────


class OtherMethodFlow(FlowCase):
    def _measured(self, window) -> list[dict]:
        return [dict(m) for m in window._quant_session.rows()[0].measurements]

    def test_each_method_carries_the_value_of_the_other_box_for_box(self) -> None:
        image, _truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        window.param_panel.lane_count.setValue(6)
        window.param_panel._auto_lane_btn.click()
        self._pump(0.2)
        profile = self._measured(window)
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Band measurements")
            method = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Method")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        window._set_background_method("strips")
        self._pump(0.2)
        strips = self._measured(window)
        for by_profile, by_strips in zip(profile, strips):
            self.assertEqual(by_profile["Net other"], by_strips["Net IntDen"])
            self.assertEqual(by_strips["Net other"], by_profile["Net IntDen"])
            # The comparison changes nothing else.
            self.assertNotIn("Net side low", by_strips)
        column = OTHER_METHOD_COLUMN["profile"]
        self.assertEqual(column, "Band intensity, strips method (for comparison)")
        np.testing.assert_allclose(sheet[column], [m["Net IntDen"] for m in strips], atol=0.001)
        self.assertIn(column, set(method["Item"]))
        self.assertNotIn(OTHER_METHOD_COLUMN["strips"], sheet.columns)
        # Only in the export's tables: not in the methods text, the notices or the window's list.
        self.assertNotIn("for comparison", methods)
        notices = " ".join(notice_lines(window._quant_session.warnings(), LANG_EN))
        self.assertNotIn("comparison", notices)
        from gui import results_panel
        self.assertNotIn("comparison", open(results_panel.__file__, encoding="utf-8").read())
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Band measurements")
        np.testing.assert_allclose(
            sheet[OTHER_METHOD_COLUMN["strips"]], [m["Net IntDen"] for m in profile], atol=0.001,
        )
