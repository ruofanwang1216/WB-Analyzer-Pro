"""Run analyses without using the window.

    python main.py --batch [--out FOLDER] [--lanes N] [--background profile|strips] FILE [FILE ...]

Each FILE is

* an experiment file (``.wbexp``): the saved analysis is repeated.  The blots
  stored in the file are opened, the saved boxes, roles and names are put
  back, every band is measured again and the export is written;
* a blot image (``.scn`` or TIFF): Detect Band is run once, with ``--lanes``
  lanes when given, and the export is written;
* a folder: every experiment file and blot image directly inside it.

The steps are the ones the window runs for Open Experiment, Detect Band and
Export, so the numbers are the same as on screen.  Besides one export folder
per input, the output folder gets

* ``batch_bands.csv``: one line per measured box of every input,
* ``batch_summary.csv``: one line per input, with what was found and what
  could not be done.

The exit code is 0 when every input was exported and 1 otherwise.
"""
from __future__ import annotations

import argparse
import csv
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

EXPERIMENT_SUFFIX = ".wbexp"
BANDS_FILE = "batch_bands.csv"
SUMMARY_FILE = "batch_summary.csv"
# How long one input may take to open before it is reported as failed.
OPEN_TIMEOUT_S = 180.0

SUMMARY_COLUMNS = (
    "Input", "Kind", "Status", "Band rows", "Boxes", "Boxes without a band",
    "Boxes with saturated pixels", "Export folder", "Files", "Notes",
)


def parse_arguments(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="main.py --batch",
        description="Repeat saved experiments, or detect and measure blot images, "
                    "and write the export of each without using the window.",
    )
    parser.add_argument(
        "inputs", nargs="+", metavar="FILE",
        help="experiment files (.wbexp), blot images (.scn, .tif) or folders of them",
    )
    parser.add_argument(
        "--out", default="wb_batch_output", metavar="FOLDER",
        help="where the exports and the two summary tables go (default: wb_batch_output)",
    )
    parser.add_argument(
        "--lanes", type=int, default=None, metavar="N",
        help="lane count for Detect Band on blot images (default: estimated per image)",
    )
    parser.add_argument(
        "--background", choices=("profile", "strips"), default="profile",
        help="how the background of each box is found on blot images: the lane profile "
             "(default) or the strips of version 1.0; an experiment file keeps its own",
    )
    return parser.parse_args(argv)


def collect_inputs(given: list[str], image_suffixes: set[str]) -> list[Path]:
    """The files to run, in the order given; a folder stands for the files inside it."""
    wanted = {EXPERIMENT_SUFFIX} | {suffix.lower() for suffix in image_suffixes}
    out: list[Path] = []
    for text in given:
        path = Path(text).expanduser()
        if path.is_dir():
            out.extend(sorted(
                child for child in path.iterdir()
                if child.is_file() and child.suffix.lower() in wanted
                and not child.name.startswith(".")
            ))
        else:
            out.append(path)
    return out


def output_name(path: Path, taken: set[str]) -> str:
    """A folder name for the export of ``path`` that no other input of this run has."""
    base = path.stem or "input"
    name, counter = base, 2
    while name.lower() in taken:
        name = f"{base} ({counter})"
        counter += 1
    taken.add(name.lower())
    return name


class _QuietBoxes:
    """Message boxes are written down instead of shown: nobody is there to click them."""

    def __init__(self) -> None:
        self.messages: list[str] = []
        self._kept: dict[str, Any] = {}

    def __enter__(self) -> "_QuietBoxes":
        from PySide6.QtWidgets import QMessageBox

        from gui.localization import MessageBox

        def recorder(answer):
            def show(_parent, title, text, *_args, **_kwargs):
                self.messages.append(f"{title}: {text}".replace("\n", " ").strip())
                return answer
            return staticmethod(show)

        answers = {
            "information": QMessageBox.StandardButton.Ok,
            "warning": QMessageBox.StandardButton.Ok,
            "critical": QMessageBox.StandardButton.Ok,
            # Nothing is discarded or deleted on a question nobody answered.
            "question": QMessageBox.StandardButton.No,
        }
        for name, answer in answers.items():
            self._kept[name] = MessageBox.__dict__[name]
            setattr(MessageBox, name, recorder(answer))
        return self

    def __exit__(self, *_exc) -> None:
        from gui.localization import MessageBox

        for name, original in self._kept.items():
            setattr(MessageBox, name, original)

    def take(self) -> list[str]:
        messages, self.messages = self.messages, []
        return messages


