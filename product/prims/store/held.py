"""Held responses as stored, and their disposition (DS-10 §7; DS-09 §7.4/§9; RP02 R02-09A/B).

WP01 provides the kernel contract only; when and why a response is held, and what
a disposition triggers, are WP02's.

The view reports exactly what the store holds. Three fields depend on stored
data:

- ``claimed_request_id`` is ``None`` when the hold was not attributable.
- ``request_matched`` says whether the claim names a request this store holds
  in the requested domain (so a verified associate does not disclose a
  foreign-domain claim).
- ``requested_store_instance_id`` is ``None`` when the requested instance is
  unknown.

The actor who stored the hold comes from the commit that wrote it, which is the
authoritative commit-log association. No identity is derived from the response.

Visibility follows authority without cross-domain attribution. A hold whose
claimed request is in a domain is visible in that domain with current ``read``.
A hold with no matched request belongs to no domain, so only the Store Owner
sees it. Anything else is the uniform denial.

RP01 F-01: when a verified held terminal association exists, that association
is authoritative for domain attribution and request-keyed lookup even when the
response's claimed request differs. Genuinely unbound/historical holds retain
the conservative claimed-request/Owner rule.

A disposition is the kernel operation ``held_dispose``:

- It is idempotent by ``operation_id``.
- Its local receipt is bound to the operation.
- A replay returns the stored receipt and needs current ``read``.
- It never resends a request and never changes the immutable held row.

Keeping at most one disposition per held response would need a disposition
row, which SC does not define. That is recorded as an open contract item, not
invented here.
"""

from __future__ import annotations

from typing import Any

from prims.core import contracts as C
from prims.core.errors import PrimsError
from prims.core.ids import is_id
from prims.core.text import require_text
from prims.store import authority as auth
from prims.store.coordinator import _read
from prims.store.lifecycle import Store
from prims.store.operations import OperationSpec, TxnContext, run_operation

DECISIONS = ("discard", "fresh_capture")
DECISION_KEYS = tuple(C.HeldDecision.__annotations__)
MAX_REASON = 500

_ROW = ("SELECT h.held_id, h.claimed_request_id, h.reason_code, h.requested_instance, h.current_instance, "
        "h.raw_sha256, length(h.raw_bytes), h.created_seq, c.actor_id, q.request_id, q.domain_id "
        "FROM held_response h JOIN commit_log c ON c.seq = h.created_seq "
        "LEFT JOIN proposal_request q ON q.request_id = h.claimed_request_id WHERE h.held_id = ?")


def _visible_row(conn, actor: Any, domain_id: Any, held_id: Any):
    """The held row if this actor may see it in this domain (read already authorized), else the uniform denial."""
    row = conn.execute(_ROW, (held_id,)).fetchone() if is_id(held_id) else None
    if row is None:
        raise auth.deny()
    auth.held_target(conn, actor, domain_id, held_id)
    return row


def _view(row, domain_id: Any) -> C.HeldView:
    return {"held_id": row[0], "held_state": "held_persisted", "reason_code": row[2],
            "claimed_request_id": row[1],
            "request_matched": row[9] is not None and row[10] == domain_id,
            "requested_store_instance_id": row[3], "current_store_instance_id": row[4], "raw_sha256": row[5],
            "raw_size": row[6], "received_by": row[8], "received_seq": row[7]}


def view(store: Store, *, actor: Any, domain_id: Any, held_id: Any) -> C.HeldView:
    """One persisted held response, as stored (read transaction; current read first)."""
    with _read(store) as conn:
        auth.authorize(conn, actor, domain_id, "read", now=store.now())
        return _view(_visible_row(conn, actor, domain_id, held_id), domain_id)


def view_for_request(store: Store, *, actor: Any, domain_id: Any, request_id: Any) -> C.HeldView:
    """Resolve one request-keyed held view without ever treating ``request_id`` as ``held_id``.

    A verified held terminal association is authoritative even when the
    response's claimed request differs.  Otherwise the request must exist in
    this domain and there must be exactly one persisted unassociated hold
    claiming it; a terminal non-held request, an unmatched/foreign request or
    an ambiguous set of holds gets the same uniform denial.  WP02's
    ``get_held`` uses this kernel view; the facade itself only forwards the
    request key.
    """
    with _read(store) as conn:
        auth.authorize(conn, actor, domain_id, "read", now=store.now())
        if not is_id(request_id):
            raise auth.deny()
        request = conn.execute("SELECT 1 FROM proposal_request WHERE request_id = ? AND domain_id = ?",
                               (request_id, domain_id)).fetchone()
        if request is None:
            raise auth.deny()
        outcome = conn.execute("SELECT held_id FROM request_outcome "
                               "WHERE request_id = ? AND outcome = 'held'", (request_id,)).fetchone()
        if outcome is not None:
            if outcome[0] is None:
                raise auth.deny()
            return _view(_visible_row(conn, actor, domain_id, outcome[0]), domain_id)
        if conn.execute("SELECT 1 FROM request_outcome WHERE request_id = ?", (request_id,)).fetchone():
            raise auth.deny()
        rows = conn.execute("SELECT h.held_id FROM held_response h WHERE h.claimed_request_id = ? "
                            "AND NOT EXISTS (SELECT 1 FROM request_outcome o WHERE o.held_id = h.held_id) "
                            "ORDER BY h.held_id", (request_id,)).fetchall()
        if len(rows) != 1:
            raise auth.deny()
        return _view(_visible_row(conn, actor, domain_id, rows[0][0]), domain_id)


def dispose(store: Store, decision: Any) -> C.DispositionAck:
    """Record one explicit disposition of a persisted held response (kernel operation ``held_dispose``)."""
    if not isinstance(decision, dict) or set(decision) != set(DECISION_KEYS):
        raise PrimsError("VAL_INVALID", "the held decision has unexpected or missing fields", field="$")
    if decision["decision"] not in DECISIONS:
        raise PrimsError("VAL_INVALID", "unknown held disposition", field="decision")
    if not is_id(decision["held_id"]):
        raise PrimsError("VAL_INVALID", "invalid held id", field="held_id")
    reason = require_text(decision["reason"], "reason", max_len=MAX_REASON)
    payload = {"held_id": decision["held_id"], "decision": decision["decision"], "reason": reason}

    def body(ctx: TxnContext) -> dict:
        return {"held_id": payload["held_id"], "decision": payload["decision"]}

    spec = OperationSpec("held_dispose", decision["operation_id"], decision["domain_id"], decision["actor"], payload)
    result = run_operation(store, spec, body)
    return {"held_id": payload["held_id"], "decision": payload["decision"], "operation_id": spec.operation_id,
            "receipt": result.receipt, "replayed": result.replayed}
