"""DC-04: issuer-bound operation scope, on the real DDL (SQLite NULL semantics exercised)."""

from __future__ import annotations

import sqlite3
import unittest

from prims.store import schema
from tests.support import load_fixture
from tests.support.rawdb import RawDB


class DC04(unittest.TestCase):
    def setUp(self) -> None:
        self.db = RawDB()
        self.db.load_catalog(load_fixture("ds10/catalog.json"))

    def refused(self, fragment, fn, *args, **kwargs):
        before = (self.db.max_seq(), self.db.count("operation"))
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            fn(*args, **kwargs)
        self.assertIn(fragment, str(cm.exception))
        self.assertFalse(self.db.conn.in_transaction)
        self.assertEqual(before, (self.db.max_seq(), self.db.count("operation")))

    def raw_op(self, kind, *, issuer="cli", op_id="client-op-0001", actor=None, domain=None, payload=None,
               txn_kind=None):
        """One committed transaction carrying exactly one operation, issuer forced as given."""
        db = self.db
        c = db.conn
        c.execute("BEGIN IMMEDIATE")
        try:
            pk = db.nid("op")
            c.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, "
                      "committed_utc) VALUES (?,?,?,?,1,'2026-12-11T00:00:00Z')", (db.lin, txn_kind or kind, pk, db.actor))
            seq = db.max_seq()
            db.insert_operation(pk, kind, seq, domain=domain or db.d1, issuer=issuer, actor=actor or db.actor,
                                op_id=op_id, payload_digest=payload)
            db.insert_receipt(pk, seq)
            db.seal(seq)
            c.execute("COMMIT")
            return pk
        except BaseException:
            if c.in_transaction:
                c.execute("ROLLBACK")
            raise

    def test_check_shape_present_in_ddl(self) -> None:
        ddl = self.db.one("SELECT sql FROM sqlite_master WHERE name = 'operation'")
        self.assertIn("CHECK ((operation_kind = 'capture') = (issuer IS NULL))", ddl)
        idx = {r[0]: r[1] for r in self.db.conn.execute(
            "SELECT name, sql FROM sqlite_master WHERE type='index' AND tbl_name='operation'")}
        self.assertIn("WHERE operation_kind = 'capture'", idx["operation_capture_scope"])
        self.assertIn("WHERE operation_kind <> 'capture'", idx["operation_issuer_scope"])

    def test_null_issuer_admission_refused(self) -> None:
        self.refused("CHECK constraint failed", self.raw_op, "admission", issuer=None)

    def test_duplicate_null_issuer_attempts_refused_each_time(self) -> None:
        for _ in range(2):
            self.refused("CHECK constraint failed", self.raw_op, "admission", issuer=None, op_id="dup-null-1")
        for kind in ("manual_create", "capture_correction", "review_approve"):
            self.refused("CHECK constraint failed", self.raw_op, kind, issuer=None)

    def test_capture_with_issuer_refused(self) -> None:
        self.refused("CHECK constraint failed", self.raw_op, "capture", issuer="cli")

    def test_unregistered_issuer_refused(self) -> None:
        for issuer in ("gui", "CLI", "", "cli "):
            self.refused("constraint failed", self.raw_op, "admission", issuer=issuer)

    def test_duplicate_same_scope_cli_operation_refused(self) -> None:
        self.raw_op("admission", op_id="client-op-7")
        self.refused("UNIQUE constraint failed", self.raw_op, "admission", op_id="client-op-7")

    def test_same_operation_id_changed_payload_refused(self) -> None:
        self.raw_op("alias_add", op_id="client-op-8", payload="sha256:" + "a" * 64)
        self.refused("UNIQUE constraint failed", self.raw_op, "alias_add", op_id="client-op-8",
                     payload="sha256:" + "b" * 64)

    def test_duplicate_capture_scope_refused(self) -> None:
        self.raw_op("capture", issuer=None, op_id="cap-1")
        self.refused("UNIQUE constraint failed", self.raw_op, "capture", issuer=None, op_id="cap-1")

    def test_scope_dimensions_are_distinct(self) -> None:
        db = self.db
        d2 = db.add_domain()
        other = db.nid("actor")
        with db.txn("actor_create", "actor_create") as t:
            db.x("INSERT INTO actor VALUES (?, 'person', 'Synthetic Second', ?)", other, t.seq)
        self.raw_op("admission", op_id="shared-id")
        self.raw_op("admission", op_id="shared-id", domain=d2)        # other domain
        self.raw_op("admission", op_id="shared-id", actor=other)      # other actor
        self.raw_op("alias_add", op_id="shared-id")                   # other kind
        self.raw_op("capture", issuer=None, op_id="shared-id")        # capture scope has no issuer
        self.assertEqual(db.one("SELECT count(*) FROM operation WHERE operation_id = 'shared-id'"), 5)

    def test_wire_values_kept(self) -> None:
        self.assertIn("admission", schema.OPERATION_KINDS)
        self.assertIn("capture", schema.OPERATION_KINDS)
        self.assertNotIn("admit", schema.OPERATION_KINDS)
        # The operation-kind CHECK is asserted in the DDL test; a raw insert of 'admit' under an admission
        # commit is refused first by the kind-binding trigger (operation kind must equal commit kind).
        self.refused("PRIMS:OPERATION_TXN_KIND", self.raw_op, "admit", txn_kind="admission")
        self.refused("PRIMS:COMMIT_DESIGNATION", self.raw_op, "admit")  # commit admission refuses unknown kinds

    def test_sqlite_null_distinctness_is_real_hazard(self) -> None:
        # Demonstrates why the design does not rely on a plain UNIQUE over a nullable issuer.
        c = sqlite3.connect(":memory:")
        c.execute("CREATE TABLE t (issuer TEXT, kind TEXT, op TEXT, UNIQUE (issuer, kind, op)) STRICT")
        c.execute("INSERT INTO t VALUES (NULL, 'admission', 'x')")
        c.execute("INSERT INTO t VALUES (NULL, 'admission', 'x')")
        self.assertEqual(c.execute("SELECT count(*) FROM t").fetchone()[0], 2)
        c.close()

    def test_issuer_registry_seeded_with_cli_only(self) -> None:
        self.assertEqual([r[0] for r in self.db.conn.execute("SELECT issuer FROM operation_issuer")], ["cli"])
        self.assertEqual(schema.SEEDED_ISSUERS[0][0], "cli")


if __name__ == "__main__":
    unittest.main()
