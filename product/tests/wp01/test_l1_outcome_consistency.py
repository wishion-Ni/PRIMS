"""R1-I01-L1-CR-A01-RP01: F-01 durable outcome consistency and held association."""

from __future__ import annotations

import sqlite3
import unittest

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.store import held, operations, schema
from prims.store.kernel_guard import BODY, KernelGuard
from tests.support import load_fixture
from tests.support.rawdb import RawDB
from tests.support.storekit import session, synthetic_store


class OutcomeMatrixTests(unittest.TestCase):
    RAW = b'{"synthetic": true}'

    def setUp(self) -> None:
        self.db = RawDB()
        self.db.load_catalog(load_fixture("ds10/catalog.json"))

    @property
    def raw_sha(self):
        return canonical.raw_sha256(self.RAW)

    def new_attempt(self):
        db = self.db
        src = db.capture(db.d1, text="Synthetic RP01 outcome source")
        req = db.request(db.d1, src, [])
        att = db.nid("att")
        with db.txn("request") as t:
            db.x("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                 att, req, db.inst, db.lin, t.seq, t.seq)
        return req, att

    def dispatch(self, req, att, state="dispatched"):
        digest = canonical.digest("prims.request.authority/1", {"request_id": req})
        with self.db.txn("dispatch") as t:
            if state == "not_sent":
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id = ?", t.seq, att)
            else:
                self.db.x("UPDATE request_attempt SET attempt_state = 'dispatched', "
                          "dispatch_authority_digest = ?, state_seq = ? WHERE attempt_id = ?",
                          digest, t.seq, att)

    def response_ready(self):
        req, att = self.new_attempt()
        self.dispatch(req, att)
        with self.db.txn("ingest") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                      "raw_bytes = ?, state_seq = ? WHERE attempt_id = ?",
                      self.raw_sha, self.RAW, t.seq, att)
        return req, att

    def insert_outcome(self, t, req, att, outcome, code, held_id=None):
        self.db.x("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                  "lineage_id, outcome, error_code, held_id, created_seq) VALUES (?,?,?,?,?,?,?,?,?)",
                  req, att, self.db.d1, self.db.inst, self.db.lin, outcome, code, held_id, t.seq)

    def insert_held(self, t, held_id, claimed, reason, *, raw=None, raw_sha=None, instance=None,
                    created_seq=None):
        raw = self.RAW if raw is None else raw
        raw_sha = canonical.raw_sha256(raw) if raw_sha is None else raw_sha
        self.db.x("INSERT INTO held_response VALUES (?,?,?,NULL,?,?,?,?)",
                  held_id, claimed, reason, instance or self.db.inst, raw_sha, raw,
                  created_seq or t.seq)

    def insert_initial_proposal(self, t, req):
        proposal = self.db.nid("prop")
        payload = {"request_id": req, "groups": []}
        self.db.x("INSERT INTO proposal VALUES (?,?,?,1,?)", proposal, self.db.d1, req, t.seq)
        self.db.x("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                  proposal, canonical.canonical_text(payload),
                  canonical.digest("prims.proposal.payload/1", payload), t.seq)
        return proposal

    def settle_held(self, req, att, claimed=None, reason="NO_REVIEWABLE_GROUP",
                    raw=None, raw_sha=None, instance=None):
        held_id = self.db.nid("held")
        with self.db.txn("ingest") as t:
            self.insert_held(t, held_id, req if claimed is None else claimed, reason,
                             raw=raw, raw_sha=raw_sha, instance=instance)
            self.insert_outcome(t, req, att, "held", reason, held_id)
        return held_id

    def test_legal_terminal_outcomes_and_phased_raw_reception(self) -> None:
        req, att = self.new_attempt()
        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                      "WHERE attempt_id = ?", t.seq, att)
            self.insert_outcome(t, req, att, "not_sent", "REQ_BINDING")
        self.assertEqual(self.db.conn.execute(
            "SELECT outcome, error_code, held_id FROM request_outcome WHERE attempt_id = ?", (att,)).fetchone(),
            ("not_sent", "REQ_BINDING", None))
        self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att),
                         "not_sent")

        for outcome in ("rejected", "held", "committed"):
            with self.subTest(outcome=outcome):
                req, att = self.response_ready()
                self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 0)
                with self.db.txn("ingest") as t:
                    held_id = None
                    if outcome == "held":
                        held_id = self.db.nid("held")
                        self.insert_held(t, held_id, req, "NO_REVIEWABLE_GROUP")
                    elif outcome == "committed":
                        self.insert_initial_proposal(t, req)
                    code = {"rejected": "RESP_SCHEMA", "held": "NO_REVIEWABLE_GROUP", "committed": None}[outcome]
                    self.insert_outcome(t, req, att, outcome, code, held_id=held_id)
                row = self.db.conn.execute(
                    "SELECT outcome, error_code, held_id, created_seq FROM request_outcome "
                    "WHERE attempt_id = ?", (att,)).fetchone()
                self.assertEqual(row[:3], (outcome, code, held_id))
                if outcome == "committed":
                    proposal, proposal_request, revision_seq, outcome_seq = self.db.conn.execute(
                        "SELECT p.proposal_id, p.request_id, r.created_seq, o.created_seq FROM proposal p "
                        "JOIN proposal_revision r ON r.proposal_id = p.proposal_id AND r.revision = 1 "
                        "JOIN request_outcome o ON o.request_id = p.request_id WHERE p.request_id = ?",
                        (req,)).fetchone()
                    self.assertEqual(proposal_request, req)
                    self.assertEqual(revision_seq, outcome_seq)
                if outcome == "held":
                    self.assertEqual(self.db.one(
                        "SELECT created_seq FROM held_response WHERE held_id = ?", held_id), row[3])

    def test_matched_stale_context_hold_is_terminal(self) -> None:
        """DS-09 §7.2 / DS-10 §4.2: stale source/catalog after dispatch is held and consumed."""
        req, att = self.response_ready()
        held_id = self.settle_held(req, att, reason="REQ_CONTEXT_STALE")
        self.assertEqual(self.db.conn.execute(
            "SELECT outcome, error_code, held_id FROM request_outcome WHERE attempt_id = ?", (att,)).fetchone(),
            ("held", "REQ_CONTEXT_STALE", held_id))
        self.assertEqual(self.db.one("SELECT reason_code FROM held_response WHERE held_id = ?", held_id),
                         "REQ_CONTEXT_STALE")
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_initial_proposal(t, req)
                self.insert_outcome(t, req, att, "committed", None)
        self.assertIn("PROPOSAL_TERMINAL_OUTCOME", str(cm.exception))

        # The held reason must still equal the terminal code, in the same commit.
        req, att = self.response_ready()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                held_id = self.db.nid("held")
                self.insert_held(t, held_id, req, "REQ_SOURCE")
                self.insert_outcome(t, req, att, "held", "REQ_CONTEXT_STALE", held_id)
        self.assertIn("OUTCOME_HELD_LINK", str(cm.exception))
        self.assertEqual(self.db.one("SELECT count(*) FROM held_response WHERE claimed_request_id = ?", req), 0)

    def test_outcome_code_matrix_is_exactly_the_approved_one(self) -> None:
        """CR07: every outcome/code pair, legal or not, against the table CHECK alone."""
        approved = {
            "not_sent": {"REQ_CONTEXT_STALE", "REQ_BINDING", "REQ_SOURCE"},
            "rejected": {"RESP_STRUCTURE", "RESP_SCHEMA", "RESP_SOURCE_INTEGRITY", "RESP_DOMAIN"},
            "held": {"REQ_BINDING", "REQ_SOURCE", "NO_REVIEWABLE_GROUP", "REQ_CONTEXT_STALE"},
            "committed": {None},
        }
        conn = sqlite3.connect(":memory:", isolation_level=None)
        self.addCleanup(conn.close)
        conn.execute("PRAGMA foreign_keys=OFF")
        conn.execute(next(t for t in schema.TABLES if t.startswith("CREATE TABLE request_outcome ")))
        codes = [None, *schema.REQUEST_OUTCOME_CODES, "REC_OLD_LINEAGE", "REC_ATTEMPT_NOT_FOUND"]
        for outcome, legal in approved.items():
            for code in codes:
                for held_id in (None, "held_x"):
                    allowed = code in legal and (held_id is not None) == (outcome == "held")
                    with self.subTest(outcome=outcome, code=code, held=held_id is not None):
                        row = ("req", "att", "dom", "inst", "lin", outcome, code, held_id, 1)
                        conn.execute("DELETE FROM request_outcome")
                        if allowed:
                            conn.execute("INSERT INTO request_outcome VALUES (?,?,?,?,?,?,?,?,?)", row)
                        else:
                            with self.assertRaises(sqlite3.IntegrityError):
                                conn.execute("INSERT INTO request_outcome VALUES (?,?,?,?,?,?,?,?,?)", row)

    def test_invalid_outcome_error_pairings_and_unmatched_codes_are_refused(self) -> None:
        cases = [
            ("not_sent", "RESP_STRUCTURE"), ("not_sent", "NO_REVIEWABLE_GROUP"),
            ("not_sent", "REC_OLD_LINEAGE"), ("not_sent", "REC_ATTEMPT_NOT_FOUND"),
            ("rejected", "REQ_BINDING"), ("rejected", "NO_REVIEWABLE_GROUP"),
            ("rejected", "REC_OLD_LINEAGE"), ("rejected", None),
            ("held", "RESP_STRUCTURE"), ("rejected", "REQ_CONTEXT_STALE"),
            ("committed", "REQ_CONTEXT_STALE"),
            ("held", "REC_OLD_LINEAGE"), ("held", "REC_ATTEMPT_NOT_FOUND"),
            ("committed", "REQ_BINDING"), ("committed", "RESP_STRUCTURE"),
            ("committed", "REC_OLD_LINEAGE"), ("committed", "NO_REVIEWABLE_GROUP"),
        ]
        for outcome, code in cases:
            with self.subTest(outcome=outcome, code=code):
                if outcome == "not_sent":
                    req, att = self.new_attempt()
                    txn_kind = "dispatch"
                else:
                    req, att = self.response_ready()
                    txn_kind = "ingest"
                with self.assertRaises(sqlite3.IntegrityError):
                    with self.db.txn(txn_kind) as t:
                        if outcome == "not_sent":
                            self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                                      "WHERE attempt_id = ?", t.seq, att)
                        held_id = None
                        if outcome == "held" and code is not None:
                            held_id = self.db.nid("held")
                            self.insert_held(t, held_id, req, code)
                        if outcome == "committed":
                            self.insert_initial_proposal(t, req)
                        self.insert_outcome(t, req, att, outcome, code, held_id=held_id)

    def test_missing_or_inconsistent_required_evidence_is_refused(self) -> None:
        # Detached not_sent: the transition and terminal row are in different dispatch commits.
        req, att = self.new_attempt()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            self.dispatch(req, att, "not_sent")
        self.assertIn("COMMIT_NOT_SENT_OUTCOME_MISSING", str(cm.exception))
        self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att),
                         "prepared")
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 0)

        # Raw reception and terminal verdict must be separate commits.
        req, att = self.new_attempt()
        self.dispatch(req, att)
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.db.x("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                          "raw_bytes = ?, state_seq = ? WHERE attempt_id = ?",
                          self.raw_sha, self.RAW, t.seq, att)
                self.insert_outcome(t, req, att, "rejected", "RESP_STRUCTURE")
        self.assertIn("OUTCOME_TRANSITION", str(cm.exception))

        # A rejected/held outcome cannot coexist with a proposal.
        # The proposal is seeded through a non-ingest synthetic commit so the
        # RP01 forward proposal/outcome checks remain independently exercised;
        # F-02 separately refuses a proposal-only ingest settlement.
        for outcome, code in (("rejected", "RESP_STRUCTURE"), ("held", "NO_REVIEWABLE_GROUP")):
            with self.subTest(outcome=outcome, proposal=True):
                req, att = self.response_ready()
                with self.db.txn("review_edit", "review_edit") as t:
                    self.insert_initial_proposal(t, req)
                with self.assertRaises(sqlite3.IntegrityError):
                    with self.db.txn("ingest") as t:
                        held_id = None
                        if outcome == "held":
                            held_id = self.db.nid("held")
                            self.insert_held(t, held_id, req, code)
                        self.insert_outcome(t, req, att, outcome, code, held_id=held_id)

        # Held outcome requires the linked held evidence in the same commit and matching identity.
        for label, setup in (
            ("missing", lambda t, req: None),
            ("wrong reason", lambda t, req: self.insert_held(t, self.db.nid("held"), req, "REQ_SOURCE")),
            ("wrong raw", lambda t, req: self.insert_held(
                t, self.db.nid("held"), req, "NO_REVIEWABLE_GROUP", raw=b'{"other": true}')),
            ("wrong instance", lambda t, req: self.insert_held(
                t, self.db.nid("held"), req, "NO_REVIEWABLE_GROUP", instance="inst_other")),
        ):
            with self.subTest(held=label):
                req, att = self.response_ready()
                held_id = self.db.nid("held")
                with self.assertRaises(sqlite3.IntegrityError):
                    with self.db.txn("ingest") as t:
                        if label == "missing":
                            pass
                        elif label == "wrong reason":
                            self.insert_held(t, held_id, req, "REQ_SOURCE")
                        elif label == "wrong raw":
                            self.insert_held(t, held_id, req, "NO_REVIEWABLE_GROUP",
                                             raw=b'{"other": true}')
                        else:
                            self.insert_held(t, held_id, req, "NO_REVIEWABLE_GROUP",
                                             instance="inst_other")
                        self.insert_outcome(t, req, att, "held", "NO_REVIEWABLE_GROUP", held_id)

        # Exactly one same-commit held row and one exact held_id association.
        req, att = self.response_ready()
        held_id = self.db.nid("held")
        extra_held = self.db.nid("held")
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_held(t, held_id, req, "NO_REVIEWABLE_GROUP")
                self.insert_held(t, extra_held, req, "NO_REVIEWABLE_GROUP")
                self.insert_outcome(t, req, att, "held", "NO_REVIEWABLE_GROUP", held_id)
        self.assertIn("OUTCOME_HELD_LINK", str(cm.exception))

        # Committed requires the initial proposal and revision in the same commit.
        req, att = self.response_ready()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_outcome(t, req, att, "committed", None)
        self.assertIn("OUTCOME_COMMITTED_PROPOSAL", str(cm.exception))
        req, att = self.response_ready()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_initial_proposal(t, req)
        self.assertIn("COMMIT_COMMITTED_OUTCOME_MISSING", str(cm.exception))
        self.assertEqual(self.db.one("SELECT count(*) FROM proposal WHERE request_id = ?", req), 0)
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_outcome(t, req, att, "committed", None)
        self.assertIn("OUTCOME_COMMITTED_PROPOSAL", str(cm.exception))

        # not_sent must not have held evidence in its dispatch commit.
        req, att = self.new_attempt()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("dispatch") as t:
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id = ?", t.seq, att)
                self.insert_held(t, self.db.nid("held"), req, "REC_OLD_LINEAGE")
                self.insert_outcome(t, req, att, "not_sent", "REQ_BINDING")
        self.assertIn("OUTCOME_NOT_SENT_EFFECTS", str(cm.exception))

    def test_state_provenance_cannot_be_relabelled_to_fake_atomicity(self) -> None:
        req, att = self.new_attempt()
        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                      "WHERE attempt_id = ?", t.seq, att)
            self.insert_outcome(t, req, att, "not_sent", "REQ_BINDING")
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("dispatch") as t:
                self.db.x("UPDATE request_attempt SET state_seq = ? WHERE attempt_id = ?", t.seq, att)
        self.assertIn("ATTEMPT_STATE_SEQ", str(cm.exception))
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 1)

    def test_terminal_results_are_immutable_and_reject_later_proposals(self) -> None:
        paths = {
            "not_sent": lambda: (self.new_attempt(), "dispatch"),
            "rejected": lambda: (self.response_ready(), "ingest"),
            "held": lambda: (self.response_ready(), "ingest"),
        }
        for outcome in ("not_sent", "rejected", "held"):
            with self.subTest(outcome=outcome):
                (req, att), txn_kind = paths[outcome]()
                code = {"not_sent": "REQ_BINDING", "rejected": "RESP_STRUCTURE",
                        "held": "NO_REVIEWABLE_GROUP"}[outcome]
                with self.db.txn(txn_kind) as t:
                    held_id = None
                    if outcome == "not_sent":
                        self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                                  "WHERE attempt_id = ?", t.seq, att)
                    elif outcome == "held":
                        held_id = self.db.nid("held")
                        self.insert_held(t, held_id, req, code)
                    self.insert_outcome(t, req, att, outcome, code, held_id)
                with self.assertRaises(sqlite3.IntegrityError) as cm:
                    with self.db.txn("ingest") as t:
                        self.insert_initial_proposal(t, req)
                self.assertIn("PROPOSAL_TERMINAL_OUTCOME", str(cm.exception))
                self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 1)
                self.assertEqual(self.db.one("SELECT count(*) FROM proposal WHERE request_id = ?", req), 0)

        # A repeated terminal ingest verdict is inert and cannot add another row.
        req, att = self.response_ready()
        with self.db.txn("ingest") as t:
            self.insert_outcome(t, req, att, "rejected", "RESP_STRUCTURE")
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_outcome(t, req, att, "rejected", "RESP_STRUCTURE")
        self.assertIn("OUTCOME_DUPLICATE", str(cm.exception))
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 1)

    def test_held_must_use_one_unique_association(self) -> None:
        req1, att1 = self.response_ready()
        req2, att2 = self.response_ready()
        held_id = self.db.nid("held")
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("ingest") as t:
                self.insert_held(t, held_id, req1, "REQ_BINDING")
                self.insert_outcome(t, req1, att1, "held", "REQ_BINDING", held_id)
                self.insert_outcome(t, req2, att2, "held", "REQ_BINDING", held_id)
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome"), 0)
        self.assertEqual(self.db.one("SELECT count(*) FROM held_response"), 0)

    def test_failed_settlement_rolls_back_complete_effect(self) -> None:
        req, att = self.response_ready()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("ingest") as t:
                self.insert_initial_proposal(t, req)
                self.insert_held(t, self.db.nid("held"), req, "NO_REVIEWABLE_GROUP")
                self.insert_outcome(t, req, att, "committed", None)
        for table, column, value in (
            ("proposal", "request_id", req),
            ("proposal_revision", "proposal_id", None),
            ("held_response", "claimed_request_id", req),
            ("request_outcome", "attempt_id", att),
        ):
            if column == "proposal_id":
                count = self.db.one("SELECT count(*) FROM proposal_revision")
            else:
                count = self.db.one(f"SELECT count(*) FROM {table} WHERE {column} = ?", value)
            self.assertEqual(count, 0, table)

        req, att = self.response_ready()
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("ingest") as t:
                self.insert_held(t, self.db.nid("held"), req, "REQ_SOURCE")
                self.insert_outcome(t, req, att, "held", "NO_REVIEWABLE_GROUP")
        self.assertEqual(self.db.one("SELECT count(*) FROM held_response WHERE claimed_request_id = ?", req), 0)
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", att), 0)

    def test_legal_review_revision_after_committed_outcome(self) -> None:
        req, att = self.response_ready()
        with self.db.txn("ingest") as t:
            proposal = self.insert_initial_proposal(t, req)
            self.insert_outcome(t, req, att, "committed", None)
        payload = {"request_id": req, "groups": [], "synthetic": "review-edit"}
        with self.db.txn("review_edit", "review_edit", domain=self.db.d1) as t:
            self.db.x("INSERT INTO proposal_revision VALUES (?,2,?,?,'review_edit',?,1,?,?)",
                      proposal, canonical.canonical_text(payload),
                      canonical.digest("prims.proposal.payload/1", payload), self.db.actor, t.op, t.seq)
        self.assertEqual(self.db.one("SELECT current_revision FROM proposal WHERE proposal_id = ?", proposal), 2)
        self.assertEqual(self.db.one("SELECT count(*) FROM proposal_revision WHERE proposal_id = ?", proposal), 2)
        self.assertEqual(self.db.one("SELECT outcome FROM request_outcome WHERE attempt_id = ?", att), "committed")

    def test_timeout_and_unknown_remain_nonterminal_and_do_not_resend(self) -> None:
        for state in ("timeout", "unknown"):
            with self.subTest(state=state):
                req, att = self.new_attempt()
                self.dispatch(req, att)
                with self.db.txn("dispatch") as t:
                    self.db.x("UPDATE request_attempt SET attempt_state = ?, state_seq = ? "
                              "WHERE attempt_id = ?", state, t.seq, att)
                requests_before = self.db.one("SELECT count(*) FROM proposal_request")
                outcomes_before = self.db.one("SELECT count(*) FROM request_outcome")
                with self.assertRaises(sqlite3.IntegrityError):
                    with self.db.txn("ingest") as t:
                        self.insert_outcome(t, req, att, "rejected", "RESP_STRUCTURE")
                self.assertEqual(self.db.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", att),
                                 state)
                self.assertEqual(self.db.one("SELECT count(*) FROM proposal_request"), requests_before)
                self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome"), outcomes_before)

    def test_unbound_historical_held_reasons_remain_nonterminal(self) -> None:
        with self.db.txn("ingest") as t:
            self.insert_held(t, self.db.nid("held"), None, "REC_OLD_LINEAGE")
            self.insert_held(t, self.db.nid("held"), None, "REC_ATTEMPT_NOT_FOUND")
        self.assertEqual(self.db.one("SELECT count(*) FROM held_response"), 2)
        self.assertEqual(self.db.one("SELECT count(*) FROM request_outcome"), 0)

    def test_unbound_claimed_hold_does_not_block_that_requests_terminal_verdict(self) -> None:
        req, att = self.response_ready()
        with self.db.txn("ingest") as t:
            self.insert_held(t, self.db.nid("held"), req, "REC_OLD_LINEAGE")
        with self.db.txn("ingest") as t:
            self.insert_outcome(t, req, att, "rejected", "RESP_STRUCTURE")
        self.assertEqual(self.db.one("SELECT count(*) FROM held_response WHERE claimed_request_id = ?", req), 1)
        self.assertEqual(self.db.one("SELECT outcome FROM request_outcome WHERE attempt_id = ?", att),
                         "rejected")


