"""WP02 request / attempt / raw-response / validation service (R1-L1-02-A01; DS-09 §4, §7, §8; DS-10 §4, §6, §7).

This module is the owning target of the ten WP02 facade delegates (``prims.service.facade`` ``_DELEGATE_TARGETS``):
``request_enrichment``, ``build_context``, ``request_proposal``, ``cancel_enrichment``, ``get_attempt``,
``store_raw_response``, ``decode_response``, ``validate_proposal``, ``get_held`` and ``dispose_held``. Each takes
the open ``Store`` handle first and uses exactly the frozen facade signature.

Design limits (synthetic L1; nothing here may exceed them)
----------------------------------------------------------
* No network, no provider, no secret, no external effect. "Delivery" is an in-process deterministic synthetic
  function registered with :func:`register_dev_fixture_transport`; it is only invoked for a route whose
  ``transport_kind`` is ``dev_fixture`` on an independently verified DEV store. This module imports no socket,
  HTTP, TLS, subprocess or OS-credential facility (a test enforces it).
* DEV-only route interpretation (Owner-approved): a persisted exact *proposed* ``dev_fixture`` route revision is
  usable with a deterministic in-process synthetic function; an approved ``dev_fixture`` route has the same
  restrictions. Route status is never promoted. Suspended or retired routes, any non-``dev_fixture`` kind
  (``https_adapter``, ``manual_bridge``), a non-DEV store, a wrong route revision/domain/scope and a missing or
  revoked ``ai_egress`` grant bound to the exact route revision all refuse. The ``ai_egress`` check is this
  module's own (``authority.authorize`` only reads route-free grants, and ``ai_egress`` grants are route-bound);
  it is made in addition to, never instead of, the ``propose`` authority the kernel enforces.
* Every durable effect is one kernel system transaction of the registered kind (``request``, ``dispatch``,
  ``ingest``); the kernel guard limits the writable tables of each kind. The guard also hides most columns of
  immutable request rows inside a transaction callback, so immutable facts are read in a prior current-authority
  read transaction and re-verified inside the callback only through the columns the guard exposes
  (attempt state, current policy/grant/route/catalog rows, latest source revision). Mutable facts are always
  rechecked inside the transaction; a concurrent change aborts and rolls back, never half-writes.

Terminal outcome matrix (frozen /7)
-----------------------------------
``not_sent`` (dispatch commit, ``prepared -> not_sent`` + outcome in the same commit): ``REQ_CONTEXT_STALE``,
``REQ_BINDING``, ``REQ_SOURCE``. ``rejected`` / ``held`` / ``committed`` (ingest commit after a separately committed
``response_received`` raw stage): see :func:`validate_proposal`. ``REC_OLD_LINEAGE`` and ``REC_ATTEMPT_NOT_FOUND``
are unbound hold reasons only. A pre-dispatch mismatch commits the ``not_sent`` state and its outcome and then
raises the matching typed code (DS-09 §4.4 request codes); the durable outcome row is the record.

Persisted diagnostics: see :mod:`prims.ai.persisted` for the exact ``group_state.codes`` representation.
"""

from __future__ import annotations

import copy
import json
from dataclasses import dataclass
from typing import Any, Callable, Mapping

from prims.ai import context as aictx
from prims.ai import persisted
from prims.ai.envelope import LocalState
from prims.ai.limits import V1_LIMITS
from prims.ai.pipeline import validate_response
from prims.ai.ports import Problem
from prims.ai.wire import ParseFailure, parse_response
from prims.ai.wire import RawResponse as WireRaw
from prims.catalog import engine as catalog_engine
from prims.core import bindings, canonical
from prims.core import contracts as C
from prims.core import pins as pinlib
from prims.core import values
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_key, new_id
from prims.core.timeutil import parse_rfc3339
from prims.store import authority as auth
from prims.store import held as held_kernel
from prims.store.coordinator import _read
from prims.store.lifecycle import Store
from prims.store.operations import run_system_transaction

#: Raw response size the attempt row can retain (``request_attempt.raw_bytes`` / ``held_response.raw_bytes`` CHECK).
RAW_RETAIN_MAX = 1 << 20
#: ``proposal_revision.payload_canonical`` CHECK bound (DS-10 §3.3 proposal payload).
PAYLOAD_MAX = 64 * 1024
CONTEXT_MAX = 1 << 20
CANDIDATE_SCAN_MAX = 5000
MATCH_CLASS = "scoped_context"  # the class reserved for the WP02 context builder (SC §12)

_BIG = canonical.Limits(max_bytes=16 * 1024 * 1024, max_depth=64, max_object_keys=100000, max_list_items=1000000,
                        max_string=10 ** 7)

PRE_DISPATCH_CODES = ("REQ_CONTEXT_STALE", "REQ_BINDING", "REQ_SOURCE")
HELD_CODES = ("REQ_BINDING", "REQ_SOURCE", "REQ_CONTEXT_STALE", "NO_REVIEWABLE_GROUP")
REJECT_CODES = ("RESP_STRUCTURE", "RESP_SCHEMA", "RESP_SOURCE_INTEGRITY", "RESP_DOMAIN")


# ===========================================================================================================
# Shared adapters (no second canonicalizer, no second catalog engine)

class _Digest:
    """The shared canonical digest port (``prims.core.canonical.digest``)."""

    @staticmethod
    def digest(domain: str, value: Any) -> str:
        return canonical.digest(domain, value)


DIGEST = _Digest()


