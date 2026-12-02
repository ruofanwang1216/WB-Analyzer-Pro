"""Sizes in kDa: typed on a band row, printed beside its strip, kept with the experiment.

Also the figure that is there when Figure Layout opens, and the figure inside
an experiment file.
"""
from __future__ import annotations

import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtWidgets import QApplication

from core.quant_session import (
    ROLE_LOADING, ROLE_TARGET, QuantSession, clean_size, size_label,
)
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


def _session() -> QuantSession:
    session = QuantSession()
    session.set_image_rows(
        "a.tif", "a.tif", [_row([10, 20], 10.0), _row([8, 8], 40.0), _row([5, 5], 70.0)]
    )
    return session


# ── The session ──────────────────────────────────────────────────────────────


def test_a_size_is_kept_as_typed_without_its_unit():
    assert clean_size(" 42 kDa ") == "42"
    assert clean_size("42/44 KDA") == "42/44"
    assert clean_size("") == ""
    assert size_label("42") == "42 kDa"
    assert size_label("42 kDa") == "42 kDa"
    assert size_label("") == ""


def test_size_is_typed_on_a_row_and_listed_in_the_records():
    session = _session()
    session.set_size("a.tif", 1, "42 kDa")

    rows = session.rows()
    assert [row.size for row in rows] == ["42", "", ""]
    assert rows[0].size_label == "42 kDa"
    assert {record["Size (kDa)"] for record in session.records() if record["Row"] == 1} == {"42"}
    session.set_size("a.tif", 1, "")
    assert session.rows()[0].size == ""


def test_rows_of_one_protein_share_their_size():
    session = QuantSession()
    session.set_image_rows("a.tif", "a.tif", [_row([10, 20]), _row([8, 8], 40.0)])
    session.set_image_rows("b.tif", "b.tif", [_row([11, 21]), _row([9, 9], 40.0)], order=1)
    session.set_name("a.tif", 1, "pERK")
    session.set_name("b.tif", 1, "pERK")

    session.set_size("a.tif", 1, "44")

    by_key = {row.key: row.size for row in session.rows()}
    assert by_key[("a.tif", 1)] == by_key[("b.tif", 1)] == "44"
    assert by_key[("a.tif", 2)] == ""
    protein = next(p for p in session.proteins(ROLE_TARGET) if p.name == "pERK")
    assert protein.size == "44"


def test_a_row_named_like_a_protein_with_a_size_takes_that_size():
    session = QuantSession()
    session.set_image_rows("a.tif", "a.tif", [_row([10, 20]), _row([8, 8], 40.0)])
    session.set_image_rows("b.tif", "b.tif", [_row([11, 21]), _row([9, 9], 40.0)], order=1)
    session.set_name("a.tif", 1, "pERK")
    session.set_size("a.tif", 1, "44")

    session.set_name("b.tif", 1, "pERK")

    assert {row.key: row.size for row in session.rows()}[("b.tif", 1)] == "44"


def test_sizes_move_up_with_their_rows_and_come_back_from_a_saved_state():
    session = _session()
    session.set_role("a.tif", 2, ROLE_TARGET)
    session.set_role("a.tif", 3, ROLE_LOADING)
    for number, size in enumerate(["44", "42", "124"], start=1):
        session.set_size("a.tif", number, size)
    state = session.export_state()
    kept = session.choices("a.tif")

    assert state["images"]["a.tif"]["sizes"] == {"1": "44", "2": "42", "3": "124"}
    session.remove_row("a.tif", 1)
    assert [row.size for row in session.rows()] == ["42", "124"]

    other = _session()
    other.import_state(state)
    assert [row.size for row in other.rows()] == ["44", "42", "124"]

    again = _session()
    again.restore_choices("a.tif", kept)
    assert [row.size for row in again.rows()] == ["44", "42", "124"]


def test_sizes_stay_with_their_bands_when_rows_are_renumbered():
    session = QuantSession()
    session.set_image_rows("a.tif", "a.tif", [_row([10, 20], 40.0)])
    session.set_size("a.tif", 1, "124")

    # A row is boxed above it: the old row is now the second one.
    session.set_image_rows("a.tif", "a.tif", [_row([7, 7], 10.0), _row([10, 20], 40.0)])

    assert [row.size for row in session.rows()] == ["", "124"]


