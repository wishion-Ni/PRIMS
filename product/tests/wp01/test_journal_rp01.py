"""BD02-R01-01. Synthetic journal faults, fresh SQLite readers and process restarts."""
import errno
import io
import json
import os
import subprocess
import sys
from contextlib import contextmanager
from unittest.mock import Mock, patch

from prims.cli import main as cli
from prims.core import canonical
from prims.core.errors import PrimsError
from prims.service.capture import DraftJournal
from prims.service.facade import PrimsFacade
from tests.support.storekit import session
from tests.wp01 import test_repair_rp02 as rp
from tests.wp01.test_bd02 import Fault, durable
from tests.wp01.test_faults_co1 import binding_for, _Child


@contextmanager
def journal_fault(kind, mode):
    """Only affect the chosen record. Require that the intended injection actually ran."""
    write, sync = os.write, os.fsync
    target = ('"type":"' + kind + '"').encode()
    armed, hits = None, []

    def writing(fd, data):
        nonlocal armed
        if target in data:
            armed = fd
            if mode in ("failure", "short", "last", "false-count"):
                hits.append(mode)
                if mode == "failure":
                    raise OSError(errno.ENOSPC, "synthetic journal fault")
                count = write(fd, data[:-1] if mode == "last" else data[:len(data) // 2])
                return len(data) if mode == "false-count" else count
        elif armed == fd and mode == "delimiter" and data == b"\n":
            hits.append(mode)
            return 0
        return write(fd, data)

    def syncing(fd):
        if fd == armed and mode == "fsync":
            hits.append(mode)
            raise OSError(errno.EIO, "synthetic sync fault")
        return sync(fd)

    with patch.object(os, "write", writing), patch.object(os, "fsync", syncing):
        yield
    assert armed is not None and hits == ([] if mode == "normal" else [mode]), (kind, mode, hits)


class JournalDurability(rp._Kit):
    LABEL = "journal-rp01"

    def setUp(self):
        super().setUp()
        self.binding = binding_for(self.kit)
        self.path = self.kit.case / "journal.jsonl"
        self.journal = DraftJournal(self.path)

    def args(self, actor):
        return ["--store", str(self.kit.store_dir), "--actor", actor, "--domain", self.kit.domain,
                "--journal", str(self.path)]

    def capture_cli(self, actor, op, mode=None):
        args = ["--dev-root", str(self.kit.dev_root), "capture", *self.args(actor), "--text", "synthetic",
                "--captured-at", "2026-12-11T09:30:00+09:00"]
        if op:
            args.extend(["--operation-id", op])
        output, original, faults = io.StringIO(), PrimsFacade.open, []

        def opened(*a, **kw):
            f = original(*a, **kw)
            if mode:
                s = session(f.store)
                s.conn = Fault(s.conn, mode)
                faults.append(s.conn)
            return f

        with patch.object(PrimsFacade, "open", opened):
            code = cli.main(args, stdout=output)
        if mode:
            self.assertEqual([(f.hit, f.commits) for f in faults], [(True, 1)])
        self.assertNotIn("synthetic journal fault", output.getvalue())
        self.assertNotIn(str(self.kit.case), output.getvalue())
        return code, json.loads(output.getvalue())

    def restart_replay(self, actor):
        before = durable(self.kit)
        p = self.kit.run_cli("journal-replay", *self.args(actor))
        self.assertEqual(p.returncode, 0)
        self.assertEqual(json.loads(p.stdout)["result"]["results"], [])
        self.assertEqual(durable(self.kit), before)

    def test_original_dark_matrix(self):
        limited = self.actor_with("capture")
        self.f.close()
        for actor, mode in ((self.owner, "before-dark"), (self.owner, "after-dark"), (limited, "before-dark")):
            for failure in ("normal", "failure", "short", "fsync"):
                op = f"{mode}-{failure}-{actor == limited}"
                with self.subTest(case=op):
                    self.path = self.kit.case / (op + ".jsonl")
                    before = durable(self.kit)
                    with journal_fault("reconciliation_required", failure):
                        code, doc = self.capture_cli(actor, op, mode)
                    self.assertEqual((code, doc["error"]["code"], doc["operation_id"]), (6, "OP_UNKNOWN_OUTCOME", op))
                    self.assertFalse(doc["error"]["retryable"])
                    journal = DraftJournal(self.path)
                    draft = doc["draft_id"]
                    state = journal.state()[draft]
                    self.assertEqual(state["request"]["capture_operation_id"], op)
                    self.assertEqual(state["state"], "reconciliation_required")
                    self.assertEqual(journal.pending(), {})
                    rows = durable(self.kit)
                    for table in ("source_capture", "operation", "receipt", "commit_seal"):
                        self.assertEqual(len(rows[table]) - len(before[table]), int(mode == "after-dark"))
                    self.restart_replay(actor)
                    args = ["journal-reconcile", *self.args(actor), "--draft-id", draft]
                    check = self.kit.run_cli(*args)
                    if actor == limited:
                        self.assertEqual(check.returncode, 4)
                        self.assertEqual(json.loads(check.stdout)["error"]["code"], "CAP_SCOPE_DENIED")
                        self.assertEqual(journal.state()[draft]["state"], "reconciliation_required")
                        self.assertEqual(journal.pending(), {})
                    else:
                        self.assertEqual(check.returncode, 0)
                        res = json.loads(check.stdout)["result"]
                        self.assertEqual(res["state"], "retry" if mode == "before-dark" else "acknowledged")
                        if mode == "after-dark":
                            self.assertEqual(res["ack"]["capture_operation_id"], op)
                        else:
                            self.assertEqual(journal.pending()[draft]["request"], state["request"])
                    self.assertEqual(durable(self.kit), rows)

    def test_failed_intent_never_calls_business(self):
        for fault in ("failure", "short", "last", "fsync", "false-count"):
            with self.subTest(fault=fault):
                j = DraftJournal(self.kit.case / fault)
                d = j.stage(self.kit.capture_request(fault), self.binding)
                before = durable(self.kit)
                callback = Mock(wraps=self.f.capture_source)
                with journal_fault("intent", fault):
                    result = j.submit(d, callback, self.binding)
                callback.assert_not_called()
                self.assertFalse(result["submitted"])
                self.assertEqual(result["code"], "CAP_NOT_DURABLE")
                self.assertEqual(durable(self.kit), before)
                reopened = DraftJournal(j.path)
                if fault == "fsync":
                    self.assertEqual(reopened.pending(), {})
                    self.assertEqual(reopened.reconcile(d, self.f, self.binding)["state"], "retry")
                self.assertEqual(reopened.pending()[d]["request"], self.kit.capture_request(fault))
                [ok] = reopened.replay(self.f.capture_source, self.binding)
                self.assertEqual(ok["ack"]["receipt"]["capture_operation_id"], fault)

    def test_exit_immediately_after_intent(self):
        before = durable(self.kit)
        req = self.kit.capture_request("exit-after-intent")
        self.f.close()
        p = _Child(self.kit).run("intent_then_die", request=req, journal=str(self.path))
        self.assertEqual(p.returncode, 19)
        self.assertEqual([e["type"] for e in self.journal.entries()], ["draft", "intent"])
        self.restart_replay(self.owner)
        self.assertEqual(durable(self.kit), before)
        [draft] = self.journal.state()
        self.assertEqual(self.journal.reconcile(draft, self.kit.reopen(), self.binding)["state"], "retry")
        self.assertEqual(self.journal.pending()[draft]["request"], req)
        self.assertEqual(durable(self.kit), before)
        [result] = self.journal.replay(self.f.capture_source, self.binding)
        self.assertEqual(result["ack"]["receipt"]["capture_operation_id"], "exit-after-intent")

    def test_known_commit_survives_lost_ack(self):
        self.f.close()
        for fault in ("failure", "short", "last", "false-count", "fsync", "delimiter"):
            with self.subTest(fault=fault):
                self.path = self.kit.case / fault
                before = durable(self.kit)
                with journal_fault("acknowledged", fault):
                    code, doc = self.capture_cli(self.owner, None if fault == "fsync" else fault, "after")
                self.assertEqual(code, 0)
                res = doc["result"]
                self.assertEqual(res["operation_id"], res.get("generated_operation_id", fault))
                self.assertEqual(res["receipt"]["durability"], "committed")
                self.assertFalse(res["journal_persisted"])
                self.assertTrue(res["reconciliation_required"])
                self.assertEqual(len(durable(self.kit)["source_capture"]), len(before["source_capture"]) + 1)
                self.restart_replay(self.owner)
                j = DraftJournal(self.path)
                key = res["draft_id"]
                self.assertEqual(j.state()[key]["state"], "reconciliation_required")
                with journal_fault("acknowledged", fault):
                    repeat = j.reconcile(key, self.kit.reopen(), self.binding)
                self.assertEqual(repeat["ack"], res["receipt"])
                self.assertFalse(repeat["journal_persisted"])
                self.assertEqual(j.reconcile(key, self.f, self.binding)["ack"], res["receipt"])
                self.assertEqual(j.state()[key]["state"], "acknowledged")
                self.f.close()

    def test_no_effect_requires_complete_retry_transition(self):
        self.f.close()
        for fault in ("failure", "short", "last", "false-count", "fsync", "delimiter"):
            with self.subTest(fault=fault):
                self.path = self.kit.case / fault
                before = durable(self.kit)
                with journal_fault("retry", fault):
                    code, doc = self.capture_cli(self.owner, fault, "before")
                self.assertEqual((code, doc["error"]["code"]), (5, "CAP_NOT_DURABLE"))
                self.assertFalse(doc["error"]["retryable"])
                self.assertEqual(doc["error"]["user_action"], "reconcile")
                self.assertEqual(doc["operation_id"], fault)
                self.restart_replay(self.owner)
                j, d = DraftJournal(self.path), doc["draft_id"]
                with journal_fault("retry", fault):
                    failed = j.reconcile(d, self.kit.reopen(), self.binding)
                self.assertFalse(failed["retryable"])
                self.assertEqual(j.pending(), {})
                # An unrelated later append must not complete a torn retry line.
                j.stage(self.kit.capture_request(fault + "-other"), self.binding)
                self.assertNotIn(d, j.pending())
                self.assertEqual(j.reconcile(d, self.f, self.binding)["state"], "retry")
                self.assertEqual(durable(self.kit), before)
                req = j.pending()[d]["request"]
                result = j.submit(d, self.f.capture_source, self.binding)
                self.assertEqual(result["ack"]["receipt"]["capture_operation_id"], fault)
                self.assertEqual(result["ack"]["receipt"]["payload_digest"], canonical.digest("prims.capture.request/1", req))
                self.f.close()

    def test_same_scope_duplicates_and_exclusive_use(self):
        j, b = self.journal, self.binding
        req = self.kit.capture_request("duplicates")
        other = j.stage(self.kit.capture_request("duplicates", text="changed"), b)
        d = j.stage(req, b)
        before = durable(self.kit)
        denied = []
        callback = Mock()

        def interrupted(request):
            second = DraftJournal(self.path)
            for action in (lambda: second.submit(other, callback, b), lambda: j.replay(callback, b),
                           lambda: second.reconcile(d, self.f, b), lambda: second.stage(req, b)):
                try:
                    action()
                except PrimsError as exc:
                    denied.append(exc.code)
            script = """import sys
from prims.service.capture import DraftJournal
from prims.core.errors import PrimsError
j = DraftJournal(sys.argv[1])
try:
    j.replay(lambda r: sys.exit(2), j.state()[sys.argv[2]]['binding'])
except PrimsError as exc:
    print(exc.code)
"""
            p = subprocess.run([sys.executable, "-c", script, str(self.path), d], env=_Child.env(),
                               capture_output=True, timeout=30)
            denied.append(p.stdout.decode().strip())
            raise PrimsError("OP_UNKNOWN_OUTCOME")

        with journal_fault("reconciliation_required", "failure"):
            result = j.submit(d, interrupted, b)
        self.assertEqual(denied, ["STORE_LOCKED"] * 5)
        self.assertEqual(result["draft_id"], d)
        later = j.stage(req, b)
        for key in (other, d, later):
            self.assertEqual(j.submit(key, callback, b), result)
        self.assertEqual(j.pending(), {})
        self.assertEqual(j.replay(callback, b), [])
        callback.assert_not_called()
        for field in b:
            self.assertEqual(j.reconcile(d, self.f, dict(b, **{field: "wrong_id"})), result)
        for field in ("actor", "domain_id"):
            with self.assertRaises(PrimsError):
                j.stage(dict(req, **{field: "wrong_id"}), b)
        self.assertEqual(durable(self.kit), before)
        self.assertEqual(j.reconcile(d, self.f, b)["state"], "retry")
        self.assertEqual(list(j.pending()), [d])
        with self.assertRaises(PrimsError):
            j.submit(other, callback, b)
        callback.assert_not_called()
        [first] = j.replay(self.f.capture_source, b)
        self.assertEqual(first["draft_id"], d)
        self.assertEqual(first["ack"]["receipt"]["payload_digest"], canonical.digest("prims.capture.request/1", req))
        conflict, replay = j.replay(self.f.capture_source, b)
        self.assertEqual(conflict["code"], "CAP_OPERATION_CONFLICT")
        self.assertTrue(replay["ack"]["replayed"])
        self.assertEqual(len(durable(self.kit)["source_capture"]), 1)

    def test_legacy_and_inconclusive_evidence(self):
        j, b = self.journal, self.binding
        for state in ("pending", "retry", "reconciliation_required"):
            d = "draft_" + state
            req = self.kit.capture_request(state)
            entry = dict(format="prims.client.draft-journal/1", type="draft", draft_id=d, binding=b, request=req)
            with self.path.open("ab") as fh:
                fh.write(j._line(entry) + b"\n")
                if state != "pending":
                    fh.write(j._line(dict(format=entry["format"], type=state, draft_id=d, code="CAP_NOT_DURABLE")) + b"\n")
            self.assertEqual(j.state()[d]["state"], "reconciliation_required")
            self.assertEqual(j.replay(self.fail, b), [])
            if state == "retry":
                self.assertEqual(j.reconcile(d, self.f, b)["state"], "retry")
                j.submit(d, self.f.capture_source, b)
                continue
            committed = self.f.capture_source(req)["receipt"]
            view = dict(state="completed", payload_digest=committed["payload_digest"], receipt=committed)
            for response in (None, {}, {"state": "unknown"}, dict(view, state="not_found"),
                             dict(view, receipt=None), dict(view, payload_digest="wrong"),
                             dict(view, receipt=dict(committed, capture_operation_id="wrong"))):
                with patch.object(self.f, "get_operation", return_value=response):
                    self.assertEqual(j.reconcile(d, self.f, b)["state"], "reconciliation_required")
            for fault in (OSError(), PrimsError("OP_UNKNOWN_OUTCOME")):
                with patch.object(self.f, "get_operation", side_effect=fault):
                    self.assertEqual(j.reconcile(d, self.f, b)["state"], "reconciliation_required")
            self.assertEqual(j.pending(), {})
            self.assertEqual(j.reconcile(d, self.f, b)["ack"], committed)
            self.assertEqual(j.state()[d]["state"], "acknowledged")
