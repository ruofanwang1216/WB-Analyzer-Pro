"""Methods paragraph, figure legend and analysis record of one export.

The text states what the software did and nothing else: every sentence is
built from the session (roles, value choice, replicates, display settings),
so it can be pasted into a manuscript and stays true to the numbers.

This module is Qt-free.
"""
from __future__ import annotations

import re
from typing import Any

from core.normalization import ERROR_CI95, ERROR_SD, error_label
from core.quant_session import METRIC_NET

UNCROPPED_FILE = "uncropped_blots.pdf"
_DEFAULT_LANE_NAME = re.compile(r"^Group [A-Z]+$")


def join_names(names: list[str]) -> str:
    """["a", "b", "c"] → "a, b and c"."""
    names = [name for name in names if name]
    if len(names) <= 1:
        return "".join(names)
    return f"{', '.join(names[:-1])} and {names[-1]}"


def lanes_are_named(lane_names: list[str]) -> bool:
    """False while the header still shows the placeholder names (Group A, Group B …)."""
    return bool(lane_names) and not all(_DEFAULT_LANE_NAME.match(name or "") for name in lane_names)


def _volume(info: dict[str, Any]) -> str:
    return "net volume" if info.get("metric") == METRIC_NET else "raw volume"


def _saturation_sentence(info: dict[str, Any]) -> str:
    saturated = [
        f"{entry['image']} (row {entry['row']}, "
        f"{'lanes' if any(mark in str(entry['lanes']) for mark in '–,') else 'lane'} {entry['lanes']})"
        for entry in info.get("saturated", [])
    ]
    if not saturated:
        return "No quantified band contained saturated pixels."
    return (
        "Saturated pixels were present in " + "; ".join(saturated) + ". "
        "These bands are underestimated and should be re-imaged at a shorter exposure "
        "or excluded before publication."
    )


def _lanes_word(lanes: Any) -> str:
    return "lanes" if any(mark in str(lanes) for mark in "–,") else "lane"


def _no_ratio_sentence(info: dict[str, Any]) -> str:
    """Lanes for which no ratio was made, or "" when every lane has one."""
    left = [
        f"{entry['image']} (row {entry['row']}, {_lanes_word(entry['lanes'])} {entry['lanes']})"
        for entry in info.get("no_ratio", [])
    ]
    if not left:
        return ""
    return (
        "No ratio was calculated where the band it would be divided by was absent or "
        "measured zero or less after background subtraction: " + "; ".join(left) + "."
    )


def _display_export_sentence(info: dict[str, Any]) -> str:
    """Images that are not the detector's own data, or ""."""
    names = [
        image["name"] for image in info.get("images", [])
        if image.get("pixel_type") == "uint8" or image.get("colour")
    ]
    if not names:
        return ""
    return (
        f"{join_names(names)} {'is an' if len(names) == 1 else 'are'} 8-bit or colour "
        f"image{'' if len(names) == 1 else 's'}, that is, exported for display and not the "
        "detector's raw data; band volumes from such a file depend on how it was exported."
    )


def _spread(info: dict[str, Any]) -> str:
    """How the values of a group are summarised: "mean ± SD", "mean ± SEM" …"""
    kind = info.get("error_bars") or ERROR_SD
    if kind == ERROR_CI95:
        return "mean with its 95% confidence interval"
    return f"mean ± {error_label(kind)}"


def _named_pairs(info: dict[str, Any]) -> list[tuple[str, str | None]]:
    """(target, what it was divided by) per target protein, when every one is named."""
    proteins = list(info.get("proteins") or [])
    if not proteins or not all(entry.get("name") for entry in proteins):
        return []
    if any(entry.get("divided") and not entry.get("divided_by") for entry in proteins):
        return []
    return [
        (entry["name"], entry["divided_by"] if entry.get("divided") else None)
        for entry in proteins
    ]


def _division_sentences(info: dict[str, Any], volume: str) -> list[str]:
    """Which protein was divided by which, protein by protein."""
    pairs = _named_pairs(info)
    divided = [f"that of {target} by that of {other}" for target, other in pairs if other]
    alone = [target for target, other in pairs if not other]
    out: list[str] = []
    if divided:
        if len(divided) == 1:
            target, other = next((t, o) for t, o in pairs if o)
            sentence = (
                f"For each lane, the {volume} of {target} was divided by the {volume} of "
                f"{other} measured in the same lane"
            )
        else:
            sentence = (
                f"For each lane, {volume}s were divided within the same lane: "
                + join_names(divided)
            )
        baseline = info.get("baseline")
        if baseline:
            sentence += f", and the ratios were expressed relative to the mean ratio of {baseline}"
        out.append(sentence + ".")
    if alone:
        out.append(
            f"The {volume} of {join_names(alone)} is reported without normalization "
            "to a loading control."
        )
    return out


