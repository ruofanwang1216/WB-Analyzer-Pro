"""Run WispLab Blot Workbench (quick multi-row mode) on a list of TIFFs and save its CSV exports.

    python wisp_run.py OUT_DIR TAG file1.tif [file2.tif ...]

For each image: open https://wb.wisplab.top/?mode=quick&lang=en, import the file,
set Image type = "Dark background · Light bands" (raw chemiluminescence), wait for
the automatic rows/bands, then for every detected row select it and Export CSV.
Writes OUT_DIR/exports/<image>__row<k>.csv and appends to OUT_DIR/<TAG>_long.csv:
image,row,lane,net_signal,raw_signal,background_signal,roi_x,roi_y,roi_w,roi_h,rows_found,bands_found,process_s
"""
import csv
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

URL = "https://wb.wisplab.top/?mode=quick&lang=en"
out = Path(sys.argv[1]); tag = sys.argv[2]; files = sys.argv[3:]
(out / "exports").mkdir(parents=True, exist_ok=True)
longp = out / f"{tag}_long.csv"
class _W:
    def writerow(self, row):
        with open(longp, "a", newline="") as _f:
            csv.writer(_f).writerow(row)


class _F:
    def flush(self):
        pass


fh = _F()
w = _W()
if not longp.exists() or longp.stat().st_size == 0:
    w.writerow(["image", "row", "lane", "net_signal", "raw_signal", "background_signal",
                "roi_x", "roi_y", "roi_w", "roi_h", "rows_found", "bands_found", "process_s", "notices"])


def status_text(pg):
    t = pg.inner_text("body")
    m = re.search(r"(\d+) rows · (\d+) bands", t)
    return (int(m.group(1)), int(m.group(2))) if m else None


with sync_playwright() as p:
    b = p.chromium.launch()
    for f in files:
        name = Path(f).stem
        pg = b.new_page(viewport={"width": 1440, "height": 1000}, accept_downloads=True)
        pg.goto(URL)
        pg.wait_for_selector('input[aria-label="Import band image"]', state="attached")
        t0 = time.time()
        pg.set_input_files('input[aria-label="Import band image"]', f)
        pg.wait_for_selector('select[aria-label="Image type"]', timeout=60000)
        pg.wait_for_timeout(300)
        t_load = time.time() - t0
        before = pg.inner_text("body")
        t1 = time.time()
        pg.select_option('select[aria-label="Image type"]', index=1)
        # wait until the row/band count settles
        last, stable = None, 0
        for _ in range(200):
            st = status_text(pg)
            if st == last:
                stable += 1
                if stable >= 4:
                    break
            else:
                stable = 0
            last = st
            pg.wait_for_timeout(100)
        t_proc = time.time() - t1 - 0.4
        rows, bands = last or (0, 0)
        notices = ""
        try:
            body = pg.inner_text("body")
            m = re.search(r"(\d+) sampling notices?(.*?)Need reference", body, re.S)
            notices = (m.group(2).strip().replace("\n", " ")[:400]) if m else ""
        except Exception:
            pass
        row_buttons = pg.locator("button").filter(has_text=re.compile(r"^Row \d+"))
        nrow = row_buttons.count()
        if nrow == 0 and bands > 0:
            nrow = 1
        print(f"{name}: rows={rows} bands={bands} load={t_load:.2f}s process={t_proc:.2f}s", flush=True)
        if bands == 0:
            w.writerow([name, "", "", "", "", "", "", "", "", "", rows, bands, f"{t_proc:.2f}", notices])
        for k in range(max(nrow, 0)):
            if row_buttons.count():
                row_buttons.nth(k).click()
                pg.wait_for_timeout(400)
            try:
                pg.select_option('select[aria-label="Reference bands"]', index=0)
                pg.wait_for_timeout(200)
            except Exception:
                pass
            if pg.get_by_role("button", name="Export CSV").is_disabled():
                w.writerow([name, k + 1, "", "", "", "", "", "", "", "", rows, bands, f"{t_proc:.2f}", "row has no bands; Export CSV disabled. " + notices])
                continue
            with pg.expect_download() as d:
                pg.get_by_role("button", name="Export CSV").click()
            dst = out / "exports" / f"{name}__row{k + 1}.csv"
            d.value.save_as(dst)
            for r in csv.DictReader(open(dst, encoding="utf-8-sig")):
                lane = int(re.sub(r"\D", "", r["lane"]) or 0)
                w.writerow([name, k + 1, lane, r["net_signal"], r["raw_signal"], r["background_signal"],
                            r["roi_x"], r["roi_y"], r["roi_width"], r["roi_height"], rows, bands, f"{t_proc:.2f}", notices])
        fh.flush()
        pg.screenshot(path=str(out / "exports" / f"{name}.png"), full_page=True)
        pg.close()
    b.close()
