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

import numpy as np
import pandas as pd
from openpyxl import load_workbook
from PIL import Image
from PySide6.QtCore import QRectF

from core.densitometry_workbook import (
    data_table, group_headers, row_source, section_files, section_keys, write_workbook,
)
from core.experiment_file import read_manifest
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


def _data_rows(sheet, position: int) -> list[list]:
    """The rows of the Data table of a densitometry sheet, by their place in each replicate.

    0 is the target row and -1 the row "Ratio" (or "Relative"); the header comes first.
    """
    block = [row for row in _block(sheet, "Data table") if row[1] is not None]
    header = [name for name in block[0] if name is not None]
    starts = [i for i, row in enumerate(block) if str(row[0] or "").startswith("Replicate ")]
    ends = [*starts[1:], len(block)]
    out = [["Replicate", *header[2:]]]
    for first, end in zip(starts, ends):
        lines = block[first:end]
        if position < len(lines):
            out.append([block[first][0], *lines[position][2: len(header)]])
    return out


def _block(sheet, title_start: str) -> list[list]:
    """The rows of the table under the heading that starts with ``title_start``."""
    if title_start.startswith("Chart values"):
        return _data_rows(sheet, -1)
    if title_start.startswith("Target band intensity"):
        return _data_rows(sheet, 0)
    if title_start.startswith("Divided by"):
        return _data_rows(sheet, 1)
    if title_start.startswith(("Ratio: ", "Chart summary")):
        # In the sheet Calculations, in the block of this densitometry.
        rows = _cells(sheet.parent["Calculations"])
        start = next(i for i, row in enumerate(rows)
                     if str(row[0] or "").startswith(f"{sheet.title}: "))
        rows = rows[start:]
    else:
        rows = _cells(sheet)
    start = next(i for i, row in enumerate(rows) if str(row[0] or "").startswith(title_start))
    block = []
    for row in rows[start + 1:]:
        if row[0] is None and row[1] is None:
            break
        block.append(row)
    return block


