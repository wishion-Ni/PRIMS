"""Operational diagnostics for the DS-12 prototype (exploration, not production logging).

Structured UTF-8 JSON Lines over the Python standard-library `logging` package.

What this is NOT: transaction authority. The SQLite `commit_log` rows and the
admission receipts are the authoritative record of what happened. A diagnostic
line never proves that a write happened, and a missing line never proves that it
did not. Reconcile uncertain outcomes against the store, not against these logs.

Safety model: events carry only allowlisted fields whose values must match a
strict type/shape (enumerations, code-like constants, opaque per-run
correlation IDs, numbers, booleans). Anything else is replaced by "<redacted>"
or dropped and counted. Callers never pass raw notes, query terms, prompts,
responses, scientific values, actor/domain/object identifiers, paths, SQL
bindings, exception messages or object dumps; the formatter would refuse them
anyway. Exceptions are recorded as class name plus package-relative frames.
"""

from __future__ import annotations

import contextvars
import functools
import json
import logging
import os
import re
import sys
import threading
import time
import traceback
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from logging.handlers import RotatingFileHandler
from pathlib import Path

EVENT_SCHEMA = "prims.ds12.diag/1"
LOGGER_NAME = "prims_ds12.diag"
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_BACKUPS = 3
LEVELS = {"INFO": logging.INFO, "DEBUG": logging.DEBUG}
APP_REVISION = "unknown"  # not derivable reliably at runtime without Git; never fabricated

COMPONENTS = frozenset({"cli", "ui", "service", "store", "native", "recovery", "diagnostics"})
OUTCOMES = frozenset({
    "started", "ok", "committed", "rolled_back", "replayed", "held", "rejected", "denied",
    "conflict", "unsupported", "unavailable", "locked", "unknown", "degraded",
})
TXN_STATES = frozenset({"none", "open", "committed", "rolled_back", "unknown"})
PRIMS_OUTCOME_LEVEL = {  # expected, typed outcomes are warnings, not errors
    "held": logging.WARNING, "rejected": logging.WARNING, "denied": logging.WARNING,
    "conflict": logging.WARNING, "unsupported": logging.WARNING, "unavailable": logging.WARNING,
    "locked": logging.WARNING,
}

_CODE = re.compile(r"^[a-z][a-z0-9_.:\-]{0,63}$")
_ID = re.compile(r"^(run|op)-[0-9a-f]{32}$")
_CLASS = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,63}$")
_FRAME = re.compile(r"^prims_ds12/[a-z0-9_]{1,40}\.py:[A-Za-z0-9_<>]{1,64}:[0-9]{1,6}$")

FIELDS = {  # allowlist: field -> kind
    "component": "component", "event": "code", "op": "code", "outcome": "outcome", "code": "code",
    "result": "code", "txn": "txn", "stage": "code", "command": "code", "role": "code",
    "availability": "code", "content": "code", "sink": "code", "level_config": "code",
    "app_revision": "code", "prototype": "code",
    "corr": "id", "parent": "id",
    "elapsed_ms": "number", "commit_seq": "int", "commits": "int", "exit_code": "int", "pid": "int",
    "count_items": "int", "count_groups": "int", "count_unresolved": "int", "count_rejected": "int",
    "count_held": "int", "count_created": "int", "count_relations": "int", "count_suspended": "int",
    "store_schema": "int", "max_bytes": "int", "backups": "int", "dropped_events": "int",
    "more": "bool", "persisted": "bool", "degraded": "bool", "semantic_match": "bool",
    "exc_class": "class", "frames": "frames", "redacted": "int", "dropped_fields": "int",
}
_PKG_DIR = Path(__file__).resolve().parent
REDACTED = "<redacted>"


def _valid(kind: str, value) -> bool:
    if kind == "component":  # type check first: a list/dict is unhashable for `in frozenset`
        return type(value) is str and value in COMPONENTS
    if kind == "outcome":
        return type(value) is str and value in OUTCOMES
    if kind == "txn":
        return type(value) is str and value in TXN_STATES
    if kind == "code":
        return type(value) is str and bool(_CODE.match(value))
    if kind == "id":
        return type(value) is str and bool(_ID.match(value))
    if kind == "class":
        return type(value) is str and bool(_CLASS.match(value))
    if kind == "int":
        return type(value) is int and -(2 ** 53) <= value <= 2 ** 53
    if kind == "number":
        return type(value) in (int, float) and value == value and abs(value) < 1e12
    if kind == "bool":
        return type(value) is bool
    if kind == "frames":
        return (type(value) is list and len(value) <= 12
                and all(type(f) is str and _FRAME.match(f) for f in value))
    return False


