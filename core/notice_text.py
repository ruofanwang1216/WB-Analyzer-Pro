"""The notices about the measured rows, in words.

One line per kind of problem, in the order a reader should take them.  The
Band rows panel shows them as a numbered list, and the export writes the same
lines beside the results, so a caution seen on screen is not lost on paper.
"""
from __future__ import annotations

from typing import Any, Callable

from utils.i18n import tr


def _side(side: str, language: str) -> str:
    if side == "left":
        return tr("left of the boxes", language)
    if side == "gap":
        return tr("in a gap between the boxes", language)
    return tr("right of the boxes", language)


def quoted(name: str) -> str:
    """A file name as it stands in a plain-text notice: in quotation marks."""
    return f"\u201c{name}\u201d"


def notice_lines(
    warnings: list[tuple[str, dict[str, Any]]],
    language: str,
    name: Callable[[str], str] = quoted,
) -> list[str]:
    """``QuantSession.warnings()`` as sentences (no numbers in front).

    ``name`` writes a file name so that it stands out from the sentence:
    quotation marks in plain text (the export), and the Band rows panel adds
    italics and an underline.
    """
    warnings = [
        (code, {**details, "image": name(str(details["image"]))} if "image" in details else details)
        for code, details in warnings
    ]

    def lanes(details: dict[str, Any]) -> str:
        return tr(
            "{image} row {row} (lanes {lanes})"
            if any(mark in details["lanes"] for mark in "–,")
            else "{image} row {row} (lane {lanes})",
            language, **details,
        )

    def bands(code: str) -> list[str]:
        return [
            tr("{image} row {row} ({bands})", language, **d)
            for found, d in warnings if found == code
        ]

    def replicate(details: dict[str, Any]) -> str:
        protein = details.get("protein")
        return f"{protein} {details['replicate']}" if protein else str(details["replicate"])

    missed = [
        tr("{image} row {row} ({side})", language,
           image=d["image"], row=d["row"], side=_side(str(d.get("side")), language))
        for code, d in warnings if code == "unboxed_band"
    ]

    saturated = [lanes(d) for code, d in warnings if code == "saturated"]
    no_ratio = [lanes(d) for code, d in warnings if code == "no_ratio"]
    mismatched = [replicate(d) for code, d in warnings if code == "lane_mismatch"]
    apart = [replicate(d) for code, d in warnings if code == "separate_images"]
    alone = [
        tr("{image} row {row}", language, image=d["image"], row=d["row"])
        for code, d in warnings if code == "no_partner"
    ]
    empty, cut = bands("no_band"), bands("cut_band")
    double, unsteady = bands("second_band"), bands("wide_range")
    joined = bands("joined_bands")

    lines: list[str] = []
    if empty:
        lines.append(tr(
            "No band is seen in {where}. If a lane is empty that is as it should be; "
            "otherwise move the box onto its band, or delete the row.",
            language, where="; ".join(empty),
        ))
    if saturated:
        lines.append(tr(
            "Saturated pixels in {where}. A saturated band is underestimated: "
            "use a shorter exposure for quantification.",
            language, where="; ".join(saturated),
        ))
    if cut:
        lines.append(tr(
            "The band reaches past its box in {where}. Part of the band is then "
            "subtracted as background: make the box taller.",
            language, where="; ".join(cut),
        ))
    if double:
        lines.append(tr(
            "Two bands of similar strength lie in or right beside the box in {where}. "
            "Check which band the box holds; to choose yourself, drag a box round the band you mean.",
            language, where="; ".join(double),
        ))
    if joined:
        lines.append(tr(
            "Two close bands in one box, measured together, in {where}. "
            "To measure one, drag the top or bottom of the box to the dotted line between them.",
            language, where="; ".join(joined),
        ))
    if missed:
        lines.append(tr(
            "A band may be without a box in {where}. If it belongs to the row, raise Lanes "
            "or drag a box round the whole row.",
            language, where="; ".join(missed),
        ))
    if unsteady:
        lines.append(tr(
            "The value depends on where the box sits in {where}: it changes by 20% or more "
            "when the box is redrawn a pixel or two away (a faint band or uneven background). "
            "Read these lanes with care.",
            language, where="; ".join(unsteady),
        ))
    if no_ratio:
        lines.append(tr(
            "No ratio is calculated for {where}: there is no band to divide by.",
            language, where="; ".join(no_ratio),
        ))
    if mismatched:
        lines.append(tr(
            "Replicate {replicates}: the target row and its loading control have "
            "different numbers of lanes.",
            language, replicates=", ".join(mismatched),
        ))
    if alone:
        lines.append(tr(
            "{where}: nothing to divide this target by. If it is another protein, "
            "type the protein names; a target without a loading control can be set "
            "to Divide by: Nothing.",
            language, where="; ".join(alone),
        ))
    if apart:
        lines.append(tr(
            "Replicate {replicates}: the target and what it is divided by are on "
            "different images. A loading control should come from the same membrane.",
            language, replicates=", ".join(apart),
        ))
    return lines
