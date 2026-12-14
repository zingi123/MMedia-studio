"""Burned-in subtitle OCR. Video -> sample -> ROI -> change check -> OCR -> merge."""
import difflib
import re

import numpy as np

from ..shared.ffmpeg_util import Cancelled   # កាត់ផ្តាច់ពេលអ្នកប្រើចុច Cancel
from .subtitles import Cue                   # ប្រភេទ Cue

_CJK = re.compile(r"[\u3400-\u9fff\u3040-\u30ff\uac00-\ud7af]")   # អក្សរ CJK (មិនដាក់ដកឃ្លា)
_EASY = {"ch": "ch_sim", "en": "en", "ja": "ja", "ko": "ko", "th": "th", "vi": "vi"}   # កូដភាសារបស់ EasyOCR
_PADDLE = {"ch": "ch", "en": "en", "ja": "japan", "ko": "korean", "th": "th", "vi": "vi"}   # កូដភាសារបស់ Paddle


def _rapid():
    from rapidocr_onnxruntime import RapidOCR   # engine លឿន (ចិន+អង់គ្លេស)
    r = RapidOCR()                               # បង្កើត engine
    return lambda img: [(b, t, float(s)) for b, t, s in (r(img)[0] or [])]   # -> [(box, text, score)]


def _easy(lang):
    import easyocr                                              # engine សម្រាប់ ja/ko/th/vi
    rd = easyocr.Reader(list(dict.fromkeys([_EASY.get(lang, "en"), "en"])), gpu=False)   # ភាសា + en
    return lambda img: [(b, t, float(s)) for b, t, s in rd.readtext(img)]   # -> [(box, text, score)]


def _paddle(lang):
    """Optional PaddleOCR engine (Settings > ocr_engine = paddle). Handles the 2.x and 3.x result formats."""
    from paddleocr import PaddleOCR                             # engine ជម្រើស
    code = _PADDLE.get(lang, "en")                              # កូដភាសា
    try:
        eng = PaddleOCR(use_angle_cls=False, lang=code, show_log=False)   # កំណែ 2.x
    except (TypeError, ValueError):
        eng = PaddleOCR(lang=code, use_textline_orientation=False)        # កំណែ 3.x

    def run(img):
        out = []                                                # លទ្ធផល
        try:
            res = eng.ocr(img, cls=False)                       # 2.x
        except TypeError:
            res = eng.predict(img)                              # 3.x
        for page in res or []:
            if isinstance(page, dict):                          # 3.x: dict
                boxes = page.get("rec_polys") or page.get("dt_polys") or []   # box
                for b, t, sc in zip(boxes, page.get("rec_texts", []), page.get("rec_scores", [])):
                    out.append(([list(map(float, p)) for p in b], t, float(sc)))   # បន្ថែម
            else:                                               # 2.x: list
                for line in page or []:
                    box, (t, sc) = line[0], line[1]             # box,(text,score)
                    out.append((box, t, float(sc)))             # បន្ថែម
        return out
    return run


def load_engine(lang):
    """Pick the OCR engine for a language (lang: ch | en | ja | ko | th | vi).
    RapidOCR first for ch/en; EasyOCR first for ja/ko/th/vi. The other engine is the fallback."""
    lang = lang if lang in _EASY else "ch"                      # ភាសាមិនស្គាល់ -> ចិន
    order = ["easy", "rapid"] if lang in ("ja", "ko", "th", "vi") else ["rapid", "easy"]   # លំដាប់
    from ..shared import settings                               # អានការកំណត់
    try:
        pref = str(settings.get("ocr_engine", "auto") or "auto")   # engine ដែលអ្នកប្រើជ្រើស
    except Exception:
        pref = "auto"
    if pref in ("paddle", "rapid", "easy"):
        order = [pref] + [m for m in order if m != pref]        # engine ដែលជ្រើសមុនគេ
    if "paddle" not in order:
        order.append("paddle")                                  # paddle ជាចុងក្រោយ
    mk = {"rapid": _rapid, "easy": lambda: _easy(lang), "paddle": lambda: _paddle(lang)}   # factory
    errs = []
    for m in order:
        try:
            return mk[m]()                                      # engine ដំបូងដែលដំណើរការ
        except (ImportError, Exception) as e:                   # noqa
            errs.append(f"{m}: {str(e)[:60]}")                  # ចងចាំកំហុស
    raise RuntimeError("No OCR engine installed. Run: pip install rapidocr-onnxruntime  "
                       "(Japanese/Korean/Thai/Vietnamese also need: pip install easyocr)  [" + "; ".join(errs) + "]")


