"""Score every tool and write results/summary_numbers.md.

    python summary.py WORK_DIR RESULTS_DIR
"""
import csv
import re
import sys
from collections import defaultdict
from pathlib import Path

import numpy as np

work, res = Path(sys.argv[1]), Path(sys.argv[2])
sys.path.insert(0, str(res.parent))           # benchmark/ for score.py
from score import load, score  # noqa: E402

T = res / "tables"
truth_all = load(work / "synthetic" / "truth.csv", "true_signal")
run_imgs = {l.strip().split("/")[-1][:-4] for l in open(work / "syn_list.txt") if l.strip()}
truth26 = {k: v for k, v in truth_all.items() if k[0] in run_imgs}

TOOLS = [("WB Analyzer Pro 1.1 (lane profile, blank subtracted)", "app"),
         ("WB Analyzer Pro 1.1, lane profile before the blank correction", "app_uncorr"),
         ("WB Analyzer Pro, strips (version 1.0 method)", "app_strips"), ("Fiji Gel-Analyzer style (straight baseline)", "fiji_gel"),
         ("Fiji rolling ball 50 + RawIntDen", "fiji_rb"), ("Fiji RawIntDen, no background", "fiji_raw"),
         ("WispLab (auto, dark background)", "wisplab"), ("BandQuant, raw input (Guest Mode)", "bandquant"),
         ("BandQuant, inverted input (Guest Mode)", "bandquant_inv")]


def tool(path):
    return load(path, "value") if path.exists() and path.stat().st_size > 20 else {}


def cv_table(val):
    groups = defaultdict(set)
    for im, _, _ in val:
        groups[re.sub(r"_r\d+$", "", im)].add(im)
    out = {}
    for base in sorted(groups):
        copies = sorted(groups[base])
        if len(copies) < 3:
            continue
        lanes = sorted({l for (im, _, l) in val if im == base})
        cvs = []
        for lane in lanes[1:]:
            rs = []
            for im in copies:
                try:
                    rs.append((val[(im, "Target", lane)] / val[(im, "Loading", lane)])
                              / (val[(im, "Target", 1)] / val[(im, "Loading", 1)]))
                except (KeyError, ZeroDivisionError):
                    pass
            rs = [r for r in rs if np.isfinite(r)]
            if len(rs) >= 3:
                cvs.append(abs(np.std(rs, ddof=1) / np.mean(rs)) * 100)
        if cvs:
            out[base] = (len(copies), np.mean(cvs), np.max(cvs))
    return out


L = ["# Benchmark numbers", "",
     "Rerun on Dec 11 2026 for version 1.1 (lane-profile baseline with the blank correction): the app on all 50 "
     "synthetic images and the 24 real samples with both background methods (`--background profile`, the default, "
     "and `--background strips`, the method of version 1.0), and ImageJ 1.54p on the app's present boxes "
     "(22 boxes sit elsewhere than in the first run: 19 on S08, 3 on sample 23; on the other 972 boxes ImageJ "
     "gave the stored numbers again). WispLab and BandQuant were not run again; their rows are the Dec 5-6 values.", "",
     "Synthetic blots: 10 base images + noisy shifted copies _r1.._r4 of S01, S03, S04, S08 (26 images, 412 bands) "
     "were run in every tool. `band err` = mean |error| of each band relative to lane 1 of its row; "
     "`norm err` = |error| of (target/loading) relative to lane 1; `missing` = bands the tool gave no value for.", "",
     "## Accuracy on the 26 synthetic images", "",
     "| Tool | band err % | norm err median % | norm err mean % | norm err max % | missing of 412 |",
     "|---|---|---|---|---|---|"]
per_tool = {}
for label, key in TOOLS:
    t = tool(T / f"{key}_syn.csv")
    if not t:
        L.append(f"| {label} | – | – | – | – | no data |")
        continue
    t26 = {k: v for k, v in t.items() if k[0] in run_imgs}
    per, tot = score(truth26, t26)
    per_tool[key] = per
    L.append(f"| {label} | {tot[0]:.1f} | {tot[1]:.1f} | {tot[2]:.1f} | {tot[3]:.1f} | {tot[4]} |")

