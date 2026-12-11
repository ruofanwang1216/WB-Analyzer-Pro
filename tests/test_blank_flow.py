"""The blank through the window: an empty lane, the export, the record, the notices."""
from __future__ import annotations

import json
import tempfile
from pathlib import Path

import numpy as np
import pandas as pd

from core import blank
from test_quantify_flow import FlowCase


def blot_with_an_empty_lane(seed: int = 5, height: int = 200) -> tuple[np.ndarray, np.ndarray]:
    """Six lanes; the fourth holds nothing.  Returns the image and the true volumes."""
    rng = np.random.default_rng(seed)
    width = 348
    yy, xx = np.mgrid[0:height, 0:width].astype(float)
    image = 3000.0 + rng.normal(0.0, 60.0, (height, width))
    truth = []
    for lane, amount in enumerate([8000.0, 6000.0, 4000.0, 0.0, 6000.0, 8000.0]):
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

    def test_an_empty_lane_gets_no_number_and_a_notice(self) -> None:
        image, truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        measurements = self._detect(window)
        self.assertEqual(len(measurements), 6)
        empty = measurements[3]
        self.assertTrue(empty["Below blank"])
        self.assertIsNone(empty["Net IntDen"])
        self.assertIsNotNone(empty["Net uncorrected"])
        for index in (0, 1, 2, 4, 5):
            m = measurements[index]
            self.assertFalse(m["Below blank"])
            self.assertEqual(m["Blank correction"], blank.CORRECTED)
            self.assertAlmostEqual(m["Net IntDen"] + m["Blank median"], m["Net uncorrected"], delta=0.01)
            self.assertAlmostEqual(m["Net IntDen"] / truth[index], 1.0, delta=0.05)
        # One notice for the empty lane (it is not named twice), in a few words on screen.
        codes = [code for code, _details in window._quant_session.warnings()]
        self.assertEqual(codes.count("no_band") + codes.count("below_blank"), 1)
        self.assertEqual(window._quant_session.rows()[0].unusable_lanes(), [4])

    def test_the_export_keeps_both_values_and_says_what_was_done(self) -> None:
        image, _truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        self._detect(window)
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "results.xlsx", sheet_name="Band measurements")
            method = pd.read_excel(folder / "results.xlsx", sheet_name="Method")
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        for column in (
            "Net volume uncorrected", "Blank median", "Blank limit (95th percentile)",
            "Blank boxes", "Blank correction", "Above blank",
            "Net volume low (sides only)", "Net volume high (sides only)",
            "Net volume range, sides only (±%)",
        ):
            self.assertIn(column, sheet.columns)
        self.assertEqual(list(sheet["Above blank"]), ["yes", "yes", "yes", "no", "yes", "yes"])
        self.assertTrue(pd.isna(sheet["Net volume (Net IntDen)"][3]))
        self.assertFalse(pd.isna(sheet["Net volume uncorrected"][3]))
        kept = sheet[sheet["Above blank"] == "yes"]
        np.testing.assert_allclose(
            kept["Net volume (Net IntDen)"] + kept["Blank median"], kept["Net volume uncorrected"],
            atol=0.01,
        )
        self.assertTrue((sheet["Blank boxes"] >= blank.MIN_BLANK_BOXES).all())
        for item in ("Blank median", "Blank correction", "Above blank", "Net volume uncorrected"):
            self.assertIn(item, set(method["Item"]))
        boxes = record["images"][0]["band_rows"][0]["boxes"]
        self.assertIsNone(boxes[3]["net_volume"])
        self.assertFalse(boxes[3]["above_blank"])
        self.assertEqual(boxes[0]["blank_correction"], blank.CORRECTED)
        self.assertAlmostEqual(
            boxes[0]["net_volume"] + boxes[0]["blank_median"], boxes[0]["net_volume_uncorrected"],
            delta=0.01,
        )
        self.assertIsNotNone(boxes[0]["net_volume_range_sides_only"])
        self.assertEqual(record["settings"]["blank_boxes_needed"], blank.MIN_BLANK_BOXES)
        self.assertIn("95th percentile of the blank boxes", methods)
        self.assertIn("Not above the blank: blot1.tif (row 1, lane 4)", methods)

    def test_too_little_membrane_means_no_correction_and_the_export_says_so(self) -> None:
        # A strip cut close to its bands: no room for 50 blank boxes.
        image, _truth = blot_with_an_empty_lane(height=44)
        window = self._open(image, detect=False)
        measurements = self._detect(window)
        self.assertTrue(measurements)
        for m in measurements:
            self.assertLess(m["Blank boxes"], blank.MIN_BLANK_BOXES)
            self.assertIsNone(m["Blank median"])
            self.assertEqual(m["Net IntDen"], m["Net uncorrected"])
            self.assertTrue(m["Blank correction"].startswith("not made"))
        # Not a notice on screen (nothing can be done about it there): the export says it.
        codes = [code for code, _details in window._quant_session.warnings()]
        self.assertNotIn("below_blank", codes)
        self.assertEqual([code for code in codes if "blank" in code], [])
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            sheet = pd.read_excel(folder / "results.xlsx", sheet_name="Band measurements")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertTrue(sheet["Blank correction"].str.startswith("not made").all())
        self.assertIn("were not corrected for the blank", methods)

    def test_the_strips_of_version_one_are_not_corrected(self) -> None:
        image, _truth = blot_with_an_empty_lane()
        window = self._open(image, detect=False)
        self._detect(window)
        window._set_background_method("strips")
        self._pump(0.2)
        for m in window._quant_session.rows()[0].measurements:
            self.assertNotIn("Blank median", m)
            self.assertNotIn("Net side low", m)
        codes = [code for code, _details in window._quant_session.warnings()]
        self.assertNotIn("below_blank", codes)
