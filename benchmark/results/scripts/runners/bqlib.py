"""Helpers to drive BandQuant (tiaodaibao.com) Guest Mode with Playwright."""
import io
import time

import numpy as np
from PIL import Image

URL = "https://www.tiaodaibao.com/?locale=en-US"


def image_rect(pg, clip, bg=(240, 240, 240), aspect=None):
    """Find the displayed blot inside clip (dict x,y,width,height): pixels unlike the light-grey stage.
    aspect (width/height of the blot), when given, picks the threshold whose rectangle matches it."""
    png = pg.screenshot(clip=clip)
    a = np.asarray(Image.open(io.BytesIO(png)).convert("RGB")).astype(int)
    d = np.abs(a - np.array(bg)).sum(axis=2)
    # stage is (240,240,240)-ish, the dashed border is light too; the blot differs
    r = _rect_from_diff(d > 100, clip)

    def ok(rr):
        return rr is not None and abs((rr[2] - rr[0]) / max(rr[3] - rr[1], 1) / aspect - 1) < 0.03

    def area(rr):
        return 0 if rr is None else (rr[2] - rr[0]) * (rr[3] - rr[1])

    if aspect is not None and ok(r):
        return r
    # light (inverted) blots are close to the stage colour: try small thresholds
    for thr in (12, 8, 20):
        r2 = _rect_from_diff(d > thr, clip)
        if aspect is not None:
            if ok(r2):
                return r2
        elif area(r2) > 1.2 * area(r):
            return r2
    return r


def _rect_from_diff(diff, clip):
    # ignore the zoom controls at the bottom right: keep the biggest dense block
    rows = np.where(diff.mean(axis=1) > 0.3)[0]
    if len(rows) == 0:
        return None
    # rows: longest contiguous run; columns: longest contiguous run in the rows just inside the top/bottom edge
    rows = longest_run(diff.mean(axis=1) > 0.3)
    if rows is None:
        return None
    r0, r1 = rows
    probe = diff[[r0 + 1, r0 + 2, r1 - 2, r1 - 1]].all(axis=0)
    cols = longest_run(probe)
    if cols is None:
        return None
    return (clip["x"] + cols[0], clip["y"] + r0, clip["x"] + cols[1], clip["y"] + r1)


def crop_stage_rect(pg, clip, W, H):
    """Blot rectangle on the crop stage after one zoom-out.  Found by colour; for light
    (inverted) blots, whose colour is almost the stage's, the tool's own geometry is used:
    the image is centred and drawn at 0.72 x the fit-to-stage scale (checked on dark blots)."""
    r = image_rect(pg, clip, aspect=W / H)
    s = 0.72 * min(clip["width"] / W, clip["height"] / H)
    cx, cy = clip["x"] + clip["width"] / 2, clip["y"] + clip["height"] / 2
    g = (cx - W * s / 2, cy - H * s / 2, cx + W * s / 2, cy + H * s / 2)
    if r is None or max(abs(a - b) for a, b in zip(r, g)) > 4:
        return g
    return r


