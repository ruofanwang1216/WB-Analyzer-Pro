"""Ease-of-use walkthrough in WB Analyzer Pro (the real window, offscreen): target / loading per lane for one blot.

    HOME=<scratch home> QT_QPA_PLATFORM=offscreen python ease_app.py REPO IMAGE EXPORT_DIR SHOTS_DIR MD_PATH REL_PREFIX

Every user action is a real click on the window's own widgets (QTest.mouseClick); the only stand-ins are the
system file dialogs (open file / choose folder), which return the file or folder a user would pick.
Tool time = from the click until the window shows the result (import finished, boxes measured, export written).
"""
import os
import sys
import time
from pathlib import Path

REPO, IMG, EXPORT_DIR, SHOTS, MD, REL = sys.argv[1:7]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from steplog import StepLog  # noqa: E402

sys.path.insert(0, REPO)
os.chdir(REPO)
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import (QAbstractButton, QApplication, QComboBox, QFileDialog,  # noqa: E402
                               QMessageBox, QSpinBox, QTableWidget)

name = Path(IMG).name
t_launch = time.time()
from config.settings import APP_NAME, VERSION  # noqa: E402
from gui import theming  # noqa: E402
from gui.theme import APP_STYLESHEET  # noqa: E402

app = QApplication(sys.argv)
app.setApplicationName(APP_NAME); app.setApplicationVersion(VERSION); app.setOrganizationName("WB-Lab")
theming.install(APP_STYLESHEET)
from gui.main_window import MainWindow  # noqa: E402

w = MainWindow()
w.resize(1440, 900)
w.show()


def pump(ms=100):
    end = time.time() + ms / 1000
    while time.time() < end:
        app.processEvents()
        time.sleep(0.005)


def wait_until(cond, timeout=120):
    t = time.time()
    while time.time() - t < timeout:
        pump(20)
        if cond():
            return time.time() - t
    raise TimeoutError("condition not reached")


class _Shot:
    """StepLog calls .screenshot(path=...); grab the window instead of a browser page."""
    target = None

    def screenshot(self, path, full_page=False):
        (self.target or w).grab().save(path)


shot = _Shot()
pump(300)
launch_s = time.time() - t_launch
L = StepLog(shot, SHOTS, MD, f"WB Analyzer Pro — {name}", REL)


def button(object_name=None, text=None):
    for b in w.findChildren(QAbstractButton):
        if b.isVisible() and (object_name is None or b.objectName() == object_name) and (text is None or b.text() == text):
            return b
    raise LookupError(object_name or text)


def status():
    return w._status_bar.currentMessage()


L.step("page open", "Start the app", "the window opens on Home (Import Images, the two workspaces, Export)", launch_s)

# 1 Import
QFileDialog.getOpenFileNames = staticmethod(lambda *a, **k: ([IMG], ""))
before = status()
t = time.time()
QTest.mouseClick(button("tb_open_btn"), Qt.MouseButton.LeftButton)
wait_until(lambda: "Detect Band" in status() and (w._upload_thread is None or not w._upload_thread.isRunning()))
pump(300)
import_s = time.time() - t
L.step("button click + file choice", f"Click 'Import Images', pick {name}",
       "load the blot; the app opens ① Quantify & Plot by itself and shows the image (status: "
       f"“{status()}”)", import_s)

# 2 Detect Band
t = time.time()
QTest.mouseClick(button("auto_lane_btn"), Qt.MouseButton.LeftButton)
wait_until(lambda: "found and measured" in status() or "no clear band" in status() or "nothing" in status().lower())
detect_s = time.time() - t
pump(300)
lanes = [s.value() for s in w.findChildren(QSpinBox) if s.isVisible() and s.objectName() == "lane_count"]
roles = [c.currentText() for c in w.findChildren(QComboBox)
         if c.isVisible() and [c.itemText(i) for i in range(c.count())] == ["Target", "Loading", "Ignore"]]
L.step("button click", "Click 'Detect Band'",
       f"box and measure every band; status: “{status()}”. Lanes estimated: {lanes[0] if lanes else '?'}; "
       f"roles set by default: {', '.join(f'Row {i + 1} = {r}' for i, r in enumerate(roles))}", detect_s)

table = [t for t in w.findChildren(QTableWidget) if t.isVisible() and t.objectName() == "prism_table"][0]
rows = []
for r in range(table.rowCount()):
    rows.append([table.item(r, c).text() if table.item(r, c) else "" for c in range(table.columnCount())])
hdr = [table.horizontalHeaderItem(c).text() for c in range(table.columnCount())]
ratio = next((r for r in rows if r[1] == "Ratio"), None)
L.step("result", "Data table shows Target, Loading and Ratio (target ÷ loading, relative to the baseline group) per lane",
       "no action needed: the table, the Band rows list and the bar chart fill themselves", None, user=False)

# 3 Export
Path(EXPORT_DIR).mkdir(parents=True, exist_ok=True)
QFileDialog.getExistingDirectory = staticmethod(lambda *a, **k: EXPORT_DIR)
done = {}


def fake_exec(box):
    done["t"] = time.time()
    box.show(); pump(200)
    shot.target = box
    done["text"] = box.text()
    return 0


QMessageBox.exec = fake_exec
t = time.time()
QTest.mouseClick(button("export_btn"), Qt.MouseButton.LeftButton)
wait_until(lambda: "t" in done)
export_s = done["t"] - t
written_now = sorted(p.name for p in Path(EXPORT_DIR).rglob("*") if p.is_file())
L.step("export", "Click 'Export', choose a folder", f"write the export folder ({', '.join(written_now)}); "
       "screenshot: the app's confirmation", export_s)
shot.target = None
box = [b for b in w.findChildren(QMessageBox) if b.isVisible()]
for b in box:
    ok = [x for x in b.buttons() if b.buttonRole(x) == QMessageBox.ButtonRole.AcceptRole]
    QTest.mouseClick(ok[0], Qt.MouseButton.LeftButton)
pump(300)
L.step("button click", "Click 'OK' on the export confirmation", "close the message that lists the files written", None)

L.note("Every action above is a click on the real window; the system file dialogs are replaced by the file / folder a user would pick.")
L.note(f"Data table after Detect Band — header: {hdr}")
for r in rows:
    L.note(f"{r[1] or '·'}: {', '.join(r[2:])}")
written = sorted(p.name for p in Path(EXPORT_DIR).rglob("*") if p.is_file())
L.note(f"Export folder contents: {', '.join(written)}")
L.write(f"Ratio row (target ÷ loading, relative to Group A): {', '.join(ratio[2:]) if ratio else 'none'}")
print(len([s for s in L.steps if s["user"]]), "actions;", f"launch {launch_s:.2f}s import {import_s:.2f}s detect {detect_s:.2f}s export {export_s:.2f}s")
sys.stdout.flush()
os._exit(0)
