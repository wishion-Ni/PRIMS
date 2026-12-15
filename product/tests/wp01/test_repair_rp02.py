"""RP02 regressions for review R1-I01-R02 (nine blocker groups) and the synthetic consumer probe.

One class per group: the repaired behaviour (negative cases), checked against persisted state after a
reopen where a write could have happened, and the legal positive path. The same cases run against the
reviewed tree in ``rp02_probe.py`` (DEFECT there, FIXED here). Synthetic stores only.
"""

from __future__ import annotations

import itertools
import sqlite3
import unittest
from unittest.mock import patch

from prims.core import canonical
from prims.core import contracts as C
from prims.core.errors import CODES, PrimsError
from prims.core.ids import new_id
from prims.service import records
from prims.store import held, operations, schema
from prims.store.lifecycle import fmt_utc
from tests.support.storekit import session
from tests.support import design_doc, load_fixture
from tests.support.rawdb import PROFILE, T0, RawDB
from tests.support.storekit import synthetic_store
from tests.wp01.test_authority_operations import table_counts

ADM_DIGEST = "sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9"


class _Kit(unittest.TestCase):
    LABEL = "rp02"
    CATALOG = False

    def setUp(self) -> None:
        cm = synthetic_store(self.LABEL, catalog=self.CATALOG)
        self.kit = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)

    @property
    def f(self):
        return self.kit.facade

    @property
    def store(self):
        return self.kit.facade.store

    @property
    def owner(self):
        return self.kit.actor

    def own(self, op_id: str, **extra) -> dict:
        return dict(actor=self.owner, domain_id=self.kit.domain, operation_id=op_id, **extra)

    def actor_with(self, *caps: str, label: str = "Synthetic Restricted") -> str:
        a = self.f.create_actor(self.own(new_id("op")[3:15], actor_kind="person", display_label=label))
        a = a["receipt"]["actor_id"]
        for cap in caps:
            self.f.issue_grant(self.own(new_id("op")[3:15], grantee=a, capability=cap))
        return a

    def grant(self, grantee: str, cap: str, domain: str | None = None) -> None:
        self.f.issue_grant(dict(actor=self.owner, domain_id=domain or self.kit.domain,
                                operation_id=new_id("op")[3:15], grantee=grantee, capability=cap))

    def revoke(self, grantee: str, cap: str, domain: str | None = None) -> None:
        self.f.revoke_grant(dict(actor=self.owner, domain_id=domain or self.kit.domain,
                                 operation_id=new_id("op")[3:15], grantee=grantee, capability=cap))

    def reopened(self) -> sqlite3.Connection:
        """Persisted state, read through a fresh open (not the handle that ran the call)."""
        return session(self.kit.reopen().store).conn

    def commits_after(self, conn, seq: int) -> list:
        return conn.execute("SELECT c.txn_kind, c.actor_id, s.seq IS NOT NULL FROM commit_log c LEFT JOIN commit_seal s "
                            "USING (seq) WHERE c.seq > ? ORDER BY c.seq", (seq,)).fetchall()

    def max_seq(self, conn=None) -> int:
        return (conn or session(self.store).conn).execute("SELECT max(seq) FROM commit_log").fetchone()[0]

    def refused(self, fn, code: str, **detail) -> PrimsError:
        before = table_counts(session(self.store).conn)
        with self.assertRaises(PrimsError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code, cm.exception.as_dict())
        for key, value in detail.items():
            self.assertEqual(cm.exception.detail.get(key), value, cm.exception.as_dict())
        self.assertEqual(table_counts(session(self.store).conn), before)
        self.assertFalse(session(self.store).conn.in_transaction)
        return cm.exception


def sys_txn(store, kind, actor, domain, body=lambda conn, seq, now: seq, **kw):
    return operations.run_system_transaction(store, kind, actor_id=actor, domain_id=domain, body=body, **kw)


# ---------------------------------------------------------------------------
# R02-01 (P0): system transaction authority is fixed by the transaction kind


class R0201SystemTransactionAuthority(_Kit):
    LABEL = "rp02-01"

    def test_capability_is_derived_from_the_kind_and_checked_before_the_callback(self) -> None:
        reader = self.actor_with("read")
        start = self.max_seq()
        called = []

        def spy(conn, seq, now):
            called.append(seq)
            return seq
        for kind in operations.SYSTEM_TXN_KINDS:
            self.assertEqual(operations.SYSTEM_TXN_CAPABILITY[kind], "propose")
            with self.subTest(kind=kind, case="substituted capability"):
                for cap in ("read", "search", "capture", "admit"):
                    self.refused(lambda: sys_txn(self.store, kind, self.owner, self.kit.domain, spy, capability=cap),
                                 "STORE_CONSTRAINT", rule="SYSTEM_TXN_CAPABILITY")
            with self.subTest(kind=kind, case="insufficient authority"):
                self.refused(lambda: sys_txn(self.store, kind, reader, self.kit.domain, spy),
                             "AUTH_NOT_FOUND_OR_DENIED")
                self.refused(lambda: sys_txn(self.store, kind, reader, self.kit.domain, spy, capability="propose"),
                             "AUTH_NOT_FOUND_OR_DENIED")
        self.assertEqual(called, [])
        # Legal: propose authority, with the capability omitted or stated exactly.
        seqs = [sys_txn(self.store, "request", self.owner, self.kit.domain, spy),
                sys_txn(self.store, "dispatch", self.owner, self.kit.domain, spy, capability="propose"),
                sys_txn(self.store, "ingest", self.owner, self.kit.domain, spy)]
        self.assertEqual(called, seqs)
        conn = self.reopened()
        self.assertEqual(self.commits_after(conn, start)[-3:], [("request", self.owner, 1), ("dispatch", self.owner, 1),
                                                                ("ingest", self.owner, 1)])
        self.assertNotIn(reader, [a for _k, a, _s in self.commits_after(conn, start)])
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])


# ---------------------------------------------------------------------------
# R02-02 (P0): structural transaction ownership


