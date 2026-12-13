"""Store genesis, safe open and DEV-only synthetic separation (SC §3; authority report A/B).

Layout of a store directory (never inside a source repository)::

    prims-store.sqlite3 (+ -wal/-shm sidecars)   authoritative database
    store.lock                                   single-writer process lock
    store-descriptor.json                        identity descriptor (redundant, checked on open)
    setup-intent.json                            transient genesis intent (retry/reconcile)

R1 is synthetic-only: a store can only be created and opened as a DEV
synthetic store inside an explicitly prepared DEV root (a directory holding
``PRIMS-DEV-ROOT.json``). Creating or opening a real (non-DEV) store raises
``STORE_REAL_USE_NOT_AUTHORIZED``; the DEV root refuses repositories and
non-empty unmarked directories.

Genesis order: validate target → exclusive setup intent (pre-generated IDs)
→ lock → pragmas → ``BEGIN IMMEDIATE`` → DDL → genesis rows → ``COMMIT`` →
descriptor (temp + fsync + replace) → remove intent. A retry with the same
``setup_id`` reconciles instead of creating a second identity.

Open checks O-01..O-12 run before any service call; a failed hard check
refuses the open, a failed soft check opens the store ``held`` (reads only,
writes refused with ``INT_INCIDENT_OPEN`` / ``STORE_NOT_WRITABLE``).
"""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable

import prims
from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_operation_id, new_id
from prims.core.text import require_text
from prims.store import connection, integrity, schema
from prims.store.kernel_guard import KernelGuard
from prims.store.lock import WriterLock

DB_NAME = "prims-store.sqlite3"
DESCRIPTOR_NAME = "store-descriptor.json"
INTENT_NAME = "setup-intent.json"
DEV_ROOT_MARKER = "PRIMS-DEV-ROOT.json"
DEV_ROOT_ENV = "PRIMS_DEV_ROOT"
DESCRIPTOR_FORMAT = "prims.store.descriptor/1"
INTENT_FORMAT = "prims.store.setup-intent/1"
DEV_ROOT_FORMAT = "prims.dev-root/1"
OWNER_CAPABILITIES = ("capture", "read", "search", "propose", "review", "admit", "correct", "manage_files", "backup",
                      "restore", "export", "setup_repair")  # never ai_egress at genesis

Clock = Callable[[], datetime]


def system_clock() -> datetime:
    return datetime.now(timezone.utc)


def fmt_utc(value: datetime, timespec: str = "microseconds") -> str:
    return value.astimezone(timezone.utc).isoformat(timespec=timespec).replace("+00:00", "Z")


# ---------------------------------------------------------------------------
# Filesystem helpers


def _check_single_link(target: Path) -> None:
    """The writer lock lives beside the database. A database reachable under a second name (hard link or
    symbolic link) would get a second lock and a second WAL, so it is refused (AUT-01)."""
    for name in (DB_NAME, DB_NAME + "-wal", DB_NAME + "-shm"):
        path = target / name
        if path.is_symlink():
            raise PrimsError("STORE_PROFILE_MISMATCH", "store files must not be links", rule="link")
        try:
            links = os.stat(path).st_nlink
        except FileNotFoundError:
            continue
        if links != 1:
            raise PrimsError("STORE_PROFILE_MISMATCH", "store files must not be links", rule="link")


def _inside_repository(path: Path) -> bool:
    p = path.resolve()
    return any((parent / ".git").exists() for parent in (p, *p.parents))


def _write_atomic(path: Path, data: bytes) -> None:
    tmp = path.with_name(path.name + ".tmp-" + secrets.token_hex(4))
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)
    os.replace(tmp, path)


def _write_exclusive(path: Path, data: bytes) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0), 0o600)
    try:
        os.write(fd, data)
        os.fsync(fd)
    finally:
        os.close(fd)


