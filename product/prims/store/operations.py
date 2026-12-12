"""Operation identity, serialized short transactions and receipts (SC §8.1; DS-09 §3.3; DC-04).

Every state-changing call is exactly one SQLite transaction:

    BEGIN IMMEDIATE → identity recheck → authorize (deny before content)
    → operation lookup by scope → commit_log row → operation row → effect rows
    → receipt → COMMIT

Idempotency (scope = store instance, lineage, domain, actor, kind, operation
id, plus issuer for non-capture kinds): the same operation id with the same
payload digest replays the stored receipt byte-for-byte (after the current
authority check) and writes nothing; a different payload is a conflict and
writes nothing. Text equality is never identity.

Outcomes are honest: an exception before ``COMMIT`` rolls back (no effect);
a ``COMMIT`` that raises leaves the outcome undetermined unless SQLite
confirms the rollback, and is reported as not durable/unknown with
``reconciliation_required`` — the caller must look the operation up, never
blindly repeat it. Refusals (denied, held, rejected, conflict) do not create
durable operation rows in I-1; durable ``held``/``unknown``/``failed``
operation states exist in the schema for later multi-transaction packages.
"""

from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Callable

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_operation_id, new_id
from prims.store import authority as auth
from prims.store import schema
from prims.store.lifecycle import Store, fmt_utc

CONFLICT_CODE = {
    "capture": "CAP_OPERATION_CONFLICT",
    "capture_correction": "CAP_OPERATION_CONFLICT",
    "manual_create": "MAN_OPERATION_CONFLICT",
    "manual_revise": "MAN_OPERATION_CONFLICT",
    "admission": "ADM_OPERATION_CONFLICT",
}
STATE_CODE = {"held": "OP_HELD", "unknown": "OP_UNKNOWN_OUTCOME", "failed_no_effect": "OP_FAILED_NO_EFFECT",
              "started": "OP_IN_PROGRESS", "effect_pending": "OP_IN_PROGRESS"}
RECEIPT_SCHEMA = {"capture": "prims.store.capture_receipt/1", "manual": "prims.store.manual_receipt/1",
                  "local": "prims.store.local_receipt/1"}


@dataclass(frozen=True)
class OperationSpec:
    kind: str
    operation_id: str
    domain_id: str
    actor_id: str
    payload: Any                     # canonical value; its digest is the operation payload digest
    payload_domain: str = "prims.store.operation_payload/1"
    issuer: str | None = "cli"
    capability: str | None = None    # default: authority.CAPABILITY_FOR_KIND[kind]
    receipt_kind: str = "local"
    deny_code: str = auth.DENY_CODE

    @property
    def payload_digest(self) -> str:
        return canonical.digest(self.payload_domain, self.payload)


@dataclass
class TxnContext:
    store: Store
    conn: sqlite3.Connection
    seq: int
    operation_pk: str
    spec: OperationSpec
    authority: auth.Authority
    now: datetime

    @property
    def now_s(self) -> str:
        return fmt_utc(self.now)

    def x(self, sql: str, *args):
        return self.conn.execute(sql, args)

    def marker(self, domain_id: str, target_kind: str, target_id: str, revision: int) -> None:
        self.x("INSERT INTO projection_marker(domain_id, target_kind, target_id, target_revision, created_seq) "
               "VALUES (?,?,?,?,?)", domain_id, target_kind, target_id, revision, self.seq)


@dataclass(frozen=True)
class OperationResult:
    receipt: dict
    replayed: bool
    operation_pk: str


def _constraint_error(exc: sqlite3.IntegrityError) -> PrimsError:
    text = str(exc)
    rule = text[6:] if text.startswith("PRIMS:") else ("FOREIGN_KEY" if "FOREIGN KEY" in text else
                                                       "UNIQUE" if "UNIQUE" in text else
                                                       "CHECK" if "CHECK" in text else "CONSTRAINT")
    return PrimsError("STORE_CONSTRAINT", "the store refused the write", rule=rule[:60])


def _validate_spec(spec: OperationSpec) -> None:
    if not is_operation_id(spec.operation_id):
        raise PrimsError("VAL_INVALID", "invalid operation id", field="operation_id")
    if (spec.kind == "capture") != (spec.issuer is None):
        raise AssertionError("DC-04: capture has no issuer; every other kind has one")
    if spec.receipt_kind not in RECEIPT_SCHEMA:
        raise AssertionError("unknown receipt kind")


