"""RP01 regressions: bounded repair after the independent I-1 review (R1-I01-R01).

One class per finding. Each test was written to fail on the reviewed head
``0347e52`` before its repair (the evidence document records the failing
reproduction). Synthetic data only; stores live under the external lab root.
"""

from __future__ import annotations

import inspect
import io
import json
import re
import sqlite3
import typing
import unittest

from prims.cli import main as cli
from prims.core import canonical
from prims.core import contracts as C
from prims.core import errors
from prims.core.errors import CODES, NotImplementedYet, PrimsError
from prims.service import facade as facade_module
from prims.service.facade import PrimsFacade
from prims.store import authority, integrity, operations, schema
from prims.store.lifecycle import fmt_utc
from tests.wp01.test_authority_operations import table_counts, unknown_id
from tests.support.storekit import session
from tests.support import design_doc, load_fixture, owner_of
from tests.support.rawdb import T0, RawDB
from tests.support.storekit import synthetic_store

CATALOG = load_fixture("ds10/catalog.json")["version"]
SHARED_SPECIMENS = 600   # > SC §12 scan cap (500): every equality value is shared by more rows than the cap


def _record(f, kit, op_id, *, type_key="specimen", label, aliases=(), identifiers=(), domain=None):
    req = {"operation_id": op_id, "actor": kit.actor, "domain_id": domain or kit.domain, "catalog_version": CATALOG,
           "type": type_key, "label": label, "attributes": {}}
    if aliases:
        req["aliases"] = list(aliases)
    if identifiers:
        req["identifiers"] = [{"scheme": s, "value": v} for s, v in identifiers]
    return f.create_record(req)["receipt"]["record_id"]


class F01EqualityCandidateCompleteness(unittest.TestCase):
    """F-01: equality classes are complete under type filters; coverage and truncation are truthful."""

    kit_cm = None

    @classmethod
    def setUpClass(cls) -> None:
        cls.kit_cm = synthetic_store("rp01-f01", catalog=True)
        kit = cls.kit = cls.kit_cm.__enter__()
        f = kit.facade
        shared = dict(label="Same Label QX", aliases=("film-QX", "ＦＩＬＭ－ＱＸ"), identifiers=(("lot", "LOT7-QX"),))
        specimens = []
        for i in range(SHARED_SPECIMENS):
            specimens.append(_record(f, kit, f"f01-s{i}", aliases=shared["aliases"] + (f"Ω{chr(0x4E00 + i)}Ω",),
                                     label=shared["label"], identifiers=shared["identifiers"]))
        cutoff = sorted(specimens)[499]
        # Instruments until at least three sort after the 500th specimen id (outside any id-ordered window
        # of 500) and at least two before it; ids are random, so the loop makes the layout deterministic.
        instruments = []
        for j in range(400):
            instruments.append(_record(f, kit, f"f01-i{j}", type_key="instrument", **shared))
            late = sum(1 for r in instruments if r > cutoff)
            if late >= 3 and len(instruments) - late >= 2:
                break
        cls.specimens, cls.instruments = specimens, sorted(instruments)
        cls.all_ids = sorted(specimens + instruments)
        # A hidden twin in another domain carries every equality value and must never surface.
        other = f.create_domain({"operation_id": "f01-d2", "actor": kit.actor, "domain_id": kit.domain,
                                 "label": "Synthetic Hidden Domain"})["receipt"]["created_domain_id"]
        cls.hidden = _record(f, kit, "f01-hidden", type_key="instrument", domain=other, **shared)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.kit_cm.__exit__(None, None, None)

    def find(self, mention, **kw):
        return self.kit.facade.find_candidates(actor=self.kit.actor, domain_id=self.kit.domain, mention=mention, **kw)

    def assert_complete_instruments(self, mention, klass, basis):
        for projected in (False, True):
            with self.subTest(mention=mention, projected=projected):
                if projected:
                    while self.kit.facade.refresh_projection(actor=self.kit.actor)["indexed"]:
                        pass
                res = self.find(mention, type_keys=["instrument"], limit=50)
                self.assertEqual([i["object_id"] for i in res["items"]], self.instruments)
                self.assertEqual({(i["match_class"], i["match_basis"]) for i in res["items"]}, {(klass, basis)})
                self.assertEqual((res["truncated"], res["scan_capped"]), (False, False))
                self.assertTrue(res["coverage"]["complete_within_scope"])
                self.assertNotIn(self.hidden, [i["object_id"] for i in res["items"]])

    def test_shared_identifier_with_selective_type_filter(self) -> None:
        self.assert_complete_instruments("LOT7-QX", "identifier", "exact")

    def test_shared_exact_alias_text_with_selective_type_filter(self) -> None:
        self.assert_complete_instruments("film-QX", "exact_alias", "exact")

    def test_shared_normalized_alias_key_with_selective_type_filter(self) -> None:
        self.assert_complete_instruments("FILM-qx", "exact_alias", "normalized_key")

    def test_identical_labels_with_selective_type_filter(self) -> None:
        self.assert_complete_instruments("Same Label QX", "exact_alias", "exact")

    def test_complete_exact_query_reports_truthful_truncation(self) -> None:
        for mention in ("LOT7-QX", "film-QX", "FILM-qx", "Same Label QX"):
            with self.subTest(mention=mention):
                res = self.find(mention, limit=50)
                self.assertEqual([i["object_id"] for i in res["items"]], self.all_ids[:50])
                self.assertEqual((res["truncated"], res["scan_capped"]), (True, False))
                self.assertEqual((res["coverage"]["truncated"], res["coverage"]["complete_within_scope"]),
                                 (True, True))
                exact = self.find(mention, type_keys=["instrument"], limit=len(self.instruments))
                self.assertEqual((len(exact["items"]), exact["truncated"]), (len(self.instruments), False))
                short = self.find(mention, type_keys=["instrument"], limit=len(self.instruments) - 1)
                self.assertEqual((len(short["items"]), short["truncated"], short["scan_capped"]),
                                 (len(self.instruments) - 1, True, False))

    def test_short_substring_scan_applies_the_type_filter_before_its_cap(self) -> None:
        res = self.find("QX", type_keys=["instrument"], limit=50)  # 2 code points: bounded scan of label/aliases
        self.assertEqual([i["object_id"] for i in res["items"]], self.instruments)
        self.assertEqual({(i["match_class"], i["match_basis"]) for i in res["items"]}, {("substring", "exact")})
        self.assertEqual((res["mode"], res["scan_capped"], res["truncated"]), ("bounded_scan", False, False))
        unfiltered = self.find("QX", limit=50)  # more than 500 records in scope: coverage is incomplete
        self.assertEqual((unfiltered["scan_capped"], unfiltered["truncated"]), (True, True))
        self.assertFalse(unfiltered["coverage"]["complete_within_scope"])

    def test_empty_result_with_incomplete_coverage_is_not_absence(self) -> None:
        last = max(range(SHARED_SPECIMENS), key=lambda i: self.specimens[i])  # sorts after every examined id
        self.assertGreater(self.specimens[last], self.all_ids[499])
        res = self.find(f"{chr(0x4E00 + last)}Ω")  # occurs only inside that record's alias
        self.assertEqual(res["items"], [])
        self.assertEqual((res["mode"], res["scan_capped"], res["truncated"]), ("bounded_scan", True, True))
        self.assertFalse(res["coverage"]["complete_within_scope"])
        found = self.find(f"Ω{chr(0x4E00 + last)}Ω")  # the exact alias itself is complete
        self.assertEqual([(i["object_id"], i["match_class"]) for i in found["items"]],
                         [(self.specimens[last], "exact_alias")])

    def test_hidden_domain_twin_never_surfaces(self) -> None:
        for mention in ("LOT7-QX", "film-QX", "FILM-qx", "Same Label QX", "QX", "Label QX"):
            with self.subTest(mention=mention):
                for kw in ({}, {"type_keys": ["instrument"]}):
                    res = self.find(mention, limit=50, **kw)
                    self.assertNotIn(self.hidden, [i["object_id"] for i in res["items"]])


