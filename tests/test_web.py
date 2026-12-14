import json, sys, threading, time, urllib.request, urllib.error
from http.server import ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1])); sys.path.insert(0, str(Path(__file__).resolve().parent))
import normal  # noqa
from normal.version import APP_VERSION
import main as M
from test_premium import BFake
from app.translator.subtitles import Cue


def boot(tmp_path, monkeypatch):
    monkeypatch.setattr(M, "HOME", tmp_path / "home"); (tmp_path / "home").mkdir()
    monkeypatch.setattr(M, "OPT_FILE", {"normal": tmp_path / "home" / "n.json", "premium": tmp_path / "home" / "p.json"})
    monkeypatch.setattr(M.edition, "info", lambda: {"edition": "full", "torch": True, "premium_ready": True, "demucs_ready": True, "missing_for_premium": []})
    fakes = []

    def mk(mode, opts):
        f = BFake(); fakes.append(f); return f

    def prep(src):
        out = Path(src).with_name("prep.wav"); out.write_bytes(b"w" * 3000); return {"wav": str(out), "warnings": ["short reference"]}
    app = M.App(make_services=mk, prepare_reference=prep)
    srv = ThreadingHTTPServer(("127.0.0.1", 0), M.make_handler(app))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return app, srv, f"http://127.0.0.1:{srv.server_address[1]}", fakes


def call(base, app, path, body=None, raw=None, token=True):
    h = {"X-Token": app.token} if token else {}
    data = None
    if body is not None:
        data = json.dumps(body).encode(); h["Content-Type"] = "application/json"
    if raw is not None:
        data = raw
    try:
        r = urllib.request.urlopen(urllib.request.Request(base + path, data=data, headers=h), timeout=10)
        return r.status, (json.loads(r.read().decode()) if r.headers.get("Content-Type", "").startswith("application/json") else r.read())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def wait_done(base, app, secs=15):
    t = time.time()
    while time.time() - t < secs:
        s = call(base, app, "/api/status?since=0")[1]
        if not s["busy"] and s["state"] in ("done", "failed", "idle"):
            return s
        time.sleep(0.1)
    raise AssertionError("job did not finish")


def test_page_needs_token_and_serves_assets(tmp_path, monkeypatch):
    app, srv, base, _ = boot(tmp_path, monkeypatch)
    html = urllib.request.urlopen(base + "/").read().decode()
    assert app.token in html and "__TOKEN__" not in html
    assert call(base, app, "/api/state", token=False)[0] == 403                       # no token -> refused
    assert urllib.request.urlopen(base + "/app.js").status == 200 and urllib.request.urlopen(base + "/style.css").status == 200
    st = call(base, app, "/api/state")[1]
    assert st["normal"]["title_prefix"] == "(រឿងពេញ)" and "voices" in st["premium"]


def test_normal_batch_through_the_http_api(tmp_path, monkeypatch):
    app, srv, base, _ = boot(tmp_path, monkeypatch)
    o = dict(app.state()["normal"], out_dir=str(tmp_path / "out"), cache_dir=str(tmp_path / "cache"), exports=["sub_voice"], demucs=False)
    vids = [str(tmp_path / "a.mp4"), str(tmp_path / "b.mp4")]
    code, r = call(base, app, "/api/start", {"mode": "normal", "options": o, "videos": vids})
    assert code in (200, 400), r
    if code == 400:                                                                    # preflight of the real machine (no gemini key / net) may block
        o2 = o; import normal.preflight as PF
        monkeypatch.setattr(PF, "run", lambda *a, **k: [("ok", "x")])
        code, r = call(base, app, "/api/start", {"mode": "normal", "options": o2, "videos": vids})
    assert code == 200, r
    s = wait_done(base, app)
    assert s["state"] == "done" and [x["status"] for x in s["results"]] == ["done", "done"]
    assert any("batch_report" in l or "Batch Auto Dub Normal" in l for l in s["lines"])
    assert (tmp_path / "out").exists() and (tmp_path / "out" / ".normal_batch" / "batch_report.txt").exists()


def test_premium_upload_voice_test_voice_and_review_fix(tmp_path, monkeypatch):
    import normal.preflight as PF
    monkeypatch.setattr(PF, "run", lambda *a, **k: [("ok", "x")])
    import premium.services as PS
    monkeypatch.setattr(PS, "load_tokens", lambda: ["hf_test_token"])        # don't depend on tokens stored on this machine
    app, srv, base, fakes = boot(tmp_path, monkeypatch)
    for g, n in (("male", "Sok"), ("female", "Dara")):
        code, r = call(base, app, f"/api/upload_voice?name={n}&gender={g}&ext=.mp3", raw=b"fake audio bytes")
        assert code == 200 and r["voice"]["gender"] == g and Path(r["voice"]["ref"]).exists() and r["warnings"] == ["short reference"]
        if g == "male":
            sok = r["voice"]
        else:
            dara = r["voice"]
    o = dict(app.state()["premium"], out_dir=str(tmp_path / "out"), cache_dir=str(tmp_path / "cache"), demucs=False, voices=[sok, dara], exports=["sub_voice"])
    assert call(base, app, "/api/save", {"mode": "premium", "options": o})[0] == 200
    code, _ = call(base, app, "/api/test_voice", {"options": o, "ref": dara["ref"]})
    s = wait_done(base, app); assert code == 200 and s["state"] == "done" and s["last"]["audio"].endswith(".wav")
    code, a = call(base, app, "/api/file?path=" + urllib.request.quote(s["last"]["audio"]))
    assert code == 200 and a == b"x"                                                    # the browser can play the test voice
    assert call(base, app, "/api/file?path=" + urllib.request.quote(__file__))[0] == 403   # but not read arbitrary files
    vids = [str(tmp_path / "a.mp4")]
    assert call(base, app, "/api/start", {"mode": "premium", "options": o, "videos": vids})[0] == 200
    s = wait_done(base, app); assert s["state"] == "done" and s["results"][0]["status"] in ("done", "review"), s
    items = call(base, app, "/api/review/list?out=" + urllib.request.quote(o["out_dir"]))[1]["items"]
    assert len(items) == 1
    work = items[0][3]
    proj = call(base, app, "/api/review/project?work=" + urllib.request.quote(work))[1]["project"]
    n_before = sum(f.tts_n for f in fakes)
    assert call(base, app, "/api/review/redo", {"mode": "premium", "options": o, "work": work, "changes": {"1": "អត្ថបទថ្មី"}})[0] == 200
    s = wait_done(base, app); assert s["state"] == "done"
    assert sum(f.tts_n for f in fakes) == n_before + 1                                  # only that line was voiced again
    proj2 = call(base, app, "/api/review/project?work=" + urllib.request.quote(work))[1]["project"]
    assert proj2["cues"][1]["translation"] == "អត្ថបទថ្មី" and len(proj["cues"]) == len(proj2["cues"])
    assert call(base, app, "/api/review/reexport", {"mode": "premium", "options": o, "work": work})[0] == 200
    assert wait_done(base, app)["state"] == "done"


