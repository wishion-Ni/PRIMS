"""WP01 store lifecycle on real on-disk stores: genesis, DEV-root separation, setup-intent
reconcile, open checks, single-writer lock, pragmas, read_only/held modes and LN-T retirement.

Contract sources: DS-12 §1 and §3 (identity, lineage, writer designation, retirement, writer
admission, no reactivation), DS-11.2 §3/§4 (bootstrap reconcile, writer exclusion),
R1_ENGINEERING_ACCEPTANCE LN-T, R1_IMPLEMENTATION_PACKAGES §2 (second-process write refusal,
D-02 DEV/real separation) and the facade contract (typed ``PrimsError`` failures).

Synthetic only. Every store, child script, fake ``.git`` marker and SQLite sidecar lives in a
case directory under the external lab root (``PRIMS_LAB_ROOT``). Retirement, quiescence and
incidents are written as properly formed kernel transactions on the store connection because
WP01 I-1 exposes no service for them (they belong to later packages).
"""

from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import threading
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest import mock

import prims
from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_operation_id, new_id
from prims.service.facade import INTERFACE_REVISION, PrimsFacade
from prims.store import connection, lifecycle, operations, schema
from prims.store.lifecycle import DB_NAME, DESCRIPTOR_NAME, DEV_ROOT_MARKER, INTENT_NAME, fmt_utc
from prims.store.lock import LOCK_NAME, WriterLock
from tests.support.storekit import session
from tests.support import PRODUCT_ROOT, load_fixture, new_case_dir, remove_case_dir, owner_of
from tests.support.storekit import SYNTHETIC_TEXT, FakeClock, synthetic_store

LOCAL_RECEIPT = "prims.store.local_receipt/1"
CAPTURED_AT = "2026-12-11T09:30:00+09:00"
SIDECARS = ("-wal", "-shm")
OWNER, DOMAIN = "Synthetic Owner", "Synthetic Domain"
COUNTED = ("commit_log", "operation", "receipt", "source_capture", "actor", "domain", "grant_", "domain_policy",
           "integrity_incident", "lineage", "writer_designation", "lineage_retirement", "catalog_version")

# ---------------------------------------------------------------------------
# Child scripts (written into the case directory, run with PYTHONPATH=product)

CHILD_HOLD = r'''
import sys
import time

from prims.service.facade import PrimsFacade

facade = PrimsFacade.open(sys.argv[1], dev_root=sys.argv[2])
sys.stdout.write("holding " + facade.store.mode + "\n")
sys.stdout.flush()
time.sleep(300)
'''

CHILD_CRASH_GENESIS = r'''
import os
import sys

from prims.store import lifecycle

stage, store_dir, dev_root, setup_id = sys.argv[1:5]


def die(*args, **kwargs):
    os._exit(17)


if stage == "before_database":
    lifecycle.connection.connect = die
elif stage == "inside_genesis_transaction":
    real_apply = lifecycle.schema.apply_schema

    def apply_then_die(conn):
        real_apply(conn)
        os._exit(17 if conn.in_transaction else 19)

    lifecycle.schema.apply_schema = apply_then_die
elif stage == "after_commit":
    lifecycle._write_atomic = die
else:
    os._exit(2)
lifecycle.create_store(store_dir, owner_label="Synthetic Owner", domain_label="Synthetic Domain",
                       dev_root=dev_root, setup_id=setup_id)
os._exit(3)
'''


def _child_env() -> dict:
    return dict(os.environ, PYTHONPATH=str(PRODUCT_ROOT), PYTHONIOENCODING="utf-8")


def _run_child(script: Path, *args: str, timeout: float = 60) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, "-X", "utf8", str(script), *args], cwd=str(PRODUCT_ROOT),
                          env=_child_env(), capture_output=True, timeout=timeout)


def _cli_doc(proc: subprocess.CompletedProcess) -> dict:
    return json.loads(proc.stdout.decode("utf-8"))


def _counts(conn: sqlite3.Connection) -> dict:
    return {t: conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in COUNTED}


def _one(conn: sqlite3.Connection, sql: str, *args):
    row = conn.execute(sql, args).fetchone()
    return None if row is None else row[0]


def _remove_sidecars(db: Path) -> None:
    for suffix in SIDECARS:
        p = db.with_name(db.name + suffix)
        if p.exists():
            p.unlink()


# ---------------------------------------------------------------------------
# Kernel transactions for procedures WP01 I-1 does not expose (quiesce, retire, incident)


def kernel_txn(store: lifecycle.Store, txn_kind: str, *, actor: str, domain: str, op_kind: str | None = None,
               op_id: str | None = None, body=None, receipt: bool = True) -> tuple[int, str | None]:
    """One properly formed ``BEGIN IMMEDIATE`` transaction on the store connection: a commit_log
    row, an optional ``cli`` operation (+ local receipt, which completes it), the body, seal, COMMIT.

    It stands in for kernel procedures I-1 does not expose, so it runs inside the kernel's private
    section (RP02 R02-02: ``commit_log``/``commit_seal`` writes are refused anywhere else)."""
    with session(store).guard.section():
        return _kernel_txn(store, txn_kind, actor=actor, domain=domain, op_kind=op_kind, op_id=op_id, body=body,
                           receipt=receipt)


def _kernel_txn(store, txn_kind, *, actor, domain, op_kind, op_id, body, receipt):
    conn = session(store).conn
    ident = store.identity
    now = fmt_utc(store.now())
    conn.execute("BEGIN IMMEDIATE")
    try:
        op = new_id("op") if op_kind else None
        conn.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                     "committed_utc) VALUES (?,?,?,?,1,?)", (ident.lineage_id, txn_kind, op, actor, now))
        seq = _one(conn, "SELECT max(seq) FROM commit_log")
        if op:
            payload = {"operation_kind": op_kind, "operation_id": op_id}
            conn.execute("INSERT INTO operation VALUES (?,?,?,?,'cli',?,?,?,?,'started',?,?)",
                         (op, ident.store_instance_id, ident.lineage_id, domain, actor, op_kind, op_id,
                          canonical.digest("prims.store.operation_payload/1", payload), seq, seq))
        if body is not None:
            body(conn, seq, op, now)
        if op and receipt:
            value = {"schema": LOCAL_RECEIPT, "operation": {"kind": op_kind, "operation_id": op_id},
                     "domain_id": domain, "commit_seq": seq, "committed_at": now}
            conn.execute("INSERT INTO receipt VALUES (?,?,'local',?,?,?,?,?)",
                         (new_id("rcpt"), op, LOCAL_RECEIPT, canonical.canonical_text(value),
                          canonical.digest(LOCAL_RECEIPT, value), seq, seq))
        conn.execute("INSERT INTO commit_seal VALUES (?)", (seq,))  # the transaction's last row seals it
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return seq, op


def quiesce(store: lifecycle.Store, actor: str, domain: str) -> int:
    """SC §3.2 handoff step 2: ``active -> quiescing`` as a receipted ``retire``-kind operation."""
    lin = store.identity.lineage_id

    def body(conn, seq, op, now):
        conn.execute("UPDATE writer_designation SET designation_state = 'quiescing', state_seq = ? "
                     "WHERE lineage_id = ?", (seq, lin))
    return kernel_txn(store, "retire", actor=actor, domain=domain, op_kind="retire", op_id="lnt-quiesce",
                      body=body)[0]


def retire(store: lifecycle.Store, actor: str, domain: str, cutoff_seq: int) -> tuple[int, str]:
    """SC §3.2 handoff steps 3-4: verified cutoff + ``retired`` + ``lineage_retirement`` in one txn."""
    lin = store.identity.lineage_id

    def body(conn, seq, op, now):
        fingerprint = canonical.digest("prims.store.semantic/1", {"lineage_id": lin, "cutoff_seq": cutoff_seq})
        conn.execute("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)",
                     (lin, cutoff_seq, fingerprint, op, now, seq))
        conn.execute("UPDATE writer_designation SET designation_state = 'retired', state_seq = ? "
                     "WHERE lineage_id = ?", (seq, lin))
        conn.execute("UPDATE store_meta SET store_role = 'retired'")
    return kernel_txn(store, "retire", actor=actor, domain=domain, op_kind="retire", op_id="lnt-retire",
                      body=body)


def record_incident(store: lifecycle.Store, actor: str, domain: str) -> int:
    """SC §11 T-INCIDENT: an open incident in its own short non-operation transaction."""
    def body(conn, seq, op, now):
        conn.execute("INSERT INTO integrity_incident VALUES (?, 'digest_mismatch', ?, 'synthetic-scope', ?, "
                     "'open', NULL, ?, ?)", (new_id("inc"), domain, seq, seq, seq))
    return kernel_txn(store, "incident", actor=actor, domain=domain, body=body)[0]


