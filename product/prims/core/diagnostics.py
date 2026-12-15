"""Bounded, privacy-safe operational diagnostics (JSON Lines).

Diagnostics are *not* transaction authority: ``commit_log`` rows and receipts
are the authoritative record. A diagnostic line never proves a write happened
and a missing line never proves it did not.

Safety model (ported and narrowed from the exploration evidence):
- events carry only allowlisted fields whose values match a strict shape
  (enumerations, code-like constants, bounded integers/booleans);
- callers never pass source text, query terms, scientific values, identifiers,
  host paths, SQL bindings or exception messages; the sanitizer would redact
  them anyway (value replaced by ``"<redacted>"``, unknown fields dropped);
- a failing sink never affects the operation being logged.

The default sink is disabled. A sink is configured explicitly (developer CLI
``--diag-file``) and must live outside the Git checkout; the caller is
responsible for the location.
"""

from __future__ import annotations

import json
import re
import threading
import time
from typing import Any, Callable, Optional

EVENT_SCHEMA = "prims.diag/1"
REDACTED = "<redacted>"

#: Stable error/outcome codes: upper-case constants only (INT-07).
_CODE = re.compile(r"[A-Z][A-Z0-9_]{0,63}", re.ASCII)
#: Event, command, stage and kind names: short lower-case tokens; never an identifier or path.
_NAME = re.compile(r"[a-z][a-z0-9_-]{0,47}", re.ASCII)
_ID_LIKE = re.compile(r"[a-z]{2,8}_[0-9a-z]{12,}", re.ASCII)

_ENUMS = {
    "component": frozenset({"cli", "facade", "capture", "records", "candidates", "query", "store",
                            "catalog", "authority", "projection", "journal", "diagnostics"}),
    "outcome": frozenset({"ok", "committed", "replayed", "rolled_back", "denied", "rejected", "conflict",
                          "held", "unknown", "in_progress", "failed", "unavailable", "locked",
                          "unsupported", "not_implemented", "started"}),
    "txn": frozenset({"none", "open", "committed", "rolled_back", "commit_uncertain"}),
}

FIELDS = {
    "component": "component", "event": "name", "outcome": "outcome", "code": "code", "txn": "txn",
    "stage": "name", "operation_kind": "name", "command": "name",
    "elapsed_us": "int", "commit_seq": "int", "count": "int", "exit_code": "int", "exit": "int",
    "schema_version": "int", "dropped_fields": "int", "redacted": "int", "replay": "bool",
    "dev_profile": "bool",
}


def _valid(kind: str, value: Any) -> bool:
    if kind in _ENUMS:
        return type(value) is str and value in _ENUMS[kind]
    if kind == "code":
        return type(value) is str and _CODE.fullmatch(value) is not None
    if kind == "name":
        return type(value) is str and _NAME.fullmatch(value) is not None and _ID_LIKE.fullmatch(value) is None
    if kind == "int":
        return type(value) is int and -(2 ** 53) <= value <= 2 ** 53
    if kind == "bool":
        return type(value) is bool
    return False


def sanitize(fields: dict) -> dict:
    out: dict = {}
    redacted = dropped = 0
    for key, value in fields.items():
        if value is None:
            continue
        kind = FIELDS.get(key) if type(key) is str else None
        if kind is None:
            dropped += 1
        elif _valid(kind, value):
            out[key] = value
        else:
            out[key] = REDACTED
            redacted += 1
    if redacted:
        out["redacted"] = redacted
    if dropped:
        out["dropped_fields"] = dropped
    return out


class Diagnostics:
    """Thread-safe JSONL emitter with an optional sink callable."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._sink: Optional[Callable[[str], None]] = None
        self.sink_failures = 0

    def configure(self, sink: Optional[Callable[[str], None]]) -> None:
        with self._lock:
            self._sink = sink

    def configure_file(self, path: str) -> None:
        def _write(line: str) -> None:  # open-append-close per line: no handle outlives the event
            with open(path, "a", encoding="utf-8", newline="\n") as handle:
                handle.write(line + "\n")

        self.configure(_write)

    def event(self, component: str, event: str, **fields: Any) -> None:
        sink = self._sink
        if sink is None:
            return
        record = {"schema": EVENT_SCHEMA, "ts_us": time.time_ns() // 1000}
        record.update(sanitize({"component": component, "event": event, **fields}))
        line = json.dumps(record, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
        try:
            with self._lock:
                sink(line)
        except Exception:  # a failing sink never affects the logged operation
            self.sink_failures += 1


DIAG = Diagnostics()
