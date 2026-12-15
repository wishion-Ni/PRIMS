"""R1-I01-L1-CR-A01-RP02: F-02 reciprocal Commit Seal consistency."""

from __future__ import annotations

import sqlite3
import unittest

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import new_id
from tests.support import load_fixture
from tests.support.rawdb import RawDB
from tests.support.storekit import session
from tests.wp01.test_l1_outcome_consistency import _RealStoreCase


class CommitSealSyntheticTests(unittest.TestCase):
    RAW = b'{"synthetic": true}'

    def setUp(self) -> None:
        self.db = RawDB()
        self.db.load_catalog(load_fixture("ds10/catalog.json"))

    def new_attempt(self):
        db = self.db
        src = db.capture(db.d1, text="Synthetic RP02 source")
        req = db.request(db.d1, src, [])
        att = db.nid("att")
        with db.txn("request") as t:
            db.x("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                 att, req, db.inst, db.lin, t.seq, t.seq)
        return req, att

    def raw_ready(self):
        req, att = self.new_attempt()
        digest = canonical.digest("prims.request.authority/1", {"request_id": req})
        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'dispatched', "
                      "dispatch_authority_digest = ?, state_seq = ? WHERE attempt_id = ?",
                      digest, t.seq, att)
        with self.db.txn("ingest") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                      "raw_bytes = ?, state_seq = ? WHERE attempt_id = ?",
                      canonical.raw_sha256(self.RAW), self.RAW, t.seq, att)
        return req, att

    def insert_proposal(self, t, req):
        proposal = self.db.nid("prop")
        payload = {"request_id": req, "groups": []}
        self.db.x("INSERT INTO proposal VALUES (?,?,?,1,?)", proposal, self.db.d1, req, t.seq)
        self.db.x("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                  proposal, canonical.canonical_text(payload),
                  canonical.digest("prims.proposal.payload/1", payload), t.seq)
        return proposal

    def insert_outcome(self, t, req, att, outcome, code, held_id=None):
        self.db.x("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                  "lineage_id, outcome, error_code, held_id, created_seq) VALUES (?,?,?,?,?,?,?,?,?)",
                  req, att, self.db.d1, self.db.inst, self.db.lin, outcome, code, held_id, t.seq)

    def insert_held(self, t, held_id, claimed, reason):
        self.db.x("INSERT INTO held_response VALUES (?,?,?,NULL,?,?,?,?)",
                  held_id, claimed, reason, self.db.inst, canonical.raw_sha256(self.RAW), self.RAW, t.seq)

    def snapshot(self):
        db = self.db
        return (db.max_seq(), db.count("commit_log"), db.count("commit_seal"), db.count("proposal"),
                db.count("proposal_revision"), db.count("request_outcome"), db.count("held_response"))

    def test_proposal_without_committed_outcome_cannot_seal_and_rolls_back(self) -> None:
        req, att = self.raw_ready()
        before = self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            with self.db.txn("ingest") as t:
                self.insert_proposal(t, req)
        self.assertIn("COMMIT_COMMITTED_OUTCOME_MISSING", str(caught.exception))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att),
                         "response_received")
        self.assertFalse(self.db.conn.in_transaction)

        with self.db.txn("ingest") as t:
            proposal = self.insert_proposal(t, req)
            self.insert_outcome(t, req, att, "committed", None)
            committed_seq = t.seq
        self.assertEqual(self.db.one("SELECT count(*) FROM proposal WHERE proposal_id = ?", proposal), 1)
        self.assertEqual(self.db.one("SELECT outcome FROM request_outcome WHERE attempt_id = ?", att),
                         "committed")
        self.assertEqual(self.db.one("SELECT count(*) FROM commit_seal WHERE seq = ?", committed_seq), 1)

    def test_not_sent_transition_without_outcome_cannot_seal_and_rolls_back(self) -> None:
        req, att = self.new_attempt()
        before = self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            with self.db.txn("dispatch") as t:
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id = ?", t.seq, att)
        self.assertIn("COMMIT_NOT_SENT_OUTCOME_MISSING", str(caught.exception))
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att),
                         "prepared")
        self.assertFalse(self.db.conn.in_transaction)

        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                      "WHERE attempt_id = ?", t.seq, att)
            self.insert_outcome(t, req, att, "not_sent", "REQ_BINDING")
            settled_seq = t.seq
        self.assertEqual(self.db.one("SELECT outcome FROM request_outcome WHERE attempt_id = ?", att),
                         "not_sent")
        self.assertEqual(self.db.one("SELECT count(*) FROM commit_seal WHERE seq = ?", settled_seq), 1)

    def test_each_effect_needs_its_own_matching_terminal_outcome(self) -> None:
        req1, att1 = self.raw_ready()
        req2, att2 = self.raw_ready()
        before = self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            with self.db.txn("ingest") as t:
                self.insert_proposal(t, req1)
                self.insert_proposal(t, req2)
                self.insert_outcome(t, req2, att2, "committed", None)
        self.assertIn("COMMIT_COMMITTED_OUTCOME_MISSING", str(caught.exception))
        self.assertEqual(self.snapshot(), before)

        req3, att3 = self.new_attempt()
        req4, att4 = self.new_attempt()
        before = self.snapshot()
        with self.assertRaises(sqlite3.IntegrityError) as caught:
            with self.db.txn("dispatch") as t:
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id IN (?, ?)", t.seq, att3, att4)
                self.insert_outcome(t, req4, att4, "not_sent", "REQ_BINDING")
        self.assertIn("COMMIT_NOT_SENT_OUTCOME_MISSING", str(caught.exception))
        self.assertEqual(self.snapshot(), before)

    def test_multiple_complete_effects_seal_when_every_row_has_its_outcome(self) -> None:
        req1, att1 = self.raw_ready()
        req2, att2 = self.raw_ready()
        with self.db.txn("ingest") as t:
            self.insert_proposal(t, req1)
            self.insert_proposal(t, req2)
            self.insert_outcome(t, req1, att1, "committed", None)
            self.insert_outcome(t, req2, att2, "committed", None)
            committed_seq = t.seq
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE outcome = 'committed' "
                                     "AND created_seq = ?", committed_seq), 2)
        self.assertEqual(self.db.one("SELECT count(*) FROM commit_seal WHERE seq = ?", committed_seq), 1)

        req3, att3 = self.new_attempt()
        req4, att4 = self.new_attempt()
        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                      "WHERE attempt_id IN (?, ?)", t.seq, att3, att4)
            self.insert_outcome(t, req3, att3, "not_sent", "REQ_BINDING")
            self.insert_outcome(t, req4, att4, "not_sent", "REQ_BINDING")
            dispatch_seq = t.seq
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE outcome = 'not_sent' "
                                     "AND created_seq = ?", dispatch_seq), 2)
        self.assertEqual(self.db.one("SELECT count(*) FROM commit_seal WHERE seq = ?", dispatch_seq), 1)

    def test_lawful_intermediate_states_do_not_require_terminal_outcomes(self) -> None:
        # Raw-only response, dispatched, timeout, unknown, cancelled and unbound held evidence.
        req, att = self.raw_ready()
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 0)
        for state in ("timeout", "unknown"):
            with self.subTest(state=state):
                req_s, att_s = self.new_attempt()
                digest = canonical.digest("prims.request.authority/1", {"request_id": req_s})
                with self.db.txn("dispatch") as t:
                    self.db.x("UPDATE request_attempt SET attempt_state = 'dispatched', "
                              "dispatch_authority_digest = ?, state_seq = ? WHERE attempt_id = ?",
                              digest, t.seq, att_s)
                with self.db.txn("dispatch") as t:
                    self.db.x("UPDATE request_attempt SET attempt_state = ?, state_seq = ? "
                              "WHERE attempt_id = ?", state, t.seq, att_s)
                self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att_s),
                                 0)
        req_c, att_c = self.new_attempt()
        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'cancelled', state_seq = ? "
                      "WHERE attempt_id = ?", t.seq, att_c)
        self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att_c),
                         "cancelled")
        with self.db.txn("ingest") as t:
            self.insert_held(t, self.db.nid("held"), None, "REC_OLD_LINEAGE")
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att_c), 0)

    def test_lawful_terminal_and_review_revision_settlements_seal(self) -> None:
        # Complete proposal settlement.
        req, att = self.raw_ready()
        with self.db.txn("ingest") as t:
            proposal = self.insert_proposal(t, req)
            self.insert_outcome(t, req, att, "committed", None)
        self.assertEqual(self.db.one("SELECT outcome FROM request_outcome WHERE attempt_id = ?", att),
                         "committed")
        # Complete not_sent settlement.
        req2, att2 = self.new_attempt()
        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                      "WHERE attempt_id = ?", t.seq, att2)
            self.insert_outcome(t, req2, att2, "not_sent", "REQ_BINDING")
        self.assertEqual(self.db.one("SELECT outcome FROM request_outcome WHERE attempt_id = ?", att2),
                         "not_sent")
        # Rejected and matched held settlements.
        req3, att3 = self.raw_ready()
        with self.db.txn("ingest") as t:
            self.insert_outcome(t, req3, att3, "rejected", "RESP_STRUCTURE")
        req4, att4 = self.raw_ready()
        held_id = self.db.nid("held")
        with self.db.txn("ingest") as t:
            self.insert_held(t, held_id, req4, "NO_REVIEWABLE_GROUP")
            self.insert_outcome(t, req4, att4, "held", "NO_REVIEWABLE_GROUP", held_id)
        self.assertEqual(self.db.one("SELECT held_id FROM request_outcome WHERE attempt_id = ?", att4), held_id)
        # Legal later review revision.
        payload = {"request_id": req, "groups": [], "synthetic": "rev2"}
        with self.db.txn("review_edit", "review_edit", domain=self.db.d1) as t:
            self.db.x("INSERT INTO proposal_revision VALUES (?,2,?,?,'review_edit',?,1,?,?)",
                      proposal, canonical.canonical_text(payload),
                      canonical.digest("prims.proposal.payload/1", payload), self.db.actor, t.op, t.seq)
        self.assertEqual(self.db.one("SELECT current_revision FROM proposal WHERE proposal_id = ?", proposal), 2)


