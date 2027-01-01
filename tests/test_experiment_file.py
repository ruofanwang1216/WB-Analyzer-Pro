"""An experiment saved as one file and opened again: the blots, the boxes, the names, the chart."""
from __future__ import annotations

import json
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtCore import QRectF

from core import experiment_file
from core.experiment_file import ExperimentFileError
from core.image_transform import ImageTransformParams
from core.normalization import ERROR_SEM
from core.quant_session import ROLE_LOADING, ROLE_TARGET, QuantSession, protein_id
from gui.main_window import MainWindow
from gui.main_window_experiment import RecentExperimentsDialog
from test_lane_auto_detect import _synthetic_blot
from test_quantify_flow import AMPLITUDES, CENTRES, FlowCase


class ArchiveTests(unittest.TestCase):
    def setUp(self) -> None:
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.folder = Path(self._folder.name)

    def test_the_file_holds_the_state_and_the_images_byte_for_byte(self) -> None:
        blot = self.folder / "blot.scn"
        blot.write_bytes(b"raw image lab bytes" * 500)
        name = experiment_file.archive_name(1, blot.name)
        target = experiment_file.write_experiment(
            self.folder / "run.wbexp", {"images": [{"file": name}]}, [(name, blot)]
        )

        manifest = experiment_file.read_manifest(target)
        extracted = experiment_file.extract_images(target, self.folder / "out")

        self.assertEqual(name, "images/01_blot.scn")
        self.assertEqual((manifest["format"], manifest["version"]), ("wb_analyzer_experiment", 1))
        self.assertEqual(extracted[name].name, "blot.scn")
        self.assertEqual(extracted[name].read_bytes(), blot.read_bytes())
        self.assertEqual(
            experiment_file.file_sha256(extracted[name]), experiment_file.file_sha256(blot)
        )
        self.assertEqual([p.name for p in self.folder.glob("*.partial")], [])

    def test_two_files_with_one_name_stay_apart(self) -> None:
        first, second = self.folder / "a" / "blot.tif", self.folder / "b" / "blot.tif"
        for path, content in ((first, b"one"), (second, b"two")):
            path.parent.mkdir()
            path.write_bytes(content)
        names = [experiment_file.archive_name(i, p.name) for i, p in enumerate((first, second), 1)]
        target = experiment_file.write_experiment(
            self.folder / "run.wbexp", {}, list(zip(names, (first, second)))
        )

        extracted = experiment_file.extract_images(target, self.folder / "out")

        self.assertEqual([extracted[name].read_bytes() for name in names], [b"one", b"two"])
        self.assertEqual({extracted[name].name for name in names}, {"blot.tif"})

    def test_a_failed_save_leaves_the_earlier_file_alone(self) -> None:
        target = self.folder / "run.wbexp"
        blot = self.folder / "blot.tif"
        blot.write_bytes(b"pixels")
        experiment_file.write_experiment(target, {"note": "first"}, [("images/01_blot.tif", blot)])

        with self.assertRaises(OSError):
            experiment_file.write_experiment(
                target, {"note": "second"}, [("images/01_gone.tif", self.folder / "gone.tif")]
            )

        self.assertEqual(experiment_file.read_manifest(target)["note"], "first")
        self.assertEqual([p.name for p in self.folder.glob("*.partial")], [])

    def test_other_files_are_refused_in_plain_words(self) -> None:
        not_a_zip = self.folder / "notes.wbexp"
        not_a_zip.write_text("hello")
        other_zip = self.folder / "other.wbexp"
        with zipfile.ZipFile(other_zip, "w") as archive:
            archive.writestr("experiment.json", json.dumps({"format": "something else"}))
        newer = self.folder / "newer.wbexp"
        with zipfile.ZipFile(newer, "w") as archive:
            archive.writestr("experiment.json", json.dumps(
                {"format": experiment_file.FORMAT, "version": experiment_file.VERSION + 1}
            ))

        for path in (not_a_zip, other_zip, self.folder / "missing.wbexp"):
            with self.assertRaisesRegex(ExperimentFileError, "not a WB Analyzer Pro experiment"):
                experiment_file.read_manifest(path)
        with self.assertRaisesRegex(ExperimentFileError, "newer version"):
            experiment_file.read_manifest(newer)

    def test_nothing_is_written_outside_the_folder(self) -> None:
        target = self.folder / "odd.wbexp"
        with zipfile.ZipFile(target, "w") as archive:
            archive.writestr("experiment.json", json.dumps({"format": experiment_file.FORMAT}))
            archive.writestr("images/../../escape.tif", b"x")
            archive.writestr("../escape2.tif", b"x")
            archive.writestr("images/01_ok.tif", b"ok")

        extracted = experiment_file.extract_images(target, self.folder / "out")

        self.assertEqual(list(extracted), ["images/01_ok.tif"])
        self.assertFalse((self.folder / "escape.tif").exists())
        self.assertFalse((self.folder / "escape2.tif").exists())

    def test_the_extension_is_added_once(self) -> None:
        self.assertEqual(experiment_file.with_extension("/x/run").name, "run.wbexp")
        self.assertEqual(experiment_file.with_extension("/x/run.wbexp").name, "run.wbexp")
        self.assertEqual(experiment_file.with_extension("/x/run.v2").name, "run.v2.wbexp")


