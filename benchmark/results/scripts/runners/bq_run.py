"""Run BandQuant Guest Mode on images and save its CSV exports.

    python bq_run.py OUT_DIR TAG BOXES_CSV file1.tif [file2.tif ...]

Per image (fresh guest session): upload one copy per band row of the app's boxes
(BandQuant measures one strip per image), crop each copy to that row
(AI Auto Box only works on a cropped strip), set Sample Count = lanes in the row,
Process -> AI Auto Box.  If the AI does not give one box per lane, Extract Data is
refused by the tool; then Clear & Redraw, draw lane 1 at the app's box and set the
"Adjust Spacing" slider to the app's mean lane pitch (equal spacing, as the tool
offers), and Extract.  Finally Export Data (CSV).

Images with no app boxes: one copy, cropped to the whole image, Sample Count 6, AI only.
Writes OUT_DIR/exports/<image>.csv and appends OUT_DIR/<TAG>_long.csv.
"""
import csv
import re
import sys
import time
import traceback
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

import bqlib

out = Path(sys.argv[1]); tag = sys.argv[2]; boxes_csv = sys.argv[3]; files = sys.argv[4:]
(out / "exports").mkdir(parents=True, exist_ok=True)
(out / "shots").mkdir(parents=True, exist_ok=True)
boxes = defaultdict(lambda: defaultdict(list))
for r in csv.DictReader(open(boxes_csv)):
    boxes[r["image"]][int(r["row"])].append(tuple(int(r[k]) for k in ("x", "y", "w", "h")))

longp = out / f"{tag}_long.csv"
HEADER = ["image", "row", "lane", "intden", "method", "ai_message", "ai_s", "extract_s",
          "crop_y0", "crop_y1", "lanes_expected", "centre_err_px", "note"]
if not longp.exists() or longp.stat().st_size == 0:
    with open(longp, "w", newline="") as _f:
        csv.writer(_f).writerow(HEADER)


class _W:
    def writerow(self, row):
        with open(longp, "a", newline="") as _f:
            csv.writer(_f).writerow(row)
        print("  wrote", row[:5], flush=True)


w = _W()


def ai_and_extract(pg, idx, n, orig, row_boxes, crop_y0, shotbase):
    """Returns (method, ai_message, ai_s, extract_s, centre_err, note)."""
    bqlib.set_lanes(pg, n)
    pg.get_by_role("button", name="Process").nth(idx).click()
    ai = pg.get_by_role("button", name="AI Auto Box")
    ai.wait_for(timeout=60000)
    pg.wait_for_timeout(1500)
    t1 = time.time()
    ai.click()
    pg.wait_for_timeout(800)
    for _ in range(600):
        if "ant-btn-loading" not in (ai.get_attribute("class") or ""):
            break
        pg.wait_for_timeout(250)
    ai_s = time.time() - t1
    pg.wait_for_timeout(600)
    msg = " | ".join(pg.locator(".ant-message-notice").all_inner_texts())
    pg.screenshot(path=f"{shotbase}_ai.png")
    t2 = time.time()
    pg.get_by_role("button", name="Extract Data").click()
    try:
        pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=10000)
        bqlib.wait_quiet(pg)
        return "AI Auto Box", msg, ai_s, time.time() - t2, "", ""
    except Exception:
        refused = " | ".join(pg.locator(".ant-message-notice").all_inner_texts())
    if not row_boxes:
        pg.get_by_role("button", name="Cancel").last.click()
        return "failed", msg, ai_s, "", "", "AI box count != lanes and no reference boxes to draw; " + refused
    # manual fallback
    t3 = time.time()
    err, presses, cal = bqlib.manual_fallback(pg, orig, row_boxes, crop_y0, n)
    pg.screenshot(path=f"{shotbase}_manual.png")
    pg.get_by_role("button", name="Extract Data").click()
    try:
        pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=15000)
        bqlib.wait_quiet(pg)
        return "manual (lane 1 box + spacing slider)", msg, ai_s, time.time() - t3, err, f"calibration corr y {cal['corr']:.3f} x {cal['corr_x']:.3f}"
    except Exception:
        note = " | ".join(pg.locator(".ant-message-notice").all_inner_texts())
        pg.get_by_role("button", name="Cancel").last.click()
        return "failed", msg, ai_s, "", err, "manual extract refused: " + note


with sync_playwright() as p:
    br = p.chromium.launch()
    done = {r["image"] for r in csv.DictReader(open(longp)) if r["method"] not in ("error",)}
    for f in files:
        name = Path(f).name
        stem = Path(f).stem
        if stem in done:
            print(stem, "already done", flush=True)
            continue
        orig = np.array(Image.open(f))
        H, W = orig.shape[:2]
        rows = boxes.get(name)
        if rows:
            plan = []
            for rid in sorted(rows):
                bl = sorted(rows[rid])
                ymin = min(b[1] for b in bl); ymax = max(b[1] + b[3] for b in bl)
                hmean = int(np.mean([b[3] for b in bl]))
                pad = max(12, hmean)
                plan.append((rid, bl, max(0, ymin - pad), min(H, ymax + pad)))
        else:
            plan = [(1, [], 0, H)]
        pg = br.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        try:
            t0 = time.time()
            bqlib.open_guest(pg)
            open_s = time.time() - t0
            bqlib.upload(pg, [f] * len(plan))
            results = []
            for i, (rid, bl, y0, y1) in enumerate(plan):
                if not (y0 == 0 and y1 == H):
                    bqlib.crop_item(pg, i, y0, y1, W, H)
                else:
                    bqlib.crop_item(pg, i, 0, H, W, H)
            for i, (rid, bl, y0, y1) in enumerate(plan):
                n = len(bl) if bl else 6
                res = ai_and_extract(pg, i, n, orig, bl, y0, str(out / "shots" / f"{tag}__{stem}_row{rid}"))
                results.append(res)
                print(f"{stem} row {rid}: {res[0]}  ai {res[2]:.1f}s  {res[1][:90]}  err {res[4]}", flush=True)
            exported = None
            if any(r[0] != "failed" for r in results):
                with pg.expect_download() as d:
                    pg.get_by_role("button", name="Export Data (CSV)").click()
                exported = out / "exports" / f"{tag}__{stem}.csv"
                d.value.save_as(exported)
            pg.screenshot(path=str(out / "shots" / f"{tag}__{stem}_result.png"), full_page=True)
            lines = list(csv.reader(open(exported, encoding="utf-8-sig")))[1:] if exported else []
            li = 0
            for (rid, bl, y0, y1), res in zip(plan, results):
                vals = []
                if res[0] != "failed" and li < len(lines):
                    vals = lines[li][1:]
                    li += 1
                if not vals:
                    w.writerow([stem, rid, "", "", res[0], res[1], f"{res[2]:.1f}", res[3], y0, y1, len(bl), res[4], res[5]])
                for lane, v in enumerate(vals, start=1):
                    w.writerow([stem, rid, lane, v, res[0], res[1], f"{res[2]:.1f}",
                                f"{res[3]:.1f}" if res[3] != "" else "", y0, y1, len(bl), res[4], res[5]])
        except Exception as e:
            traceback.print_exc()
            w.writerow([stem, "", "", "", "error", "", "", "", "", "", "", "", repr(e)[:300]])
            try:
                pg.screenshot(path=str(out / "shots" / f"{tag}__{stem}_error.png"))
            except Exception:
                pass
        pg.close()
    br.close()
