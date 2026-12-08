"""Screenshots of WispLab Blot Workbench with synthetic S04 / S03 (study of how it detects bands).

    PLAYWRIGHT_BROWSERS_PATH=tools/ms-playwright venv/bin/python study_wisplab_shots.py OUT_DIR SYN_DIR ROW_CROP_TIF
"""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright

out, syn, crop = Path(sys.argv[1]), Path(sys.argv[2]), sys.argv[3]
out.mkdir(parents=True, exist_ok=True)
BASE = "https://wb.wisplab.top/"
VP = {"width": 1440, "height": 1000}


def shot(pg, name, full=True):
    pg.screenshot(path=str(out / name), full_page=full)
    print("saved", name, flush=True)


def el(loc, name):
    loc.scroll_into_view_if_needed()
    loc.screenshot(path=str(out / name))
    print("saved", name, flush=True)


def quick(b, tif, tag):
    pg = b.new_page(viewport=VP, device_scale_factor=2)
    pg.goto(BASE + "?mode=quick&lang=en")
    pg.wait_for_selector('input[aria-label="Import band image"]', state="attached")
    pg.set_input_files('input[aria-label="Import band image"]', str(tif))
    pg.wait_for_selector('select[aria-label="Image type"]', timeout=60000)
    pg.select_option('select[aria-label="Image type"]', index=1)
    pg.wait_for_timeout(1500)
    shot(pg, f"02_quick_{tag}_result.png")
    card1 = pg.locator("section, article, div").filter(has_text="Strip image").filter(has=pg.locator('select[aria-label="Image type"]')).last
    stage = pg.locator("svg").filter(has=pg.locator("image")).first
    el(stage, f"03_quick_{tag}_boxes_crop.png")
    pg.get_by_text("sampling notices").first.click()
    pg.wait_for_timeout(500)
    el(card1, f"04_quick_{tag}_notices_open.png")
    pg.get_by_role("button", name="Adjust sampling regions").click()
    pg.wait_for_timeout(700)
    el(card1, f"05_quick_{tag}_adjust_panel.png")
    card2 = pg.locator("section, article, div").filter(has_text="Quantification results").filter(has=pg.get_by_role("button", name="Export CSV")).last
    el(card2, f"06_quick_{tag}_chart_table.png")
    # second row
    rb = pg.locator("button").filter(has_text="Row 2")
    if rb.count():
        rb.first.click(); pg.wait_for_timeout(800)
        el(stage, f"07_quick_{tag}_row2_boxes_crop.png")
    pg.close()


with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport=VP, device_scale_factor=2)
    pg.goto(BASE + "?lang=en"); pg.wait_for_timeout(2500)
    shot(pg, "01_home.png")
    pg.close()

    quick(b, syn / "S04_two_groups_fold2.tif", "S04")
    quick(b, syn / "S03_dilution_uneven.tif", "S03")

    # single-strip: whole S04 (two rows -> refusal) and a one-row crop of S04
    for tif, tag in ((syn / "S04_two_groups_fold2.tif", "S04_tworows"), (crop, "S04_row1crop")):
        pg = b.new_page(viewport=VP, device_scale_factor=2)
        pg.goto(BASE + "?mode=single&lang=en")
        pg.wait_for_selector('input[aria-label="Import a single-strip image"]', state="attached")
        pg.set_input_files('input[aria-label="Import a single-strip image"]', str(tif))
        pg.wait_for_timeout(2500)
        shot(pg, f"08_single_{tag}.png")
        for label in ("Straighten strip", "adjust sampling", "Adjust sampling"):
            loc = pg.get_by_text(label).first
            if loc.count():
                try:
                    loc.click(timeout=2000); pg.wait_for_timeout(700)
                except Exception:
                    pass
        shot(pg, f"09_single_{tag}_tools_open.png")
        pg.close()

    # project demo
    pg = b.new_page(viewport=VP, device_scale_factor=2)
    pg.goto(BASE + "?lang=en#demo"); pg.wait_for_timeout(3500)
    shot(pg, "10_project_demo.png")
    for tab in ("Band analysis", "Results & history"):
        try:
            pg.locator("button").filter(has_text=tab).first.click(); pg.wait_for_timeout(1500)
            shot(pg, f"11_project_demo_{tab.split()[0].lower()}.png")
        except Exception as e:
            print("demo tab", tab, e)
    pg.close()

    # real-image workspace with its built-in synthetic example: proposals, stats, figure/export
    pg = b.new_page(viewport=VP, device_scale_factor=2)
    pg.goto(BASE + "?lang=en#real"); pg.wait_for_timeout(3000)
    pg.get_by_role("button", name="Load synthetic pixel-validation example").click(); pg.wait_for_timeout(2500)
    shot(pg, "12_real_01_originals.png")
    for i, step in enumerate(("02Lanes", "03Regions", "04Results", "05Figure")):
        pg.locator("button").filter(has_text=step[2:]).first.click(); pg.wait_for_timeout(1500)
        if step == "03Regions":
            try:
                pg.get_by_role("button", name="Propose & calculate all").click(); pg.wait_for_timeout(2500)
            except Exception as e:
                print("propose", e)
        if step == "04Results":
            try:
                pg.get_by_label("Two-sided paired t-test").check(timeout=2000); pg.wait_for_timeout(1500)
            except Exception as e:
                print("ttest", e)
        shot(pg, f"12_real_{step[:2]}_{step[2:].lower()}.png")
    pg.close()
    b.close()
