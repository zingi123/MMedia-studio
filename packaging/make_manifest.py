"""python packaging/make_manifest.py dist/MediaStudio_Setup_1.1.0.exe https://your.site/MediaStudio_Setup_1.1.0.exe "notes" > latest.json
Upload latest.json (and the installer) to your hosting / GitHub release; the app compares `version` with its own and shows the alert."""
import hashlib, json, re, sys
from pathlib import Path
exe, url = Path(sys.argv[1]), sys.argv[2]
notes = sys.argv[3] if len(sys.argv) > 3 else ""
m = re.search(r"_(\d+(?:\.\d+)*)", exe.name)
h = hashlib.sha256()
with open(exe, "rb") as f:
    for b in iter(lambda: f.read(1 << 20), b""):
        h.update(b)
print(json.dumps({"version": m[1] if m else "0", "url": url, "sha256": h.hexdigest(), "notes": notes, "min_supported": ""}, indent=2, ensure_ascii=False))
