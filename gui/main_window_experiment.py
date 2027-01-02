"""An experiment saved as one file, and opened again.

Mixed into MainWindow (gui.main_window); methods rely on its attributes.

The file (core.experiment_file) holds the imported blots themselves and
everything done to them in Quantify & Plot: display settings, rotation, the
boxes, the role and protein of every band row, what each target is divided
by, lane names, the baseline and the look of the chart.  The user chooses
where it is kept.  Opening one imports its blots the usual way and then puts
every choice back; the numbers are measured again from the boxes, so they are
the numbers of the stored pixels, not copies of old results.
"""
from __future__ import annotations

import datetime
import json
import shutil
import tempfile
from pathlib import Path

from PySide6.QtCore import QFile, QRectF, QTimer, Qt
from PySide6.QtWidgets import (
    QDialog, QFileDialog, QHBoxLayout, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout,
)

from config.settings import APP_NAME, VERSION
from core import experiment_file
from core.experiment_file import ExperimentFileError
from core.measure import BACKGROUND_METHODS, METHOD_PROFILE, METHOD_STRIPS
from core.quant_session import METRIC_NET
from core.image_transform import (
    geometry_transform_from_dict,
    geometry_transform_to_dict,
    image_transform_from_dict,
    image_transform_to_dict,
)
from gui.canvas_notice import CanvasNotice
from gui.localization import MessageBox
from gui.main_window_densitometry import without_pictures
from utils.i18n import tr
from utils.logger import get_logger

log = get_logger(__name__)

_FILE_FILTER = f"WB Analyzer Pro experiment (*{experiment_file.EXTENSION})"
# How a strip of the saved figure names the image it was cut from: by its place
# among the open images (their paths differ on every computer).
_IMAGE_PLACE = "image:"


def _rect_list(rect) -> list[float]:
    rect = QRectF(rect)
    return [rect.x(), rect.y(), rect.width(), rect.height()]


def _resolved(path: str | Path) -> str:
    return str(Path(path).expanduser().resolve())


