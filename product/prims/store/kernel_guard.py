"""Structural transaction ownership on a store connection (RP02 R02-02).

The operation kernel (:mod:`prims.store.operations`) is the only writer of
``commit_log`` and ``commit_seal`` and the only source of transaction control
while a transaction callback runs. The rule is enforced when SQLite *prepares* a
statement, by an authorizer installed on every opened store connection; no SQL
text is inspected. Comments before ``COMMIT``, ``cursor.connection.commit()`` /
``rollback()``, ``cursor.executescript()`` and ``Connection.commit()`` all prepare
a statement and are refused there.

The guard's mode is the kernel's execution state. It does not depend on
``in_transaction``:

``outside``
    No kernel transaction is running. Writes to ``commit_log`` and
    ``commit_seal`` are refused; read transactions are unaffected.
``kernel``
    The kernel's own statements. Everything is allowed.
``body``
    A transaction callback is running. The guard refuses:

    - transaction control (BEGIN, COMMIT, ROLLBACK, END, SAVEPOINT, RELEASE);
    - ATTACH, DETACH and PRAGMA;
    - schema-destroying or trigger-adding DDL;
    - writes to ``commit_log`` and ``commit_seal``.

    The first refusal is recorded, so a callback that catches the error cannot
    continue the transaction.

Installing the authorizer again expires every prepared statement. SQLite then
re-prepares, and so re-authorizes, each statement on its next use, so a
statement cached under a wider mode is never reused under a narrower one.

This guards the supported interfaces; it is not a Python sandbox. Code that
imports private kernel functions or replaces the store's connection is outside
the claim.
"""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager

from prims.core.errors import PrimsError

OUTSIDE, KERNEL, BODY = "outside", "kernel", "body"
RESERVED_TABLES = frozenset({"commit_log", "commit_seal"})

_WRITES = frozenset({sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE})


def _codes(*names: str) -> frozenset:
    return frozenset(getattr(sqlite3, n) for n in names if hasattr(sqlite3, n))


#: Refused inside a transaction callback, by rule.
_BODY_RULES = (
    (_codes("SQLITE_TRANSACTION", "SQLITE_SAVEPOINT"), "TRANSACTION_CONTROL"),
    (_codes("SQLITE_ATTACH", "SQLITE_DETACH", "SQLITE_PRAGMA"), "CONNECTION_CONTROL"),
    (_codes("SQLITE_DROP_INDEX", "SQLITE_DROP_TABLE", "SQLITE_DROP_TEMP_INDEX", "SQLITE_DROP_TEMP_TABLE",
            "SQLITE_DROP_TEMP_TRIGGER", "SQLITE_DROP_TEMP_VIEW", "SQLITE_DROP_TRIGGER", "SQLITE_DROP_VIEW",
            "SQLITE_DROP_VTABLE", "SQLITE_ALTER_TABLE", "SQLITE_CREATE_TRIGGER", "SQLITE_CREATE_TEMP_TRIGGER",
            "SQLITE_CREATE_VIEW", "SQLITE_CREATE_TEMP_VIEW", "SQLITE_CREATE_TABLE",
            "SQLITE_CREATE_TEMP_TABLE", "SQLITE_CREATE_INDEX", "SQLITE_CREATE_TEMP_INDEX", "SQLITE_CREATE_VTABLE",
            "SQLITE_ANALYZE", "SQLITE_REINDEX"), "SCHEMA_CONTROL"),
)


# Direct effects only. Existing checked triggers still enforce row/sequence constraints.
_SOURCE = {"source_capture", "projection_marker"}
_RECORD = {"record", "record_revision", "field_evidence", "actor_slot", "record_alias", "identifier_claim"}
_EFFECTS = {
    "capture": _SOURCE, "capture_correction": _SOURCE,
    "manual_create": _SOURCE | _RECORD, "manual_revise": _SOURCE | _RECORD,
    "alias_add": {"record_alias", "projection_marker"},
    "identifier_claim_add": {"identifier_claim", "projection_marker"},
    "actor_create": {"actor"}, "domain_create": {"domain", "domain_policy", "grant_", "projection_state"},
    "grant_issue": {"grant_"}, "grant_revoke": {"grant_"},
    "policy_revise": {"domain", "domain_policy", "grant_"},
    "route_register": {"route", "route_status"},
    "catalog_load": {"type_def", "relation_type_def", "catalog_version", "catalog_object_type",
                     "catalog_relation_type"},
    "incident_resolve": {"integrity_incident"},
    "request": {"proposal_request", "request_context", "request_candidate", "request_attempt"},
    "dispatch": {"request_attempt", "request_outcome"},
    "ingest": {"request_attempt", "held_response", "proposal", "proposal_revision", "proposal_group",
               "group_state", "group_pin", "review_generation", "request_outcome"},
    "review_approve": {"approval", "approval_pin", "approval_ack"},
    "review_edit": {"proposal", "proposal_revision", "proposal_group", "approval", "group_state", "group_pin"},
    "review_reject": {"group_decision", "approval"}, "review_defer": {"group_decision", "approval"},
    "review_reopen": {"review_generation"},
    "admission": _RECORD | {"relation", "relation_revision", "operation_anchor", "approval", "group_admission",
                            "projection_marker"},
}