class SessionStateTests(unittest.TestCase):
    @staticmethod
    def _row(y: float) -> list[dict]:
        return [
            {"lane": lane, "IntDen": 100.0 * lane, "Net IntDen": 90.0 * lane, "Area": 50,
             "box_x": 20.0 * lane, "box_y": y, "box_width": 16.0, "box_height": 8.0}
            for lane in (1, 2, 3)
        ]

    def test_choices_come_back_under_the_new_image_keys(self) -> None:
        session = QuantSession()
        session.set_image_rows("/old/a.tif", "a.tif", [self._row(10), self._row(40), self._row(70)])
        session.set_role("/old/a.tif", 2, ROLE_TARGET)
        session.set_role("/old/a.tif", 3, ROLE_LOADING)
        for number, name in enumerate(["pERK", "ERK", "Vinculin"], start=1):
            session.set_name("/old/a.tif", number, name)
        session.set_reference(protein_id(ROLE_TARGET, "pERK"), protein_id(ROLE_TARGET, "ERK"))
        saved = json.loads(json.dumps(session.export_state()))

        reopened = QuantSession()
        reopened.set_image_rows("/new/a.tif", "a.tif", [self._row(10), self._row(40), self._row(70)])
        reopened.import_state(saved, {"/old/a.tif": "/new/a.tif"})

        self.assertEqual(
            [(row.name, row.role, row.divided_by) for row in reopened.rows()],
            [(row.name, row.role, row.divided_by and ("/new/a.tif", row.divided_by[1]))
             for row in session.rows()],
        )
        self.assertEqual(reopened.rows()[0].divided_by, ("/new/a.tif", 2))
        # A row whose role was never chosen is not pinned by the file.
        self.assertEqual(saved["images"]["/old/a.tif"]["roles"], {"2": ROLE_TARGET, "3": ROLE_LOADING})


