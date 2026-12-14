"""Review: lines that need a person first. Edit the Khmer, voice ONLY those lines again, then export again."""
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit, QPushButton, QTableWidget,
                               QTableWidgetItem, QVBoxLayout)

from normal import review as RV
from normal.pipeline import NormalPipeline
from .worker import LogWorker


class ReviewDialog(QDialog):
    def __init__(self, root, opts, extra_factory, parent=None):
        super().__init__(parent)
        self.setWindowTitle("ពិនិត្យ / កែបន្ទាត់"); self.resize(980, 640)
        self.root, self.o, self.extra_factory = Path(root), opts, extra_factory
        self.proj, self.orig, self.flags = None, {}, {}
        v = QVBoxLayout(self)
        top = QHBoxLayout()
        self.combo = QComboBox(); self.combo.currentIndexChanged.connect(self.load)
        self.only = QCheckBox("បង្ហាញតែបន្ទាត់មានបញ្ហា"); self.only.setChecked(True); self.only.stateChanged.connect(self.fill)
        top.addWidget(self.combo, 1); top.addWidget(self.only); v.addLayout(top)
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["#", "ម៉ោង", "តួអង្គ", "ដើម", "ខ្មែរ (កែបាន)", "បញ្ហា"])
        self.table.setColumnWidth(3, 240); self.table.setColumnWidth(4, 300); self.table.setColumnWidth(5, 220)
        v.addWidget(self.table, 1)
        row = QHBoxLayout()
        for text, fn in (("▶ ស្តាប់បន្ទាត់", self.play), ("↻ កែ + បង្កើតសំឡេងបន្ទាត់ដែលបានកែ", self.redo), ("⇪ Export ឡើងវិញ", self.reexport)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        v.addLayout(row)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumHeight(120); v.addWidget(self.log)
        self.items = RV.list_projects(self.root)
        for vid, st, title, work in self.items:
            self.combo.addItem(f"[{st}] {Path(vid).name}", work)
        if not self.items:
            self.log.appendPlainText("មិនទាន់មានវីដេអូដែលបានរក្សាទុក script (រត់ batch សិន)។")
        else:
            self.load()

    def load(self):
        w = self.combo.currentData()
        if not w:
            return
        self.proj = RV.load_project_json(w)
        self.flags = RV.flagged(self.proj)
        self.orig = {i: c.get("translation", "") for i, c in enumerate(self.proj["cues"])}
        self.fill()

    def fill(self):
        if not self.proj:
            return
        self.table.blockSignals(True)
        rows = [i for i in range(len(self.proj["cues"])) if (not self.only.isChecked()) or i in self.flags]
        self.table.setRowCount(len(rows))
        for r, i in enumerate(rows):
            c = self.proj["cues"][i]
            vals = [str(i + 1), f"{c['start']:.1f}-{c['end']:.1f}", c.get("speaker", ""), c.get("text", ""), c.get("translation", ""), self.flags.get(i, "")]
            for col, val in enumerate(vals):
                it = QTableWidgetItem(val)
                if col != 4:
                    it.setFlags(it.flags() & ~Qt.ItemIsEditable)
                self.table.setItem(r, col, it)
        self.table.blockSignals(False)

    def _idx(self, r):
        return int(self.table.item(r, 0).text()) - 1

    def play(self):
        r = self.table.currentRow()
        if r < 0:
            return
        a = self.proj["cues"][self._idx(r)].get("audio")
        if a and Path(a).exists():
            QDesktopServices.openUrl(QUrl.fromLocalFile(a))

    def _changes(self):
        ch = {}
        for r in range(self.table.rowCount()):
            i = self._idx(r)
            t = self.table.item(r, 4).text().strip()
            if t != self.orig.get(i, "").strip():
                ch[i] = t
        return ch

    def _pipeline(self, log):
        extra = self.extra_factory(self.o)
        cls = extra.get("pipeline", NormalPipeline)
        from normal.services import Services
        return cls.resume(self.combo.currentData(), self.o, extra.get("svc") or Services(), log=log)

    def _run(self, fn):
        self.worker = LogWorker(fn)
        self.worker.line.connect(self.log.appendPlainText)
        self.worker.done.connect(lambda r: (self.log.appendPlainText(f"✓ {r}"), self.load()))
        self.worker.failed.connect(lambda m: self.log.appendPlainText("✗ " + m))
        self.worker.start()

    def redo(self):
        ch = self._changes()
        if not ch:
            QMessageBox.information(self, "Review", "មិនទាន់មានអ្វីកែ"); return
        self._run(lambda log: self._pipeline(log).redo_lines(ch))

    def reexport(self):
        self._run(lambda log: self._pipeline(log).reexport())