def write_calls(facade: PrimsFacade, actor: str, domain: str, source_id: str) -> dict:
    """Every write kind of the facade (plus the WP02 kernel primitive), each with a request that
    passes pre-transaction validation, so only the store mode can refuse it."""
    original = {"encoding": "UTF-8", "language": "en", "normalization": "none", "text": "synthetic refused note"}
    cap = {"capture_operation_id": "refused-capture", "actor": actor, "domain_id": domain,
           "channel": "quick_note", "captured_at": CAPTURED_AT, "original": original}
    scope = {"actor": actor, "domain_id": domain}
    return {
        "capture_source": lambda: facade.capture_source(cap),
        "capture_source_bytes": lambda: facade.capture_source_bytes(
            canonical.canonical_bytes(dict(cap, capture_operation_id="refused-capture-bytes"))),
        "import_source": lambda: facade.import_source(b"synthetic import bytes", operation_id="refused-import",
                                                      actor=actor, domain_id=domain, captured_at=CAPTURED_AT,
                                                      language="en"),
        "correct_capture": lambda: facade.correct_capture(dict(
            scope, operation_id="refused-correction", source_id=source_id, base_revision=1,
            reason="synthetic correction", original=original)),
        "install_catalog": lambda: facade.install_catalog(dict(
            scope, operation_id="refused-catalog", catalog=load_fixture("ds10/catalog.json"))),
        "create_record": lambda: facade.create_record(dict(
            scope, operation_id="refused-record", catalog_version="prims.catalog/1", type="material",
            label="Synthetic material", attributes={})),
        "revise_record": lambda: facade.revise_record(dict(
            scope, operation_id="refused-revise", record_id="rec_000000000001", base_revision=1,
            reason="synthetic revision", label="Synthetic material", attributes={})),
        "create_actor": lambda: facade.create_actor(dict(
            scope, operation_id="refused-actor", actor_kind="person", display_label="Synthetic Person")),
        "create_domain": lambda: facade.create_domain(dict(scope, operation_id="refused-domain",
                                                           label="Synthetic Domain Two")),
        "issue_grant": lambda: facade.issue_grant(dict(scope, operation_id="refused-grant", grantee=actor,
                                                       capability="review")),
        "revoke_grant": lambda: facade.revoke_grant(dict(scope, operation_id="refused-revoke", grantee=actor,
                                                         capability="read")),
        "revise_policy": lambda: facade.revise_policy(dict(scope, operation_id="refused-policy",
                                                           offline_rule="durable_local")),
        "run_system_transaction": lambda: operations.run_system_transaction(
            facade.store, "request", actor_id=actor, domain_id=domain, capability="propose",
            body=lambda conn, seq, now: None),
    }


class RefusalAssertions(unittest.TestCase):
    """Typed-refusal helpers shared by every test class."""

    def refused(self, code: str, fn, *args, **kwargs) -> PrimsError:
        return self.refused_any((code,), fn, *args, **kwargs)

    def refused_any(self, codes, fn, *args, **kwargs) -> PrimsError:
        try:
            result = fn(*args, **kwargs)
        except PrimsError as exc:
            self.assertIn(exc.code, codes, f"unexpected refusal {exc.as_dict()}")
            return exc
        except Exception as exc:  # a lower-layer exception escaped the typed-error contract
            self.fail(f"expected PrimsError {sorted(codes)}; an untyped {type(exc).__name__} escaped")
        close = getattr(result, "close", None)
        if callable(close):
            close()
        self.fail(f"expected PrimsError {sorted(codes)}; the call succeeded")

    def raw_refused(self, rule: str, conn: sqlite3.Connection, *statements, guard=None) -> None:
        """Run raw statements in one transaction; the schema must abort with ``PRIMS:<rule>``.

        A store connection is kernel-guarded (RP02 R02-02): pass its guard to test the DDL rule itself
        from inside the kernel's private section; outside it, ``commit_log`` writes are refused earlier."""
        if guard is not None:
            with guard.section():
                return self.raw_refused(rule, conn, *statements)
        conn.execute("BEGIN IMMEDIATE")
        try:
            with self.assertRaises(sqlite3.IntegrityError) as cm:
                for sql, args in statements:
                    conn.execute(sql, args)
            self.assertIn(f"PRIMS:{rule}", str(cm.exception))
        finally:
            if conn.in_transaction:
                conn.execute("ROLLBACK")

    def assert_lock_free(self, store_dir: Path) -> None:
        lock = WriterLock(store_dir).acquire()
        lock.release()


class CaseDirTestCase(RefusalAssertions):
    """A fresh lab case directory per test; facades opened through :meth:`open` are closed first."""

    label = "lifecycle"

    def setUp(self) -> None:
        self.case = new_case_dir(self.label)
        self.addCleanup(remove_case_dir, self.case)
        self.clock = FakeClock()
        self._handles: list = []
        self.addCleanup(self._close_handles)  # cleanups run LIFO: handles close before the case is removed

    def _close_handles(self) -> None:
        for handle in self._handles:
            try:
                handle.close()
            except Exception:
                pass

    def dev_root(self, name: str = "devroot") -> Path:
        return lifecycle.prepare_dev_root(self.case / name)

    def create(self, root: Path, name: str = "store", **kw) -> tuple[Path, dict]:
        store_dir = root / name
        info = PrimsFacade.create_store(store_dir, owner_label=OWNER, domain_label=DOMAIN, dev_root=root,
                                        clock=self.clock, **kw)
        return store_dir, info

    def open(self, store_dir: Path, root: Path, **kw) -> PrimsFacade:
        facade = PrimsFacade.open(store_dir, dev_root=root, clock=self.clock, **kw)
        self._handles.append(facade)
        return facade

    def refused_open(self, code: str, store_dir: Path, root: Path, **kw) -> PrimsError:
        exc = self.refused(code, PrimsFacade.open, store_dir, dev_root=root, clock=self.clock, **kw)
        if store_dir.is_dir():
            self.assert_lock_free(store_dir)  # a refused open never keeps the writer lock
        return exc

    def opens_as(self, store_dir: Path, root: Path, info: dict, **kw) -> dict:
        facade = PrimsFacade.open(store_dir, dev_root=root, clock=self.clock, **kw)
        try:
            status = facade.status(actor=owner_of(facade))
        finally:
            facade.close()
        for key in ("store_id", "store_instance_id", "lineage_id"):
            self.assertEqual(status[key], info[key], key)
        return status


# ---------------------------------------------------------------------------
# Genesis


