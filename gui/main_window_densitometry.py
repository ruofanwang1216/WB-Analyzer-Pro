"""The densitometries of the workbook: which blots and band rows, and those kept from closed blots.

Mixed into MainWindow (gui.main_window); methods rely on its attributes.

The Data table holds the densitometry of the blots that are open.  The
windows hold four blots, so an experiment of more is measured four at a time;
when a blot's window is closed, the densitometries it took part in are kept
as they were then (values, chart, which file and band row each replicate is,
pictures of the blots), so the export still has one sheet for each.

Which kept densitometry stands for which (Skye, Dec 31 2026: "这一个 sheet 的
densitometry 指的是哪两张 blot"):
- blots of one densitometry closed one after the other give one sheet, with
  the complete set: the first close keeps it whole, a later close of one of
  its blots keeps nothing new;
- once all its blots are open again, what the open blots show now stands for
  the kept one, in the export and when a blot is closed again;
- with only some of its blots open again, the kept one stays whole; when the
  boxes of such a blot were changed, its sheet says that it is out of date.
"""
from __future__ import annotations

import base64
import datetime
import json
from pathlib import Path

from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen

from core.densitometry_workbook import section_keys
from core.image_transform import geometry_transform_to_dict, image_transform_to_dict
from core.quant_session import ROLE_TARGET
from utils.logger import get_logger

log = get_logger(__name__)

_PICTURE_WIDTH = 1000          # px of a blot picture kept for the workbook
_OUTLINE = QColor("#D0021B")


def _plain(value):
    """numpy numbers and the like as plain ones, for the experiment file."""
    return value.item() if hasattr(value, "item") else str(value)


def without_pictures(section: dict) -> dict:
    """A densitometry without its pictures: for the analysis record and for comparing."""
    out = {
        key: value for key, value in section.items()
        if key not in ("chart_png", "chart_pdf", "chart_print")
    }
    out["blots"] = [
        {key: value for key, value in blot.items() if key != "picture"}
        for blot in section.get("blots") or []
    ]
    return out


def _jpeg_base64(image: QImage, quality: int = 88) -> str:
    data = QByteArray()
    buffer = QBuffer(data)
    buffer.open(QIODevice.OpenModeFlag.WriteOnly)
    image.save(buffer, "JPEG", quality)
    buffer.close()
    return base64.b64encode(bytes(data)).decode("ascii")