class CommitSealKernelTests(_RealStoreCase):
    LABEL = "rp02-kernel"

    def state_counts(self):
        conn = session(self.store).conn
        return {
            "seq": conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0],
            "commit_log": conn.execute("SELECT count(*) FROM commit_log").fetchone()[0],
            "seals": conn.execute("SELECT count(*) FROM commit_seal").fetchone()[0],
            "proposals": conn.execute("SELECT count(*) FROM proposal").fetchone()[0],
            "outcomes": conn.execute("SELECT count(*) FROM request_outcome").fetchone()[0],
        }

    def test_kernel_proposal_without_outcome_fails_seal_rolls_back_and_retries(self) -> None:
        seeded = self.seed_request(label="rp02-proposal")
        before = self.state_counts()
        proposal = new_id("prop")
        payload = {"request_id": seeded["req"], "groups": []}

        def body(conn, seq, now):
            conn.execute("INSERT INTO proposal VALUES (?,?,?,1,?)",
                         (proposal, seeded["domain"], seeded["req"], seq))
            conn.execute("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                         (proposal, canonical.canonical_text(payload),
                          canonical.digest("prims.proposal.payload/1", payload), seq))
            return seq

        with self.assertRaises(PrimsError) as caught:
            self.sys_txn("ingest", seeded["domain"], body)
        self.assertEqual(caught.exception.code, "STORE_CONSTRAINT")
        self.assertEqual(caught.exception.detail.get("rule"), "COMMIT_COMMITTED_OUTCOME_MISSING")
        self.assertEqual(self.state_counts(), before)
        conn = session(self.store).conn
        self.assertFalse(conn.in_transaction)
        self.assertEqual(conn.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "prepared")
        self.assertEqual(conn.execute("SELECT count(*) FROM proposal WHERE proposal_id = ?",
                                      (proposal,)).fetchone()[0], 0)

        # Lawful retry after the complete rollback: dispatch -> raw stage -> final settlement.
        self.dispatch_and_raw(seeded)
        self.settle_committed(seeded)
        conn = session(self.store).conn
        self.assertEqual(conn.execute("SELECT count(*) FROM proposal WHERE request_id = ?",
                                      (seeded["req"],)).fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT outcome FROM request_outcome WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "committed")
        self.assertGreater(conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0], before["seq"])
        self.assertEqual(conn.execute("SELECT count(*) FROM commit_seal WHERE seq = "
                                      "(SELECT max(seq) FROM commit_log)").fetchone()[0], 1)

    def test_kernel_not_sent_without_outcome_fails_seal_rolls_back_and_retries(self) -> None:
        seeded = self.seed_request(label="rp02-not-sent")
        before = self.state_counts()

        def body(conn, seq, now):
            conn.execute("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                         "WHERE attempt_id = ?", (seq, seeded["att"]))
            return seq

        with self.assertRaises(PrimsError) as caught:
            self.sys_txn("dispatch", seeded["domain"], body)
        self.assertEqual(caught.exception.code, "STORE_CONSTRAINT")
        self.assertEqual(caught.exception.detail.get("rule"), "COMMIT_NOT_SENT_OUTCOME_MISSING")
        self.assertEqual(self.state_counts(), before)
        conn = session(self.store).conn
        self.assertFalse(conn.in_transaction)
        self.assertEqual(conn.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "prepared")
        self.assertEqual(conn.execute("SELECT count(*) FROM request_outcome WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], 0)

        # Lawful retry: transition and terminal outcome in one dispatch commit.
        self.settle_not_sent(seeded)
        conn = session(self.store).conn
        self.assertEqual(conn.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "not_sent")
        self.assertEqual(conn.execute("SELECT outcome FROM request_outcome WHERE attempt_id = ?",
                                      (seeded["att"],)).fetchone()[0], "not_sent")
        self.assertGreater(conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0], before["seq"])

    def test_kernel_multiple_effects_need_exact_per_effect_outcomes(self) -> None:
        first = self.seed_request(label="rp02-multi-proposal-1")
        second = self.seed_request(label="rp02-multi-proposal-2")
        self.dispatch_and_raw(first)
        self.dispatch_and_raw(second)
        proposal1, proposal2 = new_id("prop"), new_id("prop")
        payload1 = {"request_id": first["req"], "groups": []}
        payload2 = {"request_id": second["req"], "groups": []}

        def body(conn, seq, now):
            conn.execute("INSERT INTO proposal VALUES (?,?,?,1,?)",
                         (proposal1, first["domain"], first["req"], seq))
            conn.execute("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                         (proposal1, canonical.canonical_text(payload1),
                          canonical.digest("prims.proposal.payload/1", payload1), seq))
            conn.execute("INSERT INTO proposal VALUES (?,?,?,1,?)",
                         (proposal2, second["domain"], second["req"], seq))
            conn.execute("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                         (proposal2, canonical.canonical_text(payload2),
                          canonical.digest("prims.proposal.payload/1", payload2), seq))
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'committed',NULL,NULL,?)",
                         (second["req"], second["att"], second["domain"],
                          self.store.identity.store_instance_id, self.store.identity.lineage_id, seq))
            return seq

        before = self.state_counts()
        with self.assertRaises(PrimsError) as caught:
            self.sys_txn("ingest", first["domain"], body)
        self.assertEqual(caught.exception.detail.get("rule"), "COMMIT_COMMITTED_OUTCOME_MISSING")
        self.assertEqual(self.state_counts(), before)

        a1 = self.seed_request(label="rp02-multi-not-sent-1")
        a2 = self.seed_request(label="rp02-multi-not-sent-2")

        def dispatch_body(conn, seq, now):
            conn.execute("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                         "WHERE attempt_id IN (?, ?)", (seq, a1["att"], a2["att"]))
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'not_sent','REQ_BINDING',NULL,?)",
                         (a2["req"], a2["att"], a2["domain"],
                          self.store.identity.store_instance_id, self.store.identity.lineage_id, seq))
            return seq

        before = self.state_counts()
        with self.assertRaises(PrimsError) as caught:
            self.sys_txn("dispatch", a1["domain"], dispatch_body)
        self.assertEqual(caught.exception.detail.get("rule"), "COMMIT_NOT_SENT_OUTCOME_MISSING")
        self.assertEqual(self.state_counts(), before)
