"""PRIMS WP01 service facade — interface revision ``wp01-i1/7`` (L1 candidate, not frozen).

This is the single entry point other packages (WP02 stream/AI, WP03 review/
admission, WP04 scientific workflow, WP05 recovery, WP06 desktop) and the
developer CLI use. It is a thin, typed layer over ``prims.store`` and
``prims.service``; it adds no behaviour of its own.

Types
    Requests are plain JSON-compatible ``dict`` values (exact key sets; strings,
    exact ints, lists, dicts, ``None`` — never floats or bools-as-ints). Results
    are JSON-compatible ``dict`` values. Write calls return
    ``{"receipt": <dict>, "replayed": <bool>}``; ``receipt`` is the stored,
    canonical receipt and is byte-identical on replay.

Transactions
    Every write is exactly one SQLite ``BEGIN IMMEDIATE`` transaction holding
    one operation, its effect rows and its receipt. Reads use one read
    transaction per call (one page per call). No call spans transactions, and
    no consumer may open its own transaction on the facade's connection: the
    kernel owns them. WP02/WP03 procedures write only through the kernel
    primitives named in :data:`INTERFACES` — ``run_operation`` (a registered
    operation kind, ``prims.store.operations.OPERATION_CONTRACTS``) and
    ``run_system_transaction`` (request/dispatch/ingest) — whose bodies get a
    connection view without transaction control. A multi-stage flow is a
    sequence of such transactions; the kernel refuses nesting and joining a
    consumer-opened transaction (``STORE_CONSTRAINT``/``NESTED_TRANSACTION``).

Authority and errors
    Every call authorizes the asserted ``actor`` for the named ``domain_id``
    inside its transaction, before content is read. Store-wide administration
    and diagnostics (``status``, ``verify``, ``refresh_projection``,
    ``create_actor``, ``create_domain``, ``install_catalog`` and their
    operation lookups) are Owner-only: the actor recorded by the genesis
    operation, nothing else. Asserted actors are not authenticated identities
    (DS-09 §7.4); this is an application boundary. Failures raise
    :class:`prims.core.errors.PrimsError` with a stable ``code``, ``outcome``,
    ``retryable`` and ``user_action``; ``detail`` holds only allowlisted bounded
    scalars. Denial is uniform (``AUTH_NOT_FOUND_OR_DENIED``, or
    ``CAP_SCOPE_DENIED`` on the DS-09 capture path): "missing" and "not
    authorized" are indistinguishable. Unimplemented methods raise
    :class:`prims.core.errors.NotImplementedYet` (``WP_NOT_IMPLEMENTED`` with the
    owning package) and never return a fake success.

Idempotency
    Writes carry a client operation id. Same id and same payload → the stored
    receipt (``replayed: true``), no new rows. Same id and different payload →
    a conflict code, no write. Different ids are different operations even for
    identical text. After an unknown outcome, look the operation up
    (:meth:`get_operation`) — never blindly resubmit with a new id.

References
    Record and source references are opaque ids plus integer revisions. Reads
    without ``revision`` return the *current* revision and say so
    (``is_current`` / ``is_latest``); reads with ``revision`` return exactly that
    historical revision or fail — one is never substituted for the other.
    Revisions are immutable; corrections create new revisions.

Threads and connections
    A facade owns one store handle: one SQLite connection confined to the
    thread that opened it, plus the process-exclusive writer lock. Use it from
    one thread; open no second facade on the same store (``STORE_LOCKED``).
    Close it (or use ``with``) to release the lock.

Consumers must not assume
    - that search/candidate results are complete (they are bounded and report
      ``truncated``/``projection_lag``);
    - that ``captured_at`` is trustworthy (use ``trusted_capture_time``; only
      ``device_clock`` captures have one);
    - durability beyond "SQLite COMMIT returned on this host with WAL and
      synchronous=FULL";
    - any ordering other than ``recorded_seq`` for sources;
    - that ids encode meaning, order or domain;
    - that a ``held`` store accepts writes, or that ``read_only`` is lock-free;
    - that WP02–WP05 procedures exist because their tables do.

Bounds (DS-09 §9 / DS-10 §3.3 / SC §12)
    Stream page default 50, maximum 200; candidate page default 20, maximum 50;
    source search maximum 100 (interim). Queries under 3 code points use an
    escaped bounded scan of at most 500 current sources (``scan_capped``);
    longer queries use the per-domain trigram index, which folds case in the
    derived index only (stored text is always exact).

Revision history
    ``wp01-i1/2`` (Stage F, first published candidate): the bounds above;
    ``correct_capture`` takes an optional ``event_time_expression`` (anchors
    must quote the corrected text) and returns a capture-family receipt;
    malformed actor/domain ids on the capture path deny uniformly;
    ``get_operation`` rejects unknown kinds; ``refresh_projection`` needs a
    writable store; ``status``/``verify`` are process-level diagnostics;
    ``find_candidates`` follows SC §12 coverage (complete equality classes,
    trigram substring plus pending records, ``mode`` reported).
    ``wp01-i1/1`` was an unpublished local checkpoint.

    ``wp01-i1/3`` (RP01 bounded repair after review R1-I01-R01): ``status``,
    ``verify`` and ``refresh_projection`` take a required keyword ``actor`` and
    are Owner-only, as are ``create_actor``/``create_domain``/``install_catalog``
    and lookups of those kinds (F-03); the proposal/review/admission stubs are
    renamed to DS-09/DS-10 names with explicit typed signatures
    (``prims.core.contracts``) and an :data:`INTERFACES` registry —
    ``prepare_request`` → ``request_enrichment`` (+ ``build_context``),
    ``dispatch_request`` → ``request_proposal`` (+ ``cancel_enrichment``,
    ``get_attempt``), ``ingest_response`` → ``store_raw_response`` +
    ``decode_response`` + ``validate_proposal`` (+ ``get_held``,
    ``dispose_held``), ``review_edit`` → ``edit_group``, ``approve_group`` and
    ``defer_group`` → ``decide_group`` (``approve``/``defer``), new
    ``open_review``; ``reject_group``/``reopen_group``/``admit_group`` keep
    their names with typed signatures; I-2 stubs take one ``request`` dict
    (F-02); ``find_candidates`` reads equality classes in record-id order with
    type filters applied before the limit and reports ``match_basis`` and a
    ``coverage`` object (F-01/F-06); ``search_sources`` items state
    ``current_revision``, ``is_current`` and ``match_basis`` and the result a
    ``coverage`` object (F-05/F-06). The schema adds structural lifecycle
    guards (F-04) and re-keys five equality indexes (new schema digest).

    wp01-i1/5 (BD02, unfrozen): store is an opaque handle. Callbacks get expiring,
    kind-scoped effects and return facts. The kernel builds receipts. Held disposition
    requires read and propose. All historical comparisons require read. Unknown writes
    require reconciliation with the original ID and payload.

    wp01-i1/7 (R1-I01-L1-CR07-A01, unfrozen candidate): ``request_outcome`` also accepts
    ``held``/``REQ_CONTEXT_STALE`` for a matched response whose source or
    catalog went stale after dispatch. No signature, shape or authority
    change. Stores carrying the /6 schema digest are refused.

    wp01-i1/6 (R1-I01-L1-CR-A01, unfrozen candidate): the 16 WP02/WP03
    methods delegate through exact owner-module functions while genuinely
    absent targets remain typed ``NotImplementedYet``; ``get_held`` resolves
    ``request_id`` only through an explicit unique store-held lookup; dispatch
    and ingest gain the immutable matched-request ``request_outcome`` table;
    rejection invalidates only the rejected group's active approvals;
    ``ContextSource.captured_at`` is optional by omission and ``ReviewBatch``
    carries source-grounded unresolved mentions; ``get_relation`` and exact
    source-anchor evidence fields are additive. The frozen /5 schema digest
    remains historical.

    Earlier revision ``wp01-i1/4`` (RP02 Owner-authorized repair after review R1-I01-R02):

    - ``run_system_transaction`` derives its capability from the
      transaction kind; a different ``capability`` argument is refused
      (R02-01).
    - Kernel callbacks get rows without a ``connection``. Transaction
      control and ``commit_log``/``commit_seal`` writes are refused by the
      kernel guard (R02-02). A ``COMMIT`` that raises is settled by reading
      the store (R02-03).
    - A replay and ``get_operation`` need current ``read`` as well as the
      kind's capability (R02-05).
    - The admission operation is snapshotted before the callback, with
      exact types (R02-06).
    - ``refresh_projection`` processes a domain only with current
      ``read`` + ``search`` there (R02-08).
    - The five DS-10 group fault codes are ``blocked``.
      ``contracts.proposal_outcome`` classifies a response without ever
      turning a group fault into an envelope rejection.
    - ``HeldView``/``HeldDecision``/``DispositionAck`` follow the stored
      held row and the new kernel operation ``held_dispose``
      (``prims.store.held``).
    - ``find_candidates`` items add ``aliases``, ``matched_value`` and
      ``ambiguity_flags``, and coverage adds ``searched_fields``.
      ``contracts.candidate_page`` gives the DS-09 page (R02-09).
    - Local receipts must bind their operation, domain and commit.
"""

