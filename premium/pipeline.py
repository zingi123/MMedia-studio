"""ONE video through the Premium flow. Reuses Normal's steps for translate / judge / voice threads / Sync Guard / title / export / deliver.
 1 analyze (Smart Script: speakers, gender, emotion; lines split on speaker change, pause, emotion change)
 2 merge tiny fragments  3 exact on-screen text (OCR fusion)  4 LLM director  5 voice per character by gender
 6 translate  7 judge (gender-aware)  8 cloned real-human voice (token ring)  9 tempo per character  10 Sync Guard  11 title  12 export/deliver"""
from normal.pipeline import NormalPipeline
from normal import syncguard as SG
from . import director as D
from .voices import VoiceLibrary
from . import bible as BB
from normal.series import Series
import os
from pathlib import Path


class PremiumPipeline(NormalPipeline):
    multi_voice = True

    def __init__(self, video, opts, svc, work_dir, log=print, cancel=None, drive=None):
        super().__init__(video, opts, svc, work_dir, log, cancel, drive)
        self.o.tts_threads = max(1, int(getattr(opts, "clone_threads", 2)))
        self.lib = VoiceLibrary(opts.voices)
        self.speech = []
        self.orphans = []

    # ---- 1-5
    def read_text(self):
        o = self.o
        self.say("① Analysing speech: who speaks, gender, emotion, pauses (Smart Script) ...")
        cues = list(self.svc.analyze(str(self.video), self.say, self._cancel))
        if not cues:
            raise RuntimeError("no speech was found in this video")
        self.say(f"   {len(cues)} speech lines")
        cues = D.merge_fragments(cues, o.max_line, o.min_line)
        if o.use_ocr:
            self.check()
            ocr = self.svc.ocr(str(self.video), o.src_lang, None, self._cancel)
            cues, self.orphans = D.fuse_ocr(cues, ocr, o.ocr_min_sim)
            fused = sum(1 for c in cues if not c.text_conflict)
            conf = sum(1 for c in cues if c.text_conflict)
            self.say(f"② On-screen text: {fused} line(s) use the exact subtitle, {conf} disagree (kept the speech text), {len(self.orphans)} caption(s) without speech")
            if conf:
                self.notes.append(f"{conf} line(s): speech and subtitle text disagree")
        self.cues = cues
        if o.director_ai:
            self.check()
            notes, merge = D.direct(self.cues, self.svc.llm_json, say=self.say)
            if merge:
                self.cues = D.apply_merges(self.cues, merge, o.max_line)
            self.say(f"③ Director: {len(notes)} change(s)" + (f", {len(merge)} merge(s)" if merge else ""))
        chosen, warns = self.lib.assign(self.cues, o.speaker_voice)
        self.say("④ Voices: " + ", ".join(f"{s}→{v}" for s, v in chosen.items()))
        for w in warns:
            self.say("   ! " + w)
        self.notes += [w for w in warns if "no " in w and "voice in the library" in w]
        self.speech = [(c.start, c.end) for c in self.cues]

    def fill_gaps(self):                 # Premium lines come from the speech itself, so there is no 'speech without subtitle' gap to fill
        pass

    # ---- 8: real-human cloned voice
    def _synth_one(self, i):
        c = self.cues[i]
        v = self.lib.get(c.voice_name)
        if v is None:
            raise RuntimeError(f"no voice '{c.voice_name}' in the library")
        style = D.style_for_cue(c, self.o.emotion_strength)
        sig = SG.audio_sig(c.translation, f"{v.name}|{style}")
        out = self.cache / "clone" / f"{sig}.wav"
        if not out.exists():
            self.svc.clone(c.translation, v.ref, out, style, self._cancel)
        c.audio = str(out)
        self.sigs[i] = sig

    # ---- character bible + series names, BEFORE translating (Khmer pronouns / politeness / name spelling)
    def pre_translate(self):
        self.check()
        home = os.environ.get("MEDIASTUDIO_HOME") or str(Path.home() / "MediaStudioNormal")
        series = Series(self.o.series, home) if getattr(self.o, "series", "") else None
        known = series.glossary() if series else {}
        self.bible = BB.build(self.cues, self.svc.llm_json, known)
        names = BB.merge_names(known, self.bible.get("names"))
        self.svc.glossary = BB.to_text(self.bible, names)
        self.judge_context = BB.judge_context(self.bible)
        if series and names:
            series.save(names)
        self.say(f"⑤ Character bible: {len(self.bible.get('speakers', {}))} character(s), {len(names)} name(s)" + (f" (series '{self.o.series}')" if series else ""))
