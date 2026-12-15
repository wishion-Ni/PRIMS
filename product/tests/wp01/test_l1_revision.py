"""R1-I01-L1-CR-A01: bounded L1 interface revision (CR-L1-01..05).

Delegation doubles are labelled synthetic implementations of the designated
WP02/WP03 modules.  Storage tests use only fresh synthetic stores.
"""

from __future__ import annotations

import sqlite3
import sys
import types
import unittest
from unittest.mock import patch

from prims.core import canonical
from prims.core import contracts as C
from prims.core.errors import NotImplementedYet, PrimsError
from prims.core.ids import new_id
from prims.core.text import anchor_digest
from prims.service import facade as F
from prims.store import held as held_mod
from prims.store import operations, schema
from prims.store.kernel_guard import BODY, KernelGuard
from prims.store.lifecycle import DB_NAME
from tests.support import load_fixture
from tests.support.rawdb import PROFILE, RawDB
from tests.support.storekit import session, synthetic_store


_REQUEST_NAMES = (
    "request_enrichment", "build_context", "request_proposal", "cancel_enrichment", "get_attempt",
    "store_raw_response", "decode_response", "validate_proposal", "get_held", "dispose_held",
)
_REVIEW_NAMES = ("open_review", "decide_group", "edit_group", "reject_group", "reopen_group")


class _StoreCase(unittest.TestCase):
    CATALOG = True
    LABEL = "l1-cr"

    def setUp(self) -> None:
        cm = synthetic_store(self.LABEL, catalog=self.CATALOG)
        self.kit = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.owner = self.kit.actor
        self.domain = self.kit.domain

    @property
    def f(self):
        return self.kit.facade

    @property
    def store(self):
        return self.kit.facade.store

    def own(self, **extra) -> dict:
        return dict(actor=self.owner, domain_id=self.domain, **extra)

    @staticmethod
    def sys_txn(store, kind, actor, domain, body):
        return operations.run_system_transaction(store, kind, actor_id=actor, domain_id=domain, body=body)