# Parent/child keys are also read by SQLite when enforcing foreign keys. No
# callback needs the held bytes, historical outcomes, receipts or operation state.
_KEYS = {
    "operation": {"operation_pk", "domain_id", "actor_id"},
    "commit_log": {"seq", "actor_id"},
    "held_response": set(), "receipt": set(), "operation_outcome": set(), "commit_seal": set(),
    "source_capture": {"source_id", "revision", "domain_id", "base_revision", "actor_id"},
    "record_revision": {"record_id", "revision", "domain_id", "type_key", "type_version",
                        "validated_catalog_version", "actor_id"},
    "request_attempt": {"attempt_id", "request_id"},
    "request_context": {"request_id"},
    "proposal_request": {"request_id", "domain_id", "requested_by", "catalog_version", "source_id",
                         "source_revision", "route_id", "route_revision"},
}
_READ_EXTRA = {
    "capture": {"source_capture": {"captured_at_us", "clock_status"}},
    "capture_correction": {"source_capture": {"channel", "submission_mode", "captured_at", "captured_at_us",
                                               "captured_literal", "clock_status", "event_time_expr", "declared_context"}},
    "manual_create": {"source_capture": {"captured_at_us", "clock_status"}},
    "manual_revise": {"source_capture": {"captured_at_us", "clock_status"}},
    "dispatch": {"request_attempt": {"attempt_state"}, "request_context": {"context_digest", "context_canonical"},
                 "held_response": {"held_id"}},
    "ingest": {"request_attempt": {"attempt_state", "dispatch_authority_digest"},
               "held_response": {"held_id"}},
}
_UPDATE = {
    "grant_revoke": {"grant_"}, "policy_revise": {"grant_", "domain"},
    "dispatch": {"request_attempt"}, "ingest": {"request_attempt"},
    "incident_resolve": {"integrity_incident"}, "admission": {"approval"},
    "review_edit": {"approval"},
}


def refusal(rule: str) -> PrimsError:
    return PrimsError("STORE_CONSTRAINT", "transaction control belongs to the kernel", rule=rule)


class KernelGuard:
    """Per-connection kernel execution state plus its SQLite authorizer."""

    __slots__ = ("_conn", "mode", "denied", "kind")

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self.mode = OUTSIDE
        self.kind = None
        self.denied: str | None = None
        self._install()

    def _install(self) -> None:
        try:
            self._conn.set_authorizer(self._authorize)  # expires every prepared statement
        except sqlite3.ProgrammingError:  # closed connection: nothing left to guard
            pass

    def _authorize(self, action: int, arg1, arg2, db_name, trigger) -> int:
        mode = self.mode
        if mode == KERNEL:
            return sqlite3.SQLITE_OK
        if action in _WRITES and arg1 in RESERVED_TABLES:
            return self._deny("KERNEL_RESERVED")
        if mode == BODY:
            for codes, rule in _BODY_RULES:
                if action in codes:
                    return self._deny(rule)
            if action in _WRITES and arg1 not in _EFFECTS.get(self.kind, ()):
                return self._deny("KERNEL_RESERVED")
            if not trigger:
                if action == sqlite3.SQLITE_DELETE:
                    return self._deny("KERNEL_RESERVED")
                if action == sqlite3.SQLITE_UPDATE and arg1 not in _UPDATE.get(self.kind, ()):
                    return self._deny("KERNEL_RESERVED")
                if action == sqlite3.SQLITE_INSERT and self.kind in ("grant_revoke", "dispatch", "incident_resolve"):
                    # Dispatch is insert-free except for its immutable matched-request
                    # terminal outcome; the other restricted kinds stay insert-free.
                    if not (self.kind == "dispatch" and arg1 == "request_outcome"):
                        return self._deny("KERNEL_RESERVED")
                if action == sqlite3.SQLITE_INSERT and arg1 == "approval" \
                        and self.kind in ("review_reject", "review_defer"):
                    # The rejection trigger may prepare its scoped UPDATE approval;
                    # the callback itself never gets a direct approval INSERT.
                    return self._deny("KERNEL_RESERVED")
                if action == sqlite3.SQLITE_READ:
                    if arg1.startswith("fts_"):
                        return self._deny("KERNEL_RESERVED")
                    if arg1 in _KEYS and arg2 not in _KEYS[arg1]:
                        if arg2 not in _READ_EXTRA.get(self.kind, {}).get(arg1, ()):
                            return self._deny("KERNEL_RESERVED")
        return sqlite3.SQLITE_OK

    def _deny(self, rule: str) -> int:
        if self.denied is None:
            self.denied = rule
        return sqlite3.SQLITE_DENY

    @property
    def busy(self) -> bool:
        return self.mode != OUTSIDE

    def require_idle(self) -> None:
        """Refuse a nested kernel entry, whatever ``in_transaction`` says."""
        if self.mode != OUTSIDE:
            self._deny("NESTED_TRANSACTION")
            raise PrimsError("STORE_CONSTRAINT", "a kernel transaction is already running on this handle",
                             rule="NESTED_TRANSACTION")

    @contextmanager
    def section(self):
        """The kernel's own transaction: ``outside`` → ``kernel`` → ``outside`` (statements expired)."""
        self.require_idle()
        self.mode, self.denied = KERNEL, None
        try:
            yield self
        finally:
            self.mode = OUTSIDE
            self._install()

    @contextmanager
    def body(self, kind):
        """A transaction callback inside :meth:`section`: ``kernel`` → ``body`` → ``kernel``."""
        if self.mode != KERNEL:
            raise refusal("NESTED_TRANSACTION")
        self.kind = kind
        self.mode = BODY
        self._install()
        try:
            yield self
        finally:
            self.mode = KERNEL
            self.kind = None
            self._install()
