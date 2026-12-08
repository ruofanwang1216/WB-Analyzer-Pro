"""WispLab #real workspace with its own built-in synthetic example: proposals, paired stats, figure/export."""
import sys
from pathlib import Path
from playwright.sync_api import sync_playwright
out = Path(sys.argv[1])
def shot(pg, name, full=True):
    pg.screenshot(path=str(out / name), full_page=full); print("saved", name, flush=True)
def el(loc, name):
    loc.scroll_into_view_if_needed(); loc.screenshot(path=str(out / name)); print("saved", name, flush=True)
def tryit(fn, what):
    try: fn()
    except Exception as e: print(what, "->", str(e).splitlines()[0])
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=2)
    pg.goto("https://wb.wisplab.top/?lang=en#real"); pg.wait_for_timeout(3000)
    pg.get_by_role("button", name="Load synthetic pixel-validation example").click(); pg.wait_for_timeout(800)
    tryit(lambda: pg.get_by_role("button", name="Confirm import").click(), "confirm import"); pg.wait_for_timeout(2500)
    tryit(lambda: pg.get_by_role("button", name="Confirm for all images").click(timeout=3000), "confirm lanes"); pg.wait_for_timeout(800)
    tryit(lambda: pg.get_by_role("checkbox", name="I have checked lane").check(timeout=3000), "independence"); pg.wait_for_timeout(500)
    tryit(lambda: pg.get_by_role("button", name="Propose & calculate all").click(timeout=5000), "propose"); pg.wait_for_timeout(3000)
    tryit(lambda: pg.get_by_role("button", name="Run all & report").click(timeout=5000), "report"); pg.wait_for_timeout(3000)
    tryit(lambda: pg.get_by_label("Two-sided paired t-test").check(timeout=3000), "ttest"); pg.wait_for_timeout(1500)
    shot(pg, "12_real_full_after_run.png")
    for title, name in (("Propose, inspect", "13_real_regions_review.png"), ("Paired results and traceable exports", "14_real_stats.png"), ("Figure and source data", "15_real_figure_export.png")):
        sec = pg.locator("section").filter(has_text=title).last
        tryit(lambda: el(sec, name), name)
    b.close()
