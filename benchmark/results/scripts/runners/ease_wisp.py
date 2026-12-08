"""Ease-of-use walkthrough in WispLab Blot Workbench: target / loading per lane for one blot.

    python ease_wisp.py IMAGE.tif SHOTS_DIR MD_PATH REL_PREFIX
"""
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from steplog import StepLog

img, shots, md, rel = sys.argv[1:5]
name = Path(img).name


def rows_bands(pg):
    m = re.search(r"(\d+) rows · (\d+) bands", pg.inner_text("body"))
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 1100}, accept_downloads=True)
    L = StepLog(pg, shots, md, f"WispLab Blot Workbench — {name}", rel)

    t = time.time(); pg.goto("https://wb.wisplab.top/?lang=en"); pg.wait_for_load_state("networkidle")
    L.step("page open", "Open https://wb.wisplab.top/?lang=en", "start page of the tool (English)", time.time() - t)

    t = time.time(); pg.get_by_role("link", name=re.compile("Multiple rows & reference")).click()
    pg.wait_for_selector('input[aria-label="Import band image"]', state="attached")
    L.step("button click", "Click 'Multiple rows & reference'", "the workspace for target + loading control (quick quantification)", time.time() - t)

    t = time.time()
    with pg.expect_file_chooser() as fc:
        pg.get_by_role("button", name="Choose band image").click()
    fc.value.set_files(img)
    pg.wait_for_selector('select[aria-label="Image type"]', timeout=60000); pg.wait_for_timeout(300)
    L.step("button click + file choice", f"Click 'Choose band image', pick {name}", "load the 16-bit TIFF", time.time() - t - 0.3)
    r0 = rows_bands(pg)
    L.step("result", f"Tool shows: {r0[0]} rows · {r0[1]} bands with the default Image type 'Light background · Dark bands'",
           "automatic sampling ran with the wrong polarity for raw chemiluminescence", None, user=False)
    L.note(f"Default Image type is 'Light background · Dark bands'; on this raw (bright bands on dark) image it gave {r0[0]} rows · {r0[1]} bands, so the user must know to switch it.")

    t = time.time(); pg.select_option('select[aria-label="Image type"]', index=1); pg.wait_for_timeout(600)
    r1 = rows_bands(pg)
    L.step("setting changed", "Image type → 'Dark background · Light bands'", f"bands are bright on a dark membrane; tool re-samples: {r1[0]} rows · {r1[1]} bands", time.time() - t - 0.6)

    rb = pg.locator("button").filter(has_text=re.compile(r"^Row \d+"))
    labels = [rb.nth(i).inner_text().replace("\n", " ") for i in range(rb.count())]
    L.note("Rows after switching: " + ", ".join(labels))

    t = time.time(); pg.get_by_role("button", name="Adjust sampling regions").click(); pg.wait_for_timeout(400)
    L.step("button click", "Click 'Adjust sampling regions'", "review the automatic band/background boxes (the tool asks for review: 'Generated · Review required')", time.time() - t - 0.4)

    ok = False
    if rb.count() == 2 and all(re.search(r"[1-9]\d* bands", l) for l in labels):
        ok = True
        t = time.time(); rb.nth(0).click(); pg.wait_for_timeout(300)
        L.step("button click", "Click 'Row 1'", "make the upper row the protein shown in the results", time.time() - t - 0.3)
        t = time.time(); pg.select_option('select[aria-label="Reference bands"]', index=1); pg.wait_for_timeout(400)
        L.step("setting changed", "Reference → 'Row 2 · Protein 2'", "divide each lane's target by its loading control", time.time() - t - 0.4)
        t = time.time()
        with pg.expect_download() as d:
            pg.get_by_role("button", name="Export CSV").click()
        dst = Path(md).with_suffix(".csv"); d.value.save_as(dst)
        L.step("export", "Click 'Export CSV'", f"save per-lane net signal, reference net signal and ratio ({dst.name})", time.time() - t)
    else:
        # try the tool's own fix: lane count + resample on each empty row
        for i in range(rb.count()):
            if re.search(r" 0 bands", labels[i]):
                t = time.time(); rb.nth(i).click(); pg.wait_for_timeout(300)
                L.step("button click", f"Click '{labels[i]}'", "select an empty row", time.time() - t - 0.3)
                t = time.time(); lc = pg.locator('input[aria-label="Lane count"]'); lc.fill("6")
                L.step("typed value", "Lane count → 6", "tell the tool how many lanes to sample", None)
                pg.get_by_role("button", name="Resample with this count").click(); pg.wait_for_timeout(600)
                lab = rb.nth(i).inner_text().replace("\n", " ")
                L.step("button click", "Click 'Resample with this count'", f"re-sample the row; tool now shows '{lab}'", time.time() - t - 0.6)
        labels2 = [rb.nth(i).inner_text().replace("\n", " ") for i in range(rb.count())]
        L.note("Rows after the lane-count resample: " + ", ".join(labels2))
        L.note("The detected rows do not match the blot's two band rows, and the quick workspace has no way to add or move a row: "
               "only the existing boxes' X/Y/width/height can be typed. Getting target/loading would need cropping each strip "
               "outside the tool and loading them as 'band image' + 'reference image'. Task not completed in the tool.")
        # still export what the tool produced for the record, if any row has bands
        for i in range(rb.count()):
            if re.search(r"[1-9]\d* bands", labels2[i]):
                rb.nth(i).click(); pg.wait_for_timeout(300)
                with pg.expect_download() as d:
                    pg.get_by_role("button", name="Export CSV").click()
                dst = Path(md).with_name(Path(md).stem + f"_row{i + 1}.csv"); d.value.save_as(dst)
                L.step("export", f"Click 'Row {i + 1}', then 'Export CSV'", f"record what the tool measured ({dst.name})", None)
    pg.screenshot(path=str(Path(shots) / "final_full.png"), full_page=True)
    L.write(f"Task completed in the tool: **{'yes' if ok else 'no'}**. Full-page final view: [final_full.png]({rel}/final_full.png)")
    b.close()
    print("ok" if ok else "not completed", len(L.steps))
