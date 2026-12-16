"""RP01 researcher-oriented bilingual presentation and interaction tests."""

from __future__ import annotations

import copy
import time
import tkinter as tk
import unittest
from contextlib import contextmanager

from prims.service.facade import PrimsFacade
from prims.ui.common.controller import WorkspaceController
from prims.ui.common.i18n import Localizer
from prims.ui.common.presentation import (
    ReviewPresentation,
    render_value,
    source_detail_text,
)
from prims.ui.common.service import WorkspaceService
from prims.ui.tk.app import TkWorkspaceApp
from tests.support.storekit import synthetic_store
from tests.wp02.wp02_support.l1kit import SOURCE_TEXT
from tests.wp06.scenario_driver import SCENARIO_ID, SyntheticScenarioDriver


def _pump_until(root: tk.Tk, predicate, timeout: float = 8.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return
        time.sleep(0.015)
    raise AssertionError("Tk workspace did not reach the expected state in time")


def _load_fixture(root: tk.Tk, app: TkWorkspaceApp, controller: WorkspaceController) -> None:
    _pump_until(root, lambda: app._snapshot is not None and not controller.is_busy())
    app.capture_scenario_button.invoke()
    _pump_until(root, lambda: ((app._snapshot or {}).get("current_source") or {}).get("text")
                == SOURCE_TEXT and not controller.is_busy())
    app.request_fixture_button.invoke()
    _pump_until(root, lambda: bool((app._snapshot or {}).get("review")) and not controller.is_busy())


@contextmanager
def _workspace_app(label: str, *, fixture: bool = False, correction: bool = False):
    with synthetic_store(label, catalog=True) as kit:
        owner, domain = kit.actor, kit.domain
        captured_source_id = None
        if fixture:
            kit.facade.create_record({
                "operation_id": "rp01-specimen", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "specimen",
                "label": "Specimen BETA", "attributes": {}})
            kit.facade.create_record({
                "operation_id": "rp01-instrument", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "instrument",
                "label": "Instrument ALPHA", "attributes": {}})
        if correction:
            ack = kit.facade.capture_source({
                "capture_operation_id": "rp01-capture-original", "actor": owner,
                "domain_id": domain, "channel": "quick_note",
                "captured_at": "2026-12-11T09:30:00+09:00",
                "original": {"encoding": "UTF-8", "language": "en", "normalization": "none",
                             "text": "original synthetic text"}})
            captured_source_id = ack["receipt"]["source_id"]
            kit.facade.correct_capture({
                "operation_id": "rp01-correction", "actor": owner, "domain_id": domain,
                "source_id": captured_source_id, "base_revision": 1,
                "reason": "synthetic correction reason",
                "original": {"encoding": "UTF-8", "language": "en", "normalization": "none",
                             "text": "corrected synthetic text"}})
        store_dir, dev_root, clock = kit.store_dir, kit.dev_root, kit.clock
        kit.facade.close()
        kit.facade = None
        driver = SyntheticScenarioDriver() if fixture else None

        def factory():
            facade = PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)
            return WorkspaceService(facade, owner, domain, scenario_driver=driver,
                                    workspace_label="RP01 Researcher Test")

        controller = WorkspaceController(
            factory, capture_clock=lambda: "2026-12-11T09:30:00+09:00",
            worker_name="rp01-researcher-worker")
        root = tk.Tk()
        root.withdraw()
        app = TkWorkspaceApp(controller, root=root)
        try:
            yield kit, controller, root, app, captured_source_id
        finally:
            app.close()


