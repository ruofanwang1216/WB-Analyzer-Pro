"""The densitometry workbook: one sheet per densitometry, ready for GraphPad Prism.

Skye, Dec 31 2026: the results file is about the densitometry; every value
says which file and which band row it comes from; the groups say which lane
they are ("Lane 1 (Group A)" until renamed); the tables can be pasted into
Prism as they are; each densitometry has its own sheet with its chart and
its blots, also when its blots were measured earlier and then closed.
"""
from __future__ import annotations

import json
import tempfile
import time
import unittest
from pathlib import Path
from xml.etree import ElementTree

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from PIL import Image
from PySide6.QtCore import QRectF

from core.densitometry_workbook import (
    group_headers, name_sheets, replicate_label, row_source, section_files, section_keys, write_workbook,
)
from core.experiment_file import read_manifest
from core.prism_file import write_prism_file
from test_lane_auto_detect import _synthetic_blot
from test_quantify_flow import AMPLITUDES, CENTRES, FlowCase


def _section(**changes) -> dict:
    section = {
        "protein": "pERK", "protein_id": "target:perk", "divided": True, "divided_by": "GAPDH",
        "groups": ["Group A", "EGF"],
        "replicates": [
            {"target": {"file": "a.scn", "row": 1, "name": "pERK"},
             "divided_by": {"file": "a.scn", "row": 2, "name": "GAPDH"}},
            {"target": {"file": "b.scn", "row": 1, "name": "pERK"},
             "divided_by": {"file": "c.scn", "row": 3, "name": "GAPDH"}},
        ],
        "target": [[10.0, 20.0], [12.0, None]],
        "divided_by_values": [[5.0, 5.0], [6.0, 6.0]],
        "ratio": [[2.0, 4.0], [2.0, None]],
        "chart_values": [[1.0, 2.0], [1.0, None]],
        "chart_shows_text": "Ratio ÷ mean ratio of the control group (Group A)",
        "control_group": "Group A",
        "summary": [{"group": "Group A", "mean": 1.0, "sd": 0.0, "sem": 0.0, "n": 2},
                    {"group": "EGF", "mean": 2.0, "n": 1}],
        "value_name": "Band intensity (net volume)",
        "blots": [],
    }
    section.update(changes)
    return section


def _cells(sheet) -> list[list]:
    return [list(row) for row in sheet.iter_rows(values_only=True)]


def _block(sheet, title_start: str) -> list[list]:
    """The rows of the table under the heading that starts with ``title_start``."""
    rows = _cells(sheet)
    start = next(i for i, row in enumerate(rows) if str(row[0] or "").startswith(title_start))
    block = []
    for row in rows[start + 1:]:
        if row[0] is None:
            break
        block.append(row)
    return block


def sheet_table(path, title_start: str, sheet: str | None = None) -> pd.DataFrame:
    """A table of a densitometry sheet (the first sheet by default), as a data frame."""
    book = load_workbook(path)
    try:
        block = _block(book[sheet] if sheet else book.worksheets[0], title_start)
    finally:
        book.close()
    header = [name for name in block[0] if name is not None]
    return pd.DataFrame([row[: len(header)] for row in block[1:]], columns=header)


