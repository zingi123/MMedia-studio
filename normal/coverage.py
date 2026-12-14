"""Where is someone speaking (original audio) but no subtitle line exists?  Pure functions + a fill ladder (callables, so they are testable)."""
import re, subprocess


def speech_intervals_ffmpeg(video, ffmpeg, noise_db=-35, min_silence=0.35, min_speech=0.25):
    """Speech = everything that is not silence (ffmpeg silencedetect). Crude on loud music: prefer vocals.wav when it exists."""
    r = subprocess.run([ffmpeg, "-hide_banner", "-nostats", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                        "-af", f"silencedetect=noise={noise_db}dB:d={min_silence}", "-f", "null", "-"],
                       capture_output=True, text=True, errors="replace")
    log = r.stderr
    dur = re.search(r"Duration:\s*(\d+):(\d+):([\d.]+)", log)
    total = (int(dur[1]) * 3600 + int(dur[2]) * 60 + float(dur[3])) if dur else 0.0
    starts = [float(x) for x in re.findall(r"silence_start:\s*([\d.]+)", log)]
    ends = [float(x) for x in re.findall(r"silence_end:\s*([\d.]+)", log)]
    sil = []
    for i, s in enumerate(starts):
        sil.append((s, ends[i] if i < len(ends) else total))
    out, pos = [], 0.0
    for s, e in sil:
        if s - pos >= min_speech:
            out.append((pos, s))
        pos = max(pos, e)
    if total - pos >= min_speech:
        out.append((pos, total))
    return out


def covered(a0, a1, cues, tol=0.25):
    """Seconds of [a0,a1] that lie inside some cue (cue edges widened by tol)."""
    s = 0.0
    for c in cues:
        lo, hi = max(a0, c.start - tol), min(a1, c.end + tol)
        if hi > lo:
            s += hi - lo
    return min(s, a1 - a0)


def find_gaps(speech, cues, min_len=0.8, min_uncovered=0.6):
    """[(t0,t1)] where speech goes on but no cue covers it. Short blips (< min_len) are ignored (breath, noise)."""
    out = []
    for a0, a1 in speech:
        if a1 - a0 < min_len:
            continue
        un = (a1 - a0) - covered(a0, a1, cues)
        if un >= min_uncovered:
            out.append((a0, a1))
    return out


def coverage_ratio(speech, cues):
    tot = sum(b - a for a, b in speech)
    return 1.0 if tot <= 0 else sum(covered(a, b, cues) for a, b in speech) / tot


def fill_gaps(gaps, rungs, make_cue, say=None, min_chars=1):
    """rungs = [(name, fn(t0,t1)->text)] cheapest first. Each gap climbs the ladder until a rung returns text; the rest are 'unresolved'.
    Returns (new_cues, unresolved). Stops per gap - never loops forever (a gap may have no subtitle at all: music, ambience)."""
    say = say or (lambda *_: None)
    new, left = [], []
    for g in gaps:
        got = None
        for name, fn in rungs:
            try:
                t = (fn(g[0], g[1]) or "").strip()
            except Exception as e:  # noqa
                say(f"   gap {g[0]:.1f}-{g[1]:.1f}s: {name} failed ({str(e)[:60]})")
                continue
            if len(t) >= min_chars:
                got = (name, t)
                break
        if got:
            say(f"   gap {g[0]:.1f}-{g[1]:.1f}s filled by {got[0]}")
            new.append(make_cue(g[0], g[1], got[1]))
        else:
            left.append(g)
    return new, left
