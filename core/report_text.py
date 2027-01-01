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
from core.quant_session import METRIC_MEAN, METRIC_NET, METRIC_TEXT

# The whole blots twice: with the regions of the figure outlined and named,
# and with nothing drawn on them.
UNCROPPED_FILE = "uncropped_blots_labeled.pdf"
UNCROPPED_PLAIN_FILE = "uncropped_blots_unlabeled.pdf"
# The imported files themselves (.scn, TIFF), byte for byte.
RAW_FOLDER = "raw_blots"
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
    return METRIC_TEXT.get(info.get("metric"), METRIC_TEXT[METRIC_NET])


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


def _charts(info: dict[str, Any]) -> list[dict[str, Any]]:
    """The numbers of each chart as the workbook holds them (none in an older caller)."""
    return [entry for entry in info.get("chart") or [] if isinstance(entry, dict)]


def _none_divided(info: dict[str, Any]) -> bool:
    """True when the charts are known and not one of them shows a ratio."""
    charts = _charts(info)
    return bool(charts) and all(entry.get("divided") is False for entry in charts)


def _bars_of_undivided(info: dict[str, Any]) -> set[str]:
    """What the bars of the charts are when none shows a ratio: net, raw, mean, relative."""
    if not _none_divided(info):
        return set()
    return {
        str(entry.get("chart_shows") or "relative")
        for entry in _charts(info) if entry.get("summary")
    }


MEAN_VALUE_SENTENCE = (
    "The mean pixel value of a box is its raw volume divided by its area; the background was "
    "not subtracted from it."
)
MEAN_CHART_SENTENCE = (
    "The chart shows the mean pixel value of each box (the raw volume divided by the area "
    "of the box); the background was not subtracted from it."
)


def _of_protein(entry: dict[str, Any], several: bool) -> str:
    return f" ({entry['protein']})" if several and entry.get("protein") else ""


def _valid_counts(info: dict[str, Any]) -> list[int] | None:
    """The n of every group of every chart, or None when no chart was made."""
    counts = [
        int(row.get("n") or 0)
        for entry in _charts(info) for row in entry.get("summary") or []
    ]
    return counts or None


def _smallest_and_largest_n(info: dict[str, Any]) -> tuple[int, int]:
    """Fewest and most valid ratios a group with any has.

    Counted per group from the chart, not from the number of band rows: a
    row whose loading box holds no band gives its group no ratio.  Without
    chart numbers, the number of band rows of the protein with most.
    """
    counts = [count for count in _valid_counts(info) or [] if count > 0]
    if not counts:
        rows = int(info.get("replicates") or 0)
        return rows, rows
    return min(counts), max(counts)


def _control_text(info: dict[str, Any]) -> str:
    """The control group as the text names it ("" when there is none)."""
    named = [
        (entry.get("protein") or "", entry["control_group"])
        for entry in _charts(info) if entry.get("control_group")
    ]
    groups = {group for _protein, group in named}
    if len(groups) > 1:
        # Each protein has its own: the first group with a valid ratio for it.
        return "the control group of each protein (" + "; ".join(
            f"{protein or 'target'}: {group}" for protein, group in named
        ) + ")"
    if groups:
        return groups.pop()
    return str(info.get("baseline") or "")


def _control_notes(info: dict[str, Any]) -> list[str]:
    """Why a control group is not the first or the chosen group, chart by chart."""
    charts = _charts(info)
    several = len(charts) > 1
    out: list[str] = []
    for entry in charts:
        note = entry.get("control_group_note")
        if note:
            line = f"{note[:-1] if note.endswith('.') else note}{_of_protein(entry, several)}."
            if line not in out:
                out.append(line)
    return out


def _empty_groups(info: dict[str, Any]) -> list[str]:
    """Groups without a single valid ratio, chart by chart."""
    charts = _charts(info)
    several = len(charts) > 1
    out: list[str] = []
    for entry in charts:
        names = [
            str(row.get("group")) for row in entry.get("summary") or []
            if not int(row.get("n") or 0)
        ]
        if names:
            out.append(join_names(names) + _of_protein(entry, several))
    return out


def _typed_sentences(info: dict[str, Any]) -> list[str]:
    """Values of the chart that are not the values measured on the images."""
    charts = _charts(info)
    out: list[str] = []
    if any(str(entry.get("values_from", "")).startswith("typed") for entry in charts):
        out.append(
            "The values of the data table were typed by hand: the chart and the workbook "
            "show these values, not the values measured on the images (analysis_record.json "
            "holds both, under chart and data_table)."
        )
    typed = sum(len(entry.get("typed_over") or []) for entry in charts)
    if typed:
        out.append(
            f"{typed} value{'s' if typed > 1 else ''} of the data table "
            f"{'were' if typed > 1 else 'was'} typed over the measured "
            f"value{'s' if typed > 1 else ''} and used for the chart and the workbook "
            "(analysis_record.json lists each with the measured value, under chart, typed_over)."
        )
    return out