class F01MixedClasses(unittest.TestCase):
    """F-01: strongest class, record-id order and de-duplication across classes and type filters."""

    def test_mixed_classes_duplicates_and_type_filters(self) -> None:
        with synthetic_store("rp01-f01-mixed", catalog=True) as kit:
            f = kit.facade
            ident = _record(f, kit, "m1", label="Mixed one", aliases=("X1",), identifiers=(("lot", "X1"),))
            alias = _record(f, kit, "m2", label="Mixed two", aliases=("X1", "other"))
            label = _record(f, kit, "m3", label="X1")
            sub = _record(f, kit, "m4", label="holds X1 inside")
            inst = _record(f, kit, "m5", type_key="instrument", label="Mixed five", aliases=("X1",))
            _record(f, kit, "m6", label="unrelated")
            expected = [(ident, "identifier")] + sorted([(alias, "exact_alias"), (label, "exact_alias")]) + \
                [(sub, "substring")]
            for projected in (False, True):
                with self.subTest(projected=projected):
                    if projected:
                        while f.refresh_projection(actor=owner_of(f))["indexed"]:
                            pass
                    res = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="X1",
                                            type_keys=["specimen"])
                    self.assertEqual([(i["object_id"], i["match_class"]) for i in res["items"]], expected)
                    self.assertEqual((res["truncated"], res["scan_capped"]), (False, False))
                    both = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="X1")
                    self.assertEqual(len({i["object_id"] for i in both["items"]}), len(both["items"]))  # no dups
                    self.assertIn((inst, "exact_alias"), [(i["object_id"], i["match_class"]) for i in both["items"]])
                    page = f.find_candidates(actor=kit.actor, domain_id=kit.domain, mention="X1",
                                             type_keys=["specimen"], limit=2)
                    self.assertEqual([(i["object_id"], i["match_class"]) for i in page["items"]], expected[:2])
                    self.assertEqual((page["truncated"], page["scan_capped"]), (True, False))


RECEIPT_FIXTURE_DIGEST = "sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9"
CODE_RE = re.compile(r"`((?:AUTH|CAP|REQ|RESP|GROUP|APPR|ADM|REC|CANON|DIAG|REV|EFF)_[A-Z0-9_]+|NO_REVIEWABLE_GROUP)`"
                     r"|/((?:RESP|REQ|GROUP|REC)_[A-Z0-9_]+|NO_REVIEWABLE_GROUP)`")


def _keys(td) -> set:
    return set(td.__required_keys__) | set(td.__optional_keys__)


