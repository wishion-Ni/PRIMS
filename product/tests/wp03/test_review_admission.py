"""Focused bounded L1 WP03 review/admission tests (synthetic data only).

Positive persisted proposals are lawful /6 fixtures written through the real
kernel transactions, schema triggers and Commit Seals.  Hostile negative
fixtures are clearly labelled and are used only to prove fail-closed
revalidation of persisted state.
"""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path
from unittest import mock

from prims.core import canonical, contracts as C
from prims.core.errors import PrimsError
from prims.service import facade as facade_mod
from prims.service import receipts, review as review_mod
from prims.store import operations, schema
from tests.support import load_fixture
from tests.support.storekit import session, synthetic_store
from tests.wp03 import fixtures

PRODUCT_ROOT = Path(__file__).resolve().parents[2]


class WP03Case(unittest.TestCase):
    LABEL = "w3-base"

    def setUp(self) -> None:
        self._cm = synthetic_store(self.LABEL, catalog=True)
        self.kit = self._cm.__enter__()
        self.f = self.kit.facade
        self.actor = self.kit.actor
        self.domain = self.kit.domain
        self.source = fixtures.capture_source(self.kit)
        self.specimen = fixtures.create_record(self.kit, "specimen", "氧化镓薄膜",
                                               {"material": "Ga2O3", "note": "synthetic"})
        self.instrument = fixtures.create_record(self.kit, "instrument", "光谱仪A",
                                                 {"model": "synthetic", "note": "synthetic"})

    def tearDown(self) -> None:
        self._cm.__exit__(None, None, None)

    # -- helpers ---------------------------------------------------------
    def count(self, table: str) -> int:
        return session(self.f.store).conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]

    def open(self, fx, actor=None, request_id=None):
        return self.f.open_review(actor=actor or self.actor, domain_id=self.domain,
                                  request_id=request_id or fx.request_id)

    def group_of(self, batch, key):
        return next(g for g in batch["groups"] if g["group_key"] == key)

    def decide(self, fx, key, *, decision="approve", actor=None, revision=None, generation=None,
               digest=None, acknowledged=None, op_id=None, batch=None):
        batch = batch or self.open(fx, actor=actor)
        grp = self.group_of(batch, key)
        return self.f.decide_group({
            "operation_id": op_id or fixtures._opid("w3-dec"), "actor": actor or self.actor,
            "domain_id": self.domain, "proposal_id": fx.proposal_id,
            "proposal_revision": batch["proposal_revision"] if revision is None else revision,
            "review_generation": grp["review_generation"] if generation is None else generation,
            "group_id": grp["group_id"],
            "group_digest": grp["group_digest"] if digest is None else digest,
            "decision": decision,
            "acknowledged": grp["codes"] if acknowledged is None else acknowledged,
        })

    def admit(self, fx, key, approval_id, *, operation_id=None, revision=None, digest=None):
        return self.f.admit_group(fixtures.admission_request(
            self.kit, fx, group_key=key, approval_id=approval_id, operation_id=operation_id,
            proposal_revision=revision, group_digest=digest))

    def ds10_fixture(self, keys=("g1",), *, review_codes=None, unresolved=None,
                     specimen_revision=1, instrument_revision=1):
        groups = [fixtures.ds10_group(k, specimen_id=self.specimen, specimen_revision=specimen_revision,
                                      instrument_id=self.instrument,
                                      instrument_revision=instrument_revision) for k in keys]
        return fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"],
            candidates=[(self.specimen, specimen_revision), (self.instrument, instrument_revision)],
            groups=groups, unresolved=unresolved if unresolved is not None else fixtures.ds10_unresolved(),
            review_codes=review_codes)

    def new_actor(self, label="Synthetic Reviewer"):
        return self.f.create_actor({
            "operation_id": fixtures._opid("w3-act"), "actor": self.actor,
            "domain_id": self.domain, "actor_kind": "person", "display_label": label,
        })["receipt"]["actor_id"]

    def grant(self, actor, capability):
        return self.f.issue_grant({
            "operation_id": fixtures._opid("w3-grant"), "actor": self.actor,
            "domain_id": self.domain, "grantee": actor, "capability": capability,
        })["receipt"]["grant_id"]

    def revoke(self, actor, capability):
        return self.f.revoke_grant({
            "operation_id": fixtures._opid("w3-revoke"), "actor": self.actor,
            "domain_id": self.domain, "grantee": actor, "capability": capability,
        })["receipt"]["revoked"]

    def assert_code(self, expected, call):
        with self.assertRaises(PrimsError) as cm:
            call()
        self.assertEqual(cm.exception.code, expected)
        return cm.exception


class OpenReviewTests(WP03Case):
    def test_open_review_returns_exact_persisted_bindings_and_source_evidence(self) -> None:
        codes = [{"class": "review", "code": "GROUP_DUPLICATE_CANDIDATE", "path": "operations.0"}]
        fx = self.ds10_fixture(review_codes={"g1": codes})
        batch = self.open(fx)
        self.assertEqual(set(batch), {"request_id", "proposal_id", "proposal_revision", "groups",
                                      "unresolved", "source"})
        self.assertEqual((batch["request_id"], batch["proposal_id"], batch["proposal_revision"]),
                         (fx.request_id, fx.proposal_id, 1))
        self.assertEqual(batch["source"], fx.source)
        self.assertEqual(batch["unresolved"], fixtures.ds10_unresolved())
        grp = self.group_of(batch, "g1")
        info = fx.groups["g1"]
        self.assertEqual(grp["group_id"], info["group_id"])
        self.assertEqual(grp["group_key"], "g1")
        self.assertEqual(grp["group_digest"], info["group_digest"])
        self.assertEqual(grp["group_state"], "pending_review")
        self.assertEqual(grp["review_generation"], 1)
        self.assertEqual(grp["codes"], [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "operations.0"}])
        self.assertEqual(grp["base"], info["base"])
        self.assertEqual(grp["pins"], [{"object_id": o, "revision": r} for o, r in info["pins"]])
        self.assertEqual(grp["group"], fx.payload["groups"][0])
        source = self.f.get_source(actor=self.actor, domain_id=self.domain,
                                   source_id=self.source["source_id"], revision=1)
        for mention in batch["unresolved"]:
            anchor = mention["anchor"]
            self.assertEqual(source["text"][anchor["start"]:anchor["end"]], anchor["quote"])
        # Current review authority is required; an ungranted actor sees nothing.
        stranger = self.new_actor("Ungranted Reviewer")
        self.assert_code("AUTH_NOT_FOUND_OR_DENIED", lambda: self.open(fx, actor=stranger))
        # A request with no committed proposal is not reviewable, without fabricating a batch.
        # (The request id is not an existing request; missing and unauthorized are uniform.)
        self.assert_code("AUTH_NOT_FOUND_OR_DENIED",
                         lambda: self.f.open_review(actor=self.actor, domain_id=self.domain,
                                                    request_id="req_00000000000000000000000000000000"))