def sanitize(fields: dict) -> dict:
    """Keep only allowlisted fields with values of the declared shape."""
    out, redacted, dropped = {}, 0, 0
    for key, value in fields.items():
        if value is None:
            continue
        kind = FIELDS.get(key) if type(key) is str else None
        if kind is None:
            dropped += 1
        elif _valid(kind, value):
            out[key] = round(value, 3) if kind == "number" else value
        else:
            out[key] = REDACTED
            redacted += 1
    if redacted:
        out["redacted"] = redacted
    if dropped:
        out["dropped_fields"] = dropped
    return out


def exception_fields(exc: BaseException) -> dict:
    """Class name and package-relative frames only; never the message or locals."""
    frames = []
    for fr in traceback.extract_tb(exc.__traceback__):
        try:
            rel = Path(fr.filename).resolve().relative_to(_PKG_DIR)
        except (ValueError, OSError):
            continue
        frames.append(f"prims_ds12/{rel.as_posix()}:{fr.name}:{fr.lineno}")
    return {"exc_class": type(exc).__name__, "frames": frames[-8:]}


# ------------------------------------------------------------------ sink state
class _State:
    def __init__(self):
        self.lock = threading.RLock()
        self.run_id = f"run-{uuid.uuid4().hex}"
        self.handlers: list[logging.Handler] = []
        self.sink = "none"
        self.path: Path | None = None
        self.level = "INFO"
        self.degraded = False
        self.dropped = 0
        self.notified = False
        self.local = threading.local()


_state = _State()
_logger = logging.getLogger(LOGGER_NAME)
_logger.propagate = False  # never duplicated into an application's root handlers
_logger.addHandler(logging.NullHandler())  # unconfigured: silent, never logging.lastResort
_logger.setLevel(logging.INFO)


def _stderr_notice(text: str):
    """Direct sanitized notice; never through logging (no recursion)."""
    try:
        stream = sys.stderr
        if stream is not None:
            stream.write(f"prims_ds12 diagnostics: {text}\n")
            stream.flush()
    except Exception:  # noqa: BLE001 - last resort must not raise
        pass


def _sink_failed(exc: BaseException | None, phase: str):
    with _state.lock:
        _state.degraded = True
        _state.dropped += 1
        first = not _state.notified
        _state.notified = True
    if first:
        cls = type(exc).__name__ if exc is not None else "unknown"
        _stderr_notice(f"degraded ({phase}, {cls}); operations continue; authoritative history is "
                       "the store commit_log and receipts, not this log")


class _Formatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        body = sanitize(getattr(record, "diag", {}))
        body["schema"] = EVENT_SCHEMA
        body["ts"] = (datetime.fromtimestamp(record.created, timezone.utc)
                      .isoformat(timespec="milliseconds").replace("+00:00", "Z"))
        body["level"] = record.levelname
        body["run"] = _state.run_id
        return json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                          allow_nan=False)


class _SafeRotatingHandler(RotatingFileHandler):
    def handleError(self, record):  # noqa: N802 - logging API
        _sink_failed(sys.exc_info()[1], "sink_write_failed")


class _SafeStreamHandler(logging.StreamHandler):
    def handleError(self, record):  # noqa: N802 - logging API
        _sink_failed(sys.exc_info()[1], "stderr_write_failed")


class _SinkRefused(Exception):
    """Configured destination violates the log-placement policy."""


def _inside_git(path: Path) -> bool:
    from .store import inside_git_checkout
    return inside_git_checkout(path)