# ── What the export says ─────────────────────────────────────────────────────


def _info(**changes) -> dict:
    info = {
        "targets": ["pERK"], "loadings": ["Vinculin"], "lane_names": ["Control", "Drug"],
        "replicates": 3, "has_loading": True, "metric": "net", "images": [],
        "proteins": [], "baseline": "Control", "error_bars": "sd",
    }
    info.update(changes)
    return info


def test_checklist_asks_for_sizes_only_while_some_are_missing():
    nothing = before_you_submit(_info())
    some = before_you_submit(_info(sizes=[("pERK", "44 kDa")], sizes_missing=["Vinculin"]))
    complete = before_you_submit(_info(sizes=[("pERK", "44 kDa"), ("Vinculin", "124 kDa")],
                                       sizes_missing=[]))

    assert any("molecular weight" in note for note in nothing)
    assert any("No size (kDa) was typed for Vinculin" in note for note in some)
    assert not any("kDa" in note or "molecular weight" in note for note in complete)


def test_legend_gives_the_sizes_that_were_typed():
    text = figure_legend(_info(sizes=[("pERK", "44 kDa"), ("Vinculin", "124 kDa")]))
    assert "Molecular sizes: pERK, 44 kDa; Vinculin, 124 kDa." in text
    assert "Molecular sizes" not in figure_legend(_info())


# ── The Band rows list ───────────────────────────────────────────────────────


class SizeFieldTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        self.session = _session()
        self.panel = ResultsPanel()
        self.addCleanup(self.panel.deleteLater)
        self.panel.show_session(self.session)

    def test_each_row_has_a_field_for_its_size(self) -> None:
        seen: list[tuple] = []
        self.panel.sizeChanged.connect(lambda *args: seen.append(args))

        edit = self.panel.size_edit(1)
        edit.setText("42 kDa")
        edit.editingFinished.emit()

        self.assertEqual(seen, [("a.tif", 2, "42")])
        # Leaving the field without a change says nothing.
        self.panel.size_edit(0).editingFinished.emit()
        self.assertEqual(len(seen), 1)

    def test_the_field_shows_the_size_of_the_row(self) -> None:
        self.session.set_size("a.tif", 3, "124")
        self.panel.show_session(self.session)

        self.assertEqual([self.panel.size_edit(i).text() for i in range(3)], ["", "", "124"])
        self.assertIsNone(self.panel.size_edit(5))

    def test_the_unit_is_taken_off_a_size_that_was_already_known(self) -> None:
        self.session.set_size("a.tif", 1, "42")
        self.panel.show_session(self.session)
        seen: list[tuple] = []
        self.panel.sizeChanged.connect(lambda *args: seen.append(args))

        edit = self.panel.size_edit(0)
        edit.setText("42 kDa")
        edit.editingFinished.emit()

        self.assertEqual(seen, [])
        self.assertEqual(edit.text(), "42")


# ── In the window ────────────────────────────────────────────────────────────


class _FigureCase(FlowCase):
    def _type(self, window, index: int, name: str = "", size: str = "") -> None:
        if name:
            edit = window.results_panel.name_edit(index)
            edit.setText(name)
            edit.editingFinished.emit()
        if size:
            edit = window.results_panel.size_edit(index)
            edit.setText(size)
            edit.editingFinished.emit()
        self._pump(0.05)

    def _slots(self, window):
        return window._figure_mode_window._project.panels[0].blot_slots


