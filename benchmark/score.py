"""Score one tool's band values against truth.csv of the synthetic blots.

    python score.py truth.csv tool.csv [LABEL]

tool.csv columns: image, row (Target / Loading), lane (1..n), value.
Prints, per image and overall:
  rel_err  – mean |error| of each band relative to lane 1 of its row (%)
  norm_err – mean |error| of target/loading, relative to lane 1 (%)
  missing  – bands the tool gave no value for
"""
from __future__ import annotations

import csv
import sys
from collections import defaultdict

import numpy as np


def load(path, value_key):
    out = {}
    with open(path, newline="", encoding="utf-8-sig") as fh:
        for r in csv.DictReader(fh):
            out[(r["image"], r["row"], int(r["lane"]))] = float(r[value_key]) if r[value_key] not in ("", "nan") else np.nan
    return out


def score(truth, tool):
    images = sorted({k[0] for k in truth})
    per = {}
    all_rel, all_norm, missing = [], [], 0
    for im in images:
        lanes = sorted({k[2] for k in truth if k[0] == im})
        rel, norm = [], []
        t1 = {row: truth[(im, row, 1)] for row in ("Target", "Loading")}
        v1 = {row: tool.get((im, row, 1), np.nan) for row in ("Target", "Loading")}
        for lane in lanes:
            for row in ("Target", "Loading"):
                v = tool.get((im, row, lane), np.nan)
                if np.isnan(v):
                    missing += 1
                    continue
                if lane > 1 and not np.isnan(v1[row]):
                    rel.append(abs((v / v1[row]) / (truth[(im, row, lane)] / t1[row]) - 1) * 100)
            if lane > 1:
                vt, vl = tool.get((im, "Target", lane), np.nan), tool.get((im, "Loading", lane), np.nan)
                if not any(np.isnan(x) for x in (vt, vl, v1["Target"], v1["Loading"])):
                    est = (vt / vl) / (v1["Target"] / v1["Loading"])
                    tru = (truth[(im, "Target", lane)] / truth[(im, "Loading", lane)]) / (t1["Target"] / t1["Loading"])
                    norm.append(abs(est / tru - 1) * 100)
        per[im] = (np.mean(rel) if rel else np.nan, np.mean(norm) if norm else np.nan,
                   np.max(norm) if norm else np.nan)
        all_rel += rel
        all_norm += norm
    return per, (np.mean(all_rel), np.median(all_norm), np.mean(all_norm), np.max(all_norm), missing)


if __name__ == "__main__":
    truth = load(sys.argv[1], "true_signal")
    tool = load(sys.argv[2], "value")
    label = sys.argv[3] if len(sys.argv) > 3 else sys.argv[2]
    per, tot = score(truth, tool)
    print(f"== {label}")
    for im, (r, n, mx) in per.items():
        print(f"  {im:28s} band err {r:6.1f}%  norm err {n:6.1f}% (max {mx:6.1f}%)")
    print(f"  ALL: band err {tot[0]:.1f}%  norm err median {tot[1]:.1f}% mean {tot[2]:.1f}% max {tot[3]:.1f}%  missing {tot[4]}")
