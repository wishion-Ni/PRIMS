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
from prims.core.text import CAPTURE_TEXT_LIMIT, check_anchor, decode_utf8_exact, parse_anchor, require_text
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
#: Wire bytes may carry \u-escapes (up to 12 bytes per astral scalar): the transport cap is larger than the
#: canonical cap; the parsed request is then held to CAPTURE_LIMITS (CAN-06).
TRANSPORT_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=12, max_object_keys=64, max_list_items=200,
                                    max_string=CAPTURE_TEXT_LIMIT)
#: Canonical-byte bound for each auxiliary object (declared context, event-time expression) (CAN-07).
AUX_MAX_BYTES = 65536
_AUX_PROBE = canonical.Limits(max_bytes=1 << 22, max_depth=12, max_object_keys=64, max_list_items=200,
                              max_string=1 << 22)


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
    for key in ("declared_context", "event_time_expression"):
        if request.get(key) is not None:
            try:
                size = len(canonical.canonical_bytes(request[key], _AUX_PROBE))
            except PrimsError:
                raise PrimsError("CAP_PAYLOAD_TOO_LARGE", "capture field exceeds the limit", field=key,
                                 limit=AUX_MAX_BYTES) from None
            if size > AUX_MAX_BYTES:
                raise PrimsError("CAP_PAYLOAD_TOO_LARGE", "capture field exceeds the limit", field=key,
                                 limit=AUX_MAX_BYTES)
    try:
        canonical.canonical_bytes(request, CAPTURE_LIMITS)
    except PrimsError as exc:
        raise PrimsError("CAP_PAYLOAD_TOO_LARGE" if exc.code == "CANON_SIZE" else exc.code,
                         "capture request is not canonical-serializable") from None
    if not is_operation_id(request["capture_operation_id"]):
        raise _reject("capture_operation_id", "invalid capture operation id")
    channel = request["channel"]
    if not isinstance(channel, str):
        raise _reject("channel", "unknown capture channel")
    if channel == "conversation_source":
        raise PrimsError("CAP_SCOPE_DENIED", "not authorized")
    if channel not in CHANNEL_MODE:
        raise _reject("channel", "unknown capture channel")
    mode = CHANNEL_MODE[channel]
    if submission_mode is not None and submission_mode != mode:
        raise _reject("channel", "channel does not match the submission path")
    if submission_mode is None and mode == "byte_import":
        raise _reject("channel", "imports use the byte-import path")  # CAN-04
    original = request["original"]
    if not isinstance(original, dict) or set(original) != set(ORIGINAL_KEYS):
        raise _reject("original", "original must hold exactly encoding, language, normalization, text")
    if original["encoding"] != "UTF-8":
        raise PrimsError("CAP_UNSUPPORTED_ENCODING", "only UTF-8 is supported")
    if original["normalization"] != "none":
        raise _reject("original.normalization", "normalization must be none")
    language = require_text(original["language"], "original.language", max_len=64)
    if not language.isprintable() or language != language.strip():
        raise _reject("original.language", "invalid language tag")  # no NUL/controls (CAN-07)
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
        check_time_anchors(event_time, text)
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


def check_time_anchors(expr: dict, text: str, path: str = "event_time_expression") -> None:
    """Every anchor in a (validated) time expression must quote the exact source text (CAN-02)."""
    for key in ("anchor", "relative_anchor"):
        if key in expr:
            check_anchor(text, parse_anchor(expr[key], path + "." + key), path + "." + key)
    for key in ("start", "end"):
        if isinstance(expr.get(key), dict) and "kind" in expr[key]:
            check_time_anchors(expr[key], text, path + "." + key)


def _clock_status(ctx: TxnContext, f: CaptureFields) -> str:
    if f.asserted_status is not None:
        return f.asserted_status
    if f.captured_at_us > to_utc_micros(ctx.now):
        return "suspect"
    newest = ctx.x("SELECT captured_at_us FROM source_capture WHERE domain_id = ? AND clock_status = 'device_clock' "
                   "ORDER BY captured_at_us DESC LIMIT 1", f.request["domain_id"]).fetchone()  # one index seek
    if newest is not None and f.captured_at_us < newest[0]:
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
        return {"source_id": source_id, "revision": 1}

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
    try:
        value = canonical.strict_loads(raw, TRANSPORT_LIMITS)
    except PrimsError as exc:
        if exc.code == "CANON_SIZE":
            raise PrimsError("CAP_PAYLOAD_TOO_LARGE", "capture request exceeds the limit") from None
        raise
    if not isinstance(value, dict):
        raise _reject("$", "capture request must be an object")
    return value