class Genesis(CaseDirTestCase):
    label = "genesis"

    def test_genesis_outputs_receipt_descriptor_and_layout(self) -> None:
        root = self.dev_root()
        store_dir, info = self.create(root, setup_id="setup-genesis-0001")
        self.assertEqual(set(info), {"store_id", "store_instance_id", "lineage_id", "actor_id", "domain_id",
                                     "reconciled", "receipt"})
        self.assertIs(info["reconciled"], False)
        for key, prefix in (("store_id", "store_"), ("store_instance_id", "inst_"), ("lineage_id", "lin_"),
                            ("actor_id", "actor_"), ("domain_id", "dom_")):
            self.assertTrue(is_id(info[key]) and info[key].startswith(prefix), key)
        receipt = info["receipt"]
        op_pk = receipt["operation"]["operation_pk"]
        self.assertTrue(is_id(op_pk) and op_pk.startswith("op_"))
        self.assertEqual(receipt, {
            "schema": LOCAL_RECEIPT,
            "operation": {"kind": "genesis", "operation_id": "setup-genesis-0001", "operation_pk": op_pk},
            "store_id": info["store_id"], "store_instance_id": info["store_instance_id"],
            "lineage_id": info["lineage_id"], "domain_id": info["domain_id"], "actor_id": info["actor_id"],
            "commit_seq": 1, "committed_utc": fmt_utc(self.clock())})
        # The result names no host path (synthetic ids and the receipt only).
        rendered = json.dumps(info, ensure_ascii=False)
        self.assertNotIn(self.case.name, rendered)
        self.assertNotIn(str(self.case), rendered)
        # Layout: database, descriptor, lock; intent removed; no temp descriptor left behind.
        names = {p.name for p in store_dir.iterdir()}
        self.assertTrue({DB_NAME, DESCRIPTOR_NAME, LOCK_NAME} <= names, sorted(names))
        self.assertTrue(names <= {DB_NAME, DESCRIPTOR_NAME, LOCK_NAME} | {DB_NAME + s for s in SIDECARS},
                        sorted(names))
        descriptor_bytes = (store_dir / DESCRIPTOR_NAME).read_bytes()
        descriptor = canonical.loads_canonical(descriptor_bytes)
        self.assertEqual(descriptor, {
            "format": lifecycle.DESCRIPTOR_FORMAT, "store_id": info["store_id"],
            "store_instance_id": info["store_instance_id"], "lineage_id": info["lineage_id"],
            "schema_version": schema.SCHEMA_VERSION, "canonical_profile": prims.CANONICAL_PROFILE,
            "dev_profile": True})
        # A second genesis gets a distinct identity and a generated setup operation id.
        _, other = self.create(root, name="store-two")
        for key in ("store_id", "store_instance_id", "lineage_id", "actor_id", "domain_id"):
            self.assertNotEqual(other[key], info[key], key)
        self.assertTrue(is_operation_id(other["receipt"]["operation"]["operation_id"]))

    def test_genesis_rows_match_receipt_in_one_transaction(self) -> None:
        root = self.dev_root()
        store_dir, info = self.create(root, setup_id="setup-genesis-0002")
        facade = self.open(store_dir, root)
        status = facade.status(actor=owner_of(facade))
        self.assertEqual(status["mode"], "writable")
        self.assertEqual(status["held_reasons"], [])
        self.assertIs(status["dev_profile"], True)
        self.assertEqual(status["interface_revision"], INTERFACE_REVISION)
        self.assertEqual(status["schema_digest"], schema.schema_digest())
        conn = session(facade.store).conn
        now = fmt_utc(self.clock())
        op_pk = info["receipt"]["operation"]["operation_pk"]
        lin, inst, dom, actor = info["lineage_id"], info["store_instance_id"], info["domain_id"], info["actor_id"]
        # Exactly one commit: the genesis transaction (T-GEN), seq 1.
        self.assertEqual(conn.execute("SELECT * FROM commit_log").fetchall(),
                         [(1, lin, "genesis", op_pk, actor, 1, now)])
        self.assertEqual(conn.execute("SELECT store_id, store_instance_id, store_role, current_lineage_id, "
                                      "schema_version, canonical_profile, digest_profile, dev_profile, created_seq "
                                      "FROM store_meta").fetchall(),
                         [(info["store_id"], inst, "primary", lin, schema.SCHEMA_VERSION, prims.CANONICAL_PROFILE,
                           prims.CANONICAL_PROFILE, 1, 1)])
        self.assertEqual(conn.execute("SELECT lineage_id, store_id, store_instance_id, writer_generation, origin_kind, "
                                      "origin_operation_pk, parent_lineage_id, parent_cutoff_seq FROM lineage"
                                      ).fetchall(), [(lin, info["store_id"], inst, 1, "genesis", op_pk, None, None)])
        self.assertEqual(conn.execute("SELECT * FROM writer_designation").fetchall(), [(lin, "active", 1, 1)])
        self.assertEqual(_one(conn, "SELECT count(*) FROM lineage_retirement"), 0)
        self.assertEqual(conn.execute("SELECT operation_pk, store_instance_id, lineage_id, domain_id, issuer, "
                                      "actor_id, operation_kind, operation_id, operation_state FROM operation"
                                      ).fetchall(),
                         [(op_pk, inst, lin, dom, "cli", actor, "genesis", "setup-genesis-0002", "completed")])
        kind, text, digest = conn.execute("SELECT receipt_kind, receipt_canonical, receipt_digest FROM receipt"
                                          ).fetchone()
        self.assertEqual((kind, text, digest), ("local", canonical.canonical_text(info["receipt"]),
                                                canonical.digest(LOCAL_RECEIPT, info["receipt"])))
        caps = {c for (c,) in conn.execute("SELECT capability FROM grant_ WHERE domain_id = ? AND "
                                           "grantee_actor_id = ? AND grant_status = 'active'", (dom, actor))}
        self.assertEqual(caps, set(lifecycle.OWNER_CAPABILITIES))
        self.assertNotIn("ai_egress", caps)
        self.assertEqual(conn.execute("SELECT to_version, from_version, migration_digest, outcome FROM "
                                      "schema_migration").fetchall(),
                         [(schema.SCHEMA_VERSION, None, schema.schema_digest(), "genesis")])
        self.assertEqual(conn.execute("SELECT domain_id, policy_revision, offline_rule FROM domain_policy").fetchall(),
                         [(dom, 1, "durable_local")])
        self.assertEqual(_one(conn, "SELECT count(*) FROM sqlite_master WHERE name = 'fts_d1'"), 1)
        self.assertEqual(conn.execute("SELECT domain_id, projected_through FROM projection_state").fetchall(),
                         [(dom, 0)])
        # The genesis operation is visible through the ordinary operation lookup with the same receipt.
        view = facade.get_operation(actor=actor, domain_id=dom, kind="genesis", operation_id="setup-genesis-0002")
        self.assertEqual(view["state"], "completed")
        self.assertEqual(view["receipt"], info["receipt"])
        self.assertTrue(facade.verify(actor=owner_of(facade))["ok"])

    def test_invalid_genesis_input_creates_nothing(self) -> None:
        root = self.dev_root()
        cases = {
            "setup_id_shape": dict(owner_label=OWNER, domain_label=DOMAIN, setup_id="bad setup id"),
            "empty_owner": dict(owner_label="", domain_label=DOMAIN),
            "non_text_domain": dict(owner_label=OWNER, domain_label=7),
            "owner_too_long": dict(owner_label="x" * 201, domain_label=DOMAIN),
        }
        for name, kw in cases.items():
            with self.subTest(name):
                target = root / f"store-{name}"
                self.refused("VAL_INVALID", PrimsFacade.create_store, target, dev_root=root, clock=self.clock, **kw)
                self.assertFalse(target.exists())

    def test_dev_root_from_environment(self) -> None:
        root = self.dev_root()
        with mock.patch.dict(os.environ, {lifecycle.DEV_ROOT_ENV: str(root)}):
            info = PrimsFacade.create_store(root / "store", owner_label=OWNER, domain_label=DOMAIN, clock=self.clock)
            facade = PrimsFacade.open(root / "store", clock=self.clock)
            try:
                self.assertEqual(facade.status(actor=owner_of(facade))["store_id"], info["store_id"])
            finally:
                facade.close()
        with mock.patch.dict(os.environ):
            os.environ.pop(lifecycle.DEV_ROOT_ENV, None)
            self.refused("STORE_DEV_PATH_REQUIRED", PrimsFacade.open, root / "store", clock=self.clock)
            self.refused("STORE_DEV_PATH_REQUIRED", PrimsFacade.create_store, root / "store-env",
                         owner_label=OWNER, domain_label=DOMAIN, clock=self.clock)
            self.assertFalse((root / "store-env").exists())


# ---------------------------------------------------------------------------
# DEV root and DEV/real separation (D-02)


