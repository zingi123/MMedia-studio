"""Hugging Face token RING. Use token #1 until it runs out, then #2, ... the last, then back to #1 (when its quota has come back).
Only what the error text proves is trusted: quota -> cool down (the 'try again in H:MM:SS' time when given), invalid token -> disabled.
State on disk keeps only a SHA-1 prefix of each token, never the token."""
import hashlib, json, re, threading, time
from pathlib import Path


class PoolError(RuntimeError):
    pass


_QUOTA = ("quota", "exceeded", "rate limit", "too many requests", "429", "zerogpu", "no gpu was available")
_BAD = ("invalid token", "invalid credentials", "unauthorized", "401", "invalid username or password", "token is invalid")
_TRANSIENT = ("not running", "sleeping", "building", "timed out", "timeout", "503", "502", "504", "connection", "temporarily")


def is_quota(msg):
    m = str(msg).lower()
    return any(k in m for k in _QUOTA)


def is_bad_token(msg):
    m = str(msg).lower()
    return any(k in m for k in _BAD) and not is_quota(m)


def is_transient(msg):
    m = str(msg).lower()
    return any(k in m for k in _TRANSIENT) and not is_quota(m)


def retry_after_seconds(msg):
    s = str(msg)
    m = re.search(r"(\d+):(\d{2}):(\d{2})", s)                       # ZeroGPU: "Try again in 0:12:34"
    if m:
        return int(m[1]) * 3600 + int(m[2]) * 60 + int(m[3])
    m = re.search(r"retry[- ]after\D{0,3}(\d+)", s, re.I)
    if m:
        return int(m[1])
    m = re.search(r"(\d+)\s*(?:minutes?|mins?)\b", s, re.I)
    return int(m[1]) * 60 if m else None


def parse_tokens(text):
    out, seen = [], set()
    for line in str(text or "").replace(",", "\n").splitlines():
        t = line.strip()
        if t and not t.startswith("#") and t not in seen:
            seen.add(t); out.append(t)
    return out


class HFTokenPool:
    def __init__(self, tokens, state_path=None, cooldown=1800, clock=time.time, sleep=time.sleep):
        self.tokens = parse_tokens("\n".join(tokens) if not isinstance(tokens, str) else tokens)
        self.cooldown, self._clock, self._sleep = cooldown, clock, sleep
        self.i = 0
        self.until, self.bad_keys = {}, set()
        self._lock = threading.Lock()
        self._path = Path(state_path) if state_path else None
        self._load()

    @staticmethod
    def key(token):
        return hashlib.sha1(token.encode("utf8")).hexdigest()[:12]

    def _load(self):
        if self._path and self._path.exists():
            try:
                d = json.loads(self._path.read_text(encoding="utf8"))
                self.until = {k: float(v) for k, v in d.get("until", {}).items()}
                self.bad_keys = set(d.get("bad", []))
                self.i = int(d.get("i", 0)) % max(1, len(self.tokens))
            except (OSError, ValueError):
                pass

    def _save(self):
        if self._path:
            try:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                self._path.write_text(json.dumps({"until": self.until, "bad": sorted(self.bad_keys), "i": self.i}), encoding="utf8")
            except OSError:
                pass

    def _usable(self, t, now):
        k = self.key(t)
        return k not in self.bad_keys and self.until.get(k, 0) <= now

    def acquire(self, cancel=None, say=None):
        """The token to use now. Sticks to the current one until it is reported exhausted; waits when ALL are used up."""
        say = say or (lambda *_: None)
        while True:
            with self._lock:
                n = len(self.tokens)
                if n == 0:
                    raise PoolError("no Hugging Face token was added")
                live = [t for t in self.tokens if self.key(t) not in self.bad_keys]
                if not live:
                    raise PoolError("every Hugging Face token was rejected as invalid")
                now = self._clock()
                for step in range(n):
                    idx = (self.i + step) % n
                    if self._usable(self.tokens[idx], now):
                        self.i = idx
                        return self.tokens[idx]
                wake = min(self.until.get(self.key(t), now) for t in live)
                wait = max(1.0, wake - now)
            say(f"all {len(live)} token(s) used up - waiting {wait / 60:.1f} min for the first one to come back")
            if cancel and cancel():
                from normal.pipeline import Stopped
                raise Stopped("stopped")
            self._sleep(min(5.0, wait))

    def exhausted(self, token, retry_after=None):
        with self._lock:
            self.until[self.key(token)] = self._clock() + max(30.0, float(retry_after or self.cooldown))
            if self.tokens and self.tokens[self.i % len(self.tokens)] == token:     # idempotent for parallel threads
                self.i = (self.i + 1) % len(self.tokens)
            self._save()

    def bad(self, token):
        with self._lock:
            self.bad_keys.add(self.key(token))
            if self.tokens and self.tokens[self.i % len(self.tokens)] == token:
                self.i = (self.i + 1) % len(self.tokens)
            self._save()

    def ok(self, token):
        with self._lock:
            if self.until.pop(self.key(token), None) is not None:
                self._save()

    def status(self):
        now = self._clock()
        out = []
        for n, t in enumerate(self.tokens):
            k = self.key(t)
            st = "invalid" if k in self.bad_keys else (f"used up ({(self.until[k] - now) / 60:.0f} min)" if self.until.get(k, 0) > now else "ready")
            out.append({"n": n + 1, "tail": "…" + t[-4:], "state": st, "current": n == self.i})
        return out
