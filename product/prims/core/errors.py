"""Typed outcomes and stable outward error codes.

Outward codes are stable strings. DS-10 §4.3 defines the finite wire
namespaces (``AUTH_``, ``CAP_``, ``REQ_``, ``RESP_``, ``GROUP_``, ``APPR_``,
``ADM_``, ``REC_``, ``CANON_``, ``DIAG_``); DS-12 adds the local effect family
``EFF_`` (SC D-06). WP01 adds physical/local-only families that never appear in
a DS-09/10 wire preimage:

- ``STORE_``  store identity, open, lock, writer admission, DEV/real separation;
- ``MAN_``    manual typed record entry validation;
- ``CAT_``    catalog engine (load, membership, definition conflicts);
- ``QRY_``    bounded query/candidate parameters;
- ``JSON_``   transport-level JSON syntax/encoding faults before canonical
              type checks (callers on the AI path map them to
              ``RESP_STRUCTURE``);
- ``VAL_``    typed scientific value validation (Qty/TimeExpr/Unknown/...);
- ``INT_``    integrity incidents and holds;
- ``WP_``     honest "not implemented in this package/checkpoint" outcomes.

An error never carries raw payload values, hidden identifiers, paths, counts
across domains or exception text from lower layers. ``detail`` is restricted to
an allowlist of bounded scalar fields (see :data:`SAFE_DETAIL_KEYS`).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

# --- outcome classes -------------------------------------------------------

DENIED = "denied"            # authority absent/unknown; nothing written or disclosed
REJECTED = "rejected"        # input invalid; nothing written
CONFLICT = "conflict"        # identity/idempotency/state conflict; nothing written
HELD = "held"                # integrity/authority hold; nothing written
UNKNOWN = "unknown"          # outcome cannot be established; reconciliation required
IN_PROGRESS = "in_progress"  # durable operation not finished; no receipt exists
FAILED = "failed"            # positive failure evidence (e.g. not durable); no effect
UNAVAILABLE = "unavailable"  # resource absent (store missing, etc.)
LOCKED = "locked"            # another writer holds the store
UNSUPPORTED = "unsupported"  # schema/profile/configuration not supported
NOT_IMPLEMENTED = "not_implemented"  # typed stub: owned by another package/checkpoint
BLOCKED = "blocked"          # DS-10 §4.2: a group is blocked; siblings may stay reviewable
WARNING = "warning"          # DS-10 §4.2: advisory, nonblocking (duplicate-review candidates)
DEGRADED = "degraded"        # DS-10 §8: diagnostics degraded; never a transaction outcome

OUTCOMES = frozenset({DENIED, REJECTED, CONFLICT, HELD, UNKNOWN, IN_PROGRESS, FAILED,
                      UNAVAILABLE, LOCKED, UNSUPPORTED, NOT_IMPLEMENTED, BLOCKED, WARNING, DEGRADED})

USER_ACTIONS = frozenset({"review", "edit", "reauthorize", "new_request", "manual_fallback",
                          "retry", "reconcile", "none"})


@dataclass(frozen=True)
class CodeSpec:
    code: str
    outcome: str
    retryable: bool
    user_action: str
    origin: str  # 'ds09', 'ds10', 'sc' (DS-12 store contract), 'wp01'


def _spec(code: str, outcome: str, retryable: bool, user_action: str, origin: str) -> CodeSpec:
    assert outcome in OUTCOMES and user_action in USER_ACTIONS
    return CodeSpec(code, outcome, retryable, user_action, origin)


_SPECS = [
    # DS-10 §3.1 canonicalization
    _spec("CANON_UNSUPPORTED_TYPE", REJECTED, False, "edit", "ds10"),
    _spec("CANON_FLOAT_FORBIDDEN", REJECTED, False, "edit", "ds10"),
    _spec("CANON_INT_RANGE", REJECTED, False, "edit", "ds10"),
    _spec("CANON_DUPLICATE_KEY", REJECTED, False, "edit", "ds10"),
    _spec("CANON_SURROGATE", REJECTED, False, "edit", "ds10"),
    _spec("CANON_DEPTH", REJECTED, False, "edit", "ds10"),
    _spec("CANON_SIZE", REJECTED, False, "edit", "ds10"),
    # WP01 local JSON transport faults
    _spec("JSON_MALFORMED", REJECTED, False, "edit", "wp01"),
    _spec("JSON_ENCODING", REJECTED, False, "edit", "wp01"),
    # DS-09 §3.6 capture codes
    _spec("CAP_NOT_DURABLE", FAILED, True, "retry", "ds09"),
    _spec("CAP_OPERATION_CONFLICT", CONFLICT, False, "none", "ds09"),
    _spec("CAP_PAYLOAD_TOO_LARGE", REJECTED, False, "edit", "ds09"),
    _spec("CAP_UNSUPPORTED_ENCODING", REJECTED, False, "edit", "ds09"),
    _spec("CAP_SCOPE_DENIED", DENIED, False, "reauthorize", "ds09"),
    _spec("CAP_ATTACHMENT_BYTES_NOT_RETAINED", REJECTED, False, "none", "ds09"),
    # DS-10 authority / admission / approval / group codes used by the kernel
    _spec("AUTH_NOT_FOUND_OR_DENIED", DENIED, False, "reauthorize", "ds10"),
    _spec("ADM_STALE_BASE", CONFLICT, False, "review", "ds10"),
    _spec("ADM_OPERATION_CONFLICT", CONFLICT, False, "none", "ds10"),
    _spec("ADM_GROUP_ALREADY_ADMITTED", CONFLICT, False, "none", "ds10"),
    _spec("ADM_RECEIPT_UNAVAILABLE", UNKNOWN, False, "reconcile", "ds10"),
    _spec("ADM_RECEIPT_INTEGRITY", HELD, False, "reconcile", "ds10"),
    _spec("ADM_UNKNOWN", UNKNOWN, False, "reconcile", "ds10"),
    _spec("ADM_IDENTITY_CONFLICT", CONFLICT, False, "review", "ds10"),
    _spec("APPR_DIGEST_MISMATCH", REJECTED, False, "review", "ds10"),
    _spec("APPR_STALE", CONFLICT, False, "review", "ds10"),
    _spec("GROUP_REF_UNAVAILABLE", BLOCKED, False, "edit", "ds10"),  # DS-10 §5.3 table: group-level (RP02 R02-09C)
    _spec("GROUP_SEMANTIC", BLOCKED, False, "edit", "ds10"),  # DS-10 §5.3 table: group-level (RP02 R02-09C)
    _spec("GROUP_ANCHOR", BLOCKED, False, "edit", "ds10"),  # DS-10 §5.3 table: group-level (RP02 R02-09C)
    _spec("GROUP_TRUSTED_CONTEXT", BLOCKED, False, "edit", "ds10"),  # DS-10 §5.3 table: group-level (RP02 R02-09C)
    _spec("GROUP_IDENTITY_MISMATCH", REJECTED, False, "edit", "ds10"),
    _spec("GROUP_SCOPE", BLOCKED, False, "edit", "ds10"),  # DS-10 §5.3 table: group-level (RP02 R02-09C)
    # RP01 F-02: the rest of the DS-10 §4.2/§4.3/§8 and DS-09 §4.4/§6.5 tables. Codes WP01 never raises
    # are registered so WP02/WP03 raise them unchanged; ``GROUP_REF_NOT_IN_CONTEXT`` is deliberately
    # absent (DS-10 §4.3: not an outward code).
    _spec("AUTH_DENIED", DENIED, False, "reauthorize", "ds10"),
    _spec("AUTH_REVOKED", DENIED, False, "reauthorize", "ds10"),
    _spec("REQ_NOT_FOUND_OR_DENIED", DENIED, False, "reauthorize", "ds09"),
    _spec("REQ_BINDING", HELD, False, "new_request", "ds10"),
    _spec("REQ_SOURCE", HELD, False, "new_request", "ds10"),
    _spec("REQ_CONTEXT_STALE", HELD, False, "new_request", "ds10"),
    _spec("REQ_NOT_SENDABLE", REJECTED, False, "manual_fallback", "ds10"),
    _spec("REQ_ALREADY_RESPONDED", REJECTED, False, "none", "ds10"),
    _spec("REQ_ATTEMPT_UNKNOWN", HELD, False, "new_request", "ds10"),
    _spec("RESP_STRUCTURE", REJECTED, False, "new_request", "ds10"),
    _spec("RESP_SCHEMA", REJECTED, False, "new_request", "ds10"),
    _spec("RESP_SOURCE_INTEGRITY", REJECTED, False, "new_request", "ds10"),
    _spec("RESP_DOMAIN", REJECTED, False, "new_request", "ds10"),
    _spec("GROUP_TEMP_DUPLICATE", BLOCKED, False, "edit", "ds10"),
    _spec("GROUP_INDEPENDENCE", BLOCKED, False, "edit", "ds10"),
    _spec("GROUP_REJECTED_LOCKED", BLOCKED, False, "review", "ds10"),
    _spec("GROUP_IDENTITY_CONFLICT", CONFLICT, False, "review", "ds10"),
    _spec("GROUP_DUPLICATE_CANDIDATE", WARNING, False, "review", "ds10"),
    _spec("GROUP_ACTUAL_USE_CONFLICT", BLOCKED, False, "edit", "ds10"),
    _spec("GROUP_ACTUAL_USE_OVERLAP_UNKNOWN", WARNING, False, "review", "ds10"),
    _spec("GROUP_DUPLICATE_ACTUAL_USE", BLOCKED, False, "edit", "ds10"),
    _spec("NO_REVIEWABLE_GROUP", HELD, False, "new_request", "ds10"),
    _spec("REV_STALE_GROUP", CONFLICT, False, "review", "ds09"),
    _spec("ADM_APPROVAL_MISMATCH", CONFLICT, False, "review", "ds10"),
    _spec("ADM_AUTHORITY_REVOKED", DENIED, False, "reauthorize", "ds10"),
    _spec("REC_OLD_LINEAGE", HELD, False, "none", "ds10"),
    _spec("REC_ATTEMPT_NOT_FOUND", HELD, False, "none", "ds10"),
    _spec("DIAG_SINK_UNAVAILABLE", DEGRADED, False, "none", "ds10"),
    _spec("DIAG_DROPPED", DEGRADED, False, "none", "ds10"),
    # DS-12 local effect family (SC D-06)
    _spec("EFF_OPERATION_CONFLICT", CONFLICT, False, "none", "sc"),
    # WP01 store lifecycle
    _spec("STORE_LOCKED", LOCKED, True, "retry", "wp01"),
    _spec("STORE_NOT_FOUND", UNAVAILABLE, False, "none", "wp01"),
    _spec("STORE_TARGET_EXISTS", CONFLICT, False, "none", "wp01"),
    _spec("STORE_PARENT_MISSING", UNAVAILABLE, False, "none", "wp01"),
    _spec("STORE_INSIDE_REPOSITORY", UNSUPPORTED, False, "none", "wp01"),
    _spec("STORE_DESCRIPTOR_MISMATCH", HELD, False, "reconcile", "wp01"),
    _spec("STORE_DESCRIPTOR_MISSING", HELD, False, "reconcile", "wp01"),
    _spec("STORE_SCHEMA_UNSUPPORTED", UNSUPPORTED, False, "none", "wp01"),
    _spec("STORE_INTEGRITY_CHECK_FAILED", HELD, False, "reconcile", "wp01"),
    _spec("STORE_NOT_WRITABLE", HELD, False, "none", "wp01"),
    _spec("STORE_WRITER_IDENTITY_CHANGED", HELD, False, "reconcile", "wp01"),
    _spec("STORE_DEV_PATH_REQUIRED", UNSUPPORTED, False, "none", "wp01"),
    _spec("STORE_REAL_PATH_CONFLICT", UNSUPPORTED, False, "none", "wp01"),
    _spec("STORE_REAL_USE_NOT_AUTHORIZED", UNSUPPORTED, False, "none", "wp01"),
    _spec("STORE_PROFILE_MISMATCH", UNSUPPORTED, False, "none", "wp01"),
    _spec("STORE_CLOSED", UNAVAILABLE, False, "none", "wp01"),
    _spec("STORE_CONSTRAINT", REJECTED, False, "none", "wp01"),
    # WP01 manual records / values / catalog / query
    _spec("MAN_INVALID", REJECTED, False, "edit", "wp01"),
    _spec("MAN_OPERATION_CONFLICT", CONFLICT, False, "none", "wp01"),
    _spec("MAN_STALE_BASE", CONFLICT, False, "review", "wp01"),
    _spec("VAL_INVALID", REJECTED, False, "edit", "wp01"),
    _spec("CAT_INVALID", REJECTED, False, "edit", "wp01"),
    _spec("CAT_DEFINITION_CONFLICT", CONFLICT, False, "edit", "wp01"),
    _spec("CAT_DIGEST_MISMATCH", REJECTED, False, "none", "wp01"),
    _spec("CAT_NOT_MEMBER", REJECTED, False, "edit", "wp01"),
    _spec("QRY_INVALID", REJECTED, False, "edit", "wp01"),
    # WP01 operation-state outcomes (get_operation views use these as codes)
    _spec("OP_IN_PROGRESS", IN_PROGRESS, False, "none", "wp01"),
    _spec("OP_UNKNOWN_OUTCOME", UNKNOWN, False, "reconcile", "wp01"),
    _spec("OP_HELD", HELD, False, "reconcile", "wp01"),
    _spec("OP_FAILED_NO_EFFECT", FAILED, False, "none", "wp01"),
    _spec("OP_CONFLICT", CONFLICT, False, "none", "wp01"),
    # WP01 integrity
    _spec("INT_INCIDENT_OPEN", HELD, False, "reconcile", "wp01"),
    # Typed stub
    _spec("WP_NOT_IMPLEMENTED", NOT_IMPLEMENTED, False, "none", "wp01"),
]

#: The closed registry (read-only view): there is no runtime registration (RP01 F-02).
CODES: Mapping[str, CodeSpec] = MappingProxyType({s.code: s for s in _SPECS})
if len(CODES) != len(_SPECS):
    raise RuntimeError("duplicate error code in the registry")
del _SPECS

#: Detail keys an error may carry outward. Values must be bounded scalars.
SAFE_DETAIL_KEYS = frozenset({
    "field", "path", "limit", "count", "state", "owner_package", "checkpoint",
    "expected_revision", "current_revision_known", "reconciliation_required",
    "operation_kind", "scope", "stage", "outcome_code", "durability", "rule", "mode", "setup_id",
})

#: Detail keys whose values are structural locators (paths, field names, rule names). A value that
#: does not look structural (spaces, punctuation, non-ASCII) is redacted rather than echoed (INT-08).
_LOCATOR_KEYS = frozenset({"field", "path", "rule", "stage", "scope", "setup_id"})
_LOCATOR_RE = re.compile(r"[$A-Za-z0-9_.\[\]:-]{1,120}", re.ASCII)


class PrimsError(Exception):
    """A typed non-success outcome with a stable outward code.

    ``message`` is a fixed, code-specific human text chosen by the raiser; it
    must never interpolate untrusted values. ``detail`` is filtered to
    :data:`SAFE_DETAIL_KEYS` with bounded scalar values.
    """

    def __init__(self, code: str, message: str = "", **detail: Any):
        spec = CODES.get(code)
        if spec is None:
            raise AssertionError(f"unregistered error code {code!r}")
        self.code = code
        self.spec = spec
        self.outcome = spec.outcome
        self.retryable = spec.retryable
        self.user_action = spec.user_action
        self.message = message or code
        self.detail = _safe_detail(detail)
        super().__init__(f"{self.outcome}/{code}")

    def as_dict(self) -> dict:
        out = {
            "outcome": self.outcome,
            "code": self.code,
            "retryable": self.retryable,
            "user_action": self.user_action,
            "message": self.message,
        }
        if self.detail:
            out["detail"] = dict(sorted(self.detail.items()))
        return out


class NotImplementedYet(PrimsError):
    """Honest typed stub: the signature is part of I-1, the behaviour is owned
    by another package or a later checkpoint. Never a fake success."""

    def __init__(self, operation: str, owner_package: str, checkpoint: str = "I-1"):
        super().__init__("WP_NOT_IMPLEMENTED", f"{operation} is not implemented by WP01 at {checkpoint}",
                         owner_package=owner_package, checkpoint=checkpoint)
        self.operation = operation


class CanonicalError(PrimsError):
    """Canonicalization / strict JSON failure (``CANON_*`` or ``JSON_*``)."""


class ValueValidationError(PrimsError):
    """Typed scientific value failure (``VAL_INVALID``) with a safe path."""

    def __init__(self, path: str, message: str):
        super().__init__("VAL_INVALID", message, path=_bounded(path))


def _bounded(value: Any) -> Any:
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, int):
        return value
    text = str(value)
    if len(text) > 120:
        text = text[:117] + "..."
    return text


def _safe_detail(detail: Mapping[str, Any]) -> dict:
    out = {}
    for key, value in detail.items():
        if key not in SAFE_DETAIL_KEYS:
            raise AssertionError(f"detail key {key!r} not allowlisted")
        if isinstance(value, str) and key in _LOCATOR_KEYS and not _LOCATOR_RE.fullmatch(value):
            out[key] = "<redacted>"
        elif isinstance(value, (str, int, bool)) or value is None:
            out[key] = _bounded(value)
        else:
            raise AssertionError(f"detail value for {key!r} must be a scalar")
    return out
