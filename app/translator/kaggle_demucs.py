"""Demucs on a free Kaggle GPU (logic only, no Qt).

    1  audio of the video -> a SMALL mp3 (128 kbps), uploaded as a PRIVATE Kaggle dataset
    2  a notebook is pushed to Kaggle (GPU, internet on) and runs Demucs (htdemucs, vocals / no_vocals) - waits at most 2 hours
    3  vocals + no_vocals come back (flac -> wav) and are put in the normal stems folder (AU.stem_dir), so every later step
       (mixer, Auto Dub Nor export, ...) works exactly as if Demucs had run on this PC
    4  ANY problem (no key, quota, no internet, queue too long, too slow, notebook error, wrong result) raises KaggleUnavailable with
       the reason; the caller (separation.separate_auto) writes the reason to the log and runs Demucs on this PC instead.

Needs:  pip install kaggle   +   Kaggle username + API key (Kaggle > Settings > API).  Phone-verified Kaggle account (GPU + internet).
Resume: a job file is kept in <work>/kaggle/job.json - after STOP ALL / a crash the same notebook run is waited for / downloaded
        instead of uploading again.
"""
import inspect
import json
import os
import re
import shutil
import time
from pathlib import Path

from ..shared import secrets as SEC
from ..shared.ffmpeg_util import Cancelled, probe, run_ffmpeg
from ..shared.paths import work_dir
from ..studio import audio as AU

# ---- tunables ------------------------------------------------------------------------------------------------------------
MAX_WAIT_S = 2 * 3600        # total wait for the notebook (upload excluded). Longer -> PC
QUEUE_MAX_S = 15 * 60        # the notebook has not STARTED running after this long (Kaggle GPU queue) -> PC
POLL_S = 20                  # status check every ... seconds
DATASET_WAIT_S = 10 * 60     # the uploaded dataset must become "ready" within this time
NET_FAILS = 12               # this many status checks IN A ROW failing (no internet) -> PC
MP3_BITRATE = "128k"
JOB_MAX_AGE_S = 3 * 3600     # an unfinished job older than this is not resumed

_NOTEBOOK = r'''
import glob, os, shutil, subprocess, sys, time, traceback

OUT = "/kaggle/working/out"
os.makedirs(OUT, exist_ok=True)


def log(*a):
    print(*a, flush=True)


def run(cmd):
    log("$", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    log((r.stdout or "")[-2500:]); log((r.stderr or "")[-2500:])
    return r.returncode


try:
    t0 = time.time()
    log("nvidia-smi:", subprocess.run(["nvidia-smi", "-L"], capture_output=True, text=True).stdout.strip())
    import torch
    log("torch", torch.__version__, "cuda available:", torch.cuda.is_available())
    if not torch.cuda.is_available():
        raise RuntimeError("NO GPU in this Kaggle session (check the notebook accelerator / GPU quota)")
    if run([sys.executable, "-m", "pip", "install", "-q", "demucs", "soundfile"]) != 0:
        raise RuntimeError("pip install demucs failed (is internet ON in the notebook?)")
    import numpy as np
    import soundfile as sf
    from demucs.apply import apply_model
    from demucs.pretrained import get_model

    src = (glob.glob("/kaggle/input/**/audio.mp3", recursive=True) or [None])[0]
    if not src:
        raise RuntimeError("audio.mp3 not found in /kaggle/input: " + str(glob.glob("/kaggle/input/**/*", recursive=True)[:20]))
    ff = shutil.which("ffmpeg")
    if not ff:
        run([sys.executable, "-m", "pip", "install", "-q", "imageio-ffmpeg"])
        import imageio_ffmpeg
        ff = imageio_ffmpeg.get_ffmpeg_exe()
    SR = 44100
    raw = subprocess.run([ff, "-v", "error", "-i", src, "-f", "f32le", "-acodec", "pcm_f32le", "-ac", "2", "-ar", str(SR), "-"],
                         capture_output=True)
    if raw.returncode != 0 or not raw.stdout:
        raise RuntimeError("ffmpeg could not read audio.mp3: " + raw.stderr.decode("utf-8", "replace")[-500:])
    wav = torch.from_numpy(np.frombuffer(raw.stdout, dtype=np.float32).copy().reshape(-1, 2).T.copy())
    log("audio: %.1f s" % (wav.shape[1] / SR))

    model = get_model("htdemucs")
    model.eval()
    ref = wav.mean(0)
    wav = (wav - ref.mean()) / (ref.std() + 1e-8)
    with torch.no_grad():
        out = apply_model(model, wav[None], device="cuda", shifts=1, split=True, overlap=0.25, progress=True)[0]
    out = out * (ref.std() + 1e-8) + ref.mean()
    names = list(model.sources)
    vocals = out[names.index("vocals")]
    rest = sum(out[i] for i in range(len(names)) if names[i] != "vocals")
    for nm, t in (("vocals", vocals), ("no_vocals", rest)):
        a = np.clip(t.cpu().numpy().T, -1.0, 1.0)
        sf.write(os.path.join(OUT, nm + ".flac"), a, SR, subtype="PCM_16")
    open(os.path.join(OUT, "DONE.txt"), "w").write("ok %.1f s" % (time.time() - t0))
    log("DONE in %.1f s" % (time.time() - t0))
except BaseException:
    open("/kaggle/working/ERROR.txt", "w").write(traceback.format_exc())
    traceback.print_exc()
    raise
'''


