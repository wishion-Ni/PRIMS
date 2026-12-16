"""Toolkit-neutral asynchronous workspace controller.

The GUI submits application operations by channel.  A channel refuses a second
in-flight submission unless explicitly superseded; superseded results are marked
stale and never overwrite the current application snapshot.  The controller has
no toolkit dependency and no direct store access.
"""

from __future__ import annotations

import copy
import threading
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable

from .errors import UserError
from .worker import ServiceWorker


@dataclass(frozen=True)
class ControllerResult:
    token: int
    channel: str | None
    label: str | None
    ok: bool
    value: Any = None
    error: UserError | None = None
    snapshot: dict | None = None
    stale: bool = False


def _new_operation_id(prefix: str) -> str:
    return f"{prefix}-{uuid.uuid4().hex}"


def _default_capture_time() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class WorkspaceController:
    """Coordination layer used by the Tk (or a later toolkit) interface."""

    def __init__(self, service_factory: Callable[[], Any], *,
                 capture_clock: Callable[[], str] | None = None,
                 worker_name: str = "prims-workspace-worker") -> None:
        self._worker = ServiceWorker(service_factory, name=worker_name)
        self._capture_clock = capture_clock or _default_capture_time
        self._lock = threading.RLock()
        self._next_token = 0
        self._active: dict[str, int] = {}
        self._latest: dict[str, int] = {}
        self._channels: dict[int, str] = {}
        self._labels: dict[int, str] = {}
        self._snapshot: dict | None = None
        self._pending_capture: dict | None = None
        self._closed = False
        self._submit_method_locked("init", "snapshot", label="Open workspace",
                                   supersede=False)

    # -- submission ----------------------------------------------------------
    def submit_callable(self, channel: str, fn: Callable[[Any], Any], *,
                        label: str | None = None, supersede: bool = False) -> int | None:
        with self._lock:
            if self._closed:
                return None
            if channel in self._active and not supersede:
                return None
            return self._enqueue_locked(channel, fn, label, supersede)

    def _submit_method_locked(self, channel: str, method: str, *args: Any,
                              label: str | None = None, supersede: bool = False,
                              **kwargs: Any) -> int | None:
        if self._closed:
            return None
        if channel in self._active and not supersede:
            return None
        copied_args, copied_kwargs = copy.deepcopy((args, kwargs))
        return self._enqueue_locked(
            channel, lambda service: getattr(service, method)(*copied_args, **copied_kwargs),
            label, supersede)

    def submit_method(self, channel: str, method: str, *args: Any,
                      label: str | None = None, supersede: bool = False,
                      **kwargs: Any) -> int | None:
        with self._lock:
            return self._submit_method_locked(channel, method, *args, label=label,
                                              supersede=supersede, **kwargs)

    def _enqueue_locked(self, channel: str, fn: Callable[[Any], Any],
                        label: str | None, supersede: bool) -> int:
        self._next_token += 1
        token = self._next_token
        self._active[channel] = token
        self._latest[channel] = token
        self._channels[token] = channel
        self._labels[token] = label or channel
        # Worker.submit can only fail if it is already shutting down; undo the
        # reservation if it does.
        try:
            self._worker.submit(fn, token=token)
        except BaseException:
            self._active.pop(channel, None)
            self._latest.pop(channel, None)
            self._channels.pop(token, None)
            self._labels.pop(token, None)
            raise
        return token

    # -- application actions -------------------------------------------------
    def save_note(self, text: str, *, language: str = "zh-Hans+en",
                  captured_at: str | None = None) -> int | None:
        with self._lock:
            if self._closed or "capture" in self._active:
                return None
            if self._pending_capture and self._pending_capture["text"] == text:
                operation_id = self._pending_capture["operation_id"]
                retry_existing = True
            else:
                operation_id = _new_operation_id("ui-cap")
                self._pending_capture = {"operation_id": operation_id, "text": text}
                retry_existing = False
            timestamp = captured_at or self._capture_clock()
            return self._enqueue_locked(
                "capture",
                lambda service: service.capture_note(
                    text, operation_id=operation_id, language=language,
                    captured_at=timestamp, retry_existing=retry_existing),
                "Save note", False)

    @property
    def pending_capture_operation_id(self) -> str | None:
        with self._lock:
            return self._pending_capture["operation_id"] if self._pending_capture else None

    def refresh_sources(self) -> int | None:
        return self.submit_method("sources", "refresh_sources", label="Refresh notes")

    def load_more_sources(self) -> int | None:
        return self.submit_method("sources", "load_more_sources", label="Load more notes")

    def search_sources(self, query: str) -> int | None:
        return self.submit_method("source-search", "search_sources", query,
                                  label="Search notes")

    def open_source(self, source_id: str, revision: int | None = None) -> int | None:
        return self.submit_method("source", "open_source", source_id, revision=revision,
                                  label="Open source")

    def refresh_workspace_sources(self) -> int | None:
        return self.submit_method("discovery", "refresh_workspace_sources",
                                  label="Refresh workspace discovery")

    def load_more_workspace_sources(self) -> int | None:
        return self.submit_method("discovery", "load_more_workspace_sources",
                                  label="Load more workspace notes")

    def open_workspace_source(self, source_id: str, revision: int | None = None) -> int | None:
        return self.submit_method("discovery-source", "open_workspace_source", source_id,
                                  revision=revision, label="Open workspace source")

    def load_more_workspace_source_requests(self) -> int | None:
        return self.submit_method("discovery-requests", "load_more_workspace_source_requests",
                                  label="Load more source requests")

    def request_fixture_proposal(self, scenario_id: str) -> int | None:
        return self.submit_method("fixture", "request_fixture_proposal", scenario_id,
                                  label="Request synthetic fixture proposal")

    def request_or_resume_synthetic_proposal(self, scenario_id: str,
                                             *, source_id: str | None = None,
                                             source_revision: int | None = None) -> int | None:
        return self.submit_method(
            "fixture", "request_or_resume_synthetic_proposal", scenario_id,
            source_id=source_id, source_revision=source_revision,
            label="Request or resume synthetic proposal")

    def open_review(self, request_id: str) -> int | None:
        return self.submit_method("review", "open_review", request_id, label="Open review")

    def refresh_review(self) -> int | None:
        return self.submit_method("review", "refresh_review", label="Refresh review")

    def approve_group(self, group_id: str, acknowledged: list) -> int | None:
        return self.submit_method(
            "review", "approve_group", group_id, acknowledged,
            operation_id=_new_operation_id("ui-appr"), label="Approve group")

    def defer_group(self, group_id: str, acknowledged: list | None = None) -> int | None:
        return self.submit_method(
            "review", "defer_group", group_id, acknowledged if acknowledged is not None else [],
            operation_id=_new_operation_id("ui-defer"), label="Defer group")

    def reject_group(self, group_id: str, reason: str) -> int | None:
        return self.submit_method(
            "review", "reject_group", group_id, reason,
            operation_id=_new_operation_id("ui-reject"), label="Reject group")

    def reopen_group(self, group_id: str, reason: str) -> int | None:
        return self.submit_method(
            "review", "reopen_group", group_id, reason,
            operation_id=_new_operation_id("ui-reopen"), label="Reopen group")

    def edit_group(self, group_id: str, new_group: dict) -> int | None:
        return self.submit_method(
            "review", "edit_group", group_id, new_group,
            operation_id=_new_operation_id("ui-edit"), label="Edit group")

    def admit_group(self, group_id: str) -> int | None:
        return self.submit_method(
            "review", "admit_group", group_id,
            operation_id=_new_operation_id("ui-admit"), label="Admit group")

    def recover_approval(self, group_id: str) -> int | None:
        return self.submit_method("review", "recover_approval", group_id,
                                  label="Recover approval")

    def find_candidates(self, mention: str, *, limit: int = 20,
                        type_keys: list | None = None) -> int | None:
        return self.submit_method("candidate-search", "find_candidates", mention,
                                  limit=limit, type_keys=type_keys,
                                  label="Search candidates")

    def open_record(self, record_id: str, revision: int | None = None) -> int | None:
        return self.submit_method("record", "open_record", record_id, revision=revision,
                                  label="Open record")

    def open_relation(self, relation_id: str, revision: int | None = None) -> int | None:
        return self.submit_method("relation", "open_relation", relation_id, revision=revision,
                                  label="Open relation")

    def add_feedback(self, target_kind: str, target_reference: str, text: str) -> int | None:
        return self.submit_method("feedback", "add_feedback_comment", target_kind,
                                  target_reference, text, label="Add feedback comment")

    def clear_feedback(self) -> int | None:
        return self.submit_method("feedback", "clear_feedback", label="Clear feedback")

    def simulate_feedback(self) -> int | None:
        return self.submit_method("feedback", "simulate_feedback", label="Simulate feedback")

    # -- result delivery -----------------------------------------------------
    def poll(self, max_results: int = 100) -> list[ControllerResult]:
        raw = self._worker.poll(max_results)
        results: list[ControllerResult] = []
        with self._lock:
            for item in raw:
                channel = self._channels.pop(item.token, None)
                label = self._labels.pop(item.token, None)
                latest = self._latest.get(channel) if channel is not None else None
                active = self._active.get(channel) if channel is not None else None
                stale = channel is not None and (latest != item.token or active != item.token)
                if channel is not None and active == item.token:
                    self._active.pop(channel, None)
                if not stale and item.snapshot is not None:
                    self._snapshot = item.snapshot
                if (not stale and item.ok and channel == "capture"
                        and self._pending_capture is not None):
                    last = (item.snapshot or {}).get("last_capture") or {}
                    receipt = last.get("receipt") if isinstance(last, dict) else None
                    if isinstance(receipt, dict) and receipt.get(
                            "capture_operation_id") == self._pending_capture["operation_id"]:
                        self._pending_capture = None
                results.append(ControllerResult(
                    token=item.token, channel=channel, label=label, ok=item.ok,
                    value=item.value, error=item.error,
                    snapshot=item.snapshot if not stale else None, stale=stale))
        return results

    def snapshot(self) -> dict | None:
        with self._lock:
            return copy.deepcopy(self._snapshot)

    def is_busy(self, channel: str | None = None) -> bool:
        with self._lock:
            if channel is None:
                return bool(self._active)
            return channel in self._active

    @property
    def busy_channels(self) -> tuple[str, ...]:
        with self._lock:
            return tuple(sorted(self._active))

    @property
    def worker_alive(self) -> bool:
        return self._worker.alive

    def close(self, timeout: float = 5.0) -> bool:
        with self._lock:
            if self._closed:
                return True
            self._closed = True
            self._pending_capture = None
        return self._worker.shutdown(timeout=timeout)

    def __enter__(self) -> "WorkspaceController":
        return self

    def __exit__(self, *exc: Any) -> None:
        self.close()