class ApprovalTests(WP03Case):
    def test_approval_binds_exact_revision_generation_digest_pins_and_ack_set(self) -> None:
        codes = [{"class": "review", "code": "GROUP_DUPLICATE_CANDIDATE", "path": "operations.0"}]
        fx = self.ds10_fixture(review_codes={"g1": codes})
        batch = self.open(fx)
        grp = self.group_of(batch, "g1")
        base = {"operation_id": "", "actor": self.actor, "domain_id": self.domain,
                "proposal_id": fx.proposal_id, "proposal_revision": 1, "review_generation": 1,
                "group_id": grp["group_id"], "group_digest": grp["group_digest"],
                "decision": "approve", "acknowledged": grp["codes"]}
        for field, value in (("proposal_revision", 2), ("review_generation", 2),
                             ("group_digest", "sha256:" + "ab" * 32)):
            req = dict(base, operation_id=fixtures._opid("w3-stale"), **{field: value})
            if field == "proposal_revision":
                req["review_generation"] = 1
            self.assert_code("REV_STALE_GROUP", lambda req=req: self.f.decide_group(req))
        self.assertEqual(self.count("approval"), 0)
        wrong_ack = dict(base, operation_id=fixtures._opid("w3-ack"), acknowledged=[])
        self.assert_code("APPR_DIGEST_MISMATCH", lambda: self.f.decide_group(wrong_ack))
        extra_ack = dict(base, operation_id=fixtures._opid("w3-ack2"),
                         acknowledged=grp["codes"] + [{"code": "GROUP_OTHER", "path": ""}])
        self.assert_code("APPR_DIGEST_MISMATCH", lambda: self.f.decide_group(extra_ack))
        self.assertEqual(self.count("approval"), 0)

        approve_op = fixtures._opid("w3-appr")
        ack = self.decide(fx, "g1", batch=batch, op_id=approve_op)
        self.assertFalse(ack["replayed"])
        self.assertEqual(ack["group_state"], "approved")
        approval = ack["approval"]
        self.assertEqual(approval["status"], "active")
        self.assertEqual((approval["proposal_revision"], approval["review_generation"]), (1, 1))
        self.assertEqual(approval["group_digest"], fx.groups["g1"]["group_digest"])
        self.assertEqual(approval["base"], fx.groups["g1"]["base"])
        self.assertEqual(approval["approved_by"], self.actor)
        self.assertEqual(self.count("approval"), 1)
        conn = session(self.f.store).conn
        approval_row = conn.execute("SELECT approval_digest, ack_set_digest FROM approval "
                                    "WHERE approval_id = ?", (approval["approval_id"],)).fetchone()
        view = review_mod._approval_view(conn, "approval_id", approval["approval_id"])
        self.assertEqual(receipts.approval_digest(view), approval_row[0])
        ack_rows = conn.execute("SELECT code, path, note FROM approval_ack WHERE approval_id = ? "
                                "ORDER BY code, path", (approval["approval_id"],)).fetchall()
        self.assertEqual({(c, p) for c, p, _n in ack_rows},
                         {(c["code"], c["path"]) for c in grp["codes"]})
        self.assertEqual(receipts.ack_set_digest(
            approval["approval_id"], approval_row[0],
            [{"code": c, "path": p, "note": n} for c, p, n in ack_rows]), approval_row[1])
        pins = conn.execute("SELECT object_id, object_revision FROM approval_pin WHERE approval_id = ? "
                            "ORDER BY object_id, object_revision", (approval["approval_id"],)).fetchall()
        gpins = conn.execute("SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
                             "AND proposal_revision = 1 ORDER BY object_id, object_revision",
                             (grp["group_id"],)).fetchall()
        self.assertEqual([tuple(r) for r in pins], [tuple(r) for r in gpins])
        self.assertEqual([tuple(r) for r in gpins], fx.groups["g1"]["pins"])
        # Replay returns the stored receipt and does not create another approval.
        replay = self.decide(fx, "g1", batch=batch, op_id=approve_op)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["receipt"], ack["receipt"])
        self.assertEqual(self.count("approval"), 1)

    def test_defer_preserves_existing_approvals_and_revision_clears_deferral(self) -> None:
        fx = self.ds10_fixture(keys=("g1", "g2"))
        approve_g1 = self.decide(fx, "g1")
        self.assertEqual(approve_g1["group_state"], "approved")
        deferred = self.decide(fx, "g2", decision="defer", acknowledged=[])
        self.assertEqual(deferred["group_state"], "deferred")
        batch = self.open(fx)
        self.assertEqual(self.group_of(batch, "g1")["group_state"], "approved")
        self.assertEqual(self.group_of(batch, "g2")["group_state"], "deferred")
        self.assertEqual(self.count("approval"), 1)
        # Deferring an already approved group does not invalidate its approval.
        again = self.decide(fx, "g1", decision="defer", acknowledged=[], batch=batch)
        self.assertEqual(again["group_state"], "approved")
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (approve_g1["approval"]["approval_id"],)).fetchone()[0], "active")
        # An ordinary revision clears the deferred disposition for the edited group.
        g2_id = self.group_of(batch, "g2")["group_id"]
        edit = self.f.edit_group({
            "operation_id": fixtures._opid("w3-edit"), "actor": self.actor, "domain_id": self.domain,
            "proposal_id": fx.proposal_id, "proposal_revision": 1, "group_id": g2_id,
            "new_group": fixtures.minimal_group("g2"),
        })
        self.assertEqual(edit["proposal_revision"], 2)
        self.assertEqual(edit["invalidated_approvals"], 1)
        after = self.open(fx)
        self.assertEqual(self.group_of(after, "g2")["group_state"], "pending_review")