def _blank_sentences(info: dict[str, Any]) -> list[str]:
    """How small values were judged against what an empty box measures."""
    blank = info.get("blank") or {}

    def where(key: str) -> list[str]:
        return [
            f"{entry['image']} (row {entry['row']}, {_lanes_word(entry['lanes'])} {entry['lanes']})"
            for entry in blank.get(key, [])
        ]

    no_limit = where("no_limit")
    out: list[str] = []
    if blank.get("with_limit"):
        out.append(
            "Because an empty box seldom measures exactly zero, the blank of each row of "
            "bands was measured: boxes of the size of the row's boxes (up to 1000, at least "
            "50) were placed on bare membrane in the lanes above and below the bands of the "
            "image, clear of every band, and measured in the same way as the bands of the "
            "row. Their 95th percentile was taken as the blank limit. Nothing was subtracted "
            "from the net volumes. A band whose net volume did not exceed the blank limit was "
            "reported as not above the blank (its measured value was kept; nothing was divided "
            "by such a band); a band above the limit but "
            "under four times the limit was reported as detected, to be quantified with "
            "caution."
            + (
                " Boxes whose baseline ended at an edge of the box were compared with blank "
                "boxes of that kind only."
                if info.get("background_method", "profile") == "profile" else ""
            )
        )
        below = where("below")
        if below:
            out.append("Not above the blank: " + "; ".join(below) + ".")
        caution = where("caution")
        if caution:
            out.append("Detected, quantify with caution: " + "; ".join(caution) + ".")
        if no_limit:
            out.append(
                "No blank limit was set where fewer than 50 blank boxes of the kind of "
                "the box fitted on bare membrane: " + "; ".join(no_limit) + "."
            )
    elif no_limit:
        out.append(
            "The net volumes were not compared with a blank (what an empty box measures on "
            "bare membrane), because fewer than 50 blank boxes fitted on bare membrane "
            "beside the bands: " + "; ".join(no_limit) + "."
        )
    return out


def methods_paragraph(info: dict[str, Any]) -> str:
    """The quantification method, as it was actually run."""
    targets = join_names(info.get("targets", [])) or "the target protein"
    loadings = join_names(info.get("loadings", [])) or "the loading control"
    volume = _volume(info)
    net = info.get("metric") == METRIC_NET
    replicates = int(info.get("replicates") or 0)

    box = "A rectangular box of the same size" if info.get("equal_boxes") else "A rectangular box"
    software = info.get("software", "WB Analyzer Pro")
    if info.get("software_url"):
        software = f"{software} ({info['software_url']})"
    parts = [
        f"Band intensities were quantified with {software} on the unmodified image files.",
        f"{box} was placed on each band of a row, and the raw volume of a band "
        "was taken as the sum of the pixel values inside its box.",
    ]
    if net and info.get("background_method", "profile") == "profile":
        parts.append(
            "The background of each band was taken from its lane profile, the mean pixel "
            "value of every row across the width of the box, over the rows of the box and the "
            "rows above and below it, up to 3.5 times the width of the bands of its row (the "
            "median width at half height) from the middle of the box and at least half the "
            "box height beyond it, but only half the box height beyond it where a stronger "
            "band lay within 15 pixels, and never into another box. A straight baseline was drawn under the "
            "band between the valleys on either side of it; where the profile kept falling "
            "instead of forming a valley, the baseline ended where it touched the profile from "
            "below, and where a band leaned on a stronger band without a dip between them it "
            "was cut off at the edge of its box over a level baseline. The net volume was "
            "taken as the signal above this baseline within the rows of the box only, so that "
            "each value is of the band the box frames: a baseline could end outside its box, "
            "but nothing outside the box was counted. A box that was ended between two "
            "bands of a group, or made lower by hand, kept the baseline found for the box as "
            "it was, and the rows of the box were summed over it. Two tops inside one box were measured together."
        )
    elif net:
        parts.append(
            "Local background was estimated for each box as the median pixel value of the "
            "strips directly above and below it. Where the two strips differed by more than "
            "twice their pixel noise, the strip with less signal was used alone, unless "
            "further strips beyond them showed the membrane background itself to slope across "
            "the box, in which case the level midway between the two strips was used. The net "
            "volume was obtained by subtracting this background, multiplied by the box area, "
            "from the raw volume."
        )
    else:
        parts.append("No background was subtracted.")
    if net:
        parts.extend(_blank_sentences(info))
    named = _division_sentences(info, volume)
    if named:
        parts.extend(named)
    elif info.get("has_loading"):
        sentence = (
            f"For each lane, the {volume} of {targets} was divided by the {volume} of "
            f"{loadings} measured in the same lane"
        )
        baseline = info.get("baseline")
        if baseline:
            sentence += f", and the ratios were expressed relative to the mean ratio of {baseline}"
        parts.append(sentence + ".")
    else:
        parts.append(
            f"The {volume} of {targets} is reported without normalization to a loading control."
        )
    for sentence in (_no_ratio_sentence(info),):
        if sentence:
            parts.append(sentence)
    if replicates > 1:
        parts.append(
            f"Values are the {_spread(info)} of {replicates} replicates. "
            "No statistical test was applied by the software."
        )
    elif replicates == 1:
        parts.append("Values are from a single replicate (n = 1); no statistics were calculated.")
    parts.append(
        "Brightness, contrast, rotation and flips were applied to the displayed image only "
        "and did not change the pixel values used for quantification."
    )
    parts.append(_saturation_sentence(info))
    if _display_export_sentence(info):
        parts.append(_display_export_sentence(info))
    return " ".join(parts)


