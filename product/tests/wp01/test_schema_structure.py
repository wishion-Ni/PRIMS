"""Structural rules of schema v1 on the real DDL: writer admission, lineage, immutability,
pointers, sources, evidence, operations, request path. Raw SQL writers throughout."""

from __future__ import annotations

import re
import sqlite3
import unittest

from prims.core import canonical
from prims.store import schema
from tests.support import load_fixture
from tests.support.rawdb import T0, RawDB


class Base(unittest.TestCase):
    def setUp(self) -> None:
        self.db = RawDB()
        self.db.load_catalog(load_fixture("ds10/catalog.json"))

    def refused(self, fragment, fn, *args, **kwargs):
        before = self.db.max_seq()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            fn(*args, **kwargs)
        self.assertIn(fragment, str(cm.exception))
        self.assertFalse(self.db.conn.in_transaction)
        self.assertEqual(self.db.max_seq(), before)
        return cm.exception

    def in_txn(self, sql, *args, txn_kind="checkpoint", op_kind="checkpoint", **kw):
        def run():
            with self.db.txn(txn_kind, op_kind, **kw) as t:
                self.db.x(sql.replace(":seq", str(t.seq)).replace(":op", repr(t.op) if t.op else "NULL"), *args)
        return run


class SchemaShape(Base):
    def test_all_tables_strict_and_guarded(self) -> None:
        db = self.db
        for name in schema.TABLE_NAMES:
            ddl = db.one("SELECT sql FROM sqlite_master WHERE type='table' AND name=?", name)
            self.assertTrue(ddl.rstrip().endswith("STRICT"), name)
            triggers = {r[0] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type='trigger' "
                                                       "AND tbl_name=?", (name,))}
            if name in schema.DERIVED_TABLES:
                continue
            self.assertIn(f"{name}_no_delete", triggers)
            self.assertTrue(f"{name}_immutable" in triggers or f"{name}_frozen_columns" in triggers, name)

    def test_foreign_keys_enforced_and_clean(self) -> None:
        self.assertEqual(self.db.one("PRAGMA foreign_keys"), 1)
        self.assertEqual(self.db.conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(self.db.one("PRAGMA integrity_check"), "ok")

    def test_deferred_fks_are_named_and_limited(self) -> None:
        text = schema.schema_sql()
        self.assertNotIn("defer_foreign_keys", text)
        self.assertNotIn("foreign_keys=OFF", text.replace(" ", ""))
        deferred = len(re.findall(r"DEFERRABLE INITIALLY DEFERRED", text))
        self.assertGreater(deferred, 0)
        self.assertLessEqual(deferred, 25)

    def test_schema_digest_stable_and_profiled(self) -> None:
        self.assertEqual(schema.schema_digest(), schema.schema_digest())
        self.assertTrue(canonical.is_digest_string(schema.schema_digest()))
        self.assertEqual(self.db.one("SELECT migration_digest FROM schema_migration WHERE to_version = 1"),
                         schema.schema_digest())

    def test_trigger_messages_are_fixed_literals(self) -> None:
        for m in re.finditer(r"RAISE\(ABORT, '([^']*)'\)", schema.schema_sql()):
            self.assertRegex(m.group(1), r"^PRIMS:[A-Z0-9_]+$")

    def test_fts_ddl(self) -> None:
        c = sqlite3.connect(":memory:")
        c.execute(schema.fts_table_ddl(3))
        c.execute("INSERT INTO fts_d3(body, target_kind, target_id, target_revision, field) "
                  "VALUES ('氧化镓薄膜 Ga2O3', 'source', 'src_x', 1, 'text')")
        self.assertEqual(c.execute("SELECT count(*) FROM fts_d3 WHERE fts_d3 MATCH '氧化镓'").fetchone()[0], 1)
        for bad in (0, -1, True, "1"):
            with self.assertRaises(ValueError):
                schema.fts_table_name(bad)


class WriterAdmission(Base):
    def test_created_seq_must_be_current(self) -> None:
        db = self.db
        self.refused("PRIMS:CREATED_SEQ_NOT_CURRENT",
                     self.in_txn("INSERT INTO actor VALUES ('actor_late1', 'person', 'X', 1)"))

    def test_write_without_commit_log_row(self) -> None:
        db = self.db

        def write():
            db.conn.execute("BEGIN IMMEDIATE")
            try:
                db.x("INSERT INTO actor VALUES ('actor_late2', 'person', 'X', ?)", db.max_seq() + 1)
                db.conn.execute("COMMIT")
            except BaseException:
                db.conn.execute("ROLLBACK")
                raise
        self.refused("PRIMS:CREATED_SEQ_NOT_CURRENT", write)

    def test_second_genesis_refused(self) -> None:
        self.refused("PRIMS:COMMIT_DESIGNATION", self.in_txn("SELECT 1", txn_kind="genesis", op_kind="genesis"))

    def test_commit_for_other_lineage_refused(self) -> None:
        self.refused("PRIMS:COMMIT_LINEAGE", self.in_txn("SELECT 1", lineage="lin_000000000999"))

    def test_incident_txn_without_operation(self) -> None:
        with self.db.txn("incident") as t:
            self.db.x("INSERT INTO integrity_incident VALUES ('inc_000000000aa1','pointer_mismatch',?,NULL,?,"
                      "'open',NULL,?,?)", self.db.d1, t.seq, t.seq, t.seq)
        self.refused("CHECK constraint failed", self.in_txn("SELECT 1", txn_kind="incident", op_kind="checkpoint"))

    def _quiesce(self):
        with self.db.txn("retire", "retire") as t:
            self.db.x("UPDATE writer_designation SET designation_state='quiescing', state_seq=? WHERE lineage_id=?",
                      t.seq, self.db.lin)

    def test_quiescing_refuses_ordinary_writes(self) -> None:
        self._quiesce()
        self.refused("PRIMS:COMMIT_DESIGNATION", self.db.capture, self.db.d1)
        self.refused("PRIMS:COMMIT_DESIGNATION", self.in_txn("SELECT 1"))

    def test_retirement_is_terminal(self) -> None:
        db = self.db
        self._quiesce()
        self.refused("PRIMS:DESIGNATION_RETIREMENT_ROW", self.in_txn(
            "UPDATE writer_designation SET designation_state='retired', state_seq=:seq", txn_kind="retire",
            op_kind="retire"))
        with db.txn("retire", "retire") as t:
            db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)", db.lin, t.seq - 1,
                 "sha256:" + "c" * 64, t.op, T0, t.seq)
            db.x("UPDATE writer_designation SET designation_state='retired', state_seq=? WHERE lineage_id=?",
                 t.seq, db.lin)
            db.x("UPDATE store_meta SET store_role='retired'")
        for kind in ("retire", "checkpoint", "promote", "incident"):
            with self.subTest(kind=kind):
                self.refused("PRIMS:COMMIT_DESIGNATION", self.in_txn(
                    "SELECT 1", txn_kind=kind, op_kind=None if kind == "incident" else kind))
        # Even a raw trigger-level reactivation cannot be expressed: no commit row is admissible.
        self.assertEqual(db.one("SELECT designation_state FROM writer_designation"), "retired")

    def test_designation_transitions(self) -> None:
        self.refused("PRIMS:DESIGNATION_TRANSITION", self.in_txn(
            "UPDATE writer_designation SET designation_state='ready', state_seq=:seq"))
        self.refused("PRIMS:DESIGNATION_TRANSITION", self.in_txn(
            "UPDATE writer_designation SET designation_state='retired', state_seq=:seq", txn_kind="retire",
            op_kind="retire"))

    def test_initial_designation_follows_origin(self) -> None:
        db = self.db
        sql = ("INSERT INTO lineage VALUES ('lin_0000000000c1', ?, 'inst_0000000000c1', 2, 'recovery_candidate', :op, "
               "?, 1, NULL, NULL, ?, :seq); INSERT_DESIGNATION")

        def write(state):
            def run():
                with db.txn("checkpoint", "checkpoint") as t:
                    db.x("INSERT INTO lineage VALUES ('lin_0000000000c1', ?, 'inst_0000000000c1', 2, "
                         "'recovery_candidate', ?, ?, 1, NULL, NULL, ?, ?)", db.store, t.op, db.lin, T0, t.seq)
                    db.x("INSERT INTO writer_designation VALUES ('lin_0000000000c1', ?, ?, ?)", state, t.seq, t.seq)
            return run
        del sql
        self.refused("PRIMS:DESIGNATION_INITIAL", write("active"))
        write("staging")()

    def test_store_identity_rules(self) -> None:
        db = self.db
        self.refused("PRIMS:IMMUTABLE_COLUMN", self.in_txn("UPDATE store_meta SET store_id='store_0000000000ff'"))
        self.refused("PRIMS:IMMUTABLE_COLUMN", self.in_txn("UPDATE store_meta SET dev_profile=0"))
        self.refused("PRIMS:STORE_META_SCHEMA", self.in_txn("UPDATE store_meta SET schema_version=0"))
        self.refused("PRIMS:STORE_META_TERMINAL_ROLE", self.in_txn("UPDATE store_meta SET store_role='restore_inspection'"))

        def reidentify(same_instance):
            def run():
                with db.txn("checkpoint", "checkpoint") as t:
                    db.x("INSERT INTO lineage VALUES ('lin_0000000000d1', ?, 'inst_0000000000d1', 2, 'handoff', ?, "
                         "?, ?, NULL, NULL, ?, ?)", db.store, t.op, db.lin, t.seq - 1, T0, t.seq)
                    db.x("INSERT INTO writer_designation VALUES ('lin_0000000000d1', 'active', ?, ?)", t.seq, t.seq)
                    if same_instance:
                        db.x("UPDATE store_meta SET current_lineage_id='lin_0000000000d1'")
                    else:
                        db.x("UPDATE store_meta SET current_lineage_id='lin_0000000000d1', "
                             "store_instance_id='inst_0000000000d1'")
            return run
        self.refused("PRIMS:STORE_META_REIDENTIFY_KIND", reidentify(True))
        self.refused("PRIMS:STORE_META_REIDENTIFY_KIND", reidentify(False))
        self.refused("PRIMS:STORE_META_SINGLE", self.in_txn(
            "INSERT INTO store_meta SELECT 2, store_id, store_instance_id, store_role, current_lineage_id, "
            "schema_version, canonical_profile, digest_profile, dev_profile, created_utc, :seq FROM store_meta"))