CORRECTION_KEYS = ("operation_id", "actor", "domain_id", "source_id", "base_revision", "reason", "original")
CORRECTION_OPTIONAL = ("event_time_expression",)


def correct_capture(store: Store, request: Any) -> OperationResult:
    """DS-09 ``correct_capture``: a new source revision; the prior revision is never mutated."""
    if (not isinstance(request, dict) or not set(CORRECTION_KEYS) <= set(request)
            or not set(request) <= set(CORRECTION_KEYS) | set(CORRECTION_OPTIONAL)):
        raise _reject("$", "correction needs exactly " + ", ".join(CORRECTION_KEYS) + " (event_time_expression "
                      "optional)")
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
    if "event_time_expression" in request:
        pseudo["event_time_expression"] = request["event_time_expression"]
    f = parse_capture_request(pseudo)
    spec = OperationSpec("capture_correction", request["operation_id"], request["domain_id"], request["actor"],
                         request, receipt_kind="capture")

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
        if "event_time_expression" in request:
            event_time = f.event_time  # restated (or cleared with null)
        elif event_time is not None:
            try:
                check_time_anchors(event_time, f.text)
            except PrimsError:
                raise PrimsError("VAL_INVALID", "the event-time anchors do not match the corrected text; "
                                 "restate or clear event_time_expression", field="event_time_expression") from None
        g = CaptureFields(f.request, f.text, channel, mode, f.language, cat, cus, lit, clock, event_time, declared)
        _insert_source(ctx, request["source_id"], latest + 1, g, clock_status=clock, base=base, reason=reason,
                       captured=(cat, cus, lit))
        return {"source_id": request["source_id"], "revision": latest + 1, "base_revision": base}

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
    - A torn final line (crash mid-append) is ignored; the next append first
      terminates it, so a later line is never merged into it. The journal is
      never authoritative: the store's operation lookup decides.
    - Replay submits pending drafts in staging order; every line written is
      first checked to read back within the journal bounds.
    """

    FORMAT = "prims.client.draft-journal/1"
    #: A draft binds exactly these keys; nothing else (in particular no credential) is ever journaled.
    BINDING_KEYS = ("store_id", "store_instance_id", "lineage_id", "domain_id", "actor")
    #: A journal line wraps one capture request (+ binding); its bounds follow the capture bounds (CAN-03).
    LIMITS = canonical.Limits(max_bytes=CAPTURE_LIMITS.max_bytes + 4096, max_depth=CAPTURE_LIMITS.max_depth + 2,
                              max_object_keys=CAPTURE_LIMITS.max_object_keys,
                              max_list_items=CAPTURE_LIMITS.max_list_items, max_string=CAPTURE_TEXT_LIMIT)

    def __init__(self, path: str | os.PathLike) -> None:
        self.path = Path(path)
        probe = self.path.resolve().parent
        if any((p / ".git").exists() for p in (probe, *probe.parents)):
            raise PrimsError("STORE_INSIDE_REPOSITORY", "the draft journal must not be inside a source repository")

    def _line(self, entry: dict) -> bytes:
        body = canonical.canonical_text(entry)
        line = canonical.canonical_text({"body": entry, "check": canonical.text_sha256(body)}).encode("utf-8")
        try:
            canonical.strict_loads(line, self.LIMITS)  # never write a line that cannot be read back
        except PrimsError:
            raise PrimsError("CAP_PAYLOAD_TOO_LARGE", "the draft cannot be journaled within the limits") from None
        return line

    def _append(self, entry: dict) -> None:
        line = self._line(entry)
        fd = os.open(self.path, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0), 0o600)
        try:
            if os.fstat(fd).st_size and self._last_byte() != b"\n":
                line = b"\n" + line  # terminate a torn tail first: it stays a separate, ignored line (CAN-01)
            os.write(fd, line + b"\n")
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
                value = canonical.strict_loads(line, self.LIMITS)
                body = value["body"]
                if canonical.text_sha256(canonical.canonical_text(body)) != value["check"]:
                    continue
            except (PrimsError, KeyError, TypeError):
                continue  # torn or damaged line: ignored, never repaired
            out.append(body)
        return out

    def _last_byte(self) -> bytes:
        with open(self.path, "rb") as fh:
            fh.seek(-1, os.SEEK_END)
            return fh.read(1)

    def _check_binding(self, binding: Any) -> dict:
        if not isinstance(binding, dict) or set(binding) != set(self.BINDING_KEYS) or not all(
                is_id(binding[k]) for k in self.BINDING_KEYS):
            raise _reject("binding", "a draft binding holds exactly store, instance, lineage, domain and actor ids")
        return dict(binding)

    def stage(self, request: dict, binding: dict) -> str:
        parse_capture_request(request)
        binding = self._check_binding(binding)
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
        drafts = self.state()
        draft = drafts.get(draft_id) if isinstance(draft_id, str) else None
        if draft is None:
            raise _reject("draft_id", "unknown draft")
        if draft["binding"] != binding:
            if draft["state"] == "reconciliation_required":
                return {"draft_id": draft_id, "state": "attention", "code": "BINDING_MISMATCH"}
            self.record(draft_id, "attention", code="BINDING_MISMATCH")
            return {"draft_id": draft_id, "state": "attention", "code": "BINDING_MISMATCH"}
        # A second draft carrying the same operation ID must not bypass an unresolved first draft.
        for prior_id, prior in drafts.items():
            if (prior["state"] == "reconciliation_required" and prior["binding"] == binding and
                    prior["request"]["capture_operation_id"] == draft["request"]["capture_operation_id"]):
                return self._unknown(prior_id, prior)
        try:
            ack = submit(draft["request"])
        except PrimsError as exc:
            if exc.outcome == "unknown" or exc.detail.get("reconciliation_required"):
                self.record(draft_id, "reconciliation_required", code="OP_UNKNOWN_OUTCOME")
                return self._unknown(draft_id, draft)
            state = "retry" if exc.retryable or exc.outcome in ("locked", "held") else "attention"
            self.record(draft_id, state, code=exc.code)
            return {"draft_id": draft_id, "state": state, "code": exc.code}
        self.record(draft_id, "acknowledged", ack=ack)
        return {"draft_id": draft_id, "state": "acknowledged", "ack": ack}

    @staticmethod
    def _unknown(draft_id, draft):
        return {"draft_id": draft_id, "operation_id": draft["request"]["capture_operation_id"],
                "state": "reconciliation_required", "code": "OP_UNKNOWN_OUTCOME", "outcome": "unknown",
                "retryable": False, "user_action": "reconcile", "detail": {"reconciliation_required": True}}

    def reconcile(self, draft_id, facade, binding):
        """Authorized lookup only. A confirmed miss queues the original draft for explicit replay."""
        draft = self.state().get(draft_id)
        if not draft or draft["state"] != "reconciliation_required":
            raise _reject("draft_id", "no unknown draft")
        req, ident = draft["request"], facade.store.identity
        expected = dict(store_id=ident.store_id, store_instance_id=ident.store_instance_id,
                        lineage_id=ident.lineage_id, actor=req["actor"], domain_id=req["domain_id"])
        if draft["binding"] != expected or expected != binding:
            return self._unknown(draft_id, draft)
        view = facade.get_operation(actor=req["actor"], domain_id=req["domain_id"], kind="capture",
                                    operation_id=req["capture_operation_id"])
        if view["state"] == "not_found":
            self.record(draft_id, "retry", code="CAP_NOT_DURABLE")
            return {"draft_id": draft_id, "state": "retry", "code": "CAP_NOT_DURABLE"}
        if view["state"] == "completed" and view["payload_digest"] == canonical.digest(CAPTURE_DOMAIN, req):
            self.record(draft_id, "acknowledged", ack=view["receipt"])
            return {"draft_id": draft_id, "state": "acknowledged", "ack": view["receipt"]}
        return self._unknown(draft_id, draft)

    def replay(self, submit: Callable[[dict], dict], binding: dict) -> list[dict]:
        # Staging order: recorded_seq orders the stream, so replay keeps the order the drafts were made in.
        results = []
        for draft_id in self.pending():
            results.append(self.submit(draft_id, submit, binding))
            if results[-1]["state"] == "reconciliation_required":
                break
        return results
