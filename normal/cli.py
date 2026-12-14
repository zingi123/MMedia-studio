"""python -m normal.cli  video1.mp4 video2.mp4 --out D:\\Dubbed [--drive client_secret.json]"""
import argparse
from .options import NormalOptions
from .batch import run_batch


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("videos", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--export", nargs="+", default=["sub_voice"], choices=["sub_voice", "voice", "audio"])
    ap.add_argument("--no-demucs", action="store_true")
    ap.add_argument("--drive", default="", help="OAuth client json -> upload to Google Drive")
    a = ap.parse_args()
    o = NormalOptions(exports=a.export, demucs=not a.no_demucs, out_dir=a.out, dest="drive" if a.drive else "local", drive_client_secret=a.drive)
    bad = o.problems()
    if bad:
        raise SystemExit("; ".join(bad))
    run_batch(a.videos, o)


if __name__ == "__main__":
    main()