class GuardHeldAssociationReadTests(unittest.TestCase):
    def test_dispatch_and_ingest_only_gain_the_held_identity_fk_key(self) -> None:
        for kind in ("dispatch", "ingest"):
            with self.subTest(kind=kind):
                conn = sqlite3.connect(":memory:", isolation_level=None)
                conn.execute("CREATE TABLE held_response (held_id TEXT, claimed_request_id TEXT, raw_bytes BLOB)")
                guard = KernelGuard(conn)
                guard.mode = BODY
                guard.kind = kind
                conn.execute("SELECT held_id FROM held_response")
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("SELECT claimed_request_id FROM held_response")
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("SELECT raw_bytes FROM held_response")


class _RealStoreCase(unittest.TestCase):
    LABEL = "rp01-real"
    CATALOG = True
    RAW = b'{"synthetic": true}'

    def setUp(self) -> None:
        cm = synthetic_store(self.LABEL, catalog=self.CATALOG)
        self.kit = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.owner = self.kit.actor
        self.domain = self.kit.domain

    @property
    def f(self):
        return self.kit.facade

    @property
    def store(self):
        return self.kit.facade.store

    def sys_txn(self, kind, domain, body, *, actor=None):
        return operations.run_system_transaction(
            self.store, kind, actor_id=self.owner if actor is None else actor,
            domain_id=domain, body=body)

    def new_domain(self, label):
        return self.f.create_domain({
            "operation_id": new_id("op"), "actor": self.owner, "domain_id": self.domain,
            "label": label})["receipt"]["created_domain_id"]

    def new_actor(self, *capabilities, domain=None, label="Synthetic RP01 actor"):
        actor = self.f.create_actor({
            "operation_id": new_id("op"), "actor": self.owner, "domain_id": self.domain,
            "actor_kind": "person", "display_label": label})["receipt"]["actor_id"]
        for capability in capabilities:
            self.f.issue_grant({
                "operation_id": new_id("op"), "actor": self.owner,
                "domain_id": domain or self.domain, "grantee": actor, "capability": capability})
        return actor

    def seed_request(self, *, domain=None, label="rp01"):
        domain = domain or self.domain
        ident = self.store.identity
        source = self.f.capture_source(self.kit.capture_request(
            label + "-cap", text="Synthetic RP01 request source", domain_id=domain))["receipt"]
        version, catalog_digest = session(self.store).conn.execute(
            "SELECT catalog_version, catalog_digest FROM catalog_version").fetchone()
        text_sha = session(self.store).conn.execute(
            "SELECT text_sha256 FROM source_capture WHERE source_id = ?", (source["source_id"],)).fetchone()[0]
        route, req, att = new_id("route"), new_id("req"), new_id("att")

        def seed_route(ctx):
            ctx.x("INSERT INTO route VALUES (?,1,'dev_fixture',NULL,'synthetic','tmpl/1','[\"source_text\"]',"
                  "NULL,NULL,NULL,?)", route, ctx.seq)
            ctx.x("INSERT INTO route_status VALUES (?,1,'proposed',NULL,?,?)", route, ctx.seq, ctx.seq)
            return {"route_id": route}

        operations.run_operation(self.store, operations.OperationSpec(
            "route_register", new_id("op"), domain, self.owner, {"route": "synthetic"}), seed_route)
        context = {"request_id": req, "domain_id": domain,
                   "source": {"source_id": source["source_id"], "revision": 1},
                   "catalog_version": version, "candidates": []}
        context_digest = canonical.digest("prims.request.context/1", context)
        authority_digest = canonical.digest("prims.request.authority/1", {"request_id": req})

        def seed(conn, seq, now):
            conn.execute("INSERT INTO proposal_request VALUES (?,?,?,1,?,1,?,?,?,?,?,?,?,?,NULL,'1','tmpl/1',"
                         "'[\"source_text\"]',?)", (req, domain, source["source_id"], route, version, self.owner,
                                                    text_sha, catalog_digest, context_digest, authority_digest,
                                                    ident.store_instance_id, ident.lineage_id, seq))
            conn.execute("INSERT INTO request_context VALUES (?,?,?,?)",
                         (req, canonical.canonical_text(context), context_digest, seq))
            conn.execute("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                         (att, req, ident.store_instance_id, ident.lineage_id, seq, seq))
            return seq

        self.sys_txn("request", domain, seed)
        return {"req": req, "att": att, "route": route, "source_id": source["source_id"],
                "domain": domain, "version": version, "authority_digest": authority_digest}

    def dispatch_and_raw(self, seeded):
        req, att, domain = seeded["req"], seeded["att"], seeded["domain"]
        self.sys_txn("dispatch", domain, lambda conn, seq, now: conn.execute(
            "UPDATE request_attempt SET attempt_state = 'dispatched', dispatch_authority_digest = ?, "
            "state_seq = ? WHERE attempt_id = ?", (seeded["authority_digest"], seq, att)).rowcount)
        self.sys_txn("ingest", domain, lambda conn, seq, now: conn.execute(
            "UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, raw_bytes = ?, "
            "state_seq = ? WHERE attempt_id = ?",
            (canonical.raw_sha256(self.RAW), self.RAW, seq, att)).rowcount)

    def settle_not_sent(self, seeded, *, reason="REQ_BINDING"):
        req, att, domain = seeded["req"], seeded["att"], seeded["domain"]

        def body(conn, seq, now):
            conn.execute("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                         "WHERE attempt_id = ?", (seq, att))
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'not_sent',?,NULL,?)",
                         (req, att, domain, self.store.identity.store_instance_id,
                          self.store.identity.lineage_id, reason, seq))
            return seq

        self.sys_txn("dispatch", domain, body)

    def settle_rejected(self, seeded):
        req, att, domain = seeded["req"], seeded["att"], seeded["domain"]

        def body(conn, seq, now):
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'rejected','RESP_STRUCTURE',NULL,?)",
                         (req, att, domain, self.store.identity.store_instance_id,
                          self.store.identity.lineage_id, seq))
            return seq

        self.sys_txn("ingest", domain, body)

    def settle_held(self, seeded, *, claimed, reason="NO_REVIEWABLE_GROUP", raw=None):
        req, att, domain = seeded["req"], seeded["att"], seeded["domain"]
        raw = self.RAW if raw is None else raw
        held_id = new_id("held")

        def body(conn, seq, now):
            conn.execute("INSERT INTO held_response VALUES (?,?,?,NULL,?,?,?,?)",
                         (held_id, claimed, reason, self.store.identity.store_instance_id,
                          canonical.raw_sha256(raw), raw, seq))
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'held',?,?,?)",
                         (req, att, domain, self.store.identity.store_instance_id,
                          self.store.identity.lineage_id, reason, held_id, seq))
            return seq

        self.sys_txn("ingest", domain, body)
        return held_id

    def settle_committed(self, seeded):
        req, att, domain = seeded["req"], seeded["att"], seeded["domain"]
        proposal_id = new_id("prop")
        payload = {"request_id": req, "groups": []}

        def body(conn, seq, now):
            conn.execute("INSERT INTO proposal VALUES (?,?,?,1,?)", (proposal_id, domain, req, seq))
            conn.execute("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                         (proposal_id, canonical.canonical_text(payload),
                          canonical.digest("prims.proposal.payload/1", payload), seq))
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'committed',NULL,NULL,?)",
                         (req, att, domain, self.store.identity.store_instance_id,
                          self.store.identity.lineage_id, seq))
            return seq

        self.sys_txn("ingest", domain, body)