from __future__ import annotations

import os
import importlib
from dataclasses import dataclass, replace
from typing import Any

from prims.core import contracts as C
from prims.core.errors import NotImplementedYet
from prims.service import candidates as _candidates
from prims.service import capture as _capture
from prims.service import query as _query
from prims.service import records as _records
from prims.store import admin as _admin
from prims.store import authority as _authority
from prims.store import integrity as _integrity
from prims.store.coordinator import _read, _session
from prims.store import lifecycle as _lifecycle
from prims.store import operations as _operations
from prims.store import schema as _schema

INTERFACE_REVISION = "wp01-i1/7"

#: Implemented in WP01 (the 16 WP02/WP03 methods delegate to their owning service
#: modules and still raise typed ``NotImplementedYet`` when the target is absent).
IMPLEMENTED = (
    "create_store", "open", "close", "status", "verify", "capture_source", "capture_source_bytes",
    "import_source", "correct_capture", "get_operation", "get_source", "list_stream", "search_sources",
    "refresh_projection", "trusted_capture_time", "install_catalog", "get_catalog", "create_record",
    "revise_record", "get_record", "list_revisions", "find_candidates", "create_actor", "create_domain",
    "issue_grant", "revoke_grant", "revise_policy",
    "get_relation",
    "request_enrichment", "build_context", "request_proposal", "cancel_enrichment", "get_attempt",
    "store_raw_response", "decode_response", "validate_proposal", "get_held", "dispose_held",
    "open_review", "decide_group", "edit_group", "reject_group", "reopen_group", "admit_group",
)



