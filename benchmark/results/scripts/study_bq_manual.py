"""BandQuant Guest Mode, synthetic S04 target row: AI Auto Box, then the manual path (draw lane 1, copies,
Adjust Spacing), Extract, result tabs; logs measure-rectangles request/response.

    PYTHONPATH=scripts venv/bin/python study_bq_manual.py SHOT_DIR S04.tif
"""
import json, sys
from pathlib import Path
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
import bqlib
shots, tif = Path(sys.argv[1]), sys.argv[2]; shots.mkdir(parents=True, exist_ok=True)
orig = np.asarray(Image.open(tif)); H, W = orig.shape
boxes = [(108 + 96 * k - 35, 158, 70, 24) for k in range(6)]
log = []
def shot(pg, n): pg.screenshot(path=str(shots / n)); print("saved", n, flush=True)
with sync_playwright() as p:
    b = p.chromium.launch(); pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=1)  # bqlib calibration reads 1x screenshots
    def on_req(r):
        if "/api/" in r.url and r.method == "POST":
            pd = r.post_data or ""
            try:
                j = json.loads(pd); j = {k: (v if k != "imageData" else f"<{len(v)} chars data URL>") for k, v in j.items()}
            except Exception: j = pd[:300] if isinstance(pd, str) else "<binary>"
            log.append({"req": r.url, "body": j})
    def on_resp(r):
        if "/api/" in r.url and r.request.method == "POST":
            try: log.append({"resp": r.url, "status": r.status, "body": r.text()[:4000]})
            except Exception as e: log.append({"resp": r.url, "err": str(e)})
    pg.on("request", on_req); pg.on("response", on_resp)
    bqlib.open_guest(pg); bqlib.upload(pg, [tif]); bqlib.set_lanes(pg, 6)
    bqlib.crop_item(pg, 0, 140, 205, W, H); bqlib.wait_quiet(pg)
    pg.get_by_role("button", name="Process").nth(0).click()
    ai = pg.get_by_role("button", name="AI Auto Box"); ai.wait_for(timeout=60000); pg.wait_for_timeout(1500)
    err, presses, cal = bqlib.manual_fallback(pg, orig, boxes, 140, 6)
    print("manual centre errors px", err, "slider presses", presses)
    shot(pg, "10_manual_boxes_spacing.png")
    pg.get_by_role("button", name="Extract Data").click()
    try:
        pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=20000)
    except Exception:
        shot(pg, "10b_refused.png")
    bqlib.wait_quiet(pg); pg.wait_for_timeout(2000)
    tabs = pg.locator(".ant-tabs-tab")
    for i, n in enumerate(tabs.all_inner_texts()):
        tabs.nth(i).click(); pg.wait_for_timeout(1500)
        shot(pg, f"11_result_tab{i}.png")
    pg.screenshot(path=str(shots / "11_result_full.png"), full_page=True)
    b.close()
json.dump(log, open(shots / "manual_network_log.json", "w"), indent=1, ensure_ascii=False)
for e in log: print(json.dumps(e, ensure_ascii=False)[:1500])