def _read_json(path: Path, code: str) -> dict:
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        raise PrimsError(code, "store metadata file is missing") from None
    except OSError:
        raise PrimsError(code, "store metadata file is not readable") from None
    try:
        value = canonical.strict_loads(raw)
    except PrimsError:
        raise PrimsError(code, "store metadata file is malformed") from None
    if not isinstance(value, dict):
        raise PrimsError(code, "store metadata file is malformed")
    return value


# ---------------------------------------------------------------------------
# DEV root


def prepare_dev_root(path: str | os.PathLike) -> Path:
    """Mark an empty (or already marked) directory as a DEV synthetic root."""
    root = Path(path)
    if _inside_repository(root if root.exists() else root.parent):
        raise PrimsError("STORE_INSIDE_REPOSITORY", "a DEV root must not be inside a source repository")
    if not root.parent.exists():
        raise PrimsError("STORE_PARENT_MISSING", "the DEV root parent does not exist")
    root.mkdir(exist_ok=True)
    marker = root / DEV_ROOT_MARKER
    if marker.exists():
        _check_marker(root)
        return root.resolve()
    if any(root.iterdir()):
        raise PrimsError("STORE_REAL_PATH_CONFLICT", "a non-empty unmarked directory cannot become a DEV root")
    _write_exclusive(marker, canonical.canonical_bytes({"format": DEV_ROOT_FORMAT, "synthetic_only": True}))
    return root.resolve()


def _check_marker(root: Path) -> None:
    value = _read_json(root / DEV_ROOT_MARKER, "STORE_DEV_PATH_REQUIRED")
    if value != {"format": DEV_ROOT_FORMAT, "synthetic_only": True}:
        raise PrimsError("STORE_DEV_PATH_REQUIRED", "the DEV root marker is not recognized")


def _dev_root(dev_root: str | os.PathLike | None) -> Path:
    chosen = dev_root if dev_root is not None else os.environ.get(DEV_ROOT_ENV)
    if not chosen:
        raise PrimsError("STORE_DEV_PATH_REQUIRED", "a prepared DEV root is required in R1")
    root = Path(chosen)
    if not (root / DEV_ROOT_MARKER).is_file():
        raise PrimsError("STORE_DEV_PATH_REQUIRED", "a prepared DEV root is required in R1")
    _check_marker(root)
    if _inside_repository(root):
        raise PrimsError("STORE_INSIDE_REPOSITORY", "a DEV root must not be inside a source repository")
    return root.resolve()


def _check_placement(store_dir: Path, dev: bool, dev_root) -> Path:
    if not dev:
        raise PrimsError("STORE_REAL_USE_NOT_AUTHORIZED", "real (non-synthetic) stores are not authorized in R1")
    root = _dev_root(dev_root)
    target = Path(store_dir).resolve()
    if target == root or root not in target.parents:
        raise PrimsError("STORE_DEV_PATH_REQUIRED", "the store must be inside the prepared DEV root")
    if _inside_repository(target if target.is_dir() else target.parent):
        raise PrimsError("STORE_INSIDE_REPOSITORY", "a store must not be inside a source repository")
    return target


# ---------------------------------------------------------------------------
# Store handle


@dataclass
class StoreIdentity:
    store_id: str
    store_instance_id: str
    lineage_id: str
    dev_profile: bool