class DevRootAndPlacement(CaseDirTestCase):
    label = "devroot"

    def test_prepare_marks_empty_directory_once(self) -> None:
        root = self.dev_root()
        marker = root / DEV_ROOT_MARKER
        self.assertEqual(canonical.loads_canonical(marker.read_bytes()),
                         {"format": lifecycle.DEV_ROOT_FORMAT, "synthetic_only": True})
        before = marker.read_bytes()
        self.assertEqual(lifecycle.prepare_dev_root(root), root)  # idempotent on a marked root
        self.assertEqual(marker.read_bytes(), before)
        (self.case / "already-empty").mkdir()
        self.assertEqual(lifecycle.prepare_dev_root(self.case / "already-empty"),
                         (self.case / "already-empty").resolve())
        self.refused("STORE_PARENT_MISSING", lifecycle.prepare_dev_root, self.case / "missing" / "devroot")
        self.assertFalse((self.case / "missing").exists())

    def test_non_empty_unmarked_directory_refused(self) -> None:
        busy = self.case / "busy"
        busy.mkdir()
        (busy / "notes.txt").write_bytes(b"synthetic notes")
        nested = self.case / "nested"
        (nested / "child").mkdir(parents=True)
        for path in (busy, nested):
            with self.subTest(path.name):
                before = sorted(p.name for p in path.iterdir())
                self.refused("STORE_REAL_PATH_CONFLICT", lifecycle.prepare_dev_root, path)
                self.assertEqual(sorted(p.name for p in path.iterdir()), before)
                self.assertFalse((path / DEV_ROOT_MARKER).exists())
        self.assertEqual((busy / "notes.txt").read_bytes(), b"synthetic notes")
        # Not a DEV root either: a store cannot be placed there.
        self.refused("STORE_DEV_PATH_REQUIRED", PrimsFacade.create_store, busy / "store", owner_label=OWNER,
                     domain_label=DOMAIN, dev_root=busy, clock=self.clock)
        self.assertFalse((busy / "store").exists())

    def test_tampered_or_malformed_marker_refused(self) -> None:
        root = self.dev_root()
        store_dir, info = self.create(root)
        marker = root / DEV_ROOT_MARKER
        good = marker.read_bytes()
        variants = {
            "not_synthetic": canonical.canonical_bytes({"format": lifecycle.DEV_ROOT_FORMAT, "synthetic_only": False}),
            "other_format": canonical.canonical_bytes({"format": "prims.dev-root/2", "synthetic_only": True}),
            "extra_key": canonical.canonical_bytes({"format": lifecycle.DEV_ROOT_FORMAT, "synthetic_only": True,
                                                    "real_use": True}),
            "not_json": b"synthetic marker text",
            "empty": b"",
            "duplicate_key": b'{"format":"prims.dev-root/1","synthetic_only":true,"synthetic_only":true}',
        }
        for name, data in variants.items():
            with self.subTest(name):
                marker.write_bytes(data)
                self.refused("STORE_DEV_PATH_REQUIRED", lifecycle.prepare_dev_root, root)
                self.refused("STORE_DEV_PATH_REQUIRED", PrimsFacade.create_store, root / "store-new",
                             owner_label=OWNER, domain_label=DOMAIN, dev_root=root, clock=self.clock)
                self.assertFalse((root / "store-new").exists())
                self.refused_open("STORE_DEV_PATH_REQUIRED", store_dir, root)
                self.assertEqual(marker.read_bytes(), data)  # never rewritten
        marker.unlink()
        self.refused_open("STORE_DEV_PATH_REQUIRED", store_dir, root)
        marker.write_bytes(good)
        self.opens_as(store_dir, root, info)

    def test_dev_root_inside_repository_refused(self) -> None:
        for kind in ("git_directory", "git_file"):
            with self.subTest(kind):
                repo = self.case / f"repo-{kind}"
                (repo / "sub").mkdir(parents=True)
                if kind == "git_directory":
                    (repo / ".git").mkdir()
                else:  # worktree-style .git file (synthetic, relative content)
                    (repo / ".git").write_text("gitdir: ../synthetic-elsewhere\n", encoding="utf-8")
                for target in (repo / "devroot", repo / "sub" / "devroot", repo / "sub"):
                    self.refused("STORE_INSIDE_REPOSITORY", lifecycle.prepare_dev_root, target)
                self.assertFalse((repo / "devroot").exists())
                self.assertFalse((repo / "sub" / "devroot").exists())
                self.assertFalse((repo / "sub" / DEV_ROOT_MARKER).exists())

    def test_repository_appearing_above_existing_dev_root_refuses_create_and_open(self) -> None:
        root = self.dev_root()
        store_dir, info = self.create(root)
        git = self.case / ".git"
        git.mkdir()
        self.refused("STORE_INSIDE_REPOSITORY", lifecycle.prepare_dev_root, root)
        self.refused("STORE_INSIDE_REPOSITORY", PrimsFacade.create_store, root / "store-new", owner_label=OWNER,
                     domain_label=DOMAIN, dev_root=root, clock=self.clock)
        self.assertFalse((root / "store-new").exists())
        self.refused_open("STORE_INSIDE_REPOSITORY", store_dir, root)
        git.rmdir()
        self.opens_as(store_dir, root, info)

    def test_store_inside_repository_within_dev_root_refused(self) -> None:
        root = self.dev_root()
        (root / "project" / "deeper").mkdir(parents=True)
        (root / "project" / ".git").mkdir()
        for target in (root / "project" / "store", root / "project" / "deeper" / "store"):
            self.refused("STORE_INSIDE_REPOSITORY", PrimsFacade.create_store, target, owner_label=OWNER,
                         domain_label=DOMAIN, dev_root=root, clock=self.clock)
            self.assertFalse(target.exists())

    def test_store_directory_turned_repository_refused_at_open(self) -> None:
        # A store directory that itself holds .git is inside a repository work tree: its database,
        # descriptor and lock would be tracked by that repository (DS-11.2 §2 "no ... store in code
        # checkout"; lifecycle layout "never inside a source repository").
        root = self.dev_root()
        store_dir, info = self.create(root)
        (store_dir / ".git").mkdir()
        self.refused_open("STORE_INSIDE_REPOSITORY", store_dir, root)
        (store_dir / ".git").rmdir()
        self.opens_as(store_dir, root, info)

    def test_real_store_refused(self) -> None:
        root = self.dev_root()
        target = root / "real-store"
        self.refused("STORE_REAL_USE_NOT_AUTHORIZED", lifecycle.create_store, target, owner_label=OWNER,
                     domain_label=DOMAIN, dev=False, dev_root=root, clock=self.clock)
        self.refused("STORE_REAL_USE_NOT_AUTHORIZED", lifecycle.create_store, self.case / "real-elsewhere",
                     owner_label=OWNER, domain_label=DOMAIN, dev=False, clock=self.clock)
        self.assertFalse(target.exists())
        self.assertFalse((self.case / "real-elsewhere").exists())
        store_dir, info = self.create(root)
        self.refused("STORE_REAL_USE_NOT_AUTHORIZED", lifecycle.open_store, store_dir, dev=False, dev_root=root,
                     clock=self.clock)
        self.assert_lock_free(store_dir)
        # A descriptor claiming a real (non-DEV) store is refused, never opened as DEV.
        desc = store_dir / DESCRIPTOR_NAME
        good = desc.read_bytes()
        desc.write_bytes(canonical.canonical_bytes(dict(json.loads(good), dev_profile=False)))
        self.refused_open("STORE_REAL_USE_NOT_AUTHORIZED", store_dir, root)
        desc.write_bytes(good)
        self.opens_as(store_dir, root, info)

    def test_store_outside_dev_root_refused(self) -> None:
        root = self.dev_root()
        (root / "alias-dir").mkdir()
        outside = {
            "sibling": self.case / "outside",
            "dev_root_itself": root,
            "dot_dot_escape": root / "alias-dir" / ".." / ".." / "escaped",
        }
        for name, target in outside.items():
            with self.subTest(name):
                existed = target.exists()
                self.refused("STORE_DEV_PATH_REQUIRED", PrimsFacade.create_store, target, owner_label=OWNER,
                             domain_label=DOMAIN, dev_root=root, clock=self.clock)
                self.assertEqual(target.exists(), existed)
        self.assertFalse((self.case / "escaped").exists())
        # Nested placement inside the root is fine once the parent exists.
        self.refused("STORE_PARENT_MISSING", PrimsFacade.create_store, root / "a" / "b" / "store",
                     owner_label=OWNER, domain_label=DOMAIN, dev_root=root, clock=self.clock)
        self.assertFalse((root / "a").exists())
        (root / "a" / "b").mkdir(parents=True)
        nested_dir, nested = self.create(root, name="a/b/store")
        self.opens_as(nested_dir, root, nested)
        # An existing store opened against another prepared DEV root is outside that root.
        other_root = self.dev_root("other-devroot")
        self.refused_open("STORE_DEV_PATH_REQUIRED", nested_dir, other_root)

    def test_existing_target_refused_without_touching_it(self) -> None:
        root = self.dev_root()
        busy = root / "busy"
        busy.mkdir()
        (busy / "keep.txt").write_bytes(b"synthetic keep")
        self.refused("STORE_TARGET_EXISTS", PrimsFacade.create_store, busy, owner_label=OWNER, domain_label=DOMAIN,
                     dev_root=root, clock=self.clock)
        self.assertEqual([p.name for p in busy.iterdir()], ["keep.txt"])
        self.assertEqual((busy / "keep.txt").read_bytes(), b"synthetic keep")
        store_dir, info = self.create(root, setup_id="setup-existing-0001")
        files = {p.name: p.read_bytes() for p in store_dir.iterdir() if p.name in (DESCRIPTOR_NAME, DB_NAME)}
        for setup_id in (None, "setup-existing-0001", "setup-existing-0002"):
            with self.subTest(setup_id=setup_id):
                self.refused("STORE_TARGET_EXISTS", PrimsFacade.create_store, store_dir, owner_label=OWNER,
                             domain_label=DOMAIN, dev_root=root, clock=self.clock, setup_id=setup_id)
        self.assertEqual({p.name: p.read_bytes() for p in store_dir.iterdir() if p.name in files}, files)
        self.assertFalse((store_dir / INTENT_NAME).exists())
        self.opens_as(store_dir, root, info)
        # An existing empty directory is an acceptable target.
        (root / "empty").mkdir()
        empty_dir, empty_info = self.create(root, name="empty")
        self.opens_as(empty_dir, root, empty_info)

    def test_existing_file_as_target_refused_typed(self) -> None:
        root = self.dev_root()
        target = root / "plain-file"
        target.write_bytes(b"synthetic file content")
        self.refused("STORE_TARGET_EXISTS", PrimsFacade.create_store, target, owner_label=OWNER,
                     domain_label=DOMAIN, dev_root=root, clock=self.clock)
        self.assertEqual(target.read_bytes(), b"synthetic file content")


# ---------------------------------------------------------------------------
# Setup intent: interruption, reconcile, refusal