class Immutability(Base):
    def test_immutable_rows(self) -> None:
        db = self.db
        rec = db.create_record(db.d1)
        db.capture(db.d1)
        for sql in ("UPDATE actor SET display_label='changed'", "UPDATE lineage SET writer_generation=9",
                    "UPDATE record_revision SET label='changed'", "UPDATE commit_log SET committed_utc=committed_utc",
                    "UPDATE receipt SET receipt_digest=receipt_digest", "UPDATE schema_migration SET app_build='x'",
                    "UPDATE operation_issuer SET description='x'", "UPDATE type_def SET field_schema='{}'"):
            with self.subTest(sql=sql):
                self.refused("PRIMS:IMMUTABLE", self.in_txn(sql))
        for table in ("record_revision", "record", "commit_log", "operation", "receipt", "source_capture", "grant_",
                      "domain", "lineage", "actor", "catalog_version"):
            with self.subTest(table=table):
                self.refused("PRIMS:NO_DELETE", self.in_txn(f"DELETE FROM {table}"))
        self.assertEqual(db.one("SELECT count(*) FROM record WHERE record_id=?", rec), 1)

    def test_lifecycle_rows_freeze_other_columns(self) -> None:
        self.db.create_record(self.db.d1)
        for sql in ("UPDATE operation SET payload_digest=?", "UPDATE grant_ SET capability='admit'",
                    "UPDATE domain SET label='other'", "UPDATE record SET type_key='instrument'"):
            args = ("sha256:" + "e" * 64,) if "?" in sql else ()
            with self.subTest(sql=sql):
                self.refused("PRIMS:IMMUTABLE_COLUMN", self.in_txn(sql, *args))

    def test_status_seq_must_be_current(self) -> None:
        self.refused("PRIMS:SEQ_CURRENT", self.in_txn("UPDATE grant_ SET grant_status='revoked', status_seq=1 "
                                                      "WHERE capability='search'"))


