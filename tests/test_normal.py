import sys, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import normal  # noqa - sets sys.path / home
from normal.options import NormalOptions
from normal.batch import run_batch
from normal import naming, syncguard as SG, coverage as CV
from app.translator.subtitles import Cue


class Fake:
    """Replaces every heavy engine. Records what the pipeline asked for."""
    def __init__(self, fail_video=None):
        self.fail_video, self.calls, self.tts_n, self.clip_calls = fail_video, [], 0, 0

    def ocr(self, video, lang, progress=None, cancel=None):
        if self.fail_video and self.fail_video in video:
            return []
        return [Cue(0, 2, "你好"), Cue(6, 8, "再见")]

    def speech(self, video):
        return [(0, 2.1), (3, 5), (6, 8)]                       # 3-5 s: someone talks, OCR missed it

    def gap_rungs(self, video, lang):
        return [("dense OCR", lambda a, b: ""), ("wide OCR", lambda a, b: "你在哪里")]

    def make_cue(self, a, b, t):
        return Cue(a, b, t)

    def translate(self, cues, lang, progress=None, cancel=None):
        for c in cues:
            c.translation = "ខ្មែរ " + c.text

    def llm_json(self, prompt):
        self.calls.append(prompt[:20])
        if prompt.startswith("You check"):
            return {"bad": []}
        if prompt.startswith("You write"):
            return {"hook": "ស្នេហាដែលមិនអាចភ្លេច", "summary": "រឿងស្នេហា។", "keywords": ["រឿងស្នេហា", "រឿងពេញ"], "hashtags": ["ស្នេហា", "រឿងចិន"]}
        if prompt.startswith("Shorten"):
            rid = int(prompt.strip().splitlines()[-1].split("\t")[0])
            return {"lines": [{"id": rid, "text": "ខ្លី"}]}
        return {}

    def tts(self, text, out, voice, speed=1.0):
        self.tts_n += 1
        Path(out).write_bytes(b"x"); self.text = getattr(self, "text", {}); self.text[str(out)] = text; return str(out)

    def fit(self, cues, idxs, work, progress=None, cancel=None):
        return []

    def clip_seconds(self, path):
        # line 1 (slot 2 s) is 3.0 s long until its text is shortened
        t = getattr(self, "text", {}).get(str(path), "")
        return 3.2 if t.endswith("再见") else 1.5               # the 6-8 s line is 3.2 s long until it is shortened

    def duration(self, path):
        return 10.0

    def demucs_start(self, video):
        class B:
            state = "done"
            def wait(self, c=None): pass
            def stop(self): pass
        return B()

    def bg_wav(self, v):
        return None

    def build_track(self, cues, total, out, progress=None, cancel=None):
        Path(out).write_bytes(b"w")

    def export(self, kind, video, out, cues, voice_wav, bg_wav, progress=None, cancel=None):
        Path(out).write_bytes(kind.encode())


def opts(tmp, **kw):
    return NormalOptions(out_dir=str(tmp / "out"), exports=["sub_voice", "audio"], cache_dir=str(tmp / "cache"), **kw)


def test_full_flow_title_files_gap_and_report(tmp_path):
    f = Fake()
    st = run_batch([str(tmp_path / "a.mp4")], opts(tmp_path), svc=f, root=tmp_path / "r", log=lambda *_: None)
    d = st.data["videos"][str(tmp_path / "a.mp4")]
    assert d["status"] == "done", d
    assert d["title"] == "(រឿងពេញ) ស្នេហាដែលមិនអាចភ្លេច"
    names = sorted(p.name for p in (tmp_path / "out").iterdir())
    assert names == ["(រឿងពេញ) ស្នេហាដែលមិនអាចភ្លេច.mp3", "(រឿងពេញ) ស្នេហាដែលមិនអាចភ្លេច.mp4", "(រឿងពេញ) ស្នេហាដែលមិនអាចភ្លេច.txt"]
    txt = (tmp_path / "out" / names[2]).read_text(encoding="utf8")
    assert "#រឿងពេញ" in txt and "#ស្នេហា" in txt and "ស្វែងរក:" in txt
    assert (tmp_path / "r" / "batch_report.txt").exists()
    assert f.tts_n == 4, "2 OCR lines + 1 gap line (2nd rung) + 1 redo of the shortened line"


