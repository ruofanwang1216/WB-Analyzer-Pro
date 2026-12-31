"""The batch run: experiments and blots go through the app's own steps without the window."""
from __future__ import annotations

import csv
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image
from PySide6.QtWidgets import QMessageBox

import batch
from gui.localization import MessageBox
from gui.main_window import MainWindow
from test_densitometry_workbook import sheet_table
from test_quantify_flow import FlowCase


def _table(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as handle:
        return list(csv.DictReader(handle))


class InputTests(unittest.TestCase):
    def setUp(self) -> None:
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.folder = Path(self._folder.name)

    def test_a_folder_stands_for_the_experiments_and_blots_inside_it(self) -> None:
        for name in ("b.tif", "a.wbexp", "notes.txt", ".hidden.tif", "c.SCN"):
            (self.folder / name).write_bytes(b"")
        (self.folder / "deeper").mkdir()
        (self.folder / "deeper" / "d.tif").write_bytes(b"")
        single = self.folder / "elsewhere.tif"

        found = batch.collect_inputs([str(self.folder), str(single)], {".tif", ".tiff", ".scn"})

        self.assertEqual(
            [path.name for path in found], ["a.wbexp", "b.tif", "c.SCN", "elsewhere.tif"]
        )

    def test_two_inputs_with_one_name_get_their_own_folders(self) -> None:
        taken: set[str] = set()
        names = [
            batch.output_name(Path(text), taken)
            for text in ("/one/blot.tif", "/two/blot.scn", "/three/Blot.tif")
        ]
        self.assertEqual(names, ["blot", "blot (2)", "Blot (3)"])

    def test_arguments(self) -> None:
        arguments = batch.parse_arguments(["--out", "there", "--lanes", "8", "a.wbexp", "b.tif"])
        self.assertEqual(
            (arguments.out, arguments.lanes, arguments.inputs), ("there", 8, ["a.wbexp", "b.tif"])
        )
        self.assertIsNone(batch.parse_arguments(["a.tif"]).lanes)

    def test_message_boxes_are_written_down_and_put_back(self) -> None:
        before = MessageBox.__dict__["warning"]
        with batch._QuietBoxes() as boxes:
            MessageBox.warning(None, "Open Experiment", "This file\ncannot be read.")
            answer = MessageBox.question(None, "Close", "Discard the work?")
            self.assertEqual(boxes.take(), [
                "Open Experiment: This file cannot be read.", "Close: Discard the work?",
            ])
            self.assertEqual(boxes.take(), [])
        self.assertEqual(answer, QMessageBox.StandardButton.No)
        self.assertIs(MessageBox.__dict__["warning"], before)


class BatchRunTests(FlowCase):
    def setUp(self) -> None:
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.folder = Path(self._folder.name)
        self.out = self.folder / "out"

    def _run(self, *inputs: Path | str, lanes: int | None = None) -> int:
        arguments = ["--out", str(self.out)]
        if lanes is not None:
            arguments += ["--lanes", str(lanes)]
        arguments += [str(item) for item in inputs]
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch("gui.main_window.AppPersistence.read_config", return_value={"ui": {}}),
            patch("builtins.print"),
        ):
            return batch.run_batch(self._app, batch.parse_arguments(arguments))

    def _blot_file(self, name: str = "blot.tif", image=None) -> Path:
        path = self.folder / name
        Image.fromarray(self._two_row_blot() if image is None else image).save(path)
        return path

    def test_a_blot_is_detected_measured_and_exported(self) -> None:
        blot = self._blot_file()

        code = self._run(blot)

        self.assertEqual(code, 0)
        summary = _table(self.out / batch.SUMMARY_FILE)
        self.assertEqual(len(summary), 1)
        line = summary[0]
        self.assertEqual(
            (line["Kind"], line["Status"], line["Band rows"], line["Boxes"]),
            ("image", "exported", "2", "12"),
        )
        export = Path(line["Export folder"])
        self.assertEqual(export, self.out / "blot")
        for name in ("densitometry_results.xlsx", "densitometry.pzfx", "densitometry_figures/",
                     "figure.pdf", "uncropped_blots_labeled.pdf", "analysis_record.json",
                     "methods.txt"):
            self.assertTrue((export / name).exists(), name)
            self.assertIn(name, line["Files"])
        bands = _table(self.out / batch.BANDS_FILE)
        self.assertEqual(len(bands), 12)
        self.assertEqual({record["Input"] for record in bands}, {str(blot)})
        self.assertEqual([record["Lane"] for record in bands[:6]], list("123456"))
        # The same numbers as the window shows for this blot.
        window = self._open(self._two_row_blot())
        shown = [record["Band intensity (net volume)"] for record in window._quant_session.records()]
        self.assertEqual([float(record["Band intensity (net volume)"]) for record in bands], shown)

    def test_a_saved_experiment_is_repeated_with_its_names_and_boxes(self) -> None:
        window = self._open(self._two_row_blot())
        for index, name in enumerate(["pERK", "GAPDH"]):
            field = window.results_panel.name_edit(index)
            field.setText(name)
            field.editingFinished.emit()
        self._pump()
        saved = window.save_experiment(self.folder / "run one.wbexp")
        expected = [
            (record["Protein"], record["Lane"], record["Band intensity (net volume)"])
            for record in window._quant_session.records()
        ]

        code = self._run(saved)

        self.assertEqual(code, 0)
        line = _table(self.out / batch.SUMMARY_FILE)[0]
        self.assertEqual((line["Kind"], line["Status"]), ("experiment", "exported"))
        bands = _table(self.out / batch.BANDS_FILE)
        self.assertEqual(
            [(r["Protein"], int(r["Lane"]), float(r["Band intensity (net volume)"])) for r in bands],
            expected,
        )
        self.assertNotIn("Size (kDa)", bands[0])
        record = json.loads((self.out / "run one" / "analysis_record.json").read_text("utf-8"))
        self.assertEqual(record["experiment_file"], str(saved))

    def test_one_input_leaves_nothing_in_the_data_table_for_the_next(self) -> None:
        # An experiment with its own group names and control group, saved by a build
        # that still offered raw volumes and with them chosen,
        # then a plain blot: the blot is worked out as if it had been run alone.
        from core.quant_session import METRIC_RAW
        from gui.figure_generation import CONTROL_AUTOMATIC, CONTROL_CHOSEN

        window = self._open(self._two_row_blot())
        table = window._embedded_column_table
        table._group_names[2] = "Rescue"
        table._negative_btn.click()
        table._on_group_header_clicked(2)
        window._on_quant_metric_changed(METRIC_RAW)
        self._pump()
        saved = window.save_experiment(self.folder / "with choices.wbexp")
        blot = self._blot_file()

        self.assertEqual(self._run(saved, blot), 0)

        def chart(folder: str) -> dict:
            record = json.loads((self.out / folder / "analysis_record.json").read_text("utf-8"))
            return record | {"values": sheet_table(
                self.out / folder / "densitometry_results.xlsx", "Chart values"
            )}

        first, second = chart("with choices"), chart("blot")
        self.assertEqual(first["chart"][0]["control_group"], "Rescue")
        self.assertEqual(first["chart"][0]["control_group_is"], CONTROL_CHOSEN)
        # Raw volumes are no longer offered: the file opens with the band intensity.
        self.assertEqual(first["value_used"], "net_volume")
        # The blot after it: default names, the first group as control group, band intensities.
        self.assertEqual(second["chart"][0]["control_group"], "Group A")
        self.assertEqual(second["chart"][0]["control_group_is"], CONTROL_AUTOMATIC)
        self.assertEqual(second["chart"][0]["groups"][2], "Group C")
        self.assertEqual(second["value_used"], "net_volume")
        self.assertIn("Rescue", first["values"].columns)
        self.assertEqual(list(second["values"].columns)[1:4],
                         ["Lane 1 (Group A)", "Lane 2 (Group B)", "Lane 3 (Group C)"])
        self.assertEqual(float(second["values"].iloc[0, 1]), 1.0)
        # ... and the same numbers as when it is the only input.
        self.out = self.folder / "alone"
        self.assertEqual(self._run(blot), 0)
        alone = chart("blot")
        self.assertEqual(second["chart"], alone["chart"])
        self.assertEqual(second["data_table"], alone["data_table"])

    def test_lanes_are_used_for_detect_band(self) -> None:
        blot = self._blot_file()

        self.assertEqual(self._run(blot, lanes=3), 0)

        line = _table(self.out / batch.SUMMARY_FILE)[0]
        self.assertEqual((line["Band rows"], line["Boxes"]), ("2", "6"))

    def test_what_cannot_be_run_is_reported_and_the_rest_goes_on(self) -> None:
        good = self._blot_file("good.tif")
        broken = self.folder / "broken.wbexp"
        broken.write_bytes(b"not an experiment")
        missing = self.folder / "missing.tif"

        code = self._run(missing, broken, good)

        self.assertEqual(code, 1)
        summary = _table(self.out / batch.SUMMARY_FILE)
        self.assertEqual(
            [line["Status"] for line in summary], ["failed", "failed", "exported"]
        )
        self.assertEqual(summary[0]["Notes"], "the file was not found")
        self.assertIn("Open Experiment", summary[1]["Notes"])
        self.assertEqual(len(_table(self.out / batch.BANDS_FILE)), 12)

    def test_the_window_asks_about_unsaved_work_again_afterwards(self) -> None:
        asked = MainWindow.ask_before_discarding
        self._run(self._blot_file())
        self.assertEqual(MainWindow.ask_before_discarding, asked)

    def test_an_empty_folder_is_an_error(self) -> None:
        empty = self.folder / "empty"
        empty.mkdir()
        self.assertEqual(self._run(empty), 2)


if __name__ == "__main__":
    unittest.main()
