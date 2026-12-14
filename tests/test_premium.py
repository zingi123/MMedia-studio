import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import normal  # noqa
from test_normal import Fake
from app.translator import emotion_raw as ER
from app.translator.subtitles import Cue
from normal.batch import run_batch
from premium import director as D, tokens as T
from premium.cloner import CloneEngine
from premium.options import PremiumOptions
from premium.pipeline import PremiumPipeline


def ring(tokens, **kw):
    t = [0.0]; slept = []
    pool = T.HFTokenPool(tokens, clock=lambda: t[0], sleep=lambda s: (slept.append(s), t.__setitem__(0, t[0] + s)), **kw)
    return pool, t, slept


def test_ring_goes_forward_then_comes_back_after_waiting():
    pool, t, slept = ring(["a" * 8, "b" * 8, "c" * 8], cooldown=600)
    assert pool.acquire() == "a" * 8 and pool.acquire() == "a" * 8          # sticks to one token until it runs out
    pool.exhausted("a" * 8, 100); assert pool.acquire() == "b" * 8
    pool.exhausted("b" * 8); assert pool.acquire() == "c" * 8
    pool.exhausted("c" * 8, 3600)
    assert pool.acquire() == "a" * 8                                         # all used up: waits for #1 (100 s), then comes back
    assert 100 <= sum(slept) < 700


def test_bad_token_is_skipped_and_state_never_stores_the_token(tmp_path):
    pool, t, _ = ring(["x" * 10, "y" * 10])
    pool._path = tmp_path / "s.json"
    pool.bad("x" * 10); assert pool.acquire() == "y" * 10
    assert "xxxxxxxxxx" not in (tmp_path / "s.json").read_text()
    assert T.parse_tokens("a\n#note\n b ,a") == ["a", "b"]
    assert T.retry_after_seconds("Try again in 0:12:34") == 754 and T.is_quota("429") and T.is_bad_token("401 Unauthorized") and not T.is_bad_token("quota 429 401")


def test_cloner_rotates_on_quota_and_retries_the_same_line(tmp_path):
    pool, t, _ = ring(["a" * 8, "b" * 8], cooldown=600)
    used = []
    ref = tmp_path / "r.wav"; ref.write_bytes(b"r")

    def call(tok, text, reference, cancel):
        used.append(tok)
        if tok == "a" * 8:
            raise RuntimeError("You have exceeded your GPU quota. Try again in 0:10:00")
        p = tmp_path / "src.wav"; p.write_bytes(b"x" * 2000); return str(p)
    eng = CloneEngine(pool, call=call, finish=lambda s, o: Path(o).write_bytes(Path(s).read_bytes()))
    out = eng.synth("សួស្តី", ref, tmp_path / "o.wav", "firm")
    assert used == ["a" * 8, "b" * 8] and Path(out).exists()
    eng.synth("ម្តងទៀត", ref, tmp_path / "o2.wav")
    assert used[-1] == "b" * 8                                                # does not go back to the used-up token
    assert CloneEngine.prepare_text("(ក", "firm") == "(firm) ក" and CloneEngine.prepare_text("ក") == "ក"


def test_emotion_is_calmed_whatever_the_original_intensity():
    assert D.calm_style("Shouting", 1) == "firm" and D.calm_style("Angry", 1) == "firm, restrained"
    assert D.calm_style("Crying", 1) == "sad, soft" and D.calm_style("Angry", 0) == "" and D.calm_style("Normal", 2) == ""
    c = Cue(0, 1, "x"); ER.set_on_cue(c, ER.make("Angry", "High", 0.9))
    assert D.style_for_cue(c, 1) == "firm, restrained"                       # 'High' anger is still spoken restrained


def test_tempo_plan_steady_per_character_and_flags_too_long():
    p = D.plan_tempos([("A", 2, 2.2), ("A", 2, 3.4), ("B", 2, 1.0)])
    assert p[1][1] is True and p[1][0] == 1.25 and p[2][0] == 0.9           # long -> shorten; short -> never dragged below 0.9


