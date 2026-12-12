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

Kernel transaction protocol (RP01 F-02). The kernel owns every write
transaction on a store handle: :func:`run_operation` (one registered operation
kind, see :data:`OPERATION_CONTRACTS`) and :func:`run_system_transaction`
(WP02 request/dispatch/ingest, no operation row). Each is exactly one
``BEGIN IMMEDIATE … COMMIT``; a multi-stage flow (request → dispatch → ingest
→ review → admission) is a *sequence* of such transactions, never a nested or
consumer-opened one. The kernel refuses to start while any transaction is
open on the handle (``STORE_CONSTRAINT`` rule ``NESTED_TRANSACTION``), bodies
receive a connection view that refuses transaction control (rule
``TRANSACTION_CONTROL``), and the deferred ``commit_seal`` foreign key makes a
raw ``COMMIT`` before the kernel's seal fail, so no body can commit its own
rows. Operation kinds without a contract (I-2/WP05 lifecycle kinds, genesis)
never reach the kernel; a spec may not override the contract's capability,
receipt kind or payload domain.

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
from prims.core.timeutil import parse_rfc3339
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


ReceiptProfile = schema.ReceiptProfile
RECEIPT_PROFILES = schema.RECEIPT_PROFILES
RECEIPT_SCHEMA = {kind: profile.schema for kind, profile in RECEIPT_PROFILES.items()}
OPERATION_PAYLOAD = "prims.store.operation_payload/1"
ADMISSION_OPERATION = "prims.admission.operation/1"


@dataclass(frozen=True)
class OperationContract:
    kind: str
    capability: str
    receipt_kind: str
    payload_domain: str
    source: str         # where the mapping is decided


def _contract(kind: str, receipt_kind: str, source: str, payload_domain: str = OPERATION_PAYLOAD) -> OperationContract:
    return OperationContract(kind, auth.CAPABILITY_FOR_KIND[kind], receipt_kind, payload_domain, source)


#: The operation kinds the kernel accepts (RP01 F-02). Capabilities come from
#: ``authority.CAPABILITY_FOR_KIND``; nothing here grants one. ``genesis`` runs in
#: lifecycle; intake, checkpoint, backup, restore and the lineage kinds have no
#: I-1 kernel path and are refused.
OPERATION_CONTRACTS = {c.kind: c for c in (
    _contract("capture", "capture", "DS-09 §3.3; SC §4.2", "prims.capture.request/1"),
    _contract("capture_correction", "capture", "DS-09 §3.5; SC §4.2"),
    _contract("manual_create", "manual", "SC §4.2 S2"),
    _contract("manual_revise", "manual", "SC §4.2 S2"),
    _contract("alias_add", "local", "SC §4.2 S3"),
    _contract("identifier_claim_add", "local", "SC §4.2 S3"),
    _contract("catalog_load", "local", "SC §4.2; Owner-only (RP01 F-03)"),
    _contract("actor_create", "local", "SC §4.2; Owner-only (RP01 F-03)"),
    _contract("domain_create", "local", "SC §4.2; Owner-only (RP01 F-03)"),
    _contract("policy_revise", "local", "SC §4.2"),
    _contract("grant_issue", "local", "SC §4.2"),
    _contract("grant_revoke", "local", "SC §4.2"),
    _contract("incident_resolve", "local", "SC §11"),
    _contract("route_register", "local", "SC §4.2"),
    _contract("review_edit", "local", "DS-09 §6.5; SC §8.1 T-EDIT"),
    _contract("review_reject", "local", "DS-09 §6.5; SC §8.1 T-REJECT"),
    _contract("review_reopen", "local", "DS-09 §6.5; SC §8.1 T-REOPEN"),
    _contract("review_defer", "local", "DS-09 §6.5; SC §8.1 T-DEFER"),
    _contract("review_approve", "local", "DS-09 §6.4; SC §8.1 T-APPROVE"),
    _contract("admission", "admission", "DS-10 §5.3/§5.5; SC §8.1 T-ADMIT", ADMISSION_OPERATION),
)}


@dataclass(frozen=True)
class OperationSpec:
    kind: str
    operation_id: str
    domain_id: str
    actor_id: str
    payload: Any                     # canonical value; its digest is the operation payload digest
    payload_domain: str | None = None  # default (and the only accepted value): the kind's contract
    issuer: str | None = "cli"
    capability: str | None = None    # default (and the only accepted value): the kind's contract
    receipt_kind: str | None = None  # default (and the only accepted value): the kind's contract
    deny_code: str = auth.DENY_CODE
    store_owner: bool = False        # Owner-only Store-wide administration (RP01 F-03)

    @property
    def contract(self) -> OperationContract:
        return OPERATION_CONTRACTS[self.kind]

    @property
    def payload_digest(self) -> str:
        return canonical.digest(self.payload_domain or self.contract.payload_domain, self.payload)


_TXN_CONTROL = ("BEGIN", "COMMIT", "END", "ROLLBACK", "SAVEPOINT", "RELEASE", "ATTACH", "DETACH", "VACUUM", "PRAGMA")