class ExperimentFlowTests(FlowCase):
    """Save in one window, open in another, as a user would on another day."""

    def _wait_opened(self, window: MainWindow) -> None:
        deadline = time.time() + 30
        while time.time() < deadline and (
            window._pending_experiment is not None or window._experiment_path is None
        ):
            self._app.processEvents()
            time.sleep(0.01)
        self._pump(0.1)
        self.assertIsNone(window._pending_experiment)

    def _named_window(self, **how_to_open) -> MainWindow:
        blot = _synthetic_blot(CENTRES, AMPLITUDES, rows=(24, 50, 76), shape=(100, 260))
        window = self._open(blot, **how_to_open)
        image = self._rows(window)[0].image_key
        window.results_panel.roleChanged.emit(image, 2, ROLE_TARGET)
        window.results_panel.roleChanged.emit(image, 3, ROLE_LOADING)
        for index, name in enumerate(["pERK", "ERK", "Vinculin"]):
            edit = window.results_panel.name_edit(index)
            edit.setText(name)
            edit.editingFinished.emit()
        self._pump(0.05)
        return window

    def _folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def test_a_loading_control_left_out_under_the_table_stays_left_out(self) -> None:
        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        window.save_experiment(self._folder() / "first")
        self.assertFalse(window._experiment_has_unsaved_changes())

        combo = table._divide_combo
        combo.setCurrentIndex(combo.findText("Nothing"))
        self._pump(0.05)

        self.assertTrue(window._experiment_has_unsaved_changes())
        before = [self._cell(window, 2, group) for group in range(6)]
        target = window.save_experiment(self._folder() / "target_alone")

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        reopened = other._embedded_column_table
        self.assertEqual(reopened._divide_combo.currentText(), "Nothing")
        self.assertTrue(reopened._divide_combo.isEnabled())
        self.assertEqual(
            [reopened._table.item(row, 1).text() for row in range(3)], ["Target", "—", "Relative"]
        )
        self.assertEqual([self._cell(other, 2, group) for group in range(6)], before)
        self.assertTrue(reopened.has_generated_figure())
        self.assertIsNone(self._rows(other)[0].divided_by)

    def test_a_target_row_alone_comes_back_with_its_chart(self) -> None:
        window = self._open(self._one_row_blot())
        before = [self._cell(window, 2, group) for group in range(6)]
        self.assertTrue(window._embedded_column_table.has_generated_figure())
        target = window.save_experiment(self._folder() / "one_row")

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        reopened = other._embedded_column_table
        self.assertTrue(reopened.has_generated_figure())
        self.assertEqual([self._cell(other, 2, group) for group in range(6)], before)
        self.assertFalse(reopened._divide_combo.isEnabled())
        self.assertFalse(reopened._divide_note.isHidden())
        # The chart of the volume as measured, as before the file was saved.
        self.assertEqual(reopened.chart_shows(), "net")

    def test_the_y_axis_chosen_for_a_target_alone_comes_back(self) -> None:
        window = self._open(self._one_row_blot())
        table = window._embedded_column_table
        table._y_axis_combo.setCurrentIndex(table._y_axis_combo.findText("Relative"))
        self._pump(0.05)
        self.assertEqual(table.chart_shows(), "relative")
        target = window.save_experiment(self._folder() / "relative")

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        reopened = other._embedded_column_table
        self.assertEqual(reopened.chart_shows(), "relative")
        self.assertEqual(reopened._y_axis_combo.currentText(), "Relative")
        self.assertEqual(reopened._figure_style_config.y_title, "Relative Protein Level")

    def test_everything_comes_back_in_another_window(self) -> None:
        window = self._named_window()
        table = window._embedded_column_table
        window.results_panel.reference_combo(0).setCurrentIndex(
            window.results_panel.reference_combo(0).findText("ERK")
        )
        table._rename_group(0, "Control")
        table._rename_group(3, "Drug 10 µM")
        table._on_group_header_clicked(0)          # (starts a rename; committed below)
        table._commit_header_edit()
        table._negative_control_selection_mode = True
        table._on_group_header_clicked(2)          # baseline: the third lane
        table.set_error_kind(ERROR_SEM)
        table._figure_style_config.title = "Phospho-ERK"
        table._on_style_config_changed()
        slot = window._loaded_slot_indices()[0]
        canvas = window._image_panels[slot].canvas
        canvas.set_image_transform_params(ImageTransformParams(low=500, high=30000, gamma=0.8))
        self._pump(0.05)
        before_rows = [
            (row.name, row.role, row.replicate, row.divided_by and row.divided_by[1],
             [round(v, 3) for v in row.values().values()])
            for row in self._rows(window)
        ]
        before_cells = [[self._cell(window, r, g) for g in range(6)] for r in range(3)]
        before_boxes = [
            (m["box_x"], m["box_y"], m["box_width"], m["box_height"])
            for row in self._rows(window) for m in row.measurements
        ]
        original = Path(self._rows(window)[0].image_key)

        target = window.save_experiment(self._folder() / "erk_run")

        self.assertEqual(target.suffix, ".wbexp")
        self.assertFalse(window._experiment_has_unsaved_changes())
        self.assertIn("erk_run", window.windowTitle())
        with zipfile.ZipFile(target) as archive:
            self.assertEqual(archive.read("images/01_blot1.tif"), original.read_bytes())
            manifest = json.loads(archive.read("experiment.json"))
        self.assertEqual(manifest["images"][0]["original_path"], str(original))
        self.assertEqual(manifest["images"][0]["sha256"], experiment_file.file_sha256(original))

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        self.assertEqual(
            [
                (row.name, row.role, row.replicate, row.divided_by and row.divided_by[1],
                 [round(v, 3) for v in row.values().values()])
                for row in self._rows(other)
            ],
            before_rows,
        )
        self.assertEqual(
            [
                (m["box_x"], m["box_y"], m["box_width"], m["box_height"])
                for row in self._rows(other) for m in row.measurements
            ],
            before_boxes,
        )
        reopened = other._embedded_column_table
        self.assertEqual(reopened.group_names()[0], "Control")
        self.assertEqual(reopened.group_names()[3], "Drug 10 µM")
        self.assertEqual(reopened.baseline_group_name(), reopened.group_names()[2])
        self.assertEqual(reopened.error_kind(), ERROR_SEM)
        self.assertEqual(reopened._error_combo.currentText(), "SEM")
        self.assertEqual(reopened.current_protein(), protein_id(ROLE_TARGET, "pERK"))
        self.assertEqual(reopened._figure_style_config.title, "Phospho-ERK")
        self.assertEqual(reopened._figure_style_config.y_title, "pERK / ERK (relative)")
        self.assertEqual(
            [[self._cell(other, r, g) for g in range(6)] for r in range(3)], before_cells
        )
        self.assertTrue(reopened.has_generated_figure())
        other_slot = other._loaded_slot_indices()[0]
        tone = other._image_panels[other_slot].canvas.get_image_transform_params()
        self.assertEqual((tone.low, tone.high, round(tone.gamma, 2)), (500, 30000, 0.8))
        self.assertEqual(other._image_panels[other_slot].filename_label.text(), "blot1.tif")
        self.assertEqual(
            [other.results_panel.name_edit(i).text() for i in range(3)], ["pERK", "ERK", "Vinculin"]
        )
        self.assertFalse(other._experiment_has_unsaved_changes())
        self.assertIn("erk_run", other.windowTitle())

        # The second protein kept the title typed for it (none) and its own axis.
        reopened.select_protein(protein_id(ROLE_TARGET, "ERK"))
        self.assertEqual(reopened._figure_style_config.title, "")
        self.assertEqual(reopened._figure_style_config.y_title, "ERK / Vinculin (relative)")

    def test_the_export_of_a_reopened_experiment_names_the_original_file(self) -> None:
        window = self._named_window()
        original = Path(self._rows(window)[0].image_key)
        target = window.save_experiment(self._folder() / "run.wbexp")
        other = self._open()
        other.open_experiment(target)
        self._wait_opened(other)

        with tempfile.TemporaryDirectory() as parent:
            folder, _written, _skipped = other.export_package(Path(parent))
            record = json.loads((folder / "analysis_record.json").read_text(encoding="utf-8"))

        image = record["images"][0]
        self.assertEqual(image["path"], str(original))
        self.assertEqual(image["file"], "blot1.tif")
        self.assertEqual(image["sha256"], experiment_file.file_sha256(original))
        self.assertEqual(record["experiment_file"], str(target))

    def test_several_blots_with_a_rotation_and_boxes_moved_by_hand(self) -> None:
        window = self._open(
            self._two_row_blot(),
            _synthetic_blot(CENTRES, [a * 1.2 for a in AMPLITUDES], rows=(30, 62), seed=11),
        )
        first, second = window._loaded_slot_indices()
        window._set_active_slot(second)
        window._on_flip_image_requested(vertical=False)
        self._pump(0.2)
        state = window._quant_state(first)
        moved = window._clone_auto_detections(state["detections"])
        moved[0]["bands"][0]["band_rect"] = QRectF(
            moved[0]["bands"][0]["band_rect"]
        ).translated(2.0, 1.0)
        window._image_panels[first].canvas.set_auto_detect_overlays(moved, quiet_lanes=True)
        window._on_quant_boxes_edited(first, moved)
        window._quant_measure_dirty_slots()
        self._pump(0.2)
        before = [
            (row.image_name, row.role, row.replicate,
             [(m["box_x"], m["box_y"]) for m in row.measurements],
             [round(v, 3) for v in row.values().values()])
            for row in self._rows(window)
        ]

        target = window.save_experiment(self._folder() / "two")
        other = self._open()
        other.open_experiment(target)
        self._wait_opened(other)

        self.assertEqual(
            [
                (row.image_name, row.role, row.replicate,
                 [(m["box_x"], m["box_y"]) for m in row.measurements],
                 [round(v, 3) for v in row.values().values()])
                for row in self._rows(other)
            ],
            before,
        )
        slots = other._loaded_slot_indices()
        self.assertEqual(len(slots), 2)
        self.assertTrue(other._image_panels[slots[1]].canvas.get_geometry_transform().flip_x)
        self.assertFalse(other._image_panels[slots[0]].canvas.get_geometry_transform().flip_x)
        # The flip can still be undone after reopening.
        self.assertEqual(len(other._slot_states[slots[1]]["image_operation_history"]), 1)
        self.assertFalse(other._quant_state(slots[0])["whole_image"])

    def test_opening_replaces_what_was_open(self) -> None:
        window = self._named_window()
        target = window.save_experiment(self._folder() / "run")
        other = self._open(self._two_row_blot(), self._one_row_blot())
        self.assertEqual(len(other._loaded_slot_indices()), 2)

        other.open_experiment(target)
        self._wait_opened(other)

        self.assertEqual(len(other._loaded_slot_indices()), 1)
        self.assertEqual(len(other._converted_documents), 1)
        self.assertEqual([row.name for row in self._rows(other)], ["pERK", "ERK", "Vinculin"])

    def test_a_blot_that_was_listed_but_not_open_comes_back_in_the_list_only(self) -> None:
        window = self._open(self._two_row_blot(), self._one_row_blot())
        first, second = window._loaded_slot_indices()
        window._on_panel_remove_requested(second)
        self._pump(0.1)
        self.assertEqual(len(window._converted_documents), 2)

        target = window.save_experiment(self._folder() / "run")
        manifest = experiment_file.read_manifest(target)
        self.assertEqual([(i["name"], i["open"]) for i in manifest["images"]],
                         [("blot1.tif", True), ("blot2.tif", False)])
        other = self._open()
        with patch("gui.main_window_upload.MessageBox.information") as told:
            other.open_experiment(target)
            self._wait_opened(other)

        told.assert_not_called()
        self.assertEqual(len(other._loaded_slot_indices()), 1)
        self.assertEqual(
            sorted(entry["source"].name for entry in other._converted_documents.values()),
            ["blot1.tif", "blot2.tif"],
        )
        self.assertEqual(len(self._rows(other)), 2)
        self.assertFalse(other._experiment_has_unsaved_changes())

    def test_opening_a_second_experiment_removes_the_copies_of_the_first(self) -> None:
        window = self._named_window()
        target = window.save_experiment(self._folder() / "run")
        other = self._open()
        other.open_experiment(target)
        self._wait_opened(other)
        first_copies = list(other._experiment_dirs)

        other.open_experiment(target)
        self._wait_opened(other)

        self.assertEqual(len(other._experiment_dirs), 1)
        self.assertFalse(first_copies[0].exists())
        self.assertTrue(other._experiment_dirs[0].exists())
        self.assertEqual([row.name for row in self._rows(other)], ["pERK", "ERK", "Vinculin"])

    def test_a_file_that_is_not_an_experiment_changes_nothing(self) -> None:
        window = self._named_window()
        wrong = self._folder() / "notes.wbexp"
        wrong.write_text("not a zip")

        with patch("gui.main_window_experiment.MessageBox.warning") as warned:
            self.assertFalse(window.open_experiment(wrong))

        warned.assert_called_once()
        self.assertEqual([row.name for row in self._rows(window)], ["pERK", "ERK", "Vinculin"])

    def test_a_blot_that_was_moved_away_is_named_instead_of_saving_half_a_file(self) -> None:
        # A compressed blot: one that is read straight from its file cannot be
        # moved away on Windows while it is open.
        window = self._named_window(tiff_compression="tiff_lzw")
        Path(self._rows(window)[0].image_key).unlink()
        target = self._folder() / "run.wbexp"

        with self.assertRaisesRegex(ExperimentFileError, "blot1.tif is no longer where"):
            window.save_experiment(target)

        self.assertFalse(target.exists())