class CatalogEnginePort:
    """``SharedCatalogValidator`` over the WP01 catalog engine and typed-value validators.

    Fail-closed where the installed catalog has no declaration (the WP01 catalog carries none for these):
    no logical (unpinned) reference is allowed, no pending participant is allowed, and no catalog slot rule is
    declared (types needing slot or actual-use semantics are gated by :mod:`prims.ai.persisted`).
    """

    label = "WP01 catalog engine adapter"

    def __init__(self, catalog: Mapping[str, Any]) -> None:
        self._catalog = catalog_engine.parse_catalog(copy.deepcopy(dict(catalog)))

    def check_object(self, catalog, type_key, attributes):
        try:
            t = self._catalog.object_type(type_key)
        except PrimsError:
            return [Problem("GROUP_SEMANTIC", "type", "unknown_type")]
        out = []
        for name, value in attributes.items():
            spec = t.attributes.get(name) if isinstance(name, str) else None
            if spec is None:
                out.append(Problem("GROUP_SEMANTIC", "attributes", "unknown_attribute"))
                continue
            try:
                values.validate_attribute(spec, value, "attributes." + name)
            except PrimsError:
                out.append(Problem("GROUP_SEMANTIC", "attributes", "attribute_kind"))
        return out

    def check_relation(self, catalog, rel_type, subject_type, object_type, qualifiers):
        try:
            r = self._catalog.relation_type(rel_type)
        except PrimsError:
            return [Problem("GROUP_SEMANTIC", "rel_type", "unknown_relation")]
        out = []
        if subject_type not in r.subject or object_type not in r.object:
            out.append(Problem("GROUP_SEMANTIC", "rel_type", "endpoint_type_not_allowed"))
        for q, allowed in r.qualifiers.items():
            if q not in qualifiers:
                if q != "unresolved_participant":  # the RD-01 declaration qualifier is optional when declared
                    out.append(Problem("GROUP_SEMANTIC", "qualifiers", "qualifier_missing"))
            elif qualifiers[q] not in allowed:
                out.append(Problem("GROUP_SEMANTIC", "qualifiers", "qualifier_value"))
        for q in qualifiers:
            if q not in r.qualifiers:
                out.append(Problem("GROUP_SEMANTIC", "qualifiers", "qualifier_not_declared"))
        if "evidence_status" not in r.qualifiers:
            out.append(Problem("GROUP_SEMANTIC", "qualifiers", "qualifier_missing"))
        return out

    def allows_logical_reference(self, catalog, rel_type, endpoint):
        return False  # no navigation declaration exists in the WP01 catalog: fail closed

    def reference_slots(self, catalog, type_key):
        return ()  # no slot declaration exists in the WP01 catalog; slot-bearing kinds are gated (OD-2)

    def qualifier_evidence_required(self, catalog, rel_type):
        try:
            r = self._catalog.relation_type(rel_type)
        except PrimsError:
            return []
        return sorted(q for q in r.qualifiers if q not in ("role", "evidence_status"))

    def allows_pending_participant(self, catalog, rel_type, endpoint):
        return False  # positive pending (RD-01C) is deferred, never claimed


# ===========================================================================================================
# DEV fixture transport (deterministic, in-process, synthetic; the only "delivery" this module can make)

class DevFixtureTimeout(Exception):
    """Raised by a fixture function to model a delivery timeout (the attempt becomes ``timeout``)."""


_FIXTURES: dict[tuple[str, str], Callable[[dict], Any]] = {}
_OUTBOX: dict[tuple[str, str], bytes] = {}


def register_dev_fixture_transport(store: Store, route_id: str, function: Callable[[dict], Any]) -> None:
    """Register the deterministic synthetic function for one ``dev_fixture`` route of this store.

    ``function(delivery)`` receives ``{"request_id", "attempt_id", "domain_id", "context"}`` (a deep copy) and returns
    response ``bytes`` (kept for :func:`take_dev_fixture_response`), ``None`` (no response yet) or raises
    :class:`DevFixtureTimeout` (attempt ``timeout``) or any other exception (attempt ``unknown``).
    """
    if not callable(function) or not is_id(route_id):
        raise PrimsError("VAL_INVALID", "a fixture function and a route id are required", field="function")
    _FIXTURES[(store.identity.store_instance_id, route_id)] = function


def unregister_dev_fixture_transport(store: Store, route_id: str) -> None:
    _FIXTURES.pop((store.identity.store_instance_id, route_id), None)


def take_dev_fixture_response(store: Store, attempt_id: str) -> bytes | None:
    """The bytes a fixture function produced for ``attempt_id`` (handed over once, to be stored by the caller)."""
    return _OUTBOX.pop((store.identity.store_instance_id, attempt_id), None)


# ===========================================================================================================
# Small helpers

class _Retry(Exception):
    """A fact read before the write transaction changed inside it: roll back and re-read (never half-write)."""


def _exact(value: Any, typed: Any, what: str = "request") -> dict:
    if not isinstance(value, dict) or set(value) != set(typed.__annotations__):
        raise PrimsError("VAL_INVALID", f"the {what} has unexpected or missing fields", field="$")
    return value


def _id_field(value: Any, field: str) -> str:
    if not is_id(value):
        raise PrimsError("VAL_INVALID", "invalid identifier", field=field)
    return value


def _jtext(text: Any) -> Any:
    return canonical.strict_loads(text.encode("utf-8") if isinstance(text, str) else text, _BIG)


def _authorize(conn, actor: Any, domain_id: Any, now, *caps: str) -> None:
    for cap in caps:
        auth.authorize(conn, actor, domain_id, cap, now=now)


@dataclass(frozen=True)
class _Request:
    request_id: str
    domain_id: str
    source_id: str
    source_revision: int
    route_id: str
    route_revision: int
    catalog_version: str
    requested_by: str
    text_sha256: str
    catalog_digest: str
    context_digest: str
    authority_binding_digest: str
    store_instance_id: str
    lineage_id: str
    recipient: str | None
    policy_revision: str
    prompt_template_version: str
    disclosure_scope: list


_REQUEST_COLS = ("request_id, domain_id, source_id, source_revision, route_id, route_revision, catalog_version, "
                 "requested_by, text_sha256, catalog_digest, context_digest, authority_binding_digest, "
                 "store_instance_id, lineage_id, recipient, policy_revision, prompt_template_version, "
                 "disclosure_scope")


@dataclass(frozen=True)
class _Attempt:
    attempt_id: str
    state: str
    dispatch_digest: str | None
    raw_sha256: str | None
    raw_bytes: bytes | None
    store_instance_id: str
    lineage_id: str


@dataclass(frozen=True)
class _Bundle:
    request: _Request
    attempt: _Attempt
    context_text: str
    outcome: tuple | None  # (attempt_id, outcome, error_code, held_id)


def _load_request(conn, domain_id: str, request_id: str) -> _Request | None:
    row = conn.execute(f"SELECT {_REQUEST_COLS} FROM proposal_request WHERE request_id = ? AND domain_id = ?",
                       (request_id, domain_id)).fetchone()
    if row is None:
        return None
    row = list(row)
    row[17] = json.loads(row[17])
    return _Request(*row)


def _load_bundle(conn, domain_id: str, request_id: str) -> _Bundle | None:
    req = _load_request(conn, domain_id, request_id)
    if req is None:
        return None
    att = conn.execute("SELECT attempt_id, attempt_state, dispatch_authority_digest, raw_sha256, raw_bytes, "
                       "store_instance_id, lineage_id FROM request_attempt WHERE request_id = ?",
                       (request_id,)).fetchone()
    ctx = conn.execute("SELECT context_canonical FROM request_context WHERE request_id = ?",
                       (request_id,)).fetchone()
    if att is None or ctx is None:
        return None
    out = conn.execute("SELECT attempt_id, outcome, error_code, held_id FROM request_outcome WHERE request_id = ?",
                       (request_id,)).fetchone()
    return _Bundle(req, _Attempt(*att), ctx[0], tuple(out) if out else None)


def _bundle_by_attempt(conn, domain_id: str, attempt_id: str) -> _Bundle | None:
    if not is_id(attempt_id):
        return None
    row = conn.execute("SELECT a.request_id FROM request_attempt a JOIN proposal_request r ON r.request_id = "
                       "a.request_id WHERE a.attempt_id = ? AND r.domain_id = ?", (attempt_id, domain_id)).fetchone()
    return _load_bundle(conn, domain_id, row[0]) if row else None


