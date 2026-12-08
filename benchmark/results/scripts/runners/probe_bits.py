"""Capture what BandQuant sends to /api/invert-colors and its JS, to see the bit depth it measures."""
import sys, json, base64, re, csv
sys.path.insert(0, sys.argv[1])
import bqlib, numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright
img, boxes_csv, out = sys.argv[2], sys.argv[3], sys.argv[4]
name = img.split("/")[-1]
orig = np.array(Image.open(img)); H, W = orig.shape
bl = sorted(tuple(int(r[k]) for k in "xywh") for r in csv.DictReader(open(boxes_csv)) if r["image"] == name and r["row"] == "1")
y0 = max(0, min(b[1] for b in bl) - 22); y1 = min(H, max(b[1] + b[3] for b in bl) + 22)
reqs = []; scripts = []
with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page(viewport={"width": 1440, "height": 1000})
    def on_req(r):
        if "/api/" in r.url:
            reqs.append((r.method, r.url, r.headers.get("content-type", ""), r.post_data_buffer))
    def on_resp(r):
        if r.url.endswith(".js") and r.ok:
            try: scripts.append((r.url, r.text()))
            except Exception: pass
    pg.on("request", on_req); pg.on("response", on_resp)
    bqlib.open_guest(pg); bqlib.upload(pg, [img]); bqlib.crop_item(pg, 0, y0, y1, W, H)
    bqlib.set_lanes(pg, len(bl))
    pg.get_by_role("button", name="Process").nth(0).click()
    pg.get_by_role("button", name="AI Auto Box").wait_for(timeout=60000); pg.wait_for_timeout(1500)
    err, presses, cal = bqlib.manual_fallback(pg, orig, bl, y0, len(bl))
    print("cal", {k: (round(v, 3) if isinstance(v, float) else v) for k, v in cal.items()}, "err", err)
    pg.get_by_role("button", name="Extract Data").click()
    pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=20000)
    bqlib.wait_quiet(pg)
    pg.get_by_text("Signal Intensity (IntDen)").click(); pg.wait_for_timeout(800)
    print("table", pg.locator("table").last.inner_text()[:400])
    br.close()
for i, (m, u, ct, body) in enumerate(reqs):
    print(m, u, ct, len(body or b""))
    if body and "invert" in u:
        open(f"{out}/req_{i}.bin", "wb").write(body)
hits = []
for u, t in scripts:
    for kw in ("invert-colors", "getImageData", "Uint16", "UTIF", "decode", "toDataURL", "bitsPerSample", "BitsPerSample"):
        for mm in re.finditer(re.escape(kw), t):
            hits.append((u.split("/")[-1], kw, t[max(0, mm.start() - 150): mm.end() + 150].replace("\n", " ")))
json.dump(hits[:200], open(f"{out}/js_hits.json", "w"), ensure_ascii=False, indent=1)
print(len(scripts), "scripts;", {k: sum(1 for h in hits if h[1] == k) for k in set(h[1] for h in hits)})
