"""SQLite connection policy for a PRIMS store (SC §1, authority report O-05).

- ``isolation_level=None``: the store layer issues ``BEGIN IMMEDIATE`` /
  ``COMMIT`` / ``ROLLBACK`` explicitly; Python never opens implicit
  transactions.
- ``PRAGMA foreign_keys=ON`` before any transaction, read back; never
  switched off and ``defer_foreign_keys`` is never used.
- WAL journal with ``synchronous=FULL`` (read back). Durability claims are
  limited to what SQLite reports after ``COMMIT`` returns on this host; no
  stronger claim (power-loss guarantees of the device, remote storage) is
  made.
- ``trusted_schema=OFF``: schema-embedded SQL may only use innocuous
  built-ins.
- Connections are owned by the thread that opened them
  (``check_same_thread=True``).
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

from prims.core.errors import PrimsError

MIN_SQLITE = (3, 37, 0)  # STRICT tables


def sqlite_features() -> dict:
    """Feature probe (no store access)."""
    out = {"sqlite_version": sqlite3.sqlite_version, "strict": sqlite3.sqlite_version_info >= MIN_SQLITE}
    probe = sqlite3.connect(":memory:")
    try:
        try:
            probe.execute("SELECT json_valid('{}')")
            out["json"] = True
        except sqlite3.Error:
            out["json"] = False
        try:
            probe.execute("CREATE VIRTUAL TABLE t USING fts5(x, tokenize='trigram')")
            out["fts5_trigram"] = True
        except sqlite3.Error:
            out["fts5_trigram"] = False
    finally:
        probe.close()
    return out


def require_features() -> None:
    f = sqlite_features()
    if not (f["strict"] and f["json"] and f["fts5_trigram"]):
        raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "the SQLite runtime lacks a required feature",
                         stage="sqlite_features")


def _uri(path: Path, mode: str) -> str:
    return path.resolve().as_uri() + f"?mode={mode}"


def connect(db_path: Path, *, create: bool = False) -> sqlite3.Connection:
    """Open the store database (never creates one unless ``create``)."""
    try:
        conn = sqlite3.connect(_uri(db_path, "rwc" if create else "rw"), uri=True, isolation_level=None,
                               check_same_thread=True)
    except sqlite3.OperationalError:
        raise PrimsError("STORE_NOT_FOUND", "store database is not available") from None
    try:
        configure(conn)
    except BaseException:
        conn.close()
        raise
    return conn


def configure(conn: sqlite3.Connection) -> None:
    """Apply and read back the mandatory pragmas (outside any transaction)."""
    if conn.in_transaction:
        raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "pragmas must be applied outside a transaction",
                         stage="pragmas")
    conn.execute("PRAGMA foreign_keys=ON")
    conn.execute("PRAGMA trusted_schema=OFF")
    conn.execute("PRAGMA recursive_triggers=ON")  # REPLACE deletes fire NO_DELETE guards (REL-01)
    conn.execute("PRAGMA busy_timeout=2000")
    mode = conn.execute("PRAGMA journal_mode=WAL").fetchone()[0]
    conn.execute("PRAGMA synchronous=FULL")
    checks = {
        "foreign_keys": (conn.execute("PRAGMA foreign_keys").fetchone()[0], 1),
        "journal_mode": (str(mode).lower(), "wal"),
        "synchronous": (conn.execute("PRAGMA synchronous").fetchone()[0], 2),
        "trusted_schema": (conn.execute("PRAGMA trusted_schema").fetchone()[0], 0),
        "recursive_triggers": (conn.execute("PRAGMA recursive_triggers").fetchone()[0], 1),
    }
    for name, (got, want) in checks.items():
        if got != want:
            raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "a mandatory pragma could not be applied",
                             stage="pragma_" + name)


def pragma_report(conn: sqlite3.Connection) -> dict:
    return {
        "foreign_keys": conn.execute("PRAGMA foreign_keys").fetchone()[0],
        "journal_mode": conn.execute("PRAGMA journal_mode").fetchone()[0],
        "synchronous": conn.execute("PRAGMA synchronous").fetchone()[0],
        "trusted_schema": conn.execute("PRAGMA trusted_schema").fetchone()[0],
        "recursive_triggers": conn.execute("PRAGMA recursive_triggers").fetchone()[0],
    }
