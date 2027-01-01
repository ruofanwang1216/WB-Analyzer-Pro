"""Drive the real window of the app: open a blot, drag a region, read the boxes.

The same steps as the batch run (``batch.py``, ``BatchRunner._open_image``) up to the
import; then, in place of the whole-image Detect Band, a region is handed to
``MainWindow._on_quant_region_drawn`` exactly as the canvas hands over a region the
user dragged.  Nothing in the app is changed.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

NET = "Band intensity (net volume)"


class AppWindow:
    def __init__(self) -> None:
        import logging

        from PySide6.QtWidgets import QApplication

        from batch import BatchRunner, _QuietBoxes
        from gui.main_window import MainWindow
        from utils.logger import set_console_level

        set_console_level(logging.WARNING)
        logging.disable(logging.CRITICAL)
        self.app = QApplication.instance() or QApplication([])
        MainWindow.ask_before_discarding = False
        self._quiet = _QuietBoxes().__enter__()
        self.window = MainWindow()
        self.window._persistence.write_config = lambda _payload: None
        self.window.resize(1300, 850)
        self.window.show()
        self.runner = BatchRunner(self.app, self.window, self._quiet)
        self.index: int | None = None

    def open(self, path: Path) -> None:
        window = self.window
        window._close_experiment()
        window._set_background_method("profile", measure=False)
        window._open_quantify_workspace()
        window._import_paths([str(path)])
        if not self.runner._wait(lambda: self.runner._images_ready(1)):
            raise RuntimeError(f"could not open {path}")
        self.runner._pump()
        self.index = window._loaded_slot_indices()[0]
        window._set_active_slot(self.index)

    def settle(self) -> None:
        """Measure boxes still waiting for the measure timer (as ``BatchRunner._settle``,
        without its pauses: nothing here runs in another thread)."""
        window = self.window
        self.app.processEvents()
        if window._quant_dirty_slots:
            window._quant_measure_timer.stop()
            window._quant_measure_dirty_slots()
        self.app.processEvents()

    def clear(self) -> None:
        """Clear boxes, and forget undo steps and any typed lane count."""
        window = self.window
        window._clear_quant_boxes()
        state = window._quant_state(self.index)
        state["lanes_typed"] = False
        state["lanes_chosen"] = False
        window._quant_lanes_typed_unplaced = False
        window._quant_forget_undo(self.index)
        self.settle()

    def type_lanes(self, count: int) -> None:
        """Type a lane count in the Lanes field (the regions on the image are placed again)."""
        self.window.param_panel.set_lane_count_quietly(int(count))
        self.window._on_quant_lane_count_changed()
        self.settle()

    def drag(self, x0: float, y0: float, x1: float, y1: float) -> None:
        from PySide6.QtCore import QRectF

        self.window._on_quant_region_drawn(self.index, QRectF(x0, y0, x1 - x0, y1 - y0))
        self.settle()

    def boxes(self) -> list[dict]:
        """The measured boxes on the image: row, x, y, width, height, band intensity."""
        out = []
        for record in self.window._quant_session.records():
            out.append({
                "row": int(record.get("Row") or 0),
                "x": float(record["Box x"]), "y": float(record["Box y"]),
                "w": float(record["Box width"]), "h": float(record["Box height"]),
                "net": float(record[NET]) if record.get(NET) not in (None, "") else float("nan"),
                "lanes_from": self.window._quant_state(self.index).get("lanes_from"),
            })
        return out


if __name__ == "__main__":
    win = AppWindow()
    win.open(Path(sys.argv[1]))
    x0, y0, x1, y1 = map(float, sys.argv[2:6])
    start = time.perf_counter()
    for _ in range(5):
        win.clear()
        win.drag(x0, y0, x1, y1)
    print(f"{(time.perf_counter() - start) / 5:.3f} s per region")
    for box in win.boxes():
        print(box)
    print(win.window._quant_session.records()[0].keys())
