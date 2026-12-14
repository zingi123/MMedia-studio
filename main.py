#!/usr/bin/env python3
"""MediaStudio - ONE program for Auto Batch Dub Normal + Premium. Local web UI (HTML + JS + CSS), no extra web framework.
   python main.py            -> opens http://127.0.0.1:8765 in your browser
Everything runs on THIS PC; the server only listens on 127.0.0.1 and every call needs a random token."""
import argparse, json, mimetypes, os, secrets, sys, threading, time, webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse

ROOT = Path(getattr(sys, "_MEIPASS", None) or Path(__file__).resolve().parent)     # inside the .exe the files are unpacked here
sys.path.insert(0, str(ROOT))
import normal  # noqa: E402  (paths + own settings folder)
from normal.options import NormalOptions  # noqa: E402
from premium.options import PremiumOptions  # noqa: E402

HOME = Path(os.environ["MEDIASTUDIO_HOME"])
if sys.stdout is None or sys.stderr is None:                      # windowed .exe has no console: print() would crash -> log file
    (HOME / "logs").mkdir(parents=True, exist_ok=True)
    sys.stdout = sys.stderr = open(HOME / "logs" / "app.log", "a", encoding="utf8", buffering=1)
from normal import edition, updater  # noqa: E402
from normal.version import APP_NAME, APP_VERSION  # noqa: E402
OPT_FILE = {"normal": HOME / "normal_options.json", "premium": HOME / "premium_options.json"}
CLS = {"normal": NormalOptions, "premium": PremiumOptions}
SAMPLE = "សួស្តី នេះជាសំឡេងសាកល្បងរបស់ខ្ញុំ។ តើអ្នកស្តាប់ឮច្បាស់ទេ?"
SERVE_EXT = {".mp3", ".wav", ".mp4", ".txt", ".m4a"}


def opts_from(mode, d):
    cls = CLS[mode]
    known = {k: v for k, v in (d or {}).items() if k in cls.__dataclass_fields__}
    return cls(**known)


def default_services(mode, opts):
    if mode == "premium":
        from premium.services import PremiumServices
        return PremiumServices(opts, HOME)
    from normal.services import Services
    return Services()


def pipeline_for(mode):
    if mode == "premium":
        from premium.pipeline import PremiumPipeline
        return PremiumPipeline
    from normal.pipeline import NormalPipeline
    return NormalPipeline


class Busy(Exception):
    pass


