"""WP01 operation registry and entry points. The coordinator owns every transaction.
Callbacks receive a single-use effects view and return facts. Identity, authorization,
profile selection, receipt construction and outcome settlement stay in the kernel.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from types import MappingProxyType
from datetime import datetime
from typing import Any, Callable, NamedTuple

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_key, is_operation_id, new_id, require_revision
from prims.core.timeutil import parse_rfc3339
from prims.store import authority as auth
from prims.store.coordinator import KernelConnection, _transaction, _read, _session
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
RECEIPT_PROFILES = MappingProxyType(dict(schema.RECEIPT_PROFILES))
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
OPERATION_CONTRACTS = MappingProxyType({c.kind: c for c in (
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
)})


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


class TxnContext(NamedTuple):
    """Detached context. Only statement execution leases live resources."""
    conn: KernelConnection
    seq: int
    operation_pk: str
    policy_revision: int
    now: datetime
    payload: Any  # detached admission input, never the trusted bytes

    @property
    def now_s(self):
        return fmt_utc(self.now)

    def x(self, sql, *args):
        return self.conn.execute(sql, args)

    def marker(self, domain_id, target_kind, target_id, revision):
        self.x("INSERT INTO projection_marker(domain_id, target_kind, target_id, target_revision, created_seq) "
               "VALUES (?,?,?,?,?)", domain_id, target_kind, target_id, revision, self.seq)


class _Execution(NamedTuple):
    scope: tuple
    policy_revision: int
    grant_id: str
    payload: bytes
    digest: str
    operation_pk: str
    seq: int
    now: datetime
    receipt_id: str
    profile: ReceiptProfile


@dataclass(frozen=True)
class OperationResult:
    receipt: dict
    replayed: bool
    operation_pk: str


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


def _check_admission_receipt(receipt, op, receipt_id, seq, now, payload_digest):
    profile = RECEIPT_PROFILES["admission"]

    def bad(field: str) -> PrimsError:
        return PrimsError("ADM_RECEIPT_INTEGRITY", "the admission receipt does not bind its operation", field=field)
    if not isinstance(receipt, dict) or set(receipt) != set(ADMISSION_RECEIPT_KEYS):
        raise bad("$")
    checks = (("schema", profile.schema), ("receipt_id", receipt_id), ("operation_id", op["operation_id"]),
              ("scope", op["scope"]), ("commit_seq", seq), ("payload_digest", payload_digest),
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
    if parse_rfc3339(receipt["committed_at"], "committed_at", "ADM_RECEIPT_INTEGRITY") != now.replace(
            microsecond=now.microsecond // 1000 * 1000):
        raise bad("committed_at")


def receipt_digest(receipt_kind: str, receipt: Any) -> str:
    """The stored digest of a receipt body under its profile's digest domain (DS-10 §3.2)."""
    return canonical.digest(RECEIPT_PROFILES[receipt_kind].digest_domain, receipt)


_RECEIPT_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=24, max_object_keys=4096, max_list_items=100000,
                                   max_string=20000)
_ADMISSION_FACTS = {"proposal", "context_digest", "authority_binding_digest", "records", "relations",
                    "source_links", "unanchored_evidence"}
_LOCAL_FACTS = {
    "held_dispose": {"held_id", "decision"}, "route_register": {"route_id"},
    "actor_create": {"actor_id"}, "domain_create": {"created_domain_id"},
    "grant_issue": {"grant_id"}, "grant_revoke": {"revoked"},
    "catalog_load": {"catalog_version", "catalog_digest", "object_types", "relation_types"},
    "policy_revise": {"policy_revision", "grants_carried", "domain_status"},
}


def _bind(ok):
    if not ok:
        raise _refuse("RECEIPT_BINDING")


def _scope(store, spec):
    return (store.identity.store_instance_id, store.identity.lineage_id, spec.domain_id,
            spec.issuer, spec.actor_id, spec.kind, spec.operation_id)


