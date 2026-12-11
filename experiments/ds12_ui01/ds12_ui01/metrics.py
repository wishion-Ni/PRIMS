"""Measurement helpers: UI-thread stall monitor, process memory/CPU (stdlib + ctypes only)."""

from __future__ import annotations

import ctypes
import statistics
import time
from ctypes import wintypes

from PySide6.QtCore import QObject, QTimer, Qt


def summarize(values: list[float]) -> dict:
    if not values:
        return {"n": 0}
    s = sorted(values)
    q = lambda p: s[min(len(s) - 1, int(round(p * (len(s) - 1))))]
    return {"n": len(s), "median": round(statistics.median(s), 3), "p95": round(q(0.95), 3),
            "p99": round(q(0.99), 3), "max": round(s[-1], 3), "min": round(s[0], 3)}


class StallMonitor(QObject):
    """Heartbeat on the UI thread. A tick later than ``interval_ms`` means the event loop was busy.

    ``stall`` = observed gap - nominal interval (ms). Timer resolution bounds the baseline: always
    compare against an idle baseline measured the same way.
    """

    def __init__(self, interval_ms: int = 5, parent=None) -> None:
        super().__init__(parent)
        self.interval_ms = interval_ms
        self._t = QTimer(self)
        self._t.setTimerType(Qt.PreciseTimer)
        self._t.setInterval(interval_ms)
        self._t.timeout.connect(self._tick)
        self._last = 0.0
        self.gaps: list[float] = []

    def start(self) -> None:
        self._last = time.perf_counter()
        self._t.start()

    def stop(self) -> None:
        self._t.stop()

    def reset(self) -> None:
        self.gaps = []
        self._last = time.perf_counter()

    def _tick(self) -> None:
        now = time.perf_counter()
        self.gaps.append(max(0.0, (now - self._last) * 1000.0 - self.interval_ms))
        self._last = now

    def stats(self) -> dict:
        return summarize(self.gaps)


class _PMC(ctypes.Structure):
    _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t), ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t), ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t), ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t), ("PeakPagefileUsage", ctypes.c_size_t)]


def process_memory_mb() -> dict:
    """Working set / peak working set / commit of this process in MiB (Windows psapi)."""
    k32 = ctypes.WinDLL("kernel32", use_last_error=True)
    psapi = ctypes.WinDLL("psapi", use_last_error=True)
    k32.GetCurrentProcess.restype = wintypes.HANDLE
    psapi.GetProcessMemoryInfo.argtypes = [wintypes.HANDLE, ctypes.POINTER(_PMC), wintypes.DWORD]
    pmc = _PMC()
    pmc.cb = ctypes.sizeof(pmc)
    if not psapi.GetProcessMemoryInfo(k32.GetCurrentProcess(), ctypes.byref(pmc), pmc.cb):
        return {}
    mb = 1 << 20
    return {"working_set": round(pmc.WorkingSetSize / mb, 1), "peak_working_set": round(pmc.PeakWorkingSetSize / mb, 1),
            "commit": round(pmc.PagefileUsage / mb, 1)}


def cpu_seconds() -> float:
    """User+kernel CPU seconds consumed by this process so far."""
    return time.process_time()
