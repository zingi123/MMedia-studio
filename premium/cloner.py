"""Clone a REAL human voice (reference recording) and speak Khmer with it, on a Hugging Face Space, rotating tokens on quota errors."""
import re, shutil, threading, time
from pathlib import Path

from .tokens import HFTokenPool, is_bad_token, is_quota, is_transient, retry_after_seconds


class CloneEngine:
    def __init__(self, pool: HFTokenPool, space="", api_name="", say=None, call=None, finish=None, max_transient=5,
                 mode="local_first", local=None, local_ok=None):
        self.pool, self.space, self.api_name = pool, space, api_name
        self.say = say or (lambda *_: None)
        self._call = call or self._gradio_call          # call(token, text, reference, cancel) -> path of an audio file
        self._finish = finish or self._to_wav           # finish(src, out_wav)
        self.max_transient = max_transient
        self._clients, self._lock = {}, threading.Lock()
        self.mode = mode                                  # local_first | hf_only | local_only
        self._local = local or self._local_synth
        self._local_ok = local_ok or self._cuda_ok
        self._local_fail, self._local_off = 0, False

    # ---- real Space call (reuses the endpoint-matching code of voice_clone.py)
    def _gradio_call(self, token, text, reference, cancel):
        from gradio_client import Client
        from app.translator import voice_clone as vc
        from app.shared.ffmpeg_util import Cancelled
        space = self.space or vc._hf_space()
        with self._lock:
            ent = self._clients.get(token)
            if ent is None:
                try:
                    client = Client(space, token=token, verbose=False)
                except TypeError:                          # older gradio_client
                    client = Client(space, hf_token=token, verbose=False)
                api, params = vc._pick_endpoint(client, self.api_name or str(vc._setting("hf_api_name", "")).strip())
                ent = self._clients[token] = (client, api, params)
        client, api, params = ent
        job = client.submit(*vc._build_args(params, text, reference), api_name=api)
        while not job.done():
            if cancel and cancel():
                job.cancel(); raise Cancelled()
            time.sleep(0.3)
        src = vc._first_audio_path(job.result())
        if not src or not Path(src).exists():
            raise RuntimeError("Hugging Face returned no audio file")
        return src

    @staticmethod
    def _cuda_ok():
        try:
            import torch
            return bool(torch.cuda.is_available())
        except Exception:  # noqa
            return False

    def _local_synth(self, text, reference, out_wav, cancel):
        """The VoxCPM2 model of voice_clone.py on THIS PC's GPU (no quota). Same code path as voice_clone.synthesize_clone."""
        import wave
        import numpy as np
        from app.translator import voice_clone as vc
        from app.shared.ffmpeg_util import Cancelled
        with vc._gpu_lock:
            eng = vc.get_engine(None, cancel)
            try:
                chunks = []
                for ch in eng.generate_streaming(text=text, reference_wav_path=str(reference), cfg_value=vc.CFG_VALUE, inference_timesteps=vc._steps()):
                    if cancel and cancel():
                        raise Cancelled()
                    chunks.append(np.asarray(ch, dtype=np.float32))
                if not chunks:
                    raise RuntimeError("the model produced no audio")
                wav, sr = np.concatenate(chunks), int(eng.tts_model.sample_rate)
            except Cancelled:
                raise
            except Exception as e:  # noqa
                raise vc._translate_error(e) from e
            finally:
                vc._free_gpu()
        with wave.open(str(out_wav), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(sr)
            w.writeframes((np.clip(wav, -1.0, 1.0) * 32767.0).astype(np.int16).tobytes())

    @staticmethod
    def _to_wav(src, out_wav):
        from app.shared.ffmpeg_util import run_ffmpeg
        run_ffmpeg(["-y", "-i", str(src), "-vn", "-ac", "1", "-c:a", "pcm_s16le", str(out_wav)])

    @staticmethod
    def prepare_text(text, style=""):
        t = re.sub(r"\s+", " ", str(text or "")).strip().lstrip("(（").strip()
        s = re.sub(r"[()（）]", " ", str(style or "")).strip()
        return f"({s}) {t}" if (s and t) else t

    def synth(self, text, reference, out_wav, style="", cancel=None):
        t = self.prepare_text(text, style)
        if not t:
            raise ValueError("empty text")
        if not Path(reference).exists():
            raise FileNotFoundError(f"reference voice missing: {reference}")
        out_wav = Path(out_wav); out_wav.parent.mkdir(parents=True, exist_ok=True)
        if self.mode != "hf_only" and not self._local_off and self._local_ok():
            try:
                self._local(t, str(reference), out_wav, cancel)
                if out_wav.exists() and out_wav.stat().st_size >= 1000:
                    self._local_fail = 0
                    return str(out_wav)
                raise RuntimeError("local clone made no audio")
            except Exception as e:  # noqa
                if type(e).__name__ in ("Cancelled", "Stopped"):
                    raise
                self._local_fail += 1
                self.say(f"local GPU clone failed ({str(e)[:70]})" + (" - using Hugging Face from now on" if self._local_fail >= 2 else ""))
                if self._local_fail >= 2:
                    self._local_off = True
                if self.mode == "local_only":
                    raise
        elif self.mode == "local_only":
            raise RuntimeError("local clone is not available on this PC (no CUDA GPU / model)")
        transient = 0
        while True:
            tok = self.pool.acquire(cancel, self.say)
            try:
                src = self._call(tok, t, str(reference), cancel)
            except Exception as e:  # noqa - decided by the text of the error
                msg = str(e)
                if is_quota(msg):
                    self.pool.exhausted(tok, retry_after_seconds(msg))
                    self.say(f"token …{tok[-4:]} is used up -> next token")
                    continue
                if is_bad_token(msg):
                    self.pool.bad(tok)
                    self.say(f"token …{tok[-4:]} was rejected -> next token")
                    continue
                if is_transient(msg) and transient < self.max_transient:
                    transient += 1
                    self.say(f"Space not ready ({msg[:50]}) - again in {5 * transient}s")
                    time.sleep(5 * transient)
                    continue
                raise
            self.pool.ok(tok)
            self._finish(src, out_wav)
            if not out_wav.exists() or out_wav.stat().st_size < 1000:
                raise RuntimeError("the cloned voice produced no audio")
            return str(out_wav)
