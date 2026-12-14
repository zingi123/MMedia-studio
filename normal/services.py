"""The real engines behind each step (OCR, Gemini, edge-tts, Demucs, FFmpeg...). The pipeline only talks to this interface,
so tests replace it with a fake and the Normal flow can be checked without a GPU, a network or a video."""
import json, threading
from collections import Counter
from pathlib import Path


def bundled_font():
    """Khmer font shipped with the app (Noto Sans Khmer, SIL OFL): the burned subtitle must not depend on what the other PC has installed."""
    import sys
    root = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parents[1])
    f = root / "assets" / "fonts" / "NotoSansKhmer-Regular.ttf"
    return str(f) if f.exists() else ""


class Services:
    def __init__(self):
        self._ocr = {}
        self._lock = threading.Lock()

    # ---- settings
    def key(self):
        from app.shared.settings import Settings
        s = Settings()
        return s.get("gemini_key"), s.get("gemini_model")

    def ffmpeg(self):
        from app.shared.ffmpeg_util import require_ffmpeg
        return require_ffmpeg()

    def device(self):
        from app.shared.model_manager import pick_device
        r = pick_device("auto")
        return r[0] if isinstance(r, tuple) else r

    def duration(self, path):
        from app.shared.ffmpeg_util import probe
        return probe(path)["duration"]

    clip_seconds = duration

    # ---- text from the picture / sound
    def ocr(self, video, lang, progress=None, cancel=None):
        from app.translator import ocr_subtitles as O
        return O.extract(video, top=None, lang=lang, progress=progress, cancel=cancel)

    def speech(self, video):
        from .coverage import speech_intervals_ffmpeg
        return speech_intervals_ffmpeg(video, self.ffmpeg())

    def gap_rungs(self, video, lang):
        """Cheapest first. Each fn(t0,t1) -> text ('' = nothing found)."""
        import cv2
        from app.translator import ocr_subtitles as O
        with self._lock:
            if lang not in self._ocr:
                self._ocr[lang] = O.load_engine(lang)
        ocr = self._ocr[lang]
        band = O.auto_roi(video, ocr) or (0.6, 1.0)

        def reader(top, bottom, step, enhance, score):
            def fn(t0, t1):
                cap = cv2.VideoCapture(str(video))
                found = []
                try:
                    t = t0
                    while t < t1:
                        cap.set(cv2.CAP_PROP_POS_MSEC, t * 1000)
                        ok, fr = cap.read()
                        if ok:
                            h = fr.shape[0]
                            roi = fr[int(h * max(0.0, top)):max(int(h * top) + 1, int(h * bottom))]
                            if enhance:
                                g = cv2.createCLAHE(2.0, (8, 8)).apply(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY))
                                roi = cv2.cvtColor(cv2.resize(g, None, fx=2, fy=2, interpolation=cv2.INTER_CUBIC), cv2.COLOR_GRAY2BGR)
                            txt = O.read_roi(ocr, roi, min_score=score)[0]
                            if txt:
                                found.append(txt)
                        t += step
                finally:
                    cap.release()
                return Counter(found).most_common(1)[0][0] if found else ""
            return fn
        return [("dense OCR", reader(band[0], band[1], 0.15, False, 0.5)),
                ("wide + enhanced OCR", reader(band[0] - 0.15, 1.0, 0.25, True, 0.45))]

    # ---- LLM
    def llm_json(self, prompt):
        from app.translator.translator_engine import make_provider
        from app.translator.auto_dub_nor import nap
        k, m = self.key()
        prov = make_provider(0, k, m)
        err = None
        for n in range(4):
            try:
                return json.loads(prov.generate(prompt, json_mode=True, temperature=0.2, timeout=90))
            except Exception as e:  # noqa
                err = e
                nap(min(60, 4 * 2 ** n), None)
        raise RuntimeError(f"LLM failed: {err}")

    def translate(self, cues, lang, progress=None, cancel=None):
        from app.translator import auto_dub_nor as NOR
        k, m = self.key()
        return NOR.translate_until_done(cues, k, m, src_lang=lang, progress=progress, cancel=cancel, glossary=getattr(self, 'glossary', '') or '')

    # ---- voice
    def tts(self, text, out, voice, speed=1.0):
        from app.translator import tts_providers as TP
        return TP.synth_edge(text, str(out), voice, speed, raw=None, enabled=False)[0]

    def fit(self, cues, idxs, work, progress=None, cancel=None):
        from app.translator import auto_dub_nor as NOR
        return NOR.fit_voices(cues, idxs, work, progress=progress, cancel=cancel)

    # ---- sound / video
    def demucs_start(self, video):
        from app.translator import auto_dub_nor as NOR
        bg = NOR.BackgroundDemucs(video, self.device(), "")
        bg.start()
        return bg

    def bg_wav(self, video):
        from app.studio import audio as AU
        return str(AU.stem_paths(video)["no_vocals"]) if AU.have_bg(video) else None

    def build_track(self, cues, total, out_wav, progress=None, cancel=None):
        from app.translator import voice_synchronizer as VS
        rep = []
        VS.build_voice_track(cues, total, str(out_wav), progress=progress, cancel=cancel, report=rep)
        return rep

    def export(self, kind, video, out, cues, voice_wav, bg_wav, progress=None, cancel=None):
        from app.translator import exporter as EX
        from app.shared.settings import Settings
        font = Settings().get("khmer_font_path") or bundled_font()
        if kind == "audio":
            return EX.export_audio(str(voice_wav), str(out), progress=progress, cancel=cancel)
        return EX.export_video(video, str(out), cues, voice_wav=str(voice_wav), original_volume=0.0,
                               subs="burn" if kind == "sub_voice" else "none", font_path=font,
                               progress=progress, cancel=cancel, bg_wav=bg_wav)

    def make_cue(self, t0, t1, text):
        from app.translator.subtitles import Cue
        return Cue(t0, t1, text)

    def cut(self, video, seconds, out):
        """First `seconds` of a video (re-encoded small and fast: only for the pilot)."""
        from app.shared.ffmpeg_util import run_ffmpeg
        run_ffmpeg(["-y", "-i", str(video), "-t", str(seconds), "-c:v", "libx264", "-preset", "ultrafast", "-crf", "30", "-c:a", "aac", str(out)])
        return str(out)