class _ServiceSeed(_StoreCase):
    """A matched request/attempt, proposal/group and one request-keyed held response."""

    def seed_request_group(self, *, settle: bool = True):
        store, f, dom, owner = self.store, self.f, self.domain, self.owner
        ident = store.identity
        src = f.capture_source(self.kit.capture_request("l1-src", text="Synthetic L1 request source"))["receipt"]
        version, cap_digest = session(store).conn.execute(
            "SELECT catalog_version, catalog_digest FROM catalog_version").fetchone()
        text_sha = session(store).conn.execute(
            "SELECT text_sha256 FROM source_capture WHERE source_id = ?", (src["source_id"],)).fetchone()[0]
        route, req, att = new_id("route"), new_id("req"), new_id("att")

        def seed_route(ctx):
            ctx.x("INSERT INTO route VALUES (?,1,'dev_fixture',NULL,'synthetic','tmpl/1','[\"source_text\"]',"
                  "NULL,NULL,NULL,?)", route, ctx.seq)
            ctx.x("INSERT INTO route_status VALUES (?,1,'proposed',NULL,?,?)", route, ctx.seq, ctx.seq)
            return {"route_id": route}

        operations.run_operation(store, operations.OperationSpec(
            "route_register", new_id("op"), dom, owner, {"route": "synthetic"}), seed_route)
        context = {"request_id": req, "domain_id": dom,
                   "source": {"source_id": src["source_id"], "revision": 1},
                   "catalog_version": version, "candidates": []}
        context_digest = canonical.digest("prims.request.context/1", context)
        authority_digest = canonical.digest("prims.request.authority/1", {"request_id": req})

        def seed_request(conn, seq, now):
            conn.execute("INSERT INTO proposal_request VALUES (?,?,?,1,?,1,?,?,?,?,?,?,?,?,NULL,'1','tmpl/1',"
                         "'[\"source_text\"]',?)", (req, dom, src["source_id"], route, version, owner, text_sha,
                                                    cap_digest, context_digest, authority_digest,
                                                    ident.store_instance_id, ident.lineage_id, seq))
            conn.execute("INSERT INTO request_context VALUES (?,?,?,?)",
                         (req, canonical.canonical_text(context), context_digest, seq))
            conn.execute("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                         (att, req, ident.store_instance_id, ident.lineage_id, seq, seq))
            return seq

        def dispatch(conn, seq, now):
            return conn.execute("UPDATE request_attempt SET attempt_state = 'dispatched', "
                                "dispatch_authority_digest = ?, state_seq = ? WHERE attempt_id = ?",
                                (authority_digest, seq, att)).rowcount

        prop, group, matched = new_id("prop"), new_id("grp"), new_id("held")

        def raw_ingest(conn, seq, now):
            raw = b'{"synthetic": true}'
            conn.execute("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                         "raw_bytes = ?, state_seq = ? WHERE attempt_id = ?",
                         (canonical.text_sha256(raw.decode()), raw, seq, att))
            conn.execute("INSERT INTO held_response VALUES (?,?,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                         (matched, req, ident.store_instance_id, canonical.text_sha256("{}"), b"{}", seq))
            return seq

        def settle_ingest(conn, seq, now):
            conn.execute("INSERT INTO proposal VALUES (?,?,?,1,?)", (prop, dom, req, seq))
            conn.execute("INSERT INTO proposal_revision VALUES (?,1,'{}',?,'model_response',NULL,NULL,NULL,?)",
                         (prop, canonical.digest("prims.proposal.payload/1", {}), seq))
            conn.execute("INSERT INTO proposal_group VALUES (?,?,?,?, 'g1', ?)", (group, dom, prop, req, seq))
            conn.execute("INSERT INTO group_state VALUES (?,1,?,?,?,'{}','valid','[]',?)",
                         (group, prop, req, canonical.digest("prims.review.group/1", {"g": group}), seq))
            conn.execute("INSERT INTO review_generation VALUES (?,1,'initial',NULL,?)", (group, seq))
            conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                         "lineage_id, outcome, error_code, held_id, created_seq) "
                         "VALUES (?,?,?,?,?,'committed',NULL,NULL,?)",
                         (req, att, dom, ident.store_instance_id, ident.lineage_id, seq))
            return seq

        self.sys_txn(store, "request", owner, dom, seed_request)
        self.sys_txn(store, "dispatch", owner, dom, dispatch)
        self.sys_txn(store, "ingest", owner, dom, raw_ingest)
        if settle:
            self.sys_txn(store, "ingest", owner, dom, settle_ingest)
        return {"req": req, "att": att, "group": group if settle else None, "matched": matched,
                "version": version}


class FacadeDelegationTests(_StoreCase):
    LABEL = "l1-delegation"
    CATALOG = False

    def _modules(self, calls):
        request = types.ModuleType("prims.service.request")
        review = types.ModuleType("prims.service.review")
        admission = types.ModuleType("prims.service.admission")

        def recorder(name):
            def function(store, *args, **kwargs):
                calls.append((name, store, args, kwargs))
                return {"synthetic": name}
            return function

        for name in _REQUEST_NAMES:
            setattr(request, name, recorder(name))
        for name in _REVIEW_NAMES:
            setattr(review, name, recorder(name))
        setattr(admission, "admit_group", recorder("admit_group"))
        return {"prims.service.request": request, "prims.service.review": review,
                "prims.service.admission": admission}

    def test_all_sixteen_methods_delegate_to_their_exact_owner_function(self) -> None:
        calls = []
        modules = self._modules(calls)
        with patch.dict(sys.modules, modules):
            f = self.f
            f.request_enrichment({"request": 1})
            f.build_context({"context": 1})
            f.request_proposal({"proposal": 1})
            f.cancel_enrichment(actor="a", domain_id="d", attempt_id="att-1")
            f.get_attempt(actor="a", domain_id="d", attempt_id="att-1")
            f.store_raw_response({"raw": 1})
            f.decode_response({"decode": 1})
            f.validate_proposal({"validate": 1})
            f.get_held(actor="a", domain_id="d", request_id="req-1")
            f.dispose_held({"held_id": "held-1", "decision": "discard"})
            f.open_review(actor="a", domain_id="d", request_id="req-1")
            f.decide_group({"decision": 1})
            f.edit_group({"edit": 1})
            f.reject_group({"reject": 1})
            f.reopen_group({"reopen": 1})
            f.admit_group({"admit": 1})
        self.assertEqual(len(calls), 16)
        by_name = {call[0]: call for call in calls}
        self.assertEqual(set(by_name), set(_REQUEST_NAMES) | set(_REVIEW_NAMES) | {"admit_group"})
        for name, store, _, _ in calls:
            self.assertIs(store, self.store, name)
        self.assertEqual(by_name["request_enrichment"][2], ({"request": 1},))
        self.assertEqual(by_name["get_held"][3], {"actor": "a", "domain_id": "d", "request_id": "req-1"})
        self.assertNotIn("held_id", by_name["get_held"][3])
        self.assertEqual(by_name["dispose_held"][2],
                         ({"held_id": "held-1", "decision": "discard"},))
        self.assertEqual(by_name["admit_group"][2], ({"admit": 1},))

    def test_absent_target_modules_stay_typed_not_implemented(self) -> None:
        cases = (("prims.service.request", "request_enrichment", "WP02",
                  lambda f: f.request_enrichment({})),
                 ("prims.service.review", "open_review", "WP03",
                  lambda f: f.open_review(actor="a", domain_id="d", request_id="req")),
                 ("prims.service.admission", "admit_group", "WP03",
                  lambda f: f.admit_group({})))
        for module, method, owner, call in cases:
            with self.subTest(method=method), patch.dict(sys.modules, {module: None}):
                with self.assertRaises(NotImplementedYet) as cm:
                    call(self.f)
                self.assertEqual(cm.exception.code, "WP_NOT_IMPLEMENTED")
                self.assertEqual(cm.exception.detail["owner_package"], owner)
        with patch.dict(sys.modules, {"prims.service.request": None}):
            with self.assertRaises(NotImplementedYet) as cm:
                self.f.request_enrichment({})
            self.assertEqual(cm.exception.detail, {"owner_package": "WP02", "checkpoint": "I-1"})

    def test_absent_function_is_not_a_fake_success(self) -> None:
        module = types.ModuleType("prims.service.request")
        with patch.dict(sys.modules, {"prims.service.request": module}):
            with self.assertRaises(NotImplementedYet) as cm:
                self.f.build_context({})
            self.assertEqual(cm.exception.detail["owner_package"], "WP02")

    def test_internal_implementation_errors_are_not_swallowed(self) -> None:
        module = types.ModuleType("prims.service.request")

        def boom(store, *args, **kwargs):
            raise RuntimeError("implementation failure")

        def missing_dependency(store, *args, **kwargs):
            raise ImportError("internal import failed")

        module.request_enrichment = boom
        module.build_context = missing_dependency
        with patch.dict(sys.modules, {"prims.service.request": module}):
            with self.assertRaises(RuntimeError):
                self.f.request_enrichment({})
            with self.assertRaises(ImportError):
                self.f.build_context({})

    def test_internal_missing_dependency_is_not_reported_as_absent_target(self) -> None:
        real = F.importlib.import_module

        def missing_dependency(name, *args, **kwargs):
            if name == "prims.service.request":
                raise ModuleNotFoundError("No module named 'synthetic_dep'", name="synthetic_dep")
            return real(name, *args, **kwargs)

        with patch.object(F.importlib, "import_module", missing_dependency):
            with self.assertRaises(ModuleNotFoundError):
                self.f.request_enrichment({})


class HeldRequestMappingTests(_ServiceSeed):
    LABEL = "l1-held"

    def test_request_key_resolves_only_through_an_explicit_unique_lookup(self) -> None:
        seeded = self.seed_request_group(settle=False)
        view = held_mod.view_for_request(self.store, actor=self.owner, domain_id=self.domain,
                                         request_id=seeded["req"])
        self.assertEqual(view["held_id"], seeded["matched"])
        self.assertEqual((view["claimed_request_id"], view["request_matched"]), (seeded["req"], True))
        # A request identity is never accepted as a held identity.
        with self.assertRaises(PrimsError):
            held_mod.view(self.store, actor=self.owner, domain_id=self.domain, held_id=seeded["req"])
        # An unmatched/missing request key is uniformly denied.
        with self.assertRaises(PrimsError):
            held_mod.view_for_request(self.store, actor=self.owner, domain_id=self.domain,
                                      request_id=new_id("req"))
        # Two holds claiming one request are ambiguous and remaining conservative.
        def add_second(conn, seq, now):
            conn.execute("INSERT INTO held_response VALUES (?,?,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                         (new_id("held"), seeded["req"], self.store.identity.store_instance_id,
                          canonical.text_sha256("{}"), b"{}", seq))
            return seq
        self.sys_txn(self.store, "ingest", self.owner, self.domain, add_second)
        with self.assertRaises(PrimsError):
            held_mod.view_for_request(self.store, actor=self.owner, domain_id=self.domain,
                                      request_id=seeded["req"])