def _assemble(conn, x, facts):
    """Kernel-only assembly. Never merge a caller's unfiltered dict into the wire object."""
    inst, lineage, domain, issuer, actor, kind, oid = x.scope
    at = fmt_utc(x.now, "milliseconds")
    profile = x.profile.receipt_kind
    if profile == "admission":
        if type(facts) is not dict or facts.keys() != _ADMISSION_FACTS:
            reserved = set(ADMISSION_RECEIPT_KEYS) - _ADMISSION_FACTS
            field = next((k for k in facts if k in reserved), "$") if type(facts) is dict else "$"
            raise PrimsError("ADM_RECEIPT_INTEGRITY", "expected admission effect facts", field=field)
        op = canonical.loads_canonical(x.payload, _RECEIPT_LIMITS)
        receipt = dict(facts, schema=x.profile.schema, receipt_id=x.receipt_id, operation_id=oid,
                       scope=op["scope"], group_digest=op["group_digest"], digest_profile=canonical.CANONICAL_PROFILE,
                       commit_seq=x.seq, payload_digest=x.digest, committed_at=at)
        _check_admission_receipt(receipt, op, x.receipt_id, x.seq, x.now, x.digest)
        return receipt

    _bind(type(facts) is dict)
    if profile == "capture":
        payload = canonical.strict_loads(x.payload, _RECEIPT_LIMITS)
        _bind(payload.get("actor") == actor and payload.get("domain_id") == domain)
        _bind(payload.get("capture_operation_id" if kind == "capture" else "operation_id") == oid)
        row = conn.execute("SELECT original_text FROM source_capture WHERE source_id=? AND revision=?",
                           (facts.get("source_id"), facts.get("revision"))).fetchone()
        _bind(row == (payload["original"]["text"],))
        fields = {"source_id", "revision"}
        if kind == "capture":
            _bind(facts.keys() == fields)
            return dict(facts, capture_operation_id=oid, outcome="committed", durability="committed",
                        payload_digest=x.digest, committed_at=at)
        _bind(facts.keys() == fields | {"base_revision"})
        _bind(facts["source_id"] == payload["source_id"] and facts["base_revision"] == payload["base_revision"])
        return dict(facts, operation_id=oid, outcome="committed", durability="committed",
                    payload_digest=x.digest, committed_at=at)

    op = {"kind": kind, "operation_id": oid}
    if profile == "manual":
        _bind(facts.keys() == {"record_id", "revision", "revision_id", "source_id", "catalog_version"})
        return dict(facts, schema=x.profile.schema, operation=op, domain_id=domain,
                    payload_digest=x.digest, committed_at=at)
    allowed = _LOCAL_FACTS.get(kind, set())
    _bind(facts.keys() == allowed or (kind == "policy_revise" and facts.keys() == {"policy_revision"}))
    receipt = dict(facts, schema=x.profile.schema, operation=op, domain_id=domain, commit_seq=x.seq, committed_at=at)
    if kind == "domain_create":
        row = conn.execute("SELECT domain_ordinal FROM domain WHERE domain_id=? AND created_seq=?",
                           (facts["created_domain_id"], x.seq)).fetchone()
        _bind(row is not None)
        conn.execute(schema.fts_table_ddl(row[0]))
    if kind == "held_dispose":
        payload = canonical.loads_canonical(x.payload, _RECEIPT_LIMITS)
        _bind(all(facts[k] == payload[k] for k in allowed) and facts["decision"] in ("discard", "fresh_capture"))
        receipt["raw_sha256"] = conn.execute("SELECT raw_sha256 FROM held_response WHERE held_id=?",
                                             (facts["held_id"],)).fetchone()[0]
    return receipt


