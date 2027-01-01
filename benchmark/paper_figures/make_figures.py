"""Draft Results figures for the Scientific Reports paper (Fig. 2, 4 and 5).

    python benchmark/paper_figures/make_figures.py [--out FOLDER] [--numbers-commit HASH]

Run from the repository root with the Python that runs the app (numpy, pandas,
matplotlib).  Nothing here measures a blot: every number is read from the
per-box tables of ``benchmark/three_ways.py`` in
``benchmark/results/imagej_three_ways`` (``syn.csv``, ``under.csv``,
``real.csv``, ``added.csv``), and for Fig. 4f to i from ``width.csv`` of
``benchmark/width_series.py`` in ``benchmark/results/band_width``.  Only Fig. 4a
computes something itself: the lane profiles of four made-up lanes, measured
with ``core.measure.lane_curve`` of the checked-out code.

These are DRAFTS.  Every figure carries a stamp with the commit its numbers
come from.  After the v1.1.0 tag:

1. re-run the benchmark on the tag (``benchmark/three_ways.py`` and
   ``benchmark/width_series.py``, see their READMEs);
2. update the app commit in the README of each results folder (for the first,
   ``--numbers-commit`` does the same);
3. run this script again.

Panels whose data do not exist yet are drawn as red dashed boxes that say
what is missing; no number is made up for them.  ``README.md`` beside this
script lists them.
"""
from __future__ import annotations

import argparse
import logging
import re
import subprocess
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import matplotlib.ticker  # noqa: E402
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

from three_ways import ratio_errors, with_known_amount  # noqa: E402  (the same scores as tables.md)

# The newest pre-run tables; after the v1.1.0 tag, the folder of the run on the tag.
DATA = ROOT / "benchmark" / "results" / "imagej_three_ways_v1.1.0"
WIDTH_DATA = ROOT / "benchmark" / "results" / "band_width"  # width.csv of benchmark/width_series.py

# One colour per way, the same in every panel; the app is the focal series.
WAYS = {
    "app": ("WB Analyzer Pro", "#0B4F9C", "o"),
    "gel_dips": ("ImageJ Gels, dip-to-dip baseline", "#E69F00", "s"),
    "box_minus_bg": ("Box minus background box", "#009E73", "^"),
    "rb50": ("Rolling ball 50, 16-bit", "#882255", "D"),
    "rb50_8bit": ("Rolling ball 50, 8-bit", "#CC79A7", "v"),
    "rawintden": ("No background", "#7A7A7A", "x"),
}
SHORT = {"app": "App", "gel_dips": "Gels\ndip-to-dip", "box_minus_bg": "Box\u2212bg\nbox",
         "rb50": "RB50\n16-bit", "rb50_8bit": "RB50\n8-bit", "rawintden": "None"}
MISSING_RED = "#C00000"
META_GREY = "#6B6B6B"
WIDTH = 7.2  # full page width of Scientific Reports, inches


# ── Style and stamp ──────────────────────────────────────────────────────────

def style() -> None:
    logging.getLogger("matplotlib.font_manager").setLevel(logging.ERROR)  # fonts missing on this machine
    plt.rcParams.update({
        # Latin text in the first font; the Chinese of the stamp falls back to
        # whichever CJK font the machine has (matplotlib >= 3.6).
        "font.family": ["DejaVu Sans", "Arial", "PingFang SC", "Heiti SC", "Noto Sans CJK SC",
                            "Source Han Sans SC", "WenQuanYi Zen Hei", "Microsoft YaHei", "Arial Unicode MS"],
        "font.size": 9, "axes.labelsize": 9, "axes.titlesize": 9, "legend.fontsize": 8,
        "xtick.labelsize": 7, "ytick.labelsize": 7,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.titlelocation": "left", "axes.titleweight": "regular",
        "xtick.direction": "out", "ytick.direction": "out",
        "legend.frameon": False, "savefig.dpi": 400, "savefig.bbox": "tight",
        "pdf.fonttype": 42, "ps.fonttype": 42, "axes.unicode_minus": False,
    })


def git(*args: str) -> str:
    try:
        return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


def script_commit() -> str:
    head = git("rev-parse", "--short", "HEAD")
    # Only the code that draws or measures counts: the PNGs this run writes are tracked files too.
    dirty = git("status", "--porcelain", "--untracked-files=no", "--", str(Path(__file__).resolve().relative_to(ROOT)),
                "benchmark/three_ways.py", "benchmark/make_synthetic.py", "benchmark/width_series.py",
                "benchmark/make_width_series.py", "core")
    return head + ("+uncommitted" if dirty and dirty != "unknown" else "")


