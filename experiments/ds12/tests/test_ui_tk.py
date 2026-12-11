"""Optional Tk screen: drives handlers on a hidden root; same service guarantees."""

import os
import subprocess
import sys
import unittest

from support import FIXTURE, OWNER, PKG_ROOT, SliceTest, runtime_root
from prims_ds12 import recovery, service
from prims_ds12.store import Store

try:
    import tkinter as tk
    _probe = tk.Tk()
    _probe.destroy()
    TK_OK, TK_WHY = True, ""
except Exception as exc:  # no Tk or no display
    TK_OK, TK_WHY = False, str(exc)


@unittest.skipUnless(TK_OK, f"Tk unavailable: {TK_WHY}")
class TkScreenTests(SliceTest):
    def setUp(self):
        super().setUp()
        from prims_ds12.ui_tk import App
        self.App = App
        self.tk = tk.Tk()
        self.tk.withdraw()
        self.addCleanup(self.tk.destroy)
        self.app = App(self.tk, self.store, OWNER, FIXTURE["domain"])

    def note(self, text):
        self.app.note_text.delete("1.0", "end")
        self.app.note_text.insert("1.0", text)

    def test_save_note_persists_and_clears_draft(self):
        self.note(FIXTURE["notes"]["main"])
        self.app.captured_var.set(FIXTURE["captured_at"])
        res = self.app.save_note()
        self.assertEqual(res["outcome"], "saved")
        self.assertEqual(self.app.note_text.get("1.0", "end-1c"), "")
        self.assertIn(res["source_id"], self.app.sources.get_children())
        self.assertIn("Durably saved", self.app.status_var.get())

    def test_failed_save_keeps_draft_and_says_not_saved(self):
        self.note("   ")
        self.assertIsNone(self.app.save_note())
        self.assertEqual(self.app.note_text.get("1.0", "end-1c"), "   ")
        self.assertIn("rejected", self.app.status_var.get())
        self.assertEqual(self.counts()["source_capture"], 0)

    def test_astral_note_round_trips_and_lone_surrogate_is_typed_rejection(self):
        self.note("样品 \U0001F600 ok")
        res = self.app.save_note()
        self.assertEqual(service.source_view(self.store, OWNER, res["source_id"])["revisions"][-1]["text"], "样品 \U0001F600 ok")
        from unittest import mock
        before = self.counts()
        with mock.patch.object(self.app.note_text, "get", return_value="bad \ud800 note"):
            self.assertIsNone(self.app.save_note())
        self.assertIn("invalid_text", self.app.status_var.get())
        self.assertEqual(self.counts(), before)

    def test_revoked_actor_gets_typed_denial_and_no_writes(self):
        service.revoke_grants(self.store, OWNER, self.dom)
        before = self.counts()
        self.note("after revocation")
        self.assertIsNone(self.app.save_note())
        self.assertIn("denied", self.app.status_var.get())
        self.assertEqual(self.app.note_text.get("1.0", "end-1c"), "after revocation")
        self.assertIsNone(self.app.run_query())
        self.assertEqual(self.app.objects.get_children(), ())
        self.assertEqual(self.counts(), before)

    def _diag_on(self):
        import contextlib, io, logging
        from prims_ds12 import diagnostics
        self.diag_dir = self.run_dir / "ui-logs"
        diagnostics.configure("ui", self.diag_dir, "DEBUG")

        def off():
            diagnostics.shutdown(emit=False)
            logging.getLogger(diagnostics.LOGGER_NAME).setLevel(logging.INFO)
        self.addCleanup(off)
        return diagnostics

    def _diag_events(self, diagnostics):
        import json
        diagnostics.shutdown(emit=False)
        text = "".join(p.read_text(encoding="utf-8") for p in sorted(self.diag_dir.iterdir()))
        return text, [json.loads(line) for line in text.splitlines()]

    def test_ui_actions_correlate_with_service_and_store(self):
        diagnostics = self._diag_on()
        self.note("测量了一次 CANARY-UI-NOTE")
        self.app.save_note()
        text, evs = self._diag_events(diagnostics)
        (ui,) = [e for e in evs if e["event"] == "ui_save.finish"]
        (cap,) = [e for e in evs if e["event"] == "capture.finish"]
        self.assertEqual(cap["parent"], ui["corr"])
        self.assertEqual((ui["outcome"], cap["outcome"]), ("committed", "committed"))
        self.assertTrue([e for e in evs if e["event"] == "store.txn.committed" and e["corr"] == cap["corr"]])
        self.assertNotIn("CANARY-UI-NOTE", text)

    def test_callback_exception_is_sanitized_and_reported(self):
        import contextlib, io
        from unittest import mock
        from tkinter import ttk
        diagnostics = self._diag_on()
        err = io.StringIO()
        with mock.patch.object(service, "query", side_effect=RuntimeError("CANARY-TK C:\\secret\\path")):
            button = ttk.Button(self.tk, command=self.app.run_query)
            with contextlib.redirect_stderr(err):
                button.invoke()  # through Tk's callback wrapper -> report_callback_exception
        self.assertIn("Unexpected error (RuntimeError", self.app.status_var.get())
        self.assertNotIn("CANARY", self.app.status_var.get())
        self.assertEqual(err.getvalue(), "")  # no raw traceback printed
        text, evs = self._diag_events(diagnostics)
        (cb,) = [e for e in evs if e["event"] == "ui.callback_exception"]
        (ui,) = [e for e in evs if e["event"] == "ui_query.finish"]
        self.assertEqual((cb["level"], cb["outcome"], cb["exc_class"]), ("ERROR", "unknown", "RuntimeError"))
        self.assertEqual(cb["parent"], ui["corr"])
        self.assertEqual((ui["outcome"], ui["code"]), ("unknown", "unexpected_exception"))
        self.assertNotIn("CANARY", text)
        self.assertNotIn("secret", text)

    def test_blank_capture_time_recorded_unknown(self):
        self.note("测量了一次")
        self.app.captured_var.set("")
        self.assertEqual(self.app.save_note()["captured_offset"], "unknown")

    def test_review_approve_admit_retry_uses_same_operation(self):
        self.note(FIXTURE["notes"]["main"])
        self.app.save_note()
        self.app.terms_var.set("光谱仪A, 氧化镓，硅片")
        ready = self.app.request_proposal()
        self.assertEqual(ready["outcome"], "proposal_ready")
        self.assertEqual(len(self.app.review["unresolved"]), 1)  # same-name specimens not linked
        self.assertIsNone(self.app.admit())  # not approved yet -> held, shown, no write
        self.assertIn("held", self.app.status_var.get())
        self.assertEqual(self.counts()["admission_receipt"], 0)
        self.assertIsNotNone(self.app.approve())
        first = self.app.admit()
        before = self.counts()
        again = self.app.admit()
        self.assertTrue(again["replayed_lookup"])
        self.assertEqual(again["operation"]["operation_id"], first["operation"]["operation_id"])
        self.assertEqual(self.counts(), before)
        self.assertIn("admitted", self.app.groups.get(0))
        self.app.query_var.set("measurement")
        q = self.app.run_query()
        self.assertEqual(q["items"][0]["source"]["source_id"], self.app.source_id)

    def test_reject_keeps_note_and_blocks_admission(self):
        self.note(FIXTURE["notes"]["main"])
        self.app.save_note()
        self.app.request_proposal()
        self.app.reject()
        self.app.approve()
        self.assertIsNone(self.app.admit())
        self.assertIn("conflict", self.app.status_var.get())
        self.assertEqual(self.counts()["source_capture"], 1)

    def test_pending_proposal_visible_after_restart(self):
        self.note(FIXTURE["notes"]["main"])
        src = self.app.save_note()
        self.app.request_proposal()
        pid = self.app.review["proposal_id"]
        self.reopen()
        app2 = self.App(self.tk, self.store, OWNER, FIXTURE["domain"])
        app2.select_source(src["source_id"])
        self.assertIn("responded proposals=1", app2.source_info.cget("text"))
        self.assertEqual(app2.reload_proposal()["proposal_id"], pid)

    def test_fixture_decline_leaves_raw_note(self):
        self.note(FIXTURE["notes"]["no_event"])
        self.app.save_note()
        self.assertIsNone(self.app.request_proposal())
        self.assertIn("raw-only", self.app.status_var.get())
        self.assertEqual(self.counts()["proposal"], 0)

    def test_inspection_store_disables_writes(self):
        recovery.backup(self.store, OWNER, self.run_dir / "bk")
        recovery.restore_inspect(self.run_dir / "bk", self.run_dir / "rs")
        with Store.open(self.run_dir / "rs") as restored:
            app = self.App(self.tk, restored, OWNER, FIXTURE["domain"])
            for b in app.write_buttons:
                self.assertTrue(b.instate(["disabled"]))
            app.note_text.insert("1.0", "x")
            self.assertIsNone(app.save_note())  # even if invoked directly: held by the service
            self.assertIn("held", app.status_var.get())

    def test_ui_has_no_direct_database_access(self):
        src = (PKG_ROOT / "prims_ds12" / "ui_tk.py").read_text(encoding="utf-8")
        for forbidden in (".conn", "sqlite3", "execute(", "BEGIN"):
            self.assertNotIn(forbidden, src)

    def test_cli_ui_launch_smoke(self):
        self.store.close()
        proc = subprocess.run(
            [sys.executable, "-X", "utf8", "-B", "-m", "prims_ds12", "ui", str(self.store_dir),
             "--actor", OWNER, "--domain", FIXTURE["domain"], "--close-after-ms", "800"],
            cwd=PKG_ROOT, capture_output=True, timeout=60, env=dict(os.environ))
        self.assertEqual(proc.returncode, 0, proc.stderr.decode("utf-8", "replace"))
        self.store = Store.open(self.store_dir)  # lock released by the UI process


if __name__ == "__main__":
    unittest.main()
