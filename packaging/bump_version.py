"""python packaging/bump_version.py 1.1.0   -> sets APP_VERSION, runs the tests, prints the release commands."""
import re, subprocess, sys
from pathlib import Path
ver = sys.argv[1].lstrip("v") if len(sys.argv) > 1 else ""
if not re.fullmatch(r"\d+\.\d+\.\d+", ver):
    sys.exit("usage: python packaging/bump_version.py 1.1.0")
f = Path(__file__).resolve().parents[1] / "normal" / "version.py"
s = f.read_text(encoding="utf8")
old = re.search(r'APP_VERSION = "([^"]+)"', s)[1]
sys.path.insert(0, str(f.parents[1]))
from normal.updater import is_newer
if not is_newer(ver, old):
    sys.exit(f"{ver} is not newer than {old}")
f.write_text(re.sub(r'APP_VERSION = "[^"]+"', f'APP_VERSION = "{ver}"', s), encoding="utf8")
r = subprocess.run([sys.executable, "-m", "pytest", "tests", "-q"], cwd=f.parents[1])
if r.returncode:
    sys.exit("tests failed - fix them before releasing")
print(f"\nVersion {old} -> {ver}. Now:\n  git commit -am \"v{ver}\" && git tag v{ver} && git push && git push --tags      (GitHub Actions builds + publishes)\n"
      f"  or:  build_windows.bat lite   then   python packaging\\make_manifest.py dist\\MediaStudio_Setup_{ver}.exe <download-url> \"notes\" > latest.json")