def numbers_commit(given: str | None, folder: Path | None = None) -> str:
    """The app commit that measured the tables: given, or read from the results README."""
    if given:
        return given
    readme = (folder or DATA) / "README.md"
    if not readme.exists():
        return "unknown"
    text = readme.read_text(encoding="utf-8")
    tag = re.search(r"tag\s+`(v\d+\.\d+\.\d+)`", text)
    if tag:
        return tag.group(1)
    found = re.search(r"at\s+`([0-9a-f]{7,40})`", text)
    return found.group(1) if found else "unknown"


NOTE = ""  # what the build that measured the tables holds, set with --note


def tables_source(folder: Path | None = None) -> str:
    """Where the tables lie and the commit that last changed them, for the stamp."""
    folder = folder or DATA
    try:
        inside = folder.resolve().relative_to(ROOT)
    except ValueError:
        return f"{folder.name} (a folder outside the repository)"
    changed = git("status", "--porcelain", "--", str(inside))
    if changed and changed != "unknown":
        return f"{inside.as_posix()} (tables not committed yet)"
    return f"{inside.as_posix()} (tables last changed in {git('log', '-1', '--format=%h', '--', str(inside))})"


def stamp(fig, numbers: str, extra: str = "", headline: str | None = None) -> None:
    height = fig.get_figheight()
    which = headline or numbers
    if re.fullmatch(r"v\d+\.\d+\.\d+", which):
        words = f"DRAFT 草图 — 已画的 panel 是 {which} 的正式数字；红框 panel 仍缺数据，legend 待写"
    else:
        words = f"DRAFT 草图 — 数字来自 commit {which}，tag 之后要重跑"
    fig.text(0.0, -0.1 / height, words,
             ha="left", va="top", fontsize=9, color="#000000", fontweight="bold")
    note = (f"Numbers: {tables_source()}, measured by the app at {numbers}" + (f" ({NOTE})" if NOTE else "")
            + f". Script at {script_commit()}." + (f" {extra}" if extra else ""))
    fig.text(0.0, -0.36 / height, note, ha="left", va="top", fontsize=7, color=META_GREY, wrap=True)


def letter(ax, text: str, dx: float = -0.62, dy: float = 0.2) -> None:
    """Bold panel letter outside the top-left corner, ``dx``/``dy`` inches from it."""
    shift = matplotlib.transforms.ScaledTranslation(dx, dy, ax.figure.dpi_scale_trans)
    ax.text(0, 1, text, transform=ax.transAxes + shift, fontsize=10, fontweight="bold", va="bottom", ha="left")


def missing(ax, title: str, lines: str) -> None:
    """A red dashed box naming the data that are missing; nothing is plotted."""
    ax.set_xticks([])
    ax.set_yticks([])
    for side in ("left", "right", "top", "bottom"):
        ax.spines[side].set_visible(True)
        ax.spines[side].set_color(MISSING_RED)
        ax.spines[side].set_linestyle((0, (4, 3)))
        ax.spines[side].set_linewidth(1.0)
    ax.set_title(title)
    ax.text(0.5, 0.5, lines, transform=ax.transAxes, ha="center", va="center", fontsize=7,
            color=MISSING_RED, linespacing=1.35)


def legend_below(fig, ways: list[str], y: float = 0.0, ncol: int = 3) -> None:
    handles = [plt.Line2D([], [], color=WAYS[w][1], marker=WAYS[w][2], linestyle="-", markersize=5,
                          label=WAYS[w][0]) for w in ways]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, y), ncol=ncol, handlelength=1.6,
               columnspacing=1.2, fontsize=8)


# ── Data ─────────────────────────────────────────────────────────────────────

def load() -> dict[str, pd.DataFrame]:
    tables = {name: pd.read_csv(DATA / f"{name}.csv") for name in ("syn", "under", "real", "added")}
    # Bands of true amount 0 (scan 03: no measurable pixel noise, nothing added) are no bands.
    tables["added"] = with_known_amount(tables["added"])
    return tables


def lane_ratios(group: pd.DataFrame, way: str) -> pd.Series:
    first = group.loc[group["lane"] == 1, way]
    if first.empty or not first.iloc[0] > 0:
        return pd.Series(dtype=float)
    return (group.set_index("lane")[way] / first.iloc[0]).sort_index()


