"""Finding codes, outcomes and the actionability table used by the pure AI validator.

Every code below already exists in the accepted DS-10 error namespace (§4.2, §4.3, §8).
This module only *references* them; it registers nothing. WP01 owns the shared error
types (I-1); at integration these string constants are expected to alias the shared
definitions. ``NO_REVIEWABLE_GROUP`` is the one token DS-10 §4.2 prints without a
namespace prefix; it is kept verbatim.

The exact outward error object is a DS-12 implementation detail (DS-10 §4.4). The
``Finding`` here carries the fields §4.4 requires (code, scope, safe path,
``retryable``, ``user_action``) and never a raw payload value.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Final

NAMESPACES: Final = frozenset(
    {"AUTH_", "CAP_", "REQ_", "RESP_", "GROUP_", "APPR_", "ADM_", "REC_", "CANON_", "DIAG_"}
)

# §8 outcome vocabulary plus the two group-scope outcomes printed in §4.2 / §8 (blocked, warning).
OUTCOMES: Final = frozenset(
    {
        "ok", "committed", "replayed", "held", "rejected", "denied", "conflict",
        "unsupported", "unavailable", "locked", "unknown", "degraded",
        "blocked", "warning",
    }
)

USER_ACTIONS: Final = frozenset(
    {"review", "edit", "reauthorize", "new_request", "manual_fallback", "none"}
)

# --- envelope scope ---------------------------------------------------------------
RESP_STRUCTURE: Final = "RESP_STRUCTURE"
RESP_SCHEMA: Final = "RESP_SCHEMA"
RESP_SOURCE_INTEGRITY: Final = "RESP_SOURCE_INTEGRITY"
RESP_DOMAIN: Final = "RESP_DOMAIN"
REQ_BINDING: Final = "REQ_BINDING"
REQ_SOURCE: Final = "REQ_SOURCE"
REQ_CONTEXT_STALE: Final = "REQ_CONTEXT_STALE"
REC_OLD_LINEAGE: Final = "REC_OLD_LINEAGE"
AUTH_NOT_FOUND_OR_DENIED: Final = "AUTH_NOT_FOUND_OR_DENIED"
NO_REVIEWABLE_GROUP: Final = "NO_REVIEWABLE_GROUP"

# --- group scope --------------------------------------------------------------------
GROUP_SEMANTIC: Final = "GROUP_SEMANTIC"
GROUP_ANCHOR: Final = "GROUP_ANCHOR"
GROUP_REF_UNAVAILABLE: Final = "GROUP_REF_UNAVAILABLE"
GROUP_TRUSTED_CONTEXT: Final = "GROUP_TRUSTED_CONTEXT"
GROUP_TEMP_DUPLICATE: Final = "GROUP_TEMP_DUPLICATE"
GROUP_INDEPENDENCE: Final = "GROUP_INDEPENDENCE"
GROUP_SCOPE: Final = "GROUP_SCOPE"
GROUP_IDENTITY_MISMATCH: Final = "GROUP_IDENTITY_MISMATCH"
GROUP_DUPLICATE_CANDIDATE: Final = "GROUP_DUPLICATE_CANDIDATE"
APPR_DIGEST_MISMATCH: Final = "APPR_DIGEST_MISMATCH"

# Internal sub-reasons for RESP_STRUCTURE reuse the existing CANON_ names (DS-10 §3.1).
CANON_UNSUPPORTED_TYPE: Final = "CANON_UNSUPPORTED_TYPE"
CANON_FLOAT_FORBIDDEN: Final = "CANON_FLOAT_FORBIDDEN"
CANON_INT_RANGE: Final = "CANON_INT_RANGE"
CANON_DUPLICATE_KEY: Final = "CANON_DUPLICATE_KEY"
CANON_SURROGATE: Final = "CANON_SURROGATE"
CANON_DEPTH: Final = "CANON_DEPTH"
CANON_SIZE: Final = "CANON_SIZE"

ALL_CODES: Final = frozenset(
    {
        RESP_STRUCTURE, RESP_SCHEMA, RESP_SOURCE_INTEGRITY, RESP_DOMAIN, REQ_BINDING,
        REQ_SOURCE, REQ_CONTEXT_STALE, REC_OLD_LINEAGE, AUTH_NOT_FOUND_OR_DENIED,
        NO_REVIEWABLE_GROUP, GROUP_SEMANTIC, GROUP_ANCHOR, GROUP_REF_UNAVAILABLE,
        GROUP_TRUSTED_CONTEXT, GROUP_TEMP_DUPLICATE, GROUP_INDEPENDENCE, GROUP_SCOPE,
        GROUP_IDENTITY_MISMATCH, GROUP_DUPLICATE_CANDIDATE, APPR_DIGEST_MISMATCH,
        CANON_UNSUPPORTED_TYPE, CANON_FLOAT_FORBIDDEN, CANON_INT_RANGE,
        CANON_DUPLICATE_KEY, CANON_SURROGATE, CANON_DEPTH, CANON_SIZE,
    }
)


@dataclass(frozen=True)
class Actionability:
    """DS-10 §4.2 classification row: outcome and user-facing guidance for a code."""

    outcome: str
    retryable: bool
    user_action: str
    attempt: str  # attempt consequence from §4.2, informational


# Outcome per §4.2. ``retryable`` means "a new explicit request or an edit may succeed";
# it never means automatic resend (DS-10 §6.3). Values are WP02 interpretations of the
# actionability requirement in §4.4 and are listed in the integration contract.
ACTIONABILITY: Final[dict[str, Actionability]] = {
    RESP_STRUCTURE: Actionability("rejected", True, "new_request", "consumed"),
    RESP_SCHEMA: Actionability("rejected", True, "new_request", "consumed"),
    RESP_SOURCE_INTEGRITY: Actionability("rejected", False, "manual_fallback", "consumed"),
    RESP_DOMAIN: Actionability("rejected", False, "manual_fallback", "consumed"),
    REQ_BINDING: Actionability("held", False, "reauthorize", "not_parsed"),
    REQ_SOURCE: Actionability("held", False, "new_request", "consumed"),
    REQ_CONTEXT_STALE: Actionability("held", True, "new_request", "consumed"),
    REC_OLD_LINEAGE: Actionability("held", False, "new_request", "held_before_parse"),
    AUTH_NOT_FOUND_OR_DENIED: Actionability("denied", False, "reauthorize", "no_write"),
    NO_REVIEWABLE_GROUP: Actionability("held", True, "new_request", "consumed"),
    GROUP_SEMANTIC: Actionability("blocked", True, "edit", "consumed"),
    GROUP_ANCHOR: Actionability("blocked", True, "edit", "consumed"),
    GROUP_REF_UNAVAILABLE: Actionability("blocked", True, "edit", "consumed"),
    GROUP_TRUSTED_CONTEXT: Actionability("blocked", True, "edit", "consumed"),
    GROUP_TEMP_DUPLICATE: Actionability("blocked", True, "edit", "consumed"),
    GROUP_INDEPENDENCE: Actionability("blocked", True, "edit", "consumed"),
    GROUP_SCOPE: Actionability("blocked", True, "edit", "consumed"),
    GROUP_IDENTITY_MISMATCH: Actionability("rejected", False, "new_request", "revision_rejected"),
    GROUP_DUPLICATE_CANDIDATE: Actionability("warning", False, "review", "consumed"),
    APPR_DIGEST_MISMATCH: Actionability("conflict", False, "review", "none"),
}

assert set(ACTIONABILITY) <= ALL_CODES
assert all(c.outcome in OUTCOMES and c.user_action in USER_ACTIONS for c in ACTIONABILITY.values())
assert all(any(code.startswith(ns) for ns in NAMESPACES) or code == NO_REVIEWABLE_GROUP
           for code in ALL_CODES)


# Lifecycle stage marker for envelope findings made on an already *decoded* response (count limits).
STAGE_DECODED: Final = "decoded"

# Details of findings made by the local pre-parse gate (``envelope.gate_before_parse``).
GATE_DETAILS: Final = frozenset({"held_before_parse", "no_write", "pre_dispatch_binding"})


@dataclass(frozen=True)
class Finding:
    """One classified fault or advisory. Carries no payload value, ID or hidden detail.

    ``scope`` is ``"envelope"`` or ``"group:<n>"`` where ``n`` is the zero-based position
    of the group in the response (the integration layer maps it to the local ``group_id``;
    the pure layer has no group_id and never echoes the model-supplied ``group_key``).
    ``path`` is a structural path made only of schema field names and list indexes, never
    of values (so it cannot echo a candidate ID, a temp_id or an attribute name). ``detail`` is a token from a
    finite internal set, for authorized diagnostics only.
    """

    code: str
    scope: str
    path: str = ""
    detail: str = ""
    stage: str = ""  # "" or STAGE_DECODED: the response bytes had already been decoded when this was found

    @property
    def actionability(self) -> Actionability:
        return ACTIONABILITY[self.code]

    @property
    def outcome(self) -> str:
        return self.actionability.outcome

    @property
    def parse_state(self) -> str:
        """Where the response was when this finding was made (received-request lifecycle).

        ``never_parsed``  a local gate fired before any response byte was interpreted
                          (old lineage hold, authority/scope denial, pre-dispatch binding);
        ``parse_failed``  the bytes could not be parsed (``RESP_STRUCTURE`` from the decoder);
        ``parsed``        the response was decoded and the fault was found in its content, in an
                          echo comparison or in a post-decode count limit (``RESP_STRUCTURE`` with
                          ``stage == "decoded"``); it must never be described as "not parsed".
        """
        if self.detail in GATE_DETAILS:
            return "never_parsed"
        if self.stage == STAGE_DECODED:
            return "parsed"
        if self.code == RESP_STRUCTURE:
            return "parse_failed"
        return "parsed"

    @property
    def attempt(self) -> str:
        """Attempt consequence (informational). ``REQ_BINDING`` has two lifecycle points: the
        pre-dispatch binding failure (response never parsed) and an echo mismatch found in an
        already parsed response; the table's ``not_parsed`` applies only to the former."""
        if self.code == REQ_BINDING and self.parse_state == "parsed":
            return "consumed"
        return self.actionability.attempt

    @property
    def severity(self) -> str:
        return "warning" if self.outcome == "warning" else "error"

    def outward(self) -> dict[str, object]:
        """Outward-safe form: stable code, scope, path, retryable, user_action (DS-10 §4.4)."""
        a = self.actionability
        return {
            "code": self.code,
            "outcome": a.outcome,
            "scope": self.scope,
            "path": self.path,
            "retryable": a.retryable,
            "user_action": a.user_action,
            "parse_state": self.parse_state,
        }