class OutcomeTableSchemaTests(unittest.TestCase):
    def setUp(self) -> None:
        self.db = RawDB()
        self.db.load_catalog(load_fixture("ds10/catalog.json"))

    def new_attempt(self):
        db = self.db
        src = db.capture(db.d1, text="Synthetic response outcome source")
        req = db.request(db.d1, src, [])
        att = db.nid("att")
        with db.txn("request") as t:
            db.x("INSERT INTO request_attempt VALUES (?,?,'prepared',NULL,NULL,NULL,NULL,?,?,?,?)",
                 att, req, db.inst, db.lin, t.seq, t.seq)
        return req, att

    def dispatch(self, req, att, state="dispatched"):
        digest = canonical.digest("prims.request.authority/1", {"request_id": req})
        with self.db.txn("dispatch") as t:
            if state == "not_sent":
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id = ?", t.seq, att)
            else:
                self.db.x("UPDATE request_attempt SET attempt_state = 'dispatched', "
                          "dispatch_authority_digest = ?, state_seq = ? WHERE attempt_id = ?",
                          digest, t.seq, att)

    def response_ready(self):
        req, att = self.new_attempt()
        self.dispatch(req, att)
        raw = b'{"synthetic": true}'
        with self.db.txn("ingest") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                      "raw_bytes = ?, state_seq = ? WHERE attempt_id = ?",
                      canonical.text_sha256(raw.decode()), raw, t.seq, att)
        return req, att

    def insert_outcome(self, t, req, att, outcome, code, held_id=None):
        self.db.x("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                  "lineage_id, outcome, error_code, held_id, created_seq) VALUES (?,?,?,?,?,?,?,?,?)",
                  req, att, self.db.d1, self.db.inst, self.db.lin, outcome, code, held_id, t.seq)

    def insert_initial_proposal(self, t, req):
        proposal = self.db.nid("prop")
        payload = {"request_id": req, "groups": []}
        self.db.x("INSERT INTO proposal VALUES (?,?,?,1,?)", proposal, self.db.d1, req, t.seq)
        self.db.x("INSERT INTO proposal_revision VALUES (?,1,?,?,'model_response',NULL,NULL,NULL,?)",
                  proposal, canonical.canonical_text(payload),
                  canonical.digest("prims.proposal.payload/1", payload), t.seq)
        return proposal

    def test_not_sent_is_dispatch_terminal_and_immutable(self) -> None:
        req, att = self.new_attempt()
        with self.db.txn("dispatch") as t:
            self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                      "WHERE attempt_id = ?", t.seq, att)
            self.insert_outcome(t, req, att, "not_sent", "REQ_CONTEXT_STALE")
        self.assertEqual(self.db.conn.execute(
            "SELECT outcome, error_code FROM request_outcome WHERE attempt_id = ?", (att,)).fetchone(),
            ("not_sent", "REQ_CONTEXT_STALE"))
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("dispatch") as t:
                self.insert_outcome(t, req, att, "not_sent", "REQ_SOURCE")
        self.assertIn("OUTCOME_TRANSITION", str(cm.exception))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("dispatch") as t:
                self.db.x("UPDATE request_outcome SET error_code = 'REQ_SOURCE' "
                          "WHERE attempt_id = ?", att)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("dispatch") as t:
                self.db.x("DELETE FROM request_outcome WHERE attempt_id = ?", att)

    def test_ingest_outcomes_are_rejected_held_or_committed(self) -> None:
        for outcome, code in (("rejected", "RESP_STRUCTURE"),
                              ("held", "NO_REVIEWABLE_GROUP"),
                              ("committed", None)):
            with self.subTest(outcome=outcome):
                req, att = self.response_ready()
                with self.db.txn("ingest") as t:
                    held_id = None
                    if outcome == "held":
                        held_id = self.db.nid("held")
                        raw = b'{"synthetic": true}'
                        self.db.x("INSERT INTO held_response VALUES (?,?,'NO_REVIEWABLE_GROUP',NULL,?,?,?,?)",
                                  held_id, req, self.db.inst, canonical.text_sha256(raw.decode()), raw, t.seq)
                    elif outcome == "committed":
                        self.insert_initial_proposal(t, req)
                    self.insert_outcome(t, req, att, outcome, code, held_id=held_id)
                self.assertEqual(self.db.conn.execute(
                    "SELECT outcome, error_code FROM request_outcome WHERE attempt_id = ?", (att,)).fetchone(),
                    (outcome, code))

    def test_premature_or_mismatched_outcomes_are_refused(self) -> None:
        req, att = self.new_attempt()
        self.dispatch(req, att)
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_outcome(t, req, att, "rejected", "RESP_STRUCTURE")
        self.assertIn("OUTCOME_STATE", str(cm.exception))
        req2, att2 = self.response_ready()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("ingest") as t:
                self.insert_outcome(t, req2, att2, "committed", None)
        self.assertIn("OUTCOME_COMMITTED_PROPOSAL", str(cm.exception))
        req3, att3 = self.response_ready()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("dispatch") as t:
                self.insert_outcome(t, req3, att3, "rejected", "RESP_STRUCTURE")
        self.assertIn("OUTCOME_TRANSACTION_KIND", str(cm.exception))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("ingest") as t:
                self.insert_outcome(t, req2, att2, "held", None)
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("ingest") as t:
                self.insert_outcome(t, req2, att2, "rejected", "NOT_A_CODE")

    def test_exact_request_attempt_domain_instance_and_lineage_binding(self) -> None:
        req, att = self.new_attempt()
        other_req, other_att = self.new_attempt()
        with self.assertRaises(sqlite3.IntegrityError) as cm:
            with self.db.txn("dispatch") as t:
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id = ?", t.seq, att)
                self.db.x("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                          "lineage_id, outcome, error_code, held_id, created_seq) "
                          "VALUES (?,?,?,?,?,'not_sent','REQ_BINDING',NULL,?)",
                          other_req, att, self.db.d1, self.db.inst, self.db.lin, t.seq)
        self.assertIn("OUTCOME_REQUEST_BINDING", str(cm.exception))
        with self.assertRaises(sqlite3.IntegrityError):
            with self.db.txn("dispatch") as t:
                self.db.x("UPDATE request_attempt SET attempt_state = 'not_sent', state_seq = ? "
                          "WHERE attempt_id = ?", t.seq, att)
                self.db.x("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                          "lineage_id, outcome, error_code, held_id, created_seq) "
                          "VALUES (?,?,?,?,?,'not_sent','REQ_BINDING',NULL,?)",
                          req, other_att, self.db.d1, self.db.inst, self.db.lin, t.seq)