class Authority(Base):
    def test_policy_revision_sequence_and_pointer(self) -> None:
        db = self.db
        self.refused("PRIMS:POLICY_REVISION_SEQUENCE", self.in_txn(
            "INSERT INTO domain_policy VALUES (?,3,'owner_local',NULL,'durable_local',?,NULL,:seq)", db.d1, T0))
        self.refused("PRIMS:DOMAIN_POLICY_POINTER", self.in_txn(
            "UPDATE domain SET current_policy_revision=2, status_seq=:seq"))
        with db.txn("policy_revise", "policy_revise") as t:
            db.x("INSERT INTO domain_policy VALUES (?,2,'owner_local',NULL,'bounded_offline',?,NULL,?)", db.d1, T0,
                 t.seq)
            db.x("UPDATE domain SET current_policy_revision=2, status_seq=? WHERE domain_id=?", t.seq, db.d1)
        self.refused("PRIMS:DOMAIN_POLICY_POINTER", self.in_txn("UPDATE domain SET current_policy_revision=1, status_seq=:seq"))
        # grants must be issued at the current policy revision
        self.refused("PRIMS:GRANT_POLICY_CURRENT", self.in_txn(
            "INSERT INTO grant_ VALUES ('grant_0000000000e1',?,1,?,'export',NULL,NULL,'active',NULL,:op,:seq,:seq)",
            db.d1, db.actor, op_kind="grant_issue", txn_kind="grant_issue"))

    def test_grant_rules(self) -> None:
        db = self.db
        self.refused("UNIQUE constraint failed", self.in_txn(
            "INSERT INTO grant_ VALUES ('grant_0000000000e2',?,1,?,'capture',NULL,NULL,'active',NULL,:op,:seq,:seq)",
            db.d1, db.actor, op_kind="grant_issue", txn_kind="grant_issue"))
        self.refused("CHECK constraint failed", self.in_txn(
            "INSERT INTO grant_ VALUES ('grant_0000000000e3',?,1,?,'ai_egress',NULL,NULL,'active',NULL,:op,:seq,:seq)",
            db.d1, db.actor, op_kind="grant_issue", txn_kind="grant_issue"))
        with db.txn("grant_revoke", "grant_revoke") as t:
            db.x("UPDATE grant_ SET grant_status='revoked', status_seq=? WHERE capability='search'", t.seq)
        self.refused("PRIMS:GRANT_TERMINAL", self.in_txn(
            "UPDATE grant_ SET grant_status='active', status_seq=:seq WHERE capability='search'"))
        self.refused("PRIMS:GRANT_INITIAL", self.in_txn(
            "INSERT INTO grant_ VALUES ('grant_0000000000e4',?,1,?,'export',NULL,NULL,'revoked',NULL,:op,:seq,:seq)",
            db.d1, db.actor, op_kind="grant_issue", txn_kind="grant_issue"))

    def test_dev_fixture_route_requires_dev_store(self) -> None:
        prod = RawDB(dev_profile=0)
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with prod.txn("route_register", "route_register") as t:
                prod.x("INSERT INTO route VALUES ('route_0000000000f1',1,'dev_fixture',NULL,'p','t','[]',NULL,NULL,"
                       "NULL,?)", t.seq)
        self.assertIn("PRIMS:ROUTE_DEV_FIXTURE", str(cm.exception))

    def test_catalog_membership_sealed(self) -> None:
        db = self.db
        self.refused("PRIMS:CATALOG_SEALED", self.in_txn(
            "INSERT INTO catalog_object_type VALUES (?, 'zz_type', 1, :seq)", db.catalog_version,
            txn_kind="catalog_load", op_kind="catalog_load"))


