"""Export Display TIFFs of v1.1.0, through the window: what the files hold."""
import json, logging, os, sys, time
from pathlib import Path
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(sys.argv[1]); scans = Path(sys.argv[2]); out = Path(sys.argv[3])
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)
import pandas as pd
from PySide6.QtWidgets import QApplication, QFileDialog
import batch
from config.settings import APP_NAME, VERSION
from core.image_transform import ImageTransformParams
from gui import theming
from gui.main_window import MainWindow
from gui.theme import APP_STYLESHEET
from utils.logger import set_console_level

app = QApplication.instance() or QApplication([sys.argv[0]])
app.setApplicationName(APP_NAME); app.setApplicationVersion(VERSION)
theming.install(APP_STYLESHEET); set_console_level(logging.WARNING)
MainWindow.ask_before_discarding = False
print("app version", VERSION)
NET = "Band intensity (net volume)"
lines = []; notes = {}
with batch._QuietBoxes() as boxes:
    window = MainWindow(); window._persistence.write_config = lambda _p: None
    window._persistence.remember_tiff_export_dir = lambda _p: None
    window.resize(1300, 850); window.show()
    runner = batch.BatchRunner(app, window, boxes)
    for path in sorted(scans.glob("*.scn")):
        problem = runner._open_image(path)
        runner._settle()
        for record in window._quant_session.records():
            lines.append({"image": path.stem, "row": record["Row"], "x": record["Box x"], "y": record["Box y"],
                          "w": record["Box width"], "h": record["Box height"], "value": record[NET],
                          "seen": record.get("Band seen")})
        index = window._loaded_slot_indices()[0]
        canvas = window._image_panels[index].canvas
        opened = canvas.get_image_transform_params()
        # 1. the export as the blot opens
        first = out / "as_opened"; first.mkdir(parents=True, exist_ok=True)
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(first))
        window._export_all_tiffs()
        # 2. after Image Transform in the app: High halved
        window._apply_image_transform_params(ImageTransformParams(
            low=opened.low, high=max(opened.low + 1, (opened.low + opened.high) // 2), gamma=opened.gamma, inverted=opened.inverted))
        runner._pump(0.05)
        second = out / "after_image_transform"; second.mkdir(parents=True, exist_ok=True)
        QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: str(second))
        window._export_all_tiffs()
        notes[path.stem] = {"opened": [opened.low, opened.high, opened.gamma, opened.inverted], "messages": boxes.take()}
        print(path.stem, problem, len(window._converted_documents), flush=True)
    window._close_experiment(); window.close()
pd.DataFrame(lines).to_csv(out / "app_scn_boxes.csv", index=False)
json.dump(notes, open(out / "notes.json", "w"), indent=1)
