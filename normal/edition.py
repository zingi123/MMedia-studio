"""Which engines this install has. 'lite' = Normal (OCR + edge-tts + Gemini); 'full' adds torch / Whisper / pyannote (Premium, Demucs, GPU)."""
import importlib.util as U


def _has(m):
    try:
        return U.find_spec(m) is not None
    except (ImportError, ValueError):
        return False


def info():
    torch = _has("torch")
    fw, pa, dm = _has("faster_whisper"), _has("pyannote.audio"), _has("demucs")
    return {"edition": "full" if (torch and fw and pa) else "lite", "torch": torch, "premium_ready": bool(torch and fw and pa),
            "demucs_ready": bool(torch and dm), "missing_for_premium": [n for n, ok in (("torch", torch), ("faster-whisper", fw), ("pyannote.audio", pa)) if not ok]}