class PFake(Fake):
    def analyze(self, video, say=None, cancel=None):
        a = Cue(0, 2.5, "我不知道你在说", speaker="S1", voice_desc="Women"); ER.set_on_cue(a, ER.make("Angry", "High", 0.9))
        b = Cue(3, 5.5, "请你离开这里", speaker="S2", voice_desc="Man")
        c = Cue(6, 8, "再见", speaker="S1", voice_desc="Women")
        return [a, b, c]

    def ocr(self, video, lang, progress=None, cancel=None):
        return [Cue(0, 2.5, "我不知道你在说什么"), Cue(3, 5.5, "请你离开这里")]

    def clone(self, text, reference, out, style="", cancel=None):
        self.tts_n += 1; self.cloned = getattr(self, "cloned", []); self.cloned.append((text, Path(reference).name, style))
        Path(out).parent.mkdir(parents=True, exist_ok=True); Path(out).write_bytes(b"x")
        self.text = getattr(self, "text", {}); self.text[str(out)] = text; return str(out)

    def llm_json(self, prompt):
        if prompt.startswith("You are the director"):
            return {"rows": []}
        return super().llm_json(prompt)


def test_premium_flow_gender_voices_calm_emotion_exact_text(tmp_path):
    refs = {}
    for n in ("dara.wav", "sok.wav"):
        (tmp_path / n).write_bytes(b"r"); refs[n] = str(tmp_path / n)
    o = PremiumOptions(out_dir=str(tmp_path / "out"), exports=["sub_voice"], demucs=False, cache_dir=str(tmp_path / "cache"),
                       voices=[{"name": "Sok", "gender": "male", "ref": refs["sok.wav"]}, {"name": "Dara", "gender": "female", "ref": refs["dara.wav"]}])
    assert o.problems() == []
    f = PFake()
    st = run_batch([str(tmp_path / "a.mp4")], o, svc=f, root=tmp_path / "r", log=lambda *_: None, pipeline=PremiumPipeline)
    d = st.data["videos"][str(tmp_path / "a.mp4")]
    assert d["status"] in ("done", "review"), d
    by_ref = {(t, r) for t, r, s in f.cloned}
    assert any(r == "dara.wav" for _, r in by_ref) and any(r == "sok.wav" for _, r in by_ref)       # woman -> female voice, man -> male voice
    angry = [s for t, r, s in f.cloned if r == "dara.wav" and "ខ្មែរ 我不知道你在说什么" in t]
    assert angry and angry[0] == "firm, restrained"                                                    # exact OCR text + calmed anger
    assert (tmp_path / "out").exists() and d["title"].startswith("(រឿងពេញ)")


def test_premium_needs_a_voice():
    assert any("reference voice" in p for p in PremiumOptions(out_dir="x").problems())


# ------------------------------------------------------------------ new in this round
from normal.pipeline import NormalPipeline
from normal.pilot import run_pilot
from normal import review as RV
from premium import bible as BB


def _popts(tmp_path, **kw):
    refs = []
    for n in ("dara.wav", "sok.wav"):
        (tmp_path / n).write_bytes(b"r"); refs.append(str(tmp_path / n))
    return PremiumOptions(out_dir=str(tmp_path / "out"), exports=["sub_voice"], demucs=False, cache_dir=str(tmp_path / "cache"),
                          voices=[{"name": "Sok", "gender": "male", "ref": refs[1]}, {"name": "Dara", "gender": "female", "ref": refs[0]}], **kw)


class BFake(PFake):
    def llm_json(self, prompt):
        if prompt.startswith("You prepare"):
            self.bible_prompt = prompt
            return {"speakers": {"S1": {"gender": "female", "age": "adult", "role": "wife", "register": "polite", "calls": {"S2": "ប្តី"}}},
                    "names": {"张三": "ចាង សាន"}}
        return super().llm_json(prompt)

    def translate(self, cues, lang, progress=None, cancel=None):
        self.glossary_seen = getattr(self, "glossary", "")
        super().translate(cues, lang, progress, cancel)

    def cut(self, video, seconds, out):
        Path(out).write_bytes(b"clip"); self.cut_args = (seconds,); return str(out)

    def analyze(self, video, say=None, cancel=None):
        return super().analyze(video, say, cancel)


