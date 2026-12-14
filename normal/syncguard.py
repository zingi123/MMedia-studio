"""Sync Guard: does the Khmer voice fit the slot where the character talks?  Pure numbers - no audio is re-analysed
(we know the length of every clip we place).  Thresholds are PROPOSALS: tune on real videos."""
import hashlib
from dataclasses import dataclass, field

LIMITS = {"start_err": 0.15, "end_over": 0.30, "ratio_hi": 1.05, "ratio_lo": 0.80, "tempo_warn": 1.25, "tempo_max": 1.40, "short_slot": 1.0}


@dataclass
class SyncRow:
    idx: int
    status: str = "ok"            # ok | long | short | start | tempo | missing
    reasons: list = field(default_factory=list)
    clip: float = 0.0
    slot: float = 0.0
    over: float = 0.0
    ratio: float = 0.0


def audio_sig(text, voice, speed=1.0):
    """Fingerprint of what a clip was made from: text edited later => clip is STALE (subtitle and voice would disagree)."""
    return hashlib.sha1(f"{(text or '').strip()}|{voice}|{round(float(speed), 3)}".encode("utf8")).hexdigest()[:16]


def stale(cues, sigs, voice, speeds=None):
    """idx of lines whose Khmer text changed since the voice was made. sigs = {idx: sig at generation time}."""
    out = []
    for i, c in enumerate(cues):
        if i in sigs and sigs[i] != audio_sig(c.translation, voice, (speeds or {}).get(i, 1.0)):
            out.append(i)
    return out


def speech_onset(speech, c, back=0.5):
    for a, b in speech or []:
        if b > c.start - back and a < c.end:
            return max(a, c.start - back)
    return None


def measure(cues, durations, speech=None, tempos=None, limits=None):
    """durations {idx: clip seconds}. speech = original speech intervals (character really talking) when known."""
    L = dict(LIMITS, **(limits or {}))
    rows = []
    for i, c in enumerate(cues):
        if not (c.translation or "").strip() or not getattr(c, "use_voice", True):
            continue
        r = SyncRow(i)
        d = durations.get(i, 0.0)
        r.slot, r.clip = max(0.01, c.end - c.start), d
        if d <= 0:
            r.status, r.reasons = "missing", ["no voice clip"]
            rows.append(r); continue
        r.ratio, r.over = d / r.slot, d - r.slot
        t = (tempos or {}).get(i)
        if r.over > L["end_over"] and r.ratio > L["ratio_hi"]:
            r.status = "long"; r.reasons.append(f"voice {r.over:.2f}s longer than the slot")
        elif r.ratio < L["ratio_lo"] and r.slot >= L["short_slot"]:
            r.status = "short"; r.reasons.append(f"voice ends early ({r.ratio:.0%} of the slot)")
        if t and t > L["tempo_warn"]:
            r.reasons.append(f"rushed x{t:.2f}")
            if t > L["tempo_max"] and r.status == "ok":
                r.status = "tempo"
        on = speech_onset(speech, c)
        if on is not None and abs(on - c.start) > L["start_err"] and r.status == "ok":
            r.reasons.append(f"character starts {on - c.start:+.2f}s from the line start")
            r.status = "start"
        rows.append(r)
    return rows


def summary(rows, ok_ratio=0.95):
    n = len(rows)
    ok = sum(1 for r in rows if r.status in ("ok", "short"))
    score = 1.0 if n == 0 else ok / n
    bad = [r for r in rows if r.status not in ("ok", "short")]
    return {"lines": n, "ok": ok, "score": round(score, 3), "passed": score >= ok_ratio and not any(r.status == "missing" for r in rows),
            "bad": [(r.idx, r.status, "; ".join(r.reasons)) for r in bad]}


def shorten_target(text, row):
    """Characters to aim for when a line must be rewritten shorter."""
    if row.clip <= 0:
        return len(text)
    return max(4, int(len(text) * (row.slot * 1.02) / row.clip))
