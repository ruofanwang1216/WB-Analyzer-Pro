"""Ease-of-use walkthrough in BandQuant Guest Mode: target / loading per lane for one blot.

    python ease_bq.py IMAGE.tif BOXES_CSV SHOTS_DIR MD_PATH REL_PREFIX

The blot's two band rows are taken from the app's boxes (row 1 = target, row 2 = loading)
only to decide where to crop and, if the AI boxes are wrong, where to draw by hand.
"""
import csv
import sys
import time
from collections import defaultdict
from pathlib import Path

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

import bqlib
from steplog import StepLog

img, boxes_csv, shots, md, rel = sys.argv[1:6]
INV = len(sys.argv) > 6 and sys.argv[6] == "inv"
name = Path(img).name
orig = np.array(Image.open(img)); H, W = orig.shape[:2]
rows = defaultdict(list)
for r in csv.DictReader(open(boxes_csv)):
    if r["image"] == name:
        rows[int(r["row"])].append(tuple(int(r[k]) for k in ("x", "y", "w", "h")))
plan = []
for rid in sorted(rows)[:2]:
    bl = sorted(rows[rid])
    pad = max(12, int(np.mean([b[3] for b in bl])))
    plan.append((rid, bl, max(0, min(b[1] for b in bl) - pad), min(H, max(b[1] + b[3] for b in bl) + pad)))
roles = ["target", "loading control"]

