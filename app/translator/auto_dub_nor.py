"""Auto Dub Nor - the lean dubbing chain for the Normal screen (logic only, no Qt).

    video -> on-screen text (OCR, text + start + end ONLY: no speaker, no pace, no Emotion Raw)
          -> Demucs in the BACKGROUND (Kaggle GPU T4 first, this PC when Kaggle fails; runs while the text is translated and the
             voice is made; the original voice stem is deleted the moment Demucs is done - only the music / effects are kept)
          -> Gemini translation into natural spoken Khmer, repeated until every line is translated (no review pass)
          -> ONE voice for the whole video, several lines made at the same time (edge-tts waits for the network)
          -> every line is sped up / slowed down to its own time slot, the voice starts exactly where the line starts
          -> export (Video + Khmer voice + the original background)

Everything slow is either skipped (no analysis) or overlapped (Demucs / voice), which is where the time is saved.
"""
import threading
import time
from pathlib import Path

from ..shared.ffmpeg_util import Cancelled, probe
from ..shared.paths import work_dir
from ..studio import audio as AU
from . import speech_rate as SR
from .translator_engine import make_provider, translate_cues

# ---- tunables (judgement calls - change here, nowhere else) ---------------------------------------------------------
NOR_BLEND = 0.25           # 0 = every line exactly on its own length, 1 = whole video at one pace (see speech_rate)
NOR_MIN, NOR_MAX = 0.88, 1.40   # allowed tempo per line: below ~0.88 the voice drags, above ~1.4 it is rushed
TTS_THREADS = 4            # lines made at the same time (edge-tts); 1 = one by one. More than ~6 can get throttled by Microsoft
MAX_STALLS = 0             # translation: 0 = NEVER give up (translate until every line is done; STOP ALL ends it). N = stop after N rounds in a row
                           # without a new line (setting nor_translate_max_stalls overrides this)
BACKOFF = (3, 6, 12, 24, 30, 45, 60)     # seconds to wait before the next translation round (the last value repeats)
QUOTA_BACKOFF = (65, 120, 300)           # quota / rate limit: the per-minute limit of Gemini resets after ~60 s, so wait longer
FATAL_KINDS = {"auth", "missing"}        # retrying cannot fix a wrong key / no key
MODEL_ERRS = 5             # "model" errors IN A ROW before it is treated as fatal (a model error can also be a passing network problem)
BATCH_START, BATCH_MIN = 50, 4           # lines per Gemini call; halved after a round without progress, doubled again after a good round


def nap(sec, cancel):
    end = time.time() + sec
    while time.time() < end:
        if cancel and cancel():
            raise Cancelled()
        time.sleep(0.2)


def pending(cues):
    """Indexes of lines that still have original text but no Khmer."""
    return [i for i, c in enumerate(cues) if c.text.strip() and not c.translation.strip()]


def _kind(exc):
    cause = exc.__cause__ or exc          # translate_cues wraps ProviderError in RuntimeError: the kind is on the cause
    return getattr(cause, "kind", "")


