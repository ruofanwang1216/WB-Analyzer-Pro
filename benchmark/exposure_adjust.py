"""Does a changed exposure (display window) change the band numbers?  The app against ImageJ.

    python benchmark/exposure_adjust.py WORK --ij /path/to/ij.jar [--scn FOLDER_OF_SCN] [--out RESULTS]

(run from the repository root with the Python that runs the app; Java and, on a
machine without a screen, ``xvfb-run``; a step that finds its file in WORK is skipped)

1. The blots: the ten made-up blots of ``make_synthetic.py`` (known amounts) and,
   with ``--scn``, the raw scans, also written as 16-bit TIFFs for ImageJ.
2. Display windows per blot (``settings.csv``): for a raw scan the window it was
   saved with in Image Lab; and eight set from its own pixels: Auto Scale, a window twice as wide, High lowered to 50 / 25 / 10 % of the way from
   the membrane to the brightest bands, Low raised to the membrane and a little
   above it; and Gamma 0.5 and 2.
3. The app, through its window as in ``--batch``: Detect Band at the view the blot
   opens with, then every setting put on with Image Transform and the same boxes
   measured again ("after"); and the blot opened anew, the setting put on first and
   Detect Band clicked then ("before").
4. ImageJ 1.54p on the same boxes (``exposure_adjust.ijm``): the window only, the
   window and Apply, the window and Image > Type > 8-bit, Process > Math > Gamma.
5. Tables: how far the ratio of each band to the strongest band of its band row
   moves (``changes.csv``, ``summary.csv``), and on the made-up blots the error
   against the known amounts (``truth_error.csv``).
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "benchmark"))

NET = "Band intensity (net volume)"
SETTINGS = {
    "none": "as opened",
    "saved": "the window the scan was saved with in Image Lab",
    "auto": "Auto Scale (0.1 % darkest / brightest)",
    "wider": "window twice as wide (darker, nothing clipped)",
    "high50": "High at 50 % of membrane-to-brightest",
    "high25": "High at 25 %",
    "high10": "High at 10 %",
    "low_bg": "Low at the membrane level",
    "low_bg5": "Low 5 % above the membrane",
    "gamma0.5": "Gamma 0.5",
    "gamma2": "Gamma 2",
}
IMAGEJ_WAYS = {
    "gel_dips": "Analyze > Gels, baseline by hand from dip to dip",
    "box_minus_bg": "box minus an equal box on empty membrane",
    "rb50": "rolling ball 50, then the box",
}


def settings_of(pixels: np.ndarray, saved: tuple[int, int] | None = None) -> list[dict]:
    """The display windows tried on one blot (bands bright, 16-bit).

    ``saved``: Low and High the scan was saved with in Image Lab (its Gamma is left
    out: 1 in 23 of the 24 samples).
    """
    from core.image_transform import auto_scale_range_16

    lowest, highest = int(pixels.min()), int(pixels.max())
    membrane = float(np.median(pixels))
    top = float(np.percentile(pixels, 99.9))
    span = max(1.0, top - membrane)
    auto_low, auto_high = auto_scale_range_16(pixels)
    lines = [
        ("none", lowest, highest, 1.0),
        ("auto", auto_low, auto_high, 1.0),
        ("wider", lowest, max(highest, min(65535, round(membrane + 2 * span))), 1.0),
        ("high50", lowest, round(membrane + 0.50 * span), 1.0),
        ("high25", lowest, round(membrane + 0.25 * span), 1.0),
        ("high10", lowest, round(membrane + 0.10 * span), 1.0),
        ("low_bg", round(membrane), highest, 1.0),
        ("low_bg5", round(membrane + 0.05 * span), highest, 1.0),
        ("gamma0.5", lowest, highest, 0.5),
        ("gamma2", lowest, highest, 2.0),
    ]
    if saved is not None:
        lines.insert(1, ("saved", saved[0], saved[1], 1.0))
    return [{"setting": name, "low": int(low), "high": int(max(high, low + 1)), "gamma": gamma}
            for name, low, high, gamma in lines]


def saved_windows(scans: Path) -> dict[str, tuple[int, int]]:
    """Low and High each .scn was saved with in Image Lab (what the app opens it with)."""
    import io

    sys.path.insert(0, str(ROOT / "vendor" / "wb_tiff_exporter"))
    from scn_parser import inspect_scn_file

    from core.image_transform import embedded_display_settings

    found = {}
    for scn in sorted(scans.glob("*.scn")):
        with Image.open(io.BytesIO(inspect_scn_file(scn).candidates[0].data)) as image:
            kept = embedded_display_settings(image)
        if kept is not None:
            found[scn.stem] = (kept.low, kept.high)
    return found


# ── The app ──────────────────────────────────────────────────────────────────

def run_app(files: list[Path], settings: pd.DataFrame, out: Path) -> pd.DataFrame:
    """Band intensities of every blot at every display setting, through the window."""
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import logging

    from PySide6.QtWidgets import QApplication

    import batch
    from config.settings import APP_NAME, VERSION
    from core.image_transform import ImageTransformParams
    from gui import theming
    from gui.main_window import MainWindow
    from gui.theme import APP_STYLESHEET
    from utils.logger import set_console_level

    app = QApplication.instance() or QApplication([sys.argv[0]])
    app.setApplicationName(APP_NAME)
    app.setApplicationVersion(VERSION)
    theming.install(APP_STYLESHEET)
    set_console_level(logging.WARNING)
    MainWindow.ask_before_discarding = False

    class Runner(batch.BatchRunner):
        display = None  # (low, high, gamma) put on before Detect Band

        def put_on(self, low: int, high: int, gamma: float) -> None:
            window = self._window
            canvas = window._image_panels[window._loaded_slot_indices()[0]].canvas
            now = canvas.get_image_transform_params()
            # What the Image Transform window does when its sliders are let go.
            window._apply_image_transform_params(
                ImageTransformParams(low=low, high=high, gamma=gamma, inverted=now.inverted))
            self._pump(0.05)

        def measure_again(self) -> None:
            window = self._window
            window._quant_dirty_slots.add(window._loaded_slot_indices()[0])
            self._settle()

        def _open_image(self, path: Path) -> str | None:
            window = self._window
            window._close_experiment()
            window._set_background_method(self._background, measure=False)
            window._open_quantify_workspace()
            window._import_paths([str(path)])
            if not self._wait(lambda: self._images_ready(1)):
                return "the image could not be opened"
            self._pump()
            window._set_active_slot(window._loaded_slot_indices()[0])
            if self.display is not None:
                self.put_on(*self.display)
            window.param_panel._auto_lane_btn.click()
            self._settle()
            return None

    lines: list[dict] = []

    def keep(image: str, setting: str, mode: str, records: list[dict]) -> None:
        frame = pd.DataFrame(records)
        if frame.empty:
            return
        for row, group in frame.groupby("Row", sort=True):
            for lane, (_index, band) in enumerate(group.sort_values("Box x").iterrows(), start=1):
                lines.append({
                    "image": image, "setting": setting, "mode": mode, "row": int(row), "lane": lane,
                    "x": int(round(band["Box x"])), "y": int(round(band["Box y"])),
                    "w": int(round(band["Box width"])), "h": int(round(band["Box height"])),
                    "value": float(band[NET]) if pd.notna(band[NET]) else np.nan,
                    "seen": str(band.get("Band seen", "")),
                    "saturated": int(band.get("Saturated pixels") or 0),
                })

    with batch._QuietBoxes() as boxes:
        window = MainWindow()
        window._persistence.write_config = lambda _payload: None
        window.resize(1300, 850)
        window.show()
        runner = Runner(app, window, boxes)
        try:
            for number, path in enumerate(files, start=1):
                began = time.monotonic()
                image = path.stem
                mine = settings[settings["image"] == image + ".tif"]
                runner.display = None
                if runner._open_image(path) is not None or not window._quant_session.has_rows():
                    print(f"[{number}/{len(files)}] {image}: nothing boxed", flush=True)
                    continue
                keep(image, "none", "after", window._quant_session.records())
                for line in mine.itertuples():
                    if line.setting == "none":
                        continue
                    runner.put_on(line.low, line.high, line.gamma)
                    runner.measure_again()
                    keep(image, line.setting, "after", window._quant_session.records())
                for line in mine.itertuples():
                    if line.setting == "none":
                        continue
                    runner.display = (line.low, line.high, line.gamma)
                    if runner._open_image(path) is None and window._quant_session.has_rows():
                        keep(image, line.setting, "before", window._quant_session.records())
                print(f"[{number}/{len(files)}] {image}: {time.monotonic() - began:.0f} s", flush=True)
        finally:
            window._close_experiment()
            window.close()
    table = pd.DataFrame(lines)
    table.to_csv(out, index=False)
    return table


# ── ImageJ ───────────────────────────────────────────────────────────────────

def run_imagej(ij_jar: Path, boxes: pd.DataFrame, settings: pd.DataFrame, images: Path, work: Path, name: str) -> pd.DataFrame:
    out = work / f"imagej_{name}.csv"
    if not out.exists():
        listed, wanted = work / f"boxes_{name}.csv", work / f"settings_{name}.csv"
        boxes[["image", "row", "lane", "x", "y", "w", "h"]].to_csv(listed, index=False)
        settings[["image", "setting", "low", "high", "gamma"]].to_csv(wanted, index=False)
        command = ["java", "-jar", str(ij_jar), "-batch", str(Path(__file__).with_name("exposure_adjust.ijm")),
                   f"{listed}|{images}|{wanted}|{out}"]
        if not os.environ.get("DISPLAY") and shutil.which("xvfb-run"):
            command = ["xvfb-run", "-a", *command]
        subprocess.run(command, check=True, timeout=7200, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return pd.read_csv(out)


# ── Tables ───────────────────────────────────────────────────────────────────

def long_table(app: pd.DataFrame, imagej: pd.DataFrame) -> pd.DataFrame:
    """One line per box, tool, way, route and setting: image, row, lane, value."""
    parts = []
    mine = app.rename(columns={"mode": "route"})
    mine["tool"], mine["way"] = "app", "app"
    parts.append(mine[["image", "row", "lane", "tool", "way", "route", "setting", "value"]])
    stems = imagej.assign(image=imagej["image"].str.replace(r"\.tif$", "", regex=True))
    for way in IMAGEJ_WAYS:
        part = stems[["image", "row", "lane", "route", "setting"]].copy()
        part["tool"], part["way"], part["value"] = "ImageJ", way, stems[way]
        parts.append(part)
    table = pd.concat(parts, ignore_index=True)
    # The image as opened stands for "before" of every route.
    return table


def changes(table: pd.DataFrame, app: pd.DataFrame) -> pd.DataFrame:
    """How far each band's ratio to the strongest band of its row moves, in percent.

    The strongest band is the one with the highest band intensity in the app as
    opened: one reference band per row for every tool.  Only boxes in which the
    app saw a band, rows with two or more of them, bands and reference above zero
    as opened.  ``lost``: the band or the reference is zero or below after.
    """
    start = app[(app["setting"] == "none") & (app["mode"] == "after")]
    seen = start[(start["seen"].str.lower() == "yes") & (start["value"] > 0)]
    lines = []
    for (image, row), bands in seen.groupby(["image", "row"]):
        if len(bands) < 2:
            continue
        reference = int(bands.loc[bands["value"].idxmax(), "lane"])
        for lane in bands["lane"]:
            if lane != reference:
                lines.append({"image": image, "row": row, "lane": int(lane), "reference": reference})
    wanted = pd.DataFrame(lines)
    keys = ["image", "row", "tool", "way"]
    before = table[table["setting"] == "none"].drop(columns=["setting", "route"])
    # the app's "none" was measured once; ImageJ's route is "none"
    before = before.drop_duplicates(keys + ["lane"])
    after = table[table["setting"] != "none"]
    out = []
    for (tool, way), group in after.groupby(["tool", "way"]):
        first = before[(before["tool"] == tool) & (before["way"] == way)].set_index(["image", "row", "lane"])["value"]
        for (setting, route), part in group.groupby(["setting", "route"]):
            now = part.set_index(["image", "row", "lane"])["value"]
            frame = wanted.copy()
            frame["tool"], frame["way"], frame["setting"], frame["route"] = tool, way, setting, route
            band = list(zip(frame["image"], frame["row"], frame["lane"]))
            ref = list(zip(frame["image"], frame["row"], frame["reference"]))
            frame["band before"] = first.reindex(band).to_numpy()
            frame["reference before"] = first.reindex(ref).to_numpy()
            frame["band after"] = now.reindex(band).to_numpy()
            frame["reference after"] = now.reindex(ref).to_numpy()
            out.append(frame)
    full = pd.concat(out, ignore_index=True)
    usable = (full["band before"] > 0) & (full["reference before"] > 0)
    full = full[usable & full["band after"].notna() & full["reference after"].notna()].copy()
    full["ratio before"] = full["band before"] / full["reference before"]
    full["lost"] = (full["band after"] <= 0) | (full["reference after"] <= 0)
    full["ratio after"] = np.where(full["lost"], np.nan, full["band after"] / full["reference after"].where(~full["lost"]))
    full["change %"] = (full["ratio after"] / full["ratio before"] - 1) * 100
    return full


def summary(full: pd.DataFrame) -> pd.DataFrame:
    lines = []
    for (tool, way, route, setting), part in full.groupby(["tool", "way", "route", "setting"], sort=False):
        moved = part["change %"].abs()
        # A lost band counts as changed by 100 % in the shares, and is left out of the median.
        counted = moved.fillna(100.0)
        lines.append({
            "tool": tool, "way": way, "route": route, "setting": setting, "bands": len(part),
            "median |change| %": round(float(counted.median()), 2),
            "90th percentile %": round(float(counted.quantile(0.9)), 2),
            "largest %": round(float(moved.max()), 2) if moved.notna().any() else np.nan,
            "changed by more than 10 %, share %": round(float((counted > 10).mean() * 100), 1),
            "changed by more than 1 %, share %": round(float((counted > 1).mean() * 100), 1),
            "band lost, share %": round(float(part["lost"].mean() * 100), 1),
        })
    table = pd.DataFrame(lines)
    order = {name: place for place, name in enumerate(SETTINGS)}
    table["_s"] = table["setting"].map(order)
    return table.sort_values(["tool", "way", "route", "_s"]).drop(columns="_s").reset_index(drop=True)


def truth_error(table: pd.DataFrame, app: pd.DataFrame, truth: pd.DataFrame) -> pd.DataFrame:
    """Made-up blots: error of target / loading against lane 1, in percent, at every setting."""
    from three_ways import ratio_errors

    start = app[(app["setting"] == "none") & (app["mode"] == "after") & (app["row"] <= 2)].copy()
    start["name"] = start["row"].map({1: "Target", 2: "Loading"})
    lanes = []
    for line in start.itertuples():
        bands = truth[(truth["image"] == line.image) & (truth["row"] == line.name)]
        lanes.append(int(bands.iloc[(bands["cx"] - (line.x + line.w / 2)).abs().argmin()]["lane"]))
    start["true lane"] = lanes
    place = start[["image", "row", "lane", "name", "true lane"]]
    known = truth.rename(columns={"row": "name", "true_signal": "true", "lane": "true lane"})[["image", "name", "true lane", "true"]]
    lines = []
    for (tool, way, route, setting), part in table.groupby(["tool", "way", "route", "setting"], sort=False):
        part = part.merge(place, on=["image", "row", "lane"]).merge(known, on=["image", "name", "true lane"], how="right")
        part = part.drop(columns="lane").rename(columns={"true lane": "lane"})
        _bands, norm, missing = ratio_errors(part, "value")
        norm = np.array(norm)
        lines.append({"tool": tool, "way": way, "route": route, "setting": setting, "ratios": len(norm),
                      "median error %": round(float(np.median(norm)), 2), "mean error %": round(float(np.mean(norm)), 2),
                      "90th percentile %": round(float(np.quantile(norm, 0.9)), 2), "bands without a value": missing})
    out = pd.DataFrame(lines)
    order = {name: place for place, name in enumerate(SETTINGS)}
    out["_s"] = out["setting"].map(order)
    return out.sort_values(["tool", "way", "route", "_s"]).drop(columns="_s").reset_index(drop=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("work", type=Path)
    parser.add_argument("--ij", type=Path, required=True)
    parser.add_argument("--scn", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=ROOT / "benchmark" / "results" / "exposure_adjust")
    given = parser.parse_args()
    work = given.work
    work.mkdir(parents=True, exist_ok=True)
    given.out.mkdir(parents=True, exist_ok=True)

    sets: dict[str, tuple[Path, list[Path]]] = {}
    made = work / "syn"
    if not (made / "truth.csv").exists():
        subprocess.run([sys.executable, "benchmark/make_synthetic.py", str(made), "0"], cwd=ROOT, check=True)
    sets["made_up"] = (made, sorted(made.glob("*.tif")))
    if given.scn:
        raw = work / "raw_tif"
        if not (raw / "pixels.csv").exists():
            subprocess.run([sys.executable, "benchmark/export_raw_tifs.py", str(given.scn), str(raw)],
                           cwd=ROOT, check=True, stdout=subprocess.DEVNULL)
        sets["raw_scans"] = (raw, sorted(given.scn.glob("*.scn")))

    for name, (tifs, files) in sets.items():
        listed = work / f"settings_all_{name}.csv"
        if not listed.exists():
            lines = []
            saved = saved_windows(given.scn) if name == "raw_scans" else {}
            for tif in sorted(tifs.glob("*.tif")):
                for line in settings_of(np.array(Image.open(tif)), saved.get(tif.stem)):
                    lines.append({"image": tif.name, **line})
            pd.DataFrame(lines).to_csv(listed, index=False)
        settings = pd.read_csv(listed)
        app_file = work / f"app_{name}.csv"
        app = pd.read_csv(app_file) if app_file.exists() else run_app(files, settings, app_file)
        start = app[(app["setting"] == "none") & (app["mode"] == "after")].copy()
        start["image"] = start["image"] + ".tif"
        measured = run_imagej(given.ij, start, settings[settings["image"].isin(start["image"])], tifs, work, name)
        table = long_table(app, measured)
        full = changes(table, app)
        folder = given.out / name
        folder.mkdir(exist_ok=True)
        settings.to_csv(folder / "settings.csv", index=False)
        app.to_csv(folder / "app.csv", index=False)
        measured.to_csv(folder / "imagej.csv", index=False)
        full.to_csv(folder / "changes.csv", index=False)
        summary(full).to_csv(folder / "summary.csv", index=False)
        if name == "made_up":
            truth_error(table, app, pd.read_csv(made / "truth.csv")).to_csv(folder / "truth_error.csv", index=False)
        print(f"{name}: {start['image'].nunique()} blots, {len(start)} boxes, tables in {folder}", flush=True)


if __name__ == "__main__":
    main()