def chart_facts(charts: list[dict[str, Any]]) -> list[tuple[str, str]]:
    """Rows for the workbook sheet Method: what the charts of this export were made from."""
    info = {"chart": charts}
    charts = _charts(info)
    several = len(charts) > 1
    out: list[tuple[str, str]] = []
    named = [
        f"{(entry.get('protein') or 'target') + ': ' if several else ''}"
        f"{entry['control_group']} ({entry.get('control_group_is') or ''})"
        for entry in charts if entry.get("control_group")
    ]
    if named:
        out.append(("Control group", "; ".join(named) + ". " + " ".join(_control_notes(info))))
    empty = _empty_groups(info)
    if empty:
        out.append((
            "Groups without a valid ratio",
            "; ".join(empty) + ": no replicate has both a target value and a value above "
            "zero to divide it by. No mean is given (the cell is empty, not 0) and the "
            "chart shows NA in place of a bar",
        ))
    typed = _typed_sentences(info)
    if typed:
        out.append(("Values typed by hand", " ".join(typed)))
    for entry in charts:
        for cell in entry.get("typed_over") or []:
            out.append((
                "Typed over" + _of_protein(entry, several),
                f"Replicate {cell['replicate']}, {cell['group']}, {cell['row']}: measured "
                f"{'nothing' if cell['measured'] is None else cell['measured']}, used "
                f"{'nothing' if cell['used'] is None else cell['used']}",
            ))
    return [(item, value.strip()) for item, value in out]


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
        baseline = _control_text(info)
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
            "from the band intensities. A band whose band intensity did not exceed the blank limit was "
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
            "The band intensities were not compared with a blank (what an empty box measures on "
            "bare membrane), because fewer than 50 blank boxes fitted on bare membrane "
            "beside the bands: " + "; ".join(no_limit) + "."
        )
    return out