class Runner:
    """One job at a time (batch, pilot, voice test, review fix). The page polls /api/status."""
    def __init__(self, make_services):
        self.make_services = make_services
        self.lock = threading.Lock()
        self.lines, self.thread = [], None
        self.cancel_flag = False
        self.decision = threading.Event(); self.decision_val = ""
        self.pending_power = None
        self.s = self._fresh()

    def _fresh(self):
        return {"state": "idle", "n": 0, "total": 0, "video": "", "results": [], "pilot": None, "after": None, "last": None, "error": ""}

    def log(self, m):
        with self.lock:
            self.lines.append(str(m))

    def busy(self):
        return self.thread is not None and self.thread.is_alive()

    def _spawn(self, fn, state):
        if self.busy():
            raise Busy("another job is running")
        with self.lock:
            self.cancel_flag = False
            self.s = self._fresh(); self.s["state"] = state
        self.thread = threading.Thread(target=fn, daemon=True)
        self.thread.start()

    def stop(self):
        self.cancel_flag = True
        self.decision_val = "cancel"; self.decision.set()
        self.log("… stopping (the current step finishes first)")

    # ---- batch (with optional pilot)
    def start_batch(self, mode, opts, videos, pilot=False):
        def work():
            from normal.batch import run_batch
            from normal.pilot import run_pilot
            try:
                svc = self.make_services(mode, opts)
                pipe = pipeline_for(mode)
                root = Path(opts.out_dir) / ".normal_batch"
                if pilot:
                    r = run_pilot(videos[0], 60, opts, svc, root, pipe, self.log, lambda: self.cancel_flag)
                    out = [x for x in r["outputs"] if x.lower().endswith(".mp4")]
                    with self.lock:
                        self.s["state"] = "pilot_ready"
                        self.s["pilot"] = {"file": out[0] if out else "", "sync": f"{r['sync']['ok']}/{r['sync']['lines']}", "title": r["title"]}
                    self.decision.clear(); self.decision.wait()
                    if self.decision_val != "continue" or self.cancel_flag:
                        with self.lock:
                            self.s["state"] = "idle"
                        return
                with self.lock:
                    self.s["state"] = "running"; self.s["total"] = len(videos)
                try:
                    from app.shared import power
                    power.keep_awake(True)
                except Exception:  # noqa
                    power = None
                try:
                    st = run_batch(videos, opts, svc=svc, root=root, log=self.log, cancel=lambda: self.cancel_flag, pipeline=pipe,
                                   on_video=self._on_video, drive=self._drive(opts))
                finally:
                    if power:
                        power.keep_awake(False)
                res = [{"video": v, **{k: d.get(k) for k in ("status", "title", "outputs", "detail", "sync")}} for v, d in st.data["videos"].items()]
                with self.lock:
                    self.s["results"], self.s["state"] = res, "done"
                if opts.after in ("sleep", "shutdown") and not self.cancel_flag:
                    from app.shared import power as pw
                    self.pending_power = pw.request(opts.after, 60)
                    with self.lock:
                        self.s["after"] = {"action": opts.after, "seconds": 60}
            except Exception as e:  # noqa
                self.log("✗ " + str(e))
                with self.lock:
                    self.s["state"], self.s["error"] = "failed", str(e)
        self.decision_val = ""
        self._spawn(work, "pilot" if pilot else "running")

    def _on_video(self, n, t, v):
        with self.lock:
            self.s["n"], self.s["total"], self.s["video"] = n, t, v

    def _drive(self, opts):
        if opts.dest != "drive":
            return None
        from normal.drive import DriveStore
        return DriveStore(opts.drive_client_secret, HOME / "drive_token.json", opts.drive_full_access).connect(interactive=False)

    def decide(self, v):
        self.decision_val = v; self.decision.set()

    def cancel_power(self):
        if self.pending_power:
            self.pending_power.cancel(); self.pending_power = None
            with self.lock:
                self.s["after"] = None

    # ---- any other job: fn(log) -> result dict
    def start_job(self, fn):
        def work():
            try:
                r = fn(self.log)
                with self.lock:
                    self.s["last"], self.s["state"] = r, "done"
            except Exception as e:  # noqa
                self.log("✗ " + str(e))
                with self.lock:
                    self.s["state"], self.s["error"] = "failed", str(e)
        self._spawn(work, "running")

    def snapshot(self, since):
        with self.lock:
            return dict(self.s, lines=self.lines[since:], next=len(self.lines), busy=self.busy())


