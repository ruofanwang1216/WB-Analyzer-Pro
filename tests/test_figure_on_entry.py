"""The figure that is there when Figure Layout opens, and the figure inside an experiment file.

Sizes are not typed in Quantify & Plot: the "kDa Marks" switch of Figure
Layout puts a mark beside every strip, and the size is typed there.
"""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from core.quant_session import QuantSession
from core.report_text import before_you_submit, figure_legend
from gui.results_panel import ResultsPanel
from test_quantify_flow import FlowCase


def _row(values, y: float = 10.0) -> list[dict]:
    return [
        {
            "lane": lane, "band": f"#{lane}", "Area": 100, "IntDen": value, "Net IntDen": value,
            "Background": 0.0, "Saturated": 0, "box_x": 20.0 * lane, "box_y": y,
            "box_width": 16.0, "box_height": 8.0,
        }
        for lane, value in enumerate(values, start=1)
    ]


# ── No sizes in Quantify & Plot ──────────────────────────────────────────────


def test_no_size_is_kept_with_a_band_row():
    session = QuantSession()
    session.set_image_rows("a.tif", "a.tif", [_row([10, 20]), _row([8, 8], 40.0)])

    assert not hasattr(session, "set_size")
    assert "Size (kDa)" not in session.records()[0]
    assert set(session.export_state()["images"].get("a.tif", {})) <= {"roles", "names"}


def test_a_saved_state_with_sizes_from_an_earlier_version_still_opens():
    session = QuantSession()
    session.set_image_rows("a.tif", "a.tif", [_row([10, 20]), _row([8, 8], 40.0)])
    state = session.export_state()
    state["images"]["a.tif"] = {"roles": {}, "names": {"1": "pERK"}, "sizes": {"1": "44"}}

    session.import_state(state)

    assert [row.name for row in session.rows()] == ["pERK", ""]


def test_checklist_and_legend_do_not_speak_of_typed_sizes():
    info = {
        "targets": ["pERK"], "loadings": ["Vinculin"], "lane_names": ["Control", "Drug"],
        "replicates": 3, "has_loading": True, "metric": "net", "images": [],
        "proteins": [], "baseline": "Control", "error_bars": "sd",
    }
    assert any("molecular weight markers" in note for note in before_you_submit(info))
    assert "Molecular sizes" not in figure_legend(info)


class NoSizeFieldTests(unittest.TestCase):
    def test_band_rows_has_no_kda_column(self) -> None:
        from PySide6.QtWidgets import QApplication

        self._app = QApplication.instance() or QApplication([])
        session = QuantSession()
        session.set_image_rows("a.tif", "a.tif", [_row([10, 20]), _row([8, 8], 40.0)])
        panel = ResultsPanel()
        self.addCleanup(panel.deleteLater)
        panel.show_session(session)

        table = panel._rows_table
        headers = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
        self.assertNotIn("kDa", headers)
        self.assertFalse(hasattr(panel, "size_edit"))
        self.assertFalse(hasattr(panel, "sizeChanged"))


# ── In the window ────────────────────────────────────────────────────────────


class _FigureCase(FlowCase):
    def _type(self, window, index: int, name: str) -> None:
        edit = window.results_panel.name_edit(index)
        edit.setText(name)
        edit.editingFinished.emit()
        self._pump(0.05)

    def _slots(self, window):
        return window._figure_mode_window._project.panels[0].blot_slots


