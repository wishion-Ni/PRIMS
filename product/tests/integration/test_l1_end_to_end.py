"""Actual DEV-store L1 end-to-end lifecycle tests (WP02 proposal → WP03 → query).

All proposals are produced by the accepted WP02 service through the public
facade; WP03 review/admission also uses the public facade.  The only test seam
is the existing L1 route/``ai_egress`` seeding and the deterministic in-process
``dev_fixture`` transport registered by the WP02 test kit.  Synthetic data only.
"""

from __future__ import annotations

import copy
import unittest
from unittest import mock

from prims.core.errors import PrimsError
from prims.service import receipts
from tests.integration import support as I
from tests.wp02.wp02_support.l1kit import blocked_group, l1_env, measure_group, proposal


class L1EndToEndTests(unittest.TestCase):
    def test_actual_wp02_proposal_full_lifecycle_valid_blocked_duplicate_unresolved(self) -> None:
        with l1_env("l1-e2e-full") as env:
            cap = env.ready("c1")

            def fixture(delivery):
                ctx = delivery["context"]
                return proposal(
                    ctx,
                    [measure_group(ctx, "g1"), blocked_group("g2"), measure_group(ctx, "g3")],
                    unresolved=I.valid_unresolved(ctx))

            env.register_fixture(fixture)
            ack = env.received(cap)
            result = env.validate(ack)
            self.assertEqual(result["outcome"], "proposal_committed")
            self.assertEqual(result["validation_state"], "partially_blocked")
            by_key = {g["group_key"]: g for g in result["groups"]}
            self.assertEqual(by_key["g1"]["group_state"], "valid")
            self.assertEqual(by_key["g2"]["group_state"], "blocked")
            self.assertEqual(by_key["g3"]["group_state"], "valid")
            self.assertIn("GROUP_DUPLICATE_CANDIDATE",
                          {c["code"] for c in by_key["g3"]["codes"]})
            stored = I.wp02_states(env, result["proposal_id"])
            self.assertIn("GROUP_ANCHOR",
                          {c["code"] for c in stored["g2"]["codes"] if c["class"] == "block"})

            proposal_id = result["proposal_id"]
            batch = I.open_batch(env, ack["request_id"])
            g1, g2, g3 = (I.group_of(batch, key) for key in ("g1", "g2", "g3"))
            self.assertEqual((g1["group_state"], g2["group_state"], g3["group_state"]),
                             ("pending_review", "blocked", "pending_review"))
            self.assertEqual(g1["codes"], [])
            self.assertEqual(g2["codes"], [])
            self.assertEqual(g3["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])
            payload = I.payload(env, proposal_id)
            self.assertEqual(batch["unresolved"], payload["unresolved"])
            self.assertEqual(batch["source"], payload["source"])
            source_view = env.f.get_source(actor=env.owner, domain_id=env.domain,
                                           source_id=batch["source"]["source_id"], revision=1)
            for mention in batch["unresolved"]:
                a = mention["anchor"]
                self.assertEqual(source_view["text"][a["start"]:a["end"]], a["quote"])
            self.assertEqual(batch["unresolved"][0]["mention"], "noisy")

            # Blocked diagnostics stay non-approvable and acknowledgments are enforced.
            with self.assertRaises(PrimsError) as cm:
                I.decide(env, proposal_id, 1, g2, acknowledged=[], op_id="e2e-approve-blocked")
            self.assertEqual(cm.exception.code, "GROUP_ANCHOR")
            with self.assertRaises(PrimsError) as cm:
                I.decide(env, proposal_id, 1, g3, acknowledged=[], op_id="e2e-approve-g3-empty")
            self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")
            approved_g1 = I.decide(env, proposal_id, 1, g1, op_id="e2e-approve-g1")
            approved_g3 = I.decide(env, proposal_id, 1, g3, op_id="e2e-approve-g3")
            self.assertEqual((approved_g1["group_state"], approved_g3["group_state"]),
                             ("approved", "approved"))

            admitted_g1 = I.admit(env, proposal_id, 1, g1,
                                  approved_g1["approval"]["approval_id"], op_id="e2e-admit-g1")
            self.assertFalse(admitted_g1["replayed"])
            self.assertEqual(len(admitted_g1["receipt"]["records"]), 1)
            self.assertEqual(len(admitted_g1["receipt"]["relations"]), 2)
            record_id = admitted_g1["receipt"]["records"][0]["record_id"]
            record = env.f.get_record(actor=env.owner, domain_id=env.domain, record_id=record_id)
            self.assertEqual(record["type"], "measurement_event")
            self.assertEqual(set(record["evidence"]),
                             {"attributes.occurred", "attributes.attempt_count",
                              "attributes.observation"})
            self.assertEqual(len(record["operation_anchors"]), 1)
            relation = env.f.get_relation(
                actor=env.owner, domain_id=env.domain,
                relation_id=admitted_g1["receipt"]["relations"][0]["relation_id"])
            self.assertEqual(relation["rel_type"], "measured_specimen")
            self.assertEqual(relation["subject"]["record_id"], record_id)
            self.assertEqual(set(relation["evidence"]), {"$assertion"})

            # Replay returns the original receipt without new effects; a second operation conflicts.
            before = {t: env.count(t) for t in ("record", "relation", "field_evidence",
                                                "operation_anchor", "group_admission", "operation")}
            replay = I.admit(env, proposal_id, 1, g1,
                             approved_g1["approval"]["approval_id"], op_id="e2e-admit-g1")
            self.assertTrue(replay["replayed"])
            self.assertEqual(replay["receipt"], admitted_g1["receipt"])
            conflict = I.admit(env, proposal_id, 1, g1,
                               approved_g1["approval"]["approval_id"], op_id="e2e-admit-g1-second")
            self.assertEqual(conflict, {"code": "ADM_GROUP_ALREADY_ADMITTED",
                                        "group_id": g1["group_id"]})
            for table, value in before.items():
                self.assertEqual(env.count(table), value, table)

            # Summary-only edit preserves the real WP02 review diagnostic and invalidates approval.
            new_g3 = copy.deepcopy(g3["group"])
            new_g3["summary"] = "summary-only edit of duplicate group"
            edit = I.edit(env, proposal_id, 1, g3, new_g3, op_id="e2e-edit-g3")
            self.assertEqual((edit["proposal_revision"], edit["invalidated_approvals"]), (2, 1))
            batch2 = I.open_batch(env, ack["request_id"])
            g1b, g2b, g3b = (I.group_of(batch2, key) for key in ("g1", "g2", "g3"))
            self.assertEqual(g1b["group_state"], "admitted")
            self.assertEqual(g2b["group_state"], "blocked")
            self.assertEqual(g3b["group_state"], "pending_review")
            self.assertEqual(g3b["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])
            with self.assertRaises(PrimsError) as cm:
                I.decide(env, proposal_id, 2, g3b, acknowledged=[],
                         op_id="e2e-approve-g3-rev2-empty")
            self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")
            approved_g3b = I.decide(env, proposal_id, 2, g3b, op_id="e2e-approve-g3-rev2")
            self.assertEqual(approved_g3b["approval"]["proposal_revision"], 2)
            admitted_g3 = I.admit(env, proposal_id, 2, g3b,
                                  approved_g3b["approval"]["approval_id"], op_id="e2e-admit-g3")
            self.assertEqual(len(admitted_g3["receipt"]["records"]), 1)
            self.assertNotEqual(admitted_g3["receipt"]["records"][0]["record_id"], record_id)

    def test_actual_wp02_stale_context_blocks_dispatch_and_writes_no_proposal(self) -> None:
        with l1_env("l1-e2e-stale") as env:
            cap = env.ready("c1")
            ack = env.prepared(cap)
            calls = []
            env.register_fixture(lambda delivery: calls.append(delivery["attempt_id"]) or proposal(
                delivery["context"], [measure_group(delivery["context"])]))
            env.correct(cap["source_id"], cap["revision"], I.load_note_text() + " Corrected.")
            with self.assertRaises(PrimsError) as cm:
                env.f.request_proposal(env.ref(ack))
            self.assertEqual(cm.exception.code, "REQ_CONTEXT_STALE")
            self.assertEqual(calls, [])
            self.assertEqual(env.outcome(ack), [("not_sent", "REQ_CONTEXT_STALE", None)])
            self.assertEqual(env.count("proposal"), 0)

    def test_actual_wp02_authority_revocation_approver_and_admit(self) -> None:
        with l1_env("l1-e2e-auth") as env:
            _cap, ack, result, _ctx = I.commit_response(
                env, lambda ctx: [measure_group(ctx, "g1")])
            reviewer = env.f.create_actor({
                "operation_id": "e2e-actor-reviewer", "actor": env.owner,
                "domain_id": env.domain, "actor_kind": "person",
                "display_label": "Synthetic Reviewer"})["receipt"]["actor_id"]
            admitter = env.f.create_actor({
                "operation_id": "e2e-actor-admitter", "actor": env.owner,
                "domain_id": env.domain, "actor_kind": "person",
                "display_label": "Synthetic Admitter"})["receipt"]["actor_id"]
            for cap_name in ("read", "review"):
                env.f.issue_grant({"operation_id": f"e2e-grant-reviewer-{cap_name}",
                                   "actor": env.owner, "domain_id": env.domain,
                                   "grantee": reviewer, "capability": cap_name})
            for cap_name in ("read", "admit"):
                env.f.issue_grant({"operation_id": f"e2e-grant-admitter-{cap_name}",
                                   "actor": env.owner, "domain_id": env.domain,
                                   "grantee": admitter, "capability": cap_name})
            batch = env.f.open_review(actor=reviewer, domain_id=env.domain,
                                      request_id=ack["request_id"])
            grp = I.group_of(batch, "g1")
            approval = env.f.decide_group({
                "operation_id": "e2e-reviewer-approve", "actor": reviewer,
                "domain_id": env.domain, "proposal_id": result["proposal_id"],
                "proposal_revision": 1, "review_generation": grp["review_generation"],
                "group_id": grp["group_id"], "group_digest": grp["group_digest"],
                "decision": "approve", "acknowledged": grp["codes"]})
            env.f.revoke_grant({"operation_id": "e2e-revoke-reviewer",
                                "actor": env.owner, "domain_id": env.domain,
                                "grantee": reviewer, "capability": "review"})
            request = I.admission_request(env, result["proposal_id"], 1, grp,
                                          approval["approval"]["approval_id"], actor=admitter,
                                          op_id="e2e-admit-auth")
            with self.assertRaises(PrimsError) as cm:
                env.f.admit_group(request)
            self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(env.count("group_admission"), 0)
            env.f.issue_grant({"operation_id": "e2e-regrant-reviewer",
                               "actor": env.owner, "domain_id": env.domain,
                               "grantee": reviewer, "capability": "review"})
            admitted = env.f.admit_group(request)
            self.assertFalse(admitted["replayed"])
            env.f.revoke_grant({"operation_id": "e2e-revoke-admitter",
                                "actor": env.owner, "domain_id": env.domain,
                                "grantee": admitter, "capability": "admit"})
            with self.assertRaises(PrimsError) as cm:
                env.f.admit_group(request)
            self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
            env.f.issue_grant({"operation_id": "e2e-regrant-admitter",
                               "actor": env.owner, "domain_id": env.domain,
                               "grantee": admitter, "capability": "admit"})
            replay = env.f.admit_group(request)
            self.assertTrue(replay["replayed"])
            self.assertEqual(replay["receipt"], admitted["receipt"])

    def test_actual_wp02_admission_rollback_and_retry(self) -> None:
        with l1_env("l1-e2e-rollback") as env:
            _cap, _ack, result, _ctx = I.commit_response(
                env, lambda ctx: [measure_group(ctx, "g1")])
            batch = I.open_batch(env, result["request_id"])
            grp = I.group_of(batch, "g1")
            approval = I.decide(env, result["proposal_id"], 1, grp, op_id="rb-approve")
            request = I.admission_request(env, result["proposal_id"], 1, grp,
                                          approval["approval"]["approval_id"], op_id="rb-admit")
            before = {t: env.count(t) for t in ("record", "relation", "field_evidence",
                                                "operation_anchor", "group_admission", "operation",
                                                "receipt")}
            with mock.patch.object(receipts, "receipt_evidence_lists",
                                   side_effect=RuntimeError("synthetic late failure")):
                with self.assertRaises(RuntimeError):
                    env.f.admit_group(request)
            for table, value in before.items():
                self.assertEqual(env.count(table), value, table)
            self.assertEqual(env.one("SELECT approval_status FROM approval WHERE approval_id = ?",
                                     approval["approval"]["approval_id"]), "active")
            self.assertEqual(env.count("group_admission"), 0)
            retry = env.f.admit_group(request)
            self.assertFalse(retry["replayed"])
            self.assertEqual(len(retry["receipt"]["records"]), 1)
            self.assertEqual(env.count("group_admission"), 1)

    def test_actual_wp02_proposal_reject_reopen_and_locked(self) -> None:
        with l1_env("l1-e2e-reject") as env:
            _cap, ack, result, _ctx = I.commit_response(
                env, lambda ctx: [measure_group(ctx, "g1"), measure_group(ctx, "g2")])
            proposal_id = result["proposal_id"]
            batch = I.open_batch(env, ack["request_id"])
            g1, g2 = I.group_of(batch, "g1"), I.group_of(batch, "g2")
            self.assertEqual(g2["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])
            approved_g1 = I.decide(env, proposal_id, 1, g1, op_id="rej-approve-g1")
            rejection = env.f.reject_group({
                "operation_id": "rej-g2", "actor": env.owner, "domain_id": env.domain,
                "group_id": g2["group_id"], "proposal_revision": 1,
                "reason": "synthetic rejection"})
            self.assertEqual((rejection["group_state"], rejection["review_generation"]),
                             ("rejected", 1))
            after = I.open_batch(env, ack["request_id"])
            self.assertEqual(I.group_of(after, "g1")["group_state"], "approved")
            self.assertEqual(I.group_of(after, "g2")["group_state"], "rejected")
            self.assertEqual(env.one("SELECT approval_status FROM approval WHERE approval_id = ?",
                                     approved_g1["approval"]["approval_id"]), "active")
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, g2, copy.deepcopy(g2["group"]), op_id="rej-edit-locked")
            self.assertEqual(cm.exception.code, "GROUP_REJECTED_LOCKED")
            reopened = env.f.reopen_group({
                "operation_id": "reopen-g2", "actor": env.owner, "domain_id": env.domain,
                "group_id": g2["group_id"], "reason": "synthetic reopen"})
            self.assertEqual((reopened["review_generation"], reopened["group_state"]),
                             (2, "pending_review"))
            after_reopen = I.open_batch(env, ack["request_id"])
            g2r = I.group_of(after_reopen, "g2")
            self.assertEqual(g2r["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])
            with self.assertRaises(PrimsError) as cm:
                I.decide(env, proposal_id, 1, g2r, acknowledged=[], op_id="rej-approve-g2-empty")
            self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")
            approved_g2 = I.decide(env, proposal_id, 1, g2r, op_id="rej-approve-g2")
            self.assertEqual(approved_g2["group_state"], "approved")


if __name__ == "__main__":
    unittest.main()
