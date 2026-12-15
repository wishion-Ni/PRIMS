"""Fixed BD01 cases. The durable oracle is a separate SQLite reader or a full reopen."""
from __future__ import annotations

import io
import json
import sqlite3
from contextlib import closing
from unittest.mock import patch

from prims.cli import main as cli
from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service.capture import DraftJournal
from prims.service.facade import PrimsFacade
from prims.store import held, operations as op, integrity, connection, schema
from prims.store.lifecycle import DB_NAME, fmt_utc
from tests.support import load_fixture
from tests.support.storekit import session, synthetic_store
from tests.wp01 import test_repair_rp02 as rp


def durable(kit):
    with closing(sqlite3.connect(kit.store_dir / DB_NAME)) as reader:
        assert not reader.execute("PRAGMA foreign_key_check").fetchall()
        return {t: reader.execute(f'SELECT * FROM "{t}" ORDER BY rowid').fetchall()
                for (t,) in reader.execute("SELECT name FROM sqlite_master WHERE type='table' "
                                           "AND name NOT LIKE 'sqlite_%' AND name NOT LIKE 'fts_%'")}


class Fault:
    """R03 outcomes and transaction-stage injection. Forward all uninjected calls."""
    def __init__(self, conn, mode):
        self.conn, self.mode = conn, mode
        self.commits, self.dark, self.hit = 0, False, False

    def __getattr__(self, name):
        return getattr(self.conn, name)

    def execute(self, sql, params=()):
        if self.dark:
            raise sqlite3.OperationalError("synthetic readback failure")
        if sql == "COMMIT":
            self.commits += 1
            if self.mode.startswith("after"):
                self.conn.execute(sql)
            if self.mode.startswith(("before", "after")):
                self.hit = True
                self.dark = self.mode.endswith("dark")
                raise sqlite3.OperationalError("synthetic commit failure")
        stage = "INSERT INTO commit_log" if self.mode == "log" else self.mode
        if sql.startswith(stage):
            self.hit = True
            if stage.startswith("BEGIN"):
                self.conn.execute(sql)
            raise sqlite3.OperationalError("synthetic stage failure")
        return self.conn.execute(sql, params)


