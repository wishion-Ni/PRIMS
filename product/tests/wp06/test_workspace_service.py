"""WP06 service-integration tests against actual synthetic DEV stores."""

from __future__ import annotations

import copy
import json
import unittest
from contextlib import contextmanager
from prims.core.errors import PrimsError
from prims.service.facade import PrimsFacade
from prims.ui.common.errors import WorkspaceError
from prims.ui.common.feedback import TARGET_KINDS
from prims.ui.common.service import WorkspaceService
from tests.support.storekit import session, synthetic_store
from tests.wp02.wp02_support.l1kit import SOURCE_TEXT
from tests.wp06.scenario_driver import SCENARIO_ID, SyntheticScenarioDriver

CAP_TIME = "2026-12-11T09:30:00+09:00"


def _add_candidates(facade, owner: str, domain: str) -> None:
    facade.create_record({
        "operation_id": "wp06-test-specimen", "actor": owner, "domain_id": domain,
        "catalog_version": "prims.catalog/1", "type": "specimen",
        "label": "Specimen BETA", "attributes": {}})
    facade.create_record({
        "operation_id": "wp06-test-instrument", "actor": owner, "domain_id": domain,
        "catalog_version": "prims.catalog/1", "type": "instrument",
        "label": "Instrument ALPHA", "attributes": {}})


@contextmanager
def workspace(label: str = "wp06-service"):
    with synthetic_store(label, catalog=True) as kit:
        _add_candidates(kit.facade, kit.actor, kit.domain)
        service = WorkspaceService(
            kit.facade, kit.actor, kit.domain,
            scenario_driver=SyntheticScenarioDriver())
        try:
            yield kit, service
        finally:
            try:
                service.close()
            except Exception:
                pass
            kit.facade = None


def _fixture(service: WorkspaceService, prefix: str = "scenario"):
    service.capture_note(SOURCE_TEXT, operation_id=prefix + "-capture", captured_at=CAP_TIME)
    snapshot = service.request_fixture_proposal(SCENARIO_ID)
    return snapshot


def _groups(snapshot: dict) -> dict:
    batch = (snapshot.get("review") or {}).get("batch") or {}
    return {g.get("group_key"): g for g in batch.get("groups", [])}


def _counts(kit) -> dict:
    connector = session(kit.facade.store).conn
    result = {}
    for table in ("source_capture", "record", "relation", "field_evidence",
                  "operation_anchor", "group_state", "proposal", "proposal_revision",
                  "approval", "group_admission"):
        result[table] = connector.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
    return result


