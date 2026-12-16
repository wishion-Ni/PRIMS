"""Toolkit-neutral controller/worker tests (no display required)."""

from __future__ import annotations

import copy
import threading
import time
import unittest

from prims.core.errors import PrimsError
from prims.service.facade import PrimsFacade
from prims.ui.common.controller import WorkspaceController
from prims.ui.common.service import WorkspaceService
from tests.support.storekit import synthetic_store


def _wait_idle(controller: WorkspaceController, timeout: float = 4.0):
    results = []
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        results.extend(controller.poll())
        if not controller.is_busy():
            # one more poll catches any result that completed just before idle
            results.extend(controller.poll())
            return results
        time.sleep(0.005)
    raise AssertionError(f"controller did not become idle: {controller.busy_channels}")


class FakeService:
    def __init__(self):
        self.closed = False
        self.thread_id = None
        self.snapshot_data = {"marker": "initial", "closed": False}

    def snapshot(self):
        return copy.deepcopy(self.snapshot_data)

    def slow(self, delay, marker):
        time.sleep(delay)
        self.snapshot_data = {"marker": marker, "closed": False}
        return marker

    def fail_typed(self):
        raise PrimsError("AUTH_NOT_FOUND_OR_DENIED", "secret-typed-message")

    def fail_unexpected(self):
        raise RuntimeError("secret-token-should-not-leak")

    def close(self):
        self.closed = True


class ControllerWorkerTests(unittest.TestCase):
    def test_single_worker_duplicate_prevention_stale_and_shutdown(self):
        records = {}

        def factory():
            service = FakeService()
            records["service"] = service
            records["thread"] = threading.get_ident()
            return service

        controller = WorkspaceController(factory, worker_name="wp06-test-worker")
        main_thread = threading.get_ident()
        try:
            init = _wait_idle(controller)
            self.assertTrue(init)
            self.assertNotEqual(records["thread"], main_thread)
            self.assertEqual(controller.snapshot()["marker"], "initial")
            self.assertTrue(controller.worker_alive)

            first = controller.submit_callable(
                "probe", lambda svc: svc.slow(0.15, "first"))
            self.assertIsNotNone(first)
            duplicate = controller.submit_callable(
                "probe", lambda svc: svc.slow(0.01, "duplicate"))
            self.assertIsNone(duplicate)
            results = _wait_idle(controller)
            self.assertTrue(any(r.token == first and not r.stale for r in results))

            old = controller.submit_callable(
                "probe", lambda svc: svc.slow(0.08, "old"), supersede=False)
            new = controller.submit_callable(
                "probe", lambda svc: svc.slow(0.01, "new"), supersede=True)
            self.assertIsNotNone(old)
            self.assertIsNotNone(new)
            self.assertNotEqual(old, new)
            results = _wait_idle(controller)
            old_result = next(r for r in results if r.token == old)
            new_result = next(r for r in results if r.token == new)
            self.assertTrue(old_result.stale)
            self.assertFalse(new_result.stale)
            self.assertEqual(controller.snapshot()["marker"], "new")
        finally:
            self.assertTrue(controller.close(timeout=3.0))
            self.assertFalse(controller.worker_alive)
            self.assertTrue(records["service"].closed)
            self.assertIsNone(controller.submit_callable(
                "after-close", lambda svc: svc.snapshot()))

    def test_error_sanitization_and_snapshot_preservation(self):
        state = {}

        def factory():
            service = FakeService()
            state["service"] = service
            return service

        controller = WorkspaceController(factory, worker_name="wp06-error-worker")
        try:
            _wait_idle(controller)
            before = controller.snapshot()
            controller.submit_callable("typed", lambda svc: svc.fail_typed())
            typed_results = _wait_idle(controller)
            typed_error = next(r.error for r in typed_results if r.channel == "typed")
            self.assertEqual(typed_error.code, "AUTH_NOT_FOUND_OR_DENIED")
            self.assertNotIn("secret-typed-message", typed_error.message)
            controller.submit_callable("raw", lambda svc: svc.fail_unexpected())
            raw_results = _wait_idle(controller)
            raw_error = next(r.error for r in raw_results if r.channel == "raw")
            self.assertEqual(raw_error.code, "UI_UNEXPECTED")
            self.assertNotIn("secret-token", raw_error.message)
            self.assertNotIn("RuntimeError", raw_error.message)
            self.assertEqual(controller.snapshot(), before)
        finally:
            controller.close(timeout=3.0)


class RealStoreControllerTests(unittest.TestCase):
    def test_controller_capture_on_worker_thread_with_real_facade_and_retry_identity(self):
        with synthetic_store("wp06-controller-real", catalog=True) as kit:
            owner, domain = kit.actor, kit.domain
            store_dir, dev_root, clock = kit.store_dir, kit.dev_root, kit.clock
            kit.facade.close()
            kit.facade = None

            def factory():
                facade = PrimsFacade.open(store_dir, dev_root=dev_root, clock=clock)
                return WorkspaceService(
                    facade, owner, domain, scenario_driver=None,
                    workspace_label="WP06 Controller Test")

            controller = WorkspaceController(
                factory, capture_clock=lambda: "2026-12-11T09:30:00+09:00",
                worker_name="wp06-controller-service-worker")
            try:
                _wait_idle(controller)
                token = controller.save_note("控制器测试 世界\nline two")
                self.assertIsNotNone(token)
                results = _wait_idle(controller)
                self.assertTrue(any(r.ok and r.channel == "capture" for r in results))
                snapshot = controller.snapshot()
                self.assertEqual(snapshot["current_source"]["text"],
                                 "控制器测试 世界\nline two")
                first_op = None
                # An empty capture is refused and preserves the pending identity.
                bad_token = controller.save_note("")
                self.assertIsNotNone(bad_token)
                _wait_idle(controller)
                first_op = controller.pending_capture_operation_id
                self.assertTrue(first_op)
                bad_token2 = controller.save_note("")
                self.assertIsNotNone(bad_token2)
                _wait_idle(controller)
                self.assertEqual(controller.pending_capture_operation_id, first_op)
            finally:
                controller.close(timeout=3.0)


if __name__ == "__main__":
    unittest.main()