def configure(component: str, log_dir=None, level: str = "INFO", stderr: bool = False,
              max_bytes: int = DEFAULT_MAX_BYTES, backups: int = DEFAULT_BACKUPS) -> dict:
    """(Re)configure the process diagnostics. Idempotent: previous handlers are
    removed first, so repeated configuration never duplicates output."""
    if level not in LEVELS:
        raise ValueError("level must be INFO or DEBUG")
    shutdown(emit=False)
    with _state.lock:
        _state.run_id = f"run-{uuid.uuid4().hex}"
        _state.level, _state.degraded, _state.dropped, _state.notified = level, False, 0, False
        _state.sink, _state.path = "none", None
    _logger.setLevel(LEVELS[level])
    fmt = _Formatter()
    if log_dir is not None:
        try:
            d = Path(log_dir)
            if _inside_git(d if d.exists() else d.parent):
                raise _SinkRefused("inside_repository")
            d.mkdir(exist_ok=True)  # parent must already exist; never creates a tree
            stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
            path = d / f"ds12-{stamp}-{os.getpid()}-{_state.run_id[4:16]}.jsonl"
            with open(path, "x", encoding="utf-8"):
                pass  # fresh per-run file; never appends to another run's log
            handler = _SafeRotatingHandler(path, maxBytes=max_bytes, backupCount=backups,
                                           encoding="utf-8")
            handler.setFormatter(fmt)
            _logger.addHandler(handler)
            with _state.lock:
                _state.handlers.append(handler)
                _state.sink, _state.path = "file", path
        except (OSError, ValueError, _SinkRefused) as exc:
            with _state.lock:
                _state.sink = "refused" if isinstance(exc, _SinkRefused) else "unavailable"
            _sink_failed(exc, f"sink_{_state.sink}")
            with _state.lock:
                _state.dropped = 0  # nothing dropped yet; the sink is simply absent
    if stderr:
        sh = _SafeStreamHandler(sys.stderr)
        sh.setLevel(logging.WARNING)
        sh.setFormatter(fmt)
        _logger.addHandler(sh)
        with _state.lock:
            _state.handlers.append(sh)
    event(logging.INFO, component, "diagnostics.configured", sink=_state.sink,
          level_config=level.lower(), max_bytes=max_bytes, backups=backups, pid=os.getpid(),
          app_revision=APP_REVISION, prototype="ds-12-a01", degraded=_state.degraded)
    return status()


def shutdown(emit: bool = True):
    with _state.lock:
        handlers, _state.handlers = _state.handlers, []
        dropped = _state.dropped
    if emit and handlers:
        event(logging.INFO, "diagnostics", "diagnostics.closed", dropped_events=dropped)
    for h in handlers:
        _logger.removeHandler(h)
        try:
            h.close()
        except Exception:  # noqa: BLE001
            pass
    if emit and dropped:
        _stderr_notice(f"{dropped} diagnostic event(s) were not written")


def status() -> dict:
    """Local status (includes the local path; never written into events)."""
    with _state.lock:
        return {"run": _state.run_id, "sink": _state.sink, "level": _state.level,
                "degraded": _state.degraded, "dropped_events": _state.dropped,
                "path": str(_state.path) if _state.path else None,
                "handlers": len(_state.handlers)}


# ------------------------------------------------------------------ events
def event(level: int, component: str, name: str, **fields):
    if not _logger.isEnabledFor(level):
        return
    if getattr(_state.local, "emitting", False):
        return  # never recursive
    op = _current.get()
    fields.setdefault("corr", op.corr if op else None)
    _state.local.emitting = True
    try:
        _logger.log(level, name, extra={"diag": {"component": component, "event": name, **fields}})
    except Exception as exc:  # noqa: BLE001 - diagnostics must never break an operation
        _sink_failed(exc, "emit_failed")
    finally:
        _state.local.emitting = False


class _Op:
    __slots__ = ("component", "name", "corr", "parent", "t0", "txn", "commits", "commit_seq",
                 "outcome", "fields", "child_outcomes")

    def __init__(self, component, name, parent):
        self.component, self.name = component, name
        self.corr = f"op-{uuid.uuid4().hex}"
        self.parent = parent
        self.t0 = time.perf_counter()  # monotonic, high resolution
        self.txn, self.commits, self.commit_seq = "none", 0, None
        self.outcome = None
        self.fields = {}
        self.child_outcomes = []

    def elapsed_ms(self):
        return (time.perf_counter() - self.t0) * 1000.0


_current: contextvars.ContextVar[_Op | None] = contextvars.ContextVar("prims_ds12_diag_op", default=None)


def note(**fields):
    """Attach safe fields (counts, codes) to the current operation's finish event."""
    op = _current.get()
    if op is not None:
        outcome = fields.pop("outcome", None)
        if outcome is not None:
            op.outcome = outcome
        op.fields.update(fields)


def txn(state: str, commit_seq: int | None = None):
    """Store transaction boundary. 'committed' is reported only after COMMIT returned."""
    op = _current.get()
    if op is not None:
        op.txn = {"begin": "open", "committed": "committed", "rolled_back": "rolled_back",
                  "commit_failed": "unknown"}.get(state, "unknown")
        if state == "committed":
            op.commits += 1
            if commit_seq is not None:
                op.commit_seq = commit_seq
    if state == "commit_failed":
        event(logging.ERROR, "store", "store.txn.commit_failed", outcome="unknown", txn="unknown")
    elif state == "rolled_back":
        event(logging.INFO, "store", "store.txn.rolled_back", outcome="rolled_back", txn="rolled_back")
    else:
        event(logging.DEBUG, "store", f"store.txn.{state}", txn=op.txn if op else None,
              commit_seq=commit_seq if state == "committed" else None)


