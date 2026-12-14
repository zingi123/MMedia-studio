"""Pilot: dub only the first N seconds of the first video, so you can listen BEFORE a long batch."""
import copy
from pathlib import Path


def run_pilot(video, seconds, opts, svc, root, pipeline, log=print, cancel=None):
    base = Path(root) / "pilot"
    o = copy.deepcopy(opts)
    o.exports, o.dest, o.out_dir, o.keep_local, o.title_ai = ["sub_voice"], "local", str(base / "out"), True, False
    clip = base / "clip.mp4"
    base.mkdir(parents=True, exist_ok=True)
    log(f"Pilot: first {int(seconds)} s of {Path(video).name}")
    svc.cut(str(video), seconds, clip)
    r = pipeline(str(clip), o, svc, base / "work", log, cancel, None).run()
    return r
