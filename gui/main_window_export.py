"""One Export: everything a submission needs, written into one folder.

Mixed into MainWindow (gui.main_window); methods rely on its attributes.

The folder holds the results workbook, the chart, the blot figure, the
uncropped blots (once with the cropped regions outlined, once with nothing
drawn on them), the imported files themselves, the methods and legend text,
and a record of the analysis (every box, role and display setting).
"""
from __future__ import annotations

import datetime
import hashlib
import json
import re
import shutil
from pathlib import Path

import numpy as np
from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt, QUrl
from PySide6.QtGui import (
    QColor, QDesktopServices, QFont, QImage, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen,
)
from PySide6.QtWidgets import QFileDialog, QMessageBox

from config.settings import APP_NAME, APP_URL, VERSION
from core.normalization import ERROR_SD, error_label
from core.densitometry_workbook import decoded, sheet_title
from core.experiment_file import EXTENSION
from core.export_engine import TIFFExporter, whole_blot_as_shown
from core.image_transform import geometry_transform_from_dict
from core import band_clarity, blank, box_fit, measure, provenance
from core.quant_session import (
    METRIC_MEAN, METRIC_NET, METRIC_RAW, ROLE_IGNORE, ROLE_LOADING, ROLE_TARGET, background_method_text, lane_ranges,
)
from core.report_text import (
    RAW_FOLDER, UNCROPPED_FILE, UNCROPPED_PLAIN_FILE, methods_document,
)
from utils.i18n import LANG_EN, tr
from core.notice_text import notice_lines
from utils.logger import get_logger
from gui.figure_generation import CHART_TIFF_DPI
from gui.localization import MessageBox
from gui.main_window_densitometry import without_pictures

log = get_logger(__name__)

RESULTS_FILE = "densitometry_results.xlsx"
CHARTS_FOLDER = "densitometry_figures"
METHODS_FILE = "methods.txt"
RECORD_FILE = "analysis_record.json"
FIGURE_STEM = "figure"

_PAGE_DPI = 300
_RAW_PREFIX_LENGTH = 80
_OUTLINE = QColor("#D0021B")


def _file_sha256(path: str) -> str | None:
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as handle:
            for chunk in iter(lambda: handle.read(1 << 20), b""):
                digest.update(chunk)
        return digest.hexdigest()
    except OSError:
        return None


def _pixels_sha256(pixels: np.ndarray | None) -> str | None:
    """A fingerprint of the pixel values that were measured, whatever file held them."""
    if pixels is None:
        return None
    data = np.ascontiguousarray(pixels)
    digest = hashlib.sha256(f"{data.dtype.str}:{data.shape}:".encode("ascii"))
    digest.update(data.tobytes())
    return digest.hexdigest()


def _gray_qimage(pixels: np.ndarray) -> QImage:
    """An 8-bit display array as a QImage that owns its data."""
    data = np.ascontiguousarray(pixels)
    if data.ndim == 3:
        height, width, _ = data.shape
        image = QImage(data.data, width, height, 3 * width, QImage.Format.Format_RGB888)
    else:
        height, width = data.shape
        image = QImage(data.data, width, height, width, QImage.Format.Format_Grayscale8)
    return image.copy()


def _raw_file_prefix(labels: list[str]) -> str:
    """The figure names of a scan as the start of a file name: "MAP3K2me2-3 (4h, 8h) - ".

    A file name cannot hold ":" or "/", so "IB:" is left out and "me2/3"
    becomes "me2-3".  A long list is cut, for the path lengths Windows allows.
    """
    text = ", ".join(re.sub(r"^\s*IB\s*:\s*", "", label) for label in labels)
    text = " ".join(re.sub(r'[<>:"/\\|?*\x00-\x1f]', "-", text).split()).lstrip(". ")
    if len(text) > _RAW_PREFIX_LENGTH:
        text = text[:_RAW_PREFIX_LENGTH].rstrip(" ,(") + "..."
    return f"{text} - " if text else ""


