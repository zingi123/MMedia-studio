"""Auto Batch Dub - NORMAL page. Everything is chosen here ONCE, then Start."""
from pathlib import Path

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget,
                               QMessageBox, QPlainTextEdit, QPushButton, QRadioButton, QVBoxLayout, QWidget)

from normal.options import NormalOptions
from normal import preflight
from .worker import BatchWorker, LogWorker

HOME = Path.home() / "MediaStudioNormal"
OPT_FILE = HOME / "normal_options.json"
AFTER = [("នៅបើកកុំព្យូទ័រ (Stay on)", "stay"), ("Sleep", "sleep"), ("Shutdown", "shutdown")]


class NormalPage(QWidget):
    OPT_CLASS = NormalOptions
    OPT_FILE = OPT_FILE
    TITLE = "Auto Batch Dub — Normal"

    def __init__(self, on_back=None):
        super().__init__()
        self.o = self.OPT_CLASS.load(self.OPT_FILE)
        self.worker = None
        root = QVBoxLayout(self)
        top = QHBoxLayout()
        back = QPushButton("← ត្រឡប់")
        back.clicked.connect(lambda: on_back() if on_back else None)
        title = QLabel(f"<h2>{self.TITLE}</h2>")
        top.addWidget(back); top.addWidget(title, 1)
        root.addLayout(top)

        g = QGroupBox("1 · វីដេអូ (ដំណើរការតាមលំដាប់ក្នុងបញ្ជី)")
        v = QVBoxLayout(g)
        self.list = QListWidget()
        v.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in (("+ បន្ថែម", self.add), ("− លុប", self.remove), ("↑", lambda: self.move(-1)), ("↓", lambda: self.move(1)), ("A→Z", self.sort_az)):
            b = QPushButton(text); b.clicked.connect(fn); row.addWidget(b)
        v.addLayout(row)
        root.addWidget(g)

        g = QGroupBox("2 · របៀប Export")
        v = QVBoxLayout(g)
        self.ex = {}
        for key, label in (("sub_voice", "វីដេអូ + សំឡេងខ្មែរ + អក្សរខ្មែរ (burn)"), ("voice", "វីដេអូ + សំឡេងខ្មែរ (គ្មានអក្សរ)"), ("audio", "MP3 សំឡេងខ្មែរតែប៉ុណ្ណោះ")):
            c = QCheckBox(label); c.setChecked(key in self.o.exports); self.ex[key] = c; v.addWidget(c)
        root.addWidget(g)

        g = QGroupBox("3 · រក្សាទុកនៅ​ណា (ឈ្មោះឯកសារ = ចំណងជើង Hook)")
        v = QVBoxLayout(g)
        self.r_local = QRadioButton("Folder ក្នុង PC")
        self.r_drive = QRadioButton("Google Drive (រក្សាទុកក្នុង folder តែមួយជានិច្ច)")
        (self.r_drive if self.o.dest == "drive" else self.r_local).setChecked(True)
        v.addWidget(self.r_local); v.addWidget(self.r_drive)
        f = QFormLayout()
        self.out = QLineEdit(self.o.out_dir); b = QPushButton("…"); b.clicked.connect(self.pick_out)
        h = QHBoxLayout(); h.addWidget(self.out); h.addWidget(b); f.addRow("Folder:", h)
        self.secret = QLineEdit(self.o.drive_client_secret); b2 = QPushButton("…"); b2.clicked.connect(self.pick_secret)
        h2 = QHBoxLayout(); h2.addWidget(self.secret); h2.addWidget(b2); f.addRow("Drive client json:", h2)
        self.dfolder = QLineEdit(self.o.drive_folder); f.addRow("Drive folder:", self.dfolder)
        self.full = QCheckBox("អនុញ្ញាតប្រើ folder ដែលមានស្រាប់ណាមួយ (សិទ្ធិធំជាង)"); self.full.setChecked(self.o.drive_full_access); f.addRow("", self.full)
        self.connect_btn = QPushButton("ភ្ជាប់ Google Drive"); self.connect_btn.clicked.connect(self.connect_drive); f.addRow("", self.connect_btn)
        v.addLayout(f)
        self.keep = QCheckBox("រក្សាច្បាប់ចម្លងក្នុង PC ផង"); self.keep.setChecked(self.o.keep_local); v.addWidget(self.keep)
        root.addWidget(g)

        g = QGroupBox("4 · ជម្រើសផ្សេង")
        f = QFormLayout(g)
        self.key = QLineEdit(); self.key.setEchoMode(QLineEdit.Password); self.key.setPlaceholderText("Gemini API key (រក្សាទុកក្នុង settings របស់ Normal)")
        f.addRow("Gemini:", self.key)
        self.demucs = QCheckBox("រក្សាភ្លេង/សំឡេងបរិយាកាសដើម (Demucs លើ GPU/PC)"); self.demucs.setChecked(self.o.demucs); f.addRow("", self.demucs)
        self.hash = QCheckBox("ចំណងជើង Hook + Description + Hashtag ដោយ AI"); self.hash.setChecked(self.o.title_ai); f.addRow("", self.hash)
        self.pilot = QCheckBox("Pilot ៖ dub 60 វិនាទីដំបូងនៃវីដេអូទី 1 ឲ្យស្តាប់មុន (ទើបបន្ត batch)"); f.addRow("", self.pilot)
        self.after = QComboBox()
        for t, k in AFTER:
            self.after.addItem(t, k)
        self.after.setCurrentIndex(max(0, [k for _, k in AFTER].index(self.o.after)))
        f.addRow("ពេលចប់:", self.after)
        root.addWidget(g)

        self.build_extra(root)
        row = QHBoxLayout()
        self.start_btn = QPushButton("▶ Start"); self.start_btn.clicked.connect(self.start)
        self.stop_btn = QPushButton("■ Stop"); self.stop_btn.setEnabled(False); self.stop_btn.clicked.connect(self.stop)
        self.review_btn = QPushButton("✎ ពិនិត្យ / កែបន្ទាត់"); self.review_btn.clicked.connect(self.open_review)
        row.addWidget(self.start_btn); row.addWidget(self.stop_btn); row.addWidget(self.review_btn)
        root.addLayout(row)
        self.status = QLabel("")
        root.addWidget(self.status)
        self.log = QPlainTextEdit(); self.log.setReadOnly(True); self.log.setMaximumBlockCount(5000)
        root.addWidget(self.log, 1)

    # ---- hooks (Premium overrides)
    def build_extra(self, layout):
        pass

    def collect_extra(self, o):
        pass

    def run_extra(self, o):
        return {}

    def run_preflight(self, o):
        return preflight.run(o, self.videos())

    # ---- list
    def add(self):
        fs, _ = QFileDialog.getOpenFileNames(self, "Videos", "", "Video (*.mp4 *.mkv *.mov *.avi *.webm *.flv *.m4v)")
        have = {self.list.item(i).text() for i in range(self.list.count())}
        for f in fs:
            if f not in have:
                self.list.addItem(f)

    def remove(self):
        for it in self.list.selectedItems():
            self.list.takeItem(self.list.row(it))

    def move(self, d):
        r = self.list.currentRow(); n = r + d
        if r < 0 or not 0 <= n < self.list.count():
            return
        it = self.list.takeItem(r); self.list.insertItem(n, it); self.list.setCurrentRow(n)

    def sort_az(self):
        names = sorted(self.list.item(i).text() for i in range(self.list.count()))
        self.list.clear(); self.list.addItems(names)

    def videos(self):
        return [self.list.item(i).text() for i in range(self.list.count())]

    def pick_out(self):
        d = QFileDialog.getExistingDirectory(self, "Output folder", self.out.text())
        if d:
            self.out.setText(d)

    def pick_secret(self):
        f, _ = QFileDialog.getOpenFileName(self, "OAuth client json", "", "JSON (*.json)")
        if f:
            self.secret.setText(f)

    # ---- options
    def collect(self):
        o = self.o
        o.exports = [k for k, c in self.ex.items() if c.isChecked()]
        o.dest = "drive" if self.r_drive.isChecked() else "local"
        o.out_dir, o.drive_client_secret, o.drive_folder = self.out.text().strip(), self.secret.text().strip(), self.dfolder.text().strip() or "MediaStudio Normal"
        o.drive_full_access, o.keep_local = self.full.isChecked(), self.keep.isChecked()
        o.demucs, o.title_ai, o.after = self.demucs.isChecked(), self.hash.isChecked(), self.after.currentData()
        self.collect_extra(o)
        return o

    def drive_store(self):
        from normal.drive import DriveStore
        o = self.collect()
        return DriveStore(o.drive_client_secret, HOME / "drive_token.json", o.drive_full_access)

    def connect_drive(self):
        try:
            self.drive_store().connect(interactive=True)
            QMessageBox.information(self, "Google Drive", "ភ្ជាប់ជោគជ័យ។ លើកក្រោយមិនបាច់ចុះឈ្មោះម្តងទៀតទេ។")
        except Exception as e:  # noqa
            QMessageBox.warning(self, "Google Drive", str(e))

    # ---- run
    def start(self):
        o = self.collect()
        k = self.key.text().strip()
        if k:
            from app.shared.settings import Settings
            Settings().set("gemini_key", k)
        res = self.run_preflight(o)
        bad = preflight.blocking(res)
        self.log.appendPlainText("\n".join(f"{ {'ok': '✓', 'warn': '!', 'error': '✗'}[l] } {m}" for l, m in res))
        if bad:
            QMessageBox.warning(self, "មិនអាចចាប់ផ្តើម", "\n".join(bad)); return
        o.save(self.OPT_FILE)
        drive = None
        if o.dest == "drive":
            try:
                drive = self.drive_store().connect(interactive=True)
            except Exception as e:  # noqa
                QMessageBox.warning(self, "Google Drive", str(e)); return
        self.start_btn.setEnabled(False)
        if self.pilot.isChecked():
            self.run_pilot(o, drive)
        else:
            self.run_batch(o, drive)

    def batch_root(self, o):
        return Path(o.out_dir) / ".normal_batch"

    def run_pilot(self, o, drive):
        from normal.pilot import run_pilot
        from normal.pipeline import NormalPipeline
        from normal.services import Services
        extra = self.run_extra(o)
        pipe, svc = extra.get("pipeline", NormalPipeline), extra.get("svc") or Services()
        video, root = self.videos()[0], self.batch_root(o)
        self.log.appendPlainText("— Pilot —")
        self.pilot_worker = LogWorker(lambda log: run_pilot(video, 60, o, svc, root, pipe, log))
        self.pilot_worker.line.connect(self.log.appendPlainText)
        self.pilot_worker.done.connect(lambda r: self.pilot_done(r, o, drive))
        self.pilot_worker.failed.connect(lambda m: (self.log.appendPlainText("✗ pilot: " + m), self.idle()))
        self.pilot_worker.start()

    def pilot_done(self, r, o, drive):
        out = [x for x in r["outputs"] if x.lower().endswith(".mp4")]
        while True:
            box = QMessageBox(self); box.setWindowTitle("Pilot")
            box.setText(f"Pilot ចប់ (sync {r['sync']['ok']}/{r['sync']['lines']})។ ស្តាប់ហើយសម្រេចចិត្ត។")
            b_open = box.addButton("▶ បើកមើល", QMessageBox.ActionRole)
            b_go = box.addButton("✓ បន្ត batch", QMessageBox.AcceptRole)
            box.addButton("✗ បោះបង់", QMessageBox.RejectRole)
            box.exec()
            if box.clickedButton() is b_open and out:
                QDesktopServices.openUrl(QUrl.fromLocalFile(out[0])); continue
            if box.clickedButton() is b_go:
                self.run_batch(o, drive)
            else:
                self.idle()
            return

    def run_batch(self, o, drive):
        self.worker = BatchWorker(self.videos(), o, self.batch_root(o), drive, self.run_extra(o))
        self.worker.line.connect(self.log.appendPlainText)
        self.worker.progress.connect(lambda n, t, v: self.status.setText(f"វីដេអូ {n}/{t}: {Path(v).name}"))
        self.worker.finished_ok.connect(self.done)
        self.worker.failed.connect(lambda m: (self.log.appendPlainText("✗ " + m), self.idle()))
        self.stop_btn.setEnabled(True)
        self.worker.start()

    def open_review(self):
        from .review_dialog import ReviewDialog
        o = self.collect()
        if not o.out_dir:
            QMessageBox.information(self, "Review", "ជ្រើស Folder សិន"); return
        ReviewDialog(self.batch_root(o), o, self.run_extra, self).exec()

    def stop(self):
        if self.worker:
            self.worker.stop(); self.log.appendPlainText("… កំពុងបញ្ឈប់ (បញ្ចប់ជំហានបច្ចុប្បន្នសិន)")

    def idle(self):
        self.start_btn.setEnabled(True); self.stop_btn.setEnabled(False)

    def done(self, st):
        self.idle()
        self.o.save(self.OPT_FILE)                                  # remembers drive_folder_id
        act = self.o.after
        if act in ("sleep", "shutdown"):
            from app.shared import power
            self.pending = power.request(act, 60)
            if QMessageBox.question(self, "ចប់ហើយ", f"{act} ក្នុង 60 វិនាទី។ បោះបង់?") == QMessageBox.Yes:
                self.pending.cancel()
        else:
            QMessageBox.information(self, "ចប់ហើយ", "Batch ចប់។ មើល batch_report.txt ក្នុង folder output។")
