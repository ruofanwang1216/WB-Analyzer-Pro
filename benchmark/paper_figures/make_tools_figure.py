"""Draft figure: the app beside other tools on the images of known amount.

    python benchmark/paper_figures/make_tools_figure.py VALUES [VALUES ...] --out FOLDER \
        [--app WAY] [--app-commit COMMIT] [--only all|main] [--truth BANDS.csv]

VALUES are files, or folders of ``*.csv``, in the format ``benchmark/score_known_bands.py``
reads (``image,name,lane,value[,way]``): one line per band a tool gave a value for, on the
32 images that are also measured by hand (``benchmark/sets/hand_subset_bands.csv``, 424
bands of known amount).  The scores are those of ``score_known_bands.py``.

One row per tool and setting (``TOOLS`` below), three panels:

a  made-up blots: target / loading against lane 1, the error in percent (median, quartiles
   and mean), and how many of the 152 bands have no value;
b  set E (bands of known amount added on real blots): the absolute error of the amount at
   each band strength, median over the bands that have a value;
c  a weak band 10, 12 or 15 pixels from a strong one: the absolute error of its amount.

In b and c a cell also says how many of its bands have a value where not all do: a tool
that finds the bands itself is scored only on the bands it found, which are the easier ones.

Written to FOLDER: ``other_tools_known_amount.png`` and ``.md`` (the numbers drawn); with
``--only main`` the seven rows of the main text, as ``other_tools_known_amount_main``.
Nothing is written into the repository unless FOLDER lies in it: the other tools' values
are pre-run numbers, some of them not cleared for print, so the collected values and the
figure are kept outside the public repository until the formal run.

``--app`` names the way that holds the app's values (``app`` in the tables of
``three_ways.py``; another name for a column measured later) and ``--app-commit`` the
commit of the app that measured it, for the row label and the stamp.
"""
from __future__ import annotations

import argparse
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.colors  # noqa: E402
import matplotlib.pyplot as plt  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from matplotlib.patches import Patch, Rectangle  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "benchmark"))

from make_figures import META_GREY, WAYS, WIDTH, git, letter, style  # noqa: E402  (the colours of Fig. 4)
from score_known_bands import KEY, markdown, ratio_errors, read_values  # noqa: E402

TRUTH = ROOT / "benchmark" / "sets" / "hand_subset_bands.csv"
NAME = "other_tools_known_amount"
OTHER = "#4D4D4D"  # tools that have no colour in Fig. 4


@dataclass(frozen=True)
class Tool:
    way: str        # the name in the values
    tool: str       # program and version: first line of the row label
    setting: str    # second line
    group: str      # "main": compared in the main text; "supp": Supplementary only
    program: str    # rows of one program stand together
    own_unit: bool = False  # values in the tool's own unit: amounts are scaled by the loading bands of the image
    not_run: tuple[str, ...] = ()  # sets the tool was not run on


# The versions are those of the pre-run of Dec 24 to 26 2026; change them with the formal run.
TOOLS = [
    Tool("app", "WB Analyzer Pro", "commit {commit}", "main", "app"),
    Tool("gel_dips", "ImageJ 1.54p", "Gels, dip-to-dip baseline", "main", "imagej"),
    Tool("box_minus_bg", "ImageJ 1.54p", "box minus background", "main", "imagej"),
    Tool("rb50", "ImageJ 1.54p", "rolling ball 50, 16-bit", "main", "imagej"),
    Tool("imagelab_low", "Image Lab 6.0.1", "detection sensitivity low", "main", "imagelab"),
    Tool("imagelab_high", "Image Lab 6.0.1", "detection sensitivity high", "main", "imagelab"),
    Tool("bandquant_known_boxes", "BandQuant 1.1.0", "source code, known boxes", "main", "bandquant"),
    Tool("iocbio_default", "IOCBIO Gel 1.1.1", "zero line as first drawn", "supp", "iocbio"),
    Tool("iocbio_dips", "IOCBIO Gel 1.1.1", "zero line at the dips", "supp", "iocbio"),
    Tool("gelgenie_dtype_local", "GelGenie", "model, local background", "supp", "gelgenie"),
    Tool("gelanalyzer_auto", "GelAnalyzer 26.1.1", "automatic, defaults \u2020", "supp", "gelanalyzer",
         own_unit=True, not_run=("set E",)),
]
CASES = (("alone", "No band below"), ("between", "Band below too"))

