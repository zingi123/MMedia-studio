from PySide6.QtCore import QThread, Signal


class BatchWorker(QThread):
    line = Signal(str)
    progress = Signal(int, int, str)
    finished_ok = Signal(object)
    failed = Signal(str)

    def __init__(self, videos, opts, root, drive=None, extra=None, parent=None):
        super().__init__(parent)
        self.videos, self.opts, self.root, self.drive, self.extra = videos, opts, root, drive, extra or {}
        self._stop = False

    def stop(self):
        self._stop = True

    def run(self):
        try:
            from normal.batch import run_batch
            from app.shared import power
            power.keep_awake(True)
            try:
                st = run_batch(self.videos, self.opts, root=self.root, log=self.line.emit, cancel=lambda: self._stop, drive=self.drive,
                               on_video=lambda n, t, v: self.progress.emit(n, t, v), **self.extra)
            finally:
                power.keep_awake(False)
            self.finished_ok.emit(st)
        except Exception as e:  # noqa
            self.failed.emit(str(e))


class FuncWorker(QThread):
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn())
        except Exception as e:  # noqa
            self.failed.emit(str(e))


class LogWorker(QThread):
    """Runs fn(log) in a thread; log lines arrive in the window."""
    line = Signal(str)
    done = Signal(object)
    failed = Signal(str)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self.fn = fn

    def run(self):
        try:
            self.done.emit(self.fn(self.line.emit))
        except Exception as e:  # noqa
            self.failed.emit(str(e))
