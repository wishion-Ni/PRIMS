"""Durable capture, corrections and the client draft journal (DS-09 §3; SC T-CAP; DC-01; CO-1; UI-CAP-01).

Exact text (UI-CAP-01): the submitted text is authoritative. Nothing is
normalized — line endings (CR, CRLF, U+2028/U+2029), NBSP, combining
sequences and scientific symbols (µ vs μ, superscripts, mathematical
alphanumerics) are stored exactly as submitted; ``text_sha256`` and anchors
refer to the committed representation. Interactive input (already decoded
text) and byte-preserving import (strict UTF-8 bytes, ``CAP_UNSUPPORTED_ENCODING``
otherwise, a leading U+FEFF kept as text) are distinguished by
``submission_mode``. NUL cannot be stored and is rejected, never stripped.

Capture clocks (SC T-CAP, CK-1, DC-01): ``captured_at`` is stored as
asserted; ``recorded_seq`` orders captures. A device-clock capture earlier
than an earlier device-clock capture of the domain is stored as
``suspect`` (never rejected or reordered); a capture time later than the
store's recording time is ``suspect``; ``user_stated`` and ``unknown_offset``
are explicit (WP01 interim request field ``captured_at_status``; no offset
is ever invented). Only ``device_clock`` captures yield a trusted capture
time (:func:`trusted_capture_time`).

Attachments are not stored at I-1 (``WP_NOT_IMPLEMENTED``, owner WP01, I-2):
a request with attachments is refused whole rather than silently dropping
them; the client keeps the draft.
"""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Mapping

from prims.core import canonical, values
from prims.core.errors import NotImplementedYet, PrimsError
from prims.core.ids import is_id, is_operation_id, new_id
from prims.core.text import CAPTURE_TEXT_LIMIT, decode_utf8_exact, require_text
from prims.core.timeutil import parse_rfc3339, to_utc_micros
from prims.store import authority as auth
from prims.store.lifecycle import Store, fmt_utc
from prims.store.operations import OperationResult, OperationSpec, TxnContext, run_operation

CAPTURE_DOMAIN = "prims.capture.request/1"
REQUIRED = ("capture_operation_id", "actor", "domain_id", "channel", "captured_at", "original")
OPTIONAL = ("event_time_expression", "declared_context", "attachments", "captured_at_status")
ORIGINAL_KEYS = ("encoding", "language", "normalization", "text")
CHANNEL_MODE = {"quick_note": "interactive", "manual_entry": "manual_structured", "import": "byte_import"}
CLIENT_CLOCK_STATUSES = ("user_stated", "unknown_offset")
#: Strict-parse bounds for capture request bytes (text may hold 20000 scalars).
CAPTURE_LIMITS = canonical.Limits(max_bytes=20000 * 4 + 65536, max_depth=12, max_object_keys=64,
                                  max_list_items=200, max_string=CAPTURE_TEXT_LIMIT)


def _reject(field: str, message: str, code: str = "VAL_INVALID") -> PrimsError:
    return PrimsError(code, message, field=field)


def _exact_text(value: Any, field: str) -> str:
    if not isinstance(value, str):
        raise _reject(field, "text required")
    if len(value) > CAPTURE_TEXT_LIMIT:
        raise PrimsError("CAP_PAYLOAD_TOO_LARGE", "capture text exceeds the limit", limit=CAPTURE_TEXT_LIMIT)
    text = require_text(value, field, max_len=CAPTURE_TEXT_LIMIT)
    if "\x00" in text:
        raise _reject(field, "NUL cannot be stored")
    return text


@dataclass(frozen=True)
class CaptureFields:
    request: dict
    text: str
    channel: str
    mode: str
    language: str
    captured_at: str | None
    captured_at_us: int | None
    captured_literal: str | None
    asserted_status: str | None
    event_time: dict | None
    declared_context: dict | None


