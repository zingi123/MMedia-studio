"""Everything the person chooses BEFORE Start (asked once; the whole batch uses it)."""
import json
from dataclasses import dataclass, field, asdict
from pathlib import Path

EXPORT_KINDS = ("sub_voice", "voice", "audio")          # video+voice+Khmer subtitle | video+voice | MP3 voice only
AFTER = ("stay", "sleep", "shutdown")
DEST = ("local", "drive")


@dataclass
class NormalOptions:
    exports: list = field(default_factory=lambda: ["sub_voice"])
    demucs: bool = True                    # keep the original music / effects (voice removed)
    after: str = "stay"
    dest: str = "local"                    # where finished files go
    out_dir: str = ""                      # local folder (also the copy kept when dest == drive and keep_local)
    keep_local: bool = True
    drive_folder: str = "MediaStudio Normal"
    drive_folder_id: str = ""              # remembered after the first upload
    drive_full_access: bool = False        # False = scope drive.file (only files/folders this app made); True = scope drive (any folder)
    drive_client_secret: str = ""          # path to the OAuth client json from Google Cloud
    title_ai: bool = True
    title_prefix: str = "(រឿងពេញ)"
    title_max: int = 100
    base_hashtags: list = field(default_factory=lambda: ["#រឿងពេញ"])
    hashtags_max: int = 12
    voice: str = "km-KH-PisethNeural"      # Normal = ONE voice
    tts_threads: int = 4
    src_lang: str = "ch"
    cache_dir: str = ""                    # voices already made are reused across videos (same text + voice + style); "" = ~/MediaStudioNormal/cache

    def problems(self):
        p = []
        if not self.exports or any(e not in EXPORT_KINDS for e in self.exports):
            p.append("choose at least one export type")
        if self.after not in AFTER:
            p.append("bad 'after' action")
        if self.dest not in DEST:
            p.append("bad destination")
        if self.dest == "local" and not self.out_dir:
            p.append("choose the output folder")
        if self.dest == "drive" and not self.drive_client_secret:
            p.append("Google Drive needs the OAuth client json (see docs)")
        if self.dest == "drive" and not self.out_dir:
            p.append("choose a local work/output folder (files are made here first)")
        return p

    @classmethod
    def load(cls, path):
        try:
            d = json.loads(Path(path).read_text(encoding="utf8"))
        except (OSError, ValueError):
            return cls()
        known = {k: v for k, v in d.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def save(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        Path(path).write_text(json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf8")