@dataclass
class Store:
    """An open store held by this process.

    Owns one SQLite connection (thread-confined) and the writer lock. ``mode``
    is ``writable``, ``read_only`` (requested, or retired/recovery roles) or
    ``held`` (integrity findings; writes refused until resolved).
    """

    path: Path
    conn: sqlite3.Connection
    lock: WriterLock
    identity: StoreIdentity
    mode: str
    clock: Clock = system_clock
    held_reasons: tuple = ()
    closed: bool = field(default=False)
    #: Kernel execution state and statement authorizer (RP02 R02-02); installed at open.
    guard: KernelGuard | None = field(default=None, repr=False)

    def now(self) -> datetime:
        value = self.clock()
        if value.tzinfo is None:
            raise AssertionError("clock must be timezone-aware")
        return value.astimezone(timezone.utc)

    def require_open(self) -> None:
        if self.closed:
            raise PrimsError("STORE_CLOSED", "the store is closed")

    def require_writable(self) -> None:
        self.require_open()
        if self.mode == "held":
            raise PrimsError("INT_INCIDENT_OPEN", "the store is held by an integrity finding", mode=self.mode)
        if self.mode != "writable":
            raise PrimsError("STORE_NOT_WRITABLE", "the store is not writable in this mode", mode=self.mode)

    def close(self) -> None:
        if self.closed:
            return
        self.closed = True
        try:
            self.conn.close()
        finally:
            self.lock.release()

    def __enter__(self) -> "Store":
        return self

    def __exit__(self, *exc) -> None:
        self.close()


# ---------------------------------------------------------------------------
# Genesis


def _genesis(conn: sqlite3.Connection, intent: dict, *, dev: bool, now: datetime) -> dict:
    now_s = fmt_utc(now)
    store_id, inst, lin = intent["store_id"], intent["store_instance_id"], intent["lineage_id"]
    actor, dom, op = intent["actor_id"], intent["domain_id"], intent["operation_pk"]
    conn.execute("BEGIN IMMEDIATE")
    try:
        schema.apply_schema(conn)
        conn.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                     "committed_utc) VALUES (?, 'genesis', ?, ?, 1, ?)", (lin, op, actor, now_s))
        seq = conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]
        for issuer, description in schema.SEEDED_ISSUERS:
            conn.execute("INSERT INTO operation_issuer VALUES (?, ?, ?)", (issuer, description, seq))
        conn.execute("INSERT INTO actor VALUES (?, 'person', ?, ?)", (actor, intent["owner_label"], seq))
        conn.execute("INSERT INTO lineage VALUES (?, ?, ?, 1, 'genesis', ?, NULL, NULL, NULL, NULL, ?, ?)",
                     (lin, store_id, inst, op, now_s, seq))
        conn.execute("INSERT INTO store_meta VALUES (1, ?, ?, 'primary', ?, ?, ?, ?, ?, ?, ?)",
                     (store_id, inst, lin, schema.SCHEMA_VERSION, prims.CANONICAL_PROFILE, prims.CANONICAL_PROFILE,
                      1 if dev else 0, now_s, seq))
        conn.execute("INSERT INTO writer_designation VALUES (?, 'active', ?, ?)", (lin, seq, seq))
        conn.execute("INSERT INTO domain VALUES (?, ?, 1, 'active', 1, ?, ?)", (dom, intent["domain_label"], seq, seq))
        conn.execute("INSERT INTO domain_policy VALUES (?, 1, 'owner_local', NULL, 'durable_local', ?, NULL, ?)",
                     (dom, now_s, seq))
        conn.execute("INSERT INTO operation VALUES (?, ?, ?, ?, 'cli', ?, 'genesis', ?, ?, 'started', ?, ?)",
                     (op, inst, lin, dom, actor, intent["setup_id"],
                      canonical.digest("prims.store.operation_payload/1", _intent_payload(intent)), seq, seq))
        for cap in OWNER_CAPABILITIES:
            conn.execute("INSERT INTO grant_ VALUES (?, ?, 1, ?, ?, NULL, NULL, 'active', NULL, ?, ?, ?)",
                         (new_id("grant"), dom, actor, cap, op, seq, seq))
        conn.execute("INSERT INTO schema_migration VALUES (?, NULL, ?, ?, ?, 'genesis', ?)",
                     (schema.SCHEMA_VERSION, schema.schema_digest(), prims.__version__, seq, seq))
        conn.execute(schema.fts_table_ddl(1))
        conn.execute("INSERT INTO projection_state VALUES (?, 0, ?)", (dom, now_s))
        receipt = {
            "schema": "prims.store.local_receipt/1",
            "operation": {"kind": "genesis", "operation_id": intent["setup_id"], "operation_pk": op},
            "store_id": store_id, "store_instance_id": inst, "lineage_id": lin, "domain_id": dom, "actor_id": actor,
            "commit_seq": seq, "committed_utc": now_s,
        }
        conn.execute("INSERT INTO receipt VALUES (?, ?, 'local', 'prims.store.local_receipt/1', ?, ?, ?, ?)",
                     (new_id("rcpt"), op, canonical.canonical_text(receipt),
                      canonical.digest("prims.store.local_receipt/1", receipt), seq, seq))
        conn.execute("INSERT INTO commit_seal VALUES (?)", (seq,))
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return receipt