def stage(name: str):
    event(logging.DEBUG, _current.get().component if _current.get() else "store", "stage", stage=name)


def _finish(op: _Op, level: int, outcome: str, **fields):
    event(level, op.component, f"{op.name}.finish", op=op.name, outcome=outcome, txn=op.txn,
          commits=op.commits or None, commit_seq=op.commit_seq,
          parent=op.parent.corr if op.parent else None, elapsed_ms=op.elapsed_ms(),
          **{**op.fields, **fields})
    if op.parent is not None:
        op.parent.child_outcomes.append(outcome)
        if op.commits:
            op.parent.commits += op.commits
            op.parent.commit_seq = op.commit_seq
            op.parent.txn = op.txn


def _success_outcome(op: _Op) -> str:
    if op.outcome:
        return op.outcome
    for preferred in ("replayed", "held"):
        if preferred in op.child_outcomes:
            return preferred
    return "committed" if op.commits else "ok"


@contextmanager
def operation(component: str, name: str, **fields):
    parent = _current.get()
    op = _Op(component, name, parent)
    op.fields.update(fields)
    token = _current.set(op)
    event(logging.DEBUG, component, f"{name}.start", op=name, outcome="started",
          parent=parent.corr if parent else None)
    try:
        yield op
    except Exception as exc:
        from .store import PrimsError
        if isinstance(exc, PrimsError):
            extra = {}
            report = exc.detail.get("report") if isinstance(exc.detail, dict) else None
            if isinstance(report, dict):
                extra = {"count_rejected": len(report.get("rejected") or []),
                         "count_held": len(report.get("held") or [])}
            outcome = exc.outcome if exc.outcome in OUTCOMES else "unknown"
            _finish(op, PRIMS_OUTCOME_LEVEL.get(exc.outcome, logging.ERROR), outcome, code=exc.code,
                    **extra)
        else:
            first = getattr(exc, "_prims_diag_corr", None) is None
            if first:
                try:
                    exc._prims_diag_corr = op.corr
                except Exception:  # noqa: BLE001
                    pass
            info = exception_fields(exc) if first else {"exc_class": type(exc).__name__}
            # Known rollback is reported as such; anything else is unknown, never "committed".
            outcome = "rolled_back" if op.txn == "rolled_back" else "unknown"
            _finish(op, logging.ERROR, outcome, code="unexpected_exception" if first else "propagated",
                    **info)
        raise
    except BaseException as exc:  # KeyboardInterrupt / SystemExit
        _finish(op, logging.ERROR, "unknown", code="interrupted", exc_class=type(exc).__name__)
        raise
    else:
        outcome = _success_outcome(op)
        level = logging.WARNING if outcome in ("held", "degraded") else logging.INFO
        _finish(op, level, outcome)
    finally:
        _current.reset(token)


def current_corr() -> str | None:
    op = _current.get()
    return op.corr if op else None


def _from_result(res):
    """Derive safe counts/codes from a service result dict (never values or IDs)."""
    if not isinstance(res, dict):
        return
    fields = {}
    out = res.get("outcome")
    if isinstance(out, str):
        fields["result"] = out
    if res.get("replayed_lookup") is True:
        fields["outcome"] = "replayed"
    elif out == "held":
        fields["outcome"] = "held"
        fields["code"] = res.get("code")
        fields["persisted"] = res.get("persisted")
    if isinstance(res.get("items"), list):
        fields["count_items"] = len(res["items"])
    cov = res.get("coverage")
    if isinstance(cov, dict) and type(cov.get("more")) is bool:
        fields["more"] = cov["more"]
    if isinstance(res.get("groups"), list):
        fields["count_groups"] = len(res["groups"])
    if isinstance(res.get("unresolved"), list):
        fields["count_unresolved"] = len(res["unresolved"])
    if isinstance(res.get("created"), list):
        fields["count_created"] = len(res["created"])
    if isinstance(res.get("relations"), list):
        fields["count_relations"] = len(res["relations"])
    for key in ("availability", "content"):
        if isinstance(res.get(key), str):
            fields[key] = res[key]
    if res.get("content") == "mismatch" or res.get("availability") not in (None, "present"):
        fields["outcome"] = "held"
    if type(res.get("semantic_match")) is bool:
        fields["semantic_match"] = res["semantic_match"]
    note(**fields)


def instrumented(component: str, name: str):
    """Wrap a function in a correlated operation; arguments are never recorded."""
    def deco(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            with operation(component, name):
                res = fn(*args, **kwargs)
                _from_result(res)
                return res
        return wrapper
    return deco