class LifecycleTests(WP03Case):
    def test_reject_locks_only_target_invalidates_its_approvals_and_reopen_is_fresh(self) -> None:
        fx = self.ds10_fixture(keys=("g1", "g2"))
        a1 = self.decide(fx, "g1")
        a2 = self.decide(fx, "g2")
        batch = self.open(fx)
        g2id = self.group_of(batch, "g2")["group_id"]
        rejection = self.f.reject_group({
            "operation_id": fixtures._opid("w3-rej"), "actor": self.actor, "domain_id": self.domain,
            "group_id": g2id, "proposal_revision": 1, "reason": "synthetic rejection",
        })
        self.assertEqual((rejection["group_state"], rejection["review_generation"]), ("rejected", 1))
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (a2["approval"]["approval_id"],)).fetchone()[0], "invalidated")
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (a1["approval"]["approval_id"],)).fetchone()[0], "active")
        # Same-operation replay returns the stored receipt; a new operation id for the same
        # generation is a historical no-op, not a second rejection.
        replay = self.f.reject_group({
            "operation_id": rejection["receipt"]["operation"]["operation_id"], "actor": self.actor,
            "domain_id": self.domain, "group_id": g2id, "proposal_revision": 1,
            "reason": "synthetic rejection",
        })
        self.assertTrue(replay["replayed"])
        self.assertEqual(self.count("group_decision"), 1)
        noop = self.f.reject_group({
            "operation_id": fixtures._opid("w3-rej2"), "actor": self.actor, "domain_id": self.domain,
            "group_id": g2id, "proposal_revision": 1, "reason": "synthetic rejection",
        })
        self.assertFalse(noop["replayed"])
        self.assertEqual(noop["group_state"], "rejected")
        self.assertEqual(self.count("group_decision"), 1)
        # Locked against edit and approval until explicit reopening.
        self.assert_code("GROUP_REJECTED_LOCKED", lambda: self.f.edit_group({
            "operation_id": fixtures._opid("w3-edit-locked"), "actor": self.actor,
            "domain_id": self.domain, "proposal_id": fx.proposal_id, "proposal_revision": 1,
            "group_id": g2id, "new_group": fixtures.minimal_group("g2"),
        }))
        self.assert_code("GROUP_REJECTED_LOCKED", lambda: self.decide(fx, "g2", acknowledged=[]))
        # Reopen creates exactly one fresh generation; the historical rejection remains.
        reopen = self.f.reopen_group({
            "operation_id": fixtures._opid("w3-ro"), "actor": self.actor, "domain_id": self.domain,
            "group_id": g2id, "reason": "synthetic reopen",
        })
        self.assertEqual((reopen["review_generation"], reopen["group_state"]), (2, "pending_review"))
        self.assertEqual(conn.execute("SELECT count(*) FROM group_decision WHERE group_id = ?",
                                      (g2id,)).fetchone()[0], 1)
        self.assert_code("REV_STALE_GROUP", lambda: self.f.reopen_group({
            "operation_id": fixtures._opid("w3-ro2"), "actor": self.actor, "domain_id": self.domain,
            "group_id": g2id, "reason": "synthetic reopen again",
        }))
        self.assertEqual(conn.execute("SELECT max(generation) FROM review_generation WHERE group_id = ?",
                                      (g2id,)).fetchone()[0], 2)
        batch2 = self.open(fx)
        approved = self.decide(fx, "g2", batch=batch2, generation=2)
        self.assertEqual(approved["group_state"], "approved")

    def test_admitted_group_is_terminal_and_edit_invalidates_all_unconsumed_approvals(self) -> None:
        fx = self.ds10_fixture(keys=("g1", "g2", "g3"))
        batch = self.open(fx)
        a1 = self.decide(fx, "g1", batch=batch)
        a3 = self.decide(fx, "g3", batch=batch)
        admitted = self.admit(fx, "g1", a1["approval"]["approval_id"])
        self.assertFalse(admitted["replayed"])
        self.assertEqual(admitted["receipt"]["proposal"]["group_id"], fx.groups["g1"]["group_id"])
        g2id = self.group_of(batch, "g2")["group_id"]
        edit = self.f.edit_group({
            "operation_id": fixtures._opid("w3-edit"), "actor": self.actor, "domain_id": self.domain,
            "proposal_id": fx.proposal_id, "proposal_revision": 1, "group_id": g2id,
            "new_group": fixtures.minimal_group("g2"),
        })
        self.assertEqual((edit["proposal_revision"], edit["invalidated_approvals"]), (2, 1))
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (a3["approval"]["approval_id"],)).fetchone()[0], "invalidated")
        self.assertEqual(conn.execute("SELECT count(*) FROM group_admission WHERE group_id = ?",
                                      (fx.groups["g1"]["group_id"],)).fetchone()[0], 1)
        after = self.open(fx)
        self.assertEqual(self.group_of(after, "g1")["group_state"], "admitted")
        self.assertEqual(self.group_of(after, "g2")["group_state"], "pending_review")
        self.assertEqual(self.group_of(after, "g3")["group_state"], "pending_review")
        self.assert_code("ADM_GROUP_ALREADY_ADMITTED", lambda: self.f.edit_group({
            "operation_id": fixtures._opid("w3-edit-adm"), "actor": self.actor,
            "domain_id": self.domain, "proposal_id": fx.proposal_id, "proposal_revision": 2,
            "group_id": fx.groups["g1"]["group_id"], "new_group": fixtures.minimal_group("g1"),
        }))
        self.assert_code("ADM_GROUP_ALREADY_ADMITTED", lambda: self.f.reopen_group({
            "operation_id": fixtures._opid("w3-ro-adm"), "actor": self.actor,
            "domain_id": self.domain, "group_id": fx.groups["g1"]["group_id"],
            "reason": "try reopen",
        }))
        self.assert_code("ADM_GROUP_ALREADY_ADMITTED", lambda: self.decide(
            fx, "g1", acknowledged=[], batch=after))
        self.assert_code("ADM_GROUP_ALREADY_ADMITTED", lambda: self.f.reject_group({
            "operation_id": fixtures._opid("w3-rej-adm"), "actor": self.actor,
            "domain_id": self.domain, "group_id": fx.groups["g1"]["group_id"],
            "proposal_revision": 2, "reason": "try reject",
        }))
        # Replay of the original admission still returns the historical receipt.
        replay = self.admit(fx, "g1", a1["approval"]["approval_id"],
                            operation_id=admitted["receipt"]["operation_id"])
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["receipt"], admitted["receipt"])


