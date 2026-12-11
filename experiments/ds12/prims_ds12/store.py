"""Store genesis/open, process-level writer exclusion, identity and lineage.

Exploration mechanism: one primary writer per physical store, enforced by an OS
byte-range/advisory lock on a sidecar file plus SQLite BEGIN IMMEDIATE
transactions. Not a distributed fence and not an anti-cloning guarantee.
"""

from __future__ import annotations

import json
import os
import sqlite3
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import CATALOG_VERSION, SCHEMA_VERSION, diagnostics
from .schema import DDL

DB_NAME = "store.sqlite"
LOCK_NAME = "store.lock"
DESCRIPTOR_NAME = "store-descriptor.json"

ROLE_PRIMARY = "primary"
ROLE_RESTORE_INSPECTION = "restore_inspection"


class PrimsError(Exception):
    """Typed, non-success outcome. `outcome` is one of:
    rejected, held, conflict, denied, unavailable, locked, unsupported."""

    def __init__(self, outcome: str, code: str, message: str, **detail):
        super().__init__(f"{outcome}/{code}: {message}")
        self.outcome = outcome
        self.code = code
        self.message = message
        self.detail = detail

    def as_dict(self):
        return {"outcome": self.outcome, "code": self.code, "message": self.message, **self.detail}


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def inside_git_checkout(path: Path) -> bool:
    p = path.resolve()
    for candidate in (p, *p.parents):
        if (candidate / ".git").exists():
            return True
    return False


def ensure_fresh_owned_dir(path: Path, purpose: str) -> Path:
    """Create a new directory exclusively; never reuse or overwrite."""
    path = Path(path)
    if inside_git_checkout(path.parent if not path.exists() else path):
        raise PrimsError("unsupported", "inside_repository",
                         f"{purpose} must be outside any Git checkout")
    try:
        path.mkdir(parents=False, exist_ok=False)
    except FileExistsError:
        raise PrimsError("conflict", "target_exists",
                         f"{purpose} target already exists; refusing to reuse or overwrite")
    except FileNotFoundError:
        raise PrimsError("unavailable", "parent_missing", f"{purpose} parent directory missing")
    return path


class _WriterLock:
    def __init__(self, path: Path):
        self.path = path
        self.fd = None

    def acquire(self):
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(fd, 0, os.SEEK_SET)
                msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            raise PrimsError("locked", "writer_active",
                             "another process/handle holds the store writer lock; no write performed")
        self.fd = fd
        diagnostics.event(diagnostics.logging.DEBUG, "store", "store.lock_acquired")

    def release(self):
        if self.fd is None:
            return
        try:
            if os.name == "nt":
                import msvcrt
                os.lseek(self.fd, 0, os.SEEK_SET)
                msvcrt.locking(self.fd, msvcrt.LK_UNLCK, 1)
            else:
                import fcntl
                fcntl.flock(self.fd, fcntl.LOCK_UN)
        finally:
            os.close(self.fd)
            self.fd = None
            diagnostics.event(diagnostics.logging.DEBUG, "store", "store.lock_released")


def _connect(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path), isolation_level=None)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")
    conn.execute("PRAGMA synchronous = FULL")
    return conn


