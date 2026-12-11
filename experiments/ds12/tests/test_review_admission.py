"""Grouped review, exact approval digest, atomic admission, receipts and conflicts."""

import copy
import unittest

from support import OWNER, SliceTest
from prims_ds12 import service
from prims_ds12.store import PrimsError


class InjectedFault(Exception):
    pass


class AdmissionTests(SliceTest):
    def setUp(self):
        super().setUp()
        self.src, self.req, self.ready = self.ready_proposal()
        self.pid = self.ready["proposal_id"]
        self.g = self.ready["review"]["groups"][0]

    def admit(self, op="op-1", revision=1, digest=None, group=None, actor=OWNER):
        return service.admit_group(self.store, actor, op, self.pid, revision, group or self.g["group_key"],
                                   digest or self.g["digest"])

    def test_admission_requires_matching_approval(self):
        with self.assertRaises(PrimsError) as ctx:
            self.admit()
        self.assertOutcome(ctx, "held", "no_matching_approval")
        self.assertEqual(self.counts()["admission_receipt"], 0)

    def test_approval_with_wrong_digest_conflicts(self):
        with self.assertRaises(PrimsError) as ctx:
            service.approve_group(self.store, OWNER, self.pid, 1, "g1", "sha256:" + "0" * 64)
        self.assertOutcome(ctx, "conflict", "digest_mismatch")

    def test_admission_is_source_linked_and_receipt_qualified(self):
        self.approve_first(self.ready)
        r = self.admit()
        self.assertEqual(r["outcome"], "admitted")
        self.assertEqual(r["source"], {"source_id": self.src["source_id"], "revision": 1})
        for key in ("store_id", "store_instance_id", "lineage_id", "commit_seq"):
            self.assertIn(key, r["store"])
        rows = self.store.conn.execute(
            "SELECT source_id, source_revision, operation_id FROM object_revision WHERE object_id=?",
            (r["created"][0]["object_id"],)).fetchall()
        self.assertEqual([tuple(x) for x in rows], [(self.src["source_id"], 1, "op-1")])
        self.assertEqual(len(r["relations"]), 2)
        view = service.source_view(self.store, OWNER, self.src["source_id"])
        self.assertIn(r["created"][0]["object_id"], view["linked_objects"])

    def test_duplicate_operation_returns_receipt_without_duplicates(self):
        self.approve_first(self.ready)
        first = self.admit()
        before = self.counts()
        again = self.admit()
        self.assertTrue(again["replayed_lookup"])
        self.assertEqual(again["created"], first["created"])
        self.assertEqual(again["store"], first["store"])
        self.assertEqual(self.counts(), before)

    def test_duplicate_operation_after_restart_returns_same_receipt(self):
        self.approve_first(self.ready)
        first = self.admit()
        self.reopen()
        again = self.admit()
        self.assertEqual(again["created"], first["created"])
        self.assertEqual(self.counts()["object"], 5)

    def test_changed_payload_same_operation_conflicts(self):
        self.approve_first(self.ready)
        self.admit()
        before = self.counts()
        with self.assertRaises(PrimsError) as ctx:
            self.admit(digest="sha256:" + "1" * 64)
        self.assertOutcome(ctx, "conflict", "operation_payload_mismatch")
        with self.assertRaises(PrimsError) as ctx:
            self.admit(group="g2")
        self.assertOutcome(ctx, "conflict", "operation_payload_mismatch")
        self.assertEqual(self.counts(), before)

    def test_same_group_new_operation_id_does_not_duplicate(self):
        self.approve_first(self.ready)
        self.admit("op-1")
        with self.assertRaises(PrimsError) as ctx:
            self.admit("op-2")
        self.assertOutcome(ctx, "conflict", "group_already_disposed")
        self.assertEqual(self.counts()["object"], 5)

    def test_injected_failure_rolls_back_every_stage(self):
        self.approve_first(self.ready)
        before = self.counts()
        for stage in ("after_objects", "after_relations", "before_receipt"):
            def hook(s, stage=stage):
                if s == stage:
                    raise InjectedFault(stage)
            self.store.fault_hook = hook
            with self.assertRaises(InjectedFault):
                self.admit()
            self.assertEqual(self.counts(), before, stage)
            self.assertFalse(self.store.conn.in_transaction)
        self.store.fault_hook = None
        r = self.admit()
        self.assertEqual(r["outcome"], "admitted")
        self.assertEqual(self.counts()["object"], before["object"] + 1)
        self.assertEqual(self.counts()["admission_receipt"], 1)

    def test_review_edit_invalidates_prior_approval(self):
        self.approve_first(self.ready)
        edited = copy.deepcopy(self.g)
        del edited["digest"], edited["disposition"], edited["approved"]
        edited["operations"][0]["attributes"]["observation"] = {"unknown": True}
        rev2 = service.edit_group(self.store, OWNER, self.pid, 1, "g1", edited)
        g2 = rev2["review"]["groups"][0]
        self.assertEqual(rev2["revision"], 2)
        self.assertNotEqual(g2["digest"], self.g["digest"])
        self.assertFalse(g2["approved"])
        with self.assertRaises(PrimsError) as ctx:  # old revision + old approval
            self.admit("op-a", revision=1)
        self.assertOutcome(ctx, "held", "superseded_revision")
        with self.assertRaises(PrimsError) as ctx:  # new revision, old digest
            self.admit("op-b", revision=2)
        self.assertOutcome(ctx, "conflict", "digest_mismatch")
        with self.assertRaises(PrimsError) as ctx:  # new digest, not yet approved
            self.admit("op-c", revision=2, digest=g2["digest"])
        self.assertOutcome(ctx, "held", "no_matching_approval")
        service.approve_group(self.store, OWNER, self.pid, 2, "g1", g2["digest"])
        r = self.admit("op-d", revision=2, digest=g2["digest"])
        self.assertEqual(r["proposal"]["revision"], 2)

    def test_invalid_edit_rejected_and_revision_unchanged(self):
        edited = copy.deepcopy(self.g)
        del edited["digest"], edited["disposition"], edited["approved"]
        edited["operations"][0]["type"] = "not_a_type"
        with self.assertRaises(PrimsError) as ctx:
            service.edit_group(self.store, OWNER, self.pid, 1, "g1", edited)
        self.assertOutcome(ctx, "rejected")
        self.assertEqual(service.review(self.store, OWNER, self.pid)["revision"], 1)

    def test_stale_base_after_approval_held_at_commit(self):
        self.approve_first(self.ready)
        service.revise_object(self.store, OWNER, self.ids["film"], 1, attributes={"material": "Ga2O3x"})
        with self.assertRaises(PrimsError) as ctx:
            self.admit()
        self.assertOutcome(ctx, "held", "revalidation_failed")
        self.assertEqual(self.counts()["admission_receipt"], 0)

    def test_stale_source_after_approval_held_at_commit(self):
        self.approve_first(self.ready)
        service.correct_source(self.store, OWNER, self.src["source_id"], "已更正")
        with self.assertRaises(PrimsError) as ctx:
            self.admit()
        self.assertOutcome(ctx, "held", "revalidation_failed")

    def test_revoked_authority_denies_admission_and_receipt_lookup(self):
        self.approve_first(self.ready)
        self.admit()
        service.revoke_grants(self.store, OWNER, self.dom)
        with self.assertRaises(PrimsError) as ctx:
            self.admit()
        self.assertOutcome(ctx, "denied")

    def test_unauthorized_actor_cannot_approve_or_admit(self):
        with self.assertRaises(PrimsError) as ctx:
            service.approve_group(self.store, "intruder", self.pid, 1, "g1", self.g["digest"])
        self.assertOutcome(ctx, "denied")
        self.approve_first(self.ready)
        with self.assertRaises(PrimsError) as ctx:
            self.admit(actor="intruder")
        self.assertOutcome(ctx, "denied")

    def test_reviewer_reject_prevents_admission(self):
        service.reject_group(self.store, OWNER, self.pid, "g1")
        with self.assertRaises(PrimsError) as ctx:  # B-F02: a disposed group cannot be approved
            self.approve_first(self.ready)
        self.assertOutcome(ctx, "conflict", "group_already_disposed")
        with self.assertRaises(PrimsError) as ctx:
            self.admit()
        self.assertOutcome(ctx, "conflict", "group_already_disposed")


if __name__ == "__main__":
    unittest.main()