def differences_from_app(real: pd.DataFrame, way: str) -> list[float]:
    """|lane/lane 1 of a way ÷ lane/lane 1 of the app − 1| in %, as in tables.md."""
    out: list[float] = []
    for (_image, _row), group in real[np.isfinite(real["app"])].groupby(["image", "row"]):
        app, other = lane_ratios(group, "app"), lane_ratios(group, way)
        if app.empty or other.empty:
            continue
        for lane in app.index[app.index > 1]:
            if app[lane] > 0 and np.isfinite(other.get(lane, np.nan)):
                out.append(abs(other[lane] / app[lane] - 1) * 100)
    return out


def example_row(real: pd.DataFrame, chosen: str | None) -> tuple[str, int]:
    """The row of Fig. 2d: given as IMAGE:ROW, or the row of six or more lanes
    on which the ways differ most from the app (median over lanes and ways)."""
    if chosen:
        image, row = chosen.rsplit(":", 1)
        return image, int(row)
    best, key = -1.0, None
    for (image, row), group in real[np.isfinite(real["app"])].groupby(["image", "row"]):
        if len(group) < 6:
            continue
        app = lane_ratios(group, "app")
        spreads = []
        for way in ("gel_dips", "box_minus_bg", "rb50"):
            other = lane_ratios(group, way)
            if other.empty:
                continue
            spreads += [abs(other[l] / app[l] - 1) for l in app.index[app.index > 1] if app[l] > 0]
        if spreads and np.median(spreads) > best:
            best, key = float(np.median(spreads)), (image, int(row))
    if key is None:
        raise SystemExit("no row of six or more lanes in real.csv")
    return key


# ── Figures ──────────────────────────────────────────────────────────────────

def box_by_way(ax, values: dict[str, list[float]], floor: float) -> None:
    """Box (quartiles, whiskers 5-95 %) per way on a log axis; values under ``floor`` drawn at it."""
    ways = list(values)
    data = [np.maximum(np.asarray(values[w], dtype=float), floor) for w in ways]
    parts = ax.boxplot(data, positions=range(len(ways)), widths=0.6, whis=(5, 95), showfliers=False,
                       patch_artist=True, medianprops={"color": "black", "linewidth": 1.2})
    for patch, way in zip(parts["boxes"], ways):
        patch.set_facecolor(WAYS[way][1])
        patch.set_alpha(0.85 if way == "app" else 0.55)
        patch.set_edgecolor(WAYS[way][1])
    for i, way in enumerate(ways):
        ax.plot(i, np.mean(values[way]), marker="+", color="black", markersize=6, zorder=5)
    ax.set_yscale("log")
    ax.set_xticks(range(len(ways)))
    ax.set_xticklabels([SHORT[w] for w in ways], fontsize=7)


def log_ticks(ax, axis: str = "y") -> None:
    fmt = matplotlib.ticker.FuncFormatter(lambda v, _p: f"{v:g}")
    (ax.yaxis if axis == "y" else ax.xaxis).set_major_formatter(fmt)


