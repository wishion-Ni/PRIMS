"""DC-02: request-bound candidate pins and exact approval pin sets, on the real DDL.

Every negative is attempted by a raw SQL writer (no service validation) and
must be refused by the schema itself, with nothing committed.
"""

from __future__ import annotations

import sqlite3
import unittest

from prims.core import pins as pinlib
from tests.support import load_fixture
from tests.support.rawdb import RawDB

REVIEW_CODE = {"code": "GROUP_REVIEW_SYNTHETIC", "path": "operations.0", "class": "review"}


class DC02Base(unittest.TestCase):
    def setUp(self) -> None:
        db = self.db = RawDB()
        db.load_catalog(load_fixture("ds10/catalog.json"))
        d1 = db.d1
        self.d2 = db.add_domain()
        self.a = db.create_record(d1)
        self.b = db.create_record(d1, "instrument", "synthetic instrument")
        self.c = db.create_record(d1)
        db.revise_record(self.a)
        db.revise_record(self.a)  # a has revisions 1..3
        db.revise_record(self.b)  # b has revisions 1..2
        self.x = db.create_record(self.d2)
        s1 = db.capture(d1)
        s2 = db.capture(self.d2)
        # R1 discloses a@3, b@1, b@2, c@1; R2 (same domain) discloses a@1, a@2; R3 lives in domain 2.
        self.r1 = db.request(d1, s1, [(self.a, 3), (self.b, 1), (self.b, 2), (self.c, 1)])
        self.r2 = db.request(d1, s1, [(self.a, 1), (self.a, 2)])
        self.r3 = db.request(self.d2, s2, [(self.x, 1)])
        self.p1 = db.proposal(self.r1)
        self.p2 = db.proposal(self.r2)
        self.p3 = db.proposal(self.r3)
        self.multi = [(self.a, 3), (self.b, 1), (self.b, 2)]

    def refused(self, fragment: str, fn, *args, **kwargs) -> sqlite3.IntegrityError:
        before = self.db.max_seq()
        counts = {t: self.db.count(t) for t in ("group_pin", "group_state", "approval", "approval_pin", "proposal_group")}
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            fn(*args, **kwargs)
        self.assertIn(fragment, str(cm.exception))
        self.assertFalse(self.db.conn.in_transaction)
        self.assertEqual(self.db.max_seq(), before, "a refused write must not commit")
        self.assertEqual(counts, {t: self.db.count(t) for t in counts})
        return cm.exception


class DC02Positive(DC02Base):
    def test_multi_revision_group_approval_and_admission(self) -> None:
        db = self.db
        grp = db.group(self.p1, "g1", self.multi, codes=[REVIEW_CODE])
        base = db.one("SELECT base_canonical FROM group_state WHERE group_id = ?", grp)
        self.assertEqual(base, f'{{"{self.a}":3,"{self.b}":[1,2]}}')
        self.assertEqual(base, pinlib.base_canonical(self.multi))
        appr = db.approve(grp, acks=[(REVIEW_CODE["code"], REVIEW_CODE["path"])])
        self.assertEqual(db.count("approval_pin"), 3)
        db.admit(appr)
        self.assertEqual(db.one("SELECT approval_status FROM approval WHERE approval_id = ?", appr), "consumed")
        self.assertEqual(db.conn.execute("PRAGMA foreign_key_check").fetchall(), [])

    def test_empty_pin_set(self) -> None:
        grp = self.db.group(self.p1, "g0", [])
        self.assertEqual(self.db.one("SELECT base_canonical FROM group_state WHERE group_id = ?", grp), "{}")
        self.db.approve(grp, [])

    def test_sql_derivation_matches_python_for_many_shapes(self) -> None:
        shapes = [[(self.a, 3)], [(self.b, 1), (self.b, 2)], [(self.c, 1), (self.a, 3), (self.b, 2)],
                  [(self.a, 3), (self.b, 1), (self.b, 2), (self.c, 1)]]
        for i, shape in enumerate(shapes):
            grp = self.db.group(self.p1, f"s{i}", shape)
            self.assertEqual(self.db.one("SELECT base_canonical FROM group_state WHERE group_id = ?", grp),
                             pinlib.base_canonical(shape))

    def test_distinct_groups_of_one_proposal_can_pin_disjoint_subsets(self) -> None:
        self.db.group(self.p1, "g1", [(self.a, 3)])
        self.db.group(self.p1, "g2", [(self.b, 1), (self.c, 1)])
        self.assertEqual(self.db.count("group_pin"), 3)