class KernelEffectPermissionTests(unittest.TestCase):
    def test_dispatch_allows_only_the_outcome_insert(self) -> None:
        conn = sqlite3.connect(":memory:", isolation_level=None)
        conn.execute("CREATE TABLE request_outcome (x INTEGER)")
        conn.execute("CREATE TABLE other_table (x INTEGER)")
        guard = KernelGuard(conn)
        guard.mode = BODY
        guard.kind = "dispatch"
        conn.execute("INSERT INTO request_outcome VALUES (1)")
        with self.assertRaises(sqlite3.DatabaseError):
            conn.execute("INSERT INTO other_table VALUES (1)")
        with self.assertRaises(sqlite3.DatabaseError):
            conn.execute("UPDATE request_outcome SET x = 2")

    def test_ingest_allows_outcome_insert_only(self) -> None:
        conn = sqlite3.connect(":memory:", isolation_level=None)
        conn.execute("CREATE TABLE request_outcome (x INTEGER)")
        conn.execute("CREATE TABLE other_table (x INTEGER)")
        guard = KernelGuard(conn)
        guard.mode = BODY
        guard.kind = "ingest"
        conn.execute("INSERT INTO request_outcome VALUES (1)")
        with self.assertRaises(sqlite3.DatabaseError):
            conn.execute("INSERT INTO other_table VALUES (1)")

    def test_review_kinds_do_not_grant_direct_approval_insert(self) -> None:
        for kind in ("review_reject", "review_defer"):
            with self.subTest(kind=kind):
                conn = sqlite3.connect(":memory:", isolation_level=None)
                conn.execute("CREATE TABLE approval (x INTEGER)")
                guard = KernelGuard(conn)
                guard.mode = BODY
                guard.kind = kind
                with self.assertRaises(sqlite3.DatabaseError):
                    conn.execute("INSERT INTO approval VALUES (1)")


