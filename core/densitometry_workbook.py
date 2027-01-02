"""The densitometry workbook of an export: one sheet per densitometry.

A densitometry is one target protein as the Data table and the chart showed
it: its replicates (each a band row of a named file, divided by a band row
of a named file), its groups (the lanes), the values and the chart.  The
blots that were measured together make one; a densitometry whose blots were
closed is kept as it was and has its own sheet.

Each sheet holds the Data table as the app shows it (Skye, Dec 31 2026: the
same format, nothing split into further tables), which file and band row each
replicate is, and a picture of the chart and of each blot with the band rows
used outlined.  What the charts were drawn from (ratios, mean, SD, SEM, n of
each group) is in one sheet after them, Calculations.

The sections are plain data (``densitometry`` dicts, see ``ColumnTable.
export_densitometries``), so a kept one is stored in the experiment file as
it is.  Nothing here needs Qt.
"""
from __future__ import annotations

import base64
import io
import math
import re
import textwrap
from pathlib import Path
from typing import Any

import pandas as pd
from openpyxl import Workbook
from openpyxl.drawing.image import Image as SheetImage
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.hyperlink import Hyperlink

# The sheets after the densitometries (and the list in front of them).
CALCULATIONS = "Calculations"
_OTHER_SHEETS = ("Contents", CALCULATIONS, "Band measurements", "Notices", "Method")
_DEFAULT_GROUP = re.compile(r"Group ([A-Z]+)")
# Named in every cell: without a name Excel takes the font of the computer's
# language, which on a Chinese one is SimSun, also for English text.
_FONT = "Arial"
_TITLE = Font(bold=True, size=14)
_HEADING = Font(bold=True, size=11)
_HEADER = Font(bold=True)
_LINK = Font(color="0563C1", underline="single", bold=True)
_MUTED = Font(italic=True, color="666666")
_WARNING = Font(bold=True, color="C00000")
_HEADER_FILL = PatternFill("solid", fgColor="E8EEF2")
_CHART_PX = 520            # width of the chart picture in the sheet
_BLOT_PX = 520             # width of each blot picture in the sheet
_ROW_PX = 20               # height of a sheet row, for placing pictures
_LINE_PT = 15              # height of one line of text in a cell


def _group_letters(index: int) -> str:
    n, out = index + 1, ""
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out = chr(ord("A") + rem) + out
    return out


def group_headers(groups: list[str]) -> list[str]:
    """The column title of each group: its lane, and its name where it was not renamed.

    A group keeps the default name "Group A" until it is renamed; the sheet
    then says which lane it is, "Lane 1 (Group A)".  A renamed group is
    called what the user called it, as on the chart.
    """
    headers = []
    for index, name in enumerate(groups):
        name = str(name or "").strip()
        if not name or name == f"Group {_group_letters(index)}":
            headers.append(f"Lane {index + 1} (Group {_group_letters(index)})")
        else:
            headers.append(name)
    return headers


def row_source(source: dict | None) -> str:
    """"blot1.tif, row 2 (GAPDH)" for one band row; "" when there is none."""
    if not source:
        return ""
    text = f"{source.get('file', '')}, row {source.get('row', '?')}"
    name = str(source.get("name") or "").strip()
    return f"{text} ({name})" if name else text


def sheet_title(section: dict) -> str:
    """What the sheet is about, "pERK ÷ GAPDH" or "pERK (not divided)"."""
    protein = section.get("protein") or "Target"
    # A densitometry saved under a name (one experiment of several on a blot) says so first.
    saved = f"{section['saved_as']}: " if section.get("saved_as") else ""
    if section.get("divided") and section.get("divided_by"):
        return f"{saved}{protein} ÷ {section['divided_by']}"
    if section.get("divided"):
        return f"{saved}{protein} ÷ loading control"
    return f"{saved}{protein} (not divided)"


def section_files(section: dict) -> list[str]:
    """The files of a densitometry, in the order its replicates name them."""
    files: list[str] = []
    for replicate in section.get("replicates") or []:
        for side in ("target", "divided_by"):
            source = (replicate or {}).get(side)
            if source and source.get("file") and source["file"] not in files:
                files.append(source["file"])
    return files


def section_keys(section: dict) -> set[str]:
    """The files of a densitometry by their path: two scans can have the same name."""
    return {
        str(source.get("key") or source.get("file"))
        for replicate in section.get("replicates") or []
        for source in ((replicate or {}).get("target"), (replicate or {}).get("divided_by"))
        if source and (source.get("key") or source.get("file"))
    }


