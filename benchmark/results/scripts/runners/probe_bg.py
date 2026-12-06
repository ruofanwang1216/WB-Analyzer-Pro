"""Background check: what BandQuant's /api/subtract-background and /api/measure-rectangles receive and return,
and which options the processing UI offers.  python probe_bg.py IMG BOXES_CSV OUT_DIR [ai]"""
import sys, json, base64, re, csv, io
import bqlib, numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
img, boxes_csv, out = sys.argv[1], sys.argv[2], sys.argv[3]
mode = sys.argv[4] if len(sys.argv) > 4 else "manual"
name = img.split("/")[-1]
orig = np.array(Image.open(img)); H, W = orig.shape
bl = sorted(tuple(int(r[k]) for k in "xywh") for r in csv.DictReader(open(boxes_csv)) if r["image"] == name and r["row"] == __import__("os").environ.get("ROW", "1"))
hm = int(np.mean([b[3] for b in bl])); pad = max(12, hm)
y0 = max(0, min(b[1] for b in bl) - pad); y1 = min(H, max(b[1] + b[3] for b in bl) + pad)
log = []
def save_dataurls(obj, tag):
    n = 0
    def walk(o, path):
        nonlocal n
        if isinstance(o, dict):
            for k, v in o.items(): walk(v, path + "." + k)
        elif isinstance(o, list):
            for i, v in enumerate(o): walk(v, path + f"[{i}]")
        elif isinstance(o, str) and o.startswith("data:image"):
            b = base64.b64decode(o.split(",", 1)[1]); fn = f"{out}/{tag}{path.replace('.', '_')}.png"
            open(fn, "wb").write(b); n += 1
    walk(obj, ""); return n
def short(o):
    if isinstance(o, dict): return {k: short(v) for k, v in o.items()}
    if isinstance(o, list): return [short(v) for v in o[:50]]
    if isinstance(o, str) and len(o) > 200: return o[:60] + f"...({len(o)} chars)"
    return o
with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1440, "height": 1000})
    k = [0]
    def on_resp(r):
        if "/api/" not in r.url: return
        k[0] += 1; i = k[0]; ep = r.url.split("/api/")[1].split("?")[0].replace("/", "_")
        req = r.request; body = None
        try: body = json.loads(req.post_data or "null")
        except Exception: body = (req.post_data or "")[:200]
        try: resp = r.json()
        except Exception:
            try: resp = r.text()[:300]
            except Exception: resp = None
        save_dataurls(body, f"{i:02d}_{ep}_req"); save_dataurls(resp, f"{i:02d}_{ep}_resp")
        log.append({"i": i, "method": req.method, "url": r.url, "req": short(body), "resp": short(resp)})
    pg.on("response", on_resp)
    bqlib.open_guest(pg); bqlib.upload(pg, [img]); bqlib.crop_item(pg, 0, y0, y1, W, H)
    pg.screenshot(path=f"{out}/ui_01_after_crop.png", full_page=True)
    open(f"{out}/ui_01_text.txt", "w").write(pg.locator("body").inner_text())
    bqlib.set_lanes(pg, len(bl))
    pg.get_by_role("button", name="Process").nth(0).click()
    ai = pg.get_by_role("button", name="AI Auto Box"); ai.wait_for(timeout=60000); pg.wait_for_timeout(1500)
    pg.screenshot(path=f"{out}/ui_02_editor.png", full_page=True)
    open(f"{out}/ui_02_text.txt", "w").write(pg.locator("body").inner_text())
    open(f"{out}/ui_02_buttons.txt", "w").write("\n".join(pg.locator("button, [role=switch], input, .ant-checkbox-wrapper, .ant-slider, label").all_inner_texts()))
    if mode == "ai":
        ai.click(); pg.wait_for_timeout(800)
        for _ in range(600):
            if "ant-btn-loading" not in (ai.get_attribute("class") or ""): break
            pg.wait_for_timeout(250)
        pg.wait_for_timeout(800)
        open(f"{out}/ai_msg.txt", "w").write(" | ".join(pg.locator(".ant-message-notice").all_inner_texts()))
    else:
        err, presses, cal = bqlib.manual_fallback(pg, orig, bl, y0, len(bl))
        print("err", err)
    pg.screenshot(path=f"{out}/ui_03_boxes.png", full_page=True)
    pg.get_by_role("button", name="Extract Data").click()
    try:
        pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=20000)
        bqlib.wait_quiet(pg)
    except Exception:
        print("extract refused:", pg.locator(".ant-message-notice").all_inner_texts())
    pg.screenshot(path=f"{out}/ui_04_result.png", full_page=True)
    open(f"{out}/ui_04_text.txt", "w").write(pg.locator("body").inner_text())
    br.close()
json.dump(log, open(f"{out}/api_log.json", "w"), indent=1, ensure_ascii=False)
for e in log: print(e["i"], e["method"], e["url"].split("tiaodaibao.com")[-1], json.dumps(e["resp"])[:300])
