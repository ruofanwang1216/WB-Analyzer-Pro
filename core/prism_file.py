"""The densitometries as a GraphPad Prism file (.pzfx), with every value in place.

A ``.pzfx`` file is XML: its data tables are plain text, which Prism 5 and
later reads (see "pzf vs pzfx file format" in the Prism user guide).  The
layout of the elements follows the MIT-licensed ``pzfx`` package (Yue Jiang),
which writes such files from R and Python.  Each table is a Column table: one
column per group, one row per replicate, titled as in the workbook.
"""
from __future__ import annotations

import datetime
from pathlib import Path
from xml.etree import ElementTree as ET

from core.densitometry_workbook import row_source, section_tables, sheet_title

_NAMESPACE = "http://graphpad.com/prism/Prism.htm"


def _table(number: int, title: str, columns: list[str], rows: list[str],
           values: list[list[float | None]]) -> ET.Element:
    table = ET.Element("Table", {
        "ID": f"Table{number}", "XFormat": "none", "YFormat": "replicates", "Replicates": "1",
        "TableType": "OneWay", "EVFormat": "AsteriskAfterNumber",
    })
    ET.SubElement(table, "Title").text = title
    titles = ET.SubElement(ET.SubElement(table, "RowTitlesColumn", {"Width": "120"}), "Subcolumn")
    for row in rows:
        ET.SubElement(titles, "d").text = row
    large = any(abs(value) >= 1000 for line in values for value in line if value is not None)
    for index, column in enumerate(columns):
        y_column = ET.SubElement(table, "YColumn", {
            "Width": "100", "Decimals": "0" if large else "3", "Subcolumns": "1",
        })
        ET.SubElement(y_column, "Title").text = column
        cells = ET.SubElement(y_column, "Subcolumn")
        for line in values:
            cell = ET.SubElement(cells, "d")
            if line[index] is not None:
                cell.text = repr(line[index])
    return table


def _sources(sections: list[dict]) -> list[str]:
    lines = ["Densitometry from WB Analyzer Pro. Where each row of the tables comes from:"]
    for section in sections:
        lines.append(f"{section.get('sheet') or ''}: {sheet_title(section)}")
        for number, replicate in enumerate(section.get("replicates") or [], start=1):
            target = row_source((replicate or {}).get("target")) or "no target row"
            other = row_source((replicate or {}).get("divided_by"))
            lines.append(f"Rep {number}: {target}" + (f" ÷ {other}" if other else ""))
    return lines


def write_prism_file(path: Path, sections: list[dict]) -> int:
    """Write the tables of ``sections`` (named, see ``name_sheets``); returns how many."""
    root = ET.Element("GraphPadPrismFile", {"xmlns": _NAMESPACE, "PrismXMLVersion": "5.00"})
    ET.SubElement(ET.SubElement(root, "Created"), "OriginalVersion", {
        # Prism looks here for the version of the format, not for who wrote the file.
        "CreatedByProgram": "GraphPad Prism", "CreatedByVersion": "6.0f.254", "Login": "",
        "DateTime": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    })
    ET.SubElement(ET.SubElement(root, "InfoSequence"), "Ref", {"ID": "Info0", "Selected": "1"})
    info = ET.SubElement(root, "Info", {"ID": "Info0"})
    ET.SubElement(info, "Title").text = "Where the values come from"
    font = ET.SubElement(ET.SubElement(info, "Notes"), "Font",
                         {"Color": "#000000", "Face": "Helvetica"})
    for position, line in enumerate(_sources(sections)):
        if position:
            ET.SubElement(font, "BR").tail = line
        else:
            font.text = line

    tables = []
    for section in sections:
        columns, rows, blocks = section_tables(section)
        for kind, _title, values in blocks:
            tables.append(_table(
                len(tables), f"{section.get('sheet') or 'Densitometry'}: {kind}", columns, rows,
                values,
            ))
    sequence = ET.SubElement(root, "TableSequence")
    for number in range(len(tables)):
        ET.SubElement(sequence, "Ref", {"ID": f"Table{number}"} | ({"Selected": "1"} if not number else {}))
    root.extend(tables)
    ET.ElementTree(root).write(path, encoding="UTF-8", xml_declaration=True)
    return len(tables)
