"""Review backend (no Qt): find the lines that need a human, then fix single lines of a finished video."""
import json
from pathlib import Path


def list_projects(root):
    """[(video path, status, title, work dir)] of videos whose script was saved."""
    p = Path(root) / "batch_state.json"
    try:
        st = json.loads(p.read_text(encoding="utf8"))
    except (OSError, ValueError):
        return []
    out = []
    for v in st.get("order", []):
        d = st["videos"].get(v, {})
        w = d.get("work")
        if w and (Path(w) / "project.json").exists():
            out.append((v, d.get("status", ""), d.get("title", ""), w))
    return out


def flagged(project):
    """{line index: reason} for lines a person should look at (from the saved project dict)."""
    out = {}
    for b in (project.get("sync") or {}).get("bad", []):
        out[int(b[0])] = f"{b[1]}: {b[2]}"
    for i, c in enumerate(project.get("cues", [])):
        if c.get("text_conflict"):
            out.setdefault(i, "speech and subtitle text disagree")
        elif c.get("speaker_uncertain"):
            out.setdefault(i, "speaker not sure")
        elif (c.get("text") or "").strip() and not (c.get("translation") or "").strip():
            out.setdefault(i, "no Khmer")
    return out


def load_project_json(work_dir):
    return json.loads((Path(work_dir) / "project.json").read_text(encoding="utf8"))