def _validate_effect(conn, scope, pk, seq, instant, rid, digest, r):
    inst, lineage, domain, issuer, actor, kind, oid = scope
    profile = OPERATION_CONTRACTS[kind].receipt_kind if kind in OPERATION_CONTRACTS else "local"
    if kind == "genesis":
        _bind(r["schema"] == RECEIPT_PROFILES["local"].schema and
              (r["store_id"],) == conn.execute("SELECT store_id FROM store_meta").fetchone())
        _bind(r["operation"] == {"kind": kind, "operation_id": oid, "operation_pk": pk}
              and (r["domain_id"], r["actor_id"], r["store_instance_id"], r["lineage_id"],
                   r["commit_seq"], r["committed_utc"]) == (domain, actor, inst, lineage, seq, instant))
        return
    now = parse_rfc3339(instant, "committed_utc")
    if "committed_at" in r or kind in OPERATION_CONTRACTS:
        _bind(r["committed_at"] == fmt_utc(now, "milliseconds") or
              (profile == "local" and r["committed_at"] == instant))
    if profile != "local":
        _bind(r["payload_digest"] == digest)
    if profile in ("manual", "local"):
        _bind(r["operation"] == {"kind": kind, "operation_id": oid} and r["domain_id"] == domain
              and r["schema"] == RECEIPT_PROFILES[profile].schema)
    if profile in ("manual", "capture"):
        rev = r["revision"] if profile == "capture" else 1
        _bind(_is_revision(r["revision"]))
        source = conn.execute("SELECT operation_pk, domain_id, actor_id, created_seq, recorded_seq, recorded_utc, "
                              "base_revision FROM source_capture WHERE source_id=? AND revision=?",
                              (r["source_id"], rev)).fetchone()
        _bind(source is not None and source[:6] == (pk, domain, actor, seq, seq, instant))
        if profile == "manual":
            row = conn.execute("SELECT operation_pk, domain_id, actor_id, created_seq, revision_id, "
                               "validated_catalog_version, recorded_utc FROM record_revision "
                               "WHERE record_id=? AND revision=?", (r["record_id"], r["revision"])).fetchone()
            _bind(row == (pk, domain, actor, seq, r["revision_id"], r["catalog_version"], instant))
        else:
            _bind(r["durability"] == r["outcome"] == "committed")
            if kind == "capture":
                _bind(r["capture_operation_id"] == oid and rev == 1)
            else:
                _bind(r["operation_id"] == oid and _same(r["base_revision"], source[6]))
    elif profile == "admission":
        p = r["proposal"]
        op = {"operation_id": oid, "scope": dict(issuer=issuer, actor=actor, domain_id=domain,
              store_instance_id=inst, lineage_id=lineage, operation_kind=kind),
              "proposal_id": p["proposal_id"], "proposal_revision": p["revision"],
              "group_id": p["group_id"], "group_digest": r["group_digest"]}
        _bind(canonical.digest(ADMISSION_OPERATION, op) == digest)
        _check_admission_receipt(r, op, rid, seq, now, digest)
    else:
        _bind(_same(r["commit_seq"], seq))
        if kind == "policy_revise":
            _bind(_is_revision(r["policy_revision"]) and conn.execute(
                "SELECT 1 FROM domain_policy WHERE domain_id=? AND policy_revision=? AND created_seq=?",
                (domain, r["policy_revision"], seq)).fetchone())
        if kind == "held_dispose":
            _bind(r["decision"] in ("discard", "fresh_capture"))
            _bind(conn.execute("SELECT raw_sha256 FROM held_response WHERE held_id=?",
                               (r["held_id"],)).fetchone() == (r["raw_sha256"],))
        if kind in ("actor_create", "domain_create", "grant_issue", "catalog_load", "route_register"):
            table, key, field = {
                "actor_create": ("actor", "actor_id", "actor_id"),
                "domain_create": ("domain", "domain_id", "created_domain_id"),
                "grant_issue": ("grant_", "grant_id", "grant_id"),
                "catalog_load": ("catalog_version", "catalog_version", "catalog_version"),
                "route_register": ("route", "route_id", "route_id"),
            }[kind]
            _bind(conn.execute(f"SELECT 1 FROM {table} WHERE {key}=? AND created_seq=?", (r[field], seq)).fetchone())