class ClosedBlotTests(FlowCase):
    """A blot whose window was closed keeps its boxes, roles and names (Skye, Dec 31 2026).

    The windows hold four blots, so an experiment of more is worked through a
    few at a time.  What was measured on a blot must still be there when the
    blot is opened again, on the same day or from the experiment file.
    """

    _wait_opened = ExperimentFlowTests._wait_opened
    _named_window = ExperimentFlowTests._named_window
    _folder = ExperimentFlowTests._folder

    @staticmethod
    def _facts(window: MainWindow) -> list[tuple]:
        return [
            (row.name, row.role, [round(v, 3) for v in row.values().values()])
            for row in window._quant_session.rows()
        ]

    def _slot_of(self, window: MainWindow, image_key: str) -> int:
        return next(
            i for i in window._loaded_slot_indices() if window._slot_states[i]["path"] == image_key
        )

    def _open_from_list(self, window: MainWindow, source: Path) -> None:
        key = next(
            key for key, entry in window._converted_documents.items()
            if Path(entry["source"]).name == Path(source).name
        )
        window._open_uploaded_file_entry(key)
        deadline = time.time() + 30
        while time.time() < deadline and not window._quant_session.rows():
            self._app.processEvents()
            time.sleep(0.01)
        self._pump(0.2)

    def test_boxes_roles_and_names_come_back_when_the_blot_is_opened_again(self) -> None:
        window = self._named_window()
        image = self._rows(window)[0].image_key
        source = window._source_file_for(image)
        slot = self._slot_of(window, image)
        boxes = window._quant_boxes_signature(window._quant_state(slot))
        facts = self._facts(window)
        cells = [self._cell(window, 2, group) for group in range(6)]
        self.assertTrue(boxes and facts)

        window._on_panel_remove_requested(slot)
        self._pump(0.1)
        self.assertEqual(window._quant_session.rows(), [])

        self._open_from_list(window, source)

        slot = self._slot_of(window, image)
        self.assertEqual(window._quant_boxes_signature(window._quant_state(slot)), boxes)
        self.assertEqual(self._facts(window), facts)
        self.assertEqual([self._cell(window, 2, group) for group in range(6)], cells)

    def test_a_blot_taken_off_uploaded_files_starts_afresh(self) -> None:
        window = self._named_window()
        image = self._rows(window)[0].image_key
        source = window._source_file_for(image)
        window._on_panel_remove_requested(self._slot_of(window, image))
        key = next(iter(window._converted_documents))
        window._remove_uploaded_file_entry(key)

        self.assertEqual(window._kept_blots, {})

    def test_the_file_holds_the_boxes_of_a_closed_blot(self) -> None:
        window = self._named_window()
        image = self._rows(window)[0].image_key
        source = window._source_file_for(image)
        slot = self._slot_of(window, image)
        boxes = window._quant_boxes_signature(window._quant_state(slot))
        facts = self._facts(window)
        # A second blot stays open: an experiment is saved with a blot in a window.
        other_blot = self._folder() / "other.tif"
        from PIL import Image
        Image.fromarray(self._two_row_blot()).save(other_blot)
        window._import_paths([str(other_blot)])
        deadline = time.time() + 30
        while time.time() < deadline and len(window._loaded_slot_indices()) < 2:
            self._app.processEvents()
            time.sleep(0.01)
        self._pump(0.3)
        window._on_panel_remove_requested(slot)
        self._pump(0.1)

        target = window.save_experiment(self._folder() / "closed")
        self.assertFalse(window._experiment_has_unsaved_changes())

        reopened = self._open()
        self.assertTrue(reopened.open_experiment(target))
        self._wait_opened(reopened)
        self.assertFalse(reopened._experiment_has_unsaved_changes())
        self.assertEqual(len(reopened._loaded_slot_indices()), 1)
        self.assertEqual(reopened._quant_session.rows(), [])

        self._open_from_list(reopened, source)

        key = self._rows(reopened)[0].image_key
        slot = self._slot_of(reopened, key)
        self.assertEqual(reopened._quant_boxes_signature(reopened._quant_state(slot)), boxes)
        self.assertEqual(self._facts(reopened), facts)