class SetupIntentReconcile(CaseDirTestCase):
    label = "setup-intent"

    def _crash(self, stage: str, setup_id: str) -> tuple[Path, Path, dict]:
        root = self.dev_root()
        store_dir = root / "store"
        script = self.case / "crash_genesis.py"
        script.write_text(CHILD_CRASH_GENESIS, encoding="utf-8")
        proc = _run_child(script, stage, str(store_dir), str(root), setup_id)
        self.assertEqual(proc.returncode, 17, f"crash child did not die at stage {stage}")
        intent_path = store_dir / INTENT_NAME
        self.assertTrue(intent_path.is_file())
        self.assertFalse((store_dir / DESCRIPTOR_NAME).exists())
        intent = canonical.loads_canonical(intent_path.read_bytes())
        self.assertEqual(intent["format"], lifecycle.INTENT_FORMAT)
        self.assertEqual(intent["setup_id"], setup_id)
        return root, store_dir, intent

    def _assert_reconciles(self, root: Path, store_dir: Path, intent: dict, setup_id: str) -> dict:
        intent_path = store_dir / INTENT_NAME
        intent_bytes = intent_path.read_bytes()
        # An unfinished setup blocks open; a different or missing setup id cannot take the target over.
        self.refused_open("STORE_DESCRIPTOR_MISSING", store_dir, root)
        for other in ("setup-someone-else", None):
            with self.subTest(other_setup_id=other):
                self.refused("STORE_TARGET_EXISTS", PrimsFacade.create_store, store_dir, owner_label=OWNER,
                             domain_label=DOMAIN, dev_root=root, clock=self.clock, setup_id=other)
        self.assertEqual(intent_path.read_bytes(), intent_bytes)
        self.assertFalse((store_dir / DESCRIPTOR_NAME).exists())
        # The same setup id reconciles to the pre-generated identity of the intent.
        info = PrimsFacade.create_store(store_dir, owner_label=OWNER, domain_label=DOMAIN, dev_root=root,
                                        clock=self.clock, setup_id=setup_id)
        for key in ("store_id", "store_instance_id", "lineage_id", "actor_id", "domain_id"):
            self.assertEqual(info[key], intent[key], key)
        self.assertIs(info["reconciled"], True)
        self.assertEqual(info["receipt"]["operation"], {"kind": "genesis", "operation_id": setup_id,
                                                        "operation_pk": intent["operation_pk"]})
        self.assertFalse(intent_path.exists())
        descriptor = canonical.loads_canonical((store_dir / DESCRIPTOR_NAME).read_bytes())
        self.assertEqual((descriptor["store_id"], descriptor["store_instance_id"], descriptor["lineage_id"]),
                         (intent["store_id"], intent["store_instance_id"], intent["lineage_id"]))
        facade = self.open(store_dir, root)
        self.assertEqual(facade.status(actor=owner_of(facade))["mode"], "writable")
        conn = session(facade.store).conn
        # One identity, one genesis, one owner: never a duplicate.
        self.assertEqual(conn.execute("SELECT txn_kind FROM commit_log").fetchall(), [("genesis",)])
        for table in ("store_meta", "lineage", "actor", "domain", "operation", "receipt"):
            self.assertEqual(_one(conn, f"SELECT count(*) FROM {table}"), 1, table)
        self.assertEqual(_one(conn, "SELECT receipt_canonical FROM receipt"), canonical.canonical_text(info["receipt"]))
        self.assertTrue(facade.verify(actor=owner_of(facade))["ok"])
        facade.close()
        # A later retry of the finished setup never overwrites the store.
        self.refused("STORE_TARGET_EXISTS", PrimsFacade.create_store, store_dir, owner_label=OWNER,
                     domain_label=DOMAIN, dev_root=root, clock=self.clock, setup_id=setup_id)
        self.opens_as(store_dir, root, info)
        return info

    def test_reconcile_after_crash_before_database(self) -> None:
        root, store_dir, intent = self._crash("before_database", "setup-crash-0001")
        self.assertFalse((store_dir / DB_NAME).exists())
        self._assert_reconciles(root, store_dir, intent, "setup-crash-0001")

    def test_reconcile_after_crash_inside_genesis_transaction(self) -> None:
        root, store_dir, intent = self._crash("inside_genesis_transaction", "setup-crash-0002")
        self.assertTrue((store_dir / DB_NAME).exists())
        with closing(sqlite3.connect(str(store_dir / DB_NAME), isolation_level=None)) as raw:
            self.assertEqual(_one(raw, "SELECT count(*) FROM sqlite_master"), 0)  # nothing committed
        self._assert_reconciles(root, store_dir, intent, "setup-crash-0002")

    def test_reconcile_after_crash_after_commit_before_descriptor(self) -> None:
        root, store_dir, intent = self._crash("after_commit", "setup-crash-0003")
        with closing(sqlite3.connect(str(store_dir / DB_NAME), isolation_level=None)) as raw:
            committed = raw.execute("SELECT store_id, store_instance_id, current_lineage_id FROM store_meta").fetchall()
            stored_receipt = _one(raw, "SELECT receipt_canonical FROM receipt")
        self.assertEqual(committed, [(intent["store_id"], intent["store_instance_id"], intent["lineage_id"])])
        info = self._assert_reconciles(root, store_dir, intent, "setup-crash-0003")
        self.assertEqual(canonical.canonical_text(info["receipt"]), stored_receipt)  # the committed receipt

    def test_genesis_disk_full_then_retry_reconciles(self) -> None:
        root = self.dev_root()
        store_dir = root / "store"
        real_connect = connection.connect

        def full_disk(path, *, create=False):
            conn = real_connect(path, create=create)
            conn.execute("PRAGMA max_page_count = 8")  # simulated disk full on the genesis connection
            return conn

        with mock.patch.object(connection, "connect", full_disk):
            with self.assertRaises(Exception):
                PrimsFacade.create_store(store_dir, owner_label=OWNER, domain_label=DOMAIN, dev_root=root,
                                         clock=self.clock, setup_id="setup-disk-full-0001")
        intent = canonical.loads_canonical((store_dir / INTENT_NAME).read_bytes())
        self.assertFalse((store_dir / DESCRIPTOR_NAME).exists())
        self._assert_reconciles(root, store_dir, intent, "setup-disk-full-0001")

    def test_genesis_disk_full_is_a_typed_failure(self) -> None:
        root = self.dev_root()
        store_dir = root / "store"
        real_connect = connection.connect

        def full_disk(path, *, create=False):
            conn = real_connect(path, create=create)
            conn.execute("PRAGMA max_page_count = 8")
            return conn

        with mock.patch.object(connection, "connect", full_disk):
            try:
                PrimsFacade.create_store(store_dir, owner_label=OWNER, domain_label=DOMAIN, dev_root=root,
                                         clock=self.clock, setup_id="setup-disk-full-0002")
            except PrimsError as exc:
                self.assertNotEqual(exc.outcome, "not_implemented")
            except Exception as exc:
                self.fail(f"genesis failure escaped untyped: {type(exc).__name__}")
            else:
                self.fail("genesis succeeded on a full disk")
        self.assertTrue((store_dir / INTENT_NAME).is_file())  # retry material is kept


# ---------------------------------------------------------------------------
# Open checks


class OpenChecks(CaseDirTestCase):
    label = "open-checks"

    def _store(self) -> tuple[Path, Path, dict]:
        root = self.dev_root()
        store_dir, info = self.create(root)
        return root, store_dir, info

    def test_descriptor_missing_or_malformed(self) -> None:
        root, store_dir, info = self._store()
        desc = store_dir / DESCRIPTOR_NAME
        good = desc.read_bytes()
        desc.unlink()
        self.refused_open("STORE_DESCRIPTOR_MISSING", store_dir, root)
        self.assertFalse(desc.exists())  # never regenerated from the database
        for name, data in {"empty": b"", "not_json": b"{synthetic", "array": b"[]",
                           "duplicate_key": b'{"format":"x","format":"y"}'}.items():
            with self.subTest(name):
                desc.write_bytes(data)
                self.refused_open("STORE_DESCRIPTOR_MISSING", store_dir, root)
                self.assertEqual(desc.read_bytes(), data)
        desc.write_bytes(canonical.canonical_bytes(dict(json.loads(good), format="prims.store.descriptor/9")))
        self.refused_open("STORE_SCHEMA_UNSUPPORTED", store_dir, root)
        desc.write_bytes(good)
        self.opens_as(store_dir, root, info)

    def test_descriptor_identity_mismatch(self) -> None:
        root, store_dir, info = self._store()
        desc = store_dir / DESCRIPTOR_NAME
        good = desc.read_bytes()
        value = json.loads(good)
        for key, replacement in (("store_id", new_id("store")), ("store_instance_id", new_id("inst")),
                                 ("lineage_id", new_id("lin")), ("schema_version", 2)):
            with self.subTest(key):
                tampered = canonical.canonical_bytes(dict(value, **{key: replacement}))
                desc.write_bytes(tampered)
                self.refused_open("STORE_DESCRIPTOR_MISMATCH", store_dir, root)
                self.assertEqual(desc.read_bytes(), tampered)  # never auto-repaired
        desc.write_bytes(good)
        self.opens_as(store_dir, root, info)

    def test_tampered_ddl_refused(self) -> None:
        root, store_dir, info = self._store()
        db = store_dir / DB_NAME

        def raw(*statements):
            with closing(sqlite3.connect(str(db), isolation_level=None)) as c:
                for sql in statements:
                    c.execute(sql)

        def master():
            with closing(sqlite3.connect(str(db), isolation_level=None)) as c:
                return sorted(c.execute("SELECT type, name, sql FROM sqlite_master").fetchall(), key=repr)

        with closing(sqlite3.connect(str(db), isolation_level=None)) as c:
            sql = {n: s for n, s in c.execute("SELECT name, sql FROM sqlite_master WHERE name IN "
                                              "('commit_log_writer', 'writer_designation_transition', "
                                              "'operation_issuer_scope', 'receipt_immutable')")}
        self.assertEqual(len(sql), 4)
        cases = [
            ("dropped_writer_trigger", ["DROP TRIGGER commit_log_writer"], [sql["commit_log_writer"]]),
            ("dropped_immutability_trigger", ["DROP TRIGGER receipt_immutable"], [sql["receipt_immutable"]]),
            ("altered_terminal_trigger",
             ["DROP TRIGGER writer_designation_transition",
              "CREATE TRIGGER writer_designation_transition BEFORE UPDATE OF designation_state ON "
              "writer_designation BEGIN SELECT 1; END"],
             ["DROP TRIGGER writer_designation_transition", sql["writer_designation_transition"]]),
            ("dropped_index", ["DROP INDEX operation_issuer_scope"], [sql["operation_issuer_scope"]]),
            ("extra_trigger", ["CREATE TRIGGER zz_synthetic_extra AFTER INSERT ON actor BEGIN SELECT 1; END"],
             ["DROP TRIGGER zz_synthetic_extra"]),
            ("extra_table", ["CREATE TABLE zz_synthetic_extra (x INTEGER)"], ["DROP TABLE zz_synthetic_extra"]),
        ]
        for name, tamper, undo in cases:
            with self.subTest(name):
                raw(*tamper)
                tampered = master()
                exc = self.refused_open("STORE_SCHEMA_UNSUPPORTED", store_dir, root)
                self.assertEqual(exc.detail.get("stage"), "ddl")
                self.assertEqual(master(), tampered)  # never repaired by open
                raw(*undo)
                self.opens_as(store_dir, root, info)

    def test_missing_database_or_store(self) -> None:
        root, store_dir, info = self._store()
        db = store_dir / DB_NAME
        db.unlink()
        _remove_sidecars(db)
        self.refused_open("STORE_NOT_FOUND", store_dir, root)
        self.assertFalse(db.exists())  # never re-initialized by open
        missing = root / "never-created"
        self.refused_open("STORE_NOT_FOUND", missing, root)
        self.assertFalse(missing.exists())

    def test_unfinished_setup_intent_present(self) -> None:
        root, store_dir, info = self._store()
        intent = store_dir / INTENT_NAME
        intent.write_bytes(canonical.canonical_bytes({
            "format": lifecycle.INTENT_FORMAT, "setup_id": "setup-left-behind", "store_id": info["store_id"],
            "store_instance_id": info["store_instance_id"], "lineage_id": info["lineage_id"],
            "actor_id": info["actor_id"], "domain_id": info["domain_id"], "operation_pk": new_id("op"),
            "owner_label": OWNER, "domain_label": DOMAIN}))
        self.refused_open("STORE_DESCRIPTOR_MISSING", store_dir, root)
        self.refused_open("STORE_DESCRIPTOR_MISSING", store_dir, root, read_only=True)
        self.assertTrue(intent.exists())
        intent.unlink()
        self.opens_as(store_dir, root, info)

    def test_foreign_database_refused_and_left_alone(self) -> None:
        root, store_dir, info = self._store()
        db = store_dir / DB_NAME
        good = db.read_bytes()
        _remove_sidecars(db)
        foreign = store_dir / "foreign.sqlite3"
        with closing(sqlite3.connect(str(foreign), isolation_level=None)) as c:
            c.execute("CREATE TABLE synthetic_notes (body TEXT)")
        os.replace(foreign, db)
        self.refused_open("STORE_SCHEMA_UNSUPPORTED", store_dir, root)
        with closing(sqlite3.connect(str(db), isolation_level=None)) as c:
            self.assertEqual(c.execute("SELECT name FROM sqlite_master").fetchall(), [("synthetic_notes",)])
        _remove_sidecars(db)
        db.write_bytes(good)
        self.opens_as(store_dir, root, info)

    def test_corrupt_database_refused_with_typed_error(self) -> None:
        root, store_dir, info = self._store()
        db = store_dir / DB_NAME
        good = db.read_bytes()
        with closing(sqlite3.connect(str(db), isolation_level=None)) as c:
            page = _one(c, "PRAGMA page_size")
        _remove_sidecars(db)
        variants = {
            "not_a_database": b"synthetic bytes that are not an SQLite database\n" * 256,
            "damaged_last_page": good[:-page] + b"\xa5" * page,
        }
        for name, data in variants.items():
            with self.subTest(name):
                db.write_bytes(data)
                self.refused_any(("STORE_INTEGRITY_CHECK_FAILED", "STORE_SCHEMA_UNSUPPORTED"), PrimsFacade.open,
                                 store_dir, dev_root=root, clock=self.clock)
                self.assert_lock_free(store_dir)
                self.assertEqual(db.read_bytes(), data)  # never auto-initialized or repaired
                _remove_sidecars(db)
        db.write_bytes(good)
        self.opens_as(store_dir, root, info)

    def test_missing_projection_table_reported_not_rebuilt(self) -> None:
        root, store_dir, info = self._store()
        with closing(sqlite3.connect(str(store_dir / DB_NAME), isolation_level=None)) as c:
            c.execute("DROP TABLE fts_d1")
        facade = self.open(store_dir, root)
        status = facade.status(actor=owner_of(facade))
        self.assertNotEqual(status["mode"], "writable")
        self.assertIn("projection_tables", status["held_reasons"])
        self.assertEqual(_one(session(facade.store).conn, "SELECT count(*) FROM sqlite_master WHERE name = 'fts_d1'"), 0)
        self.assertFalse(facade.verify(actor=owner_of(facade))["fts_tables_match"])

    def test_full_check_open(self) -> None:
        root, store_dir, info = self._store()
        facade = self.open(store_dir, root, full_check=True)
        self.assertEqual(facade.status(actor=owner_of(facade))["mode"], "writable")
        result = facade.capture_source({
            "capture_operation_id": "full-check-capture", "actor": info["actor_id"], "domain_id": info["domain_id"],
            "channel": "quick_note", "captured_at": CAPTURED_AT,
            "original": {"encoding": "UTF-8", "language": "zh-Hans+en", "normalization": "none",
                         "text": SYNTHETIC_TEXT}})
        self.assertIs(result["replayed"], False)
        facade.close()
        self.assertEqual(self.opens_as(store_dir, root, info, full_check=True, read_only=True)["mode"], "read_only")