class WorkbookLayoutTests(unittest.TestCase):
    def test_a_group_left_at_its_default_name_says_its_lane(self) -> None:
        self.assertEqual(
            group_headers(["Group A", "EGF 5 min", "Group C", ""]),
            ["Lane 1 (Group A)", "EGF 5 min", "Lane 3 (Group C)", "Lane 4 (Group D)"],
        )
        # "Group A" in another lane is a name the user gave.
        self.assertEqual(group_headers(["Group B", "Group A"]), ["Group B", "Group A"])

    def test_a_replicate_names_its_file_and_band_rows(self) -> None:
        section = _section()
        self.assertEqual(replicate_label(1, section["replicates"][0]), "Rep 1: a.scn row 1 ÷ row 2")
        self.assertEqual(
            replicate_label(2, section["replicates"][1]), "Rep 2: b.scn row 1 ÷ c.scn row 3"
        )
        self.assertEqual(replicate_label(3, {"target": {"file": "d.tif", "row": 2}}),
                         "Rep 3: d.tif row 2")
        self.assertEqual(row_source({"file": "a.scn", "row": 2, "name": "GAPDH"}),
                         "a.scn, row 2 (GAPDH)")
        self.assertEqual(section_files(section), ["a.scn", "b.scn", "c.scn"])

    def test_the_prism_file_holds_every_table(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "densitometry.pzfx"
            count = write_prism_file(path, name_sheets([_section(), _section(protein="A<B|/C")]))
            root = ElementTree.parse(path).getroot()

        name = {"p": "http://graphpad.com/prism/Prism.htm"}
        tables = root.findall("p:Table", name)
        self.assertEqual((count, len(tables)), (8, 8))
        self.assertEqual(
            [table.find("p:Title", name).text for table in tables[:5]],
            ["pERK: chart values", "pERK: pERK intensity", "pERK: GAPDH intensity", "pERK: ratio",
             "A-B--C: chart values"],
        )
        self.assertEqual({table.get("TableType") for table in tables}, {"OneWay"})
        chart = tables[0]
        self.assertEqual(
            [d.text for d in chart.findall("p:RowTitlesColumn/p:Subcolumn/p:d", name)],
            ["Rep 1: a.scn row 1 ÷ row 2", "Rep 2: b.scn row 1 ÷ c.scn row 3"],
        )
        columns = chart.findall("p:YColumn", name)
        self.assertEqual([c.find("p:Title", name).text for c in columns], ["Lane 1 (Group A)", "EGF"])
        self.assertEqual(
            [[d.text for d in c.findall("p:Subcolumn/p:d", name)] for c in columns],
            [["1.0", "1.0"], ["2.0", None]],      # not measured: an empty cell, not 0
        )
        references = root.findall("p:TableSequence/p:Ref", name)
        self.assertEqual([r.get("ID") for r in references], [table.get("ID") for table in tables])

    def test_each_table_is_a_prism_column_table(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "densitometry_results.xlsx"
            names = write_workbook(path, [_section()], {})
            book = load_workbook(path)

        self.assertEqual(names, ["pERK"])
        self.assertEqual(book.sheetnames, ["pERK"])
        sheet = book["pERK"]
        self.assertEqual(sheet["A1"].value, "Densitometry: pERK ÷ GAPDH")
        chart = _block(sheet, "Chart values")
        self.assertEqual(chart[0], ["Select this table", "Lane 1 (Group A)", "EGF"] + [None] * (len(chart[0]) - 3))
        self.assertEqual(chart[1][:3], ["Rep 1: a.scn row 1 ÷ row 2", 1.0, 2.0])
        self.assertEqual(chart[2][:3], ["Rep 2: b.scn row 1 ÷ c.scn row 3", 1.0, None])
        # One click selects the group names and every value, as they are pasted into Prism.
        link = next(row[0] for row in sheet.iter_rows() if row[0].value == "Select this table")
        self.assertEqual(link.hyperlink.location, f"'pERK'!B{link.row}:C{link.row + 2}")
        self.assertEqual({cell.font.name for row in sheet.iter_rows() for cell in row if cell.value},
                         {"Arial"})
        self.assertEqual(_block(sheet, "Target band intensity")[1][1:3], [10.0, 20.0])
        self.assertEqual(_block(sheet, "Divided by: GAPDH")[2][1:3], [6.0, 6.0])
        self.assertEqual(_block(sheet, "Ratio: pERK ÷ GAPDH")[1][1:3], [2.0, 4.0])
        sources = _block(sheet, "Which blot")
        self.assertEqual(sources[2][:3], ["Rep 2", "b.scn, row 1 (pERK)", "c.scn, row 3 (GAPDH)"])
        summary = _block(sheet, "Chart summary")
        self.assertEqual(summary[1][:2], ["Lane 1 (Group A)", 1.0])
        text = " ".join(str(cell) for row in _cells(sheet) for cell in row if cell)
        self.assertIn("Control group Lane 1 (Group A)", text)
        self.assertIn("GraphPad Prism", text)

    def test_a_target_not_divided_has_no_ratio_table(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "d.xlsx"
            write_workbook(path, [_section(divided=False, divided_by="", ratio=None,
                                           divided_by_values=None)], {})
            sheet = load_workbook(path).active

        titles = [row[0] for row in _cells(sheet) if row[0]]
        self.assertEqual(sheet["A1"].value, "Densitometry: pERK (not divided)")
        self.assertFalse(any(str(title).startswith("Ratio") for title in titles))
        self.assertFalse(any(str(title).startswith("Divided by") for title in titles))

    def test_several_densitometries_get_a_contents_sheet_and_the_rest_comes_after(self) -> None:
        kept = _section(kept=True, measured="2026-12-31 14:00")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "d.xlsx"
            names = write_workbook(
                path, [kept, _section()], {"Band measurements": pd.DataFrame({"Lane": [1, 2]})}
            )
            book = load_workbook(path)
            boxes = pd.read_excel(path, sheet_name="Band measurements")

        self.assertEqual(names, ["pERK", "pERK (2)"])
        self.assertEqual(book.sheetnames, ["Contents", "pERK", "pERK (2)", "Band measurements"])
        contents = _cells(book["Contents"])
        self.assertEqual(contents[4][:3], ["pERK", "pERK ÷ GAPDH", "a.scn, b.scn, c.scn"])
        self.assertIn("kept when its blots were closed", contents[4][4])
        self.assertIn("Kept from blots", book["pERK"]["A2"].value)
        self.assertEqual(list(boxes["Lane"]), [1, 2])


class DensitometryFlowTests(FlowCase):
    """Densitometries of open blots, and of blots measured earlier and closed."""

    def _blot(self, seed: int) -> np.ndarray:
        return _synthetic_blot(CENTRES, AMPLITUDES, rows=(30, 62), seed=seed)

    def _name_rows(self, window) -> None:
        for row in self._rows(window):
            window._on_quant_row_name_changed(
                row.key[0], row.key[1], "pERK" if row.key[1] == 1 else "GAPDH"
            )
        self._pump(0.05)

    def _reopen(self, window, path: str) -> None:
        window._load_converted_tiff_into_viewer(Path(path), clear_results_on_first=False)
        deadline = time.time() + 20
        while time.time() < deadline and (
            window._kept_blots.get(window._blot_key(path)) is not None
        ):
            self._app.processEvents()
            time.sleep(0.01)
        self._pump()

    def _close_and_reopen(self, window, position: int) -> str:
        slot_index = window._loaded_slot_indices()[position]
        path = window._slot_states[slot_index]["path"]
        self._close(window, slot_index)
        self._reopen(window, path)
        return path

    def _change_first_box(self, window, path: str) -> None:
        """The first box of the blot is made two pixels lower, as with a drag of its edge."""
        slot_index = next(
            i for i in window._loaded_slot_indices() if window._slot_states[i]["path"] == path
        )
        canvas = window._image_panels[slot_index].canvas
        changed = window._clone_auto_detections(canvas.get_auto_detections())
        rect = changed[0]["bands"][0]["band_rect"]
        changed[0]["bands"][0]["band_rect"] = QRectF(
            rect.x(), rect.y(), rect.width(), rect.height() - 2
        )
        canvas.set_auto_detect_overlays(changed, quiet_lanes=True)
        window._on_quant_boxes_edited(slot_index, changed)
        self._pump(0.4)

    def _import_more(self, window, *images: np.ndarray, name: str = "later") -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        paths = []
        for index, image in enumerate(images, start=1):
            path = str(Path(folder.name) / f"{name}{index}.tif")
            Image.fromarray(image).save(path, compression="tiff_lzw")
            paths.append(path)
        before = len(window._loaded_slot_indices())
        window._import_paths(paths)
        deadline = time.time() + 20
        while time.time() < deadline:
            self._app.processEvents()
            loaded = window._loaded_slot_indices()
            if len(loaded) == before + len(paths) and all(
                window._image_panels[i].canvas.raw_pixels_for_estimation() is not None
                and not window._image_panels[i].canvas.is_loading() for i in loaded
            ):
                break
            time.sleep(0.01)
        self._pump()
        self._detect_all(window)

    def _export(self, window):
        parent = tempfile.TemporaryDirectory()
        self.addCleanup(parent.cleanup)
        folder, written, _skipped = window.export_package(Path(parent.name), raw_files=False)
        self.assertEqual(written[0][0], "densitometry_results.xlsx")
        return load_workbook(folder / "densitometry_results.xlsx")

    def _close(self, window, slot_index: int) -> None:
        window._on_panel_remove_requested(slot_index)
        self._pump(0.05)

    def test_the_sheet_names_each_file_and_band_row_and_holds_the_chart_and_blots(self) -> None:
        window = self._open(self._blot(7), self._blot(11), tiff_compression="tiff_lzw")
        self._name_rows(window)
        window._embedded_column_table._rename_group(1, "EGF")
        book = self._export(window)

        self.assertEqual(book.sheetnames[0], "pERK")
        self.assertIn("Band measurements", book.sheetnames)
        self.assertNotIn("Data table", book.sheetnames)
        sheet = book["pERK"]
        sources = _block(sheet, "Which blot")
        self.assertEqual(sources[1][:3], ["Rep 1", "blot1.tif, row 1 (pERK)", "blot1.tif, row 2 (GAPDH)"])
        self.assertEqual(sources[2][:3], ["Rep 2", "blot2.tif, row 1 (pERK)", "blot2.tif, row 2 (GAPDH)"])
        chart = _block(sheet, "Chart values")
        self.assertEqual(chart[0][1:4], ["Lane 1 (Group A)", "EGF", "Lane 3 (Group C)"])
        self.assertEqual(chart[1][0], "Rep 1: blot1.tif row 1 ÷ row 2")
        self.assertAlmostEqual(np.mean([chart[1][1], chart[2][1]]), 1.0, places=9)
        # The measured values are those of the Band rows list.
        target = _block(sheet, "Target band intensity")
        rows = self._rows(window)
        self.assertAlmostEqual(target[1][1], rows[0].values()[1], places=3)
        # Chart + one picture per blot.
        self.assertEqual(len(sheet._images), 3)

    def test_blots_closed_one_after_the_other_give_one_complete_sheet(self) -> None:
        window = self._open(self._blot(7), self._blot(11), tiff_compression="tiff_lzw")
        self._name_rows(window)
        first, second = window._loaded_slot_indices()
        self._close(window, first)
        self.assertEqual(len(window._kept_densitometries), 1)
        self._close(window, second)
        self.assertEqual(len(window._kept_densitometries), 1)
        self.assertEqual(section_files(window._kept_densitometries[0]), ["blot1.tif", "blot2.tif"])
        self.assertTrue(window._has_something_to_export())

        book = self._export(window)
        self.assertEqual(book.sheetnames[0], "pERK")
        sheet = book["pERK"]
        self.assertIn("Kept from blots", sheet["A2"].value)
        self.assertEqual(len(_block(sheet, "Chart values")), 3)      # header + two replicates
        self.assertEqual(len(sheet._images), 3)

    def test_every_densitometry_has_its_figure_as_pdf_and_tiff(self) -> None:
        window = self._open(self._blot(7), tiff_compression="tiff_lzw")
        self._name_rows(window)
        self._close(window, window._loaded_slot_indices()[0])       # kept
        self._import_more(window, self._blot(13), name="other")     # open
        self._name_rows(window)
        parent = tempfile.TemporaryDirectory()
        self.addCleanup(parent.cleanup)
        folder, _written, _skipped = window.export_package(Path(parent.name), raw_files=False)

        figures = folder / "densitometry_figures"
        self.assertEqual(
            sorted(path.name for path in figures.iterdir()),
            ["pERK (2).pdf", "pERK (2).tiff", "pERK.pdf", "pERK.tiff"],
        )
        for path in figures.glob("*.pdf"):
            self.assertTrue(path.read_bytes().startswith(b"%PDF"))
        for path in figures.glob("*.tiff"):
            with Image.open(path) as picture:
                self.assertEqual([round(value) for value in picture.info["dpi"]], [600, 600])
                self.assertLess(np.asarray(picture.convert("L")).min(), 50)     # not an empty page
        titles = [
            table.findtext("{*}Title")
            for table in ElementTree.parse(folder / "densitometry.pzfx").getroot().findall("{*}Table")
        ]
        self.assertIn("pERK: chart values", titles)
        self.assertIn("pERK (2): chart values", titles)

    def test_a_closed_blot_of_a_densitometry_is_in_the_package_with_its_file(self) -> None:
        """Measured, closed and never put into the figure: its scan still belongs to the export."""
        window = self._open(self._blot(7), tiff_compression="tiff_lzw")
        slot = window._loaded_slot_indices()[0]
        path = Path(window._slot_states[slot]["path"])
        window._set_active_slot(slot)
        window._on_flip_image_requested(vertical=False)
        self._detect_all(window)
        self._name_rows(window)
        measured = {
            row.name: window._row_box(row) for row in self._rows(window) if row.role != "ignore"
        }
        shown = window._image_panels[slot].canvas.current_display_pixels()
        self._close(window, slot)
        self._import_more(window, self._blot(13), name="other")
        self._name_rows(window)

        for with_figure in (False, True):
            if with_figure:                             # a figure of the open blot alone
                window._open_layout_workspace()
                self._pump(0.3)
                window._figure_mode_window._on_use_measured_bands()
                self._pump(0.3)
            blots, missing = window._export_blots(window._export_info())
            self.assertEqual(missing, [])
            closed = next(blot for blot in blots if not blot["open"])
            self.assertEqual(
                [(blot["open"], blot["in_figure"]) for blot in blots],
                [(True, True), (False, False)] if with_figure else [(False, False), (True, False)],
            )
            self.assertEqual({label: region.getRect() for label, region in closed["regions"]},
                             {name: tuple(box) for name, box in measured.items()})
            # Turned and toned as the window showed it when it was measured.
            image = closed["image"]
            dots = np.frombuffer(image.constBits(), dtype=np.uint8).reshape(
                image.height(), image.bytesPerLine())[:, : image.width()]
            np.testing.assert_array_equal(dots, shown)

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, skipped = window.export_package(Path(parent))
            self.assertEqual(skipped, [])
            copy = folder / "raw_blots" / "pERK, GAPDH - blot1.tif"
            self.assertEqual(copy.read_bytes(), path.read_bytes())
            self.assertEqual(len(list(copy.parent.iterdir())), 2)
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
            methods = (folder / "methods.txt").read_text(encoding="utf-8")
        self.assertEqual([image["path"] for image in record["densitometry_images"]], [str(path)])
        self.assertEqual(record["figure_images"], [])
        self.assertRegex(methods, r"Page 2 \(pERK, GAPDH\): blot1\.tif: .*flipped horizontally")

        # Kept by the first build that kept densitometries: no look, no place of the rows.
        (kept,) = window._kept_densitometries
        for blot in kept["blots"]:
            for name in ("key", "display", "geometry"):
                del blot[name]
        for row in kept["measured_rows"]:
            del row["box"]
        blots, _missing = window._export_blots(window._export_info())
        closed = next(blot for blot in blots if not blot["open"])
        self.assertEqual((closed["regions"], closed["info"]["flip_x"]), ([], True))
        self.assertEqual(window._blot_labels(closed), ["pERK", "GAPDH"])

        path.unlink()
        _blots, missing = window._export_blots(window._export_info())
        self.assertEqual(missing, ["blot1.tif"])

    def test_a_loading_blot_closed_after_its_target_blot_makes_no_sheet_of_its_own(self) -> None:
        # The usual two blots: one shows the target, the other its loading control.
        window = self._open(self._one_row_blot(), self._one_row_blot(), tiff_compression="tiff_lzw")
        target, loading = self._rows(window)
        window._on_quant_row_name_changed(*target.key, "pERK")
        window._on_quant_row_name_changed(*loading.key, "GAPDH")
        for slot_index in list(window._loaded_slot_indices()):
            self._close(window, slot_index)

        (kept,) = window._kept_densitometries
        self.assertEqual((kept["protein"], kept["divided_by"]), ("pERK", "GAPDH"))
        book = self._export(window)
        self.assertEqual(book.sheetnames[0], "pERK")
        self.assertIsNone(book["pERK"]["A3"].value)

        # Opened again in the other order, they are the same densitometry.
        for path in (loading.image_key, target.image_key):
            self._reopen(window, path)
        roles = {row.name: row.role for row in self._rows(window)}
        self.assertEqual(roles, {"pERK": "target", "GAPDH": "loading"})
        sheet = self._export(window)["pERK"]
        self.assertEqual(
            _block(sheet, "Which blot")[1][:3],
            ["Rep 1", "blot1.tif, row 1 (pERK)", "blot2.tif, row 1 (GAPDH)"],
        )

    def test_two_sittings_give_two_sheets_in_the_order_they_were_measured(self) -> None:
        window = self._open(self._blot(7), self._blot(11), tiff_compression="tiff_lzw")
        self._name_rows(window)
        for slot_index in list(window._loaded_slot_indices()):
            self._close(window, slot_index)
        self._import_more(window, self._blot(13), self._blot(17))
        self._name_rows(window)

        book = self._export(window)
        self.assertEqual(book.sheetnames[:3], ["Contents", "pERK", "pERK (2)"])
        self.assertIn("blot1.tif", _block(book["pERK"], "Which blot")[1][1])
        self.assertIn("later1.tif", _block(book["pERK (2)"], "Which blot")[1][1])
        self.assertIn("Measured on the blots open", book["pERK (2)"]["A2"].value)

    def test_measured_again_with_its_blots_open_the_kept_one_is_replaced(self) -> None:
        window = self._open(self._blot(7), self._blot(11), tiff_compression="tiff_lzw")
        self._name_rows(window)
        path = self._close_and_reopen(window, 0)
        self.assertEqual(len(window._kept_densitometries), 1)
        row = next(row for row in self._rows(window) if row.image_key == path)
        before = row.values()[1]
        self._change_first_box(window, path)
        row = next(row for row in self._rows(window) if row.image_key == path)
        self.assertNotEqual(row.values()[1], before)

        # Its blots are all open: the open ones stand for it, once.
        book = self._export(window)
        self.assertEqual(book.sheetnames[0], "pERK")
        self.assertNotIn("Contents", book.sheetnames)
        self.assertIn("Measured on the blots open", book["pERK"]["A2"].value)

        # Closed again: the new values are kept, the old ones are gone.
        now = [row for row in self._rows(window) if row.image_key == path][0].values()[1]
        for slot_index in list(window._loaded_slot_indices()):
            self._close(window, slot_index)
        self.assertEqual(len(window._kept_densitometries), 1)
        target = _block(self._export(window)["pERK"], "Target band intensity")
        values = [round(line[1], 2) for line in target[1:]]
        self.assertIn(round(now, 2), values)

    def test_a_blot_changed_alone_marks_the_kept_sheet_as_out_of_date(self) -> None:
        window = self._open(self._blot(7), self._blot(11), tiff_compression="tiff_lzw")
        self._name_rows(window)
        paths = [window._slot_states[i]["path"] for i in window._loaded_slot_indices()]
        for slot_index in list(window._loaded_slot_indices()):
            self._close(window, slot_index)
        self._reopen(window, paths[0])

        # Opened to look at it: nothing is out of date, and there is still one sheet.
        book = self._export(window)
        self.assertEqual(book.sheetnames[0], "pERK")
        self.assertIsNone(book["pERK"]["A3"].value)

        self._change_first_box(window, paths[0])
        for _state in ("open", "closed again"):
            parent = tempfile.TemporaryDirectory()
            self.addCleanup(parent.cleanup)
            folder, _written, skipped = window.export_package(Path(parent.name), raw_files=False)
            sheet = load_workbook(folder / "densitometry_results.xlsx")["pERK"]
            self.assertIn("Out of date: blot1.tif", sheet["A3"].value)
            self.assertTrue(any("latest values of blot1.tif" in line for line in skipped))
            for slot_index in list(window._loaded_slot_indices()):
                self._close(window, slot_index)

    def test_two_blots_with_the_same_file_name_are_two_blots(self) -> None:
        window = self._open(self._blot(7), tiff_compression="tiff_lzw")
        self._name_rows(window)
        self._close(window, window._loaded_slot_indices()[0])
        self._import_more(window, self._blot(13), name="blot")
        self._name_rows(window)

        book = self._export(window)
        self.assertEqual(book.sheetnames[:3], ["Contents", "pERK", "pERK (2)"])

    def test_the_boxes_behind_a_kept_sheet_are_listed_and_recorded(self) -> None:
        window = self._open(self._blot(7), self._blot(11), tiff_compression="tiff_lzw")
        self._name_rows(window)
        for slot_index in list(window._loaded_slot_indices()):
            self._close(window, slot_index)
        parent = tempfile.TemporaryDirectory()
        self.addCleanup(parent.cleanup)
        folder, _written, skipped = window.export_package(Path(parent.name), raw_files=False)

        boxes = pd.read_excel(folder / "densitometry_results.xlsx", sheet_name="Band measurements")
        self.assertEqual(len(boxes), 24)
        self.assertTrue(all(str(text).startswith("kept, ") for text in boxes["Measured"]))
        record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))
        (kept,) = record["kept_densitometries"]
        self.assertEqual(len(kept["boxes"]), 24)
        self.assertFalse({"chart_png", "chart_pdf", "chart_print"} & set(kept))

    def test_kept_densitometries_go_into_the_experiment_file(self) -> None:
        window = self._open(self._blot(7), self._blot(11), tiff_compression="tiff_lzw")
        self._name_rows(window)
        self._close(window, window._loaded_slot_indices()[0])

        state = json.loads(json.dumps(window._experiment_state()))
        self.assertEqual(len(state["densitometries"]), 1)
        self.assertEqual(state["densitometries"][0]["protein"], "pERK")

        with tempfile.TemporaryDirectory() as folder:
            path = window.save_experiment(Path(folder) / "kept.wbexp")
            saved = section_keys(read_manifest(path)["densitometries"][0])
            window._close_experiment()
            self.assertEqual(window._kept_densitometries, [])
            window.open_experiment(path)
            deadline = time.time() + 20
            while window._pending_experiment is not None and time.time() < deadline:
                self._app.processEvents()
                time.sleep(0.01)
            self._pump()

            # The blots are known by where they are now: the closed one keeps the sheet whole.
            self.assertFalse(window._experiment_has_unsaved_changes())
            (kept,) = window._kept_densitometries
            self.assertNotEqual(section_keys(kept), saved)
            self.assertTrue(all(Path(key).is_file() for key in section_keys(kept)))
            book = self._export(window)
            self.assertEqual(book.sheetnames[0], "pERK")
            self.assertEqual(len(book["pERK"]._images), 3)
            self.assertIsNone(book["pERK"]["A3"].value)

            # Taken off Uploaded Files, the blot takes its densitometry with it.
            window._forget_closed_blot(sorted(section_keys(kept))[0])
            self.assertEqual(window._kept_densitometries, [])


if __name__ == "__main__":
    unittest.main()