class F02TypedInterface(unittest.TestCase):
    """F-02: the typed I-1 boundary, the closed error registry and the operation/receipt kernel."""

    # -- signatures and shapes -------------------------------------------------------
    def test_every_boundary_method_has_an_inspectable_typed_signature(self) -> None:
        self.assertEqual(PrimsFacade.interface_revision, "wp01-i1/6")  # L1 CR-L1-01..05 candidate
        for name, spec in facade_module.INTERFACES.items():
            with self.subTest(method=name):
                method = getattr(PrimsFacade, name)
                params = list(inspect.signature(method).parameters.values())[1:]
                self.assertTrue(params)
                self.assertFalse([p for p in params if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD)])
                hints = typing.get_type_hints(method)
                self.assertIn("return", hints)
                if spec.request is not dict:
                    self.assertIn(spec.request, hints.values())
                if spec.result is not dict:
                    self.assertEqual(hints["return"], spec.result)
                for field in ("contract", "authority", "transaction", "replay", "owner", "binds"):
                    self.assertTrue(getattr(spec, field), field)
                if spec.checkpoint == "I-1":
                    self.assertTrue(spec.errors)
                    self.assertRegex(spec.contract, r"DS-(09|10) §")
        names = set(facade_module.INTERFACES)
        self.assertTrue({"request_enrichment", "build_context", "request_proposal", "cancel_enrichment", "get_attempt",
                         "store_raw_response", "decode_response", "validate_proposal", "get_held", "dispose_held",
                         "open_review", "decide_group", "edit_group", "reject_group", "reopen_group", "admit_group",
                         "get_operation"} <= names)
        # Pre-i1/3 names that had no DS-09/DS-10 counterpart are gone (no competing envelope).
        for old in ("prepare_request", "dispatch_request", "ingest_response", "review_edit", "approve_group",
                    "defer_group"):
            self.assertFalse(hasattr(PrimsFacade, old), old)
        self.assertEqual(set(facade_module.STUBS), {n for n, s in facade_module.INTERFACES.items() if not s.implemented})

    def test_review_and_admission_transactions_name_registered_kinds(self) -> None:
        for name, spec in facade_module.INTERFACES.items():
            for kind in re.findall(r"run_operation\('([a-z_]+)'", spec.transaction) + re.findall(
                    r"\| '([a-z_]+)'", spec.transaction):
                with self.subTest(method=name, kind=kind):
                    self.assertIn(kind, operations.OPERATION_CONTRACTS)
            for kind in re.findall(r"run_system_transaction\('([a-z_]+)'\)", spec.transaction):
                self.assertIn(kind, operations.SYSTEM_TXN_KINDS)

    def test_fixture_backed_shapes_match_the_ds10_fixtures_exactly(self) -> None:
        receipt = load_fixture("ds10/receipt.json")
        cases = ((C.AdmissionOperation, load_fixture("ds10/admission_operation.json")), (C.AdmissionReceipt, receipt),
                 (C.OperationScope, receipt["scope"]), (C.ReceiptProposal, receipt["proposal"]),
                 (C.Approval, load_fixture("ds10/approval.json")),
                 (C.AuthorityBinding, load_fixture("ds10/authority_metadata.json")),
                 (C.ContextSnapshot, load_fixture("ds10/context.json")),
                 (C.ContextSource, load_fixture("ds10/context.json")["source"]),
                 (C.ProposalEnvelope, load_fixture("ds10/proposal.json")),
                 (C.SourcePin, load_fixture("ds10/proposal.json")["source"]))
        for td, value in cases:
            with self.subTest(shape=td.__name__):
                self.assertEqual(_keys(td), set(value))
        self.assertEqual(set(operations.ADMISSION_RECEIPT_KEYS), _keys(C.AdmissionReceipt))
        self.assertEqual(set(operations.ADMISSION_OPERATION_KEYS), _keys(C.AdmissionOperation))
        self.assertEqual(set(operations.ADMISSION_PROPOSAL_KEYS), _keys(C.ReceiptProposal))

    def test_stubs_raise_typed_not_implemented_and_write_nothing(self) -> None:
        with synthetic_store("rp01-f02-stubs") as kit:
            before = table_counts(session(kit.facade.store).conn)
            for name, (owner, checkpoint) in sorted(facade_module.STUBS.items()):
                with self.subTest(stub=name):
                    method = getattr(kit.facade, name)
                    params = inspect.signature(method).parameters.values()
                    args = [{} for p in params if p.kind is p.POSITIONAL_OR_KEYWORD]
                    kwargs = {p.name: "x" for p in params if p.kind is p.KEYWORD_ONLY}
                    with self.assertRaises(NotImplementedYet) as cm:
                        method(*args, **kwargs)
                    self.assertEqual((cm.exception.code, cm.exception.detail),
                                     ("WP_NOT_IMPLEMENTED", {"owner_package": owner, "checkpoint": checkpoint}))
            self.assertEqual(table_counts(session(kit.facade.store).conn), before)

    # -- error registry -------------------------------------------------------------------
    def test_every_contract_code_is_registered_and_constructible(self) -> None:
        found = set()
        for doc in ("DS09_R1_MINIMUM_CONTRACT.md", "DS10_R1_MINIMUM_CONTRACT.md"):
            path = design_doc(doc)
            if path is None:
                self.skipTest("design documents not available beside the product tree")
            for m in CODE_RE.finditer(path.read_text(encoding="utf-8")):
                found.add(m.group(1) or m.group(2))
        found.discard("GROUP_REF_NOT_IN_CONTEXT")  # DS-10 §4.3: explicitly not an outward code
        self.assertGreaterEqual(len(found), 50)
        for code in sorted(found | {"REQ_CONTEXT_STALE", "RESP_SCHEMA", "GROUP_DUPLICATE_CANDIDATE",
                                    "ADM_AUTHORITY_REVOKED", "RESP_DOMAIN", "NO_REVIEWABLE_GROUP"}):
            with self.subTest(code=code):
                self.assertIn(code, CODES)
                err = PrimsError(code, "fixed text", field="has spaces and 文字")  # redaction still applies
                self.assertIn(err.outcome, errors.OUTCOMES)
                self.assertIn(err.user_action, errors.USER_ACTIONS)
                self.assertNotIn("文字", json.dumps(err.as_dict(), ensure_ascii=False))
        with self.assertRaises(AssertionError):
            PrimsError("GROUP_REF_NOT_IN_CONTEXT")
        self.assertEqual((CODES["GROUP_DUPLICATE_CANDIDATE"].outcome, CODES["DIAG_DROPPED"].outcome,
                          CODES["GROUP_TEMP_DUPLICATE"].outcome), ("warning", "degraded", "blocked"))

    def test_the_registry_is_closed(self) -> None:
        with self.assertRaises(TypeError):
            CODES["NEW_CODE"] = CODES["VAL_INVALID"]  # type: ignore[index]
        self.assertFalse([n for n in dir(errors) if "regist" in n.lower()])
        self.assertFalse(hasattr(errors, "_SPECS"))

    # -- operation / receipt kernel ---------------------------------------------------------
    def test_kernel_contracts_derive_from_the_capability_map_and_receipt_profiles(self) -> None:
        self.assertEqual(set(schema.RECEIPT_PROFILES), set(schema.RECEIPT_KINDS))
        for kind, c in operations.OPERATION_CONTRACTS.items():
            with self.subTest(kind=kind):
                self.assertIn(kind, schema.OPERATION_KINDS)
                self.assertEqual(c.capability, authority.CAPABILITY_FOR_KIND[kind])
                self.assertIn(c.capability, authority.CAPABILITIES)
                self.assertIn(c.receipt_kind, schema.RECEIPT_KINDS)
        self.assertEqual(authority.CAPABILITY_FOR_KIND["admission"], "admit")
        for kind in ("review_edit", "review_reject", "review_reopen", "review_defer", "review_approve"):
            self.assertEqual(authority.CAPABILITY_FOR_KIND[kind], "review")
        adm = schema.RECEIPT_PROFILES["admission"]
        self.assertEqual((adm.schema, adm.digest_domain, adm.wire),
                         ("prims.admission.receipt/1", "prims.admission.receipt/1", True))
        self.assertEqual(operations.OPERATION_CONTRACTS["admission"].payload_domain, "prims.admission.operation/1")
        self.assertEqual(integrity.RECEIPT_DOMAINS, {k: p.digest_domain for k, p in schema.RECEIPT_PROFILES.items()})
        unregistered = set(schema.OPERATION_KINDS) - set(operations.OPERATION_CONTRACTS)
        self.assertEqual(unregistered, {"genesis", "intake", "checkpoint", "backup", "restore_inspect",
                                        "recovery_candidate", "promote", "retire", "migrate", "rollback"})

    def test_the_ds10_receipt_digest_reproduces(self) -> None:
        receipt = load_fixture("ds10/receipt.json")
        op = load_fixture("ds10/admission_operation.json")
        self.assertEqual(operations.receipt_digest("admission", receipt), RECEIPT_FIXTURE_DIGEST)
        self.assertEqual(canonical.digest(operations.ADMISSION_OPERATION, op), receipt["payload_digest"])

    def setUp(self) -> None:
        if self._testMethodName.startswith("test_kernel_") or self._testMethodName.startswith("test_admission_"):
            cm = synthetic_store("rp01-f02")
            self.kit = cm.__enter__()
            self.addCleanup(cm.__exit__, None, None, None)
            self.f, self.store = self.kit.facade, self.kit.facade.store

    def counts(self) -> dict:
        return table_counts(session(self.store).conn)

    def refused(self, fn, code, **detail) -> PrimsError:
        before = self.counts()
        with self.assertRaises(PrimsError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code, cm.exception.as_dict())
        if detail:
            self.assertEqual(cm.exception.detail, detail)
        self.assertEqual(self.counts(), before)
        self.assertFalse(session(self.store).conn.in_transaction)
        return cm.exception

    def admission(self, op_id="adm-rp01-1", group_digest=None, **over):
        ident = self.store.identity
        scope = {"issuer": "cli", "actor": self.kit.actor, "domain_id": self.kit.domain,
                 "store_instance_id": ident.store_instance_id, "lineage_id": ident.lineage_id,
                 "operation_kind": "admission"}
        fx = load_fixture("ds10/admission_operation.json")
        op = {"operation_id": op_id, "scope": scope, "proposal_id": fx["proposal_id"],
              "proposal_revision": fx["proposal_revision"], "group_id": fx["group_id"],
              "group_digest": group_digest or fx["group_digest"]}
        return operations.OperationSpec("admission", op_id, self.kit.domain, self.kit.actor, dict(op, **over))

    def receipt_body(self, spec, **tamper):
        fx = load_fixture("ds10/receipt.json")

        def body(ctx):
            receipt = {"schema": "prims.admission.receipt/1", "receipt_id": "rcpt_synthetic",
                       "operation_id": spec.operation_id, "scope": spec.payload["scope"],
                       "proposal": dict(fx["proposal"], proposal_id=spec.payload["proposal_id"],
                                        revision=spec.payload["proposal_revision"], group_id=spec.payload["group_id"]),
                       "group_digest": spec.payload["group_digest"], "context_digest": fx["context_digest"],
                       "authority_binding_digest": fx["authority_binding_digest"],
                       "digest_profile": canonical.CANONICAL_PROFILE, "records": [], "relations": [],
                       "source_links": [], "unanchored_evidence": [], "commit_seq": ctx.seq,
                       "payload_digest": spec.payload_digest, "committed_at": fmt_utc(ctx.now, "milliseconds")}
            for key, value in tamper.items():
                if value is KeyError:
                    del receipt[key]
                else:
                    receipt[key] = value(receipt) if callable(value) else value
            # Pass only facts plus the specific forbidden override being tested.
            facts = {"proposal", "context_digest", "authority_binding_digest", "records", "relations",
                     "source_links", "unanchored_evidence"}
            return {k: v for k, v in receipt.items() if k in facts or k in tamper}
        return body

    def test_kernel_refuses_unregistered_kinds_and_contract_overrides(self) -> None:
        calls = []

        def body(ctx):
            calls.append(ctx.seq)
            return {}
        for kind in ("genesis", "intake", "checkpoint", "backup", "restore_inspect", "recovery_candidate", "promote",
                     "retire", "migrate", "rollback", "bogus"):
            with self.subTest(kind=kind):
                spec = operations.OperationSpec(kind, "rp01-kind", self.kit.domain, self.kit.actor, {})
                self.refused(lambda: operations.run_operation(self.store, spec, body), "STORE_CONSTRAINT",
                             rule="OPERATION_UNREGISTERED")
        base = dict(kind="manual_create", operation_id="rp01-over", domain_id=self.kit.domain,
                    actor_id=self.kit.actor, payload={})
        for over, rule in (({"capability": "read"}, "OPERATION_CAPABILITY"),
                           ({"receipt_kind": "admission"}, "OPERATION_RECEIPT_KIND"),
                           ({"payload_domain": "prims.admission.operation/1"}, "OPERATION_PAYLOAD_DOMAIN")):
            with self.subTest(rule=rule):
                spec = operations.OperationSpec(**base, **over)
                self.refused(lambda: operations.run_operation(self.store, spec, body), "STORE_CONSTRAINT", rule=rule)
        self.assertEqual(calls, [])

    def test_admission_receipt_through_the_real_kernel(self) -> None:
        """Kernel receipt machinery only: the body writes no records (no admission service is faked)."""
        spec = self.admission()
        result = operations.run_operation(self.store, spec, self.receipt_body(spec))
        self.assertFalse(result.replayed)
        row = session(self.store).conn.execute("SELECT receipt_id, receipt_kind, receipt_schema, receipt_canonical, receipt_digest "
                                      "FROM receipt WHERE operation_pk = ?", (result.operation_pk,)).fetchone()
        self.assertEqual(row[:3], (result.receipt["receipt_id"], "admission", "prims.admission.receipt/1"))
        self.assertEqual(row[3], canonical.canonical_text(result.receipt))
        self.assertEqual(row[4], canonical.digest("prims.admission.receipt/1", result.receipt))
        self.assertEqual(row[4], operations.receipt_digest("admission", result.receipt))
        self.assertEqual(_keys(C.AdmissionReceipt), set(result.receipt))
        self.assertTrue(self.f.verify(actor=self.kit.actor)["ok"])
        # Replay: the stored receipt, no write; a changed payload conflicts.
        before = self.counts()
        again = operations.run_operation(self.store, spec, self.receipt_body(spec))
        self.assertEqual((again.replayed, again.receipt), (True, result.receipt))
        self.assertEqual(self.counts(), before)
        other = self.admission(group_digest="sha256:" + "ab" * 32)
        self.refused(lambda: operations.run_operation(self.store, other, self.receipt_body(other)),
                     "ADM_OPERATION_CONFLICT")
        view = self.f.get_operation(actor=self.kit.actor, domain_id=self.kit.domain, kind="admission",
                                    operation_id=spec.operation_id)
        self.assertEqual((view["state"], view["receipt"]), ("completed", result.receipt))
        # Replay and lookup stay subject to current authority: revoke admit → uniform denial, receipt kept.
        self.f.revoke_grant({"operation_id": "rp01-revoke-admit", "actor": self.kit.actor,
                             "domain_id": self.kit.domain, "grantee": self.kit.actor, "capability": "admit"})
        self.refused(lambda: operations.run_operation(self.store, spec, self.receipt_body(spec)),
                     "AUTH_NOT_FOUND_OR_DENIED")
        self.refused(lambda: self.f.get_operation(actor=self.kit.actor, domain_id=self.kit.domain, kind="admission",
                                                  operation_id=spec.operation_id), "AUTH_NOT_FOUND_OR_DENIED")
        self.assertEqual(session(self.store).conn.execute("SELECT receipt_digest FROM receipt WHERE operation_pk = ?",
                                                 (result.operation_pk,)).fetchone()[0], row[4])

    def test_admission_receipt_body_must_bind_its_operation(self) -> None:
        for field, tamper in (("$", {"extra": "x"}), ("$", {"records": KeyError}),
                              ("receipt_id", {"receipt_id": "rcpt_other"}), ("commit_seq", {"commit_seq": lambda r:
                                                                                             r["commit_seq"] + 1}),
                              ("operation_id", {"operation_id": "adm-other"}),
                              ("scope", {"scope": lambda r: dict(r["scope"], actor="actor_" + "9" * 32)}),
                              ("payload_digest", {"payload_digest": "sha256:" + "00" * 32}),
                              ("schema", {"schema": "prims.store.local_receipt/1"}),
                              ("digest_profile", {"digest_profile": "other"}),
                              ("group_digest", {"group_digest": "sha256:" + "11" * 32}),
                              ("proposal", {"proposal": lambda r: dict(r["proposal"], revision=2)}),
                              ("records", {"records": {}}),
                              ("committed_at", {"committed_at": "2020-01-01T00:00:00.000Z"})):
            with self.subTest(field=field, tamper=sorted(tamper)):
                spec = self.admission(op_id=f"adm-tamper-{field.strip('$') or 'shape'}-{len(tamper)}")
                self.refused(lambda: operations.run_operation(self.store, spec, self.receipt_body(spec, **tamper)),
                             "ADM_RECEIPT_INTEGRITY", field=field)
        bad = self.admission(op_id="adm-badscope", scope={"issuer": "cli"})
        self.refused(lambda: operations.run_operation(self.store, bad, self.receipt_body(bad)), "VAL_INVALID",
                     field="scope")
        wrong_id = self.admission(op_id="adm-mismatch", operation_id="adm-other")
        self.refused(lambda: operations.run_operation(self.store, wrong_id, self.receipt_body(wrong_id)),
                     "VAL_INVALID", field="scope")

    def test_kernel_transaction_protocol(self) -> None:
        store, actor, dom = self.store, self.kit.actor, self.kit.domain
        start = session(store).conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0]

        def sys_txn(kind, body=lambda conn, seq, now: seq):
            return operations.run_system_transaction(store, kind, actor_id=actor, domain_id=dom,
                                                     capability=operations.SYSTEM_TXN_CAPABILITY[kind], body=body)
        # Legal multi-stage use: request → dispatch → ingest → an operation, each its own sealed transaction.
        seqs = [sys_txn("request"), sys_txn("dispatch"), sys_txn("ingest")]
        spec = self.admission(op_id="adm-after-stages")
        seqs.append(session(store).conn.execute("SELECT commit_seq FROM receipt WHERE receipt_id = ?", (
            operations.run_operation(store, spec, self.receipt_body(spec)).receipt["receipt_id"],)).fetchone()[0])
        self.assertEqual(seqs, list(range(start + 1, start + 5)))
        rows = session(store).conn.execute("SELECT c.txn_kind, c.operation_pk IS NULL, s.seq IS NOT NULL FROM commit_log c "
                                  "LEFT JOIN commit_seal s USING (seq) WHERE c.seq > ? ORDER BY c.seq",
                                  (start,)).fetchall()
        self.assertEqual(rows, [("request", 1, 1), ("dispatch", 1, 1), ("ingest", 1, 1), ("admission", 0, 1)])
        # No nested writer: a body that starts another kernel transaction is refused, and nothing stands.
        nested = self.admission(op_id="adm-nested")
        self.refused(lambda: sys_txn("ingest", lambda conn, seq, now: operations.run_operation(
            store, nested, self.receipt_body(nested))), "STORE_CONSTRAINT", rule="NESTED_TRANSACTION")
        # No transaction control from a body, in either primitive.
        # (RP02 R02-02: refused at statement preparation by the kernel guard, so connection control is
        # its own rule; RP01 only inspected the first token.)
        for sql, rule in (("COMMIT", "TRANSACTION_CONTROL"), ("  commit;", "TRANSACTION_CONTROL"),
                          ("END", "TRANSACTION_CONTROL"), ("ROLLBACK", "TRANSACTION_CONTROL"),
                          ("SAVEPOINT s", "TRANSACTION_CONTROL"), ("RELEASE s", "TRANSACTION_CONTROL"),
                          ("BEGIN", "TRANSACTION_CONTROL"), ("PRAGMA foreign_keys = OFF", "CONNECTION_CONTROL"),
                          ("ATTACH DATABASE ':memory:' AS x", "CONNECTION_CONTROL")):
            with self.subTest(sql=sql):
                self.refused(lambda: sys_txn("ingest", lambda conn, seq, now: conn.execute(sql)),
                             "STORE_CONSTRAINT", rule=rule)
                spec = self.admission(op_id="adm-ctl")
                self.refused(lambda: operations.run_operation(store, spec, lambda ctx: ctx.x(sql)),
                             "STORE_CONSTRAINT", rule=rule)
        # A raw COMMIT through the underlying handle is refused by the guard before it runs (RP02); the
        # deferred commit_seal foreign key remains the second line (DC-02 suites).
        raw = self.admission(op_id="adm-raw")

        def bypass(ctx):
            session(store).conn.execute("COMMIT")
        self.refused(lambda: operations.run_operation(store, raw, bypass), "STORE_CONSTRAINT",
                     rule="TRANSACTION_CONTROL")
        # A consumer-opened transaction is never joined.
        session(store).conn.execute("BEGIN")
        try:
            with self.assertRaises(PrimsError) as cm:
                self.f.capture_source(self.kit.capture_request("rp01-in-consumer-txn"))
            self.assertEqual((cm.exception.code, cm.exception.detail),
                             ("STORE_CONSTRAINT", {"rule": "NESTED_TRANSACTION"}))
        finally:
            session(store).conn.execute("ROLLBACK")