def _intent_payload(intent: dict) -> dict:
    return {k: intent[k] for k in ("setup_id", "owner_label", "domain_label")}


def create_store(store_dir: str | os.PathLike, *, owner_label: str, domain_label: str, dev: bool = True,
                 dev_root: str | os.PathLike | None = None, setup_id: str | None = None,
                 clock: Clock = system_clock) -> dict:
    """Create a DEV synthetic store. Returns IDs and the genesis receipt (no paths)."""
    connection.require_features()
    owner_label = require_text(owner_label, "owner_label", max_len=200)
    domain_label = require_text(domain_label, "domain_label", max_len=200)
    if setup_id is not None and not is_operation_id(setup_id):
        raise PrimsError("VAL_INVALID", "invalid setup id", field="setup_id")
    target = _check_placement(Path(store_dir), dev, dev_root)
    if not target.parent.exists():
        raise PrimsError("STORE_PARENT_MISSING", "the store parent directory does not exist")
    intent_path = target / INTENT_NAME
    reconciled = False
    if target.exists():
        if not target.is_dir():
            raise PrimsError("STORE_TARGET_EXISTS", "the target exists and is not a directory")
        if intent_path.exists():
            intent = _read_json(intent_path, "STORE_TARGET_EXISTS")
            if setup_id is None or intent.get("setup_id") != setup_id or intent.get("format") != INTENT_FORMAT:
                raise PrimsError("STORE_TARGET_EXISTS", "the target holds another setup")
            if (intent.get("owner_label"), intent.get("domain_label")) != (owner_label, domain_label):
                raise PrimsError("STORE_TARGET_EXISTS", "the setup id was used with different labels",
                                 field="label")
            reconciled = True
        elif any(target.iterdir()):
            raise PrimsError("STORE_TARGET_EXISTS", "the target directory is not empty")
        else:
            intent = None
    else:
        target.mkdir()
        intent = None
    if intent is None:
        intent = {
            "format": INTENT_FORMAT, "setup_id": setup_id or new_id("op"), "store_id": new_id("store"),
            "store_instance_id": new_id("inst"), "lineage_id": new_id("lin"), "actor_id": new_id("actor"),
            "domain_id": new_id("dom"), "operation_pk": new_id("op"), "owner_label": owner_label,
            "domain_label": domain_label,
        }
        try:
            _write_exclusive(intent_path, canonical.canonical_bytes(intent))
        except FileExistsError:
            raise PrimsError("STORE_TARGET_EXISTS", "a concurrent setup holds the target") from None
    for key in ("store_id", "store_instance_id", "lineage_id", "actor_id", "domain_id", "operation_pk"):
        if not is_id(intent.get(key)):
            raise PrimsError("STORE_DESCRIPTOR_MISMATCH", "the setup intent is malformed")
    lock = WriterLock(target).acquire()
    try:
        _check_single_link(target)
        try:
            conn = connection.connect(target / DB_NAME, create=True)
        except sqlite3.Error:
            raise PrimsError("OP_FAILED_NO_EFFECT", "the store database could not be created", stage="genesis",
                             setup_id=intent["setup_id"]) from None
        try:
            has_meta = conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'store_meta'").fetchone()[0]
            if has_meta:
                row = conn.execute("SELECT store_id, store_instance_id, current_lineage_id FROM store_meta").fetchone()
                if row != (intent["store_id"], intent["store_instance_id"], intent["lineage_id"]):
                    raise PrimsError("STORE_DESCRIPTOR_MISMATCH", "the database belongs to another setup")
                text = conn.execute("SELECT receipt_canonical FROM receipt r JOIN operation o USING (operation_pk) "
                                    "WHERE o.operation_kind = 'genesis'").fetchone()[0]
                receipt = json.loads(text)
                reconciled = True
            else:
                if conn.execute("SELECT count(*) FROM sqlite_master").fetchone()[0]:
                    raise PrimsError("STORE_INTEGRITY_CHECK_FAILED", "the database holds unexpected objects")
                try:
                    receipt = _genesis(conn, intent, dev=dev, now=clock())
                except sqlite3.Error:
                    # _genesis rolled back: no store exists; the intent is kept for a same-setup_id retry.
                    raise PrimsError("OP_FAILED_NO_EFFECT", "genesis did not complete", stage="genesis",
                                     setup_id=intent["setup_id"]) from None
        finally:
            conn.close()
        descriptor = {
            "format": DESCRIPTOR_FORMAT, "store_id": intent["store_id"],
            "store_instance_id": intent["store_instance_id"], "lineage_id": intent["lineage_id"],
            "schema_version": schema.SCHEMA_VERSION, "canonical_profile": prims.CANONICAL_PROFILE,
            "dev_profile": bool(dev),
        }
        try:
            _write_atomic(target / DESCRIPTOR_NAME, canonical.canonical_bytes(descriptor))
            intent_path.unlink(missing_ok=True)
        except OSError:
            # Genesis is committed; only the descriptor step is missing. Retry with this setup id.
            raise PrimsError("STORE_DESCRIPTOR_MISSING", "the store was created but its setup is unfinished",
                             stage="descriptor", setup_id=intent["setup_id"], reconciliation_required=True) from None
    finally:
        lock.release()
    return {"store_id": intent["store_id"], "store_instance_id": intent["store_instance_id"],
            "lineage_id": intent["lineage_id"], "actor_id": intent["actor_id"], "domain_id": intent["domain_id"],
            "reconciled": reconciled, "receipt": receipt}


