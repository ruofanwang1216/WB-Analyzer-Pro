"""Saved densitometries: the experiments of one blot, each measured and kept under a name.

Mixed into MainWindow (gui.main_window); methods rely on its attributes.

One membrane often holds several experiments side by side: nine lanes that
are three treatments of three time points each, with the same proteins in
all of them (Skye, Jan 2 2027).  Measured one after the other they were
taken for replicates of one experiment, and there was one Data table and one
chart for all of them.  "Save Densitometry" keeps what is measured now (its
Data table, its chart and its boxes) under a name the user types, takes the
boxes off the blots and leaves the Data table empty for the next experiment.
The chooser beside the button lists what was saved; picking one puts its
boxes back on the blots, with its table and chart, and what was on screen
before is kept and listed as well.  Every saved densitometry has its own
sheet and figure in the export, and is in the experiment file.

Replicates are untouched: boxes drawn without saving in between are
replicates of one densitometry, as before.
"""
from __future__ import annotations

import datetime
import json

from PySide6.QtWidgets import QInputDialog, QMessageBox

from core.image_transform import geometry_transform_from_dict, geometry_transform_to_dict
from gui.localization import MessageBox
from gui.main_window_densitometry import _plain
from utils.i18n import tr
from utils.logger import get_logger

log = get_logger(__name__)

NOT_SAVED = "New (not saved)"