class DC02PinNegatives(DC02Base):
    def test_same_domain_foreign_request_pin_under_own_request(self) -> None:
        # a@1 is a candidate of R2 (same domain) but not of R1.
        self.refused("FOREIGN KEY constraint failed", self.db.group, self.p1, "g1", [(self.a, 1)])

    def test_same_domain_foreign_request_pin_declared_with_foreign_request(self) -> None:
        self.refused("PRIMS:GROUP_PIN_REQUEST", self.db.group, self.p1, "g1", [(self.a, 1)], pin_request_id=self.r2)

    def test_cross_domain_foreign_request_pin(self) -> None:
        self.refused("FOREIGN KEY constraint failed", self.db.group, self.p1, "g1", [(self.x, 1)])
        self.refused("PRIMS:GROUP_PIN_REQUEST", self.db.group, self.p1, "g1", [(self.x, 1)], pin_request_id=self.r3)

    def test_undisclosed_revision_of_disclosed_object(self) -> None:
        # R1 discloses a only at revision 3; revisions 1 and 2 exist but are undisclosed to R1.
        self.refused("FOREIGN KEY constraint failed", self.db.group, self.p1, "g1", [(self.a, 2)])
        self.refused("FOREIGN KEY constraint failed", self.db.group, self.p1, "g1", [(self.a, 3), (self.a, 2)])

    def test_nonexistent_revision(self) -> None:
        self.refused("FOREIGN KEY constraint failed", self.db.group, self.p1, "g1", [(self.c, 2)])

    def test_group_bound_to_other_request_than_its_proposal(self) -> None:
        self.refused("FOREIGN KEY constraint failed", self.db.group, self.p1, "g1", [(self.a, 1)],
                     request_id=self.r2, pin_request_id=self.r2)

    def test_group_state_for_other_proposal(self) -> None:
        db = self.db

        def write():
            with db.txn("ingest") as t:
                grp = db.nid("grp")
                db.x("INSERT INTO proposal_group VALUES (?,?,?,?,?,?)", grp, db.d1, self.p1, self.r1, "gx", t.seq)
                db.x("INSERT INTO group_state VALUES (?,1,?,?,?,'{}','valid','[]',?)", grp, self.p2, self.r1,
                     "sha256:" + "0" * 64, t.seq)
        self.refused("FOREIGN KEY constraint failed", write)

    def test_proposal_for_request_in_other_domain(self) -> None:
        db = self.db
        source = db.capture(self.d2, text="Synthetic cross-domain proposal source")
        request_id = db.request(self.d2, source, [])

        def write():
            with db.txn("ingest") as t:
                prop = db.nid("prop")
                db.x("INSERT INTO proposal VALUES (?,?,?,1,?)", prop, db.d1, request_id, t.seq)
                db.x("INSERT INTO proposal_revision VALUES (?,1,'{}',?, 'model_response',NULL,NULL,NULL,?)", prop,
                     "sha256:" + "0" * 64, t.seq)
        self.refused("constraint failed", write)

    def test_noncanonical_base_forms(self) -> None:
        a, b = self.a, self.b
        bad = [f'{{"{a}":[3]}}',                       # singleton list (V1-N29)
               f'{{"{b}":[2,1]}}',                     # descending list
               f'{{"{b}":1,"{a}":3}}',                 # unsorted keys
               f'{{"{a}": 3}}',                        # whitespace
               f'{{"{a}":"3"}}',                       # string revision
               "{}"]                                   # repair by dropping pins
        shapes = [[(a, 3)], [(b, 1), (b, 2)], [(a, 3), (b, 1)], [(a, 3)], [(a, 3)], [(a, 3)]]
        for base, shape in zip(bad, shapes):
            with self.subTest(base=base):
                self.refused("PRIMS:GROUP_BASE_NONCANONICAL", self.db.group, self.p1, "g1", shape, base=base)

    def test_pins_sealed_once_group_state_exists(self) -> None:
        db = self.db
        grp = db.group(self.p1, "g1", [(self.a, 3)])

        def late_pin():
            with db.txn("ingest") as t:
                db.x("INSERT INTO group_pin VALUES (?,1,?,1,?,?)", grp, self.b, self.r1, t.seq)
        self.refused("PRIMS:GROUP_PINS_SEALED", late_pin)

    def test_pins_without_group_state_fail_at_commit(self) -> None:
        db = self.db

        def orphan():
            with db.txn("ingest") as t:
                grp = db.nid("grp")
                db.x("INSERT INTO proposal_group VALUES (?,?,?,?,?,?)", grp, db.d1, self.p1, self.r1, "gy", t.seq)
                db.x("INSERT INTO group_pin VALUES (?,1,?,3,?,?)", grp, self.a, self.r1, t.seq)
        self.refused("FOREIGN KEY constraint failed", orphan)

    def test_request_candidates_sealed_by_context(self) -> None:
        db = self.db

        def late_candidate():
            with db.txn("request") as t:
                db.x("INSERT INTO request_candidate VALUES (?,?,1,?,'exact_alias',?)", self.r1, self.a, db.d1, t.seq)
        self.refused("PRIMS:REQUEST_CANDIDATES_SEALED", late_candidate)

    def test_context_candidate_set_must_equal_candidate_rows(self) -> None:
        db = self.db
        src = db.one("SELECT source_id FROM source_capture WHERE domain_id = ? LIMIT 1", db.d1)
        req = db.request(db.d1, src, [(self.a, 3)], seal=False)
        ctx_digest = db.one("SELECT context_digest FROM proposal_request WHERE request_id = ?", req)

        def seal(candidates):
            import json
            ctx = {"request_id": req, "domain_id": db.d1, "catalog_version": db.catalog_version,
                   "source": {"source_id": src, "revision": 1}, "candidates": candidates}
            with db.txn("request") as t:
                db.x("INSERT INTO request_context VALUES (?,?,?,?)", req, json.dumps(ctx), ctx_digest, t.seq)
        for cands in ([], [{"object_id": self.a, "revision": 2}], [{"object_id": self.a, "revision": True}],
                      [{"object_id": self.a, "revision": 3}, {"object_id": self.b, "revision": 1}],
                      [{"object_id": self.a, "revision": "3"}]):
            with self.subTest(candidates=cands):
                self.refused("PRIMS:REQUEST_CONTEXT_CANDIDATES", seal, cands)
        seal([{"object_id": self.a, "revision": 3}])


