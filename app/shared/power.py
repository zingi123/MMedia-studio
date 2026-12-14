"""Power helpers for unattended batches (no Qt, never raises).

    keep_awake(True)      the computer does not go to sleep while a batch is working (the screen may still turn off)
    keep_awake(False)     normal power rules again
    request("shutdown")   shut the computer down after `delay` seconds (default 60) - cancel() stops it
    request("sleep")      the same for sleep

Windows : SetThreadExecutionState (call it from the GUI thread, which lives as long as the app) and `shutdown /s /f /t N` (the countdown runs in
          Windows itself, so it still happens when the app is busy; `shutdown /a` cancels it).
macOS   : `caffeinate -i`, osascript / pmset.
Linux   : `systemd-inhibit`, systemctl.
"""
import ctypes
import shutil
import subprocess
import sys
import threading
import time

ACTIONS = ("shutdown", "sleep")
_WIN = sys.platform.startswith("win")
_MAC = sys.platform == "darwin"
_NOWIN = 0x08000000 if _WIN else 0
_ES_CONTINUOUS, _ES_SYSTEM_REQUIRED = 0x80000000, 0x00000001

_inhibit = {"proc": None}


def _run(cmd):
    """Run a command without a console window. -> True when it started and returned 0."""
    try:
        r = subprocess.run(cmd, capture_output=True, creationflags=_NOWIN, timeout=30)
        return r.returncode == 0
    except Exception:  # noqa
        return False


# ------------------------------------------------------------------ keep awake
def keep_awake(on=True):
    """-> True when the request could be made. Safe to call twice."""
    try:
        if _WIN:
            ctypes.windll.kernel32.SetThreadExecutionState(ctypes.c_uint(_ES_CONTINUOUS | (_ES_SYSTEM_REQUIRED if on else 0)))
            return True
        p = _inhibit["proc"]
        if not on:
            if p is not None and p.poll() is None:
                p.terminate()
            _inhibit["proc"] = None
            return True
        if p is not None and p.poll() is None:
            return True
        if _MAC and shutil.which("caffeinate"):
            cmd = ["caffeinate", "-i"]
        elif shutil.which("systemd-inhibit"):
            cmd = ["systemd-inhibit", "--what=idle:sleep", "--who=MediaStudio", "--why=Batch dubbing is running", "sleep", "2147483647"]
        else:
            return False
        _inhibit["proc"] = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return True
    except Exception:  # noqa
        return False


# ------------------------------------------------------------------ shutdown / sleep with a countdown
def _command(action):
    if _WIN:
        return ["rundll32.exe", "powrprof.dll,SetSuspendState", "0,1,0"] if action == "sleep" else ["shutdown", "/s", "/f", "/t", "0"]
    if _MAC:
        return ["pmset", "sleepnow"] if action == "sleep" else ["osascript", "-e", 'tell application "System Events" to shut down']
    return ["systemctl", "suspend"] if action == "sleep" else ["systemctl", "poweroff"]


class Pending:
    """A shutdown / sleep that happens in `delay` seconds unless cancel() is called."""

    def __init__(self, action, delay=60):
        if action not in ACTIONS:
            raise ValueError(f"unknown action: {action}")
        self.action, self.delay = action, max(5, int(delay))
        self.t0 = time.time()
        self.cancelled = self.fired = False
        self._os_level = False
        self._timer = None
        if _WIN and action == "shutdown":
            self._os_level = _run(["shutdown", "/s", "/f", "/t", str(self.delay), "/c", "MediaStudio: the batch is finished - shutting down"])
        if not self._os_level:
            self._timer = threading.Timer(self.delay, self._fire)
            self._timer.daemon = True
            self._timer.start()

    def _fire(self):
        if self.cancelled:
            return
        self.fired = True
        _run(_command(self.action))

    def cancel(self):
        self.cancelled = True
        if self._timer is not None:
            self._timer.cancel()
        if self._os_level:
            _run(["shutdown", "/a"])

    @property
    def remaining(self):
        return 0 if (self.cancelled or self.fired) else max(0, int(round(self.delay - (time.time() - self.t0))))


def request(action, delay=60):
    """-> Pending, or None when the action is unknown ("none")."""
    return Pending(action, delay) if action in ACTIONS else None