def fig2(tables: dict[str, pd.DataFrame], numbers: str, out: Path, example: str | None) -> Path:
    syn, real, added = tables["syn"], tables["real"], tables["added"]
    fig = plt.figure(figsize=(WIDTH, 5.6))
    grid = fig.add_gridspec(2, 3, hspace=0.75, wspace=0.55)

    # a  Error by background procedure on made-up blots of known amount.
    ax = fig.add_subplot(grid[0, 0:2])
    ways = ["app", "gel_dips", "box_minus_bg", "rb50", "rb50_8bit", "rawintden"]
    norm = {w: ratio_errors(syn, w)[1] for w in ways}
    box_by_way(ax, norm, floor=0.01)
    ax.set_ylabel("Error of target/loading\nvs lane 1 (%)")
    log_ticks(ax)
    ax.set_title(f"Made-up blots, same boxes ({len(syn)} bands, n = {len(norm['app'])} ratios)")
    letter(ax, "a")

    # b  Faint bands on real membrane: signed error against band strength.
    ax = fig.add_subplot(grid[0, 2])
    for way in ["app", "gel_dips", "box_minus_bg", "rb50"]:
        by_step = added.groupby("step").apply(
            lambda g, w=way: pd.Series({"x": g["peak / noise"].median(),
                                        "y": ((g[w] / g["true"] - 1) * 100).median()}), include_groups=False)
        ax.plot(by_step["x"], by_step["y"], color=WAYS[way][1], marker=WAYS[way][2], markersize=3.5,
                linewidth=1.8 if way == "app" else 1.0, zorder=3 if way == "app" else 2)
    ax.axhline(0, color=META_GREY, linewidth=0.6, zorder=1)
    ax.set_xscale("log")
    log_ticks(ax, "x")
    ax.set_yscale("symlog", linthresh=10)
    log_ticks(ax)
    ax.invert_xaxis()
    ax.set_xlabel("Band peak / pixel noise")
    ax.set_ylabel("Signed error (%)")
    ax.margins(y=0.08)
    ax.set_xticks([0.3, 1, 3, 10, 30])
    ax.set_title(f"Bands added on real membrane\n({added['scan'].nunique()} scans, {len(added)} bands)")
    letter(ax, "b")

    # c  Raw scans, no truth: how far each ImageJ way lies from the app.
    ax = fig.add_subplot(grid[1, 0])
    others = ["gel_dips", "box_minus_bg", "rb50"]
    diffs = {w: differences_from_app(real, w) for w in others}
    box_by_way(ax, diffs, floor=0.01)
    log_ticks(ax)
    ax.set_ylabel("|Lane ratio difference|\nfrom the app (%)")
    measured = real[np.isfinite(real["app"])]
    ax.set_title(f"Raw scans ({measured['image'].nunique()}), n = {len(diffs['gel_dips'])} lanes")
    letter(ax, "c")

    # d  One real row measured every way.
    ax = fig.add_subplot(grid[1, 1])
    image, row = example_row(real, example)
    group = real[(real["image"] == image) & (real["row"] == row)]
    for k, way in enumerate(["app", "gel_dips", "box_minus_bg", "rb50", "rawintden"]):
        ratios = lane_ratios(group, way)
        ax.plot(ratios.index + (k - 2) * 0.08, ratios.values, color=WAYS[way][1], marker=WAYS[way][2],
                linestyle="none", markersize=4, markerfacecolor=WAYS[way][1] if way != "rawintden" else "none")
    ax.set_xticks(sorted(group["lane"].unique()))
    ax.set_xlabel("Lane")
    ax.set_ylabel("Band / lane 1")
    ax.set_title(f"One real row (scan {image.split('_')[0]}, row {row})")
    ax.margins(0.06)
    letter(ax, "d")

    # e  A saturated band: every way is off by the same amount.
    ax = fig.add_subplot(grid[1, 2])
    ways_e = ["app", "gel_dips", "box_minus_bg", "rb50"]
    for base, filled, label in (("S07_saturated_top", True, "saturated (S07)"), ("S01_dilution_flat", False, "not saturated (S01)")):
        part = syn[syn["image"].str.replace(r"_r\d+$", "", regex=True) == base]
        for i, way in enumerate(ways_e):
            errs = ratio_errors(part, way)[1]
            ax.plot(i, np.median(errs), marker=WAYS[way][2], color=WAYS[way][1], markersize=6,
                    markerfacecolor=WAYS[way][1] if filled else "white", linestyle="none")
    ax.set_yscale("log")
    log_ticks(ax)
    ax.set_xticks(range(len(ways_e)))
    ax.set_xticklabels([SHORT[w].replace("\n", " ") for w in ways_e], fontsize=7, rotation=35, ha="right")
    ax.set_xlim(-0.6, len(ways_e) - 0.4)
    ax.set_ylabel("Median error of\ntarget/loading (%)")
    ax.set_title("Saturated top band (5 copies)")
    ax.legend(handles=[plt.Line2D([], [], marker="o", color="black", linestyle="none", markersize=5, label="saturated (S07)"),
                       plt.Line2D([], [], marker="o", color="black", markerfacecolor="white", linestyle="none",
                                  markersize=5, label="not saturated (S01)")],
              loc="center left", bbox_to_anchor=(0.0, 0.75), fontsize=7, handletextpad=0.3)
    letter(ax, "e")

    legend_below(fig, ways, y=0.0)
    stamp_y_shift(fig)
    stamp(fig, numbers, extra=f"Box: quartiles, whiskers 5–95 %, + mean; values under 0.01 % drawn at 0.01 %. "
                              f"Row in d chosen by the script as the six-lane row where the ways differ most (change with --example).")
    missing_note(fig, "未画的 panel（storyline 里有）：raw scan vs exported picture — 缺 contrast-stretched export 与 raw scan 的 ratio 对比数据（还没测）。")
    path = out / "fig2_analysis_choices_DRAFT.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def stamp_y_shift(fig) -> None:
    """Room under the legend for the stamp (the legend sits just under the panels)."""
    fig.subplots_adjust(bottom=0.2)