class RealStoreTerminalOutcomeTests(_RealStoreCase):
    LABEL = "rp01-real-outcomes"

    def test_all_four_terminal_outcomes_on_the_kernel(self) -> None:
        # not_sent: prepared -> not_sent and outcome are one dispatch commit.
        seeded = self.seed_request(label="not-sent")
        self.settle_not_sent(seeded)
        row = session(self.store).conn.execute(
            "SELECT o.outcome, o.error_code, a.attempt_state, a.state_seq = o.created_seq "
            "FROM request_outcome o JOIN request_attempt a USING (attempt_id) WHERE o.attempt_id = ?",
            (seeded["att"],)).fetchone()
        self.assertEqual(row, ("not_sent", "REQ_BINDING", "not_sent", 1))

        # Raw reception is a separately committed stage with no terminal row.
        for outcome in ("rejected", "held", "committed"):
            with self.subTest(outcome=outcome):
                seeded = self.seed_request(label=outcome)
                self.dispatch_and_raw(seeded)
                self.assertEqual(session(self.store).conn.execute(
                    "SELECT count(*) FROM request_outcome WHERE attempt_id = ?", (seeded["att"],)).fetchone()[0], 0)
                if outcome == "rejected":
                    self.settle_rejected(seeded)
                elif outcome == "held":
                    self.settle_held(seeded, claimed=seeded["req"])
                else:
                    self.settle_committed(seeded)
                row = session(self.store).conn.execute(
                    "SELECT outcome, error_code, held_id FROM request_outcome WHERE attempt_id = ?",
                    (seeded["att"],)).fetchone()
                self.assertEqual(row[0], outcome)
                if outcome == "committed":
                    self.assertEqual(row[1:], (None, None))
                elif outcome == "held":
                    self.assertIsNotNone(row[2])
                self.assertEqual(session(self.store).conn.execute(
                    "SELECT count(*) FROM proposal WHERE request_id = ?", (seeded["req"],)).fetchone()[0],
                    1 if outcome == "committed" else 0)


