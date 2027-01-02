"""Set U, review of the drawn regions before the run.

For every region drawn with draw_roi.py (locked, not changed here) the user
states the number of lanes she would type in Lanes for it, and may set a scan
or a marked row aside with a reason chosen from a fixed list.  The tool shows
the raw scan, her marks and her regions only: nothing from WB Analyzer Pro
(no Detect Band, no box, no result of an earlier run).

Saved per scan in review/Uxx.json; locked with review/LOCKED.json.

Run:  python3 review_roi.py            (set U)
      python3 review_roi.py --practice (practice scans)
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QAction, QColor, QFont, QKeySequence, QPen
from PySide6.QtWidgets import (
    QApplication, QComboBox, QGraphicsItem, QGraphicsRectItem, QGraphicsSimpleTextItem, QLabel, QLineEdit,
    QListWidgetItem, QMessageBox, QPushButton, QSpinBox,
)

import draw_roi
from draw_roi import COLOURS, HERE, Main, marks_in, now, sha256

TOOL_VERSION = "review 1.0 (2027-01-02)"
# Reasons to set a scan or a row aside.  None of them is about how hard the bands are to box.
REASONS = [
    "",
    "A 这张 blot 不会拿来做 densitometry（严重 smear / 膜破损 / 曝光不对）",
    "B band 我自己也认不准（位置或有没有 band 不确定）",
    "C 不是 band（marker / 污点 / 背景）",
    "D 和另一张是同一张膜的重复曝光",
    "E 其他（在备注里写清楚）",
]


class Review(Main):
    def __init__(self, practice: bool):
        self.review_dir = HERE / ("review_practice" if practice else "review")
        self.review_dir.mkdir(exist_ok=True)
        self.review_locked = (self.review_dir / "LOCKED.json").exists()
        self.rev = None
        self.piece = None
        super().__init__(practice)
        self.setWindowTitle(("练习 · " if practice else "") + "Set U 检查 ROI：lane 数、不用的图" + ("（已锁定，只读）" if self.review_locked else ""))

    # ---------- layout: the drawing controls are switched off, the review controls added ----------
    def _build(self):
        super()._build()
        rv = self.centralWidget().widget(2).layout()
        for w in (self.del_btn, self.angle):
            w.setEnabled(False)
        at = rv.indexOf(self.del_btn)
        self.del_btn.hide(); self.next_btn.hide()
        widgets = []
        lab = QLabel("<b>这个 ROI 的 lane 数</b>（你在 app 的 Lanes 里会填的数；空 lane 也算）")
        lab.setWordWrap(True); widgets.append(lab)
        self.lanes = QSpinBox(); self.lanes.setRange(1, 40); self.lanes.setKeyboardTracking(False)
        f = QFont(); f.setPointSize(16); self.lanes.setFont(f)
        self.lanes.valueChanged.connect(self.lanes_changed); widgets.append(self.lanes)
        self.ok_btn = QPushButton("确认这个 ROI → 下一个  (Enter)")
        self.ok_btn.setStyleSheet("font-weight:bold; padding:8px"); self.ok_btn.clicked.connect(self.confirm); widgets.append(self.ok_btn)
        widgets.append(QLabel("<b>这一排</b>：要不要"))
        self.row_use = QComboBox(); self.row_use.addItems(["要（留在测试里）"] + ["不用：" + r for r in REASONS[1:]])
        self.row_use.currentIndexChanged.connect(self.row_use_changed); widgets.append(self.row_use)
        widgets.append(QLabel("<b>这张图</b>：要不要"))
        self.scan_use = QComboBox(); self.scan_use.addItems(["要（留在测试里）"] + ["不用：" + r for r in REASONS[1:]])
        self.scan_use.currentIndexChanged.connect(self.scan_use_changed); widgets.append(self.scan_use)
        widgets.append(QLabel("备注（选 E 时必须写）"))
        self.note_edit = QLineEdit(); self.note_edit.editingFinished.connect(self.note_changed); widgets.append(self.note_edit)
        for k, w in enumerate(widgets):
            rv.insertWidget(at + k, w)
        self.lock_btn.clicked.disconnect()
        self.lock_btn.clicked.connect(self.lock_review)
        for seq in (QKeySequence(Qt.Key_Return), QKeySequence(Qt.Key_Enter)):
            a = QAction(self); a.setShortcut(seq); a.triggered.connect(self.confirm); self.addAction(a)

    def can_draw(self) -> bool:
        return False

    def set_rotation(self, value, source):
        return

    # ---------- review files ----------
    def rpath(self, sid: str) -> Path:
        return self.review_dir / f"{sid}.json"

    def pieces(self, scan: dict, data: dict) -> list:
        """The regions of a scan in the order of the run, each with its key 'row:piece'."""
        out, count = [], {}
        for q in sorted(data.get("rois", []), key=lambda q: (q["row"], q["x0"], q["y0"])):
            count[q["row"]] = count.get(q["row"], 0) + 1
            out.append((f"{q['row']}:{count[q['row']]}", q))
        return out

    def rload(self, scan: dict) -> dict:
        p = self.rpath(scan["ID"])
        if p.exists():
            return json.loads(p.read_text(encoding="utf-8"))
        data = self.load(scan["ID"])
        w, h = int(scan["marks"]["image_width"]), int(scan["marks"]["image_height"])
        rows = {r["row"]: r for r in scan["rows"]}
        return {"id": scan["ID"], "rois_sha256": sha256(self.path(scan["ID"])), "tool_version": TOOL_VERSION,
                "started": now(), "last_saved": None, "scan": {"use": True, "reason": "", "note": ""},
                "rows": {str(r["row"]): {"use": True, "reason": ""} for r in scan["rows"]},
                "regions": {key: {"row": q["row"], "x0": q["x0"], "y0": q["y0"], "x1": q["x1"], "y1": q["y1"],
                                  "marks_inside": len(marks_in(q, rows[q["row"]], w, h)),
                                  "lanes": len(marks_in(q, rows[q["row"]], w, h)), "confirmed": False}
                            for key, q in self.pieces(scan, data)}}

    def rsave(self):
        if self.review_locked or self.rev is None:
            return
        self.rev["last_saved"] = now()
        p = self.rpath(self.rev["id"])
        tmp = p.with_suffix(".json.part")
        tmp.write_text(json.dumps(self.rev, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        self.saved.setText("已自动保存 " + self.rev["last_saved"][11:19])
        self.refresh_list(keep=True)

    @staticmethod
    def needed(rev: dict) -> list:
        """Keys of the regions that still need a confirmed lane number."""
        if not rev["scan"]["use"]:
            return []
        return [k for k, v in rev["regions"].items() if rev["rows"][str(v["row"])]["use"] and not v["confirmed"]]

    def refresh_list(self, keep=False):
        if not hasattr(self, "review_dir"):
            return
        row = self.scan_box.currentRow()
        self.scan_box.blockSignals(True)
        self.scan_box.clear()
        done = 0
        for s in self.scans:
            rev = self.rev if (self.rev and self.rev["id"] == s["ID"]) else self.rload(s)
            left = len(self.needed(rev))
            if not rev["scan"]["use"]:
                text = f"✗  {s['ID']}  不用"; done += 1
            elif left == 0:
                skipped = sum(not v["use"] for v in rev["rows"].values())
                text = f"✓  {s['ID']}" + (f"  （{skipped} 排不用）" if skipped else ""); done += 1
            else:
                text = f"{'◐' if any(v['confirmed'] for v in rev['regions'].values()) else '○'}  {s['ID']}  还有 {left} 个 ROI"
            self.scan_box.addItem(QListWidgetItem(text))
        self.scan_box.setCurrentRow(row if keep else -1)
        self.scan_box.blockSignals(False)
        self.lock_btn.setText(f"全部检查完 → 锁定（{done}/{len(self.scans)} 张）")
        self.lock_btn.setEnabled(not self.review_locked)

    # ---------- scans, rows, regions ----------
    def open_scan(self, i: int):
        if i < 0 or i >= len(self.scans):
            return
        self.rev = self.rload(self.scans[i])
        self.piece = None
        super().open_scan(i)
        left = self.needed(self.rev)
        self.piece = left[0] if left else next(iter(self.rev["regions"]), None)
        self.show_piece()

    def roi_of(self, row):
        if self.piece is not None and self.rev is not None and self.data is not None:
            for key, q in self.pieces(self.scans[self.cur], self.data):
                if key == self.piece:
                    return q
        return super().roi_of(row)

    def refresh_rows(self):
        if self.rev is None:
            return
        self.row_box.blockSignals(True)
        self.row_box.clear()
        for key, v in self.rev["regions"].items():
            use = self.rev["scan"]["use"] and self.rev["rows"][str(v["row"])]["use"]
            n, k = key.split(":")
            text = f"第 {n} 排 · ROI {k}   " + (f"{'✓' if v['confirmed'] else '…'} lanes {v['lanes']}（十字 {v['marks_inside']}）" if use else "✗ 不用")
            it = QListWidgetItem(text); it.setForeground(QColor(COLOURS[(int(n) - 1) % len(COLOURS)]))
            it.setData(Qt.UserRole, key)
            self.row_box.addItem(it)
            if key == self.piece:
                self.row_box.setCurrentItem(it)
        self.row_box.blockSignals(False)

    def pick_row(self, i):
        it = self.row_box.item(i)
        if it is not None:
            self.piece = it.data(Qt.UserRole)
            self.show_piece()

    def show_piece(self):
        if self.piece is None or self.rev is None:
            self.refresh_rows()
            return
        v = self.rev["regions"][self.piece]
        self.current_row = v["row"]
        turned = self.angle_of_row()
        self.set_geometry()
        self.angle.setEnabled(False)
        for w, value in ((self.lanes, v["lanes"]),):
            w.blockSignals(True); w.setValue(value); w.blockSignals(False)
        for box, entry in ((self.row_use, self.rev["rows"][str(v["row"])]), (self.scan_use, self.rev["scan"])):
            box.blockSignals(True)
            box.setCurrentIndex(0 if entry["use"] else max(1, REASONS.index(entry["reason"]) if entry["reason"] in REASONS else 5))
            box.blockSignals(False)
        self.note_edit.setText(self.rev["scan"].get("note", ""))
        for w in (self.lanes, self.ok_btn, self.row_use, self.scan_use, self.note_edit):
            w.setEnabled(not self.review_locked)
        self.refresh_rows()
        if turned:
            self.redraw_image()
        else:
            self.draw_all()

    def draw_all(self):
        super().draw_all()
        if self.piece is None or self.rev is None or self.pixels is None:
            return
        q = self.roi_of(None)
        if q is None or abs(q["rotation"] - self.geometry.rotation) > 1e-9:
            return
        pen = QPen(QColor("#ffd400"), 2.5); pen.setCosmetic(True)
        it = QGraphicsRectItem(QRectF(q["x0"], q["y0"], q["x1"] - q["x0"], q["y1"] - q["y0"]))
        it.setPen(pen)
        self.scene.addItem(it)
        t = QGraphicsSimpleTextItem(f"lanes {self.rev['regions'][self.piece]['lanes']}")
        t.setBrush(QColor("#c09000")); f = QFont(); f.setBold(True); f.setPointSize(12); t.setFont(f)
        t.setFlag(QGraphicsItem.ItemIgnoresTransformations)
        t.setPos(q["x1"], q["y0"])
        self.scene.addItem(t)

    def lanes_changed(self, value: int):
        if self.review_locked or self.piece is None:
            return
        self.rev["regions"][self.piece]["lanes"] = int(value)
        self.rsave(); self.refresh_rows(); self.draw_all()

    def confirm(self):
        if self.review_locked or self.piece is None:
            return
        self.lanes.interpretText()
        v = self.rev["regions"][self.piece]
        v["lanes"], v["confirmed"] = int(self.lanes.value()), True
        self.rsave()
        keys = list(self.rev["regions"])
        left = self.needed(self.rev)
        later = [k for k in left if keys.index(k) > keys.index(self.piece)] or left
        if later:
            self.piece = later[0]
            self.show_piece()
            return
        self.refresh_rows()
        order = list(range(self.cur + 1, len(self.scans))) + list(range(0, self.cur))
        nxt = next((j for j in order if self.needed(self.rload(self.scans[j]))), None)
        if nxt is None:
            QMessageBox.information(self, "全部检查完", "每个 ROI 都确认了。检查一遍后，按左下角「锁定」。")
        else:
            self.scan_box.setCurrentRow(nxt)

    def row_use_changed(self, index: int):
        if self.review_locked or self.piece is None:
            return
        row = str(self.rev["regions"][self.piece]["row"])
        self.rev["rows"][row] = {"use": index == 0, "reason": REASONS[index]}
        self.rsave(); self.refresh_rows()

    def scan_use_changed(self, index: int):
        if self.review_locked or self.rev is None:
            return
        self.rev["scan"].update(use=index == 0, reason=REASONS[index])
        self.rsave(); self.refresh_rows()

    def note_changed(self):
        if self.review_locked or self.rev is None:
            return
        text = self.note_edit.text().strip()
        if text != self.rev["scan"].get("note", ""):
            self.rev["scan"]["note"] = text
            self.rsave()

    def lock_review(self):
        if self.review_locked:
            return
        self.note_changed()
        revs = [self.rev if (self.rev and self.rev["id"] == s["ID"]) else self.rload(s) for s in self.scans]
        left = [f"{r['id']}（{len(self.needed(r))} 个 ROI）" for r in revs if self.needed(r)]
        if left:
            QMessageBox.information(self, "还不能锁定", "这些图还有 ROI 没确认 lane 数：\n" + "、".join(left))
            return
        no_note = [r["id"] for r in revs if not r["scan"].get("note") and
                   (r["scan"]["reason"].startswith("E") or any(v["reason"].startswith("E") for v in r["rows"].values()))]
        if no_note:
            QMessageBox.information(self, "还不能锁定", "这些图选了「E 其他」，请在备注里写清楚原因：\n" + "、".join(no_note))
            return
        out_scans = sum(not r["scan"]["use"] for r in revs)
        out_rows = sum(not v["use"] for r in revs if r["scan"]["use"] for v in r["rows"].values())
        if QMessageBox.question(self, "锁定", f"不用的图：{out_scans} 张；另外不用的排：{out_rows} 排。\n"
                                "锁定以后不能再改，之后 Claude 用 v1.1.0 跑一次。\n\n确定锁定吗？") != QMessageBox.Yes:
            return
        for r in revs:                       # every scan gets its file, also those never opened
            p = self.rpath(r["id"])
            if not p.exists():
                p.write_text(json.dumps(r, ensure_ascii=False, indent=1), encoding="utf-8")
        files = sorted(f for f in self.review_dir.glob("*.json") if f.name != "LOCKED.json")
        manifest = {"locked_at": now(), "tool_version": TOOL_VERSION, "tool_sha256": sha256(Path(__file__)),
                    "scans_set_aside": out_scans, "rows_set_aside_on_kept_scans": out_rows,
                    "files": {f.name: sha256(f) for f in files}}
        (self.review_dir / "LOCKED.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
        for f in files:
            os.chmod(f, 0o444)
        os.chmod(self.review_dir / "LOCKED.json", 0o444)
        self.review_locked = True
        self.show_piece(); self.refresh_list(keep=True)
        QMessageBox.information(self, "已锁定", "已锁定。告诉 Claude「检查完了」就可以。")


def main():
    app = QApplication(sys.argv)
    practice = "--practice" in sys.argv
    if not (HERE / ("rois_practice" if practice else "rois") / "LOCKED.json").exists():
        QMessageBox.information(None, "先锁定 ROI", "ROI 还没有锁定。先在画 ROI 的工具里画完并锁定。")
        return
    w = Review(practice)
    w.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
