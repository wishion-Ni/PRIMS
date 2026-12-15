"""BD02-R02. Exercise the public paths and inspect SQLite independently of journal scheduling."""
import hashlib
import io
import json
import os
import sqlite3
from contextlib import closing, contextmanager
from unittest.mock import Mock, patch

from prims.cli import main as cli
from prims.core.errors import PrimsError
from prims.service.capture import DraftJournal
from prims.service.facade import PrimsFacade
from prims.store.lifecycle import DB_NAME
from tests.support.storekit import session
from tests.wp01 import test_repair_rp02 as rp
from tests.wp01.test_bd02 import Fault, durable
from tests.wp01.test_faults_co1 import binding_for
from tests.wp01.test_journal_rp01 import journal_fault


@contextmanager
def final_check_error(kind):
    """Fail the actual size check after the complete checksummed line and LF are visible."""
    write, stat = os.write, os.fstat
    target = ('"type":"' + kind + '"').encode()
    armed, published, hits = None, False, []

    def writing(fd, data):
        nonlocal armed, published
        n = write(fd, data)
        if target in data:
            armed = fd
        elif fd == armed and data == b"\n" and n == 1:
            published = True
        return n

    def checking(fd):
        if fd == armed and published:
            hits.append(kind)
            raise OSError("synthetic final check")
        return stat(fd)

    with patch.object(os, "write", writing), patch.object(os, "fstat", checking):
        yield
    assert hits == [kind], hits


