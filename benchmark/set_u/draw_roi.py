"""Set U ROI drawing tool (third run: regions drawn by the user).

For every band row marked in the locked truth, the user drags one rectangle
round that row, as she would drag a region in WB Analyzer Pro before pressing
Detect Band.  The tool shows the raw scan and her own locked marks only:
nothing from WB Analyzer Pro is shown (no Detect Band, no boxes, no result of
an earlier run).  The marks files are read and never written.

The scan is shown levelled, as in the application: the angle is the one Auto
Straighten of v1.1.0 gives (its own code, frozen copy in _app_v1.1.0/), and the
user may set another angle, as with Rotate > Custom.  Only the rotation of the
application is used; nothing is detected or boxed.

A marked row may be drawn as several regions (two groups of lanes of one row,
far apart or tilted differently): a row is finished when every one of its
marks lies in one of its regions.  Each region may have its own angle (two groups of lanes on one blot can be tilted
differently): the angle on screen when a region is drawn is saved with it.

Saved per scan in rois/Uxx.json: one rectangle per marked row with its
rotation, in pixel edges of the picture levelled by that rotation as the
application lays it out (x0, y0 = left / top edge, x1, y1 = right / bottom
edge), whole pixels.

Run:  python3 draw_roi.py            (set U)
      python3 draw_roi.py --practice (practice scans, not in set U)
"""
from __future__ import annotations

import json
import math
import os
import sys
from pathlib import Path

import numpy as np
from PySide6.QtCore import QEvent, QPointF, QRectF, Qt
from PySide6.QtGui import QAction, QColor, QFont, QImage, QKeySequence, QPainter, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDoubleSpinBox, QGraphicsItem, QGraphicsItemGroup, QGraphicsLineItem,
    QGraphicsPixmapItem, QGraphicsPolygonItem, QGraphicsRectItem, QGraphicsScene, QGraphicsSimpleTextItem, QGraphicsView,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow, QMessageBox, QPushButton,
    QSlider, QSplitter, QVBoxLayout, QWidget,
)

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from mark_bands import COLOURS, load_scn_pixels, now, scan_list, sha256  # noqa: E402
sys.path.insert(0, str(HERE / "_app_v1.1.0"))
from core.auto_straighten import estimate_band_tilt, straightened_geometry  # noqa: E402
from core.image_transform import GeometryTransform, apply_geometry_to_display  # noqa: E402

TOOL_VERSION = "ROI 1.3 (2027-01-02)"
FINER = 3  # the levelled picture is drawn on a grid this many times finer, as the application does


def marks_in(q: dict, row: dict, raw_w: int, raw_h: int) -> set:
    """Indices of the marks of ``row`` inside region ``q``, in the picture turned as for ``q``."""
    if not row["points"]:
        return set()
    pts = GeometryTransform(rotation=q["rotation"]).map_points_to_canvas(
        np.array([[p["x"] + 0.5, p["y"] + 0.5] for p in row["points"]], dtype=float), raw_w, raw_h)
    return {i for i, (x, y) in enumerate(pts) if q["x0"] <= x <= q["x1"] and q["y0"] <= y <= q["y1"]}


class View(QGraphicsView):
    def __init__(self, owner: "Main"):
        super().__init__()
        self.owner = owner
        self.start = None
        self.band = None
        self.setRenderHint(QPainter.Antialiasing, False)
        self.setTransformationAnchor(QGraphicsView.AnchorUnderMouse)
        self.setBackgroundBrush(QColor("#d9d9d9"))
        self.viewport().setCursor(Qt.CrossCursor)

    def wheelEvent(self, e):
        if e.modifiers() & (Qt.ControlModifier | Qt.MetaModifier):
            f = 1.0015 ** e.angleDelta().y()
            self.scale(f, f)
        else:
            super().wheelEvent(e)

    def viewportEvent(self, e):
        if e.type() == QEvent.NativeGesture and e.gestureType() == Qt.ZoomNativeGesture:
            f = 1.0 + e.value()
            self.scale(f, f)
            return True
        return super().viewportEvent(e)

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton and self.owner.can_draw():
            self.start = self.mapToScene(e.position().toPoint())
            pen = QPen(QColor("#00a000"), 1.5, Qt.DashLine)
            pen.setCosmetic(True)
            self.band = QGraphicsRectItem(QRectF(self.start, self.start))
            self.band.setPen(pen)
            self.scene().addItem(self.band)
        else:
            super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self.start is not None and self.band is not None:
            self.band.setRect(QRectF(self.start, self.mapToScene(e.position().toPoint())).normalized())
        else:
            super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.start is not None:
            r = QRectF(self.start, self.mapToScene(e.position().toPoint())).normalized()
            self.start = None
            self.band = None
            self.owner.set_roi(r.left(), r.top(), r.right(), r.bottom())
        else:
            super().mouseReleaseEvent(e)