class ExperimentMixin:
    """Save Experiment, Open Experiment, the recent list and the question on closing."""

    # Tests switch this off: a question on every closed window would wait for
    # an answer nobody gives.
    ask_before_discarding = True

    # ── State ─────────────────────────────────────────────────────────────────

    def _init_experiment_state(self) -> None:
        self._experiment_path: Path | None = None
        self._experiment_saved_signature: str | None = None
        self._pending_experiment: dict | None = None
        # Blots taken out of an experiment file → where the user had them.
        self._experiment_origins: dict[str, str] = {}
        self._experiment_dirs: list[Path] = []
        # Files of an experiment that were listed but not open in a window.
        self._import_listed_only: set[str] = set()
        # What was done to a blot whose window was closed (boxes, roles, names,
        # display, rotation), by its imported file: put back when the blot is
        # opened again, and saved with the experiment.
        self._kept_blots: dict[str, dict] = {}
        # The densitometries of blots whose windows were closed (see
        # gui.main_window_densitometry), in the order they were kept.
        self._kept_densitometries: list[dict] = []
        self._closing_experiment = False
        self._experiment_timer = QTimer(self)
        self._experiment_timer.setInterval(80)
        self._experiment_timer.timeout.connect(self._experiment_continue_opening)

    def _experiment_origin_of(self, source: str | Path) -> str:
        """Where the user keeps an imported file (not the copy an experiment was opened from)."""
        return self._experiment_origins.get(_resolved(source)) or str(source)

    def _experiment_cleanup(self) -> None:
        for folder in self._experiment_dirs:
            shutil.rmtree(folder, ignore_errors=True)
        self._experiment_dirs.clear()

    # ── What is saved ─────────────────────────────────────────────────────────

    @staticmethod
    def _saved_quant_state(state: dict) -> dict:
        frames = []
        for frame in state.get("detections") or []:
            bands = []
            for band in frame.get("bands", []):
                saved = {}
                for key, value in band.items():
                    if isinstance(value, QRectF):
                        saved[key] = _rect_list(value)
                    elif value is None or isinstance(value, (bool, int, float, str)):
                        saved[key] = value
                bands.append(saved)
            frames.append({
                "lane_index": frame.get("lane_index"),
                "lane_rect": _rect_list(frame["lane_rect"]),
                "row_index": frame.get("row_index"),
                "bands": bands,
            })
        return {
            "lane_count": state.get("lane_count"),
            "light_on_dark": bool(state.get("light_on_dark", True)),
            "whole_image": bool(state.get("whole_image", True)),
            "adjacent": bool(state.get("adjacent", False)),
            "detected": bool(state.get("detected", False)),
            "lanes_chosen": bool(state.get("lanes_chosen", False)),
            "lanes_typed": bool(state.get("lanes_typed", False)),
            "lanes_from": state.get("lanes_from"),
            "regions": [_rect_list(region) for region in state.get("regions") or []],
            "detections": frames,
        }

    def _restored_quant_state(self, saved: dict | None) -> dict:
        state = self._new_quant_state()
        if not isinstance(saved, dict):
            return state
        for key in ("light_on_dark", "whole_image", "adjacent", "detected", "lanes_chosen"):
            if key in saved:
                state[key] = bool(saved[key])
        if saved.get("lane_count"):
            state["lane_count"] = int(saved["lane_count"])
        if saved.get("lanes_from") in ("estimated", "set"):
            state["lanes_from"] = saved["lanes_from"]
        # A file saved before the lanes of a dragged region were counted from
        # the picture: a count that was given then stays the user's.
        state["lanes_typed"] = bool(
            saved.get("lanes_typed", saved.get("lanes_from") == "set")
        )
        try:
            state["regions"] = [QRectF(*region) for region in saved.get("regions") or []]
            frames = []
            for frame in saved.get("detections") or []:
                bands = []
                for band in frame.get("bands", []):
                    restored = dict(band)
                    for key, value in band.items():
                        if key.endswith("_rect") and isinstance(value, list):
                            restored[key] = QRectF(*value)
                    if isinstance(restored.get("band_rect"), QRectF):
                        bands.append(restored)
                frames.append({
                    "lane_index": frame.get("lane_index"),
                    "lane_rect": QRectF(*frame["lane_rect"]),
                    "row_index": frame.get("row_index"),
                    "bands": bands,
                })
            state["detections"] = frames
        except (TypeError, KeyError, ValueError):
            log.exception("The boxes of a saved image could not be read")
            state["detections"] = []
            state["regions"] = []
        return state

    def _experiment_state(self) -> dict:
        """Everything an experiment file holds, apart from the images themselves."""
        session_state = self._quant_session.export_state()
        images: list[dict] = []
        open_sources: set[str] = set()
        for slot_index in self._loaded_slot_indices():
            slot = self._slot_states[slot_index]
            canvas = self._image_panels[slot_index].canvas
            source = self._source_file_for(slot["path"])
            open_sources.add(_resolved(source))
            images.append({
                "name": source.name,
                "source": str(source),
                "open": True,
                "selected": slot_index == self._active_slot_index,
                **self._experiment_image_work(slot_index, session_state),
            })
        for entry in sorted(
            self._converted_documents.values(), key=lambda item: item["source"].name.lower()
        ):
            source = Path(entry["source"])
            if _resolved(source) not in open_sources and entry.get("display_tiff"):
                images.append({"name": source.name, "source": str(source), "open": False})
        figure = self._experiment_figure_state(images)
        # A blot that is not open keeps what was done to it before its window was closed.
        for image in images:
            kept = self._kept_blots.get(_resolved(image["source"]))
            if kept is not None and not image.get("open", True):
                image.update(json.loads(json.dumps(kept)))
        table = self._embedded_column_table
        return {
            "app": {"name": APP_NAME, "version": VERSION},
            "images": images,
            "session": {
                "metric": session_state["metric"],
                "background_method": session_state["background_method"],
                "references": session_state["references"],
            },
            "table": table.state() if table is not None else None,
            "figure": figure,
            # Measured on blots that were closed: the export's sheets for them.
            "densitometries": json.loads(json.dumps(self._kept_densitometries)),
            # Saved under a name with Save Densitometry (gui.main_window_saved).
            "saved_densitometries": self._saved_state(),
        }

    def _experiment_image_work(self, slot_index: int, session_state: dict | None = None) -> dict:
        """What was done to one open image: display, rotation, boxes, roles and names."""
        slot = self._slot_states[slot_index]
        canvas = self._image_panels[slot_index].canvas
        if session_state is None:
            session_state = self._quant_session.export_state()
        return {
            "display": image_transform_to_dict(canvas.get_image_transform_params()),
            "geometry": geometry_transform_to_dict(canvas.get_geometry_transform()),
            "operation_history": [
                dict(step) for step in slot.get("image_operation_history") or []
                if isinstance(step, dict)
            ],
            "quant": self._saved_quant_state(self._quant_state(slot_index)),
            "rows": session_state["images"].get(slot["path"], {"roles": {}, "names": {}}),
        }

    def _keep_closed_blot(self, slot_index: int) -> None:
        """The window of a blot is being closed: keep what was done to it.

        The windows hold four blots; an experiment of more is worked through
        four at a time.  Until Dec 31 2026 closing a window forgot the boxes,
        so the measurements of every batch but the last were gone, from the
        screen and from the experiment file (Skye: "what I measured is gone").
        """
        path = self._slot_states[slot_index].get("path")
        if not path:
            return
        canvas = self._image_panels[slot_index].canvas
        if canvas.is_loading() or canvas.raw_pixels_for_estimation() is None:
            return      # not shown yet: nothing was done to it
        if self._quant_dirty_slots:
            # A box is still on its way: settle it first.
            self._quant_measure_timer.stop()
            self._quant_measure_dirty_slots()
        # While it still counts as open and its rows are in the Data table: its
        # densitometry goes into the export.
        self._keep_densitometries_of(path)
        self._kept_blots[_resolved(self._source_file_for(path))] = json.loads(
            json.dumps(self._experiment_image_work(slot_index))
        )

    def _forget_closed_blot(self, source: str | Path) -> None:
        """The blot was taken off Uploaded Files: what was done to it goes with it."""
        self._kept_blots.pop(_resolved(source), None)
        self._forget_densitometries_of(source)
        self._saved_forget_blot(source)

    def _restore_reopened_blot(self, slot_index: int, patience: int = 25) -> None:
        """A blot whose window was closed is open again: its boxes, roles and names come back."""
        path = self._slot_states[slot_index].get("path")
        if not path:
            return
        source = _resolved(self._source_file_for(path))
        if source not in self._kept_blots:
            return
        canvas = self._image_panels[slot_index].canvas
        if canvas.is_loading() or canvas.raw_pixels_for_estimation() is None:
            if patience > 0:
                QTimer.singleShot(
                    80, lambda: self._restore_reopened_blot(slot_index, patience - 1)
                )
            return
        image = self._kept_blots.pop(source)
        try:
            self._experiment_apply_image(slot_index, image)
            self._quant_session.restore_choices(path, {
                **(image.get("rows") or {}), "references": {},
            })
        except Exception:   # the blot stays open, as a blot that is opened for the first time
            log.exception("What was done to a reopened blot could not be put back")
            return
        self._refresh_quant_results()
        self._sync_quant_controls()
        self._quant_forget_undo(slot_index)

    def _experiment_apply_image(self, slot_index: int, image: dict) -> None:
        """Put back what was done to one image, and measure its boxes again."""
        slot = self._slot_states[slot_index]
        canvas = self._image_panels[slot_index].canvas
        canvas.set_image_transform_params(image_transform_from_dict(
            image.get("display"),
            default_inverted=canvas.get_image_transform_params().inverted,
        ))
        canvas.set_geometry_transform(geometry_transform_from_dict(image.get("geometry")))
        canvas.reset_zoom()
        slot["image_operation_history"] = [
            dict(step) for step in image.get("operation_history") or []
            if isinstance(step, dict)
        ]
        slot["quant"] = self._restored_quant_state(image.get("quant"))
        self._quant_show_slot(slot_index)
        self._quant_measure_slot(slot_index, refresh=False)

    def _experiment_figure_state(self, images: list[dict]) -> dict | None:
        """The Figure Layout figure; each strip names its image by its place in ``images``.

        A figure is often filled from more blots than the windows hold: four
        are open, their strips are placed, they are closed and the next four
        are opened.  The strips of the closed blots stay in the figure, so
        their blots stay in the file: one that is still in Uploaded Files is
        there already (listed, not open); one that was taken off that list is
        added to ``images`` here, as listed.  Until Dec 31 2026 a strip of a
        blot that was not open kept its frame only and came back empty.
        """
        figure = self._figure_mode_window
        state = figure.saved_state() if figure is not None else None
        if state is None:
            return None
        place_of = {_resolved(image["source"]): place for place, image in enumerate(images)}
        for panel in state["project"].get("panels", []):
            for slot in panel.get("blot_slots", []):
                path = slot.get("source_image_path") or ""
                if not path:
                    continue
                source = self._source_file_for(path)
                place = place_of.get(_resolved(source))
                if place is None and Path(source).is_file():
                    place = len(images)
                    place_of[_resolved(source)] = place
                    images.append({"name": source.name, "source": str(source), "open": False})
                # A strip whose image file is gone keeps its frame only.
                slot["source_image_path"] = "" if place is None else f"{_IMAGE_PLACE}{place}"
        return state

    def _experiment_signature(self) -> str:
        """The state as text: two equal signatures mean nothing was changed."""
        state = self._experiment_state()
        for image in state["images"]:
            image["source"] = self._experiment_origin_of(image["source"])
            # Which image is selected is kept in the file, but picking another
            # one is not work that could be lost.
            image.pop("selected", None)
            # Where a box has been before (see ``EditableBandRectItem.keep_group``)
            # is kept in the file too; an edit taken back is no work to lose.
            for frame in (image.get("quant") or {}).get("detections") or []:
                for band in frame.get("bands") or []:
                    band.pop("held", None)
        state["densitometries"] = [
            without_pictures(section) for section in state["densitometries"]
        ]
        saved = state["saved_densitometries"]
        for record in [*saved["saved"], *([saved["draft"]] if saved["draft"] else [])]:
            record["sections"] = [without_pictures(section) for section in record["sections"]]
            record.pop("measured", None)
        style = (state.get("table") or {}).get("style") or {}
        if style.get("plot_width_auto"):
            # The chart sets this width itself each time it is drawn.
            style.pop("plot_width", None)
        return json.dumps(state, sort_keys=True, default=str)

    def _experiment_has_unsaved_changes(self) -> bool:
        if self._pending_experiment is not None:
            return False
        if (
            self._experiment_path is None and not self._quant_session.has_rows()
            and not self._saved_densitometries
        ) and not any(
            (kept.get("quant") or {}).get("detections") for kept in self._kept_blots.values()
        ):
            # Nothing was measured, also not on a blot whose window is closed:
            # there is nothing to lose.
            return False
        if not self._experiment_has_blots():
            # Every blot was taken out: there is nothing a file could hold, and
            # the file saved before stays as it is.
            return False
        return self._experiment_signature() != self._experiment_saved_signature

    def _experiment_has_blots(self) -> bool:
        """An experiment file could be written: a blot is open, listed or in the figure."""
        return bool(self._loaded_slot_indices()) or bool(self._experiment_state()["images"])

    def _experiment_mark_saved(self, path: Path | None) -> None:
        self._experiment_path = path
        self._experiment_saved_signature = self._experiment_signature()
        self.setWindowTitle(f"{path.stem} — {APP_NAME}" if path is not None else APP_NAME)

    # ── Saving ────────────────────────────────────────────────────────────────

    def save_experiment(self, path: str | Path) -> Path:
        """Write the open blots and everything done to them into one file."""
        target = self._write_experiment_file(path)
        self._experiment_mark_saved(target)
        self._persistence.remember_experiment(target)
        return target

    def write_experiment_copy(self, path: str | Path) -> Path:
        """The experiment as a file of its own inside an export folder.

        The app goes on working on the file it had: the next Save writes there,
        or asks where when there is none.  Work that had no file yet is kept by
        the copy, so closing or Reset All right after the export does not ask.
        """
        target = self._write_experiment_file(path)
        if self._experiment_path is None:
            self._experiment_saved_signature = self._experiment_signature()
        return target

    def _write_experiment_file(self, path: str | Path) -> Path:
        target = experiment_file.with_extension(path)
        # The saved densitometry on screen is saved as it is now.
        self._saved_settle()
        self._saved_store_current()
        state = self._experiment_state()
        files: list[tuple[str, str]] = []
        names: dict[str, str] = {}
        for position, image in enumerate(state["images"], start=1):
            source = image.pop("source")
            if not Path(source).is_file():
                raise ExperimentFileError(tr(
                    "{name} is no longer where it was imported from. "
                    "Put the file back, then save again.",
                    self._language, name=image["name"],
                ))
            name = experiment_file.archive_name(position, image["name"])
            image["file"] = name
            image["original_path"] = self._experiment_origin_of(source)
            image["sha256"] = experiment_file.file_sha256(source)
            files.append((name, source))
            names[_resolved(source)] = name
        # In the file a blot goes by its name in the archive.
        state["densitometries"] = self._densitometries_with_keys(names)
        state["saved_densitometries"] = self._saved_state(names)
        state["saved"] = datetime.datetime.now().isoformat(timespec="seconds")
        experiment_file.write_experiment(target, state, files)
        log.info("Experiment saved: %s (%d image(s))", target, len(files))
        return target

    def _suggested_experiment_path(self) -> Path:
        if self._experiment_path is not None:
            return self._experiment_path
        loaded = self._loaded_slot_indices()
        stem = "experiment"
        if loaded:
            stem = self._source_file_for(self._slot_states[loaded[0]]["path"]).stem
        else:   # every window is closed; the blots are still in Uploaded Files
            images = self._experiment_state()["images"]
            if images:
                stem = Path(images[0]["name"]).stem
        stamp = datetime.date.today().isoformat()
        return self._persistence.default_open_dir() / f"{stem}_{stamp}{experiment_file.EXTENSION}"

    def _on_save_experiment(self) -> bool:
        """Save: to the file this experiment came from, else ask where."""
        if self._experiment_path is None:
            return self._on_save_experiment_as()
        return self._save_experiment_to(self._experiment_path)

    def _on_save_experiment_as(self) -> bool:
        if not self._experiment_has_blots():
            self._experiment_say(
                tr("Import a blot first: there is nothing to save yet.", self._language), 5000
            )
            return False
        chosen, _ = QFileDialog.getSaveFileName(
            self,
            tr("Save Experiment", self._language),
            str(self._suggested_experiment_path()),
            _FILE_FILTER,
        )
        if not chosen:
            return False
        return self._save_experiment_to(Path(chosen))

    def _save_experiment_to(self, path: Path) -> bool:
        if not self._experiment_has_blots():
            self._experiment_say(
                tr("Import a blot first: there is nothing to save yet.", self._language), 5000
            )
            return False
        if self._upload_thread is not None and self._upload_thread.isRunning():
            self._status_bar.showMessage(
                tr("An upload is already in progress — please wait.", self._language)
            )
            return False
        try:
            saved = self.save_experiment(path)
        except (OSError, ExperimentFileError) as exc:
            log.exception("Saving the experiment failed")
            MessageBox.warning(self, "Save Experiment", str(exc))
            return False
        self._experiment_say(tr(
            "Experiment saved: {name} (the blots, their boxes, the names and the chart).",
            self._language, name=saved.name,
        ), 8000)
        return True

    def _experiment_say(self, text: str, shown_ms: int) -> None:
        """Say how Save went in the status line and on a card under the Experiment button.

        Save Experiment writes to the file the experiment came from without a
        dialog, so the status line at the bottom of the window was the only
        sign that anything happened, and it was easily missed (Skye, Dec 31:
        "Save Experiment does nothing").  The card sits where the eye is, just
        under the menu that was clicked, and goes away by itself.
        """
        self._status_bar.showMessage(text, shown_ms)
        notice = getattr(self, "_experiment_notice", None)
        if notice is None:
            notice = CanvasNotice(self)
            self._experiment_notice = notice
        notice.SHOWN_MS = min(int(shown_ms), 5000)
        notice.say(text)
        button = getattr(self, "_experiment_btn", None)
        if button is not None and button.isVisible():
            below = button.mapTo(self, button.rect().bottomLeft())
            right = max(notice.MARGIN, self.width() - notice.width() - notice.MARGIN)
            x = min(max(notice.MARGIN, below.x()), right)
            notice.move(x, below.y() + 6)
        else:
            notice.place_in(self.width(), self.height())

    # ── Opening ───────────────────────────────────────────────────────────────

    def _on_open_experiment(self) -> None:
        start = self._experiment_path.parent if self._experiment_path else (
            self._persistence.default_open_dir()
        )
        chosen, _ = QFileDialog.getOpenFileName(
            self, tr("Open Experiment", self._language), str(start), _FILE_FILTER,
        )
        if chosen:
            self.open_experiment(chosen)

    def open_experiment(self, path: str | Path) -> bool:
        """Open an experiment file in place of what is open.  False when it was not opened."""
        path = Path(path).expanduser()
        if self._upload_thread is not None and self._upload_thread.isRunning():
            self._status_bar.showMessage(
                tr("An upload is already in progress — please wait.", self._language)
            )
            return False
        if self._pending_experiment is not None:
            return False
        try:
            manifest = experiment_file.read_manifest(path)
        except ExperimentFileError as exc:
            MessageBox.warning(self, "Open Experiment", str(exc))
            return False
        if not self._confirm_discard_experiment():
            return False
        folder = Path(tempfile.mkdtemp(prefix="wb_analyzer_experiment_"))
        self._experiment_dirs.append(folder)
        try:
            extracted = experiment_file.extract_images(path, folder)
        except ExperimentFileError as exc:
            MessageBox.warning(self, "Open Experiment", str(exc))
            return False
        images = [
            image for image in manifest.get("images") or []
            if isinstance(image, dict) and image.get("file") in extracted
        ]
        if images and not any(image.get("open", True) for image in images):
            # Saved after every window was closed: show the first blot.
            images[0]["open"] = True
        opened = [image for image in images if image.get("open", True)][: len(self._image_panels)]
        listed = [image for image in images if not image.get("open", True)]
        if not opened:
            MessageBox.warning(self, "Open Experiment", "This experiment holds no blot image.")
            return False

        self._close_experiment(keep=folder)
        for image in images:
            original = image.get("original_path")
            if original:
                self._experiment_origins[_resolved(extracted[image["file"]])] = str(original)
        self._pending_experiment = {
            "path": path,
            "manifest": manifest,
            "opened": [(image, _resolved(extracted[image["file"]])) for image in opened],
            "listed": [(image, _resolved(extracted[image["file"]])) for image in listed],
            "patience": 25,
        }
        self._import_listed_only = {_resolved(extracted[image["file"]]) for image in listed}
        self._open_quantify_workspace()
        self._status_bar.showMessage(
            tr("Opening {name}…", self._language, name=path.name)
        )
        self._import_paths([str(extracted[image["file"]]) for image in opened + listed])
        self._experiment_timer.start()
        return True

    def _close_experiment(self, *, keep: Path | None = None) -> None:
        """Take every image out of the windows and the list, and forget what was measured."""
        self._closing_experiment = True     # nothing of these blots is kept
        try:
            for slot_index in list(self._loaded_slot_indices()):
                self._on_panel_remove_requested(slot_index)
        finally:
            self._closing_experiment = False
        # The blots of an experiment opened earlier are no longer shown.
        for folder in [folder for folder in self._experiment_dirs if folder != keep]:
            shutil.rmtree(folder, ignore_errors=True)
            self._experiment_dirs.remove(folder)
        self._converted_documents.clear()
        self._unlisted_documents.clear()
        self._kept_blots.clear()
        self._kept_densitometries = []
        self._saved_forget_all()
        self._refresh_uploaded_files_list()
        self._quant_session.clear()
        # New work is measured the default way, whatever the closed experiment used.
        self._set_background_method(METHOD_PROFILE, measure=False)
        # The same for the data table: the control group, the group names, values
        # typed by hand and the net-or-raw choice of the closed experiment must
        # not reach the next blot (in a batch, each input stands by itself).
        self._quant_session.metric = METRIC_NET
        if self._embedded_column_table is not None:
            self._embedded_column_table.start_fresh()
        if self._figure_mode_window is not None:
            # The figure belonged to those blots.
            self._figure_mode_window.restore_saved_state(None)
            self._figure_mode_window.forget_measured_figure_offer()
        self._experiment_origins.clear()
        self._refresh_quant_results()
        self._experiment_mark_saved(None)
        self._experiment_saved_signature = None

    def _experiment_continue_opening(self) -> None:
        """The blots of an experiment are being imported: put the rest back once they are in."""
        pending = self._pending_experiment
        if pending is None:
            self._experiment_timer.stop()
            return
        if self._upload_thread is not None and self._upload_thread.isRunning():
            return
        slot_of = {
            _resolved(self._source_file_for(self._slot_states[index]["path"])): index
            for index in self._loaded_slot_indices()
        }
        wanted = [source for _image, source in pending["opened"]]
        missing = [source for source in wanted if source not in slot_of]
        if missing and pending["patience"] > 0:
            # The import has not reached the windows yet (or one image failed).
            pending["patience"] -= 1
            return
        for source in wanted:
            index = slot_of.get(source)
            if index is None:
                continue
            canvas = self._image_panels[index].canvas
            if canvas.is_loading() or canvas.raw_pixels_for_estimation() is None:
                return
        self._experiment_timer.stop()
        self._pending_experiment = None
        self._import_listed_only = set()
        try:
            self._experiment_apply(pending, slot_of)
        except Exception:
            log.exception("Opening the experiment failed")
            MessageBox.warning(
                self, "Open Experiment",
                "The blots were opened, but the saved boxes and names could not be put back.",
            )
            return
        if missing:
            names = ", ".join(Path(source).name for source in missing)
            MessageBox.warning(
                self, "Open Experiment", f"Some blots could not be opened:\n\n{names}",
            )

    def _experiment_apply(self, pending: dict, slot_of: dict[str, int]) -> None:
        manifest = pending["manifest"]
        # Before anything is measured: an experiment saved before the lane
        # profile existed was measured with the strips and stays so, so that
        # reopening it gives the numbers it was saved with.
        saved_method = (manifest.get("session") or {}).get("background_method")
        self._set_background_method(
            saved_method if saved_method in BACKGROUND_METHODS else METHOD_STRIPS,
            measure=False,
        )
        key_of: dict[str, str] = {}
        rows_of: dict[str, dict] = {}
        selected: int | None = None
        for image, source in pending["opened"]:
            slot_index = slot_of.get(source)
            if slot_index is None:
                continue
            slot = self._slot_states[slot_index]
            self._experiment_apply_image(slot_index, image)
            key_of[image["file"]] = slot["path"]
            rows_of[image["file"]] = image.get("rows") or {}
            if image.get("selected"):
                selected = slot_index
        session = manifest.get("session") or {}
        self._quant_session.import_state(
            {
                "metric": session.get("metric"),
                "references": session.get("references") or {},
                "images": rows_of,
            },
            key_of,
        )
        table = self._embedded_column_table
        if table is not None and isinstance(manifest.get("table"), dict):
            table.restore_state(manifest["table"])
        self._refresh_quant_results()
        # Blots that are in the file but not open: a strip of the figure may be cut from one.
        opened_count = len(key_of)
        shown_as = {
            _resolved(entry["source"]): _resolved(entry["display_tiff"])
            for entry in self._converted_documents.values() if entry.get("display_tiff")
        }
        for image, source in pending.get("listed") or []:
            if source in shown_as:
                key_of.setdefault(image["file"], shown_as[source])
            # What was done to it before its window was closed: back when it is opened.
            if isinstance(image.get("quant"), dict):
                self._kept_blots[source] = {
                    key: image.get(key)
                    for key in ("display", "geometry", "operation_history", "quant", "rows")
                }
        self._kept_densitometries = [
            dict(section) for section in manifest.get("densitometries") or []
            if isinstance(section, dict)
        ]
        self._kept_densitometries = self._densitometries_with_keys({
            image["file"]: _resolved(source)
            for image, source in [*pending["opened"], *(pending.get("listed") or [])]
        })
        self._saved_restore(manifest.get("saved_densitometries"), {
            image["file"]: _resolved(source)
            for image, source in [*pending["opened"], *(pending.get("listed") or [])]
        })
        # Kept by a build for which all unnamed rows were one protein.
        self._kept_densitometries = [
            part for section in self._kept_densitometries for part in self._split_by_lanes(section)
        ]
        self._experiment_restore_figure(manifest, key_of)
        loaded = self._loaded_slot_indices()
        if selected is None and loaded:
            selected = loaded[0]
        if selected is not None:
            self._set_active_slot_from_interaction(selected)
        self._sync_image_transform_dialog()
        self._sync_quant_controls()
        # The experiment opens as it was saved; there is no step before that.
        self._quant_forget_undo()
        self._experiment_mark_saved(pending["path"])
        self._persistence.remember_experiment(pending["path"])
        self._status_bar.showMessage(tr(
            "Opened {name}: {count} blot(s) with their boxes, names and chart.",
            self._language, name=pending["path"].name, count=opened_count,
        ), 8000)
        log.info("Experiment opened: %s (%d image(s))", pending["path"], opened_count)

    def _experiment_restore_figure(self, manifest: dict, key_of: dict[str, str]) -> None:
        """Put the saved Figure Layout figure back, its strips cut from the opened images."""
        state = manifest.get("figure")
        if not isinstance(state, dict) or not isinstance(state.get("project"), dict):
            if self._figure_mode_window is not None:
                self._figure_mode_window.restore_saved_state(None)
                self._figure_mode_window.forget_measured_figure_offer()
            return
        # A strip names its image by its place among all images of the file.
        # The open ones come first, so the places of a file saved while only
        # open images could be named are the same.
        images = [image for image in manifest.get("images") or [] if isinstance(image, dict)]
        for panel in state["project"].get("panels", []):
            for slot in panel.get("blot_slots", []):
                named = str(slot.get("source_image_path") or "")
                path = ""
                if named.startswith(_IMAGE_PLACE):
                    try:
                        image = images[int(named[len(_IMAGE_PLACE):])]
                    except (ValueError, IndexError):
                        image = None
                    path = key_of.get(image.get("file"), "") if image else ""
                slot["source_image_path"] = path
        try:
            self._ensure_figure_window().restore_saved_state(state)
        except Exception:  # a figure that cannot be read must not keep the blots from opening
            log.exception("The figure of the experiment could not be restored")
            self._figure_mode_window.restore_saved_state(None)

    # ── Unsaved work ──────────────────────────────────────────────────────────

    def _ask_unsaved_choice(self, *, resetting: bool = False) -> str:
        """"save", "discard" or "cancel" for the work that is not saved yet."""
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle(tr("Unsaved experiment", self._language))
        if resetting:
            box.setText(tr("Save this experiment before everything is cleared?", self._language))
            box.setInformativeText(tr(
                "The blots, their boxes and names, the chart and the figure are not saved yet. "
                "Files you already exported are not affected.",
                self._language,
            ))
        else:
            box.setText(tr("Save this experiment before it is closed?", self._language))
            box.setInformativeText(tr(
                "The boxes, protein names and chart of the open blots are not saved yet. "
                "Files you already exported are not affected.",
                self._language,
            ))
        save = box.addButton(tr("Save", self._language), QMessageBox.ButtonRole.AcceptRole)
        discard = box.addButton(
            tr("Don't Save", self._language), QMessageBox.ButtonRole.DestructiveRole
        )
        box.addButton(tr("Cancel", self._language), QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(save)
        box.exec()
        clicked = box.clickedButton()
        if clicked is save:
            return "save"
        if clicked is discard:
            return "discard"
        return "cancel"

    def _confirm_discard_experiment(self) -> bool:
        """True when what is open may go: it is saved, or the user says so."""
        if not self.ask_before_discarding or not self._experiment_has_unsaved_changes():
            return True
        choice = self._ask_unsaved_choice()
        if choice == "save":
            return self._on_save_experiment()
        return choice == "discard"

    # ── Reset All ─────────────────────────────────────────────────────────────

    def _confirm_reset(self) -> bool:
        """True when everything may be cleared: it is saved, or the user says so.

        Stricter than closing the window: a figure made without a measured
        band, or blots only just imported, are asked about too.
        """
        if not self.ask_before_discarding:
            return True
        if self._experiment_has_blots():
            if self._experiment_signature() == self._experiment_saved_signature:
                return True
            choice = self._ask_unsaved_choice(resetting=True)
            if choice == "save":
                return self._on_save_experiment()
            return choice == "discard"
        table, figure = self._embedded_column_table, self._figure_mode_window
        if (table is not None and table.has_data()) or (
            figure is not None and figure.saved_state() is not None
        ):
            # Typed by hand, without a blot: an experiment file cannot hold it.
            return MessageBox.question(
                self, "Reset All",
                "Clear the data table and the figure? Without a blot they cannot be saved "
                "as an experiment.",
            ) == QMessageBox.StandardButton.Yes
        return True

    def _on_reset_all(self) -> bool:
        """End this experiment and start the next one as if the app was just opened.

        Asks to save first when something is not saved.  Afterwards nothing is
        tied to the earlier experiment file: the next Save asks for a new one.
        """
        if self._pending_experiment is not None or (
            self._upload_thread is not None and self._upload_thread.isRunning()
        ):
            self._experiment_say(
                tr("An upload is already in progress — please wait.", self._language), 5000
            )
            return False
        # A name still being typed counts: a button does not take the focus on macOS.
        focused = self.focusWidget()
        if focused is not None:
            focused.clearFocus()
        if self._quant_dirty_slots:
            self._quant_measure_timer.stop()
            self._quant_measure_dirty_slots()
        if not self._confirm_reset():
            return False
        if self._image_transform_dialog is not None:
            self._image_transform_dialog.close()
        self._close_experiment()
        if self._figure_mode_window is not None:
            self._figure_mode_window.reset_auto_fit_margins()
        self._open_quantify_workspace()
        self._experiment_say(
            tr("Everything is cleared. Import blots for a new experiment.", self._language), 5000
        )
        return True

    # ── Recent experiments ────────────────────────────────────────────────────

    def _move_experiment_to_trash(self, path: Path) -> bool:
        """Move an experiment file to the Trash (after asking).  True when it is gone."""
        answer = MessageBox.question(
            self,
            "Move to Trash",
            f"Move {path.name} to the Trash?\n\n"
            "The file holds the blots and everything measured on them. "
            "You can put it back from the Trash.",
        )
        if answer != QMessageBox.StandardButton.Yes:
            return False
        if not QFile.moveToTrash(str(path)):
            MessageBox.warning(
                self, "Move to Trash",
                f"{path.name} could not be moved to the Trash. Delete it in its folder instead.",
            )
            return False
        self._persistence.forget_experiment(path)
        if self._experiment_path is not None and _resolved(self._experiment_path) == _resolved(path):
            # What is open stays open, as work that is not saved anywhere.
            self._experiment_path = None
            self._experiment_saved_signature = None
            self.setWindowTitle(APP_NAME)
        self._status_bar.showMessage(
            tr("{name} was moved to the Trash.", self._language, name=path.name), 6000
        )
        return True

    def _show_recent_experiments(self) -> None:
        dialog = RecentExperimentsDialog(self)
        dialog.exec()


class RecentExperimentsDialog(QDialog):
    """Experiment files saved or opened lately: open one, or move one to the Trash."""

    def __init__(self, window) -> None:
        super().__init__(window)
        self._window = window
        self._language = window._language
        self.setWindowTitle(tr("Recent Experiments", self._language))
        self.resize(560, 360)
        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        self._hint = QLabel()
        self._hint.setWordWrap(True)
        root.addWidget(self._hint)

        self._list = QListWidget()
        self._list.setObjectName("recent_experiments_list")
        self._list.itemDoubleClicked.connect(lambda _item: self._open_selected())
        self._list.currentRowChanged.connect(lambda _row: self._sync_buttons())
        root.addWidget(self._list, 1)

        buttons = QHBoxLayout()
        self._trash_btn = QPushButton(tr("Move to Trash", self._language))
        self._trash_btn.clicked.connect(self._trash_selected)
        buttons.addWidget(self._trash_btn)
        buttons.addStretch(1)
        self._browse_btn = QPushButton(tr("Open Another File…", self._language))
        self._browse_btn.clicked.connect(self._browse)
        buttons.addWidget(self._browse_btn)
        self._open_btn = QPushButton(tr("Open", self._language))
        self._open_btn.setDefault(True)
        self._open_btn.clicked.connect(self._open_selected)
        buttons.addWidget(self._open_btn)
        root.addLayout(buttons)
        self._fill()

    def paths(self) -> list[Path]:
        return [
            Path(self._list.item(row).data(Qt.ItemDataRole.UserRole))
            for row in range(self._list.count())
        ]

    def _fill(self) -> None:
        self._list.clear()
        for path in self._window._persistence.recent_experiments():
            try:
                saved = datetime.datetime.fromtimestamp(path.stat().st_mtime)
                when = saved.strftime("%Y-%m-%d %H:%M")
            except OSError:
                when = ""
            item = QListWidgetItem(f"{path.stem}\n{path.parent}   ·   {when}")
            item.setData(Qt.ItemDataRole.UserRole, str(path))
            item.setToolTip(str(path))
            self._list.addItem(item)
        if self._list.count():
            self._list.setCurrentRow(0)
            self._hint.setText(tr(
                "Experiment files you saved or opened lately. Each one is a single file in "
                "the folder shown; moving it to the Trash removes the file itself.",
                self._language,
            ))
        else:
            self._hint.setText(tr(
                "No experiment has been saved yet. Use Experiment → Save Experiment to keep "
                "the open blots, their boxes, the names and the chart in one file.",
                self._language,
            ))
        self._sync_buttons()

    def _selected(self) -> Path | None:
        item = self._list.currentItem()
        return Path(item.data(Qt.ItemDataRole.UserRole)) if item is not None else None

    def _sync_buttons(self) -> None:
        chosen = self._selected() is not None
        self._open_btn.setEnabled(chosen)
        self._trash_btn.setEnabled(chosen)

    def _open_selected(self) -> None:
        path = self._selected()
        if path is None:
            return
        self.accept()
        self._window.open_experiment(path)

    def _browse(self) -> None:
        self.accept()
        self._window._on_open_experiment()

    def _trash_selected(self) -> None:
        path = self._selected()
        if path is not None and self._window._move_experiment_to_trash(path):
            self._fill()
