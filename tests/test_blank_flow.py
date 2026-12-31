"""The blank through the window: an empty lane, the export, the record, the notices."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from core import blank
from test_quantify_flow import FlowCase


def blot_with_an_empty_lane(
    seed: int = 5, height: int = 200, faint: float = 0.0,
) -> tuple[np.ndarray, np.ndarray]:
    """Six lanes; the fourth holds nothing (or a band of height ``faint``).

    Returns the image and the true volumes.
    """
    rng = np.random.default_rng(seed)
    width = 348
    yy, xx = np.mgrid[0:height, 0:width].astype(float)
    image = 3000.0 + rng.normal(0.0, 60.0, (height, width))
    truth = []
    for lane, amount in enumerate([8000.0, 6000.0, 4000.0, faint, 6000.0, 8000.0]):
        centre = 60.0 + 44.0 * lane
        band = np.exp(-(((xx - centre) / 11.0) ** 4) - 0.5 * ((yy - height / 2.0) / 2.0) ** 2)
        image += amount * band
        truth.append(amount * band.sum())
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16), np.array(truth)


class BlankFlowTests(FlowCase):
    def _detect(self, window, lanes: int = 6) -> list[dict]:
        window.param_panel.lane_count.setValue(lanes)
        window.param_panel._auto_lane_btn.click()
        self._pump(0.2)
        rows = window._quant_session.rows()
        self.assertEqual(len(rows), 1)
        return rows[0].measurements

    def test_an_empty_lane_keeps_its_value_and_gets_a_notice(self) -> None:
        image, truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        measurements = self._detect(window)
        self.assertEqual(len(measurements), 6)
        empty = measurements[3]
        self.assertTrue(empty["Below blank"])
        self.assertEqual(empty["Blank tier"], blank.TIER_NOT_ABOVE)
        # The value is kept (a lane without the protein belongs in the chart): it is noise.
        self.assertIsNotNone(empty["Net IntDen"])
        self.assertLessEqual(empty["Net IntDen"], empty["Blank limit"])
        self.assertLess(abs(empty["Net IntDen"]) / truth[0], 0.02)
        for index in (0, 1, 2, 4, 5):
            m = measurements[index]
            self.assertFalse(m["Below blank"])
            self.assertEqual(m["Blank tier"], blank.TIER_ABOVE)
            self.assertAlmostEqual(m["Net IntDen"] / truth[index], 1.0, delta=0.05)
        # One notice for the empty lane (it is not named twice), in a few words on screen.
        codes = [code for code, _details in window._quant_session.warnings()]
        self.assertEqual(codes.count("no_band") + codes.count("below_blank"), 1)
        self.assertNotIn("blank_caution", codes)
        # Nothing is divided by it when the row is a loading control ...
        row = window._quant_session.rows()[0]
        self.assertEqual(row.unusable_lanes(), [4])
        # ... and as a target it has its value in the table like every other lane.
        self.assertEqual(row.values()[4], empty["Net IntDen"])

    def test_a_faint_band_is_detected_with_caution(self) -> None:
        # The fourth lane holds a band a little above what empty membrane measures.
        from core.notice_text import notice_lines
        from utils.i18n import LANG_EN

        found = None
        for amount in (80.0, 100.0, 120.0, 150.0, 200.0):
            image, _truth = blot_with_an_empty_lane(faint=amount)
            window = self._open(image, detect=False)
            measurements = self._detect(window)
            if measurements[3].get("Blank tier") == blank.TIER_CAUTION:
                found = (window, measurements)
                break
        self.assertIsNotNone(found, "no faint amount fell between the limit and four times the limit")
        window, measurements = found
        faint = measurements[3]
        self.assertFalse(faint["Below blank"])
        self.assertGreater(faint["Net IntDen"], faint["Blank limit"])
        self.assertLess(faint["Net IntDen"], blank.CAUTION_TIMES * faint["Blank limit"])
        warnings = window._quant_session.warnings()
        codes = [code for code, _details in warnings]
        if faint.get("band_seen") is not False:
            self.assertEqual(codes.count("blank_caution"), 1)
            short = notice_lines(warnings, LANG_EN, short=True)
            self.assertTrue(any(line.startswith("Detected, quantify with caution:") for line in short))
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Band measurements")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertEqual(sheet["Blank"][3], blank.TIER_CAUTION)
        self.assertFalse(pd.isna(sheet["Band intensity (net volume)"][3]))
        self.assertIn("Detected, quantify with caution: blot1.tif (row 1, lane 4)", methods)

    def test_the_export_keeps_every_value_and_says_what_was_done(self) -> None:
        image, _truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        self._detect(window)
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Band measurements")
            method = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Method")
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        for column in (
            "Blank", "Blank limit (95th percentile)", "Blank median",
            "Blank boxes",
            "Band intensity low (sides only)", "Band intensity high (sides only)",
            "Band intensity range, sides only (±%)",
        ):
            self.assertIn(column, sheet.columns)
        for gone in ("Band intensity uncorrected", "Band intensity as measured", "Blank correction"):
            self.assertNotIn(gone, sheet.columns)
        above, below = blank.TIER_ABOVE, blank.TIER_NOT_ABOVE
        self.assertEqual(list(sheet["Blank"]), [above, above, above, below, above, above])
        self.assertFalse(sheet["Band intensity (net volume)"].isna().any())
        self.assertLessEqual(
            sheet["Band intensity (net volume)"][3], sheet["Blank limit (95th percentile)"][3]
        )
        self.assertFalse(pd.isna(sheet["Band intensity low"][3]))
        self.assertTrue((sheet["Blank boxes"] >= blank.MIN_BLANK_BOXES).all())
        for item in ("Blank", "Blank median", "Blank limit (95th percentile)"):
            self.assertIn(item, set(method["Item"]))
        boxes = record["images"][0]["band_rows"][0]["boxes"]
        self.assertIsNotNone(boxes[3]["net_volume"])
        self.assertFalse(boxes[3]["above_blank"])
        self.assertEqual(boxes[3]["blank"], below)
        self.assertEqual(boxes[0]["blank"], above)
        self.assertNotIn("net_volume_as_measured", boxes[0])
        self.assertIsNotNone(boxes[0]["net_volume_range_sides_only"])
        self.assertEqual(record["settings"]["blank_boxes_needed"], blank.MIN_BLANK_BOXES)
        self.assertEqual(record["settings"]["blank_caution_under_times_limit"], blank.CAUTION_TIMES)
        self.assertIn("Their 95th percentile was taken as the blank limit", methods)
        self.assertIn("Nothing was subtracted", methods)
        self.assertIn("its measured value was kept", methods)
        self.assertIn("Not above the blank: blot1.tif (row 1, lane 4)", methods)

    def test_too_little_membrane_means_no_limit_and_the_export_says_so(self) -> None:
        # A strip cut close to its bands: no room for 50 blank boxes.
        image, _truth = blot_with_an_empty_lane(height=44)
        window = self._open(image, detect=False)
        measurements = self._detect(window)
        self.assertTrue(measurements)
        for m in measurements:
            self.assertLess(m["Blank boxes"], blank.MIN_BLANK_BOXES)
            self.assertIsNone(m["Blank limit"])
            self.assertIsNotNone(m["Net IntDen"])
            self.assertTrue(m["Blank note"].startswith("no blank limit"))
        # Not a notice on screen (nothing can be done about it there): the export says it.
        codes = [code for code, _details in window._quant_session.warnings()]
        self.assertEqual([code for code in codes if "blank" in code], [])
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Band measurements")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertTrue(sheet["Blank"].str.startswith("no blank limit").all())
        self.assertIn("were not compared with a blank", methods)

    def test_the_strips_of_version_one_get_their_own_blank(self) -> None:
        image, truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        profile = [dict(m) for m in self._detect(window)]
        window._set_background_method("strips")
        self._pump(0.2)
        measurements = window._quant_session.rows()[0].measurements
        for index, m in enumerate(measurements):
            self.assertNotIn("Net side low", m)
            self.assertGreaterEqual(m["Blank boxes"], blank.MIN_BLANK_BOXES)
            # Blank boxes measured with strips: about zero in the middle,
            # well under what the lane profile leaves on empty membrane.
            self.assertLess(abs(m["Blank median"]), 0.5 * profile[index]["Blank median"])
            self.assertGreater(m["Blank limit"], 0)
            if index != 3:
                self.assertEqual(m["Blank tier"], blank.TIER_ABOVE)
                self.assertAlmostEqual(m["Net IntDen"] / truth[index], 1.0, delta=0.06)
        self.assertIn(measurements[3]["Blank tier"], (blank.TIER_NOT_ABOVE, blank.TIER_CAUTION))
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Band measurements")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertIn("Blank", sheet.columns)
        self.assertIn("Their 95th percentile was taken as the blank limit", methods)
        self.assertNotIn("ended at an edge of the box", methods)


# ── Known limits in methods.txt ──────────────────────────────────────────────


def test_known_limits_are_stated_only_where_they_apply():
    from core.report_text import known_limits, methods_document

    assert known_limits({}) == []
    leaning = {"near_stronger": [{"image": "a.scn", "row": 2, "lanes": "1–3"}]}
    notes = known_limits(leaning)
    assert len(notes) == 1
    for number in ("33%, 25% and 5% low", "10, 12 and 15 pixels", "29%, 12% and 2%"):
        assert number in notes[0]
    assert "a.scn (row 2, lanes 1–3)" in notes[0]
    saturated = known_limits({"saturated": [{"image": "a.scn", "row": 1, "lanes": "2"}]})
    assert len(saturated) == 1 and "38%" in saturated[0]
    text = methods_document({**leaning, "saturated": [{"image": "a.scn", "row": 1, "lanes": "2"}]}, [])
    assert "KNOWN LIMITS (that apply to this analysis)" in text
    assert "KNOWN LIMITS" not in methods_document({}, [])