def outdated_text(section: dict) -> str:
    """Why the values of a kept densitometry are not the latest ones ("" when they are)."""
    names = ", ".join(section.get("outdated_files") or [])
    if not names:
        return ""
    return (
        f"Out of date: {names}: boxes or names changed after these values were kept. Open "
        "all the blots of this sheet together and export again to bring it up to date."
    )


def name_sheets(sections: list[dict]) -> list[dict]:
    """The densitometries, each with the name of its sheet ("sheet"): its protein, used once.

    The files of its figure have the same name, so no character is in it that
    a file name cannot hold.
    """
    used = {name.casefold() for name in _OTHER_SHEETS}
    # How many proteins each saved densitometry has: with one, its name is the sheet.
    proteins: dict[str, int] = {}
    for section in sections:
        if section.get("saved_as"):
            proteins[section["saved_as"]] = proteins.get(section["saved_as"], 0) + 1

    def base(section: dict, position: int) -> str:
        saved = section.get("saved_as")
        if not saved:
            return section.get("protein") or f"Target {position}"
        if proteins[saved] > 1 and section.get("protein"):
            return f"{saved} {section['protein']}"
        return saved

    return [
        section if section.get("sheet") else
        {**section, "sheet": _sheet_name(base(section, position), used)}
        for position, section in enumerate(sections, start=1)
    ]


def _sheet_name(base: str, used: set[str]) -> str:
    clean = re.sub(r'[\[\]:*?/\\<>|"\x00-\x1f]', "-", base).strip().strip("'").rstrip(". ")
    clean = clean or "Densitometry"
    name = clean[:31].rstrip(". ")
    candidate, counter = name, 2
    while candidate.casefold() in used:
        tail = f" ({counter})"
        candidate = name[: 31 - len(tail)] + tail
        counter += 1
    used.add(candidate.casefold())
    return candidate


