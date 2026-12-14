import hashlib, json, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import normal  # noqa
from normal import updater as U, edition


def test_version_order():
    assert U.is_newer("1.2.0", "1.1.9") and U.is_newer("v2.0", "1.9.9") and not U.is_newer("1.0.0", "1.0.0")
    assert U.is_newer("1.2.0", "1.2.0-beta") and not U.is_newer("1.2.0-beta", "1.2.0") and U.is_newer("1.0.10", "1.0.9")
    assert not U.is_newer("garbage", "1.0.0")


def test_both_manifest_formats():
    a = U.normalize({"version": "v1.3.0", "url": "https://x/s.exe", "sha256": "AB" * 32, "notes": "n", "min_supported": "1.1.0"})
    assert a["version"] == "1.3.0" and a["sha256"] == "ab" * 32 and a["min_supported"] == "1.1.0"
    gh = U.normalize({"tag_name": "v1.4.0", "html_url": "https://gh/r", "body": "Fixes\nSHA256: " + "cd" * 32,
                      "assets": [{"name": "latest.json", "browser_download_url": "u0"}, {"name": "MediaStudio_Setup_1.4.0.exe", "browser_download_url": "https://gh/s.exe"}]})
    assert gh["version"] == "1.4.0" and gh["url"] == "https://gh/s.exe" and gh["sha256"] == "cd" * 32


def test_check_alerts_only_when_newer_caches_and_never_raises(tmp_path, monkeypatch):
    monkeypatch.setenv("MEDIASTUDIO_UPDATE_URL", "https://example.invalid/latest.json")
    calls = []
    f = lambda url: (calls.append(url), {"version": "1.1.0", "url": "https://x/s.exe", "notes": "new"})[1]
    r = U.check(tmp_path, "1.0.0", fetch=f)
    assert r["available"] and r["latest"] == "1.1.0" and not r["mandatory"]
    U.check(tmp_path, "1.0.0", fetch=f); assert len(calls) == 1                      # cached for 6 h: no network each start
    U.check(tmp_path, "1.0.0", fetch=f, force=True); assert len(calls) == 2
    assert not U.check(tmp_path, "1.1.0", fetch=f, force=True)["available"]
    boom = lambda url: 1 / 0
    r = U.check(tmp_path, "1.0.0", fetch=boom, force=True); assert r["available"] is False and r["error"]
    f2 = lambda url: {"version": "2.0.0", "url": "u", "min_supported": "1.5.0"}
    assert U.check(tmp_path, "1.0.0", fetch=f2, force=True)["mandatory"]               # too old: must update
    monkeypatch.delenv("MEDIASTUDIO_UPDATE_URL"); monkeypatch.setattr(U, "GITHUB_REPO", ""); monkeypatch.setattr(U, "UPDATE_MANIFEST_URL", "")
    assert U.check(tmp_path, "1.0.0")["configured"] is False


def test_download_verifies_the_checksum_and_refuses_plain_http(tmp_path):
    data = b"installer-bytes" * 1000
    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200); self.send_header("Content-Length", str(len(data))); self.end_headers(); self.wfile.write(data)
        def log_message(self, *a): pass
    srv = ThreadingHTTPServer(("127.0.0.1", 0), H); threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_address[1]}/s.exe"
    try:
        U.download(url, tmp_path / "a.exe"); assert False
    except ValueError as e:
        assert "https" in str(e)
    seen = []
    p, ok = U.download(url, tmp_path / "a.exe", hashlib.sha256(data).hexdigest(), lambda g, t: seen.append((g, t)), allow_local_http=True)
    assert p.read_bytes() == data and ok and seen[-1][0] == len(data)
    try:
        U.download(url, tmp_path / "b.exe", "00" * 32, allow_local_http=True); assert False
    except ValueError as e:
        assert "checksum" in str(e) and not (tmp_path / "b.exe").exists() and not list(tmp_path.glob("b.exe*"))
    assert edition.info()["edition"] in ("lite", "full")