# Sizes in inches.
ROW_H, PROGRAM_GAP, GROUP_GAP = 0.30, 0.05, 0.36
LABELS_W, A_W, NOVALUE_W, GAP, CELL_W = 1.38, 1.24, 0.40, 0.14, 0.25
CASE_GAP = 0.3  # between the two cases of panel c, in cells
TOP, BOTTOM = 0.62, 2.14
ERROR_RANGE = (1.0, 300.0)  # colour scale of panels b and c, percent


# The stamp and the note under the figure; main() may change them (--stamp, --note-run).
STAMP = "DRAFT 草图 — pre-run 数字（app commit {commit}；其他工具的版本见每行），tag 之后要重跑"
NOTE_RUN = "all pre-run"


# ── Scores ───────────────────────────────────────────────────────────────────

def wide_table(truth: pd.DataFrame, values: pd.DataFrame, tools: list[Tool]) -> pd.DataFrame:
    """The truth with one column of values per way; amounts in a tool's own unit are
    scaled, image by image, by the median of true / value over its loading bands."""
    wide = truth.copy()
    for tool in tools:
        one = values[values["way"] == tool.way].rename(columns={"value": tool.way})
        if one.empty:
            raise SystemExit(f"no values for the way {tool.way}")
        unknown = one.merge(truth[KEY], on=KEY, how="left", indicator=True)
        if (unknown["_merge"] == "left_only").any():
            raise SystemExit(f"{tool.way}: lines that are no band of the truth")
        wide = wide.merge(one[[*KEY, tool.way]], on=KEY, how="left")
        if tool.own_unit:
            scaled = wide[tool.way].copy()
            for _image, blot in wide.groupby("image"):
                loading = blot[(blot["name"] == "Loading") & blot[tool.way].notna()]
                factor = (loading["true"] / loading[tool.way]).median() if len(loading) else np.nan
                scaled.loc[blot.index] = blot[tool.way] * factor
            wide[tool.way + " scaled"] = scaled
    return wide


def scores(wide: pd.DataFrame, tools: list[Tool]) -> dict[str, dict]:
    made_up = wide[wide["set"] == "made-up blots"]
    added = wide[wide["set"] == "set E"]
    under = wide[wide["set"].isin(["under_open", "under_between"])]
    weak = under[under["name"] == "Target"].copy()
    weak["case"] = np.where(weak["set"] == "under_between", "between", "alone")
    result = {}
    for tool in tools:
        amount = tool.way + (" scaled" if tool.own_unit else "")
        _band, norm, missing = ratio_errors(made_up, tool.way)  # ratios: the unit does not matter
        one = {"norm": np.array(norm, dtype=float), "missing": missing, "of": len(made_up)}

        def by(part: pd.DataFrame, keys: list[str]) -> pd.DataFrame:
            error = ((part[amount] / part["true"] - 1) * 100).abs()
            table = part.assign(error=error).groupby(keys, sort=True)["error"].agg(
                median="median", found="count", of="size").reset_index()
            return table

        one["set E"] = by(added, ["step"])
        one["weak"] = by(weak, ["case", "distance"])
        result[tool.way] = one
    return result


def two_figures(value: float) -> str:
    """At most two significant figures, as printed in a cell."""
    if not np.isfinite(value):
        return ""
    if value < 9.95:
        return f"{value:.1f}"
    if value < 99.5:
        return f"{value:.0f}"
    rounded = float(f"{value:.2g}")
    return f"{rounded / 1000:g}k" if rounded >= 1000 else f"{rounded:.0f}"