class AdmissionTests(WP03Case):
    def test_admission_receipt_links_evidence_and_replay_conflict(self) -> None:
        fx = self.ds10_fixture()
        decision = self.decide(fx, "g1")
        request = fixtures.admission_request(self.kit, fx, group_key="g1",
                                             approval_id=decision["approval"]["approval_id"],
                                             operation_id="w3-adm-receipt")
        # Wrong revision and wrong digest are rejected without effects.
        bad_rev = copy.deepcopy(request)
        bad_rev["operation"]["proposal_revision"] = 2
        bad_rev["operation"]["operation_id"] = fixtures._opid("w3-adm-bad")
        self.assert_code("APPR_STALE", lambda: self.f.admit_group(bad_rev))
        bad_digest = copy.deepcopy(request)
        bad_digest["operation"]["group_digest"] = "sha256:" + "cd" * 32
        bad_digest["operation"]["operation_id"] = fixtures._opid("w3-adm-bad2")
        self.assert_code("APPR_DIGEST_MISMATCH", lambda: self.f.admit_group(bad_digest))
        self.assertEqual(self.count("group_admission"), 0)
        self.assertEqual(self.count("record"), 2)  # only the two manual fixture records so far

        out = self.f.admit_group(request)
        self.assertFalse(out["replayed"])
        receipt = out["receipt"]
        self.assertEqual(set(receipt), set(C.AdmissionReceipt.__annotations__))
        self.assertEqual(receipt["schema"], "prims.admission.receipt/1")
        self.assertEqual(receipt["digest_profile"], canonical.CANONICAL_PROFILE)
        conn = session(self.f.store).conn
        self.assertEqual(canonical.digest("prims.admission.receipt/1", receipt),
                         conn.execute("SELECT receipt_digest FROM receipt WHERE receipt_id = ?",
                                      (receipt["receipt_id"],)).fetchone()[0])
        self.assertEqual([r["temp_id"] for r in receipt["records"]], ["tmp_measure"])
        self.assertEqual([r["rel_type"] for r in receipt["relations"]],
                         ["measured_specimen", "used_instrument"])
        operation_pk = conn.execute("SELECT operation_pk FROM receipt WHERE receipt_id = ?",
                                    (receipt["receipt_id"],)).fetchone()[0]
        record_id = receipt["records"][0]["record_id"]
        rel_ids = [r["relation_id"] for r in receipt["relations"]]
        # Receipt evidence links equal the actual persisted anchors and field evidence.
        anchored = conn.execute(
            "SELECT target_kind, ifnull(record_id, relation_id), anchor_digest "
            "FROM operation_anchor WHERE operation_pk = ?", (operation_pk,)).fetchall()
        expected_operation_links = {
            (kind, target, "$operation" if kind == "record" else "$assertion", digest)
            for kind, target, digest in anchored}
        receipt_operation_links = {
            (l["target_kind"], l["target_id"], l["path"], l["anchor_digest"])
            for l in receipt["source_links"] if l["path"] in ("$operation", "$assertion")}
        self.assertEqual(receipt_operation_links, expected_operation_links)
        field_rows = conn.execute(
            "SELECT target_kind, ifnull(record_id, relation_id), path, anchor_digest, basis, reason "
            "FROM field_evidence WHERE operation_pk = ? ORDER BY path", (operation_pk,)).fetchall()
        anchored_fields = {(k, t, p, d) for k, t, p, d, _b, _r in field_rows if d is not None}
        receipt_links = {(l["target_kind"], l["target_id"], l["path"], l["anchor_digest"])
                         for l in receipt["source_links"]}
        self.assertTrue(anchored_fields <= receipt_links)
        self.assertEqual(len(receipt["source_links"]),
                         len({(l["target_kind"], l["target_id"], l["path"]) for l in receipt["source_links"]}))
        unanchored_expected = {(k, t, p, b, r or "")
                               for k, t, p, d, b, r in field_rows if d is None and b in ("unknown", "derived")}
        unanchored_receipt = {(u["target_kind"], u["target_id"], u["path"], u["basis"], u["reason"])
                              for u in receipt["unanchored_evidence"]}
        self.assertEqual(unanchored_receipt, unanchored_expected)
        self.assertEqual(unanchored_receipt, {
            ("record", record_id, "attributes.observation", "unknown", "no observation value stated")})
        # Source-linked reads after admission expose the same evidence and anchors.
        record = self.f.get_record(actor=self.actor, domain_id=self.domain, record_id=record_id)
        self.assertEqual(set(record["evidence"]), {"attributes.occurred", "attributes.attempt_count",
                                                   "attributes.observation"})
        self.assertEqual(len(record["operation_anchors"]), 1)
        self.assertEqual(record["attributes"]["attempt_count"], 3)
        self.assertEqual(record["attributes"]["observation"]["unknown"], True)
        for relation_id in rel_ids:
            relation = self.f.get_relation(actor=self.actor, domain_id=self.domain,
                                           relation_id=relation_id)
            self.assertEqual(set(relation["evidence"]), {"$assertion"})
            self.assertEqual(len(relation["operation_anchors"]), 1)
        # Exact replay: same receipt, no new rows; changed payload conflicts; a second operation
        # for an admitted group returns the conflict without a write.
        counts_before = {t: self.count(t) for t in ("record", "relation", "field_evidence",
                                                    "operation_anchor", "group_admission", "operation")}
        replay = self.f.admit_group(request)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["receipt"], receipt)
        for table, value in counts_before.items():
            self.assertEqual(self.count(table), value, table)
        second = copy.deepcopy(request)
        second["operation"]["operation_id"] = "w3-adm-second"
        conflict = self.f.admit_group(second)
        self.assertEqual(conflict, {"code": "ADM_GROUP_ALREADY_ADMITTED",
                                    "group_id": fx.groups["g1"]["group_id"]})
        for table, value in counts_before.items():
            self.assertEqual(self.count(table), value, table)
        changed = copy.deepcopy(request)
        changed["operation"]["group_digest"] = "sha256:" + "ef" * 32
        self.assert_code("ADM_OPERATION_CONFLICT", lambda: self.f.admit_group(changed))

    def test_admission_rolls_back_the_whole_group_and_retry_succeeds(self) -> None:
        fx = self.ds10_fixture()
        decision = self.decide(fx, "g1")
        request = fixtures.admission_request(self.kit, fx, group_key="g1",
                                             approval_id=decision["approval"]["approval_id"],
                                             operation_id="w3-adm-rollback")
        tables = ("record", "relation", "field_evidence", "operation_anchor", "group_admission",
                  "operation", "receipt")
        before = {t: self.count(t) for t in tables}
        with mock.patch.object(receipts, "receipt_evidence_lists",
                               side_effect=RuntimeError("synthetic late failure")):
            with self.assertRaises(RuntimeError):
                self.f.admit_group(request)
        for table, value in before.items():
            self.assertEqual(self.count(table), value, table)
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (decision["approval"]["approval_id"],)).fetchone()[0], "active")
        self.assertEqual(conn.execute("SELECT count(*) FROM group_admission").fetchone()[0], 0)
        retry = self.f.admit_group(request)
        self.assertFalse(retry["replayed"])
        self.assertEqual(len(retry["receipt"]["records"]), 1)
        self.assertEqual(self.count("group_admission"), 1)

    def test_admission_multi_revision_pins_and_base_list(self) -> None:
        revised = fixtures.revise_record(self.kit, self.specimen, 1, "氧化镓薄膜",
                                         {"material": "Ga2O3", "note": "synthetic rev2"})
        self.assertEqual(revised, 2)
        group = fixtures.minimal_group("g1")
        for revision in (1, 2):
            group["operations"].append({
                "op": "add_relation", "rel_type": "measured_specimen",
                "subject": {"temp_id": "tmp_measure"},
                "object": {"existing_id": self.specimen, "expected_revision": revision},
                "qualifiers": {"role": "specimen", "evidence_status": "stated"},
                "field_evidence": {"$assertion": {
                    "basis": "source_anchor",
                    "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
                    "certainty": "explicit_statement", "epistemic_status": "reported"}},
                "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
            })
        fx = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"],
            candidates=[(self.specimen, 1), (self.specimen, 2)], groups=[group])
        self.assertEqual(fx.groups["g1"]["base"], {self.specimen: [1, 2]})
        batch = self.open(fx)
        grp = self.group_of(batch, "g1")
        self.assertEqual(grp["base"], {self.specimen: [1, 2]})
        self.assertEqual(grp["pins"], [{"object_id": self.specimen, "revision": 1},
                                       {"object_id": self.specimen, "revision": 2}])
        decision = self.decide(fx, "g1", batch=batch)
        out = self.admit(fx, "g1", decision["approval"]["approval_id"])
        self.assertEqual(len(out["receipt"]["records"]), 1)
        self.assertEqual(len(out["receipt"]["relations"]), 2)
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT count(*) FROM group_pin WHERE group_id = ? "
                                      "AND proposal_revision = 1",
                                      (fx.groups["g1"]["group_id"],)).fetchone()[0], 2)
        self.assertEqual(conn.execute("SELECT count(*) FROM approval_pin WHERE approval_id = ?",
                                      (decision["approval"]["approval_id"],)).fetchone()[0], 2)
        revisions = []
        for rel in out["receipt"]["relations"]:
            view = self.f.get_relation(actor=self.actor, domain_id=self.domain,
                                       relation_id=rel["relation_id"])
            revisions.append(view["object"]["revision"])
        self.assertEqual(sorted(revisions), [1, 2])

    def test_group_operations_resolve_temp_ids_created_later_in_the_group(self) -> None:
        group = fixtures.ds10_group("g1", specimen_id=self.specimen, specimen_revision=1,
                                    instrument_id=self.instrument, instrument_revision=1)
        create = next(op for op in group["operations"] if op["op"] == "create_object")
        relations = [op for op in group["operations"] if op["op"] == "add_relation"]
        group["operations"] = [relations[0], create, relations[1]]
        fx = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"],
            candidates=[(self.specimen, 1), (self.instrument, 1)], groups=[group])
        decision = self.decide(fx, "g1")
        out = self.admit(fx, "g1", decision["approval"]["approval_id"])
        record_id = out["receipt"]["records"][0]["record_id"]
        first = self.f.get_relation(actor=self.actor, domain_id=self.domain,
                                    relation_id=out["receipt"]["relations"][0]["relation_id"])
        self.assertEqual(first["subject"], {"record_id": record_id, "mode": "pinned",
                                            "revision": 1})
        self.assertEqual(first["object"], {"record_id": self.specimen, "mode": "pinned",
                                           "revision": 1})

    def test_authority_revocation_and_replay_recheck(self) -> None:
        reviewer = self.new_actor("Synthetic Reviewer")
        admitter = self.new_actor("Synthetic Admitter")
        for capability in ("read", "review"):
            self.grant(reviewer, capability)
        for capability in ("read", "admit"):
            self.grant(admitter, capability)
        fx = self.ds10_fixture()
        batch = self.open(fx, actor=reviewer)
        self.assertEqual(len(batch["groups"]), 1)
        decision = self.decide(fx, "g1", actor=reviewer, batch=batch)
        # Revoking the approver's current review authority blocks admission without effects.
        self.revoke(reviewer, "review")
        request = fixtures.admission_request(self.kit, fx, group_key="g1",
                                             approval_id=decision["approval"]["approval_id"],
                                             operation_id="w3-adm-auth")
        request["operation"]["scope"]["actor"] = admitter
        self.assert_code("AUTH_NOT_FOUND_OR_DENIED", lambda: self.f.admit_group(request))
        self.assertEqual(self.count("group_admission"), 0)
        self.grant(reviewer, "review")
        admitted = self.f.admit_group(request)
        self.assertFalse(admitted["replayed"])
        # Replay rechecks current authority: revoking admit or read denies it.
        self.revoke(admitter, "admit")
        self.assert_code("AUTH_NOT_FOUND_OR_DENIED", lambda: self.f.admit_group(request))
        self.grant(admitter, "admit")
        self.revoke(admitter, "read")
        self.assert_code("AUTH_NOT_FOUND_OR_DENIED", lambda: self.f.admit_group(request))
        self.grant(admitter, "read")
        replay = self.f.admit_group(request)
        self.assertTrue(replay["replayed"])
        self.assertEqual(replay["receipt"], admitted["receipt"])
        # Reviewer revocation removes review access but preserves the historical receipt.
        self.revoke(reviewer, "review")
        self.assert_code("AUTH_NOT_FOUND_OR_DENIED", lambda: self.open(fx, actor=reviewer))
        self.assertTrue(replay["receipt"]["records"])

    def test_historical_receipt_digest_and_profile_are_preserved(self) -> None:
        receipt = load_fixture("ds10/receipt.json")
        self.assertEqual(canonical.digest("prims.admission.receipt/1", receipt),
                         "sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9")
        profile = schema.RECEIPT_PROFILES["admission"]
        self.assertEqual((profile.schema, profile.digest_domain, profile.wire),
                         ("prims.admission.receipt/1", "prims.admission.receipt/1", True))
        self.assertEqual(schema.schema_digest(),
                         "sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d")
        self.assertEqual(facade_mod.INTERFACE_REVISION, "wp01-i1/7")
        self.assertEqual(operations.OPERATION_CONTRACTS["admission"].payload_domain,
                         "prims.admission.operation/1")
        self.assertEqual(set(receipt), set(C.AdmissionReceipt.__annotations__))