class Store:
    """An opened store holding the exclusive writer lock for its lifetime."""

    def __init__(self, root: Path, conn: sqlite3.Connection, lock: _WriterLock):
        self.root = root
        self.conn = conn
        self._lock = lock
        self.meta = self._load_meta()
        self.fault_hook = None  # test-only failure injection: callable(stage)
        self._txn_seq = None

    # ---- lifecycle -------------------------------------------------------
    @classmethod
    @diagnostics.instrumented("store", "store_genesis")
    def genesis(cls, root: Path, owner: str, domain_label: str) -> "Store":
        root = ensure_fresh_owned_dir(Path(root), "store root")
        lock = _WriterLock(root / LOCK_NAME)
        lock.acquire()
        try:
            conn = _connect(root / DB_NAME)
            store_id, instance_id, lineage_id = new_id("store"), new_id("inst"), new_id("lin")
            conn.execute("BEGIN IMMEDIATE")
            for stmt in [s for s in DDL.split(";") if s.strip()]:
                conn.execute(stmt)
            meta = {
                "store_id": store_id,
                "store_instance_id": instance_id,
                "lineage_id": lineage_id,
                "parent_lineage_id": "",
                "parent_cutoff_seq": "",
                "role": ROLE_PRIMARY,
                "schema_version": str(SCHEMA_VERSION),
                "catalog_version": CATALOG_VERSION,
                "genesis_owner": owner,
            }
            conn.executemany("INSERT INTO store_meta(key, value) VALUES (?, ?)", meta.items())
            seq = conn.execute(
                "INSERT INTO commit_log(lineage_id, kind, ref, recorded_utc) VALUES (?,?,?,?)",
                (lineage_id, "genesis", store_id, utc_now()),
            ).lastrowid
            domain_id = new_id("dom")
            conn.execute("INSERT INTO domain VALUES (?,?,?)", (domain_id, domain_label, seq))
            conn.execute(
                "INSERT INTO grant_ VALUES (?,?,?,?,0,?)",
                (new_id("grant"), domain_id, owner,
                 json.dumps(["capture", "query", "propose", "review", "admit", "native", "backup"]), seq),
            )
            conn.execute("COMMIT")
            diagnostics.txn("committed", seq)
            _write_descriptor(root, meta)
        except BaseException:
            lock.release()
            raise
        diagnostics.note(role=ROLE_PRIMARY, store_schema=SCHEMA_VERSION)
        return cls(root, conn, lock)

    @classmethod
    @diagnostics.instrumented("store", "store_open")
    def open(cls, root: Path) -> "Store":
        root = Path(root)
        db_path = root / DB_NAME
        if not db_path.is_file():
            raise PrimsError("unavailable", "no_store", "no store database at the given root")
        lock = _WriterLock(root / LOCK_NAME)
        lock.acquire()
        try:
            conn = _connect(db_path)
            store = cls(root, conn, lock)
            store._check_descriptor()
            ok = conn.execute("PRAGMA quick_check").fetchone()[0]
            if ok != "ok":
                raise PrimsError("held", "integrity", "store failed quick_check; writes held")
            if store.meta["schema_version"] != str(SCHEMA_VERSION):
                raise PrimsError("unsupported", "schema_version", "unsupported schema version")
        except BaseException:
            lock.release()
            raise
        diagnostics.note(role=store.meta.get("role"), store_schema=SCHEMA_VERSION)
        return store

    def close(self):
        try:
            self.conn.close()
        finally:
            self._lock.release()
            diagnostics.event(diagnostics.logging.INFO, "store", "store.closed")

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- identity --------------------------------------------------------
    def _load_meta(self) -> dict:
        return {r["key"]: r["value"] for r in self.conn.execute("SELECT key, value FROM store_meta")}

    def _check_descriptor(self):
        path = self.root / DESCRIPTOR_NAME
        try:
            desc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            raise PrimsError("held", "descriptor_missing", "store descriptor missing/unreadable; writes held")
        for key in ("store_id", "store_instance_id", "lineage_id", "role"):
            if desc.get(key) != self.meta.get(key):
                raise PrimsError("held", "descriptor_mismatch",
                                 f"descriptor {key} does not match database; writes held")

    def identity(self) -> dict:
        keys = ("store_id", "store_instance_id", "lineage_id", "parent_lineage_id",
                "parent_cutoff_seq", "role", "schema_version", "catalog_version")
        return {k: self.meta.get(k, "") for k in keys}

    @property
    def writable(self) -> bool:
        return self.meta.get("role") == ROLE_PRIMARY

    def require_writable(self):
        if not self.writable:
            raise PrimsError("held", "not_primary",
                             f"store role is {self.meta.get('role')!r}; ordinary writes and admission "
                             "are refused (no automatic promotion)")

    # ---- transactions ----------------------------------------------------
    def begin(self):
        self.conn.execute("BEGIN IMMEDIATE")
        self._txn_seq = None
        diagnostics.txn("begin")

    def commit(self):
        try:
            self.conn.execute("COMMIT")
        except BaseException:
            diagnostics.txn("commit_failed")  # state uncertain until reconciled with the store
            raise
        diagnostics.txn("committed", self._txn_seq)  # only after COMMIT returned

    def rollback(self):
        if self.conn.in_transaction:
            self.conn.execute("ROLLBACK")
            diagnostics.txn("rolled_back")

    def log(self, kind: str, ref: str) -> int:
        self._txn_seq = self.conn.execute(
            "INSERT INTO commit_log(lineage_id, kind, ref, recorded_utc) VALUES (?,?,?,?)",
            (self.meta["lineage_id"], kind, ref, utc_now()),
        ).lastrowid
        return self._txn_seq

    def fault(self, stage: str):
        diagnostics.stage(stage)
        if self.fault_hook is not None:
            self.fault_hook(stage)

    def last_seq(self) -> int:
        row = self.conn.execute("SELECT max(seq) FROM commit_log").fetchone()
        return row[0] or 0


def _write_descriptor(root: Path, meta: dict):
    desc = {k: meta[k] for k in ("store_id", "store_instance_id", "lineage_id", "role")}
    tmp = root / (DESCRIPTOR_NAME + ".tmp")
    with open(tmp, "x", encoding="utf-8") as fh:
        json.dump(desc, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, root / DESCRIPTOR_NAME)  # replaces only our own descriptor


def write_descriptor(root: Path, meta: dict):
    _write_descriptor(root, meta)
