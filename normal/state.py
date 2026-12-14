"""Batch state on disk: survive a crash / power cut and continue. Atomic write."""
import json, os, time
from pathlib import Path


class BatchState:
    def __init__(self, path):
        self.path = Path(path)
        self.data = {"created": time.strftime("%Y-%m-%d %H:%M:%S"), "videos": {}, "order": [], "drive_folder_id": ""}
        if self.path.exists():
            try:
                self.data = json.loads(self.path.read_text(encoding="utf8"))
            except (OSError, ValueError):
                pass

    def set_queue(self, videos):
        for v in videos:
            self.data["videos"].setdefault(str(v), {"status": "pending", "detail": "", "outputs": [], "title": "", "sync": None})
        self.data["order"] = [str(v) for v in videos]
        self.save()

    def status(self, v):
        return self.data["videos"].get(str(v), {}).get("status", "pending")

    def update(self, v, **kw):
        self.data["videos"].setdefault(str(v), {}).update(kw)
        self.save()

    def todo(self):
        return [v for v in self.data["order"] if self.status(v) in ("pending", "failed_retry")]

    def save(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=1), encoding="utf8")
        os.replace(tmp, self.path)


def report_text(state, seconds=0.0):
    v = state.data["videos"]
    ok = [k for k, d in v.items() if d["status"] == "done"]
    rev = [k for k, d in v.items() if d["status"] == "review"]
    bad = [k for k, d in v.items() if d["status"] == "failed"]
    L = [f"Batch Auto Dub Normal - {len(ok)} done, {len(rev)} need review, {len(bad)} failed, {seconds / 60:.1f} min", ""]
    for k in state.data["order"]:
        d = v[k]
        L.append(f"[{d['status'].upper()}] {Path(k).name}" + (f" -> {d.get('title')}" if d.get("title") else ""))
        if d.get("sync"):
            L.append(f"    sync score {d['sync'].get('score')} ({d['sync'].get('ok')}/{d['sync'].get('lines')})")
        for b in (d.get("sync") or {}).get("bad", [])[:10]:
            L.append(f"    line {b[0] + 1}: {b[1]} - {b[2]}")
        if d.get("detail"):
            L.append("    " + d["detail"])
        for o in d.get("outputs", []):
            L.append("    out: " + str(o))
    return "\n".join(L) + "\n"
