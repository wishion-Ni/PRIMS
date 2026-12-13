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

Kernel transaction protocol (RP01 F-02, RP02 R02-02/R02-03). The kernel owns
every write transaction on a store handle: :func:`run_operation` (one registered
operation kind, see :data:`OPERATION_CONTRACTS`) and :func:`run_system_transaction`
(WP02 request/dispatch/ingest, no operation row). Each is exactly one
``BEGIN IMMEDIATE … COMMIT``; a multi-stage flow (request → dispatch → ingest →
review → admission) is a *sequence* of such transactions, never a nested or
consumer-opened one. Ownership is structural (:mod:`prims.store.kernel_guard`):
an SQLite authorizer refuses, at statement preparation, transaction control,
connection control and writes to ``commit_log``/``commit_seal`` while a callback
runs, and ``commit_log``/``commit_seal`` writes outside the kernel. The guard's
mode is the kernel execution state, so a nested entry is refused even when a
callback managed to end the SQLite transaction. A callback receives query results
without a ``connection`` attribute; a refusal it swallows still aborts the
transaction. Operation kinds without a contract (I-2/WP05 lifecycle kinds,
genesis) never reach the kernel; a spec may not override the contract's
capability, receipt kind or payload domain, and a system transaction's capability
is fixed by its kind.

Outcomes are verified, never inferred from ``in_transaction`` (R02-03). An error
before ``COMMIT`` rolls back. When ``COMMIT`` itself raises, the kernel rolls
back what is still open and then reads the store. If its own sealed commit row is
there, the call succeeds; if the row is absent, the result is a verified no-effect
failure; if the store cannot be read, the result is ``unknown`` with
``reconciliation_required``. Nothing is retried automatically. Refusals (denied,
held, rejected, conflict) do not create durable operation rows in I-1; durable
``held``/``unknown``/``failed`` operation states exist in the schema for later
multi-transaction packages.

