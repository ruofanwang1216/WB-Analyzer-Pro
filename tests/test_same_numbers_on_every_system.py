"""The same blots must give the same boxes and the same numbers on every system.

The Tests workflow runs this on Linux, Windows and macOS.  Four blots go
through the steps a user takes (import, for one of them Straighten, then
Detect Band) and every box and every number of the "Band measurements" sheet
is compared with the values stored in ``tests/data/same_numbers.json``:

* the two example blots that come with the app (8-bit, dark bands on white);
* a made-up 16-bit blot (bright bands on a dark, sloped, noisy ground);
* the same kind of blot loaded 3 degrees tilted, after Straighten.

Whole numbers, words and box positions must be equal.  The other numbers are
kept to three decimals; they may differ by one in the last of them (the last
digits of a sum depend on the processor).  Anything more is a difference a
user would see.

When a change to the measuring code moves numbers on purpose, this test
fails.  After the change has been checked on the raw samples, store the new
values with::

    QT_QPA_PLATFORM=offscreen python tests/test_same_numbers_on_every_system.py --store

and say in the commit which numbers moved.  The two made-up blots are files
(``--make-blots`` wrote them once) so that every system reads the same pixels.
"""
from __future__ import annotations

import json
import math
import platform
import sys
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:               # run as a script, for --store
    sys.path.insert(0, str(ROOT))
if str(ROOT / "tests") not in sys.path:
    sys.path.insert(0, str(ROOT / "tests"))

from PySide6.QtWidgets import QApplication  # noqa: E402

from gui.main_window import MainWindow  # noqa: E402

DATA = ROOT / "tests" / "data"
STORED = DATA / "same_numbers.json"
EXAMPLES = ROOT / "assets" / "tutorial"

#: name of the case: (file, Straighten before Detect Band)
CASES: dict[str, tuple[Path, bool]] = {
    "example target protein": (EXAMPLES / "tutorial_target_protein.tif", False),
    "example loading control": (EXAMPLES / "tutorial_loading_control.tif", False),
    "made-up 16-bit": (DATA / "made_up_16bit.tif", False),
    "made-up 16-bit, tilted, after Straighten": (DATA / "made_up_16bit_tilted.tif", True),
}

#: The columns of the "Band measurements" sheet that are stored and compared.
COLUMNS = (
    "Row", "Role", "Lane", "Box x", "Box y", "Box width", "Box height",
    "Area (px)", "Mean", "Min", "Max", "Raw volume (IntDen)",
    "Background (per px)", "Background from", "Baseline first row", "Baseline last row",
    "Band intensity (net volume)", "Band intensity low", "Band intensity high",
    "Saturated pixels", "Band seen", "Box cuts band", "Band wider than box",
    "Second band", "Two bands in box",
)
#: Whole numbers, words and the place of a box: equal or different, nothing between.
EXACT = {
    "Row", "Role", "Lane", "Box x", "Box y", "Box width", "Box height", "Area (px)",
    "Min", "Max", "Background from", "Baseline first row", "Baseline last row",
    "Saturated pixels", "Band seen", "Box cuts band", "Band wider than box",
    "Second band", "Two bands in box",
}
LAST_DECIMAL = 0.0015       # values are rounded to three decimals
RELATIVE = 1e-9
ROTATION_DEGREES = 1e-6


def _plain(value):
    """A value as JSON holds it (numpy numbers as Python's own)."""
    if value is None or isinstance(value, (str, bool)):
        return value
    if isinstance(value, (int, np.integer)):
        return int(value)
    number = float(value)
    return int(number) if number.is_integer() and abs(number) < 2 ** 53 else number


def _same(column: str, stored, here) -> bool:
    if stored is None or here is None or isinstance(stored, str) or isinstance(here, str):
        return stored == here
    if column in EXACT:
        return stored == here
    return math.isclose(float(stored), float(here), rel_tol=RELATIVE, abs_tol=LAST_DECIMAL)