L += ["", "### Per image: norm err mean % (base images)", "",
      "| Image | " + " | ".join(k for _, k in TOOLS if k in per_tool) + " |",
      "|---|" + "---|" * len(per_tool)]
for im in sorted(i for i in run_imgs if not re.search(r"_r\d$", i)):
    cells = []
    for _, k in TOOLS:
        if k in per_tool:
            v = per_tool[k].get(im, (np.nan, np.nan, np.nan))[1]
            cells.append("–" if np.isnan(v) else f"{v:.1f}")
    L.append(f"| {im} | " + " | ".join(cells) + " |")

L += ["", "## App and Fiji on all 50 synthetic images (every base image × 5)", "",
      "| Tool | band err % | norm err median % | norm err mean % | norm err max % | missing of 760 |", "|---|---|---|---|---|---|"]
for label, key in TOOLS[:6]:
    per, tot = score(truth_all, tool(T / f"{key}_syn.csv"))
    L.append(f"| {label} | {tot[0]:.1f} | {tot[1]:.1f} | {tot[2]:.1f} | {tot[3]:.1f} | {tot[4]} |")

L += ["", "## Spread across noisy copies (CV % of target/loading vs lane 1, base + _r1.._r4)", "",
      "| Tool | S01 | S03 | S04 | S08 | mean |", "|---|---|---|---|---|---|"]
for label, key in TOOLS:
    t = tool(T / f"{key}_syn.csv")
    t = {k: v for k, v in t.items() if k[0] in run_imgs}
    c = cv_table(t)
    cells = []
    for b in ("S01_dilution_flat", "S03_dilution_uneven", "S04_two_groups_fold2", "S08_low_signal"):
        cells.append(f"{c[b][1]:.1f}" if b in c else "–")
    m = np.mean([v[1] for v in c.values()]) if c else np.nan
    L.append(f"| {label} | " + " | ".join(cells) + f" | {'–' if np.isnan(m) else f'{m:.1f}'} |")

L += ["", "## Same image three times (S04, unchanged)", ""]
for key, name in (("wisplab", "WispLab"), ("bandquant", "BandQuant, raw input"), ("bandquant_inv", "BandQuant, inverted input")):
    runs = [tool(T / f"{key}_rep{i}.csv") for i in (1, 2, 3)]
    if not all(runs):
        L.append(f"- {name}: not all three runs available")
        continue
    keys = sorted(set().union(*runs))
    same = all(r.get(k) == runs[0].get(k) for r in runs for k in keys)
    if same:
        L.append(f"- {name}: identical values in all three runs ({len(keys)} bands)")
    else:
        spread = [np.ptp([r.get(k, np.nan) for r in runs]) / np.mean([r.get(k, np.nan) for r in runs]) * 100 for k in keys]
        L.append(f"- {name}: values differ between runs; max spread {np.nanmax(spread):.2f}% of the mean (median {np.nanmedian(spread):.2f}%)")
L.append("- WB Analyzer Pro and Fiji: deterministic (the .scn and raw-TIFF batches gave identical boxes and numbers; Fiji RawIntDen equals the app's raw volume on all 234 real boxes).")

# real samples
L += ["", "## Real samples (24 raw TIFFs)", "",
      "| Tool | images with ≥1 band | bands measured | note |", "|---|---|---|---|"]
for label, key in TOOLS:
    p = T / f"{key}_real.csv"
    rows = list(csv.DictReader(open(p))) if p.exists() else []
    ims = {r["image"] for r in rows if r["value"] not in ("", "nan")}
    note = "boxes = the app's boxes" if key.startswith("fiji") else ""
    if key.startswith("bandquant"):
        note = "rows = the app's rows (cropped); AI boxes or hand-drawn at the app's boxes"
        if key == "bandquant_inv":
            note += "; input = 65535 − pixel"
        lp = res / "bandquant" / ("inv_real_long.csv" if key == "bandquant_inv" else "real_long.csv")
        if lp.exists():
            lr = list(csv.DictReader(open(lp)))
            fails = sorted({r["image"] for r in lr if r["method"] == "failed"})
            if fails:
                note += f"; AI box count wrong and no app boxes to draw from: {', '.join(f[:2] for f in fails)}"
            bad = sorted({r["image"] for r in lr if r["method"] == "error"})
            if bad:
                note += f"; automation timed out (twice) on {', '.join(b[:2] for b in bad)}, rows after row 1 missing"
    L.append(f"| {label} | {len(ims)} | {len(rows)} | {note} |")