class App:
    def __init__(self, make_services=default_services, prepare_reference=None):
        self.token = secrets.token_urlsafe(16)
        self.runner = Runner(make_services)
        self.make_services = make_services
        self.prepare_reference = prepare_reference or self._prepare_reference
        self.update_dl = {"state": "idle", "got": 0, "total": 0, "file": "", "verified": False, "error": ""}
        self.check_update = lambda force=False: updater.check(HOME, force=force)

    @staticmethod
    def _prepare_reference(src):
        from app.translator import voice_clone as vc
        return vc.prepare_reference(src)

    def load_opts(self, mode):
        return CLS[mode].load(OPT_FILE[mode])

    def allowed_roots(self):
        roots = [HOME.resolve()]
        for m in CLS:
            try:
                o = self.load_opts(m)
                if o.out_dir:
                    roots.append(Path(o.out_dir).resolve())
            except Exception:  # noqa
                pass
        return roots

    def state(self):
        from dataclasses import asdict
        out = {"normal": asdict(self.load_opts("normal")), "premium": asdict(self.load_opts("premium"))}
        try:
            from app.shared.settings import Settings
            out["has_key"] = bool(Settings().get("gemini_key"))
        except Exception:  # noqa
            out["has_key"] = False
        out["tokens"] = self.token_status()
        out["drive_connected"] = (HOME / "drive_token.json").exists()
        out["version"], out["app"], out["edition"] = APP_VERSION, APP_NAME, edition.info()
        return out

    def token_status(self):
        try:
            from premium.tokens import HFTokenPool
            from premium.services import load_tokens
            return HFTokenPool(load_tokens(), HOME / "hf_pool.json").status()
        except Exception:  # noqa
            return []

    def preflight(self, mode, o, videos):
        from normal import preflight
        svc = None
        try:
            svc = self.make_services(mode, o)
        except Exception as e:  # noqa
            res = [("error", f"cannot start engines: {str(e)[:100]}")]
            return res
        res = preflight.run(o, videos, svc=svc)
        if mode == "premium":
            from premium.tokens import parse_tokens
            from premium.services import load_tokens
            n = len(load_tokens())
            res.append(("ok", f"{n} Hugging Face token(s)") if n else ("error", "add at least one Hugging Face token"))
            g = {v.get("gender") for v in o.voices}
            if o.voices and len(g) == 1:
                res.append(("warn", f"only {next(iter(g))} voice(s): characters of the other gender share them"))
            ed = edition.info()
            if not ed["premium_ready"]:
                res.append(("error", "Premium needs the FULL edition (missing: " + ", ".join(ed["missing_for_premium"]) + ")"))
            if o.clone_mode != "local_only":
                try:
                    import gradio_client  # noqa: F401
                except ImportError:
                    res.append(("warn", "pip install gradio_client (needed for Hugging Face)"))
        if mode == "normal" and o.demucs and not edition.info()["demucs_ready"]:
            res.append(("warn", "Demucs is not in this edition: the dub will have no original music (untick Demucs to hide this)"))
        return [list(r) for r in res]


def pick_dialog(kind):
    try:
        import tkinter
        from tkinter import filedialog
    except ImportError:
        return {"error": "no file dialog on this Python: type the path instead"}
    root = tkinter.Tk(); root.withdraw(); root.attributes("-topmost", True)
    try:
        if kind == "files":
            paths = list(filedialog.askopenfilenames(title="Videos", filetypes=[("Video", "*.mp4 *.mkv *.mov *.avi *.webm *.flv *.m4v")]))
        elif kind == "folder":
            p = filedialog.askdirectory(title="Folder"); paths = [p] if p else []
        elif kind == "json":
            p = filedialog.askopenfilename(title="OAuth client json", filetypes=[("JSON", "*.json")]); paths = [p] if p else []
        else:
            p = filedialog.askopenfilename(title="Audio", filetypes=[("Audio", "*.mp3 *.wav *.m4a")]); paths = [p] if p else []
    finally:
        root.destroy()
    return {"paths": paths}


