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
            "SQLITE_CREATE_VIEW", "SQLITE_CREATE_TEMP_VIEW"), "SCHEMA_CONTROL"),
)


def refusal(rule: str) -> PrimsError:
    return PrimsError("STORE_CONSTRAINT", "transaction control belongs to the kernel", rule=rule)


class KernelGuard:
    """Per-connection kernel execution state plus its SQLite authorizer."""

    __slots__ = ("_conn", "mode", "denied")

    def __init__(self, conn: sqlite3.Connection) -> None:
        self._conn = conn
        self.mode = OUTSIDE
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
    def body(self):
        """A transaction callback inside :meth:`section`: ``kernel`` → ``body`` → ``kernel``."""
        if self.mode != KERNEL:
            raise refusal("NESTED_TRANSACTION")
        self.mode = BODY
        self._install()
        try:
            yield self
        finally:
            self.mode = KERNEL


def guard_of(store) -> KernelGuard:
    """The store's guard, installed at open (a store without one is not kernel-managed)."""
    guard = getattr(store, "guard", None)
    if not isinstance(guard, KernelGuard):
        raise PrimsError("STORE_CONSTRAINT", "the store connection is not kernel-managed", rule="KERNEL_GUARD")
    return guard