class FigureOnEntryTests(_FigureCase):
    def test_figure_layout_opens_with_the_measured_figure(self) -> None:
        window = self._open(self._two_row_blot())
        self._type(window, 0, "pERK")
        self._type(window, 1, "Vinculin")

        window._open_layout_workspace()
        self._pump(0.2)

        figure = window._figure_mode_window
        self.assertTrue(figure.has_figure())
        self.assertEqual([slot.label for slot in self._slots(window)], ["pERK", "Vinculin"])
        self.assertIn("built from the measured bands", window._status_bar.currentMessage())
        self.assertEqual([crop["label"] for crop in figure.figure_crops()], ["pERK", "Vinculin"])
        self.assertNotIn("size", figure.figure_crops()[0])

    def test_the_figure_has_no_size_marks_until_they_are_asked_for(self) -> None:
        window = self._open(self._two_row_blot())
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window

        self.assertTrue(figure.has_figure())
        self.assertFalse(figure._size_marks_btn.isChecked())
        self.assertFalse([item for item in figure._layout_result.items if item.kind == "mw"])

        figure._size_marks_btn.click()

        # A mark to double-click stands beside every strip.
        self.assertEqual([slot.mw_marker for slot in self._slots(window)], ["kDa", "kDa"])
        self.assertEqual(
            [item.text for item in figure._layout_result.items if item.kind == "mw"],
            ["kDa", "kDa"],
        )

        figure._size_marks_btn.click()
        self.assertFalse([item for item in figure._layout_result.items if item.kind == "mw"])

    def test_a_size_is_typed_on_its_mark_in_the_figure(self) -> None:
        from core.figure_project import SourceRef

        window = self._open(self._two_row_blot())
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window
        figure._size_marks_btn.click()

        figure._on_canvas_text_edited(SourceRef(panel_idx=0, slot_idx=0, field="mw_marker"), "44 kDa")

        self.assertEqual(
            [item.text for item in figure._layout_result.items if item.kind == "mw"],
            ["44 kDa", "kDa"],
        )
        # The uncropped blots name the regions; the size stays on the figure.
        blots, _missing = window._export_blots(window._export_info())
        labels = [label for blot in blots for label, _box in blot["regions"]]
        self.assertFalse([label for label in labels if "kDa" in label])

    def test_reset_leaves_the_page_empty_when_the_workspace_is_opened_again(self) -> None:
        window = self._open(self._two_row_blot())
        window._open_layout_workspace()
        self._pump(0.1)
        figure = window._figure_mode_window
        figure._on_reset_figure()

        window._open_quantify_workspace()
        window._open_layout_workspace()
        self._pump(0.1)

        self.assertIsNone(figure._project)
        self.assertFalse(figure._size_marks_btn.isChecked())
        self.assertIn("Opened Figure Layout", window._status_bar.currentMessage())

    def test_nothing_is_built_while_nothing_is_measured(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)
        window._open_layout_workspace()
        self._pump(0.1)
        figure = window._figure_mode_window
        self.assertIsNone(figure._project)

        with patch("gui.figure_mode_window.MessageBox.information") as told:
            figure._size_marks_btn.click()

        told.assert_called_once()
        self.assertFalse(figure._size_marks_btn.isChecked())

        # Once bands are measured the figure is there on the next entry.
        window._open_quantify_workspace()
        self._detect_all(window)
        window._open_layout_workspace()
        self._pump(0.1)
        self.assertTrue(figure.has_figure())

    def test_export_facts_hold_no_sizes(self) -> None:
        window = self._open(self._two_row_blot())
        self._type(window, 0, "pERK")
        self._type(window, 1, "Vinculin")

        info = window._export_info()
        record = window._analysis_record(info)

        self.assertNotIn("sizes", info)
        self.assertNotIn("sizes_missing", info)
        self.assertFalse([row for row in record["images"][0]["band_rows"] if "size_kda" in row])
        blots, _missing = window._export_blots(window._export_info())
        labels = [label for blot in blots for label, _box in blot["regions"]]
        self.assertEqual(labels, ["pERK", "Vinculin"])

    def test_the_size_mark_is_translated_in_the_workspace(self) -> None:
        window = self._open(self._two_row_blot(), detect=False)
        window._open_layout_workspace()
        window._figure_mode_window.set_language("zh_CN")
        self.assertEqual(window._figure_mode_window._size_marks_btn.text(), "kDa 标记")