def test_failure_does_not_stop_queue_and_resume_skips_done(tmp_path):
    vids = [str(tmp_path / "bad.mp4"), str(tmp_path / "good.mp4")]
    f = Fake(fail_video="bad")
    st = run_batch(vids, opts(tmp_path), svc=f, root=tmp_path / "r", log=lambda *_: None)
    assert st.status(vids[0]) == "failed" and st.status(vids[1]) == "done"
    assert "burned-in subtitle" in st.data["videos"][vids[0]]["detail"]
    f2 = Fake()
    st2 = run_batch(vids, opts(tmp_path), svc=f2, root=tmp_path / "r", log=lambda *_: None)     # resume: only the failed one runs again
    assert st2.status(vids[0]) == "done" and f2.tts_n == 0   # the voices of the other video are reused from the shared cache


def test_drive_upload_uses_title_names(tmp_path):
    class D:
        up = []
        def ensure_folder(self, name, fid=""): return "FID"
        def upload(self, p, fid): D.up.append((Path(p).name, fid)); return {"id": "1", "webViewLink": "http://x/1"}
    o = opts(tmp_path, dest="drive", drive_client_secret="c.json")
    st = run_batch([str(tmp_path / "a.mp4")], o, svc=Fake(), root=tmp_path / "r", log=lambda *_: None, drive=D())
    assert all(n.startswith("(រឿងពេញ) ") for n, _ in D.up) and len(D.up) == 3 and o.drive_folder_id == "FID"


def test_naming_rules():
    assert naming.final_title("(រឿងពេញ) ក", "(រឿងពេញ)") == "(រឿងពេញ) ក"
    assert len(naming.final_title("ក" * 300, "(រឿងពេញ)", 100)) <= 100
    assert naming.clean_tags(["ក ខ", "#ក ខ"], ["#រឿងពេញ"], 5) == ["#រឿងពេញ", "#កខ"]
    assert naming.safe_filename('a:b*c?') == "a b c"
    assert naming.make_package([], lambda p: 1 / 0)["source"] == "offline"


def test_syncguard_and_coverage():
    cues = [Cue(0, 2, "a", "x"), Cue(5, 7, "b", "y")]
    rows = SG.measure(cues, {0: 2.6, 1: 1.9}, speech=[(0, 2), (5, 7)])
    assert [r.status for r in rows] == ["long", "ok"]
    assert SG.audio_sig("a", "v") != SG.audio_sig("b", "v")
    assert SG.stale(cues, {0: SG.audio_sig("OLD", "v")}, "v") == [0]
    assert CV.find_gaps([(2.5, 4.5)], cues) == [(2.5, 4.5)]
    assert CV.find_gaps([(0.1, 1.9)], cues) == []


def test_options_roundtrip_and_validation(tmp_path):
    o = NormalOptions(dest="drive")
    assert any("OAuth" in p for p in o.problems())
    o.save(tmp_path / "o.json"); assert NormalOptions.load(tmp_path / "o.json").title_prefix == "(រឿងពេញ)"


def test_sync_guard_shortens_a_long_line_and_voices_it_again(tmp_path):
    f = Fake()
    st = run_batch([str(tmp_path / "a.mp4")], opts(tmp_path), svc=f, root=tmp_path / "r", log=lambda *_: None)
    d = st.data["videos"][str(tmp_path / "a.mp4")]
    assert any(c.startswith("Shorten") for c in f.calls)
    assert f.tts_n == 4, "3 first voices + 1 again after shortening"
    assert d["status"] == "done" and d["sync"]["passed"]
