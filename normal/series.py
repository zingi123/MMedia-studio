"""Series memory: names keep the SAME Khmer spelling in every episode (glossary kept per series name)."""
import json
from pathlib import Path

from .naming import safe_filename


class Series:
    def __init__(self, name, root):
        self.path = Path(root) / "series" / safe_filename(name) / "glossary.json"

    def glossary(self):
        try:
            return dict(json.loads(self.path.read_text(encoding="utf8")))
        except (OSError, ValueError):
            return {}

    def save(self, names):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(names, ensure_ascii=False, indent=1), encoding="utf8")
