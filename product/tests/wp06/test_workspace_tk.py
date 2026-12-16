"""Automated Tk widget tests for the bounded WP06 workspace (withdrawn windows)."""

from __future__ import annotations

import time
import tkinter as tk
import unittest

from prims.service.facade import PrimsFacade
from prims.ui.common.controller import WorkspaceController
from prims.ui.common.service import WorkspaceService
from prims.ui.tk.app import TkWorkspaceApp
from tests.support.storekit import synthetic_store
from tests.wp02.wp02_support.l1kit import SOURCE_TEXT
from tests.wp06.scenario_driver import SyntheticScenarioDriver


def _pump_until(root: tk.Tk, predicate, timeout: float = 8.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        root.update()
        if predicate():
            return
        time.sleep(0.015)
    raise AssertionError("Tk workspace did not reach the expected state in time")


class TkWorkspaceWidgetTests(unittest.TestCase):
    def test_capture_widget_saves_exact_multiline_unicode(self):
        with synthetic_store("wp06-tk-capture", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            store_dir, dev_root, clock = kit.store_dir, kit.dev_root, kit.clock
            kit.facade.close()
            kit.facade = None

            def factory():
                facade = PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)
                return WorkspaceService(facade, owner, domain, scenario_driver=None,
                                        workspace_label="WP06 Tk Capture Test")

            controller = WorkspaceController(
                factory, capture_clock=lambda: "2026-12-11T09:30:00+09:00",
                worker_name="wp06-tk-capture-worker")
            root = tk.Tk()
            root.withdraw()
            app = TkWorkspaceApp(controller, root=root)
            try:
                _pump_until(root, lambda: app._snapshot is not None and not controller.is_busy())
                text = "界面测试 世界\nsecond line"
                app.note_text.insert("1.0", text)
                app.save_note_button.invoke()
                _pump_until(root, lambda: ((app._snapshot or {}).get("current_source") or {}).get(
                    "text") == text)
                self.assertEqual(controller.snapshot()["current_source"]["text"], text)
                self.assertIn("Receipt-backed capture", app.capture_status_var.get())
                self.assertIn("EXACT SOURCE TEXT", app.source_detail.get("1.0", "end"))
                oversized = "draft\n" + ("x" * 20001)
                app.note_text.delete("1.0", "end")
                app.note_text.insert("1.0", oversized)
                app.save_note_button.invoke()
                _pump_until(root, lambda: "exceeds the supported capture size" in app.status_label.cget("text")
                            and not controller.is_busy())
                self.assertEqual(app.note_text.get("1.0", "end-1c"), oversized)
                self.assertTrue(controller.pending_capture_operation_id)
            finally:
                app.close()

    def test_fixture_review_and_explicit_admission_widget_path(self):
        with synthetic_store("wp06-tk-review", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            kit.facade.create_record({
                "operation_id": "wp06-tk-specimen", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "specimen",
                "label": "Specimen BETA", "attributes": {}})
            kit.facade.create_record({
                "operation_id": "wp06-tk-instrument", "actor": owner, "domain_id": domain,
                "catalog_version": "prims.catalog/1", "type": "instrument",
                "label": "Instrument ALPHA", "attributes": {}})
            store_dir, dev_root, clock = kit.store_dir, kit.dev_root, kit.clock
            kit.facade.close()
            kit.facade = None
            driver = SyntheticScenarioDriver()

            def factory():
                facade = PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)
                return WorkspaceService(facade, owner, domain, scenario_driver=driver,
                                        workspace_label="WP06 Tk Review Test")

            controller = WorkspaceController(
                factory, capture_clock=lambda: "2026-12-11T09:30:00+09:00",
                worker_name="wp06-tk-review-worker")
            root = tk.Tk()
            root.withdraw()
            app = TkWorkspaceApp(controller, root=root)
            try:
                _pump_until(root, lambda: app._snapshot is not None and not controller.is_busy())
                self.assertEqual(app.notebook.index("end"), 3)
                self.assertEqual(app.review_inner.index("end"), 2)
                app.capture_scenario_button.invoke()
                _pump_until(root, lambda: ((app._snapshot or {}).get("current_source") or {}).get(
                    "text") == SOURCE_TEXT)
                app.request_fixture_button.invoke()
                _pump_until(root, lambda: bool((app._snapshot or {}).get("review")))
                self.assertIn("SYNTHETIC FIXTURE PROPOSAL", app.proposal_info_label.cget("text"))
                groups = (app._snapshot["review"]["batch"]["groups"])
                self.assertEqual(len(groups), 3)
                g1 = next(g for g in groups if g["group_key"] == "g1")
                app.group_tree.selection_set(g1["group_id"])
                app._on_group_tree_select()
                self.assertIn("operations", app.review_detail.get("1.0", "end"))
                self.assertIn("original", app.review_detail.get("1.0", "end").lower())
                app.approve_button.invoke()
                _pump_until(root, lambda: any(
                    g["group_key"] == "g1" and g["group_state"] == "approved"
                    for g in (app._snapshot or {}).get("review", {}).get("batch", {}).get("groups", [])))
                self.assertIn("Admission is still a separate explicit action",
                              app.status_label.cget("text"))
                app.admit_button.invoke()
                _pump_until(root, lambda: bool(((app._snapshot or {}).get("last_admission") or {})
                                               .get("receipt")))
                receipt = app._snapshot["last_admission"]["receipt"]
                self.assertEqual(receipt["schema"], "prims.admission.receipt/1")
                self.assertTrue(app._snapshot["known_records"])
                record_id = receipt["records"][0]["record_id"]
                self.assertEqual(app.record_id_entry.get(), record_id)
                app.open_record_button.invoke()
                _pump_until(root, lambda: bool((app._snapshot or {}).get("selected_record")))
                self.assertIn("Measurement activity", app.record_detail.get("1.0", "end"))
                _pump_until(root, lambda: bool(app.explore_source_id_entry.get().strip()))
                app.open_explore_source_button.invoke()
                _pump_until(root, lambda: SOURCE_TEXT in app.explore_source_detail.get("1.0", "end"))
            finally:
                app.close()


if __name__ == "__main__":
    unittest.main()