class DensitometryMixin:
    """Densitometries for the workbook, and those kept when blots are closed."""

    # ── Where each value comes from ───────────────────────────────────────────

    def _blot_key(self, image_key: str) -> str:
        """The imported file of an open image, by its path."""
        return str(Path(self._source_file_for(image_key)).expanduser().resolve())

    def _row_source(self, row) -> dict | None:
        if row is None:
            return None
        return {
            "file": self._source_file_for(row.image_key).name,
            "key": self._blot_key(row.image_key),
            "row": int(row.row_number),
            "name": row.name or "",
            "role": row.role,
        }

    def _blot_picture(self, image_key: str, rows: list[tuple[object, str]]) -> str | None:
        """The whole blot as shown, the band rows used outlined (lines only) and numbered."""
        slot_index = next(
            (index for index, state in enumerate(self._slot_states) if state.get("path") == image_key),
            None,
        )
        if slot_index is None:
            return None
        canvas = self._image_panels[slot_index].canvas
        pixels = canvas.current_display_pixels()
        scene = canvas.image_scene_size()
        if pixels is None or scene is None or scene.width() <= 0:
            return None
        from gui.main_window_export import _gray_qimage

        image = _gray_qimage(pixels).convertToFormat(QImage.Format.Format_RGB32)
        if image.width() > _PICTURE_WIDTH:
            image = image.scaledToWidth(_PICTURE_WIDTH, Qt.TransformationMode.SmoothTransformation)
        elif image.width() < _PICTURE_WIDTH // 2:
            # A small scan is shown larger, its pixels kept sharp.
            image = image.scaledToWidth(_PICTURE_WIDTH // 2, Qt.TransformationMode.FastTransformation)
        per_px = image.width() / scene.width()
        painter = QPainter(image)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            line = max(1.5, image.width() / 450)
            font = QFont()
            font.setPixelSize(max(11, int(image.width() / 55)))
            font.setBold(True)
            painter.setFont(font)
            metrics = painter.fontMetrics()
            for row, label in rows:
                whole = self._row_box(row)
                if whole is None:
                    continue
                box = QRectF(*(side * per_px for side in whole))
                painter.setPen(QPen(_OUTLINE, line))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawRect(box)
                width = metrics.horizontalAdvance(label) + 8
                height = metrics.height() + 2
                tag = QRectF(box.left(), box.top() - height - 1, width, height)
                if tag.top() < 0:
                    tag.moveTop(box.bottom() + 1)
                painter.fillRect(tag, QColor(255, 255, 255, 225))
                painter.setPen(_OUTLINE)
                painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)
        finally:
            painter.end()
        return _jpeg_base64(image)

    def _complete_densitometry(self, section: dict) -> dict:
        """Add to one densitometry of the table its band rows, its files and its blots."""
        protein = section.get("protein_id")
        if not protein:
            return section          # typed by hand: no blot behind it
        pairs = self._quant_session.table_rows(protein)
        section["replicates"] = [
            {"target": self._row_source(target), "divided_by": self._row_source(other)}
            for target, other in pairs
        ]
        used: dict[str, list[tuple[object, str]]] = {}
        for target, other in pairs:
            for row, role in ((target, "target"), (other, "divided by")):
                if row is None:
                    continue
                name = f" {row.name}" if row.name else ""
                label = f"row {row.row_number}{name} ({role})"
                listed = used.setdefault(row.image_key, [])
                if all(kept is not row for kept, _label in listed):
                    listed.append((row, label))
        blots = []
        for image_key, rows in used.items():
            try:
                picture = self._blot_picture(image_key, rows)
            except Exception:   # a picture must not cost the numbers
                log.exception("The picture of %s could not be made", image_key)
                picture = None
            blots.append({
                "file": self._source_file_for(image_key).name,
                "key": self._blot_key(image_key),
                **self._blot_shown_as(image_key),
                "caption": "Red outlines: " + "; ".join(label for _row, label in rows),
                "picture": picture,
            })
        section["blots"] = blots
        rows = {row.key: row for pair in pairs for row in pair if row is not None}
        section["measured_rows"] = [
            {"key": self._blot_key(row.image_key), "file": self._row_source(row)["file"],
             "box": self._row_box(row), **self._row_print(row)}
            for row in rows.values()
        ]
        section["boxes"] = self._quant_session.records(set(rows))
        return section

    @staticmethod
    def _row_box(row) -> list[float] | None:
        """x, y, width and height around the boxes of a band row, in pixels of the blot as shown."""
        box = QRectF()
        for m in row.measurements:
            if m.get("box_width"):
                box = box.united(QRectF(m["box_x"], m["box_y"], m["box_width"], m["box_height"]))
        return None if box.isEmpty() else [box.x(), box.y(), box.width(), box.height()]

    def _blot_shown_as(self, image_key: str) -> dict:
        """Display settings and rotation of an open blot: its whole picture is made again from them."""
        for index, state in enumerate(self._slot_states):
            if state.get("path") == image_key:
                canvas = self._image_panels[index].canvas
                return {
                    "display": image_transform_to_dict(canvas.get_image_transform_params()),
                    "geometry": geometry_transform_to_dict(canvas.get_geometry_transform()),
                }
        return {}

    @staticmethod
    def _row_print(row) -> dict:
        """What tells whether a band row was measured or named differently since."""
        return {
            "row": int(row.row_number), "name": row.name or "",
            "values": [
                [lane, None if value is None else round(float(value), 3)]
                for lane, value in sorted(row.values().items())
            ],
        }

    # ── Kept when blots are closed ────────────────────────────────────────────

    @staticmethod
    def _same_densitometry(first: dict, second: dict) -> bool:
        key = first.get("protein_id") or first.get("protein")
        return bool(key) and key == (second.get("protein_id") or second.get("protein"))

    def _keep_densitometries_of(self, image_key: str) -> None:
        """A blot is being closed: keep each densitometry it is part of, as it is now."""
        table = self._embedded_column_table
        if table is None or self._closing_experiment:
            return
        # What all the blots of a kept one show now stands for it; one that is
        # only partly open stays, and remembers which of its blots changed.
        open_keys = self._open_blot_keys()
        self._kept_densitometries = [
            {**kept, "changed": self._changed_files(kept)}
            for kept in self._kept_densitometries if not section_keys(kept) <= open_keys
        ]
        if not table.auto_fill_enabled():
            return
        session = self._quant_session
        affected = {
            protein.id for protein in session.proteins(ROLE_TARGET)
            if any(
                row is not None and row.image_key == image_key
                for pair in session.table_rows(protein.id) for row in pair
            )
        }
        if not affected:
            return
        try:
            sections = [
                self._complete_densitometry(section)
                for section in table.export_densitometries()
                if section.get("protein_id") in affected
            ]
        except Exception:
            log.exception("The densitometry of a closed blot could not be kept")
            return
        # A role the app gave a row by its place is worked out again when a
        # blot goes: a loading control left on its own would turn into a
        # target.  The rows of what is kept hold on to theirs, here and when
        # the blots are opened again.
        for protein in affected:
            for pair in session.table_rows(protein):
                for row in pair:
                    if row is not None:
                        session.set_role(*row.key, row.role)
        measured = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        for section in sections:
            files = section_keys(section)
            if not files or not self._has_values(section) or any(
                self._same_densitometry(section, kept) and files < section_keys(kept)
                for kept in self._kept_densitometries
            ):
                continue        # kept whole when the first of its blots was closed
            self._kept_densitometries.append(json.loads(json.dumps(
                {**section, "kept": True, "measured": measured}, default=_plain
            )))

    def _open_blot_keys(self) -> set[str]:
        """The open blots whose boxes are on screen (not those still being put back)."""
        keys = {self._blot_key(self._slot_states[i]["path"]) for i in self._loaded_slot_indices()}
        return keys - set(self._kept_blots)

    def _changed_files(self, section: dict) -> dict[str, str]:
        """Blots of a kept densitometry measured differently since: path → name.

        An open blot is compared as it is now; for a closed one it was found
        out when it was closed.
        """
        open_keys = self._open_blot_keys()
        changed = {
            key: name for key, name in (section.get("changed") or {}).items()
            if key not in open_keys
        }
        now = {
            (self._blot_key(row.image_key), int(row.row_number)): self._row_print(row)
            for row in self._quant_session.rows()
        }
        for kept in section.get("measured_rows") or []:
            key = kept["key"]
            if key in open_keys:
                expected = {name: kept[name] for name in ("row", "name", "values")}
                found = now.get((key, kept["row"]))
                if json.loads(json.dumps(found, default=_plain)) != expected:
                    changed[key] = kept["file"]
        return changed

    def _forget_densitometries_of(self, source: str | Path) -> None:
        """A blot was taken off Uploaded Files: what was measured on it goes with it."""
        key = str(Path(source).expanduser().resolve())
        self._kept_densitometries = [
            kept for kept in self._kept_densitometries if key not in section_keys(kept)
        ]

    def _kept_for_export(self) -> list[dict]:
        """The kept densitometries that the open blots do not stand for, each marked if out of date."""
        open_keys = self._open_blot_keys()
        return [
            {**section, "outdated_files": sorted(self._changed_files(section).values())}
            for section in self._kept_densitometries
            if not section_keys(section) <= open_keys
        ]

    def _workbook_densitometries(self, live: list[dict]) -> list[dict]:
        """What the workbook holds: kept densitometries, then those of the open blots.

        A densitometry of the open blots is left out when it is only a part
        of a kept one (some of its blots were opened again).
        """
        live = [self._complete_densitometry(dict(section)) for section in live]
        kept = self._kept_for_export()
        if kept:
            live = [
                now for now in live
                # Every blot of the table closed: the empty table is no densitometry.
                if self._has_values(now) and not (section_keys(now) and any(
                    self._same_densitometry(now, section)
                    and section_keys(now) < section_keys(section)
                    for section in kept
                ))
            ]
        return [*kept, *live]

    def _closed_blots_of_densitometries(self) -> list[dict]:
        """The blots of the kept densitometries, as they were shown, with the rows measured on them."""
        out: list[dict] = []
        for section in self._kept_for_export():
            shown_as = {blot.get("key"): blot for blot in section.get("blots") or []}
            rows: dict[str, list[tuple]] = {}
            for row in section.get("measured_rows") or []:
                rows.setdefault(row["key"], []).append((row["name"], row["row"], row.get("box")))
            for key, measured in rows.items():
                # An experiment saved on Dec 31 2026 has neither the look of
                # the blot here nor the place of its rows: as it was closed.
                blot = shown_as.get(key) or self._kept_blots.get(key) or {}
                out.append({
                    "key": key, "display": blot.get("display"), "geometry": blot.get("geometry"),
                    "rows": measured,
                })
        return out

    def _kept_boxes(self) -> list[dict]:
        """The boxes behind the kept densitometries, for the sheet Band measurements."""
        out: list[dict] = []
        seen: set[str] = set()
        for section in self._kept_for_export():
            for box in section.get("boxes") or []:
                record = {**box, "Measured": f"kept, {section.get('measured', '')}"}
                text = json.dumps(record, sort_keys=True, default=str)
                if text not in seen:
                    seen.add(text)
                    out.append(record)
        return out

    # ── In the experiment file ────────────────────────────────────────────────

    def _densitometries_with_keys(self, names: dict[str, str]) -> list[dict]:
        """The kept densitometries with the path of each blot replaced as ``names`` says."""
        out = json.loads(json.dumps(self._kept_densitometries))
        for section in out:
            sources = [
                source for replicate in section.get("replicates") or []
                for source in (replicate or {}).values() if source
            ]
            for item in [
                *sources, *(section.get("measured_rows") or []), *(section.get("blots") or []),
            ]:
                item["key"] = names.get(item.get("key"), item.get("key"))
            section["changed"] = {
                names.get(key, key): name for key, name in (section.get("changed") or {}).items()
            }
        return out

    @staticmethod
    def _has_values(section: dict) -> bool:
        return any(
            value is not None
            for key in ("target", "divided_by_values")
            for line in section.get(key) or [] if line
            for value in line
        )