class FigureInExperimentTests(_FigureCase):
    """The Figure Layout figure is saved in the experiment file and comes back."""

    def _wait_opened(self, window) -> None:
        deadline = time.time() + 30
        while time.time() < deadline and (
            window._pending_experiment is not None or window._experiment_path is None
        ):
            self._app.processEvents()
            time.sleep(0.01)
        self._pump(0.1)
        self.assertIsNone(window._pending_experiment)

    def _folder(self) -> Path:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        return Path(folder.name)

    def test_figure_and_its_size_marks_come_back_in_another_window(self) -> None:
        from core.figure_project import SourceRef

        window = self._open(self._two_row_blot())
        self._type(window, 0, "pERK")
        self._type(window, 1, "Vinculin")
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window
        figure._on_canvas_text_edited(SourceRef(panel_idx=0, slot_idx=1, field="label"), "Vinculin (LC)")
        figure._size_marks_btn.click()
        figure._on_canvas_text_edited(SourceRef(panel_idx=0, slot_idx=0, field="mw_marker"), "44 kDa")
        figure._on_canvas_text_edited(SourceRef(panel_idx=0, slot_idx=1, field="mw_marker"), "124 kDa")
        crops = figure.figure_crops()
        self.assertFalse(window._experiment_signature() != window._experiment_signature())

        target = window.save_experiment(self._folder() / "with_figure")
        self.assertFalse(window._experiment_has_unsaved_changes())

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        restored = other._figure_mode_window
        self.assertIsNotNone(restored)
        self.assertTrue(restored.has_figure())
        self.assertFalse(other._experiment_has_unsaved_changes())
        self.assertEqual(
            [(slot.label, slot.mw_marker) for slot in self._slots(other)],
            [("pERK", "44 kDa"), ("Vinculin (LC)", "124 kDa")],
        )
        # The strips are cut from the blots of the experiment, at the same place.
        opened = self._rows(other)[0].image_key
        self.assertEqual([crop["image_path"] for crop in restored.figure_crops()], [opened, opened])
        self.assertEqual(
            [crop["box"] for crop in restored.figure_crops()], [crop["box"] for crop in crops]
        )
        # Entering the workspace shows that figure; nothing is built in its place.
        other._open_layout_workspace()
        self._pump(0.2)
        self.assertEqual(self._slots(other)[1].label, "Vinculin (LC)")
        self.assertFalse(other._experiment_has_unsaved_changes())
        self.assertTrue(restored._size_marks_btn.isChecked())

    def test_strips_of_a_blot_that_was_closed_before_saving_come_back(self) -> None:
        """A figure is built over more blots than fit in the windows: every strip is kept.

        Skye, Dec 31 2026: a figure of five time points was filled four blots
        at a time; after Save Experiment and reopening only the strips of the
        four blots still open were there, the rest said "[ no image ]".
        """
        window = self._open(self._two_row_blot(), self._two_row_blot())
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window
        crops = figure.figure_crops()
        sources = [crop["image_path"] for crop in crops]
        self.assertEqual(len(set(sources)), 2)
        # The second blot is closed; it stays in Uploaded Files and its strips stay in the figure.
        closed = [i for i in window._loaded_slot_indices()
                  if window._slot_states[i]["path"] == sources[-1]]
        window._on_panel_remove_requested(closed[0])
        self._pump(0.2)
        self.assertEqual([crop["image_path"] for crop in figure.figure_crops()], sources)

        target = window.save_experiment(self._folder() / "closed_blot")

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)
        restored = other._figure_mode_window.figure_crops()
        self.assertEqual([crop["box"] for crop in restored], [crop["box"] for crop in crops])
        paths = [crop["image_path"] for crop in restored]
        self.assertTrue(all(paths), paths)
        self.assertTrue(all(Path(path).is_file() for path in paths))
        # Strips of one blot before are strips of one blot now, and the closed blot is not opened.
        self.assertEqual([paths.index(p) for p in paths], [sources.index(s) for s in sources])
        self.assertEqual(len(other._loaded_slot_indices()), 1)

    def test_a_change_to_the_figure_is_unsaved_work(self) -> None:
        from core.figure_project import SourceRef

        window = self._open(self._two_row_blot())
        window._open_layout_workspace()
        self._pump(0.2)
        window.save_experiment(self._folder() / "figure")
        self.assertFalse(window._experiment_has_unsaved_changes())

        window._figure_mode_window._on_canvas_text_edited(
            SourceRef(panel_idx=0, slot_idx=0, field="label"), "pERK"
        )

        self.assertTrue(window._experiment_has_unsaved_changes())

    def test_experiment_saved_without_a_figure_opens_with_an_empty_page(self) -> None:
        window = self._open(self._two_row_blot())
        target = window.save_experiment(self._folder() / "no_figure")

        other = self._open(self._one_row_blot())
        other._open_layout_workspace()
        self._pump(0.1)
        self.assertTrue(other._figure_mode_window.has_figure())

        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        # The figure of the blots that were closed is gone.
        self.assertIsNone(other._figure_mode_window._project)
        self.assertFalse(other._experiment_has_unsaved_changes())
        # The measured figure of the opened experiment is built on entry.
        other._open_layout_workspace()
        self._pump(0.2)
        self.assertEqual(len(self._slots(other)), 2)