class R0202TransactionOwnership(_Kit):
    LABEL = "rp02-02"

    def attack_cases(self):
        store = self.store
        f = self.f

        def nested_after_rollback(conn):
            try:
                session(store).conn.rollback()
            except Exception:
                pass
            try:
                f.capture_source(self.kit.capture_request("rp02-child"))
            except PrimsError:
                pass
        return {
            "comment rollback": ("TRANSACTION_CONTROL", lambda conn: conn.execute("/* note */ ROLLBACK")),
            "line comment commit": ("TRANSACTION_CONTROL", lambda conn: conn.execute("-- done\nCOMMIT")),
            "comment savepoint": ("TRANSACTION_CONTROL", lambda conn: conn.execute("/* s */ SAVEPOINT s")),
            "store handle commit": ("TRANSACTION_CONTROL", lambda conn: session(store).conn.commit()),
            "store handle rollback": ("TRANSACTION_CONTROL", lambda conn: session(store).conn.rollback()),
            "store handle executescript": ("TRANSACTION_CONTROL", lambda conn: session(store).conn.executescript("SELECT 1;")),
            "cursor executescript": ("TRANSACTION_CONTROL",
                                     lambda conn: session(store).conn.execute("SELECT 1").executescript("SELECT 1;")),
            "rollback then nested kernel entry": ("TRANSACTION_CONTROL", nested_after_rollback),
            "premature seal": ("KERNEL_RESERVED", lambda conn: conn.execute(
                "INSERT INTO commit_seal VALUES ((SELECT max(seq) FROM commit_log))")),
            "commit_log rewrite": ("KERNEL_RESERVED", lambda conn: conn.execute(
                "UPDATE commit_log SET actor_id = actor_id")),
            "pragma": ("CONNECTION_CONTROL", lambda conn: conn.execute("PRAGMA recursive_triggers = OFF")),
            "attach": ("CONNECTION_CONTROL", lambda conn: conn.execute("ATTACH DATABASE ':memory:' AS x")),
            "drop guard trigger": ("SCHEMA_CONTROL", lambda conn: conn.execute("DROP TRIGGER commit_seal_insert")),
        }

    def test_bypasses_are_refused_in_both_primitives_and_nothing_persists(self) -> None:
        start = self.max_seq()
        for name, (rule, attack) in self.attack_cases().items():
            for primitive in ("system", "operation"):
                with self.subTest(case=name, primitive=primitive):
                    if primitive == "system":
                        def body(conn, seq, now, attack=attack):
                            attack(conn)
                            return "returned"
                        run = lambda body=body: sys_txn(self.store, "ingest", self.owner, self.kit.domain, body)
                    else:
                        def body(ctx, attack=attack):
                            attack(ctx.conn)
                            return {}
                        spec = operations.OperationSpec("review_edit", new_id("op")[3:15], self.kit.domain,
                                                        self.owner, {"rp02": name})
                        run = lambda spec=spec, body=body: operations.run_operation(self.store, spec, body)
                    self.refused(run, "STORE_CONSTRAINT", rule=rule)
                    self.assertFalse(session(self.store).guard.busy)
        conn = self.reopened()
        self.assertEqual(self.commits_after(conn, start), [])
        self.assertEqual(conn.execute("SELECT count(*) FROM source_capture").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT count(*) FROM sqlite_master WHERE name = 'commit_seal_insert'"
                                      ).fetchone()[0], 1)

    def test_a_swallowed_refusal_still_aborts_and_results_expose_no_connection(self) -> None:
        start = self.max_seq()
        seen = {}

        def body(conn, seq, now):
            rows = conn.execute("SELECT 1")
            seen["connection"] = hasattr(rows, "connection")
            seen["rows"] = rows.fetchall()
            try:
                conn.execute("/* quiet */ COMMIT")
            except PrimsError:
                pass
            return "returned"
        self.refused(lambda: sys_txn(self.store, "ingest", self.owner, self.kit.domain, body),
                     "STORE_CONSTRAINT", rule="TRANSACTION_CONTROL")
        self.assertEqual(seen, {"connection": False, "rows": [(1,)]})
        self.assertEqual(self.commits_after(self.reopened(), start), [])

    def test_nested_entry_is_refused_by_kernel_state_not_in_transaction(self) -> None:
        start = self.max_seq()
        states = []

        def body(conn, seq, now):
            states.append((session(self.store).guard.mode, session(self.store).guard.busy))
            sys_txn(self.store, "ingest", self.owner, self.kit.domain)
        self.refused(lambda: sys_txn(self.store, "ingest", self.owner, self.kit.domain, body),
                     "STORE_CONSTRAINT", rule="NESTED_TRANSACTION")
        self.assertEqual(states, [("body", True)])
        self.assertEqual(self.commits_after(self.reopened(), start), [])

    def test_reserved_tables_are_kernel_only_outside_transactions_too(self) -> None:
        conn = session(self.store).conn
        for sql in ("INSERT INTO commit_seal VALUES (999999)", "DELETE FROM commit_seal",
                    "UPDATE commit_log SET actor_id = actor_id"):
            with self.subTest(sql=sql), self.assertRaisesRegex(sqlite3.DatabaseError, "not authorized"):
                conn.execute(sql)
        self.assertFalse(conn.in_transaction)

    def test_legal_rollback_and_sequential_transactions(self) -> None:
        start = self.max_seq()

        def failing(conn, seq, now):
            conn.execute("INSERT INTO held_response VALUES (?,NULL,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                         (new_id("held"), self.store.identity.store_instance_id, "sha256:" + "ab" * 32, b"{}", seq))
            raise ValueError("synthetic callback failure")
        with self.assertRaises(ValueError):
            sys_txn(self.store, "ingest", self.owner, self.kit.domain, failing)
        self.assertFalse(session(self.store).guard.busy)
        seqs = [sys_txn(self.store, k, self.owner, self.kit.domain) for k in ("request", "dispatch", "ingest")]
        cap = self.f.capture_source(self.kit.capture_request("rp02-legal"))
        conn = self.reopened()
        self.assertEqual(seqs, [start + 1, start + 2, start + 3])
        self.assertEqual(self.commits_after(conn, start), [("request", self.owner, 1), ("dispatch", self.owner, 1),
                                                           ("ingest", self.owner, 1), ("capture", self.owner, 1)])
        self.assertEqual(conn.execute("SELECT count(*) FROM held_response").fetchone()[0], 0)
        self.assertEqual(conn.execute("SELECT count(*) FROM source_capture WHERE source_id = ?",
                                      (cap["receipt"]["source_id"],)).fetchone()[0], 1)


# ---------------------------------------------------------------------------
# R02-03: truthful COMMIT outcomes


class _CommitFault:
    """Wraps the store connection: ``after`` raises after a real COMMIT, ``before`` instead of it, ``dark``
    instead of it and on every later statement (nothing can be read back)."""

    def __init__(self, conn, mode: str) -> None:
        self._c, self.mode, self.commits, self.dark = conn, mode, 0, False

    def __getattr__(self, name):
        return getattr(self._c, name)

    @property
    def in_transaction(self):
        return self._c.in_transaction

    def execute(self, sql, params=()):
        if self.dark:
            raise sqlite3.OperationalError("synthetic: store unreadable")
        if sql == "COMMIT":
            self.commits += 1
            if self.mode == "after":
                self._c.execute(sql)
            elif self.mode == "dark":
                self.dark = True
            raise sqlite3.OperationalError("synthetic commit error")
        return self._c.execute(sql, params)


class R0203TruthfulCommitOutcome(_Kit):
    LABEL = "rp02-03"

    def with_fault(self, mode, call):
        real = session(self.store).conn
        fault = session(self.store).conn = _CommitFault(real, mode)
        try:
            return fault, call()
        finally:
            session(self.store).conn = real

    def held_body(self, held_id):
        def body(conn, seq, now):
            conn.execute("INSERT INTO held_response VALUES (?,NULL,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                         (held_id, self.store.identity.store_instance_id, "sha256:" + "ab" * 32, b"{}", seq))
            return held_id
        return body

    def test_error_after_an_actual_commit_reports_the_verified_commit(self) -> None:
        start = self.max_seq()
        fault, result = self.with_fault("after", lambda: sys_txn(self.store, "ingest", self.owner, self.kit.domain,
                                                                 self.held_body("held_rp02commit")))
        self.assertEqual((result, fault.commits), ("held_rp02commit", 1))
        fault, op = self.with_fault("after", lambda: self.f.capture_source(self.kit.capture_request("rp02-after")))
        self.assertFalse(op["replayed"])
        conn = self.reopened()
        self.assertEqual(self.commits_after(conn, start), [("ingest", self.owner, 1), ("capture", self.owner, 1)])
        self.assertEqual(conn.execute("SELECT count(*) FROM held_response WHERE held_id = 'held_rp02commit'"
                                      ).fetchone()[0], 1)
        self.assertEqual(conn.execute("SELECT count(*) FROM source_capture WHERE source_id = ?",
                                      (op["receipt"]["source_id"],)).fetchone()[0], 1)

    def test_error_before_commit_is_a_verified_no_effect(self) -> None:
        start = self.max_seq()
        for name, call, code in (
                ("system", lambda: sys_txn(self.store, "ingest", self.owner, self.kit.domain,
                                           self.held_body("held_rp02before")), "OP_FAILED_NO_EFFECT"),
                ("operation", lambda: self.f.create_actor(self.own("rp02-before", actor_kind="person",
                                                                   display_label="Synthetic Before")),
                 "OP_FAILED_NO_EFFECT"),
                ("capture", lambda: self.f.capture_source(self.kit.capture_request("rp02-before")),
                 "CAP_NOT_DURABLE")):
            with self.subTest(primitive=name):
                with self.assertRaises(PrimsError) as cm:
                    self.with_fault("before", call)
                self.assertEqual(cm.exception.code, code)
                self.assertIs(cm.exception.detail["reconciliation_required"], False)
        conn = self.reopened()
        self.assertEqual(self.commits_after(conn, start), [])
        self.assertEqual(conn.execute("SELECT count(*) FROM held_response").fetchone()[0], 0)

    def test_unreadable_outcome_is_unknown_and_never_retried(self) -> None:
        start = self.max_seq()
        real = session(self.store).conn
        fault = session(self.store).conn = _CommitFault(real, "dark")
        try:
            with self.assertRaises(PrimsError) as cm:
                sys_txn(self.store, "dispatch", self.owner, self.kit.domain)
        finally:
            session(self.store).conn = real
        self.assertEqual(cm.exception.code, "OP_UNKNOWN_OUTCOME")
        self.assertIs(cm.exception.detail["reconciliation_required"], True)
        self.assertEqual(fault.commits, 1)  # no automatic retry of an ambiguous dispatch
        self.assertTrue(real.in_transaction)  # the commit never ran; the synthetic fault also blocked ROLLBACK
        real.execute("ROLLBACK")
        self.assertEqual(self.commits_after(self.reopened(), start), [])


# ---------------------------------------------------------------------------
# R02-04: identifier claims are de-duplicated before the SQL limit


class R0204IdentifierDeduplication(_Kit):
    LABEL = "rp02-04"
    CATALOG = True

    def test_repeated_claims_of_one_record_do_not_hide_other_records(self) -> None:
        # The review's dataset: sequential record ids, so the record with four claims sorts first.
        counter = itertools.count(1)
        fixed = patch.object(records, "new_id",
                             lambda p: "rec_" + format(next(counter), "032x") if p == "rec" else new_id(p))
        fixed.start()
        self.addCleanup(fixed.stop)
        version = load_fixture("ds10/catalog.json")["version"]

        def record(i, namespaces):
            return self.f.create_record(self.own(f"dup-{i}", catalog_version=version, type="instrument",
                                                 label=f"Synthetic {i}", attributes={}, aliases=[],
                                                 identifiers=[{"scheme": "lot", "value": "DUP99",
                                                               "issuer_namespace": f"n{j}"} for j in namespaces]
                                                 ))["receipt"]["record_id"]
        ids = [record(0, range(4))] + [record(i, [0]) for i in (1, 2, 3)]
        self.assertEqual(ids, sorted(ids))
        for limit, count, truncated in ((2, 2, True), (4, 4, False), (10, 4, False)):
            with self.subTest(limit=limit):
                out = self.f.find_candidates(actor=self.owner, domain_id=self.kit.domain, mention="DUP99",
                                             limit=limit, type_keys=["instrument"])
                self.assertEqual([i["object_id"] for i in out["items"]], ids[:count])
                self.assertEqual({(i["match_class"], i["matched_value"]) for i in out["items"]},
                                 {("identifier", "DUP99")})
                self.assertEqual((out["truncated"], out["coverage"]["complete_within_scope"]), (truncated, True))
        conn = session(self.store).conn
        trace = []
        conn.set_trace_callback(trace.append)
        self.f.find_candidates(actor=self.owner, domain_id=self.kit.domain, mention="DUP99", limit=2,
                               type_keys=["instrument"])
        conn.set_trace_callback(None)
        probes = [sql for sql in trace if "FROM identifier_claim c" in sql]
        self.assertTrue(probes)
        for sql in probes:
            plan = [row[3] for row in conn.execute("EXPLAIN QUERY PLAN " + sql)]
            self.assertTrue(any("identifier_claim_value" in p for p in plan), plan)
            self.assertFalse(any("TEMP B-TREE" in p for p in plan), plan)


# ---------------------------------------------------------------------------
# R02-05 (P0): historical evidence needs current read as well as the operation capability


class R0205HistoricalEvidenceAuthority(_Kit):
    LABEL = "rp02-05"

    def admission(self, actor, op_id="adm-rp02-hist"):
        ident = self.store.identity
        fx = load_fixture("ds10/admission_operation.json")
        scope = {"issuer": "cli", "actor": actor, "domain_id": self.kit.domain,
                 "store_instance_id": ident.store_instance_id, "lineage_id": ident.lineage_id,
                 "operation_kind": "admission"}
        payload = dict(fx, operation_id=op_id, scope=scope)
        return operations.OperationSpec("admission", op_id, self.kit.domain, actor, payload)

    def test_revocation_of_read_admit_or_both_denies_replay_and_lookup_and_restoration_works(self) -> None:
        a = self.actor_with("read", "admit", label="Synthetic Admitter")
        spec = self.admission(a)
        first = operations.run_operation(self.store, spec, admission_body(self, spec))
        lookup = lambda: self.f.get_operation(actor=a, domain_id=self.kit.domain, kind="admission",
                                              operation_id=spec.operation_id)
        replay = lambda: operations.run_operation(self.store, spec, lambda ctx: 1 / 0)
        self.assertEqual(lookup()["receipt"], first.receipt)
        self.assertEqual(replay().receipt, first.receipt)
        for revoked in (("read",), ("admit",), ("read", "admit")):
            with self.subTest(revoked=revoked):
                for cap in revoked:
                    self.revoke(a, cap)
                for call in (lookup, replay):
                    err = self.refused(call, "AUTH_NOT_FOUND_OR_DENIED")
                    self.assertEqual(err.detail, {})  # no receipt, link or state information
                for cap in revoked:
                    self.grant(a, cap)
                self.assertEqual(lookup()["receipt"], first.receipt)
                self.assertEqual(replay().receipt, first.receipt)
        conn = self.reopened()  # durable history is untouched by any revocation
        self.assertEqual(conn.execute("SELECT receipt_digest FROM receipt WHERE receipt_id = ?",
                                      (first.receipt["receipt_id"],)).fetchone()[0],
                         operations.receipt_digest("admission", first.receipt))

    def test_capture_only_actor_keeps_its_first_acknowledgment(self) -> None:
        b = self.actor_with("capture", label="Synthetic Capturer")
        req = self.kit.capture_request("rp02-capture-only", actor=b)
        ack = self.f.capture_source(req)
        self.assertFalse(ack["replayed"])
        self.assertTrue(ack["receipt"]["source_id"])
        self.refused(lambda: self.f.capture_source(req), "CAP_SCOPE_DENIED")
        self.refused(lambda: self.f.get_operation(actor=b, domain_id=self.kit.domain, kind="capture",
                                                  operation_id="rp02-capture-only"), "CAP_SCOPE_DENIED")
        self.grant(b, "read")
        self.assertEqual(self.f.capture_source(req)["receipt"], ack["receipt"])


def admission_body(case, spec, mutate=None, **proposal_over):
    fx = load_fixture("ds10/receipt.json")

    def body(ctx):
        if mutate:
            mutate(spec, ctx)
        p = spec.payload
        proposal = dict(fx["proposal"], proposal_id=p["proposal_id"], revision=p["proposal_revision"],
                        group_id=p["group_id"])
        proposal.update(proposal_over)
        return {"proposal": proposal,
                "context_digest": fx["context_digest"], "authority_binding_digest": fx["authority_binding_digest"],
                "records": [], "relations": [], "source_links": [], "unanchored_evidence": []}
    return body


# ---------------------------------------------------------------------------
# R02-06: immutable admission binding


class R0206AdmissionBinding(R0205HistoricalEvidenceAuthority):
    LABEL = "rp02-06"

    def test_historical_ds10_digests_reproduce(self) -> None:
        fx = load_fixture("ds10/receipt.json")
        self.assertEqual(operations.receipt_digest("admission", fx), ADM_DIGEST)
        self.assertEqual(canonical.digest("prims.admission.operation/1", load_fixture("ds10/admission_operation.json")),
                         fx["payload_digest"])

    def test_malformed_operations_are_refused_before_any_transaction(self) -> None:
        canon = {2 ** 53 + 1: "CANON_INT_RANGE", 1.0: "CANON_FLOAT_FORBIDDEN"}  # the canonical profile, first
        bad = {"proposal_revision": (True, False, 0, -1, 2 ** 53 + 1, 1.0, "1"),
               "proposal_id": ("grp_syn_001", "prop", "", 7), "group_id": ("prop_syn_measure", None),
               "group_digest": ("sha256:" + "AB" * 32, "sha256:00", "md5:" + "0" * 32)}
        for field, values in bad.items():
            for value in values:
                with self.subTest(field=field, value=value):
                    spec = self.admission(self.owner, op_id=f"adm-bad-{field[:6]}")
                    spec.payload[field] = value
                    code = canon.get(value, "VAL_INVALID") if type(value) in (int, float) else "VAL_INVALID"
                    extra = {"field": field} if code == "VAL_INVALID" else {}
                    self.refused(lambda: operations.run_operation(self.store, spec, admission_body(self, spec)),
                                 code, **extra)

    def test_receipts_must_bind_the_snapshot_with_exact_types(self) -> None:
        for name, over in (("bool revision", {"revision": True}), ("bool generation", {"review_generation": True}),
                           ("zero generation", {"review_generation": 0}), ("bad approval", {"approval_id": "grp_x"}),
                           ("bad group key", {"group_key": "G 1"})):
            with self.subTest(case=name):
                spec = self.admission(self.owner, op_id="adm-receipt-" + name.replace(" ", "-"))
                self.refused(lambda: operations.run_operation(self.store, spec, admission_body(self, spec, **over)),
                             "ADM_RECEIPT_INTEGRITY", field="proposal")

    def test_callback_mutation_cannot_rebind_the_operation(self) -> None:
        spec = self.admission(self.owner, op_id="adm-mutating")

        def rebind(spec, ctx):
            spec.payload["group_id"] = "grp_syn_different"
            ctx.payload["group_id"] = "grp_syn_different"
        self.refused(lambda: operations.run_operation(self.store, spec, admission_body(self, spec, rebind)),
                     "ADM_RECEIPT_INTEGRITY")
        # The callback may scribble on its copies, but a receipt bound to the snapshot commits that snapshot.
        spec = self.admission(self.owner, op_id="adm-mutating-2")
        fx = load_fixture("ds10/receipt.json")
        frozen = dict(spec.payload)

        def scribble_then_bind(ctx):
            spec.payload["proposal_revision"] = 9
            ctx.payload["proposal_revision"] = 9
            return admission_body(self, operations.OperationSpec("admission", spec.operation_id, spec.domain_id,
                                                                 spec.actor_id, frozen))(ctx)
        result = operations.run_operation(self.store, spec, scribble_then_bind)
        self.assertEqual(result.receipt["proposal"]["revision"], fx["proposal"]["revision"])
        conn = self.reopened()
        self.assertEqual(conn.execute("SELECT payload_digest FROM operation WHERE operation_id = 'adm-mutating-2'"
                                      ).fetchone()[0], canonical.digest("prims.admission.operation/1", frozen))
        self.assertEqual(conn.execute("SELECT count(*) FROM operation WHERE operation_id = 'adm-mutating'"
                                      ).fetchone()[0], 0)

    def test_valid_admission_commits_and_replays(self) -> None:
        spec = self.admission(self.owner, op_id="adm-valid")
        first = operations.run_operation(self.store, spec, admission_body(self, spec))
        self.assertTrue(operations.run_operation(self.store, spec, lambda ctx: 1 / 0).replayed)
        self.assertEqual(self.f.verify(actor=self.owner)["ok"], True)
        self.assertEqual(first.receipt["payload_digest"], canonical.digest("prims.admission.operation/1", spec.payload))


# ---------------------------------------------------------------------------
# R02-07: lifecycle and issuer integrity (actual DDL, raw SQL)


class StagedCopy(RawDB):
    """A recovery-candidate copy in ``staging`` (the only kind of lineage that admits 'migrate'). I-1 has no
    path that creates one, so the fixture drops the genesis-role trigger on this scratch database only;
    every rule under test is the actual DDL."""

    def __init__(self) -> None:
        super().__init__(genesis=False)
        self.conn.execute("DROP TRIGGER store_meta_insert")
        c = self.conn
        c.execute("BEGIN IMMEDIATE")
        op = self.nid("op")
        c.execute("INSERT INTO commit_log(lineage_id, txn_kind, operation_pk, actor_id, policy_revision, committed_utc) "
                  "VALUES (?,?,?,?,1,?)", (self.lin, "genesis", op, self.actor, T0))
        seq = self.max_seq()
        self.x("INSERT INTO operation_issuer VALUES ('cli', 'developer command line', ?)", seq)
        self.x("INSERT INTO actor VALUES (?, 'person', 'Synthetic Owner', ?)", self.actor, seq)
        self.x("INSERT INTO lineage(lineage_id, store_id, store_instance_id, writer_generation, origin_kind, "
               "origin_operation_pk, parent_lineage_id, parent_cutoff_seq, parent_snapshot_digest, "
               "ancestry_unknown_reason, created_utc, created_seq) VALUES (?,?,?,1,'recovery_candidate',?,NULL,NULL,"
               "NULL,'synthetic staged copy',?,?)", self.lin, self.store, self.inst, op, T0, seq)
        self.x("INSERT INTO store_meta VALUES (1,?,?,'recovery_candidate',?,1,?,?,1,?,?)",
               self.store, self.inst, self.lin, PROFILE, PROFILE, T0, seq)
        self.x("INSERT INTO writer_designation VALUES (?, 'staging', ?, ?)", self.lin, seq, seq)
        self._insert_domain(self.d1, "Synthetic Domain 1", 1, seq)
        self.insert_operation(op, "genesis", seq, domain=self.d1, issuer="cli", actor=self.actor, op_id=op)
        self.x("INSERT INTO schema_migration VALUES (1, NULL, ?, 'test', ?, 'genesis', ?)", schema.schema_digest(),
               seq, seq)
        self.insert_receipt(op, seq)
        self.seal(seq)
        c.execute("COMMIT")


class R0207LifecycleAndIssuer(unittest.TestCase):
    def setUp(self) -> None:
        self.db = RawDB()
        self.addCleanup(self.db.conn.close)

    def refused(self, rule, fn, db=None):
        db = db or self.db
        before = table_counts(db.conn)
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            fn()
        self.assertIn(f"PRIMS:{rule}", str(cm.exception))
        if db.conn.in_transaction:
            db.conn.execute("ROLLBACK")
        self.assertEqual(table_counts(db.conn), before)

    def in_txn(self, kind, sql, *args, db=None):
        db = db or self.db

        def run():
            with db.txn(kind, kind) as t:
                db.x(sql.replace("@seq", str(t.seq)), *args)
        return run

    def designation(self):
        return self.db.one("SELECT designation_state FROM writer_designation")

    def test_designation_transitions_need_a_lifecycle_transaction_kind(self) -> None:
        for kind in ("manual_create", "capture", "grant_issue", "policy_revise"):
            for state in ("quiescing", "recovery_isolated", "blocked"):
                with self.subTest(kind=kind, state=state):
                    self.refused("DESIGNATION_TXN", self.in_txn(
                        kind, f"UPDATE writer_designation SET designation_state = '{state}', state_seq = @seq"))
        self.assertEqual(self.designation(), "active")

    def test_composed_lifecycle_issuer_chain_is_cut_at_each_step(self) -> None:
        # Step 1 (reviewed bypass): reach a recovery designation through an ordinary transaction.
        self.refused("DESIGNATION_TXN", self.in_txn(
            "manual_create", "UPDATE writer_designation SET designation_state = 'recovery_isolated', state_seq = @seq"))
        # Step 2: even on a lineage that does admit 'migrate', no issuer without applied migration evidence,
        # and no migrate commit without its migration row.
        staged = StagedCopy()
        self.addCleanup(staged.conn.close)
        self.refused("ISSUER_MIGRATION_EVIDENCE", self.in_txn(
            "migrate", "INSERT INTO operation_issuer VALUES ('aux', 'synthetic', @seq)", db=staged), db=staged)
        self.refused("MIGRATION_UNRECORDED", self.in_txn("migrate", "SELECT 1", db=staged), db=staged)
        # Step 3: so no operation scope can be widened through a new issuer.
        self.assertRaises(sqlite3.IntegrityError, self._op_under_issuer, "aux")
        self.assertEqual(self.db.conn.execute("SELECT issuer FROM operation_issuer").fetchall(), [("cli",)])
        # Legal: a recorded schema advance may register an issuer in the same migrate transaction.
        with staged.txn("migrate", "migrate") as t:
            staged.x("INSERT INTO schema_migration VALUES (2, 1, ?, 'test', ?, 'applied', ?)", "sha256:" + "ab" * 32,
                     t.seq, t.seq)
            staged.x("UPDATE store_meta SET schema_version = 2")
            staged.x("INSERT INTO operation_issuer VALUES ('aux', 'synthetic', ?)", t.seq)
        self.assertEqual(staged.conn.execute("SELECT issuer FROM operation_issuer ORDER BY issuer").fetchall(),
                         [("aux",), ("cli",)])

    def _op_under_issuer(self, issuer):
        with self.db.txn("manual_create", "manual_create", op_id="same", issuer=issuer):
            pass

    def retirement_row(self, t):
        self.db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)", self.db.lin, t.seq - 1,
                  "sha256:" + "0a" * 32, t.op, T0, t.seq)

    def quiesce(self):
        with self.db.txn("retire", "retire") as t:
            self.db.x("UPDATE writer_designation SET designation_state = 'quiescing', state_seq = ?", t.seq)

    def test_incomplete_retirements_are_refused_at_the_seal(self) -> None:
        # A retirement row while the designation is still active: ordinary capture would continue.
        def row_only():
            with self.db.txn("retire", "retire") as t:
                self.retirement_row(t)
        self.refused("RETIREMENT_INCOMPLETE", row_only)
        self.db.capture(self.db.d1)  # still an ordinary active store, with nothing half-retired
        self.assertEqual((self.designation(), self.db.count("lineage_retirement")), ("active", 0))
        self.quiesce()

        def retired_without_role():
            with self.db.txn("retire", "retire") as t:
                self.retirement_row(t)
                self.db.x("UPDATE writer_designation SET designation_state = 'retired', state_seq = ?", t.seq)
        self.refused("RETIREMENT_INCOMPLETE", retired_without_role)

        def row_while_quiescing():  # the first step of the review's self-partial chain
            with self.db.txn("retire", "retire") as t:
                self.retirement_row(t)
        self.refused("RETIREMENT_INCOMPLETE", row_while_quiescing)

        def self_successor():
            with self.db.txn("retire", "retire") as t:
                self.retirement_row(t)
                self.db.x("UPDATE lineage_retirement SET successor_lineage_id = lineage_id")
        self.refused("RETIREMENT_SUCCESSOR_SELF", self_successor)
        self.assertEqual(self.designation(), "quiescing")

    def test_legal_two_stage_retirement_is_terminal(self) -> None:
        self.quiesce()
        with self.db.txn("retire", "retire") as t:
            self.retirement_row(t)
            self.db.x("UPDATE writer_designation SET designation_state = 'retired', state_seq = ?", t.seq)
            self.db.x("UPDATE store_meta SET store_role = 'retired'")
        self.assertEqual((self.designation(), self.db.one("SELECT store_role FROM store_meta")), ("retired", "retired"))
        self.assertRaises(sqlite3.IntegrityError, self.db.capture, self.db.d1)
        self.assertEqual(self.db.conn.execute("PRAGMA foreign_key_check").fetchall(), [])