class StreamServiceTests(unittest.TestCase):
    def test_capture_exact_unicode_multiline_duplicate_search_and_recovery(self):
        with workspace("wp06-stream") as (_kit, service):
            initial = len(service.snapshot()["sources"])
            text = "  测量氧化镓薄膜 ALPHA\n第二行\t结尾  "
            snapshot = service.capture_note(
                text, operation_id="wp06-cap-1", captured_at=CAP_TIME)
            receipt = snapshot["last_capture"]["receipt"]
            self.assertEqual(receipt["outcome"], "committed")
            self.assertEqual(snapshot["current_source"]["text"], text)
            self.assertEqual(snapshot["current_source"]["revision"], 1)
            self.assertEqual(snapshot["current_source"]["source_id"], receipt["source_id"])
            first_id = receipt["source_id"]
            listed = service.refresh_sources()
            self.assertEqual(len(listed["sources"]), initial + 1)
            found = service.search_sources("氧化镓", limit=20)
            search = found["source_search"]
            self.assertIn("coverage", search)
            self.assertIn("truncated", search)
            self.assertTrue(any(item.get("source_id") == first_id
                                for item in search.get("items", [])), search)

            second = service.capture_note(
                text, operation_id="wp06-cap-2", captured_at=CAP_TIME)
            self.assertNotEqual(second["last_capture"]["receipt"]["source_id"], first_id)
            self.assertEqual(second["last_capture"]["receipt"]["revision"], 1)
            listed = service.refresh_sources()
            self.assertEqual(len(listed["sources"]), initial + 2)
            self.assertEqual(listed["current_source"]["text"], text)

            whitespace = " \t\n "
            service.capture_note(whitespace, operation_id="wp06-cap-ws",
                                 captured_at=CAP_TIME)
            self.assertEqual(service.open_source(
                service.snapshot()["current_source"]["source_id"], 1)["current_source"]["text"],
                whitespace)

            before = len(service.snapshot()["sources"])
            recovered = service.capture_note(
                text, operation_id="wp06-cap-1", captured_at=CAP_TIME,
                retry_existing=True)
            self.assertTrue(recovered["last_capture"].get("recovered"))
            self.assertEqual(recovered["last_capture"]["receipt"]["source_id"], first_id)
            self.assertEqual(len(recovered["sources"]), before)

    def test_empty_capture_refused_without_source_and_same_identity_retry_is_safe(self):
        with workspace("wp06-empty") as (kit, service):
            before = _counts(kit)["source_capture"]
            with self.assertRaises(PrimsError):
                service.capture_note("", operation_id="wp06-empty-op")
            self.assertEqual(_counts(kit)["source_capture"], before)
            with self.assertRaises(PrimsError):
                service.capture_note("", operation_id="wp06-empty-op",
                                     retry_existing=True)
            self.assertEqual(_counts(kit)["source_capture"], before)

    def test_fixture_requires_exact_supported_note_and_creates_real_proposal(self):
        with workspace("wp06-fixture") as (_kit, service):
            service.capture_note("My own arbitrary note", operation_id="wp06-own-1",
                                 captured_at=CAP_TIME)
            with self.assertRaises(WorkspaceError) as cm:
                service.request_fixture_proposal(SCENARIO_ID)
            self.assertEqual(cm.exception.code, "UI_UNSUPPORTED_SCENARIO")
            self.assertIsNone(service.snapshot().get("fixture"))
            snapshot = _fixture(service, "wp06-fixture")
            validation = snapshot["fixture"]["validation"]
            self.assertEqual(validation["outcome"], "proposal_committed")
            self.assertEqual(validation["validation_state"], "partially_blocked")
            self.assertTrue(snapshot["fixture"]["synthetic_fixture"])
            self.assertEqual(snapshot["review"]["label"],
                             "SYNTHETIC FIXTURE PROPOSAL — DEV ONLY")
            groups = _groups(snapshot)
            self.assertEqual(groups["g1"]["group_state"], "pending_review")
            self.assertEqual(groups["g2"]["group_state"], "blocked")
            self.assertEqual(groups["g3"]["group_state"], "pending_review")
            self.assertEqual(groups["g3"]["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])
            self.assertEqual(snapshot["review"]["source"]["text"], SOURCE_TEXT)
            self.assertEqual(snapshot["review"]["batch"]["unresolved"][0]["mention"], "noisy")
            self.assertIn("group", groups["g1"])
            self.assertTrue(groups["g1"]["pins"])
            self.assertTrue(groups["g1"]["base"])
            self.assertIn("operations", groups["g1"]["group"])


class ReviewServiceTests(unittest.TestCase):
    def test_edit_invalidates_all_approvals_then_defer_reject_reopen(self):
        with workspace("wp06-review") as (_kit, service):
            _fixture(service, "wp06-review")
            groups = _groups(service.snapshot())
            g1, g3 = groups["g1"], groups["g3"]
            service.approve_group(g1["group_id"], [], operation_id="wp06-appr-g1")
            with self.assertRaises(PrimsError) as cm:
                service.approve_group(g3["group_id"], [], operation_id="wp06-appr-g3-bad")
            self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")
            service.approve_group(g3["group_id"], g3["codes"], operation_id="wp06-appr-g3")
            self.assertEqual(len(service.snapshot()["approval_ids"]), 2)

            edited = copy.deepcopy(g1["group"])
            edited["summary"] = "Owner summary edit"
            snapshot = service.edit_group(g1["group_id"], edited, operation_id="wp06-edit-1")
            action = snapshot["last_action"]["result"]
            self.assertEqual(action["proposal_revision"], 2)
            self.assertEqual(action["invalidated_approvals"], 2)
            self.assertEqual(snapshot["approval_ids"], {})
            states = {k: v["group_state"] for k, v in _groups(snapshot).items()}
            self.assertEqual(states, {"g1": "pending_review", "g2": "blocked",
                                      "g3": "pending_review"})

            g3_now = _groups(snapshot)["g3"]
            material = copy.deepcopy(g3_now["group"])
            material["operations"][0]["label"] = "material change on diagnosed group"
            with self.assertRaises(PrimsError) as cm:
                service.edit_group(g3_now["group_id"], material, operation_id="wp06-material")
            self.assertEqual(cm.exception.code, "GROUP_SEMANTIC")
            self.assertEqual(cm.exception.detail.get("path"), "diagnostic_revalidation_unavailable")
            self.assertEqual(service.snapshot()["review"]["batch"]["proposal_revision"], 2)

            g1_now = _groups(service.snapshot())["g1"]
            deferred = service.defer_group(g1_now["group_id"], [], operation_id="wp06-defer")
            self.assertEqual(_groups(deferred)["g1"]["group_state"], "deferred")

            rejected = service.reject_group(g3_now["group_id"], "Owner rejects for demo",
                                            operation_id="wp06-reject")
            self.assertEqual(_groups(rejected)["g3"]["group_state"], "rejected")
            with self.assertRaises(PrimsError) as cm:
                service.approve_group(g3_now["group_id"], g3_now["codes"],
                                      operation_id="wp06-approve-locked")
            self.assertEqual(cm.exception.code, "GROUP_REJECTED_LOCKED")
            reopened = service.reopen_group(g3_now["group_id"], "Owner reopens for demo",
                                            operation_id="wp06-reopen")
            self.assertEqual(_groups(reopened)["g3"]["group_state"], "pending_review")
            self.assertGreater(_groups(reopened)["g3"]["review_generation"], 1)

    def test_explicit_approval_admission_stale_reload_and_explore_reads(self):
        with workspace("wp06-admit") as (kit, service):
            _fixture(service, "wp06-admit")
            groups = _groups(service.snapshot())
            g1, g3 = groups["g1"], groups["g3"]
            with self.assertRaises(WorkspaceError):
                service.admit_group(g1["group_id"], operation_id="wp06-admit-no-approval")
            service.approve_group(g1["group_id"], [], operation_id="wp06-approve")
            snap = service.snapshot()
            self.assertEqual(_groups(snap)["g1"]["group_state"], "approved")
            self.assertIsNone(snap.get("last_admission"))
            self.assertEqual(snap["known_records"], [])

            # Advance the proposal through the public facade behind the service's
            # loaded revision; the service must reload after the stale refusal.
            facade = kit.facade
            external = copy.deepcopy(g3["group"])
            external["summary"] = "external revision advance"
            facade.edit_group({
                "operation_id": "wp06-external-edit", "actor": kit.actor,
                "domain_id": kit.domain, "proposal_id": snap["review"]["batch"]["proposal_id"],
                "proposal_revision": snap["review"]["batch"]["proposal_revision"],
                "group_id": g3["group_id"], "new_group": external})
            with self.assertRaises(PrimsError) as cm:
                service.approve_group(g1["group_id"], [], operation_id="wp06-stale-approve")
            self.assertEqual(cm.exception.code, "REV_STALE_GROUP")
            stale = service.snapshot()
            self.assertEqual(stale["review"]["batch"]["proposal_revision"], 2)
            self.assertEqual(_groups(stale)["g1"]["group_state"], "pending_review")
            self.assertEqual(stale["approval_ids"], {})

            service.approve_group(g1["group_id"], [], operation_id="wp06-reapprove")
            admitted = service.admit_group(g1["group_id"], operation_id="wp06-admit")
            receipt = admitted["last_admission"]["receipt"]
            self.assertEqual(receipt["schema"], "prims.admission.receipt/1")
            self.assertTrue(receipt["records"])
            self.assertTrue(receipt["relations"])
            self.assertEqual(admitted["known_records"][0]["record_id"],
                             receipt["records"][0]["record_id"])
            self.assertEqual(len(admitted["known_relations"]), len(receipt["relations"]))
            self.assertEqual(_groups(admitted)["g1"]["group_state"], "admitted")

            record_id = receipt["records"][0]["record_id"]
            record = service.open_record(record_id)
            self.assertEqual(record["selected_record"]["type"], "measurement_event")
            self.assertTrue(record["selected_record"]["evidence"])
            self.assertTrue(record["selected_record"]["operation_anchors"])
            self.assertEqual(record["record_revisions"][0]["revision"], 1)
            relation_id = receipt["relations"][0]["relation_id"]
            relation = service.open_relation(relation_id)
            self.assertEqual(relation["selected_relation"]["rel_type"], "measured_specimen")
            self.assertIn("$assertion", relation["selected_relation"]["evidence"])
            evidence = relation["selected_relation"]["evidence"]["$assertion"]
            source_ref = evidence["source"]
            source = service.open_source(source_ref["source_id"], source_ref["revision"])
            self.assertEqual(source["current_source"]["text"], SOURCE_TEXT)
            candidates = service.find_candidates("Specimen BETA")
            self.assertIn("coverage", candidates["candidate_search"])
            self.assertIn("truncated", candidates["candidate_search"])
            self.assertTrue(any(item.get("type") == "specimen"
                                for item in candidates["candidate_search"]["items"]))

    def test_feedback_is_session_only_and_causes_no_scientific_writes(self):
        with workspace("wp06-feedback") as (kit, service):
            before = _counts(kit)
            service.add_feedback_comment(
                "attribute_or_field", "g1.operations[0].label",
                "Please clarify the scientific label and its anchor.")
            service.add_feedback_comment(
                "source_evidence", "g1.operations[0].anchor", "Is this the exact source span?")
            for kind in TARGET_KINDS:
                service.add_feedback_comment(
                    kind, f"reference-{kind}", f"Free-form synthetic comment for {kind}.")
            snapshot = service.simulate_feedback()
            kinds = [r["kind"] for r in snapshot["feedback"]["responses"]]
            self.assertEqual(kinds, [
                "explanation", "clarifying_question", "alternative_representations",
                "candidate_correction", "continued_discussion"])
            for response in snapshot["feedback"]["responses"]:
                self.assertTrue(response["simulated"])
                self.assertFalse(response["applied"])
                self.assertIn("SIMULATED", response["disclosure"])
            self.assertEqual(len(snapshot["feedback"]["comments"]), 2 + len(TARGET_KINDS))
            self.assertEqual(before, _counts(kit))
            with self.assertRaises(WorkspaceError):
                service.add_feedback_comment("proposal", "", "   ")


class RestartServiceTests(unittest.TestCase):
    def test_restart_retrieves_source_and_clears_session_feedback(self):
        with synthetic_store("wp06-restart-session", catalog=True) as kit:
            _add_candidates(kit.facade, kit.actor, kit.domain)
            service1 = WorkspaceService(
                kit.facade, kit.actor, kit.domain,
                scenario_driver=SyntheticScenarioDriver())
            text = "持久化测试\nsecond line"
            service1.capture_note(text, operation_id="wp06-restart-cap",
                                  captured_at=CAP_TIME)
            service1.add_feedback_comment("proposal", "", "session only")
            source_id = service1.snapshot()["current_source"]["source_id"]
            service1.close()
            kit.facade = None
            facade2 = PrimsFacade.open(kit.store_dir, dev_root=kit.dev_root, clock=kit.clock)
            service2 = WorkspaceService(
                facade2, kit.actor, kit.domain, scenario_driver=SyntheticScenarioDriver())
            try:
                snapshot = service2.refresh_sources()
                self.assertTrue(any(item["source_id"] == source_id
                                    for item in snapshot["sources"]))
                restored = service2.open_source(source_id, 1)
                self.assertEqual(restored["current_source"]["text"], text)
                self.assertEqual(snapshot["feedback"]["comments"], [])
                self.assertEqual(snapshot["feedback"]["responses"], [])
            finally:
                service2.close()


if __name__ == "__main__":
    unittest.main()