# ---------------------------------------------------------------------------
# Single writer lock


class SingleWriterLock(RefusalAssertions):
    def test_second_handle_in_same_process_refused(self) -> None:
        with synthetic_store("lock-inproc") as kit:
            (kit.dev_root / "alias-dir").mkdir()
            spellings = {"same": kit.store_dir, "dot_dot": kit.dev_root / "alias-dir" / ".." / kit.store_dir.name}
            if os.name == "nt":
                spellings["case_variant"] = kit.dev_root / kit.store_dir.name.upper()
            for name, path in spellings.items():
                for read_only in (False, True):  # read_only is never a lock-free fallback
                    with self.subTest(name, read_only=read_only):
                        exc = self.refused("STORE_LOCKED", PrimsFacade.open, path, dev_root=kit.dev_root,
                                           clock=kit.clock, read_only=read_only)
                        self.assertEqual((exc.outcome, exc.retryable), ("locked", True))
            # The holder is undisturbed by the refused openers.
            self.assertIs(kit.facade.capture_source(kit.capture_request("lock-holder-1"))["replayed"], False)
            kit.facade.close()
            second = PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
            try:
                self.assertEqual(second.status(actor=owner_of(second))["mode"], "writable")
                self.refused("STORE_LOCKED", PrimsFacade.open, kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
            finally:
                second.close()
            kit.reopen()

    def test_second_process_write_refused_then_admitted_after_close(self) -> None:
        with synthetic_store("lock-process") as kit:
            before = _counts(session(kit.facade.store).conn)
            status = kit.run_cli("status", "--store", str(kit.store_dir), "--actor", kit.actor)
            self.assertEqual(status.returncode, 5)
            self.assertEqual(_cli_doc(status)["error"]["code"], "STORE_LOCKED")
            capture_args = ("capture", "--store", str(kit.store_dir), "--actor", kit.actor, "--domain", kit.domain,
                            "--operation-id", "second-process-capture", "--captured-at", CAPTURED_AT,
                            "--text", "synthetic second process note")
            write = kit.run_cli(*capture_args)
            self.assertEqual(write.returncode, 5)
            self.assertEqual(_cli_doc(write)["error"]["code"], "STORE_LOCKED")
            self.assertEqual(_counts(session(kit.facade.store).conn), before)
            self.assertEqual(kit.facade.get_operation(actor=kit.actor, domain_id=kit.domain, kind="capture",
                                                      operation_id="second-process-capture"), {"state": "not_found"})
            kit.facade.close()
            status = kit.run_cli("status", "--store", str(kit.store_dir), "--actor", kit.actor)
            self.assertEqual(status.returncode, 0)
            self.assertEqual(_cli_doc(status)["result"]["store_id"], kit.info["store_id"])
            write = kit.run_cli(*capture_args)
            self.assertEqual(write.returncode, 0)
            source_id = _cli_doc(write)["result"]["receipt"]["source_id"]
            kit.reopen()
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain, source_id=source_id)
            self.assertEqual(view["text"], "synthetic second process note")

    def test_lock_released_after_child_process_dies(self) -> None:
        with synthetic_store("lock-child") as kit:
            kit.facade.close()
            script = kit.case / "hold_store.py"
            script.write_text(CHILD_HOLD, encoding="utf-8")
            proc = subprocess.Popen([sys.executable, "-X", "utf8", str(script), str(kit.store_dir), str(kit.dev_root)],
                                    cwd=str(PRODUCT_ROOT), env=_child_env(), stdout=subprocess.PIPE,
                                    stderr=subprocess.DEVNULL)
            watchdog = threading.Timer(90, proc.kill)  # never leave our own child behind
            watchdog.start()
            try:
                self.assertEqual(proc.stdout.readline().strip(), b"holding writable")
                for read_only in (False, True):
                    self.refused("STORE_LOCKED", PrimsFacade.open, kit.store_dir, dev_root=kit.dev_root,
                                 clock=kit.clock, read_only=read_only)
            finally:
                if proc.poll() is None:
                    proc.kill()  # the child we started, only
                proc.wait(timeout=30)
                watchdog.cancel()
                proc.stdout.close()
            # The OS releases the lock of a dead process (bounded wait for the release to land).
            deadline = time.monotonic() + 10
            while True:
                try:
                    facade = PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
                    break
                except PrimsError as exc:
                    if exc.code != "STORE_LOCKED" or time.monotonic() > deadline:
                        raise
                    time.sleep(0.05)
            kit.facade = facade
            self.assertEqual(facade.status(actor=owner_of(facade))["mode"], "writable")
            self.assertIs(facade.capture_source(kit.capture_request("after-child-death"))["replayed"], False)
            self.assertTrue(facade.verify(actor=owner_of(facade))["ok"])

    def test_writer_lock_primitive(self) -> None:
        case = new_case_dir("lock-primitive")
        try:
            first = WriterLock(case).acquire()
            self.assertTrue(first.held)
            self.refused("STORE_LOCKED", first.acquire)
            self.refused("STORE_LOCKED", WriterLock(case).acquire)
            first.release()
            first.release()  # idempotent
            self.assertFalse(first.held)
            second = WriterLock(case).acquire()
            second.release()
            self.refused("STORE_NOT_FOUND", WriterLock(case / "missing").acquire)
        finally:
            remove_case_dir(case)


# ---------------------------------------------------------------------------
# Connection policy and handle state


