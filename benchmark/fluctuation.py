"""Spread of one tool's normalised ratios across the noisy, shifted copies of each synthetic blot.

    python fluctuation.py tool.csv [LABEL]

For each base image (S01..), the target/loading ratio of every lane relative to lane 1 is
taken from the base image and its copies _r1.._rN; reports the mean coefficient of
variation (CV %) over lanes, and the largest.
"""
import csv
import re
import sys
from collections import defaultdict

import numpy as np

rows = list(csv.DictReader(open(sys.argv[1], newline="", encoding="utf-8-sig")))
val = {(r["image"], r["row"], int(r["lane"])): float(r["value"]) for r in rows if r["value"] not in ("", "nan")}
groups = defaultdict(set)
for im, _, _ in val:
    groups[re.sub(r"_r\d+$", "", im)].add(im)
print(f"== {sys.argv[2] if len(sys.argv) > 2 else sys.argv[1]}")
allcv = []
for base in sorted(groups):
    copies = sorted(groups[base])
    lanes = sorted({l for (im, _, l) in val if im == base})
    cvs = []
    for lane in lanes[1:]:
        ratios = []
        for im in copies:
            try:
                ratios.append((val[(im, "Target", lane)] / val[(im, "Loading", lane)])
                              / (val[(im, "Target", 1)] / val[(im, "Loading", 1)]))
            except KeyError:
                pass
        if len(ratios) >= 3:
            cvs.append(np.std(ratios, ddof=1) / np.mean(ratios) * 100)
    allcv += cvs
    print(f"  {base:24s} copies {len(copies)}  CV mean {np.mean(cvs):5.1f}%  max {np.max(cvs):5.1f}%")
print(f"  ALL: CV mean {np.mean(allcv):.1f}%  median {np.median(allcv):.1f}%  max {np.max(allcv):.1f}%")
