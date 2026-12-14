"""Hook title '(រឿងពេញ) <hook>' + description + Khmer hashtags/keywords, made from the finished script (after OCR + translation).
The LLM may only use facts that are in the script; offline fallback never raises."""
import json, re

_BAD_FILE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
_TAG_BAD = re.compile(r"[\s#.,;:!?\"'()\[\]{}<>/\\|@$%^&*+=~`-]+")


def safe_filename(name, max_len=120):
    s = _BAD_FILE.sub(" ", name or "").strip(" .")
    s = re.sub(r"\s+", " ", s)
    return (s[:max_len].rstrip(" .") or "video")


def hashtag(word):
    w = _TAG_BAD.sub("", word or "")
    return ("#" + w) if w else ""


def clean_tags(words, base=(), limit=12):
    out, seen = [], set()
    for w in list(base) + list(words or []):
        t = hashtag(str(w))
        if t and t.lower() not in seen:
            seen.add(t.lower()); out.append(t)
    return out[:max(1, limit)]


def final_title(hook, prefix="(រឿងពេញ)", max_len=100):
    h = re.sub(r"\s+", " ", (hook or "").strip())
    if prefix and h.startswith(prefix):
        h = h[len(prefix):].strip()
    t = f"{prefix} {h}".strip()
    if len(t) > max_len:                                   # cut the hook, never the prefix
        room = max(0, max_len - len(prefix) - 1)
        t = f"{prefix} {h[:room].rstrip()}".strip()
    return t


def digest(cues, max_chars=5000):
    """Evenly spread sample of the Khmer (+ original) lines: start, middle and end all count."""
    rows = [(c.translation or "").strip() or (c.text or "").strip() for c in cues]
    rows = [r for r in rows if r]
    if not rows:
        return ""
    total = sum(len(r) + 1 for r in rows)
    if total <= max_chars:
        return "\n".join(rows)
    step = total / max_chars
    keep = [r for i, r in enumerate(rows) if int(i / step) != int((i - 1) / step) or i == 0]
    return "\n".join(keep)[:max_chars]


def fallback(title_hint="", cues=(), prefix="(រឿងពេញ)", base=(), limit=12, title_max=100):
    hook = (title_hint or "").strip() or "រឿងថ្មី"
    return {"title": final_title(hook, prefix, title_max), "summary": "", "keywords": [],
            "hashtags": clean_tags([], base, limit), "source": "offline"}


def make_package(cues, llm_json, title_hint="", prefix="(រឿងពេញ)", base=("#រឿងពេញ",), limit=12, title_max=100):
    """llm_json(prompt) -> dict. Returns {title, summary, keywords, hashtags, source}. Never raises."""
    text = digest(cues)
    if not text:
        return fallback(title_hint, cues, prefix, base, limit, title_max)
    prompt = (
        "You write the Khmer title, description and search words for a dubbed movie/series upload. Use ONLY facts found in the script below; "
        "do not invent names, places or events. Write in natural Khmer people would really type when searching.\n"
        "Return ONLY JSON with keys: "
        '"hook" (Khmer, <= 60 characters, makes a viewer curious but is TRUE to the story, no prefix), '
        '"alt_hooks" (2 other hooks with a different angle: a question / the main character), '
        '"summary" (Khmer, 2-3 short sentences, no spoilers of the ending), '
        '"keywords" (8-14 Khmer search phrases: genre, theme, relationship, setting, kind of story; no single generic words), '
        '"hashtags" (6-12 Khmer words, each one word or a joined phrase, no # sign).\n\n'
        f"HINT (file name): {title_hint}\n\nSCRIPT:\n{text}")
    try:
        r = llm_json(prompt)
        hook = str(r.get("hook") or "").strip()
        if not hook:
            raise ValueError("no hook")
        kws = [str(k).strip() for k in (r.get("keywords") or []) if str(k).strip()][:14]
        tags = clean_tags(r.get("hashtags") or [], base, limit)
        alts = [final_title(str(a), prefix, title_max) for a in (r.get("alt_hooks") or []) if str(a).strip()][:2]
        return {"title": final_title(hook, prefix, title_max), "summary": str(r.get("summary") or "").strip(),
                "keywords": kws, "hashtags": tags, "alternatives": alts, "source": "ai"}
    except Exception as e:  # noqa - the batch must never stop because the title failed
        out = fallback(title_hint, cues, prefix, base, limit, title_max)
        out["source"] = f"offline ({str(e)[:60]})"
        return out


def description_text(pkg):
    parts = [pkg.get("summary", "").strip()]
    if pkg.get("keywords"):
        parts.append("ស្វែងរក: " + " · ".join(pkg["keywords"]))
    if pkg.get("hashtags"):
        parts.append(" ".join(pkg["hashtags"]))
    return "\n\n".join(p for p in parts if p)


def sidecar_text(pkg):
    alt = ("\n\nចំណងជើងផ្សេង:\n" + "\n".join(pkg["alternatives"])) if pkg.get("alternatives") else ""
    return f"{pkg['title']}\n\n{description_text(pkg)}{alt}\n"