class UnsavedWorkTests(FlowCase):
    def test_nothing_measured_is_nothing_to_lose(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)

        self.assertFalse(window._experiment_has_unsaved_changes())

    def test_measured_bands_are_unsaved_until_saved_and_again_after_a_change(self) -> None:
        window = self._open(self._two_row_blot())
        self.assertTrue(window._experiment_has_unsaved_changes())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)

        window.save_experiment(Path(folder.name) / "run")
        self.assertFalse(window._experiment_has_unsaved_changes())

        # Picking another image, or looking at the chart, is not a change.
        window._embedded_column_table.fit_figure_preview()
        self._pump(0.2)
        self.assertFalse(window._experiment_has_unsaved_changes())

        edit = window.results_panel.name_edit(0)
        edit.setText("MEK")
        edit.editingFinished.emit()
        self.assertTrue(window._experiment_has_unsaved_changes())

    def test_closing_asks_and_cancel_keeps_the_window_open(self) -> None:
        window = self._open(self._two_row_blot())
        window.ask_before_discarding = True
        self.addCleanup(setattr, window, "ask_before_discarding", False)

        with patch.object(MainWindow, "_ask_unsaved_choice", return_value="cancel") as asked:
            self.assertFalse(window.close())
        asked.assert_called_once()
        self.assertTrue(window.isVisible())

        with patch.object(MainWindow, "_ask_unsaved_choice", return_value="discard"):
            self.assertTrue(window.close())

    def test_save_on_closing_writes_the_file_first(self) -> None:
        window = self._open(self._two_row_blot())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = Path(folder.name) / "kept.wbexp"
        window.ask_before_discarding = True
        self.addCleanup(setattr, window, "ask_before_discarding", False)

        with (
            patch.object(MainWindow, "_ask_unsaved_choice", return_value="save"),
            patch("gui.main_window_experiment.QFileDialog.getSaveFileName",
                  return_value=(str(target), "")),
        ):
            self.assertTrue(window.close())

        self.assertEqual(len(experiment_file.read_manifest(target)["images"]), 1)

    def test_a_saved_window_closes_without_a_question(self) -> None:
        window = self._open(self._two_row_blot())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        window.save_experiment(Path(folder.name) / "run")
        window.ask_before_discarding = True
        self.addCleanup(setattr, window, "ask_before_discarding", False)

        with patch.object(MainWindow, "_ask_unsaved_choice") as asked:
            self.assertTrue(window.close())
        asked.assert_not_called()


    def test_save_to_the_known_file_says_so_where_the_eye_is(self) -> None:
        """Save Experiment writes without a dialog once the file is known: a card says it did."""
        window = self._open(self._two_row_blot())
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        target = window.save_experiment(Path(folder.name) / "run")
        before = target.stat().st_mtime_ns
        time.sleep(0.02)

        with patch("gui.main_window_experiment.QFileDialog.getSaveFileName") as asked:
            window._act_save_experiment.trigger()
            self._pump(0.1)

        asked.assert_not_called()
        self.assertGreater(target.stat().st_mtime_ns, before)
        notice = window._experiment_notice
        self.assertTrue(notice.isVisible())
        self.assertIn("run.wbexp", notice.text())
        self.assertIn("run.wbexp", window._status_bar.currentMessage())
        below = window._experiment_btn.mapTo(window, window._experiment_btn.rect().bottomLeft())
        self.assertGreater(notice.y(), below.y())

    def test_save_with_nothing_open_says_so_on_the_card(self) -> None:
        window = MainWindow()
        self.addCleanup(window.close)
        window.show()
        self._pump(0.1)

        with patch("gui.main_window_experiment.QFileDialog.getSaveFileName") as asked:
            window._act_save_experiment.trigger()
            self._pump(0.1)

        asked.assert_not_called()
        self.assertIn("Import a blot first", window._experiment_notice.text())


class NewExperimentCase(FlowCase):
    """Helpers for work that is cleared or opened again in the same window."""

    def _window(self, *blots, **kwargs) -> MainWindow:
        window = self._open(*(blots or (self._two_row_blot(),)), **kwargs)
        window.ask_before_discarding = True
        self.addCleanup(setattr, window, "ask_before_discarding", False)
        return window

    def _folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    @staticmethod
    def _content(window: MainWindow) -> dict:
        """Everything of the experiment that a new window has too."""
        return {
            "state": window._experiment_state(),
            "size": (window._embedded_column_table._samples, window._embedded_column_table._replicates),
            "files": window._files_list.count(),
            "listed": (dict(window._converted_documents), dict(window._unlisted_documents)),
            "kept": dict(window._kept_blots),
            "origins": dict(window._experiment_origins),
            "undo": list(window._quant_undo_stack),
            "path": window._experiment_path,
            "signature": window._experiment_saved_signature,
            "title": window.windowTitle(),
            "empty": (window._empty_state.isVisible(), window._viewer_container.isVisible()),
            "data": window._embedded_column_table.has_data(),
        }

    def _assert_as_new(self, window: MainWindow) -> None:
        new = self._open()
        self.assertEqual(self._content(window), self._content(new))

    def _wait_loaded(self, window: MainWindow) -> None:
        end = time.time() + 20
        while time.time() < end:
            self._pump(0.05)
            slots = window._loaded_slot_indices()
            if slots and not window._image_panels[slots[0]].canvas.is_loading():
                break
        self._pump(0.2)
        self.assertEqual(len(window._loaded_slot_indices()), 1)