class BatchRunner:
    """One hidden window that the inputs go through one after the other."""

    def __init__(
        self, app, window, boxes: _QuietBoxes, *, lanes: int | None = None,
        background: str = "profile",
    ) -> None:
        self._app = app
        self._window = window
        self._boxes = boxes
        self._lanes = lanes
        self._background = background

    # ── Waiting ────────────────────────────────────────────────────────────────

    def _pump(self, seconds: float = 0.15) -> None:
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self._app.processEvents()
            time.sleep(0.005)

    def _wait(self, done, timeout: float = OPEN_TIMEOUT_S) -> bool:
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            self._app.processEvents()
            if done():
                return True
            time.sleep(0.01)
        return False

    def _images_ready(self, count: int) -> bool:
        window = self._window
        thread = window._upload_thread
        if thread is not None and thread.isRunning():
            return False
        loaded = window._loaded_slot_indices()
        return len(loaded) >= count and all(
            not window._image_panels[index].canvas.is_loading()
            and window._image_panels[index].canvas.raw_pixels_for_estimation() is not None
            for index in loaded
        )

    def _settle(self) -> None:
        """Let boxes that are still on their way be measured."""
        window = self._window
        self._pump()
        if window._quant_dirty_slots:
            window._quant_measure_timer.stop()
            window._quant_measure_dirty_slots()
        self._pump(0.05)

    # ── One input ──────────────────────────────────────────────────────────────

    def _open_experiment(self, path: Path) -> str | None:
        """Open a saved experiment.  None when it is open, else why it is not."""
        window = self._window
        if not window.open_experiment(path):
            return "; ".join(self._boxes.take()) or "the experiment could not be opened"
        if not self._wait(lambda: window._pending_experiment is None):
            window._experiment_timer.stop()
            window._pending_experiment = None
            return "opening the experiment took too long"
        return None

    def _open_image(self, path: Path) -> str | None:
        """Import one blot and run Detect Band on it.  None when that worked."""
        window = self._window
        window._close_experiment()
        window._set_background_method(self._background, measure=False)
        window._open_quantify_workspace()
        window._import_paths([str(path)])
        if not self._wait(lambda: self._images_ready(1)):
            return "; ".join(self._boxes.take()) or "the image could not be opened"
        self._pump()
        index = window._loaded_slot_indices()[0]
        window._set_active_slot(index)
        if self._lanes:
            # As if Lanes had been set before the first Detect Band.
            # (Told to the window directly: the field may already show this number.)
            window.param_panel.set_lane_count_quietly(int(self._lanes))
            window._on_quant_lane_count_changed()
        window.param_panel._auto_lane_btn.click()
        self._settle()
        if window._quant_session.has_rows():
            # What opening Figure Layout does: the strips of the measured rows.
            window._ensure_figure_window().build_from_measured_rows_once()
            self._pump(0.05)
        return None

    def run_one(self, path: Path, folder: Path) -> tuple[dict[str, Any], list[dict[str, Any]]]:
        """Run one input.  Returns its line of the summary and its measured boxes."""
        window = self._window
        is_experiment = path.suffix.lower() == EXPERIMENT_SUFFIX
        line: dict[str, Any] = {
            "Input": str(path),
            "Kind": "experiment" if is_experiment else "image",
            "Status": "failed", "Band rows": 0, "Boxes": 0,
            "Boxes without a band": 0, "Boxes with saturated pixels": 0,
            "Export folder": "", "Files": "", "Notes": "",
        }
        self._boxes.take()
        if not path.is_file():
            line["Notes"] = "the file was not found"
            return line, []
        try:
            problem = self._open_experiment(path) if is_experiment else self._open_image(path)
            if problem is not None:
                line["Notes"] = problem
                return line, []
            self._settle()
            session = window._quant_session
            records = [dict(record, Input=str(path)) for record in session.records()]
            rows = session.rows()
            line["Band rows"] = len(rows)
            line["Boxes"] = len(records)
            line["Boxes without a band"] = sum(len(row.empty_bands) for row in rows)
            line["Boxes with saturated pixels"] = sum(
                1 for record in records if (record.get("Saturated pixels") or 0) > 0
            )
            notes = self._boxes.take()
            if not rows:
                status = str(window._status_bar.currentMessage() or "").strip()
                line["Status"] = "nothing boxed"
                line["Notes"] = "; ".join(notes + ([status] if status else []))
                return line, []
            export_folder, written, skipped = window.export_package(
                folder, dated=False, raw_files=False,
            )
            notes += self._boxes.take()
            line["Status"] = "exported"
            line["Export folder"] = str(export_folder)
            line["Files"] = ", ".join(name for name, _what in written)
            line["Notes"] = "; ".join(notes + [f"left out: {part}" for part in skipped])
            return line, records
        except Exception as exc:  # one input must not stop the others
            line["Notes"] = "; ".join(self._boxes.take() + [f"{type(exc).__name__}: {exc}"])
            return line, []