def test_local_gpu_clone_first_then_ring_when_it_fails(tmp_path):
    pool, t, _ = ring(["a" * 8])
    ref = tmp_path / "r.wav"; ref.write_bytes(b"r")
    log = []

    def local_ok_fn(text, reference, out, cancel):
        log.append("local"); Path(out).write_bytes(b"x" * 2000)

    def local_bad(text, reference, out, cancel):
        log.append("local"); raise RuntimeError("CUDA out of memory")
    hf = []

    def call(tok, text, reference, cancel):
        hf.append(tok); p = tmp_path / "s.wav"; p.write_bytes(b"x" * 2000); return str(p)
    fin = lambda s, o: Path(o).write_bytes(Path(s).read_bytes())
    e = CloneEngine(pool, call=call, finish=fin, local=local_ok_fn, local_ok=lambda: True)
    e.synth("ក", ref, tmp_path / "1.wav"); assert log == ["local"] and hf == []                       # no quota used
    e = CloneEngine(pool, call=call, finish=fin, local=local_bad, local_ok=lambda: True)
    e.synth("ក", ref, tmp_path / "2.wav"); e.synth("ខ", ref, tmp_path / "3.wav"); e.synth("គ", ref, tmp_path / "4.wav")
    assert log.count("local") == 1 + 2 and len(hf) == 3                                                # after 2 failures it stops trying local
    e = CloneEngine(pool, call=call, finish=fin, local=local_bad, local_ok=lambda: True, mode="local_only")
    try:
        e.synth("ក", ref, tmp_path / "5.wav"); assert False
    except RuntimeError:
        pass
    e = CloneEngine(pool, call=call, finish=fin, local=local_ok_fn, local_ok=lambda: True, mode="hf_only")
    n = len(hf); e.synth("ក", ref, tmp_path / "6.wav"); assert len(hf) == n + 1


def test_bible_names_stay_the_same_across_episodes(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIASTUDIO_HOME", str(tmp_path / "home"))
    f = BFake()
    o = _popts(tmp_path, series="រឿង A")
    run_batch([str(tmp_path / "e1.mp4")], o, svc=f, root=tmp_path / "r1", log=lambda *_: None, pipeline=PremiumPipeline)
    assert "ចាង សាន" in f.glossary_seen and "S1: female" in f.glossary_seen and "calls S2 'ប្តី'" in f.glossary_seen
    assert (tmp_path / "home" / "series").exists()
    f2 = BFake()
    run_batch([str(tmp_path / "e2.mp4")], o, svc=f2, root=tmp_path / "r2", log=lambda *_: None, pipeline=PremiumPipeline)
    assert "ចាង សាន" in f2.bible_prompt                                                                # episode 2 is told the fixed spelling
    assert BB.merge_names({"a": "ក"}, {"a": "ខ", "b": "គ"}) == {"a": "ក", "b": "គ"}


def test_review_fix_one_line_voice_only_that_line_and_reexport(tmp_path):
    f = BFake(); o = _popts(tmp_path)
    st = run_batch([str(tmp_path / "a.mp4")], o, svc=f, root=tmp_path / "r", log=lambda *_: None, pipeline=PremiumPipeline)
    v = str(tmp_path / "a.mp4")
    projs = RV.list_projects(tmp_path / "r")
    assert len(projs) == 1 and projs[0][0] == v
    pl = PremiumPipeline.resume(projs[0][3], o, f, log=lambda *_: None)
    assert len(pl.cues) == 3 and pl.pkg["title"].startswith("(រឿងពេញ)")
    n = f.tts_n
    pl.redo_lines({1: "អត្ថបទថ្មី"})
    assert f.tts_n == n + 1 and pl.cues[1].translation == "អត្ថបទថ្មី"                              # ONLY line 2 was voiced again
    outs = pl.reexport()
    assert any(x.endswith(".mp4") for x in outs)
    assert 1 in {int(k) for k in pl.sigs}


def test_pilot_runs_the_first_seconds_in_its_own_folder(tmp_path):
    f = BFake(); o = _popts(tmp_path)
    r = run_pilot(str(tmp_path / "a.mp4"), 60, o, f, tmp_path / "r", PremiumPipeline, log=lambda *_: None)
    assert f.cut_args == (60,) and any("pilot" in x for x in r["outputs"])
    assert not (tmp_path / "out").exists(), "the pilot must not write into your real output folder"


def test_shared_voice_cache_timings_and_title_alternatives(tmp_path):
    o = _popts(tmp_path)
    f = BFake()
    r = run_batch([str(tmp_path / "a.mp4")], o, svc=f, root=tmp_path / "r", log=lambda *_: None, pipeline=PremiumPipeline)
    d = r.data["videos"][str(tmp_path / "a.mp4")]
    assert [n for n, _ in d["timings"]][:3] == ["text", "gaps", "translate"] and d["work"]
    n1 = f.tts_n
    f2 = BFake()
    run_batch([str(tmp_path / "b.mp4")], o, svc=f2, root=tmp_path / "r2", log=lambda *_: None, pipeline=PremiumPipeline)
    assert f2.tts_n == 0 < n1, "same lines + same voice are not made twice"
    from normal import naming
    pkg = naming.make_package([Cue(0, 1, "a", "ក")], lambda p: {"hook": "ក", "alt_hooks": ["ខ", "គ"]})
    assert len(pkg["alternatives"]) == 2 and "ចំណងជើងផ្សេង" in naming.sidecar_text(pkg)