def longest_run(mask):
    best, start = None, None
    for i, v in enumerate(list(mask) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if best is None or i - start > best[1] - best[0]:
                best = (start, i)
            start = None
    return best


def open_guest(pg, log=None):
    t = time.time()
    pg.goto(URL)
    pg.get_by_role("button", name="Guest Mode (Speed)").wait_for(timeout=60000)
    if log: log("Open https://www.tiaodaibao.com/?locale=en-US (login page)", "start", time.time() - t)
    t = time.time()
    pg.get_by_role("button", name="Guest Mode (Speed)").click()
    pg.get_by_role("button", name="Click to Upload (Batch Supported)").wait_for(timeout=180000)
    if log: log("Click 'Guest Mode (Speed)'", "enter the workbench without an account (page loads its models)", time.time() - t)


def set_lanes(pg, n, log=None):
    box = pg.locator("input.ant-input-number-input").first
    box.click()
    box.fill(str(n))
    box.press("Tab")
    if log: log(f"Type {n} in 'Sample Count'", "number of lanes the AI box detection should look for", 0)


def upload(pg, paths, log=None):
    t = time.time()
    pg.set_input_files("input[type=file]", paths)
    pg.wait_for_timeout(2500)
    if log: log("Click 'Click to Upload (Batch Supported)' and choose " + ", ".join(p.split("/")[-1] for p in paths),
                "load the blot image(s)", time.time() - t)


def crop_item(pg, idx, y0, y1, W, H, log=None, shot=None, label=""):
    """Crop list item idx to image rows y0..y1 (full width)."""
    t = time.time()
    pg.get_by_role("button", name="Crop").nth(idx).click()
    pg.get_by_role("button", name="Start Crop").wait_for(timeout=30000)
    pg.wait_for_timeout(1500)
    pg.get_by_role("button", name="Start Crop").click()
    pg.wait_for_timeout(1200)
    # zoom out once so the whole blot fits the stage
    pg.locator(".ant-modal button:has(.anticon-zoom-out)").first.click()
    pg.wait_for_timeout(800)
    canvas = pg.locator(".ant-modal canvas").first.bounding_box()
    stage = pg.locator(".ant-modal canvas").first.evaluate(
        "e => { const r = e.parentElement.parentElement.getBoundingClientRect(); return {x:r.x,y:r.y,width:r.width,height:r.height}; }")
    clip = {"x": max(stage["x"], 0), "y": max(stage["y"], 0),
            "width": min(stage["width"], 1440 - stage["x"]), "height": stage["height"]}
    r = crop_stage_rect(pg, clip, W, H)
    if r is None:
        raise RuntimeError("blot not found on crop stage")
    x0s, y0s, x1s, y1s = r
    sx = (x1s - x0s) / W
    sy = (y1s - y0s) / H
    # if the image is clipped on the right by the stage, use the vertical scale
    s = (sx + sy) / 2
    if abs(sx - sy) > 0.02:
        raise RuntimeError(f"blot not fully visible on crop stage: {r} sx={sx:.3f} sy={sy:.3f}")
    ax, bx = x0s + 0.5, x0s + W * s - 0.5
    ay, by = y0s + y0 * s, y0s + y1 * s
    crop_drag(pg, (ax, ay), (bx, by))
    pg.wait_for_timeout(600)
    if shot: pg.screenshot(path=shot)
    pg.get_by_role("button", name="Confirm").click()
    pg.wait_for_timeout(2500)
    if log:
        log(f"Click 'Crop' on {label}", "open the crop dialog (AI Auto Box only works on a cropped strip)", None)
        log("Click 'Start Crop'", "", None)
        log(f"Drag a rectangle round the {label} row (image y {y0}-{y1}, full width)", "select one strip", None)
        log("Click 'Confirm'", "apply the crop", time.time() - t)
    return (ax, ay, bx, by, s)


def auto_box_extract(pg, idx, log=None, shot=None, label=""):
    t = time.time()
    pg.get_by_role("button", name="Process").nth(idx).click()
    ai = pg.get_by_role("button", name="AI Auto Box")
    ai.wait_for(timeout=30000)
    pg.wait_for_timeout(1500)
    t1 = time.time()
    if ai.is_disabled():
        raise RuntimeError("AI Auto Box disabled")
    ai.click()
    # wait until loading spinner on button stops
    pg.wait_for_timeout(800)
    for _ in range(120):
        cls = ai.get_attribute("class") or ""
        if "ant-btn-loading" not in cls:
            break
        pg.wait_for_timeout(500)
    ai_time = time.time() - t1
    pg.wait_for_timeout(1000)
    msgs = pg.locator(".ant-message-notice").all_inner_texts()
    if shot: pg.screenshot(path=shot)
    t2 = time.time()
    pg.get_by_role("button", name="Extract Data").click()
    ok = True
    try:
        pg.locator(".ant-modal-wrap").filter(has_text="Extract Band Data").wait_for(state="hidden", timeout=20000)
    except Exception:
        ok = False
        msgs = msgs + ["EXTRACT REFUSED: " + " | ".join(pg.locator(".ant-message-notice").all_inner_texts())]
        if shot: pg.screenshot(path=shot.replace(".png", "_refused.png"))
        pg.get_by_role("button", name="Cancel").last.click()
    pg.wait_for_timeout(1500)
    ex_time = time.time() - t2
    if log:
        log(f"Click 'Process' on {label}", "open the band-box editor", None)
        log("Click 'AI Auto Box'", "server-side detection of the band boxes" + (f" — message: {' | '.join(msgs)}" if msgs else ""), ai_time)
        log("Click 'Extract Data'", "measure the boxes", ex_time)
    return msgs, ai_time, ex_time


def wait_quiet(pg, timeout=120):
    """Wait until no loading toast (e.g. 'Automatically removing background...') is shown."""
    pg.wait_for_timeout(700)
    t = time.time()
    while time.time() - t < timeout:
        if pg.locator(".ant-message-loading").count() == 0:
            break
        pg.wait_for_timeout(300)
    pg.wait_for_timeout(500)
    return time.time() - t


def editor_image_rect(pg, cw=None, ch=None):
    """Displayed cropped blot inside the Extract Band Data editor (white stage).
    Retries until the found rectangle has the blot's aspect ratio."""
    for _ in range(20):
        cv = pg.locator(".ant-modal canvas").last.bounding_box()
        clip = {"x": cv["x"], "y": cv["y"], "width": cv["width"], "height": cv["height"]}
        r = image_rect(pg, clip, bg=(255, 255, 255), aspect=(cw / ch if cw else None))
        if r and (cw is None or abs((r[2] - r[0]) - (r[3] - r[1]) * cw / ch) < 4):
            return r
        pg.wait_for_timeout(500)
    raise RuntimeError(f"editor blot not found: {r}")


def crop_drag(pg, a, b):
    """Drag the crop selection from a to b (screen coordinates measured before the drag).
    Pressing the mouse on the crop stage makes the left panel grow (Cancel/Confirm appear),
    which moves the stage canvas; the end point is moved by the same shift."""
    cv = pg.locator(".ant-modal canvas").first
    before = cv.bounding_box()
    pg.mouse.move(*a)
    pg.mouse.down()
    pg.mouse.move(a[0] + 3, a[1] + 3, steps=2)
    pg.wait_for_timeout(500)
    after = cv.bounding_box()
    dx, dy = after["x"] - before["x"], after["y"] - before["y"]
    b = (b[0] + dx, b[1] + dy)
    pg.mouse.move((a[0] + dx + b[0]) / 2, (a[1] + dy + b[1]) / 2, steps=6)
    pg.mouse.move(*b, steps=6)
    pg.mouse.up()
    pg.wait_for_timeout(250)
    return dx, dy


def drag(pg, a, b):
    pg.mouse.move(*a)
    pg.mouse.down()
    pg.mouse.move((a[0] + b[0]) / 2, (a[1] + b[1]) / 2, steps=6)
    pg.mouse.move(*b, steps=6)
    pg.mouse.up()
    pg.wait_for_timeout(250)


def manual_boxes(pg, boxes, cw, ch, log=None):
    """boxes: list of (x,y,w,h) in cropped-image pixels, left to right. cw,ch: cropped size.
    Draw the first box, then drag the auto-placed copies to the other boxes' centres."""
    t = time.time()
    pg.get_by_role("button", name="Clear & Redraw").click()
    wait_quiet(pg)
    r = editor_image_rect(pg, cw, ch)
    x0, y0, x1, y1 = r
    s = ((x1 - x0) / cw + (y1 - y0) / ch) / 2
    bx, by, bw, bh = boxes[0]
    a = (x0 + bx * s, y0 + by * s)
    b = (x0 + (bx + bw) * s, y0 + (by + bh) * s)
    drag(pg, a, b)
    W = b[0] - a[0]
    pitch0 = W + 8  # the copies are placed 8 screen px apart
    cur = [a[0] + k * pitch0 + W / 2 for k in range(len(boxes))]
    yc = (a[1] + b[1]) / 2
    tgt = [x0 + (x + w / 2) * s for (x, y, w, h) in boxes]
    tgy = [y0 + (y + h / 2) * s for (x, y, w, h) in boxes]
    order = list(range(1, len(boxes)))
    if len(boxes) > 2 and (tgt[-1] - tgt[0]) > (cur[-1] - cur[0]):
        order = order[::-1]
    for k in order:
        if abs(cur[k] - tgt[k]) > 0.6 or abs(yc - tgy[k]) > 0.6:
            drag(pg, (cur[k], yc), (tgt[k], tgy[k]))
    if log:
        log(f"Click 'Clear & Redraw', drag the first box round lane 1, then drag each of the other {len(boxes)-1} boxes onto its lane",
            "AI Auto Box did not give one box per lane, so boxes are drawn by hand", time.time() - t)
    return s


def calibrate_editor(pg, orig, y_guess):
    """Locate the cropped strip shown in the editor in original-image pixels.
    orig: 2-D array of the original image.  Returns (x0s, y0s, s, crop_x0, crop_y0, cw, ch)."""
    W = orig.shape[1]
    for _ in range(20):
        cv = pg.locator(".ant-modal canvas").last.bounding_box()
        clip = {"x": cv["x"], "y": cv["y"], "width": cv["width"], "height": cv["height"]}
        png = pg.screenshot(clip=clip)
        r = image_rect(pg, clip, bg=(255, 255, 255))
        # the tool draws the strip centred at 80 % of the canvas width; light (inverted)
        # strips are almost white, so check the found width and fall back to the geometry
        gx0, gx1 = cv["x"] + 0.1 * cv["width"], cv["x"] + 0.9 * cv["width"]
        if r is None or abs(r[0] - gx0) > 3 or abs(r[2] - gx1) > 3:
            g = np.asarray(Image.open(io.BytesIO(png)).convert("L")).astype(float)
            band = g[:, int(0.15 * g.shape[1]):int(0.85 * g.shape[1])].mean(axis=1)
            run = longest_run(band < 253.5)
            r = None if run is None else (gx0, cv["y"] + run[0], gx1, cv["y"] + run[1])
        if r:
            break
        pg.wait_for_timeout(500)
    x0s, y0s, x1s, y1s = r
    a = np.asarray(Image.open(io.BytesIO(pg.screenshot(clip={"x": x0s, "y": y0s, "width": x1s - x0s, "height": y1s - y0s}))).convert("L")).astype(float)
    s = (x1s - x0s) / W
    ch = int(round((y1s - y0s) / s))
    # display rows resampled to image rows
    disp = np.interp(np.arange(ch) * s + s / 2, np.arange(a.shape[0]) + 0.5, a.mean(axis=1))
    prof = orig.astype(float).mean(axis=1)
    best = None
    for y0 in range(max(0, y_guess - 40), min(orig.shape[0] - ch, y_guess + 40) + 1):
        seg = prof[y0:y0 + ch]
        if seg.std() == 0 or disp.std() == 0:
            continue
        c = abs(np.corrcoef(seg, disp)[0, 1])  # abs: the display may be inverted
        if best is None or c > best[0]:
            best = (c, y0)
    # check the x mapping too: displayed column profile vs the original's, full width assumed
    dcol = a.mean(axis=0)
    xs = (np.arange(len(dcol)) + 0.5) / s
    ocol = np.interp(xs, np.arange(W), orig[best[1]:best[1] + ch].astype(float).mean(axis=0))
    corr_x = abs(np.corrcoef(ocol, dcol)[0, 1]) if ocol.std() and dcol.std() else float("nan")
    return dict(x0s=x0s, y0s=y0s, s=s, crop_y0=best[1], corr=best[0], corr_x=corr_x, cw=W, ch=ch)


def green_boxes(pg, yc, x_lo, x_hi):
    """Current box x-extents along screen row yc, from the green box fill/outline."""
    clip = {"x": x_lo - 20, "y": yc - 1, "width": x_hi - x_lo + 40, "height": 3}
    a = np.asarray(Image.open(io.BytesIO(pg.screenshot(clip=clip))).convert("RGB")).astype(int)[1]
    g = (a[:, 1] - np.maximum(a[:, 0], a[:, 2])) > 25
    runs, start = [], None
    for i, v in enumerate(list(g) + [False]):
        if v and start is None:
            start = i
        elif not v and start is not None:
            if i - start >= 4:
                runs.append((clip["x"] + start, clip["x"] + i))
            start = None
    return runs


def place_boxes(pg, cal, boxes, log=None):
    """Manual draw: boxes in ORIGINAL image pixels (x,y,w,h), left to right."""
    t = time.time()
    s, x0s, y0s, cy0 = cal["s"], cal["x0s"], cal["y0s"], cal["crop_y0"]
    def scr(x, y):
        return (x0s + x * s, y0s + (y - cy0) * s)
    bx, by, bw, bh = boxes[0]
    a = scr(bx, by)
    b = scr(bx + bw, by + bh)
    drag(pg, a, b)
    pg.mouse.click(x0s - 30, y0s - 30)  # deselect
    pg.wait_for_timeout(300)
    yc = (a[1] + b[1]) / 2
    tgt = [scr(x + w / 2, y + h / 2) for (x, y, w, h) in boxes]
    n = len(boxes)
    drags = 0
    for _ in range(3 * n):
        cur = green_boxes(pg, yc, x0s, x0s + cal["cw"] * s)
        cur = [((l + r) / 2, l, r) for (l, r) in cur]
        if len(cur) != n:
            break
        bad = [k for k in range(n) if abs(cur[k][0] - tgt[k][0]) > 0.7]
        if not bad:
            break
        half = (b[0] - a[0]) / 2
        moved = False
        for k in bad:
            lo, hi = tgt[k][0] - half, tgt[k][0] + half
            if all(j == k or hi + 1 < cur[j][1] or lo - 1 > cur[j][2] for j in range(n)):
                drag(pg, (cur[k][0], yc), (tgt[k][0], yc))
                pg.mouse.click(x0s - 30, y0s - 30)
                pg.wait_for_timeout(250)
                drags += 1
                moved = True
                break
        if not moved:
            break
    final = green_boxes(pg, yc, x0s, x0s + cal["cw"] * s)
    err = [((l + r) / 2 - tgt[k][0]) / s for k, (l, r) in enumerate(final)] if len(final) == n else None
    return dict(time=time.time() - t, drags=drags, n_boxes=len(final), centre_err_px=err)


def manual_fallback(pg, orig, row_boxes, crop_y0, n):
    """Clear & Redraw, draw lane 1 at row_boxes[0], set the spacing slider to the lanes' mean pitch.
    Returns (centre errors in image px, slider key presses, calibration)."""
    pg.get_by_role("button", name="Clear & Redraw").click()
    wait_quiet(pg)
    cal = calibrate_editor(pg, orig, crop_y0)
    s = cal["s"]

    def scr(x, y):
        return (cal["x0s"] + x * s, cal["y0s"] + (y - cal["crop_y0"]) * s)
    bx, by, bw, bh = row_boxes[0]
    centres = [x + ww / 2 for (x, y, ww, hh) in row_boxes]
    if n > 1:
        pitch_img = (centres[-1] - centres[0]) / (n - 1)
        if bw > 0.9 * pitch_img:  # the tool forbids touching/overlapping boxes: draw lane 1 a bit narrower
            c = bx + bw / 2
            bw = 0.9 * pitch_img
            bx = c - bw / 2
    a, b = scr(bx, by), scr(bx + bw, by + bh)
    drag(pg, a, b)
    yc = (a[1] + b[1]) / 2
    tgt = [scr(cx, 0)[0] for cx in centres]
    want = (tgt[-1] - tgt[0]) / (n - 1) if n > 1 else 0
    presses = 0
    if n > 1:
        h = pg.locator(".ant-modal .ant-slider-handle").last
        h.focus()

        def pitch_err():
            g = green_boxes(pg, yc, cal["x0s"], cal["x0s"] + cal["cw"] * s)
            if len(g) != n:
                return None
            c = [(l + r) / 2 for (l, r) in g]
            return (c[-1] - c[0]) / (n - 1) - want

        def press(k):
            nonlocal presses
            pg.keyboard.press(k); presses += 1; pg.wait_for_timeout(150)
        # sync the copies with the slider value
        press("ArrowRight"); press("ArrowLeft")
        d = pitch_err()
        if d is None:            # copies touch: widen until they separate
            for _ in range(30):
                press("ArrowRight"); d = pitch_err()
                if d is not None:
                    break
        if d is not None and abs(d) >= 0.5:
            key = "ArrowLeft" if d > 0 else "ArrowRight"
            back = "ArrowRight" if key == "ArrowLeft" else "ArrowLeft"
            prev = d
            for _ in range(120):
                if h.get_attribute("aria-valuenow") == h.get_attribute("aria-valuemin") and key == "ArrowLeft":
                    break
                press(key)
                d = pitch_err()
                if d is None:      # boxes merged at minimum gap
                    press(back)
                    break
                if (d > 0) != (prev > 0):
                    if abs(prev) < abs(d):
                        press(back)
                    break
                prev = d
    g = green_boxes(pg, yc, cal["x0s"], cal["x0s"] + cal["cw"] * s)
    err = [round(((l + r) / 2 - tgt[k]) / s, 1) for k, (l, r) in enumerate(g)] if len(g) == n else f"{len(g)} boxes"
    return err, presses, cal