def _join(parts):
    out = ""                                                    # អត្ថបទបញ្ចូលគ្នា
    for p in parts:
        if out and not (_CJK.search(out[-1]) or _CJK.search(p[:1])):
            out += " "                                          # ដកឃ្លាតែអក្សរមិនមែន CJK
        out += p                                                # បន្ថែម
    return out


def read_roi(ocr, roi, min_score=0.6):
    """-> (text, avg_score) of the subtitle lines in a cropped image (centred boxes only, top to bottom)."""
    h, w = roi.shape[:2]                                        # ទំហំរូប
    items = []                                                  # (y, text, score)
    for box, text, sc in ocr(roi):
        text = (text or "").strip()                             # សម្អាត
        if not text or sc < min_score:
            continue                                            # រំលងអត្ថបទទន់ខ្សោយ
        cx = sum(p[0] for p in box) / len(box)                  # កណ្តាលផ្តេក
        if not 0.2 * w <= cx <= 0.8 * w:
            continue                                            # subtitle ស្ថិតនៅកណ្តាល
        items.append((sum(p[1] for p in box) / len(box), text, sc))   # បន្ថែម
    if not items:
        return "", 0.0                                          # គ្មានអត្ថបទ
    items.sort(key=lambda i: i[0])                              # ពីលើចុះក្រោម
    return _join([i[1] for i in items]), sum(i[2] for i in items) / len(items)   # text, avg score


def auto_roi(video, ocr, samples=24, lo=0.35, pad=0.04, cancel=None):
    """Find WHERE the burned-in subtitles are -> (top, bottom) fractions, or None when too little text is found."""
    import cv2
    cap = cv2.VideoCapture(str(video))                          # បើកវីដេអូ
    n = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)             # ចំនួន frame
    ys = []                                                     # y កណ្តាលនៃអត្ថបទ
    try:
        for k in range(samples):
            if cancel and cancel():
                raise Cancelled()                               # ឈប់
            cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, int(n * (0.05 + 0.9 * k / max(1, samples - 1)))))   # ទៅ frame
            ok, fr = cap.read()                                 # អាន frame
            if not ok:
                continue
            h, w = fr.shape[:2]                                 # ទំហំ
            for box, text, sc in ocr(fr):
                cx = sum(p[0] for p in box) / len(box) / w      # x កណ្តាល (ភាគ)
                cy = sum(p[1] for p in box) / len(box) / h      # y កណ្តាល (ភាគ)
                if (text or "").strip() and sc >= 0.6 and 0.15 <= cx <= 0.85 and cy >= lo:
                    ys.append(cy)                               # ចងចាំ
    finally:
        cap.release()                                           # បិទវីដេអូ
    if len(ys) < 3:
        return None                                             # តិចពេក -> ប្រើ default
    hist, edges = np.histogram(ys, bins=20, range=(0.0, 1.0))   # ចែកជា 20 ក្រុម
    i = int(np.argmax(hist))                                    # ក្រុមដែលមានអត្ថបទច្រើនបំផុត
    top = max(0.0, edges[i] - pad - 0.05)                       # គែមលើ
    bottom = min(1.0, edges[i + 1] + pad + 0.05)                # គែមក្រោម
    return float(top), float(bottom)