class F05F06SourceSearch(unittest.TestCase):
    """F-05: a superseded revision is never presented as current; F-06: match semantics are labelled."""

    def setUp(self) -> None:
        cm = synthetic_store("rp01-f05")
        self.kit = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        self.f = self.kit.facade

    def search(self, q):
        return self.f.search_sources(actor=self.kit.actor, domain_id=self.kit.domain, query=q)

    def refresh(self):
        while self.f.refresh_projection(actor=self.kit.actor)["indexed"]:
            pass

    def test_stale_revision_is_labelled_before_refresh_and_gone_after(self) -> None:
        k, f = self.kit, self.f
        src = f.capture_source(k.capture_request("rp01-f05-cap", text="alpha beta gamma original"))["receipt"]
        self.refresh()
        f.correct_capture({"operation_id": "rp01-f05-fix", "actor": k.actor, "domain_id": k.domain,
                           "source_id": src["source_id"], "base_revision": 1, "reason": "synthetic correction",
                           "original": {"encoding": "UTF-8", "language": "en", "normalization": "none",
                                        "text": "delta epsilon corrected"}})
        # Before refresh: the old text's hit is revision 1, labelled stale; the new text is pending, not absent.
        old = self.search("alpha")
        self.assertEqual([(i["source_id"], i["revision"], i["current_revision"], i["is_current"]) for i in old["items"]],
                         [(src["source_id"], 1, 2, False)])
        self.assertTrue(old["items"][0]["preview"].startswith("alpha"))
        self.assertEqual((old["coverage"]["complete_within_scope"], old["coverage"]["stale_items"]), (False, 1))
        self.assertGreater(old["projection_lag"], 0)
        new = self.search("delta")
        self.assertEqual((new["items"], new["coverage"]["complete_within_scope"]), ([], False))
        self.assertGreater(new["projection_lag"], 0)
        short = self.search("ps")  # bounded exact scan reads current revisions only
        self.assertEqual([(i["revision"], i["is_current"], i["match_basis"]) for i in short["items"]],
                         [(2, True, "exact_substring_scan")])
        # Exact-revision access is unchanged.
        self.assertEqual(f.get_source(actor=k.actor, domain_id=k.domain, source_id=src["source_id"],
                                      revision=1)["text"], "alpha beta gamma original")
        self.assertEqual(f.get_source(actor=k.actor, domain_id=k.domain, source_id=src["source_id"])["revision"], 2)
        # After refresh: no stale item, the new text is current, coverage complete.
        self.refresh()
        self.assertEqual((self.search("alpha")["items"], self.search("alpha")["coverage"]["complete_within_scope"]),
                         ([], True))
        got = self.search("delta")
        self.assertEqual([(i["revision"], i["current_revision"], i["is_current"], i["match_basis"])
                          for i in got["items"]], [(2, 2, True, "exact_substring")])
        self.assertEqual((got["coverage"]["stale_items"], got["coverage"]["complete_within_scope"]), (0, True))

    def test_folded_index_match_is_not_reported_as_exact(self) -> None:
        k = self.kit
        receipt = self.f.capture_source(k.capture_request("rp01-f06-cap", text="Gallium OXIDE film"))["receipt"]
        self.refresh()
        folded = self.search("oxide")["items"]
        exact = self.search("OXIDE")["items"]
        self.assertEqual([(i["source_id"], i["match_basis"]) for i in folded],
                         [(receipt["source_id"], "case_folded_index")])
        self.assertEqual([(i["source_id"], i["match_basis"]) for i in exact],
                         [(receipt["source_id"], "exact_substring")])
        view = self.f.get_source(actor=k.actor, domain_id=k.domain, source_id=receipt["source_id"])
        self.assertEqual((view["text"], view["text_sha256"]), ("Gallium OXIDE film",
                                                               canonical.text_sha256("Gallium OXIDE film")))