def lookup(conn: sqlite3.Connection, store: Store, spec: OperationSpec):
    # The two scope indexes are partial on the kind; a bound kind parameter cannot satisfy their
    # predicate, so the literal term below is what lets the lookup use an index instead of a scan.
    partial = "o.operation_kind = 'capture'" if spec.kind == "capture" else "o.operation_kind <> 'capture'"
    return conn.execute(
        "SELECT o.operation_pk, o.payload_digest, o.operation_state, r.receipt_canonical FROM operation o "
        "LEFT JOIN receipt r USING (operation_pk) WHERE o.store_instance_id = ? AND o.lineage_id = ? "
        "AND o.domain_id = ? AND o.actor_id = ? AND o.operation_kind = ? AND o.operation_id = ? AND o.issuer IS ? "
        f"AND {partial}",
        (store.identity.store_instance_id, store.identity.lineage_id, spec.domain_id, spec.actor_id, spec.kind,
         spec.operation_id, spec.issuer)).fetchone()


def run_operation(store: Store, spec: OperationSpec, body: Callable[[TxnContext], dict]) -> OperationResult:
    """Run one operation as one transaction; ``body`` writes effect rows and returns the receipt body."""
    _validate_spec(spec)
    store.require_writable()
    conn = store.conn
    if not (is_id(spec.domain_id) and is_id(spec.actor_id)):
        raise auth.deny(spec.deny_code)
    payload_digest = spec.payload_digest
    capability = spec.capability or auth.CAPABILITY_FOR_KIND[spec.kind]
    now = store.now()
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        raise PrimsError("STORE_LOCKED", "the store database is busy") from None
    committed = False
    try:
        meta = conn.execute("SELECT s.store_instance_id, s.current_lineage_id, s.store_role, d.designation_state "
                            "FROM store_meta s JOIN writer_designation d ON d.lineage_id = s.current_lineage_id"
                            ).fetchone()
        if meta[:2] != (store.identity.store_instance_id, store.identity.lineage_id):
            raise PrimsError("STORE_WRITER_IDENTITY_CHANGED", "the store identity changed while open")
        if meta[2:] != ("primary", "active"):
            raise PrimsError("STORE_NOT_WRITABLE", "the writer designation does not admit writes", state=meta[3])
        authority = auth.authorize(conn, spec.actor_id, spec.domain_id, capability, now=now,
                                   deny_code=spec.deny_code)
        found = lookup(conn, store, spec)
        if found is not None:
            op_pk, digest, state, receipt_text = found
            if digest != payload_digest:
                raise PrimsError(CONFLICT_CODE.get(spec.kind, "OP_CONFLICT"),
                                 "the operation id was already used with a different payload",
                                 operation_kind=spec.kind)
            if state != "completed" or receipt_text is None:
                raise PrimsError(STATE_CODE.get(state, "OP_UNKNOWN_OUTCOME"), "the operation is not completed",
                                 state=state)
            conn.execute("ROLLBACK")
            return OperationResult(canonical.loads_canonical(receipt_text.encode("utf-8"), _RECEIPT_LIMITS), True,
                                   op_pk)
        op_pk = new_id("op")
        conn.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                     "committed_utc) VALUES (?,?,?,?,?,?)", (store.identity.lineage_id, spec.kind, op_pk, spec.actor_id,
                                                              authority.policy_revision, fmt_utc(now)))
        seq = conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]
        conn.execute("INSERT INTO operation VALUES (?,?,?,?,?,?,?,?,?,'started',?,?)",
                     (op_pk, store.identity.store_instance_id, store.identity.lineage_id, spec.domain_id, spec.issuer,
                      spec.actor_id, spec.kind, spec.operation_id, payload_digest, seq, seq))
        ctx = TxnContext(store, conn, seq, op_pk, spec, authority, now)
        receipt = body(ctx)
        schema_name = RECEIPT_SCHEMA[spec.receipt_kind]
        conn.execute("INSERT INTO receipt VALUES (?,?,?,?,?,?,?,?)",
                     (new_id("rcpt"), op_pk, spec.receipt_kind, schema_name, canonical.canonical_text(receipt),
                      canonical.digest(schema_name, receipt), seq, seq))
        conn.execute("INSERT INTO commit_seal VALUES (?)", (seq,))
        try:
            conn.execute("COMMIT")
            committed = True
        except sqlite3.Error:
            rolled_back = not conn.in_transaction
            if conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                    rolled_back = True
                except sqlite3.Error:
                    rolled_back = False
            # The COMMIT reported an error; the store, not the error, decides the outcome (TRA-05).
            try:
                found = lookup(conn, store, spec) if not conn.in_transaction else None
            except sqlite3.Error:
                found, rolled_back = None, False
            if found is not None and found[0] == op_pk and found[2] == "completed" and found[3] is not None:
                committed = True
                return OperationResult(receipt, False, op_pk)
            code = "CAP_NOT_DURABLE" if spec.kind in ("capture", "capture_correction") else (
                "OP_FAILED_NO_EFFECT" if rolled_back else "OP_UNKNOWN_OUTCOME")
            raise PrimsError(code, "the commit did not complete", durability="pending",
                             reconciliation_required=not rolled_back) from None
        return OperationResult(receipt, False, op_pk)
    except sqlite3.IntegrityError as exc:
        raise _constraint_error(exc) from None
    except (sqlite3.ProgrammingError, sqlite3.InterfaceError, OverflowError):
        # A request value SQLite cannot bind (non-scalar, integer beyond 64 bits) (TRA-07 / INT-09).
        raise PrimsError("VAL_INVALID", "a request value has an unsupported type or range") from None
    except sqlite3.OperationalError:
        raise PrimsError("CAP_NOT_DURABLE" if spec.kind in ("capture", "capture_correction") else "OP_FAILED_NO_EFFECT",
                         "the store could not complete the write", durability="pending") from None
    finally:
        if not committed and conn.in_transaction:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass


#: Receipts were written by this store; re-read them under store bounds, still canonical-only.
_RECEIPT_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=24, max_object_keys=4096, max_list_items=100000,
                                   max_string=20000)


def get_operation(store: Store, *, domain_id: str, actor_id: str, kind: str, operation_id: str,
                  issuer: str | None = "cli") -> dict:
    """Operation status by client scope (authorized like a replay; no write)."""
    store.require_open()
    if not is_operation_id(operation_id):
        raise PrimsError("VAL_INVALID", "invalid operation id", field="operation_id")
    if not isinstance(kind, str) or kind not in schema.OPERATION_KINDS:
        raise PrimsError("VAL_INVALID", "unknown operation kind", field="kind")
    conn = store.conn
    capability = auth.CAPABILITY_FOR_KIND.get(kind, "read")
    conn.execute("BEGIN")
    try:
        auth.authorize(conn, actor_id, domain_id, capability, now=store.now(),
                       deny_code="CAP_SCOPE_DENIED" if kind == "capture" else auth.DENY_CODE)
        spec = OperationSpec(kind, operation_id, domain_id, actor_id, None, issuer=issuer)
        found = lookup(conn, store, spec)
    finally:
        conn.execute("ROLLBACK")
    if found is None:
        return {"state": "not_found"}
    op_pk, digest, state, receipt_text = found
    out = {"state": state, "payload_digest": digest}
    if receipt_text is not None:
        out["receipt"] = canonical.loads_canonical(receipt_text.encode("utf-8"), _RECEIPT_LIMITS)
    return out


SYSTEM_TXN_KINDS = ("request", "dispatch", "ingest")


def run_system_transaction(store: Store, txn_kind: str, *, actor_id: str, domain_id: str, capability: str,
                           body: Callable[[sqlite3.Connection, int, datetime], Any]) -> Any:
    """Kernel primitive for WP02 non-operation transactions (SC §8.3 T-REQ/T-DISPATCH/T-INGEST).

    One ``BEGIN IMMEDIATE`` transaction with identity recheck, in-transaction
    ``authorize(capability)`` and a ``commit_log`` row without an operation;
    ``body(conn, seq, now)`` writes the request-path rows. WP01 provides the
    transaction boundary only; the request/dispatch/ingest procedures are WP02's.
    """
    if txn_kind not in SYSTEM_TXN_KINDS:
        raise AssertionError("not a system transaction kind")
    store.require_writable()
    conn = store.conn
    now = store.now()
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        raise PrimsError("STORE_LOCKED", "the store database is busy") from None
    committed = False
    try:
        meta = conn.execute("SELECT store_instance_id, current_lineage_id FROM store_meta").fetchone()
        if meta != (store.identity.store_instance_id, store.identity.lineage_id):
            raise PrimsError("STORE_WRITER_IDENTITY_CHANGED", "the store identity changed while open")
        authority = auth.authorize(conn, actor_id, domain_id, capability, now=now)
        conn.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                     "committed_utc) VALUES (?,?,NULL,?,?,?)", (store.identity.lineage_id, txn_kind, actor_id,
                                                                authority.policy_revision, fmt_utc(now)))
        seq = conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]
        result = body(conn, seq, now)
        conn.execute("INSERT INTO commit_seal VALUES (?)", (seq,))
        try:
            conn.execute("COMMIT")
            committed = True
        except sqlite3.Error:
            rolled_back = not conn.in_transaction
            raise PrimsError("OP_FAILED_NO_EFFECT" if rolled_back else "OP_UNKNOWN_OUTCOME",
                             "the commit did not complete", reconciliation_required=not rolled_back) from None
        return result
    except sqlite3.IntegrityError as exc:
        raise _constraint_error(exc) from None
    finally:
        if not committed and conn.in_transaction:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                pass