class EditAndReliabilityTests(WP03Case):
    def test_unresolved_confirmation_through_legal_new_revision(self) -> None:
        group = fixtures.minimal_group("g1")
        unresolved = [{"mention": "光谱仪A", "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                       "reason": "exact candidate pending human confirmation",
                       "candidate_ids": [self.instrument]}]
        fx = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"], candidates=[(self.instrument, 1)],
            groups=[group], unresolved=unresolved)
        batch = self.open(fx)
        self.assertEqual(batch["unresolved"], unresolved)
        self.assertEqual(self.group_of(batch, "g1")["pins"], [])
        new_group = fixtures.confirmation_group(
            "g1", specimen_id=self.specimen, specimen_revision=1,
            instrument_id=self.instrument, instrument_revision=1)
        edit = self.f.edit_group({
            "operation_id": fixtures._opid("w3-edit"), "actor": self.actor, "domain_id": self.domain,
            "proposal_id": fx.proposal_id, "proposal_revision": 1,
            "group_id": fx.groups["g1"]["group_id"], "new_group": new_group,
        })
        self.assertEqual(edit["proposal_revision"], 2)
        after = self.open(fx)
        # Confirmation is only a new review revision; unresolved presentation is preserved.
        self.assertEqual(after["unresolved"], unresolved)
        self.assertEqual(self.group_of(after, "g1")["pins"],
                         [{"object_id": self.instrument, "revision": 1}])
        self.assertEqual(self.group_of(after, "g1")["group"], new_group)
        # A re-key or trusted-id injection is refused, never repaired.
        self.assert_code("GROUP_IDENTITY_MISMATCH", lambda: self.f.edit_group({
            "operation_id": fixtures._opid("w3-rekey"), "actor": self.actor, "domain_id": self.domain,
            "proposal_id": fx.proposal_id, "proposal_revision": 2,
            "group_id": fx.groups["g1"]["group_id"],
            "new_group": dict(new_group, group_key="g_rekeyed"),
        }))
        bad = copy.deepcopy(new_group)
        bad["group_id"] = fx.groups["g1"]["group_id"]
        self.assert_code("GROUP_IDENTITY_MISMATCH", lambda: self.f.edit_group({
            "operation_id": fixtures._opid("w3-gid"), "actor": self.actor, "domain_id": self.domain,
            "proposal_id": fx.proposal_id, "proposal_revision": 2,
            "group_id": fx.groups["g1"]["group_id"], "new_group": bad,
        }))
        decision = self.decide(fx, "g1", batch=after)
        out = self.admit(fx, "g1", decision["approval"]["approval_id"],
                         revision=after["proposal_revision"],
                         digest=self.group_of(after, "g1")["group_digest"])
        relation = self.f.get_relation(actor=self.actor, domain_id=self.domain,
                                       relation_id=out["receipt"]["relations"][0]["relation_id"])
        self.assertEqual(relation["object"], {"record_id": self.instrument, "mode": "pinned",
                                              "revision": 1})

    def test_dependency_closure_and_reference_failures_leave_no_revision(self) -> None:
        fx = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"], candidates=[], groups=[fixtures.minimal_group("g1")])
        base = fixtures.minimal_group("g1")

        def edit_with(new_group):
            return self.f.edit_group({
                "operation_id": fixtures._opid("w3-edit"), "actor": self.actor,
                "domain_id": self.domain, "proposal_id": fx.proposal_id, "proposal_revision": 1,
                "group_id": fx.groups["g1"]["group_id"], "new_group": new_group,
            })

        missing_temp = copy.deepcopy(base)
        missing_temp["operations"].append({
            "op": "add_relation", "rel_type": "measured_specimen",
            "subject": {"temp_id": "ghost"}, "object": {"existing_id": self.specimen,
                                                        "expected_revision": 1},
            "qualifiers": {"role": "specimen", "evidence_status": "stated"},
            "field_evidence": {"$assertion": {
                "basis": "source_anchor",
                "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
                "certainty": "explicit_statement", "epistemic_status": "reported"}},
            "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
        })
        self.assert_code("GROUP_SEMANTIC", lambda: edit_with(missing_temp))
        undisclosed = copy.deepcopy(base)
        undisclosed["operations"].append({
            "op": "add_relation", "rel_type": "measured_specimen",
            "subject": {"temp_id": "tmp_measure"},
            "object": {"existing_id": self.specimen, "expected_revision": 1},
            "qualifiers": {"role": "specimen", "evidence_status": "stated"},
            "field_evidence": {"$assertion": {
                "basis": "source_anchor",
                "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
                "certainty": "explicit_statement", "epistemic_status": "reported"}},
            "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
        })
        self.assert_code("GROUP_REF_UNAVAILABLE", lambda: edit_with(undisclosed))
        logical = copy.deepcopy(undisclosed)
        logical["operations"][-1]["object"] = {"existing_id": self.specimen}
        self.assert_code("GROUP_SEMANTIC", lambda: edit_with(logical))
        self.assertEqual(session(self.f.store).conn.execute(
            "SELECT current_revision FROM proposal WHERE proposal_id = ?",
            (fx.proposal_id,)).fetchone()[0], 1)
        self.assertEqual(self.count("proposal_revision"), 1)