DENY = "AUTH_NOT_FOUND_OR_DENIED"


class F03StoreWideOwner(unittest.TestCase):
    """F-03: Store-wide administration and diagnostics are Owner-only (genesis actor), before any lookup."""

    def setUp(self) -> None:
        cm = synthetic_store("rp01-f03")
        self.kit = cm.__enter__()
        self.addCleanup(cm.__exit__, None, None, None)
        k = self.kit
        self.f, self.owner, self.D = k.facade, k.actor, k.domain
        # A restricted actor holding setup_repair (and capture/read/search) in D1, as in the review probe.
        self.a2 = self.f.create_actor({"operation_id": "f03-a2", "actor": k.actor, "domain_id": k.domain,
                                       "actor_kind": "person", "display_label": "Synthetic Restricted"}
                                      )["receipt"]["actor_id"]
        for cap in ("capture", "read", "search", "setup_repair"):
            self.f.issue_grant({"operation_id": f"f03-g-{cap}", "actor": k.actor, "domain_id": k.domain,
                                "grantee": self.a2, "capability": cap})
        self.hidden = self.f.create_domain({"operation_id": "f03-hidden", "actor": k.actor, "domain_id": k.domain,
                                            "label": "Synthetic Hidden Label"})["receipt"]["created_domain_id"]
        self.f.capture_source(k.capture_request("f03-cap", actor=self.a2))  # a pending projection marker

    def counts(self) -> dict:
        return table_counts(session(self.f.store).conn)

    def denied(self, fn) -> dict:
        before = self.counts()
        with self.assertRaises(PrimsError) as cm:
            fn()
        err = cm.exception
        self.assertEqual((err.code, err.outcome, err.detail), (DENY, "denied", {}), err.as_dict())
        self.assertFalse(session(self.f.store).conn.in_transaction)
        self.assertEqual(self.counts(), before)
        return {"doc": err.as_dict(), "text": str(err)}

    def test_status_verify_and_projection_maintenance_are_owner_only(self) -> None:
        f = self.f
        shapes = []
        for actor in (self.a2, unknown_id("actor"), "not an actor id", None):
            with self.subTest(actor=repr(actor)[:12]):
                shapes += [self.denied(lambda: f.status(actor=actor)), self.denied(lambda: f.verify(actor=actor)),
                           self.denied(lambda: f.refresh_projection(actor=actor))]
        self.assertTrue(all(s == shapes[0] for s in shapes))  # one uniform denial: nothing to tell apart
        self.assertEqual(f.status(actor=self.owner)["store_id"], self.kit.info["store_id"])
        self.assertTrue(f.verify(actor=self.owner)["ok"])
        self.assertGreater(f.refresh_projection(actor=self.owner)["indexed"], 0)

    def test_domain_creation_hidden_and_nonexistent_labels_are_indistinguishable(self) -> None:
        f, base = self.f, {"actor": self.a2, "domain_id": self.D}
        genesis_label = session(f.store).conn.execute("SELECT label FROM domain WHERE domain_id = ?", (self.D,)).fetchone()[0]
        shapes = [self.denied(lambda: f.create_domain(dict(base, operation_id=op, label=label)))
                  for op, label in (("f03-d1", "Synthetic Hidden Label"), ("f03-d2", "Synthetic Never Used Label"),
                                    ("f03-d3", genesis_label))]
        shapes.append(self.denied(lambda: f.create_domain(dict(base, operation_id="f03-d4", label="Synthetic X",
                                                               domain_id=self.hidden))))
        shapes.append(self.denied(lambda: f.create_domain(dict(base, operation_id="f03-d5", label="Synthetic X",
                                                               domain_id=unknown_id("dom")))))
        self.assertTrue(all(s == shapes[0] for s in shapes))
        # The Owner path still works, and UNIQUE(label) still holds for the Owner.
        self.assertTrue(f.create_domain({"operation_id": "f03-d6", "actor": self.owner, "domain_id": self.D,
                                         "label": "Synthetic Owner New Label"})["receipt"]["created_domain_id"])
        with self.assertRaises(PrimsError) as cm:
            f.create_domain({"operation_id": "f03-d7", "actor": self.owner, "domain_id": self.D,
                             "label": "Synthetic Hidden Label"})
        self.assertEqual((cm.exception.code, cm.exception.detail), ("OP_CONFLICT", {"field": "label"}))

    def test_setup_repair_never_creates_actors_or_confers_store_admin(self) -> None:
        f = self.f
        req = {"operation_id": "f03-a3", "actor": self.a2, "domain_id": self.D, "actor_kind": "software",
               "display_label": "Synthetic Agent"}
        ref = self.denied(lambda: f.create_actor(dict(req, actor=unknown_id("actor"))))
        self.assertEqual(self.denied(lambda: f.create_actor(dict(req))), ref)
        self.assertEqual(self.denied(lambda: f.install_catalog({"operation_id": "f03-cat", "actor": self.a2,
                                                                "domain_id": self.D,
                                                                "catalog": load_fixture("ds10/catalog.json")})), ref)
        # Domain-scoped administration stays domain-scoped (SC §4): a grant in D1 is still allowed.
        self.assertTrue(f.issue_grant({"operation_id": "f03-g2", "actor": self.a2, "domain_id": self.D,
                                       "grantee": self.a2, "capability": "review"})["receipt"]["grant_id"])
        self.assertTrue(f.create_actor(dict(req, actor=self.owner))["receipt"]["actor_id"])

    def test_unauthorized_replay_and_lookup_reveal_nothing(self) -> None:
        f = self.f
        owner_req = {"operation_id": "f03-own-1", "actor": self.owner, "domain_id": self.D, "actor_kind": "software",
                     "display_label": "Synthetic Owner Agent"}
        receipt = f.create_actor(dict(owner_req))["receipt"]
        fresh = self.denied(lambda: f.create_actor(dict(owner_req, actor=self.a2, operation_id="f03-own-2")))
        self.assertEqual(self.denied(lambda: f.create_actor(dict(owner_req, actor=self.a2))), fresh)      # replay
        self.assertEqual(self.denied(lambda: f.create_actor(dict(owner_req, actor=self.a2,
                                                                 display_label="Changed"))), fresh)     # conflict
        for kind, op in (("actor_create", "f03-own-1"), ("actor_create", "f03-none"), ("domain_create", "f03-hidden")):
            with self.subTest(kind=kind, op=op):
                self.assertEqual(self.denied(lambda: f.get_operation(actor=self.a2, domain_id=self.D, kind=kind,
                                                                     operation_id=op))["doc"], fresh["doc"])
        replay = f.create_actor(dict(owner_req))
        self.assertEqual((replay["replayed"], replay["receipt"]), (True, receipt))
        self.assertEqual(f.get_operation(actor=self.owner, domain_id=self.D, kind="actor_create",
                                         operation_id="f03-own-1")["receipt"], receipt)

    def test_fake_owner_assertions_do_not_establish_the_owner(self) -> None:
        f, conn = self.f, session(self.f.store).conn
        owner_label = conn.execute("SELECT display_label FROM actor WHERE actor_id = ?", (self.owner,)).fetchone()[0]
        twin = f.create_actor({"operation_id": "f03-twin", "actor": self.owner, "domain_id": self.D,
                               "actor_kind": "person", "display_label": owner_label})["receipt"]["actor_id"]
        f.issue_grant({"operation_id": "f03-twin-g", "actor": self.owner, "domain_id": self.D, "grantee": twin,
                       "capability": "setup_repair"})
        # Same display label, same kind, setup_repair in the genesis domain: still not the Owner.
        self.denied(lambda: f.status(actor=twin))
        self.denied(lambda: f.create_domain({"operation_id": "f03-twin-d", "actor": twin, "domain_id": self.D,
                                             "label": "Synthetic Twin Domain"}))
        # A request field cannot assert ownership: unknown fields are rejected before any effect.
        before = self.counts()
        with self.assertRaises(PrimsError) as cm:
            f.create_domain({"operation_id": "f03-twin-e", "actor": twin, "domain_id": self.D,
                             "label": "Synthetic Twin Domain", "owner": True})
        self.assertEqual((cm.exception.code, self.counts()), ("VAL_INVALID", before))
        self.assertEqual(authority.store_owner(conn), self.owner)
        genesis = conn.execute("SELECT c.actor_id, o.actor_id FROM commit_log c JOIN operation o USING (operation_pk) "
                               "WHERE c.txn_kind = 'genesis'").fetchall()
        self.assertEqual(genesis, [(self.owner, self.owner)])

    def test_cli_routes_are_owner_only(self) -> None:
        k = self.kit
        k.facade.close()  # the CLI opens its own handle
        self.addCleanup(k.reopen)

        def run(*argv):
            buf = io.StringIO()
            code = cli.main(["--dev-root", str(k.dev_root), *argv], stdout=buf)
            return code, json.loads(buf.getvalue())

        store = ("--store", str(k.store_dir))
        a2 = ("--actor", self.a2)
        routes = [("status", *store, *a2), ("verify", *store, *a2), ("projection-refresh", *store, *a2),
                  ("domain-create", *store, *a2, "--domain", self.D, "--operation-id", "f03-cli-d",
                   "--label", "Synthetic Hidden Label"),
                  ("actor-create", *store, *a2, "--domain", self.D, "--operation-id", "f03-cli-a",
                   "--kind", "software", "--label", "Synthetic CLI Agent"),
                  ("operation-show", *store, *a2, "--domain", self.D, "--kind", "actor_create",
                   "--operation-id", "f03-a2")]
        errors = []
        for argv in routes:
            with self.subTest(cmd=argv[0]):
                code, doc = run(*argv)
                self.assertEqual((code, doc["ok"], doc["error"]["code"]), (4, False, DENY))
                errors.append(doc["error"])
        self.assertTrue(all(e == errors[0] for e in errors))
        for cmd in ("status", "verify", "projection-refresh"):  # no anonymous Store-wide route remains
            with self.subTest(cmd=cmd, actor=None):
                self.assertEqual(run(cmd, *store)[1]["error"]["code"], "CLI_USAGE")
        code, doc = run("status", *store, "--actor", self.owner)
        self.assertEqual((code, doc["result"]["store_id"]), (0, k.info["store_id"]))

    def test_owner_record_must_be_unambiguous(self) -> None:
        raw = RawDB()
        try:
            self.assertEqual(authority.store_owner(raw.conn), raw.actor)
        finally:
            raw.conn.close()
        scratch = sqlite3.connect(":memory:")  # not a store: the function's own decision only
        try:
            scratch.executescript("CREATE TABLE commit_log(seq INTEGER PRIMARY KEY, txn_kind, operation_pk, actor_id);"
                                  "CREATE TABLE operation(operation_pk, operation_kind, actor_id);")
            for rows in ([], [(1, "genesis", "op1", "actor_" + "1" * 32, "op1", "genesis", "actor_" + "2" * 32)],
                         [(1, "manual_create", "op1", "actor_" + "1" * 32, "op1", "manual_create",
                           "actor_" + "1" * 32)]):
                scratch.execute("DELETE FROM commit_log")
                scratch.execute("DELETE FROM operation")
                for seq, kind, op, actor, op2, okind, oactor in rows:
                    scratch.execute("INSERT INTO commit_log VALUES (?,?,?,?)", (seq, kind, op, actor))
                    scratch.execute("INSERT INTO operation VALUES (?,?,?)", (op2, okind, oactor))
                with self.subTest(rows=len(rows)), self.assertRaises(PrimsError) as cm:
                    authority.store_owner(scratch)
                self.assertEqual((cm.exception.code, cm.exception.detail), ("OP_HELD", {"stage": "owner"}))
        finally:
            scratch.close()


