"""Compare Whisper text with burned-in subtitle OCR (ADD-ON, off unless switched on).
Whisper stays the base: start/end/speaker/emotion are NEVER changed. Disagreements are marked for REVIEW
(ocr_text, ocr_sim, text_conflict); text is replaced only by the user, or by auto_apply when similar enough."""
import difflib
import re

from ..shared.ffmpeg_util import Cancelled   # កាត់ផ្តាច់ពេល Cancel

MIN_SIM = 0.7       # ស្រដៀងគ្នាអប្បបរមាដើម្បីជំនួសស្វ័យប្រវត្តិ
MIN_OVERLAP = 0.4   # ពេលត្រួតគ្នាអប្បបរមា (វិនាទី)
_TAG = r"(?:\([^()]*\)|\[pause\s*[0-9.]+s\])"          # tag emotion / pause
_LEAD = re.compile(r"^(\s*" + _TAG + r")+")            # tag នៅដើម
_TRAIL = re.compile(r"(" + _TAG + r"\s*)+$")           # tag នៅចុង
_ANY_TAG = re.compile(_TAG)                            # tag ណាមួយ
_NORM = re.compile(r"[\W_]+", re.U)                    # តួអក្សរមិនមែនអក្សរ/លេខ
OCR_LANG = {"zh": "ch", "en": "en", "ja": "ja", "ko": "ko", "th": "th", "vi": "vi"}   # whisper -> OCR


def ocr_lang_for(whisper_lang):
    """None when the OCR engines cannot read this language (e.g. Khmer, Russian, Arabic...)."""
    return OCR_LANG.get((whisper_lang or "").lower().split("-")[0])   # កូដ OCR ឬ None


def _norm(s):
    return _NORM.sub("", _ANY_TAG.sub(" ", s or "")).lower()   # លុប tag+សញ្ញា


def similarity(a, b):
    a, b = _norm(a), _norm(b)                                  # ធ្វើឲ្យស្តង់ដារ
    return difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0   # 0..1


def _ocr_text_for(c, ocr_cues):
    """OCR text whose time overlaps cue c (in time order)."""
    need = min(MIN_OVERLAP, (c.end - c.start) / 2)             # ត្រួតគ្នាអប្បបរមា
    hit = [o for o in ocr_cues if min(c.end, o.end) - max(c.start, o.start) >= need]   # cue ត្រួតគ្នា
    hit.sort(key=lambda o: o.start)                            # តាមលំដាប់ពេល
    return " ".join(o.text.strip() for o in hit if (o.text or "").strip())   # បញ្ចូលគ្នា


def _split(text):
    text = text or ""                                          # ការពារ None
    m = _LEAD.match(text)                                      # tag ដើម
    lead = m.group() if m else ""                              # tag ដើម
    body = text[len(lead):]                                    # តួ
    tm = _TRAIL.search(body)                                   # tag ចុង
    trail = body[tm.start():] if tm else ""                    # tag ចុង
    return lead, (body[:tm.start()] if tm else body).strip(), trail   # lead, body, trail


def _mid_tag(text):
    return bool(_ANY_TAG.search(_split(text)[1]))              # មាន tag ចំកណ្តាលឬអត់


def apply_fix(cues, ocr_cues, min_sim=MIN_SIM):
    """Pure logic (no video): -> (changed, kept_low_similarity, kept_mid_tags, no_ocr_text)."""
    changed = low = mid = none = 0                             # ឧបករណ៍រាប់
    for c in cues:
        o = _ocr_text_for(c, ocr_cues)                         # អត្ថបទ OCR
        if not o:
            none += 1
            continue
        lead, body, trail = _split(c.text)                     # បំបែក tag
        if _ANY_TAG.search(body):
            mid += 1                                           # tag កណ្តាល -> មិនប៉ះ
        elif similarity(body, o) < min_sim:
            low += 1                                           # ស្រដៀងតិច -> រក្សា Whisper
        else:
            c.text = f"{lead} {o} {trail}".strip()             # ជំនួសអត្ថបទ
            changed += 1
    return changed, low, mid, none