class Measurer:
    """The steps of a user on one blot: import, Straighten if asked, Detect Band."""

    def __init__(self, app) -> None:
        self._app = app
        self.windows: list[MainWindow] = []

    def _pump(self, seconds: float = 0.2) -> None:
        end = time.time() + seconds
        while time.time() < end:
            self._app.processEvents()
            time.sleep(0.005)

    def measure(self, path: Path, straighten: bool) -> dict:
        with (
            patch("gui.main_window.AppPersistence.update_config", return_value=None),
            patch("gui.main_window.AppPersistence.read_config", return_value={"ui": {}}),
        ):
            window = MainWindow()
        window._persistence.remember_ui_state = Mock()
        window._persistence.update_config = Mock()
        window.ask_before_discarding = False     # closed with its boxes, without a question
        self.windows.append(window)
        window.resize(1300, 850)
        window.show()
        window._open_quantify_workspace()
        window._import_paths([str(path)])
        deadline = time.time() + 30
        while time.time() < deadline:
            self._app.processEvents()
            loaded = window._loaded_slot_indices()
            if loaded and all(
                window._image_panels[i].canvas.raw_pixels_for_estimation() is not None
                and not window._image_panels[i].canvas.is_loading()
                for i in loaded
            ):
                break
            time.sleep(0.01)
        self._pump()
        index = window._loaded_slot_indices()[0]
        window._set_active_slot(index)
        panel = window._image_panels[index]
        if straighten:
            panel.rotate_btn.click()
            self._pump()
        window.param_panel._auto_lane_btn.click()
        self._pump()
        if window._quant_dirty_slots:
            window._quant_measure_timer.stop()
            window._quant_measure_dirty_slots()
        self._pump(0.05)
        records = window._quant_session.records()
        return {
            "rotation": float(panel.canvas.get_geometry_transform().rotation),
            "boxes": [{column: _plain(record.get(column)) for column in COLUMNS} for record in records],
        }

    def close(self) -> None:
        for window in self.windows:
            window.close()
        self.windows.clear()


def differences(name: str, stored: dict, here: dict) -> list[str]:
    """What differs between the stored values of a blot and those measured here, in words."""
    out: list[str] = []
    if abs(float(stored["rotation"]) - float(here["rotation"])) > ROTATION_DEGREES:
        out.append(f"{name}: turned by {here['rotation']!r} degrees here, {stored['rotation']!r} stored")
    if len(stored["boxes"]) != len(here["boxes"]):
        out.append(f"{name}: {len(here['boxes'])} boxes here, {len(stored['boxes'])} stored")
    for number, (was, now) in enumerate(zip(stored["boxes"], here["boxes"]), start=1):
        for column in COLUMNS:
            if not _same(column, was.get(column), now.get(column)):
                out.append(
                    f"{name} #{number} {column}: {now.get(column)!r} here, {was.get(column)!r} stored"
                )
    return out


class SameNumbersOnEverySystemTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._app = QApplication.instance() or QApplication([])
        cls.stored = json.loads(STORED.read_text(encoding="utf-8"))

    def setUp(self) -> None:
        self.measurer = Measurer(self._app)
        self.addCleanup(self.measurer.close)

    def test_every_blot_has_stored_values_and_is_worth_comparing(self) -> None:
        self.assertEqual(set(self.stored["blots"]), set(CASES))
        boxes = {name: len(blot["boxes"]) for name, blot in self.stored["blots"].items()}
        # Two groups of three bands on each example blot, and two rows of
        # eight lanes on each made-up blot.
        self.assertEqual(boxes["example target protein"], 6)
        self.assertEqual(boxes["example loading control"], 6)
        self.assertEqual(boxes["made-up 16-bit"], 16)
        self.assertEqual(boxes["made-up 16-bit, tilted, after Straighten"], 16)
        tilted = self.stored["blots"]["made-up 16-bit, tilted, after Straighten"]
        self.assertAlmostEqual(abs(tilted["rotation"]), 3.0, delta=0.3)
        for blot in self.stored["blots"].values():
            for box in blot["boxes"]:
                self.assertEqual(box["Band seen"], "yes")
                self.assertGreater(box["Band intensity (net volume)"], 0)

    def test_the_example_blots_measure_as_stored(self) -> None:
        self._compare("example target protein", "example loading control")

    def test_the_16_bit_blot_measures_as_stored(self) -> None:
        self._compare("made-up 16-bit")

    def test_the_tilted_blot_measures_as_stored_after_straighten(self) -> None:
        self._compare("made-up 16-bit, tilted, after Straighten")

    def _compare(self, *names: str) -> None:
        found: list[str] = []
        for name in names:
            path, straighten = CASES[name]
            here = self.measurer.measure(path, straighten)
            found += differences(name, self.stored["blots"][name], here)
        if found:
            shown = "\n".join(found[:40]) + ("" if len(found) <= 40 else f"\n… and {len(found) - 40} more")
            self.fail(
                f"{len(found)} value(s) differ from the stored ones on {platform.system()} "
                f"({platform.machine()}):\n{shown}"
            )

    def test_a_difference_a_user_would_see_is_reported_and_a_last_digit_is_not(self) -> None:
        stored = self.stored["blots"]["made-up 16-bit"]
        nudged = json.loads(json.dumps(stored))
        nudged["boxes"][0]["Band intensity (net volume)"] += 0.001
        nudged["boxes"][0]["Background (per px)"] -= 0.001
        nudged["boxes"][1]["Raw volume (IntDen)"] *= 1 + 1e-12
        self.assertEqual(differences("blot", stored, nudged), [])

        moved = json.loads(json.dumps(stored))
        moved["boxes"][2]["Box y"] += 1
        moved["boxes"][3]["Band intensity (net volume)"] *= 1.0001
        moved["boxes"][4]["Background from"] = "somewhere else"
        moved["rotation"] += 0.01
        told = differences("blot", stored, moved)
        self.assertEqual(len(told), 4)
        self.assertTrue(told[0].startswith("blot: turned by"))
        self.assertTrue(told[1].startswith("blot #3 Box y:"))
        self.assertTrue(told[2].startswith("blot #4 Band intensity (net volume):"))
        self.assertTrue(told[3].startswith("blot #5 Background from:"))
        self.assertEqual(differences("blot", stored, dict(stored, boxes=stored["boxes"][:-1])),
                         ["blot: 15 boxes here, 16 stored"])


