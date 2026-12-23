"""The notices about the measured rows, in words.

One line per kind of problem, in the order a reader should take them.  The
export writes them all beside the results.  The Band rows panel shows, as a
numbered list, only those that leave something for the user to decide or to
put right (``to_decide``): a list that also names what is merely good to know
is not read.
"""
from __future__ import annotations

from typing import Any, Callable

from utils.i18n import tr


#: The notices the Band rows panel lists: something is left for the user to
#: decide or to put right.  Two bands at one box (which one is meant?), a band
#: without a box, a band that goes on past the side of its box, a ratio that
#: cannot be worked out.  The other notices say what is good to know about a
#: value (saturated pixels, a box without a band, a band hardly above an empty
#: box, a value that moves with the box, a box lower than its band, rows on
#: different image files): the image shows saturated pixels in red and a box
#: without a band dashed, a box of Detect Band is as tall as the share of its
#: band it is meant to hold, and the export writes every notice.
TO_DECIDE = frozenset({
    "second_band", "joined_bands", "unboxed_band", "wide_band",
    "no_ratio", "lane_mismatch", "no_partner",
})


#: The notices that only the export writes.
GOOD_TO_KNOW = frozenset({
    "saturated", "no_band", "below_blank", "blank_caution",
    "cut_band", "low_box", "wide_range", "on_slope", "separate_images",
})


def to_decide(
    warnings: list[tuple[str, dict[str, Any]]],
) -> list[tuple[str, dict[str, Any]]]:
    """The notices of ``QuantSession.warnings()`` that the Band rows panel lists."""
    return [(code, details) for code, details in warnings if code in TO_DECIDE]


def _side(side: str, language: str) -> str:
    if side == "left":
        return tr("left of the boxes", language)
    if side == "gap":
        return tr("in a gap between the boxes", language)
    return tr("right of the boxes", language)


def quoted(name: str) -> str:
    """A file name as it stands in a plain-text notice: in quotation marks."""
    return f"\u201c{name}\u201d"


def band_ranges(bands: str) -> str:
    """"#1, #2, #3, #5" as "#1–#3, #5": three or more boxes in a run are named by its ends."""
    try:
        numbers = [int(part.strip().lstrip("#")) for part in bands.split(",")]
    except ValueError:
        return bands
    runs: list[list[int]] = []
    for number in numbers:
        if runs and number == runs[-1][-1] + 1:
            runs[-1].append(number)
        else:
            runs.append([number])
    return ", ".join(
        f"#{run[0]}\u2013#{run[-1]}" if len(run) >= 3 else ", ".join(f"#{n}" for n in run)
        for run in runs
    )