def parse_capture_request(request: Any, *, submission_mode: str | None = None) -> CaptureFields:
    """Validate a DS-09 capture request object (never repairs)."""
    if not isinstance(request, dict):
        raise _reject("$", "capture request must be an object")
    missing = [k for k in REQUIRED if k not in request]
    extra = [k for k in request if k not in REQUIRED and k not in OPTIONAL]
    if missing or extra:
        raise _reject((missing or extra)[0], "unexpected or missing capture field")
    try:
        canonical.canonical_bytes(request, CAPTURE_LIMITS)
    except PrimsError as exc:
        raise PrimsError("CAP_PAYLOAD_TOO_LARGE" if exc.code == "CANON_SIZE" else exc.code,
                         "capture request is not canonical-serializable") from None
    if not is_operation_id(request["capture_operation_id"]):
        raise _reject("capture_operation_id", "invalid capture operation id")
    if not is_id(request["actor"]):
        raise _reject("actor", "invalid actor id")
    if not is_id(request["domain_id"]):
        raise _reject("domain_id", "invalid domain id")
    channel = request["channel"]
    if channel == "conversation_source":
        raise PrimsError("CAP_SCOPE_DENIED", "not authorized")
    if channel not in CHANNEL_MODE:
        raise _reject("channel", "unknown capture channel")
    mode = CHANNEL_MODE[channel]
    if submission_mode is not None and submission_mode != mode:
        raise _reject("channel", "channel does not match the submission path")
    original = request["original"]
    if not isinstance(original, dict) or set(original) != set(ORIGINAL_KEYS):
        raise _reject("original", "original must hold exactly encoding, language, normalization, text")
    if original["encoding"] != "UTF-8":
        raise PrimsError("CAP_UNSUPPORTED_ENCODING", "only UTF-8 is supported")
    if original["normalization"] != "none":
        raise _reject("original.normalization", "normalization must be none")
    language = require_text(original["language"], "original.language", max_len=64)
    text = _exact_text(original["text"], "original.text")
    status = request.get("captured_at_status")
    if status is not None and status not in CLIENT_CLOCK_STATUSES:
        raise _reject("captured_at_status", "unknown capture clock status")
    if status == "unknown_offset":
        literal = require_text(request["captured_at"], "captured_at", max_len=200)
        if "\x00" in literal:
            raise _reject("captured_at", "NUL cannot be stored")
        captured_at, captured_us = None, None
    else:
        captured_at = request["captured_at"]
        captured_us = to_utc_micros(parse_rfc3339(captured_at, "captured_at"))
        literal = None
    event_time = request.get("event_time_expression")
    if event_time is not None:
        values.validate_time_expr(event_time, "event_time_expression")
    declared = request.get("declared_context")
    if declared is not None and not isinstance(declared, dict):
        raise _reject("declared_context", "declared context must be an object or null")
    if "attachments" in request:
        if not isinstance(request["attachments"], list):
            raise _reject("attachments", "attachments must be a list")
        if request["attachments"]:
            raise NotImplementedYet("capture attachments", "WP01", "I-2")
    return CaptureFields(request, text, channel, mode, language, captured_at, captured_us, literal, status,
                         event_time, declared)


def _clock_status(ctx: TxnContext, f: CaptureFields) -> str:
    if f.asserted_status is not None:
        return f.asserted_status
    if f.captured_at_us > to_utc_micros(ctx.now):
        return "suspect"
    newest = ctx.x("SELECT max(captured_at_us) FROM source_capture WHERE domain_id = ? AND clock_status = "
                   "'device_clock'", f.request["domain_id"]).fetchone()[0]
    if newest is not None and f.captured_at_us < newest:
        return "suspect"
    return "device_clock"


def _insert_source(ctx: TxnContext, source_id: str, revision: int, f: CaptureFields, *, clock_status: str,
                   base: int | None = None, reason: str | None = None, captured=None) -> None:
    captured_at, captured_us, literal = captured or (f.captured_at, f.captured_at_us, f.captured_literal)
    ctx.x("INSERT INTO source_capture VALUES (?,?,?,?,?,?,?,?,'UTF-8','none',?,?,?,?,?,?,?,?,?,NULL,?,?,?,?)",
          source_id, revision, f.request["domain_id"], f.channel, f.mode, f.text, canonical.text_sha256(f.text),
          f.language, captured_at, captured_us, literal, clock_status, ctx.now_s, ctx.seq,
          None if f.event_time is None else canonical.canonical_text(f.event_time),
          None if f.declared_context is None else canonical.canonical_text(f.declared_context),
          f.request["actor"], base, reason, ctx.operation_pk, ctx.seq)
    ctx.marker(f.request["domain_id"], "source", source_id, revision)


