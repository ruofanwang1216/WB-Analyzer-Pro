"""One band per box (handoff SR-009 to SR-012, Skye's decision of Dec 14 2026).

The value of a box is of the band the user framed: the baseline is found as
before and may end outside the box, but only the rows of the box are summed;
Detect Band ends the boxes of a row between two bands; a band wider than its
box is named; the figure strip takes such a band in.
"""
from __future__ import annotations

import numpy as np

from core import band_surface, box_notes
from core.measure import measure_all_lanes_in_array, profile_background, robustness_boxes
from core.notice_text import notice_lines
from core.quant_session import QuantSession
from utils.i18n import LANG_EN, LANG_ZH_CN

LANES, PITCH, WIDTH = 6, 30, 24


def two_band_blot(apart: float = 7.0, second: float = 0.8, sigma: float = 1.6, seed: int = 3):
    """Six lanes with a band at row 60 and a second one ``apart`` rows below it."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:120, 0:20 + LANES * PITCH + 10].astype(float)
    image = 3000.0 + rng.normal(0.0, 40.0, yy.shape)
    for lane in range(LANES):
        left = 20 + lane * PITCH
        inside = (xx >= left + 2) & (xx < left + WIDTH - 2)
        top = 9000.0 * (1.0 + 0.3 * lane)
        image += inside * top * np.exp(-0.5 * ((yy - 60.0) / sigma) ** 2)
        image += inside * second * top * np.exp(-0.5 * ((yy - 60.0 - apart) / sigma) ** 2)
    return np.clip(image, 0, 65535).astype(np.uint16)


def boxes(top: float, height: float) -> list[tuple[float, float, float, float]]:
    return [(20.0 + lane * PITCH, top, float(WIDTH), height) for lane in range(LANES)]


# ── Only the rows of the box are summed ─────────────────────────────────────

def test_a_box_round_one_of_two_bands_measures_that_band_only():
    image = two_band_blot(apart=12.0, second=1.0)
    upper = profile_background(image, {"rect": (20.0, 54.0, 24.0, 12.0), "to_canvas": None})
    both = profile_background(image, {"rect": (20.0, 54.0, 24.0, 24.0), "to_canvas": None})
    lower = profile_background(image, {"rect": (20.0, 66.0, 24.0, 12.0), "to_canvas": None})
    assert abs(upper["net"] / both["net"] - 0.5) < 0.03
    assert abs((upper["net"] + lower["net"]) / both["net"] - 1.0) < 0.03
    assert upper["area"] == 24 * 12


def test_the_moved_boxes_of_the_range_are_summed_over_their_own_rows():
    image = two_band_blot(apart=40.0, second=0.0)
    box = (20.0, 54.0, 24.0, 12.0)
    row = measure_all_lanes_in_array(image, [{
        "x": box[0], "y": box[1], "width": box[2], "height": box[3], "lane": 1, "band": 1,
        "profile": {"rect": box, "to_canvas": None},
        "robustness": [{"profile": {"rect": near, "to_canvas": None}}
                       for near in robustness_boxes(box, (image.shape[1], image.shape[0]))],
    }])[0]
    # Nothing outside a box is counted, so no moved or smaller box reads more than the band.
    assert row["Net low"] < row["Net IntDen"] <= row["Net high"] < 1.01 * row["Net IntDen"]


# ── Detect Band ends the boxes between two bands ────────────────────────────

def test_boxes_over_two_bands_are_ended_between_them():
    image = two_band_blot()
    row = boxes(54.0, 20.0)                                   # rows 54 to 73: both bands
    found = band_surface.bands_in_row(image.astype(float), row)
    assert len(found["bands"]) == 2 and len(found["divides"]) == 1
    divide = 54 + found["divides"][0]
    assert 62 <= divide <= 65
    stronger = band_surface.one_band_boxes(image.astype(float), row)
    assert stronger is not None and len(stronger) == LANES
    for old, new in zip(row, stronger):
        assert (new[0], new[2]) == (old[0], old[2])           # the sides stay
        assert new[1] == 54.0 and new[1] + new[3] == divide   # the upper, stronger band is kept
    lower = band_surface.one_band_boxes(image.astype(float), row, prefer_row=68.0)
    assert all(box[1] == divide + 1 and box[1] + box[3] == 74.0 for box in lower)
    assert len({(box[1], box[3]) for box in lower}) == 1      # the same rows in every lane


def test_boxes_over_one_band_are_left_alone():
    image = two_band_blot(second=0.0)
    assert band_surface.one_band_boxes(image.astype(float), boxes(54.0, 12.0)) is None
    assert band_surface.one_band_boxes(image.astype(float), []) is None
    uneven = boxes(54.0, 20.0)
    uneven[2] = (uneven[2][0], 54.0, 24.0, 18.0)
    assert band_surface.one_band_boxes(two_band_blot().astype(float), uneven) is None


# ── A band wider than its box ───────────────────────────────────────────────

def test_a_band_wider_than_its_box_is_found_where_there_is_room():
    image = two_band_blot(second=0.0)
    row = boxes(54.0, 12.0)
    assert box_notes.bands_wider(image, [row]) == [[(0, 0)] * LANES]
    # The last box 5 px narrower on its right, the first 5 px narrower on its left.
    narrow = list(row)
    narrow[-1] = (row[-1][0], 54.0, WIDTH - 7.0, 12.0)
    narrow[0] = (row[0][0] + 7.0, 54.0, WIDTH - 7.0, 12.0)
    sides = box_notes.bands_wider(image, [narrow])[0]
    assert sides[0][0] >= 2 and sides[0][1] == 0
    assert sides[-1][1] >= 2 and sides[-1][0] == 0
    assert all(pair == (0, 0) for pair in sides[1:-1])
    # A box narrower on the side where the next box touches it: that may be the neighbour's band.
    touching = [(20.0 + lane * 26.0, 54.0, 26.0, 12.0) for lane in range(3)]
    wide_lane = two_band_blot(second=0.0)
    wide_lane[54:66, 40:50] = wide_lane[54:66, 30:40]
    assert box_notes.bands_wider(wide_lane, [touching])[0][0][1] == 0


def test_the_notice_names_the_lane_of_a_band_wider_than_its_box():
    def measurement(n, wider):
        return {"lane": n, "band": f"#{n}", "Net IntDen": 100.0 + n, "IntDen": 200.0, "Area": 10,
                "band_seen": True, "Band wider": wider, "box_x": 0, "box_y": 0,
                "box_width": 10, "box_height": 5}

    session = QuantSession()
    session.set_image_rows("/x/blot.tif", "blot.tif", [[
        measurement(1, [0, 0]), measurement(2, [0, 0]), measurement(3, [2, 3]),
    ]])
    warnings = session.warnings()
    assert [d["bands"] for code, d in warnings if code == "wide_band"] == ["#3"]
    brief = notice_lines(warnings, LANG_EN, short=True)
    whole = notice_lines(warnings, LANG_EN)
    assert "Band wider than its box: “blot.tif” row 1 (#3)" in brief
    assert any("What lies outside the box is not counted" in line for line in whole)
    assert notice_lines(warnings, LANG_ZH_CN, short=True) != brief
    table = session.band_table() if hasattr(session, "band_table") else None
    if table:
        assert [r["Band wider than box"] for r in table] == ["no", "no", "yes"]


# ── A shortened box keeps the baseline of the box as it was (handoff round 8) ──

def weak_under_strong(seed: int = 5):
    """Six lanes: a faint band at row 60 with a band five times as strong 9 rows below."""
    rng = np.random.default_rng(seed)
    yy, xx = np.mgrid[0:120, 0:20 + LANES * PITCH + 10].astype(float)
    image = 3000.0 + rng.normal(0.0, 30.0, yy.shape)
    for lane in range(LANES):
        left = 20 + lane * PITCH
        inside = (xx >= left + 2) & (xx < left + WIDTH - 2)
        top = 3000.0 * (1.0 + 0.2 * lane)
        image += inside * top * np.exp(-0.5 * ((yy - 60.0) / 1.8) ** 2)
        image += inside * 0.9 * top * np.exp(-0.5 * ((yy - 67.0) / 1.8) ** 2)
        image += inside * 6.0 * top * np.exp(-0.5 * ((yy - 78.0) / 2.6) ** 2)
    return np.clip(image, 0, 65535).astype(np.uint16)


def test_a_cut_box_is_summed_over_the_baseline_of_the_box_it_was_cut_from():
    from core.measure import group_box

    image = two_band_blot(apart=8.0, second=0.9)
    whole = {"rect": (20.0, 54.0, 24.0, 20.0), "to_canvas": None}
    cut = {"rect": (20.0, 54.0, 24.0, 10.0), "to_canvas": None, "group": (54.0, 74.0)}
    rest = {"rect": (20.0, 64.0, 24.0, 10.0), "to_canvas": None, "group": (54.0, 74.0)}
    assert group_box(cut) == (20.0, 54.0, 24.0, 20.0)
    both = profile_background(image, whole)
    upper, lower = profile_background(image, cut), profile_background(image, rest)
    # The two ends are those of the uncut box, and its two parts add up to it.
    assert upper["rows"] == both["rows"] == lower["rows"]
    assert upper["group"] == (54.0, 74.0)
    assert abs(upper["net"] + lower["net"] - both["net"]) < 1e-6 * both["net"]
    assert upper["area"] == 24 * 10 and not upper["joined"] and both["joined"]
    # A group no taller than the box is no group.
    plain = profile_background(image, {"rect": whole["rect"], "to_canvas": None, "group": (56.0, 70.0)})
    assert plain["net"] == both["net"] and "group" not in plain


def test_a_cut_box_beside_a_stronger_band_does_not_take_its_baseline_from_the_second_band():
    from core.measure import set_baseline_reach

    image = weak_under_strong()
    def rois(top, height, group=None):
        out = []
        for lane in range(LANES):
            rect = (20.0 + lane * PITCH, top, float(WIDTH), height)
            spec = {"rect": rect, "to_canvas": None, **({"group": group} if group else {})}
            out.append({"x": rect[0], "y": rect[1], "width": rect[2], "height": rect[3],
                        "lane": lane + 1, "band": 1, "profile": spec})
        return out

    uncut, alone, kept = rois(55.0, 16.0), rois(55.0, 9.0), rois(55.0, 9.0, (55.0, 71.0))
    for one in (uncut, alone, kept):
        set_baseline_reach(image, one, noise=30.0)
    # The row stands beside a stronger band: the reach stays half the box, of the uncut box.
    assert all(roi["near_stronger"] for roi in uncut + kept)
    assert all("reach" not in roi["profile"] for roi in uncut + kept)
    whole = measure_all_lanes_in_array(image, uncut)
    low = measure_all_lanes_in_array(image, alone)
    group = measure_all_lanes_in_array(image, kept)
    for w, a, g in zip(whole, low, group):
        assert g["Baseline rows"] == w["Baseline rows"] and g["Baseline box"] == [55.0, 71.0]
        # The cut box is read as the other boxes of its band row are: between
        # the lows of the lane curve itself.
        assert g["Background from"] == w["Background from"]
        assert g["Background from"].endswith("between the lows of the lane curve")
        assert a["Baseline box"] is None
        # Found on the cut box alone, the baseline ends on the second band and the value falls.
        assert a["Baseline rows"][1] < g["Baseline rows"][1]
        assert a["Net IntDen"] < 0.9 * g["Net IntDen"] < 0.9 * w["Net IntDen"]
    # One pixel up or down moves every lane alike: the baseline does not move with the box.
    def moved(by):
        return [m["Net IntDen"] for m in measure_all_lanes_in_array(image, rois(55.0 + by, 9.0, (55.0, 71.0)))]
    base = np.array([m["Net IntDen"] for m in group])
    for by in (-1.0, 1.0):
        change = np.array(moved(by)) / base
        assert change.max() - change.min() < 0.08, change


def test_what_is_kept_for_a_box_after_the_user_changes_it():
    from core.measure import group_after_edit

    # Made lower: the box as it was is kept.  Made taller again: nothing is.
    assert group_after_edit((50.0, 60.0), None, (50.0, 57.0), resized=True) == (50.0, 60.0)
    assert group_after_edit((50.0, 57.0), (50.0, 60.0), (50.0, 55.0), resized=True) == (50.0, 60.0)
    assert group_after_edit((50.0, 57.0), (50.0, 60.0), (50.0, 60.0), resized=True) is None
    assert group_after_edit((50.0, 60.0), None, (48.0, 62.0), resized=True) is None
    assert group_after_edit((50.0, 60.0), None, (50.0, 60.0), resized=True) is None      # a side only
    # Moved: a box without one gets none; one that has it keeps it as it is, also there and back.
    assert group_after_edit((50.0, 60.0), None, (51.0, 61.0), resized=False) is None
    assert group_after_edit((50.0, 57.0), (50.0, 60.0), (49.0, 56.0), resized=False) == (50.0, 60.0)
    assert group_after_edit((49.0, 56.0), (50.0, 60.0), (50.0, 57.0), resized=False) == (50.0, 60.0)
    # Moved away from it: nothing is kept.
    assert group_after_edit((50.0, 57.0), (50.0, 60.0), (60.0, 67.0), resized=False) is None


def test_blank_boxes_of_a_cut_row_are_measured_over_a_taller_box_too():
    from unittest.mock import patch
    from core import blank

    image = two_band_blot(apart=40.0, second=0.0)
    row = boxes(56.0, 8.0)
    taken = blank.occupied(image)
    seen: list[dict] = []
    real = blank.profile_background

    def spy(raw, spec, **kwargs):
        seen.append(dict(spec))
        return real(raw, spec, **kwargs)

    with patch.object(blank, "profile_background", spy):
        blank.blank_of_row(image, taken, row, [row], group=(0.0, 6.0))
    assert seen and all(
        spec["group"] == (spec["rect"][1], spec["rect"][1] + spec["rect"][3] + 6.0) for spec in seen
    )
    seen.clear()
    with patch.object(blank, "profile_background", spy):
        blank.blank_of_row(image, taken, row, [row])
    assert seen and all("group" not in spec for spec in seen)
