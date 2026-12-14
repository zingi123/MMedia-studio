"""Character bible: who is who (gender, age, role, politeness, how they address each other) + the Khmer spelling of names.
Khmer needs this: pronouns and politeness depend on the relationship. Names are kept per series so episodes agree."""
from normal import naming


def _digest(cues, max_chars=5000):
    rows = [f"{c.speaker or '?'}\t{getattr(c, 'gender', '') or getattr(c, 'voice_desc', '') or '?'}\t{(c.text or '').strip()}" for c in cues if (c.text or "").strip()]
    total = sum(len(r) + 1 for r in rows)
    if total > max_chars:
        step = total / max_chars
        rows = [r for i, r in enumerate(rows) if int(i / step) != int((i - 1) / step) or i == 0]
    return "\n".join(rows)[:max_chars]


def build(cues, llm_json, known_names=None):
    """-> {"speakers": {...}, "names": {original: khmer}}  ({} when the LLM fails: translation simply runs without it)."""
    known = known_names or {}
    prompt = (
        "You prepare a Khmer dub of a story. From the script rows (speaker, gender, text) describe every speaker, and list the personal names.\n"
        'Return ONLY JSON {"speakers":{"<speaker>":{"gender":"male|female|unknown","age":"child|young|adult|elder","role":"short",'
        '"register":"formal|polite|casual|rude","calls":{"<other speaker>":"how they address that person, in Khmer"}}},'
        '"names":{"<name as written>":"<Khmer spelling>"}}. Use only what the rows show; use "unknown" when not sure.\n'
        + (("These Khmer spellings are FIXED, reuse them exactly: " + "; ".join(f"{k}={v}" for k, v in known.items()) + "\n") if known else "")
        + "\nROWS:\n" + _digest(cues))
    try:
        r = llm_json(prompt) or {}
        return {"speakers": r.get("speakers") or {}, "names": {str(k): str(v) for k, v in (r.get("names") or {}).items()}}
    except Exception:  # noqa
        return {}


def merge_names(known, new):
    out = dict(new or {})
    out.update(known or {})                   # what an earlier episode decided always wins
    return out


def to_text(bible, names):
    L = []
    for spk, p in (bible.get("speakers") or {}).items():
        calls = ", ".join(f"calls {o} '{w}'" for o, w in (p.get("calls") or {}).items())
        L.append(f"- {spk}: {p.get('gender', '?')}, {p.get('age', '?')}, {p.get('role', '')}, speaks {p.get('register', '?')}" + (f", {calls}" if calls else ""))
    out = ""
    if L:
        out += ("CHARACTERS: keep the Khmer pronouns, politeness words and gendered endings that fit each character, the SAME every time.\n" + "\n".join(L) + "\n")
    if names:
        out += "NAMES (use exactly): " + "; ".join(f"{k}={v}" for k, v in names.items()) + "\n"
    return out


def judge_context(bible):
    return "\n".join(f"{s}: {p.get('gender', '?')}, {p.get('age', '?')}, {p.get('register', '?')}" for s, p in (bible.get("speakers") or {}).items())
