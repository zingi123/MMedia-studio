"""Premium 'director': sentence-level lines from speech (speaker / emotion / pause aware), exact on-screen text, calm emotion, voices by gender,
proportional timing. Pure functions - the heavy analysis (Smart Script: Whisper words, pyannote speakers, emotion) is done by Services.analyze()."""
import difflib, re
from dataclasses import replace

_CJK = re.compile(r"[\u3000-\u9fff\uff00-\uffef]")
_CUT = re.compile(r"[，,。.！!？?；;、：:…]+")
_END = "。.！!？?…"


def _join(a, b):
    both = _CJK.search(a[-1:] or "") or _CJK.search(b[:1] or "")
    return (a + b) if both else (a + " " + b).strip()


def _emo(c):
    from app.translator import emotion_raw as ER
    return ER.of_cue(c)


def _label(c):
    return (_emo(c).label or "Normal")


# ---------------------------------------------------------------- 1. lines: merge fragments (Smart Script already splits on speaker / pause / emotion)
def merge_fragments(cues, max_len=7.0, min_len=0.9, gap=0.6):
    """A tiny piece of the SAME sentence (same speaker, same emotion, no real pause) is glued back. Never glues across a speaker or emotion change."""
    out = []
    for c in cues:
        if out:
            p = out[-1]
            same = (p.speaker == c.speaker and _label(p) == _label(c))
            small = (c.end - c.start) < min_len or (p.end - p.start) < min_len
            open_end = not (p.text.strip()[-1:] in _END)
            if same and (c.start - p.end) <= gap and (c.end - p.start) <= max_len and (small or open_end and (c.start - p.end) < 0.3):
                p.text = _join(p.text, c.text); p.end = c.end
                p.translation = ""; p.audio = ""
                continue
        out.append(c)
    return out


# ---------------------------------------------------------------- 2. exact on-screen text
def _sim(a, b):
    return difflib.SequenceMatcher(None, re.sub(r"\W+", "", a), re.sub(r"\W+", "", b)).ratio()