class PersistentBinding(rp._Kit):
    LABEL = "journal-rp02"

    def setUp(self):
        super().setUp()
        self.path = self.kit.case / "drafts.jsonl"
        self.actor = self.actor_with("read", "capture")
        self.binding = dict(binding_for(self.kit), actor=self.actor)
        self.req = self.kit.capture_request("sameop", text="original-A", actor=self.actor)
        self.other = self.kit.capture_request("sameop", text="different-B", actor=self.actor)

    @property
    def journal(self):
        return DraftJournal(self.path)

    def args(self, actor=None):
        return ["--store", str(self.kit.store_dir), "--actor", actor or self.actor,
                "--domain", self.kit.domain, "--journal", str(self.path)]

    def child(self, cmd, *args, actor=None, exit_code=0):
        self.f.close()
        p = self.kit.run_cli(cmd, *self.args(actor), *args)
        self.kit.reopen()
        self.assertEqual(p.returncode, exit_code, p.stdout)
        doc = json.loads(p.stdout)
        return doc if exit_code else doc["result"]

    def check_capture(self, req):
        wire = json.dumps(req, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
        digest = "sha256:" + hashlib.sha256(b"prims.capture.request/1\n" + wire).hexdigest()
        with closing(sqlite3.connect(self.kit.store_dir / DB_NAME)) as db:
            rows = db.execute("""
                SELECT o.operation_id,o.payload_digest,o.operation_state,s.original_text,s.revision,
                       s.source_id,r.receipt_canonical
                  FROM operation o JOIN source_capture s USING(operation_pk)
                  JOIN receipt r USING(operation_pk) JOIN commit_log c USING(operation_pk)
                  JOIN commit_seal z ON z.seq=c.seq
                 WHERE o.operation_id=? AND o.operation_kind='capture' AND o.actor_id=? AND o.domain_id=?
                   AND o.store_instance_id=? AND o.lineage_id=? AND o.state_seq=c.seq
                   AND s.recorded_seq=c.seq AND r.commit_seq=c.seq AND c.actor_id=o.actor_id
                   AND s.actor_id=o.actor_id AND s.domain_id=o.domain_id
            """, (req["capture_operation_id"], req["actor"], req["domain_id"],
                  self.binding["store_instance_id"], self.binding["lineage_id"])).fetchall()
            self.assertEqual(db.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertEqual(len(rows), 1)
        row = rows[0]
        self.assertEqual(row[:5], (req["capture_operation_id"], digest, "completed", req["original"]["text"], 1))
        ack = json.loads(row[6])
        self.assertEqual((ack["source_id"], ack["revision"], ack["payload_digest"], ack["capture_operation_id"]),
                         (row[5], 1, digest, row[0]))
        return ack

    def dark(self, mode="before-dark"):
        d = self.journal.stage(self.req, self.binding)
        s = session(self.store)
        fault = Fault(s.conn, mode)
        with patch.object(s, "conn", fault):
            result = self.journal.submit(d, self.f.capture_source, self.binding)
        self.assertTrue(fault.hit and fault.dark)
        self.assertEqual(result["code"], "OP_UNKNOWN_OUTCOME")
        self.kit.reopen()
        return d

    def original_sequence(self, reason):
        d = self.dark()
        self.assertEqual(durable(self.kit)["source_capture"], [])
        second = self.child("capture", "--operation-id", "sameop", "--text", "different-B",
                            "--captured-at", self.req["captured_at"], exit_code=6)
        self.assertEqual((second["draft_id"], second["operation_id"]), (d, "sameop"))
        self.assertEqual(self.child("journal-reconcile", "--draft-id", d)["state"], "retry")
        if reason == "CAP_SCOPE_DENIED":
            self.revoke(self.actor, "capture")
        if reason:
            actor = self.owner if reason == "BINDING_MISMATCH" else self.actor
            before = durable(self.kit)
            [refused] = self.child("journal-replay", actor=actor)["results"]
            self.assertEqual((refused["state"], refused["code"]), ("attention", reason))
            self.assertEqual(durable(self.kit), before)
            if reason == "CAP_SCOPE_DENIED":
                self.grant(self.actor, "capture")
            restored = durable(self.kit)
            results = self.child("journal-replay")["results"]
            self.assertEqual([s[5] for s in durable(self.kit)["source_capture"]], [])
            self.assertEqual(durable(self.kit), restored)
            self.assertEqual(results, [])
            ready = self.child("journal-reconcile", "--draft-id", d)
            self.assertEqual((ready["draft_id"], ready["state"]), (d, "retry"))
        [submitted] = self.child("journal-replay")["results"]
        self.assertEqual(submitted["draft_id"], d)
        self.assertEqual(self.check_capture(self.req), submitted["ack"])
        snapshot = durable(self.kit)
        self.assertTrue(self.f.capture_source(self.req)["replayed"])
        with self.assertRaises(PrimsError) as cm:
            self.f.capture_source(self.other)
        self.assertEqual(cm.exception.code, "CAP_OPERATION_CONFLICT")
        self.assertEqual(durable(self.kit), snapshot)

    def test_r02_01_control(self):
        self.original_sequence(None)

    def test_r02_01_revocation(self):
        self.original_sequence("CAP_SCOPE_DENIED")

    def test_r02_01_mismatch(self):
        self.original_sequence("BINDING_MISMATCH")

    def test_r02_02_guidance(self):
        for kind in ("acknowledged", "retry", "attention"):
            with self.subTest(kind=kind):
                self.path = self.kit.case / kind
                self.req = self.kit.capture_request(kind, text="original-A", actor=self.actor)
                self.req["original"]["language"] = "und"
                if kind == "attention":
                    self.revoke(self.actor, "capture")
                self.f.close()
                out = io.StringIO()
                args = ["--dev-root", str(self.kit.dev_root), "capture", *self.args(), "--operation-id", kind,
                        "--text", "original-A", "--captured-at", self.req["captured_at"]]
                fault = journal_fault(kind, "fsync") if kind == "attention" else final_check_error(kind)
                original = PrimsFacade.open
                failures = []

                def opened(*a, **kw):
                    f = original(*a, **kw)
                    if kind == "retry":
                        s = session(f.store)
                        s.conn = Fault(s.conn, "before")
                        failures.append(s.conn)
                    return f

                with fault, patch.object(PrimsFacade, "open", opened):
                    code = cli.main(args, stdout=out)
                doc = json.loads(out.getvalue())
                if kind == "retry":
                    self.assertEqual([(f.hit, f.commits) for f in failures], [(True, 1)])
                if kind == "acknowledged":
                    self.assertEqual(code, 0)
                    item = doc["result"]
                    self.assertEqual(item["receipt"], self.check_capture(self.req))
                    self.assertFalse(item["journal_persisted"])
                    self.assertTrue(item["reconciliation_required"])
                else:
                    item = doc
                    expected = (5, "CAP_NOT_DURABLE") if kind == "retry" else (4, "CAP_SCOPE_DENIED")
                    self.assertEqual((code, doc["error"]["code"]), expected)
                    self.assertEqual(doc["error"]["user_action"], "reconcile")
                    self.assertFalse(doc["error"]["retryable"])
                d = item["draft_id"]
                self.assertEqual(item["operation_id"], kind)
                self.assertEqual(self.journal.state()[d]["state"], kind)
                self.kit.reopen()
                if kind == "attention":
                    self.grant(self.actor, "capture")
                snapshot = durable(self.kit)
                result = self.child("journal-reconcile", "--draft-id", d)
                self.assertEqual(durable(self.kit), snapshot)
                if kind == "acknowledged":
                    self.assertEqual(result["ack"], item["receipt"])
                else:
                    self.assertEqual(result["state"], "retry")
                    [ok] = self.child("journal-replay")["results"]
                    self.assertEqual(ok["ack"], self.check_capture(self.req))

    def test_attention_blocks_equal_and_changed_siblings_across_restarts(self):
        for denial in ("mismatch", "revoke"):
            for failure in ("normal", "failure", "short", "fsync"):
                op = f"{denial}-{failure}"
                with self.subTest(op=op):
                    self.path = self.kit.case / op
                    b = self.binding
                    self.req = dict(self.req, capture_operation_id=op)
                    # This sibling predates the first actual intent.
                    earlier = self.journal.stage(dict(self.other, capture_operation_id=op), b)
                    d = self.dark()
                    equal = self.journal.stage(self.req, b)
                    self.assertEqual(self.journal.reconcile(d, self.f, b)["state"], "retry")
                    wrong = dict(b, lineage_id="lin_other")
                    if denial == "revoke":
                        self.revoke(self.actor, "capture")
                    prior = durable(self.kit)
                    with journal_fault("attention", failure):
                        result = self.journal.submit(d, self.f.capture_source, wrong if denial == "mismatch" else b)
                    self.assertEqual(result["code"], "BINDING_MISMATCH" if denial == "mismatch" else "CAP_SCOPE_DENIED")
                    self.assertEqual(durable(self.kit), prior)
                    if denial == "revoke":
                        self.grant(self.actor, "capture")
                    later = self.journal.stage(dict(self.other, capture_operation_id=op), b)
                    callback = Mock(wraps=self.f.capture_source)
                    prior = durable(self.kit)
                    for sibling in (earlier, equal, later):
                        try:
                            blocked = self.journal.submit(sibling, callback, b)
                        except PrimsError as exc:
                            self.assertEqual(exc.code, "VAL_INVALID")
                        else:
                            self.assertEqual((blocked["draft_id"], blocked["code"]), (d, "OP_UNKNOWN_OUTCOME"))
                        with self.assertRaises(PrimsError):
                            self.journal.reconcile(sibling, self.f, b)
                    callback.assert_not_called()
                    self.assertEqual(durable(self.kit), prior)
                    # A torn pre-call mismatch record can leave the previous verified retry visible.
                    self.assertEqual(self.journal.reconcile(d, self.f, b)["state"], "retry")
                    self.assertEqual(durable(self.kit), prior)
                    [ok] = self.journal.replay(callback, b)
                    callback.assert_called_once_with(self.req)
                    self.assertEqual((ok["draft_id"], ok["ack"]["receipt"]), (d, self.check_capture(self.req)))

    def test_same_batch_denial_and_independent_operation(self):
        b = self.binding
        d = self.journal.stage(self.req, b)
        self.journal.stage(self.other, b)
        independent = dict(self.req, capture_operation_id="distinct")
        self.journal.stage(independent, b)
        self.revoke(self.actor, "capture")
        seen = []

        def submit(req):
            seen.append(req)
            try:
                return self.f.capture_source(req)
            finally:
                if len(seen) == 1:
                    self.grant(self.actor, "capture")

        refused, successful = self.journal.replay(submit, b)
        self.assertEqual(seen, [self.req, independent])
        self.assertEqual(refused["code"], "CAP_SCOPE_DENIED")
        self.assertEqual(successful["ack"]["receipt"], self.check_capture(independent))
        self.assertEqual(self.journal.replay(submit, b), [])
        self.assertEqual(self.journal.reconcile(d, self.f, b)["state"], "retry")
        [original] = self.journal.replay(submit, b)
        self.assertEqual(original["ack"]["receipt"], self.check_capture(self.req))
        self.assertEqual(len(durable(self.kit)["source_capture"]), 2)

    def test_completion_recheck_uses_current_authority_and_publishes_again(self):
        b = self.binding
        d = self.dark("after-dark")
        ack = self.check_capture(self.req)
        with final_check_error("acknowledged"):
            result = self.journal.reconcile(d, self.f, b)
        self.assertEqual(result["ack"], ack)
        self.assertFalse(result["journal_persisted"])
        self.revoke(self.actor, "read")
        before = durable(self.kit)
        with self.assertRaises(PrimsError) as cm:
            self.journal.reconcile(d, self.f, b)
        self.assertEqual(cm.exception.code, "CAP_SCOPE_DENIED")
        self.assertEqual(durable(self.kit), before)
        self.grant(self.actor, "read")
        before = durable(self.kit)
        with patch.object(self.f, "get_operation", return_value={"state": "not_found"}):
            self.assertEqual(self.journal.reconcile(d, self.f, b)["state"], "reconciliation_required")
        with journal_fault("acknowledged", "fsync"):
            unconfirmed = self.journal.reconcile(d, self.f, b)
        self.assertFalse(unconfirmed["journal_persisted"])
        self.assertEqual(unconfirmed["ack"], ack)
        self.assertEqual(self.journal.reconcile(d, self.f, b)["ack"], ack)
        self.assertEqual(durable(self.kit), before)

    def test_ambiguous_legacy_absence_cannot_choose_an_original(self):
        b = self.binding
        pairs = ((self.req, self.other), (self.other, self.req), (self.req, self.req))
        for index, pair in enumerate(pairs):
            with self.subTest(index=index):
                self.path = self.kit.case / f"legacy-{index}"
                j = self.journal
                keys = ("draft_first", "draft_second")
                with self.path.open("wb") as stream:
                    for key, req in zip(keys, pair):
                        body = dict(format=j.LEGACY, type="draft", draft_id=key, binding=b, request=req)
                        stream.write(j._line(body) + b"\n")
                later = j.stage(self.other, b)
                before = durable(self.kit)
                for key in reversed(keys):
                    result = self.journal.reconcile(key, self.f, b)
                    self.assertEqual(result["state"], "reconciliation_required")
                spy = Mock(wraps=self.f.capture_source)
                self.assertEqual(self.journal.replay(spy, b), [])
                for key in (*keys, later):
                    self.assertEqual(self.journal.submit(key, spy, b)["state"], "reconciliation_required")
                spy.assert_not_called()
                self.assertEqual(durable(self.kit), before)

    def test_lost_sibling_conflict_requires_authorized_resolution(self):
        b = self.binding
        d = self.journal.stage(self.req, b)
        self.journal.submit(d, self.f.capture_source, b)
        other = self.journal.stage(self.other, b)
        with journal_fault("attention", "failure"):
            failed = self.journal.submit(other, self.f.capture_source, b)
        self.assertEqual(failed["code"], "CAP_OPERATION_CONFLICT")
        self.assertTrue(failed["reconciliation_required"])
        self.revoke(self.actor, "read")
        args = ("journal-reconcile", "--draft-id", other)
        denied = self.child(*args, exit_code=4)
        self.assertEqual(denied["error"]["code"], "CAP_SCOPE_DENIED")
        self.grant(self.actor, "read")
        before = durable(self.kit)
        conflict = self.child(*args, exit_code=3)
        self.assertEqual(conflict["error"]["code"], "CAP_OPERATION_CONFLICT")
        exact = self.journal.stage(self.req, b)
        self.assertTrue(self.journal.submit(exact, self.f.capture_source, b)["ack"]["replayed"])
        self.assertEqual(durable(self.kit), before)
        self.check_capture(self.req)

    def test_existing_commit_and_capture_only_first_write(self):
        b = self.binding
        self.revoke(self.actor, "read")
        # The first write is legitimate without historical access.
        first = self.journal.stage(self.req, b)
        ack = self.journal.submit(first, self.f.capture_source, b)["ack"]["receipt"]
        self.assertEqual(self.check_capture(self.req), ack)
        self.journal.stage(self.other, b)
        [denied] = self.journal.replay(self.f.capture_source, b)
        self.assertEqual(denied["code"], "CAP_SCOPE_DENIED")
        self.grant(self.actor, "read")
        # The journal can first encounter an operation already committed directly.
        original = dict(self.req, capture_operation_id="preexisting")
        ack = self.f.capture_source(original)["receipt"]
        before = durable(self.kit)
        changed = self.journal.stage(dict(self.other, capture_operation_id="preexisting"), b)
        self.assertEqual(self.journal.submit(changed, self.f.capture_source, b)["code"], "CAP_OPERATION_CONFLICT")
        exact = self.journal.stage(original, b)
        replay = self.journal.submit(exact, self.f.capture_source, b)
        self.assertEqual(replay["ack"], {"receipt": ack, "replayed": True})
        self.assertEqual(durable(self.kit), before)

    def test_r03_existing_commit_without_local_original(self):
        for mode in ("normal", "failure", "short", "fsync", "final", "denied"):
            with self.subTest(mode=mode):
                self.path = self.kit.case / mode
                original = dict(self.req, capture_operation_id=mode)
                ack = self.f.capture_source(original)["receipt"]
                self.assertEqual(self.check_capture(original), ack)
                if mode == "denied":
                    self.revoke(self.actor, "read")
                before = durable(self.kit)
                self.assertFalse(self.path.exists())
                args = ["--operation-id", mode, "--captured-at", original["captured_at"],
                        "--language", original["original"]["language"], "--text"]
                out = io.StringIO()
                self.f.close()
                fault = (conflict_readback_error() if mode == "final" else
                         journal_fault("attention", "normal" if mode == "denied" else mode))
                with fault:
                    code = cli.main(["--dev-root", str(self.kit.dev_root), "capture", *self.args(),
                                     *args, "different-B"], stdout=out)
                self.kit.reopen()
                doc = json.loads(out.getvalue())
                expected = (4, "CAP_SCOPE_DENIED") if mode == "denied" else (3, "CAP_OPERATION_CONFLICT")
                self.assertEqual((code, doc["error"]["code"]), expected)
                d = doc["draft_id"]
                self.assertEqual(doc["operation_id"], mode)
                self.assertNotIn(ack["source_id"], out.getvalue())
                self.assertNotIn(ack["payload_digest"], out.getvalue())
                if mode not in ("normal", "denied"):
                    self.assertEqual(doc["error"]["user_action"], "reconcile")
                    self.assertFalse(doc["error"]["retryable"])
                if mode in ("failure", "short", "fsync", "final"):
                    self.assertEqual(self.journal.state()[d]["state"], "reconciliation_required")
                self.assertEqual(durable(self.kit), before)
                recover = ("journal-reconcile", "--draft-id", d)
                if mode == "denied":
                    denied = self.child(*recover, exit_code=4)
                    self.assertEqual(denied["error"]["code"], "CAP_SCOPE_DENIED")
                    self.assertNotIn(ack["source_id"], json.dumps(denied))
                    self.assertNotIn(ack["payload_digest"], json.dumps(denied))
                    self.assertEqual(durable(self.kit), before)
                    self.grant(self.actor, "read")
                    before = durable(self.kit)
                for _ in range(2):
                    result = self.child(*recover, exit_code=3)
                    self.assertEqual(result["error"]["code"], "CAP_OPERATION_CONFLICT")
                    self.assertNotEqual(result["error"]["user_action"], "reconcile")
                    self.assertNotIn(ack["source_id"], json.dumps(result))
                    drafts = self.journal.state()
                    self.assertEqual(list(drafts), [d])
                    self.assertEqual(drafts[d]["request"]["original"]["text"], "different-B")
                    self.assertEqual(drafts[d]["code"], "CAP_OPERATION_CONFLICT")
                    self.assertEqual(drafts[d]["state"], "attention")
                replay = self.child("capture", *args, "original-A")
                self.assertEqual(replay["receipt"], ack)
                self.assertEqual(self.check_capture(original), ack)
                self.assertEqual(durable(self.kit), before)

    def test_r03_conflict_republication_and_evidence(self):
        b = self.binding
        ack = self.f.capture_source(self.req)["receipt"]
        before = durable(self.kit)
        d = self.journal.stage(self.other, b)
        with journal_fault("attention", "failure"):
            lost = self.journal.submit(d, self.f.capture_source, b)
        self.assertFalse(lost["journal_persisted"])
        self.assertEqual(lost["code"], "CAP_OPERATION_CONFLICT")
        view = self.f.get_operation(actor=self.actor, domain_id=self.kit.domain, kind="capture",
                                    operation_id=self.req["capture_operation_id"])
        self.assertEqual(view["receipt"], self.check_capture(self.req))
        history = self.path.read_bytes()
        with patch.object(self.f, "get_operation") as lookup:
            for field in b:
                wrong = dict(b, **{field: "other_id"})
                self.assertEqual(self.journal.reconcile(d, self.f, wrong)["code"], "OP_UNKNOWN_OUTCOME")
            lookup.assert_not_called()
            invalid = [dict(view, state="unknown"), dict(view, state="started"),
                       dict(view, reconciliation_required=True), dict(view, domain_id="other_domain"),
                       dict(view, receipt=None), dict(view, payload_digest="sha256:" + "0" * 64)]
            for change in (dict(capture_operation_id="another"), dict(source_id="actor_other"),
                           dict(outcome="pending"), dict(durability="pending"), dict(revision=True),
                           dict(committed_at="2026-02-31T00:00:00.000Z"), dict(actor="actor_other")):
                invalid.append(dict(view, receipt=dict(ack, **change)))
            for bad in (None, "bad", "sha256:" + "x" * 64):
                invalid.append(dict(view, receipt=dict(ack, payload_digest=bad), payload_digest=bad))
            for evidence in invalid:
                lookup.return_value = evidence
                self.assertEqual(self.journal.reconcile(d, self.f, b)["code"], "OP_UNKNOWN_OUTCOME")
            lookup.side_effect = PrimsError("ADM_RECEIPT_INTEGRITY")
            with self.assertRaises(PrimsError) as error:
                self.journal.reconcile(d, self.f, b)
            self.assertEqual(error.exception.code, "ADM_RECEIPT_INTEGRITY")
        self.assertEqual(self.path.read_bytes(), history)
        for fault in (journal_fault("attention", "fsync"), conflict_readback_error(),
                      journal_fault("attention", "delimiter"), final_check_error("attention")):
            with fault:
                result = self.journal.reconcile(d, self.f, b)
            self.assertFalse(result["journal_persisted"])
            self.assertTrue(result["reconciliation_required"])
            self.assertEqual((result["draft_id"], result["operation_id"]), (d, self.req["capture_operation_id"]))
            self.assertEqual((result["code"], result["user_action"]), ("CAP_OPERATION_CONFLICT", "reconcile"))
            self.assertEqual(self.journal.replay(self.fail, b), [])
        # The final size check failed after LF. A fresh lookup must still
        # publish again even though this reader already sees the marker.
        size = self.path.stat().st_size
        settled = self.child("journal-reconcile", "--draft-id", d, exit_code=3)
        self.assertEqual(settled["error"]["code"], "CAP_OPERATION_CONFLICT")
        self.assertGreater(self.path.stat().st_size, size)
        self.assertEqual(durable(self.kit), before)
        self.revoke(self.actor, "read")
        denied = self.child("journal-reconcile", "--draft-id", d, exit_code=4)
        self.assertEqual(denied["error"]["code"], "CAP_SCOPE_DENIED")
        self.assertNotIn(ack["source_id"], json.dumps(denied))
        self.assertEqual(self.check_capture(self.req), ack)


@contextmanager
def conflict_readback_error():
    """Fail the checked read after the actual conflict write and sync."""
    read, hits = os.read, []

    def reading(fd, size):
        data = read(fd, size)
        if b'"code":"CAP_OPERATION_CONFLICT"' in data:
            hits.append(fd)
            raise OSError("synthetic conflict readback fault")
        return data

    with patch.object(os, "read", reading):
        yield
    assert len(hits) == 1, hits