class ReviewRejectKernelTests(_ServiceSeed):
    LABEL = "l1-review-reject"

    def test_review_reject_kernel_path_invalidates_its_active_approval(self) -> None:
        seeded = self.seed_request_group()
        group = seeded["group"]
        approval = new_id("appr")
        conn = session(self.store).conn
        group_row = conn.execute(
            "SELECT g.domain_id, g.proposal_id, g.request_id, g.group_key, s.proposal_revision, "
            "s.group_digest, s.base_canonical FROM proposal_group g JOIN group_state s USING (group_id) "
            "WHERE g.group_id = ?", (group,)).fetchone()
        dom, prop, req, group_key, prev, group_digest, base = group_row
        request = conn.execute(
            "SELECT context_digest, authority_binding_digest, source_id, source_revision, text_sha256, "
            "catalog_version, catalog_digest FROM proposal_request WHERE request_id = ?", (req,)).fetchone()

        def approve(ctx):
            ctx.x("INSERT INTO approval VALUES (?,?,?,?,1,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',NULL,?,?,?)",
                  approval, dom, prop, prev, group, group_key, req, group_digest, *request, base, self.owner,
                  self.store.identity.store_instance_id, self.store.identity.lineage_id, PROFILE,
                  canonical.digest("prims.approval/1", {"a": approval}),
                  canonical.digest("prims.store.approval_ack/1", []), ctx.now_s, ctx.operation_pk, ctx.seq, ctx.seq)
            return {}

        operations.run_operation(self.store, operations.OperationSpec(
            "review_approve", new_id("op"), self.domain, self.owner, {"group_id": group}), approve)
        self.assertEqual(session(self.store).conn.execute(
            "SELECT approval_status FROM approval WHERE approval_id = ?", (approval,)).fetchone()[0], "active")

        def reject(ctx):
            ctx.x("INSERT INTO group_decision VALUES (?,?,1,'rejected','synthetic',?,?,?)",
                  new_id("dec"), group, self.owner, ctx.operation_pk, ctx.seq)
            return {}

        operations.run_operation(self.store, operations.OperationSpec(
            "review_reject", new_id("op"), self.domain, self.owner, {"group_id": group}), reject)
        self.assertEqual(conn.execute("SELECT approval_status FROM approval WHERE approval_id = ?",
                                      (approval,)).fetchone()[0], "invalidated")
        self.assertEqual(conn.execute("SELECT count(*) FROM group_decision WHERE group_id = ?",
                                      (group,)).fetchone()[0], 1)