class Boundary(rp._Kit):
    LABEL = "bd02"
    CATALOG = True

    def decision(self, actor, target, oid="dispose"):
        return dict(self.own(oid), actor=actor, held_id=target, decision="discard", reason="synthetic")

    def unchanged(self, fn, code="AUTH_NOT_FOUND_OR_DENIED"):
        before = durable(self.kit)
        with self.assertRaises(PrimsError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code)
        if code.endswith("DENIED"):
            self.assertEqual(cm.exception.detail, {})
        self.assertEqual(durable(self.kit), before)
        return cm.exception

    def test_t01(self):
        matched = rp.ConsumerProbe.seed_requests(self)[0]
        actor = self.actor_with("read", "propose")
        self.revoke(actor, "read")
        req = self.decision(actor, matched)
        for request in (req, dict(req, decision="fresh_capture")):
            self.unchanged(lambda: held.dispose(self.store, request))
        self.unchanged(lambda: held.view(self.store, actor=actor, domain_id=self.kit.domain, held_id=matched))
        self.assertEqual(self.reopened().execute("SELECT count(*) FROM operation WHERE operation_kind='held_dispose'"
                                                 ).fetchone(), (0,))

    def test_t02(self):
        unmatched = rp.ConsumerProbe.seed_requests(self)[1]
        actor = self.actor_with("read", "propose")
        self.unchanged(lambda: held.dispose(self.store, self.decision(actor, unmatched)))
        self.revoke(self.owner, "read")
        self.unchanged(lambda: held.dispose(self.store, self.decision(self.owner, unmatched)))
        self.grant(self.owner, "read")
        self.assertFalse(held.dispose(self.store, self.decision(self.owner, unmatched))["replayed"])
        self.assertTrue(self.kit.reopen().verify(actor=self.owner)["ok"])

    def test_t03(self):
        matched = rp.ConsumerProbe.seed_requests(self)[0]
        actor = self.actor_with("read", "propose")
        req = self.decision(actor, matched)
        initial = durable(self.kit)
        ack = held.dispose(self.store, req)
        self.kit.reopen()
        self.assertEqual(held.dispose(self.store, req), dict(ack, replayed=True))
        self.unchanged(lambda: held.dispose(self.store, dict(req, decision="fresh_capture")), "OP_CONFLICT")
        self.assertFalse(held.dispose(self.store, dict(req, operation_id="second", decision="fresh_capture"))["replayed"])
        after = durable(self.kit)
        for name in ("held_response", "proposal_request", "request_attempt", "source_capture"):
            self.assertEqual(after[name], initial[name])
        self.assertEqual(len(after["receipt"]), len(initial["receipt"]) + 2)
        self.revoke(actor, "propose")
        self.unchanged(lambda: held.dispose(self.store, dict(req, operation_id="third")))

    def _seed_states(self, actor):
        # Same R03 control, using production DDL. started cannot seal and effect_pending
        # holds a reopened writer, so test in the still-open session after seeding.
        s = session(self.store)
        ident, c = self.store.identity, s.conn
        with s.guard.section():
            for state in ("held", "unknown", "failed_no_effect", "effect_pending"):
                c.execute("BEGIN IMMEDIATE")
                pk = new_id("op")
                seq = c.execute("INSERT INTO commit_log VALUES (NULL,?,'capture',?,?,1,?)",
                                (ident.lineage_id, pk, actor, fmt_utc(self.kit.clock()))).lastrowid
                digest = canonical.digest("prims.capture.request/1", self.kit.capture_request(state, actor=actor))
                c.execute("INSERT INTO operation VALUES (?,?,?,?,NULL,?,'capture',?,?,'started',?,?)",
                          (pk, ident.store_instance_id, ident.lineage_id, self.kit.domain, actor, state, digest, seq, seq))
                if state != "effect_pending":
                    c.execute("INSERT INTO operation_outcome VALUES (?,?,'{}',?)", (pk, op.STATE_CODE[state], seq))
                c.execute("UPDATE operation SET operation_state=? WHERE operation_pk=?", (state, pk))
                c.execute("INSERT INTO commit_seal VALUES (?)", (seq,))
                c.execute("COMMIT")

    def test_t04(self):
        a = self.actor_with("capture", "read", "admit")
        adm = rp.R0205HistoricalEvidenceAuthority.admission(self, a)
        op.run_operation(self.store, adm, rp.admission_body(self, adm))
        self.f.capture_source(self.kit.capture_request("completed", actor=a))
        self._seed_states(a)
        self.revoke(a, "read")
        for oid in ("completed", "held", "unknown", "failed_no_effect", "effect_pending"):
            req = self.kit.capture_request(oid, actor=a)
            for r in (req, self.kit.capture_request(oid, text="changed", actor=a)):
                self.unchanged(lambda: self.f.capture_source(r), "CAP_SCOPE_DENIED")
            self.unchanged(lambda: self.f.get_operation(actor=a, domain_id=self.kit.domain, kind="capture",
                                                        operation_id=oid), "CAP_SCOPE_DENIED")
        self.unchanged(lambda: op.run_operation(self.store, adm, None))
        adm.payload["group_id"] = "grp_syn_changed"
        self.unchanged(lambda: op.run_operation(self.store, adm, None))
        self.grant(a, "read")
        self.unchanged(lambda: op.run_operation(self.store, adm, None), "ADM_OPERATION_CONFLICT")
        for state in ("held", "unknown", "failed_no_effect", "effect_pending"):
            self.unchanged(lambda: self.f.capture_source(self.kit.capture_request(state, actor=a)), op.STATE_CODE[state])
        self.assertEqual(self.kit.reopen().store.mode, "held")

    def test_t05(self):
        a = self.actor_with("capture")
        r = self.kit.capture_request("first", actor=a)
        ack = self.f.capture_source(r)
        changed = self.kit.capture_request("first", text="changed", actor=a)
        self.unchanged(lambda: self.f.capture_source(changed), "CAP_SCOPE_DENIED")
        self.grant(a, "read")
        self.kit.reopen()
        self.assertEqual(self.f.capture_source(r), dict(ack, replayed=True))
        self.assertEqual(self.f.get_operation(actor=a, domain_id=self.kit.domain, kind="capture",
                                              operation_id="first")["receipt"], ack["receipt"])
        self.unchanged(lambda: self.f.capture_source(changed), "CAP_OPERATION_CONFLICT")

    def invoke(self, kind, fn):
        if kind == "ingest":
            return rp.sys_txn(self.store, kind, self.owner, self.kit.domain, lambda db, q, t: fn(db))
        spec = op.OperationSpec("review_edit", new_id("op"), self.kit.domain, self.owner, {})
        return op.run_operation(self.store, spec, lambda ctx: fn(ctx.conn))

    def test_t06(self):
        for kind in ("ingest", "review_edit"):
            for action in (self.f.close,
                           lambda: PrimsFacade.open(self.kit.store_dir, dev_root=self.kit.dev_root),
                           lambda: self.f.capture_source(self.kit.capture_request("child")),
                           lambda: self.f.verify(actor=self.owner),
                           lambda: self.f.refresh_projection(actor=self.owner)):
                def attempt(db):
                    self.assertTrue(session(self.store).lock.held)
                    self.assertFalse(any(hasattr(self.store, key) for key in ("lock", "close", "conn", "guard")))
                    with self.assertRaises(PrimsError):
                        action()
                    self.assertTrue(session(self.store).lock.held)
                    return {}
                self.unchanged(lambda: self.invoke(kind, attempt), "STORE_CONSTRAINT")
        self.assertTrue(self.kit.reopen().verify(actor=self.owner)["ok"])

    def test_t07(self):
        for kind in ("ingest", "review_edit"):
            saved = []
            def observe(db):
                rows = db.execute("SELECT 1 UNION ALL SELECT 2")
                for obj in (self.store, db, rows, iter(rows)):
                    for attr in ("cursor", "connection", "executescript", "commit", "rollback", "guard", "lock"):
                        self.assertFalse(hasattr(obj, attr))
                self.assertEqual(rows.fetchone(), (1,))
                saved.extend((db, iter(rows)))
                return {}
            self.invoke(kind, observe)
            db, rows = saved
            self.assertEqual(list(rows), [(2,)])
            err = self.unchanged(lambda: db.execute("DELETE FROM actor"), "STORE_CONSTRAINT")
            self.assertEqual(err.detail["rule"], "EFFECT_EXPIRED")
        self.assertTrue(self.kit.reopen().verify(actor=self.owner)["ok"])

    def test_t08(self):
        c = session(self.store).conn
        c.execute("SELECT receipt_digest FROM receipt").fetchall()
        for kind in ("ingest", "review_edit"):
            for sql in ("SELECT receipt_digest FROM receipt", "SELECT raw_sha256 FROM held_response",
                        "SELECT original_text FROM source_capture", "UPDATE operation SET state_seq=1",
                        "DELETE FROM receipt", "UPDATE grant_ SET status_seq=1", "CREATE TABLE extra (x)",
                        "INSERT INTO actor VALUES ('actor_demo','person','synthetic',2)", "/* cached */ COMMIT"):
                def swallowed(db):
                    with self.assertRaises(PrimsError):
                        db.execute(sql)
                    return {}
                self.unchanged(lambda: self.invoke(kind, swallowed), "STORE_CONSTRAINT")
        self.assertTrue(self.kit.reopen().verify(actor=self.owner)["ok"])

    def test_t09(self):
        for kind in ("ingest", "actor_create", "capture"):
            for mode in ("before", "after", "before-dark", "after-dark", "log"):
                with self.subTest(kind=kind, mode=mode), synthetic_store("bd02-fault") as k:
                    s, f = session(k.facade.store), k.facade
                    before = durable(k)
                    fault = Fault(s.conn, mode)
                    def ingest(db, seq, now):
                        db.execute("INSERT INTO held_response VALUES (?,NULL,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                                   ("held_demo", f.store.identity.store_instance_id, canonical.text_sha256("{}"),
                                    b"{}", seq))
                        return seq
                    def run():
                        if kind == "ingest":
                            return rp.sys_txn(f.store, kind, k.actor, k.domain, ingest)
                        if kind == "actor_create":
                            return f.create_actor(dict(actor=k.actor, domain_id=k.domain, operation_id="demo",
                                                       actor_kind="person", display_label="Synthetic"))
                        return f.capture_source(k.capture_request("demo"))
                    with patch.object(s, "conn", fault):
                        if mode == "after":
                            result = run()
                        else:
                            with self.assertRaises(PrimsError) as cm:
                                run()
                            e = cm.exception
                            self.assertIs(e.detail["reconciliation_required"], fault.dark)
                            if fault.dark:
                                self.assertEqual((e.outcome, e.code, e.retryable, e.user_action),
                                                 ("unknown", "OP_UNKNOWN_OUTCOME", False, "reconcile"))
                            else:
                                self.assertEqual(e.code, "CAP_NOT_DURABLE" if kind == "capture" else
                                                 "OP_FAILED_NO_EFFECT")
                    self.assertTrue(fault.hit)
                    self.assertEqual(fault.commits, int(mode != "log"))
                    if fault.dark:
                        with self.assertRaises(PrimsError) as closed:
                            f.capture_source(k.capture_request("forbidden"))
                        self.assertEqual(closed.exception.code, "STORE_CLOSED")
                    else:
                        self.assertFalse(s.conn.in_transaction)
                    after = durable(k)
                    if not mode.startswith("after"):
                        self.assertEqual(after, before)
                    else:
                        self.assertEqual(after["commit_seal"], [(1,), (2,)])
                        self.assertEqual(after["commit_log"][-1][2:5:2], (kind, k.actor))
                        table = {"ingest": "held_response", "capture": "source_capture", "actor_create": "actor"}[kind]
                        self.assertEqual(len(after[table]), len(before[table]) + 1)
                        if kind != "ingest":
                            self.assertEqual(after["operation"][-1][7], "demo")
                            self.assertEqual(after["receipt"][-1][-2:], (2, 2))
                    if mode == "log":
                        self.assertFalse(f.capture_source(k.capture_request("followup"))["replayed"])
                    f = k.reopen()
                    if mode == "after":
                        if kind == "ingest":
                            self.assertEqual(result, 2)
                        else:
                            self.assertEqual(f.get_operation(actor=k.actor, domain_id=k.domain, kind=kind,
                                                             operation_id="demo")["receipt"], result["receipt"])
                    self.assertTrue(f.verify(actor=k.actor)["ok"])

    def test_t10(self):
        for stage in ("BEGIN IMMEDIATE", "SELECT s.store_instance_id", "SELECT d.domain_status",
                      "SELECT 1 FROM operation", "log", "INSERT INTO operation", "INSERT INTO source_capture",
                      "INSERT INTO projection_marker", "SELECT lineage_id, txn_kind", "INSERT INTO receipt",
                      "SELECT o.*,r.*", "INSERT INTO commit_seal", "BEGIN", "ROLLBACK"):
            with self.subTest(stage=stage):
                s = session(self.store)
                fault = Fault(s.conn, stage)
                before = durable(self.kit)
                with patch.object(s, "conn", fault), self.assertRaises(PrimsError) as cm:
                    if stage in ("BEGIN", "ROLLBACK"):
                        self.f.status(actor=self.owner)
                    else:
                        self.f.capture_source(self.kit.capture_request("failure"))
                self.assertTrue(fault.hit)
                if stage == "ROLLBACK":
                    self.assertEqual(cm.exception.code, "OP_UNKNOWN_OUTCOME")
                    self.assertTrue(self.store.closed)
                    self.kit.reopen()
                else:
                    self.assertFalse(s.conn.in_transaction)
                self.assertEqual(durable(self.kit), before)
                self.f.capture_source(self.kit.capture_request(new_id("op")))

    def test_t11(self):
        for mode in ("before-dark", "after-dark"):
            journal = DraftJournal(self.kit.case / (mode + ".jsonl"))
            a = self.actor_with("capture", "read")
            ident = self.store.identity
            binding = dict(store_id=ident.store_id, store_instance_id=ident.store_instance_id,
                           lineage_id=ident.lineage_id, actor=a, domain_id=self.kit.domain)
            req = self.kit.capture_request(mode, actor=a)
            draft = journal.stage(req, binding)
            s = session(self.store)
            with patch.object(s, "conn", Fault(s.conn, mode)):
                out = journal.submit(draft, self.f.capture_source, binding)
            self.assertEqual((out["state"], out["operation_id"], out["retryable"]),
                             ("reconciliation_required", mode, False))
            journal = DraftJournal(journal.path)
            self.assertEqual(journal.state()[draft]["request"], req)
            self.assertEqual(journal.pending(), {})
            self.assertEqual(journal.replay(self.fail, binding), [])
            self.assertEqual(journal.submit(draft, self.fail, binding), out)
            self.kit.reopen()
            self.revoke(a, "read")
            self.unchanged(lambda: journal.reconcile(draft, self.f, binding), "CAP_SCOPE_DENIED")
            self.assertEqual(journal.state()[draft]["state"], "reconciliation_required")
            self.grant(a, "read")
            before = durable(self.kit)
            result = journal.reconcile(draft, self.f, binding)
            self.assertEqual(durable(self.kit), before)
            if mode == "before-dark":
                self.assertEqual(result["state"], "retry")
                self.assertEqual(journal.pending()[draft]["request"], req)
                self.assertEqual(journal.replay(self.f.capture_source, binding)[0]["state"], "acknowledged")
            else:
                self.assertEqual(result["state"], "acknowledged")
                self.assertEqual(result["ack"]["capture_operation_id"], mode)
            self.assertEqual(sum(o[7] == mode for o in durable(self.kit)["operation"]), 1)

        # Exercise the real command, including its open/close, both generated and caller IDs.
        self.f.close()
        for supplied in (False, True):
            out = io.StringIO()
            path = self.kit.case / f"cli-{supplied}.jsonl"
            args = ["--dev-root", str(self.kit.dev_root), "capture", "--store", str(self.kit.store_dir),
                    "--actor", self.owner, "--domain", self.kit.domain, "--text", "synthetic"]
            if supplied:
                args.extend(["--operation-id", "cli-bd", "--journal", str(path)])
            original = PrimsFacade.open
            def opened(*args, **kw):
                f = original(*args, **kw)
                s = session(f.store)
                s.conn = Fault(s.conn, "after-dark")
                return f
            with patch.object(PrimsFacade, "open", opened):
                self.assertEqual(cli.main(args, stdout=out), 6, out.getvalue())
            doc = json.loads(out.getvalue())
            self.assertEqual(doc["error"]["code"], "OP_UNKNOWN_OUTCOME")
            self.assertTrue(doc["error"]["detail"]["reconciliation_required"])
            self.assertEqual(doc["operation_id"], "cli-bd" if supplied else doc["generated_operation_id"])
            self.assertEqual(durable(self.kit)["operation"][-1][7], doc["operation_id"])
            if supplied:
                self.assertEqual(DraftJournal(path).pending(), {})
                args = args[:2] + ["journal-reconcile"] + args[3:9] + ["--journal", str(path),
                                                                      "--draft-id", doc["draft_id"]]
                res = io.StringIO()
                self.assertEqual(cli.main(args, stdout=res), 0, res.getvalue())
                self.assertEqual(json.loads(res.getvalue())["result"]["state"], "acknowledged")

    def test_t12(self):
        for key, value in (("seq", 102), ("now", None), ("kind", "capture"), ("operation_id", "shift"),
                           ("domain_id", "dom_other")):
            spec = rp.R0205HistoricalEvidenceAuthority.admission(self, self.owner, "identity-" + key)
            def check(ctx):
                self.assertFalse(any(hasattr(ctx, name) for name in ("store", "spec", "receipt_id", "guard")))
                with self.assertRaises(AttributeError):
                    setattr(ctx, key, value)
                ctx.payload["scope"]["domain_id"] = "dom_other"
                return rp.admission_body(self, spec)(ctx)
            ack = op.run_operation(self.store, spec, check)
            row = durable(self.kit)["commit_log"][-1]
            self.assertEqual(ack.receipt["commit_seq"], row[0])
            self.assertEqual(ack.receipt["scope"], spec.payload["scope"])
            self.assertEqual(ack.receipt["committed_at"], fmt_utc(self.kit.clock(), "milliseconds"))
            self.assertEqual(row[5:], (1, fmt_utc(self.kit.clock())))
        self.assertTrue(self.kit.reopen().verify(actor=self.owner)["ok"])

    def test_t13(self):
        spec = rp.R0205HistoricalEvidenceAuthority.admission(self, self.owner)
        for key in ("receipt_id", "scope", "payload_digest", "commit_seq", "committed_at"):
            def body(ctx):
                facts = rp.admission_body(self, spec)(ctx)
                facts[key] = 102
                return facts
            self.unchanged(lambda: op.run_operation(self.store, spec, body), "ADM_RECEIPT_INTEGRITY")
        spec.payload["scope"]["actor"] = "actor_other"
        self.unchanged(lambda: op.run_operation(self.store, spec, None), "VAL_INVALID")
        self.assertTrue(self.kit.reopen().verify(actor=self.owner)["ok"])

    def test_t14(self):
        fixtures = load_fixture("ds10/receipt.json")
        self.assertEqual(op.receipt_digest("admission", fixtures), rp.ADM_DIGEST)
        # wp01-i1/6 (RP03 F-03): the historical /5 digest sha256:9dc4a022..., the
        # /6 R01 digest sha256:5d6b1e0f..., the RP01 digest sha256:d6a2bfd0...
        # and the RP02 digest sha256:9cc55764... remain historical; the
        # transaction-kind precondition removal changes the candidate identity.
        # wp01-i1/7 (CR07): the frozen /6 digest sha256:e6a9181c... is historical; the
        # matched held/REQ_CONTEXT_STALE outcome changes the candidate identity.
        self.assertEqual(schema.schema_digest(), "sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d")
        for ro in (False, True, False):
            c = session(self.kit.reopen(read_only=ro, full_check=True).store).conn
            self.assertTrue(integrity.schema_matches(c))
            self.assertIsNone(c.isolation_level)
            self.assertEqual(connection.pragma_report(c), dict(foreign_keys=1, journal_mode="wal", synchronous=2,
                                                               trusted_schema=0, recursive_triggers=1))
        spec = rp.R0205HistoricalEvidenceAuthority.admission(self, self.owner, "admission")
        calls = {
            "capture": lambda: self.f.capture_source(self.kit.capture_request("capture"))["receipt"],
            "manual": lambda: self.f.create_record(self.own("manual", label="Synthetic", attributes={},
                               type="instrument", catalog_version=load_fixture("ds10/catalog.json")["version"]))["receipt"],
            "local": lambda: self.f.create_actor(self.own("local", actor_kind="person", display_label="Syn"))["receipt"],
            "admission": lambda: op.run_operation(self.store, spec, rp.admission_body(self, spec)).receipt,
        }
        for profile, call in calls.items():
            receipt = call()
            c = self.reopened()
            row = c.execute("SELECT r.receipt_kind,r.receipt_canonical,r.receipt_digest,r.receipt_id,s.seq,"
                            "o.operation_kind,o.payload_digest,c.committed_utc FROM receipt r JOIN operation o "
                            "USING(operation_pk) JOIN commit_log c USING(operation_pk) JOIN commit_seal s "
                            "ON s.seq=c.seq AND r.commit_seq=s.seq AND o.state_seq=s.seq WHERE o.operation_id=?",
                            (profile,)).fetchone()
            self.assertEqual(row[:3], (profile, canonical.canonical_text(receipt), op.receipt_digest(profile, receipt)))
            self.assertEqual(receipt["committed_at"], fmt_utc(self.kit.clock(), "milliseconds"))
            if profile == "admission":
                self.assertEqual(receipt["receipt_id"], row[3])
            if profile in ("admission", "local"):
                self.assertEqual(receipt["commit_seq"], row[4])
            if profile != "local":
                self.assertEqual(receipt["payload_digest"], row[6])
            self.assertEqual(call(), receipt)
            self.assertEqual(self.f.get_operation(actor=self.owner, domain_id=self.kit.domain, kind=row[5],
                                                  operation_id=profile)["receipt"], receipt)
        self.assertTrue(self.f.verify(actor=self.owner)["ok"])

    def test_t14_rehashed_sequence_is_still_inconsistent(self):
        spec = rp.R0205HistoricalEvidenceAuthority.admission(self, self.owner)
        receipt = op.run_operation(self.store, spec, rp.admission_body(self, spec)).receipt
        receipt["commit_seq"] += 100
        self.f.close()
        # Corruption fixture only. Restore the identical trigger before inspecting.
        with closing(sqlite3.connect(self.kit.store_dir / DB_NAME, isolation_level=None)) as c:
            ddl = c.execute("SELECT sql FROM sqlite_master WHERE name='receipt_immutable'").fetchone()[0]
            c.execute("DROP TRIGGER receipt_immutable")
            c.execute("UPDATE receipt SET receipt_canonical=?, receipt_digest=? WHERE receipt_id=?",
                      (canonical.canonical_text(receipt), op.receipt_digest("admission", receipt),
                       receipt["receipt_id"]))
            c.execute(ddl)
        self.kit.reopen()
        self.assertEqual(self.f.verify(actor=self.owner)["digest_mismatches"], {"receipt": 1})
        self.unchanged(lambda: op.run_operation(self.store, spec, None), "ADM_RECEIPT_INTEGRITY")
        self.unchanged(lambda: self.f.get_operation(actor=self.owner, domain_id=self.kit.domain,
                                                   operation_id=spec.operation_id, kind="admission"),
                       "ADM_RECEIPT_INTEGRITY")