class ResetAllTests(NewExperimentCase):
    """One click ends the experiment: the app is as if it was just opened."""

    def test_the_button_stands_beside_export(self) -> None:
        window = self._open()

        self.assertEqual(window._reset_all_btn.text(), "Reset All")
        self.assertTrue(window._reset_all_btn.isVisible())
        self.assertGreater(window._reset_all_btn.x(), window._export_btn.x())
        self.assertLess(window._reset_all_btn.x(), window._tutorial_btn.x())

    def test_saved_work_is_cleared_at_once_and_its_file_is_left_alone(self) -> None:
        window = self._window()
        window._open_layout_workspace()
        self._pump(0.2)
        self.assertIsNotNone(window._figure_mode_window.saved_state())
        window._figure_mode_window._auto_fit_h_margin.setValue(9)
        target = window.save_experiment(self._folder() / "first")
        before = target.read_bytes()

        with patch.object(MainWindow, "_ask_unsaved_choice") as asked:
            window._reset_all_btn.click()
            self._pump(0.3)

        asked.assert_not_called()
        self.assertIsNone(window._figure_mode_window.saved_state())
        self.assertEqual(window._figure_mode_window._auto_fit_h_margin.value(), 2)
        self._assert_as_new(window)
        self.assertEqual(target.read_bytes(), before)

        # The next experiment goes to a file of its own.
        second = self._folder() / "second.wbexp"
        blot = self._folder() / "next.tif"
        Image.fromarray(self._two_row_blot()).save(blot)
        window._import_paths([str(blot)])
        self._wait_loaded(window)
        with patch("gui.main_window_experiment.QFileDialog.getSaveFileName",
                   return_value=(str(second), "")) as where:
            window._act_save_experiment.trigger()
        where.assert_called_once()
        self.assertTrue(second.is_file())
        self.assertEqual(target.read_bytes(), before)

    def test_unsaved_work_is_asked_about_and_cancel_keeps_it(self) -> None:
        window = self._window()
        before = window._experiment_signature()

        with patch.object(MainWindow, "_ask_unsaved_choice", return_value="cancel") as asked:
            window._reset_all_btn.click()
        asked.assert_called_once()
        self.assertEqual(window._experiment_signature(), before)

        # A save that was called off keeps everything too.
        with (
            patch.object(MainWindow, "_ask_unsaved_choice", return_value="save"),
            patch("gui.main_window_experiment.QFileDialog.getSaveFileName", return_value=("", "")),
        ):
            window._reset_all_btn.click()
        self.assertEqual(window._experiment_signature(), before)

        with patch.object(MainWindow, "_ask_unsaved_choice", return_value="discard"):
            window._reset_all_btn.click()
        self._pump(0.2)
        self._assert_as_new(window)

    def test_save_on_reset_writes_the_file_first(self) -> None:
        window = self._window()
        target = self._folder() / "kept.wbexp"

        with (
            patch.object(MainWindow, "_ask_unsaved_choice", return_value="save"),
            patch("gui.main_window_experiment.QFileDialog.getSaveFileName",
                  return_value=(str(target), "")),
        ):
            window._reset_all_btn.click()
        self._pump(0.2)

        self.assertEqual(len(experiment_file.read_manifest(target)["images"]), 1)
        self._assert_as_new(window)

    def test_a_blot_without_a_box_is_asked_about_too(self) -> None:
        window = self._window(detect=False)

        with patch.object(MainWindow, "_ask_unsaved_choice", return_value="cancel") as asked:
            window._reset_all_btn.click()

        asked.assert_called_once()

    def test_an_empty_app_is_reset_without_a_question(self) -> None:
        window = self._open()
        window.ask_before_discarding = True

        with (
            patch.object(MainWindow, "_ask_unsaved_choice") as asked,
            patch("gui.main_window_experiment.MessageBox.question") as question,
        ):
            window._reset_all_btn.click()

        asked.assert_not_called()
        question.assert_not_called()
        self._assert_as_new(window)

    def test_work_whose_windows_are_all_closed_is_asked_about_saved_and_opened(self) -> None:
        window = self._window()
        window._on_panel_remove_requested(window._loaded_slot_indices()[0])
        self._pump(0.1)
        self.assertTrue(window._experiment_has_unsaved_changes())
        target = self._folder() / "closed.wbexp"

        with (
            patch.object(MainWindow, "_ask_unsaved_choice", return_value="save"),
            patch("gui.main_window_experiment.QFileDialog.getSaveFileName",
                  return_value=(str(target), "")),
        ):
            window._reset_all_btn.click()
        self._pump(0.2)
        self._assert_as_new(window)

        self.assertTrue(window.open_experiment(target))
        self._wait_loaded(window)
        self._pump(0.5)
        self.assertTrue(window._quant_session.has_rows())
        self.assertFalse(window._experiment_has_unsaved_changes())

    def test_blots_deleted_one_by_one_leave_nothing_to_ask_about(self) -> None:
        """Skye, Dec 31 2026: everything was deleted, and the app still asked to save."""
        window = self._window()
        target = window.save_experiment(self._folder() / "run")
        before = target.read_bytes()
        window._on_panel_remove_requested(window._loaded_slot_indices()[0])
        for key in list(window._converted_documents):
            window._remove_uploaded_file_entry(key)

        with patch.object(MainWindow, "_ask_unsaved_choice") as asked:
            self.assertTrue(window.close())

        asked.assert_not_called()
        self.assertEqual(target.read_bytes(), before)