def _verified_context(b: _Bundle) -> dict:
    """The exact persisted disclosed context, re-verified against the stored digest (no silent repair)."""
    try:
        ctx = _jtext(b.context_text)
        if canonical.canonical_text(ctx) != b.context_text \
                or canonical.digest(aictx.CONTEXT_DOMAIN, ctx) != b.request.context_digest:
            raise ValueError
    except (PrimsError, ValueError):
        raise PrimsError("REQ_BINDING", "the stored context does not match its digest", rule="context_digest") \
            from None
    return ctx


# ===========================================================================================================
# Authority: route interpretation, ai_egress, staleness (read-only; usable on a read connection or in a callback)

@dataclass(frozen=True)
class _Route:
    route_id: str
    revision: int
    transport_kind: str
    recipient: str | None
    prompt_template_version: str
    scope: list
    status: str


def _read_route(db, route_id: str, revision: int | None = None) -> _Route | None:
    if revision is None:
        row = db.execute("SELECT route_revision, transport_kind, recipient, prompt_template_version, "
                         "disclosure_scope FROM route WHERE route_id = ? ORDER BY route_revision DESC LIMIT 1",
                         (route_id,)).fetchone()
    else:
        row = db.execute("SELECT route_revision, transport_kind, recipient, prompt_template_version, "
                         "disclosure_scope FROM route WHERE route_id = ? AND route_revision = ?",
                         (route_id, revision)).fetchone()
    if row is None:
        return None
    st = db.execute("SELECT status FROM route_status WHERE route_id = ? AND route_revision = ?",
                    (route_id, row[0])).fetchone()
    return _Route(route_id, row[0], row[1], row[2], row[3], json.loads(row[4]), st[0] if st else "proposed")


def _not_sendable(rule: str) -> PrimsError:
    return PrimsError("REQ_NOT_SENDABLE", "the route cannot be used for this request", rule=rule)


def _check_route_usable(db, store: Store, route: _Route) -> None:
    """DEV-only route interpretation. Nothing is promoted; nothing external is ever used."""
    meta = db.execute("SELECT dev_profile FROM store_meta").fetchone()
    if not (store.identity.dev_profile and meta is not None and meta[0] == 1):
        raise _not_sendable("store_not_dev")
    if route.transport_kind != "dev_fixture":
        raise _not_sendable("route_not_dev_fixture")
    if route.status not in ("proposed", "approved"):
        raise _not_sendable("route_status")


def _require_egress(db, domain_id: str, actor_id: str, route: _Route, now, *, clock_conn=None) -> int:
    """Current ``ai_egress`` authority bound to the exact route revision; returns the current policy revision.

    Uniform denial otherwise (no detail about which condition failed). ``clock_conn`` (a read connection) lets a
    caller outside a transaction callback apply the clock-trust hold for time-bounded authority.
    """
    dom = db.execute(
        "SELECT d.domain_status, d.current_policy_revision, p.offline_rule, p.valid_from_utc, p.valid_to_utc "
        "FROM domain d JOIN domain_policy p ON p.domain_id = d.domain_id AND p.policy_revision = "
        "d.current_policy_revision WHERE d.domain_id = ?", (domain_id,)).fetchone()
    if dom is None or dom[0] != "active" or dom[2] != "durable_local":
        raise auth.deny()
    policy_revision = dom[1]
    grant = db.execute(
        "SELECT grant_id, valid_to_utc FROM grant_ WHERE domain_id = ? AND grantee_actor_id = ? AND "
        "capability = 'ai_egress' AND grant_status = 'active' AND route_id = ? AND route_revision = ? AND "
        "policy_revision = ?", (domain_id, actor_id, route.route_id, route.revision, policy_revision)).fetchone()
    if grant is None:
        raise auth.deny()
    bounded = dom[4] is not None or grant[1] is not None
    if clock_conn is not None and bounded and not auth.clock_trusted(clock_conn, now):
        raise PrimsError("OP_HELD", "the host clock is behind committed history", stage="clock")
    if parse_rfc3339(dom[3], "valid_from") > now or (dom[4] is not None and parse_rfc3339(dom[4], "bound") <= now) \
            or (grant[1] is not None and parse_rfc3339(grant[1], "bound") <= now):
        raise auth.deny()
    return policy_revision


def _authority_metadata(req_id: str, instance: str, lineage: str, domain_id: str, route_id: str,
                        recipient: str | None, policy_revision: str, template: str, scope: list) -> dict:
    return {"request_id": req_id, "store_instance_id": instance, "lineage_id": lineage, "domain_id": domain_id,
            "route_id": route_id, "recipient": recipient, "policy_revision": policy_revision,
            "prompt_template_version": template, "disclosure_scope": list(scope)}


def _staleness(db, req: _Request) -> str | None:
    """``REQ_CONTEXT_STALE`` if the capture was revised after the request or the catalog version/digest is no
    longer the current one (DS-09 §7.2); ``None`` otherwise. Reads only guard-visible columns."""
    latest = db.execute("SELECT max(revision) FROM source_capture WHERE domain_id = ? AND source_id = ?",
                        (req.domain_id, req.source_id)).fetchone()[0]
    if latest is None or latest > req.source_revision:
        return "REQ_CONTEXT_STALE"
    row = db.execute("SELECT catalog_digest, status FROM catalog_version WHERE catalog_version = ?",
                     (req.catalog_version,)).fetchone()
    cur = db.execute("SELECT catalog_version FROM catalog_version WHERE status = 'active' "
                     "ORDER BY created_seq DESC LIMIT 1").fetchone()
    if row is None or row[0] != req.catalog_digest or row[1] != "active" or cur is None \
            or cur[0] != req.catalog_version:
        return "REQ_CONTEXT_STALE"
    return None


# ===========================================================================================================
# request_enrichment (T-REQ) and build_context

def _clock_profile(row_status: str, captured_at: str | None) -> aictx.CaptureClockProfile:
    trust = {"device_clock": aictx.CLOCK_TRUSTED, "suspect": aictx.CLOCK_SUSPECT,
             "user_stated": aictx.CLOCK_USER_STATED}.get(row_status, aictx.CLOCK_UNKNOWN)
    return aictx.CaptureClockProfile(captured_at, trust)


def _candidate_snapshot(conn, domain_id: str, text: str, catalog: catalog_engine.Catalog) -> list[dict]:
    """The authorized candidate snapshot: current admitted record revisions of this domain whose label or
    active alias occurs exactly (unfolded) in the source text and whose type the catalog declares."""
    rows = conn.execute(
        "SELECT r.record_id, r.type_key, r.current_revision, v.label FROM record r JOIN record_revision v ON "
        "v.record_id = r.record_id AND v.revision = r.current_revision WHERE r.domain_id = ? AND "
        "v.record_status = 'admitted' ORDER BY r.record_id LIMIT ?", (domain_id, CANDIDATE_SCAN_MAX + 1)).fetchall()
    if len(rows) > CANDIDATE_SCAN_MAX:
        raise PrimsError("REQ_BINDING", "the candidate scan exceeds its bound", rule="candidate_scan_too_large")
    out = []
    for record_id, type_key, revision, label in rows:
        if type_key not in catalog.object_types:
            continue
        aliases = sorted(a for (a,) in conn.execute(
            "SELECT alias_text FROM record_alias WHERE record_id = ? AND alias_status = 'active'", (record_id,)))
        if any(n and n in text for n in [label, *aliases]):
            out.append({"object_id": record_id, "revision": revision, "type": type_key, "label": label,
                        "aliases": aliases})
    return out


