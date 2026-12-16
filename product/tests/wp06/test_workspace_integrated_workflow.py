"""B01-A02 integrated durable discovery and review workflow tests."""

from __future__ import annotations

import copy
import json
import time
import tkinter as tk
import unittest
from contextlib import contextmanager

from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service.facade import PrimsFacade
from prims.ui.common.controller import WorkspaceController
from prims.ui.common.errors import WorkspaceError
from prims.ui.common.service import WorkspaceService
from prims.ui.tk.app import TkWorkspaceApp
from tests.integration import support as joint
from tests.support.storekit import session, synthetic_store
from tests.wp02.wp02_support.l1kit import SOURCE_TEXT, blocked_group, l1_env, measure_group
from tests.wp06.scenario_driver import SCENARIO_ID, SyntheticScenarioDriver

CAP_TIME = "2026-12-11T09:30:00+09:00"
TABLES = ("source_capture", "record", "relation", "field_evidence", "operation_anchor",
          "group_state", "proposal", "proposal_revision", "proposal_request", "approval",
          "group_admission", "receipt")


class CountingScenarioDriver(SyntheticScenarioDriver):
    def __init__(self):
        super().__init__()
        self.prepare_calls = 0
        self.take_calls = 0

    def prepare_enrichment(self, **kwargs):
        self.prepare_calls += 1
        return super().prepare_enrichment(**kwargs)

    def take_response(self, **kwargs):
        self.take_calls += 1
        return super().take_response(**kwargs)


def _add_candidates(facade, owner: str, domain: str) -> None:
    facade.create_record({
        "operation_id": "a02-test-specimen", "actor": owner, "domain_id": domain,
        "catalog_version": "prims.catalog/1", "type": "specimen",
        "label": "Specimen BETA", "attributes": {}})
    facade.create_record({
        "operation_id": "a02-test-instrument", "actor": owner, "domain_id": domain,
        "catalog_version": "prims.catalog/1", "type": "instrument",
        "label": "Instrument ALPHA", "attributes": {}})


def _counts(facade) -> dict:
    conn = session(facade.store).conn
    return {table: conn.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in TABLES}


def _reopen(kit):
    store_dir, dev_root, clock = kit.store_dir, kit.dev_root, kit.clock
    kit.facade.close()
    kit.facade = None
    return PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)


def _correct(facade, owner: str, domain: str, source_id: str, op_id: str) -> dict:
    return facade.correct_capture({
        "operation_id": op_id, "actor": owner, "domain_id": domain,
        "source_id": source_id, "base_revision": 1,
        "reason": "Synthetic corrected source for A02 review",
        "original": {"encoding": "UTF-8", "language": "zh-Hans+en",
                     "normalization": "none",
                     "text": "Corrected synthetic observation text."}})["receipt"]