# ── Storing the values, making the blots ─────────────────────────────────────

def made_up_blot(tilt_degrees: float = 0.0, seed: int = 11) -> np.ndarray:
    """A 16-bit blot of two rows of eight bands: bright on a dark, sloped, noisy ground."""
    height, width = 170, 330
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float64)
    if tilt_degrees:
        angle = math.radians(tilt_degrees)
        cx, cy = (width - 1) / 2.0, (height - 1) / 2.0
        dx, dy = xx - cx, yy - cy
        xx = cx + dx * math.cos(angle) + dy * math.sin(angle)
        yy = cy - dx * math.sin(angle) + dy * math.cos(angle)
    image = 2600.0 + 1.5 * xx + 2.5 * yy
    centres = [42.0 + 35.0 * lane for lane in range(8)]
    rows = (
        (55.0, 3.4, [9000.0, 14000.0, 21000.0, 30000.0, 38000.0, 26000.0, 12000.0, 5000.0]),
        (115.0, 2.8, [24000.0, 23000.0, 25000.0, 24500.0, 23500.0, 25500.0, 24000.0, 24800.0]),
    )
    for row, band_height, amplitudes in rows:
        for centre, amplitude in zip(centres, amplitudes):
            across = 1.0 / (1.0 + np.exp((np.abs(xx - centre) - 11.0) / 1.3))
            along = np.exp(-0.5 * ((yy - row) / band_height) ** 2)
            image += amplitude * across * along
    image += np.random.default_rng(seed).normal(0.0, 70.0, size=(height, width))
    return np.clip(np.rint(image), 0, 65535).astype(np.uint16)


def _make_blots() -> None:
    from PIL import Image

    DATA.mkdir(parents=True, exist_ok=True)
    for name, tilt in (("made_up_16bit.tif", 0.0), ("made_up_16bit_tilted.tif", 3.0)):
        Image.fromarray(made_up_blot(tilt)).save(DATA / name, compression="tiff_adobe_deflate")
        print(f"wrote {DATA / name}")


def _store() -> None:
    import subprocess

    app = QApplication.instance() or QApplication([])
    measurer = Measurer(app)
    blots = {name: measurer.measure(path, straighten) for name, (path, straighten) in CASES.items()}
    measurer.close()
    try:
        commit = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True, check=True,
        ).stdout.strip()
    except Exception:
        commit = ""
    stored = {
        "about": "Stored by tests/test_same_numbers_on_every_system.py --store. Do not edit by hand.",
        "stored_from": {
            "code_after_commit": commit,
            "system": f"{platform.system()} {platform.machine()}",
            "python": platform.python_version(),
            "numpy": np.__version__,
        },
        "blots": blots,
    }
    STORED.write_text(json.dumps(stored, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    for name, blot in blots.items():
        print(f"{name}: {len(blot['boxes'])} boxes, turned by {blot['rotation']:.3f} degrees")
    print(f"wrote {STORED}")


if __name__ == "__main__":
    if "--make-blots" in sys.argv:
        _make_blots()
    elif "--store" in sys.argv:
        _store()
    else:
        unittest.main()