@dataclass(frozen=True)
class _Prepared:
    request_id: str
    source_id: str
    source_revision: int
    route: _Route
    catalog: catalog_engine.Catalog
    snapshot: aictx.ContextSnapshot
    context_text: str
    candidates: list
    policy_revision: int
    authority_digest: str
    instance: str
    lineage: str
    text_sha256: str


def _prepare_request(conn, store: Store, r: dict, now) -> _Prepared:
    source_id = _id_field(r["source_id"], "source_id")
    route_id = _id_field(r["route_id"], "route_id")
    rev = r["source_revision"]
    if isinstance(rev, bool) or not isinstance(rev, int) or rev < 1:
        raise PrimsError("VAL_INVALID", "invalid source revision", field="source_revision")
    recipient, template, scope = r["recipient"], r["prompt_template_version"], r["disclosure_scope"]
    if recipient is not None and (not isinstance(recipient, str) or not recipient or len(recipient) > 400):
        raise PrimsError("VAL_INVALID", "invalid recipient", field="recipient")
    if not isinstance(template, str) or not template or len(template) > 200:
        raise PrimsError("VAL_INVALID", "invalid prompt template version", field="prompt_template_version")
    if not isinstance(scope, list) or not all(isinstance(p, str) and p for p in scope) or len(set(scope)) != len(scope):
        raise PrimsError("VAL_INVALID", "invalid disclosure scope", field="disclosure_scope")
    domain_id = r["domain_id"]
    src = conn.execute("SELECT original_text, text_sha256, captured_at, clock_status FROM source_capture WHERE "
                       "domain_id = ? AND source_id = ? AND revision = ?", (domain_id, source_id, rev)).fetchone()
    if src is None:
        raise auth.deny()
    route = _read_route(conn, route_id)
    if route is None:
        raise auth.deny()
    _check_route_usable(conn, store, route)
    policy_revision = _require_egress(conn, domain_id, r["actor"], route, now, clock_conn=conn)
    if route.recipient != recipient or route.prompt_template_version != template or route.scope != scope:
        raise PrimsError("REQ_BINDING", "the request does not match the route revision", rule="route_binding")
    versions = catalog_engine.active_versions(conn)
    if len(versions) < 1:
        raise PrimsError("REQ_BINDING", "no active catalog is installed", rule="catalog_unavailable")
    catalog = catalog_engine.load(conn, versions[-1])
    candidates = _candidate_snapshot(conn, domain_id, src[0], catalog)
    request_id = new_id("req")
    try:
        snapshot = aictx.build_context(aictx.ContextInputs(
            request_id, domain_id, copy.deepcopy(dict(catalog.canonical_value)), source_id, rev, src[0],
            _clock_profile(src[3], src[2]), candidates), DIGEST)
    except aictx.ContextBuildError as exc:  # context_invalid: a local precondition, no request rows
        raise PrimsError("REQ_BINDING", "the request context cannot be built", rule=exc.reason) from None
    if list(snapshot.disclosure_scope) != scope:
        raise PrimsError("REQ_BINDING", "the disclosure scope is not the disclosed field inventory",
                         rule="disclosure_scope")
    text = canonical.canonical_text(snapshot.context)
    if len(text.encode("utf-8")) > CONTEXT_MAX:
        raise PrimsError("REQ_BINDING", "the context is too large", rule="context_too_large")
    ident = store.identity
    meta = _authority_metadata(request_id, ident.store_instance_id, ident.lineage_id, domain_id, route.route_id,
                               route.recipient, str(policy_revision), route.prompt_template_version, scope)
    digest = bindings.authority_digest(meta)
    local = aictx.LocalAuthority(request_id, ident.store_instance_id, ident.lineage_id, domain_id, route.route_id,
                                 route.recipient, str(policy_revision), route.prompt_template_version)
    if aictx.authority_binding_digest(local, snapshot, DIGEST) != digest:
        raise PrimsError("REQ_BINDING", "the authority digests disagree", rule="authority_digest")
    return _Prepared(request_id, source_id, rev, route, catalog, snapshot, text, candidates, policy_revision,
                     digest, ident.store_instance_id, ident.lineage_id, src[1])