class ConnectionPolicy(RefusalAssertions):
    def test_pragmas_read_back_in_every_open_mode(self) -> None:
        expected = {"foreign_keys": 1, "journal_mode": "wal", "synchronous": 2, "trusted_schema": 0,
                    "recursive_triggers": 1}
        with synthetic_store("pragmas") as kit:
            record_incident(kit.facade.store, kit.actor, kit.domain)  # so the last reopen is held
            for name, kw in (("writable", {}), ("read_only", {"read_only": True}),
                             ("full_check", {"full_check": True})):
                with self.subTest(name):
                    facade = kit.reopen(**kw)
                    conn = session(facade.store).conn
                    report = connection.pragma_report(conn)
                    report["journal_mode"] = str(report["journal_mode"]).lower()
                    self.assertEqual(report, expected)
                    self.assertIsNone(conn.isolation_level)  # explicit BEGIN IMMEDIATE only
                    self.assertFalse(conn.in_transaction)
            self.assertEqual(kit.facade.status(actor=owner_of(kit.facade))["mode"], "held")

    def test_closed_handle_refuses_everything(self) -> None:
        with synthetic_store("closed") as kit:
            facade = kit.facade
            facade.close()
            facade.close()  # idempotent
            self.refused("STORE_CLOSED", lambda: facade.status(actor=kit.actor))
            self.refused("STORE_CLOSED", lambda: facade.verify(actor=kit.actor))
            self.refused("STORE_CLOSED", facade.capture_source, kit.capture_request("closed-capture"))
            self.refused("STORE_CLOSED", facade.list_stream, actor=kit.actor, domain_id=kit.domain)
            self.refused("STORE_CLOSED", facade.get_operation, actor=kit.actor, domain_id=kit.domain,
                         kind="capture", operation_id="closed-capture")
            kit.reopen()
            self.assertEqual(kit.facade.status(actor=owner_of(kit.facade))["mode"], "writable")


# ---------------------------------------------------------------------------
# read_only and held modes


class StoreModes(RefusalAssertions):
    def _reads_served(self, kit, source_id: str, capture_op: str, capture_receipt: dict) -> None:
        facade = kit.facade
        view = facade.get_source(actor=kit.actor, domain_id=kit.domain, source_id=source_id)
        self.assertEqual((view["text"], view["revision"], view["is_latest"]), (SYNTHETIC_TEXT, 1, True))
        stream = facade.list_stream(actor=kit.actor, domain_id=kit.domain)
        self.assertEqual([i["source_id"] for i in stream["items"]], [source_id])
        op = facade.get_operation(actor=kit.actor, domain_id=kit.domain, kind="capture", operation_id=capture_op)
        self.assertEqual((op["state"], op["receipt"]), ("completed", capture_receipt))
        self.assertIn("items", facade.search_sources(actor=kit.actor, domain_id=kit.domain, query="氧化镓"))
        self.assertEqual(facade.status(actor=owner_of(facade))["store_id"], kit.info["store_id"])

    def _all_writes_refused(self, kit, source_id: str, code: str) -> None:
        conn = session(kit.facade.store).conn
        before = _counts(conn)
        for name, call in write_calls(kit.facade, kit.actor, kit.domain, source_id).items():
            with self.subTest(write=name):
                self.refused(code, call)
                self.assertFalse(conn.in_transaction)
        self.assertEqual(_counts(conn), before)

    def test_read_only_mode_refuses_writes_and_serves_reads(self) -> None:
        with synthetic_store("read-only") as kit:
            receipt = kit.facade.capture_source(kit.capture_request("ro-capture-1"))["receipt"]
            kit.reopen(read_only=True)
            status = kit.facade.status(actor=owner_of(kit.facade))
            self.assertEqual((status["mode"], status["held_reasons"]), ("read_only", []))
            self._all_writes_refused(kit, receipt["source_id"], "STORE_NOT_WRITABLE")
            self._reads_served(kit, receipt["source_id"], "ro-capture-1", receipt)
            report = kit.facade.verify(actor=owner_of(kit.facade))
            self.assertTrue(report["ok"], report)
            # Derived projection rows are writes too: a read_only handle refuses maintenance (AUT-04).
            before = _counts(session(kit.facade.store).conn)
            self.refused("STORE_NOT_WRITABLE", lambda: kit.facade.refresh_projection(actor=kit.actor))
            self.assertEqual(_counts(session(kit.facade.store).conn), before)
            # read_only is a request of that open, not a durable state.
            kit.reopen()
            self.assertEqual(kit.facade.status(actor=owner_of(kit.facade))["mode"], "writable")
            self.assertIs(kit.facade.capture_source(kit.capture_request("ro-capture-2"))["replayed"], False)

    def test_open_incident_holds_store(self) -> None:
        with synthetic_store("held") as kit:
            receipt = kit.facade.capture_source(kit.capture_request("held-capture-1"))["receipt"]
            record_incident(kit.facade.store, kit.actor, kit.domain)
            for kw in ({}, {"read_only": True}):
                with self.subTest(open=kw):
                    kit.reopen(**kw)
                    status = kit.facade.status(actor=owner_of(kit.facade))
                    self.assertEqual((status["mode"], status["held_reasons"]), ("held", ["open_incident"]))
                    self._all_writes_refused(kit, receipt["source_id"], "INT_INCIDENT_OPEN")
                    # Replay is held too (SC §11), never answered from the stored receipt.
                    exc = self.refused("INT_INCIDENT_OPEN", kit.facade.capture_source,
                                       kit.capture_request("held-capture-1"))
                    self.assertEqual(exc.outcome, "held")
                    self._reads_served(kit, receipt["source_id"], "held-capture-1", receipt)
                    report = kit.facade.verify(actor=owner_of(kit.facade))
                    self.assertEqual((report["open_incidents"], report["ok"]), (1, False))
            kit.facade.close()
            cli = kit.run_cli("capture", "--store", str(kit.store_dir), "--actor", kit.actor, "--domain", kit.domain,
                              "--operation-id", "held-cli-capture", "--captured-at", CAPTURED_AT,
                              "--text", "synthetic held note")
            self.assertEqual(cli.returncode, 5)
            self.assertEqual(_cli_doc(cli)["error"]["code"], "INT_INCIDENT_OPEN")
            kit.reopen()
            self.assertEqual(_one(session(kit.facade.store).conn, "SELECT count(*) FROM integrity_incident WHERE "
                                                          "incident_status = 'open'"), 1)  # never auto-resolved

    def test_unfinished_operation_holds_store_without_repair(self) -> None:
        with synthetic_store("unfinished") as kit:
            receipt = kit.facade.capture_source(kit.capture_request("unfinished-capture"))["receipt"]
            # An interrupted multi-transaction operation: its intent committed as effect_pending, no receipt.
            # (A single-transaction operation can no longer commit while 'started': the seal refuses it.)
            kernel_txn(kit.facade.store, "checkpoint", actor=kit.actor, domain=kit.domain, op_kind="checkpoint",
                       op_id="interrupted-checkpoint", receipt=False,
                       body=lambda conn, seq, op, now: conn.execute(
                           "UPDATE operation SET operation_state = 'effect_pending', state_seq = ? "
                           "WHERE operation_pk = ?", (seq, op)))
            for _ in range(2):  # reopening never completes or fails the operation by itself
                kit.reopen()
                status = kit.facade.status(actor=owner_of(kit.facade))
                self.assertEqual((status["mode"], status["held_reasons"]), ("held", ["unfinished_operation"]))
                view = kit.facade.get_operation(actor=kit.actor, domain_id=kit.domain, kind="checkpoint",
                                                operation_id="interrupted-checkpoint")
                self.assertEqual(view["state"], "effect_pending")
                self.assertNotIn("receipt", view)
                self.assertEqual(self.refused("INT_INCIDENT_OPEN", kit.facade.capture_source,
                                              kit.capture_request("unfinished-capture-2")).outcome, "held")
                self._reads_served(kit, receipt["source_id"], "unfinished-capture", receipt)
                self.assertEqual(kit.facade.verify(actor=owner_of(kit.facade))["unfinished_operations"], 1)


# ---------------------------------------------------------------------------
# LN-T: quiesce, retire, no reactivation