class ExportMixin:
    """The Export button of the top toolbar."""

    # ── What there is to export ───────────────────────────────────────────────

    def _export_slots(self) -> list[tuple[int, dict]]:
        """Loaded image slots, in import order."""
        return [
            (index, state)
            for index, state in enumerate(self._slot_states)
            if state.get("path") and self._image_panels[index].canvas.image_scene_size() is not None
        ]

    def _export_figure_window(self):
        figure = self._figure_mode_window
        return figure if figure is not None and figure.has_figure() else None

    def _has_something_to_export(self) -> bool:
        table = self._embedded_column_table
        return bool(
            self._quant_session.has_rows()
            or (table is not None and table.has_data())
            or bool(self._kept_densitometries)
            or bool(self._saved_densitometries)
            or self._export_figure_window() is not None
        )

    def _export_info(self) -> dict:
        """The facts the methods text, the legend and the record are written from."""
        session = self._quant_session
        table = self._embedded_column_table
        rows = [row for row in session.rows() if row.role != ROLE_IGNORE]

        def names(role: str) -> list[str]:
            seen: list[str] = []
            for row in rows:
                if row.role == role and row.name and row.name not in seen:
                    seen.append(row.name)
            return seen

        saturated = [
            {"image": values["image"], "row": values["row"], "lanes": values["lanes"]}
            for code, values in session.warnings()
            if code == "saturated"
        ]
        no_ratio = [
            {"image": values["image"], "row": values["row"], "lanes": values["lanes"]}
            for code, values in session.warnings()
            if code == "no_ratio"
        ]
        cut_bands = [
            {"image": values["image"], "row": values["row"], "bands": values["bands"]}
            for code, values in session.warnings()
            if code == "cut_band"
        ]
        equal_boxes = bool(rows) and all(
            len({(m.get("box_width"), m.get("box_height")) for m in row.measurements}) == 1
            for row in rows
        )
        images = []
        for index, state in self._export_slots():
            canvas = self._image_panels[index].canvas
            tone = canvas.get_image_transform_params()
            geometry = canvas.get_geometry_transform()
            source = self._source_file_for(state["path"])
            raw = canvas.raw_pixels_for_estimation()
            quant = self._quant_state(index)
            images.append({
                "width": int(raw.shape[1]) if raw is not None else None,
                "height": int(raw.shape[0]) if raw is not None else None,
                "pixel_type": str(raw.dtype) if raw is not None else None,
                "colour": bool(raw is not None and raw.ndim == 3),
                "acquisition": provenance.scn_acquisition(source),
                "detection": {
                    "lanes": quant.get("lane_count"),
                    "lanes_from": quant.get("lanes_from"),
                    "boxes_from": (
                        None if not quant.get("detections")
                        else "Detect Band on the whole image" if quant.get("whole_image")
                        else "regions drawn by the user"
                    ),
                    "bands": "bright on dark" if quant.get("light_on_dark", True) else "dark on light",
                },
                # The file the user imported; "path" is what was opened from it
                # (for an Image Lab document, its converted copy).
                "name": source.name,
                "source": str(source),
                "path": state["path"],
                "pixels_sha256": _pixels_sha256(raw),
                "low": tone.low, "high": tone.high, "gamma": tone.gamma, "inverted": tone.inverted,
                "rotation": geometry.rotation, "flip_x": geometry.flip_x, "flip_y": geometry.flip_y,
            })
        proteins = []
        for protein in session.proteins(ROLE_TARGET):
            described = session.describe(protein.id)
            proteins.append({
                "id": protein.id,
                "name": protein.name,
                "divided_by": described["reference_name"],
                "divided": described["reference"] is not None,
                "replicates": len(protein.rows),
            })
        return {
            "software": f"{APP_NAME} {provenance.version_text(VERSION)}",
            "software_url": APP_URL,
            "exported": datetime.datetime.now().strftime("%Y-%m-%d %H:%M"),
            "metric": session.metric,
            "background_method": session.background_method,
            "targets": names(ROLE_TARGET),
            "loadings": names(ROLE_LOADING),
            "proteins": proteins,
            "error_bars": table.error_kind() if table is not None else ERROR_SD,
            "data_points": bool(table is not None and table.data_points_shown()),
            "blank_mark_shown": bool(table is None or table.blank_mark_shown()),
            "has_loading": any(row.role == ROLE_LOADING for row in rows),
            "replicates": max((entry["replicates"] for entry in proteins), default=0),
            "lane_names": self.lane_names(),
            "baseline": table.baseline_group_name() if table is not None else "",
            "equal_boxes": equal_boxes,
            "saturated": saturated,
            "no_ratio": no_ratio,
            "cut_bands": cut_bands,
            "notices": notice_lines(session.warnings(), LANG_EN),
            # Boxes whose band stands close to a stronger one, or leans on it
            # without a dip between them (lane profile).
            "near_stronger": [
                {"image": row.image_name, "row": row.row_number, "lanes": lane_ranges(leaning)}
                for row in rows
                for leaning in [[
                    int(m.get("lane", index))
                    for index, m in enumerate(row.measurements, start=1)
                    if m.get("band_seen") is not False and not m.get("Below blank") and (
                        m.get("Near stronger")
                        or measure.ANCHOR_SHOULDER in str(m.get("Background from") or "")
                    )
                ]]
                if leaning and session.background_method == measure.METHOD_PROFILE
            ],
            # What an empty box measures, row by row.
            "blank": {
                "with_limit": sum(
                    1 for row in rows
                    if any(m.get("Blank limit") is not None for m in row.measurements)
                ),
                "no_limit": [
                    {"image": row.image_name, "row": row.row_number,
                     "lanes": lane_ranges([
                         int(m.get("lane", index))
                         for index, m in enumerate(row.measurements, start=1)
                         if m.get("Blank note")
                     ])}
                    for row in rows
                    if any(m.get("Blank note") for m in row.measurements)
                ],
                "caution": [
                    {"image": row.image_name, "row": row.row_number,
                     "lanes": lane_ranges([
                         int(m.get("lane", index))
                         for index, m in enumerate(row.measurements, start=1)
                         if m.get("Blank tier") == blank.TIER_CAUTION
                     ])}
                    for row in rows if row.caution_bands
                ],
                "below": [
                    {"image": row.image_name, "row": row.row_number,
                     "lanes": lane_ranges([
                         int(m.get("lane", index))
                         for index, m in enumerate(row.measurements, start=1)
                         if m.get("Below blank")
                     ])}
                    for row in rows if row.blank_bands
                ],
                # A target lane that is not above blank is marked in the chart.
                "marked_in_chart": any(
                    row.role == ROLE_TARGET and row.blank_lanes for row in rows
                ) and METRIC_NET in (
                    session.metric, None if table is None else table.chart_shows()
                ) and bool(
                    table is None or table.blank_mark_shown()
                ),
            },
            "images": images,
        }

    def _analysis_record(self, info: dict) -> dict:
        """Everything needed to trace a number back to its box, as plain data."""
        session = self._quant_session

        def closed_image(image: dict) -> dict:
            return {
                "file": image["name"],
                "path": self._experiment_origin_of(image["source"]),
                "sha256": _file_sha256(image["source"]),
                "display": {
                    "low": image["low"], "high": image["high"],
                    "gamma": image["gamma"], "inverted": image["inverted"],
                },
                "geometry": {
                    "rotation_deg": image["rotation"],
                    "flip_x": image["flip_x"], "flip_y": image["flip_y"],
                },
            }

        by_image: dict[str, list[dict]] = {}
        name_of = {image["path"]: image["name"] for image in info["images"]}
        for row in session.rows():
            by_image.setdefault(row.image_key, []).append({
                "row": row.row_number,
                "role": row.role,
                "replicate": row.replicate,
                "protein": row.name,
                "divided_by": (
                    {"file": name_of.get(row.divided_by[0], row.divided_by[0]),
                     "row": row.divided_by[1]}
                    if row.divided_by else None
                ),
                "boxes": [
                    {
                        "lane": int(m.get("lane", position)),
                        "x": m.get("box_x"), "y": m.get("box_y"),
                        "width": m.get("box_width"), "height": m.get("box_height"),
                        "area_px": m.get("Area"),
                        "raw_volume": m.get("IntDen"),
                        "background_per_px": m.get("Background"),
                        "background_from": m.get("Background from"),
                        "baseline_rows": m.get("Baseline rows"),
                        "baseline_reach_rows": m.get("Baseline reach"),
                        # First and last row of the taller box the ends were found on.
                        "baseline_found_on_box_rows": (
                            [m["Baseline box"][0], m["Baseline box"][1] - 1]
                            if m.get("Baseline box") else None
                        ),
                        "band_width_rows": m.get("Band width"),
                        "box_cuts_band": m.get("Cuts band"),
                        "band_wider_than_box_px": m.get("Band wider"),
                        "net_volume": m.get("Net IntDen"),
                        "net_volume_range": (
                            None if m.get("Net low") is None else [m.get("Net low"), m.get("Net high")]
                        ),
                        "net_volume_range_sides_only": (
                            None if m.get("Net side low") is None
                            else [m.get("Net side low"), m.get("Net side high")]
                        ),
                        "net_volume_other_method": m.get("Net other"),
                        "blank": m.get("Blank tier"),
                        "blank_limit": m.get("Blank limit"),
                        "blank_median": m.get("Blank median"),
                        "blank_boxes": m.get("Blank boxes"),
                        "blank_note": m.get("Blank note"),
                        "above_blank": (
                            None if m.get("Below blank") is None else not m.get("Below blank")
                        ),
                        "saturated_px": m.get("Saturated"),
                        "band_seen": m.get("band_seen"),
                    }
                    for position, m in enumerate(row.measurements, start=1)
                ],
            })
        images = [
            {
                "file": image["name"],
                # Where the user keeps the file (for a blot opened from an
                # experiment file, where it was when the experiment was saved).
                "path": self._experiment_origin_of(image["source"]),
                "sha256": _file_sha256(image["source"]),
                # The values that were measured: the same for the same data,
                # whichever file or folder they are read from.
                "pixels_sha256": image["pixels_sha256"],
                "size_px": [image["width"], image["height"]],
                "pixel_type": image["pixel_type"],
                "acquisition": image["acquisition"],
                "detection": image["detection"],
                **(
                    {"read_through": "a converted copy holding the unchanged pixel values"}
                    if image["source"] != image["path"] else {}
                ),
                "display": {
                    "low": image["low"], "high": image["high"],
                    "gamma": image["gamma"], "inverted": image["inverted"],
                },
                "geometry": {
                    "rotation_deg": image["rotation"],
                    "flip_x": image["flip_x"], "flip_y": image["flip_y"],
                },
                "band_rows": by_image.get(image["path"], []),
            }
            for image in info["images"]
        ]
        figure = self._export_figure_window()
        return {
            "software": {
                "name": APP_NAME, "version": VERSION, "build": provenance.build_commit(),
                "url": APP_URL,
                "libraries": provenance.library_versions(),
                "system": provenance.system_text(),
            },
            "exported": info["exported"],
            "experiment_file": str(self._experiment_path) if self._experiment_path else None,
            "value_used": {
                METRIC_NET: "net_volume", METRIC_RAW: "raw_volume", METRIC_MEAN: "mean",
            }[info["metric"]],
            "background": background_method_text(self._quant_session.background_method),
            "background_method": self._quant_session.background_method,
            "settings": {
                "profile_reach_px": (
                    f"{measure.REACH_BAND_WIDTHS} band widths (median width at half height of the "
                    f"band row) from the middle of the box, at least half the box height beyond "
                    f"the box and at least {measure.PROFILE_REACH_MIN_PX}; half the box height "
                    f"beyond the box where a stronger band is within {measure.NEAR_STRONGER_PX} px; "
                    f"never into another box"
                ),
                "baseline_reach_band_widths": measure.REACH_BAND_WIDTHS,
                "net_volume_rows": "the rows of the box only (the baseline may end outside the box)",
                "detect_band_box_holds_share": box_fit.TARGET_SHARE,
                "detect_band_sides_meet_above_share": box_fit.RUN_TOGETHER,
                "profile_smoothing": "1-2-1 over three rows, to find the ends of the baseline",
                "background_strip_px": [measure.BACKGROUND_STRIP_MIN_PX, measure.BACKGROUND_STRIP_MAX_PX],
                "strips_differ_at_noise": measure.STRIPS_DIFFER,
                "slope_step_share": [measure.SLOPE_STEP, 1.0 / measure.SLOPE_STEP],
                "slope_strips_even_within": measure.SLOPE_EVEN,
                "box_cuts_band_share": measure.CUT_SHARE,
                "net_volume_range_shift_px": measure.ROBUST_SHIFT_PX,
                "net_volume_range_grow_px": measure.ROBUST_GROW_PX,
                "blank_boxes_needed": blank.MIN_BLANK_BOXES,
                "blank_boxes_at_most": blank.MAX_BLANK_BOXES,
                "blank_limit_percentile": blank.LIMIT_PERCENTILE,
                "blank_caution_under_times_limit": blank.CAUTION_TIMES,
                "net_volume_other_method_is": (
                    measure.METHOD_STRIPS if session.background_method == measure.METHOD_PROFILE
                    else measure.METHOD_PROFILE
                ),
                "blank_within_box_heights": blank.NEAR_BOX_HEIGHTS,
                "blank_stands_out_at_sd": blank.STANDS_OUT,
                "band_seen_contrast": band_clarity.SEEN_CONTRAST,
                "band_seen_faint_significance": band_clarity.FAINT_SIGNIFICANCE,
                "band_seen_faint_share": band_clarity.FAINT_SHARE,
            },
            "ratios_left_empty": info["no_ratio"],
            "notices": list(info.get("notices", [])),
            "box_coordinates": "pixels of the image as shown (after rotation or flip)",
            "lane_names": info["lane_names"],
            "baseline": info["baseline"],
            # Per target protein: the values the chart was made from (measured,
            # or typed where "typed_over" or "values_from" says so), the control
            # group and how it was arrived at, every point and every group with
            # its n, mean and spread, as in the workbook.  "data_table" below
            # always holds what was measured on the images.
            "chart": list(info.get("chart", [])),
            "error_bars": error_label(info["error_bars"]),
            "data_points": bool(info.get("data_points")),
            "proteins": [
                {
                    "name": entry["name"],
                    "divided_by": entry["divided_by"] if entry["divided"] else None,
                    "replicates": entry["replicates"],
                    "data_table": session.table(entry["id"]),
                }
                for entry in info["proteins"]
            ],
            "data_table": session.table(),
            # The densitometries kept from blots that were closed before the
            # export: their sheets of the workbook, with the boxes behind them.
            "kept_densitometries": [
                without_pictures(section) for section in self._kept_for_export()
            ],
            "images": images,
            # Blots whose windows were closed at the export: those with strips
            # in the figure, and those only a kept densitometry was measured on.
            "figure_images": [closed_image(image) for image in info.get("figure_images", [])],
            "densitometry_images": [
                closed_image(image) for image in info.get("densitometry_images", [])
            ],
            "raw_files": list(info.get("raw_files", [])),
            "figure_crops": [
                {
                    "file": self._source_file_for(crop["image_path"]).name,
                    "label": crop["label"],
                    "headings": crop["headings"],
                    "x": crop["box"][0], "y": crop["box"][1],
                    "width": crop["box"][2], "height": crop["box"][3],
                }
                for crop in (figure.figure_crops() if figure is not None else [])
            ],
        }

    # ── Uncropped blots ───────────────────────────────────────────────────────

    def _measured_row_outlines(self) -> dict[str, list[tuple[str, QRectF]]]:
        """Per open image: its measured rows, outlined where the figure does not show the blot."""
        outlines: dict[str, list[tuple[str, QRectF]]] = {}
        for row in self._measured_rows_for_figure()["rows"]:
            box = QRectF(row["boxes"][0])
            for other in row["boxes"][1:]:
                box = box.united(other)
            label = row["name"] or tr("Row {row}", self._language, row=row["row_number"])
            on_screen = self._saved_name_on_screen()
            if on_screen:
                label = f"{on_screen}: {label}"
            outlines.setdefault(row["image_path"], []).append((label, box))
        # The band rows of the densitometries saved under a name, on the blots that are open.
        path_of = {
            self._blot_key(state["path"]): state["path"] for _index, state in self._export_slots()
        }
        for section in self._saved_sections():
            for row in section.get("measured_rows") or []:
                path = path_of.get(row.get("key"))
                if path is None or not row.get("box"):
                    continue
                label = row.get("name") or tr("Row {row}", self._language, row=row.get("row"))
                region = (f"{section['saved_as']}: {label}", QRectF(*row["box"]))
                if region not in outlines.setdefault(path, []):
                    outlines[path].append(region)
        return outlines

    def _export_blots(self, info: dict) -> tuple[list[dict], list[str]]:
        """Every whole blot of the package, and the names of those whose file is gone.

        The blots of the figure come first, in its order, then the closed ones
        that only a densitometry of the workbook was measured on, then the
        other open images.  An experiment often has more blots than the
        windows hold, so a blot whose window is closed is read from its file
        and shown with the display settings and the rotation its strip was
        cut with, or it was measured with.  A blot that is not in the figure
        has its measured band rows outlined.
        """
        open_canvas = {
            state["path"]: self._image_panels[index].canvas for index, state in self._export_slots()
        }
        open_info = {image["path"]: image for image in info["images"]}
        figure = self._export_figure_window()
        blots: dict[tuple, dict] = {}
        missing: list[str] = []

        def add_open(path: str) -> dict | None:
            canvas = open_canvas[path]
            key = (path, canvas.get_geometry_transform().sanitized())
            if key not in blots:
                pixels = canvas.current_display_pixels()
                scene = canvas.image_scene_size()
                if pixels is None or scene is None or scene.width() <= 0:
                    return None
                blots[key] = {
                    "path": path, "info": open_info[path], "image": _gray_qimage(pixels),
                    "scene": scene, "regions": [], "proteins": {}, "open": True,
                    "in_figure": False,
                }
            return blots[key]

        def add_closed(path: str, display: dict | None, turned: dict | None) -> dict | None:
            geometry = geometry_transform_from_dict(turned).sanitized()
            key = (path, geometry)
            if key not in blots:
                source = self._source_file_for(path)
                try:
                    pixels, tone = whole_blot_as_shown(path, display, turned)
                except Exception as exc:
                    log.warning("The blot %s could not be read for the export: %s", path, exc)
                    if source.name not in missing:
                        missing.append(source.name)
                    return None
                blots[key] = {
                    "path": path,
                    "info": {
                        "name": source.name, "source": str(source), "path": path,
                        "low": tone.low, "high": tone.high,
                        "gamma": tone.gamma, "inverted": tone.inverted,
                        "rotation": geometry.rotation,
                        "flip_x": geometry.flip_x, "flip_y": geometry.flip_y,
                    },
                    "image": _gray_qimage(pixels),
                    "scene": QSizeF(pixels.shape[1], pixels.shape[0]),
                    "regions": [], "proteins": {}, "open": False, "in_figure": False,
                }
            return blots[key]

        for crop in figure.figure_crops() if figure is not None else []:
            path = crop["image_path"]
            geometry = geometry_transform_from_dict(crop["geometry_transform"]).sanitized()
            canvas = open_canvas.get(path)
            if canvas is not None and canvas.get_geometry_transform().sanitized() == geometry:
                blot = add_open(path)
            else:
                # A blot that is open but was turned after its strip was cut
                # is shown here the way the strip shows it.
                blot = add_closed(path, crop["image_transform"], crop["geometry_transform"])
            if blot is not None:
                blot["in_figure"] = True
                label = " ".join(crop["label"].split())
                shown = blot["proteins"].setdefault(label, [])
                shown.extend(text for text in crop["headings"] if text not in shown)
                blot["regions"].append(
                    (self._named(label, crop["headings"]), QRectF(*crop["box"]))
                )
        # A blot of the figure is there already, an open one comes below.
        there = {self._blot_key(path) for path in open_canvas}
        there.update(self._blot_key(blot["path"]) for blot in blots.values())
        for closed in self._closed_blots_of_densitometries():
            if closed["key"] in there:
                continue
            blot = add_closed(
                str(self._viewer_file_of(closed["key"])), closed["display"], closed["geometry"]
            )
            if blot is None:
                continue
            for name, number, box in closed["rows"]:
                label = name or tr("Row {row}", self._language, row=number)
                blot["proteins"].setdefault(label, [])
                region = (label, QRectF(*box)) if box else None
                if region and region not in blot["regions"]:    # one loading row of two proteins
                    blot["regions"].append(region)
        shown = {blot["path"] for blot in blots.values()}
        rest = [path for path in open_canvas if path not in shown]
        measured = self._measured_row_outlines() if rest else {}
        for path in rest:
            blot = add_open(path)
            if blot is not None:
                blot["regions"].extend(measured.get(path, []))
                blot["proteins"].update((label, []) for label, _region in blot["regions"])
        return list(blots.values()), missing

    @staticmethod
    def _named(label: str, headings: list[str]) -> str:
        """A protein and the part of the figure it stands in: "IB: pERK (48h)"."""
        if label and headings:
            return f"{label} ({', '.join(headings)})"
        return label or ", ".join(headings)

    def _blot_labels(self, blot: dict) -> list[str]:
        """The proteins of a blot, each once with all its parts: "IB: pERK (4h, 8h)"."""
        names = [self._named(label, headings) for label, headings in blot["proteins"].items()]
        return [name for name in names if name]

    def _write_uncropped_blots(self, path: Path, blots: list[dict], *, labeled: bool) -> None:
        """One page per blot: the whole blot, with the shown regions outlined or as it is.

        These pages go into a paper's supplementary file as they are.  The
        labeled ones name the proteins and say what the outlines are; the
        others carry no text.  Which file is on which page, and the display
        settings, are for the author: methods.txt lists them by page.
        """
        writer = QPdfWriter(str(path))
        writer.setResolution(_PAGE_DPI)
        writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        writer.setPageMargins(QMarginsF(15, 15, 15, 15), QPageLayout.Unit.Millimeter)
        writer.setTitle("Uncropped blots")
        painter = QPainter()
        if not painter.begin(writer):
            raise OSError(f"Cannot write {path}")
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            point = _PAGE_DPI / 72.0
            page = QRectF(painter.viewport())
            for number, blot in enumerate(blots):
                if number:
                    writer.newPage()
                regions = blot["regions"] if labeled else []
                caption = ""
                if regions:
                    proteins = ", ".join(self._blot_labels(blot))
                    caption = f"{proteins}. " if proteins else ""
                    caption += "Red outlines: " + (
                        "the regions shown in the figure." if blot["in_figure"]
                        else "the measured band rows."
                    )
                self._paint_uncropped_page(
                    painter, page, point, blot["image"], blot["scene"], regions, caption,
                )
        finally:
            painter.end()

    # ── The densitometry figures ──────────────────────────────────────────────

    @staticmethod
    def _write_densitometry_figures(folder: Path, densitometries: list[dict]) -> int:
        """The chart of each densitometry as a PDF and a TIFF in ``folder``; how many."""
        count = 0
        for section in densitometries:
            pdf, picture = decoded(section.get("chart_pdf")), decoded(section.get("chart_print"))
            if not pdf or not picture:
                continue
            folder.mkdir(parents=True, exist_ok=True)
            (folder / f"{section['sheet']}.pdf").write_bytes(pdf)
            TIFFExporter().export_png(
                picture, str(folder / f"{section['sheet']}.tiff"),
                dpi=CHART_TIFF_DPI,
            )
            count += 1
        return count

    # ── The imported files ────────────────────────────────────────────────────

    def _copy_raw_blots(self, folder: Path, blots: list[dict]) -> tuple[list[dict], list[str]]:
        """Copy the file each blot was imported from into ``folder``, unchanged.

        In front of its own name each copy says what it shows, in the words of the uncropped blots: "MAP3K2 (48h) - scan 12.scn".
        Returns what was copied (name in the folder, where the user keeps it,
        hash) and the names of the files that are gone.  One Image Lab
        document that gave several of the blots is copied once.
        """
        copied: list[dict] = []
        missing: list[str] = []
        seen: set[str] = set()
        taken: set[str] = set()

        def source_key(blot: dict) -> str:
            return str(Path(blot["info"]["source"]).expanduser().resolve())

        labels: dict[str, list[str]] = {}
        for blot in blots:
            names = labels.setdefault(source_key(blot), [])
            names.extend(name for name in self._blot_labels(blot) if name not in names)
        for blot in blots:
            source = Path(blot["info"]["source"])
            key = source_key(blot)
            if key in seen:
                continue
            seen.add(key)
            if not source.is_file():
                missing.append(source.name)
                continue
            # Two scans of one name (from two folders) stay apart; Windows and
            # macOS take "A.scn" and "a.scn" for the same file.
            stem = _raw_file_prefix(labels[key]) + source.stem
            name, counter = stem + source.suffix, 2
            while name.casefold() in taken:
                name = f"{stem} ({counter}){source.suffix}"
                counter += 1
            taken.add(name.casefold())
            folder.mkdir(parents=True, exist_ok=True)
            shutil.copy2(source, folder / name)
            digest = _file_sha256(str(folder / name))
            if digest is None or digest != _file_sha256(str(source)):
                raise OSError(f"{source.name} was not copied completely")
            copied.append({
                "file": f"{folder.name}/{name}",
                "path": self._experiment_origin_of(source),
                "sha256": digest,
            })
        return copied, missing

    @staticmethod
    def _paint_uncropped_page(painter, page, point, image, scene, regions, caption) -> None:
        """The whole blot at the top of the page; the image sits the same in both files."""
        text_font = QFont("Arial")
        text_font.setPixelSize(round(8 * point))
        label_font = QFont("Arial")
        label_font.setPixelSize(round(8 * point))
        label_font.setBold(True)

        caption_height = 34 * point
        area = QRectF(
            page.left(), page.top(), page.width(), page.height() - caption_height - 6 * point,
        )
        scale = min(area.width() / image.width(), area.height() / image.height())
        target = QRectF(area.left(), area.top(), image.width() * scale, image.height() * scale)
        painter.drawImage(target, image)
        painter.setPen(QPen(QColor("#808080"), 0.5 * point))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(target)

        # Regions are in image (scene) pixels; the page shows the image at ``per_px``.
        per_px = target.width() / scene.width()
        painter.setFont(label_font)
        metrics = painter.fontMetrics()
        tags: list[QRectF] = []
        for label, region in regions:
            box = QRectF(
                target.left() + region.x() * per_px, target.top() + region.y() * per_px,
                region.width() * per_px, region.height() * per_px,
            ).intersected(target)
            if box.isEmpty():
                continue
            painter.setPen(QPen(_OUTLINE, 1.0 * point))
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawRect(box)
            if not label:
                continue
            width = metrics.horizontalAdvance(label) + 6 * point
            height = metrics.height() + 2 * point
            tag = QRectF(box.left(), box.top() - height, width, height)
            if tag.top() < target.top():
                tag.moveTop(box.bottom())
            tag.moveRight(min(tag.right(), max(target.right(), target.left() + width)))
            # Names of regions side by side can be wider than the regions.
            step = height if tag.top() >= box.bottom() else -height
            while any(tag.intersects(other) for other in tags):
                tag.translate(0, step)
            tags.append(tag)
            painter.fillRect(tag, QColor(255, 255, 255, 235))
            painter.setPen(_OUTLINE)
            painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)

        if not caption:
            return
        painter.setPen(QColor("#000000"))
        painter.setFont(text_font)
        painter.drawText(
            QRectF(page.left(), target.bottom() + 6 * point, page.width(), caption_height),
            Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
            caption,
        )

    # ── The package ───────────────────────────────────────────────────────────

    @staticmethod
    def _free_export_folder(folder: Path) -> Path:
        """``folder``, or the first "name (2)" that is not taken: nothing is ever replaced."""
        free, counter = folder, 2
        while free.exists():
            free = folder.with_name(f"{folder.name} ({counter})")
            counter += 1
        return free

    def _suggested_export_name(self) -> str:
        """The name of the experiment's own file; without one, the date and time."""
        if self._experiment_path is not None:
            return self._experiment_path.stem
        return f"WB export {datetime.datetime.now():%Y-%m-%d %H%M}"

    def export_package(
        self, parent: Path, *, name: str | None = None, dated: bool = True,
        raw_files: bool = True,
    ) -> tuple[Path, list[tuple[str, str]], list[str]]:
        """Write the package into a new folder under ``parent``, called ``name``.

        Without a name the folder gets the suggested one; where the name is
        taken, a number is added.
        With ``dated=False`` the files go into ``parent`` itself (a batch run
        names the folders after its inputs).  With ``raw_files=False`` the
        imported files are not copied, neither on their own nor inside an
        experiment file (a batch run has them at hand).  Returns the folder,
        the files written as (name, what it is) and the parts left out, each
        with its reason.
        """
        if dated:
            folder = self._free_export_folder(
                Path(parent) / (name or self._suggested_export_name())
            )
            folder.mkdir(parents=True)
        else:
            folder = Path(parent)
            folder.mkdir(parents=True, exist_ok=True)
        info = self._export_info()
        written: list[tuple[str, str]] = []
        skipped: list[str] = []
        language = self._language

        def attempt(what: str, action) -> None:
            try:
                action()
            except Exception as exc:  # one failed part must not lose the others
                log.error("Export of %s failed: %s", what, exc)
                skipped.append(f"{what}: {exc}")

        table = self._embedded_column_table
        if table is not None and (
            table.has_data() or self._quant_session.has_rows() or self._kept_densitometries
            or self._saved_densitometries
        ):
            densitometries: list[dict] = []

            def write_results() -> None:
                densitometries.extend(table.densitometries_to_export())
                table.export_table_xlsx(folder / RESULTS_FILE, densitometries)
                written.append((
                    RESULTS_FILE,
                    "one sheet per densitometry (its Data table, which file and band row each "
                    "replicate is, the chart and the blots), then every measured box and the method",
                ))
                for section in self._kept_for_export():
                    if section["outdated_files"]:
                        skipped.append(tr(
                            "The latest values of {names} in the sheet of {title}: open all "
                            "the blots of that sheet together, then export again.", language,
                            names=", ".join(section["outdated_files"]), title=sheet_title(section),
                        ))
            attempt(RESULTS_FILE, write_results)
            # The numbers of each chart exactly as the workbook holds them: the
            # record, the methods text and the legend are written from these.
            info["chart"] = table.last_chart_records()

            def write_charts() -> None:
                charts = self._write_densitometry_figures(folder / CHARTS_FOLDER, densitometries)
                if charts:
                    written.append((
                        f"{CHARTS_FOLDER}/",
                        f"the figure of each densitometry ({charts}), named as its sheet: PDF "
                        f"(vector) and TIFF ({CHART_TIFF_DPI:.0f} dpi)",
                    ))
                else:
                    skipped.append(tr(
                        "Chart: there is no chart yet (the chart area says what is missing).", language
                    ))
            attempt(CHARTS_FOLDER, write_charts)
        else:
            skipped.append(tr("Results and chart: no band has been measured.", language))

        figure = self._export_figure_window()
        if figure is not None:
            def write_figure() -> None:
                for path in figure.export_figure_files(folder, FIGURE_STEM):
                    kind = {
                        ".pdf": "PDF page with real text and lines",
                        ".tiff": f"{figure.figure_tiff_dpi():.0f} dpi image",
                    }.get(path.suffix, "editable slide")
                    written.append((path.name, f"blot figure ({kind})"))
            attempt(tr("Figure", language), write_figure)
        else:
            skipped.append(tr(
                "Blot figure: none yet. Open ② Figure Layout and choose Use Measured Bands.", language
            ))

        blots: list[dict] = []

        def collect_blots() -> None:
            found, missing = self._export_blots(info)
            blots.extend(found)
            info["figure_images"] = [
                blot["info"] for blot in blots if not blot["open"] and blot["in_figure"]
            ]
            info["densitometry_images"] = [
                blot["info"] for blot in blots if not blot["open"] and not blot["in_figure"]
            ]
            info["uncropped_pages"] = [
                {"image": blot["info"], "labels": self._blot_labels(blot)} for blot in blots
            ]
            for name in missing:
                skipped.append(tr(
                    "{name}: the image file is no longer there, so the whole blot and its "
                    "original file are not included.", language, name=name,
                ))
            if not blots:
                skipped.append(tr("Uncropped blots: no image is open.", language))
        attempt(tr("Uncropped blots", language), collect_blots)

        for name, labeled, what in (
            (UNCROPPED_FILE, True, "whole blots with the shown regions outlined and named"),
            (UNCROPPED_PLAIN_FILE, False, "the same pages with no outlines and no text"),
        ):
            def write_uncropped(name=name, labeled=labeled, what=what) -> None:
                self._write_uncropped_blots(folder / name, blots, labeled=labeled)
                written.append((name, what))
            if blots:
                attempt(name, write_uncropped)

        if raw_files and blots:
            def copy_raw() -> None:
                copied, missing = self._copy_raw_blots(folder / RAW_FOLDER, blots)
                for name in missing:
                    skipped.append(tr(
                        "{name}: the file it was imported from is no longer there, so it is "
                        "not in {folder}.", language, name=name, folder=RAW_FOLDER,
                    ))
                if copied:
                    info["raw_files"] = copied
                    written.append((
                        f"{RAW_FOLDER}/",
                        f"the imported image files, unchanged ({len(copied)}); in front of the "
                        "name of each stands what it shows",
                    ))
            attempt(RAW_FOLDER, copy_raw)

        if raw_files and self._experiment_has_blots():
            # Named like the folder, so Recent Experiments tells two exports apart.
            experiment_name = f"{folder.name}{EXTENSION}"

            def write_experiment() -> None:
                self.write_experiment_copy(folder / experiment_name)
                written.append((
                    experiment_name,
                    "the whole experiment: open it in WB Analyzer Pro to go on editing",
                ))
            attempt(experiment_name, write_experiment)

        def write_record() -> None:
            record = self._analysis_record(info)
            (folder / RECORD_FILE).write_text(
                json.dumps(record, indent=2, ensure_ascii=False, default=str), encoding="utf-8"
            )
            written.append((RECORD_FILE, "every box, role, value and display setting"))
        attempt(RECORD_FILE, write_record)

        def write_methods() -> None:
            listed = written + [(METHODS_FILE, "this file")]
            (folder / METHODS_FILE).write_text(methods_document(info, listed), encoding="utf-8")
            written.append((METHODS_FILE, "methods paragraph and figure legend draft"))
        attempt(METHODS_FILE, write_methods)
        return folder, written, skipped

    def _on_export_requested(self) -> None:
        language = self._language
        if not self._has_something_to_export():
            MessageBox.information(
                self, tr("Export", language),
                tr("There is nothing to export yet. Import a blot image first.", language),
            )
            return
        start = self._persistence.default_results_export_dir()
        # The folder is named and placed in one window.  A name that is taken
        # gets a number, so there is no question about replacing anything.
        chosen, _ = QFileDialog.getSaveFileName(
            self, tr("Name the export folder and choose where to save it", language),
            str(self._free_export_folder(Path(start) / self._suggested_export_name())),
            options=QFileDialog.Option.DontConfirmOverwrite,
        )
        if not chosen:
            return
        try:
            folder, written, skipped = self.export_package(
                Path(chosen).parent, name=Path(chosen).name
            )
        except OSError as exc:
            MessageBox.critical(
                self, tr("Export", language),
                tr("The export folder could not be created:\n{error}", language, error=str(exc)),
            )
            return
        self._persistence.remember_results_export_dir(Path(chosen).parent)
        experiment = folder / f"{folder.name}{EXTENSION}"
        if experiment.is_file():
            self._persistence.remember_experiment(experiment)

        lines = [tr("Saved to:\n{folder}", language, folder=str(folder)), ""]
        lines += [f"✓ {name}" for name, _what in written]
        if skipped:
            lines += ["", tr("Not included:", language)]
            lines += [f"– {reason}" for reason in skipped]
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Information)
        box.setWindowTitle(tr("Export", language))
        box.setText("\n".join(lines))
        open_button = box.addButton(tr("Open folder", language), QMessageBox.ButtonRole.ActionRole)
        box.addButton(QMessageBox.StandardButton.Ok)
        box.exec()
        if box.clickedButton() is open_button:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(folder)))
        self._status_bar.showMessage(
            tr("Exported {count} files to {folder}", language, count=len(written), folder=str(folder)),
            8000,
        )
