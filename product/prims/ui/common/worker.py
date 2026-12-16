"""Single background service worker with queued, main-thread-delivered results."""

from __future__ import annotations

import queue
import threading
from dataclasses import dataclass
from typing import Any, Callable

from .errors import UserError, WorkspaceError, sanitize_error


@dataclass(frozen=True)
class WorkerResult:
    token: int
    ok: bool
    value: Any = None
    error: UserError | None = None
    snapshot: dict | None = None


class ServiceWorker:
    """One worker thread owning the synchronous service object.

    Tasks are serialized.  The worker only puts results onto a queue; all GUI
    callbacks and state application must happen on the GUI thread after poll().
    Shutdown is explicit and closes the service on the worker thread.
    """

    def __init__(self, service_factory: Callable[[], Any], *, name: str = "prims-workspace-worker"):
        self._factory = service_factory
        self._tasks: "queue.Queue[tuple | None]" = queue.Queue()
        self._results: "queue.Queue[WorkerResult]" = queue.Queue()
        self._closed = threading.Event()
        self._name = name
        self._thread = threading.Thread(target=self._run, name=name, daemon=True)
        self._thread.start()

    def submit(self, fn: Callable[[Any], Any], *, token: int) -> None:
        if self._closed.is_set():
            raise WorkspaceError("The workspace service is stopping.", code="UI_CLOSED",
                                 user_action="none")
        self._tasks.put((token, fn))

    def poll(self, max_results: int = 100) -> list[WorkerResult]:
        out: list[WorkerResult] = []
        while len(out) < max_results:
            try:
                out.append(self._results.get_nowait())
            except queue.Empty:
                break
        return out

    def shutdown(self, timeout: float = 5.0) -> bool:
        self._closed.set()
        self._tasks.put(None)
        if self._thread.is_alive():
            self._thread.join(timeout)
        return not self._thread.is_alive()

    @property
    def alive(self) -> bool:
        return self._thread.is_alive()

    @property
    def thread_name(self) -> str:
        return self._thread.name

    def _run(self) -> None:
        service = None
        startup_error: UserError | None = None
        try:
            try:
                service = self._factory()
            except BaseException as exc:  # the worker must still report failures safely
                startup_error = sanitize_error(exc)
            while True:
                item = self._tasks.get()
                if item is None:
                    break
                token, fn = item
                if service is None:
                    self._results.put(WorkerResult(
                        token, False, error=startup_error or UserError(
                            code="UI_UNAVAILABLE",
                            message="The workspace service could not be opened.")))
                    continue
                try:
                    value = fn(service)
                    snapshot = self._snapshot(service)
                    self._results.put(WorkerResult(token, True, value=value, snapshot=snapshot))
                except BaseException as exc:
                    error = sanitize_error(exc)
                    snapshot = self._snapshot(service)
                    self._results.put(WorkerResult(token, False, error=error, snapshot=snapshot))
        finally:
            if service is not None:
                try:
                    close = getattr(service, "close", None)
                    if callable(close):
                        close()
                except Exception:
                    pass

    @staticmethod
    def _snapshot(service: Any) -> dict | None:
        snapshot = getattr(service, "snapshot", None)
        if not callable(snapshot):
            return None
        try:
            value = snapshot()
        except Exception:
            return None
        return value if isinstance(value, dict) else None
