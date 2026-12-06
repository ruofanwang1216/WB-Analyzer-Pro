import sys, re, json, bqlib
from playwright.sync_api import sync_playwright
out = sys.argv[1]; S = []
with sync_playwright() as p:
    br = p.chromium.launch(); pg = br.new_page()
    def on(r):
        if r.url.endswith(".js") and r.ok:
            try: S.append((r.url, r.text()))
            except Exception: pass
    pg.on("response", on); bqlib.open_guest(pg); pg.wait_for_timeout(3000); br.close()
hits = []
for u, t in S:
    for kw in ("subtract-background", "subtractBackground", "rollingBall", "rolling", "invert-colors", "measure-rectangles", "background"):
        for m in re.finditer(re.escape(kw), t):
            hits.append({"file": u.split("/")[-1], "kw": kw, "ctx": t[max(0, m.start()-400): m.end()+400]})
json.dump(hits, open(out, "w"), indent=1, ensure_ascii=False)
print(len(S), "scripts", {k: sum(h["kw"] == k for h in hits) for k in {h["kw"] for h in hits}})