def missing_note(fig, text: str) -> None:
    fig.text(0.0, -0.88 / fig.get_figheight(), text, ha="left", va="top", fontsize=7, color=MISSING_RED)


def made_up_lanes():
    """Four made-up lanes, one for each way a baseline end is found."""
    from core import measure
    from make_synthetic import band

    height, width = 200, 80

    def lane(bands, noise, seed):
        rng = np.random.default_rng(seed)
        image = np.full((height, width), 1500.0)
        for centre, amount, band_height in bands:
            image += band((height, width), 40, centre, amount, height=band_height)[0]
        image += rng.normal(0, noise, image.shape)
        return np.clip(image, 0, 65535).astype(np.uint16)

    cases = [
        ("Lone band", lane([(100, 3e5, 9)], 8, 1), {"rect": (15, 92, 50, 16)}),
        ("Weak band on a tail", lane([(80, 3e6, 14), (102, 1.5e5, 9)], 8, 1), {"rect": (15, 96, 50, 12)}),
        ("Band leaning on\na stronger one", lane([(90, 3e6, 12), (99, 3e5, 9)], 8, 1), {"rect": (15, 96, 50, 10)}),
        ("Second band\njust below", lane([(100, 3e5, 9), (110, 1.5e5, 9)], 4, 1),
         {"rect": (15, 94, 50, 12), "beside_stronger": True, "step_near": (None, 9)}),
    ]
    out = []
    for title, image, spec in cases:
        curve = measure.lane_curve(image, spec)
        out.append((title, curve))
    return out


KIND_MARK = {"valley": ("v", "valley"), "step": ("s", "step"), "foot": ("o", "foot (tangent)"),
             "box edge": ("|", "box edge")}


def width_table() -> pd.DataFrame | None:
    path = WIDTH_DATA / "width.csv"
    return pd.read_csv(path) if path.exists() else None


def middle_and_quartiles(part: pd.DataFrame, by: str, column: str) -> pd.DataFrame:
    return part.groupby(by)[column].quantile([0.25, 0.5, 0.75]).unstack()


def draw_by_width(ax, part: pd.DataFrame, ways: list[str], by: str, column: str = "{}_recovered",
                  hollow: bool = False, shift: float = 0.0) -> None:
    """Median of every way against ``by``, with the quartiles as bars."""
    for k, way in enumerate(ways):
        q = middle_and_quartiles(part, by, column.format(way))
        x = q.index.to_numpy(dtype=float) + (k - (len(ways) - 1) / 2.0) * shift
        ax.errorbar(x, q[0.5], yerr=[q[0.5] - q[0.25], q[0.75] - q[0.5]], color=WAYS[way][1], marker=WAYS[way][2],
                    markersize=3.5, markerfacecolor="white" if hollow else WAYS[way][1], markeredgewidth=0.9,
                    linewidth=1.6 if way == "app" else 1.0, linestyle=(0, (3, 2)) if hollow else "-",
                    elinewidth=0.7, capsize=0, zorder=3 if way == "app" else 2)