class LineageRetirement(RefusalAssertions):
    def _retired(self, kit) -> dict:
        """Capture, quiesce and retire through kernel transactions; return what was captured."""
        receipt = kit.facade.capture_source(kit.capture_request("lnt-capture-1"))["receipt"]
        view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain, source_id=receipt["source_id"])
        cutoff = quiesce(kit.facade.store, kit.actor, kit.domain)
        kit.reopen()
        retire_seq, retire_op = retire(kit.facade.store, kit.actor, kit.domain, cutoff)
        return {"receipt": receipt, "view": view, "cutoff": cutoff, "retire_seq": retire_seq, "retire_op": retire_op}

    def test_quiesce_refuses_ordinary_writes_in_session_and_after_reopen(self) -> None:
        with synthetic_store("lnt-quiesce") as kit:
            receipt = kit.facade.capture_source(kit.capture_request("lnt-capture-q"))["receipt"]
            quiesce(kit.facade.store, kit.actor, kit.domain)
            conn = session(kit.facade.store).conn
            before = _counts(conn)
            # Writer admission rechecks the designation inside BEGIN IMMEDIATE (SC §3.1).
            self.assertEqual(kit.facade.status(actor=owner_of(kit.facade))["mode"], "writable")
            self.refused("STORE_NOT_WRITABLE", kit.facade.capture_source, kit.capture_request("lnt-capture-q2"))
            self.assertEqual(_counts(conn), before)
            kit.reopen()
            status = kit.facade.status(actor=owner_of(kit.facade))
            self.assertEqual((status["mode"], status["held_reasons"]), ("held", ["designation"]))
            exc = self.refused_any(("INT_INCIDENT_OPEN", "STORE_NOT_WRITABLE"), kit.facade.capture_source,
                                   kit.capture_request("lnt-capture-q3"))
            self.assertEqual(exc.outcome, "held")
            self.assertEqual(kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                                   source_id=receipt["source_id"])["text"], SYNTHETIC_TEXT)
            self.assertEqual(_counts(session(kit.facade.store).conn), before)

    def test_retired_store_is_read_only_for_good(self) -> None:
        with synthetic_store("lnt-retired") as kit:
            done = self._retired(kit)
            lin = kit.facade.store.identity.lineage_id
            for attempt in range(2):  # a retired instance stays retired across restarts
                with self.subTest(reopen=attempt):
                    kit.reopen()  # read_only not requested
                    status = kit.facade.status(actor=owner_of(kit.facade))
                    self.assertEqual((status["mode"], status["held_reasons"]), ("read_only", []))
                    self.assertEqual((status["store_id"], status["lineage_id"]),
                                     (kit.info["store_id"], kit.info["lineage_id"]))
            conn = session(kit.facade.store).conn
            self.assertEqual(conn.execute("SELECT designation_state, state_seq FROM writer_designation").fetchall(),
                             [("retired", done["retire_seq"])])
            self.assertEqual(_one(conn, "SELECT store_role FROM store_meta"), "retired")
            self.assertEqual(conn.execute("SELECT lineage_id, cutoff_seq, retirement_operation_pk, "
                                          "successor_lineage_id FROM lineage_retirement").fetchall(),
                             [(lin, done["cutoff"], done["retire_op"], None)])
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])
            # Every write kind is refused and nothing is written.
            before = _counts(conn)
            for name, call in write_calls(kit.facade, kit.actor, kit.domain, done["receipt"]["source_id"]).items():
                with self.subTest(write=name):
                    self.refused("STORE_NOT_WRITABLE", call)
            self.assertEqual(_counts(conn), before)
            # Earlier work is preserved and readable.
            view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                         source_id=done["receipt"]["source_id"])
            self.assertEqual(view, done["view"])
            op = kit.facade.get_operation(actor=kit.actor, domain_id=kit.domain, kind="capture",
                                          operation_id="lnt-capture-1")
            self.assertEqual((op["state"], op["receipt"]), ("completed", done["receipt"]))
            self.assertEqual(len(kit.facade.list_stream(actor=kit.actor, domain_id=kit.domain)["items"]), 1)
            # Projection maintenance on the retired store is refused; nothing is written (AUT-04).
            self.refused("STORE_NOT_WRITABLE", lambda: kit.facade.refresh_projection(actor=kit.actor))
            self.assertEqual(_counts(conn), before)
            # A second process cannot write either; its read-only status sees the retirement.
            kit.facade.close()
            cli = kit.run_cli("capture", "--store", str(kit.store_dir), "--actor", kit.actor, "--domain", kit.domain,
                              "--operation-id", "lnt-cli-capture", "--captured-at", CAPTURED_AT,
                              "--text", "synthetic retired note")
            self.assertEqual(cli.returncode, 5)
            self.assertEqual(_cli_doc(cli)["error"]["code"], "STORE_NOT_WRITABLE")
            status = kit.run_cli("status", "--store", str(kit.store_dir), "--actor", kit.actor)
            self.assertEqual(status.returncode, 0)
            self.assertEqual(_cli_doc(status)["result"]["mode"], "read_only")
            kit.reopen()
            self.assertEqual(_counts(session(kit.facade.store).conn), before)

    def test_retired_lineage_has_no_reactivation_path(self) -> None:
        with synthetic_store("lnt-reactivate") as kit:
            done = self._retired(kit)
            kit.reopen()
            store = kit.facade.store
            conn = session(store).conn
            ident = store.identity
            before = _counts(conn)
            now = fmt_utc(kit.clock())
            # No commit of any kind is admissible on the retired lineage (so no successor in place).
            for kind in schema.TXN_KINDS:
                with self.subTest(txn_kind=kind):
                    op = None if kind in schema.NON_OPERATION_TXN_KINDS else new_id("op")
                    stmt = ("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                            "committed_utc) VALUES (?,?,?,?,1,?)", (ident.lineage_id, kind, op, kit.actor, now))
                    # Outside the kernel the write never reaches the DDL (RP02 R02-02) ...
                    with self.assertRaisesRegex(sqlite3.DatabaseError, "not authorized"):
                        conn.execute(*stmt)
                    # ... and inside the kernel's own section the DDL refuses it on the retired lineage.
                    self.raw_refused("COMMIT_DESIGNATION", conn, stmt, guard=session(store).guard)
            # The designation is terminal even for a raw status update: with no admissible commit on the
            # retired lineage, the update can only reuse the last (sealed) seq and is refused as such. (The
            # DESIGNATION_TERMINAL transition rule itself is pinned in test_schema_structure.)
            for state in ("active", "ready", "staging", "quiescing", "blocked", "recovery_isolated"):
                with self.subTest(designation=state):
                    self.raw_refused("COMMIT_SEALED", conn, (
                        "UPDATE writer_designation SET designation_state = ? WHERE lineage_id = ?",
                        (state, ident.lineage_id)))
            self.raw_refused("STORE_META_TERMINAL_ROLE", conn, ("UPDATE store_meta SET store_role = 'primary'", ()))
            self.raw_refused("NO_DELETE", conn, ("DELETE FROM lineage_retirement", ()))
            # A new active lineage cannot be swapped in place of the retired instance.
            new_lin, new_inst = new_id("lin"), new_id("inst")
            self.raw_refused("COMMIT_SEALED", conn,
                             ("INSERT INTO lineage VALUES (?,?,?,2,'handoff',?,?,?,NULL,NULL,?,?)",
                              (new_lin, ident.store_id, new_inst, done["retire_op"], ident.lineage_id,
                               done["cutoff"], now, done["retire_seq"])),
                             ("INSERT INTO writer_designation VALUES (?, 'active', ?, ?)",
                              (new_lin, done["retire_seq"], done["retire_seq"])),
                             ("UPDATE store_meta SET current_lineage_id = ?, store_instance_id = ?, "
                              "store_role = 'primary'", (new_lin, new_inst)))
            self.assertEqual(_counts(conn), before)
            # The service surface offers no reactivation either: succession procedures are honest stubs.
            for name in ("promote", "migrate_store", "restore_inspect", "resolve_incident"):
                with self.subTest(stub=name):
                    self.assertEqual(self.refused("WP_NOT_IMPLEMENTED", getattr(kit.facade, name), {}).outcome,
                                     "not_implemented")
            kit.reopen()
            status = kit.facade.status(actor=owner_of(kit.facade))
            self.assertEqual((status["mode"], status["lineage_id"]), ("read_only", kit.info["lineage_id"]))
            self.assertEqual(_one(session(kit.facade.store).conn, "SELECT designation_state FROM writer_designation"),
                             "retired")
            self.assertTrue(kit.facade.verify(actor=owner_of(kit.facade))["ok"])

    def test_retired_store_refuses_rows_without_a_new_commit(self) -> None:
        # Writer admission at the row level: every authoritative row must belong to the commit that
        # created it. A raw writer that reuses the last committed seq would add rows to the retired
        # lineage without any admissible commit_log row.
        with synthetic_store("lnt-piggyback") as kit:
            done = self._retired(kit)
            kit.reopen()
            conn = session(kit.facade.store).conn
            before = _counts(conn)
            conn.execute("BEGIN IMMEDIATE")
            try:
                with self.assertRaises(sqlite3.IntegrityError):
                    conn.execute("INSERT INTO actor VALUES (?, 'person', 'Synthetic Late Actor', ?)",
                                 (new_id("actor"), done["retire_seq"]))
            finally:
                conn.execute("ROLLBACK")  # keep the retired store unchanged whatever the outcome
            self.assertEqual(_counts(conn), before)


# ---------------------------------------------------------------------------
# verify()


class Verify(CaseDirTestCase):
    label = "verify"

    def test_verify_healthy_store(self) -> None:
        with synthetic_store("verify-healthy") as kit:
            for i in range(3):
                kit.facade.capture_source(kit.capture_request(f"verify-capture-{i}", text=f"{SYNTHETIC_TEXT} #{i}"))
            kit.facade.refresh_projection(actor=owner_of(kit.facade))
            expected = {"quick_check": True, "foreign_key_violations": 0, "schema_matches": True,
                        "fts_tables_match": True, "pointer_mismatches": {}, "digest_mismatches": {},
                        "unfinished_operations": 0, "open_incidents": 0, "ok": True}
            before = _counts(session(kit.facade.store).conn)
            self.assertEqual(kit.facade.verify(actor=owner_of(kit.facade)), expected)
            rendered = json.dumps(kit.facade.verify(actor=owner_of(kit.facade)), ensure_ascii=False)
            for secret in (kit.actor, kit.domain, kit.info["store_id"], SYNTHETIC_TEXT):
                self.assertNotIn(secret, rendered)  # value-free report
            kit.reopen(read_only=True)
            self.assertEqual(kit.facade.verify(actor=owner_of(kit.facade)), expected)
            self.assertEqual(_counts(session(kit.facade.store).conn), before)  # verify writes nothing

    def test_verify_reports_receipt_digest_tamper_without_repair(self) -> None:
        root = self.dev_root()
        store_dir, info = self.create(root)
        db = store_dir / DB_NAME
        forged = canonical.digest(LOCAL_RECEIPT, {"synthetic": "forged"})
        with closing(sqlite3.connect(str(db), isolation_level=None)) as c:
            guard = _one(c, "SELECT sql FROM sqlite_master WHERE name = 'receipt_immutable'")
            c.execute("DROP TRIGGER receipt_immutable")
            c.execute("UPDATE receipt SET receipt_digest = ?", (forged,))
            c.execute(guard)  # identical DDL text again, so only verify() can notice
        facade = self.open(store_dir, root)
        for _ in range(2):
            report = facade.verify(actor=owner_of(facade))
            self.assertEqual(report["digest_mismatches"], {"receipt": 1})
            self.assertIs(report["ok"], False)
        self.assertEqual(_one(session(facade.store).conn, "SELECT receipt_digest FROM receipt"), forged)


if __name__ == "__main__":
    unittest.main()