@dataclass(frozen=True)
class InterfaceSpec:
    """One boundary method: what it binds, who authorizes and owns its transaction, how it replays."""
    method: str
    contract: str            # DS section that names it
    request: Any             # request type (or the keyword inputs) — see prims.core.contracts
    result: Any              # result type
    errors: tuple            # outward code namespaces it may return
    authority: str           # capability rechecked in its transaction ('owner' = genesis Owner)
    transaction: str         # the kernel primitive and transaction kind that owns the write
    replay: str
    owner: str               # implementing package
    checkpoint: str
    binds: str               # identity / revision bindings the request must carry
    unimplemented: str = ""  # what stays unimplemented at this checkpoint ('' = implemented)

    @property
    def implemented(self) -> bool:
        return not self.unimplemented


_OP_REPLAY = ("operation scope (DS-10 §5.3); same payload → stored receipt after the current authority recheck "
              "(the kind's capability and current read, RP02 R02-05)")
_STUB_NOTE = "procedure body; WP01 provides the shapes, codes, kernel contract and transaction primitive"
_AUTH = ("AUTH_",)


def _i(method, contract, request, result, errors, authority, transaction, replay, owner, binds,
       checkpoint="I-1", unimplemented=_STUB_NOTE) -> InterfaceSpec:
    return InterfaceSpec(method, contract, request, result, tuple(errors), authority, transaction, replay, owner,
                         checkpoint, binds, unimplemented)