def request_enrichment(store: Store, request: C.EnrichmentRequest) -> C.AttemptAck:
    """Persist exact request + context + candidate snapshot + attempt ``prepared`` atomically (T-REQ)."""
    r = _exact(request, C.EnrichmentRequest)
    now = store.now()
    with _read(store) as conn:
        _authorize(conn, r["actor"], r["domain_id"], now, "propose", "read")
        p = _prepare_request(conn, store, r, now)
    attempt_id = new_id("att")
    domain_id, actor = r["domain_id"], r["actor"]
    scope_text = canonical.canonical_text(list(p.snapshot.disclosure_scope))
    context_digest = p.snapshot.context_digest

    def body(db, seq, at):
        policy = _require_egress(db, domain_id, actor, p.route, at)
        route = _read_route(db, p.route.route_id)
        cur = db.execute("SELECT catalog_version FROM catalog_version WHERE status = 'active' "
                         "ORDER BY created_seq DESC LIMIT 1").fetchone()
        if policy != p.policy_revision or route is None or route.revision != p.route.revision \
                or cur is None or cur[0] != p.catalog.version:
            raise PrimsError("REQ_BINDING", "the request bindings changed before the write", rule="stale_binding")
        _check_route_usable(db, store, route)
        db.execute(
            f"INSERT INTO proposal_request ({_REQUEST_COLS}, created_seq) VALUES "
            "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (p.request_id, domain_id, p.source_id, p.source_revision, p.route.route_id, p.route.revision,
             p.catalog.version, actor, p.text_sha256, p.catalog.digest, context_digest, p.authority_digest,
             p.instance, p.lineage, p.route.recipient, str(policy), p.route.prompt_template_version, scope_text,
             seq))
        for c in p.candidates:
            db.execute("INSERT INTO request_candidate VALUES (?,?,?,?,?,?)",
                       (p.request_id, c["object_id"], c["revision"], domain_id, MATCH_CLASS, seq))
        db.execute("INSERT INTO request_context VALUES (?,?,?,?)", (p.request_id, p.context_text, context_digest, seq))
        db.execute("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                   (attempt_id, p.request_id, p.instance, p.lineage, seq, seq))

    run_system_transaction(store, "request", actor_id=actor, domain_id=domain_id, body=body)
    return {"request_id": p.request_id, "attempt_id": attempt_id, "attempt_state": "prepared",
            "context_digest": context_digest, "authority_binding_digest": p.authority_digest,
            "store_instance_id": p.instance, "lineage_id": p.lineage}


def build_context(store: Store, request: C.ContextRequest) -> C.ContextSnapshot:
    """The exact persisted disclosed context of the request, re-verified against its stored digest.

    The context is a function of the pinned source revision, the authorized candidate pairs and the catalog at
    request time. It is returned as persisted (candidate labels/aliases are not revision-scoped, so a rebuild
    could differ); ``same pins -> same context digest`` is therefore exact by construction.
    """
    r = _exact(request, C.ContextRequest)
    now = store.now()
    with _read(store) as conn:
        _authorize(conn, r["actor"], r["domain_id"], now, "propose", "read")
        request_id = r["request_id"]
        b = _load_bundle(conn, r["domain_id"], request_id) if is_id(request_id) else None
        if b is None:
            raise PrimsError("REQ_NOT_FOUND_OR_DENIED", "not found or not authorized")
        return _verified_context(b)


# ===========================================================================================================
# request_proposal (T-DISPATCH), cancel_enrichment, get_attempt

def _ack(b: _Bundle, state: str) -> dict:
    return {"request_id": b.request.request_id, "attempt_id": b.attempt.attempt_id, "attempt_state": state,
            "context_digest": b.request.context_digest,
            "authority_binding_digest": b.request.authority_binding_digest,
            "store_instance_id": b.request.store_instance_id, "lineage_id": b.request.lineage_id}


def _not_found() -> PrimsError:
    return PrimsError("REQ_NOT_FOUND_OR_DENIED", "not found or not authorized")


def _state_refusal(state: str) -> PrimsError:
    """An attempt that is no longer ``prepared`` / matched is inert: typed refusal, no write."""
    if state == "response_received":
        return PrimsError("REQ_ALREADY_RESPONDED", "the attempt already holds a response", state=state)
    if state in ("timeout", "unknown"):
        return PrimsError("REQ_ATTEMPT_UNKNOWN", "the attempt outcome is unknown; a new request is required",
                          state=state)
    return PrimsError("REQ_NOT_SENDABLE", "the attempt can no longer be sent", state=state)


def _predispatch_decision(db, store: Store, b: _Bundle, ctx: dict, now) -> tuple[str, str | None, str | None]:
    """``("dispatch", None, digest)`` or ``("not_sent", code, None)``; raises (no write) for authority/route faults.

    Ordering follows I-04: binding, then source, then staleness. Everything is recomputed from current state:
    the route revision and its status, the exact ``ai_egress`` authority, the current policy revision, the
    disclosed-field inventory and the context/authority digests.
    """
    req = b.request
    route = _read_route(db, req.route_id, req.route_revision)
    if route is None:
        raise auth.deny()
    _check_route_usable(db, store, route)
    policy = _require_egress(db, req.domain_id, req.requested_by, route, now)
    latest = _read_route(db, req.route_id)
    scope = aictx.derive_disclosure_scope(ctx)
    meta = _authority_metadata(req.request_id, req.store_instance_id, req.lineage_id, req.domain_id, route.route_id,
                               route.recipient, str(policy), route.prompt_template_version, route.scope)
    digest = bindings.authority_digest(meta)
    if latest is None or latest.revision != route.revision or digest != req.authority_binding_digest \
            or list(scope) != route.scope or list(scope) != req.disclosure_scope \
            or canonical.digest(aictx.CONTEXT_DOMAIN, ctx) != req.context_digest \
            or route.recipient != req.recipient or route.prompt_template_version != req.prompt_template_version \
            or ctx.get("domain_id") != req.domain_id or ctx.get("request_id") != req.request_id:
        return "not_sent", "REQ_BINDING", None
    src = ctx.get("source", {})
    if src.get("source_id") != req.source_id or src.get("revision") != req.source_revision \
            or src.get("text_sha256") != req.text_sha256:
        return "not_sent", "REQ_SOURCE", None
    if _staleness(db, req) is not None:
        return "not_sent", "REQ_CONTEXT_STALE", None
    return "dispatch", None, digest


def request_proposal(store: Store, request: C.ProposalRequest) -> C.AttemptAck:
    """Commit ``prepared -> dispatched`` (or ``not_sent`` + outcome) and only then deliver in-process (T-DISPATCH)."""
    r = _exact(request, C.ProposalRequest)
    now = store.now()
    with _read(store) as conn:
        _authorize(conn, r["actor"], r["domain_id"], now, "propose")
        b = _bundle_by_attempt(conn, r["domain_id"], r["attempt_id"]) if is_id(r["request_id"]) else None
        if b is None or b.request.request_id != r["request_id"] or b.request.requested_by != r["actor"]:
            raise _not_found()  # egress authority is the requester's: only the requester can send the attempt
        if b.attempt.state != "prepared" or b.outcome is not None:
            raise _state_refusal(b.attempt.state)
        ctx = _verified_context(b)
        route = _read_route(conn, b.request.route_id, b.request.route_revision)
        if route is None:
            raise auth.deny()
        _check_route_usable(conn, store, route)
        _require_egress(conn, b.request.domain_id, b.request.requested_by, route, now, clock_conn=conn)
        fn = _FIXTURES.get((store.identity.store_instance_id, route.route_id))
        if fn is None:
            raise _not_sendable("no_dev_fixture_transport")
    actor, domain_id = r["actor"], r["domain_id"]
    ident = store.identity

    def body(db, seq, at):
        st = db.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ? AND request_id = ?",
                        (b.attempt.attempt_id, b.request.request_id)).fetchone()
        if st is None or st[0] != "prepared":
            raise _Retry
        action, code, digest = _predispatch_decision(db, store, b, ctx, at)
        if action == "dispatch":
            res = db.execute("UPDATE request_attempt SET attempt_state = 'dispatched', dispatch_authority_digest = ?, "
                             "state_seq = ? WHERE attempt_id = ? AND attempt_state = 'prepared'",
                             (digest, seq, b.attempt.attempt_id))
            if res.rowcount != 1:
                raise _Retry
            return "dispatched", None
        db.execute("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? WHERE attempt_id = ? "
                   "AND attempt_state = 'prepared'", (seq, b.attempt.attempt_id))
        db.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, lineage_id, "
                   "outcome, error_code, held_id, created_seq) VALUES (?,?,?,?,?,'not_sent',?,NULL,?)",
                   (b.request.request_id, b.attempt.attempt_id, b.request.domain_id, ident.store_instance_id,
                    ident.lineage_id, code, seq))
        return "not_sent", code

    try:
        state, code = run_system_transaction(store, "dispatch", actor_id=actor, domain_id=domain_id, body=body)
    except _Retry:
        raise PrimsError("REQ_NOT_SENDABLE", "the attempt changed during dispatch", state="changed") from None
    if state == "not_sent":
        raise PrimsError(code, "the request was not sent; a new request is required", state="not_sent")
    # The attempt is durably ``dispatched``; only now does the synthetic in-process delivery run.
    final = "dispatched"
    delivery = {"request_id": b.request.request_id, "attempt_id": b.attempt.attempt_id,
                "domain_id": b.request.domain_id, "context": copy.deepcopy(ctx)}
    try:
        produced = fn(delivery)
    except DevFixtureTimeout:
        final = "timeout"
    except Exception:  # noqa: BLE001 - an unknown outcome is never retried automatically
        final = "unknown"
    else:
        if isinstance(produced, (bytes, bytearray)):
            _OUTBOX[(ident.store_instance_id, b.attempt.attempt_id)] = bytes(produced)
        elif produced is not None:
            final = "unknown"
    if final != "dispatched":
        _mark_attempt(store, actor, domain_id, b.attempt.attempt_id, final)
    return _ack(b, final)


