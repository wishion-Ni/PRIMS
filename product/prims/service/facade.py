"""PRIMS WP01 service facade — interface revision ``wp01-i1/2`` (I-1 candidate, not frozen).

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
    no consumer may open its own transaction on the facade's connection.

Authority and errors
    Every call authorizes the asserted ``actor`` for the named ``domain_id``
    inside its transaction, before content is read. Failures raise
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
"""

from __future__ import annotations

import os
from typing import Any

from prims.core.errors import NotImplementedYet
from prims.service import candidates as _candidates
from prims.service import capture as _capture
from prims.service import query as _query
from prims.service import records as _records
from prims.store import admin as _admin
from prims.store import integrity as _integrity
from prims.store import lifecycle as _lifecycle
from prims.store import operations as _operations
from prims.store import schema as _schema

INTERFACE_REVISION = "wp01-i1/2"

#: Implemented in WP01 at I-1 (everything else on the facade is a typed stub).
IMPLEMENTED = (
    "create_store", "open", "close", "status", "verify", "capture_source", "capture_source_bytes",
    "import_source", "correct_capture", "get_operation", "get_source", "list_stream", "search_sources",
    "refresh_projection", "trusted_capture_time", "install_catalog", "get_catalog", "create_record",
    "revise_record", "get_record", "list_revisions", "find_candidates", "create_actor", "create_domain",
    "issue_grant", "revoke_grant", "revise_policy",
)

#: Typed stubs: method -> (owning package, checkpoint).
STUBS = {
    "prepare_request": ("WP02", "I-1"), "dispatch_request": ("WP02", "I-1"), "ingest_response": ("WP02", "I-1"),
    "review_edit": ("WP03", "I-1"), "approve_group": ("WP03", "I-1"), "reject_group": ("WP03", "I-1"),
    "defer_group": ("WP03", "I-1"), "reopen_group": ("WP03", "I-1"), "admit_group": ("WP03", "I-1"),
    "create_relation": ("WP01", "I-2"), "resolve_incident": ("WP01", "I-2"), "migrate_store": ("WP01", "I-2"),
    "attach_file": ("WP04", "I-2"), "scientific_definitions": ("WP04", "I-2"),
    "backup": ("WP05", "I-2"), "restore_inspect": ("WP05", "I-2"), "promote": ("WP05", "I-2"),
    "export": ("WP05", "I-2"),
}


def _wrap(result: _operations.OperationResult) -> dict:
    return {"receipt": result.receipt, "replayed": result.replayed}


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
        self._store.close()

    def __enter__(self) -> "PrimsFacade":
        return self

    def __exit__(self, *exc) -> None:
        self.close()

    @property
    def store(self) -> _lifecycle.Store:
        """The underlying handle, for WP01 kernel primitives only (same thread, same rules)."""
        return self._store

    def status(self) -> dict:
        """Process-level store status: identity ids, schema, mode and held reasons; no domain content.

        Like :meth:`verify`, it is a local diagnostic of whoever holds the open handle (the writer lock
        holder), not a domain-scoped read: it is not authorized per actor and discloses only store-level
        ids and counts (interim, INT-05; review item).
        """
        self._store.require_open()
        ident = self._store.identity
        return {"interface_revision": INTERFACE_REVISION, "schema_version": _schema.SCHEMA_VERSION,
                "schema_digest": _schema.schema_digest(), "store_id": ident.store_id,
                "store_instance_id": ident.store_instance_id, "lineage_id": ident.lineage_id,
                "dev_profile": ident.dev_profile, "mode": self._store.mode,
                "held_reasons": list(self._store.held_reasons)}

    def verify(self) -> dict:
        """Process-level integrity report (counts and check names only); see :meth:`status`."""
        self._store.require_open()
        return _integrity.verify(self._store.conn)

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

    def refresh_projection(self) -> dict:
        return _query.refresh_projection(self._store)

    # -- catalog and records ---------------------------------------------------
    def install_catalog(self, request: dict) -> dict:
        return _wrap(_admin.install_catalog(self._store, request))

    def get_catalog(self, *, actor: str, domain_id: str, catalog_version: str) -> dict:
        from prims.catalog import engine
        conn = _records._authorized_read(self._store, actor, domain_id)
        try:
            catalog = engine.load(conn, catalog_version)
        finally:
            conn.execute("ROLLBACK")
        return {"catalog_version": catalog.version, "catalog_digest": catalog.digest,
                "catalog": dict(catalog.canonical_value)}

    def create_record(self, request: dict) -> dict:
        return _wrap(_records.create_record(self._store, request))

    def revise_record(self, request: dict) -> dict:
        return _wrap(_records.revise_record(self._store, request))

    def get_record(self, *, actor: str, domain_id: str, record_id: str, revision: int | None = None) -> dict:
        return _records.get_record(self._store, actor=actor, domain_id=domain_id, record_id=record_id,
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
        owner, checkpoint = STUBS[name]
        raise NotImplementedYet(name, owner, checkpoint)

    def prepare_request(self, *args: Any, **kwargs: Any):
        """WP02: request preparation, candidate disclosure and context sealing."""
        self._stub("prepare_request")

    def dispatch_request(self, *args: Any, **kwargs: Any):
        """WP02: route dispatch (never from WP01)."""
        self._stub("dispatch_request")

    def ingest_response(self, *args: Any, **kwargs: Any):
        """WP02: response ingest, proposal and group validation."""
        self._stub("ingest_response")

    def review_edit(self, *args: Any, **kwargs: Any):
        self._stub("review_edit")

    def approve_group(self, *args: Any, **kwargs: Any):
        self._stub("approve_group")

    def reject_group(self, *args: Any, **kwargs: Any):
        self._stub("reject_group")

    def defer_group(self, *args: Any, **kwargs: Any):
        self._stub("defer_group")

    def reopen_group(self, *args: Any, **kwargs: Any):
        self._stub("reopen_group")

    def admit_group(self, *args: Any, **kwargs: Any):
        self._stub("admit_group")

    def create_relation(self, *args: Any, **kwargs: Any):
        """Manual relation entry: schema and triggers exist; the service is WP01 I-2."""
        self._stub("create_relation")

    def resolve_incident(self, *args: Any, **kwargs: Any):
        self._stub("resolve_incident")

    def migrate_store(self, *args: Any, **kwargs: Any):
        self._stub("migrate_store")

    def attach_file(self, *args: Any, **kwargs: Any):
        self._stub("attach_file")

    def scientific_definitions(self, *args: Any, **kwargs: Any):
        self._stub("scientific_definitions")

    def backup(self, *args: Any, **kwargs: Any):
        self._stub("backup")

    def restore_inspect(self, *args: Any, **kwargs: Any):
        self._stub("restore_inspect")

    def promote(self, *args: Any, **kwargs: Any):
        self._stub("promote")

    def export(self, *args: Any, **kwargs: Any):
        self._stub("export")