Historical evidence (R02-05): a stored receipt is returned again, by replay or by
:func:`get_operation`, only with the operation's capability **and** current
``read`` in the domain. The first acknowledgment of a new operation needs only
the operation's capability, so a capture-only actor still receives its capture
receipt.
"""

from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_key, is_operation_id, new_id, require_revision
from prims.core.timeutil import parse_rfc3339
from prims.store import authority as auth
from prims.store import kernel_guard as kg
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
    _contract("held_dispose", "local", "DS-09 §7.4/§9 dispose_held; DS-10 §7 (RP02 R02-09A)"),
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


class KernelRows:
    """Query results for a transaction callback: rows only, no ``connection`` to reach transaction control."""

    __slots__ = ("_cursor",)

    def __init__(self, cursor: sqlite3.Cursor) -> None:
        self._cursor = cursor

    def fetchone(self):
        return self._cursor.fetchone()

    def fetchall(self) -> list:
        return self._cursor.fetchall()

    def fetchmany(self, size: int = 1) -> list:
        return self._cursor.fetchmany(size)

    def __iter__(self):
        return iter(self._cursor)

    @property
    def rowcount(self) -> int:
        return self._cursor.rowcount

    @property
    def lastrowid(self):
        return self._cursor.lastrowid

    @property
    def description(self):
        return self._cursor.description


class KernelConnection:
    """The connection view a transaction body receives: statements only; the guard refuses control."""

    __slots__ = ("_conn", "_guard")

    def __init__(self, conn: sqlite3.Connection, guard: kg.KernelGuard) -> None:
        self._conn = conn
        self._guard = guard

    def _run(self, call, sql: str, params):
        before = self._guard.denied
        try:
            return KernelRows(call(sql, params))
        except sqlite3.DatabaseError:
            if self._guard.denied is not None and before is None:
                raise kg.refusal(self._guard.denied) from None
            raise

    def execute(self, sql: str, params=()) -> KernelRows:
        return self._run(self._conn.execute, sql, params)

    def executemany(self, sql: str, seq_of_params) -> KernelRows:
        return self._run(self._conn.executemany, sql, seq_of_params)

    @property
    def in_transaction(self) -> bool:
        return self._conn.in_transaction


def _begin(store: Store, conn: sqlite3.Connection) -> None:
    if conn.in_transaction:  # a consumer-opened transaction: the kernel never joins one
        raise PrimsError("STORE_CONSTRAINT", "a transaction is already open on this handle",
                         rule="NESTED_TRANSACTION")
    try:
        conn.execute("BEGIN IMMEDIATE")
    except sqlite3.OperationalError:
        raise PrimsError("STORE_LOCKED", "the store database is busy") from None


@dataclass
class TxnContext:
    store: Store
    _raw: sqlite3.Connection = field(repr=False)
    seq: int
    operation_pk: str
    spec: OperationSpec
    authority: auth.Authority
    now: datetime
    receipt_id: str = ""
    #: A private copy of the canonical payload snapshot the operation is bound to (mutating it changes nothing).
    payload: Any = None
    _guard: kg.KernelGuard | None = field(default=None, repr=False)

    @property
    def conn(self) -> KernelConnection:
        return KernelConnection(self._raw, self._guard)

    @property
    def now_s(self) -> str:
        return fmt_utc(self.now)

    def x(self, sql: str, *args) -> KernelRows:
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


#: The commit identity the kernel wrote (lineage, kind, operation, actor, instant); verified after COMMIT.
CommitIdentity = tuple


def _still_open(conn: sqlite3.Connection, seq: int, ident: CommitIdentity) -> bool:
    """The kernel's own commit row is still the open, unsealed, newest one (independent of ``in_transaction``)."""
    if not conn.in_transaction:
        return False
    row = conn.execute("SELECT c.lineage_id, c.txn_kind, c.operation_pk, c.actor_id, c.committed_utc, "
                       "c.seq = (SELECT max(seq) FROM commit_log), "
                       "EXISTS (SELECT 1 FROM commit_seal s WHERE s.seq = c.seq) FROM commit_log c WHERE c.seq = ?",
                       (seq,)).fetchone()
    return row is not None and tuple(row[:5]) == ident and row[5] == 1 and row[6] == 0


def _settle(conn: sqlite3.Connection, seq: int, ident: CommitIdentity) -> str:
    """After a failed or interrupted COMMIT: ``committed``, ``no_effect`` or ``unknown`` — read, not inferred."""
    try:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
    except sqlite3.Error:
        return "unknown"
    try:
        row = conn.execute("SELECT c.lineage_id, c.txn_kind, c.operation_pk, c.actor_id, c.committed_utc, "
                           "EXISTS (SELECT 1 FROM commit_seal s WHERE s.seq = c.seq) FROM commit_log c "
                           "WHERE c.seq = ?", (seq,)).fetchone()
    except sqlite3.Error:
        return "unknown"
    if row is None or tuple(row[:5]) != ident:
        return "no_effect"  # the store holds no commit of ours at this sequence
    return "committed" if row[5] else "unknown"


def _commit(conn: sqlite3.Connection, seq: int, ident: CommitIdentity, *, capture: bool) -> None:
    """COMMIT with a verified outcome; returns only when the kernel's sealed commit is durable."""
    try:
        conn.execute("COMMIT")
        return
    except sqlite3.Error:
        pass
    outcome = _settle(conn, seq, ident)
    if outcome == "committed":
        return
    code = "CAP_NOT_DURABLE" if capture else ("OP_FAILED_NO_EFFECT" if outcome == "no_effect" else "OP_UNKNOWN_OUTCOME")
    raise PrimsError(code, "the commit did not complete", durability="pending",
                     reconciliation_required=outcome == "unknown")