def _mark_attempt(store: Store, actor: str, domain_id: str, attempt_id: str, state: str) -> None:
    def body(db, seq, at):
        res = db.execute("UPDATE request_attempt SET attempt_state = ?, state_seq = ? WHERE attempt_id = ? AND "
                         "attempt_state = 'dispatched'", (state, seq, attempt_id))
        if res.rowcount != 1:
            raise _Retry
    try:
        run_system_transaction(store, "dispatch", actor_id=actor, domain_id=domain_id, body=body)
    except _Retry:
        pass  # a response arrived first: the attempt is already past ``dispatched``


def cancel_enrichment(store: Store, *, actor: Any, domain_id: Any, attempt_id: Any) -> C.CancelAck:
    """``prepared -> cancelled``; idempotent on a cancelled attempt; any other state is inert and refused."""
    now = store.now()
    with _read(store) as conn:
        _authorize(conn, actor, domain_id, now, "propose")
        b = _bundle_by_attempt(conn, domain_id, attempt_id)
        if b is None:
            raise _not_found()
    state = b.attempt.state
    if state == "cancelled":
        return {"attempt_id": b.attempt.attempt_id, "attempt_state": "cancelled"}
    if state != "prepared":
        raise _state_refusal(state)

    def body(db, seq, at):
        res = db.execute("UPDATE request_attempt SET attempt_state = 'cancelled', state_seq = ? WHERE "
                         "attempt_id = ? AND attempt_state = 'prepared'", (seq, b.attempt.attempt_id))
        if res.rowcount != 1:
            raise _Retry

    try:
        run_system_transaction(store, "dispatch", actor_id=actor, domain_id=domain_id, body=body)
    except _Retry:
        with _read(store) as conn:
            again = _bundle_by_attempt(conn, domain_id, attempt_id)
        if again is not None and again.attempt.state == "cancelled":
            return {"attempt_id": b.attempt.attempt_id, "attempt_state": "cancelled"}
        raise _state_refusal(again.attempt.state if again else "unknown") from None
    return {"attempt_id": b.attempt.attempt_id, "attempt_state": "cancelled"}


def get_attempt(store: Store, *, actor: Any, domain_id: Any, attempt_id: Any) -> C.AttemptView:
    now = store.now()
    with _read(store) as conn:
        _authorize(conn, actor, domain_id, now, "propose")
        b = _bundle_by_attempt(conn, domain_id, attempt_id)
        if b is None:
            raise _not_found()
    return {"request_id": b.request.request_id, "attempt_id": b.attempt.attempt_id,
            "attempt_state": b.attempt.state, "pending_reason": None,
            "context_digest": b.request.context_digest,
            "authority_binding_digest": b.request.authority_binding_digest,
            "store_instance_id": b.attempt.store_instance_id, "lineage_id": b.attempt.lineage_id}


# ===========================================================================================================
# store_raw_response (separate authorized reception stage) and decode_response

def _insert_held(db, seq: int, *, claimed: str | None, reason: str, requested: str | None, current: str,
                 raw: bytes, raw_sha256: str) -> str:
    held_id = new_id("held")
    db.execute("INSERT INTO held_response VALUES (?,?,?,?,?,?,?,?)",
               (held_id, claimed, reason, requested, current, raw_sha256, raw, seq))
    return held_id


def store_raw_response(store: Store, response: C.RawResponse) -> C.ResponseAck:
    """Match by request/attempt identity only (never content) and retain the raw bytes once.

    * matched and ``dispatched``: persist the bytes and digest, attempt ``response_received``, no verdict;
    * foreign/old lineage or an attempt that was never sent: a durable *unbound-by-fabrication* hold before any
      parse (``REC_OLD_LINEAGE`` / ``REC_ATTEMPT_NOT_FOUND``), then the typed code is raised (``held_persisted``);
    * duplicate or late (already responded, ``timeout``, ``unknown``): inert, typed refusal, no write.
    """
    r = _exact(response, C.RawResponse)
    raw = r["raw"]
    if not isinstance(raw, (bytes, bytearray)):
        raise PrimsError("VAL_INVALID", "the raw response must be bytes", field="raw")
    raw = bytes(raw)
    actor, domain_id = r["actor"], r["domain_id"]
    now = store.now()
    ident = store.identity
    with _read(store) as conn:
        _authorize(conn, actor, domain_id, now, "propose")
        req_id, att_id = r["request_id"], r["attempt_id"]
        b = _load_bundle(conn, domain_id, req_id) if is_id(req_id) else None
        claimed = req_id if b is not None else None
        kind, reason, requested = "unmatched", "REC_ATTEMPT_NOT_FOUND", None
        if b is not None and att_id == b.attempt.attempt_id:
            requested = b.attempt.store_instance_id
            if b.attempt.store_instance_id != ident.store_instance_id or b.attempt.lineage_id != ident.lineage_id:
                kind, reason = "old_lineage", "REC_OLD_LINEAGE"
            elif b.attempt.state == "dispatched" and b.outcome is None:
                kind = "matched"
            elif b.attempt.state in ("response_received", "timeout", "unknown"):
                raise _state_refusal(b.attempt.state)
            # prepared / cancelled / not_sent: the attempt was never sent -> unmatched hold below
    if len(raw) > RAW_RETAIN_MAX:
        raise PrimsError("RESP_STRUCTURE", "the response exceeds the retained size", field="CANON_SIZE")
    sha = canonical.raw_sha256(raw)
    if kind != "matched":
        def hold(db, seq, at):
            _insert_held(db, seq, claimed=claimed, reason=reason, requested=requested,
                         current=ident.store_instance_id, raw=raw, raw_sha256=sha)

        run_system_transaction(store, "ingest", actor_id=actor, domain_id=domain_id, body=hold)
        raise PrimsError(reason, "the response was held before parsing", state="held_persisted")

    def stage(db, seq, at):
        res = db.execute("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                         "raw_bytes = ?, state_seq = ? WHERE attempt_id = ? AND request_id = ? AND "
                         "attempt_state = 'dispatched'", (sha, raw, seq, b.attempt.attempt_id, b.request.request_id))
        if res.rowcount != 1:
            raise _Retry

    try:
        run_system_transaction(store, "ingest", actor_id=actor, domain_id=domain_id, body=stage)
    except _Retry:
        with _read(store) as conn:
            again = _bundle_by_attempt(conn, domain_id, att_id)
        raise _state_refusal(again.attempt.state if again else "unknown") from None
    return {"request_id": b.request.request_id, "attempt_id": b.attempt.attempt_id,
            "attempt_state": "response_received", "raw_sha256": sha, "raw_size": len(raw)}