def methods_paragraph(info: dict[str, Any]) -> str:
    """The quantification method, as it was actually run."""
    targets = join_names(info.get("targets", [])) or "the target protein"
    loadings = join_names(info.get("loadings", [])) or "the loading control"
    volume = _volume(info)
    # Net volumes are described also when only a chart shows them.
    net = info.get("metric") == METRIC_NET or any(
        entry.get("chart_shows") == METRIC_NET for entry in _charts(info)
    )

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
            "band between the valleys on either side of it, at the level of the membrane beside "
            "each valley (the mean of the smoothed profile over up to five rows from the valley "
            "outwards, within three times the noise of the profile) and not of the valley itself, "
            "which is a low of the noise, except where that level lay further than 1.25 times "
            "the noise of the profile from the valley, where the rows beside the valley were not "
            "level membrane and the valley itself was kept; where the profile kept falling "
            "instead of forming a valley, the baseline ended where it touched the profile from "
            "below, and where a band leaned on a stronger band without a dip between them it "
            "was cut off at the edge of its box over a level baseline, or, where the top of "
            "the stronger band lay three rows or more outside the box, over the lowest line "
            "under the lane profile between the two ends, so that the tail of the stronger "
            "band was not counted. In a band row beside a stronger band, the ends of the "
            "baseline and its height were read on the unsmoothed lane profile, at its lowest "
            "row within one row of the end found on the smoothed profile, as a line drawn by "
            "hand from low to low. The band intensity was "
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
    elif info.get("has_loading") and not _none_divided(info):
        sentence = (
            f"For each lane, the {volume} of {targets} was divided by the {volume} of "
            f"{loadings} measured in the same lane"
        )
        baseline = _control_text(info)
        if baseline:
            sentence += f", and the ratios were expressed relative to the mean ratio of {baseline}"
        parts.append(sentence + ".")
    else:
        parts.append(
            f"The {volume} of {targets} is reported without normalization to a loading control."
        )
    if info.get("metric") == METRIC_MEAN:
        parts.append(MEAN_VALUE_SENTENCE)
    for bars in sorted(_bars_of_undivided(info) - {"relative", info.get("metric")}):
        parts.append(
            MEAN_CHART_SENTENCE if bars == METRIC_MEAN
            else f"The chart shows the {METRIC_TEXT[bars]} of each box."
        )
    parts.extend(_control_notes(info))
    for sentence in (_no_ratio_sentence(info),):
        if sentence:
            parts.append(sentence)
    fewest, most = _smallest_and_largest_n(info)
    if most > 1 and fewest == most:
        parts.append(
            f"Values are the {_spread(info)} of {most} replicates. "
            "No statistical test was applied by the software."
        )
    elif most > 1:
        # The groups do not all have the same number of valid ratios.
        parts.append(
            f"Values are the {_spread(info)} of {fewest} to {most} replicates, depending on "
            "the group (the workbook gives the n of each group, table Chart summary per group"
            + ("; a group with one replicate has no error bar" if fewest == 1 else "")
            + "). No statistical test was applied by the software."
        )
    elif most == 1:
        parts.append("Values are from a single replicate (n = 1); no statistics were calculated.")
    empty = _empty_groups(info)
    if empty:
        parts.append(
            "No valid ratio was obtained for " + "; ".join(empty) + ": no mean is given for "
            "such a group, and the chart shows NA in its place."
        )
    parts.extend(_typed_sentences(info))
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
    fewest, most = _smallest_and_largest_n(info)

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
    bars = _bars_of_undivided(info)
    if _none_divided(info):
        chart = ""
        if bars:
            # Relative bars are calculated from the values of the table.
            shown = next(iter(bars)) if len(bars) == 1 else info.get("metric")
            shown = info.get("metric") if shown == "relative" else shown
            what = (
                f"the mean pixel value of the boxes of {targets} (raw volume divided by "
                "box area; background not subtracted)" if shown == METRIC_MEAN
                else f"the {METRIC_TEXT.get(shown, METRIC_TEXT[METRIC_NET])} of {targets}"
            )
            several = len([entry for entry in _charts(info) if entry.get("summary")]) > 1
            chart = (
                f"The chart{'s show' if several else ' shows'} {what}, not normalized to a "
                "loading control"
            )
    elif len(pairs) > 1 and ratios:
        chart = (
            f"The charts show the {join_names(ratios)} {_volume(info)} "
            f"ratio{'s' if len(ratios) > 1 else ''}"
        )
    elif info.get("has_loading"):
        chart = f"The chart shows the {targets}/{loadings or 'loading control'} {_volume(info)} ratio"
    else:
        chart = ""
    if chart:
        if bars and "relative" not in bars:
            chart += ", as measured (arbitrary units)"
        elif _control_text(info):
            chart += f" relative to {_control_text(info)}"
        if most > 1:
            points = "; points are the single replicates" if info.get("data_points") else ""
            count = f"{most}" if fewest == most else f"{fewest} to {most}"
            per_group = "" if fewest == most else " per group"
            chart += f" ({_spread(info)}, n = {count} replicates{per_group}{points})"
        elif most == 1:
            chart += " (n = 1)"
        parts.append(chart + ".")
        if _empty_groups(info):
            parts.append(
                "NA marks a group for which no valid ratio was obtained ("
                + "; ".join(_empty_groups(info)) + ")."
            )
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
        for image in _shown_images(info)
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


def _shown_images(info: dict[str, Any]) -> list[dict[str, Any]]:
    """The open images, and the blots of the figure and the densitometries whose windows are closed."""
    return [
        *info.get("images", []), *info.get("figure_images", []),
        *info.get("densitometry_images", []),
    ]


def display_settings_lines(info: dict[str, Any]) -> list[str]:
    """One line per image: the display settings the figure was made with."""
    lines: list[str] = []
    for image in _shown_images(info):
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


def uncropped_page_lines(info: dict[str, Any]) -> list[str]:
    """Per page of the uncropped blots: its file, its proteins and its display settings.

    The pages themselves do not say it: a reader of the paper has no use for
    a file name, and the settings belong in the methods.
    """
    pages = info.get("uncropped_pages") or []
    if not pages:
        return []
    lines = [
        f"Pages of {UNCROPPED_FILE} and {UNCROPPED_PLAIN_FILE} (the same order in both). "
        "Each page is the whole image; only the settings given here were applied."
    ]
    for number, page in enumerate(pages, start=1):
        settings = display_settings_lines({"images": [page["image"]]})[0]
        proteins = ", ".join(page.get("labels") or [])
        lines.append(f"Page {number}{f' ({proteins})' if proteins else ''}: {settings}")
    return lines


def before_you_submit(info: dict[str, Any]) -> list[str]:
    """What the package does not contain yet and the journal will ask for."""
    notes = [
        "Add molecular weight markers to the figure and to the uncropped blots.",
        "State the number of independent experiments and the statistical test in the legend. "
        "The n given above counts the band rows that gave a valid ratio; the software cannot "
        "tell whether they are independent experiments, separate membranes or several "
        "exposures of one membrane, so check that each row counted is a replicate of the "
        "kind you report.",
    ]
    if _smallest_and_largest_n(info)[0] < 3:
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
    out.extend(uncropped_page_lines(info) or display_settings_lines(info) or ["No image."])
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