class StaleContextSettlementTests(_RealStoreCase):
    """CR07: the complete matched ``held``/``REQ_CONTEXT_STALE`` settlement on the real kernel path."""

    LABEL = "cr07-stale-context"

    def rows(self, seeded):
        conn = session(self.store).conn
        return tuple(conn.execute(sql, (key,)).fetchone()[0] for sql, key in (
            ("SELECT count(*) FROM request_outcome WHERE attempt_id = ?", seeded["att"]),
            ("SELECT count(*) FROM held_response WHERE claimed_request_id = ?", seeded["req"]),
            ("SELECT count(*) FROM proposal WHERE request_id = ?", seeded["req"])))

    def test_stale_response_is_held_consumed_and_linked(self) -> None:
        seeded = self.seed_request(label="stale")
        self.dispatch_and_raw(seeded)
        held_id = self.settle_held(seeded, claimed=seeded["req"], reason="REQ_CONTEXT_STALE")
        row = session(self.store).conn.execute(
            "SELECT o.outcome, o.error_code, o.held_id, h.reason_code, h.created_seq = o.created_seq, "
            "a.attempt_state, a.state_seq < o.created_seq, a.raw_bytes = h.raw_bytes, a.raw_sha256 = h.raw_sha256, "
            "a.raw_bytes FROM request_outcome o JOIN request_attempt a USING (attempt_id) "
            "JOIN held_response h ON h.held_id = o.held_id WHERE o.attempt_id = ?", (seeded["att"],)).fetchone()
        self.assertEqual(row, ("held", "REQ_CONTEXT_STALE", held_id, "REQ_CONTEXT_STALE", 1,
                               "response_received", 1, 1, 1, self.RAW))
        self.assertEqual(self.rows(seeded), (1, 1, 0))
        view = held.view_for_request(self.store, actor=self.owner, domain_id=self.domain, request_id=seeded["req"])
        self.assertEqual((view["held_id"], view["reason_code"]), (held_id, "REQ_CONTEXT_STALE"))

        # Duplicate settlement and any later contradictory result leave the terminal facts unchanged.
        for again in (lambda: self.settle_held(seeded, claimed=seeded["req"], reason="REQ_CONTEXT_STALE"),
                      lambda: self.settle_rejected(seeded), lambda: self.settle_committed(seeded)):
            with self.assertRaises((PrimsError, sqlite3.IntegrityError)):
                again()
            self.assertEqual(self.rows(seeded), (1, 1, 0))
        self.assertTrue(self.kit.reopen().verify(actor=self.owner)["ok"])

    def test_failed_stale_settlement_rolls_back_completely(self) -> None:
        seeded = self.seed_request(label="rollback")
        self.dispatch_and_raw(seeded)
        with self.assertRaises((PrimsError, sqlite3.IntegrityError)):
            self.settle_held(seeded, claimed=seeded["req"], reason="REQ_CONTEXT_STALE", raw=b"other bytes")
        self.assertEqual(self.rows(seeded), (0, 0, 0))
        self.settle_held(seeded, claimed=seeded["req"], reason="REQ_CONTEXT_STALE")
        self.assertEqual(self.rows(seeded), (1, 1, 0))

    def test_stale_settlement_needs_current_authority(self) -> None:
        seeded = self.seed_request(label="authority")
        self.dispatch_and_raw(seeded)
        reader = self.new_actor("read", label="Synthetic CR07 reader")
        ident = self.store.identity

        def body(conn, seq, now):
            held_id = new_id("held")
            conn.execute("INSERT INTO held_response VALUES (?,?,'REQ_CONTEXT_STALE',NULL,?,?,?,?)",
                         (held_id, seeded["req"], ident.store_instance_id, canonical.raw_sha256(self.RAW),
                          self.RAW, seq))
            conn.execute("INSERT INTO request_outcome VALUES (?,?,?,?,?,'held','REQ_CONTEXT_STALE',?,?)",
                         (seeded["req"], seeded["att"], self.domain, ident.store_instance_id, ident.lineage_id,
                          held_id, seq))
            return seq

        with self.assertRaises(PrimsError) as cm:
            self.sys_txn("ingest", self.domain, body, actor=reader)
        self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
        self.assertEqual(self.rows(seeded), (0, 0, 0))

    def test_predispatch_staleness_remains_not_sent(self) -> None:
        seeded = self.seed_request(label="predispatch")
        with self.assertRaises((PrimsError, sqlite3.IntegrityError)):
            self.settle_held(seeded, claimed=seeded["req"], reason="REQ_CONTEXT_STALE")
        self.assertEqual(self.rows(seeded), (0, 0, 0))
        self.settle_not_sent(seeded, reason="REQ_CONTEXT_STALE")
        self.assertEqual(session(self.store).conn.execute(
            "SELECT outcome, error_code, held_id FROM request_outcome WHERE attempt_id = ?",
            (seeded["att"],)).fetchone(), ("not_sent", "REQ_CONTEXT_STALE", None))
        self.assertEqual(self.rows(seeded), (1, 0, 0))


