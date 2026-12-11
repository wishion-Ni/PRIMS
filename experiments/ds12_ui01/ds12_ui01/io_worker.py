"""Simulated background file/IO job: synthetic bytes -> temp file -> hash -> read back -> verify.

Runs on a bounded pool, never touches Qt objects directly (signals only), cooperative cancel.
"""

from __future__ import annotations

import hashlib
import os
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from PySide6.QtCore import QObject, Signal

CHUNK = 1 << 20


@dataclass(frozen=True)
class IoResult:
    ok: bool
    cancelled: bool
    bytes_done: int
    sha256: str
    verified: bool
    seconds: float


def run_io_job(total_mb: int, tmp_dir: str, cancel: threading.Event, progress=lambda done, total: None,
               pause_s: float = 0.002) -> IoResult:
    t0 = time.perf_counter()
    total = total_mb * CHUNK
    fd, path = tempfile.mkstemp(prefix="ds12ui01-", suffix=".bin", dir=tmp_dir)
    h = hashlib.sha256()
    done = 0
    try:
        with os.fdopen(fd, "wb") as f:
            n = 0
            while done < total:
                if cancel.is_set():
                    return IoResult(False, True, done, "", False, time.perf_counter() - t0)
                chunk = hashlib.shake_128(b"ds12-ui01-synthetic" + n.to_bytes(8, "big")).digest(CHUNK)
                f.write(chunk)
                h.update(chunk)
                done += len(chunk)
                n += 1
                if n % 8 == 0:
                    f.flush()
                    os.fsync(f.fileno())
                progress(done, total * 2)
                time.sleep(pause_s)
        digest = h.hexdigest()
        h2 = hashlib.sha256()
        back = 0
        with open(path, "rb") as f:
            while True:
                if cancel.is_set():
                    return IoResult(False, True, done, digest, False, time.perf_counter() - t0)
                b = f.read(CHUNK)
                if not b:
                    break
                h2.update(b)
                back += len(b)
                progress(total + back, total * 2)
                time.sleep(pause_s)
        return IoResult(True, False, done, digest, h2.hexdigest() == digest, time.perf_counter() - t0)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


class IoPool(QObject):
    """Bounded IO pool (default 2 workers) delivering results to the UI thread by queued signals."""

    progress = Signal(int, int)
    finished = Signal(object)
    failed = Signal(str)

    def __init__(self, parent=None, workers: int = 2, tmp_dir: str | None = None) -> None:
        super().__init__(parent)
        self._ex = ThreadPoolExecutor(max_workers=workers, thread_name_prefix="io")
        self._cancel = threading.Event()
        self._tmp = tmp_dir or tempfile.gettempdir()
        self.running = False

    def start(self, total_mb: int = 64) -> None:
        if self.running:
            return
        self.running = True
        self._cancel = threading.Event()
        cancel = self._cancel

        def job():
            try:
                res = run_io_job(total_mb, self._tmp, cancel, lambda d, t: self.progress.emit(d, t))
                self.finished.emit(res)
            except Exception as exc:  # sanitized: type only
                self.failed.emit(type(exc).__name__)

        self._ex.submit(job)

    def mark_idle(self) -> None:
        self.running = False

    def cancel(self) -> None:
        self._cancel.set()

    def close(self) -> None:
        self._cancel.set()
        self._ex.shutdown(wait=True, cancel_futures=True)