# ---------------------------------------------------------------------------
# Open


def open_store(store_dir: str | os.PathLike, *, dev: bool = True, dev_root: str | os.PathLike | None = None,
               read_only: bool = False, clock: Clock = system_clock, full_check: bool = False) -> Store:
    """Open with checks O-01..O-12 (see module docstring)."""
    connection.require_features()
    target = _check_placement(Path(store_dir), dev, dev_root)                     # O-01/O-02 placement, profile
    if not target.is_dir():
        raise PrimsError("STORE_NOT_FOUND", "the store is not available")
    if (target / INTENT_NAME).exists():
        raise PrimsError("STORE_DESCRIPTOR_MISSING", "an unfinished setup must be reconciled first")
    descriptor = _read_json(target / DESCRIPTOR_NAME, "STORE_DESCRIPTOR_MISSING")  # O-01 descriptor
    if descriptor.get("format") != DESCRIPTOR_FORMAT:
        raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "unknown descriptor format", stage="descriptor")
    if descriptor.get("dev_profile") is not True:
        raise PrimsError("STORE_REAL_USE_NOT_AUTHORIZED", "real (non-synthetic) stores are not authorized in R1")
    if not (target / DB_NAME).is_file():                                          # O-03
        raise PrimsError("STORE_NOT_FOUND", "the store database is not available")
    lock = WriterLock(target).acquire()                                            # O-04 (no read-only fallback)
    try:
        _check_single_link(target)
        try:
            conn = connection.connect(target / DB_NAME)                            # O-05 pragmas + readback
        except sqlite3.DatabaseError:
            raise PrimsError("STORE_INTEGRITY_CHECK_FAILED", "the database cannot be read") from None
        try:
            store = _checked_open(target, conn, lock, descriptor, read_only=read_only, clock=clock,
                                  full_check=full_check)
        except sqlite3.DatabaseError:
            conn.close()
            raise PrimsError("STORE_INTEGRITY_CHECK_FAILED", "the database failed its integrity check") from None
        except BaseException:
            conn.close()
            raise
    except BaseException:
        lock.release()
        raise
    return store