def make_handler(app):
    web = ROOT / "web"

    class H(BaseHTTPRequestHandler):
        server_version = "MediaStudio"

        def log_message(self, *a):
            pass

        # ---- helpers
        def _host_ok(self):
            h = (self.headers.get("Host") or "").split(":")[0]
            return h in ("127.0.0.1", "localhost")

        def _auth(self, q):
            return secrets.compare_digest(self.headers.get("X-Token") or (q.get("t") or [""])[0], app.token)

        def _json(self, obj, code=200):
            b = json.dumps(obj, ensure_ascii=False).encode("utf8")
            self.send_response(code); self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(b))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(b)

        def _body(self):
            n = int(self.headers.get("Content-Length") or 0)
            return self.rfile.read(n) if n else b""

        def _static(self, name):
            f = (web / name).resolve()
            if web.resolve() not in f.parents or not f.exists():
                return self._json({"error": "not found"}, 404)
            data = f.read_bytes()
            if name == "index.html":
                data = data.replace(b"__TOKEN__", app.token.encode())
            ctype = mimetypes.guess_type(str(f))[0] or "application/octet-stream"
            self.send_response(200); self.send_header("Content-Type", ctype + "; charset=utf-8" if ctype.startswith("text") or "javascript" in ctype else ctype)
            self.send_header("Content-Length", str(len(data))); self.send_header("Cache-Control", "no-store"); self.end_headers(); self.wfile.write(data)

        def _file(self, path):
            p = Path(unquote(path)).resolve()
            if p.suffix.lower() not in SERVE_EXT or not p.is_file() or not any(r == p or r in p.parents for r in app.allowed_roots()):
                return self._json({"error": "not allowed"}, 403)
            size = p.stat().st_size
            start, end, code = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                start = int(a or 0); end = int(b) if b else size - 1; code = 206
            end = min(end, size - 1)
            self.send_response(code)
            self.send_header("Content-Type", mimetypes.guess_type(str(p))[0] or "application/octet-stream")
            self.send_header("Accept-Ranges", "bytes"); self.send_header("Content-Length", str(end - start + 1))
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{size}")
            self.end_headers()
            with open(p, "rb") as fh:
                fh.seek(start); left = end - start + 1
                while left > 0:
                    chunk = fh.read(min(1 << 20, left))
                    if not chunk:
                        break
                    self.wfile.write(chunk); left -= len(chunk)

        # ---- routes
        def do_GET(self):
            if not self._host_ok():
                return self._json({"error": "bad host"}, 403)
            u = urlparse(self.path); q = parse_qs(u.query)
            if u.path in ("/", "/index.html"):
                return self._static("index.html")
            if u.path in ("/app.js", "/style.css"):
                return self._static(u.path[1:])
            if u.path == "/ping":
                return self._json({"app": APP_NAME, "version": APP_VERSION})
            if not self._auth(q):
                return self._json({"error": "forbidden"}, 403)
            try:
                if u.path == "/api/state":
                    return self._json(app.state())
                if u.path == "/api/update":
                    return self._json(app.check_update((q.get("force") or ["0"])[0] == "1"))
                if u.path == "/api/update/status":
                    return self._json(app.update_dl)
                if u.path == "/api/status":
                    return self._json(app.runner.snapshot(int((q.get("since") or ["0"])[0])))
                if u.path == "/api/file":
                    return self._file((q.get("path") or [""])[0])
                if u.path == "/api/review/list":
                    from normal import review
                    root = Path((q.get("out") or [""])[0]) / ".normal_batch"
                    return self._json({"items": [list(x) for x in review.list_projects(root)]})
                if u.path == "/api/review/project":
                    from normal import review
                    p = review.load_project_json((q.get("work") or [""])[0])
                    return self._json({"project": p, "flags": {str(k): v for k, v in review.flagged(p).items()}})
            except Exception as e:  # noqa
                return self._json({"error": str(e)}, 500)
            self._json({"error": "unknown"}, 404)

        def do_POST(self):
            if not self._host_ok():
                return self._json({"error": "bad host"}, 403)
            u = urlparse(self.path); q = parse_qs(u.query)
            if not self._auth(q):
                return self._json({"error": "forbidden"}, 403)
            raw = self._body()
            try:
                d = json.loads(raw.decode("utf8")) if raw and u.path != "/api/upload_voice" else {}
                return self._post(u.path, q, d, raw)
            except Busy as e:
                return self._json({"error": str(e)}, 409)
            except Exception as e:  # noqa
                return self._json({"error": str(e)}, 500)

        def _post(self, path, q, d, raw):
            R = app.runner
            if path == "/api/quit":
                if R.busy() and not d.get("force"):
                    return self._json({"error": "a job is running - stop it first"}, 409)
                self._json({"ok": True}); threading.Timer(0.4, self.server.shutdown).start(); return
            if path == "/api/update/download":
                info = app.check_update(False)
                if not info.get("available") or not info.get("download"):
                    return self._json({"error": "no update to download"}, 400)
                if app.update_dl["state"] == "downloading":
                    return self._json({"ok": True})
                app.update_dl = {"state": "downloading", "got": 0, "total": 0, "file": "", "verified": False, "error": ""}

                def dl():
                    try:
                        name = Path(info["download"].split("?")[0]).name or f"MediaStudio_Setup_{info['latest']}.exe"
                        path, ok = updater.download(info["download"], HOME / "updates" / name, info.get("sha256", ""),
                                                    lambda g, t: app.update_dl.update(got=g, total=t),
                                                    allow_local_http=os.environ.get("MEDIASTUDIO_DEV_HTTP") == "1")
                        app.update_dl.update(state="ready", file=str(path), verified=ok)
                    except Exception as e:  # noqa
                        app.update_dl.update(state="error", error=str(e)[:200])
                threading.Thread(target=dl, daemon=True).start()
                return self._json({"ok": True})
            if path == "/api/update/install":
                if app.update_dl["state"] != "ready":
                    return self._json({"error": "download the update first"}, 400)
                if R.busy():
                    return self._json({"error": "a job is running - wait or stop it, then install"}, 409)
                updater.launch_installer(app.update_dl["file"])
                self._json({"ok": True}); threading.Timer(0.8, self.server.shutdown).start(); return
            if path == "/api/save":
                o = opts_from(d["mode"], d["options"]); o.save(OPT_FILE[d["mode"]]); return self._json({"ok": True})
            if path == "/api/key":
                from app.shared.settings import Settings
                Settings().set("gemini_key", d.get("key", "").strip()); return self._json({"ok": True})
            if path == "/api/tokens":
                from premium.services import save_tokens
                save_tokens(d.get("text", "")); return self._json({"tokens": app.token_status()})
            if path == "/api/pick":
                return self._json(pick_dialog(d.get("kind", "files")))
            if path == "/api/preflight":
                o = opts_from(d["mode"], d["options"])
                return self._json({"results": app.preflight(d["mode"], o, d.get("videos", []))})
            if path == "/api/start":
                mode, o = d["mode"], opts_from(d["mode"], d["options"])
                o.save(OPT_FILE[mode])
                bad = [m for lv, m in app.preflight(mode, o, d.get("videos", [])) if lv == "error"]
                if bad:
                    return self._json({"error": "; ".join(bad)}, 400)
                R.start_batch(mode, o, d["videos"], bool(d.get("pilot")))
                return self._json({"ok": True})
            if path == "/api/stop":
                R.stop(); return self._json({"ok": True})
            if path == "/api/pilot":
                R.decide(d.get("action", "cancel")); return self._json({"ok": True})
            if path == "/api/after/cancel":
                R.cancel_power(); return self._json({"ok": True})
            if path == "/api/upload_voice":
                name = (q.get("name") or ["voice"])[0].strip() or "voice"
                ext = Path((q.get("ext") or [".wav"])[0]).suffix or ".wav"
                if ext.lower() not in (".wav", ".mp3", ".m4a"):
                    return self._json({"error": "audio must be wav / mp3 / m4a"}, 400)
                from normal.naming import safe_filename
                (HOME / "voices").mkdir(parents=True, exist_ok=True)
                tmp = HOME / "voices" / f"_upload{ext}"
                tmp.write_bytes(raw)
                prep = app.prepare_reference(str(tmp))
                ref = HOME / "voices" / f"{safe_filename(name)}.wav"
                Path(prep["wav"]).replace(ref)
                return self._json({"voice": {"name": name, "gender": (q.get("gender") or ["female"])[0], "ref": str(ref)},
                                   "warnings": prep.get("warnings") or []})
            if path == "/api/test_voice":
                o = opts_from("premium", d["options"])
                ref = d["ref"]; out = HOME / "voice_test" / (Path(ref).stem + ".wav")
                R.start_job(lambda log: {"audio": app.make_services("premium", o).clone(SAMPLE, ref, out, "", None)})
                return self._json({"ok": True})
            if path == "/api/drive/connect":
                from normal.drive import DriveStore
                o = opts_from("normal", d["options"])
                DriveStore(o.drive_client_secret, HOME / "drive_token.json", o.drive_full_access).connect(interactive=True)
                return self._json({"ok": True})
            if path in ("/api/review/redo", "/api/review/reexport"):
                mode, o = d["mode"], opts_from(d["mode"], d["options"])
                cls, work = pipeline_for(mode), d["work"]
                changes = {int(k): v for k, v in (d.get("changes") or {}).items()}

                def job(log):
                    pl = cls.resume(work, o, app.make_services(mode, o), log=log)
                    if path.endswith("redo"):
                        return {"sync": pl.redo_lines(changes)}
                    return {"outputs": pl.reexport()}
                R.start_job(job)
                return self._json({"ok": True})
            self._json({"error": "unknown"}, 404)
    return H