class SavedDensitometryMixin:
    """The densitometries saved under a name, and the one on screen."""

    def _init_saved_densitometries(self) -> None:
        # {"name", "sections", "blots", "group_names", "references", "measured"} each.
        self._saved_densitometries: list[dict] = []
        # Which of them is on screen (its place in the list); None: one not saved yet.
        self._saved_current: int | None = None
        # What was on screen and not saved when a saved one was opened.
        self._saved_draft: dict | None = None

    # ── What is on screen, as plain data ──────────────────────────────────────

    def _saved_settle(self) -> None:
        """A box still on its way is measured, a name still being typed counts."""
        focused = self.focusWidget()
        if focused is not None:
            focused.clearFocus()
        if self._quant_dirty_slots:
            self._quant_measure_timer.stop()
            self._quant_measure_dirty_slots()

    def _saved_snapshot(self) -> dict:
        """The densitometry on screen: its values and chart, and the boxes on each open blot."""
        table = self._embedded_column_table
        sections: list[dict] = []
        if table is not None and table.auto_fill_enabled() and self._quant_session.has_rows():
            try:
                sections = [
                    self._complete_densitometry(section)
                    for section in table.export_densitometries()
                ]
            except Exception:   # the boxes are still kept
                log.exception("The values of the densitometry on screen could not be kept")
        sections = [section for section in sections if self._has_values(section)]
        session_state = self._quant_session.export_state()
        # The role each row has now, also where the app gave it: put back as it is.
        roles: dict[str, dict[str, str]] = {}
        for row in self._quant_session.rows():
            roles.setdefault(row.image_key, {})[str(row.row_number)] = row.role
        blots: dict[str, dict] = {}
        for slot_index in self._loaded_slot_indices():
            path = self._slot_states[slot_index]["path"]
            state = self._quant_state(slot_index)
            if not state.get("detections"):
                continue
            canvas = self._image_panels[slot_index].canvas
            blots[self._blot_key(path)] = {
                "geometry": geometry_transform_to_dict(canvas.get_geometry_transform()),
                "quant": self._saved_quant_state(state),
                "rows": {
                    "names": session_state["images"].get(path, {}).get("names", {}),
                    "roles": roles.get(path, {}),
                },
            }
        return json.loads(json.dumps({
            "sections": sections,
            "blots": blots,
            "group_names": table.group_names() if table is not None else [],
            "references": session_state["references"],
            "measured": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
        }, default=_plain))

    def _saved_role_hints(self) -> dict[str, str]:
        """Open image → the role of its band rows, where they all have one role."""
        roles: dict[str, set[str]] = {}
        for row in self._quant_session.rows():
            roles.setdefault(row.image_key, set()).add(row.role)
        return {key: next(iter(found)) for key, found in roles.items() if len(found) == 1}

    def _saved_take_boxes_off(self) -> None:
        """Every open blot without a box, the Data table empty: the next experiment starts."""
        hints = self._saved_role_hints()
        for slot_index in self._loaded_slot_indices():
            state = self._quant_state(slot_index)
            if not state.get("detections") and not state.get("regions"):
                continue
            state["detections"] = []
            state["regions"] = []
            state["whole_image"] = False
            state["adjacent"] = False
            self._image_panels[slot_index].canvas.say_notice("")
            self._quant_show_slot(slot_index)
            self._quant_measure_slot(slot_index, refresh=False)
            self._quant_forget_undo(slot_index)
        # The blot that was the loading control is the loading control of the
        # next experiment too: the user does not pick the roles again.
        self._quant_session.role_hints = hints
        self._refresh_quant_results()
        self._sync_quant_controls()

    def _saved_put_back(self, snapshot: dict) -> list[str]:
        """Show a kept densitometry: its boxes on the blots that are open.

        Returns the names of its blots that are not open (their boxes stay kept).
        """
        self._saved_take_boxes_off()
        self._quant_session.role_hints = {}
        slot_of = {
            self._blot_key(self._slot_states[index]["path"]): index
            for index in self._loaded_slot_indices()
        }
        missing: list[str] = []
        for key, blot in (snapshot.get("blots") or {}).items():
            slot_index = slot_of.get(key)
            if slot_index is None:
                missing.append(key.replace("\\", "/").rsplit("/", 1)[-1])
                continue
            slot = self._slot_states[slot_index]
            canvas = self._image_panels[slot_index].canvas
            geometry = blot.get("geometry")
            if geometry and geometry != geometry_transform_to_dict(canvas.get_geometry_transform()):
                # The boxes were drawn on the blot as it was turned then.
                canvas.set_geometry_transform(geometry_transform_from_dict(geometry))
            slot["quant"] = self._restored_quant_state(blot.get("quant"))
            self._quant_show_slot(slot_index)
            self._quant_measure_slot(slot_index, refresh=False)
            self._quant_session.restore_choices(
                slot["path"], {**(blot.get("rows") or {}), "references": {}}
            )
            self._quant_forget_undo(slot_index)
        self._quant_session.import_references(snapshot.get("references") or {})
        table = self._embedded_column_table
        self._refresh_quant_results()
        if table is not None and snapshot.get("group_names"):
            table.set_group_names(snapshot["group_names"])
        self._sync_quant_controls()
        return missing

    @staticmethod
    def _saved_has_work(snapshot: dict | None) -> bool:
        return bool(snapshot and (snapshot.get("blots") or snapshot.get("sections")))

    def _saved_store_current(self) -> None:
        """What is on screen goes back into its place before something else is shown."""
        snapshot = self._saved_snapshot()
        if self._saved_current is None:
            self._saved_draft = snapshot if self._saved_has_work(snapshot) else None
            return
        record = self._saved_densitometries[self._saved_current]
        open_keys = self._open_blot_keys()
        if not snapshot["sections"] or not set(record.get("blots") or {}) <= open_keys:
            return      # its boxes were taken off, or a blot of it is closed: as it was saved
        # A blot of it that is not open keeps the boxes it was saved with.
        snapshot["blots"] = {**(record.get("blots") or {}), **snapshot["blots"]}
        record.update(snapshot)

    # ── The button and the chooser ────────────────────────────────────────────

    def _saved_names(self) -> list[str]:
        return [record["name"] for record in self._saved_densitometries]

    def _saved_refresh_chooser(self) -> None:
        table = self._embedded_column_table
        if table is not None:
            table.set_saved_densitometries(self._saved_names(), self._saved_current)
        figure = getattr(self, "_figure_mode_window", None)
        if figure is not None and hasattr(figure, "set_saved_densitometries"):
            figure.set_saved_densitometries(self._saved_names())

    def _saved_free_name(self) -> str:
        taken = {name.casefold() for name in self._saved_names()}
        number = len(taken) + 1
        while f"densitometry {number}" in taken:
            number += 1
        return f"Densitometry {number}"

    def _saved_ask_name(self, suggested: str) -> str | None:
        name, accepted = QInputDialog.getText(
            self, tr("Save Densitometry", self._language),
            tr("Name of this densitometry (such as the treatment: 24 h):", self._language),
            text=suggested,
        )
        name = " ".join(str(name).split())
        return name if accepted and name else None

    def _on_save_densitometry(self) -> bool:
        """Keep what is measured now under a name, and start the next one empty."""
        self._saved_settle()
        snapshot = self._saved_snapshot()
        if not snapshot["sections"]:
            self._status_bar.showMessage(tr(
                "Nothing to save yet: measure a target band row first (Detect Band, or drag "
                "a box round a row of bands).", self._language,
            ))
            return False
        current = self._saved_current
        suggested = (
            self._saved_densitometries[current]["name"] if current is not None
            else self._saved_free_name()
        )
        name = self._saved_ask_name(suggested)
        if name is None:
            return False
        others = {
            record["name"].casefold()
            for index, record in enumerate(self._saved_densitometries) if index != current
        }
        if name.casefold() in others:
            self._status_bar.showMessage(tr(
                "There is already a saved densitometry called {name}. Nothing was saved.",
                self._language, name=name,
            ))
            return False
        if current is None:
            self._saved_densitometries.append({"name": name, **snapshot})
        else:
            record = self._saved_densitometries[current]
            snapshot["blots"] = {**(record.get("blots") or {}), **snapshot["blots"]}
            record.update({"name": name, **snapshot})
        self._saved_current = None
        self._saved_draft = None
        self._saved_take_boxes_off()
        self._saved_refresh_chooser()
        self._status_bar.showMessage(tr(
            "Saved as {name}. The boxes are off the blots: measure the next experiment, or "
            "open {name} again in the chooser beside Save Densitometry.",
            self._language, name=name,
        ))
        return True

    def _on_saved_densitometry_chosen(self, index: int) -> None:
        """The chooser: ``index`` of a saved densitometry, or -1 for the one not saved yet."""
        chosen = index if 0 <= index < len(self._saved_densitometries) else None
        if chosen == self._saved_current:
            return
        self._saved_settle()
        self._saved_store_current()
        self._saved_current = chosen
        if chosen is None:
            draft, self._saved_draft = self._saved_draft, None
            missing = self._saved_put_back(draft or {})
            self._status_bar.showMessage(tr(
                "A densitometry that is not saved yet: what is measured now is not part of "
                "a saved one.", self._language,
            ))
        else:
            record = self._saved_densitometries[chosen]
            missing = self._saved_put_back(record)
            if missing:
                self._status_bar.showMessage(tr(
                    "{name} is open, without the boxes of {files}: open those blots from "
                    "Uploaded Files and choose {name} again.",
                    self._language, name=record["name"], files=", ".join(missing),
                ))
            else:
                self._status_bar.showMessage(tr(
                    "{name} is open: its boxes are back on the blots. Changes to it are kept.",
                    self._language, name=record["name"],
                ))
        self._saved_refresh_chooser()

    def open_saved_densitometry(self, name: str) -> bool:
        """Show the saved densitometry called ``name`` (Figure Layout asks for it)."""
        names = self._saved_names()
        if name not in names:
            return False
        self._on_saved_densitometry_chosen(names.index(name))
        return True

    def _on_remove_saved_densitometry(self) -> None:
        """Take the saved densitometry on screen off the list; its boxes stay on the blots."""
        current = self._saved_current
        if current is None:
            return
        name = self._saved_densitometries[current]["name"]
        if MessageBox.question(
            self, tr("Remove Saved Densitometry", self._language),
            tr(
                "Remove {name} from the saved densitometries? Its boxes stay on the blots "
                "as a densitometry that is not saved.", self._language, name=name,
            ),
        ) != QMessageBox.StandardButton.Yes:
            return
        del self._saved_densitometries[current]
        self._saved_current = None
        self._saved_refresh_chooser()

    def _saved_forget_all(self) -> None:
        self._saved_densitometries = []
        self._saved_current = None
        self._saved_draft = None
        self._quant_session.role_hints = {}
        self._saved_refresh_chooser()

    def _saved_forget_blot(self, source) -> None:
        """A blot was taken off Uploaded Files: the saved densitometries measured on it go too."""
        from pathlib import Path

        key = str(Path(source).expanduser().resolve())
        kept = [
            (index, record) for index, record in enumerate(self._saved_densitometries)
            if key not in (record.get("blots") or {})
        ]
        if len(kept) == len(self._saved_densitometries):
            return
        current = self._saved_current
        self._saved_current = next(
            (place for place, (index, _record) in enumerate(kept) if index == current), None
        )
        self._saved_densitometries = [record for _index, record in kept]
        self._saved_refresh_chooser()

    # ── In the export ─────────────────────────────────────────────────────────

    def _saved_in_order(self, sections: list[dict]) -> list[dict]:
        """The sheets of an export: the saved densitometries in the order they were saved."""
        place = {name: index for index, name in enumerate(self._saved_names())}
        return sorted(
            sections,
            key=lambda section: (
                0 if section.get("kept") and not section.get("saved_as") else 1,
                place.get(section.get("saved_as"), len(place)),
            ),
        )

    def _saved_sections(self) -> list[dict]:
        """The sections of the saved densitometries that are not on screen, under their names."""
        out: list[dict] = []
        open_keys = self._open_blot_keys()
        on_screen = self._saved_current
        if on_screen is not None and not (
            self._quant_session.has_rows()
            and set(self._saved_densitometries[on_screen].get("blots") or {}) <= open_keys
        ):
            on_screen = None    # a blot of it is closed: as it was saved
        for index, record in enumerate(self._saved_densitometries):
            if index == on_screen:
                continue
            for section in record.get("sections") or []:
                out.append({
                    **section, "kept": True, "saved_as": record["name"],
                    "measured": record.get("measured", ""), "outdated_files": [],
                })
        return out

    def _saved_name_on_screen(self) -> str | None:
        if self._saved_current is None:
            return None
        return self._saved_densitometries[self._saved_current]["name"]

    # ── In the experiment file ────────────────────────────────────────────────

    def _saved_state(self, names: dict[str, str] | None = None) -> dict:
        """For the experiment file; ``names`` gives each blot its name in the file."""
        self_names = names or {}

        def renamed(record: dict) -> dict:
            record = json.loads(json.dumps(record))
            record["blots"] = {
                self_names.get(key, key): blot for key, blot in (record.get("blots") or {}).items()
            }
            record["sections"] = self._sections_with_keys(record.get("sections") or [], self_names)
            return record

        return {
            "saved": [renamed(record) for record in self._saved_densitometries],
            "current": self._saved_current,
            "draft": renamed(self._saved_draft) if self._saved_draft else None,
        }

    def _saved_restore(self, state: dict | None, names: dict[str, str]) -> None:
        """Read back from an experiment file; ``names`` gives each blot of the file its path."""
        self._init_saved_densitometries()
        if not isinstance(state, dict):
            self._saved_refresh_chooser()
            return

        def renamed(record: dict) -> dict:
            record = dict(record)
            record["blots"] = {
                names.get(key, key): blot for key, blot in (record.get("blots") or {}).items()
            }
            record["sections"] = self._sections_with_keys(record.get("sections") or [], names)
            return record

        self._saved_densitometries = [
            renamed(record) for record in state.get("saved") or []
            if isinstance(record, dict) and record.get("name")
        ]
        current = state.get("current")
        if isinstance(current, int) and 0 <= current < len(self._saved_densitometries):
            self._saved_current = current
        if isinstance(state.get("draft"), dict):
            self._saved_draft = renamed(state["draft"])
        self._saved_refresh_chooser()