class RecordsAndPointers(Base):
    def test_pointer_rules(self) -> None:
        db = self.db
        rec = db.create_record(db.d1)
        db.revise_record(rec)
        self.assertEqual(db.one("SELECT current_revision FROM record WHERE record_id=?", rec), 2)
        self.refused("PRIMS:POINTER_NOT_SUCCESSOR", self.in_txn(
            "UPDATE record SET current_revision=1 WHERE record_id=?", rec))
        self.refused("PRIMS:POINTER_NOT_SUCCESSOR", self.in_txn(
            "UPDATE record SET current_revision=3 WHERE record_id=?", rec))

    def _rev(self, rec, rev, base, *, dom=None, type_key="specimen", type_version=1, op_kind="manual_revise"):
        db = self.db
        return self.in_txn(
            "INSERT INTO record_revision VALUES (?,?,?,?,?,?,?,'x','{}','[]',?,'admitted',?,?,?,NULL,'manual',:op,?,:seq)",
            rec, rev, dom or db.d1, db.nid("rrev"), type_key, type_version, db.catalog_version,
            "initial" if rev == 1 else "correction", base, None if rev == 1 else "fix", db.actor, T0,
            txn_kind=op_kind, op_kind=op_kind)

    def test_revision_rules(self) -> None:
        db = self.db
        rec = db.create_record(db.d1)
        db.revise_record(rec)
        self.refused("PRIMS:REVISION_BASE_STALE", self._rev(rec, 2, 1))
        self.refused("constraint failed", self._rev(rec, 4, 2))  # gap
        self.refused("PRIMS:REVISION_INITIAL_EXISTS", self._rev(rec, 1, None, op_kind="manual_create"))
        self.refused("PRIMS:REVISION_TYPE_KEY", self._rev(rec, 3, 2, type_key="instrument"))
        self.refused("PRIMS:REVISION_KIND", self._rev(rec, 3, 2, type_version=2))  # type not in catalog
        d2 = db.add_domain()
        self.refused("constraint failed", self._rev(rec, 3, 2, dom=d2))
        self.refused("PRIMS:REVISION_OPERATION_KIND", self._rev(rec, 3, 2, op_kind="alias_add"))

    def test_record_without_revision_fails_at_commit(self) -> None:
        self.refused("FOREIGN KEY constraint failed", self.in_txn(
            "INSERT INTO record VALUES ('rec_0000000000a1', ?, 'specimen', 'specimen', 1, :seq)", self.db.d1,
            txn_kind="manual_create", op_kind="manual_create"))

    def test_kind_must_match_type(self) -> None:
        db = self.db

        def write():
            with db.txn("manual_create", "manual_create") as t:
                db.x("INSERT INTO record VALUES ('rec_0000000000a2', ?, 'material', 'specimen', 1, ?)", db.d1, t.seq)
                db.x("INSERT INTO record_revision VALUES ('rec_0000000000a2',1,?,?,'specimen',1,?,'x','{}','[]',"
                     "'initial','admitted',NULL,NULL,?,NULL,'manual',?,?,?)", db.d1, db.nid("rrev"),
                     db.catalog_version, db.actor, t.op, T0, t.seq)
        self.refused("PRIMS:REVISION_KIND", write)

    def test_relation_type_membership(self) -> None:
        db = self.db
        spec = db.create_record(db.d1)
        inst = db.create_record(db.d1, "instrument")
        event = db.create_record(db.d1, "measurement_event")

        def relate(subject, obj, mode="logical"):
            def run():
                with db.txn("manual_create", "manual_create") as t:
                    db.x("INSERT INTO relation VALUES ('rel_0000000000b1', ?, 'used_instrument', 1, ?)", db.d1, t.seq)
                    db.x("INSERT INTO relation_revision VALUES ('rel_0000000000b1',1,?,'used_instrument',1,?,?,?,?,?,?,"
                         "NULL,'{}','stated',NULL,'admitted',NULL,NULL,'manual',?,?,?)", db.d1, db.catalog_version,
                         subject, mode, 1 if mode == "pinned" else None, obj, "logical", t.op, T0, t.seq)
            return run
        self.refused("PRIMS:RELATION_SUBJECT_TYPE", relate(spec, inst))
        self.refused("PRIMS:RELATION_SUBJECT_TYPE", relate(inst, inst))
        self.refused("PRIMS:RELATION_OBJECT_TYPE", relate(event, spec))
        relate(event, inst, mode="pinned")()
        self.assertEqual(db.count("relation_revision"), 1)


