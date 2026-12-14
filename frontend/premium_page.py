"""Auto Batch Dub - PREMIUM page = Normal page + real-human voices + Hugging Face token ring + emotion / timing rules."""
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel,
                               QLineEdit, QListWidget, QMessageBox, QPlainTextEdit, QPushButton, QSpinBox, QVBoxLayout)

from premium.options import PremiumOptions
from premium import services as PS
from premium.tokens import HFTokenPool, parse_tokens
from premium.pipeline import PremiumPipeline
from normal import preflight
from .normal_page import HOME, NormalPage
from .worker import FuncWorker

SAMPLE = "សួស្តី នេះជាសំឡេងសាកល្បងរបស់ខ្ញុំ។ តើអ្នកស្តាប់ឮច្បាស់ទេ?"
STRENGTH = [("Neutral · គ្មានអារម្មណ៍", 0), ("Mild · ស្រាល (ណែនាំ)", 1), ("Medium · មធ្យម", 2)]


class PremiumPage(NormalPage):
    OPT_CLASS = PremiumOptions
    OPT_FILE = HOME / "premium_options.json"
    TITLE = "Auto Batch Dub — Premium"

    def build_extra(self, root):
        g = QGroupBox("5 · Hugging Face tokens (វិលជារង្វង់៖ អស់ quota → token បន្ទាប់ → ... → ចុងក្រោយ → ត្រឡប់ទៅដើម)")
        v = QVBoxLayout(g)
        self.tokens = QPlainTextEdit(); self.tokens.setPlaceholderText("hf_xxx… មួយបន្ទាត់មួយ token")
        self.tokens.setPlainText("\n".join(PS.load_tokens())); self.tokens.setMaximumHeight(90)
        v.addWidget(self.tokens)
        row = QHBoxLayout(); b = QPushButton("រក្សាទុក + មើលស្ថានភាព"); b.clicked.connect(self.save_tokens); row.addWidget(b); v.addLayout(row)
        self.tok_status = QLabel(""); v.addWidget(self.tok_status)
        f = QFormLayout()
        self.space = QLineEdit(self.o.hf_space); self.space.setPlaceholderText("Space (ទទេ = ដូច settings ចាស់)"); f.addRow("Space:", self.space)
        self.diar = QLineEdit(self.o.diar_token); self.diar.setEchoMode(QLineEdit.Password); self.diar.setPlaceholderText("token ដែលបានទទួល pyannote (ទទេ = token ទី 1)")
        f.addRow("pyannote:", self.diar)
        v.addLayout(f)
        root.addWidget(g)

        g = QGroupBox("6 · សំឡេងមនុស្សពិត (reference សម្រាប់ clone)")
        v = QVBoxLayout(g)
        self.vlist = QListWidget(); self.vlist.setMaximumHeight(120); v.addWidget(self.vlist)
        for vv in self.o.voices:
            self.vlist.addItem(f"{vv['name']} · {vv['gender']} · {vv['ref']}")
        self._voices = list(self.o.voices)
        row = QHBoxLayout()
        for text, fn in (("+ សំឡេងប្រុស", lambda: self.add_voice("male")), ("+ សំឡេងស្រី", lambda: self.add_voice("female")),
                         ("− លុប", self.del_voice), ("▶ សាកសំឡេង", self.test_voice)):
            bt = QPushButton(text); bt.clicked.connect(fn); row.addWidget(bt)
        v.addLayout(row)
        v.addWidget(QLabel("ណែនាំ៖ សំឡេងតែមួយនាក់ ស្អាត គ្មានភ្លេង 6–15 វិនាទី។ ត្រូវសាក 'សាកសំឡេង' ស្តាប់ខ្មែរមុនរត់ batch។"))
        root.addWidget(g)

        g = QGroupBox("7 · ច្បាប់ Premium")
        f = QFormLayout(g)
        self.strength = QComboBox()
        for t, k in STRENGTH:
            self.strength.addItem(t, k)
        self.strength.setCurrentIndex(max(0, min(2, self.o.emotion_strength)))
        f.addRow("អារម្មណ៍:", self.strength)
        self.pause = QDoubleSpinBox(); self.pause.setRange(0.3, 5); self.pause.setSingleStep(0.1); self.pause.setValue(self.o.pause_split)
        f.addRow("ផ្អាក ≥ (វិ) → បន្ទាត់ថ្មី:", self.pause)
        self.maxl = QDoubleSpinBox(); self.maxl.setRange(3, 15); self.maxl.setValue(self.o.max_line); f.addRow("បន្ទាត់វែងបំផុត (វិ):", self.maxl)
        self.model = QComboBox(); self.model.addItems(["small", "medium", "large-v3"]); self.model.setCurrentText(self.o.whisper_model); f.addRow("Whisper:", self.model)
        self.ocr = QCheckBox("ប្រើអក្សរលើអេក្រង់ (OCR) ឲ្យត្រឹមត្រូវជាង"); self.ocr.setChecked(self.o.use_ocr); f.addRow("", self.ocr)
        self.dir_ai = QCheckBox("AI Director វាយតម្លៃ (merge / ភេទ / អារម្មណ៍)"); self.dir_ai.setChecked(self.o.director_ai); f.addRow("", self.dir_ai)
        self.cmode = QComboBox()
        for t, k in (("Local GPU មុន (គ្មាន quota) → HF ជាបម្រុង", "local_first"), ("Hugging Face តែប៉ុណ្ណោះ", "hf_only"), ("Local GPU តែប៉ុណ្ណោះ", "local_only")):
            self.cmode.addItem(t, k)
        self.cmode.setCurrentIndex(max(0, [self.cmode.itemData(i) for i in range(3)].index(self.o.clone_mode) if self.o.clone_mode in ("local_first", "hf_only", "local_only") else 0))
        f.addRow("Clone:", self.cmode)
        self.series = QLineEdit(self.o.series); self.series.setPlaceholderText("ឈ្មោះរឿង — ឈ្មោះតួអង្គសរសេរដូចគ្នាគ្រប់ភាគ")
        f.addRow("Series:", self.series)
        self.thr = QSpinBox(); self.thr.setRange(1, 6); self.thr.setValue(self.o.clone_threads); f.addRow("Clone ព្រមគ្នា:", self.thr)
        root.addWidget(g)

    # ---- tokens
    def save_tokens(self):
        PS.save_tokens(self.tokens.toPlainText())
        pool = HFTokenPool(parse_tokens(self.tokens.toPlainText()), HOME / "hf_pool.json")
        st = pool.status()
        self.tok_status.setText(" | ".join(f"#{s['n']} {s['tail']} {s['state']}" for s in st) or "មិនទាន់មាន token")

    # ---- voices
    def add_voice(self, gender):
        f, _ = QFileDialog.getOpenFileName(self, "Reference voice", "", "Audio (*.mp3 *.wav)")
        if not f:
            return
        name, ok = QInputDialog.getText(self, "ឈ្មោះសំឡេង", "ឈ្មោះ:", text=Path(f).stem)
        if not ok or not name.strip():
            return
        try:
            from app.translator import voice_clone as vc
            prep = vc.prepare_reference(f)
        except Exception as e:  # noqa
            QMessageBox.warning(self, "Reference", str(e)); return
        ref = HOME / "voices" / f"{name.strip()}.wav"
        ref.parent.mkdir(parents=True, exist_ok=True)
        Path(prep["wav"]).replace(ref)
        self._voices = [v for v in self._voices if v["name"] != name.strip()] + [{"name": name.strip(), "gender": gender, "ref": str(ref)}]
        self.refresh_voices()
        if prep.get("warnings"):
            QMessageBox.information(self, "Reference", "\n".join(prep["warnings"]))

    def refresh_voices(self):
        self.vlist.clear()
        for v in self._voices:
            self.vlist.addItem(f"{v['name']} · {v['gender']} · {v['ref']}")

    def del_voice(self):
        r = self.vlist.currentRow()
        if r >= 0:
            self._voices.pop(r); self.refresh_voices()

    def test_voice(self):
        r = self.vlist.currentRow()
        if r < 0:
            return
        v = self._voices[r]
        o = self.collect()
        self.save_tokens()
        self.tok_status.setText("កំពុងបង្កើតសំឡេងសាកល្បង…")

        def job():
            svc = PS.PremiumServices(o, HOME)
            return svc.clone(SAMPLE, v["ref"], HOME / "voice_test" / f"{v['name']}.wav", "", None)
        self.test_worker = FuncWorker(job)
        self.test_worker.done.connect(lambda p: (self.save_tokens(), QDesktopServices.openUrl(QUrl.fromLocalFile(p))))
        self.test_worker.failed.connect(lambda m: (self.save_tokens(), QMessageBox.warning(self, "Clone", m)))
        self.test_worker.start()

    # ---- Normal-page hooks
    def collect_extra(self, o):
        o.voices = list(self._voices)
        o.hf_space, o.diar_token = self.space.text().strip(), self.diar.text().strip()
        o.emotion_strength = int(self.strength.currentData())
        o.pause_split, o.max_line, o.whisper_model = float(self.pause.value()), float(self.maxl.value()), self.model.currentText()
        o.use_ocr, o.director_ai, o.clone_threads = self.ocr.isChecked(), self.dir_ai.isChecked(), int(self.thr.value())
        o.clone_mode, o.series = self.cmode.currentData(), self.series.text().strip()
        PS.save_tokens(self.tokens.toPlainText())

    def run_preflight(self, o):
        res = preflight.run(o, self.videos())
        n = len(parse_tokens(self.tokens.toPlainText()))
        res.append(("ok", f"{n} Hugging Face token(s)") if n else ("error", "add at least one Hugging Face token"))
        genders = {v["gender"] for v in o.voices}
        if o.voices and len(genders) == 1:
            res.append(("warn", f"only {next(iter(genders))} voice(s): characters of the other gender will share them"))
        try:
            import gradio_client  # noqa: F401
        except ImportError:
            res.append(("error", "pip install gradio_client"))
        return res

    def run_extra(self, o):
        return {"pipeline": PremiumPipeline, "svc": PS.PremiumServices(o, HOME)}