def decode_response(store: Store, request: C.ResponseDecodeRequest) -> C.ProposalEnvelope:
    """Strict decode of the stored raw bytes (pure; no write). Untrusted, unvalidated JSON."""
    r = _exact(request, C.ResponseDecodeRequest)
    now = store.now()
    with _read(store) as conn:
        _authorize(conn, r["actor"], r["domain_id"], now, "propose")
        b = _bundle_by_attempt(conn, r["domain_id"], r["attempt_id"]) if is_id(r["request_id"]) else None
        if b is None or b.request.request_id != r["request_id"] or b.attempt.raw_bytes is None:
            raise _not_found()
        if b.attempt.store_instance_id != store.identity.store_instance_id \
                or b.attempt.lineage_id != store.identity.lineage_id:
            raise PrimsError("REC_OLD_LINEAGE", "the response belongs to another lineage", state="held")
        raw = bytes(b.attempt.raw_bytes)
    parsed = parse_response(WireRaw.of(raw), V1_LIMITS)
    if isinstance(parsed, ParseFailure):
        raise PrimsError("RESP_STRUCTURE", "the response is not a valid V1 document", field=parsed.finding.detail)
    return copy.deepcopy(parsed.value)


# ===========================================================================================================
# validate_proposal (final settlement)

@dataclass(frozen=True)
class _Plan:
    kind: str                       # "rejected" | "held" | "committed"
    code: str | None
    outcome: Any = None             # ValidationOutcome for committed
    payload: dict | None = None
    group_rows: tuple = ()          # per group: (key, status, codes, pins, base)
    stale: bool = False


@dataclass(frozen=True)
class _Snapshot:
    bundle: _Bundle
    ctx: dict
    stale: bool
    scope_ok: bool
    review_available: bool
    early: dict | None


def _review_available(conn, actor, domain_id, now) -> bool:
    try:
        auth.authorize(conn, actor, domain_id, "review", now=now)
        return True
    except PrimsError:
        return False


def _group_view(conn, proposal_id: str, revision: int) -> list[dict]:
    """Persisted group diagnostics in payload order."""
    payload = _jtext(conn.execute("SELECT payload_canonical FROM proposal_revision WHERE proposal_id = ? AND "
                                  "revision = ?", (proposal_id, revision)).fetchone()[0])
    order = {g["group_key"]: i for i, g in enumerate(payload["groups"])}
    rows = conn.execute("SELECT g.group_id, g.group_key, s.validation_status, s.codes FROM proposal_group g JOIN "
                        "group_state s ON s.group_id = g.group_id AND s.proposal_revision = ? WHERE g.proposal_id = ?",
                        (revision, proposal_id)).fetchall()
    out = []
    for gid, key, status, codes_text in sorted(rows, key=lambda row: order[row[1]]):
        entries = json.loads(codes_text)
        out.append({"group_id": gid, "group_key": key, "group_state": status,
                    "codes": persisted.outward_codes([e for e in entries if e["class"] in ("block", "review")])})
    return out


def _result(outcome: str, state: str, proposal_id: str | None, revision: int | None, groups: list,
            review: bool, request_id: str) -> dict:
    return {"request_id": request_id, "outcome": outcome, "validation_state": state, "proposal_id": proposal_id,
            "proposal_revision": revision, "groups": groups, "review_available": review}


def _settled_result(conn, b: _Bundle, review: bool) -> dict:
    """Replay of an already settled request: ``request_consumed``, no write, no new effect."""
    _, outcome, code, _held = b.outcome
    rid = b.request.request_id
    if outcome == "committed":
        p = conn.execute("SELECT proposal_id, current_revision FROM proposal WHERE request_id = ?", (rid,)).fetchone()
        groups = _group_view(conn, p[0], 1)
        state = "valid" if all(g["group_state"] == "valid" for g in groups) else "partially_blocked"
        return _result("request_consumed", state, p[0], 1, groups, review, rid)
    if outcome == "rejected":
        return _result("request_consumed", "rejected", None, None, [], review, rid)
    if outcome == "held":
        return _result("request_consumed", "all_blocked" if code == "NO_REVIEWABLE_GROUP" else "held", None, None,
                       [], review, rid)
    raise AssertionError("a not_sent request has no response to settle")


def _snapshot(store: Store, r: dict) -> _Snapshot:
    now = store.now()
    with _read(store) as conn:
        _authorize(conn, r["actor"], r["domain_id"], now, "propose")
        b = _bundle_by_attempt(conn, r["domain_id"], r["attempt_id"]) if is_id(r["request_id"]) else None
        if b is None or b.request.request_id != r["request_id"]:
            raise _not_found()
        review = _review_available(conn, r["actor"], r["domain_id"], now)
        if b.outcome is not None:
            if b.outcome[1] == "not_sent":
                raise _state_refusal("not_sent")
            return _Snapshot(b, {}, False, True, review, _settled_result(conn, b, review))
        if b.attempt.state != "response_received" or b.attempt.raw_bytes is None:
            raise _state_refusal(b.attempt.state)
        ident = store.identity
        if b.attempt.store_instance_id != ident.store_instance_id or b.attempt.lineage_id != ident.lineage_id:
            raise PrimsError("REC_OLD_LINEAGE", "the response belongs to another lineage", state="held")
        ctx = _verified_context(b)
        stale = _staleness(conn, b.request) is not None
        foreign = conn.execute("SELECT count(*) FROM request_candidate WHERE request_id = ? AND domain_id <> ?",
                               (b.request.request_id, b.request.domain_id)).fetchone()[0]
        scope_ok = foreign == 0 and ctx.get("domain_id") == b.request.domain_id
        return _Snapshot(b, ctx, stale, scope_ok, review, None)