class Operations(Base):
    def test_operation_state_machine(self) -> None:
        db = self.db

        def run(final, outcome=False):
            def go():
                with db.txn("checkpoint", "checkpoint", receipt=False) as t:
                    if outcome:
                        db.x("INSERT INTO operation_outcome VALUES (?, 'OP_FAILED_NO_EFFECT', '{}', ?)", t.op, t.seq)
                    db.x("UPDATE operation SET operation_state=?, state_seq=? WHERE operation_pk=?", final, t.seq, t.op)
            return go
        self.refused("PRIMS:OPERATION_COMPLETED_WITHOUT_RECEIPT", run("completed"))
        self.refused("PRIMS:OPERATION_OUTCOME_REQUIRED", run("failed_no_effect"))
        run("failed_no_effect", outcome=True)()
        op = db.one("SELECT operation_pk FROM operation ORDER BY created_seq DESC LIMIT 1")
        self.refused("PRIMS:OPERATION_TERMINAL", self.in_txn(
            "UPDATE operation SET operation_state='completed', state_seq=:seq WHERE operation_pk=?", op))

    def test_receipt_once_and_only_for_open_operation(self) -> None:
        db = self.db
        op = db.one("SELECT operation_pk FROM operation WHERE operation_kind='genesis'")
        # a receipt can only be written in its own operation's transaction ...
        self.refused("PRIMS:OPERATION_NOT_CURRENT", self.in_txn(
            "INSERT INTO receipt VALUES ('rcpt_0000000000a1', ?, 'local', 's', '{}', ?, :seq, :seq)", op,
            "sha256:" + "f" * 64))
        # ... and only once: the body's receipt completes (settles) the operation, the second is refused
        self.refused("PRIMS:OPERATION_SETTLED", self.in_txn(
            "INSERT INTO receipt VALUES ('rcpt_0000000000a2', :op, 'local', 's', '{}', ?, :seq, :seq)",
            "sha256:" + "f" * 64))

    def test_operation_must_belong_to_its_transaction(self) -> None:
        db = self.db
        self.refused("PRIMS:OPERATION_NOT_CURRENT", self.in_txn(
            "INSERT INTO operation VALUES ('op_0000000000a9', ?, ?, ?, 'cli', ?, 'alias_add', 'x-1', ?, 'started', "
            ":seq, :seq)", db.inst, db.lin, db.d1, db.actor, "sha256:" + "f" * 64))

    def test_operation_lineage_must_be_current(self) -> None:
        db = self.db

        def write():
            c = db.conn
            c.execute("BEGIN IMMEDIATE")
            try:
                c.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                          "committed_utc) VALUES (?, 'alias_add', 'op_0000000000b9', ?, 1, ?)", (db.lin, db.actor, T0))
                seq = db.max_seq()
                db.insert_operation("op_0000000000b9", "alias_add", seq, domain=db.d1, issuer="cli", actor=db.actor,
                                    op_id="y-1", inst="inst_0000000000b9")
                c.execute("COMMIT")
            except BaseException:
                c.execute("ROLLBACK")
                raise
        self.refused("PRIMS:OPERATION_LINEAGE", write)