class F1DiagnosticInheritanceTests(WP03Case):
    REVIEW_CODE = [{"class": "review", "code": "GROUP_DUPLICATE_CANDIDATE", "path": "operations.0"}]
    BLOCK_CODE = [{"class": "block", "code": "GROUP_SEMANTIC", "path": "operations.0"}]

    def stored_state(self, group_id, revision):
        row = session(self.f.store).conn.execute(
            "SELECT validation_status, codes FROM group_state WHERE group_id = ? "
            "AND proposal_revision = ?", (group_id, revision)).fetchone()
        return row[0], canonical.strict_loads(row[1].encode("utf-8"))

    def edit(self, fx, group_id, revision, new_group, op_id=None):
        return self.f.edit_group({
            "operation_id": op_id or fixtures._opid("w3-edit"), "actor": self.actor,
            "domain_id": self.domain, "proposal_id": fx.proposal_id,
            "proposal_revision": revision, "group_id": group_id, "new_group": new_group,
        })

    def test_summary_only_edit_preserves_review_code_and_requires_fresh_ack(self) -> None:
        fx = self.ds10_fixture(review_codes={"g1": self.REVIEW_CODE})
        batch = self.open(fx)
        grp = self.group_of(batch, "g1")
        initial = self.decide(fx, "g1", acknowledged=grp["codes"], batch=batch)
        new_group = copy.deepcopy(grp["group"])
        new_group["summary"] = "summary-only edit"
        edit = self.edit(fx, grp["group_id"], 1, new_group)
        self.assertEqual(edit["proposal_revision"], 2)
        self.assertEqual(edit["invalidated_approvals"], 1)
        after = self.open(fx)
        grp2 = self.group_of(after, "g1")
        self.assertEqual(grp2["codes"], grp["codes"])
        self.assertEqual(grp2["group_state"], "pending_review")
        self.assertNotEqual(grp2["group_digest"], grp["group_digest"])
        self.assert_code("APPR_DIGEST_MISMATCH",
                         lambda: self.decide(fx, "g1", acknowledged=[], batch=after))
        ack = self.decide(fx, "g1", acknowledged=grp2["codes"], batch=after)
        self.assertEqual(ack["group_state"], "approved")
        self.assertEqual((ack["approval"]["proposal_revision"], ack["approval"]["review_generation"]),
                         (2, 1))
        self.assertEqual(ack["approval"]["group_digest"], grp2["group_digest"])
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (initial["approval"]["approval_id"],)).fetchone()[0],
                         "invalidated")
        out = self.admit(fx, "g1", ack["approval"]["approval_id"], revision=2,
                         digest=grp2["group_digest"])
        self.assertEqual(len(out["receipt"]["records"]), 1)

    def test_blocked_summary_only_edit_preserves_blocking_and_cannot_be_admitted(self) -> None:
        group = fixtures.ds10_group("g1", specimen_id=self.specimen, specimen_revision=1,
                                    instrument_id=self.instrument, instrument_revision=1)
        fx = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"],
            candidates=[(self.specimen, 1), (self.instrument, 1)], groups=[group],
            blocked_codes={"g1": self.BLOCK_CODE})
        before = self.open(fx)
        grp = self.group_of(before, "g1")
        self.assertEqual(grp["group_state"], "blocked")
        self.assertEqual(self.stored_state(grp["group_id"], 1), ("blocked", self.BLOCK_CODE))
        new_group = copy.deepcopy(grp["group"])
        new_group["summary"] = "summary-only edit of a blocked group"
        edit = self.edit(fx, grp["group_id"], 1, new_group)
        self.assertEqual(edit["proposal_revision"], 2)
        after = self.open(fx)
        grp2 = self.group_of(after, "g1")
        self.assertEqual(grp2["group_state"], "blocked")
        self.assertEqual(self.stored_state(grp2["group_id"], 2), ("blocked", self.BLOCK_CODE))
        self.assert_code("GROUP_SEMANTIC", lambda: self.decide(fx, "g1", acknowledged=[], batch=after))
        self.assertEqual(self.count("approval"), 0)
        self.assertEqual(self.count("group_admission"), 0)

    def test_material_edit_of_diagnosed_group_fails_closed_without_effect(self) -> None:
        fx = self.ds10_fixture(review_codes={"g1": self.REVIEW_CODE})
        batch = self.open(fx)
        grp = self.group_of(batch, "g1")
        initial = self.decide(fx, "g1", acknowledged=grp["codes"], batch=batch)
        material = fixtures.minimal_group("g1")
        error = self.assert_code("GROUP_SEMANTIC",
                                 lambda: self.edit(fx, grp["group_id"], 1, material))
        self.assertEqual(error.detail.get("path"), "diagnostic_revalidation_unavailable")
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT current_revision FROM proposal WHERE proposal_id = ?",
                                      (fx.proposal_id,)).fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (initial["approval"]["approval_id"],)).fetchone()[0], "active")
        self.assertEqual(conn.execute("SELECT count(*) FROM proposal_revision WHERE proposal_id = ?",
                                      (fx.proposal_id,)).fetchone()[0], 1)
        # A blocked diagnosed group also refuses material edits conservatively.
        blocked_group = fixtures.ds10_group(
            "g1", specimen_id=self.specimen, specimen_revision=1,
            instrument_id=self.instrument, instrument_revision=1)
        blocked = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"],
            candidates=[(self.specimen, 1), (self.instrument, 1)],
            groups=[blocked_group], blocked_codes={"g1": self.BLOCK_CODE})
        blocked_batch = self.open(blocked)
        b_grp = self.group_of(blocked_batch, "g1")
        error = self.assert_code("GROUP_SEMANTIC",
                                 lambda: self.edit(blocked, b_grp["group_id"], 1,
                                                   fixtures.minimal_group("g1")))
        self.assertEqual(error.detail.get("path"), "diagnostic_revalidation_unavailable")
        self.assertEqual(self.open(blocked)["groups"][0]["group_state"], "blocked")
        # A nonmaterial retry after the rejected material edit remains lawful and preserves codes.
        retry_group = copy.deepcopy(grp["group"])
        retry_group["summary"] = "summary retry after failed material edit"
        retry = self.edit(fx, grp["group_id"], 1, retry_group)
        self.assertEqual(retry["proposal_revision"], 2)
        self.assertEqual(self.group_of(self.open(fx), "g1")["codes"], grp["codes"])

    def test_clean_group_material_edit_remains_lawful_and_preserves_sibling_block(self) -> None:
        g1 = fixtures.ds10_group("g1", specimen_id=self.specimen, specimen_revision=1,
                                 instrument_id=self.instrument, instrument_revision=1)
        g2 = fixtures.ds10_group("g2", specimen_id=self.specimen, specimen_revision=1,
                                 instrument_id=self.instrument, instrument_revision=1)
        fx = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"],
            candidates=[(self.specimen, 1), (self.instrument, 1)], groups=[g1, g2],
            blocked_codes={"g2": self.BLOCK_CODE})
        before = self.open(fx)
        g1_before = self.group_of(before, "g1")
        g2_before = self.group_of(before, "g2")
        edit = self.edit(fx, g1_before["group_id"], 1, fixtures.minimal_group("g1"))
        self.assertEqual(edit["proposal_revision"], 2)
        after = self.open(fx)
        g1_after = self.group_of(after, "g1")
        g2_after = self.group_of(after, "g2")
        self.assertEqual(g1_after["group_state"], "pending_review")
        self.assertEqual(g1_after["codes"], [])
        self.assertEqual(g2_after["group_state"], "blocked")
        self.assertEqual(g2_after["pins"], g2_before["pins"])
        self.assertEqual(g2_after["base"], g2_before["base"])
        self.assertEqual(self.stored_state(g2_after["group_id"], 2), ("blocked", self.BLOCK_CODE))

    def test_sibling_review_diagnostics_survive_other_group_summary_edit_and_replay(self) -> None:
        g1 = fixtures.ds10_group("g1", specimen_id=self.specimen, specimen_revision=1,
                                 instrument_id=self.instrument, instrument_revision=1)
        g2 = fixtures.ds10_group("g2", specimen_id=self.specimen, specimen_revision=1,
                                 instrument_id=self.instrument, instrument_revision=1)
        fx = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"],
            candidates=[(self.specimen, 1), (self.instrument, 1)], groups=[g1, g2],
            review_codes={"g1": self.REVIEW_CODE})
        batch = self.open(fx)
        grp1 = self.group_of(batch, "g1")
        grp2 = self.group_of(batch, "g2")
        initial = self.decide(fx, "g1", acknowledged=grp1["codes"], batch=batch)
        new_group = copy.deepcopy(grp2["group"])
        new_group["summary"] = "sibling summary-only edit"
        op_id = fixtures._opid("w3-sibling-edit")
        edit = self.edit(fx, grp2["group_id"], 1, new_group, op_id=op_id)
        self.assertEqual((edit["proposal_revision"], edit["invalidated_approvals"]), (2, 1))
        after = self.open(fx)
        self.assertEqual(self.group_of(after, "g1")["codes"], grp1["codes"])
        self.assertEqual(self.group_of(after, "g1")["group_state"], "pending_review")
        conn = session(self.f.store).conn
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (initial["approval"]["approval_id"],)).fetchone()[0],
                         "invalidated")
        replay = self.edit(fx, grp2["group_id"], 1, new_group, op_id=op_id)
        self.assertTrue(replay["replayed"])
        self.assertEqual((replay["proposal_revision"], replay["invalidated_approvals"]), (2, 1))
        self.assertEqual(conn.execute("SELECT count(*) FROM proposal_revision WHERE proposal_id = ?",
                                      (fx.proposal_id,)).fetchone()[0], 2)


