"""Qt bridge over the toolkit-neutral WorkspaceController.

The controller's single service worker thread runs every service call. This
bridge polls finished results on the GUI thread with a QTimer and re-emits
them as Qt signals, so widgets are only touched on the GUI thread. A
submission refused because its channel is busy returns ``None`` (duplicate
submission protection) and is reported, never queued twice.
"""

from __future__ import annotations

import threading
from typing import Any, Callable

from PySide6.QtCore import QObject, QTimer, Signal


class WorkspaceBridge(QObject):
    resultReady = Signal(object)        # prims.ui.common.controller.ControllerResult
    snapshotChanged = Signal(object)    # latest non-stale snapshot dict
    busyChanged = Signal(bool)
    refused = Signal(str)               # channel refused because it is busy

    def __init__(self, controller: Any, *, poll_ms: int = 20, parent: QObject | None = None) -> None:
        super().__init__(parent)
        self._controller = controller
        self._gui_ident = threading.get_ident()
        self.off_thread_deliveries = 0
        self._busy = False
        self._closed = False
        self._snapshot: dict | None = None
        self._timer = QTimer(self)
        self._timer.setInterval(poll_ms)
        self._timer.timeout.connect(self._poll)
        self._timer.start()

    @property
    def controller(self) -> Any:
        return self._controller

    @property
    def snapshot(self) -> dict | None:
        return self._snapshot

    @property
    def gui_thread_ident(self) -> int:
        return self._gui_ident

    def busy(self, channel: str | None = None) -> bool:
        return bool(self._controller.is_busy(channel))

    # -- submission (GUI thread) ------------------------------------------------
    def call(self, method: str, *args: Any, **kwargs: Any) -> int | None:
        """Invoke a WorkspaceController action; returns its token or None if refused."""
        if self._closed:
            return None
        token = getattr(self._controller, method)(*args, **kwargs)
        if token is None:
            self.refused.emit(method)
        self._update_busy()
        return token

    def submit(self, channel: str, fn: Callable[[Any], Any], *, label: str | None = None,
               supersede: bool = False) -> int | None:
        """Run ``fn(service)`` on the service worker; returns its token or None if refused."""
        if self._closed:
            return None
        token = self._controller.submit_callable(channel, fn, label=label, supersede=supersede)
        if token is None:
            self.refused.emit(channel)
        self._update_busy()
        return token

    # -- delivery (GUI thread) --------------------------------------------------
    def poll_now(self) -> int:
        return self._poll()

    def _poll(self) -> int:
        if threading.get_ident() != self._gui_ident:
            self.off_thread_deliveries += 1
            return 0
        results = self._controller.poll()
        for result in results:
            if result.snapshot is not None and not result.stale:
                self._snapshot = result.snapshot
                self.snapshotChanged.emit(result.snapshot)
            self.resultReady.emit(result)
        self._update_busy()
        return len(results)

    def _update_busy(self) -> None:
        busy = bool(self._controller.is_busy())
        if busy != self._busy:
            self._busy = busy
            self.busyChanged.emit(busy)

    # -- shutdown ---------------------------------------------------------------
    def close(self, timeout: float = 5.0) -> bool:
        if self._closed:
            return True
        self._closed = True
        self._timer.stop()
        return bool(self._controller.close(timeout))