class KernelConnection:
    """The connection view a transaction body receives: statements only, no transaction control."""

    __slots__ = ("_conn",)

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn

    @staticmethod
    def _check(sql: str) -> None:
        head = sql.lstrip().split(None, 1)[0].upper() if sql.strip() else ""
        if head.rstrip(";") in _TXN_CONTROL:
            raise PrimsError("STORE_CONSTRAINT", "transaction control belongs to the kernel",
                             rule="TRANSACTION_CONTROL")

    def execute(self, sql: str, params=()):
        self._check(sql)
        return self._conn.execute(sql, params)

    def executemany(self, sql: str, seq_of_params):
        self._check(sql)
        return self._conn.executemany(sql, seq_of_params)

    @property
    def in_transaction(self) -> bool:
        return self._conn.in_transaction


def _begin(conn: sqlite3.Connection) -> None:
    if conn.in_transaction:  # a consumer-opened or nested transaction: the kernel never joins one
        raise PrimsError("STORE_CONSTRAINT", "a transaction is already open on this handle",
                         rule="NESTED_TRANSACTION")
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        raise PrimsError("STORE_LOCKED", "the store database is busy") from None


@dataclass
class TxnContext:
    store: Store
    raw: sqlite3.Connection
    seq: int
    operation_pk: str
    spec: OperationSpec
    authority: auth.Authority
    now: datetime
    receipt_id: str = ""

    @property
    def conn(self) -> KernelConnection:
        return KernelConnection(self.raw)

    @property
    def now_s(self) -> str:
        return fmt_utc(self.now)

    def x(self, sql: str, *args):
        KernelConnection._check(sql)
        return self.raw.execute(sql, args)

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


def _refuse(rule: str) -> PrimsError:
    return PrimsError("STORE_CONSTRAINT", "the operation is not admitted by the kernel contract", rule=rule)


def _validate_spec(spec: OperationSpec) -> OperationContract:
    if not isinstance(spec.kind, str) or spec.kind not in OPERATION_CONTRACTS:
        raise _refuse("OPERATION_UNREGISTERED")
    contract = OPERATION_CONTRACTS[spec.kind]
    if spec.capability not in (None, contract.capability):
        raise _refuse("OPERATION_CAPABILITY")
    if spec.receipt_kind not in (None, contract.receipt_kind):
        raise _refuse("OPERATION_RECEIPT_KIND")
    if spec.payload_domain not in (None, contract.payload_domain):
        raise _refuse("OPERATION_PAYLOAD_DOMAIN")
    if not is_operation_id(spec.operation_id):
        raise PrimsError("VAL_INVALID", "invalid operation id", field="operation_id")
    if (spec.kind == "capture") != (spec.issuer is None):
        raise AssertionError("DC-04: capture has no issuer; every other kind has one")
    return contract


ADMISSION_OPERATION_KEYS = ("operation_id", "scope", "proposal_id", "proposal_revision", "group_id", "group_digest")
ADMISSION_RECEIPT_KEYS = ("schema", "receipt_id", "operation_id", "scope", "proposal", "group_digest", "context_digest",
                          "authority_binding_digest", "digest_profile", "records", "relations", "source_links",
                          "unanchored_evidence", "commit_seq", "payload_digest", "committed_at")
ADMISSION_PROPOSAL_KEYS = ("proposal_id", "revision", "review_generation", "group_id", "group_key", "approval_id")


def _admission_scope(store: Store, spec: OperationSpec) -> dict:
    return {"issuer": spec.issuer, "actor": spec.actor_id, "domain_id": spec.domain_id,
            "store_instance_id": store.identity.store_instance_id, "lineage_id": store.identity.lineage_id,
            "operation_kind": spec.kind}


def _check_admission_payload(store: Store, spec: OperationSpec) -> None:
    """DS-10 §5.5: the operation payload is the admission operation, bound to this exact scope."""
    p = spec.payload
    if not isinstance(p, dict) or set(p) != set(ADMISSION_OPERATION_KEYS):
        raise PrimsError("VAL_INVALID", "the admission operation has unexpected or missing fields", field="payload")
    if p["operation_id"] != spec.operation_id or p["scope"] != _admission_scope(store, spec):
        raise PrimsError("VAL_INVALID", "the admission operation is bound to another scope", field="scope")