def sheet_table(path, title_start: str, sheet: str | None = None) -> pd.DataFrame:
    """A table of a densitometry (the first sheet by default), as a data frame."""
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

    def test_a_band_row_is_named_with_its_file(self) -> None:
        section = _section()
        self.assertEqual(row_source({"file": "a.scn", "row": 2, "name": "GAPDH"}),
                         "a.scn, row 2 (GAPDH)")
        self.assertEqual(section_files(section), ["a.scn", "b.scn", "c.scn"])

    def test_the_sheet_holds_the_data_table_as_the_app_shows_it(self) -> None:
        """Skye, Dec 31 2026: the format of the Data table, not several tables."""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "densitometry_results.xlsx"
            names = write_workbook(path, [_section(result=[[1.0, 2.0], [1.0, None]])], {})
            book = load_workbook(path)

        self.assertEqual(names, ["pERK"])
        self.assertEqual(book.sheetnames, ["pERK", "Calculations"])
        sheet = book["pERK"]
        self.assertEqual(sheet["A1"].value, "Densitometry: pERK ÷ GAPDH")
        self.assertEqual([row[:4] for row in _cells(sheet)[3:11]], [
            ["Data table", None, None, None],
            ["Replicate", "Role", "Lane 1 (Group A)", "EGF"],
            ["Replicate 1", "pERK", 10.0, 20.0],
            [None, "GAPDH", 5.0, 5.0],
            [None, "Ratio", 1.0, 2.0],
            ["Replicate 2", "pERK", 12.0, None],
            [None, "GAPDH", 6.0, 6.0],
            [None, "Ratio", 1.0, None],
        ])
        headings = [row[0] for row in _cells(sheet) if row[0] and row[1] is None]
        self.assertEqual(headings[2:], [
            "Data table",
            "Ratio: target ÷ what it is divided by, then ÷ the mean of the control group "
            "(Lane 1 (Group A)).",
            "Which blot each replicate comes from",
            "Band rows are counted from the top of each blot, as in the Band rows list.",
        ])
        self.assertEqual({cell.font.name for row in sheet.iter_rows() for cell in row if cell.value},
                         {"Arial"})
        sources = _block(sheet, "Which blot")
        self.assertEqual(sources[2][:3],
                         ["Replicate 2", "b.scn, row 1 (pERK)", "c.scn, row 3 (GAPDH)"])
        # What the chart was drawn from is in one sheet after the densitometries.
        self.assertEqual(_block(sheet, "Ratio: pERK ÷ GAPDH")[1][1:3], [2.0, 4.0])
        self.assertEqual(_block(sheet, "Chart summary")[1][:2], ["Lane 1 (Group A)", 1.0])
        text = " ".join(str(cell) for row in _cells(book["Calculations"]) for cell in row if cell)
        self.assertIn("Control group Lane 1 (Group A)", text)
        # Kept by the first build: the row "Ratio" is what was charted.
        self.assertEqual(data_table(_section())[1][2], ["", "Ratio", 1.0, 2.0])

    def test_a_target_not_divided_has_two_rows_per_replicate(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "d.xlsx"
            write_workbook(path, [_section(divided=False, divided_by="", ratio=None,
                                           divided_by_values=None)], {})
            book = load_workbook(path)

        sheet = book.worksheets[0]
        self.assertEqual(sheet["A1"].value, "Densitometry: pERK (not divided)")
        self.assertEqual([row[1] for row in _cells(sheet)[5:9]], ["pERK", "Relative"] * 2)
        titles = [row[0] for row in _cells(book["Calculations"]) if row[0]]
        self.assertFalse(any(str(title).startswith("Ratio") for title in titles))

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
        self.assertEqual(book.sheetnames, ["Contents", "pERK", "pERK (2)", "Calculations", "Band measurements"])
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
        self.assertEqual(sources[1][:3], ["Replicate 1", "blot1.tif, row 1 (pERK)", "blot1.tif, row 2 (GAPDH)"])
        self.assertEqual(sources[2][:3], ["Replicate 2", "blot2.tif, row 1 (pERK)", "blot2.tif, row 2 (GAPDH)"])
        chart = _block(sheet, "Chart values")
        self.assertEqual(chart[0][1:4], ["Lane 1 (Group A)", "EGF", "Lane 3 (Group C)"])
        self.assertEqual(chart[1][0], "Replicate 1")
        self.assertAlmostEqual(np.mean([chart[1][1], chart[2][1]]), 1.0, places=9)
        # The measured values are those of the Band rows list.
        target = _block(sheet, "Target band intensity")
        rows = self._rows(window)
        self.assertAlmostEqual(target[1][1], rows[0].values()[1], places=3)
        # Chart + one picture per blot.
        self.assertEqual(len(sheet._images), 3)

    def test_pairs_of_blots_with_different_lanes_open_together_get_a_sheet_each(self) -> None:
        """Skye, Dec 31 2026: three lanes and nine lanes were made two replicates of one table."""
        def blot(lanes: int, seed: int) -> np.ndarray:
            return _synthetic_blot(CENTRES[:lanes], AMPLITUDES[:lanes], rows=(30,), seed=seed)

        window = self._open(blot(3, 1), blot(3, 2), blot(6, 3), blot(6, 4),
                            tiff_compression="tiff_lzw")
        rows = self._rows(window)
        self.assertEqual([row.lane_count for row in rows], [3, 3, 6, 6])
        for row, role in zip(rows, ("target", "loading", "target", "loading")):
            window._on_quant_role_changed(row.image_key, row.row_number, role)
        self._pump(0.2)
        book = self._export(window)

        self.assertEqual(book.sheetnames[:3], ["Contents", "Target 1", "Target 2"])
        for name, files, lanes in (("Target 1", ("blot1.tif", "blot2.tif"), 3),
                                   ("Target 2", ("blot3.tif", "blot4.tif"), 6)):
            sheet = book[name]
            sources = [row for row in _block(sheet, "Which blot") if row[1]]
            self.assertEqual(len(sources), 2)                    # header + one replicate
            self.assertEqual(sources[1][:3],
                             ["Replicate 1", f"{files[0]}, row 1", f"{files[1]}, row 1"])
            header = [cell for cell in _block(sheet, "Data table")[0] if cell]
            self.assertEqual(len(header), 2 + lanes)
            self.assertEqual(len(sheet._images), 3)

    def test_a_record_kept_as_one_is_split_by_its_lanes(self) -> None:
        """Skye, Dec 31 2026: the record kept before the lane rule still showed the two pairs as one."""
        def blot(lanes: int, seed: int) -> np.ndarray:
            return _synthetic_blot(CENTRES[:lanes], AMPLITUDES[:lanes], rows=(30,), seed=seed)

        window = self._open(blot(3, 1), blot(3, 2), blot(6, 3), blot(6, 4),
                            tiff_compression="tiff_lzw")
        for row, role in zip(self._rows(window), ("target", "loading", "target", "loading")):
            window._on_quant_role_changed(row.image_key, row.row_number, role)
        self._pump(0.2)
        for slot in list(window._loaded_slot_indices())[:3]:     # an experiment needs an open blot
            self._close(window, slot)
        three, six = window._kept_densitometries
        self.assertEqual([len(three["groups"]), len(six["groups"])], [3, 6])

        def padded(line):
            return [*line, None, None, None]

        # As the build before kept it: one table, the pairs as replicate 1 and 2.
        old = {
            **six,
            "protein_id": three["protein_id"],
            "target": [padded(three["target"][0]), six["target"][0]],
            "divided_by_values": [padded(three["divided_by_values"][0]), six["divided_by_values"][0]],
            "ratio": [padded(three["ratio"][0]), six["ratio"][0]],
            "result": [padded(three["result"][0]), six["result"][0]],
            "replicates": [*three["replicates"], *six["replicates"]],
            "blots": [*three["blots"], *six["blots"]],
            "measured_rows": [*three["measured_rows"], *six["measured_rows"]],
            "boxes": [*three["boxes"], *six["boxes"]],
        }
        parts = window._split_by_lanes(old)
        self.assertEqual(len(parts), 2)
        for part, kept in zip(parts, (three, six)):
            self.assertEqual(part["groups"], kept["groups"])
            self.assertEqual(part["replicates"], kept["replicates"])
            self.assertEqual(section_files(part), section_files(kept))
            for key in ("target", "divided_by_values", "ratio", "result"):
                np.testing.assert_allclose(part[key], kept[key], rtol=1e-9, err_msg=key)
            self.assertEqual([line["n"] for line in part["summary"]],
                             [line["n"] for line in kept["summary"]])
            self.assertTrue(part["chart_png"] and part["chart_pdf"] and part["chart_print"])
        self.assertNotEqual(parts[0]["protein_id"], parts[1]["protein_id"])
        # A record that is already right stays as it is.
        self.assertEqual(window._split_by_lanes(three), [three])

        # Opening the experiment file that holds such a record splits it.
        window._kept_densitometries = [old]
        with tempfile.TemporaryDirectory() as folder:
            path = window.save_experiment(Path(folder) / "old.wbexp")
            window._close_experiment()
            window.open_experiment(path)
            deadline = time.time() + 20
            while window._pending_experiment is not None and time.time() < deadline:
                self._app.processEvents()
                time.sleep(0.01)
            self._pump()
        self.assertEqual([len(kept["groups"]) for kept in window._kept_densitometries], [3, 6])
        book = self._export(window)
        self.assertEqual(book.sheetnames[:3], ["Contents", "Target 1", "Target 2"])
        self.assertEqual(len([cell for cell in _block(book["Target 1"], "Data table")[0] if cell]), 5)
        self.assertEqual(len([cell for cell in _block(book["Target 2"], "Data table")[0] if cell]), 8)
        self.assertEqual(len(book["Target 1"]._images), 3)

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
        self.assertFalse(list(folder.glob("*.pzfx")))       # Skye, Dec 31 2026: no Prism file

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
            ["Replicate 1", "blot1.tif, row 1 (pERK)", "blot2.tif, row 1 (GAPDH)"],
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