def _number(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(number) or math.isinf(number) else number


def decoded(data: str | bytes | None) -> bytes | None:
    """A picture (or PDF) of a densitometry, kept as base64 text."""
    if not data:
        return None
    if isinstance(data, bytes):
        return data
    try:
        return base64.b64decode(data)
    except (ValueError, TypeError):
        return None


class _Writer:
    """Writes one densitometry sheet from the top down."""

    def __init__(self, sheet, widths: list[float] | None = None) -> None:
        self.sheet = sheet
        self.row = 1
        self.widths = widths or []          # characters that fit in each column
        for column, width in enumerate(self.widths, start=1):
            sheet.column_dimensions[get_column_letter(column)].width = width

    def text(self, value: str, font: Font | None = None, column: int = 1) -> None:
        cell = self.sheet.cell(self.row, column, value)
        if font is not None:
            cell.font = font
        self.row += 1

    def paragraph(self, value: str, font: Font | None = None) -> None:
        """A longer text, wrapped over the width of the tables (the pictures are beside it)."""
        row = self.row
        self.text(value, font)
        self.sheet.merge_cells(start_row=row, end_row=row, start_column=1,
                               end_column=len(self.widths))
        self.sheet.cell(row, 1).alignment = Alignment(wrap_text=True, vertical="top")
        self._height(row, [(value, sum(self.widths))])

    def _height(self, row: int, texts: list[tuple[str, float]]) -> None:
        """Make a row as high as its wrapped texts need (Excel does not do it on opening)."""
        lines = max((len(textwrap.wrap(text, max(1, int(width)))) for text, width in texts),
                    default=1)
        if lines > 1:
            self.sheet.row_dimensions[row].height = lines * _LINE_PT

    def gap(self, rows: int = 1) -> None:
        self.row += rows

    def pairs(self, items: list[tuple[str, str]]) -> None:
        for item, value in items:
            self.sheet.cell(self.row, 1, item).font = _HEADER
            self.sheet.cell(self.row, 2, value)
            self.row += 1

    def table(self, header: list[str], rows: list[list[Any]]) -> None:
        # Numbers stand on the right of their cell: so do the names of their columns.
        is_text = [
            column == 0 or any(isinstance(values[column], str) for values in rows)
            for column in range(len(header))
        ]
        aligned = [
            Alignment(horizontal="left" if text else "right", vertical="top",
                      wrap_text=True, indent=1 if text and column else 0)
            for column, text in enumerate(is_text)
        ]
        self._cells(header, aligned)
        for cell in self.sheet[self.row - 1][: len(header)]:
            cell.font = _HEADER
            cell.fill = _HEADER_FILL
        for values in rows:
            self._cells(values, aligned)

    def _cells(self, values: list[Any], aligned: list[Alignment]) -> None:
        for column, value in enumerate(values):
            if value is None or value == "":
                continue
            number = _number(value) if not isinstance(value, str) else None
            cell = self.sheet.cell(self.row, column + 1, number if number is not None else value)
            cell.alignment = aligned[column]
        self._height(self.row, [
            (value, width - 2) for value, width in zip(values, self.widths)
            if isinstance(value, str)
        ])
        self.row += 1


def _matrix(lines: list | None, replicates: int, groups: int) -> list[list[float | None]]:
    out = []
    for rep in range(replicates):
        line = (lines or [])[rep] if rep < len(lines or []) else None
        out.append([
            _number(line[group]) if line is not None and group < len(line) else None
            for group in range(groups)
        ])
    return out


def data_table(section: dict) -> tuple[list[str], list[list[Any]]]:
    """One densitometry as the Data table of the app shows it: header and rows.

    Per replicate the target row, the row it is divided by (when it is) and
    the row "Ratio" (or "Relative"), under "Replicate", "Role" and the groups.
    """
    groups = list(section.get("groups") or [])
    divided = bool(section.get("divided"))
    result = section.get("result")
    if result is None:      # kept by the first builds: the chart values are that row
        result = section.get("chart_values") or section.get("ratio") or section.get("target")
    count = max(len(section.get("replicates") or []), len(section.get("target") or []))
    lines = [(section.get("protein") or "Target", section.get("target"))]
    if divided:
        lines.append((section.get("divided_by") or "Loading", section.get("divided_by_values")))
    lines.append(("Ratio" if divided else "Relative", result))
    values = [(role, _matrix(line, count, len(groups))) for role, line in lines]
    rows = [
        [f"Replicate {rep + 1}" if not position else "", role, *matrix[rep]]
        for rep in range(count) for position, (role, matrix) in enumerate(values)
    ]
    return ["Replicate", "Role", *group_headers(groups)], rows


def _one_page_wide(sheet) -> None:
    """Printed, or saved as PDF, the sheet is one page wide: tables beside pictures."""
    sheet.page_setup.orientation = "landscape"
    sheet.sheet_properties.pageSetUpPr.fitToPage = True
    sheet.page_setup.fitToWidth = 1
    sheet.page_setup.fitToHeight = 0


def write_section(sheet, section: dict) -> None:
    """One densitometry: its Data table, which blots it comes from, its chart and blots."""
    replicates = list(section.get("replicates") or [])
    divided = bool(section.get("divided"))
    header, rows = data_table(section)
    # The file names wrap in their cells rather than widen the columns of the groups.
    widths = [14, 30, 30] + [20] * max(0, len(header) - 3)
    writer = _Writer(sheet, widths)

    writer.text(f"Densitometry: {sheet_title(section)}", _TITLE)
    if section.get("kept") and section.get("saved_as"):
        writer.text(
            f"Saved as {section['saved_as']} with Save Densitometry"
            + (f" ({section['measured']})" if section.get("measured") else "")
            + ": the values as they were then.", _MUTED,
        )
    elif section.get("kept"):
        writer.text(
            "Kept from blots that were measured together and then closed"
            + (f" ({section['measured']})" if section.get("measured") else "")
            + ": the values as they were then.", _MUTED,
        )
    elif section.get("values_from", "").startswith("typed"):
        writer.text("Values typed by hand into the Data table (they do not come from the blots).",
                    _MUTED)
    else:
        writer.text("Measured on the blots open in the app at the time of the export.", _MUTED)
    if outdated_text(section):
        writer.paragraph(outdated_text(section), _WARNING)
    writer.gap()

    writer.text("Data table", _HEADING)
    writer.table(header, rows)
    control = section.get("control_group")
    if control and rows:
        groups = list(section.get("groups") or [])
        name = header[2 + groups.index(control)] if control in groups else control
        what = "target ÷ what it is divided by" if divided else "target"
        writer.paragraph(
            f"{rows[-1][1]}: {what}, then ÷ the mean of the control group ({name}).", _MUTED
        )
    for cell in section.get("typed_over") or []:
        writer.text(
            f"Typed over a measured value: Rep {cell.get('replicate')}, {cell.get('group')} "
            f"({cell.get('row')}): measured {cell.get('measured')}, used {cell.get('used')}",
            _MUTED,
        )
    writer.gap()

    if replicates:
        writer.text("Which blot each replicate comes from", _HEADING)
        source_header = ["Replicate", "Target band (file, band row)"]
        if divided:
            source_header.append("Divided by (file, band row)")
        writer.table(source_header, [
            [f"Replicate {number}", row_source((replicate or {}).get("target"))]
            + ([row_source((replicate or {}).get("divided_by"))] if divided else [])
            for number, replicate in enumerate(replicates, start=1)
        ])
        writer.text("Band rows are counted from the top of each blot, as in the Band rows list.",
                    _MUTED)

    _place_pictures(sheet, section, len(widths) + 2)
    _one_page_wide(sheet)


def _calculations(sheet, entries: list[tuple[str, dict]]) -> None:
    """Behind the charts, one block per densitometry: how it was charted, ratios, group statistics."""
    writer = _Writer(sheet, [30, 22, 22, 22, 22, 22, 22])
    writer.text("Calculations", _TITLE)
    writer.text("What the chart of each densitometry was drawn from.", _MUTED)
    for name, section in entries:
        groups = list(section.get("groups") or [])
        headers = group_headers(groups)
        writer.gap()
        writer.text(f"{name}: {sheet_title(section)}", _HEADING)
        facts = [("Values", section.get("value_name") or "Band intensity (net volume)")]
        if section.get("chart_shows_text"):
            facts.append(("The chart shows", section["chart_shows_text"]))
        if section.get("control_group"):
            index = groups.index(section["control_group"]) if section["control_group"] in groups else None
            control = headers[index] if index is not None else section["control_group"]
            how = section.get("control_group_is")
            facts.append(("Control group", f"{control}, {how}" if how else control))
            if section.get("control_group_note"):
                facts.append(("Control group note", section["control_group_note"]))
        if section.get("error_bars"):
            facts.append(("Error bars", section["error_bars"]))
        writer.pairs(facts)
        if section.get("divided") and section.get("ratio") is not None:
            writer.gap()
            other = section.get("divided_by") or "loading control"
            writer.text(f"Ratio: {section.get('protein') or 'Target'} ÷ {other}", _HEADING)
            count = max(len(section.get("replicates") or []), len(section.get("target") or []))
            writer.table(["Replicate", *headers], [
                [f"Replicate {number + 1}", *line]
                for number, line in enumerate(_matrix(section["ratio"], count, len(groups)))
            ])
        summary = section.get("summary") or []
        if summary:
            writer.gap()
            writer.text("Chart summary per group (the bars and their error bars)", _HEADING)
            rows, notes = [], []
            for index, entry in enumerate(summary):     # one entry per group, in their order
                # "No valid ratio (n = 0): ..." in full below the table, once.
                note = entry.get("note") or ""
                if note and note not in notes:
                    notes.append(note)
                rows.append([
                    headers[index] if len(summary) == len(groups) else entry.get("group"),
                    entry.get("mean"), entry.get("sd"), entry.get("sem"),
                    entry.get("ci95_half_width"), entry.get("n"), note.split(" (n = 0)")[0],
                ])
            writer.table(["Group", "Mean", "SD", "SEM", "95% CI half-width", "n", "Note"], rows)
            for note in notes:
                writer.paragraph(note, _MUTED)
        writer.gap()
    _one_page_wide(sheet)


def _link(cell, sheet_name: str, cells: str) -> None:
    """Make a cell a link to other cells of the workbook; a click selects them."""
    cell.hyperlink = Hyperlink(
        ref=cell.coordinate, location="'" + sheet_name.replace("'", "''") + f"'!{cells}"
    )
    cell.font = _LINK


def _picture(data: bytes, width: int) -> SheetImage | None:
    try:
        image = SheetImage(io.BytesIO(data))
    except Exception:
        return None
    if image.width and image.width > width:
        image.height = int(round(image.height * width / image.width))
        image.width = width
    return image


def _place_pictures(sheet, section: dict, column: int) -> None:
    """The chart, then each blot with the band rows used outlined, beside the tables."""
    letter = get_column_letter(column)
    row = 1
    chart = decoded(section.get("chart_png"))
    if chart:
        sheet.cell(row, column, "Chart").font = _HEADING
        picture = _picture(chart, _CHART_PX)
        if picture is not None:
            sheet.add_image(picture, f"{letter}{row + 1}")
            row += 2 + int(math.ceil(picture.height / _ROW_PX))
    for blot in section.get("blots") or []:
        sheet.cell(row, column, f"Blot: {blot.get('file', '')}").font = _HEADING
        row += 1
        if blot.get("caption"):
            sheet.cell(row, column, blot["caption"]).font = _MUTED
            row += 1
        data = decoded(blot.get("picture"))
        picture = _picture(data, _BLOT_PX) if data else None
        if picture is None:
            sheet.cell(row, column, "(no picture: the image file could not be read)").font = _MUTED
            row += 2
            continue
        sheet.add_image(picture, f"{letter}{row}")
        row += 1 + int(math.ceil(picture.height / _ROW_PX))


def _contents(sheet, entries: list[tuple[str, dict]]) -> None:
    writer = _Writer(sheet, [26, 30, 70, 12, 48])
    writer.text("Densitometry results", _TITLE)
    writer.text("One sheet per densitometry: the blots measured together for one target protein.",
                _MUTED)
    writer.gap()
    rows = []
    for name, section in entries:
        rows.append([name, sheet_title(section), ", ".join(section_files(section)),
                     len(section.get("replicates") or []),
                     "kept when its blots were closed" + (f" ({section['measured']})"
                                                          if section.get("measured") else "")
                     + (", out of date" if section.get("outdated_files") else "")
                     if section.get("kept") else "open at export"])
    writer.table(["Sheet", "Densitometry", "Blots (files)", "Replicates", "Measured"], rows)
    for offset, (name, _section) in enumerate(entries):
        _link(sheet.cell(5 + offset, 1), name, "A1")
    _one_page_wide(sheet)


def write_workbook(path: Path, sections: list[dict], extra: dict[str, pd.DataFrame]) -> list[str]:
    """Write the densitometry sheets first, then ``extra`` (every box, method...).

    With more than one densitometry a first sheet lists them.  Returns the
    names of the densitometry sheets, in order.
    """
    book = Workbook()
    first = book.active
    entries = [(section["sheet"], section) for section in name_sheets(sections)]
    if len(sections) > 1:
        first.title = "Contents"
        _contents(first, entries)
        targets = [book.create_sheet(name) for name, _section in entries]
    elif sections:
        first.title = entries[0][0]
        targets = [first]
    else:
        first.title = "Densitometry"
        first.cell(1, 1, "No densitometry: no band has been measured.")
        targets = []
    for sheet, (_name, section) in zip(targets, entries):
        write_section(sheet, section)
    if entries:
        _calculations(book.create_sheet(CALCULATIONS), entries)
    for name, frame in extra.items():
        _write_frame(book.create_sheet(name[:31]), frame)
    _name_the_font(book)
    book.save(path)
    return [name for name, _section in entries]


def _name_the_font(book: Workbook) -> None:
    named: dict[tuple, Font] = {}
    for sheet in book:
        for cells in sheet.iter_rows():
            for cell in cells:
                if cell.value is None:
                    continue
                font = cell.font
                key = (font.bold, font.italic, font.underline, font.size,
                       font.color.rgb if font.color is not None and font.color.type == "rgb" else None)
                if key not in named:
                    bold, italic, underline, size, color = key
                    named[key] = Font(name=_FONT, bold=bold, italic=italic, underline=underline,
                                      size=(size or 11) - 1, color=color)
                cell.font = named[key]


def _plain(value: Any) -> Any:
    if value is None:
        return None
    if hasattr(value, "item") and not isinstance(value, (str, bytes)):
        try:
            value = value.item()
        except (ValueError, AttributeError):
            pass
    if isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
        return None
    if isinstance(value, (list, tuple, dict, set)):
        return str(value)
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    return value


def _write_frame(sheet, frame: pd.DataFrame) -> None:
    """A table as pandas would write it, without its index."""
    for column, name in enumerate(frame.columns, start=1):
        sheet.cell(1, column, str(name)).font = _HEADER
    for row, values in enumerate(frame.itertuples(index=False, name=None), start=2):
        for column, value in enumerate(values, start=1):
            plain = _plain(value)
            if plain is not None:
                sheet.cell(row, column, plain)
    for cells in sheet.iter_cols():
        longest = max(len(str(cell.value)) for cell in cells if cell.value is not None)
        sheet.column_dimensions[cells[0].column_letter].width = max(9, min(60, longest + 2))
    sheet.freeze_panes = "A2"