def translate_until_done(cues, api_key, model, src_lang="auto", progress=None, cancel=None, max_stalls=None, glossary=""):
    """Gemini only. Translates EVERY line. On any error (network, quota, server overload, unusable answer, a line the AI skipped) it waits
    and tries AGAIN with only the lines still missing (finished lines are never redone), with smaller requests after a bad round.
    It does not give up (max_stalls = 0): only a problem that waiting cannot fix (no / invalid key, a wrong model name 5 times in a row)
    and STOP ALL end it. With max_stalls = N it stops after N rounds in a row without any new line."""
    say = progress or (lambda *_: None)
    if max_stalls is None:
        try:
            from ..shared.settings import Settings
            max_stalls = int(float(Settings().get("nor_translate_max_stalls") or 0))
        except Exception:  # noqa
            max_stalls = MAX_STALLS
    ok, why = make_provider(0, api_key, model).configured()
    if not ok:
        raise RuntimeError(why + " (free key at aistudio.google.com)")
    stalls, rnd, last, last_kind, model_errs, quota_n, batch = 0, 0, "", "", 0, 0, BATCH_START
    while True:
        if cancel and cancel():
            raise Cancelled()
        before = len(pending(cues))
        if not before:
            return cues
        rnd += 1
        last_kind = ""
        try:
            translate_cues(cues, engine=0, api_key=api_key, model=model, src_lang=src_lang, glossary=glossary,
                           batch_size=batch, progress=progress, cancel=cancel)
            last = ""
        except Cancelled:
            raise
        except Exception as e:  # noqa - decide below whether waiting can help
            last_kind = _kind(e)
            if last_kind in FATAL_KINDS:
                raise
            last = str(e) or e.__class__.__name__
        after = len(pending(cues))
        if not after:
            return cues
        model_errs = model_errs + 1 if last_kind == "model" else 0
        quota_n = quota_n + 1 if last_kind == "quota" else 0
        if model_errs >= MODEL_ERRS:
            raise RuntimeError(f"Gemini model problem {MODEL_ERRS} times in a row - check the model name in AI Providers ({last[:160]})")
        if after < before:                                 # progress: keep going, bigger requests again
            stalls = 0
            batch = min(BATCH_START, batch * 2)
        else:                                              # nothing new: smaller requests are more likely to get through
            stalls += 1
            batch = max(BATCH_MIN, batch // 2)
        if max_stalls and stalls >= max_stalls:
            raise RuntimeError(f"{after} line(s) could not be translated after {rnd} rounds" + (f" ({last})" if last else "") +
                               ". Check the internet / Gemini quota, then run it again - finished lines are kept.")
        if quota_n:                                        # rate limit / quota: 65 s, then 120 s, then 300 s ...
            wait = QUOTA_BACKOFF[min(quota_n - 1, len(QUOTA_BACKOFF) - 1)]
        else:                                              # 1st failed round -> 3 s, then 6, 12, 24 ... (a round WITH progress -> 3 s only)
            wait = BACKOFF[min(max(stalls - 1, 0), len(BACKOFF) - 1)] if stalls else BACKOFF[0]
        say(f"↻ Translate round {rnd}: {after} line(s) left" + (f" ({last[:140]})" if last else " (the AI skipped some lines)") +
            f" - trying again in {wait}s, {batch} line(s) per request ...")
        nap(wait, cancel)


# ---------------------------------------------------------------------------------------------------- Demucs in the background
def drop_stale_stems(video):
    """Work folders are named after the FILE NAME, so two different videos called the same would share (wrong) stems.
    If the stored background is not as long as this video, it belongs to another video: remove it so it is made again. -> True if removed."""
    p = AU.stem_paths(video)
    if not p["no_vocals"].exists():
        return False
    try:
        same = abs(AU.wav_duration(p["no_vocals"]) - float(probe(video)["duration"])) <= 1.5
    except Exception:  # noqa - unreadable stem: do not trust it
        same = False
    if same:
        return False
    import shutil
    shutil.rmtree(AU.stem_dir(video).parent.parent, ignore_errors=True)      # the whole <work>/demucs folder
    (work_dir(Path(video).stem) / "orig.wav").unlink(missing_ok=True)
    return True


class BackgroundDemucs:
    """Demucs in its own thread. Nothing in the chain needs the stems before the export, so it runs next to the translation / voice
    (which wait for the network). On success vocals.wav is deleted at once (only the Background stem stays). Optional: a failure is
    remembered in .error and the dub simply goes on without the original music.
    The separation goes through separate_auto: Kaggle GPU (T4) first, this PC when Kaggle is not set up / fails (the reason is logged).
    Messages of the thread are collected in .messages (drain() hands them to the GUI thread, which writes them to the log)."""

    def __init__(self, video, device="cpu", python=""):
        self.video, self.device, self.python = video, device, python
        self.stop_ev = threading.Event()
        self.state, self.error, self.vocals_deleted = "idle", "", False
        self._t = None
        self._msgs, self._lock = [], threading.Lock()

    def log(self, msg):
        with self._lock:
            self._msgs.append(str(msg))

    def drain(self):
        with self._lock:
            out, self._msgs = self._msgs, []
        return out

    def start(self):
        if AU.have_bg(self.video):                  # made before (a resumed run)
            self.vocals_deleted = AU.delete_vocals(self.video)
            self.state = "done"
            return
        self.state = "running"
        self._t = threading.Thread(target=self._run, daemon=True)
        self._t.start()

    def _run(self):
        from .separation import separate_auto
        try:
            separate_auto(self.video, self.device, progress=None, cancel=self.stop_ev.is_set, python=self.python, log=self.log)
            if not AU.have_bg(self.video):
                raise RuntimeError("Demucs finished but the background stem was not found.")
            self.vocals_deleted = AU.delete_vocals(self.video)
            self.state = "done"
        except Cancelled:
            self.state = "cancelled"
        except Exception as e:  # noqa
            self.error, self.state = str(e) or e.__class__.__name__, "failed"

    def stop(self):
        self.stop_ev.set()

    @property
    def running(self):
        return self._t is not None and self._t.is_alive()

    def wait(self, cancel=None):
        """Block (inside a Worker job) until Demucs is finished. STOP ALL stops Demucs too. -> final state."""
        while self._t is not None and self._t.is_alive():
            if cancel and cancel():
                self.stop()
                raise Cancelled()
            time.sleep(0.3)
        return self.state


# ---------------------------------------------------------------------------------------------------- voice fit
def fit_voices(cues, idxs, work, progress=None, cancel=None):
    """Speed up / slow down each generated line so it fits ITS OWN time slot (pitch kept). Returns log lines.
    Lines the tempo range cannot fit are caught later by the export (up to x1.5, then into the gap, then trimmed)."""
    return SR.fit_cues(cues, list(idxs), work, progress=progress, cancel=cancel, blend=NOR_BLEND, min_f=NOR_MIN, max_f=NOR_MAX)