def band_width_panels(fig, cells, table: pd.DataFrame, letters: str = "fghi") -> None:
    """Share of a band that is measured as the band gets wider (benchmark/width_series.py)."""
    ways = ["app", "gel_dips", "box_minus_bg", "rb50"]
    even, weak = table[table["set"].str.startswith("W_a100")], table[table["set"].str.startswith("W_a005")]
    curved = table[table["set"].str.startswith("C_a100")]
    series = table[table["set"] == "G1"]
    axes = [fig.add_subplot(cell) for cell in cells]

    def ceiling(ax, part):
        q = middle_and_quartiles(part, "fwhm_down", "in_box")
        ax.plot(q.index, q[0.5], color=META_GREY, linestyle=(0, (1, 1.5)), linewidth=1.2, zorder=1)

    for ax, part, title in ((axes[0], even, "Even membrane"), (axes[1], weak, "Even, 20\u00d7 weaker")):
        ceiling(ax, part)
        draw_by_width(ax, part, ways, "fwhm_down", shift=0.35)
        ax.set_title(title, fontsize=8)
    # A curved membrane: the band in a valley of it (filled) and on a hump (hollow).  On the hump the
    # dip-to-dip macro does not close the peak at the band (it runs on to the valleys of the membrane),
    # which a person would: that curve is left out and the table says so.
    ceiling(axes[2], curved)
    draw_by_width(axes[2], curved[curved["membrane"] == "valley"], ways, "fwhm_down", shift=0.35)
    draw_by_width(axes[2], curved[curved["membrane"] == "hump"], [w for w in ways if w != "gel_dips"], "fwhm_down",
                  hollow=True, shift=0.35)
    axes[2].set_title("Curved membrane", fontsize=8)
    low = min(ax.dataLim.y0 for ax in axes[:3])
    high = max(ax.dataLim.y1 for ax in axes[:3])
    low, high = np.floor(low * 20 - 0.2) / 20, np.ceil(high * 20 + 0.2) / 20
    for i, ax in enumerate(axes[:3]):
        ax.axhline(1.0, color="#BDBDBD", linewidth=0.6, zorder=0)
        ax.set_ylim(low, high)
        ax.set_xlim(2.5, 32.5)
        ax.set_xticks([5, 10, 20, 30])
        ax.set_xlabel("Band FWHM (px)")
        if i:
            ax.tick_params(labelleft=False)
    axes[0].set_ylabel("Measured /\ntrue amount")

    # A dilution series in which a stronger band is wider: each band against the strongest of its row.
    ax = axes[3]
    ax.axhline(1.0, color="#BDBDBD", linewidth=0.6, zorder=0)
    draw_by_width(ax, series[series["lane"] > 1], ways, "amount", column="{}_fold")
    ax.set_xscale("log")
    ax.set_xticks([0.75, 0.35, 0.15, 0.05])
    ax.set_xticklabels(["0.75", "0.35", "0.15", "0.05"])
    ax.xaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
    ax.set_xlim(0.9, 0.042)
    ax.set_xlabel("Amount (strongest = 1)")
    ax.set_ylabel("Fold vs strongest,\nmeasured / true")
    ax.set_title("Stronger band wider", fontsize=8)
    for ax, text in zip(axes, letters):
        letter(ax, text, dx=-0.62 if text in (letters[0], letters[3]) else -0.2)


def band_width_key(fig, y: float) -> None:
    """What the dotted line and the hollow marks of the band-width panels stand for."""
    handles = [plt.Line2D([], [], color=META_GREY, linestyle=(0, (1, 1.5)), linewidth=1.2,
                          label="share of the band inside its box"),
               plt.Line2D([], [], color="black", marker="o", markersize=4, linestyle="-", linewidth=1.0,
                          label="h: band in a valley of the membrane"),
               plt.Line2D([], [], color="black", marker="o", markersize=4, markerfacecolor="white",
                          linestyle=(0, (3, 2)), linewidth=1.0, label="h: band on a hump")]
    fig.legend(handles=handles, loc="lower left", bbox_to_anchor=(0.0, y), ncol=3, handlelength=2.2,
               columnspacing=1.2, fontsize=8)


