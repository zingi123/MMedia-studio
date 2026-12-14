"""Voice library (real human references) and who speaks with which: one character = one voice, chosen by gender."""
from dataclasses import dataclass


@dataclass
class Voice:
    name: str
    gender: str          # male | female
    ref: str             # prepared reference wav (voice_clone.prepare_reference)


class VoiceLibrary:
    def __init__(self, voices):
        self.voices = [Voice(**v) if isinstance(v, dict) else v for v in voices]
        self.by_name = {v.name: v for v in self.voices}

    def get(self, name):
        return self.by_name.get(name)

    def assign(self, cues, manual=None, gender_of=None):
        """Sets cue.voice_name for every cue. -> (speaker->voice name, warnings)."""
        manual = manual or {}
        from .director import norm_gender
        gender_of = gender_of or norm_gender
        spk_gender, order = {}, []
        for c in cues:
            s = c.speaker or "?"
            if s not in order:
                order.append(s)
            g = gender_of(c)
            if g:
                spk_gender.setdefault(s, {}).setdefault(g, 0)
                spk_gender[s][g] += c.end - c.start
        warns, chosen, used = [], {}, set()
        if not self.voices:
            return {}, ["no voices in the library"]
        for s in order:
            if manual.get(s) in self.by_name:
                chosen[s] = manual[s]; used.add(manual[s]); continue
            gs = spk_gender.get(s)
            g = max(gs, key=gs.get) if gs else ""
            pool = [v for v in self.voices if v.gender == g] if g else list(self.voices)
            if not pool:
                warns.append(f"{s}: no {g} voice in the library - another one is used"); pool = list(self.voices)
            free = [v for v in pool if v.name not in used]
            pick = free[0] if free else min(pool, key=lambda v: sum(1 for x in chosen.values() if x == v.name))
            if not free:
                warns.append(f"{s}: only {len(pool)} {g or 'any'} voice(s) - '{pick.name}' is shared")
            if not g:
                warns.append(f"{s}: gender unknown - '{pick.name}' used")
            chosen[s] = pick.name; used.add(pick.name)
        for c in cues:
            c.voice_name = chosen[c.speaker or "?"]
        return chosen, warns