def test_pilot_waits_for_the_decision(tmp_path, monkeypatch):
    import normal.preflight as PF
    monkeypatch.setattr(PF, "run", lambda *a, **k: [("ok", "x")])
    app, srv, base, _ = boot(tmp_path, monkeypatch)
    o = dict(app.state()["normal"], out_dir=str(tmp_path / "out"), cache_dir=str(tmp_path / "cache"), demucs=False, exports=["sub_voice"])
    assert call(base, app, "/api/start", {"mode": "normal", "options": o, "videos": [str(tmp_path / "a.mp4")], "pilot": True})[0] == 200
    t = time.time(); s = {}
    while time.time() - t < 15:
        s = call(base, app, "/api/status?since=0")[1]
        if s["state"] == "pilot_ready":
            break
        time.sleep(0.1)
    assert s["state"] == "pilot_ready" and s["pilot"]["file"].endswith(".mp4") and "pilot" in s["pilot"]["file"]
    assert call(base, app, "/api/file?path=" + urllib.request.quote(s["pilot"]["file"]))[0] == 200
    call(base, app, "/api/pilot", {"action": "continue"})
    s = wait_done(base, app); assert s["state"] == "done" and s["results"][0]["status"] in ("done", "review")


def test_update_alert_download_verify_install_and_quit(tmp_path, monkeypatch):
    import hashlib, http.server
    data = b"setup-bytes" * 500
    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        def log_message(self, *a): pass
    fs = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=fs.serve_forever, daemon=True).start()
    app, srv, base, _ = boot(tmp_path, monkeypatch)
    info = {"current": "1.0.0", "configured": True, "available": True, "mandatory": False, "latest": "1.1.0", "notes": "new things",
            "download": f"http://127.0.0.1:{fs.server_address[1]}/MediaStudio_Setup_1.1.0.exe", "sha256": hashlib.sha256(data).hexdigest(), "error": ""}
    app.check_update = lambda force=False: info
    real = M.updater.download
    monkeypatch.setattr(M.updater, "download", lambda *a, **k: real(*a, **dict(k, allow_local_http=True)))
    launched = []
    monkeypatch.setattr(M.updater, "launch_installer", lambda p: launched.append(str(p)))
    st = call(base, app, "/api/state")[1]
    assert st["version"] == APP_VERSION and st["edition"]["edition"] == "full"
    u = call(base, app, "/api/update")[1]; assert u["available"] and u["latest"] == "1.1.0"
    assert call(base, app, "/api/update/install", {})[0] == 400                          # nothing downloaded yet
    assert call(base, app, "/api/update/download", {})[0] == 200
    for _ in range(50):
        d = call(base, app, "/api/update/status")[1]
        if d["state"] in ("ready", "error"):
            break
        time.sleep(0.1)
    assert d["state"] == "ready" and d["verified"] and Path(d["file"]).read_bytes() == data
    assert call(base, app, "/api/update/install", {})[0] == 200 and launched == [d["file"]]
    # a wrong checksum is refused
    info["sha256"] = "00" * 32; app.update_dl["state"] = "idle"
    call(base, app, "/api/update/download", {})
    for _ in range(50):
        d = call(base, app, "/api/update/status")[1]
        if d["state"] in ("ready", "error"):
            break
        time.sleep(0.1)
    assert d["state"] == "error" and "checksum" in d["error"]
    assert json.loads(urllib.request.urlopen(base + "/ping").read().decode())["app"] == "MediaStudio"


def test_premium_is_blocked_in_the_lite_edition(tmp_path, monkeypatch):
    app, srv, base, _ = boot(tmp_path, monkeypatch)
    monkeypatch.setattr(M.edition, "info", lambda: {"edition": "lite", "torch": False, "premium_ready": False, "demucs_ready": False, "missing_for_premium": ["torch"]})
    o = dict(app.state()["premium"], out_dir=str(tmp_path / "o"), voices=[{"name": "a", "gender": "male", "ref": "x"}])
    res = call(base, app, "/api/preflight", {"mode": "premium", "options": o, "videos": []})[1]["results"]
    assert any(l == "error" and "FULL edition" in m for l, m in res)
    n = dict(app.state()["normal"], out_dir=str(tmp_path / "o"), demucs=True)
    res = call(base, app, "/api/preflight", {"mode": "normal", "options": n, "videos": []})[1]["results"]
    assert any(l == "warn" and "Demucs" in m for l, m in res)