def _make_notebook(code):
    """A minimal nbformat-4 notebook with one code cell (no nbformat package needed)."""
    lines = code.strip("\n").split("\n")
    src = [ln + "\n" for ln in lines[:-1]] + [lines[-1]]
    return json.dumps({"cells": [{"cell_type": "code", "execution_count": None, "metadata": {}, "outputs": [], "source": src}],
                       "metadata": {"kernelspec": {"display_name": "Python 3", "language": "python", "name": "python3"},
                                    "language_info": {"name": "python"}},
                       "nbformat": 4, "nbformat_minor": 5}, ensure_ascii=False)


class KaggleUnavailable(RuntimeError):
    """Kaggle could not (or may not) do the separation. str(e) is the reason that is written to the log."""


# ---------------------------------------------------------------------------------------------------- settings
def _cfg():
    from ..shared.settings import Settings
    s = Settings()                                   # a fresh read: sees what the Settings dialog just saved
    def num(k, d, lo, hi):
        try:
            return max(lo, min(hi, int(float(s.get(k)))))
        except (TypeError, ValueError):
            return d
    return {"enabled": bool(s.get("kaggle_demucs")),
            "user": (str(s.get("kaggle_username") or "") or os.environ.get("KAGGLE_USERNAME", "")).strip(),
            "key": (s.get("kaggle_key") or "").strip(),
            "wait_s": num("kaggle_timeout_min", MAX_WAIT_S // 60, 5, 240) * 60,
            "queue_s": num("kaggle_queue_min", QUEUE_MAX_S // 60, 2, 120) * 60,
            "acc": str(s.get("kaggle_accelerator") or "").strip()}


def skip_reason():
    """'' when Kaggle can be tried, otherwise the reason it is skipped (written to the log; the PC is used)."""
    c = _cfg()
    if not c["enabled"]:
        return "Kaggle Demucs is switched off in the settings"
    if not c["user"] or not c["key"]:
        return "no Kaggle username / API key saved (AI Providers → Kaggle)"
    return ""


def _api(user, key):
    """Authenticated KaggleApi, or KaggleUnavailable."""
    os.environ["KAGGLE_USERNAME"] = user
    if key.startswith("KGAT_"):
        os.environ["KAGGLE_API_TOKEN"] = key             # new style access token
    else:
        os.environ["KAGGLE_KEY"] = key
    try:
        from kaggle.api.kaggle_api_extended import KaggleApi
    except ImportError:
        raise KaggleUnavailable("the 'kaggle' python package is not installed (pip install kaggle)") from None
    except Exception as e:  # noqa - old versions authenticate on import and raise OSError
        raise KaggleUnavailable(f"kaggle package could not start: {_clean(e)}") from None
    api = KaggleApi()
    try:
        api.authenticate()
    except Exception as e:  # noqa
        raise KaggleUnavailable(f"Kaggle login failed - check username / key ({_clean(e)})") from None
    return api


def _clean(e, n=240):
    return SEC.redact(" ".join(str(e).split() or [e.__class__.__name__]))[:n]


def _why(e, step):
    """A readable reason for an exception of one Kaggle step."""
    t = f"{e.__class__.__name__} {e}".lower()
    if any(w in t for w in ("quota", "429", "too many requests", "limit exceeded", "limit reached", "not enough gpu")):
        return f"Kaggle quota / limit reached while {step} ({_clean(e)})"
    if any(w in t for w in ("401", "403", "unauthorized", "forbidden", "phone")):
        return f"Kaggle refused the request while {step} - check the key, and that the account is phone-verified ({_clean(e)})"
    if any(w in t for w in ("connection", "timed out", "timeout", "name resolution", "network", "ssl", "max retries")):
        return f"no internet / Kaggle not reachable while {step} ({_clean(e)})"
    return f"Kaggle error while {step}: {_clean(e)}"


def test_connection():
    """-> (ok, message). Used by the AI Providers dialog."""
    c = _cfg()
    if not c["user"] or not c["key"]:
        return False, "Enter the Kaggle username and API key first."
    try:
        api = _api(c["user"], c["key"])
        try:
            api.dataset_list(mine=True)
        except TypeError:
            pass
    except KaggleUnavailable as e:
        return False, str(e)
    except Exception as e:  # noqa
        return False, _why(e, "testing the connection")
    return True, f"Logged in to Kaggle as {c['user']}. GPU notebooks need a phone-verified account."


# ---------------------------------------------------------------------------------------------------- helpers
def _slug(video):
    import hashlib
    h = hashlib.sha1((str(Path(video).resolve()) + str(time.time())).encode("utf-8", "replace")).hexdigest()[:10]
    return f"msdemucs-{h}"


def _status(api, ref):
    """-> (state, message) with state in queued | running | complete | error | cancelled | unknown."""
    r = api.kernels_status(ref)
    raw = getattr(r, "status", r)
    s = str(getattr(raw, "name", raw)).lower()
    msg = getattr(r, "failure_message", None) or getattr(r, "failureMessage", None) or ""
    if "complete" in s:
        st = "complete"
    elif "error" in s or "fail" in s:
        st = "error"
    elif "cancel" in s:
        st = "cancelled"
    elif "running" in s:
        st = "running"
    elif "queue" in s or "new" in s:
        st = "queued"
    else:
        st = "unknown"
    return st, str(msg or "")


def _sleep(sec, cancel):
    end = time.time() + sec
    while time.time() < end:
        if cancel and cancel():
            raise Cancelled()
        time.sleep(0.5)


def _job_file(video):
    d = work_dir(Path(video).stem) / "kaggle"
    d.mkdir(parents=True, exist_ok=True)
    return d / "job.json"


def _video_sig(video):
    try:
        return {"size": os.path.getsize(video), "dur": round(float(probe(video)["duration"]), 1)}
    except Exception:  # noqa
        return {}


def _convert(flac, wav, cancel):
    run_ffmpeg(["-y", "-i", str(flac), "-ac", "2", "-ar", "44100", "-c:a", "pcm_s16le", str(wav)], cancel=cancel)


# ---------------------------------------------------------------------------------------------------- the job
def run(video, say=None, cancel=None):
    """Separate `video` on Kaggle. Result: AU.stem_paths(video) vocals.wav + no_vocals.wav. Raises KaggleUnavailable / Cancelled."""
    say = say or (lambda *_: None)
    c = _cfg()
    api = _api(c["user"], c["key"])
    user = c["user"]
    d = _job_file(video).parent
    jf = _job_file(video)
    sig = _video_sig(video)
    job = None
    if jf.exists():                                                  # resume an earlier run of THIS video
        try:
            j = json.loads(jf.read_text(encoding="utf-8"))
            if j.get("sig") == sig and time.time() - float(j.get("t", 0)) < JOB_MAX_AGE_S and j.get("ref") and j.get("user") == user:
                job = j
        except Exception:  # noqa
            job = None
        if job is None:
            jf.unlink(missing_ok=True)
    if job is not None:
        try:
            st, msg = _status(api, job["ref"])
        except Exception:  # noqa
            st = "unknown"
        if st in ("error", "cancelled", "unknown"):
            say(f"   Kaggle: the earlier notebook run is not usable ({st}) - starting again.")
            jf.unlink(missing_ok=True)
            job = None
        else:
            say(f"   Kaggle: continuing the earlier notebook run ({job['ref']}, {st}).")

    if job is None:
        job = _submit(api, video, user, d, c, sig, say, cancel)
        jf.write_text(json.dumps(job), encoding="utf-8")

    _wait(api, job, c, say, cancel)
    _fetch(api, job, video, d, say, cancel)
    jf.unlink(missing_ok=True)
    shutil.rmtree(d / "input", ignore_errors=True)
    shutil.rmtree(d / "output", ignore_errors=True)
    shutil.rmtree(d / "nb", ignore_errors=True)
    _cleanup_remote(api, job)


def _submit(api, video, user, d, c, sig, say, cancel):
    inp, nb = d / "input", d / "nb"
    shutil.rmtree(inp, ignore_errors=True)
    shutil.rmtree(nb, ignore_errors=True)
    inp.mkdir(parents=True), nb.mkdir(parents=True)
    # 1 small mp3
    say("   Kaggle ①: extracting the audio as a small mp3 ...")
    mp3 = inp / "audio.mp3"
    run_ffmpeg(["-y", "-i", str(video), "-vn", "-ac", "2", "-ar", "44100", "-b:a", MP3_BITRATE, str(mp3)], cancel=cancel)
    if not mp3.exists() or mp3.stat().st_size < 1000:
        raise KaggleUnavailable("the video has no audio to separate")
    slug = _slug(video)
    ds_ref, kn_ref = f"{user}/{slug}", f"{user}/{slug}-nb"
    # 2 private dataset
    (inp / "dataset-metadata.json").write_text(json.dumps(
        {"title": slug, "id": ds_ref, "licenses": [{"name": "CC0-1.0"}], "isPrivate": True}), encoding="utf-8")
    say(f"   Kaggle ②: uploading {mp3.stat().st_size / 1e6:.1f} MB as a private dataset ...")
    try:
        api.dataset_create_new(folder=str(inp), public=False, quiet=True, convert_to_csv=False, dir_mode="skip")
    except Exception as e:  # noqa
        raise KaggleUnavailable(_why(e, "uploading the audio")) from None
    if cancel and cancel():
        raise Cancelled()
    t0 = time.time()
    ready, tries = False, 0
    while time.time() - t0 < DATASET_WAIT_S:
        try:
            s = str(api.dataset_status(ds_ref)).lower()
            tries = 0
            if "ready" in s:
                ready = True
                break
            if "error" in s or "fail" in s:
                raise KaggleUnavailable(f"Kaggle could not process the dataset ({s})")
        except KaggleUnavailable:
            raise
        except Exception as e:  # noqa
            tries += 1
            if tries >= NET_FAILS:
                raise KaggleUnavailable(_why(e, "waiting for the dataset")) from None
        _sleep(5, cancel)
    if not ready:
        raise KaggleUnavailable("the uploaded dataset did not become ready in time")
    # 3 notebook
    (nb / "notebook.ipynb").write_text(_make_notebook(_NOTEBOOK), encoding="utf-8")
    (nb / "kernel-metadata.json").write_text(json.dumps({
        "id": kn_ref, "title": f"{slug}-nb", "code_file": "notebook.ipynb", "language": "python", "kernel_type": "notebook",
        "is_private": "true", "enable_gpu": "true", "enable_tpu": "false", "enable_internet": "true",
        "dataset_sources": [ds_ref], "competition_sources": [], "kernel_sources": [], "model_sources": []}), encoding="utf-8")
    say("   Kaggle ③: starting the notebook on a Kaggle GPU (Demucs) ...")
    resp, last = None, ""
    for attempt in range(8):                                        # a fresh dataset may need a moment before it can be attached
        resp = _push(api, nb, c["acc"])
        err = str(getattr(resp, "error", "") or "")
        bad = getattr(resp, "invalidDatasetSources", None) or getattr(resp, "invalid_dataset_sources", None)
        if not err and not bad:
            break
        last = err or f"dataset not accepted yet: {bad}"
        if err and "dataset" not in err.lower():
            raise KaggleUnavailable(_why(RuntimeError(err), "starting the notebook"))
        _sleep(10, cancel)
    else:
        raise KaggleUnavailable(f"Kaggle did not accept the notebook: {_clean(last)}")
    ref = str(getattr(resp, "ref", "") or "")
    m = re.search(r"([\w\-]+/[\w\-]+)\s*$", ref.strip("/"))
    ref = m.group(1) if m else kn_ref
    if ref.lower() != kn_ref.lower():
        ref = kn_ref
    return {"ref": ref, "ds": ds_ref, "user": user, "sig": sig, "t": time.time()}


def _push(api, nb, acc):
    """kernels_push, asking for the T4 when this kaggle version can; without it when that is refused."""
    try:
        has_acc = "acc" in inspect.signature(api.kernels_push).parameters
    except (TypeError, ValueError):
        has_acc = False
    if acc and has_acc:
        try:
            r = api.kernels_push(str(nb), acc=acc)
            if not str(getattr(r, "error", "") or ""):
                return r
        except Exception as e:  # noqa
            if "quota" in str(e).lower():
                raise KaggleUnavailable(_why(e, "starting the notebook")) from None
    try:
        return api.kernels_push(str(nb))
    except Exception as e:  # noqa
        raise KaggleUnavailable(_why(e, "starting the notebook")) from None


def _wait(api, job, c, say, cancel):
    ref, t0 = job["ref"], time.time()
    started, last_state, fails, last_say = None, "", 0, 0.0
    while True:
        if cancel and cancel():
            say("   Kaggle: stopped waiting (the notebook may keep running on Kaggle; run again to continue it).")
            raise Cancelled()
        try:
            st, msg = _status(api, ref)
            fails = 0
        except Exception as e:  # noqa
            fails += 1
            if fails >= NET_FAILS:
                raise KaggleUnavailable(_why(e, "checking the notebook")) from None
            _sleep(POLL_S, cancel)
            continue
        now = time.time()
        if st == "running" and started is None:
            started = now
        if st != last_state or now - last_say > 300:
            say(f"   Kaggle: notebook {st} ({int((now - t0) / 60)} min) ...")
            last_state, last_say = st, now
        if st == "complete":
            return
        if st in ("error", "cancelled"):
            raise KaggleUnavailable(f"the Kaggle notebook {st}: {_failure_text(api, job, msg)}")
        if started is None and now - t0 > c["queue_s"]:
            raise KaggleUnavailable(f"no free Kaggle GPU: the notebook did not start within {c['queue_s'] // 60} min (queue too long)")
        if now - t0 > c["wait_s"]:
            raise KaggleUnavailable(f"too slow: the Kaggle notebook was not finished after {c['wait_s'] // 60} min")
        _sleep(POLL_S, cancel)


def _failure_text(api, job, msg):
    """Why the notebook failed: Kaggle's message, else the last lines of its log."""
    if msg:
        return _clean(msg)
    try:
        tmp = Path(work_dir("_kaggle_err"))
        shutil.rmtree(tmp, ignore_errors=True)
        tmp.mkdir(parents=True, exist_ok=True)
        api.kernels_output(job["ref"], path=str(tmp), force=True, quiet=True)
        for f in list(tmp.rglob("ERROR.txt")) + list(tmp.rglob("*.log")):
            t = f.read_text(encoding="utf-8", errors="replace").strip()
            if t:
                return _clean(t[-400:], 400)
    except Exception:  # noqa
        pass
    return "no details"


def _fetch(api, job, video, d, say, cancel):
    out = d / "output"
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    say("   Kaggle ④: downloading vocals + no_vocals ...")
    try:
        api.kernels_output(job["ref"], path=str(out), force=True, quiet=True)
    except Exception as e:  # noqa
        raise KaggleUnavailable(_why(e, "downloading the result")) from None
    voc = next(iter(out.rglob("vocals.flac")), None)
    bg = next(iter(out.rglob("no_vocals.flac")), None)
    if voc is None or bg is None:
        raise KaggleUnavailable("the notebook finished but vocals / no_vocals were not in its output: " + _failure_text(api, job, ""))
    sd = AU.stem_dir(video)
    sd.mkdir(parents=True, exist_ok=True)
    p = AU.stem_paths(video)
    tv, tb = sd / "vocals.part.wav", sd / "no_vocals.part.wav"
    try:
        _convert(voc, tv, cancel)
        _convert(bg, tb, cancel)
        try:                                                         # the stems must be as long as the video, else something went wrong
            vd = float(probe(video)["duration"])
            if abs(AU.wav_duration(tb) - vd) > 3.0:
                raise KaggleUnavailable(f"the returned audio is {AU.wav_duration(tb):.0f}s but the video is {vd:.0f}s")
        except KaggleUnavailable:
            raise
        except Exception:  # noqa - cannot measure: accept
            pass
        os.replace(tv, p["vocals"])
        os.replace(tb, p["no_vocals"])                               # no_vocals LAST: its existence means "finished"
    except Exception:
        tv.unlink(missing_ok=True)
        tb.unlink(missing_ok=True)
        raise


def _cleanup_remote(api, job):
    """Best effort: remove the uploaded private dataset again (older kaggle versions cannot - then it simply stays private)."""
    fn = getattr(api, "dataset_delete", None)
    if fn is None:
        return
    try:
        owner, slug = job["ds"].split("/", 1)
        fn(owner, slug)
    except Exception:  # noqa
        pass