class HeldAssociationTests(_RealStoreCase):
    LABEL = "rp01-held-association"

    def test_verified_association_overrides_claimed_request_for_lookup_and_disposition(self) -> None:
        claimed_domain = self.new_domain("Synthetic RP01 claimed domain")
        verified = self.seed_request(label="verified")
        claimed = self.seed_request(domain=claimed_domain, label="claimed")
        self.dispatch_and_raw(verified)
        held_id = self.settle_held(verified, claimed=claimed["req"], reason="REQ_BINDING")
        verified_actor = self.new_actor("read", "propose", label="Synthetic verified actor")
        claimed_actor = self.new_actor("read", "propose", domain=claimed_domain,
                                       label="Synthetic claimed actor")
        read_only = self.new_actor("read", label="Synthetic read-only actor")

        view = held.view_for_request(self.store, actor=verified_actor, domain_id=self.domain,
                                     request_id=verified["req"])
        self.assertEqual((view["held_id"], view["claimed_request_id"], view["request_matched"]),
                         (held_id, claimed["req"], False))
        self.assertEqual(held.view(self.store, actor=verified_actor, domain_id=self.domain, held_id=held_id)["held_id"],
                         held_id)
        with self.assertRaises(PrimsError):
            held.view(self.store, actor=claimed_actor, domain_id=claimed_domain, held_id=held_id)
        with self.assertRaises(PrimsError):
            held.view_for_request(self.store, actor=claimed_actor, domain_id=claimed_domain,
                                  request_id=claimed["req"])
        with self.assertRaises(PrimsError):
            held.view_for_request(self.store, actor=verified_actor, domain_id=claimed_domain,
                                  request_id=verified["req"])

        for actor, domain in ((claimed_actor, claimed_domain), (read_only, self.domain)):
            decision = {"operation_id": new_id("op"), "actor": actor, "domain_id": domain,
                        "held_id": held_id, "decision": "discard", "reason": "synthetic"}
            with self.assertRaises(PrimsError):
                held.dispose(self.store, decision)
        ack = held.dispose(self.store, {"operation_id": new_id("op"), "actor": verified_actor,
                                        "domain_id": self.domain, "held_id": held_id,
                                        "decision": "discard", "reason": "synthetic"})
        self.assertEqual(ack["held_id"], held_id)
        self.assertFalse(ack["replayed"])

    def test_unassociated_historical_hold_retains_conservative_lookup(self) -> None:
        seeded = self.seed_request(label="historical")
        self.dispatch_and_raw(seeded)
        held_id = new_id("held")

        def ingest_hold(conn, seq, now):
            conn.execute("INSERT INTO held_response VALUES (?,?, 'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                         (held_id, seeded["req"], self.store.identity.store_instance_id,
                          canonical.raw_sha256(self.RAW), self.RAW, seq))
            return seq

        self.sys_txn("ingest", self.domain, ingest_hold)
        actor = self.new_actor("read", label="Synthetic historical reader")
        view = held.view_for_request(self.store, actor=actor, domain_id=self.domain,
                                     request_id=seeded["req"])
        self.assertEqual((view["held_id"], view["claimed_request_id"], view["request_matched"]),
                         (held_id, seeded["req"], True))