class F04StructuralTransactionIntegrity(unittest.TestCase):
    """F-04: issuer registry and store-metadata lifecycle on the actual DDL (raw SQL)."""

    def setUp(self) -> None:
        self.db = RawDB()

    def tearDown(self) -> None:
        self.db.conn.close()

    def refused(self, rule, fn):
        try:
            fn()
        except sqlite3.IntegrityError as exc:
            self.assertIn(f"PRIMS:{rule}", str(exc))
        else:
            self.fail(f"accepted; expected PRIMS:{rule}")
        finally:
            if self.db.conn.in_transaction:
                self.db.conn.execute("ROLLBACK")

    def raw(self, *statements):
        def run():
            self.db.conn.execute("BEGIN")
            for sql, args in statements:
                self.db.conn.execute(sql, args)
            self.db.conn.execute("COMMIT")
        return run

    def inside(self, kind, op_kind, sql_fn):
        def run():
            with self.db.txn(kind, op_kind) as t:
                sql_fn(t)
        return run

    def snapshot(self):
        c = self.db.conn
        return (c.execute("SELECT * FROM store_meta").fetchall(), c.execute("SELECT * FROM operation_issuer").fetchall(),
                c.execute("SELECT * FROM lineage_retirement").fetchall(), self.db.count("commit_log"))

    # -- issuer registry -----------------------------------------------------------
    def test_issuer_registration_outside_genesis_or_migration_is_refused(self) -> None:
        db, before = self.db, self.snapshot()
        self.assertEqual(db.conn.execute("SELECT issuer FROM operation_issuer").fetchall(), [("cli",)])
        for kind in ("manual_create", "catalog_load", "actor_create", "domain_create", "grant_issue", "retire"):
            with self.subTest(kind=kind):
                self.refused("ISSUER_REGISTRATION", self.inside(kind, kind, lambda t: db.x(
                    "INSERT INTO operation_issuer VALUES ('cli2', 'unreviewed surface', ?)", t.seq)))
        self.refused("ISSUER_REGISTRATION", self.inside("request", None, lambda t: db.x(
            "INSERT INTO operation_issuer VALUES ('cli2', 'unreviewed surface', ?)", t.seq)))
        self.assertEqual(self.snapshot(), before)

    def test_issuer_insert_after_the_sealed_genesis_commit_is_refused(self) -> None:
        db, before = self.db, self.snapshot()
        genesis_seq = db.one("SELECT min(seq) FROM commit_log")
        for rule, sql in (("COMMIT_SEALED", "INSERT INTO operation_issuer VALUES ('cli2', 'late', ?)"),
                          ("COMMIT_SEALED", "INSERT OR REPLACE INTO operation_issuer VALUES ('cli', 'replaced', ?)")):
            with self.subTest(sql=sql[:30]):
                self.refused(rule, self.raw((sql, (genesis_seq,))))
        self.refused("IMMUTABLE", self.raw(("UPDATE operation_issuer SET description = 'changed'", ())))
        self.refused("NO_DELETE", self.raw(("DELETE FROM operation_issuer", ())))
        self.refused("COMMIT_DESIGNATION", self.inside("genesis", "genesis", lambda t: None))
        self.assertEqual(self.snapshot(), before)

    def test_unregistered_issuer_cannot_open_a_second_operation_scope(self) -> None:
        db = self.db
        with db.txn("manual_create", "manual_create", op_id="same1"):
            pass
        n = db.count("operation")

        def second(issuer):
            def run():
                with db.txn("manual_create", "manual_create", op_id="same1", issuer=issuer):
                    pass
            return run
        try:
            second("cli2")()
        except sqlite3.IntegrityError as exc:
            self.assertIn("FOREIGN KEY", str(exc))
        else:
            self.fail("an unregistered issuer opened a second operation scope")
        finally:
            if db.conn.in_transaction:
                db.conn.execute("ROLLBACK")
        with self.assertRaises(sqlite3.IntegrityError):  # the registered issuer's scope stays unique
            try:
                second("cli")()
            finally:
                if db.conn.in_transaction:
                    db.conn.execute("ROLLBACK")
        self.assertEqual(db.count("operation"), n)

    # -- store metadata ---------------------------------------------------------------
    def test_unsealed_store_metadata_changes_are_refused(self) -> None:
        before = self.snapshot()
        for sql in ("UPDATE store_meta SET store_role = 'retired'", "UPDATE store_meta SET schema_version = 2",
                    "UPDATE store_meta SET store_role = 'recovery_isolated'"):
            with self.subTest(sql=sql):
                self.refused("STORE_META_TXN", self.raw((sql, ())))
        self.assertEqual(self.snapshot(), before)

    def test_metadata_mutation_under_an_unrelated_transaction_is_refused(self) -> None:
        db, before = self.db, self.snapshot()
        for kind in ("manual_create", "capture", "catalog_load", "policy_revise", "checkpoint"):
            for sql in ("UPDATE store_meta SET store_role = 'retired'", "UPDATE store_meta SET schema_version = 2"):
                with self.subTest(kind=kind, sql=sql):
                    self.refused("STORE_META_TXN", self.inside(kind, kind, lambda t, sql=sql: db.x(sql)))
        self.refused("STORE_META_TXN", self.inside("incident", None, lambda t: db.x(
            "UPDATE store_meta SET store_role = 'retired'")))
        self.assertEqual(self.snapshot(), before)

    def test_unrecorded_retirement_and_schema_advance_are_refused(self) -> None:
        db, before = self.db, self.snapshot()
        # A 'retire' transaction may not flip the role without its lineage_retirement row...
        self.refused("STORE_META_RETIREMENT_UNRECORDED", self.inside("retire", "retire", lambda t: db.x(
            "UPDATE store_meta SET store_role = 'retired'")))
        # ...nor advance the schema (only a 'migrate' transaction with an applied migration row may).
        self.refused("STORE_META_SCHEMA_UNRECORDED", self.inside("retire", "retire", lambda t: db.x(
            "UPDATE store_meta SET schema_version = 2")))
        self.assertEqual(self.snapshot(), before)

    def test_retirement_row_is_bound_to_its_own_retire_operation(self) -> None:
        db, before = self.db, self.snapshot()
        digest = "sha256:" + "cd" * 32

        def row(lineage=None, op=None, cutoff=None, successor=None):
            return lambda t: db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,?,?,?)", lineage or db.lin,
                                  t.seq - 1 if cutoff is None else cutoff, digest, op or t.op, successor, T0, t.seq)
        self.refused("RETIREMENT_TXN", self.inside("manual_create", "manual_create", row()))
        genesis_op = db.one("SELECT operation_pk FROM commit_log WHERE seq = 1")
        self.refused("RETIREMENT_TXN", self.inside("retire", "retire", row(op=genesis_op)))
        self.refused("RETIREMENT_CUTOFF", self.inside("retire", "retire", lambda t: row(cutoff=t.seq)(t)))
        self.refused("RETIREMENT_SUCCESSOR_LATER", self.inside("retire", "retire", row(successor="lin_00000000ff01")))
        self.assertEqual(self.snapshot(), before)

    def test_legal_retirement_then_successor_and_replay_rules(self) -> None:
        db = self.db
        with db.txn("retire", "retire") as t:  # SC §3.2 step 2: quiesce
            db.x("UPDATE writer_designation SET designation_state = 'quiescing', state_seq = ? WHERE lineage_id = ?",
                 t.seq, db.lin)
        with db.txn("retire", "retire") as t:  # step 4: retired + lineage_retirement in one transaction
            db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)", db.lin, t.seq - 1,
                 "sha256:" + "cd" * 32, t.op, T0, t.seq)
            db.x("UPDATE writer_designation SET designation_state = 'retired', state_seq = ? WHERE lineage_id = ?",
                 t.seq, db.lin)
            db.x("UPDATE store_meta SET store_role = 'retired'")
            retire_seq = t.seq
        self.assertEqual(db.one("SELECT store_role FROM store_meta"), "retired")
        before = self.snapshot()
        # Unsealed successor assignment on the retired store: no transaction is admitted, so it is refused.
        self.refused("RETIREMENT_SUCCESSOR_TXN", self.raw((
            "UPDATE lineage_retirement SET successor_lineage_id = 'lin_00000000ff01'", ())))
        # Replaying the lifecycle sequence: no commit of any kind is admissible on the retired lineage, and
        # metadata cannot be re-stamped under the sealed retire seq.
        for kind in ("retire", "migrate", "promote", "genesis"):
            with self.subTest(kind=kind):
                with self.assertRaises(sqlite3.IntegrityError):
                    try:
                        self.inside(kind, kind, lambda t: None)()
                    finally:
                        if db.conn.in_transaction:
                            db.conn.execute("ROLLBACK")
        self.refused("STORE_META_TERMINAL_ROLE", self.raw(("UPDATE store_meta SET store_role = 'primary'", ())))
        self.refused("COMMIT_SEALED", self.raw((
            "UPDATE writer_designation SET designation_state = 'active', state_seq = ?", (retire_seq,))))
        self.refused("STORE_META_TXN", self.raw(("UPDATE store_meta SET schema_version = 2", ())))
        self.assertEqual(self.snapshot(), before)

    def test_successor_binding_needs_an_open_lifecycle_transaction(self) -> None:
        """The successor rule itself, on a quiescing lineage that still admits a 'retire' commit."""
        db = self.db
        with db.txn("retire", "retire") as t:
            db.x("UPDATE writer_designation SET designation_state = 'quiescing', state_seq = ? WHERE lineage_id = ?",
                 t.seq, db.lin)
        with db.txn("retire", "retire") as t:
            db.x("INSERT INTO lineage_retirement VALUES (?,?,?,?,NULL,?,?)", db.lin, t.seq - 1,
                 "sha256:" + "cd" * 32, t.op, T0, t.seq)
            # Not in the retiring transaction itself: the successor is activated (and verified) later.
            with self.assertRaises(sqlite3.IntegrityError) as cm:
                db.x("UPDATE lineage_retirement SET successor_lineage_id = 'lin_00000000ff01'")
            self.assertIn("PRIMS:RETIREMENT_SUCCESSOR_TXN", str(cm.exception))
            # (RP02 R02-07: the retirement completes in the same transaction, else the seal refuses it.)
            db.x("UPDATE writer_designation SET designation_state = 'retired', state_seq = ? WHERE lineage_id = ?",
                 t.seq, db.lin)
            db.x("UPDATE store_meta SET store_role = 'retired'")
        self.assertIsNone(db.one("SELECT successor_lineage_id FROM lineage_retirement"))

    def test_genesis_initialization_and_issuer_seed_remain_legal(self) -> None:
        fresh = RawDB()
        try:
            self.assertEqual(fresh.one("SELECT store_role FROM store_meta"), "primary")
            self.assertEqual(fresh.conn.execute("SELECT issuer FROM operation_issuer").fetchall(), [("cli",)])
            self.assertEqual(fresh.one("SELECT txn_kind FROM commit_log WHERE seq = 1"), "genesis")
        finally:
            fresh.conn.close()
        self.assertEqual(schema.ISSUER_TXN_KINDS, ("genesis", "migrate"))
        self.assertTrue(set(schema.STORE_META_TXN_KINDS) <= set(schema.TXN_KINDS))


if __name__ == "__main__":
    unittest.main()
