"""ONE video through the Normal flow. Steps (all go through `svc`, so it is testable):
 1 OCR -> 2 gap fill -> 3 translate until done -> 4 LLM judge -> 5 Piseth voice (threads + shared cache) -> 6 fit speed
 -> 7 Sync Guard (+ shorten & redo, max 2 rounds) -> 8 hook title/description/hashtags -> 9 export -> 10 deliver.
The script is saved to project.json after the main steps: a crashed video resumes, and the Review page can fix single lines later."""
import dataclasses, json, os, shutil, time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

from . import coverage as CV, judge as JD, naming as NM, syncguard as SG


class Stopped(Exception):
    pass


def _cue_cls():
    from app.translator.subtitles import Cue
    return Cue


class NormalPipeline:
    multi_voice = False

    def __init__(self, video, opts, svc, work_dir, log=print, cancel=None, drive=None):
        self.video, self.o, self.svc = Path(video), opts, svc
        self.work = Path(work_dir); self.work.mkdir(parents=True, exist_ok=True)
        self.say = lambda m: log(str(m))
        self._cancel = cancel or (lambda: False)
        self.drive = drive
        self.sigs, self.cues, self.notes, self.timings = {}, [], [], []
        self.speech, self.pkg, self.sync_summary = [], None, {"lines": 0, "ok": 0, "score": 1.0, "passed": True, "bad": []}
        home = os.environ.get("MEDIASTUDIO_HOME") or str(Path.home() / "MediaStudioNormal")
        self.cache = Path(getattr(opts, "cache_dir", "") or Path(home) / "cache")

    def check(self):
        if self._cancel():
            raise Stopped("stopped")

    def _step(self, name, fn, *a):
        t = time.time()
        try:
            return fn(*a)
        finally:
            self.timings.append((name, round(time.time() - t, 1)))

    # ------------------------------------------------------------------ project file (resume + Review page)
    @property
    def project_path(self):
        return self.work / "project.json"

    def save_project(self, stage):
        d = {"stage": stage, "video": str(self.video), "cues": [dataclasses.asdict(c) for c in self.cues],
             "sigs": {str(k): v for k, v in self.sigs.items()}, "pkg": self.pkg, "notes": self.notes, "speech": self.speech,
             "sync": self.sync_summary, "timings": self.timings}
        tmp = self.project_path.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False), encoding="utf8")
        os.replace(tmp, self.project_path)

    @classmethod
    def resume(cls, work_dir, opts, svc, log=print, cancel=None, drive=None):
        d = json.loads((Path(work_dir) / "project.json").read_text(encoding="utf8"))
        self = cls(d["video"], opts, svc, work_dir, log, cancel, drive)
        C = _cue_cls(); known = {f.name for f in dataclasses.fields(C)}
        self.cues = [C(**{k: v for k, v in c.items() if k in known}) for c in d["cues"]]
        self.sigs = {int(k): v for k, v in d.get("sigs", {}).items()}
        self.pkg, self.notes = d.get("pkg"), d.get("notes", [])
        self.speech = [tuple(x) for x in d.get("speech", [])]
        self.sync_summary = d.get("sync") or self.sync_summary
        self.stage = d.get("stage", "")
        return self

    # ------------------------------------------------------------------ steps
    def read_text(self):
        self.say("① OCR: reading the on-screen subtitle ...")
        self.cues = list(self.svc.ocr(str(self.video), self.o.src_lang, None, self._cancel))
        if not self.cues:
            raise RuntimeError("no burned-in subtitle was found. Normal reads on-screen text (use Premium for speech-only videos).")
        self.say(f"   {len(self.cues)} subtitle lines")

    def fill_gaps(self):
        self.check()
        self.speech = self.svc.speech(str(self.video))
        before = CV.coverage_ratio(self.speech, self.cues)
        gaps = CV.find_gaps(self.speech, self.cues)
        self.say(f"② Coverage {before:.0%}; {len(gaps)} gap(s) where someone talks but no subtitle was read")
        if not gaps:
            return
        new, left = CV.fill_gaps(gaps, self.svc.gap_rungs(str(self.video), self.o.src_lang), self.svc.make_cue, self.say)
        self.cues = sorted(self.cues + new, key=lambda c: c.start)
        after = CV.coverage_ratio(self.speech, self.cues)
        self.say(f"   coverage {before:.0%} -> {after:.0%}; {len(left)} gap(s) unresolved (probably no subtitle: music / ambience)")
        if left:
            self.notes.append(f"{len(left)} speech gap(s) without text: " + ", ".join(f"{a:.0f}-{b:.0f}s" for a, b in left[:6]))

    def translate(self):
        self.check()
        self.say("③ Translating (natural spoken Khmer; retries until every line is done) ...")
        self.svc.translate(self.cues, self.o.src_lang, None, self._cancel)

    def review(self):
        self.check()
        self.say("④ LLM judge: complete? natural Khmer? right gender / register? ...")
        flags = JD.rule_flags(self.cues, max_cps=getattr(self, "max_cps", None))
        left = JD.judge(self.cues, self.svc.llm_json, say=self.say, multi_voice=self.multi_voice, context=getattr(self, "judge_context", ""))
        self.say(f"   rule flags {len(flags)}, LLM fixed {len(left)} line(s)")

    def audio_path(self, sig):
        return self.cache / "tts" / f"{sig}.mp3"

    def _synth_one(self, i):
        c = self.cues[i]
        sig = SG.audio_sig(c.translation, self.o.voice)
        out = self.audio_path(sig)
        out.parent.mkdir(parents=True, exist_ok=True)
        if not out.exists():
            self.svc.tts(c.translation, out, self.o.voice, 1.0)
        c.audio, c.voice_type, c.gender = str(out), "Male", "male"
        self.sigs[i] = sig

    def voices(self, only=None):
        self.check()
        idxs = [i for i, c in enumerate(self.cues) if c.translation.strip() and (only is None or i in only)
                and not (c.audio and Path(c.audio).exists())]
        if not idxs:
            return
        self.say(f"⑤ Voice: {len(idxs)} line(s), {self.o.tts_threads} at a time, shared cache")
        todo, errs = idxs, []
        for rnd in range(3):
            workers = max(1, self.o.tts_threads // (2 ** rnd))
            fails, errs = [], []
            with ThreadPoolExecutor(max_workers=workers) as ex:
                futs = {ex.submit(self._synth_one, i): i for i in todo}
                for f in as_completed(futs):
                    try:
                        f.result()
                    except Stopped:
                        raise
                    except Exception as e:  # noqa
                        fails.append(futs[f]); errs.append(str(e)[:80])
            if not fails:
                break
            self.say(f"   round {rnd + 1}: {len(fails)} failed ({errs[0]}) - again with fewer at once")
            time.sleep(3)
            todo = fails
        if errs:
            self.notes.append(f"{len(todo)} voice line(s) could not be made")
        have = [i for i in idxs if self.cues[i].audio and Path(self.cues[i].audio).exists()]
        if have:
            self.svc.fit(self.cues, have, self.work / "fit", None, self._cancel)

    def sync(self):
        self.say("⑥ Sync Guard: does the voice fit where the character talks? ...")
        rows = []
        for rnd in range(3):
            self.check()
            dur = {i: self.svc.clip_seconds(c.audio) for i, c in enumerate(self.cues) if c.audio and Path(c.audio).exists()}
            rows = SG.measure(self.cues, dur, self.speech)
            longs = [r for r in rows if r.status == "long"]
            if not longs or rnd == 2:
                break
            self.say(f"   round {rnd + 1}: {len(longs)} line(s) too long -> shorter Khmer, voice again")
            rows_by = {r.idx: r for r in longs}
            part = "\n".join(f"{i}\t{self.cues[i].translation}\t{SG.shorten_target(self.cues[i].translation, rows_by[i])}" for i in rows_by)
            try:
                res = self.svc.llm_json(
                    "Shorten each Khmer dub line to about the target character count, same meaning, natural spoken Khmer. "
                    'Rows: id, text, target_chars. Return ONLY JSON {"lines":[{"id":number,"text":"..."}]}.\n' + part)
                for o in res.get("lines", []):
                    i, t = int(o["id"]), str(o.get("text") or "").strip()
                    if i in rows_by and t:
                        self.cues[i].translation, self.cues[i].audio = t, ""
            except Exception as e:  # noqa
                self.notes.append(f"shorten failed: {str(e)[:60]}"); break
            self.voices(only=set(rows_by))
        self.sync_summary = SG.summary(rows)
        s = self.sync_summary
        self.say(f"   sync {s['ok']}/{s['lines']} ({s['score']:.0%}) {'PASS' if s['passed'] else 'NEEDS REVIEW'}")

    def package(self):
        self.check()
        self.say("⑦ Hook title + description + hashtags ...")
        hint = self.video.stem
        if self.o.title_ai:
            self.pkg = NM.make_package(self.cues, self.svc.llm_json, hint, self.o.title_prefix, self.o.base_hashtags,
                                       self.o.hashtags_max, self.o.title_max)
        else:
            self.pkg = NM.fallback(hint, self.cues, self.o.title_prefix, self.o.base_hashtags, self.o.hashtags_max, self.o.title_max)
        self.say("   " + self.pkg["title"])

    def export_all(self, bg=None):
        self.check()
        if self.pkg is None:
            self.package()
        total = self.svc.duration(str(self.video))
        voice_wav = self.work / "voice_track.wav"
        self.svc.build_track(self.cues, total, voice_wav, None, self._cancel)
        bg_wav = None
        if bg is not None:
            bg.wait(self._cancel)
            bg_wav = self.svc.bg_wav(str(self.video)) if getattr(bg, "state", "") == "done" else None
            self.say("⑧ Demucs " + ("done: original music kept" if bg_wav else "unavailable: dub without original music"))
        elif self.o.demucs:
            bg_wav = self.svc.bg_wav(str(self.video))              # stems made earlier (resume / Review re-export)
        base = NM.safe_filename(self.pkg["title"])
        suffix = {"sub_voice": ".mp4", "voice": " [no sub].mp4", "audio": ".mp3"}
        outs = []
        for kind in self.o.exports:
            f = self.work / "out" / (base + suffix[kind])
            f.parent.mkdir(parents=True, exist_ok=True)
            self.say(f"⑨ Export {kind} ...")
            self.svc.export(kind, str(self.video), f, self.cues, voice_wav, bg_wav, None, self._cancel)
            outs.append(f)
        side = self.work / "out" / (base + ".txt")
        side.write_text(NM.sidecar_text(self.pkg), encoding="utf8")
        return outs + [side]

    def deliver(self, files):
        done = []
        out_dir = Path(self.o.out_dir) if self.o.out_dir else None
        if out_dir and (self.o.dest == "local" or self.o.keep_local):
            out_dir.mkdir(parents=True, exist_ok=True)
            for f in files:
                dst = out_dir / f.name
                n = 2
                while dst.exists():
                    dst = out_dir / f"{f.stem} ({n}){f.suffix}"; n += 1
                shutil.copy2(f, dst)
                done.append(str(dst))
        if self.o.dest == "drive":
            fid = self.drive.ensure_folder(self.o.drive_folder, self.o.drive_folder_id)
            self.o.drive_folder_id = fid
            for f in files:
                r = self.drive.upload(f, fid)
                done.append(r.get("webViewLink") or f"drive:{r.get('id')}")
            self.say(f"   uploaded {len(files)} file(s) to Drive folder '{self.o.drive_folder}'")
        return done

    # ------------------------------------------------------------------ Review page: fix single lines afterwards
    def redo_lines(self, changes):
        """changes = {line index: new Khmer text, or None to just make the voice again}. Only those lines are voiced again."""
        for i, t in changes.items():
            if t is not None and t.strip():
                self.cues[i].translation = t.strip()
            self.cues[i].audio = ""; self.cues[i].use_voice = True
        self.voices(only=set(changes))
        self.sync()
        self.save_project("edited")
        return self.sync_summary

    def reexport(self):
        files = self.export_all(None)
        outs = self.deliver(files)
        self.save_project("exported")
        return outs

    # ------------------------------------------------------------------ run
    def pre_translate(self):
        pass

    def run(self):
        bg = self.svc.demucs_start(str(self.video)) if self.o.demucs else None
        try:
            self._step("text", self.read_text)
            self._step("gaps", self.fill_gaps)
            self._step("translate", self._translate_all)
            self._step("judge", self.review)
            self.save_project("scripted")
            self._step("voices", self.voices)
            self._step("sync", self.sync)
            self._step("title", self.package)
            self.save_project("voiced")
            files = self._step("export", self.export_all, bg)
            outs = self.deliver(files)
            self.save_project("done")
        except Exception:
            if bg is not None:
                try:
                    bg.stop()
                except Exception:  # noqa
                    pass
            raise
        s = self.sync_summary
        status = "done" if s["passed"] and not self.notes else "review"
        self.say("⏱ " + ", ".join(f"{n} {t:.0f}s" for n, t in self.timings))
        return {"status": status, "title": self.pkg["title"], "outputs": outs, "sync": s, "detail": "; ".join(self.notes),
                "timings": self.timings, "work": str(self.work)}

    def _translate_all(self):
        self.pre_translate()
        self.translate()
