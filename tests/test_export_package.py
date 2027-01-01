"""One Export: the folder it writes, and the text that goes with the numbers."""
from __future__ import annotations

import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd
from PySide6.QtCore import QSize
from PySide6.QtGui import QImage
from PySide6.QtPdf import QPdfDocument
from PySide6.QtWidgets import QPushButton

from core.report_text import (
    before_you_submit, chart_facts, figure_legend, join_names, lanes_are_named,
    methods_document, methods_paragraph,
)
from gui.main_window_export import _raw_file_prefix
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
        self.assertIn("A straight baseline was drawn under the band", text)
        self.assertIn("band intensity of pERK was divided by the band intensity of GAPDH", text)
        self.assertIn("relative to the mean ratio of Ctrl", text)
        self.assertIn("mean ± SD of 3 replicates", text)
        self.assertIn("No quantified band contained saturated pixels.", text)

    def test_methods_say_where_the_software_is_published(self) -> None:
        address = "https://github.com/ruofanwang1216/WB-Analyzer-Pro"
        text = methods_paragraph(_info(software_url=address))
        self.assertIn(f"quantified with WB Analyzer Pro 0.4.0 ({address}) on", text)
        self.assertIn("quantified with WB Analyzer Pro 0.4.0 on", methods_paragraph(_info()))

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
        self.assertIn("pERK/GAPDH band intensity ratio relative to Ctrl (mean ± SD, n = 3 replicates)", text)
        self.assertIn("Supplementary Fig. S1 (uncropped_blots_labeled.pdf)", text)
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
        text = methods_document(_info(), [("densitometry_results.xlsx", "data"), ("methods.txt", "this file")])

        self.assertIn("a.tif: display range 100–40000, gamma 1.00", text)
        self.assertIn("- densitometry_results.xlsx: data", text)
        self.assertLess(text.index("METHODS"), text.index("FIGURE LEGEND"))

    def test_small_helpers(self) -> None:
        self.assertEqual(join_names(["a", "b", "c"]), "a, b and c")
        self.assertEqual(join_names(["a"]), "a")
        self.assertFalse(lanes_are_named(["Group A", "Group B"]))
        self.assertTrue(lanes_are_named(["Group A", "Drug"]))


def _chart(groups: list[tuple[str, int]], **changes) -> dict:
    """The numbers of one chart as the export hands them to the text: (group, n) pairs."""
    control = next((name for name, count in groups if count), None)
    entry = {
        "protein": "pERK",
        "values_from": "the images (the table follows the boxes)",
        "typed_over": [],
        "control_group": control,
        "control_group_is": "automatic: the first group with a valid ratio",
        "control_group_note": None,
        "summary": [
            {"group": name, "n": count, "mean": 1.0 if count else None} for name, count in groups
        ],
    }
    entry.update(changes)
    return entry