# ---------------------------------------------------------------------------
# R02-08 (domain-authorized projection)


class R0208DomainAuthorizedProjection(_Kit):
    LABEL = "rp02-08"

    def fts_rows(self, domain):
        conn = session(self.store).conn
        ordinal = conn.execute("SELECT domain_ordinal FROM domain WHERE domain_id = ?", (domain,)).fetchone()[0]
        return conn.execute(f"SELECT count(*) FROM {schema.fts_table_name(ordinal)}").fetchone()[0]

    def refresh(self):
        total = 0
        while True:
            out = self.f.refresh_projection(actor=self.owner)
            self.assertEqual(set(out), {"indexed"})  # nothing per domain
            if not out["indexed"]:
                return total
            total += out["indexed"]

    def test_projection_needs_current_read_and_search_in_each_domain(self) -> None:
        other = self.f.create_domain(self.own("rp02-other", label="Synthetic Other"))["receipt"]["created_domain_id"]
        self.f.capture_source(self.kit.capture_request("rp02-home", text="Synthetic home note"))
        cases = [("read revoked", lambda: self.revoke(self.owner, "read", other)),
                 ("search revoked", lambda: (self.grant(self.owner, "read", other),
                                             self.revoke(self.owner, "search", other)))]
        self.f.capture_source(self.kit.capture_request("rp02-other", text="Synthetic protected note",
                                                       domain_id=other))
        for name, change in cases:
            with self.subTest(case=name):
                change()
                self.refresh()
                self.assertEqual(self.fts_rows(other), 0)  # not one protected row derived
        self.assertGreater(self.fts_rows(self.kit.domain), 0)  # the authorized domain was processed
        self.grant(self.owner, "search", other)
        self.assertEqual(self.refresh(), 1)
        self.assertEqual(self.fts_rows(other), 1)

    def hold_policy(self, dom: str, offline_rule: str) -> None:
        """A policy whose authority is ``held`` offline, with grants carried forward (kernel primitive; the
        public I-1 call cannot set an online rule)."""
        spec = operations.OperationSpec("policy_revise", new_id("op")[3:15], dom, self.owner,
                                        {"simulated": "policy_revision", "offline_rule": offline_rule})

        def body(ctx):
            old = ctx.policy_revision
            new = old + 1
            ctx.x("INSERT INTO domain_policy VALUES (?,?,'owner_local',NULL,?,?,NULL,?)", dom, new, offline_rule,
                  ctx.now_s, ctx.seq)
            ctx.x("UPDATE domain SET current_policy_revision = ?, status_seq = ? WHERE domain_id = ?", new, ctx.seq,
                  dom)
            for grant_id, grantee, cap, gvalid in ctx.x(
                    "SELECT grant_id, grantee_actor_id, capability, valid_to_utc FROM grant_ WHERE domain_id = ? AND "
                    "policy_revision = ? AND grant_status = 'active' AND route_id IS NULL", dom, old).fetchall():
                ctx.x("UPDATE grant_ SET grant_status = 'superseded', status_seq = ? WHERE grant_id = ?", ctx.seq,
                      grant_id)
                ctx.x("INSERT INTO grant_ VALUES (?,?,?,?,?,NULL,NULL,'active',?,?,?,?)", new_id("grant"), dom, new,
                      grantee, cap, gvalid, ctx.operation_pk, ctx.seq, ctx.seq)
            return dict(policy_revision=new)
        operations.run_operation(self.store, spec, body)
        with self.assertRaises(PrimsError) as cm:
            self.f.search_sources(actor=self.owner, domain_id=dom, query="Synthetic")
        self.assertEqual(cm.exception.outcome, "held")

    def test_restricted_retired_and_held_domains_stay_pending(self) -> None:
        for status, offline in (("restricted", "durable_local"), ("retired", "durable_local"),
                                ("active", "online_dependent")):
            with self.subTest(status=status, offline_rule=offline):
                dom = self.f.create_domain(self.own("dom-" + status + offline[:4], label="Synthetic " + status + offline)
                                           )["receipt"]["created_domain_id"]
                self.f.capture_source(self.kit.capture_request("cap-" + status + offline[:4], text="Synthetic " + status,
                                                               domain_id=dom))
                if offline == "durable_local":
                    self.f.revise_policy(dict(actor=self.owner, domain_id=dom, operation_id="pol-" + status,
                                              offline_rule=offline, domain_status=status))
                else:
                    self.hold_policy(dom, offline)
                self.refresh()
                self.assertEqual(self.fts_rows(dom), 0)
                lag = session(self.store).conn.execute(
                    "SELECT count(*) FROM projection_marker m JOIN projection_state p USING (domain_id) WHERE "
                    "m.domain_id = ? AND m.marker_seq > p.projected_through", (dom,)).fetchone()[0]
                self.assertEqual(lag, 1)