def collect_conflicts(cues, ocr_cues, min_sim=MIN_SIM, auto_apply=False):
    """Marks disagreements for review; replaces text only when auto_apply and similarity >= min_sim."""
    r = dict(conflicts=0, auto_applied=0, same=0, no_ocr=0)    # លទ្ធផល
    for c in cues:
        c.ocr_text, c.ocr_sim, c.text_conflict = "", 0.0, False   # សម្អាតស្ថានភាពចាស់
        o = _ocr_text_for(c, ocr_cues)                         # អត្ថបទ OCR
        if not o:
            r["no_ocr"] += 1
            continue
        lead, body, trail = _split(c.text)                     # បំបែក tag
        sim = similarity(body, o)                              # ភាពស្រដៀង
        if _norm(body) == _norm(o):
            r["same"] += 1                                     # ដូចគ្នា
        elif auto_apply and sim >= min_sim and not _ANY_TAG.search(body):
            c.text = f"{lead} {o} {trail}".strip()             # ជំនួសស្វ័យប្រវត្តិ
            r["auto_applied"] += 1
        else:
            c.ocr_text, c.ocr_sim, c.text_conflict = o, round(sim, 2), True   # សម្គាល់ឲ្យពិនិត្យ
            r["conflicts"] += 1
    return r


def resolve(cue, use_ocr):
    """User decision for one row. Times are never changed."""
    if use_ocr and cue.ocr_text:
        lead, _, trail = _split(cue.text)                      # រក្សា tag
        cue.text = f"{lead} {cue.ocr_text} {trail}".strip()    # ប្រើអត្ថបទ OCR
    cue.ocr_text, cue.ocr_sim, cue.text_conflict = "", 0.0, False   # បិទ conflict


def accept_all_similar(cues, min_sim=0.8):
    """Convenience for the review dialog: accept OCR for every pending conflict with similarity >= min_sim. -> count"""
    n = 0                                                      # រាប់
    for c in cues:
        if c.text_conflict and c.ocr_sim >= min_sim and not _mid_tag(c.text):
            resolve(c, True)                                   # ទទួលយក OCR
            n += 1
    return n


def fix_with_ocr(cues, video, whisper_lang, min_sim=MIN_SIM, progress=None, cancel=None, auto_apply=False):
    """-> note string. Marks disagreements for REVIEW (and replaces similar text only when auto_apply)."""
    lang = ocr_lang_for(whisper_lang)                          # ភាសា OCR
    if lang is None:
        return f"OCR fix skipped: OCR engines do not read language '{whisper_lang}'."   # មិនគាំទ្រ
    say = progress or (lambda *_: None)                        # progress ទទេ
    try:
        from . import ocr_subtitles as OS                      # OCR module
        ocr = OS.load_engine(lang)                             # engine
        say("OCR fix: looking for burned-in subtitles...")
        band = OS.auto_roi(video, ocr, cancel=cancel)          # រកតំបន់ subtitle
        if band is None:
            return "OCR fix skipped: no burned-in subtitles found in the picture."
        say("OCR fix: reading the subtitles (this can take a few minutes)...")
        ocr_cues = OS.extract(video, top=band[0], bottom=band[1], lang=lang, ocr=ocr, progress=progress, cancel=cancel)
    except Cancelled:
        raise                                                  # ឲ្យ Smart Script ឈប់
    except Exception as e:  # noqa - OCR មិនដែលបំបែក Smart Script
        return f"OCR fix skipped ({str(e)[:100]})."
    if not ocr_cues:
        return "OCR fix skipped: subtitle area found but no text could be read."
    r = collect_conflicts(cues, ocr_cues, min_sim, auto_apply)  # ប្រៀបធៀប
    return (f"OCR check: {r['same']} line(s) agree with the subtitles, {r['conflicts']} DIFFER (marked for your review), "
            f"{r['auto_applied']} auto-corrected, {r['no_ocr']} without subtitle.")