class FailClosedTests(WP03Case):
    def _seed_and_check(self, fx, key, expected_path):
        approval_id = fixtures.seed_approval(self.kit, fx, group_key=key)
        batch = self.open(fx)
        grp = self.group_of(batch, key)
        error = self.assert_code("GROUP_SEMANTIC", lambda: self.decide(
            fx, key, acknowledged=grp["codes"], batch=batch))
        self.assertEqual(error.detail.get("path"), expected_path)
        before = {t: self.count(t) for t in ("record", "relation", "field_evidence",
                                             "operation_anchor", "group_admission")}
        error = self.assert_code("GROUP_SEMANTIC", lambda: self.admit(
            fx, key, approval_id, operation_id=fixtures._opid("w3-adm-hostile")))
        self.assertEqual(error.detail.get("path"), expected_path)
        for table, value in before.items():
            self.assertEqual(self.count(table), value, table)
        self.assertEqual(session(self.f.store).conn.execute(
            "SELECT approval_status FROM approval WHERE approval_id = ?", (approval_id,)).fetchone()[0],
            "active")

    def test_fail_closed_interval_and_actual_use_validation(self) -> None:
        catalog = json.loads((PRODUCT_ROOT / "fixtures/review/catalog_review_l1.json").read_text("utf-8"))
        fixtures.install_catalog(self.kit, catalog, op_id="w3-cat-interval")
        version = catalog["version"]
        # A lawful proposal under the custom catalog can be edited to an interval group,
        # and the edit fails closed without creating a revision.
        lawful = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"], candidates=[(self.instrument, 1)],
            groups=[fixtures.minimal_group("g1")], catalog_version=version)
        interval_edit = fixtures.interval_group(instrument_id=self.instrument,
                                                instrument_revision=1)
        interval_edit["group_key"] = "g1"
        self.assert_code("GROUP_SEMANTIC", lambda: self.f.edit_group({
            "operation_id": fixtures._opid("w3-edit-iv"), "actor": self.actor,
            "domain_id": self.domain, "proposal_id": lawful.proposal_id, "proposal_revision": 1,
            "group_id": lawful.groups["g1"]["group_id"],
            "new_group": interval_edit,
        }))
        self.assertEqual(session(self.f.store).conn.execute(
            "SELECT current_revision FROM proposal WHERE proposal_id = ?",
            (lawful.proposal_id,)).fetchone()[0], 1)
        # A hostile persisted interval group with a schema-lawful seeded approval is still
        # refused by both approval and admission.
        hostile = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"], candidates=[(self.instrument, 1)],
            groups=[fixtures.interval_group(instrument_id=self.instrument,
                                            instrument_revision=1)],
            hostile=True, catalog_version=version)
        self.assertEqual(hostile.groups["iv"]["base"], {self.instrument: 1})
        self._seed_and_check(hostile, "iv", C.INTERVAL_CHECKS_UNAVAILABLE)

    def test_fail_closed_pending_and_missing_catalog_rule(self) -> None:
        hostile = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"], candidates=[(self.specimen, 1)],
            groups=[fixtures.pending_group(specimen_id=self.specimen, specimen_revision=1)],
            hostile=True)
        self._seed_and_check(hostile, "pend", "operations[1].qualifiers")
        missing = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"], candidates=[],
            groups=[fixtures.missing_catalog_group()], hostile=True)
        self._seed_and_check(missing, "ms", "operations[0].type")
        # A lawful proposal edited to a missing catalog rule also fails closed, with no revision.
        lawful = fixtures.commit_proposal(
            self.kit, source_id=self.source["source_id"], candidates=[],
            groups=[fixtures.minimal_group("g1")])
        missing_edit = fixtures.missing_catalog_group()
        missing_edit["group_key"] = "g1"
        self.assert_code("GROUP_SEMANTIC", lambda: self.f.edit_group({
            "operation_id": fixtures._opid("w3-edit-ms"), "actor": self.actor,
            "domain_id": self.domain, "proposal_id": lawful.proposal_id, "proposal_revision": 1,
            "group_id": lawful.groups["g1"]["group_id"],
            "new_group": missing_edit,
        }))
        self.assertEqual(session(self.f.store).conn.execute(
            "SELECT current_revision FROM proposal WHERE proposal_id = ?",
            (lawful.proposal_id,)).fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