# ---------------------------------------------------------------------------
# R02-09: shared consumer contracts (outcomes and candidate page; held contract in the probe below)


class R0209ConsumerContracts(_Kit):
    LABEL = "rp02-09"
    CATALOG = True

    def test_group_faults_are_group_level_and_never_reject_the_envelope(self) -> None:
        for code in ("GROUP_SEMANTIC", "GROUP_ANCHOR", "GROUP_REF_UNAVAILABLE", "GROUP_TRUSTED_CONTEXT", "GROUP_SCOPE"):
            with self.subTest(code=code):
                self.assertEqual(CODES[code].outcome, "blocked")
                mixed = C.proposal_outcome(None, {"grp_a": [code], "grp_b": ["GROUP_DUPLICATE_CANDIDATE"]})
                self.assertEqual(mixed, {"outcome": "ok", "code": None, "proposal_stored": True,
                                         "groups": {"grp_a": "blocked", "grp_b": "valid"}})
                self.assertEqual(C.proposal_outcome(None, {"grp_a": [code]})["code"], "NO_REVIEWABLE_GROUP")
                self.assertRaises(ValueError, C.proposal_outcome, code, {})
        self.assertEqual(C.proposal_outcome("RESP_SCHEMA", {}),
                         {"outcome": "rejected", "code": "RESP_SCHEMA", "proposal_stored": False, "groups": {}})
        # A re-keyed group is envelope scope (DS-09 §7.2: the revision is rejected), never one blocked group.
        self.assertEqual(C.proposal_outcome("GROUP_IDENTITY_MISMATCH", {})["outcome"], "rejected")
        self.assertRaises(ValueError, C.proposal_outcome, None, {"grp_a": ["GROUP_IDENTITY_MISMATCH"]})

    def test_candidate_page_has_the_ds09_shape_with_exact_revision_bindings(self) -> None:
        version = load_fixture("ds10/catalog.json")["version"]
        rec = self.f.create_record(self.own("cand-1", catalog_version=version, type="instrument",
                                            label="光谱仪A", attributes={}, aliases=["spectrometer A", "ＳＰＥＣ－Ｂ"],
                                            identifiers=[{"scheme": "lot", "value": "LOT-A"}]))["receipt"]
        self.f.create_record(self.own("cand-2", catalog_version=version, type="instrument", label="Spectro twin",
                                      attributes={}, aliases=["spectrometer A2"], identifiers=[]))
        page = C.candidate_page(self.f.find_candidates(actor=self.owner, domain_id=self.kit.domain,
                                                       mention="spectrometer A", limit=5), query_id="cq_rp02")
        fixture_keys = {"schema", "query_id", "items", "coverage", "page"}
        self.assertEqual(set(page), fixture_keys)
        doc = design_doc("DS09_R1_MINIMUM_CONTRACT.md").read_text(encoding="utf-8")
        for key in ("searched_fields", "matched_value", "ambiguity_flags", "complete_within_scope"):
            self.assertIn(f'"{key}"', doc)
        self.assertEqual(set(page["coverage"]), set(C.CANDIDATE_COVERAGE_KEYS))
        self.assertEqual(page["coverage"]["searched_fields"], ["identifier", "alias", "label"])
        first, second = page["items"]
        self.assertEqual(set(first), set(C.CANDIDATE_ITEM_KEYS))
        self.assertEqual((first["object_id"], first["match_class"], first["matched_field"], first["matched_value"],
                          first["ambiguity_flags"], first["revision"]),
                         (rec["record_id"], "exact_alias", "alias", "spectrometer A", [], rec["revision"]))
        self.assertEqual((second["match_class"], second["matched_value"], second["ambiguity_flags"]),
                         ("substring", "spectrometer A2", ["substring_only"]))
        self.assertEqual(first["aliases"], sorted(["spectrometer A", "ＳＰＥＣ－Ｂ"]))
        norm = self.f.find_candidates(actor=self.owner, domain_id=self.kit.domain, mention="SPEC-b", limit=5)["items"]
        self.assertEqual((norm[0]["matched_value"], norm[0]["ambiguity_flags"]), ("ＳＰＥＣ－Ｂ", ["normalized_match"]))
        self.assertEqual(page["page"], {"next_cursor": None})