class ReviewInvalidationScopeTests(unittest.TestCase):
    def test_rejection_invalidates_only_the_rejected_groups_active_approval(self) -> None:
        db = RawDB()
        db.load_catalog(load_fixture("ds10/catalog.json"))
        rec = db.create_record(db.d1)
        src = db.capture(db.d1, text="Synthetic approval scope source")
        req = db.request(db.d1, src, [(rec, 1)])
        prop = db.proposal(req)
        group1 = db.group(prop, "g1", [(rec, 1)])
        group2 = db.group(prop, "g2", [(rec, 1)])
        appr1 = db.approve(group1)
        appr2 = db.approve(group2)
        with db.txn("review_reject", "review_reject") as t:
            db.x("INSERT INTO group_decision VALUES (?,?,1,'rejected','synthetic',?,?,?)",
                 db.nid("dec"), group1, db.actor, t.op, t.seq)
        self.assertEqual(db.one("SELECT approval_status FROM approval WHERE approval_id = ?", appr1),
                         "invalidated")
        self.assertEqual(db.one("SELECT approval_status FROM approval WHERE approval_id = ?", appr2), "active")


class ContractL1Tests(unittest.TestCase):
    def test_context_source_capture_clock_is_optional_by_omission(self) -> None:
        self.assertIn("captured_at", C.ContextSource.__optional_keys__)
        self.assertNotIn("captured_at", C.ContextSource.__required_keys__)
        fixture = load_fixture("ds10/context.json")
        self.assertIn("captured_at", fixture["source"])

    def test_review_batch_carries_source_grounded_unresolved_shape(self) -> None:
        self.assertIn("unresolved", C.ReviewBatch.__annotations__)
        self.assertEqual(set(C.UnresolvedMention.__annotations__),
                         {"mention", "anchor", "reason", "candidate_ids"})
        self.assertEqual(C.INTERVAL_CHECKS_UNAVAILABLE, "interval_checks_unavailable")