#: The I-1 proposal/review/admission boundary (RP01 F-02). Every entry with ``unimplemented`` is a
#: typed stub raising ``WP_NOT_IMPLEMENTED`` with its owner; ``get_operation`` is the implemented
#: receipt lookup (DS-10 §9 ``get_operation(OperationQuery)``, query = actor, domain, kind, operation id).
INTERFACES = {spec.method: spec for spec in (
    _i("request_enrichment", "DS-09 §4.3/§4.4", C.EnrichmentRequest, C.AttemptAck, _AUTH + ("REQ_", "CAP_"),
       "propose", "run_system_transaction('request')", "none: a retry is a new explicit request (DS-09 §4.3)",
       "WP02", "source_id + source_revision; route, recipient, current policy revision, prompt template, "
       "disclosure scope → authority binding digest; store instance + lineage"),
    _i("build_context", "DS-10 §6.2/§9", C.ContextRequest, C.ContextSnapshot, _AUTH + ("REQ_",), "propose",
       "read transaction (bound into the T-REQ request row)", "deterministic: same pins → same context digest",
       "WP02", "request_id; exact source revision and text digest; catalog version + digest; authorized "
               "candidate snapshot (object id + revision pairs)"),
    _i("request_proposal", "DS-10 §6.2/§9", C.ProposalRequest, C.AttemptAck, _AUTH + ("REQ_",), "propose",
       "run_system_transaction('dispatch')", "none: after unknown/timeout a new request is required", "WP02",
       "request_id + attempt_id; disclosure authority rechecked before send"),
    _i("cancel_enrichment", "DS-09 §4.4", dict, C.CancelAck, _AUTH + ("REQ_",), "propose",
       "run_system_transaction('dispatch')", "idempotent on attempt state", "WP02", "attempt_id"),
    _i("get_attempt", "DS-09 §4.4; DS-10 §9", dict, C.AttemptView, ("REQ_",), "propose", "read transaction",
       "read", "WP02", "attempt_id (uniform REQ_NOT_FOUND_OR_DENIED)"),
    _i("store_raw_response", "DS-10 §6.3/§9", C.RawResponse, C.ResponseAck, _AUTH + ("REQ_", "REC_"), "propose",
       "run_system_transaction('ingest')", "matched by request/attempt identity only, never content", "WP02",
       "request_id + attempt_id; store instance + lineage (old lineage → REC_OLD_LINEAGE before parse)"),
    _i("decode_response", "DS-10 §2.1/§9", C.ResponseDecodeRequest, C.ProposalEnvelope, ("RESP_", "CANON_"),
       "propose", "none (pure decode of the stored raw bytes)", "deterministic", "WP02",
       "request_id + attempt_id of a stored raw response"),
    _i("validate_proposal", "DS-10 §4/§9", C.ValidationRequest, C.ValidationResult,
       _AUTH + ("REQ_", "RESP_", "GROUP_", "NO_REVIEWABLE_GROUP"), "propose",
       "run_system_transaction('ingest')", "one proposal per request (DC-02); a late response is request_consumed",
       "WP02", "context digest, catalog digest, source pin, disclosed candidate pairs (pins), group keys"),
    _i("get_held", "DS-09 §8.4/§9; DS-10 §7", dict, C.HeldView, _AUTH + ("REQ_", "REC_"), "read",
       "read transaction (kernel view: prims.store.held.view by held_id)", "read", "WP02",
       "request_id → held ids; claimed request (None if unattributable), request_matched, requested instance "
       "(None if unknown), receiving actor from commit_log"),
    _i("dispose_held", "DS-09 §7.4/§9; DS-10 §7", C.HeldDecision, C.DispositionAck, _AUTH + ("REQ_", "REC_"),
       "read + propose", "run_operation('held_dispose') (kernel: prims.store.held.dispose)", _OP_REPLAY, "WP02",
       "current read + propose, unmatched Owner only; held_id; operation_id; decision ∈ discard | fresh_capture; never an automatic resend"),
    _i("open_review", "DS-09 §6.5", dict, C.ReviewBatch, _AUTH + ("GROUP_",), "review", "read transaction",
       "read", "WP03", "request_id → proposal id + current revision; per-group review generation and digest"),
    _i("decide_group", "DS-09 §6.2/§6.4/§6.5; DS-10 §5.2", C.GroupDecision, C.ApprovalAck,
       _AUTH + ("GROUP_", "REV_STALE_GROUP", "APPR_"), "review", "run_operation('review_approve' | 'review_defer')",
       _OP_REPLAY, "WP03", "proposal_id + proposal_revision + review_generation + group_id + group_digest; "
                           "context and authority binding digests; source/catalog; PIN-01 base pin set; "
                           "acknowledged review codes (approval ack set)"),
    _i("edit_group", "DS-09 §6.5", C.GroupEdit, C.RevisionAck, _AUTH + ("GROUP_",), "review",
       "run_operation('review_edit')", _OP_REPLAY, "WP03",
       "proposal_id + base proposal_revision + group_id; group set/keys preserved (else GROUP_IDENTITY_MISMATCH)"),
    _i("reject_group", "DS-09 §6.3/§6.5", C.GroupRejection, C.DecisionAck, _AUTH + ("GROUP_",), "review",
       "run_operation('review_reject')", _OP_REPLAY + "; same generation → historical no-op", "WP03",
       "group_id + proposal_revision; current review generation"),
    _i("reopen_group", "DS-09 §6.3/§6.5", C.GroupReopen, C.ReopenAck, _AUTH + ("GROUP_",), "review",
       "run_operation('review_reopen')", _OP_REPLAY + "; never advances the generation twice", "WP03",
       "group_id of a rejected, non-admitted group"),
    _i("admit_group", "DS-10 §5.3/§5.5; DS-09 §6.3", C.AdmissionRequest, C.AdmissionOutcome,
       _AUTH + ("ADM_", "APPR_", "GROUP_"), "admit (+ approver's current review, approval active)",
       "run_operation('admission'): kernel-validated admission receipt",
       _OP_REPLAY + "; a second operation for an admitted group → ADM_GROUP_ALREADY_ADMITTED", "WP03",
       "admission operation (scope, proposal revision, group id, group digest) + approval_id"),
    _i("get_operation", "DS-10 §9; DS-09 §9", dict, dict, _AUTH + ("CAP_",), "the kind's contract capability "
       "('owner' for Store-wide kinds)", "read transaction", "read", "WP01",
       "actor, domain_id, kind, operation_id (issuer derived)", unimplemented=""),
    *(_i(name, "DS-12 R1 plan", dict, dict, (), "-", "-", "-", owner, "-", checkpoint="I-2",
         unimplemented="later checkpoint") for name, owner in (
        ("create_relation", "WP01"), ("resolve_incident", "WP01"), ("migrate_store", "WP01"),
        ("attach_file", "WP04"), ("scientific_definitions", "WP04"), ("backup", "WP05"),
        ("restore_inspect", "WP05"), ("promote", "WP05"), ("export", "WP05"))),
)}