def _pump_until(root: tk.Tk, predicate, timeout: float = 10.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return
        time.sleep(0.015)
    raise AssertionError("integrated Tk workspace did not reach the expected state")


def _actor(facade, owner: str, domain: str, caps) -> str:
    actor = facade.create_actor({
        "operation_id": new_id("op"), "actor": owner, "domain_id": domain,
        "actor_kind": "person", "display_label": "Synthetic discovery user"})["receipt"]["actor_id"]
    for cap in caps:
        facade.issue_grant({
            "operation_id": new_id("op"), "actor": owner, "domain_id": domain,
            "grantee": actor, "capability": cap})
    return actor


class DiscoveryServiceTests(unittest.TestCase):
    def test_startup_discovery_distinguishes_manual_and_ordinary_sources(self):
        with synthetic_store("a02-discovery", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            _add_candidates(kit.facade, owner, domain)
            same = "Same synthetic note text — 测量"
            a = kit.facade.capture_source(kit.capture_request("a02-same-a", same))["receipt"]
            b = kit.facade.capture_source(kit.capture_request("a02-same-b", same))["receipt"]
            json_text = '{"specimen": "BETA"}'
            c = kit.facade.capture_source(kit.capture_request("a02-json", json_text))["receipt"]
            before = _counts(kit.facade)
            facade = _reopen(kit)
            service = WorkspaceService(facade, owner, domain, scenario_driver=None)
            try:
                snap = service.snapshot()
                disc = snap["discovery"]
                self.assertTrue(disc["sources_loaded"])
                self.assertTrue(disc["sources_complete"])
                sources = {row["source_id"]: row for row in disc["sources"]}
                self.assertEqual(len(sources), 5)
                manual = [row for row in disc["sources"]
                          if row["submission_mode"] == "manual_structured"]
                self.assertEqual(len(manual), 2)
                self.assertTrue(all(row["preview"] is None for row in manual))
                self.assertEqual(sources[a["source_id"]]["preview"], same)
                self.assertEqual(sources[b["source_id"]]["preview"], same)
                self.assertNotEqual(a["source_id"], b["source_id"])
                self.assertEqual(sources[c["source_id"]]["preview"], json_text)
                self.assertEqual(sources[c["source_id"]]["submission_mode"], "interactive")
                self.assertFalse(any(row["has_request"] or row["has_proposal"]
                                     for row in disc["sources"]))
                service.open_workspace_source(a["source_id"], a["revision"])
                loaded = service.snapshot()["discovery"]
                self.assertTrue(loaded["requests_loaded"])
                self.assertEqual(loaded["requests"], [])
                self.assertTrue(loaded["requests_complete"])
                manual_source = manual[0]
                opened = service.open_workspace_source(manual_source["source_id"],
                                                       manual_source["revision"])
                self.assertTrue(opened["current_source"]["text"])
                self.assertEqual(_counts(facade), before)
            finally:
                service.close()
                kit.facade = None

    def test_resume_existing_synthetic_request_and_arbitrary_note_refused(self):
        with synthetic_store("a02-requests", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            _add_candidates(kit.facade, owner, domain)
            driver = CountingScenarioDriver()
            service = WorkspaceService(kit.facade, owner, domain, scenario_driver=driver)
            try:
                service.capture_note(SOURCE_TEXT, operation_id="a02-cap",
                                     captured_at=CAP_TIME)
                first = service.request_or_resume_synthetic_proposal(SCENARIO_ID)
                source = first["current_source"]
                calls = (driver.prepare_calls, driver.take_calls)
                second = service.request_or_resume_synthetic_proposal(
                    SCENARIO_ID, source_id=source["source_id"],
                    source_revision=source["revision"])
                second_source = second["current_source"]
                self.assertEqual(second_source["source_id"], source["source_id"])
                self.assertEqual(second_source["revision"], source["revision"])
                self.assertEqual(
                    (driver.prepare_calls, driver.take_calls), calls)
                before = _counts(kit.facade)
                resumed = service.request_or_resume_synthetic_proposal(SCENARIO_ID)
                requests = resumed["discovery"]["requests"]
                self.assertEqual(len(requests), 1)
                self.assertIn(resumed["review"]["batch"]["request_id"],
                              {row["request_id"] for row in requests})
                self.assertTrue(resumed["discovery"]["sources"][-1]["has_proposal"])
                self.assertEqual(_counts(kit.facade), before)
                self.assertEqual((driver.prepare_calls, driver.take_calls), calls)

                service.capture_note("Arbitrary synthetic note — no fixture",
                                     operation_id="a02-arbitrary", captured_at=CAP_TIME)
                arbitrary_count = _counts(kit.facade)
                with self.assertRaises(WorkspaceError) as cm:
                    service.request_or_resume_synthetic_proposal(SCENARIO_ID)
                self.assertEqual(cm.exception.code, "UI_UNSUPPORTED_SCENARIO")
                self.assertEqual(_counts(kit.facade), arbitrary_count)
                self.assertEqual((driver.prepare_calls, driver.take_calls), calls)
            finally:
                service.close()

    def test_reopen_recovers_prior_approval_and_explicitly_admits(self):
        with synthetic_store("a02-reopen", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            _add_candidates(kit.facade, owner, domain)
            driver = CountingScenarioDriver()
            service = WorkspaceService(kit.facade, owner, domain, scenario_driver=driver)
            try:
                service.capture_note(SOURCE_TEXT, operation_id="a02-cap",
                                     captured_at=CAP_TIME)
                snap = service.request_fixture_proposal(SCENARIO_ID)
                source = snap["current_source"]
                batch = snap["review"]["batch"]
                g1 = next(g for g in batch["groups"] if g["group_key"] == "g1")
                service.approve_group(g1["group_id"], [], operation_id="a02-approve")
                proposal_request_id = batch["request_id"]
                before_reopen = _counts(kit.facade)
            finally:
                service.close()
            facade2 = _reopen(kit)
            driver2 = CountingScenarioDriver()
            service2 = WorkspaceService(facade2, owner, domain, scenario_driver=driver2)
            try:
                snap2 = service2.snapshot()
                source_row = next(row for row in snap2["discovery"]["sources"]
                                  if row["source_id"] == source["source_id"])
                self.assertTrue(source_row["has_proposal"])
                self.assertEqual(snap2["known_records"], [])
                service2.open_workspace_source(source["source_id"], source["revision"])
                loaded = service2.snapshot()["discovery"]
                request = next(row for row in loaded["requests"]
                               if row["request_id"] == proposal_request_id)
                self.assertEqual([g["group_key"] for g in request["groups"]],
                                 ["g1", "g2", "g3"])
                service2.open_review(proposal_request_id)
                reopened = service2.snapshot()
                self.assertFalse(reopened["review"]["source_changed"])
                self.assertEqual(reopened["approval_ids"], {})
                g1_again = next(g for g in reopened["review"]["batch"]["groups"]
                                if g["group_key"] == "g1")
                self.assertEqual(g1_again["group_state"], "approved")
                with self.assertRaises(WorkspaceError):
                    service2.admit_group(g1_again["group_id"], operation_id="a02-no-ref")
                self.assertEqual(_counts(facade2), before_reopen)
                self.assertEqual((driver2.prepare_calls, driver2.take_calls), (0, 0))
                service2.recover_approval(g1_again["group_id"])
                recovered = service2.snapshot()
                self.assertIn(g1_again["group_id"], recovered["approval_ids"])
                self.assertEqual(_counts(facade2), before_reopen)
                admitted = service2.admit_group(g1_again["group_id"],
                                                operation_id="a02-admit")
                receipt = admitted["last_admission"]["receipt"]
                self.assertTrue(receipt["records"])
                self.assertTrue(receipt["relations"])
                self.assertEqual(receipt["schema"], "prims.admission.receipt/1")
                self.assertEqual(admitted["known_records"][0]["record_id"],
                                 receipt["records"][0]["record_id"])
                record = service2.open_record(receipt["records"][0]["record_id"])
                relation = service2.open_relation(receipt["relations"][0]["relation_id"])
                self.assertTrue(record["selected_record"]["evidence"])
                self.assertTrue(relation["selected_relation"]["evidence"])
                after = service2.snapshot()
                fresh = next(row for row in after["discovery"]["requests"]
                             if row["request_id"] == proposal_request_id)
                self.assertEqual(next(g for g in fresh["groups"]
                                      if g["group_key"] == "g1")["group_state"], "admitted")
                self.assertEqual((driver2.prepare_calls, driver2.take_calls), (0, 0))
                self.assertEqual(_counts(facade2)["source_capture"],
                                 before_reopen["source_capture"])
                self.assertEqual(_counts(facade2)["proposal_request"],
                                 before_reopen["proposal_request"])
                self.assertEqual(_counts(facade2)["proposal"],
                                 before_reopen["proposal"])
            finally:
                service2.close()
                kit.facade = None

    def test_changed_source_refuses_every_mutation_and_cached_approval(self):
        with synthetic_store("a02-historical-guard", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            _add_candidates(kit.facade, owner, domain)
            driver = CountingScenarioDriver()
            service = WorkspaceService(kit.facade, owner, domain, scenario_driver=driver)
            try:
                service.capture_note(SOURCE_TEXT, operation_id="a02-cap",
                                     captured_at=CAP_TIME)
                snap = service.request_fixture_proposal(SCENARIO_ID)
                source = snap["current_source"]
                batch = snap["review"]["batch"]
                groups = {g["group_key"]: g for g in batch["groups"]}
                service.approve_group(groups["g1"]["group_id"], [],
                                      operation_id="a02-approve")
                _correct(kit.facade, owner, domain, source["source_id"], "a02-correct")
                after_correction = _counts(kit.facade)
                calls = (driver.prepare_calls, driver.take_calls)
                with self.assertRaises(WorkspaceError) as cm:
                    service.admit_group(groups["g1"]["group_id"],
                                        operation_id="a02-cached-admit")
                self.assertEqual(cm.exception.code, "UI_HISTORICAL_SOURCE")
                g1_edit = copy.deepcopy(groups["g1"]["group"])
                g1_edit["summary"] = "attempted historical edit"
                actions = (
                    lambda: service.approve_group(groups["g1"]["group_id"], [],
                                                  operation_id="a02-h-approve"),
                    lambda: service.defer_group(groups["g3"]["group_id"], [],
                                                operation_id="a02-h-defer"),
                    lambda: service.edit_group(groups["g1"]["group_id"], g1_edit,
                                               operation_id="a02-h-edit"),
                    lambda: service.reject_group(groups["g3"]["group_id"], "historical",
                                                 operation_id="a02-h-reject"),
                    lambda: service.reopen_group(groups["g3"]["group_id"], "historical",
                                                 operation_id="a02-h-reopen"),
                    lambda: service.recover_approval(groups["g1"]["group_id"]),
                )
                for action in actions:
                    with self.assertRaises(WorkspaceError) as cm:
                        action()
                    self.assertEqual(cm.exception.code, "UI_HISTORICAL_SOURCE")
                self.assertEqual(_counts(kit.facade), after_correction)
                self.assertEqual((driver.prepare_calls, driver.take_calls), calls)
                historical = service.snapshot()
                self.assertTrue(historical["review"]["source_changed"])
                self.assertTrue(historical["review"]["historical"])
                self.assertEqual(historical["review"]["current_source_revision"], 2)
                self.assertEqual(historical["approval_ids"], {})
            finally:
                service.close()

    def test_historical_prior_revision_requests_and_exact_source_navigation(self):
        with synthetic_store("a02-historical-view", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            _add_candidates(kit.facade, owner, domain)
            driver = CountingScenarioDriver()
            service = WorkspaceService(kit.facade, owner, domain, scenario_driver=driver)
            try:
                service.capture_note(SOURCE_TEXT, operation_id="a02-cap",
                                     captured_at=CAP_TIME)
                snap = service.request_fixture_proposal(SCENARIO_ID)
                source = snap["current_source"]
                request_id = snap["review"]["batch"]["request_id"]
                _correct(kit.facade, owner, domain, source["source_id"], "a02-correct")
                service.refresh_workspace_sources()
                disc = service.snapshot()["discovery"]
                row = next(r for r in disc["sources"]
                           if r["source_id"] == source["source_id"])
                self.assertEqual(row["revision"], 2)
                self.assertEqual(row["base_revision"], 1)
                self.assertFalse(row["has_proposal"])
                self.assertTrue(row["has_request"] is False)
                self.assertEqual(row["latest_prior_source_revision_with_proposal"], 1)
                historical = service.open_workspace_source(source["source_id"], 1)
                self.assertEqual(historical["current_source"]["text"], SOURCE_TEXT)
                self.assertEqual(historical["discovery"]["requests_source_revision"], 1)
                request = next(r for r in historical["discovery"]["requests"]
                               if r["request_id"] == request_id)
                self.assertTrue(request["source_changed"])
                self.assertEqual(request["current_source_revision"], 2)
                service.open_review(request_id)
                review = service.snapshot()
                self.assertTrue(review["review"]["source_changed"])
                self.assertTrue(review["review"]["historical"])
                self.assertEqual(review["review"]["current_source_revision"], 2)
                self.assertEqual(review["review"]["batch"]["source"]["revision"], 1)
                current = service.open_workspace_source(source["source_id"], 2)
                self.assertEqual(current["current_source"]["correction_reason"],
                                 "Synthetic corrected source for A02 review")
                self.assertIn("Corrected synthetic observation text",
                              current["current_source"]["text"])
            finally:
                service.close()

    def test_bounded_source_page_incomplete_then_complete(self):
        with synthetic_store("a02-page", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            for index in range(51):
                kit.facade.capture_source(
                    kit.capture_request(f"a02-page-{index}", f"paged note {index}"))
            service = WorkspaceService(kit.facade, owner, domain, scenario_driver=None)
            try:
                first = service.snapshot()["discovery"]
                self.assertEqual(len(first["sources"]), 50)
                self.assertTrue(first["sources_has_more"])
                self.assertFalse(first["sources_complete"])
                second = service.load_more_workspace_sources()["discovery"]
                self.assertEqual(len(second["sources"]), 51)
                self.assertFalse(second["sources_has_more"])
                self.assertTrue(second["sources_complete"])
                self.assertEqual(len({row["source_id"] for row in second["sources"]}), 51)
            finally:
                service.close()

    def test_request_page_cursor_incomplete_then_complete(self):
        with l1_env("a02-request-page") as env:
            cap = env.ready()
            for _ in range(21):
                env.prepared(cap)
            service = WorkspaceService(env.f, env.owner, env.domain, scenario_driver=None)
            first = service.open_workspace_source(cap["source_id"], cap["revision"])
            disc = first["discovery"]
            self.assertEqual(len(disc["requests"]), 20)
            self.assertTrue(disc["requests_has_more"])
            self.assertFalse(disc["requests_complete"])
            second = service.load_more_workspace_source_requests()["discovery"]
            self.assertEqual(len(second["requests"]), 21)
            self.assertFalse(second["requests_has_more"])
            self.assertTrue(second["requests_complete"])
            self.assertEqual(len({row["request_id"] for row in second["requests"]}), 21)

    def test_mixed_review_and_admission_states_through_adapter(self):
        with l1_env("a02-mixed") as env:
            cap, ack, result, _ = joint.commit_response(
                env, lambda ctx: [measure_group(ctx, f"g{i}") for i in range(1, 5)]
                + [blocked_group("g5")])
            batch = joint.open_batch(env, ack["request_id"])
            groups = {g["group_key"]: g for g in batch["groups"]}
            approved = joint.decide(env, result["proposal_id"], 1,
                                    groups["g1"])["approval"]["approval_id"]
            joint.admit(env, result["proposal_id"], 1, groups["g1"], approved)
            joint.decide(env, result["proposal_id"], 1, groups["g2"])
            joint.decide(env, result["proposal_id"], 1, groups["g3"], decision="defer",
                         acknowledged=[])
            env.f.reject_group({"operation_id": "a02-reject-g4", "actor": env.owner,
                                "domain_id": env.domain, "group_id": groups["g4"]["group_id"],
                                "proposal_revision": 1, "reason": "synthetic"})
            service = WorkspaceService(env.f, env.owner, env.domain, scenario_driver=None)
            service.open_workspace_source(cap["source_id"], cap["revision"])
            disc = service.snapshot()["discovery"]
            request = disc["requests"][0]
            self.assertEqual([g["group_state"] for g in request["groups"]],
                             ["admitted", "approved", "deferred", "rejected",
                              "blocked"])
            self.assertEqual(request["stored_validation"], "partially_blocked")
            self.assertTrue(service.snapshot()["discovery"]["sources"][0]["has_proposal"])

    def test_authority_revocation_sets_discovery_error_not_empty_page(self):
        with l1_env("a02-authority") as env:
            cap = env.ready()
            env.prepared(cap)
            actor = _actor(env.f, env.owner, env.domain,
                           ("read", "propose", "review"))
            service = WorkspaceService(env.f, env.owner, env.domain, scenario_driver=None)
            service._owner = actor
            first = service.refresh_workspace_sources()["discovery"]
            self.assertIsNone(first["sources_error"])
            self.assertTrue(first["sources_loaded"])
            env.f.revoke_grant({"operation_id": new_id("op"), "actor": env.owner,
                                "domain_id": env.domain, "grantee": actor,
                                "capability": "review"})
            second = service.refresh_workspace_sources()["discovery"]
            self.assertEqual(second["sources_error"]["code"], "AUTH_NOT_FOUND_OR_DENIED")
            self.assertTrue(second["sources_loaded"])
            self.assertFalse(second["sources_complete"])


class IntegratedTkWorkflowTests(unittest.TestCase):
    @contextmanager
    def _reopen_app(self, label: str, *, fixture: bool, correct: bool = False,
                    approve: bool = False):
        with synthetic_store(label, catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            _add_candidates(kit.facade, owner, domain)
            service = WorkspaceService(kit.facade, owner, domain,
                                       scenario_driver=CountingScenarioDriver())
            try:
                service.capture_note(SOURCE_TEXT, operation_id="a02-widget-cap",
                                     captured_at=CAP_TIME)
                snap = service.request_fixture_proposal(SCENARIO_ID)
                source = snap["current_source"]
                request_id = snap["review"]["batch"]["request_id"]
                g1 = next(g for g in snap["review"]["batch"]["groups"]
                          if g["group_key"] == "g1")
                if approve:
                    service.approve_group(g1["group_id"], [],
                                          operation_id="a02-widget-approve")
                if correct:
                    _correct(kit.facade, owner, domain, source["source_id"],
                             "a02-widget-correct")
            finally:
                service.close()
            kit.facade = None
            driver = CountingScenarioDriver()
            store_dir, dev_root, clock = kit.store_dir, kit.dev_root, kit.clock

            def factory():
                reopened = PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)
                return WorkspaceService(reopened, owner, domain, scenario_driver=driver)

            controller = WorkspaceController(
                factory, capture_clock=lambda: CAP_TIME, worker_name="a02-widget-worker")
            root = tk.Tk()
            root.withdraw()
            app = TkWorkspaceApp(controller, root=root)
            try:
                _pump_until(root, lambda: app._snapshot is not None and not controller.is_busy())
                yield kit, controller, root, app, driver, source, request_id
            finally:
                app.close()
                kit.facade = None

    def _select_inbox_source(self, root, app, controller, source_id, revision):
        node = next((iid for iid, meta in app._inbox_nodes.items()
                     if meta.get("kind") in ("source", "prior")
                     and meta.get("source_id") == source_id
                     and meta.get("revision") == revision), None)
        self.assertIsNotNone(node)
        app.inbox_tree.selection_set(node)
        app._on_inbox_select()
        _pump_until(root, lambda: ((app._snapshot or {}).get("discovery") or {})
                    .get("requests_loaded") and not controller.is_busy())

    def _select_inbox_request(self, root, app, controller, request_id):
        node = next((iid for iid, meta in app._inbox_nodes.items()
                     if meta.get("kind") == "request"
                     and (meta.get("request") or {}).get("request_id") == request_id), None)
        self.assertIsNotNone(node)
        app.inbox_tree.selection_set(node)
        app._on_inbox_select()
        _pump_until(root, lambda: bool((app._snapshot or {}).get("review"))
                    and not controller.is_busy())

    def test_reopen_inbox_opens_existing_proposal_recovers_and_admits(self):
        with self._reopen_app("a02-widget-reopen", fixture=True, approve=True) as (
                kit, controller, root, app, driver, source, request_id):
            snapshot = app._snapshot
            self.assertEqual(len(snapshot["discovery"]["sources"]), 3)
            source_rows = [row for row in snapshot["discovery"]["sources"]
                           if row["submission_mode"] == "manual_structured"]
            self.assertEqual(len(source_rows), 2)
            self.assertTrue(app.inbox_tree.get_children())
            headings = [app.source_tree.heading(col, "text")
                        for col in ("note", "organization", "recorded")]
            self.assertTrue(all(headings))
            self.assertTrue(any("structured" in app.source_tree.item(iid, "values")[0] or
                                "结构化" in app.source_tree.item(iid, "values")[0]
                                for iid in app.source_tree.get_children()))
            self._select_inbox_source(root, app, controller, source["source_id"],
                                      source["revision"])
            self._select_inbox_request(root, app, controller, request_id)
            review = app._snapshot["review"]
            self.assertFalse(review["source_changed"])
            self.assertEqual(app._snapshot["approval_ids"], {})
            g1 = next(g for g in review["batch"]["groups"] if g["group_key"] == "g1")
            self.assertEqual(g1["group_state"], "approved")
            self.assertEqual(str(app.recover_approval_button.cget("state")), "normal")
            app.recover_approval_button.invoke()
            _pump_until(root, lambda: g1["group_id"] in ((app._snapshot or {}).get(
                "approval_ids") or {}) and not controller.is_busy())
            app.admit_button.invoke()
            _pump_until(root, lambda: bool(((app._snapshot or {}).get("last_admission") or {})
                                           .get("receipt")) and not controller.is_busy())
            receipt = app._snapshot["last_admission"]["receipt"]
            self.assertTrue(receipt["records"])
            self.assertEqual(app._snapshot["known_records"][0]["record_id"],
                             receipt["records"][0]["record_id"])
            self.assertEqual((driver.prepare_calls, driver.take_calls), (0, 0))

    def test_historical_changed_source_is_read_only_and_locale_preserves_drafts(self):
        with self._reopen_app("a02-widget-historical", fixture=True,
                              correct=True) as (kit, controller, root, app, driver,
                                                 source, request_id):
            prior_node = next((iid for iid, meta in app._inbox_nodes.items()
                               if meta.get("kind") == "prior"
                               and meta.get("source_id") == source["source_id"]), None)
            self.assertIsNotNone(prior_node)
            self.assertTrue(any(row["revision"] == 2 and row["base_revision"] == 1
                                for row in app._snapshot["discovery"]["sources"]))
            self._select_inbox_source(root, app, controller, source["source_id"], 1)
            self._select_inbox_request(root, app, controller, request_id)
            review = app._snapshot["review"]
            self.assertTrue(review["source_changed"])
            self.assertTrue(review["historical"])
            info = app.proposal_info_label.cget("text")
            self.assertIn("Historical proposal", info)
            self.assertIn("revision 2", info)
            self.assertIn(SOURCE_TEXT, app.review_detail.get("1.0", "end"))
            for button in (app.approve_button, app.defer_button, app.reject_button,
                           app.reopen_button, app.admit_button, app.recover_approval_button,
                           app.apply_summary_button, app.apply_entity_label_button,
                           app.apply_json_button):
                self.assertEqual(str(button.cget("state")), "disabled")
            app.note_text.insert("1.0", "draft note preserved across locale")
            app.feedback_text.insert("1.0", "draft comment preserved")
            app._set_text(app.group_json_editor, '{"summary": "draft json"}')
            app.review_reason.insert(0, "draft reason")
            before = copy.deepcopy(controller.snapshot())
            app.set_locale("zh-Hans")
            root.update()
            _pump_until(root, lambda: not controller.is_busy())
            self.assertEqual(app.inbox_tree.heading("work")["text"], "工作项")
            self.assertEqual(app._get_text(app.note_text),
                             "draft note preserved across locale")
            self.assertEqual(app._get_text(app.feedback_text),
                             "draft comment preserved")
            self.assertEqual(app._get_text(app.group_json_editor),
                             '{"summary": "draft json"}')
            self.assertEqual(app.review_reason.get(), "draft reason")
            self.assertEqual(app._current_group_id, review["batch"]["groups"][0]["group_id"])
            self.assertEqual(controller.snapshot(), before)
            self.assertIn("历史提案", app.proposal_info_label.cget("text"))
            self.assertEqual((driver.prepare_calls, driver.take_calls), (0, 0))


if __name__ == "__main__":
    unittest.main()