def write_tables(out: Path, summary: list[dict[str, Any]], bands: list[dict[str, Any]]) -> None:
    with (out / SUMMARY_FILE).open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(SUMMARY_COLUMNS))
        writer.writeheader()
        writer.writerows(summary)
    columns = ["Input"]
    for record in bands:
        for key in record:
            if key not in columns:
                columns.append(key)
    with (out / BANDS_FILE).open("w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=columns)
        writer.writeheader()
        writer.writerows(bands)


def run_batch(app, arguments: argparse.Namespace) -> int:
    """Run the inputs of ``arguments`` through one hidden window of ``app``."""
    from gui.main_window import MainWindow
    from utils.logger import set_console_level

    # The step-by-step log of the app stays in its log file.
    set_console_level(logging.WARNING)
    out = Path(arguments.out).expanduser()
    out.mkdir(parents=True, exist_ok=True)
    asked = MainWindow.ask_before_discarding
    MainWindow.ask_before_discarding = False
    summary: list[dict[str, Any]] = []
    bands: list[dict[str, Any]] = []
    try:
        with _QuietBoxes() as boxes:
            window = MainWindow()
            # A batch leaves the settings of the app (recent files, folders) alone.
            window._persistence.write_config = lambda _payload: None
            window.resize(1300, 850)
            window.show()
            try:
                inputs = collect_inputs(
                    arguments.inputs,
                    set(window._supported_upload_exts) | set(window._direct_tiff_exts),
                )
                if not inputs:
                    print("No experiment file or blot image was found.", file=sys.stderr)
                    return 2
                runner = BatchRunner(
                    app, window, boxes, lanes=arguments.lanes, background=arguments.background,
                )
                taken: set[str] = set()
                for number, path in enumerate(inputs, start=1):
                    line, records = runner.run_one(path, out / output_name(path, taken))
                    summary.append(line)
                    bands.extend(records)
                    detail = line["Notes"] if line["Status"] != "exported" else (
                        f"{line['Band rows']} band row(s), {line['Boxes']} box(es)"
                    )
                    print(f"[{number}/{len(inputs)}] {path.name}: {line['Status']}"
                          + (f" ({detail})" if detail else ""), flush=True)
            finally:
                window._close_experiment()
                window.close()
    finally:
        MainWindow.ask_before_discarding = asked
    write_tables(out, summary, bands)
    done = sum(1 for line in summary if line["Status"] == "exported")
    print(f"{done} of {len(summary)} exported. Tables: {out / SUMMARY_FILE}, {out / BANDS_FILE}",
          flush=True)
    return 0 if done == len(summary) else 1


def run(argv: list[str]) -> int:
    """Run the batch described by ``argv`` (the arguments after ``--batch``)."""
    arguments = parse_arguments(argv)
    if arguments.lanes is not None and arguments.lanes < 1:
        print("--lanes must be 1 or more.", file=sys.stderr)
        return 2
    # No window is wanted; the drawing still needs a Qt platform.
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

    from PySide6.QtWidgets import QApplication

    from config.settings import APP_NAME, VERSION
    from gui import theming
    from gui.theme import APP_STYLESHEET

    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    # The same stylesheet as the app, so charts and figures are drawn the same.
    theming.install(APP_STYLESHEET)
    return run_batch(app, arguments)