#: Exact owning-module delegation targets (CR-L1-01).  WP02 owns request and held
#: response implementations; WP03 owns review and admission implementations.
_DELEGATE_TARGETS = {
    "request_enrichment": ("prims.service.request", "request_enrichment"),
    "build_context": ("prims.service.request", "build_context"),
    "request_proposal": ("prims.service.request", "request_proposal"),
    "cancel_enrichment": ("prims.service.request", "cancel_enrichment"),
    "get_attempt": ("prims.service.request", "get_attempt"),
    "store_raw_response": ("prims.service.request", "store_raw_response"),
    "decode_response": ("prims.service.request", "decode_response"),
    "validate_proposal": ("prims.service.request", "validate_proposal"),
    "get_held": ("prims.service.request", "get_held"),
    "dispose_held": ("prims.service.request", "dispose_held"),
    "open_review": ("prims.service.review", "open_review"),
    "decide_group": ("prims.service.review", "decide_group"),
    "edit_group": ("prims.service.review", "edit_group"),
    "reject_group": ("prims.service.review", "reject_group"),
    "reopen_group": ("prims.service.review", "reopen_group"),
    "admit_group": ("prims.service.admission", "admit_group"),
}
for _delegated in _DELEGATE_TARGETS:
    INTERFACES[_delegated] = replace(INTERFACES[_delegated], unimplemented="")
INTERFACES["get_held"] = replace(
    INTERFACES["get_held"],
    transaction="read transaction (kernel view: prims.store.held.view by held_id; request_id resolved only "
                "through prims.store.held.view_for_request)",
    binds="request_id (resolved only through an explicit unique request-to-held lookup; never substituted "
          "as held_id); claimed request, request_matched, requested/current instance, receiving actor")
INTERFACES["reject_group"] = replace(
    INTERFACES["reject_group"],
    replay=_OP_REPLAY + "; active approvals of the rejected group invalidated in the same authorized transaction")

#: Typed stubs: method -> (owning package, checkpoint).
STUBS = {name: (spec.owner, spec.checkpoint) for name, spec in INTERFACES.items() if not spec.implemented}


def _wrap(result: _operations.OperationResult) -> dict:
    return {"receipt": result.receipt, "replayed": result.replayed}


def _service_call(store: _lifecycle.Store, name: str, *args: Any, **kwargs: Any) -> Any:
    """Call the designated owning-package function; absent target stays typed NotImplementedYet.

    Only a genuinely missing target module/attribute is converted.  An internal
    import failure or any exception raised by the implementation propagates.
    """
    module_name, function_name = _DELEGATE_TARGETS[name]
    try:
        module = importlib.import_module(module_name)
    except ModuleNotFoundError as exc:
        if exc.name == module_name:
            spec = INTERFACES[name]
            raise NotImplementedYet(name, spec.owner, spec.checkpoint) from None
        raise
    function = getattr(module, function_name, None)
    if function is None:
        spec = INTERFACES[name]
        raise NotImplementedYet(name, spec.owner, spec.checkpoint)
    return function(store, *args, **kwargs)