class RelationReadTests(_StoreCase):
    LABEL = "l1-relation"

    def _create_record(self, type_key, label):
        result = self.f.create_record({
            "operation_id": new_id("op"), "actor": self.owner, "domain_id": self.domain,
            "catalog_version": load_fixture("ds10/catalog.json")["version"], "type": type_key,
            "label": label, "attributes": {}})
        return result["receipt"]["record_id"]

    def _source(self, label):
        text = "L1 relation source text for exact anchors"
        receipt = self.f.capture_source(self.kit.capture_request(label, text=text))["receipt"]
        return receipt["source_id"], text

    def _manual_relation(self, relation_id, subject_id, object_id, revision=1, source_id=None,
                         source_text=None):
        version = load_fixture("ds10/catalog.json")["version"]
        relation_type = "measured_specimen"
        rel_version = session(self.store).conn.execute(
            "SELECT rel_version FROM catalog_relation_type WHERE catalog_version = ? AND rel_type = ?",
            (version, relation_type)).fetchone()[0]
        op_id = new_id("op")
        proposal_id, group_id = new_id("prop"), new_id("grp")
        group_digest = canonical.digest("prims.review.group/1", {"g": group_id})
        scope = {"issuer": "cli", "actor": self.owner, "domain_id": self.domain,
                 "store_instance_id": self.store.identity.store_instance_id,
                 "lineage_id": self.store.identity.lineage_id, "operation_kind": "admission"}
        payload = {"operation_id": op_id, "scope": scope, "proposal_id": proposal_id,
                   "proposal_revision": 1, "group_id": group_id, "group_digest": group_digest}

        def body(ctx):
            if revision == 1:
                ctx.x("INSERT INTO relation VALUES (?,?,?,1,?)", relation_id, self.domain, relation_type,
                      ctx.seq)
                base, reason = None, None
            else:
                base, reason = revision - 1, "L1 historical revision"
            ctx.x("INSERT INTO relation_revision (relation_id, revision, domain_id, rel_type, rel_version, "
                  "validated_catalog_version, subject_record_id, subject_mode, subject_revision, object_record_id, "
                  "object_mode, object_revision, qualifiers, evidence_status, intent, relation_status, "
                  "base_revision, reason, origin, operation_pk, recorded_utc, created_seq) "
                  "VALUES (?,?,?,?,?,?,?,'pinned',1,?,'pinned',1,'{}','stated',NULL,'admitted',?,?, 'manual', ?, ?, ?)",
                  relation_id, revision, self.domain, relation_type, rel_version, version, subject_id,
                  object_id, base, reason, ctx.operation_pk, ctx.now_s, ctx.seq)
            if revision == 1:
                text = source_text
                digest = anchor_digest(0, len(text), text)
                ctx.x("INSERT INTO field_evidence (evidence_id, domain_id, target_kind, relation_id, "
                      "relation_revision, path, evidence_origin, source_id, source_revision, basis, anchor_start, "
                      "anchor_end, anchor_quote, anchor_digest, certainty, epistemic_status, operation_pk, "
                      "created_seq) VALUES (?,?,'relation',?,?, 'qualifiers.role','proposal',?,1,'source_anchor',"
                      "0,?,?,?, 'explicit_statement','reported',?,?)",
                      new_id("evd"), self.domain, relation_id, revision, source_id, len(text), text,
                      digest, ctx.operation_pk, ctx.seq)
                ctx.x("INSERT INTO operation_anchor (anchor_row_id, domain_id, target_kind, record_id, "
                      "record_revision, relation_id, relation_revision, source_id, source_revision, anchor_start, "
                      "anchor_end, anchor_quote, anchor_digest, operation_pk, created_seq) "
                      "VALUES (?,?,'relation',NULL,NULL,?,?,?,1,0,?,?,?,?,?)",
                      new_id("anc"), self.domain, relation_id, revision, source_id, len(text), text,
                      digest, ctx.operation_pk, ctx.seq)
            return {"proposal": {"proposal_id": proposal_id, "revision": 1, "review_generation": 1,
                                 "group_id": group_id, "group_key": "g1", "approval_id": new_id("appr")},
                    "context_digest": canonical.digest("prims.request.context/1", {"synthetic": group_id}),
                    "authority_binding_digest": canonical.digest("prims.request.authority/1",
                                                                  {"synthetic": proposal_id}),
                    "records": [], "relations": [], "source_links": [], "unanchored_evidence": []}

        operations.run_operation(self.store, operations.OperationSpec(
            "admission", op_id, self.domain, self.owner, payload), body)

    def test_relation_read_has_exact_source_anchors_and_historical_revisions(self) -> None:
        subject = self._create_record("measurement_event", "L1 subject")
        obj = self._create_record("specimen", "L1 object")
        source, source_text = self._source("l1-rel-source")
        relation = new_id("rel")
        self._manual_relation(relation, subject, obj, 1, source_id=source, source_text=source_text)
        self._manual_relation(relation, subject, obj, 2)
        view1 = self.f.get_relation(actor=self.owner, domain_id=self.domain, relation_id=relation, revision=1)
        self.assertEqual((view1["revision"], view1["is_current"], view1["current_revision"]), (1, False, 2))
        self.assertEqual(view1["subject"], {"record_id": subject, "mode": "pinned", "revision": 1})
        self.assertEqual(view1["object"], {"record_id": obj, "mode": "pinned", "revision": 1})
        anchor = view1["evidence"]["qualifiers.role"]["anchor"]
        self.assertEqual((anchor["start"], anchor["end"]), (0, len(anchor["quote"])))
        self.assertEqual(view1["evidence"]["qualifiers.role"]["anchor_digest"],
                         anchor_digest(anchor["start"], anchor["end"], anchor["quote"]))
        self.assertEqual(view1["evidence"]["qualifiers.role"]["source"]["revision"], 1)
        self.assertEqual(view1["operation_anchors"][0]["anchor"], anchor)
        current = self.f.get_relation(actor=self.owner, domain_id=self.domain, relation_id=relation)
        self.assertEqual((current["revision"], current["is_current"]), (2, True))
        self.assertEqual(current["evidence"], {})
        self.assertEqual(current["operation_anchors"], [])

    def test_relation_read_denies_unauthorized_foreign_or_missing_references(self) -> None:
        subject = self._create_record("measurement_event", "L1 subject")
        obj = self._create_record("specimen", "L1 object")
        source, source_text = self._source("l1-rel-source-deny")
        relation = new_id("rel")
        self._manual_relation(relation, subject, obj, 1, source_id=source, source_text=source_text)
        stranger = self.f.create_actor({"operation_id": new_id("op"), "actor": self.owner,
                                        "domain_id": self.domain, "actor_kind": "person",
                                        "display_label": "Synthetic stranger"})["receipt"]["actor_id"]
        for actor, domain, relation_id in ((stranger, self.domain, relation),
                                           (self.owner, self.domain, new_id("rel"))):
            with self.assertRaises(PrimsError) as cm:
                self.f.get_relation(actor=actor, domain_id=domain, relation_id=relation_id)
            self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
        other_domain = self.f.create_domain({
            "operation_id": new_id("op"), "actor": self.owner, "domain_id": self.domain,
            "label": "Synthetic other domain"})["receipt"]["created_domain_id"]
        reader = self.f.create_actor({"operation_id": new_id("op"), "actor": self.owner,
                                      "domain_id": self.domain, "actor_kind": "person",
                                      "display_label": "Synthetic other reader"})["receipt"]["actor_id"]
        self.f.issue_grant({"operation_id": new_id("op"), "actor": self.owner, "domain_id": other_domain,
                            "grantee": reader, "capability": "read"})
        with self.assertRaises(PrimsError) as cm:
            self.f.get_relation(actor=reader, domain_id=other_domain, relation_id=relation)
        self.assertEqual(cm.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
        with self.assertRaises(PrimsError) as cm:
            self.f.get_relation(actor=self.owner, domain_id=self.domain, relation_id=relation, revision=0)
        self.assertEqual(cm.exception.code, "QRY_INVALID")


class SchemaIdentityTests(_StoreCase):
    LABEL = "l1-schema-identity"
    CATALOG = False

    def test_old_schema_digest_is_rejected_without_mutating_the_store(self) -> None:
        self.f.close()
        db = self.kit.store_dir / DB_NAME
        for old in ("sha256:9dc4a0228c5055eca7b53059e3f2df6e0a17acbfd9341d07430eacf8b3262210",
                    "sha256:5d6b1e0f0e9d474731d85dea5ad4a0858ecd6cddb1940acd35f7a95c8fb2279c",
                    "sha256:d6a2bfd072d7fae6c58501c8ed6673eabf0fa70fe17757df3da58e9c63985596",
                    "sha256:9cc557646ca0d310ab80ea9d51f831f911df537a0b50c66a801d1fcf21781d3b",
                    "sha256:e6a9181c23eaa9b5dbc423f4bcc7006aeb768ed34c6d9a31db2d2343cbce5591"):
            with self.subTest(old=old), sqlite3.connect(str(db)) as conn:
                trigger = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'trigger' "
                                       "AND name = 'schema_migration_immutable'").fetchone()[0]
                conn.execute("DROP TRIGGER schema_migration_immutable")
                conn.execute("UPDATE schema_migration SET migration_digest = ? WHERE to_version = 1", (old,))
                conn.execute(trigger)
                conn.commit()
            before = db.read_bytes()
            with self.assertRaises(PrimsError) as cm:
                F.PrimsFacade.open(self.kit.store_dir, dev_root=self.kit.dev_root)
            self.assertEqual(cm.exception.code, "STORE_SCHEMA_UNSUPPORTED")
            self.assertEqual(cm.exception.detail.get("stage"), "ddl")
            self.assertEqual(db.read_bytes(), before)