def _run_body(guard: kg.KernelGuard, call):
    """Run a transaction callback under the body guard; a refusal it raised or swallowed aborts the transaction."""
    with guard.body():
        try:
            result = call()
        except sqlite3.DatabaseError:
            if guard.denied is not None:
                raise kg.refusal(guard.denied) from None
            raise
    if guard.denied is not None:
        raise kg.refusal(guard.denied)
    return result


def _snapshot(spec: OperationSpec, contract: OperationContract) -> tuple[str, Any]:
    """The operation binding taken once, before any callback (R02-06): the payload digest and, for an
    admission, a private canonical copy that every later kernel check uses (callers' objects stay mutable)."""
    digest = canonical.digest(contract.payload_domain, spec.payload)
    if contract.receipt_kind != "admission":
        return digest, None
    return digest, canonical.loads_canonical(canonical.canonical_text(spec.payload).encode("utf-8"), _RECEIPT_LIMITS)


ADMISSION_OPERATION_KEYS = ("operation_id", "scope", "proposal_id", "proposal_revision", "group_id", "group_digest")
ADMISSION_RECEIPT_KEYS = ("schema", "receipt_id", "operation_id", "scope", "proposal", "group_digest", "context_digest",
                          "authority_binding_digest", "digest_profile", "records", "relations", "source_links",
                          "unanchored_evidence", "commit_seq", "payload_digest", "committed_at")
ADMISSION_PROPOSAL_KEYS = ("proposal_id", "revision", "review_generation", "group_id", "group_key", "approval_id")
_DIGEST_RE = re.compile(r"sha256:[0-9a-f]{64}")


def _same(value: Any, expected: Any) -> bool:
    """Exact equality with exact types at every level (``True`` is not ``1``; ``1`` is not ``1.0``)."""
    if type(value) is not type(expected):
        return False
    if isinstance(expected, dict):
        return value.keys() == expected.keys() and all(_same(value[k], expected[k]) for k in expected)
    if isinstance(expected, list):
        return len(value) == len(expected) and all(_same(v, e) for v, e in zip(value, expected))
    return value == expected


def _prefixed_id(value: Any, prefix: str) -> bool:
    return is_id(value) and value.split("_", 1)[0] == prefix


def _is_digest(value: Any) -> bool:
    return isinstance(value, str) and _DIGEST_RE.fullmatch(value) is not None


def _is_revision(value: Any) -> bool:
    try:
        require_revision(value, "revision")
    except PrimsError:
        return False
    return True


def _admission_scope(store: Store, spec: OperationSpec) -> dict:
    return {"issuer": spec.issuer, "actor": spec.actor_id, "domain_id": spec.domain_id,
            "store_instance_id": store.identity.store_instance_id, "lineage_id": store.identity.lineage_id,
            "operation_kind": spec.kind}


def _check_admission_payload(store: Store, spec: OperationSpec, p: Any) -> None:
    """DS-10 §5.5: the admission operation (the kernel's snapshot), exact in shape, types and scope."""
    def bad(field: str, message: str = "the admission operation is malformed") -> PrimsError:
        return PrimsError("VAL_INVALID", message, field=field)
    if not isinstance(p, dict) or set(p) != set(ADMISSION_OPERATION_KEYS):
        raise bad("payload", "the admission operation has unexpected or missing fields")
    if not _same(p["operation_id"], spec.operation_id) or not _same(p["scope"], _admission_scope(store, spec)):
        raise bad("scope", "the admission operation is bound to another scope")
    if not _prefixed_id(p["proposal_id"], "prop"):
        raise bad("proposal_id")
    if not _is_revision(p["proposal_revision"]):
        raise bad("proposal_revision")
    if not _prefixed_id(p["group_id"], "grp"):
        raise bad("group_id")
    if not _is_digest(p["group_digest"]):
        raise bad("group_digest")