def numbers_table(result: dict[str, dict], tools: list[Tool], noise: dict[int, float], commit: str) -> str:
    """The numbers the figure draws, as markdown."""
    text = []
    lines = []
    label = {tool.way: f"{tool.tool}, {tool.setting.format(commit=commit).replace("commit v", "version ")}" for tool in tools}
    for tool in tools:
        one = result[tool.way]
        norm = one["norm"]
        lines.append({
            "Tool": label[tool.way], "way": tool.way, "lanes scored": len(norm),
            "norm err median %": round(float(np.median(norm)), 1), "first quartile": round(float(np.percentile(norm, 25)), 2),
            "third quartile": round(float(np.percentile(norm, 75)), 1), "norm err mean %": round(float(np.mean(norm)), 1),
            f"bands with no value, of {one['of']}": one["missing"],
        })
    text.append("## a. Made-up blots: target / loading against lane 1\n\n" + markdown(pd.DataFrame(lines)) + "\n")
    for title, key in (
        ("## b. Set E: absolute error of the amount %, median (bands with a value / bands)", "set E"),
        ("## c. Weak band near a strong one: absolute error of the amount %, median (bands with a value / bands)", "weak"),
    ):
        lines = []
        for tool in tools:
            table = result[tool.way][key]
            line = {"Tool": label[tool.way]}
            for row in table.itertuples(index=False):
                head = (f"{noise[int(row.step)]:g} x noise" if key == "set E" else f"{row.case} {int(row.distance)} px")
                if key in tool.not_run:
                    line[head] = "not run"
                elif row.found == 0:
                    line[head] = f"no value (0/{row.of})"
                else:
                    line[head] = f"{row.median:.1f} ({row.found}/{row.of})"
            lines.append(line)
        text.append(title + "\n\n" + markdown(pd.DataFrame(lines)) + "\n")
    return "\n".join(text)


# ── Drawing ──────────────────────────────────────────────────────────────────

def row_centres(tools: list[Tool]) -> tuple[list[float], float, float | None]:
    """Centre of every row in inches from the top, the height of all rows, and where
    the line between the main-text tools and the Supplementary ones runs."""
    centres, offset, divider = [], 0.0, None
    for index, tool in enumerate(tools):
        if index and tool.group != tools[index - 1].group:
            divider = offset + GROUP_GAP / 2
            offset += GROUP_GAP
        elif index and tool.program != tools[index - 1].program:
            offset += PROGRAM_GAP
        centres.append(offset + ROW_H / 2)
        offset += ROW_H
    return centres, offset, divider


def colour_of(tool: Tool) -> tuple[str, str]:
    if tool.way in WAYS:
        return WAYS[tool.way][1], WAYS[tool.way][2]
    return OTHER, "o"


NO_VALUE = {"facecolor": "white", "edgecolor": "#8A8A8A", "linewidth": 0.5, "hatch": "////"}


def heat_panel(ax, tools, centres, tables, columns, lefts, key, cmap, norm) -> None:
    """One cell per tool and column: the median absolute error, printed and coloured;
    under it in brackets the number of bands with a value, where some have none.
    A hatched cell: no band of the cell has a value."""
    ax.set_xlim(0, lefts[-1] + 1)
    for tool, centre in zip(tools, centres):
        table = tables[tool.way][key]
        top = centre - ROW_H / 2
        if key in tool.not_run:
            ax.add_patch(Rectangle((0, top), lefts[-1] + 1, ROW_H, zorder=1, **NO_VALUE))
            ax.text((lefts[-1] + 1) / 2, centre, "not run", ha="center", va="center", fontsize=7, color="#000000",
                    bbox={"facecolor": "white", "edgecolor": "none", "pad": 1.5}, zorder=3)
            continue
        for left, row in zip(lefts, table.itertuples(index=False)):
            if row.found == 0:
                ax.add_patch(Rectangle((left + 0.03, top + 0.004), 0.94, ROW_H - 0.008, zorder=1, **NO_VALUE))
                continue
            face = cmap(norm(row.median))
            ax.add_patch(Rectangle((left, top), 1, ROW_H, facecolor=face, edgecolor="white", linewidth=0.8, zorder=2))
            red, green, blue = face[:3]
            ink = "#000000" if 0.2126 * red + 0.7152 * green + 0.0722 * blue > 0.42 else "#FFFFFF"
            partial = row.found < row.of
            ax.text(left + 0.5, centre - (0.058 if partial else 0), two_figures(row.median), ha="center", va="center",
                    fontsize=7, color=ink, zorder=3)
            if partial:
                ax.text(left + 0.5, centre + 0.072, f"({row.found})", ha="center", va="center", fontsize=7,
                        color=ink, fontstyle="italic", zorder=3)
    ax.set_xticks([left + 0.5 for left in lefts], columns)
    ax.tick_params(axis="x", length=0, pad=3)
    ax.set_yticks([])
    for side in ("left", "right", "top", "bottom"):
        ax.spines[side].set_visible(False)


