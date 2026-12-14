import json
from dataclasses import dataclass, field
from pathlib import Path

from normal.options import NormalOptions


@dataclass
class PremiumOptions(NormalOptions):
    voices: list = field(default_factory=list)          # [{"name","gender":"male|female","ref": prepared wav}]
    speaker_voice: dict = field(default_factory=dict)   # {"Speaker 1": "voice name"}  (manual override)
    hf_space: str = ""                                   # "" = the Space already in your settings (hf_space)
    token_cooldown: int = 1800                           # seconds, used when the error does not say when quota returns
    emotion_strength: int = 1                            # 0 = neutral voice, 1 = mild (default), 2 = medium. Never more.
    pause_split: float = 0.9                             # a pause this long inside a character's speech starts a new line
    max_line: float = 7.0
    min_line: float = 0.9                                # shorter fragments are merged into a neighbour
    whisper_model: str = "small"
    asr_lang: str = "auto"
    diar_token: str = ""                                 # Hugging Face read token that accepted the pyannote terms ("" = first pool token)
    use_ocr: bool = True                                 # fuse the burned-in subtitle text (more exact than Whisper)
    ocr_min_sim: float = 0.45
    director_ai: bool = True                             # LLM evaluates segmentation / gender / emotion
    clone_threads: int = 2
    clone_mode: str = "local_first"                      # local_first (GPU in this PC, no quota) | hf_only | local_only
    series: str = ""                                     # same name = same Khmer spelling of names in every episode
    tempo_lo: float = 0.9
    tempo_hi: float = 1.25
    tempo_smooth: float = 0.12
    voice: str = ""

    def problems(self):
        p = super().problems()
        if not self.voices:
            p.append("add at least one reference voice (male and/or female)")
        return p
