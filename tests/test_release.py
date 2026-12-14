"""The pieces of the release chain must agree with each other (they are built on different machines)."""
import re, subprocess, sys, json
from pathlib import Path
R = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(R))
import normal  # noqa
from normal.version import APP_VERSION
from normal import updater as U


def test_version_is_valid_and_comparable():
    assert re.fullmatch(r"\d+\.\d+\.\d+", APP_VERSION) and U.vkey(APP_VERSION)


def test_installer_name_matches_what_manifest_and_updater_expect(tmp_path):
    iss = (R / "packaging" / "installer.iss").read_text(encoding="utf8")
    assert "OutputBaseFilename=MediaStudio_Setup_{#AppVersion}{#Suffix}" in iss
    exe = tmp_path / f"MediaStudio_Setup_{APP_VERSION}.exe"; exe.write_bytes(b"x")
    out = subprocess.run([sys.executable, str(R / "packaging" / "make_manifest.py"), str(exe), "https://h/x.exe"], capture_output=True, text=True).stdout
    m = json.loads(out)
    assert m["version"] == APP_VERSION and len(m["sha256"]) == 64 and not U.is_newer(m["version"], APP_VERSION)
    gh = U.normalize({"tag_name": "v9.9.9", "assets": [{"name": exe.name.replace(APP_VERSION, "9.9.9"), "browser_download_url": "https://h/s.exe"}]})
    assert gh["url"] == "https://h/s.exe"                                          # the updater finds the Setup asset of a release


def test_release_files_exist_and_silent_update_restarts_the_app():
    for f in ("packaging/MediaStudio.spec", "packaging/installer.iss", "build_windows.bat", ".github/workflows/release.yml", "web/index.html",
              "assets/fonts/NotoSansKhmer-Regular.ttf", "assets/fonts/OFL.txt", "requirements-lite.txt"):
        assert (R / f).exists(), f
    iss = (R / "packaging" / "installer.iss").read_text(encoding="utf8")
    assert "PrivilegesRequired=lowest" in iss and "Check: WizardSilent" in iss and "taskkill" in iss
    assert "assets" in (R / "packaging" / "MediaStudio.spec").read_text(encoding="utf8")
    wf = (R / ".github" / "workflows" / "release.yml").read_text(encoding="utf8")
    assert "latest.json" in wf and "APP_VERSION" in wf


def test_bundled_khmer_font_is_used_when_no_font_is_set():
    from normal.services import bundled_font
    assert bundled_font().endswith("NotoSansKhmer-Regular.ttf") and Path(bundled_font()).stat().st_size > 50_000


def test_bump_version_refuses_older_or_bad(tmp_path):
    r = subprocess.run([sys.executable, str(R / "packaging" / "bump_version.py"), "0.0.1"], capture_output=True, text=True)
    assert r.returncode != 0 and "not newer" in (r.stderr + r.stdout)
    assert subprocess.run([sys.executable, str(R / "packaging" / "bump_version.py"), "abc"], capture_output=True).returncode != 0