class Sources(Base):
    def _src(self, text, **kw):
        db = self.db
        op_kind = kw.pop("op_kind", "capture")
        rev = kw.pop("rev", 1)
        src = kw.pop("src", db.nid("src"))

        def run():
            with db.txn(op_kind, op_kind) as t:
                db.insert_source(src, rev, kw.pop("dom", db.d1), text, t, **kw)
        return run

    def test_text_bounds(self) -> None:
        self.refused("CHECK constraint failed", self._src("a\x00b"))
        self.refused("CHECK constraint failed", self._src("x" * 20001))
        self._src("x" * 20000)()
        self._src("")()  # empty text is representable; the service decides acceptance

    def test_exact_text_round_trip(self) -> None:
        db = self.db
        text = "a\r\nb\rc d eé µ μ 10⁻³ \U0001d70e"
        src = db.capture(db.d1, text)
        self.assertEqual(db.one("SELECT original_text FROM source_capture WHERE source_id=?", src), text)
        self.assertEqual(db.one("SELECT text_sha256 FROM source_capture WHERE source_id=?", src),
                         canonical.text_sha256(text))

    def test_clock_representation(self) -> None:
        self.db.capture(self.db.d1, captured_us=5_000_000)
        self.refused("PRIMS:SOURCE_CLOCK_REGRESSION", self.db.capture, self.db.d1, captured_us=4_000_000)
        self.db.capture(self.db.d1, captured_us=5_000_000)  # equal device time is not a regression
        self.db.capture(self.db.d1, captured_us=4_000_000, clock="suspect")
        self.db.capture(self.db.d1, captured_us=None, clock="unknown_offset")
        self.refused("CHECK constraint failed", self._src("t", clock="device_clock", captured_us=None))

    def test_channel_mode_mapping(self) -> None:
        self.refused("CHECK constraint failed", self._src("t", channel="import", mode="interactive"))
        self.refused("CHECK constraint failed", self._src("t", channel="quick_note", mode="byte_import"))
        self.refused("CHECK constraint failed", self._src("t", channel="quick_note", mode="manual_structured"))
        self._src("t", channel="import", mode="byte_import")()

    def test_correction_chain(self) -> None:
        db = self.db
        src = db.capture(db.d1, "orig")
        self.refused("PRIMS:SOURCE_CORRECTION_KIND", self._src("fixed", src=src, rev=2, base=1, reason="typo",
                                                               op_kind="capture"))
        self._src("fixed", src=src, rev=2, base=1, reason="typo", op_kind="capture_correction")()
        self.refused("PRIMS:SOURCE_BASE_NOT_LATEST", self._src("again", src=src, rev=2, base=1, reason="x",
                                                               op_kind="capture_correction"))
        self.refused("CHECK constraint failed", self._src("no reason", src=src, rev=3, base=2,
                                                          op_kind="capture_correction"))
        self.refused("PRIMS:SOURCE_ID_REUSE", self._src("reuse", src=src))
        self.assertEqual(db.one("SELECT original_text FROM source_capture WHERE source_id=? AND revision=1", src), "orig")


