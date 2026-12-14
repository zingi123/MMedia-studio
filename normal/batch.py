"""Batch: one video after another with the SAME options; one failure never stops the queue; resumable; report at the end."""
import time
from pathlib import Path

from .pipeline import NormalPipeline, Stopped
from .state import BatchState, report_text
from .naming import safe_filename


def run_batch(videos, opts, svc=None, root=None, log=print, cancel=None, drive=None, resume=True, on_video=None, pipeline=None):
    from .services import Services
    svc = svc or Services()
    pipeline = pipeline or NormalPipeline
    root = Path(root or Path(opts.out_dir or ".") / ".normal_batch")
    st = BatchState(root / "batch_state.json")
    if not resume:
        st.data = {"created": st.data["created"], "videos": {}, "order": [], "drive_folder_id": ""}
    st.set_queue([str(v) for v in videos])
    if opts.dest == "drive" and drive is None:
        from .drive import DriveStore
        drive = DriveStore(opts.drive_client_secret, root / "drive_token.json", opts.drive_full_access).connect(interactive=False)
    t0 = time.time()
    total = len(st.data["order"])
    for attempt in (1, 2):                                   # 2nd pass = retry of the failed ones
        for n, v in enumerate(st.data["order"], 1):
            if st.status(v) in ("done", "review") or (attempt == 2 and st.status(v) != "failed"):
                continue
            if cancel and cancel():
                break
            log(f"═══ {n}/{total}  {Path(v).name}" + ("  (retry)" if attempt == 2 else ""))
            if on_video:
                on_video(n, total, v)
            try:
                r = pipeline(v, opts, svc, root / "work" / safe_filename(Path(v).stem), log, cancel, drive).run()
                st.update(v, **r)
                log(f"✓ {r['status']}: {r['title']}")
            except Stopped:
                st.update(v, status="pending", detail="stopped"); break
            except Exception as e:  # noqa - the queue goes on
                st.update(v, status="failed", detail=str(e)[:300])
                log(f"✗ failed: {str(e)[:200]}")
    rep = report_text(st, time.time() - t0)
    (root / "batch_report.txt").write_text(rep, encoding="utf8")
    log(rep)
    return st