def _stored(conn, pk):
    row = conn.execute(
        "SELECT o.store_instance_id,o.lineage_id,o.domain_id,o.issuer,o.actor_id,o.operation_kind,o.operation_id,"
        "o.payload_digest,o.operation_state,o.created_seq,o.state_seq,c.committed_utc,c.lineage_id,c.actor_id,"
        "c.txn_kind,c.operation_pk,r.receipt_id,r.receipt_kind,r.receipt_schema,r.receipt_canonical,r.receipt_digest "
        "FROM operation o JOIN receipt r USING(operation_pk) JOIN commit_log c ON c.seq=r.commit_seq "
        "JOIN commit_seal s ON c.seq=s.seq WHERE o.operation_pk=? AND o.state_seq=c.seq", (pk,)).fetchone()
    try:
        _bind(row is not None)
        scope = row[:7]
        digest, state, created, seq, instant = row[7:12]
        kind = scope[5]
        _bind(state == "completed" and row[12:16] == (scope[1], scope[4], kind, pk))
        if kind in OPERATION_CONTRACTS or kind == "genesis":
            _bind(created == seq)
        rid, profile, name, text, checksum = row[16:]
        expected = OPERATION_CONTRACTS[kind].receipt_kind if kind in OPERATION_CONTRACTS else "local"
        _bind(profile == expected and name == RECEIPT_PROFILES[profile].schema)
        receipt = canonical.loads_canonical(text.encode("utf-8"), _RECEIPT_LIMITS)
        _bind(receipt_digest(profile, receipt) == checksum)
        _validate_effect(conn, scope, pk, seq, instant, rid, digest, receipt)
        return receipt
    except (KeyError, TypeError, ValueError, PrimsError, IndexError):
        raise PrimsError("ADM_RECEIPT_INTEGRITY", "the stored receipt cannot be verified") from None


def _find(conn, scope):
    # Cover both partial unique indexes. This is deliberately only an existence probe.
    predicate = "=" if scope[5] == "capture" else "<>"
    return conn.execute(
        "SELECT 1 FROM operation WHERE store_instance_id=? AND lineage_id=? AND domain_id=? AND issuer IS ? "
        "AND actor_id=? AND operation_kind=? AND operation_id=? "
        f"AND operation_kind {predicate} 'capture'", scope).fetchone()


def _history(conn, scope):
    predicate = "=" if scope[5] == "capture" else "<>"
    return conn.execute("SELECT operation_pk,payload_digest,operation_state FROM operation "
                        "WHERE store_instance_id=? AND lineage_id=? AND domain_id=? AND issuer IS ? "
                        "AND actor_id=? AND operation_kind=? AND operation_id=? "
                        f"AND operation_kind {predicate} 'capture'", scope).fetchone()


def _historical_receipt(conn, scope, pk):
    receipt = _stored(conn, pk)
    if scope[5] == "held_dispose":
        auth.held_target(conn, scope[4], scope[2], receipt["held_id"])
    return receipt