def already_running(port):
    try:
        import urllib.request
        r = urllib.request.urlopen(f"http://127.0.0.1:{port}/ping", timeout=1.5)
        return json.loads(r.read().decode()).get("app") == APP_NAME
    except Exception:  # noqa
        return False


def _app_browser():
    """Edge (always on Windows 10/11) or Chrome, to show the page as a plain app window (no address bar / tabs)."""
    if os.name != "nt":
        return None
    bases = [os.environ.get(k, "") for k in ("PROGRAMFILES(X86)", "PROGRAMFILES", "LOCALAPPDATA")]
    for rel in (r"Microsoft\Edge\Application\msedge.exe", r"Google\Chrome\Application\chrome.exe"):
        for b in bases:
            if b and os.path.exists(os.path.join(b, rel)):
                return os.path.join(b, rel)
    return None


def open_window(url, on_closed=None):
    """Open url as an app window. Falls back to the normal browser. on_closed() runs when the window is closed."""
    exe = _app_browser()
    if exe:
        try:
            import subprocess
            prof = os.path.join(os.environ.get("MEDIASTUDIO_HOME", os.path.expanduser("~")), "window_profile")   # own profile = own window process
            t0 = time.time()
            pr = subprocess.Popen([exe, f"--app={url}", f"--user-data-dir={prof}", "--window-size=1280,860", "--no-first-run", "--no-default-browser-check"])
            if on_closed:
                def _wait():
                    pr.wait()
                    if time.time() - t0 > 3:                                  # quick exit = handed off to another process: don't treat as closed
                        on_closed()
                threading.Thread(target=_wait, daemon=True).start()
            return True
        except Exception:  # noqa
            pass
    webbrowser.open(url)
    return False


def serve(app, port=8765, open_browser=True):
    if open_browser and already_running(port):                      # double-click twice = just show the window again
        open_window(f"http://127.0.0.1:{port}/"); return None
    srv = None
    for p in range(port, port + 20):
        try:
            srv = ThreadingHTTPServer(("127.0.0.1", p), make_handler(app)); break
        except OSError:
            continue
    if srv is None:
        raise SystemExit("no free port")
    url = f"http://127.0.0.1:{srv.server_address[1]}/"
    print(f"{APP_NAME} {APP_VERSION}:", url, "(Ctrl+C to quit)")
    threading.Thread(target=lambda: print("update check:", {k: v for k, v in app.check_update(False).items() if k in ("available", "latest", "error", "configured")}), daemon=True).start()
    def _closed():                                                    # window closed: stop the app, unless a job is still running (then it keeps going; double-click shows the window again)
        if not app.runner.busy():
            srv.shutdown()
    if open_browser:
        threading.Timer(0.6, lambda: open_window(url, _closed)).start()
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    return srv


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args()
    serve(App(), a.port, not a.no_browser)