def _checked_open(target, conn, lock, descriptor, *, read_only, clock, full_check) -> Store:
    if conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'store_meta'").fetchone()[0] != 1:
        raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "not a PRIMS store", stage="schema")
    meta = conn.execute("SELECT store_id, store_instance_id, current_lineage_id, store_role, schema_version, "
                        "canonical_profile, dev_profile FROM store_meta").fetchone()
    if meta is None:
        raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "not a PRIMS store", stage="schema")
    store_id, inst, lin, role, version, profile, dev_profile = meta
    if version != schema.SCHEMA_VERSION or profile != prims.CANONICAL_PROFILE:           # O-07
        raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "unsupported schema version or profile", stage="version")
    recorded = conn.execute("SELECT migration_digest FROM schema_migration WHERE to_version = ?",
                            (schema.SCHEMA_VERSION,)).fetchone()
    if recorded is None or recorded[0] != schema.schema_digest() or not integrity.schema_matches(conn):
        raise PrimsError("STORE_SCHEMA_UNSUPPORTED", "the schema does not match this build", stage="ddl")
    if (descriptor.get("store_id"), descriptor.get("store_instance_id"), descriptor.get("lineage_id"),
            descriptor.get("schema_version")) != (store_id, inst, lin, version):         # O-06
        raise PrimsError("STORE_DESCRIPTOR_MISMATCH", "descriptor and database identity differ")
    if dev_profile != 1:
        raise PrimsError("STORE_PROFILE_MISMATCH", "descriptor and database profile differ")
    check = "PRAGMA integrity_check" if full_check else "PRAGMA quick_check"                # O-08
    if conn.execute(check).fetchone()[0] != "ok" or conn.execute("PRAGMA foreign_key_check").fetchone():
        raise PrimsError("STORE_INTEGRITY_CHECK_FAILED", "the database failed its integrity check")
    lineage = conn.execute("SELECT l.store_instance_id, d.designation_state FROM lineage l JOIN writer_designation d "
                           "USING (lineage_id) WHERE l.lineage_id = ?", (lin,)).fetchone()     # O-09
    if lineage is None or lineage[0] != inst:
        raise PrimsError("STORE_DESCRIPTOR_MISMATCH", "the current lineage is inconsistent")
    designation = lineage[1]
    reasons = []
    if role == "primary" and designation == "active":
        mode = "read_only" if read_only else "writable"
    elif role in ("retired", "recovery_isolated", "restore_inspection") or designation in ("retired",
                                                                                            "recovery_isolated"):
        mode = "read_only"
    else:
        mode, reasons = "held", ["designation"]
    if integrity.pointer_mismatches(conn):                                                  # O-10
        mode, reasons = "held", reasons + ["pointer_mismatch"]
    if not integrity.fts_tables_match(conn):
        mode, reasons = "held", reasons + ["projection_tables"]
    if integrity.unfinished_operations(conn):                                               # O-11
        mode, reasons = "held", reasons + ["unfinished_operation"]
    if integrity.open_incidents(conn):                                                      # O-12
        mode, reasons = "held", reasons + ["open_incident"]
    identity = StoreIdentity(store_id, inst, lin, True)
    return Store(target, conn, lock, identity, mode, clock, tuple(reasons), guard=KernelGuard(conn))