def figure(result: dict[str, dict], tools: list[Tool], noise: dict[int, float], commit: str, sources: str,
           path: Path) -> Path:
    style()
    centres, rows_h, divider = row_centres(tools)
    steps = sorted(noise)
    distances = sorted({int(d) for d in result[tools[0].way]["weak"]["distance"]})
    b_lefts = [float(index) for index in range(len(steps))]
    c_lefts = [case * (len(distances) + CASE_GAP) + index for case in range(len(CASES)) for index in range(len(distances))]
    b_w, c_w = (b_lefts[-1] + 1) * CELL_W, (c_lefts[-1] + 1) * CELL_W
    height = TOP + rows_h + BOTTOM
    fig = plt.figure(figsize=(WIDTH, height))

    def axes(left: float, width: float):
        ax = fig.add_axes([left / WIDTH, BOTTOM / height, width / WIDTH, rows_h / height])
        ax.set_ylim(rows_h, 0)
        return ax

    a_left = LABELS_W
    n_left = a_left + A_W
    b_left = n_left + NOVALUE_W + GAP
    c_left = b_left + b_w + GAP + 0.03
    ax_a, ax_n, ax_b, ax_c = axes(a_left, A_W), axes(n_left, NOVALUE_W), axes(b_left, b_w), axes(c_left, c_w)

    # a. Made-up blots: target / loading against lane 1.
    ax_a.set_xscale("log")
    for tool, centre in zip(tools, centres):
        colour, mark = colour_of(tool)
        norm_errors = result[tool.way]["norm"]
        first, middle, third = np.percentile(norm_errors, [25, 50, 75])
        focal = tool.way == "app"
        ax_a.axhline(centre, color="#E4E4E4", linewidth=0.6, zorder=0)
        ax_a.plot([first, third], [centre, centre], color=colour, linewidth=1.6 if focal else 1.2, solid_capstyle="butt",
                  zorder=2)
        ax_a.plot(middle, centre, mark, color=colour, markersize=6.5 if focal else 5.5, zorder=4)
        ax_a.plot(np.mean(norm_errors), centre, mark, markerfacecolor="white", markeredgecolor=colour,
                  markeredgewidth=1.1, markersize=5.5, zorder=3)
        ax_a.annotate(tool.tool, xy=(0, centre), xycoords=("axes fraction", "data"), xytext=(-7, 4.6),
                      textcoords="offset points", ha="right", va="center", fontsize=8,
                      fontweight="bold" if focal else "regular", annotation_clip=False)
        ax_a.annotate(tool.setting.format(commit=commit).replace("commit v", "version "), xy=(0, centre), xycoords=("axes fraction", "data"),
                      xytext=(-7, -5.0), textcoords="offset points", ha="right", va="center", fontsize=7,
                      color=META_GREY, annotation_clip=False)
        count = result[tool.way]["missing"]
        ax_n.text(0.5, centre, str(count), ha="center", va="center", fontsize=7,
                  color="#000000" if count else META_GREY)
    ax_a.set_xlim(0.06, 45)
    ax_a.set_xticks([0.1, 0.3, 1, 3, 10, 30], ["0.1", "0.3", "1", "3", "10", "30"])
    ax_a.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    ax_a.set_yticks([])
    ax_a.spines["left"].set_visible(False)
    ax_a.set_xlabel("Error of target / loading\nagainst lane 1 (%)")
    ax_a.set_title("Made-up blots", pad=22)
    ax_n.set_xlim(0, 1)
    ax_n.axis("off")
    of = result[tools[0].way]["of"]
    ax_n.annotate(f"No value\n(of {of})", xy=(0.5, 1), xycoords="axes fraction", xytext=(0, 4), textcoords="offset points",
                  ha="center", va="bottom", fontsize=7, linespacing=1.1)
    handles = [
        plt.Line2D([], [], color=OTHER, marker="o", markersize=5.5, linestyle="-", linewidth=1.2,
                   label="median, bar: quartiles"),
        plt.Line2D([], [], color=OTHER, marker="o", markersize=5.5, markerfacecolor="white", markeredgewidth=1.1,
                   linestyle="none", label="mean"),
    ]
    ax_a.legend(handles=handles, loc="upper left", bbox_to_anchor=(-0.02, -0.74 / rows_h), ncol=1, fontsize=8,
                handlelength=1.6, borderaxespad=0, labelspacing=0.3)

    # b and c. Absolute error of the amount, one colour scale.
    cmap = matplotlib.colormaps["magma_r"].copy()
    cmap = matplotlib.colors.LinearSegmentedColormap.from_list("errors", cmap(np.linspace(0.02, 0.88, 256)))
    norm = matplotlib.colors.LogNorm(*ERROR_RANGE, clip=True)
    heat_panel(ax_b, tools, centres, result, [f"{noise[step]:g}" for step in steps], b_lefts, "set E", cmap, norm)
    ax_b.set_xlabel("Peak height of the band / noise")
    ax_b.set_title("Bands added on real blots", pad=22)
    heat_panel(ax_c, tools, centres, result, [str(d) for _case in CASES for d in distances], c_lefts, "weak", cmap, norm)
    ax_c.set_xlabel("Distance (px)")
    ax_c.set_title("Weak band near a strong one", pad=22)
    for index, (_case, text) in enumerate(CASES):
        first = c_lefts[index * len(distances)]
        ax_c.annotate(text, xy=(first + len(distances) / 2, 0), xycoords="data", xytext=(0, 5),
                      textcoords="offset points", ha="center", va="bottom", fontsize=7, annotation_clip=False)
        ax_c.plot([first + 0.1, first + len(distances) - 0.1], [-0.035, -0.035], color="#000000", linewidth=0.6,
                  clip_on=False)
    bar_w = c_left + c_w - b_left - 0.25
    bar = fig.add_axes([b_left / WIDTH, (BOTTOM - 0.72) / height, bar_w / WIDTH, 0.09 / height])
    colours = fig.colorbar(matplotlib.cm.ScalarMappable(norm=norm, cmap=cmap), cax=bar, orientation="horizontal")
    colours.set_ticks([1, 3, 10, 30, 100, 300], labels=["\u2264 1", "3", "10", "30", "100", "\u2265 300"])
    colours.ax.xaxis.set_minor_locator(matplotlib.ticker.NullLocator())
    colours.outline.set_visible(False)
    colours.set_label("Absolute error of the band's amount (%), median", fontsize=8, labelpad=2)
    of_b, of_c = (int(result[tools[0].way][key]["of"].iloc[0]) for key in ("set E", "weak"))
    keys = [
        plt.Line2D([], [], linestyle="none", marker="$(n)$", markersize=11, color="#000000", markeredgewidth=0.1,
                   label=f"bands with a value, where not all {of_b} (b) or {of_c} (c) have one"),
        Patch(label="no band of the cell has a value", **NO_VALUE),
    ]
    fig.legend(handles=keys, loc="upper left", fontsize=8, bbox_to_anchor=(b_left / WIDTH, (BOTTOM - 1.13) / height),
               handlelength=1.6, borderaxespad=0, labelspacing=0.35)

    # The line between the tools of the main text and those of the Supplementary.
    if divider is not None:
        line_y = (BOTTOM + rows_h - divider + 0.10) / height
        fig.add_artist(plt.Line2D([0.02 / WIDTH, (c_left + c_w) / WIDTH], [line_y, line_y], color="#000000",
                                  linewidth=0.6, linestyle=(0, (4, 3))))
        fig.text(0.02 / WIDTH, (BOTTOM + rows_h + 0.05) / height, "Tools of the main text", fontsize=7, color="#000000",
                 ha="left", va="bottom", fontstyle="italic")
        fig.text(0.02 / WIDTH, line_y - 0.04 / height, "Supplementary only", fontsize=7, color="#000000", ha="left",
                 va="top", fontstyle="italic")

    letter(ax_a, "a", dx=-LABELS_W + 0.02, dy=0.36)
    letter(ax_b, "b", dx=-0.12, dy=0.36)
    letter(ax_c, "c", dx=-0.12, dy=0.36)

    fig.text(0.0, 0.58 / height, STAMP.format(commit=commit),
             ha="left", va="top", fontsize=9, color="#000000", fontweight="bold")
    note = (f"32 images of known amount (424 bands), {NOTE_RUN}. Values: {sources}. Script at {script_commit()}. "
            "\u2020 GelAnalyzer reports in its own 8-bit unit: its amounts in c are scaled by the loading bands of the image.")
    fig.text(0.0, 0.36 / height, textwrap.fill(note, 138), ha="left", va="top", fontsize=7, color=META_GREY,
             linespacing=1.25)
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path)
    plt.close(fig)
    return path


