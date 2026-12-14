"""LLM judge for the Khmer: 'ok or not yet' per line (complete meaning, natural SPOKEN Khmer, nothing Chinese left, fits the length)."""
import re

_FOREIGN = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af]")


def rule_flags(cues, max_cps=None):
    """Cheap checks first. -> {idx: reason}."""
    out = {}
    for i, c in enumerate(cues):
        t = (c.translation or "").strip()
        if (c.text or "").strip() and not t:
            out[i] = "no Khmer"
        elif _FOREIGN.search(t):
            out[i] = "foreign letters left"
        elif max_cps and t:
            slot = max(0.3, c.end - c.start)
            if len(t.replace(" ", "")) / slot > max_cps:
                out[i] = f"too long for {slot:.1f}s"
    return out


def judge(cues, llm_json, idxs=None, batch=40, rounds=2, say=None, multi_voice=False, context=""):
    """Asks the LLM which lines are NOT ok and applies its fixes. Returns {idx: last_reason} of lines still not ok. Never raises."""
    say = say or (lambda *_: None)
    todo = list(range(len(cues))) if idxs is None else list(idxs)
    left = {}
    for rnd in range(rounds):
        nxt = []
        for k in range(0, len(todo), batch):
            part = [i for i in todo[k:k + batch] if (cues[i].translation or "").strip()]
            if not part:
                continue
            rows = "\n".join(f"{i}\t{cues[i].end - cues[i].start:.1f}s\t" + (f"{getattr(cues[i], 'gender', '') or '?'}\t" if multi_voice else "") +
                             f"{(cues[i].text or '').strip()}\t{cues[i].translation.strip()}" for i in part)
            prompt = (
                "You check a Khmer dub script. Each row: id, time slot, " + ("speaker gender, " if multi_voice else "") + "original, Khmer.\n"
                "A row is NOT ok when: the meaning is incomplete or wrong, the Khmer is stiff written Khmer instead of natural SPOKEN Khmer, "
                "Chinese/Japanese/Korean letters remain, " + ("a gendered ending does not match the speaker gender (male: បាទ, female: ចាស; use the speaker's own form), " if multi_voice else "a gendered ending (បាទ/ចាស) does not suit ONE male narrator voice (use a neutral form), ") +
                "or it is clearly too long to say in the time slot.\n"
                'Return ONLY JSON: {"bad":[{"id":number,"reason":"short","fix":"corrected Khmer, same meaning, spoken, not longer than needed"}]}. '
                'Rows that are fine must NOT be listed.\n\n' + (('CHARACTERS (keep each one consistent):\n' + context + '\n\n') if context else '') + rows)
            try:
                bad = (llm_json(prompt) or {}).get("bad") or []
            except Exception as e:  # noqa
                say(f"   judge skipped a batch ({str(e)[:70]})")
                continue
            for b in bad:
                try:
                    i, fix = int(b["id"]), str(b.get("fix") or "").strip()
                except (KeyError, TypeError, ValueError):
                    continue
                if i in part and fix and fix != cues[i].translation:
                    cues[i].translation = fix
                    cues[i].audio = ""                      # the voice of the old text is stale
                    nxt.append(i); left[i] = str(b.get("reason") or "")
        todo = nxt
        if not todo:
            break
    return left