class ChartFactsInTheTextTests(unittest.TestCase):
    """The text states the n, the control group and the typed values of the chart itself."""

    def test_n_counts_the_valid_ratios_not_the_band_rows(self) -> None:
        # Four band rows of the target; one loading box holds no band, so no group has four ratios.
        info = _info(replicates=4, chart=[_chart([("Ctrl", 3), ("Drug", 3)])])

        self.assertIn("mean ± SD of 3 replicates.", methods_paragraph(info))
        self.assertIn("(mean ± SD, n = 3 replicates)", figure_legend(info))

    def test_groups_with_different_n_are_said_to_differ(self) -> None:
        info = _info(replicates=4, chart=[_chart([("Ctrl", 3), ("Drug", 3), ("KO", 2)])])

        methods = methods_paragraph(info)
        self.assertIn(
            "mean ± SD of 2 to 3 replicates, depending on the group (the workbook gives the n "
            "of each group, table Chart summary per group).", methods,
        )
        self.assertNotIn("of 4 replicates", methods)
        self.assertIn("(mean ± SD, n = 2 to 3 replicates per group)", figure_legend(info))
        self.assertTrue(any("Fewer than three" in note for note in before_you_submit(info)))

    def test_a_group_of_one_is_said_to_have_no_error_bar(self) -> None:
        info = _info(chart=[_chart([("Ctrl", 3), ("Drug", 1)])])

        self.assertIn("a group with one replicate has no error bar", methods_paragraph(info))

    def test_a_group_without_a_valid_ratio_is_named(self) -> None:
        info = _info(chart=[_chart([("Ctrl", 3), ("Drug", 0), ("KO", 3)])])

        methods = methods_paragraph(info)
        self.assertIn("mean ± SD of 3 replicates.", methods)       # of the groups that have any
        self.assertIn(
            "No valid ratio was obtained for Drug: no mean is given for such a group, and the "
            "chart shows NA in its place.", methods,
        )
        self.assertIn(
            "NA marks a group for which no valid ratio was obtained (Drug).", figure_legend(info)
        )

    def test_a_control_group_that_is_not_the_first_is_explained(self) -> None:
        note = "No valid ratio in Ctrl: Drug, the first group that has one, is the control group."
        info = _info(chart=[_chart([("Ctrl", 0), ("Drug", 3)], control_group_note=note)])

        methods = methods_paragraph(info)
        self.assertIn("relative to the mean ratio of Drug.", methods)   # not info["baseline"]
        self.assertIn(note, methods)
        self.assertIn("ratio relative to Drug (", figure_legend(info))

    def test_each_protein_is_named_with_its_own_control_group(self) -> None:
        info = _info(targets=["pERK", "ERK"], chart=[
            _chart([("Ctrl", 3), ("Drug", 3)]),
            _chart([("Ctrl", 0), ("Drug", 3)], protein="ERK"),
        ])

        self.assertIn(
            "the control group of each protein (pERK: Ctrl; ERK: Drug)", methods_paragraph(info)
        )
        self.assertIn("No valid ratio was obtained for Ctrl (ERK)", methods_paragraph(info))

    def test_values_typed_over_measured_ones_are_disclosed(self) -> None:
        typed = [{"replicate": 1, "group": "Drug", "row": "target", "measured": 20.5, "used": 50.0}]
        info = _info(chart=[_chart([("Ctrl", 3), ("Drug", 3)], typed_over=typed)])

        self.assertIn(
            "1 value of the data table was typed over the measured value and used for the chart "
            "and the workbook", methods_paragraph(info),
        )
        self.assertNotIn("typed", methods_paragraph(_info(chart=[_chart([("Ctrl", 3)])])))
        rows = dict(chart_facts(info["chart"]))
        self.assertEqual(
            rows["Typed over"], "Replicate 1, Drug, target: measured 20.5, used 50.0"
        )
        self.assertIn("typed over the measured value", rows["Values typed by hand"])

    def test_a_table_typed_by_hand_is_disclosed(self) -> None:
        info = _info(chart=[_chart(
            [("Ctrl", 3), ("Drug", 3)],
            values_from="typed by hand (the table does not follow the images)",
        )])

        self.assertIn(
            "The values of the data table were typed by hand", methods_paragraph(info)
        )

    def test_the_workbook_method_sheet_names_control_group_and_empty_groups(self) -> None:
        note = "No valid ratio in Ctrl: Drug, the first group that has one, is the control group."
        rows = dict(chart_facts([
            _chart([("Ctrl", 0), ("Drug", 3)], control_group_note=note),
        ]))

        self.assertEqual(
            rows["Control group"],
            f"Drug (automatic: the first group with a valid ratio). {note}",
        )
        self.assertTrue(rows["Groups without a valid ratio"].startswith("Ctrl: no replicate"))
        self.assertNotIn("Values typed by hand", rows)
        self.assertEqual(chart_facts([]), [])

    def test_the_checklist_says_what_the_n_counts(self) -> None:
        notes = before_you_submit(_info())

        self.assertTrue(any(
            "counts the band rows that gave a valid ratio" in note
            and "independent experiments, separate membranes or several exposures" in note
            for note in notes
        ))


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
                ["densitometry_results.xlsx", "densitometry_figures/",
                 "uncropped_blots_labeled.pdf", "uncropped_blots_unlabeled.pdf", "raw_blots/", f"{folder.name}.wbexp",
                 "analysis_record.json", "methods.txt"],
            )
            for name in names:
                if name.endswith("/"):
                    # A folder: Windows gives it the size 0, so its files are looked at.
                    held = [path for path in (folder / name).iterdir() if path.is_file()]
                    self.assertTrue(held, name)
                    for path in held:
                        self.assertGreater(path.stat().st_size, 0, f"{name}{path.name}")
                else:
                    self.assertGreater((folder / name).stat().st_size, 0, name)
            self.assertEqual(len(skipped), 1)
            self.assertIn("Blot figure", skipped[0])

            sheets = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name=None)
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
            self.assertIn("band intensity of pERK was divided by the band intensity of GAPDH", methods)
            self.assertIn("uncropped_blots_labeled.pdf", methods)
            self.assertIn("blot1.tif: display range", methods)

    def test_record_names_the_build_the_libraries_and_how_the_boxes_were_found(self) -> None:
        window = self._named_window()
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            sheets = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name=None)

        software = record["software"]
        self.assertIn("build", software)
        self.assertIn("numpy", software["libraries"])
        self.assertIn("python", software["libraries"])
        self.assertTrue(software["system"])
        self.assertEqual(record["settings"]["band_seen_contrast"], 2.0)
        self.assertIn("strips_differ_at_noise", record["settings"])
        self.assertEqual(record["ratios_left_empty"], [])

        image = record["images"][0]
        self.assertEqual(image["pixel_type"], "uint16")
        self.assertEqual(len(image["size_px"]), 2)
        self.assertEqual(image["acquisition"], {})          # a TIFF carries none
        detection = image["detection"]
        self.assertEqual(detection["lanes"], 6)
        self.assertIn(detection["lanes_from"], ("estimated", "set"))
        self.assertEqual(detection["boxes_from"], "Detect Band on the whole image")
        self.assertEqual(detection["bands"], "bright on dark")
        box = image["band_rows"][0]["boxes"][0]
        self.assertTrue(box["background_from"].startswith("lane profile: "))
        self.assertEqual(len(box["baseline_rows"]), 2)
        self.assertEqual(record["background_method"], "profile")
        self.assertIs(box["box_cuts_band"], False)

        method = dict(zip(sheets["Method"]["Item"], sheets["Method"]["Value"]))
        self.assertIn("numpy", method["Libraries"])
        self.assertIn("Background from", method)
        self.assertIn("Box cuts band", sheets["Band measurements"].columns)
        # How far each band intensity depends on where its box was drawn.
        bands = sheets["Band measurements"]
        self.assertIn("Band intensity low / high", method)
        self.assertTrue((bands["Band intensity low"] <= bands["Band intensity (net volume)"]).all())
        self.assertTrue((bands["Band intensity (net volume)"] <= bands["Band intensity high"]).all())
        self.assertIn("Band intensity range (±%)", bands.columns)
        self.assertEqual(box["net_volume_range"], [bands["Band intensity low"][0], bands["Band intensity high"][0]])
        self.assertEqual(record["settings"]["net_volume_range_shift_px"], 2)
        self.assertIn("Background from", sheets["Band measurements"].columns)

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

    @staticmethod
    def _pdf_pages(path: Path) -> list[tuple[str, int]]:
        """Per page: its letters (without gaps), and how many of its dots are red."""
        document = QPdfDocument()
        document.load(str(path))
        pages = []
        for number in range(document.pageCount()):
            size = document.pagePointSize(number)
            drawn = document.render(number, QSize(int(size.width() * 2), int(size.height() * 2)))
            drawn = drawn.convertToFormat(QImage.Format.Format_RGBA8888)
            dots = np.frombuffer(drawn.constBits(), dtype=np.uint8).reshape(
                drawn.height(), drawn.bytesPerLine()
            )[:, : drawn.width() * 4].reshape(drawn.height(), drawn.width(), 4).astype(int)
            red = (dots[..., 0] > 150) & (dots[..., 1] < 80) & (dots[..., 3] > 200)
            pages.append(("".join(document.getAllText(number).text().split()), int(red.sum())))
        document.close()
        return pages

    def _figure_of_two_blots_one_closed(self):
        """Strips of two blots are in the figure; the second, flipped, is then closed."""
        window = self._open(self._two_row_blot(), self._two_row_blot())
        first, second = window._loaded_slot_indices()
        window._set_active_slot(second)
        window._on_flip_image_requested(vertical=False)
        self._pump(0.2)
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window
        figure._on_use_measured_bands()
        self._pump(0.3)
        closed = window._slot_states[second]["path"]
        self.assertIn(closed, [crop["image_path"] for crop in figure.figure_crops()])
        shown = window._image_panels[second].canvas.current_display_pixels()
        window._on_panel_remove_requested(second)
        self._pump(0.2)
        return window, closed, shown

    def test_the_uncropped_blots_come_with_and_without_the_regions_marked(self) -> None:
        window = self._named_window()
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            labeled = self._pdf_pages(folder / "uncropped_blots_labeled.pdf")
            plain = self._pdf_pages(folder / "uncropped_blots_unlabeled.pdf")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")

        self.assertEqual((len(labeled), len(plain)), (1, 1))
        self.assertIn("GAPDH", labeled[0][0])
        self.assertGreater(labeled[0][1], 100)
        # Below the blot: the proteins and what the outlines are, nothing else.
        self.assertIn("pERK,GAPDH.Redoutlines:themeasuredbandrows.", labeled[0][0])
        for private in ("blot1", "display", "gamma"):
            self.assertNotIn(private, labeled[0][0])
        self.assertEqual(plain[0], ("", 0))
        self.assertIn("Page 1 (pERK, GAPDH): blot1.tif: display range", methods)

    def test_every_outlined_region_is_named_as_the_figure_names_it(self) -> None:
        """Skye, Dec 31 2026: one row read "IB: MAP3K2me2/3", "IB: Protein 1", "IB: Protein 1".

        Time points stand side by side and share the label column of the
        first; the time point of a strip stands above it.
        """
        window = self._named_window()
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window
        figure._on_use_measured_bands()
        self._pump(0.3)
        project = figure._project
        first = project.panels[0]
        first.blot_slots[0].label = "IB:  pERK"
        project.panels = [first, copy.deepcopy(first), copy.deepcopy(first)]
        for panel, heading in zip(project.panels, ("4h", "8h", "24h")):
            lanes = len(panel.condition_table.headers)
            panel.condition_table.rows = [
                ["__groups__", f"1-{lanes}", heading], ["", *["+"] * lanes]
            ]
        for panel in project.panels[1:]:
            for number, slot in enumerate(panel.blot_slots, start=1):
                slot.label = f"IB: Protein {number}"
        project.global_layout.panel_layout = "horizontal"
        project.global_layout.share_ib_labels = True
        figure._recompute_and_refresh()

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            labeled = self._pdf_pages(folder / "uncropped_blots_labeled.pdf")
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
        text = labeled[0][0]
        self.assertNotIn("Protein1", text)
        for tag in ("IB:pERK(4h)", "IB:pERK(8h)", "IB:pERK(24h)", "GAPDH(24h)"):
            self.assertIn(tag, text)
        self.assertIn("IB:pERK(4h,8h,24h),GAPDH(4h,8h,24h).Redoutlines:", text)
        self.assertIn("Page 1 (IB: pERK (4h, 8h, 24h), GAPDH (4h, 8h, 24h)): blot1.tif", methods)
        self.assertEqual(record["figure_crops"][2]["headings"], ["8h"])
        self.assertEqual(record["figure_crops"][2]["label"], "IB:  pERK")

        # A heading taken off the figure names nothing; a panel's own labels do when not shared.
        key = (1, None, None, 0, 2, "condition_cell")
        figure._canvas._hidden_text_keys.add(key)
        project.global_layout.share_ib_labels = False
        crops = figure.figure_crops()
        self.assertEqual((crops[2]["label"], crops[2]["headings"]), ("IB: Protein 1", []))
        project.panels[0].condition_table.rows.insert(
            0, ["__cross_groups__", "0:1-1:1", "HEK293", "2:1-2:1", "HeLa"]
        )
        self.assertEqual(project.panel_headings(0), ["HEK293", "4h"])
        self.assertEqual(project.panel_headings(2), ["HeLa", "24h"])

    def test_the_imported_files_go_into_the_package_unchanged(self) -> None:
        window = self._named_window()
        source = Path(self._rows(window)[0].image_key)
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = window.export_package(Path(parent))
            copies = sorted((folder / "raw_blots").iterdir())
            self.assertEqual([copy.name for copy in copies], ["pERK, GAPDH - blot1.tif"])
            self.assertEqual(copies[0].read_bytes(), source.read_bytes())
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            without, written, _skipped = window.export_package(Path(parent), raw_files=False)
            self.assertFalse((without / "raw_blots").exists())
            self.assertNotIn("raw_blots/", [name for name, _what in written])
        self.assertEqual(record["raw_files"][0]["file"], "raw_blots/pERK, GAPDH - blot1.tif")
        self.assertEqual(record["raw_files"][0]["path"], str(source))
        self.assertEqual(record["raw_files"][0]["sha256"], record["images"][0]["sha256"])

    def test_a_closed_blot_of_the_figure_is_in_the_package_as_its_strip_shows_it(self) -> None:
        """Skye, Dec 31 2026: a figure of 13 blots is filled four windows at a time."""
        window, closed, shown = self._figure_of_two_blots_one_closed()
        blots, missing = window._export_blots(window._export_info())
        self.assertEqual(missing, [])
        self.assertEqual([blot["open"] for blot in blots], [True, False])
        self.assertTrue(all(blot["regions"] for blot in blots))
        # Turned and toned exactly as the window showed it before it was closed.
        self.assertTrue(blots[1]["info"]["flip_x"])
        image = blots[1]["image"]
        dots = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(
            image.height(), image.bytesPerLine()
        )[:, : image.width()]
        np.testing.assert_array_equal(dots, shown)

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, skipped = window.export_package(Path(parent))
            pages = self._pdf_pages(folder / "uncropped_blots_labeled.pdf")
            names = sorted(path.name for path in (folder / "raw_blots").iterdir())
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertEqual(skipped, [])
        self.assertEqual(len(pages), 2)
        self.assertIn("Redoutlines:theregionsshowninthefigure.", pages[1][0])
        self.assertGreater(pages[1][1], 100)
        self.assertEqual(len(names), 2)
        self.assertTrue(names[0].endswith(" - blot1.tif"), names)
        self.assertTrue(names[1].endswith(" - blot2.tif"), names)
        self.assertEqual([image["file"] for image in record["images"]], ["blot1.tif"])
        self.assertEqual([image["path"] for image in record["figure_images"]], [closed])
        self.assertRegex(methods, r"Page 1 .*blot1\.tif: display range")
        self.assertRegex(methods, r"Page 2 .*blot2\.tif: display range.*flipped horizontally")

        Path(closed).unlink()
        with tempfile.TemporaryDirectory() as parent:
            folder, _written, skipped = window.export_package(Path(parent))
            names = [path.name for path in (folder / "raw_blots").iterdir()]
        self.assertEqual(len(names), 1)
        self.assertTrue(names[0].endswith(" - blot1.tif"), names)
        # Neither the whole blot nor an experiment that holds it can be written.
        self.assertEqual(len(skipped), 2)
        self.assertIn("blot2.tif", skipped[0])
        self.assertIn(".wbexp: blot2.tif is no longer where", skipped[1])

    def test_the_raw_files_are_the_documents_not_their_converted_copies(self) -> None:
        window = self._named_window()
        with tempfile.TemporaryDirectory() as parent:
            parent = Path(parent)
            scans = []
            for day in ("mon", "tue"):
                scan = parent / day / "GAPDH.scn"
                scan.parent.mkdir()
                scan.write_bytes(f"scan of {day}".encode())
                tiff = parent / f"{day}.tif"
                window._converted_documents[str(scan)] = {
                    "source": scan, "tiffs": [tiff], "display_tiff": tiff,
                }
                scans.append((scan, tiff))
            # Taking a blot off Uploaded Files does not lose where it came from.
            window._remove_uploaded_file_entry(str(scans[0][0]))
            blots = [
                {"info": {"source": str(window._source_file_for(tiff))}, "proteins": proteins}
                for (_scan, tiff), proteins in zip(
                    [*scans, scans[0]],
                    [{"IB: MAP3K2me2/3": ["4h", "8h"]},
                     {"IB: MAP3K2me2/3": ["4h", "8h"], "IB: GAPDH": []},
                     {"IB: GAPDH": []}],
                )
            ]
            copied, missing = window._copy_raw_blots(parent / "raw_blots", blots)
            contents = {
                path.name: path.read_bytes() for path in (parent / "raw_blots").iterdir()
            }
        self.assertEqual(missing, [])
        self.assertEqual(len(copied), 2)
        self.assertEqual(
            contents, {
                "MAP3K2me2-3 (4h, 8h), GAPDH - GAPDH.scn": b"scan of mon",
                "MAP3K2me2-3 (4h, 8h), GAPDH - GAPDH (2).scn": b"scan of tue",
            }
        )

    def test_the_prefix_of_a_raw_file_is_a_safe_and_short_part_of_a_file_name(self) -> None:
        self.assertEqual(_raw_file_prefix([]), "")
        self.assertEqual(
            _raw_file_prefix(["IB: MAP3K2 (48h)", 'IB:p"53"?']), "MAP3K2 (48h), p-53-- - "
        )
        long = _raw_file_prefix([f"IB: Protein {number} (4h, 8h, 24h)" for number in range(9)])
        self.assertLess(len(long), 90)
        self.assertTrue(long.endswith("... - "))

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
        # The rows of one blot are cut from the same columns, from the first box
        # of any row to the last box of any row plus the H margin: the strips
        # have one scale and their lanes stand under each other.
        lefts = [m["box_x"] for row in rows for m in row.measurements]
        rights = [m["box_x"] + m["box_width"] for row in rows for m in row.measurements]
        for slot, row in zip(panel.blot_slots, rows):
            crop = slot.fit_box
            ys = [m["box_y"] for m in row.measurements]
            box_h = row.measurements[0]["box_height"]
            self.assertAlmostEqual(crop.x, min(lefts) - margin)
            self.assertAlmostEqual(crop.x + crop.w, max(rights) + margin)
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
                    "gui.main_window_export.QFileDialog.getSaveFileName",
                    return_value=(str(Path(parent) / "MEK rep 1"), ""),
                ),
                patch("gui.main_window_export.QMessageBox.exec", return_value=0) as shown,
                patch.object(window._persistence, "remember_results_export_dir") as remembered,
                patch.object(window._persistence, "remember_experiment") as listed,
            ):
                window._export_btn.click()
                window._export_btn.click()

            self.assertEqual(shown.call_count, 2)
            remembered.assert_called_with(Path(parent))
            # The name that was typed; the second export replaces nothing.
            folders = sorted(path.name for path in Path(parent).iterdir())
            self.assertEqual(folders, ["MEK rep 1", "MEK rep 1 (2)"])
            for name in folders:
                self.assertTrue((Path(parent) / name / "methods.txt").exists())
                self.assertTrue((Path(parent) / name / f"{name}.wbexp").exists())
            listed.assert_called_with(Path(parent) / "MEK rep 1 (2)" / "MEK rep 1 (2).wbexp")

    def test_the_suggested_name_is_that_of_the_experiment(self) -> None:
        window = self._named_window()
        self.assertTrue(window._suggested_export_name().startswith("WB export "))
        with tempfile.TemporaryDirectory() as parent:
            window.save_experiment(Path(parent) / "MEK time course")
            self.assertEqual(window._suggested_export_name(), "MEK time course")

    def test_export_with_nothing_open_says_so(self) -> None:
        window = self._open()
        with (
            patch("gui.main_window_export.QFileDialog.getSaveFileName") as chooser,
            patch("gui.localization.QMessageBox.information") as information,
        ):
            window._on_export_requested()

        chooser.assert_not_called()
        information.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class FigureAndItsPptxTests(FlowCase):
    """What the figure shows on screen is what its PPTX holds."""

    def _figure(self):
        window = self._open(self._two_row_blot())
        key = self._rows(window)[0].key[0]
        window._on_quant_row_name_changed(key, 1, "pERK")
        window._on_quant_row_name_changed(key, 2, "Vinculin")
        window._open_layout_workspace()
        self._pump(0.3)
        figure = window._figure_mode_window
        figure._measured_btn.click()
        self._pump(0.5)
        return figure

    @staticmethod
    def _type(figure, key: tuple, text: str) -> None:
        """Type a text on the figure, the way a double-click and typing does."""
        item = figure._canvas._text_items[key]
        item.setPlainText(text)
        figure._canvas._handle_text_edit(item.source_ref, text)

    def _make_crops_end_between_pixels(self, figure) -> None:
        # A crop box as the equal strip heights leave it: not on a pixel edge.
        from core.figure_project import ImageBBox
        from core.layout_engine import scene_to_pt

        for index, (slot, extra) in enumerate(zip(figure._project.panels[0].blot_slots, (0.6, 0.3))):
            box = slot.bounding_box
            frame = figure._canvas._blot_frames[(0, index, None, None, None, "blot")]
            width_pt = scene_to_pt(frame.rect().width())
            slot.bounding_box = ImageBBox(box.x + 0.25, box.y - extra / 2, box.w - 0.5, box.h + extra)
            slot.display_height_pt = width_pt * slot.bounding_box.h / slot.bounding_box.w
        figure._recompute_and_refresh()
        self._pump(0.2)

    def _assert_strips_fill_their_frames(self, figure) -> None:
        from gui.figure_canvas import _BlotPixmapItem

        canvas = figure._canvas
        self.assertTrue(canvas._blot_frames)
        for key, frame in canvas._blot_frames.items():
            strip = next(
                item for item in canvas._blot_content_items[key]
                if isinstance(item, _BlotPixmapItem)
            )
            shown = strip.mapRectToScene(strip.view_rect())
            wanted = frame.mapRectToScene(frame.rect())
            for edge in ("left", "right", "top", "bottom"):
                self.assertAlmostEqual(
                    getattr(shown, edge)(), getattr(wanted, edge)(), delta=0.05,
                    msg=f"{edge} edge of strip {key[1] + 1}",
                )

    def _pptx(self, figure, folder: str):
        from pptx import Presentation

        from core.export_engine import PPTXExporter

        path = str(Path(folder) / "figure.pptx")
        PPTXExporter().export(figure._layout_with_annotations(), path)
        shapes = list(Presentation(path).slides[0].shapes)
        texts = [s.text_frame.text for s in shapes if s.has_text_frame and s.text_frame.text]
        pictures = [s for s in shapes if s.shape_type == 13]
        return texts, pictures

    def test_texts_typed_on_the_figure_are_the_texts_in_the_pptx(self) -> None:
        figure = self._figure()
        figure._apply_condition_templates_to_panels(
            [(0, 6, 1, [[(1, 2), (3, 4), (5, 6)], [(1, 6)]])]
        )
        self._pump(0.3)
        cell = "condition_cell"
        self._type(figure, (0, None, None, 0, 3, cell), "DMS114")
        for column, name in ((2, "4h"), (4, "8h"), (6, "24h")):
            self._type(figure, (0, None, None, 1, column, cell), name)
        for column in range(1, 7):
            self._type(figure, (0, None, None, 2, column, cell), ("ctrl", "C1")[column % 2])
        self._type(figure, (0, 1, None, None, None, "label"), "IB: Vinculin")

        wanted = {"DMS114", "4h", "8h", "24h", "ctrl", "C1", "IB: Vinculin"}
        exported = {item.text for item in figure._layout_with_annotations().items if item.text}
        self.assertLessEqual(wanted, exported)
        self.assertFalse({"Group 1", "Group 2", "Group 3", "+", "-"} & exported)
        with tempfile.TemporaryDirectory() as folder:
            texts, _pictures = self._pptx(figure, folder)
        self.assertLessEqual(wanted, set(texts))
        self.assertFalse({"Group 1", "Group 2", "Group 3", "+", "-"} & set(texts))

    def test_a_text_still_being_typed_is_exported_as_it_stands(self) -> None:
        figure = self._figure()
        item = figure._canvas._text_items[(0, 0, None, None, None, "label")]
        item.setPlainText("IB: pERK1/2")          # typed, focus still in the text

        exported = {entry.text for entry in figure._layout_with_annotations().items}

        self.assertIn("IB: pERK1/2", exported)

    def test_every_strip_fills_its_frame_on_screen_and_in_the_pptx(self) -> None:
        figure = self._figure()
        self._make_crops_end_between_pixels(figure)

        self._assert_strips_fill_their_frames(figure)
        with tempfile.TemporaryDirectory() as folder:
            _texts, pictures = self._pptx(figure, folder)
        self.assertEqual(len(pictures), 2)
        first, second = pictures
        # Same left edge and same width (within 0.01 pt; lengths are in EMU):
        # no strip stands short of the others.
        self.assertLessEqual(abs(first.left - second.left), 127)
        self.assertLessEqual(abs(first.width - second.width), 127)
        # Nothing is stretched: each picture shows its crop box in proportion.
        for picture, slot in zip(pictures, figure._project.panels[0].blot_slots):
            box = slot.bounding_box
            self.assertAlmostEqual(picture.width / picture.height, box.w / box.h, places=2)
            self.assertGreater(picture.crop_top + picture.crop_bottom, 0.0)

    def test_a_saved_blot_file_shows_and_exports_the_same_strips(self) -> None:
        import gui.figure_mode_window as figure_module

        figure = self._figure()
        self._make_crops_end_between_pixels(figure)
        old_dir = figure_module.USER_BLOT_FILES_DIR
        try:
            with tempfile.TemporaryDirectory() as parent:
                figure_module.USER_BLOT_FILES_DIR = Path(parent) / "blot_files"
                figure._write_blot_file("blot_fill", "Fill")
                figure._active_blot_file_id = "blot_fill"
                figure._write_blot_file("blot_fill", "Fill")      # saved again: unchanged
                figure._on_reset_figure()
                figure._load_blot_file("blot_fill")
                self._pump(0.3)

                slots = figure._project.panels[0].blot_slots
                self.assertTrue(all(slot.saved_preview_path for slot in slots))
                self.assertTrue(all(slot.saved_preview_view for slot in slots))
                self._assert_strips_fill_their_frames(figure)
                _texts, pictures = self._pptx(figure, parent)
                self.assertLessEqual(abs(pictures[0].width - pictures[1].width), 127)
        finally:
            figure_module.USER_BLOT_FILES_DIR = old_dir

    def test_a_blot_file_saved_by_an_older_version_fills_its_frames_when_opened(self) -> None:
        import gui.figure_mode_window as figure_module
        from core.export_engine import _crop_qimage

        figure = self._figure()
        self._make_crops_end_between_pixels(figure)
        old_dir = figure_module.USER_BLOT_FILES_DIR
        try:
            with tempfile.TemporaryDirectory() as parent:
                figure_module.USER_BLOT_FILES_DIR = Path(parent) / "blot_files"
                figure._write_blot_file("blot_old", "Old")
                # Older versions saved each strip rounded to whole pixels.
                path = figure_module.USER_BLOT_FILES_DIR / "blot_old.json"
                data = json.loads(path.read_text(encoding="utf-8"))
                for blot in data["project"]["panels"][0]["blot_slots"]:
                    del blot["saved_preview_view"]
                    rounded = _crop_qimage(
                        blot["source_image_path"], blot["bounding_box"],
                        blot["image_transform"], geometry_transform=blot["geometry_transform"],
                    )
                    self.assertTrue(rounded.save(blot["saved_preview_path"], "PNG"))
                path.write_text(json.dumps(data), encoding="utf-8")
                figure._on_reset_figure()

                figure._load_blot_file("blot_old")
                self._pump(0.3)

                self._assert_strips_fill_their_frames(figure)
        finally:
            figure_module.USER_BLOT_FILES_DIR = old_dir