def split_text_by_weights(text, weights):
    """Cut `text` into len(weights) non-empty pieces ~ proportional to weights, preferring punctuation as the cut."""
    n = len(weights)
    if n <= 1 or len(text) < n:
        return [text] + [""] * (n - 1) if n else []
    cands = sorted({m.end() for m in _CUT.finditer(text) if 0 < m.end() < len(text)})
    tot = float(sum(weights)) or 1.0
    cuts, acc, last = [], 0.0, 0
    for k in range(n - 1):
        acc += weights[k]
        goal = int(round(len(text) * acc / tot))
        pool = [c for c in cands if c > last and len(text) - c >= (n - 1 - k)]
        cut = min(pool, key=lambda c: abs(c - goal)) if pool and abs(min(pool, key=lambda c: abs(c - goal)) - goal) <= max(3, len(text) // (2 * n)) else goal
        cut = min(max(cut, last + 1), len(text) - (n - 1 - k))
        cuts.append(cut); last = cut
    parts, s = [], 0
    for c in cuts + [len(text)]:
        parts.append(text[s:c].strip()); s = c
    return parts


def fuse_ocr(cues, ocr_cues, min_sim=0.45):
    """Burned-in subtitle text replaces the Whisper text where they agree (OCR spells Chinese better).
    One subtitle spanning several of our lines is cut at punctuation, in proportion. Disagreement keeps Whisper and flags the line.
    -> (cues, orphans): orphans = subtitle lines with no speech under them (signs / captions, not dialogue)."""
    def ov(a, b):
        return min(a.end, b.end) - max(a.start, b.start)
    edges = {i: [] for i in range(len(cues))}
    orphans, comp_of = [], {}
    for j, o in enumerate(ocr_cues):
        hit = [i for i, c in enumerate(cues) if ov(c, o) >= 0.3 * min(c.end - c.start, o.end - o.start)]
        if not hit:
            orphans.append(o)
        for i in hit:
            edges[i].append(j)
    seen_i, groups = set(), []
    for i in range(len(cues)):
        if i in seen_i or not edges[i]:
            continue
        ci, cj, stack = {i}, set(), [("c", i)]
        while stack:
            kind, x = stack.pop()
            if kind == "c":
                for j in edges[x]:
                    if j not in cj:
                        cj.add(j); stack.append(("o", j))
            else:
                for i2 in range(len(cues)):
                    if x in edges[i2] and i2 not in ci:
                        ci.add(i2); stack.append(("c", i2))
        seen_i |= ci
        groups.append((sorted(ci), sorted(cj)))
    for ci, cj in groups:
        ocr_all = ""
        for j in cj:
            ocr_all = _join(ocr_all, ocr_cues[j].text.strip()) if ocr_all else ocr_cues[j].text.strip()
        asr = [cues[i].text for i in ci]
        joined = "".join(asr)
        if _sim(joined, ocr_all) >= min_sim:
            parts = split_text_by_weights(ocr_all, [max(1, len(re.sub(r"\s", "", t))) for t in asr])
            for i, t in zip(ci, parts):
                if t:
                    cues[i].ocr_text, cues[i].text, cues[i].text_conflict = "", t, False
                    cues[i].translation = ""
        else:
            for i in ci:
                cues[i].ocr_text, cues[i].text_conflict = ocr_all, True
    return cues, orphans


# ---------------------------------------------------------------- 3. calm emotion (the user's rule: never as dramatic as the original)
_MILD = {"Happy": "warm, light", "Sad": "slightly sad", "Crying": "sad, soft", "Angry": "firm, restrained", "Shouting": "firm",
         "Fearful": "uneasy", "Worried": "worried", "Surprised": "mildly surprised", "Excited": "lively", "Disgusted": "dismissive",
         "Whispering": "soft, quiet"}
_MED = {"Happy": "cheerful", "Sad": "sad", "Crying": "sad, soft, wavering", "Angry": "stern", "Shouting": "firm, raised",
        "Fearful": "anxious", "Worried": "worried", "Surprised": "surprised", "Excited": "excited", "Disgusted": "disgusted",
        "Whispering": "whispering"}


def calm_style(label, strength=1):
    """Style text for the clone model. 0 = none (plain speech), 1 = mild words, 2 = medium words. Intensity of the ORIGINAL is ignored on purpose."""
    if strength <= 0 or label in ("Normal", "Calm", "", None):
        return ""
    return (_MED if strength >= 2 else _MILD).get(label, "")


def style_for_cue(c, strength=1):
    return calm_style(_label(c), strength)


# ---------------------------------------------------------------- 4. LLM director (evaluation: merge / gender / emotion)
def norm_gender(c):
    g = f"{getattr(c, 'gender', '')} {getattr(c, 'voice_desc', '')}".lower()
    if any(k in g for k in ("female", "woman", "women", "girl", "lady")):
        return "female"
    if any(k in g for k in ("male", "man", "men", "boy")):
        return "male"
    return ""


def direct(cues, llm_json, batch=40, say=None):
    """LLM evaluates our lines. Audio-based gender is NOT overruled (only filled when unknown). -> (notes, merge_ids). Never raises."""
    say = say or (lambda *_: None)
    notes, merge_ids = [], set()
    from app.translator import emotion_raw as ER
    for k in range(0, len(cues), batch):
        part = list(range(k, min(len(cues), k + batch)))
        rows = "\n".join(f"{i}\t{cues[i].speaker or '?'}\t{norm_gender(cues[i]) or '?'}\t{_label(cues[i])}\t"
                         f"{max(0.0, cues[i].start - cues[i - 1].end) if i else 0:.1f}s\t{cues[i].end - cues[i].start:.1f}s\t{cues[i].text}" for i in part)
        prompt = (
            "You are the director of a dub. Rows: id, speaker, gender, emotion, pause before, length, text. Judge ONLY what is certain.\n"
            '- "merge_prev": true when this row is the continuation of the SAME sentence as the previous row (same speaker).\n'
            '- "gender": male/female when the TEXT makes it certain and the row gender is "?" ("gender_conf": high|low).\n'
            '- "emotion"/"intensity": the label (Normal, Calm, Happy, Sad, Angry, Fearful, Worried, Surprised, Excited) and Low/Medium that suits the TEXT, '
            "only when the detected emotion is clearly wrong.\n"
            'Return ONLY JSON {"rows":[{"id":n,"merge_prev":bool,"gender":"","gender_conf":"","emotion":"","intensity":"","note":""}]} listing only rows that need a change.\n\n' + rows)
        try:
            res = (llm_json(prompt) or {}).get("rows") or []
        except Exception as e:  # noqa
            say(f"   director skipped a batch ({str(e)[:60]})"); continue
        for r in res:
            try:
                i = int(r["id"])
            except (KeyError, TypeError, ValueError):
                continue
            if i not in part:
                continue
            c = cues[i]
            if r.get("merge_prev") is True and i > 0:
                merge_ids.add(i); notes.append(f"line {i + 1}: continues line {i}")
            if r.get("gender") in ("male", "female") and not norm_gender(c) and r.get("gender_conf") == "high":
                c.gender = r["gender"]; notes.append(f"line {i + 1}: gender set to {r['gender']} from the text")
            if r.get("emotion"):
                raw = ER.make(label=str(r["emotion"]), intensity=("Low" if r.get("intensity") == "Low" else "Medium"), confidence=0.6)
                ER.set_on_cue(c, raw); notes.append(f"line {i + 1}: emotion -> {raw.label}")
    return notes, merge_ids


def apply_merges(cues, merge_ids, max_len=7.0, gap=1.2):
    """merge_ids = set of indexes that continue the previous row. Only same speaker, short gap, within max_len."""
    out = []
    for i, c in enumerate(cues):
        if i in merge_ids and out:
            p = out[-1]
            if p.speaker == c.speaker and (c.start - p.end) <= gap and (c.end - p.start) <= max_len:
                p.text = _join(p.text, c.text); p.end = c.end; p.translation = ""; p.audio = ""
                continue
        out.append(c)
    return out


# ---------------------------------------------------------------- 5. timing that looks like the original speaking
def plan_tempos(items, lo=0.9, hi=1.25, smooth=0.12, fill=0.97):
    """items = [(speaker, slot_seconds, clip_seconds)]. Returns [(tempo, needs_shortening)].
    tempo > 1 = faster. Fits the slot (t0 = clip / (slot*fill)), never slower than `lo` (no dragging), flags > `hi` for a shorter text.
    Same speaker, lines close together: tempo moves at most `smooth` from the previous line (a voice does not change speed wildly), never past 'fits'."""
    out, prev = [], {}
    for spk, slot, clip in items:
        if clip <= 0 or slot <= 0:
            out.append((1.0, False)); continue
        t0 = clip / (slot * fill)
        need_short = t0 > hi
        t = min(max(t0, lo), hi)
        p = prev.get(spk)
        if p is not None and not need_short:
            t = max(min(max(t, p - smooth), p + smooth), min(t0, hi))
            t = min(max(t, lo), hi)
        if not need_short:
            prev[spk] = t
        out.append((round(t, 3), need_short))
    return out