def _check_admission_receipt(ctx: "TxnContext", receipt: Any, payload_digest: str) -> None:
    """The receipt body binds the kernel's operation, scope, commit and payload (no unbound wire receipt)."""
    spec, profile = ctx.spec, RECEIPT_PROFILES["admission"]

    def bad(field: str) -> PrimsError:
        return PrimsError("ADM_RECEIPT_INTEGRITY", "the admission receipt does not bind its operation", field=field)
    if not isinstance(receipt, dict) or set(receipt) != set(ADMISSION_RECEIPT_KEYS):
        raise bad("$")
    checks = (("schema", profile.schema), ("receipt_id", ctx.receipt_id), ("operation_id", spec.operation_id),
              ("scope", _admission_scope(ctx.store, spec)), ("commit_seq", ctx.seq),
              ("payload_digest", payload_digest), ("digest_profile", canonical.CANONICAL_PROFILE),
              ("group_digest", spec.payload["group_digest"]))
    for field, expected in checks:
        if receipt[field] != expected or type(receipt[field]) is not type(expected):
            raise bad(field)
    prop = receipt["proposal"]
    if (not isinstance(prop, dict) or set(prop) != set(ADMISSION_PROPOSAL_KEYS)
            or (prop["proposal_id"], prop["revision"], prop["group_id"])
            != (spec.payload["proposal_id"], spec.payload["proposal_revision"], spec.payload["group_id"])):
        raise bad("proposal")
    for field in ("records", "relations", "source_links", "unanchored_evidence"):
        if not isinstance(receipt[field], list):
            raise bad(field)
    if parse_rfc3339(receipt["committed_at"], "committed_at", "ADM_RECEIPT_INTEGRITY") != ctx.now.replace(
            microsecond=ctx.now.microsecond // 1000 * 1000):
        raise bad("committed_at")


def receipt_digest(receipt_kind: str, receipt: Any) -> str:
    """The stored digest of a receipt body under its profile's digest domain (DS-10 §3.2)."""
    return canonical.digest(RECEIPT_PROFILES[receipt_kind].digest_domain, receipt)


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
    contract = _validate_spec(spec)
    store.require_writable()
    conn = store.conn
    if not (is_id(spec.domain_id) and is_id(spec.actor_id)):
        raise auth.deny(spec.deny_code)
    if contract.receipt_kind == "admission":
        _check_admission_payload(store, spec)
    payload_digest = spec.payload_digest
    capability = contract.capability
    profile = RECEIPT_PROFILES[contract.receipt_kind]
    now = store.now()
    _begin(conn)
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
        if spec.store_owner or spec.kind in auth.OWNER_ONLY_KINDS:  # before any lookup, replay or effect
            auth.authorize_owner(conn, spec.actor_id, deny_code=spec.deny_code)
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
        ctx = TxnContext(store, conn, seq, op_pk, spec, authority, now, new_id("rcpt"))
        receipt = body(ctx)
        if not conn.in_transaction:  # the body ended the kernel's transaction: nothing of it may stand
            raise PrimsError("STORE_CONSTRAINT", "transaction control belongs to the kernel",
                             rule="TRANSACTION_CONTROL")
        if profile.receipt_kind == "admission":
            _check_admission_receipt(ctx, receipt, payload_digest)
        conn.execute("INSERT INTO receipt VALUES (?,?,?,?,?,?,?,?)",
                     (ctx.receipt_id, op_pk, profile.receipt_kind, profile.schema, canonical.canonical_text(receipt),
                      receipt_digest(profile.receipt_kind, receipt), seq, seq))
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
    contract = OPERATION_CONTRACTS.get(kind)
    capability = contract.capability if contract else "read"
    if conn.in_transaction:
        raise PrimsError("STORE_CONSTRAINT", "a transaction is already open on this handle",
                         rule="NESTED_TRANSACTION")
    conn.execute("BEGIN")
    try:
        auth.authorize(conn, actor_id, domain_id, capability, now=store.now(),
                       deny_code="CAP_SCOPE_DENIED" if kind == "capture" else auth.DENY_CODE)
        if kind in auth.OWNER_ONLY_KINDS:
            auth.authorize_owner(conn, actor_id)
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


#: Capability each WP02 system transaction is authorized by (SC §8.3; DS-09 §4.3): the request owner
#: proposes, dispatch rechecks disclosure (``ai_egress`` is route-bound and WP02's), ingest stores the response.
SYSTEM_TXN_CAPABILITY = {"request": "propose", "dispatch": "propose", "ingest": "propose"}


def run_system_transaction(store: Store, txn_kind: str, *, actor_id: str, domain_id: str, capability: str,
                           body: Callable[[KernelConnection, int, datetime], Any]) -> Any:
    """Kernel primitive for WP02 non-operation transactions (SC §8.3 T-REQ/T-DISPATCH/T-INGEST).

    One ``BEGIN IMMEDIATE`` transaction with identity recheck, in-transaction
    ``authorize(capability)`` and a ``commit_log`` row without an operation;
    ``body(conn, seq, now)`` writes the request-path rows through a
    :class:`KernelConnection` (no transaction control). WP01 provides the
    transaction boundary only; the request/dispatch/ingest procedures are WP02's.
    """
    if txn_kind not in SYSTEM_TXN_KINDS:
        raise _refuse("SYSTEM_TXN_UNREGISTERED")
    if capability not in auth.CAPABILITIES:
        raise _refuse("SYSTEM_TXN_CAPABILITY")
    store.require_writable()
    conn = store.conn
    now = store.now()
    _begin(conn)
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
        result = body(KernelConnection(conn), seq, now)
        if not conn.in_transaction:
            raise PrimsError("STORE_CONSTRAINT", "transaction control belongs to the kernel",
                             rule="TRANSACTION_CONTROL")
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
