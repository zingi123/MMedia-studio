# PyInstaller spec. Edition from env:  MS_EDITION=lite (default, small)  |  full (bundles torch etc. - several GB, build it on YOUR GPU PC)
import os
from PyInstaller.utils.hooks import collect_data_files, collect_submodules
ROOT = os.path.abspath(os.path.join(SPECPATH, ".."))
edition = os.environ.get("MS_EDITION", "lite").lower()

datas = [(os.path.join(ROOT, "web"), "web"), (os.path.join(ROOT, "docs"), "docs"), (os.path.join(ROOT, "assets"), "assets")]
hidden = collect_submodules("app") + collect_submodules("normal") + collect_submodules("premium")
for pkg in ("rapidocr_onnxruntime", "imageio_ffmpeg", "edge_tts", "googleapiclient", "gradio_client", "certifi"):
    try:
        datas += collect_data_files(pkg)
        hidden += collect_submodules(pkg)
    except Exception:
        pass
heavy = ["torch", "torchaudio", "torchvision", "demucs", "faster_whisper", "pyannote", "speechbrain", "transformers", "PySide6", "tkinter_dnd"]
excludes = [] if edition == "full" else heavy
if edition == "full":
    for pkg in ("torch", "torchaudio", "faster_whisper", "pyannote.audio", "demucs", "ctranslate2"):
        try:
            datas += collect_data_files(pkg); hidden += collect_submodules(pkg)
        except Exception:
            pass

a = Analysis([os.path.join(ROOT, "main.py")], pathex=[ROOT], datas=datas, hiddenimports=hidden, excludes=excludes, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, [], exclude_binaries=True, name="MediaStudio", console=False, icon=(os.path.join(SPECPATH, "icon.ico") if os.path.exists(os.path.join(SPECPATH, "icon.ico")) else None))
coll = COLLECT(exe, a.binaries, a.datas, name="MediaStudio")