def notice_lines(
    warnings: list[tuple[str, dict[str, Any]]],
    language: str,
    name: Callable[[str], str] = quoted,
    short: bool = False,
) -> list[str]:
    """``QuantSession.warnings()`` as sentences (no numbers in front).

    ``short`` gives each notice as a few words and the place (what the Band
    rows panel shows; the whole sentence, with what to do, is its tooltip and
    what the export writes).  The two lists have the same length and order.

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
            tr("{image} row {row} ({bands})", language,
               **{**d, "bands": band_ranges(str(d["bands"])) if short else d["bands"]})
            for found, d in warnings if found == code
        ]

    def say(brief: str, whole: str, **values: str) -> str:
        return tr(brief if short else whole, language, **values)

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
        lines.append(say(
            "No band: {where}",
            "No band is seen in {where}. If a lane is empty that is as it should be; "
            "otherwise move the box onto its band, or delete the row.",
            where="; ".join(empty),
        ))
    below = bands("below_blank")
    if below:
        lines.append(say(
            "Not above blank: {where}",
            "Not above the blank in {where}: the box measures no more than empty membrane "
            "does (the 95th percentile of blank boxes on this image). Its value is kept, "
            "but it is noise, not an amount. If a lane is empty that is as it should be.",
            where="; ".join(below),
        ))
    faint = bands("blank_caution")
    if faint:
        lines.append(say(
            "Detected, quantify with caution: {where}",
            "Detected, quantify with caution: {where}. The box measures more than empty "
            "membrane does, but less than four times the blank limit (the 95th percentile "
            "of blank boxes on this image): the band is there, its amount is uncertain.",
            where="; ".join(faint),
        ))
    if saturated:
        lines.append(say(
            "Saturated: {where}",
            "Saturated pixels in {where}. A saturated band is underestimated: "
            "use a shorter exposure for quantification.",
            where="; ".join(saturated),
        ))
    if cut:
        lines.append(say(
            "Band taller than its box: {where}",
            "The band reaches past the top or bottom of its box in {where}. What lies outside "
            "the box is not counted: make the box taller, unless a second band is in the way.",
            where="; ".join(cut),
        ))
    wide = bands("wide_band")
    if wide:
        lines.append(say(
            "Band wider than its box: {where}",
            "The band goes on past the left or right edge of its box in {where}. What lies "
            "outside the box is not counted: drag the side of the box out to the end of the band.",
            where="; ".join(wide),
        ))
    if double:
        lines.append(say(
            "Second band beside the box: {where}",
            "Two bands of similar strength lie in or right beside the box in {where}. "
            "Check which band the box holds; to choose yourself, drag a box round the band you mean.",
            where="; ".join(double),
        ))
    if joined:
        lines.append(say(
            "One box holds two bands, measured together: {where}",
            "The box holds two bands in {where}, and its value is of both together. "
            "To measure one band, drag the top or bottom of the box to the dotted line "
            "between them; to measure both, make the box take in both wholly.",
            where="; ".join(joined),
        ))
    if missed:
        lines.append(say(
            "Band without a box: {where}",
            "A band may be without a box in {where}. If it belongs to the row, raise Lanes "
            "or drag a box round the whole row.",
            where="; ".join(missed),
        ))
    sloped = [
        (
            tr("{image} row {row} ({bands})", language,
               **{**d, "bands": band_ranges(str(d["bands"])) if short else d["bands"]}),
            d,
        )
        for code, d in warnings if code == "on_slope"
    ]
    for where, d in sloped:
        lines.append(say(
            "Value depends on box top and bottom: {where}",
            "In {where} the value depends on where the box begins and ends (up to ±{full}%; "
            "moving the sides only, ±{sides}%): these bands stand on a slope, such as the tail "
            "of a stronger band. Compare the lanes within the row only, with all boxes at the "
            "same height, and do not report amounts.",
            where=where, full=f"{float(d['full']):.0f}", sides=f"{float(d['sides']):.0f}",
        ))
    for code, d in warnings:
        if code != "low_box":
            continue
        lines.append(say(
            "Box low for its band: {where}",
            "In {where} the value depends on where the box begins and ends (up to ±{full}%; "
            "moving the sides only, ±{sides}%): the box is low for its band, or does not sit "
            "in the middle of it, and what lies outside the box is not counted. Make the boxes "
            "of this row taller, all to the same height, unless a second band is in the way.",
            where=tr("{image} row {row} ({bands})", language,
                     **{**d, "bands": band_ranges(str(d["bands"])) if short else d["bands"]}),
            full=f"{float(d['full']):.0f}", sides=f"{float(d['sides']):.0f}",
        ))
    if unsteady:
        lines.append(say(
            "Value changes with the box position: {where}",
            "The value depends on where the box sits in {where}: it changes by 20% or more "
            "when the box is redrawn a pixel or two away (a faint band or uneven background). "
            "Read these lanes with care.",
            where="; ".join(unsteady),
        ))
    if no_ratio:
        lines.append(say(
            "No ratio: {where}",
            "No ratio is calculated for {where}: there is no band to divide by.",
            where="; ".join(no_ratio),
        ))
    if mismatched:
        lines.append(say(
            "Different lane counts: replicate {replicates}",
            "Replicate {replicates}: the target row and its loading control have "
            "different numbers of lanes.",
            replicates=", ".join(mismatched),
        ))
    if alone:
        lines.append(say(
            "Nothing to divide by: {where}",
            "{where}: nothing to divide this target by. If it is another protein, "
            "type the protein names; a target without a loading control can be set "
            "to Divide by: Nothing.",
            where="; ".join(alone),
        ))
    if apart:
        lines.append(say(
            "Target and control on different images: replicate {replicates}",
            "Replicate {replicates}: the target and what it is divided by are on "
            "different images. A loading control should come from the same membrane.",
            replicates=", ".join(apart),
        ))
    return lines