def _check_admission_receipt(ctx: "TxnContext", receipt: Any, payload_digest: str, op: dict) -> None:
    """The receipt body binds the kernel's snapshot ``op``, scope, commit and payload digest exactly."""
    spec, profile = ctx.spec, RECEIPT_PROFILES["admission"]

    def bad(field: str) -> PrimsError:
        return PrimsError("ADM_RECEIPT_INTEGRITY", "the admission receipt does not bind its operation", field=field)
    if not isinstance(receipt, dict) or set(receipt) != set(ADMISSION_RECEIPT_KEYS):
        raise bad("$")
    checks = (("schema", profile.schema), ("receipt_id", ctx.receipt_id), ("operation_id", op["operation_id"]),
              ("scope", op["scope"]), ("commit_seq", ctx.seq), ("payload_digest", payload_digest),
              ("digest_profile", canonical.CANONICAL_PROFILE), ("group_digest", op["group_digest"]))
    for field, expected in checks:
        if not _same(receipt[field], expected):
            raise bad(field)
    for field in ("context_digest", "authority_binding_digest"):
        if not _is_digest(receipt[field]):
            raise bad(field)
    prop = receipt["proposal"]
    if (not isinstance(prop, dict) or set(prop) != set(ADMISSION_PROPOSAL_KEYS)
            or not _same(prop["proposal_id"], op["proposal_id"]) or not _same(prop["revision"], op["proposal_revision"])
            or not _same(prop["group_id"], op["group_id"]) or not _is_revision(prop["review_generation"])
            or not is_key(prop["group_key"]) or not _prefixed_id(prop["approval_id"], "appr")):
        raise bad("proposal")
    for field in ("records", "relations", "source_links", "unanchored_evidence"):
        if not isinstance(receipt[field], list):
            raise bad(field)
    if parse_rfc3339(receipt["committed_at"], "committed_at", "ADM_RECEIPT_INTEGRITY") != ctx.now.replace(
            microsecond=ctx.now.microsecond // 1000 * 1000):
        raise bad("committed_at")


def _check_local_receipt(ctx: "TxnContext", receipt: Any) -> None:
    """A local receipt names its own operation, domain and commit (RP02 R02-09: explicit operation binding)."""
    profile = RECEIPT_PROFILES["local"]
    expected = {"schema": profile.schema, "operation": {"kind": ctx.spec.kind, "operation_id": ctx.spec.operation_id},
                "domain_id": ctx.spec.domain_id, "commit_seq": ctx.seq}
    if not isinstance(receipt, dict) or any(k not in receipt or not _same(receipt[k], v) for k, v in expected.items()):
        raise PrimsError("STORE_CONSTRAINT", "the local receipt does not bind its operation", rule="RECEIPT_BINDING")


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


def _pre_commit_failure(conn: sqlite3.Connection, seq: int | None, ident: CommitIdentity | None, capture: bool):
    """A store error before COMMIT: verified no effect unless the store cannot be read back."""
    outcome = "no_effect" if seq is None else _settle(conn, seq, ident)
    if outcome == "committed":  # impossible without the kernel's seal; never reported as no effect
        outcome = "unknown"
    code = "CAP_NOT_DURABLE" if capture else ("OP_FAILED_NO_EFFECT" if outcome == "no_effect" else "OP_UNKNOWN_OUTCOME")
    return PrimsError(code, "the store could not complete the write", durability="pending",
                      reconciliation_required=outcome == "unknown")


def run_operation(store: Store, spec: OperationSpec, body: Callable[[TxnContext], dict]) -> OperationResult:
    """Run one operation as one transaction; ``body`` writes effect rows and returns the receipt body."""
    contract = _validate_spec(spec)
    store.require_writable()
    guard = kg.guard_of(store)
    guard.require_idle()
    conn = store.conn
    if not (is_id(spec.domain_id) and is_id(spec.actor_id)):
        raise auth.deny(spec.deny_code)
    payload_digest, op = _snapshot(spec, contract)
    if contract.receipt_kind == "admission":
        _check_admission_payload(store, spec, op)
    capability = contract.capability
    profile = RECEIPT_PROFILES[contract.receipt_kind]
    capture = spec.kind in ("capture", "capture_correction")
    now = store.now()
    seq = ident = None
    with guard.section():
        _begin(store, conn)
        done = False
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
                # Historical evidence (R02-05): the stored receipt needs current read as well.
                auth.authorize(conn, spec.actor_id, spec.domain_id, "read", now=now, deny_code=spec.deny_code)
                conn.execute("ROLLBACK")
                done = True
                return OperationResult(canonical.loads_canonical(receipt_text.encode("utf-8"), _RECEIPT_LIMITS),
                                       True, op_pk)
            op_pk = new_id("op")
            committed_utc = fmt_utc(now)
            conn.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                         "committed_utc) VALUES (?,?,?,?,?,?)", (store.identity.lineage_id, spec.kind, op_pk,
                                                                  spec.actor_id, authority.policy_revision, committed_utc))
            seq = conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]
            ident = (store.identity.lineage_id, spec.kind, op_pk, spec.actor_id, committed_utc)
            conn.execute("INSERT INTO operation VALUES (?,?,?,?,?,?,?,?,?,'started',?,?)",
                         (op_pk, store.identity.store_instance_id, store.identity.lineage_id, spec.domain_id,
                          spec.issuer, spec.actor_id, spec.kind, spec.operation_id, payload_digest, seq, seq))
            body_payload = None if op is None else canonical.loads_canonical(
                canonical.canonical_text(op).encode("utf-8"), _RECEIPT_LIMITS)
            ctx = TxnContext(store, conn, seq, op_pk, spec, authority, now, new_id("rcpt"), body_payload, guard)
            receipt = _run_body(guard, lambda: body(ctx))
            if not _still_open(conn, seq, ident):
                raise kg.refusal("TRANSACTION_CONTROL")
            if profile.receipt_kind == "admission":
                _check_admission_receipt(ctx, receipt, payload_digest, op)
            elif profile.receipt_kind == "local":
                _check_local_receipt(ctx, receipt)
            conn.execute("INSERT INTO receipt VALUES (?,?,?,?,?,?,?,?)",
                         (ctx.receipt_id, op_pk, profile.receipt_kind, profile.schema, canonical.canonical_text(receipt),
                          receipt_digest(profile.receipt_kind, receipt), seq, seq))
            conn.execute("INSERT INTO commit_seal VALUES (?)", (seq,))
            done = True
            _commit(conn, seq, ident, capture=capture)
            return OperationResult(receipt, False, op_pk)
        except sqlite3.IntegrityError as exc:
            raise _constraint_error(exc) from None
        except (sqlite3.ProgrammingError, sqlite3.InterfaceError, OverflowError):
            # A request value SQLite cannot bind (non-scalar, integer beyond 64 bits) (TRA-07 / INT-09).
            raise PrimsError("VAL_INVALID", "a request value has an unsupported type or range") from None
        except sqlite3.OperationalError:
            done = True
            raise _pre_commit_failure(conn, seq, ident, capture) from None
        finally:
            if not done and conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass


#: Receipts were written by this store; re-read them under store bounds, still canonical-only.
_RECEIPT_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=24, max_object_keys=4096, max_list_items=100000,
                                   max_string=20000)


def get_operation(store: Store, *, domain_id: str, actor_id: str, kind: str, operation_id: str,
                  issuer: str | None = "cli") -> dict:
    """Operation status by client scope: historical access, so current read plus the kind's capability."""
    store.require_open()
    if not is_operation_id(operation_id):
        raise PrimsError("VAL_INVALID", "invalid operation id", field="operation_id")
    if not isinstance(kind, str) or kind not in schema.OPERATION_KINDS:
        raise PrimsError("VAL_INVALID", "unknown operation kind", field="kind")
    kg.guard_of(store).require_idle()
    conn = store.conn
    contract = OPERATION_CONTRACTS.get(kind)
    capability = contract.capability if contract else "read"
    if conn.in_transaction:
        raise PrimsError("STORE_CONSTRAINT", "a transaction is already open on this handle",
                         rule="NESTED_TRANSACTION")
    deny_code = "CAP_SCOPE_DENIED" if kind == "capture" else auth.DENY_CODE
    now = store.now()
    conn.execute("BEGIN")
    try:
        auth.authorize(conn, actor_id, domain_id, "read", now=now, deny_code=deny_code)  # R02-05, before lookup
        auth.authorize(conn, actor_id, domain_id, capability, now=now, deny_code=deny_code)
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
#: proposes, dispatch rechecks disclosure (``ai_egress`` is route-bound and WP02's), ingest stores the
#: response. Fixed by the kind (R02-01); a caller cannot substitute another capability.
SYSTEM_TXN_CAPABILITY = {"request": "propose", "dispatch": "propose", "ingest": "propose"}