class Evidence(Base):
    def setUp(self) -> None:
        super().setUp()
        db = self.db
        self.text = "昨天在光谱仪A上测量了氧化镓薄膜，3次"
        self.src = db.capture(db.d1, self.text)
        self.rec = db.nid("rec")

    def _create(self, ev_sql=None, *ev_args, attrs="{}"):
        db = self.db

        def run():
            with db.txn("manual_create", "manual_create") as t:
                db.x("INSERT INTO record VALUES (?,?,'specimen','specimen',1,?)", self.rec, db.d1, t.seq)
                db.x("INSERT INTO record_revision VALUES (?,1,?,?,'specimen',1,?,'x',?,'[]','initial','admitted',NULL,"
                     "NULL,?,NULL,'manual',?,?,?)", self.rec, db.d1, db.nid("rrev"), db.catalog_version, attrs,
                     db.actor, t.op, T0, t.seq)
                if ev_sql:
                    db.x(ev_sql.replace(":op", repr(t.op)).replace(":seq", str(t.seq)), *ev_args)
        return run

    EV = ("INSERT INTO field_evidence VALUES (?,?,'record',?,1,NULL,NULL,?,'proposal',?,1,?,?,?,?,?,NULL,NULL,?,?,"
          "'explicit_statement','reported',:op,:seq)")

    def ev(self, path="attributes.note", basis="source_anchor", start=3, end=7, quote="光谱仪A", derivation=None,
           reason=None, src=None):
        db = self.db
        return (self.EV, db.nid("evd"), db.d1, self.rec, path, src or self.src, basis, start, end, quote,
                None if quote is None else "sha256:" + "d" * 64, derivation, reason)

    def test_anchor_must_match_committed_text(self) -> None:
        self._create(*self.ev())()

    def test_anchor_mismatch(self) -> None:
        self.refused("PRIMS:EVIDENCE_ANCHOR_TEXT", self._create(*self.ev(quote="光谱仪B")))
        self.refused("PRIMS:EVIDENCE_ANCHOR_TEXT", self._create(*self.ev(start=19, end=23, quote="abcd")))
        # quote length disagrees with the span: the anchor trigger refuses before the CHECK is evaluated
        self.refused("PRIMS:EVIDENCE_ANCHOR_TEXT", self._create(*self.ev(start=3, end=8, quote="光谱仪A")))

    def test_basis_predicates(self) -> None:
        self.refused("CHECK constraint failed", self._create(*self.ev(basis="source_anchor", start=None, end=None,
                                                                      quote=None)))
        self.refused("CHECK constraint failed", self._create(*self.ev(basis="unknown", start=None, end=None,
                                                                      quote=None)))
        self.refused("CHECK constraint failed", self._create(*self.ev(basis="derived", start=None, end=None,
                                                                      quote=None)))
        self._create(*self.ev(basis="unknown", start=None, end=None, quote=None, reason="not stated"))()

    def test_evidence_from_other_domain_source(self) -> None:
        d2 = self.db.add_domain()
        other = self.db.capture(d2, self.text)
        self.refused("FOREIGN KEY constraint failed", self._create(*self.ev(src=other)))

    def test_evidence_operation_must_match_target(self) -> None:
        db = self.db
        self._create()()
        self.refused("PRIMS:EVIDENCE_TARGET_OPERATION", self.in_txn(*self.ev(), txn_kind="manual_revise",
                                                                     op_kind="manual_revise"))

    def test_manual_evidence_requires_manual_source(self) -> None:
        db = self.db
        sql = ("INSERT INTO field_evidence VALUES (?,?,'record',?,1,NULL,NULL,'attributes.note','manual_entry',?,1,NULL,"
               "NULL,NULL,NULL,NULL,NULL,NULL,NULL,NULL,'explicit_statement','reported',:op,:seq)")
        self.refused("PRIMS:EVIDENCE_MANUAL_SOURCE", self._create(sql, db.nid("evd"), db.d1, self.rec, self.src))

    def test_actor_slot_rules(self) -> None:
        db = self.db
        sql = "INSERT INTO actor_slot VALUES (?,1,'attributes.operator',?,?,?,NULL,:op,:seq)"
        self.refused("PRIMS:ACTOR_SLOT_IN_ATTRIBUTES", self._create(sql, self.rec, db.d1, db.actor, None,
                                                                    attrs='{"operator":"x"}'))
        self.refused("CHECK constraint failed", self._create(sql, self.rec, db.d1, db.actor, "both"))
        self._create(sql, self.rec, db.d1, None, "operator not stated")()