def figure_legend(info: dict[str, Any]) -> str:
    """A legend draft for the blot figure and its chart."""
    targets = join_names(info.get("targets", [])) or "[target protein]"
    loadings = join_names(info.get("loadings", []))
    lane_names = list(info.get("lane_names", []))
    replicates = int(info.get("replicates") or 0)

    first = f"Figure X. Western blot of {targets}"
    if loadings:
        first += f", with {loadings} as the loading control"
    parts = [first + "."]
    if lanes_are_named(lane_names):
        lanes = "; ".join(f"{index}, {name}" for index, name in enumerate(lane_names, start=1))
        parts.append(f"Lanes: {lanes}.")
    else:
        parts.append("Lanes: [name the lanes in the data table header].")
    pairs = _named_pairs(info)
    ratios = [f"{target}/{other}" for target, other in pairs if other]
    if len(pairs) > 1 and ratios:
        chart = (
            f"The charts show the {join_names(ratios)} {_volume(info)} "
            f"ratio{'s' if len(ratios) > 1 else ''}"
        )
    elif info.get("has_loading"):
        chart = f"The chart shows the {targets}/{loadings or 'loading control'} {_volume(info)} ratio"
    else:
        chart = ""
    if chart:
        if info.get("baseline"):
            chart += f" relative to {info['baseline']}"
        if replicates > 1:
            points = "; points are the single replicates" if info.get("data_points") else ""
            chart += f" ({_spread(info)}, n = {replicates} replicates{points})"
        elif replicates == 1:
            chart += " (n = 1)"
        parts.append(chart + ".")
        if (info.get("blank") or {}).get("marked_in_chart"):
            parts.append(
                "A dagger (†) marks a lane that was not above blank: its value cannot be told "
                "from empty membrane (its bar is hatched where none of its replicates was above blank)."
            )
    parts.append(
        "Blots were cropped for presentation; the original uncropped blots, with the "
        f"cropped regions outlined, are shown in Supplementary Fig. S1 ({UNCROPPED_FILE})."
    )
    non_linear = [
        f"{image['name']} (gamma {float(image['gamma']):.2f})"
        for image in info.get("images", [])
        if abs(float(image.get("gamma", 1.0)) - 1.0) > 1e-3
    ]
    if non_linear:
        parts.append(
            "Brightness and contrast were adjusted across each whole image; a non-linear "
            f"(gamma) adjustment was applied to {join_names(non_linear)}."
        )
    else:
        parts.append(
            "Brightness and contrast were adjusted linearly and across each whole image."
        )
    return " ".join(parts)


