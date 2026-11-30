"""One Export: the folder it writes, and the text that goes with the numbers."""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd
from PySide6.QtWidgets import QPushButton

from core.report_text import (
    before_you_submit, figure_legend, join_names, lanes_are_named, methods_document,
    methods_paragraph,
)
from test_quantify_flow import FlowCase


def _info(**changes) -> dict:
    info = {
        "software": "WB Analyzer Pro 0.4.0",
        "exported": "2026-11-29 10:00",
        "metric": "net",
        "targets": ["pERK"],
        "loadings": ["GAPDH"],
        "has_loading": True,
        "replicates": 3,
        "lane_names": ["Ctrl", "Drug"],
        "baseline": "Ctrl",
        "equal_boxes": True,
        "saturated": [],
        "images": [{
            "name": "a.tif", "path": "/x/a.tif", "low": 100, "high": 40000, "gamma": 1.0,
            "inverted": False, "rotation": 0.0, "flip_x": False, "flip_y": False,
        }],
    }
    info.update(changes)
    return info


class ReportTextTests(unittest.TestCase):
    def test_methods_state_the_value_the_ratio_and_the_baseline(self) -> None:
        text = methods_paragraph(_info())

        self.assertIn("WB Analyzer Pro 0.4.0", text)
        self.assertIn("box of the same size", text)
        self.assertIn("median pixel value of the strips directly above and below", text)
        self.assertIn("net volume of pERK was divided by the net volume of GAPDH", text)
        self.assertIn("relative to the mean ratio of Ctrl", text)
        self.assertIn("mean ± SD of 3 replicates", text)
        self.assertIn("No quantified band contained saturated pixels.", text)

    def test_methods_follow_the_choices_that_were_made(self) -> None:
        text = methods_paragraph(_info(
            metric="raw", replicates=1, equal_boxes=False, has_loading=False, loadings=[],
            saturated=[{"image": "a.tif", "row": 2, "lanes": "1–3"}],
        ))

        self.assertIn("No background was subtracted.", text)
        self.assertNotIn("same size", text)
        self.assertIn("without normalization to a loading control", text)
        self.assertIn("single replicate (n = 1)", text)
        self.assertIn("a.tif (row 2, lanes 1–3)", text)
        self.assertIn("underestimated", text)

    def test_legend_names_lanes_and_points_to_the_uncropped_blots(self) -> None:
        text = figure_legend(_info())

        self.assertIn("Western blot of pERK, with GAPDH as the loading control.", text)
        self.assertIn("Lanes: 1, Ctrl; 2, Drug.", text)
        self.assertIn("pERK/GAPDH net volume ratio relative to Ctrl (mean ± SD, n = 3 replicates)", text)
        self.assertIn("Supplementary Fig. S1 (uncropped_blots.pdf)", text)
        self.assertIn("adjusted linearly", text)

    def test_legend_discloses_gamma_and_unnamed_lanes(self) -> None:
        info = _info(lane_names=["Group A", "Group B"])
        info["images"][0]["gamma"] = 0.8

        text = figure_legend(info)

        self.assertIn("[name the lanes in the data table header]", text)
        self.assertIn("non-linear (gamma) adjustment was applied to a.tif (gamma 0.80)", text)
        self.assertNotIn("adjusted linearly", text)

    def test_checklist_lists_only_what_is_still_missing(self) -> None:
        complete = before_you_submit(_info())
        lacking = before_you_submit(_info(
            replicates=1, targets=[], lane_names=["Group A"],
            saturated=[{"image": "a.tif", "row": 1, "lanes": "2"}],
        ))

        self.assertEqual(len(complete), 2)
        self.assertTrue(any("molecular weight" in note for note in complete))
        self.assertEqual(len(lacking), 6)

    def test_document_lists_display_settings_and_files(self) -> None:
        text = methods_document(_info(), [("results.xlsx", "data"), ("methods.txt", "this file")])

        self.assertIn("a.tif: display range 100–40000, gamma 1.00", text)
        self.assertIn("- results.xlsx: data", text)
        self.assertLess(text.index("METHODS"), text.index("FIGURE LEGEND"))

    def test_small_helpers(self) -> None:
        self.assertEqual(join_names(["a", "b", "c"]), "a, b and c")
        self.assertEqual(join_names(["a"]), "a")
        self.assertFalse(lanes_are_named(["Group A", "Group B"]))
        self.assertTrue(lanes_are_named(["Group A", "Drug"]))