# Fiji vs app on real: agreement of within-row relative values (lane / lane 1)
for appkey, key in [(a, k) for a in ("app", "app_uncorr", "app_strips") for k in ("fiji_gel", "fiji_rb", "bandquant", "bandquant_inv")]:
    app = tool(T / f"{appkey}_real.csv")
    f = tool(T / f"{key}_real.csv")
    d = []
    for (im, row, lane), v in app.items():
        if lane == 1 or (im, row, 1) not in app:
            continue
        a = v / app[(im, row, 1)]
        f1 = f.get((im, row, 1), np.nan)
        b = f.get((im, row, lane), np.nan) / f1 if f1 else np.nan
        if np.isfinite(a) and np.isfinite(b) and a > 0:
            d.append(abs(b / a - 1) * 100)
    if d:
        L.append(f"- {key} vs {appkey}, lane/lane-1 ratios{' on the same boxes' if key.startswith('fiji') else ''}: median difference {np.median(d):.1f}%, 90th percentile {np.percentile(d, 90):.1f}% ({len(d)} lanes)")

# box source for BandQuant: AI Auto Box or hand-drawn
L += ["", "## BandQuant: where its boxes came from", ""]
for label, name in (("raw input, synthetic", "bandquant_syn_box_source.csv"), ("inverted input, synthetic", "bandquant_inv_syn_box_source.csv"),
                    ("raw input, real", "bandquant_real_box_source.csv"), ("inverted input, real", "bandquant_inv_real_box_source.csv"),
                    ("raw input, S04 repeats", "bandquant_rep1_box_source.csv"), ("inverted input, S04 repeats", "bandquant_inv_rep1_box_source.csv")):
    p = T / name
    if p.exists():
        c = defaultdict(int)
        for r in csv.DictReader(open(p)):
            c[r["box_source"]] += 1
        L.append(f"- {label}: " + ", ".join(f"{k}: {v} bands" for k, v in sorted(c.items())))

# alignment of BandQuant boxes to the app's boxes (from the screenshot taken right before Extract Data)
L += ["", "## BandQuant: box-to-band alignment (left to right)", "",
      "Each BandQuant box (found in the screenshot taken just before Extract Data, mapped to image pixels) is paired, "
      "left to right, with the app's box for that lane. `ok` = it covers ≥50% of the app's box and its centre is within "
      "a third of a box width; else `misaligned`. Checked on hand-drawn rows: median |offset| 0.5 px. "
      "Files: bandquant/box_alignment_*.csv.", "",
      "| Set | box source | boxes | ok | misaligned | median abs. dx (px) | median covered |", "|---|---|---|---|---|---|---|"]
for label, name in (("raw input, synthetic", "box_alignment_syn.csv"), ("inverted input, synthetic", "box_alignment_inv_syn.csv"),
                    ("raw input, real", "box_alignment_real.csv"), ("inverted input, real", "box_alignment_inv_real.csv")):
    p = res / "bandquant" / name
    if not p.exists():
        continue
    rr = [r for r in csv.DictReader(open(p)) if r["dx_px"]]
    for src in sorted({r["box_source"] for r in rr}):
        g = [r for r in rr if r["box_source"] == src]
        okn = sum(r["verdict"] == "ok" for r in g)
        L.append(f"| {label} | {'AI Auto Box' if src == 'ai' else 'hand-drawn (lane 1 box + equal spacing)'} | {len(g)} | {okn} | {len(g) - okn} | "
                 f"{np.median([abs(float(r['dx_px'])) for r in g]):.1f} | {np.median([float(r['app_box_covered']) for r in g]):.2f} |")