def script_commit() -> str:
    head = git("rev-parse", "--short", "HEAD")
    dirty = git("status", "--porcelain", "--", str(Path(__file__).resolve().relative_to(ROOT)),
                "benchmark/paper_figures/make_figures.py", "benchmark/score_known_bands.py",
                "benchmark/sets/hand_subset_bands.csv")
    return head + ("+uncommitted" if dirty and dirty != "unknown" else "")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("values", type=Path, nargs="+", help="files or folders of image,name,lane,value[,way]")
    parser.add_argument("--out", type=Path, required=True, help="folder for the figure and its numbers")
    parser.add_argument("--truth", type=Path, default=TRUTH)
    parser.add_argument("--app", default="app", help="the way that holds the app's values")
    parser.add_argument("--app-commit", default="unknown", help="commit of the app that measured them")
    parser.add_argument("--stamp", default=None, help="stamp above the figure; {commit} = --app-commit")
    parser.add_argument("--note-run", default=None, help="words on the run in the note under the figure")
    parser.add_argument("--only", choices=("all", "main"), default="all", help="main: the tools of the main text only")
    arguments = parser.parse_args()
    global STAMP, NOTE_RUN
    STAMP = arguments.stamp or STAMP
    NOTE_RUN = arguments.note_run or NOTE_RUN

    files: list[Path] = []
    for path in arguments.values:
        files.extend(sorted(path.glob("*.csv")) if path.is_dir() else [path])
    values = read_values(files)
    values = values[values["way"] != "app"] if arguments.app != "app" else values
    values = values.assign(way=values["way"].replace({arguments.app: "app"}))
    tools = [tool for tool in TOOLS if arguments.only == "all" or tool.group == "main"]
    truth = pd.read_csv(arguments.truth)
    truth["image"] = truth["image"].astype(str).str.replace(r"\.tif$", "", regex=True)
    wide = wide_table(truth, values, tools)
    result = scores(wide, tools)
    added = truth[truth["set"] == "set E"]
    noise = {int(step): float(part["peak / noise"].median()) for step, part in added.groupby("step")}
    sources = ", ".join(path.name for path in files)
    name = NAME if arguments.only == "all" else NAME + "_main"
    table = numbers_table(result, tools, noise, arguments.app_commit)
    path = figure(result, tools, noise, arguments.app_commit, sources, arguments.out / f"{name}.png")
    head = (f"# Other tools on the images of known amount: the numbers of the draft figure\n\n"
            f"{NOTE_RUN}. App at commit {arguments.app_commit}; values: {sources}.\n\n")
    (arguments.out / f"{name}.md").write_text(head + table + "\n", encoding="utf-8")
    print(table)
    print(path)


if __name__ == "__main__":
    main()
