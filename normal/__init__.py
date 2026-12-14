"""Auto Batch Dub - NORMAL: headless backend (no Qt). One voice (Piseth), OCR-first, gap fill, LLM judge, Sync Guard, hook title + hashtags, Drive."""
import os, sys
_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)
os.environ.setdefault("MEDIASTUDIO_HOME", os.path.join(os.path.expanduser("~"), "MediaStudioNormal"))   # own settings: the old app is not touched