class FigureOnEntryTests(_FigureCase):
    def test_figure_layout_opens_with_the_measured_figure_and_its_size_marks(self) -> None:
        window = self._open(self._two_row_blot())
        self._type(window, 0, "pERK", "44 kDa")
        self._type(window, 1, "Vinculin", "124")

        window._open_layout_workspace()
        self._pump(0.2)

        figure = window._figure_mode_window
        self.assertTrue(figure.has_figure())
        self.assertEqual(
            [(slot.label, slot.mw_marker) for slot in self._slots(window)],
            [("pERK", "44 kDa"), ("Vinculin", "124 kDa")],
        )
        self.assertTrue(figure._project.global_layout.show_mw_labels)
        self.assertTrue(figure._size_marks_btn.isChecked())
        marks = [item.text for item in figure._layout_result.items if item.kind == "mw"]
        self.assertEqual(marks, ["44 kDa", "124 kDa"])
        self.assertIn("built from the measured bands", window._status_bar.currentMessage())
        self.assertEqual(
            [(crop["label"], crop["size"]) for crop in figure.figure_crops()],
            [("pERK", "44 kDa"), ("Vinculin", "124 kDa")],
        )

    def test_without_sizes_the_figure_has_no_marks_until_they_are_asked_for(self) -> None:
        window = self._open(self._two_row_blot())
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window

        self.assertTrue(figure.has_figure())
        self.assertFalse(figure._size_marks_btn.isChecked())
        self.assertFalse([item for item in figure._layout_result.items if item.kind == "mw"])
        self.assertEqual([crop["size"] for crop in figure.figure_crops()], ["", ""])

        figure._size_marks_btn.click()

        # A mark to double-click stands beside every strip.
        self.assertEqual([slot.mw_marker for slot in self._slots(window)], ["kDa", "kDa"])
        self.assertEqual(
            [item.text for item in figure._layout_result.items if item.kind == "mw"],
            ["kDa", "kDa"],
        )
        # A mark nobody filled in is not a size.
        self.assertEqual([crop["size"] for crop in figure.figure_crops()], ["", ""])

        figure._size_marks_btn.click()
        self.assertFalse([item for item in figure._layout_result.items if item.kind == "mw"])

    def test_a_mark_typed_on_the_figure_is_its_size(self) -> None:
        from core.figure_project import SourceRef

        window = self._open(self._two_row_blot())
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window
        figure._size_marks_btn.click()

        figure._on_canvas_text_edited(SourceRef(panel_idx=0, slot_idx=0, field="mw_marker"), "44 kDa")

        self.assertEqual([crop["size"] for crop in figure.figure_crops()], ["44 kDa", ""])
        outlines = window._export_outlines()
        labels = [label for regions in outlines.values() for label, _box in regions]
        self.assertTrue(labels[0].endswith(", 44 kDa"))
        self.assertNotIn("kDa", labels[1])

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

    def test_export_facts_hold_the_sizes(self) -> None:
        window = self._open(self._two_row_blot())
        self._type(window, 0, "pERK", "44")
        self._type(window, 1, "Vinculin")

        info = window._export_info()
        record = window._analysis_record(info)

        self.assertEqual(info["sizes"], [("pERK", "44 kDa")])
        self.assertEqual(info["sizes_missing"], ["Vinculin"])
        rows = record["images"][0]["band_rows"]
        self.assertEqual([row["size_kda"] for row in rows], ["44", ""])
        outlines = window._export_outlines()
        labels = [label for regions in outlines.values() for label, _box in regions]
        self.assertEqual(labels, ["pERK, 44 kDa", "Vinculin"])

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

    def test_figure_and_sizes_come_back_in_another_window(self) -> None:
        from core.figure_project import SourceRef

        window = self._open(self._two_row_blot())
        self._type(window, 0, "pERK", "44")
        self._type(window, 1, "Vinculin", "124")
        window._open_layout_workspace()
        self._pump(0.2)
        figure = window._figure_mode_window
        figure._on_canvas_text_edited(SourceRef(panel_idx=0, slot_idx=1, field="label"), "Vinculin (LC)")
        crops = figure.figure_crops()
        self.assertFalse(window._experiment_signature() != window._experiment_signature())

        target = window.save_experiment(self._folder() / "with_figure")
        self.assertFalse(window._experiment_has_unsaved_changes())

        other = self._open()
        self.assertTrue(other.open_experiment(target))
        self._wait_opened(other)

        self.assertEqual([row.size for row in self._rows(other)], ["44", "124"])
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