def run_system_transaction(store: Store, txn_kind: str, *, actor_id: str, domain_id: str,
                           body: Callable[[KernelConnection, int, datetime], Any], capability: str | None = None) -> Any:
    """Kernel primitive for WP02 non-operation transactions (SC §8.3 T-REQ/T-DISPATCH/T-INGEST).

    One ``BEGIN IMMEDIATE`` transaction: identity recheck, then ``authorize`` of
    the capability registered for ``txn_kind`` (``capability``, if given, must be
    exactly that one), then a ``commit_log`` row without an operation, all before
    ``body(conn, seq, now)`` writes the request-path rows through a
    :class:`KernelConnection` under the kernel guard. The outcome is verified as
    for :func:`run_operation`; an ambiguous dispatch or ingest is never retried.
    WP01 provides the transaction boundary only; the request/dispatch/ingest
    procedures, ``ai_egress`` and disclosure rechecks are WP02's.
    """
    if txn_kind not in SYSTEM_TXN_KINDS:
        raise _refuse("SYSTEM_TXN_UNREGISTERED")
    required = SYSTEM_TXN_CAPABILITY[txn_kind]
    if capability is not None and capability != required:
        raise _refuse("SYSTEM_TXN_CAPABILITY")
    store.require_writable()
    guard = kg.guard_of(store)
    guard.require_idle()
    conn = store.conn
    now = store.now()
    seq = ident = None
    with guard.section():
        _begin(store, conn)
        done = False
        try:
            meta = conn.execute("SELECT store_instance_id, current_lineage_id FROM store_meta").fetchone()
            if meta != (store.identity.store_instance_id, store.identity.lineage_id):
                raise PrimsError("STORE_WRITER_IDENTITY_CHANGED", "the store identity changed while open")
            authority = auth.authorize(conn, actor_id, domain_id, required, now=now)
            committed_utc = fmt_utc(now)
            conn.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                         "committed_utc) VALUES (?,?,NULL,?,?,?)", (store.identity.lineage_id, txn_kind, actor_id,
                                                                    authority.policy_revision, committed_utc))
            seq = conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]
            ident = (store.identity.lineage_id, txn_kind, None, actor_id, committed_utc)
            result = _run_body(guard, lambda: body(KernelConnection(conn, guard), seq, now))
            if not _still_open(conn, seq, ident):
                raise kg.refusal("TRANSACTION_CONTROL")
            conn.execute("INSERT INTO commit_seal VALUES (?)", (seq,))
            done = True
            _commit(conn, seq, ident, capture=False)
            return result
        except sqlite3.IntegrityError as exc:
            raise _constraint_error(exc) from None
        except sqlite3.OperationalError:
            done = True
            raise _pre_commit_failure(conn, seq, ident, False) from None
        finally:
            if not done and conn.in_transaction:
                try:
                    conn.execute("ROLLBACK")
                except sqlite3.Error:
                    pass