# background
L += ["", "## BandQuant: background (see bandquant/background_check.md)", "",
      "- In Guest Mode BandQuant does not subtract background: its `POST /api/subtract-background` is refused with 403 "
      "(\"no token provided\"), and the page shows \"Response status:403\". The image that `measure-rectangles` measures is exactly "
      "255 − the 8-bit canvas, so the exported IntDen is a plain box sum including the membrane background. This holds for AI boxes "
      "and hand-drawn boxes alike. A rolling-ball background option exists only in the logged-in pages, which were not tested "
      "(registration needs an e-mail code that did not arrive).",
      "- This is why the inverted-input errors track Fiji RawIntDen with no background (S01 97.5 vs 93.8%, S02 175.7 vs 169.6%, "
      "S03 111.2 vs 109.9%), and why raw input (bright bands on dark, inverted by the tool) mostly measures background."]

# bit depth
L += ["", "## Bit depth (see bit_depth/README.md)", "",
      "- Correction: an earlier note said both web tools measure 8-bit values. That holds for BandQuant only.",
      "- WispLab measures the 16-bit pixels: its exported raw_signal equals the sum of the 16-bit TIFF pixels in its ROI (11 of 11 bands checked).",
      "- BandQuant draws the 16-bit TIFF on an 8-bit canvas (value ÷ 257, no contrast stretch), inverts it on the server and measures that 8-bit image."]

# what changed vs the first BandQuant run (crop ~10% too narrow)
old = res / "bandquant" / "first_run_invalid" / "summary_numbers_first_run.md"
if old.exists():
    def bq_line(text, section):
        part = text.split(section, 1)[1] if section in text else ""
        for line in part.splitlines():
            if line.startswith("| BandQuant"):
                return [c.strip() for c in line.strip("|").split("|")][1:]
        return None
    now = "\n".join(L)
    ot = old.read_text(encoding="utf-8")
    L += ["", "## What changed from the first BandQuant run", "",
          "The first run cropped each strip about 10% too narrow (BandQuant's crop panel shifts 56 px when dragged), so the "
          "right-hand lanes fell partly outside the strip. Its tables are replaced; its summary is kept in "
          "bandquant/first_run_invalid/. Other tools' numbers are unchanged.", "",
          "| Table | first run (invalid) | now, raw input | now, inverted input |", "|---|---|---|---|"]
    for sec, title in (("## Accuracy on the 26 synthetic images", "accuracy: band err / norm err median / mean / max / missing"),
                       ("## Spread across noisy copies", "CV across copies: S01 / S03 / S04 / S08 / mean"),
                       ("## Real samples", "real: images / bands")):
        o = bq_line(ot, sec)
        part = now.split(sec, 1)[1] if sec in now else ""
        nr = ni = None
        for line in part.splitlines():
            if line.startswith("| BandQuant, raw"):
                nr = [c.strip() for c in line.strip("|").split("|")][1:]
            if line.startswith("| BandQuant, inverted"):
                ni = [c.strip() for c in line.strip("|").split("|")][1:]
            if nr and ni:
                break
        cut = 2 if sec.startswith("## Real") else None
        fmt = lambda x: " / ".join(x[:cut]) if x else "–"
        L.append(f"| {title} | {fmt(o)} | {fmt(nr)} | {fmt(ni)} |")
    L.append("- S04 three times: first run identical values in all three; now see 'Same image three times' above.")

# ease of use
L += ["", "## Ease of use: one blot, each lane's target ÷ loading control", "",
      "| Tool | Image | User actions | Tool time (s) | Task done in the tool |", "|---|---|---|---|---|"]
E = res / "ease"
for tool_name, stem in (("WB Analyzer Pro", "app"), ("WispLab", "wisplab"), ("BandQuant", "bandquant")):
    for img, suffix in (("S04 (synthetic)", "S04"), ("S04 inverted", "S04_inv"), ("sample 04", "sample04"), ("sample 04 inverted", "sample04_inv")):
        p = E / f"{stem}_{suffix}.md"
        if not p.exists():
            continue
        txt = p.read_text(encoding="utf-8")
        m = re.search(r"User actions counted: \*\*(\d+)\*\*.*?processing/waiting time: \*\*([\d.]+) s", txt)
        doneflag = "no" if "Task completed in the tool: **no**" in txt else "yes"
        L.append(f"| {tool_name} | {img} | {m.group(1)} | {m.group(2)} | {doneflag} |")

(res / "summary_numbers.md").write_text("\n".join(L) + "\n", encoding="utf-8")
print("\n".join(L))