class ExportedExperimentTests(NewExperimentCase):
    """The export folder holds the experiment, to be opened and edited later."""

    def test_the_exported_file_brings_everything_back(self) -> None:
        window = self._window()
        edit = window.results_panel.name_edit(0)
        edit.setText("MEK")
        edit.editingFinished.emit()
        window._open_layout_workspace()
        self._pump(0.3)
        folder, written, _skipped = window.export_package(self._folder())
        exported = f"{folder.name}.wbexp"
        self.assertIn(exported, [name for name, _what in written])
        self.assertIn(exported, (folder / "methods.txt").read_text(encoding="utf-8"))
        rows = [(row.name, row.role) for row in window._quant_session.rows()]
        table = window._quant_session.table()

        # The export keeps the work: nothing to ask about, and Save asks for a file.
        with patch.object(MainWindow, "_ask_unsaved_choice") as asked:
            window._reset_all_btn.click()
        asked.assert_not_called()
        self._pump(0.2)
        self._assert_as_new(window)

        self.assertTrue(window.open_experiment(folder / exported))
        self._wait_loaded(window)
        self._pump(0.5)
        self.assertEqual([(row.name, row.role) for row in window._quant_session.rows()], rows)
        self.assertEqual(window._quant_session.table(), table)
        self.assertIsNotNone(window._figure_mode_window.saved_state())

    def test_an_experiment_with_its_own_file_keeps_that_file(self) -> None:
        window = self._window()
        own = window.save_experiment(self._folder() / "own")
        before = own.read_bytes()
        edit = window.results_panel.name_edit(0)
        edit.setText("MEK")
        edit.editingFinished.emit()

        window.export_package(self._folder())

        self.assertEqual(window._experiment_path, own)
        self.assertEqual(own.read_bytes(), before)
        # The change is in the export, but the file of the experiment lacks it.
        self.assertTrue(window._experiment_has_unsaved_changes())

    def test_a_batch_run_writes_no_experiment(self) -> None:
        window = self._window()
        folder, _written, _skipped = window.export_package(self._folder(), raw_files=False)
        self.assertEqual(list(folder.glob("*.wbexp")), [])


class RecentExperimentsTests(FlowCase):
    def _window_with_config(self):
        """A window whose settings live in a folder of this test."""
        from utils.persistence import AppPersistence

        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        window = self._open(self._two_row_blot())
        window._persistence = AppPersistence(Path(folder.name) / "settings")
        return window, Path(folder.name)

    def test_saved_files_are_listed_newest_first_and_missing_ones_drop_out(self) -> None:
        window, folder = self._window_with_config()
        first = window.save_experiment(folder / "first")
        second = window.save_experiment(folder / "second")

        self.assertEqual(window._persistence.recent_experiments(), [second, first])
        dialog = RecentExperimentsDialog(window)
        self.assertEqual(dialog.paths(), [second, first])

        first.unlink()
        self.assertEqual(window._persistence.recent_experiments(), [second])

    def test_moving_to_the_trash_asks_first_and_removes_the_file_itself(self) -> None:
        from PySide6.QtWidgets import QMessageBox

        window, folder = self._window_with_config()
        saved = window.save_experiment(folder / "run")
        dialog = RecentExperimentsDialog(window)

        with (
            patch("gui.main_window_experiment.MessageBox.question",
                  return_value=QMessageBox.StandardButton.No),
            patch("gui.main_window_experiment.QFile.moveToTrash") as trashed,
        ):
            dialog._trash_selected()
        trashed.assert_not_called()
        self.assertEqual(dialog.paths(), [saved])

        def to_trash(path: str) -> bool:
            Path(path).unlink()
            return True

        with (
            patch("gui.main_window_experiment.MessageBox.question",
                  return_value=QMessageBox.StandardButton.Yes),
            patch("gui.main_window_experiment.QFile.moveToTrash", side_effect=to_trash) as trashed,
        ):
            dialog._trash_selected()

        trashed.assert_called_once_with(str(saved))
        self.assertEqual(dialog.paths(), [])
        self.assertEqual(window._persistence.recent_experiments(), [])
        # What is open stays, as work that is not saved anywhere any more.
        self.assertIsNone(window._experiment_path)
        self.assertTrue(window._experiment_has_unsaved_changes())
        self.assertEqual(len(window._loaded_slot_indices()), 1)


if __name__ == "__main__":
    unittest.main()