class Main(QMainWindow):
    def __init__(self, practice: bool):
        super().__init__()
        self.practice = practice
        self.marks_dir = HERE / ("marks_practice" if practice else "marks")
        self.roi_dir = HERE / ("rois_practice" if practice else "rois")
        self.roi_dir.mkdir(exist_ok=True)
        self.locked = (self.roi_dir / "LOCKED.json").exists()
        self.tool_sha = sha256(Path(__file__))
        self.scans = []
        for s in scan_list(practice):
            p = self.marks_dir / f"{s['ID']}.json"
            if not p.exists():
                continue
            m = json.loads(p.read_text(encoding="utf-8"))
            rows = [r for r in m.get("rows", []) if r.get("points")]
            if rows:
                s["marks"] = m
                s["rows"] = sorted(rows, key=lambda r: r["row"])
                self.scans.append(s)
        self.cur = None
        self.data = None
        self.pixels = None
        self.undo: list[str] = []
        self.current_row = None
        self.setWindowTitle(("练习 · " if practice else "") + "Set U 画 ROI" + ("（已锁定，只读）" if self.locked else ""))
        self.resize(1400, 860)
        self._build()
        self.refresh_list()
        first = next((i for i, s in enumerate(self.scans) if not self.complete(s, self.load(s["ID"]))), 0)
        self.scan_box.setCurrentRow(first)

    # ---------- layout ----------
    def _build(self):
        split = QSplitter()
        left = QWidget(); lv = QVBoxLayout(left)
        lv.addWidget(QLabel("Scans（○ 没开始  ◐ 画了一部分  ✓ 每排都画了）"))
        self.scan_box = QListWidget(); self.scan_box.currentRowChanged.connect(self.open_scan)
        lv.addWidget(self.scan_box)
        self.lock_btn = QPushButton("全部画完 → 锁定 ROI"); self.lock_btn.clicked.connect(self.lock_all)
        lv.addWidget(self.lock_btn)
        split.addWidget(left)

        mid = QWidget(); mv = QVBoxLayout(mid)
        self.title = QLabel(); self.title.setWordWrap(True)
        f = QFont(); f.setPointSize(13); f.setBold(True); self.title.setFont(f)
        mv.addWidget(self.title)
        self.scene = QGraphicsScene(); self.view = View(self); self.view.setScene(self.scene)
        mv.addWidget(self.view, 1)
        zr = QHBoxLayout()
        for txt, fn in (("放大 +", lambda: self.view.scale(1.25, 1.25)), ("缩小 −", lambda: self.view.scale(0.8, 0.8)),
                        ("适合窗口", self.fit)):
            b = QPushButton(txt); b.clicked.connect(fn); zr.addWidget(b)
        zr.addWidget(QLabel("  按住左键拖 = 给当前这一排画 ROI（一排分几组就画几个；重新框同一组 = 替换）；这一排的十字都框住后自动跳到下一排；⌘Z = 撤销；⌘+滚轮 或 双指捏合 = 缩放"))
        zr.addStretch(1)
        mv.addLayout(zr)
        split.addWidget(mid)

        right = QWidget(); rv = QVBoxLayout(right)
        rv.addWidget(QLabel("<b>Rows（每一排的十字都要被 ROI 框住；一排分成几组就画几个 ROI）</b>"))
        self.row_box = QListWidget(); self.row_box.currentRowChanged.connect(self.pick_row)
        rv.addWidget(self.row_box)
        self.del_btn = QPushButton("删掉这一排的所有 ROI"); self.del_btn.clicked.connect(self.delete_roi)
        rv.addWidget(self.del_btn)
        self.next_btn = QPushButton("下一张 →"); self.next_btn.clicked.connect(self.next_scan)
        self.next_btn.setStyleSheet("font-weight:bold; padding:8px")
        rv.addWidget(self.next_btn)
        self.saved = QLabel(""); self.saved.setStyleSheet("color:#2f7d32")
        rv.addWidget(self.saved)
        rv.addSpacing(12)
        rv.addWidget(QLabel("<b>Rotate（先把 band 调水平，再画 ROI）</b>"))
        self.angle = QDoubleSpinBox(); self.angle.setRange(-45.0, 45.0); self.angle.setDecimals(2)
        self.angle.setSingleStep(0.1); self.angle.setSuffix(" °"); self.angle.setKeyboardTracking(False)
        self.angle.valueChanged.connect(self.angle_typed); rv.addWidget(self.angle)
        ar = QHBoxLayout()
        b = QPushButton("Auto Straighten"); b.clicked.connect(self.auto_straighten); ar.addWidget(b)
        b = QPushButton("不旋转 (0°)"); b.clicked.connect(lambda: self.set_rotation(0.0, "manual")); ar.addWidget(b)
        rv.addLayout(ar)
        self.angle_note = QLabel(""); self.angle_note.setWordWrap(True); self.angle_note.setStyleSheet("color:#555")
        rv.addWidget(self.angle_note)
        rv.addSpacing(12)
        rv.addWidget(QLabel("<b>显示（只改显示，不改数据）</b>"))
        self.low = QSlider(Qt.Horizontal); self.high = QSlider(Qt.Horizontal)
        for s in (self.low, self.high):
            s.setRange(0, 1000); s.valueChanged.connect(self.redraw_image)
        rv.addWidget(QLabel("Low")); rv.addWidget(self.low)
        rv.addWidget(QLabel("High")); rv.addWidget(self.high)
        rv.addWidget(QLabel("Gamma"))
        self.gamma = QDoubleSpinBox(); self.gamma.setRange(0.2, 5.0); self.gamma.setSingleStep(0.1); self.gamma.setValue(1.0)
        self.gamma.valueChanged.connect(self.redraw_image); rv.addWidget(self.gamma)
        self.invert = QCheckBox("反色"); self.invert.toggled.connect(self.redraw_image); rv.addWidget(self.invert)
        b = QPushButton("Auto（自动对比度）"); b.clicked.connect(self.auto_display); rv.addWidget(b)
        self.show_marks = QCheckBox("显示我标的 band（十字）"); self.show_marks.setChecked(True)
        self.show_marks.toggled.connect(self.draw_all); rv.addWidget(self.show_marks)
        rv.addStretch(1)
        split.addWidget(right)
        split.setSizes([260, 860, 280])
        self.setCentralWidget(split)
        a = QAction(self); a.setShortcut(QKeySequence.Undo); a.triggered.connect(self.do_undo); self.addAction(a)

    # ---------- files ----------
    def path(self, sid: str) -> Path:
        return self.roi_dir / f"{sid}.json"

    def load(self, sid: str) -> dict:
        p = self.path(sid)
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}
        for q in d.get("rois", []):        # files of tool 1.1 had one angle per scan
            q.setdefault("rotation", float(d.get("rotation", 0.0)))
            q.setdefault("rotation_from", d.get("rotation_from", ""))
        return d

    @staticmethod
    def held(scan: dict, data: dict, row: dict) -> set:
        """Indices of the row's marks that lie in one of the row's regions."""
        w, h = int(scan["marks"]["image_width"]), int(scan["marks"]["image_height"])
        out = set()
        for q in data.get("rois", []):
            if q["row"] == row["row"]:
                out |= marks_in(q, row, w, h)
        return out

    @classmethod
    def complete(cls, scan: dict, data: dict) -> bool:
        return all(len(cls.held(scan, data, r)) == len(r["points"]) for r in scan["rows"])

    def save(self):
        if self.locked or self.data is None:
            return
        self.data["last_saved"] = now()
        self.data["rois"].sort(key=lambda r: (r["row"], r["x0"]))
        p = self.path(self.data["id"])
        tmp = p.with_suffix(".json.part")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        self.saved.setText("已自动保存 " + self.data["last_saved"][11:19])
        self.refresh_list(keep=True)

    def refresh_list(self, keep=False):
        row = self.scan_box.currentRow()
        self.scan_box.blockSignals(True)
        self.scan_box.clear()
        n_done = 0
        for s in self.scans:
            d = self.data if (self.data and self.data.get("id") == s["ID"]) else self.load(s["ID"])
            k = sum(len(self.held(s, d, r)) == len(r["points"]) for r in s["rows"])
            if k == len(s["rows"]):
                mark = "✓"; n_done += 1
            else:
                mark = "◐" if d.get("rois") else "○"
            self.scan_box.addItem(QListWidgetItem(f"{mark}  {s['ID']}  {k}/{len(s['rows'])} 排"))
        self.scan_box.setCurrentRow(row if keep else -1)
        self.scan_box.blockSignals(False)
        self.lock_btn.setText(f"全部画完 → 锁定 ROI（{n_done}/{len(self.scans)} 张画完）")
        self.lock_btn.setEnabled(not self.locked)

    # ---------- scans ----------
    def open_scan(self, i: int):
        if i < 0 or i >= len(self.scans):
            return
        s = self.scans[i]
        self.cur = i
        self.undo.clear()
        try:
            actual = sha256(s["path"])
            if actual != s["marks"].get("scan_sha256", actual):
                QMessageBox.warning(self, "文件不一样", f"{s['ID']} 的文件和标记时不一样（sha256 不符）。先别画这张，告诉 Claude。")
            self.pixels, high_dark = load_scn_pixels(s["path"])
        except Exception as exc:
            QMessageBox.critical(self, "打不开", f"{s['ID']}: {exc}")
            return
        d = self.load(s["ID"])
        if not d:
            h, w = self.pixels.shape
            d = {"id": s["ID"], "scan_sha256": actual, "image_width": int(w), "image_height": int(h),
                 "coordinates": "pixel edges of the picture after the rotation, laid out as WB Analyzer Pro 1.1.0 does (GeometryTransform.affine): x0, y0 = left / top edge, x1, y1 = right / bottom edge",
                 "tool_version": TOOL_VERSION, "tool_sha256": self.tool_sha, "started": now(),
                 "last_saved": None, "rois": []}
            d.update(self.auto_angle())
        elif "auto_rotation" not in d and d.get("auto_reliable", True):
            for key, value in self.auto_angle().items():
                if key not in ("rotation", "rotation_from"):
                    d[key] = value
        self.data = d
        self.set_geometry()
        self.current_row = next((r["row"] for r in s["rows"] if len(self.held(s, d, r)) < len(r["points"])), s["rows"][0]["row"])
        self.angle_of_row()
        self.set_geometry()
        self.title.setText(f"{s['ID']}  ·  {s['File']}" + (f"\nfolder: {s['Folder']}" if s.get("Folder") else ""))
        for w in (self.low, self.high, self.gamma, self.invert):
            w.blockSignals(True)
        self.invert.setChecked(high_dark)
        self.gamma.setValue(1.0)
        self._auto_sliders()
        for w in (self.low, self.high, self.gamma, self.invert):
            w.blockSignals(False)
        self.redraw_image()
        self.fit()
        self.refresh_rows()
        self.del_btn.setEnabled(not self.locked)

    def next_scan(self):
        if self.cur is None:
            return
        order = list(range(self.cur + 1, len(self.scans))) + list(range(0, self.cur))
        nxt = next((j for j in order if not self.complete(self.scans[j], self.load(self.scans[j]["ID"]))), None)
        if nxt is None:
            if self.complete(self.scans[self.cur], self.data):
                QMessageBox.information(self, "全部画完", "每一排都画了 ROI。检查一遍后，按左下角「锁定 ROI」。")
            elif self.cur + 1 < len(self.scans):
                self.scan_box.setCurrentRow(self.cur + 1)
        else:
            self.scan_box.setCurrentRow(nxt)

    def fit(self):
        if self.pixels is not None:
            self.view.resetTransform()
            self.view.fitInView(QRectF(0, 0, self.canvas_w, self.canvas_h), Qt.KeepAspectRatio)

    # ---------- rotation ----------
    def auto_angle(self) -> dict:
        """The rotation Auto Straighten of v1.1.0 would set on this scan."""
        est = estimate_band_tilt(self.pixels)
        out = {"auto_tilt": float(est.angle_deg), "auto_confidence": float(est.confidence), "auto_reliable": bool(est.reliable)}
        if est.reliable:
            out.update(rotation=float(straightened_geometry(GeometryTransform(), est.angle_deg).rotation), rotation_from="auto straighten")
            out["auto_rotation"] = out["rotation"]
        else:
            out.update(rotation=0.0, rotation_from="none (auto straighten found no clear bands)")
        return out

    def set_geometry(self):
        h, w = self.pixels.shape
        self.geometry = GeometryTransform(rotation=float(self.data.get("rotation", 0.0))).sanitized()
        _, (self.canvas_w, self.canvas_h) = self.geometry.affine(w, h)
        self.data["canvas_width"], self.data["canvas_height"] = int(self.canvas_w), int(self.canvas_h)
        self.angle.blockSignals(True); self.angle.setValue(self.geometry.rotation); self.angle.blockSignals(False)
        self.angle.setEnabled(not self.locked)
        self.angle_note.setText(f"现在：{self.geometry.rotation:+.2f}°（{self.data.get('rotation_from', '')}）。角度跟着每个 ROI 一起保存：改角度只影响接下来画的 ROI，已经画好的不变。")

    def roi_of(self, row):
        return next((q for q in self.data["rois"] if q["row"] == row), None)

    def angle_of_row(self) -> bool:
        """Show the picture at the angle the current row's region was drawn on."""
        q = self.roi_of(self.current_row)
        if q is None or abs(q["rotation"] - float(self.data.get("rotation", 0.0))) < 1e-9:
            return False
        self.data["rotation"], self.data["rotation_from"] = q["rotation"], q["rotation_from"]
        return True

    def set_rotation(self, value: float, source: str):
        if self.locked or self.data is None:
            return
        value = float(GeometryTransform(rotation=value).sanitized().rotation)
        if abs(value - float(self.data.get("rotation", 0.0))) < 1e-9:
            self.set_geometry()
            return
        self.undo.append(json.dumps(self.data)); del self.undo[:-200]
        self.data["rotation"], self.data["rotation_from"] = value, source
        self.set_geometry()
        self.save(); self.redraw_image(); self.fit(); self.refresh_rows()

    def angle_typed(self, value: float):
        self.set_rotation(value, "manual")

    def auto_straighten(self):
        if self.locked or self.data is None:
            return
        a = self.auto_angle()
        if not a["auto_reliable"]:
            QMessageBox.information(self, "Auto Straighten", "Auto Straighten 在这张图上找不到清楚的 band，没有改角度。可以自己填角度。")
            return
        self.set_rotation(a["rotation"], "auto straighten")

    # ---------- display ----------
    def _auto_sliders(self):
        lo, hi = np.percentile(self.pixels, [0.5, 99.9])
        self._vmin, self._vmax = float(self.pixels.min()), float(self.pixels.max())
        span = max(self._vmax - self._vmin, 1.0)
        self.low.setValue(int(round(1000 * (lo - self._vmin) / span)))
        self.high.setValue(int(round(1000 * (hi - self._vmin) / span)))

    def auto_display(self):
        self.low.blockSignals(True); self.high.blockSignals(True)
        self._auto_sliders()
        self.low.blockSignals(False); self.high.blockSignals(False)
        self.redraw_image()

    def redraw_image(self):
        if self.pixels is None:
            return
        span = max(self._vmax - self._vmin, 1.0)
        lo = self._vmin + span * self.low.value() / 1000
        hi = self._vmin + span * self.high.value() / 1000
        if hi <= lo:
            hi = lo + 1
        v = np.clip((self.pixels.astype(np.float64) - lo) / (hi - lo), 0, 1) ** self.gamma.value()
        if self.invert.isChecked():
            v = 1 - v
        g = np.ascontiguousarray((v * 255).astype(np.uint8))
        self._finer = 1 if self.geometry.is_axis_aligned() else FINER
        g = apply_geometry_to_display(g, self.geometry, scale=self._finer)
        h, w = g.shape
        self._qimg = QImage(g.data, w, h, w, QImage.Format_Grayscale8).copy()
        self.draw_all()

    def draw_all(self):
        if self.pixels is None or self.cur is None:
            return
        self.scene.clear()
        pix = QGraphicsPixmapItem(QPixmap.fromImage(self._qimg))
        pix.setTransformationMode(Qt.FastTransformation)
        pix.setScale(1.0 / self._finer)
        self.scene.addItem(pix)
        self.scene.setSceneRect(QRectF(-20, -10, self.canvas_w + 40, self.canvas_h + 20))
        s = self.scans[self.cur]
        raw_h, raw_w = self.pixels.shape
        if self.show_marks.isChecked():
            for r in s["rows"]:
                col = QColor(COLOURS[(r["row"] - 1) % len(COLOURS)])
                on = r["row"] == self.current_row
                pen = QPen(col, 2 if on else 1); pen.setCosmetic(True)
                for p in r["points"]:
                    cx, cy = self.geometry.map_points_to_canvas(np.array([[p["x"] + 0.5, p["y"] + 0.5]]), raw_w, raw_h)[0]
                    g = QGraphicsItemGroup()
                    arms = ((4, 4), (4, -4)) if p.get("not_visible") else ((5, 0), (0, 5))
                    for dx, dy in arms:
                        ln = QGraphicsLineItem(-dx, -dy, dx, dy); ln.setPen(pen); g.addToGroup(ln)
                    g.setFlag(QGraphicsItem.ItemIgnoresTransformations)
                    g.setOpacity(1.0 if on else 0.45)
                    g.setPos(cx, cy)
                    self.scene.addItem(g)
        for q in self.data["rois"]:
            col = QColor(COLOURS[(q["row"] - 1) % len(COLOURS)])
            pen = QPen(col, 2 if q["row"] == self.current_row else 1.2); pen.setCosmetic(True)
            # a region drawn at another angle is shown where it lies in the picture as now turned
            other = GeometryTransform(rotation=q["rotation"])
            corners = np.array([[q["x0"], q["y0"]], [q["x1"], q["y0"]], [q["x1"], q["y1"]], [q["x0"], q["y1"]]], dtype=float)
            corners = self.geometry.map_points_to_canvas(other.map_points_to_raw(corners, raw_w, raw_h), raw_w, raw_h)
            it = QGraphicsPolygonItem(QPolygonF([QPointF(float(x), float(y)) for x, y in corners]))
            it.setPen(pen)
            self.scene.addItem(it)
            q = dict(q, x0=float(corners[0, 0]), y0=float(corners[0, 1]))
            t = QGraphicsSimpleTextItem(str(q["row"]))
            t.setBrush(col); fnt = QFont(); fnt.setBold(True); fnt.setPointSize(11); t.setFont(fnt)
            t.setFlag(QGraphicsItem.ItemIgnoresTransformations)
            t.setPos(q["x0"], q["y0"])
            t.setTransform(t.transform().translate(-14, -4))
            self.scene.addItem(t)

    # ---------- rows and regions ----------
    def refresh_rows(self):
        s = self.scans[self.cur]
        have = {r["row"]: r for r in self.data["rois"]}
        self.row_box.blockSignals(True)
        self.row_box.clear()
        for r in s["rows"]:
            n = r["row"]
            mine = [q for q in self.data["rois"] if q["row"] == n]
            k = len(self.held(s, self.data, r))
            txt = f"第 {n} 排" + ("  [不确定]" if r.get("uncertain") else "") + \
                  f"   {'✓' if k == len(r['points']) else '…'} 已框 {k}/{len(r['points'])} 条 band，{len(mine)} 个 ROI"
            it = QListWidgetItem(txt); it.setForeground(QColor(COLOURS[(n - 1) % len(COLOURS)]))
            it.setData(Qt.UserRole, n)
            self.row_box.addItem(it)
            if n == self.current_row:
                self.row_box.setCurrentItem(it)
        self.row_box.blockSignals(False)

    def pick_row(self, i):
        it = self.row_box.item(i)
        if it is not None:
            self.current_row = it.data(Qt.UserRole)
            if self.angle_of_row():
                self.set_geometry(); self.redraw_image(); self.refresh_rows()
            else:
                self.set_geometry(); self.refresh_rows(); self.draw_all()

    def can_draw(self) -> bool:
        return not self.locked and self.data is not None and self.current_row is not None

    def set_roi(self, xa, ya, xb, yb):
        if not self.can_draw():
            return
        h, w = self.canvas_h, self.canvas_w
        x0 = max(0, min(w, math.floor(min(xa, xb) + 0.5)))
        x1 = max(0, min(w, math.floor(max(xa, xb) + 0.5)))
        y0 = max(0, min(h, math.floor(min(ya, yb) + 0.5)))
        y1 = max(0, min(h, math.floor(max(ya, yb) + 0.5)))
        if x1 - x0 < 3 or y1 - y0 < 2:      # a click, not a drag
            self.draw_all()
            return
        s = self.scans[self.cur]
        raw_h, raw_w = self.pixels.shape
        row = next(r for r in s["rows"] if r["row"] == self.current_row)
        new = {"row": self.current_row, "x0": x0, "y0": y0, "x1": x1, "y1": y1,
               "rotation": float(self.geometry.rotation), "rotation_from": self.data.get("rotation_from", ""),
               "canvas_width": int(self.canvas_w), "canvas_height": int(self.canvas_h), "t": now()}
        inside = marks_in(new, row, raw_w, raw_h)
        if not inside:
            self.draw_all()
            self.saved.setText(f"这个框里没有第 {self.current_row} 排的十字，没有保存。先在右边选对排，再画。")
            return
        self.undo.append(json.dumps(self.data)); del self.undo[:-200]
        # a region that takes a mark another region of this row already holds replaces that region
        self.data["rois"] = [q for q in self.data["rois"]
                             if q["row"] != self.current_row or not (marks_in(q, row, raw_w, raw_h) & inside)]
        self.data["rois"].append(new)
        if len(self.held(s, self.data, row)) == len(row["points"]):      # this row is finished: on to the next
            todo = [r["row"] for r in s["rows"] if len(self.held(s, self.data, r)) < len(r["points"])]
            later = [n for n in todo if n > self.current_row] or todo
            if later:
                self.current_row = later[0]
        self.save(); self.refresh_rows(); self.draw_all()

    def delete_roi(self):
        if not self.can_draw():
            return
        if any(q["row"] == self.current_row for q in self.data["rois"]):
            self.undo.append(json.dumps(self.data))
            self.data["rois"] = [q for q in self.data["rois"] if q["row"] != self.current_row]
            self.save(); self.refresh_rows(); self.draw_all()

    def do_undo(self):
        if self.locked or not self.undo:
            return
        self.data = json.loads(self.undo.pop())
        self.set_geometry()
        self.save(); self.redraw_image(); self.refresh_rows()

    def lock_all(self):
        if self.locked:
            return
        missing = []
        for s in self.scans:
            d = self.data if (self.data and self.data.get("id") == s["ID"]) else self.load(s["ID"])
            gone = [str(r["row"]) for r in s["rows"] if len(self.held(s, d, r)) < len(r["points"])]
            if gone:
                missing.append(f"{s['ID']}（第 {'、'.join(gone)} 排）")
        if missing:
            QMessageBox.information(self, "还不能锁定", "这些排还有十字没被 ROI 框住：\n" + "\n".join(missing) + "\n\n每一排的十字都框住再锁定。")
            return
        if QMessageBox.question(self, "锁定 ROI", "锁定以后就不能再改了，之后 Claude 才会用 v1.1.0 按这些 ROI 跑一次。\n\n确定全部画完、要锁定吗？") != QMessageBox.Yes:
            return
        files = sorted(f for f in self.roi_dir.glob("*.json") if f.name != "LOCKED.json")
        manifest = {"locked_at": now(), "tool_version": TOOL_VERSION, "tool_sha256": self.tool_sha,
                    "n_scans": len(self.scans), "n_rois": sum(len(json.loads(f.read_text(encoding='utf-8'))["rois"]) for f in files),
                    "files": {f.name: sha256(f) for f in files}}
        (self.roi_dir / "LOCKED.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        for f in files:
            os.chmod(f, 0o444)
        os.chmod(self.roi_dir / "LOCKED.json", 0o444)
        self.locked = True
        self.setWindowTitle("Set U 画 ROI（已锁定，只读）")
        self.refresh_list(keep=True)
        self.del_btn.setEnabled(False)
        QMessageBox.information(self, "已锁定", "已锁定。告诉 Claude「ROI 画完了」就可以。")


def main():
    app = QApplication(sys.argv)
    w = Main(practice="--practice" in sys.argv)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