def run_operation(store: Store, spec: OperationSpec, body: Callable[[TxnContext], dict]) -> OperationResult:
    _session(store).guard.require_idle()
    contract = _validate_spec(spec)
    if not (is_id(spec.domain_id) and is_id(spec.actor_id)):
        raise auth.deny(spec.deny_code)
    data = canonical.canonical_bytes(spec.payload)
    spec = replace(spec, payload=None)
    digest = canonical.raw_sha256(contract.payload_domain.encode("utf-8") + b"\n" + data)
    scope = _scope(store, spec)
    admission = contract.receipt_kind == "admission"
    if admission:
        _check_admission_payload(store, spec, canonical.loads_canonical(data, _RECEIPT_LIMITS))
    with _transaction(store, write=True, capture=contract.receipt_kind == "capture") as tx:
        conn, now = tx.conn, store.now()
        authority = auth.operation(conn, spec, now)
        if _find(conn, scope):
            auth.operation(conn, spec, now, historical=True)
            pk, prior, state = _history(conn, scope)
            if digest != prior:
                raise PrimsError(CONFLICT_CODE.get(spec.kind, "OP_CONFLICT"),
                                 "the operation id was already used with a different payload", operation_kind=spec.kind)
            if state != "completed":
                detail = {"reconciliation_required": True} if state == "unknown" else {}
                raise PrimsError(STATE_CODE.get(state, "OP_UNKNOWN_OUTCOME"), "the operation is not completed",
                                 state=state, **detail)
            return OperationResult(_historical_receipt(conn, scope, pk), True, pk)
        if spec.kind == "held_dispose":
            decision = canonical.loads_canonical(data, _RECEIPT_LIMITS)
            if type(decision) is not dict or not is_id(decision.get("held_id")):
                raise auth.deny()
            auth.held_target(conn, spec.actor_id, spec.domain_id, decision["held_id"])
        pk = new_id("op")
        seq = tx.start(scope[1], spec.kind, pk, authority, fmt_utc(now))
        x = _Execution(scope, authority.policy_revision, authority.grant_id, data, digest, pk, seq, now,
                       new_id("rcpt"), RECEIPT_PROFILES[contract.receipt_kind])
        conn.execute("INSERT INTO operation VALUES (?,?,?,?,?,?,?,?,?,'started',?,?)", (pk, *scope, digest, seq, seq))
        facts = tx.effects(lambda db: body(TxnContext(db, seq, pk, x.policy_revision, now,
                           canonical.loads_canonical(data, _RECEIPT_LIMITS) if admission else None)))
        receipt = _assemble(conn, x, facts)
        text = canonical.canonical_text(receipt)
        receipt = canonical.loads_canonical(text.encode("utf-8"), _RECEIPT_LIMITS)
        _validate_effect(conn, scope, pk, seq, fmt_utc(now), x.receipt_id, digest, receipt)
        profile = x.profile.receipt_kind
        conn.execute("INSERT INTO receipt VALUES (?,?,?,?,?,?,?,?)",
                     (x.receipt_id, pk, profile, x.profile.schema, text, receipt_digest(profile, receipt), seq, seq))
        tx.seal()
        return OperationResult(receipt, False, pk)


def get_operation(store: Store, *, domain_id: str, actor_id: str, kind: str, operation_id: str,
                  issuer: str | None = "cli") -> dict:
    if not is_operation_id(operation_id):
        raise PrimsError("VAL_INVALID", "invalid operation id", field="operation_id")
    if not isinstance(kind, str) or kind not in schema.OPERATION_KINDS:
        raise PrimsError("VAL_INVALID", "unknown operation kind", field="kind")
    spec = OperationSpec(kind, operation_id, domain_id, actor_id, None, issuer=issuer,
                         deny_code="CAP_SCOPE_DENIED" if kind == "capture" else auth.DENY_CODE)
    with _read(store) as conn:
        auth.operation(conn, spec, store.now(), historical=True)
        scope = _scope(store, spec)
        found = _history(conn, scope)
        if not found:
            return {"state": "not_found"}
        pk, digest, state = found
        out = {"state": state, "payload_digest": digest}
        if state == "completed":
            out["receipt"] = _historical_receipt(conn, scope, pk)
        if state == "unknown":
            out["reconciliation_required"] = True
        return out


SYSTEM_TXN_CAPABILITY = auth.SYSTEM_TXN_CAPABILITY
SYSTEM_TXN_KINDS = tuple(SYSTEM_TXN_CAPABILITY)


def run_system_transaction(store: Store, txn_kind: str, *, actor_id: str, domain_id: str,
                           body: Callable[[KernelConnection, int, datetime], Any], capability: str | None = None) -> Any:
    """WP02 adds route-bound egress and disclosure checks before dispatch. No transport here."""
    _session(store).guard.require_idle()
    if txn_kind not in SYSTEM_TXN_KINDS:
        raise _refuse("SYSTEM_TXN_UNREGISTERED")
    required = SYSTEM_TXN_CAPABILITY[txn_kind]
    if capability is not None and capability != required:
        raise _refuse("SYSTEM_TXN_CAPABILITY")
    with _transaction(store, write=True) as tx:
        now = store.now()
        authority = auth.authorize(tx.conn, actor_id, domain_id, required, now=now)
        seq = tx.start(store.identity.lineage_id, txn_kind, None, authority, fmt_utc(now))
        result = tx.effects(lambda db: body(db, seq, now))
        tx.seal()
        return result