def _plan(snap: _Snapshot) -> _Plan:
    b = snap.bundle
    local = LocalState(authority="ok", lineage="current", request_binding="ok", context_current=not snap.stale,
                       scope_consistent=snap.scope_ok)
    try:
        shared = CatalogEnginePort(snap.ctx["catalog"])
    except PrimsError:
        return _Plan("held", "REQ_BINDING", stale=snap.stale)
    out = validate_response(WireRaw.of(bytes(b.attempt.raw_bytes)), snap.ctx, local, shared, V1_LIMITS, DIGEST,
                            b.request.context_digest)
    out = persisted.apply_l1_gates(out)
    if out.kind == "denied":
        raise auth.deny()  # global authority/scope inconsistency: no write
    if out.kind == "context_invalid":
        return _Plan("held", "REQ_BINDING", stale=snap.stale)  # local integrity fault: keep the bytes, consume
    if out.kind == "rejected":
        assert out.envelope_finding.code in REJECT_CODES
        return _Plan("rejected", out.envelope_finding.code)
    if out.kind == "held":
        assert out.envelope_finding.code in HELD_CODES
        return _Plan("held", out.envelope_finding.code)
    payload = out.validated.payload
    keys = [g["group_key"] for g in payload["groups"]]
    if not all(isinstance(k, str) and is_key(k) for k in keys):
        return _Plan("rejected", "RESP_SCHEMA")
    try:
        text = canonical.canonical_text(payload)
    except PrimsError:
        return _Plan("rejected", "RESP_STRUCTURE")
    if len(text.encode("utf-8")) > PAYLOAD_MAX:
        return _Plan("rejected", "RESP_STRUCTURE")
    rows = []
    for g in out.groups:
        pin_list = [(o, rv) for o, rv in g.pins] if g.status == "valid" else []
        rows.append((g.group_key, g.status, persisted.group_codes(g), pin_list))
    return _Plan("committed", None, out, payload, tuple(rows))


def _commit_plan(store: Store, r: dict, snap: _Snapshot, plan: _Plan) -> dict:
    b = snap.bundle
    req, att = b.request, b.attempt
    ident = store.identity
    actor, domain_id = r["actor"], r["domain_id"]
    ids: dict = {}

    def body(db, seq, at):
        st = db.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ? AND request_id = ?",
                        (att.attempt_id, req.request_id)).fetchone()
        if st is None or st[0] != "response_received" \
                or db.execute("SELECT 1 FROM request_outcome WHERE request_id = ?", (req.request_id,)).fetchone():
            raise _Retry
        if (_staleness(db, req) is not None) != snap.stale:
            raise _Retry  # the staleness facts moved after they were read: decide again
        base = ("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, lineage_id, "
                "outcome, error_code, held_id, created_seq) VALUES (?,?,?,?,?,?,?,?,?)")
        common = (req.request_id, att.attempt_id, req.domain_id, ident.store_instance_id, ident.lineage_id)
        if plan.kind == "rejected":
            db.execute(base, (*common, "rejected", plan.code, None, seq))
            return
        if plan.kind == "held":
            held_id = _insert_held(db, seq, claimed=_claimed_request(snap, plan), reason=plan.code,
                                   requested=req.store_instance_id, current=ident.store_instance_id,
                                   raw=bytes(att.raw_bytes), raw_sha256=att.raw_sha256)
            ids["held_id"] = held_id
            db.execute(base, (*common, "held", plan.code, held_id, seq))
            return
        payload = plan.payload
        pid = new_id("prop")
        ids["proposal_id"] = pid
        db.execute("INSERT INTO proposal VALUES (?,?,?,1,?)", (pid, req.domain_id, req.request_id, seq))
        db.execute("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                   (pid, canonical.canonical_text(payload), canonical.digest("prims.proposal.payload/1", payload), seq))
        groups = []
        for (key, status, codes_, pin_list), group in zip(plan.group_rows, payload["groups"]):
            gid = new_id("grp")
            db.execute("INSERT INTO proposal_group VALUES (?,?,?,?,?,?)", (gid, req.domain_id, pid, req.request_id,
                                                                            key, seq))
            for o, rv in sorted(pin_list):
                db.execute("INSERT INTO group_pin VALUES (?,1,?,?,?,?)", (gid, o, rv, req.request_id, seq))
            base_dict = pinlib.derive_base(sorted(pin_list))
            digest = bindings.group_digest(
                group_id=gid, group_key=key, proposal_id=pid, proposal_revision=1,
                context_digest=req.context_digest, source=payload["source"], catalog_version=req.catalog_version,
                domain_id=req.domain_id, base=base_dict, group=group)
            db.execute("INSERT INTO group_state VALUES (?,1,?,?,?,?,?,?,?)",
                       (gid, pid, req.request_id, digest, canonical.canonical_text(base_dict), status,
                        canonical.canonical_text(codes_), seq))
            db.execute("INSERT INTO review_generation VALUES (?,1,'initial',NULL,?)", (gid, seq))
            groups.append({"group_id": gid, "group_key": key, "group_state": status,
                           "codes": persisted.outward_codes(codes_)})
        db.execute(base, (*common, "committed", None, None, seq))
        ids["groups"] = groups

    run_system_transaction(store, "ingest", actor_id=actor, domain_id=domain_id, body=body)
    rid = req.request_id
    if plan.kind == "rejected":
        return _result("request_consumed", "rejected", None, None, [], snap.review_available, rid)
    if plan.kind == "held":
        return _result("held_persisted", "all_blocked" if plan.code == "NO_REVIEWABLE_GROUP" else "held", None, None,
                       [], snap.review_available, rid)
    groups = ids["groups"]
    state = "valid" if all(g["group_state"] == "valid" for g in groups) else "partially_blocked"
    return _result("proposal_committed", state, ids["proposal_id"], 1, groups, snap.review_available, rid)


def _claimed_request(snap: _Snapshot, plan: _Plan) -> str | None:
    """The request the response claimed: its echo when it is a well-formed id (may differ from the matched
    request), else the matched request. Read from the retained raw bytes only for an echo mismatch."""
    req_id = snap.bundle.request.request_id
    if plan.code != "REQ_BINDING":
        return req_id
    parsed = parse_response(WireRaw.of(bytes(snap.bundle.attempt.raw_bytes)), V1_LIMITS)
    if isinstance(parsed, ParseFailure):
        return req_id
    echo = parsed.value.get("request_id")
    return echo if is_id(echo) else None if isinstance(echo, str) else req_id


def validate_proposal(store: Store, request: C.ValidationRequest) -> C.ValidationResult:
    """Validate the stored response and settle it exactly once (T-INGEST final stage; DS-10 §4.2 / RD-05)."""
    r = _exact(request, C.ValidationRequest)
    for _ in range(3):
        snap = _snapshot(store, r)
        if snap.early is not None:
            return snap.early
        plan = _plan(snap)
        try:
            return _commit_plan(store, r, snap, plan)
        except _Retry:
            continue
    raise PrimsError("OP_CONFLICT", "the request state kept changing during settlement")


# ===========================================================================================================
# Held responses: the kernel's lookup and disposition, unchanged

def get_held(store: Store, *, actor: Any, domain_id: Any, request_id: Any) -> C.HeldView:
    return held_kernel.view_for_request(store, actor=actor, domain_id=domain_id, request_id=request_id)


def dispose_held(store: Store, decision: C.HeldDecision) -> C.DispositionAck:
    return held_kernel.dispose(store, decision)