# ---------------------------------------------------------------------------
# Mandatory synthetic consumer probe (RP02 §6): the actual common kernel, end to end, no provider


class ConsumerProbe(_Kit):
    LABEL = "rp02-consumer"
    CATALOG = True

    def seed_requests(self):
        store, f, dom, owner = self.store, self.f, self.kit.domain, self.owner
        ident = store.identity
        src = f.capture_source(self.kit.capture_request("probe-src", text="Synthetic probe note"))["receipt"]
        version, catalog_digest = session(store).conn.execute("SELECT catalog_version, catalog_digest FROM catalog_version"
                                                     ).fetchone()
        text_sha = session(store).conn.execute("SELECT text_sha256 FROM source_capture WHERE source_id = ?",
                                      (src["source_id"],)).fetchone()[0]
        route, req, att = new_id("route"), new_id("req"), new_id("att")

        def seed_route(ctx):
            ctx.x("INSERT INTO route VALUES (?,1,'dev_fixture',NULL,'synthetic','tmpl/1','[\"source_text\"]',NULL,NULL,"
                  "NULL,?)", route, ctx.seq)
            ctx.x("INSERT INTO route_status VALUES (?,1,'proposed',NULL,?,?)", route, ctx.seq, ctx.seq)
            return dict(route_id=route)
        operations.run_operation(store, operations.OperationSpec("route_register", "probe-route", dom, owner,
                                                                 {"route": "synthetic"}), seed_route)
        context = {"request_id": req, "domain_id": dom, "source": {"source_id": src["source_id"], "revision": 1},
                   "catalog_version": version, "candidates": []}
        ctx_digest = canonical.digest("prims.request.context/1", context)
        auth_digest = canonical.digest("prims.request.authority/1", {"request_id": req})

        def request(conn, seq, now):
            conn.execute("INSERT INTO proposal_request VALUES (?,?,?,1,?,1,?,?,?,?,?,?,?,?,NULL,'1','tmpl/1',"
                         "'[\"source_text\"]',?)", (req, dom, src["source_id"], route, version, owner, text_sha,
                                                    catalog_digest, ctx_digest, auth_digest,
                                                    ident.store_instance_id, ident.lineage_id, seq))
            conn.execute("INSERT INTO request_context VALUES (?,?,?,?)", (req, canonical.canonical_text(context),
                                                                          ctx_digest, seq))
            conn.execute("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                         (att, req, ident.store_instance_id, ident.lineage_id, seq, seq))
            return seq

        def dispatch(conn, seq, now):
            return conn.execute("UPDATE request_attempt SET attempt_state = 'dispatched', dispatch_authority_digest = ?, "
                                "state_seq = ? WHERE attempt_id = ?", (auth_digest, seq, att)).rowcount
        matched, unmatched = new_id("held"), new_id("held")

        prop, group = new_id("prop"), new_id("grp")

        def raw_ingest(conn, seq, now):
            raw = b'{"synthetic": true}'
            conn.execute("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, raw_bytes = ?, "
                         "state_seq = ? WHERE attempt_id = ?", (canonical.text_sha256(raw.decode()), raw, seq, att))
            for held_id, claim, requested in ((matched, req, "inst_000000000000synthold"), (unmatched, None, None)):
                conn.execute("INSERT INTO held_response VALUES (?,?,'REC_OLD_LINEAGE',?,?,?,?,?)",
                             (held_id, claim, requested, ident.store_instance_id, canonical.text_sha256("{}"), b"{}",
                              seq))
            return seq

        def settle_ingest(conn, seq, now):
            conn.execute("INSERT INTO proposal VALUES (?,?,?,1,?)", (prop, dom, req, seq))
            conn.execute("INSERT INTO proposal_revision VALUES (?,1,'{}',?,'model_response',NULL,NULL,NULL,?)",
                         (prop, canonical.digest("prims.proposal.payload/1", {}), seq))
            conn.execute("INSERT INTO proposal_group VALUES (?,?,?,?,'g1',?)", (group, dom, prop, req, seq))
            conn.execute("INSERT INTO group_state VALUES (?,1,?,?,?,'{}','valid','[]',?)",
                         (group, prop, req, canonical.digest("prims.review.group/1", {"g": group}), seq))
            conn.execute("INSERT INTO review_generation VALUES (?,1,'initial',NULL,?)", (group, seq))
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'committed',NULL,NULL,?)",
                         (req, att, dom, ident.store_instance_id, ident.lineage_id, seq))
            return seq
        # 1. Authorized sequential request / dispatch / ingest; 2. a wrong capability is refused.
        stages = [sys_txn(store, "request", owner, dom, request), sys_txn(store, "dispatch", owner, dom, dispatch),
                  sys_txn(store, "ingest", owner, dom, raw_ingest),
                  sys_txn(store, "ingest", owner, dom, settle_ingest)]
        self.assertEqual(stages[1], 1)
        self.refused(lambda: sys_txn(store, "ingest", owner, dom, settle_ingest, capability="read"),
                     "STORE_CONSTRAINT", rule="SYSTEM_TXN_CAPABILITY")
        reader = self.actor_with("read", label="Synthetic Reader")
        self.refused(lambda: sys_txn(store, "ingest", reader, dom, settle_ingest), "AUTH_NOT_FOUND_OR_DENIED")
        # 3. Kernel-exclusive transaction ownership.
        self.refused(lambda: sys_txn(store, "ingest", owner, dom, lambda conn, seq, now: conn.execute("/**/ COMMIT")),
                     "STORE_CONSTRAINT", rule="TRANSACTION_CONTROL")
        return matched, unmatched, stages, version, req, att, group, reader

    def test_wp02_wp03_style_consumer_on_the_kernel(self) -> None:
        store, f, dom, owner = self.store, self.f, self.kit.domain, self.owner
        ident = store.identity
        matched, unmatched, stages, version, req, att, group, reader = self.seed_requests()

        def defer(ctx):
            ctx.x("INSERT INTO group_decision VALUES (?,?,1,'deferred','synthetic',?,?,?)",
                  new_id("dec"), group, owner, ctx.operation_pk, ctx.seq)
            return {}

        review = operations.OperationSpec("review_defer", "probe-review", dom, owner, {"group_id": group})
        decision_ack = operations.run_operation(store, review, defer)
        self.assertTrue(operations.run_operation(store, review, defer).replayed)
        # 4. Exact candidate snapshot fields.
        rec = f.create_record(self.own("probe-rec", catalog_version=version, type="instrument", label="Probe meter",
                                       attributes={}, aliases=[], identifiers=[{"scheme": "lot", "value": "PRB-1"}]))
        page = C.candidate_page(f.find_candidates(actor=owner, domain_id=dom, mention="PRB-1", limit=5),
                                query_id="cq_probe")
        self.assertEqual([(i["object_id"], i["revision"], i["matched_value"]) for i in page["items"]],
                         [(rec["receipt"]["record_id"], 1, "PRB-1")])
        # 5. Held identity: what the store holds, nothing fabricated; the receiving actor from commit_log.
        view = held.view(store, actor=owner, domain_id=dom, held_id=matched)
        self.assertEqual(view, {"held_id": matched, "held_state": "held_persisted", "reason_code": "REC_OLD_LINEAGE",
                                "claimed_request_id": req, "request_matched": True,
                                "requested_store_instance_id": "inst_000000000000synthold",
                                "current_store_instance_id": ident.store_instance_id,
                                "raw_sha256": canonical.text_sha256("{}"), "raw_size": 2, "received_by": owner,
                                "received_seq": stages[2]})
        self.assertEqual(set(view), set(C.HeldView.__annotations__))
        loose = held.view(store, actor=owner, domain_id=dom, held_id=unmatched)  # no request: Owner only
        self.assertEqual((loose["claimed_request_id"], loose["request_matched"], loose["requested_store_instance_id"]),
                         (None, False, None))
        self.refused(lambda: held.view(store, actor=reader, domain_id=dom, held_id=unmatched),
                     "AUTH_NOT_FOUND_OR_DENIED")
        self.refused(lambda: held.view(store, actor=reader, domain_id=dom, held_id="held_000000000000absent"),
                     "AUTH_NOT_FOUND_OR_DENIED")
        # ... and its disposition: an idempotent kernel operation with an operation-bound receipt.
        decision = {"operation_id": "probe-dispose", "actor": owner, "domain_id": dom, "held_id": matched,
                    "decision": "discard", "reason": "synthetic late response"}
        ack = held.dispose(store, decision)
        self.assertEqual(set(ack), set(C.DispositionAck.__annotations__))
        self.assertEqual((ack["replayed"], ack["receipt"]["operation"], ack["receipt"]["held_id"]),
                         (False, {"kind": "held_dispose", "operation_id": "probe-dispose"}, matched))
        self.assertEqual(held.dispose(store, decision), dict(ack, replayed=True))
        self.refused(lambda: held.dispose(store, dict(decision, decision="fresh_capture")), "OP_CONFLICT")
        self.assertEqual(held.view(store, actor=owner, domain_id=dom, held_id=matched), view)  # held row immutable
        # 6. A correctly bound admission operation and receipt (DS-10 digest reproduces).
        spec = R0205HistoricalEvidenceAuthority.admission(self, owner, op_id="probe-admission")
        adm = operations.run_operation(store, spec, admission_body(self, spec))
        self.assertEqual(adm.receipt["payload_digest"], canonical.digest("prims.admission.operation/1", spec.payload))
        self.assertEqual(operations.receipt_digest("admission", load_fixture("ds10/receipt.json")), ADM_DIGEST)
        # 7. Historical receipt access needs current read.
        self.revoke(owner, "read")
        for kind, op_id in (("admission", "probe-admission"), ("held_dispose", "probe-dispose")):
            self.refused(lambda: f.get_operation(actor=owner, domain_id=dom, kind=kind, operation_id=op_id),
                         "AUTH_NOT_FOUND_OR_DENIED")
        self.refused(lambda: held.dispose(store, decision), "AUTH_NOT_FOUND_OR_DENIED")
        self.grant(owner, "read")
        self.assertEqual(f.get_operation(actor=owner, domain_id=dom, kind="held_dispose",
                                         operation_id="probe-dispose")["receipt"], ack["receipt"])
        # 8. Group-level outcome classification.
        self.assertEqual(C.proposal_outcome(None, {"grp_a": ["GROUP_ANCHOR"], "grp_b": []})["groups"],
                         {"grp_a": "blocked", "grp_b": "valid"})
        conn = self.reopened()
        self.assertEqual(conn.execute("SELECT decision,operation_pk FROM group_decision WHERE group_id=?",
                                      (group,)).fetchall(), [("deferred", decision_ack.operation_pk)])
        self.assertEqual(conn.execute("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", (att,)
                                      ).fetchone()[0], "response_received")
        self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        self.assertTrue(self.f.verify(actor=owner)["ok"])  # the reopened store


if __name__ == "__main__":
    unittest.main()