class LocalizationAndPresentationTests(unittest.TestCase):
    def test_bilingual_navigation_scientific_labels_and_values(self):
        en, zh = Localizer("en"), Localizer("zh-Hans")
        self.assertEqual(en.t("nav.notes"), "Research Notes")
        self.assertEqual(zh.t("nav.notes"), "科研记录")
        self.assertEqual(en.t("nav.review"), "Review & Organize")
        self.assertEqual(zh.t("nav.review"), "智能整理")
        self.assertEqual(en.t("nav.library"), "Research Library")
        self.assertEqual(zh.t("nav.library"), "科研资料库")
        self.assertEqual(en.label("type", "measurement_event"), "Measurement activity")
        self.assertEqual(zh.label("type", "measurement_event"), "测量活动")
        self.assertEqual(en.label("attr", "attempt_count"), "Attempt count")
        self.assertEqual(zh.label("attr", "attempt_count"), "尝试次数")
        self.assertEqual(en.label("rel", "measured_specimen"), "Measured specimen")
        self.assertEqual(zh.label("rel", "measured_specimen"), "测量样品")
        self.assertIn("capture size", en.t("error.CAP_PAYLOAD_TOO_LARGE"))
        self.assertIn("采集大小", zh.t("error.CAP_PAYLOAD_TOO_LARGE"))

        quantity = {
            "definition": "voltage", "value": "12.50", "unit": "mV",
            "original_literal": "12.50 mV", "status": "known",
            "uncertainty": {"kind": "unknown", "reason": "not stated"},
            "reported_precision": "0.01 mV",
        }
        self.assertEqual(render_value(en, quantity), "12.50 mV")
        unknown = {"unknown": True, "reason": "not stated in source"}
        self.assertEqual(render_value(en, unknown), "Not stated (not stated in source)")
        self.assertEqual(render_value(zh, unknown), "未说明（not stated in source）")
        interval = {"kind": "interval", "start": {"kind": "instant", "value": "2026-01-01"},
                    "end": {"kind": "unknown", "uncertainty": {"kind": "unknown"}}}
        self.assertIn("from", render_value(en, interval))
        self.assertEqual(render_value(en, {"actor_id": "act_123"}), 
                         "Actor reference (identifier in advanced details)")

    def test_actual_proposal_groups_are_readable_bilingual_and_keep_exact_source(self):
        with synthetic_store("rp01-present", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            kit.facade.create_record({
                "operation_id": "rp01-p-spec", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "specimen",
                "label": "Specimen BETA", "attributes": {}})
            kit.facade.create_record({
                "operation_id": "rp01-p-inst", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "instrument",
                "label": "Instrument ALPHA", "attributes": {}})
            service = WorkspaceService(kit.facade, owner, domain,
                                       scenario_driver=SyntheticScenarioDriver(),
                                       workspace_label="RP01 Presentation")
            try:
                service.capture_note(SOURCE_TEXT, operation_id="rp01-cap",
                                     captured_at="2026-12-11T09:30:00+09:00")
                snapshot = service.request_fixture_proposal(SCENARIO_ID)
                review = snapshot["review"]
                self.assertIn("catalog", review)
                self.assertIn("candidates", review)
                for locale in ("en", "zh-Hans"):
                    loc = Localizer(locale)
                    presentation = ReviewPresentation(snapshot, loc)
                    self.assertEqual(len(presentation.groups), 3)
                    g1 = next(g for g in presentation.groups if g["group_key"] == "g1")
                    g2 = next(g for g in presentation.groups if g["group_key"] == "g2")
                    g3 = next(g for g in presentation.groups if g["group_key"] == "g3")
                    detail = presentation.review_detail(g1)
                    self.assertIn(SOURCE_TEXT, detail)
                    self.assertIn("Specimen BETA", detail)
                    self.assertIn("synthetic measurement", detail)
                    self.assertIn(loc.t("review.detail.activities"), detail)
                    self.assertIn(loc.t("review.detail.relations"), detail)
                    self.assertIn(loc.t("type.measurement_event"), detail)
                    self.assertIn(loc.t("rel.measured_specimen"), detail)
                    self.assertNotIn(g1["group_id"], detail)
                    self.assertNotIn(g1["group_digest"], detail)
                    self.assertNotIn(review["source"]["source_id"], detail)
                    self.assertNotIn("sha256", detail.lower())
                    self.assertNotIn("pins", detail.lower())
                    blocked = presentation.review_detail(g2)
                    self.assertIn(loc.t("review.detail.blocked_note"), blocked)
                    self.assertIn(loc.t("state.blocked"), blocked)
                    duplicate = presentation.review_detail(g3)
                    self.assertIn(loc.t("review.code.GROUP_DUPLICATE_CANDIDATE"), duplicate)
                    items = presentation.items_for_group(g1)
                    self.assertTrue(any(item["target_kind"] == "attribute_or_field"
                                        for item in items))
                    self.assertTrue(any(item["target_kind"] == "source_evidence"
                                        for item in items))
                    self.assertTrue(any(item["target_kind"] == "relation" for item in items))
                    advanced = presentation.advanced_group_text(g1)
                    self.assertIn(g1["group_id"], advanced)
                    self.assertIn(g1["group_digest"], advanced)
                    self.assertIn("sha256", advanced.lower())
            finally:
                service.close()
                kit.facade = None

    def test_historical_source_revision_presentation_is_readable_bilingual(self):
        with _workspace_app("rp01-history", correction=True) as (kit, controller, root, app,
                                                                 source_id):
            _pump_until(root, lambda: app._snapshot is not None and not controller.is_busy())
            self.assertIsNotNone(source_id)
            token = controller.open_source(source_id, 2)
            self.assertIsNotNone(token)
            _pump_until(root, lambda: ((app._snapshot or {}).get("current_source") or {})
                        .get("revision") == 2 and not controller.is_busy())
            view = app._snapshot["current_source"]
            self.assertEqual(view["base_revision"], 1)
            self.assertEqual(view["correction_reason"], "synthetic correction reason")
            self.assertTrue(view.get("recorded_utc"))
            detail = app.source_detail.get("1.0", "end")
            self.assertIn("Correction reason: synthetic correction reason", detail)
            self.assertIn("Based on previous revision: 1", detail)
            self.assertIn("Recorded:", detail)
            self.assertIn("corrected synthetic text", detail)
            self.assertNotIn(view["source_id"], detail)
            self.assertNotIn(view["text_sha256"], detail)
            self.assertIn("corrected synthetic text",
                          app.explore_source_detail.get("1.0", "end"))
            app.previous_source_button.invoke()
            _pump_until(root, lambda: ((app._snapshot or {}).get("current_source") or {})
                        .get("revision") == 1 and not controller.is_busy())
            previous = app.source_detail.get("1.0", "end")
            self.assertIn("original synthetic text", previous)
            self.assertIn("historical revision", previous)
            app.current_source_button.invoke()
            _pump_until(root, lambda: ((app._snapshot or {}).get("current_source") or {})
                        .get("revision") == 2 and not controller.is_busy())
            app.set_locale("zh-Hans")
            root.update()
            zh_detail = app.source_detail.get("1.0", "end")
            self.assertIn("更正原因", zh_detail)
            self.assertIn("当前修订", zh_detail)
            self.assertEqual(app._snapshot["current_source"]["text"],
                             "corrected synthetic text")
            app.previous_source_button.invoke()
            _pump_until(root, lambda: ((app._snapshot or {}).get("current_source") or {})
                        .get("revision") == 1 and not controller.is_busy())
            self.assertIn("历史修订", app.source_detail.get("1.0", "end"))
            self.assertIn("original synthetic text", app.source_detail.get("1.0", "end"))


class ResearcherTkFlowTests(unittest.TestCase):
    def test_locale_switch_preserves_drafts_selection_and_scientific_state(self):
        with _workspace_app("rp01-locale", fixture=True) as (kit, controller, root, app, _):
            _load_fixture(root, app, controller)
            snapshot = app._snapshot
            groups = snapshot["review"]["batch"]["groups"]
            g3 = next(g for g in groups if g["group_key"] == "g3")
            app.group_tree.selection_set(g3["group_id"])
            app._on_group_tree_select()
            root.update()
            self.assertEqual(len(app._ack_vars), 1)
            app._ack_vars[0].set(True)
            self.assertIsNotNone(controller.add_feedback(
                "proposal", "entire proposal", "请保持原文与证据精确。"))
            _pump_until(root, lambda: len(((app._snapshot or {}).get("feedback") or {})
                                         .get("comments") or []) == 1 and not controller.is_busy())
            self.assertIsNotNone(controller.simulate_feedback())
            _pump_until(root, lambda: len(((app._snapshot or {}).get("feedback") or {})
                                         .get("responses") or []) == 5 and not controller.is_busy())
            app.note_text.insert("1.0", "草稿 note\n第二行 exact")
            app.feedback_text.insert("1.0", "请核对“noisy”的科学含义")
            app.feedback_target_ref.insert(0, "draft target reference")
            app.edit_summary.delete(0, "end")
            app.edit_summary.insert(0, "draft summary")
            app.edit_entity_label.delete(0, "end")
            app.edit_entity_label.insert(0, "draft object name")
            app.review_reason.delete(0, "end")
            app.review_reason.insert(0, "draft reason")
            app._set_text(app.group_json_editor, '{"summary": "draft JSON"}')
            app.source_query.insert(0, "Specimen")
            app.candidate_mention.insert(0, "Specimen BETA")
            before = copy.deepcopy(controller.snapshot())
            self.assertEqual(app._current_group_id, g3["group_id"])
            self.assertEqual(len(app._ack_vars), 1)
            self.assertTrue(app._ack_vars[0].get())
            self.assertTrue(app.edit_summary.get())
            app.set_locale("zh-Hans")
            root.update()
            _pump_until(root, lambda: not controller.is_busy())
            self.assertEqual(app.localizer.locale, "zh-Hans")
            self.assertEqual(app.notebook.tab(0, "text"), "科研记录")
            self.assertEqual(app.notebook.tab(1, "text"), "智能整理")
            self.assertEqual(app.notebook.tab(2, "text"), "科研资料库")
            self.assertEqual(app.language_combo.get(), "简体中文")
            self.assertEqual(app._get_text(app.note_text), "草稿 note\n第二行 exact")
            self.assertEqual(app._get_text(app.feedback_text), "请核对“noisy”的科学含义")
            self.assertEqual(app.feedback_target_ref.get(), "draft target reference")
            self.assertEqual(app.edit_summary.get(), "draft summary")
            self.assertEqual(app.edit_entity_label.get(), "draft object name")
            self.assertEqual(app.review_reason.get(), "draft reason")
            self.assertEqual(app._get_text(app.group_json_editor), '{"summary": "draft JSON"}')
            self.assertEqual(app.source_query.get(), "Specimen")
            self.assertEqual(app.candidate_mention.get(), "Specimen BETA")
            self.assertEqual(app._current_group_id, g3["group_id"])
            self.assertIn("可能重复的内容", app.review_detail.get("1.0", "end"))
            self.assertIn("请保持原文与证据精确。",
                          app.feedback_comments.get("1.0", "end"))
            self.assertIn("模拟说明", app.feedback_transcript.get("1.0", "end"))
            self.assertIn("模拟演示", app.feedback_transcript.get("1.0", "end"))
            self.assertEqual(controller.snapshot(), before)
            self.assertIn("语言已切换", app.status_label.cget("text"))
            app.set_locale("en")
            root.update()
            self.assertEqual(app._get_text(app.note_text), "草稿 note\n第二行 exact")
            self.assertEqual(app._get_text(app.feedback_text), "请核对“noisy”的科学含义")
            self.assertEqual(app._current_group_id, g3["group_id"])

    def test_human_review_hidden_advanced_details_and_blocked_duplicate_states(self):
        with _workspace_app("rp01-review-ui", fixture=True) as (kit, controller, root, app, _):
            _load_fixture(root, app, controller)
            groups = app._snapshot["review"]["batch"]["groups"]
            g1 = next(g for g in groups if g["group_key"] == "g1")
            g2 = next(g for g in groups if g["group_key"] == "g2")
            g3 = next(g for g in groups if g["group_key"] == "g3")
            app.group_tree.selection_set(g1["group_id"])
            app._on_group_tree_select()
            root.update()
            human = app.review_detail.get("1.0", "end")
            self.assertIn(SOURCE_TEXT, human)
            self.assertIn("Measurement activity", human)
            self.assertNotIn(g1["group_id"], human)
            self.assertNotIn(g1["group_digest"], human)
            self.assertNotIn("group_digest", human)
            self.assertNotIn("sha256", human.lower())
            self.assertFalse(app._advanced_visible)
            self.assertEqual(app.advanced_frame.winfo_manager(), "")
            self.assertIn(g1["group_id"], app.review_advanced_detail.get("1.0", "end"))
            self.assertIn(g1["group_digest"], app.review_advanced_detail.get("1.0", "end"))
            app.advanced_check.invoke()
            root.update()
            self.assertTrue(app._advanced_visible)
            self.assertEqual(app.advanced_frame.winfo_manager(), "pack")
            self.assertTrue(app.group_json_editor.get("1.0", "end").strip().startswith("{"))
            app.advanced_check.invoke()
            root.update()
            self.assertEqual(app.advanced_frame.winfo_manager(), "")
            app.group_tree.selection_set(g2["group_id"])
            app._on_group_tree_select()
            blocked = app.review_detail.get("1.0", "end")
            self.assertIn("This group is blocked", blocked)
            self.assertNotIn("reason invented", blocked.lower())
            app.group_tree.selection_set(g3["group_id"])
            app._on_group_tree_select()
            duplicate = app.review_detail.get("1.0", "end")
            self.assertIn("Possible duplicate content", duplicate)

    def test_selection_targets_feedback_and_readable_name_edit_are_lawful(self):
        with _workspace_app("rp01-selection", fixture=True) as (kit, controller, root, app, _):
            _load_fixture(root, app, controller)
            groups = app._snapshot["review"]["batch"]["groups"]
            g1 = next(g for g in groups if g["group_key"] == "g1")
            app.group_tree.selection_set(g1["group_id"])
            app._on_group_tree_select()
            root.update()
            activity = next(iid for iid, meta in app._item_rows.items()
                            if meta.get("target_kind") == "entity_or_operation")
            proposal_iid = next(iid for iid, meta in app._item_rows.items()
                                if meta.get("target_kind") == "proposal")
            group_iid = next(iid for iid, meta in app._item_rows.items()
                             if meta.get("target_kind") == "group")
            attribute = next(iid for iid, meta in app._item_rows.items()
                             if meta.get("target_kind") == "attribute_or_field")
            app.item_tree.selection_set(proposal_iid)
            app._on_item_select()
            root.update()
            self.assertEqual(app.feedback_target_combo.get(),
                             app.localizer.t("target.proposal"))
            app.item_tree.selection_set(group_iid)
            app._on_item_select()
            root.update()
            self.assertEqual(app.feedback_target_combo.get(),
                             app.localizer.t("target.group"))
            app.item_tree.selection_set(attribute)
            app._on_item_select()
            root.update()
            self.assertEqual(app.feedback_target_combo.get(),
                             app.localizer.t("target.attribute_or_field"))
            self.assertIn("Attempt count", app.feedback_target_ref.get())
            self.assertIn("synthetic measurement", app.feedback_target_ref.get())
            app.feedback_text.insert("1.0", "请核对尝试次数是否确实未说明。")
            before = copy.deepcopy(controller.snapshot())
            app.add_comment_button.invoke()
            _pump_until(root, lambda: len(((app._snapshot or {}).get("feedback") or {})
                                         .get("comments") or []) == 1 and not controller.is_busy())
            comment = app._snapshot["feedback"]["comments"][0]
            self.assertEqual(comment["text"], "请核对尝试次数是否确实未说明。")
            self.assertEqual(comment["target_kind"], "attribute_or_field")
            self.assertIn("Attempt count", comment["target_reference"])
            self.assertEqual(app._snapshot["review"]["batch"]["proposal_revision"],
                             before["review"]["batch"]["proposal_revision"])
            app.item_tree.selection_set(activity)
            app._on_item_select()
            root.update()
            self.assertEqual(app.feedback_target_combo.get(),
                             app.localizer.t("target.entity_or_operation"))
            self.assertEqual(app.edit_entity_label.get(), "synthetic measurement")
            self.assertEqual(app.feedback_target_ref.get(),
                             "synthetic measurement — Measurement activity")
            app.edit_entity_label.delete(0, "end")
            app.edit_entity_label.insert(0, "renamed synthetic measurement")
            app.apply_entity_label_button.invoke()
            _pump_until(root, lambda: next(
                (g for g in ((app._snapshot or {}).get("review") or {}).get("batch", {})
                 .get("groups", []) if g["group_key"] == "g1"), {}).get("group", {})
                .get("operations", [{}])[0].get("label") == "renamed synthetic measurement"
                and not controller.is_busy())
            self.assertIn("renamed synthetic measurement",
                          app.review_detail.get("1.0", "end"))

    def test_research_library_uses_readable_names_and_keeps_known_ids_advanced(self):
        with _workspace_app("rp01-library", fixture=True) as (kit, controller, root, app, _):
            _load_fixture(root, app, controller)
            self.assertEqual(app.explore_advanced_frame.winfo_manager(), "")
            self.assertFalse(app._explore_advanced_visible)
            app.review_inner.select(1)
            # Load the selected reported item through the session admission path.
            app.review_inner.select(0)
            groups = app._snapshot["review"]["batch"]["groups"]
            g1 = next(g for g in groups if g["group_key"] == "g1")
            app.group_tree.selection_set(g1["group_id"])
            app._on_group_tree_select()
            app.approve_button.invoke()
            _pump_until(root, lambda: next(g for g in app._snapshot["review"]["batch"]["groups"]
                                          if g["group_key"] == "g1")["group_state"] == "approved"
                        and not controller.is_busy())
            app.admit_button.invoke()
            _pump_until(root, lambda: bool(((app._snapshot or {}).get("last_admission") or {})
                                           .get("receipt")) and not controller.is_busy())
            known = app._snapshot["known_records"][0]
            self.assertEqual(app.record_id_entry.get(), known["record_id"])
            self.assertTrue(app.known_items_tree.get_children())
            app.candidate_mention.delete(0, "end")
            app.candidate_mention.insert(0, "Specimen BETA")
            app.find_candidates_button.invoke()
            _pump_until(root, lambda: isinstance((app._snapshot or {}).get("candidate_search"), dict)
                        and not controller.is_busy())
            coverage = app.candidate_coverage.cget("text")
            self.assertIn("Search coverage", coverage)
            self.assertFalse(app._explore_advanced_visible)
            self.assertEqual(app.explore_advanced_frame.winfo_manager(), "")
            app.explore_advanced_check.invoke()
            root.update()
            self.assertTrue(app._explore_advanced_visible)
            self.assertEqual(app.explore_advanced_frame.winfo_manager(), "pack")
            self.assertIn("candidate_search", app.library_advanced_detail.get("1.0", "end"))
            self.assertIn("selected_record", app.library_advanced_detail.get("1.0", "end"))
            self.assertTrue(any("Specimen BETA" in app.candidate_tree.item(iid, "values")[0]
                                for iid in app.candidate_tree.get_children()))


if __name__ == "__main__":
    unittest.main()