def capture_source(store: Store, request: Any, *, submission_mode: str | None = None) -> OperationResult:
    """DS-09 ``capture_source``: one transaction (operation, source, receipt); idempotent by operation id."""
    f = parse_capture_request(request, submission_mode=submission_mode)
    spec = OperationSpec("capture", f.request["capture_operation_id"], f.request["domain_id"], f.request["actor"],
                         f.request, payload_domain=CAPTURE_DOMAIN, issuer=None, receipt_kind="capture",
                         deny_code="CAP_SCOPE_DENIED")

    def body(ctx: TxnContext) -> dict:
        source_id = new_id("src")
        _insert_source(ctx, source_id, 1, f, clock_status=_clock_status(ctx, f))
        return {"outcome": "committed", "capture_operation_id": f.request["capture_operation_id"],
                "source_id": source_id, "revision": 1, "durability": "committed",
                "payload_digest": spec.payload_digest, "committed_at": fmt_utc(ctx.now, "milliseconds")}

    return run_operation(store, spec, body)


def import_source(store: Store, data: bytes, *, operation_id: str, actor: str, domain_id: str, captured_at: str,
                  language: str, declared_context: dict | None = None) -> OperationResult:
    """Byte-preserving import: strict UTF-8 decode, exact text, channel ``import``."""
    text = decode_utf8_exact(data)
    request = {"capture_operation_id": operation_id, "actor": actor, "domain_id": domain_id, "channel": "import",
               "captured_at": captured_at,
               "original": {"encoding": "UTF-8", "language": language, "normalization": "none", "text": text}}
    if declared_context is not None:
        request["declared_context"] = declared_context
    return capture_source(store, request, submission_mode="byte_import")


def capture_request_from_bytes(raw: bytes) -> dict:
    """Strictly parse capture-request JSON bytes (transport path)."""
    value = canonical.strict_loads(raw, CAPTURE_LIMITS)
    if not isinstance(value, dict):
        raise _reject("$", "capture request must be an object")
    return value


CORRECTION_KEYS = ("operation_id", "actor", "domain_id", "source_id", "base_revision", "reason", "original")


def correct_capture(store: Store, request: Any) -> OperationResult:
    """DS-09 ``correct_capture``: a new source revision; the prior revision is never mutated."""
    if not isinstance(request, dict) or set(request) != set(CORRECTION_KEYS):
        raise _reject("$", "correction needs exactly " + ", ".join(CORRECTION_KEYS))
    if not is_id(request["source_id"]):
        raise auth.deny()
    base = request["base_revision"]
    if isinstance(base, bool) or not isinstance(base, int) or base < 1:
        raise _reject("base_revision", "invalid base revision")
    reason = require_text(request["reason"], "reason")
    if "\x00" in reason:
        raise _reject("reason", "NUL cannot be stored")
    pseudo = {"capture_operation_id": request["operation_id"], "actor": request["actor"],
              "domain_id": request["domain_id"], "channel": "quick_note", "captured_at": "1970-01-01T00:00:00Z",
              "original": request["original"]}
    f = parse_capture_request(pseudo)
    spec = OperationSpec("capture_correction", request["operation_id"], request["domain_id"], request["actor"],
                         request)

    def body(ctx: TxnContext) -> dict:
        row = ctx.x("SELECT revision, channel, submission_mode, captured_at, captured_at_us, captured_literal, "
                    "clock_status, event_time_expr, declared_context FROM source_capture WHERE source_id = ? AND "
                    "domain_id = ? ORDER BY revision DESC LIMIT 1", request["source_id"],
                    request["domain_id"]).fetchone()
        if row is None:
            raise auth.deny()
        latest, channel, mode, cat, cus, lit, clock, event_text, declared_text = row
        event_time = None if event_text is None else canonical.strict_loads(event_text.encode("utf-8"), CAPTURE_LIMITS)
        declared = None if declared_text is None else canonical.strict_loads(declared_text.encode("utf-8"),
                                                                            CAPTURE_LIMITS)
        if base != latest:
            raise PrimsError("OP_CONFLICT", "the base revision is not the latest revision", field="base_revision",
                             current_revision_known=True)
        g = CaptureFields(f.request, f.text, channel, mode, f.language, cat, cus, lit, clock, event_time, declared)
        _insert_source(ctx, request["source_id"], latest + 1, g, clock_status=clock, base=base, reason=reason,
                       captured=(cat, cus, lit))
        return {"outcome": "committed", "operation_id": request["operation_id"], "source_id": request["source_id"],
                "revision": latest + 1, "base_revision": base, "durability": "committed",
                "payload_digest": spec.payload_digest, "committed_at": fmt_utc(ctx.now, "milliseconds")}

    return run_operation(store, spec, body)