with sync_playwright() as p:
    br = p.chromium.launch()
    pg = br.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
    L = StepLog(pg, shots, md, f"BandQuant (Guest Mode) — {name}" + (" (inverted copy)" if INV else ""), rel)

    t = time.time(); pg.goto(bqlib.URL); pg.get_by_role("button", name="Guest Mode (Speed)").wait_for(timeout=60000)
    L.step("page open", "Open https://www.tiaodaibao.com/?locale=en-US", "the site opens on a login page", time.time() - t)
    t = time.time(); pg.get_by_role("button", name="Guest Mode (Speed)").click()
    pg.get_by_role("button", name="Click to Upload (Batch Supported)").wait_for(timeout=180000)
    L.step("button click", "Click 'Guest Mode (Speed)'", "use the tool without an account; waits while it loads 'core algorithm models'", time.time() - t)

    n = len(plan[0][1])
    box = pg.locator("input.ant-input-number-input").first; box.click(); box.fill(str(n)); box.press("Tab")
    L.step("typed value", f"Sample Count → {n}", "number of lanes (the AI box detection and the manual box copies use it)", None)

    for i, (rid, bl, y0, y1) in enumerate(plan):
        t = time.time(); pg.set_input_files("input[type=file]", [img]); pg.wait_for_timeout(2000)
        L.step("button click + file choice", f"Click 'Click to Upload (Batch Supported)', pick {name}" + (" again" if i else ""),
               f"one list item per strip: this copy becomes the {roles[i]} strip", time.time() - t - 2.0)
    L.note("BandQuant measures one strip per list item, so a blot with target and loading rows must be uploaded twice and cropped twice. "
           "Both items get the same name, which later makes the 'Reference Image' choice ambiguous.")

    for i, (rid, bl, y0, y1) in enumerate(plan):
        t = time.time()
        pg.get_by_role("button", name="Crop").nth(i).click()
        pg.get_by_role("button", name="Start Crop").wait_for(timeout=30000); pg.wait_for_timeout(1500)
        L.step("button click", f"Click 'Crop' on item {i + 1}", "AI Auto Box stays disabled until the image is cropped to one strip", time.time() - t - 1.5)
        pg.get_by_role("button", name="Start Crop").click(); pg.wait_for_timeout(1200)
        L.step("button click", "Click 'Start Crop'", "enter crop mode", None)
        pg.locator(".ant-modal button:has(.anticon-zoom-out)").first.click(); pg.wait_for_timeout(800)
        L.step("button click", "Click the zoom-out button", "at 100 % the right edge of the blot is outside the crop stage", None)
        stage = pg.locator(".ant-modal canvas").first.evaluate(
            "e => { const r = e.parentElement.parentElement.getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height}; }")
        r = bqlib.crop_stage_rect(pg, {"x": max(stage["x"], 0), "y": stage["y"], "width": min(stage["width"], 1440 - stage["x"]), "height": stage["height"]}, W, H)
        s = ((r[2] - r[0]) / W + (r[3] - r[1]) / H) / 2
        bqlib.crop_drag(pg, (r[0] + 0.5, r[1] + y0 * s), (r[0] + W * s - 0.5, r[1] + y1 * s))
        L.step("drag", f"Drag a rectangle round the {roles[i]} row (image y {y0}–{y1}, full width)", "select the strip", None)
        t = time.time(); pg.get_by_role("button", name="Confirm").click(); pg.wait_for_timeout(2500)
        L.step("button click", "Click 'Confirm'", "apply the crop", time.time() - t - 2.5)

    for i, (rid, bl, y0, y1) in enumerate(plan):
        t = time.time(); pg.get_by_role("button", name="Process").nth(i).click()
        ai = pg.get_by_role("button", name="AI Auto Box"); ai.wait_for(timeout=60000); pg.wait_for_timeout(1500)
        L.step("button click", f"Click 'Process' on item {i + 1} ({roles[i]})", "open the band-box editor", time.time() - t - 1.5)
        t = time.time(); ai.click(); pg.wait_for_timeout(800)
        for _ in range(600):
            if "ant-btn-loading" not in (ai.get_attribute("class") or ""):
                break
            pg.wait_for_timeout(250)
        ai_s = time.time() - t; pg.wait_for_timeout(500)
        msg = " | ".join(pg.locator(".ant-message-notice").all_inner_texts())
        L.step("button click", "Click 'AI Auto Box'", f"server-side band-box detection; tool says: “{msg}”", ai_s)
        t = time.time(); pg.get_by_role("button", name="Extract Data").click()
        try:
            pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=10000)
            bqlib.wait_quiet(pg)
            L.step("button click", "Click 'Extract Data'", "measure the AI boxes", time.time() - t)
            continue
        except Exception:
            refused = " | ".join(pg.locator(".ant-message-notice").all_inner_texts())
            L.step("button click", "Click 'Extract Data'", f"refused: the number of boxes must equal Sample Count. {refused}", None)
        t = time.time()
        err, presses, cal = bqlib.manual_fallback(pg, orig, bl, y0, len(bl))
        L.step("button click", "Click 'Clear & Redraw'", "remove the AI boxes (the tool also runs 'Automatically removing background…' on its server)", None)
        L.step("drag", "Drag a box round lane 1", f"the tool copies it {len(bl) - 1} times to the right, evenly spaced", None)
        L.step("drag", "Drag the 'Adjust Spacing' slider", f"match the copies to the lanes (lane-centre error vs the app's boxes, px: {err})", time.time() - t)
        t = time.time(); pg.get_by_role("button", name="Extract Data").click()
        pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=20000)
        ext = bqlib.wait_quiet(pg)
        L.step("button click", "Click 'Extract Data'", "measure the boxes (the tool sends the strip to its server to invert the colours first)", time.time() - t)

    # reference + control
    t = time.time(); pg.locator(".ant-select").nth(0).click(); pg.wait_for_timeout(600)
    opts = pg.locator(".ant-select-item-option")
    L.step("button click", "Open 'Reference Image'", f"options: {opts.all_inner_texts()} — both copies have the same name", None)
    opts.nth(1).click(); pg.wait_for_timeout(800)
    L.step("button click", "Choose the second item", "the loading-control strip divides the target", None)
    pg.locator(".ant-select").nth(1).click(); pg.wait_for_timeout(600)
    copts = pg.locator(".ant-select-item-option:visible")
    labels = copts.all_inner_texts()
    k = labels.index("Sample 1") if "Sample 1" in labels else 0
    copts.nth(k).click(); pg.wait_for_timeout(800)
    L.step("button click", "Control Sample → 'Sample 1'", "express every lane relative to lane 1", time.time() - t)
    t = time.time(); pg.get_by_text("Relative Expression (Fold Change)").click(); pg.wait_for_timeout(1500)
    L.step("button click", "Click the 'Relative Expression (Fold Change)' tab", "see target / loading, relative to lane 1", time.time() - t - 1.5)
    t = time.time()
    with pg.expect_download() as d:
        pg.get_by_role("button", name="Export Data (CSV)").click()
    dst = Path(md).with_suffix(".csv"); d.value.save_as(dst)
    L.step("export", "Click 'Export Data (CSV)'", f"save the table ({dst.name})", time.time() - t)
    pg.get_by_text("Signal Intensity (IntDen)").click(); pg.wait_for_timeout(800)
    with pg.expect_download() as d:
        pg.get_by_role("button", name="Export Data (CSV)").click()
    dst2 = Path(md).with_name(Path(md).stem + "_intden.csv"); d.value.save_as(dst2)
    L.step("export", "Click 'Signal Intensity (IntDen)', then 'Export Data (CSV)'", f"also save the raw IntDen table ({dst2.name})", None)
    pg.screenshot(path=str(Path(shots) / "final_full.png"), full_page=True)
    if INV:
        L.note("Input here is the inverted copy (65535 - pixel, 16-bit): dark bands on a light background, as BandQuant expects. "
               "'Extract Data' still posts the strip to the server's /api/invert-colors, which turns the bands bright again before measuring.")
    else:
     L.note("'Extract Data' always posts the strip image to the server's /api/invert-colors and measures the inverted 8-bit canvas: "
           "it assumes dark bands on a light background, so on raw chemiluminescence (bright bands on dark) the numbers measure the background, not the bands. "
           "There is no setting to turn this off.")
    if True:
     L.note("16-bit TIFF is drawn on an 8-bit canvas as value ÷ 257 (fixed scale, no contrast stretch) and that 8-bit PNG is what the server measures; see ../bit_depth/README.md.")
    L.write(f"Full-page final view: [final_full.png]({rel}/final_full.png)")
    br.close()
    print(len(L.steps))
