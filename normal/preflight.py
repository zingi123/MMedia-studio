"""Checks BEFORE a long batch, so a missing key / ffmpeg / network is found in seconds, not at video 5. -> [(level, message)]  level: error | warn | ok"""
import shutil, socket
from pathlib import Path


def run(opts, videos, svc=None, online=None):
    out = []
    if not videos:
        out.append(("error", "no video chosen"))
    for v in videos:
        if not Path(v).exists():
            out.append(("error", f"missing file: {v}"))
    for p in opts.problems():
        out.append(("error", p))
    try:
        from .services import Services
        svc = svc or Services()
        out.append(("ok", "FFmpeg: " + str(svc.ffmpeg())))
    except Exception as e:  # noqa
        out.append(("error", f"FFmpeg not found ({str(e)[:80]})"))
    try:
        key, _ = svc.key()
        out.append(("ok", "Gemini key set") if key else ("error", "Gemini key is empty (translation needs it)"))
    except Exception as e:  # noqa
        out.append(("error", f"settings: {str(e)[:80]}"))
    try:
        dev = svc.device()
        out.append(("ok", f"device: {dev}") if dev == "cuda" else ("warn", "no CUDA GPU in PyTorch: Demucs/OCR will use the CPU (install the CUDA build of torch)"))
    except Exception as e:  # noqa
        out.append(("warn", f"device check skipped ({str(e)[:60]})"))
    ok = online() if online else _online()
    out.append(("ok", "internet (edge-tts) reachable") if ok else ("error", "no internet: Piseth voice (edge-tts) and Gemini need it"))
    if opts.out_dir:
        try:
            Path(opts.out_dir).mkdir(parents=True, exist_ok=True)
            free = shutil.disk_usage(opts.out_dir).free / 2**30
            need = max(2.0, 1.5 * len(videos))
            out.append(("ok", f"disk free {free:.0f} GB") if free >= need else ("warn", f"only {free:.1f} GB free (about {need:.0f} GB advised)"))
        except OSError as e:
            out.append(("error", f"output folder: {e}"))
    return out


def _online():
    try:
        socket.create_connection(("speech.platform.bing.com", 443), 4).close()
        return True
    except OSError:
        return False


def blocking(results):
    return [m for lv, m in results if lv == "error"]