class PrimsFacade:
    """Typed WP01 service facade over one open store (see module docstring)."""

    interface_revision = INTERFACE_REVISION

    def __init__(self, store: _lifecycle.Store) -> None:
        self._store = store

    # -- lifecycle -----------------------------------------------------------
    @staticmethod
    def create_store(store_dir: str | os.PathLike, *, owner_label: str, domain_label: str,
                     dev_root: str | os.PathLike | None = None, setup_id: str | None = None,
                     clock: _lifecycle.Clock = _lifecycle.system_clock) -> dict:
        """Genesis of a DEV synthetic store (R1). Returns ids and the genesis receipt."""
        return _lifecycle.create_store(store_dir, owner_label=owner_label, domain_label=domain_label, dev=True,
                                       dev_root=dev_root, setup_id=setup_id, clock=clock)

    @classmethod
    def open(cls, store_dir: str | os.PathLike, *, dev_root: str | os.PathLike | None = None,
             read_only: bool = False, clock: _lifecycle.Clock = _lifecycle.system_clock,
             full_check: bool = False) -> "PrimsFacade":
        return cls(_lifecycle.open_store(store_dir, dev=True, dev_root=dev_root, read_only=read_only, clock=clock,
                                         full_check=full_check))

    def close(self) -> None:
        _session(self._store).close()

    def __enter__(self) -> "PrimsFacade":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def store(self) -> _lifecycle.Store:
        """Opaque identity and mode token for kernel calls. Lifecycle requests go through the facade."""
        return self._store

    def _require_owner(self, actor: str) -> None:
        """Owner-only Store-wide diagnostics (DS-09 §7.4; RP01 F-03): denial is uniform."""
        with _read(self._store) as conn:
            _authority.authorize_owner(conn, actor)

    def status(self, *, actor: str) -> dict:
        """Store status for the genesis Owner: identity ids, schema, mode and held reasons; no domain content.

        Owner-only (DS-09 §7.4): any other actor, a domain ``setup_repair`` grant or mere possession of
        the open handle receives the uniform ``AUTH_NOT_FOUND_OR_DENIED``.
        """
        self._require_owner(actor)
        ident = self._store.identity
        return {"interface_revision": INTERFACE_REVISION, "schema_version": _schema.SCHEMA_VERSION,
                "schema_digest": _schema.schema_digest(), "store_id": ident.store_id,
                "store_instance_id": ident.store_instance_id, "lineage_id": ident.lineage_id,
                "dev_profile": ident.dev_profile, "mode": self._store.mode,
                "held_reasons": list(self._store.held_reasons)}

    def verify(self, *, actor: str) -> dict:
        """Integrity report (counts and check names only) for the genesis Owner; see :meth:`status`."""
        with _read(self._store) as conn:
            _authority.authorize_owner(conn, actor)
            return _integrity.verify(conn)

    # -- capture -------------------------------------------------------------
    def capture_source(self, request: dict) -> dict:
        """DS-09 ``capture_source`` (interactive submission)."""
        return _wrap(_capture.capture_source(self._store, request))

    def capture_source_bytes(self, raw: bytes) -> dict:
        """DS-09 capture request delivered as JSON bytes (strict parse)."""
        return _wrap(_capture.capture_source(self._store, _capture.capture_request_from_bytes(raw)))

    def import_source(self, data: bytes, *, operation_id: str, actor: str, domain_id: str, captured_at: str,
                      language: str, declared_context: dict | None = None) -> dict:
        """Byte-preserving import (strict UTF-8; ``CAP_UNSUPPORTED_ENCODING`` otherwise)."""
        return _wrap(_capture.import_source(self._store, data, operation_id=operation_id, actor=actor,
                                            domain_id=domain_id, captured_at=captured_at, language=language,
                                            declared_context=declared_context))

    def correct_capture(self, request: dict) -> dict:
        return _wrap(_capture.correct_capture(self._store, request))

    def get_operation(self, *, actor: str, domain_id: str, kind: str, operation_id: str) -> dict:
        """Operation state by client scope: ``not_found`` / ``completed`` (+ receipt) / other states."""
        return _operations.get_operation(self._store, domain_id=domain_id, actor_id=actor, kind=kind,
                                         operation_id=operation_id, issuer=None if kind == "capture" else "cli")

    @staticmethod
    def trusted_capture_time(source_view: dict) -> str | None:
        """DC-01: ``captured_at`` only for ``device_clock`` captures, else ``None``."""
        return _capture.trusted_capture_time(source_view)

    # -- reads ---------------------------------------------------------------
    def get_source(self, *, actor: str, domain_id: str, source_id: str, revision: int | None = None) -> dict:
        return _query.get_source(self._store, actor=actor, domain_id=domain_id, source_id=source_id,
                                 revision=revision)

    def list_stream(self, *, actor: str, domain_id: str, after_seq: int = 0, limit: int = 50) -> dict:
        return _query.list_stream(self._store, actor=actor, domain_id=domain_id, after_seq=after_seq, limit=limit)

    def search_sources(self, *, actor: str, domain_id: str, query: str, limit: int = 20) -> dict:
        return _query.search_sources(self._store, actor=actor, domain_id=domain_id, query=query, limit=limit)

    def refresh_projection(self, *, actor: str) -> dict:
        """Projection maintenance (T-PROJ) for every domain; Owner-only (its count spans domains)."""
        return _query.refresh_projection(self._store, actor=actor)

    # -- catalog and records ---------------------------------------------------
    def install_catalog(self, request: dict) -> dict:
        return _wrap(_admin.install_catalog(self._store, request))

    def get_catalog(self, *, actor: str, domain_id: str, catalog_version: str) -> dict:
        from prims.catalog import engine
        with _records._authorized_read(self._store, actor, domain_id) as conn:
            catalog = engine.load(conn, catalog_version)
        return {"catalog_version": catalog.version, "catalog_digest": catalog.digest,
                "catalog": dict(catalog.canonical_value)}

    def create_record(self, request: dict) -> dict:
        return _wrap(_records.create_record(self._store, request))

    def revise_record(self, request: dict) -> dict:
        return _wrap(_records.revise_record(self._store, request))

    def get_record(self, *, actor: str, domain_id: str, record_id: str, revision: int | None = None) -> dict:
        return _records.get_record(self._store, actor=actor, domain_id=domain_id, record_id=record_id,
                                   revision=revision)

    def get_relation(self, *, actor: str, domain_id: str, relation_id: str,
                     revision: int | None = None) -> dict:
        """Current (``revision=None``) or exact historical relation, with source-linked evidence anchors."""
        return _records.get_relation(self._store, actor=actor, domain_id=domain_id, relation_id=relation_id,
                                     revision=revision)

    def list_revisions(self, *, actor: str, domain_id: str, record_id: str) -> list:
        return _records.list_revisions(self._store, actor=actor, domain_id=domain_id, record_id=record_id)

    def find_candidates(self, *, actor: str, domain_id: str, mention: str, limit: int = 20,
                        type_keys: list | None = None) -> dict:
        return _candidates.find_candidates(self._store, actor=actor, domain_id=domain_id, mention=mention,
                                           limit=limit, type_keys=type_keys)

    # -- authority administration --------------------------------------------
    def create_actor(self, request: dict) -> dict:
        return _wrap(_admin.create_actor(self._store, request))

    def create_domain(self, request: dict) -> dict:
        return _wrap(_admin.create_domain(self._store, request))

    def issue_grant(self, request: dict) -> dict:
        return _wrap(_admin.issue_grant(self._store, request))

    def revoke_grant(self, request: dict) -> dict:
        return _wrap(_admin.revoke_grant(self._store, request))

    def revise_policy(self, request: dict) -> dict:
        return _wrap(_admin.revise_policy(self._store, request))

    # -- typed stubs (never fake success) -----------------------------------------
    def _stub(self, name: str):
        spec = INTERFACES[name]
        raise NotImplementedYet(name, spec.owner, spec.checkpoint)

    # WP02 — request preparation, context binding, attempts, held responses (DS-09 §4/§8, DS-10 §6/§9)
    def request_enrichment(self, request: C.EnrichmentRequest) -> C.AttemptAck:
        """DS-09 §4.4: persist request + attempt ``prepared`` with context and authority digests (T-REQ)."""
        return _service_call(self._store, "request_enrichment", request)

    def build_context(self, request: C.ContextRequest) -> C.ContextSnapshot:
        """DS-10 §9: the complete disclosed context, binding the authorized candidate snapshot."""
        return _service_call(self._store, "build_context", request)

    def request_proposal(self, request: C.ProposalRequest) -> C.AttemptAck:
        """DS-10 §9 dispatch: ``dispatched`` durably before send; disclosure rechecked (T-DISPATCH)."""
        return _service_call(self._store, "request_proposal", request)

    def cancel_enrichment(self, *, actor: str, domain_id: str, attempt_id: str) -> C.CancelAck:
        """DS-09 §4.4."""
        return _service_call(self._store, "cancel_enrichment", actor=actor, domain_id=domain_id,
                             attempt_id=attempt_id)

    def get_attempt(self, *, actor: str, domain_id: str, attempt_id: str) -> C.AttemptView:
        """DS-09 §4.4 / DS-10 §9 ``get_attempt(AttemptQuery)``."""
        return _service_call(self._store, "get_attempt", actor=actor, domain_id=domain_id,
                             attempt_id=attempt_id)

    def store_raw_response(self, response: C.RawResponse) -> C.ResponseAck:
        """DS-10 §9: raw bytes and digest stored apart from any proposal (T-INGEST)."""
        return _service_call(self._store, "store_raw_response", response)

    def decode_response(self, request: C.ResponseDecodeRequest) -> C.ProposalEnvelope:
        """DS-10 §9: strict decode of the stored raw response (``RESP_`` faults)."""
        return _service_call(self._store, "decode_response", request)

    def validate_proposal(self, request: C.ValidationRequest) -> C.ValidationResult:
        """DS-10 §9 / §4: envelope and group validation; stores the inert proposal and its groups."""
        return _service_call(self._store, "validate_proposal", request)

    def get_held(self, *, actor: str, domain_id: str, request_id: str) -> C.HeldView:
        """DS-09 §9 / §8.4."""
        return _service_call(self._store, "get_held", actor=actor, domain_id=domain_id,
                             request_id=request_id)

    def dispose_held(self, decision: C.HeldDecision) -> C.DispositionAck:
        """DS-09 §9: an explicit disposition; never an automatic resend."""
        return _service_call(self._store, "dispose_held", decision)

    # WP03 — review, approval and admission (DS-09 §6, DS-10 §5)
    def open_review(self, *, actor: str, domain_id: str, request_id: str) -> C.ReviewBatch:
        """DS-09 §6.5."""
        return _service_call(self._store, "open_review", actor=actor, domain_id=domain_id,
                             request_id=request_id)

    def decide_group(self, decision: C.GroupDecision) -> C.ApprovalAck:
        """DS-09 §6.5: ``approve`` (exact revision/generation/digest, review codes acknowledged) or ``defer``."""
        return _service_call(self._store, "decide_group", decision)

    def edit_group(self, edit: C.GroupEdit) -> C.RevisionAck:
        """DS-09 §6.5: a new proposal revision; invalidates every unconsumed approval of the proposal."""
        return _service_call(self._store, "edit_group", edit)

    def reject_group(self, rejection: C.GroupRejection) -> C.DecisionAck:
        """DS-09 §6.3/§6.5: locks the group until ``reopen_group``."""
        return _service_call(self._store, "reject_group", rejection)

    def reopen_group(self, reopen: C.GroupReopen) -> C.ReopenAck:
        """DS-09 §6.3/§6.5: one fresh review generation; never for an admitted group."""
        return _service_call(self._store, "reopen_group", reopen)

    def admit_group(self, request: C.AdmissionRequest) -> C.AdmissionOutcome:
        """DS-10 §5.3: one dependency-closed group per transaction, kernel-validated receipt (T-ADMIT)."""
        return _service_call(self._store, "admit_group", request)

    # Later checkpoints (I-2)
    def create_relation(self, request: dict) -> dict:
        """Manual relation entry: schema and triggers exist; the service is WP01 I-2."""
        self._stub("create_relation")

    def resolve_incident(self, request: dict) -> dict:
        self._stub("resolve_incident")

    def migrate_store(self, request: dict) -> dict:
        self._stub("migrate_store")

    def attach_file(self, request: dict) -> dict:
        self._stub("attach_file")

    def scientific_definitions(self, request: dict) -> dict:
        self._stub("scientific_definitions")

    def backup(self, request: dict) -> dict:
        self._stub("backup")

    def restore_inspect(self, request: dict) -> dict:
        self._stub("restore_inspect")

    def promote(self, request: dict) -> dict:
        self._stub("promote")

    def export(self, request: dict) -> dict:
        self._stub("export")
