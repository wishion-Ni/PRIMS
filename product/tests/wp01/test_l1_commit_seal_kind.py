"""R1-I01-L1-CR-A01-RP03: F-03 not_sent seal coverage across transaction kinds."""

from __future__ import annotations

import sqlite3
import unittest

from prims.core import canonical
from prims.core.errors import PrimsError
from tests.support import load_fixture
from tests.support.rawdb import RawDB
from tests.support.storekit import session
from tests.wp01.test_l1_outcome_consistency import _RealStoreCase


class NonDispatchSealSyntheticTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = RawDB()
        self.db.load_catalog(load_fixture("ds10/catalog.json"))

    def new_attempt(self):
        db = self.db
        src = db.capture(db.d1, text="Synthetic RP03 source")
        req = db.request(db.d1, src, [])
        att = db.nid("att")
        with db.txn("request") as t:
            db.x("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                 att, req, db.inst, db.lin, t.seq, t.seq)
        return req, att

    def insert_outcome(self, t, req, att, outcome, code):
        self.db.x("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                  "lineage_id, outcome, error_code, held_id, created_seq) VALUES (?,?,?,?,?,?,?,?,?)",
                  req, att, self.db.d1, self.db.inst, self.db.lin, outcome, code, None, t.seq)

    def snapshot(self):
        return (self.db.max_seq(), self.db.count("commit_log"), self.db.count("commit_seal"),
                self.db.count("request_outcome"))

    def test_not_sent_transition_without_outcome_is_refused_in_every_transaction_kind(self) -> None:
        for kind in ("ingest", "request"):
            with self.subTest(kind=kind):
                req, att = self.new_attempt()
                before = self.snapshot()
                with self.assertRaises(sqlite3.IntegrityError) as caught:
                    with self.db.txn(kind) as t:
                        self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                                  "WHERE attempt_id = ?", t.seq, att)
                self.assertIn("COMMIT_NOT_SENT_OUTCOME_MISSING", str(caught.exception))
                self.assertEqual(self.snapshot(), before)
                self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att),
                                 "prepared")
                self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 0)

                # The lawful dispatch settlement remains available after rollback.
                with self.db.txn("dispatch") as t:
                    self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                              "WHERE attempt_id = ?", t.seq, att)
                    self.insert_outcome(t, req, att, "not_sent", "REQ_BINDING")
                self.assertEqual(self.db.one("SELECT outcome FROM request_outcome WHERE attempt_id = ?", att),
                                 "not_sent")

    def test_dispatch_only_not_sent_outcome_restriction_is_retained(self) -> None:
        req, att = self.new_attempt()
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            with self.db.txn("ingest") as t:
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id = ?", t.seq, att)
                self.insert_outcome(t, req, att, "not_sent", "REQ_BINDING")
        self.assertIn("OUTCOME_TRANSACTION_KIND", str(caught.exception))
        self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att),
                         "prepared")


class NonDispatchSealKernelTests(_RealStoreCase):
    LABEL = "rp03-kernel"

    def state_counts(self):
        conn = session(self.store).conn
        return {
            "seq": conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0],
            "commit_log": conn.execute("SELECT count(*) FROM commit_log").fetchone()[0],
            "seals": conn.execute("SELECT count(*) FROM commit_seal").fetchone()[0],
            "outcomes": conn.execute("SELECT count(*) FROM request_outcome").fetchone()[0],
        }

    def test_kernel_ingest_not_sent_transition_without_outcome_fails_seal_rolls_back(self) -> None:
        seeded = self.seed_request(label="rp03-ingest-not-sent")
        before = self.state_counts()

        def body(conn, seq, now):
            conn.execute("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                         "WHERE attempt_id = ?", (seq, seeded["att"]))
            return seq

        with self.assertRaises(PrimsError) as caught:
            self.sys_txn("ingest", seeded["domain"], body)
        self.assertEqual(caught.exception.code, "STORE_CONSTRAINT")
        self.assertEqual(caught.exception.detail.get("rule"), "COMMIT_NOT_SENT_OUTCOME_MISSING")
        self.assertEqual(self.state_counts(), before)
        conn = session(self.store).conn
        self.assertFalse(conn.in_transaction)
        self.assertEqual(conn.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "prepared")
        self.assertEqual(conn.execute("SELECT count(*) FROM request_outcome WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], 0)

        # Lawful dispatch settlement still succeeds after the complete rollback.
        self.settle_not_sent(seeded)
        conn = session(self.store).conn
        self.assertEqual(conn.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "not_sent")
        self.assertEqual(conn.execute("SELECT outcome FROM request_outcome WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "not_sent")
        self.assertGreater(conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0], before["seq"])