def trusted_capture_time(source_row: Mapping[str, Any]) -> str | None:
    """DC-01: only a ``device_clock`` capture time may populate ``ctx:source.captured_at``."""
    return source_row.get("captured_at") if source_row.get("clock_status") == "device_clock" else None


# ---------------------------------------------------------------------------
# CO-1 client draft / operation-id journal


class DraftJournal:
    """Durable, non-authoritative client journal of capture drafts (CO-1).

    - A draft (with its client-generated ``capture_operation_id``) is
      appended and fsynced *before* submission; acknowledgement is recorded
      after. Replay resubmits only unacknowledged drafts with the same
      operation id, so a lost acknowledgement never duplicates a source.
    - Identical text under different drafts keeps distinct operation ids and
      becomes distinct sources.
    - Each draft is bound to one store/instance/lineage/domain/actor; a
      binding mismatch is never auto-submitted.
    - It holds no credentials; it must live outside any source repository.
    - A torn final line (crash mid-append) is ignored; the journal is never
      authoritative: the store's operation lookup decides.
    """

    FORMAT = "prims.client.draft-journal/1"

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = Path(path)
        probe = self.path.resolve().parent
        if any((p / ".git").exists() for p in (probe, *probe.parents)):
            raise PrimsError("STORE_INSIDE_REPOSITORY", "the draft journal must not be inside a source repository")

    def _append(self, entry: dict) -> None:
        body = canonical.canonical_text(entry)
        line = canonical.canonical_text({"body": entry, "check": canonical.text_sha256(body)}) + "\n"
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0), 0o600)
        try:
            os.write(fd, line.encode("utf-8"))
            os.fsync(fd)
        finally:
            os.close(fd)

    def entries(self) -> list[dict]:
        try:
            raw = self.path.read_bytes()
        except FileNotFoundError:
            return []
        out = []
        for line in raw.split(b"\n"):
            if not line:
                continue
            try:
                value = canonical.strict_loads(line, CAPTURE_LIMITS)
                body = value["body"]
                if canonical.text_sha256(canonical.canonical_text(body)) != value["check"]:
                    continue
            except (PrimsError, KeyError, TypeError):
                continue  # torn or damaged line: ignored, never repaired
            out.append(body)
        return out

    def stage(self, request: dict, binding: dict) -> str:
        parse_capture_request(request)
        draft_id = "draft_" + secrets.token_hex(8)
        self._append({"format": self.FORMAT, "type": "draft", "draft_id": draft_id, "binding": binding,
                      "request": request})
        return draft_id

    def record(self, draft_id: str, state: str, **fields: Any) -> None:
        self._append({"format": self.FORMAT, "type": state, "draft_id": draft_id, **fields})

    def state(self) -> dict[str, dict]:
        drafts: dict[str, dict] = {}
        for e in self.entries():
            if e.get("type") == "draft":
                drafts[e["draft_id"]] = {"request": e["request"], "binding": e["binding"], "state": "pending"}
            elif e.get("draft_id") in drafts:
                d = drafts[e["draft_id"]]
                d["state"] = e["type"]
                if "ack" in e:
                    d["ack"] = e["ack"]
                if "code" in e:
                    d["code"] = e["code"]
        return drafts

    def pending(self) -> dict[str, dict]:
        return {k: v for k, v in self.state().items() if v["state"] in ("pending", "retry")}

    def submit(self, draft_id: str, submit: Callable[[dict], dict], binding: dict) -> dict:
        """Submit one draft through ``submit(request) -> ack``; records the outcome."""
        draft = self.state()[draft_id]
        if draft["binding"] != binding:
            self.record(draft_id, "attention", code="BINDING_MISMATCH")
            return {"draft_id": draft_id, "state": "attention", "code": "BINDING_MISMATCH"}
        try:
            ack = submit(draft["request"])
        except PrimsError as exc:
            state = "retry" if exc.retryable or exc.outcome in ("locked", "unknown", "held") else "attention"
            self.record(draft_id, state, code=exc.code)
            return {"draft_id": draft_id, "state": state, "code": exc.code}
        self.record(draft_id, "acknowledged", ack=ack)
        return {"draft_id": draft_id, "state": "acknowledged", "ack": ack}

    def replay(self, submit: Callable[[dict], dict], binding: dict) -> list[dict]:
        return [self.submit(d, submit, binding) for d in sorted(self.pending())]
