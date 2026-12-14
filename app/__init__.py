"""Keep OpenCV / its FFmpeg backend quiet (no stream metadata such as major_brand / encoder / comment in the terminal)."""
import os

os.environ.setdefault("OPENCV_LOG_LEVEL", "ERROR")
os.environ.setdefault("OPENCV_FFMPEG_LOGLEVEL", "-8")   # AV_LOG_QUIET
