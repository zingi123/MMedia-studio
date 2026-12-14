"""Real engines for Premium = Normal's engines + Smart Script analysis + cloned voices from a Hugging Face token ring."""
import json
from pathlib import Path

from normal.services import Services
from . import director as D
from .cloner import CloneEngine
from .tokens import HFTokenPool, parse_tokens


def load_tokens():
    from app.shared.secrets import get_secret
    return parse_tokens(get_secret("hf_tokens_premium"))


def save_tokens(text):
    from app.shared.secrets import set_secret
    set_secret("hf_tokens_premium", "\n".join(parse_tokens(text)))


class PremiumServices(Services):
    def __init__(self, opts, state_dir, say=None):
        super().__init__()
        self.o = opts
        self.pool = HFTokenPool(load_tokens(), Path(state_dir) / "hf_pool.json", cooldown=opts.token_cooldown)
        self.engine = CloneEngine(self.pool, opts.hf_space, say=say, mode=opts.clone_mode)

    # ---- Smart Script: Whisper words + pyannote speakers + gender + emotion, split on speaker / pause / emotion
    def analyze(self, video, say=None, cancel=None):
        from app.translator.smart_script import scan_smart_script
        k, m = self.key()
        o = self.o
        tok = o.diar_token or (self.pool.tokens[0] if self.pool.tokens else "")
        cues, _note = scan_smart_script(video, lang=o.asr_lang, model=o.whisper_model, device=self.device(), hf_token=tok, use_emotion=True,
                                        break_on_silence=o.pause_split, max_line_secs=o.max_line, use_motion=False, use_story=False,
                                        split_on_emotion=True, ocr_fix=False, gemini_key=k, gemini_model=m, progress=say, cancel=cancel)
        return list(cues)

    def clone(self, text, reference, out_wav, style="", cancel=None):
        return self.engine.synth(text, reference, out_wav, style, cancel)

    def fit(self, cues, idxs, work, progress=None, cancel=None):
        """Premium timing: fit each clone to where the character really speaks, with a calm, steady speed per character."""
        from app.shared.ffmpeg_util import run_ffmpeg
        o = self.o
        items = [(cues[i].speaker or "?", max(0.1, cues[i].end - cues[i].start), self.clip_seconds(cues[i].audio)) for i in idxs]
        plan = D.plan_tempos(items, o.tempo_lo, o.tempo_hi, o.tempo_smooth)
        Path(work).mkdir(parents=True, exist_ok=True)
        for i, (t, _short) in zip(idxs, plan):
            if abs(t - 1.0) < 0.02:
                continue
            out = Path(work) / (Path(cues[i].audio).stem + f"_x{t:.2f}.wav")
            if not out.exists():
                run_ffmpeg(["-y", "-i", cues[i].audio, "-filter:a", f"atempo={t:.3f}", "-c:a", "pcm_s16le", str(out)], cancel=cancel)
            cues[i].audio = str(out)
        return plan