class RequestPath(Base):
    def test_request_bindings(self) -> None:
        db = self.db
        src = db.capture(db.d1)
        route = db.route()

        def req(text_sha=None, scope='["source_text"]'):
            def run():
                with db.txn("request") as t:
                    db.x("INSERT INTO proposal_request VALUES (?,?,?,1,?,?,?,?,?,?,?,?,?,?,NULL,'1','t',?,?)",
                         db.nid("req"), db.d1, src, route[0], route[1], db.catalog_version, db.actor,
                         text_sha or db.one("SELECT text_sha256 FROM source_capture WHERE source_id=?", src),
                         db.catalog_digest, "sha256:" + "1" * 64, "sha256:" + "2" * 64, db.inst, db.lin, scope, t.seq)
            return run
        self.refused("PRIMS:REQUEST_TEXT_DIGEST", req(text_sha="sha256:" + "9" * 64))
        self.refused("PRIMS:REQUEST_DISCLOSURE_SCOPE", req(scope='["source_text","records"]'))
        req()()

    def test_attempt_state_machine(self) -> None:
        db = self.db
        src = db.capture(db.d1)
        r = db.request(db.d1, src, [])
        with db.txn("request") as t:
            db.x("INSERT INTO request_attempt VALUES ('att_0000000000a1', ?, 'prepared', NULL, NULL, NULL, NULL, ?, ?, "
                 "?, ?)", r, db.inst, db.lin, t.seq, t.seq)

        def move(state, digest=None, raw=None):
            def run():
                with db.txn("dispatch") as t:
                    db.x("UPDATE request_attempt SET attempt_state=?, dispatch_authority_digest=coalesce(?, "
                         "dispatch_authority_digest), raw_sha256=?, raw_bytes=?, state_seq=?",
                         state, digest, None if raw is None else canonical.raw_sha256(raw), raw, t.seq)
            return run
        self.refused("PRIMS:ATTEMPT_TRANSITION", move("response_received"))
        self.refused("PRIMS:ATTEMPT_DISPATCHED_DIGEST", move("dispatched"))
        move("dispatched", "sha256:" + "4" * 64)()
        self.refused("PRIMS:ATTEMPT_TRANSITION", move("prepared"))
        move("response_received", None, b"{}")()
        self.refused("PRIMS:ATTEMPT_TRANSITION", move("timeout"))


if __name__ == "__main__":
    unittest.main()