class DC02ApprovalNegatives(DC02Base):
    def setUp(self) -> None:
        super().setUp()
        self.g1 = self.db.group(self.p1, "g1", self.multi, codes=[REVIEW_CODE])
        self.ack = [(REVIEW_CODE["code"], REVIEW_CODE["path"])]

    def test_substituted_approval_pin(self) -> None:
        self.refused("FOREIGN KEY constraint failed", self.db.approve, self.g1,
                     [(self.a, 3), (self.b, 1), (self.c, 1)], self.ack)
        self.refused("FOREIGN KEY constraint failed", self.db.approve, self.g1,
                     [(self.a, 2), (self.b, 1), (self.b, 2)], self.ack)

    def test_incomplete_approval_pin_set(self) -> None:
        self.refused("PRIMS:APPROVAL_PIN_SET", self.db.approve, self.g1, [(self.a, 3), (self.b, 1)], self.ack)
        self.refused("PRIMS:APPROVAL_PIN_SET", self.db.approve, self.g1, [], self.ack)

    def test_additional_unauthorized_pin(self) -> None:
        self.refused("FOREIGN KEY constraint failed", self.db.approve, self.g1, self.multi + [(self.c, 1)], self.ack)

    def test_pin_borrowed_from_another_group(self) -> None:
        db = self.db
        g2 = db.group(self.p1, "g2", [(self.c, 1)])
        gs = db.conn.execute("SELECT group_digest, base_canonical FROM group_state WHERE group_id = ?",
                             (self.g1,)).fetchone()
        r = db.conn.execute("SELECT context_digest, authority_binding_digest, source_id, source_revision, text_sha256, "
                            "catalog_version, catalog_digest FROM proposal_request WHERE request_id = ?",
                            (self.r1,)).fetchone()

        def write():
            with db.txn("review_approve", "review_approve") as t:
                appr = db.nid("appr")
                for o, rv, g in [(self.a, 3, self.g1), (self.b, 1, self.g1), (self.c, 1, g2)]:
                    db.x("INSERT INTO approval_pin VALUES (?,?,?,?,?,1,?)", appr, o, rv, db.d1, g, t.seq)
                db.x("INSERT INTO approval_ack VALUES (?,?,?,?,'ack',?)", appr, *self.ack[0], db.d1, t.seq)
                db.x("INSERT INTO approval VALUES (?,?,?,1,1,?,'g1',?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',NULL,?,?,?)",
                     appr, db.d1, self.p1, self.g1, self.r1, gs[0], *r, gs[1], db.actor, db.inst, db.lin,
                     "prims.canonical/python-sorted-json/1", "sha256:" + "1" * 64, "sha256:" + "2" * 64,
                     "2026-12-11T00:00:00Z", t.op, t.seq, t.seq)
        self.refused("PRIMS:APPROVAL_PIN_SET", write)

    def test_approval_pins_sealed_after_approval(self) -> None:
        db = self.db
        appr = db.approve(self.g1, acks=self.ack)

        def late():
            with db.txn("review_approve", "review_approve") as t:
                db.x("INSERT INTO approval_pin VALUES (?,?,1,?,?,1,?)", appr, self.c, db.d1, self.g1, t.seq)
        self.refused("PRIMS:APPROVAL_PINS_SEALED", late)

    def test_ack_set_must_equal_review_codes(self) -> None:
        self.refused("PRIMS:APPROVAL_ACK_SET", self.db.approve, self.g1, None, [])
        self.refused("PRIMS:APPROVAL_ACK_SET", self.db.approve, self.g1, None, [("GROUP_REVIEW_OTHER", "operations.0")])
        self.refused("PRIMS:APPROVAL_ACK_SET", self.db.approve, self.g1, None,
                     self.ack + [("GROUP_REVIEW_EXTRA", "")])

    def test_approval_bound_to_other_request(self) -> None:
        self.refused("constraint failed", self.db.approve, self.g1, None, self.ack, request_id=self.r2)

    def test_blocked_group_cannot_be_approved(self) -> None:
        grp = self.db.group(self.p1, "gb", [(self.c, 1)], status="blocked",
                            codes=[{"code": "GROUP_BLOCK_SYNTHETIC", "path": "", "class": "block"}])
        self.refused("PRIMS:APPROVAL_GROUP_STATE", self.db.approve, grp)

    def test_validation_status_must_agree_with_codes(self) -> None:
        self.refused("PRIMS:GROUP_VALIDATION_CODES", self.db.group, self.p1, "gv", [(self.c, 1)],
                     codes=[{"code": "GROUP_BLOCK_SYNTHETIC", "path": "", "class": "block"}])
        self.refused("PRIMS:GROUP_VALIDATION_CODES", self.db.group, self.p1, "gv", [(self.c, 1)], status="blocked")

    def test_one_active_approval_per_group(self) -> None:
        self.db.approve(self.g1, acks=self.ack)
        self.refused("UNIQUE constraint failed", self.db.approve, self.g1, None, self.ack)

    def test_approval_of_superseded_proposal_revision(self) -> None:
        db = self.db
        with db.txn("review_edit", "review_edit") as t:
            db.x("INSERT INTO proposal_revision VALUES (?,2,'{}',?,'review_edit',?,1,?,?)", self.p1,
                 "sha256:" + "3" * 64, db.actor, t.op, t.seq)
        self.assertEqual(db.one("SELECT current_revision FROM proposal WHERE proposal_id = ?", self.p1), 2)
        self.refused("PRIMS:APPROVAL_GROUP_BINDING", db.approve, self.g1, None, self.ack)

    def test_admission_consumes_exactly_once(self) -> None:
        db = self.db
        appr = db.approve(self.g1, acks=self.ack)
        db.admit(appr)
        self.refused("PRIMS:ADMISSION_APPROVAL", db.admit, appr)

    def test_consumption_requires_matching_admission(self) -> None:
        db = self.db
        appr = db.approve(self.g1, acks=self.ack)

        def consume_without_admission():
            with db.txn("admission", "admission") as t:
                db.x("UPDATE approval SET approval_status='consumed', consumed_by_operation_pk=?, status_seq=? "
                     "WHERE approval_id=?", t.op, t.seq, appr)
        self.refused("PRIMS:APPROVAL_CONSUMED_BY", consume_without_admission)

    def test_admission_by_non_admission_operation(self) -> None:
        db = self.db
        appr = db.approve(self.g1, acks=self.ack)

        def write():
            with db.txn("review_edit", "review_edit") as t:
                db.x("INSERT INTO group_admission VALUES (?,?,?,?,1,1,?,?,?)", self.g1, db.d1, appr, t.op, db.actor,
                     t.seq, t.seq)
        self.refused("PRIMS:ADMISSION_OPERATION_KIND", write)


if __name__ == "__main__":
    unittest.main()
