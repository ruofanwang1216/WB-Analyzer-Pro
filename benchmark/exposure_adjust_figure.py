"""Draft Supplementary figure of the exposure comparison (tables of exposure_adjust.py).

    python benchmark/exposure_adjust_figure.py RESULTS_FOLDER OUT.png

Panel a: share of band ratios that move by more than 10 %, per display setting and
route, on the raw scans.  Panel b: each ratio before and after the window the scan
was saved with in Image Lab.  Panel c: error against the known amounts on the
made-up blots.  ImageJ numbers: Analyze > Gels with the baseline from dip to dip.
"""
import sys
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

results, target = Path(sys.argv[1]), Path(sys.argv[2])
plt.rcParams.update({
    "font.size": 8, "axes.titlesize": 8, "axes.labelsize": 8, "xtick.labelsize": 7, "ytick.labelsize": 7,
    "legend.fontsize": 7, "axes.spines.top": False, "axes.spines.right": False, "legend.frameon": False,
    "axes.titlelocation": "left", "savefig.dpi": 400, "savefig.bbox": "tight", "pdf.fonttype": 42,
})
APP, IJ, GREY = "#1B6F7A", "#C2571A", "#6B6B6B"
COLUMNS = [("saved", "saved in\nImage Lab"), ("auto", "Auto\nScale"), ("wider", "window\n2x wider"),
           ("high50", "High\n50 %"), ("high25", "High\n25 %"), ("high10", "High\n10 %"),
           ("low_bg", "Low at\nmembrane"), ("low_bg5", "Low 5 %\nabove")]
ROWS = [("app", "after", "WB Analyzer Pro: Image Transform"), ("gel_dips", "window", "ImageJ: B&C window, no Apply"),
        ("gel_dips", "apply", "ImageJ: B&C window, then Apply"), ("gel_dips", "8bit", "ImageJ: B&C window, then 8-bit")]

raw = pd.read_csv(results / "raw_scans" / "summary.csv")
moved = pd.read_csv(results / "raw_scans" / "changes.csv")
truth = pd.read_csv(results / "made_up" / "truth_error.csv")
bands, scans = int(raw["bands"].max()), moved["image"].nunique()

fig = plt.figure(figsize=(7.2, 5.6), layout="constrained")
grid = fig.add_gridspec(2, 2, height_ratios=[1, 1.25])
top, left, right = fig.add_subplot(grid[0, :]), fig.add_subplot(grid[1, 0]), fig.add_subplot(grid[1, 1])

# a: share of ratios moved by more than 10 %
share = np.array([[raw[(raw["way"] == way) & (raw["route"] == route) & (raw["setting"] == setting)]
                   ["changed by more than 10 %, share %"].iloc[0] for setting, _ in COLUMNS] for way, route, _ in ROWS])
picture = top.imshow(share, cmap="Oranges", vmin=0, vmax=100, aspect="auto")
for (line, column), value in np.ndenumerate(share):
    top.text(column, line, f"{value:.0f}", ha="center", va="center", fontsize=7,
             color="white" if value > 55 else "black")
top.set_xticks(range(len(COLUMNS)), [label for _, label in COLUMNS])
top.set_yticks(range(len(ROWS)), [label for *_, label in ROWS])
top.tick_params(length=0)
for side in top.spines.values():
    side.set_visible(False)
top.set_xlabel("Display setting")
bar = fig.colorbar(picture, ax=top, pad=0.01, ticks=[0, 50, 100])
bar.set_label("Band ratios moved\nby more than 10 % (%)")
top.set_title(f"{bands} band ratios on {scans} raw scans")
top.text(-0.38, 1.06, "a", transform=top.transAxes, fontweight="bold", fontsize=9)

# b: before and after, the saved window
for way, route, colour, marker, label, order in (("gel_dips", "apply", IJ, "o", "ImageJ, then Apply", 3),
                                                 ("app", "after", APP, "x", "WB Analyzer Pro", 4)):
    part = moved[(moved["way"] == way) & (moved["route"] == route) & (moved["setting"] == "saved")]
    left.scatter(part["ratio before"], part["ratio after"], s=14 if marker == "o" else 9, marker=marker,
                 facecolors="none" if marker == "o" else colour, edgecolors=colour if marker == "o" else None,
                 color=colour if marker == "x" else None, linewidths=0.7, label=label, zorder=order)
low = moved.loc[moved["setting"] == "saved", "ratio before"].min() * 0.7
left.plot([low, 1.3], [low, 1.3], color=GREY, lw=0.6, zorder=1)
left.set_xscale("log"); left.set_yscale("log")
left.set_xlim(low, 1.5); left.set_ylim(low, 1.5)
ticks = [0.03, 0.1, 0.3, 1]
left.set_xticks(ticks, [str(t) for t in ticks]); left.set_yticks(ticks, [str(t) for t in ticks])
left.minorticks_off()
left.set_xlabel("Band / strongest band of its row, as opened")
left.set_ylabel("Same ratio after the display setting")
left.set_title("Window saved in Image Lab (raw scans)")
left.legend(loc="upper left", handletextpad=0.3)
left.text(-0.2, 1.05, "b", transform=left.transAxes, fontweight="bold", fontsize=9)

# c: made-up blots, error against the known amounts
names = [("none", "as\nopened")] + [item for item in COLUMNS if item[0] != "saved"]
for way, route, colour, marker, label in (("gel_dips", "apply", IJ, "o", "ImageJ, then Apply"),
                                          ("app", "after", APP, "x", "WB Analyzer Pro")):
    values = []
    for setting, _ in names:
        part = truth[(truth["way"] == way) & (truth["setting"] == setting)]
        part = part[part["route"].isin([route, "none"])]
        values.append(part["median error %"].iloc[0])
    right.plot(range(len(names)), values, marker=marker, ms=5, lw=0.8, color=colour, label=label,
               mfc="none" if marker == "o" else colour)
right.set_yscale("log")
right.set_yticks([0.3, 1, 3, 10, 30, 100], ["0.3", "1", "3", "10", "30", "100"])
right.set_ylim(0.2, 250)
right.grid(axis="y", color="#E3E3E3", lw=0.5)
right.set_axisbelow(True)
right.set_xticks(range(len(names)), [label.replace("\n", " ") for _, label in names], rotation=40, ha="right", rotation_mode="anchor")
right.set_xlabel("Display setting")
right.set_ylabel("Median error of target / loading (%)")
right.set_title("10 simulated blots, known amounts")
right.text(4.0, 0.47, "WB Analyzer Pro", color=APP, fontsize=7, ha="left")
right.text(0.0, 110, "ImageJ, then Apply", color=IJ, fontsize=7, ha="left")
right.text(-0.2, 1.05, "c", transform=right.transAxes, fontweight="bold", fontsize=9)

fig.savefig(target)
print(target)