class BackgroundMethodTests(FlowCase):
    """How the background is found belongs to the experiment."""

    _wait_opened = ExperimentFlowTests._wait_opened
    _named_window = ExperimentFlowTests._named_window
    _folder = ExperimentFlowTests._folder

    def _net(self, window: MainWindow) -> list[float]:
        return [m["Net IntDen"] for row in self._rows(window) for m in row.measurements]

    def test_new_work_uses_the_lane_profile_and_the_strips_can_be_chosen(self) -> None:
        window = self._named_window()
        self.assertEqual(window._quant_session.background_method, "profile")
        self.assertTrue(window._background_method_actions["profile"].isChecked())
        profile = self._net(window)
        sources = {m["Background from"] for row in self._rows(window) for m in row.measurements}
        self.assertTrue(all(source.startswith("lane profile: ") for source in sources))
        canvas = window._image_panels[window._loaded_slot_indices()[0]].canvas
        # The two ends of every baseline are known; the lines are drawn for
        # the boxes that are selected, and none before a box is clicked.
        self.assertEqual(len(canvas.auto_band_baseline_marks()), len(profile))
        self.assertEqual(len(canvas._auto_bg_strip_items), 0)
        items = canvas._ordered_auto_band_items_row_major()
        items[0].setSelected(True)
        self.assertEqual(len(canvas._auto_bg_strip_items), 2)
        for item in items:
            item.setSelected(True)
        self.assertEqual(len(canvas._auto_bg_strip_items), 2 * len(profile))
        canvas.scene().clearSelection()
        self.assertEqual(len(canvas._auto_bg_strip_items), 0)

        window._background_method_actions["strips"].trigger()
        self._pump(0.05)
        strips = self._net(window)
        sources = {m["Background from"] for row in self._rows(window) for m in row.measurements}
        self.assertFalse(any(source.startswith("lane profile") for source in sources))
        self.assertNotEqual(strips, profile)
        self.assertEqual(canvas.auto_band_baseline_marks(), [])
        self.assertTrue(canvas._auto_bg_strip_items)            # the strips are shown again

        window._background_method_actions["profile"].trigger()
        self._pump(0.05)
        self.assertEqual(self._net(window), profile)

    def test_the_method_comes_back_with_the_experiment(self) -> None:
        window = self._named_window()
        window._set_background_method("strips")
        strips = self._net(window)
        path = self._folder() / "strips.wbexp"
        self.assertTrue(window._save_experiment_to(path))
        other = self._open()
        self.assertEqual(other._quant_session.background_method, "profile")
        self.assertTrue(other.open_experiment(path))
        self._wait_opened(other)
        self.assertEqual(other._quant_session.background_method, "strips")
        self.assertTrue(other._background_method_actions["strips"].isChecked())
        self.assertEqual(self._net(other), strips)

    def test_an_experiment_of_version_one_keeps_the_numbers_it_was_saved_with(self) -> None:
        window = self._named_window()
        window._set_background_method("strips")
        strips = self._net(window)
        path = self._folder() / "old.wbexp"
        self.assertTrue(window._save_experiment_to(path))
        # As version 1.0 wrote it: no word on the background method.
        with zipfile.ZipFile(path) as archive:
            members = {name: archive.read(name) for name in archive.namelist()}
        manifest = json.loads(members[experiment_file.MANIFEST_NAME].decode("utf-8"))
        del manifest["session"]["background_method"]
        members[experiment_file.MANIFEST_NAME] = json.dumps(manifest).encode("utf-8")
        with zipfile.ZipFile(path, "w") as archive:
            for name, data in members.items():
                archive.writestr(name, data)
        other = self._open()
        self.assertTrue(other.open_experiment(path))
        self._wait_opened(other)
        self.assertEqual(other._quant_session.background_method, "strips")
        self.assertEqual(self._net(other), strips)
        # Closing it brings the default back for new work.
        other._close_experiment()
        self.assertEqual(other._quant_session.background_method, "profile")

    def test_a_box_set_by_hand_is_summed_over_its_own_rows_and_comes_back(self) -> None:
        # One band per box: a box whose top or bottom the user set is measured
        # like any other (the baseline no longer ends inside it); its value is
        # of the rows it holds.
        window = self._named_window()
        slot = window._loaded_slot_indices()[0]
        canvas = window._image_panels[slot].canvas
        before = self._net(window)
        item = canvas._ordered_auto_band_items_row_major()[0]
        # As when the user drags the bottom of the first box up by three rows.
        rect = item.scene_rect()
        rect.setBottom(rect.bottom() - 3)
        item._set_scene_rect(rect)
        item.set_limits_by_hand(True)
        canvas._emit_auto_rois_changed()
        self._pump(0.4)
        rois = window._quant_band_rois(slot)
        self.assertFalse(any(roi["profile"]["limited"] for roi in rois))
        self.assertFalse(any(near["profile"]["limited"] for near in rois[0]["robustness"]))
        first = window._quant_session.rows()[0].measurements[0]
        self.assertEqual(first["Area"], int(first["box_width"] * first["box_height"]))
        self.assertLess(self._net(window)[0], before[0])            # three rows of the band left out
        self.assertEqual(self._net(window)[1:], before[1:])

        path = self._folder() / "by_hand.wbexp"
        self.assertTrue(window._save_experiment_to(path))
        other = self._open()
        self.assertTrue(other.open_experiment(path))
        self._wait_opened(other)
        self.assertEqual(self._net(other), self._net(window))

    def test_dragging_the_top_or_bottom_of_a_box_marks_it_as_set_by_hand(self) -> None:
        from PySide6.QtCore import QEvent
        from PySide6.QtWidgets import QGraphicsSceneMouseEvent

        window = self._named_window()
        canvas = window._image_panels[window._loaded_slot_indices()[0]].canvas
        side, bottom = canvas._ordered_auto_band_items_row_major()[:2]
        for item, handle, change in ((side, "right", "setRight"), (bottom, "bottom", "setBottom")):
            rect = item.scene_rect()
            item._active_handle, item._start_scene_rect = handle, item.scene_rect()
            getattr(rect, change)((rect.right() if handle == "right" else rect.bottom()) - 2)
            item._set_scene_rect(rect)
            item.mouseReleaseEvent(QGraphicsSceneMouseEvent(QEvent.Type.GraphicsSceneMouseRelease))
        self.assertFalse(side.limits_by_hand())      # a new width says nothing about the rows
        self.assertTrue(bottom.limits_by_hand())
        marked = [
            bool(band.get("limits_by_hand"))
            for frame in canvas.get_auto_detections() for band in frame["bands"]
        ]
        self.assertEqual(sum(marked), 1)

    def test_where_two_close_bands_part_is_marked_on_the_boxes(self) -> None:
        window = self._named_window()
        canvas = window._image_panels[window._loaded_slot_indices()[0]].canvas
        measured = [m for row in self._rows(window) for m in row.measurements]
        # The bands of this blot stand alone: nothing to part, no notice.
        self.assertTrue(all(m["band_divides"] == [] for m in measured))
        self.assertFalse(any(m["Joined bands"] for m in measured))
        self.assertEqual(canvas.auto_band_divide_marks(), [])
        lines = len(canvas._auto_bg_strip_items)

        items = canvas._ordered_auto_band_items_row_major()
        row = int(items[0].scene_rect().y()) + 4
        canvas.set_auto_band_divides([[row]] + [[] for _item in items[1:]])
        marks = canvas.auto_band_divide_marks()
        self.assertEqual(len(marks), 1)
        self.assertEqual(marks[0][1], [row])
        self.assertEqual(len(canvas._auto_bg_strip_items), lines + 1)   # one dotted line
        # A box that is moved loses its mark until it is measured again.
        rect = items[0].scene_rect()
        rect.translate(0, 3)
        items[0]._set_scene_rect(rect)
        self.assertEqual(canvas.auto_band_divide_marks(), [])

    def test_the_marks_switch_is_named_after_what_it_shows(self) -> None:
        window = self._named_window()
        check = window.param_panel._bg_strips_check
        self.assertEqual(check.text(), "Baseline marks")
        window._set_background_method("strips")
        self.assertEqual(check.text(), "Background strips")
        window._set_background_method("profile")
        self.assertEqual(check.text(), "Baseline marks")
