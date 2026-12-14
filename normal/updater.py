"""Update alert: ask a manifest (your latest.json or a GitHub release) for the newest version, tell the page, download + verify (SHA-256) the installer,
and run it. Pure stdlib. The check never raises: no network = no alert."""
import hashlib, json, os, re, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

from .version import APP_VERSION, GITHUB_REPO, UPDATE_MANIFEST_URL


def vkey(s):
    m = re.match(r"v?(\d+(?:\.\d+)*)(?:[-+.]?([A-Za-z].*))?$", str(s).strip())
    if not m:
        raise ValueError(f"bad version: {s!r}")
    nums = [int(x) for x in m[1].split(".")][:4]
    nums += [0] * (4 - len(nums))
    return (tuple(nums), 0 if m[2] else 1, m[2] or "")      # 1.2.0 > 1.2.0-beta


def is_newer(latest, current):
    try:
        return vkey(latest) > vkey(current)
    except ValueError:
        return False


def _app_dir():
    return Path(sys.executable).parent if getattr(sys, "frozen", False) else Path(__file__).resolve().parents[1]


def manifest_url(home):
    env = os.environ.get("MEDIASTUDIO_UPDATE_URL", "").strip()
    if env:
        return env
    for p in (_app_dir() / "update.json", Path(home) / "update.json"):
        try:
            d = json.loads(p.read_text(encoding="utf8"))
        except (OSError, ValueError):
            continue
        if d.get("manifest_url"):
            return d["manifest_url"]
        if d.get("github_repo"):
            return f"https://api.github.com/repos/{d['github_repo']}/releases/latest"
    if UPDATE_MANIFEST_URL:
        return UPDATE_MANIFEST_URL
    return f"https://api.github.com/repos/{GITHUB_REPO}/releases/latest" if GITHUB_REPO else ""


def _get_json(url, timeout=8):
    req = urllib.request.Request(url, headers={"User-Agent": f"MediaStudio/{APP_VERSION}", "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf8"))


def normalize(d):
    """Two formats: your own latest.json {version,url,sha256,notes,page,min_supported} or a GitHub release."""
    if "tag_name" in d:
        assets = d.get("assets") or []
        pick = next((a for a in assets if a.get("name", "").lower().endswith(".exe") and "setup" in a["name"].lower()), None) \
            or next((a for a in assets if a.get("name", "").lower().endswith(".exe")), None)
        body = d.get("body") or ""
        sha = re.search(r"sha-?256[:\s]+([0-9a-fA-F]{64})", body, re.I)
        return {"version": d["tag_name"].lstrip("v"), "url": (pick or {}).get("browser_download_url", ""), "sha256": sha[1].lower() if sha else "",
                "notes": body[:1500], "page": d.get("html_url", ""), "min_supported": ""}
    return {"version": str(d["version"]).lstrip("v"), "url": d.get("url", ""), "sha256": str(d.get("sha256", "")).lower(),
            "notes": str(d.get("notes", ""))[:1500], "page": d.get("page", ""), "min_supported": str(d.get("min_supported", ""))}


def check(home, current=APP_VERSION, force=False, ttl=6 * 3600, fetch=_get_json, now=time.time):
    url = manifest_url(home)
    base = {"current": current, "configured": bool(url), "available": False, "mandatory": False, "error": ""}
    if not url:
        return base
    cache = Path(home) / "update_cache.json"
    if not force:
        try:
            c = json.loads(cache.read_text(encoding="utf8"))
            if c.get("url") == url and c.get("current") == current and now() - c.get("checked_at", 0) < ttl:
                return c["result"]
        except (OSError, ValueError, KeyError):
            pass
    try:
        m = normalize(fetch(url))
        out = dict(base, latest=m["version"], download=m["url"], sha256=m["sha256"], notes=m["notes"], page=m["page"],
                   available=is_newer(m["version"], current),
                   mandatory=bool(m["min_supported"]) and is_newer(m["min_supported"], current))
    except Exception as e:  # noqa - offline / bad manifest: no alert, no crash
        return dict(base, error=str(e)[:120])
    try:
        Path(home).mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps({"url": url, "current": current, "checked_at": now(), "result": out}), encoding="utf8")
    except OSError:
        pass
    return out


def download(url, dest, sha256="", progress=None, allow_local_http=False):
    """-> (path, verified). HTTPS only (http only for 127.0.0.1 in tests). A wrong checksum deletes the file and raises."""
    u = urllib.parse.urlparse(url)
    if u.scheme != "https" and not (allow_local_http and u.hostname in ("127.0.0.1", "localhost")):
        raise ValueError("the installer must be downloaded over https")
    dest = Path(dest); dest.parent.mkdir(parents=True, exist_ok=True)
    part = dest.with_suffix(dest.suffix + ".part")
    h = hashlib.sha256()
    req = urllib.request.Request(url, headers={"User-Agent": f"MediaStudio/{APP_VERSION}"})
    with urllib.request.urlopen(req, timeout=30) as r, open(part, "wb") as f:
        total, got = int(r.headers.get("Content-Length") or 0), 0
        while True:
            b = r.read(1 << 20)
            if not b:
                break
            f.write(b); h.update(b); got += len(b)
            if progress:
                progress(got, total)
    if sha256 and h.hexdigest().lower() != sha256.lower():
        part.unlink(missing_ok=True)
        raise ValueError("checksum mismatch: the download is damaged or was changed - not installed")
    dest.unlink(missing_ok=True)
    part.rename(dest)
    return dest, bool(sha256)


def launch_installer(path):
    """Windows: run the Inno Setup installer silently (it closes this app, replaces the files, starts it again)."""
    if os.name != "nt":
        raise NotImplementedError("automatic install works on Windows; open the downloaded file yourself")
    subprocess.Popen([str(path), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART", "/CLOSEAPPLICATIONS"], close_fds=True,
                     creationflags=0x00000008 | 0x00000200)
