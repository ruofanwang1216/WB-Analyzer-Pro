"""BandQuant Guest Mode with synthetic S04: record network calls, save client JS, take study screenshots.

    PYTHONPATH=scripts venv/bin/python study_bq_capture.py SHOT_DIR JS_DIR S04.tif
"""
import json, sys, time
from pathlib import Path
import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
import bqlib

shots, jsdir, tif = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
shots.mkdir(parents=True, exist_ok=True); jsdir.mkdir(parents=True, exist_ok=True)
log = []
W, H = Image.open(tif).size

def shot(pg, name):
    pg.screenshot(path=str(shots / name)); print("saved", name, flush=True)

with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 900}, device_scale_factor=2)
    def on_req(r):
        if r.resource_type in ("xhr", "fetch", "websocket") or r.method != "GET":
            pd = r.post_data_buffer
            log.append({"t": time.time(), "kind": "req", "method": r.method, "url": r.url, "type": r.resource_type,
                        "ctype": r.headers.get("content-type", ""), "body_len": len(pd) if pd else 0,
                        "body_head": (pd[:600].decode("utf-8", "replace") if pd else "")})
    def on_resp(r):
        u = r.url.split("?")[0]
        try:
            ct = r.headers.get("content-type", "")
            if u.endswith((".js", ".mjs", ".wasm", ".onnx")) or "javascript" in ct:
                body = r.body(); (jsdir / (u.rstrip("/").split("/")[-1] or "x.js")).write_bytes(body)
                log.append({"kind": "asset", "url": r.url, "len": len(body)})
            elif r.request.resource_type in ("xhr", "fetch"):
                body = r.body()
                log.append({"t": time.time(), "kind": "resp", "status": r.status, "url": r.url, "ctype": ct,
                            "len": len(body), "head": body[:1500].decode("utf-8", "replace") if "json" in ct or "text" in ct else ""})
        except Exception as e:
            log.append({"kind": "resp_err", "url": r.url, "err": str(e)})
    pg.on("request", on_req); pg.on("response", on_resp)
    pg.goto(bqlib.URL)
    pg.get_by_role("button", name="Guest Mode (Speed)").wait_for(timeout=60000)
    shot(pg, "01_login_guest.png")
    pg.get_by_role("button", name="Guest Mode (Speed)").click()
    pg.get_by_role("button", name="Click to Upload (Batch Supported)").wait_for(timeout=180000)
    pg.wait_for_timeout(1500)
    shot(pg, "02_guest_workbench.png")
    log.append({"kind": "mark", "what": "upload"})
    bqlib.upload(pg, [tif])
    bqlib.set_lanes(pg, 6)
    pg.wait_for_timeout(1000)
    shot(pg, "03_uploaded.png")
    log.append({"kind": "mark", "what": "crop"})
    bqlib.crop_item(pg, 0, 140, 205, W, H, shot=str(shots / "04_crop_step.png"))
    bqlib.wait_quiet(pg)
    shot(pg, "05_after_crop.png")
    pg.get_by_role("button", name="Process").nth(0).click()
    ai = pg.get_by_role("button", name="AI Auto Box"); ai.wait_for(timeout=60000); pg.wait_for_timeout(1500)
    shot(pg, "06_box_editor_empty.png")
    log.append({"kind": "mark", "what": "ai_auto_box"})
    ai.click(); pg.wait_for_timeout(800)
    for _ in range(600):
        if "ant-btn-loading" not in (ai.get_attribute("class") or ""): break
        pg.wait_for_timeout(250)
    pg.wait_for_timeout(1000)
    shot(pg, "07_box_editor_ai_boxes.png")
    log.append({"kind": "mark", "what": "extract"})
    pg.get_by_role("button", name="Extract Data").click()
    try:
        pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=10000)
    except Exception:
        shot(pg, "07b_extract_refused.png")
        log.append({"kind": "mark", "what": "extract refused: " + " | ".join(pg.locator(".ant-message-notice").all_inner_texts())})
        pg.get_by_role("button", name="Cancel").last.click()
    bqlib.wait_quiet(pg); pg.wait_for_timeout(1500)
    shot(pg, "08_results.png")
    pg.screenshot(path=str(shots / "08_results_full.png"), full_page=True)
    tabs = pg.locator(".ant-tabs-tab")
    names = tabs.all_inner_texts(); print("tabs", names)
    for i, n in enumerate(names):
        try:
            tabs.nth(i).click(); pg.wait_for_timeout(1500)
            shot(pg, f"09_tab_{i}_{''.join(c for c in n if c.isalnum())[:20]}.png")
        except Exception as e:
            print("tab", n, e)
    btns = pg.eval_on_selector_all("button", "els=>els.map(e=>e.textContent.trim()).filter(Boolean)")
    log.append({"kind": "buttons", "list": btns})
    b.close()
json.dump(log, open(shots / "network_log.json", "w"), indent=1, ensure_ascii=False)
print("buttons", btns)