def fig4(tables: dict[str, pd.DataFrame], numbers: str, out: Path) -> Path:
    syn, added = tables["syn"], tables["added"]
    height = 8.65
    fig = plt.figure(figsize=(WIDTH, height))
    # Two grids, set in inches from the bottom: a to e above, the band-width row (f to i) below.
    grid = fig.add_gridspec(2, 4, height_ratios=[1, 1.25], hspace=0.7, wspace=0.55,
                            top=1 - 0.75 / height, bottom=3.95 / height)
    lower = fig.add_gridspec(1, 5, width_ratios=[1, 1, 1, 0.6, 1], wspace=0.12,
                             top=2.7 / height, bottom=1.25 / height)

    # a  The baseline on the lane profile and the four kinds of end.
    seen = set()
    for i, (title, curve) in enumerate(made_up_lanes()):
        ax = fig.add_subplot(grid[0, i])
        if curve is None:
            missing(ax, title, "lane_curve gave\nno baseline")
            continue
        rows = np.arange(curve["first_row"], curve["first_row"] + len(curve["values"]))
        values = np.array([np.nan if v is None else v for v in curve["values"]])
        ax.plot(rows, values - 1500, color="black", linewidth=1.0)
        first, last = curve["box"]
        ax.axvspan(first - 0.5, last + 0.5, color=WAYS["app"][1], alpha=0.12, linewidth=0)
        (above, below), (level_above, level_below) = curve["ends"], curve["line"]
        ax.plot([above, below], [level_above - 1500, level_below - 1500], color=WAYS["app"][1], linewidth=1.4)
        for row, level, kind in zip((above, below), (level_above, level_below), curve["kinds"]):
            mark, _label = KIND_MARK.get(kind, ("x", kind))
            seen.add(kind)
            ax.plot(row, level - 1500, marker=mark, color=WAYS["app"][1], markersize=6 if mark != "|" else 9,
                    markeredgewidth=1.5, linestyle="none", zorder=4)
        ax.set_title(title, fontsize=8)
        ax.set_xlabel("Row (px)")
        if i == 0:
            ax.set_ylabel("Lane profile\n(counts over 1,500)")
            letter(ax, "a")
        ax.margins(x=0.02, y=0.08)
    fig.legend(handles=[plt.Line2D([], [], marker=KIND_MARK[k][0], color=WAYS["app"][1], linestyle="none",
                                   markersize=6, markeredgewidth=1.5, label=f"end: {KIND_MARK[k][1]}")
                        for k in KIND_MARK if k in seen]
               + [matplotlib.patches.Patch(color=WAYS["app"][1], alpha=0.12, label="box")],
               loc="upper left", bbox_to_anchor=(0.0, 0.985), ncol=5, fontsize=7, handletextpad=0.3,
               columnspacing=1.0)

    # b  Error per scenario of the made-up blots.
    ax = fig.add_subplot(grid[1, 0:2])
    bases = sorted(n for n in syn["image"].unique() if not re.search(r"_r\d+$", n))
    ways = ["app", "gel_dips", "box_minus_bg", "rb50"]
    for k, way in enumerate(ways):
        means = [np.mean(ratio_errors(syn[syn["image"] == b], way)[1]) for b in bases]
        ax.plot(np.arange(len(bases)) + (k - 1.5) * 0.15, means, marker=WAYS[way][2], color=WAYS[way][1],
                linestyle="none", markersize=4.5 if way == "app" else 3.5, zorder=3 if way == "app" else 2)
    ax.set_yscale("log")
    log_ticks(ax)
    ax.set_xticks(range(len(bases)))
    ax.set_xticklabels([re.sub(r"^S(\d+)_", r"S\1 ", b).replace("_", " ") for b in bases], rotation=40,
                       ha="right", fontsize=7)
    ax.set_ylabel("Mean error of target/\nloading vs lane 1 (%)")
    ax.set_title("Made-up blots by scenario (one blot each)")
    ax.grid(axis="y", color="#E6E6E6", linewidth=0.5, zorder=0)
    letter(ax, "b")

    # c  Absolute error against band strength on real membrane.
    ax = fig.add_subplot(grid[1, 2])
    for way in ways:
        by_step = added.groupby("step").apply(
            lambda g, w=way: pd.Series({"x": g["peak / noise"].median(),
                                        "y": ((g[w] / g["true"] - 1) * 100).abs().median()}), include_groups=False)
        ax.plot(by_step["x"], by_step["y"], color=WAYS[way][1], marker=WAYS[way][2], markersize=3.5,
                linewidth=1.8 if way == "app" else 1.0, zorder=3 if way == "app" else 2)
    ax.set_xscale("log")
    ax.set_yscale("log")
    log_ticks(ax)
    log_ticks(ax, "x")
    ax.set_xticks([0.3, 1, 3, 10, 30])
    ax.invert_xaxis()
    ax.set_xlabel("Band peak / pixel noise")
    ax.set_ylabel("Median |error| (%)")
    ax.set_title(f"Added bands, {len(added)}")
    letter(ax, "c")

    # d, e  Not measured yet.
    sub = grid[1, 3].subgridspec(2, 1, hspace=0.55)
    missing(fig.add_subplot(sub[0]), "d  Dilution series",
            "缺 B1 lysate\ndilution 和\nB3 BSA 数据")
    missing(fig.add_subplot(sub[1]), "e  Image Lab",
            "缺 Image Lab\n在同一批 blot\n上的 volume")

    # f to i  Share of a band that is measured as the band gets wider (simulated blots).
    width, headline = width_table(), None
    extra = f"Panel a is computed by core.measure.lane_curve at {script_commit()} on made-up lanes."
    if width is None:
        missing(fig.add_subplot(lower[0, :]), "f\u2013i  Band width",
                "缺 benchmark/results/band_width/width.csv（跑 benchmark/width_series.py）")
    else:
        band_width_panels(fig, [lower[0, i] for i in (0, 1, 2, 4)], width)
        band_width_key(fig, y=0.0)
        width_numbers = numbers_commit(None, WIDTH_DATA)
        extra += f" Panels f\u2013i: {tables_source(WIDTH_DATA)}, measured by the app at {width_numbers}."
        if width_numbers != numbers:
            headline = f"{numbers}（panel f\u2013i：{width_numbers}）"

    legend_below(fig, ways, y=0.25 / height, ncol=4)
    stamp(fig, numbers, extra=extra, headline=headline)
    path = out / "fig4_baseline_accuracy_DRAFT.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def fig5(tables: dict[str, pd.DataFrame], numbers: str, out: Path) -> Path:
    under = tables["under"]
    fig = plt.figure(figsize=(WIDTH, 4.8))
    grid = fig.add_gridspec(3, 3, hspace=0.9, wspace=0.5)

    missing(fig.add_subplot(grid[0, 0]), "a  Blank limit",
            "缺：tag 上 24 scans 的\nempty boxes / blank limit\n（不需新实验，batch 可出）")

    # b  A weak band under a strong one: the measured limit.
    ax = fig.add_subplot(grid[:, 1:])  # spans the three rows
    weak = under[under["name"] == "Target"].copy()
    weak["case"] = np.where(weak["image"].str.contains("_b"), "between", "alone")
    ways = ["app", "gel_dips", "box_minus_bg", "rb50"]
    for case, style_ in (("alone", "-"), ("between", ":")):
        part = weak[weak["case"] == case]
        for way in ways:
            med = part.groupby("distance").apply(
                lambda g, w=way: ((g[w] / g["true"] - 1) * 100).abs().median(), include_groups=False)
            ax.plot(med.index, med.values, color=WAYS[way][1], marker=WAYS[way][2], linestyle=style_,
                    markersize=4, linewidth=1.8 if way == "app" else 1.0, zorder=3 if way == "app" else 2,
                    markerfacecolor=WAYS[way][1] if case == "alone" else "white")
    ax.set_xticks(sorted(weak["distance"].unique()))
    ax.set_xlabel("Distance of the weak band below the strong one (px)")
    ax.set_ylabel("Median |error| of the weak band (%)")
    ax.set_title(f"Weak band under a strong one (made-up, {weak['image'].nunique()} blots, {len(weak)} weak bands)")
    ax.margins(0.06)
    ax.legend(handles=[plt.Line2D([], [], color="black", linestyle="-", marker="o", markersize=4, label="nothing below"),
                       plt.Line2D([], [], color="black", linestyle=":", marker="o", markerfacecolor="white",
                                  markersize=4, label="a third band below")], loc="upper right", fontsize=7)
    letter(ax, "b")

    missing(fig.add_subplot(grid[1, 0]), "c  Robustness range",
            "缺：robustness range vs\ntrue error（made-up blots，\ntag 后可算）")
    missing(fig.add_subplot(grid[2, 0]), "d  Exposure series",
            "缺 B4 exposure series：\nsaturation flag 随曝光\n时间的变化")

    legend_below(fig, ways, y=0.0, ncol=4)
    stamp_y_shift(fig)
    stamp(fig, numbers)
    path = out / "fig5_reliability_DRAFT.png"
    fig.savefig(path)
    plt.close(fig)
    return path


def main() -> None:
    global DATA, WIDTH_DATA, NOTE
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--out", type=Path, default=HERE / "out", help="folder for the PNGs")
    parser.add_argument("--data", type=Path, default=DATA,
                        help="folder with syn.csv, under.csv, real.csv and added.csv of three_ways.py")
    parser.add_argument("--width-data", type=Path, default=WIDTH_DATA,
                        help="folder with width.csv of width_series.py (Fig. 4 f to i)")
    parser.add_argument("--numbers-commit", help="app commit that measured the tables (default: read from the README beside them)")
    parser.add_argument("--note", default="", help="a few words for the stamp on what that build holds")
    parser.add_argument("--example", help="row of Fig. 2d as IMAGE:ROW (default: chosen by the script)")
    args = parser.parse_args()
    DATA, WIDTH_DATA, NOTE = args.data.resolve(), args.width_data.resolve(), args.note
    args.out.mkdir(parents=True, exist_ok=True)
    style()
    tables = load()
    numbers = numbers_commit(args.numbers_commit)
    for path in (fig2(tables, numbers, args.out, args.example), fig4(tables, numbers, args.out),
                 fig5(tables, numbers, args.out)):
        print(path)


if __name__ == "__main__":
    main()