def display_settings_lines(info: dict[str, Any]) -> list[str]:
    """One line per image: the display settings the figure was made with."""
    lines: list[str] = []
    for image in info.get("images", []):
        text = (
            f"{image['name']}: display range {int(image['low'])}–{int(image['high'])}, "
            f"gamma {float(image['gamma']):.2f}"
        )
        if image.get("inverted"):
            text += ", inverted"
        rotation = float(image.get("rotation") or 0.0)
        if abs(rotation) > 1e-6:
            text += f", rotated {rotation:+.2f}°"
        if image.get("flip_x"):
            text += ", flipped horizontally"
        if image.get("flip_y"):
            text += ", flipped vertically"
        lines.append(text)
    return lines


def before_you_submit(info: dict[str, Any]) -> list[str]:
    """What the package does not contain yet and the journal will ask for."""
    notes = [
        "Add molecular weight markers to the figure and to the uncropped blots.",
        "State the number of independent experiments and the statistical test in the legend.",
    ]
    if int(info.get("replicates") or 0) < 3:
        notes.append(
            "Fewer than three replicates were quantified: add replicates before reporting "
            f"{_spread(info)} or a statistical comparison."
        )
    if info.get("saturated"):
        notes.append("Replace or exclude the bands with saturated pixels listed above.")
    for entry in info.get("cut_bands", []):
        notes.append(
            f"{entry['image']}, row {entry['row']} ({entry['bands']}): the band reaches past "
            "the top and bottom of its box, and what lies outside the box is not counted. Make "
            "the box taller, unless a second band is in the way."
        )
    if _display_export_sentence(info):
        notes.append(
            "Quantify from the imager's own file (for example .scn) or a 16-bit TIFF, "
            "not from an 8-bit or colour export."
        )
    if not lanes_are_named(list(info.get("lane_names", []))):
        notes.append("Name the lanes in the data table header and export again.")
    if not info.get("targets") or (info.get("has_loading") and not info.get("loadings")):
        notes.append(
            "Type the protein names in the Band rows list and export again: the methods "
            "and the legend still say \"target protein\"."
        )
    return notes


def known_limits(info: dict[str, Any]) -> list[str]:
    """The known limits of the measurement that apply to this analysis.

    The numbers come from blots made with known amounts (``benchmark/``).
    """
    notes: list[str] = []
    leaning = [
        f"{entry['image']} (row {entry['row']}, {_lanes_word(entry['lanes'])} {entry['lanes']})"
        for entry in info.get("near_stronger", [])
    ]
    if leaning:
        notes.append(
            "A weak band close to a stronger one is read too low, because it stands on the "
            "tail of its neighbour. On test blots with known amounts, a weak band "
            "between two neighbours read 33%, 25% and 5% low with 10, 12 and 15 pixels between "
            "the bands, and the ratios between its lanes were off by 29%, 12% and 2%. For such "
            "bands report the ratios between lanes only, not amounts. Here a stronger band lies "
            "within 15 pixels of the band, or the band leans on its neighbour without a dip "
            "between them, in " + "; ".join(leaning) + "."
        )
    if info.get("saturated"):
        notes.append(
            "A band with saturated pixels is read too low whatever the background method: on "
            "the test blot with saturated bands the ratios between lanes were off by 38% with "
            "every method. Only a shorter exposure helps."
        )
    return notes


def methods_document(info: dict[str, Any], files: list[tuple[str, str]]) -> str:
    """The whole ``methods.txt``: methods, legend, display settings, checklist, file list."""
    out = [
        f"{info.get('software', 'WB Analyzer Pro')} — export of {info.get('exported', '')}",
        "",
        "METHODS (quantification)",
        methods_paragraph(info),
        "",
        "FIGURE LEGEND (draft)",
        figure_legend(info),
        "",
        "DISPLAY SETTINGS",
    ]
    out.extend(display_settings_lines(info) or ["No image."])
    out += ["", "NOTICES (everything noted at export; the list under Band rows shows only "
                "what is left to decide)"]
    notices = list(info.get("notices", []))
    out.extend(f"{number}. {line}" for number, line in enumerate(notices, start=1))
    if not notices:
        out.append("None.")
    limits = known_limits(info)
    if limits:
        out += ["", "KNOWN LIMITS (that apply to this analysis)"]
        out.extend(f"- {note}" for note in limits)
    out += ["", "BEFORE YOU SUBMIT"]
    out.extend(f"- {note}" for note in before_you_submit(info))
    out += ["", "FILES IN THIS FOLDER"]
    out.extend(f"- {name}: {what}" for name, what in files)
    return "\n".join(out) + "\n"