class ExportPackageTests(FlowCase):
    """The Export button, on a blot imported the way a user does."""

    def _named_window(self):
        window = self._open(self._two_row_blot())
        key = self._rows(window)[0].key[0]
        window._on_quant_row_name_changed(key, 1, "pERK")
        window._on_quant_row_name_changed(key, 2, "GAPDH")
        return window

    def test_export_button_sits_in_the_top_toolbar(self) -> None:
        window = self._open()

        self.assertEqual(window._export_btn.text(), "Export")
        self.assertTrue(window._export_btn.isVisible())
        # Quantify no longer has export buttons of its own.
        table = window._embedded_column_table
        texts = {button.text() for button in table.findChildren(QPushButton)}
        self.assertFalse({"Export data", "Export Figure", "Export Table"} & texts)

    def test_package_holds_data_chart_uncropped_blots_methods_and_record(self) -> None:
        window = self._named_window()
        with tempfile.TemporaryDirectory() as parent:
            folder, written, skipped = window.export_package(Path(parent))

            names = [name for name, _what in written]
            self.assertEqual(
                names,
                ["results.xlsx", "chart.pdf", "uncropped_blots.pdf", "analysis_record.json", "methods.txt"],
            )
            for name in names:
                self.assertGreater((folder / name).stat().st_size, 0, name)
            self.assertEqual(len(skipped), 1)
            self.assertIn("Blot figure", skipped[0])

            sheets = pd.read_excel(folder / "results.xlsx", sheet_name=None)
            self.assertIn("Band measurements", sheets)
            self.assertEqual(len(sheets["Band measurements"]), 12)

            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            self.assertEqual(record["value_used"], "net_volume")
            image = record["images"][0]
            self.assertEqual(image["file"], "blot1.tif")
            self.assertEqual(len(image["sha256"]), 64)
            self.assertEqual([row["protein"] for row in image["band_rows"]], ["pERK", "GAPDH"])
            self.assertEqual(len(image["band_rows"][0]["boxes"]), 6)
            first = image["band_rows"][0]["boxes"][0]
            self.assertAlmostEqual(
                first["net_volume"], record["data_table"]["target"][0][0], places=3
            )

            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            self.assertIn("net volume of pERK was divided by the net volume of GAPDH", methods)
            self.assertIn("uncropped_blots.pdf", methods)
            self.assertIn("blot1.tif: display range", methods)

    def test_package_adds_the_blot_figure_once_one_exists(self) -> None:
        window = self._named_window()
        window._open_layout_workspace()
        self._pump(0.3)
        window._figure_mode_window._on_use_measured_bands()
        self._pump(0.5)
        with tempfile.TemporaryDirectory() as parent:
            folder, written, skipped = window.export_package(Path(parent))

            names = {name for name, _what in written}
            self.assertLessEqual({"figure.pdf", "figure.tiff"}, names)
            self.assertEqual(skipped, [])
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            self.assertEqual([crop["label"] for crop in record["figure_crops"]], ["pERK", "GAPDH"])

    def test_measured_bands_become_labelled_strips_with_lane_names(self) -> None:
        window = self._named_window()
        table = window._embedded_column_table
        names = ["Ctrl", "A", "B", "C", "D", "E"]
        table._group_names[:] = names
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window

        figure._measured_btn.click()
        self._pump(0.5)

        panel = figure._project.panels[0]
        self.assertEqual([slot.label for slot in panel.blot_slots], ["pERK", "GAPDH"])
        rows = self._rows(window)
        margin = figure._auto_fit_h_margin.value()
        self.assertEqual((margin, figure._auto_fit_v_margin.value()), (2, 2))
        for slot, row in zip(panel.blot_slots, rows):
            crop = slot.fit_box
            xs = [m["box_x"] for m in row.measurements]
            ys = [m["box_y"] for m in row.measurements]
            box_w = row.measurements[0]["box_width"]
            box_h = row.measurements[0]["box_height"]
            # Each strip runs from its own first box to its last one, plus the
            # H margin, so every row fills its frame and the lanes line up.
            self.assertAlmostEqual(crop.x, min(xs) - margin)
            self.assertAlmostEqual(crop.x + crop.w, max(xs) + box_w + margin)
            # The height follows the bands, not the roomier measuring boxes.
            self.assertGreaterEqual(crop.y, min(ys) - margin)
            self.assertLessEqual(crop.y + crop.h, max(ys) + box_h + margin)
            self.assertLess(crop.h, max(ys) + box_h - min(ys) + 2 * margin)
            self.assertEqual(slot.lane_count, 6)
            # Lane names sit over the measured lanes.
            centres = [lane.x_offset + lane.width / 2 for lane in slot.lane_rois]
            expected = [
                (m["box_x"] + m["box_width"] / 2 - crop.x) / crop.w for m in row.measurements
            ]
            for centre, wanted in zip(centres, expected):
                self.assertAlmostEqual(centre, wanted, places=3)
        # The strips of a panel are shown at one height.
        first, second = panel.blot_slots
        self.assertAlmostEqual(first.display_height_pt, second.display_height_pt, places=3)
        self.assertEqual(panel.condition_table.rows[0][1:], names)

    def _lane_pitch_pt(self, figure) -> float:
        from core.figure_project import SourceRef
        from core.layout_engine import scene_to_pt

        slot = figure._project.panels[0].blot_slots[0]
        frame = figure._canvas._blot_frames[SourceRef(panel_idx=0, slot_idx=0, field="blot").key()]
        centres = sorted(lane.x_offset + lane.width / 2 for lane in slot.lane_rois)
        return min(b - a for a, b in zip(centres, centres[1:])) * scene_to_pt(frame.rect().width())

    @staticmethod
    def _widest_pt(names: list[str], family: str, size_pt: float) -> float:
        from PySide6.QtGui import QFont, QFontMetricsF

        font = QFont(family)
        font.setPixelSize(100)
        metrics = QFontMetricsF(font)
        return max(metrics.horizontalAdvance(name) for name in names) * size_pt / 100.0

    def test_lane_names_too_wide_for_their_lanes_are_set_smaller(self) -> None:
        window = self._named_window()
        table = window._embedded_column_table
        names = [f"Treatment {letter}" for letter in "ABCDEF"]
        table._group_names[:] = names
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window

        figure._measured_btn.click()
        self._pump(0.5)

        layout = figure._project.global_layout
        pitch = self._lane_pitch_pt(figure)
        # At the usual size the names would run into each other ...
        self.assertGreater(self._widest_pt(names, layout.font_family, 13.0), pitch)
        # ... so they are set at a size where each stays inside its own lane.
        size = layout.condition_table_font_size_pt
        self.assertLess(size, 13.0)
        self.assertGreaterEqual(size, 6.0)
        self.assertLessEqual(self._widest_pt(names, layout.font_family, size), pitch)

        # Short names keep the usual size.
        table._group_names[:] = ["Ctrl", "A", "B", "C", "D", "E"]
        figure._measured_btn.click()
        self._pump(0.5)
        self.assertEqual(figure._project.global_layout.condition_table_font_size_pt, 13.0)

    def test_a_condition_table_goes_back_to_the_usual_text_size(self) -> None:
        window = self._named_window()
        window._embedded_column_table._group_names[:] = [
            f"Treatment {letter}" for letter in "ABCDEF"
        ]
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window
        figure._measured_btn.click()
        self._pump(0.5)
        self.assertLess(figure._project.global_layout.condition_table_font_size_pt, 13.0)

        figure._apply_condition_templates_to_panels([(0, 6, 2, None)])
        self._pump(0.3)

        self.assertEqual(figure._project.global_layout.condition_table_font_size_pt, 13.0)

    def test_use_measured_bands_without_rows_explains_what_to_do(self) -> None:
        window = self._open()
        window._open_layout_workspace()
        self._pump(0.2)
        with patch("gui.localization.QMessageBox.information") as information:
            window._figure_mode_window._measured_btn.click()

        information.assert_called_once()
        self.assertIn("Quantify & Plot", information.call_args.args[2])

    def test_each_export_gets_its_own_folder(self) -> None:
        window = self._named_window()
        with tempfile.TemporaryDirectory() as parent:
            first, _w, _s = window.export_package(Path(parent))
            second, _w, _s = window.export_package(Path(parent))

            self.assertNotEqual(first, second)
            self.assertEqual(len(list(Path(parent).iterdir())), 2)

    def test_export_click_asks_for_a_folder_and_reports_what_was_saved(self) -> None:
        window = self._named_window()
        with tempfile.TemporaryDirectory() as parent:
            with (
                patch(
                    "gui.main_window_export.QFileDialog.getExistingDirectory", return_value=parent
                ),
                patch("gui.main_window_export.QMessageBox.exec", return_value=0) as shown,
                patch.object(window._persistence, "remember_results_export_dir") as remembered,
            ):
                window._export_btn.click()

            shown.assert_called_once()
            remembered.assert_called_once()
            folders = list(Path(parent).iterdir())
            self.assertEqual(len(folders), 1)
            self.assertTrue((folders[0] / "methods.txt").exists())

    def test_export_with_nothing_open_says_so(self) -> None:
        window = self._open()
        with (
            patch("gui.main_window_export.QFileDialog.getExistingDirectory") as chooser,
            patch("gui.localization.QMessageBox.information") as information,
        ):
            window._on_export_requested()

        chooser.assert_not_called()
        information.assert_called_once()


if __name__ == "__main__":
    unittest.main()