def extract(video, top=0.65, bottom=1.0, step=0.5, sim=0.85, min_dur=0.3, diff_thr=0.5, recheck=3.0,
            lang="ch", ocr=None, progress=None, cancel=None):
    """Original on-screen subtitle -> cues. Samples every `step` s, OCRs only when the picture changed,
    then bisects between samples to pin the exact frame. `top=None` = detect the subtitle area automatically."""
    import cv2
    lang = lang if lang in _EASY else "ch"                      # ភាសាមិនស្គាល់ -> ចិន
    say = progress or (lambda *_: None)                         # progress ទទេ
    ocr = ocr or load_engine(lang)                              # engine
    if top is None:
        say("OCR: looking for the subtitle area...")            # កំពុងរកតំបន់
        band = auto_roi(video, ocr, cancel=cancel)              # រក band
        found = band is not None                                # រកឃើញឬអត់
        top, bottom = band or (0.6, 1.0)                        # default បើរកមិនឃើញ
        say(f"OCR: subtitle area {int(top * 100)}%-{int(bottom * 100)}% of the picture" + ("" if found else " (not detected, default used)"))
    cap = cv2.VideoCapture(str(video))                          # បើកវីដេអូ
    if not cap.isOpened():
        raise RuntimeError("Cannot open video.")                # បើកមិនបាន
    cap2 = cv2.VideoCapture(str(video))                         # capture ទីពីរសម្រាប់ bisect
    fps = cap.get(cv2.CAP_PROP_FPS) or 25.0                     # fps
    total = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)         # ចំនួន frame
    every = max(1, round(step * fps))                           # គម្លាត frame រវាងគំរូ

    def roi_of(frame):
        h = frame.shape[0]                                      # កម្ពស់
        return frame[int(h * top):max(int(h * top) + 1, int(h * bottom))]   # កាត់ band

    def same(a, b):
        return bool(a) and bool(b) and difflib.SequenceMatcher(None, a, b).ratio() >= sim   # ដូចគ្នាឬអត់

    def text_at(fn):
        cap2.set(cv2.CAP_PROP_POS_FRAMES, fn)                   # ទៅ frame
        ok, fr = cap2.read()                                    # អាន
        return read_roi(ocr, roi_of(fr))[0] if ok else ""       # អត្ថបទ

    def refine(f0, f1, is_new):
        lo, hi = f0, f1                                         # f0 = ស្ថានភាពចាស់, f1 = ស្ថានភាពថ្មី
        while hi - lo > 1:
            mid = (lo + hi) // 2                                # កណ្តាល
            if is_new(text_at(mid)):
                hi = mid                                        # ថ្មីរួចហើយ -> រកមុនទៀត
            else:
                lo = mid                                        # នៅចាស់ -> រកក្រោយទៀត
        return hi                                               # frame ដំបូងដែលជាស្ថានភាពថ្មី

    cues, cur = [], None                                        # cur = {start,text,sc}
    prev, last_ocr, state_text, state_frame = None, -1e9, "", 0 # ស្ថានភាពចុងក្រោយ
    n = 0                                                       # លេខ frame
    try:
        while True:
            if cancel and cancel():
                raise Cancelled()                               # ឈប់
            if not cap.grab():
                break                                           # ចប់វីដេអូ
            if n % every:
                n += 1
                continue                                        # មិនមែន frame គំរូ
            ok, frame = cap.retrieve()                          # យក frame
            if not ok:
                break
            t = n / fps                                         # ពេល
            roi = roi_of(frame)                                 # band
            g = cv2.resize(cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY), (320, 80)).astype(np.uint8)   # តូច+ប្រផេះ
            changed = prev is None or float(np.mean(cv2.absdiff(g, prev))) > diff_thr or t - last_ocr >= recheck   # ប្តូរឬអត់
            prev = g                                            # ចងចាំ
            if changed:
                text, sc = read_roi(ocr, roi)                   # OCR
                last_ocr = t                                    # ចងចាំពេល OCR
                if not same(text, state_text) and (text or state_text):   # អត្ថបទផ្លាស់ប្តូរ
                    is_new = (lambda x, new=text: same(x, new)) if text else (lambda x, old=state_text: not same(x, old))   # លក្ខខណ្ឌថ្មី
                    edge = refine(state_frame, n, is_new) if n > state_frame else n   # frame ពិតប្រាកដ
                    et = min(t, edge / fps)                     # ពេលផ្លាស់ប្តូរ
                    if cur:
                        cues.append({"start": cur["start"], "end": et, "text": cur["text"], "sc": cur["sc"]})   # បិទ cue
                        cur = None
                    if text:
                        cur = {"start": et, "text": text, "sc": sc}   # បើក cue ថ្មី
                    state_text = text                           # អត្ថបទបច្ចុប្បន្ន
                state_frame = n                                 # frame ចុងក្រោយដែលបានដឹង
            if total and n % (every * 20) == 0:
                say(min(99, int(n * 100 / total)))              # progress %
            n += 1
        if cur:
            cues.append({"start": cur["start"], "end": n / fps, "text": cur["text"], "sc": cur["sc"]})   # បិទ cue ចុងក្រោយ
    finally:
        cap.release()                                           # បិទ
        cap2.release()                                          # បិទ
    out = [Cue(c["start"], c["end"], c["text"]) for c in cues if c["end"] - c["start"] >= min_dur]   # ចោល cue ខ្លីពេក
    say(100)                                                    # ចប់
    return out
