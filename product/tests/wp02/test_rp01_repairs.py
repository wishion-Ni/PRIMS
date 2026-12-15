"""R1-I02-A02-RP01: detailed controls for the repaired pure logic (P1-01..P1-04, related P2).

Expected results come from the accepted DS-10 text and the Owner-approved interpretations
(I-04, I-05, I-09, I-10, I-11, I-12) recorded in the claim, not from implementation output.
The shared validator is the labeled test double (not the WP01 engine); a hand-written port
double is used where a behaviour the double does not model is needed.
"""

from __future__ import annotations

import copy
import json
import unittest

from prims.ai import codes, groups, pipeline
from prims.ai import context as cm
from prims.ai.envelope import LocalState
from prims.ai.ports import EDGE_ONLY, FALLBACK_LOCATION, FALLBACK_REASON, Problem, SlotRule
from wp02_support import builders as B
from wp02_support import loader
from wp02_support.doubles import CF02_SLOT_RULES, DoubleCatalogValidator, DoubleDigest

D = DoubleDigest()
UNKNOWN_EV = {"basis": "unknown", "reason": "not stated", "certainty": "unknown", "epistemic_status": "unknown"}


def details(out, gi=0):
    return [f.detail for f in out.groups[gi].findings]


def cf01():
    snap = B.cf01_context()
    return snap, B.cf01_proposal(snap), B.cf01_shared()


def ops_of(p):
    return p["groups"][0]["operations"]


def find_op(p, **match):
    return next(o for o in ops_of(p) if all(o.get(k) == v for k, v in match.items()))


def drop_edge(p, rel, temp):
    ops = ops_of(p)
    i = next(i for i, o in enumerate(ops)
             if o["op"] == "add_relation" and o["rel_type"] == rel and o["subject"].get("temp_id") == temp)
    return ops.pop(i)


# =============================================================================================
class P102ProvenanceControls(unittest.TestCase):
    def test_interval_descendants_are_permitted_only_where_the_value_has_them(self):
        snap, p, sh = cf01()
        b1 = find_op(p, temp_id="tmp_b1")
        ev = b1["field_evidence"]
        self.assertTrue({"attributes.effective_scope.start", "attributes.effective_scope.end"} <= set(ev))
        self.assertEqual(B.run(p, snap.context, sh=sh).groups[0].status, "valid")        # accepted fixture
        ev["attributes.effective_scope.boundary"] = copy.deepcopy(ev["attributes.effective_scope.start"])
        self.assertEqual(B.run(p, snap.context, sh=sh).groups[0].status, "valid")        # explicit boundary path
        ev["attributes.effective_scope.middle"] = copy.deepcopy(ev["attributes.effective_scope.start"])
        out = B.run(p, snap.context, sh=sh)
        self.assertIn("evidence_for_unasserted_field", details(out))

    def test_a_scalar_or_enum_attribute_has_no_descendant_evidence(self):
        snap, p, sh = cf01()
        b1 = find_op(p, temp_id="tmp_b1")
        b1["field_evidence"]["attributes.role.start"] = copy.deepcopy(b1["field_evidence"]["attributes.role"])
        self.assertIn("evidence_for_unasserted_field", details(B.run(p, snap.context, sh=sh)))

    def test_start_evidence_for_an_interval_without_a_start_is_not_permitted(self):
        snap, p, sh = cf01()
        b1 = find_op(p, temp_id="tmp_b1")
        del b1["attributes"]["effective_scope"]["start"]
        out = B.run(p, snap.context, sh=sh)
        self.assertIn("evidence_for_unasserted_field", details(out))

    def test_assertion_path_belongs_to_relations_only(self):
        snap, p, sh = cf01()
        attempt = find_op(p, temp_id="tmp_attempt")
        attempt["field_evidence"]["$assertion"] = copy.deepcopy(attempt["field_evidence"]["attributes.status"])
        self.assertIn("evidence_for_unasserted_field", details(B.run(p, snap.context, sh=sh)))

    def test_evidence_for_an_unsupplied_qualifier_is_refused(self):
        p = B.g1_only()
        B.g1_op(p, 1)["field_evidence"]["qualifiers.intent"] = copy.deepcopy(B.g1_op(p, 1)["field_evidence"]["$assertion"])
        self.assertIn("evidence_for_unasserted_field", details(B.run(p)))

    def _plan_context(self):
        cands = copy.deepcopy(B.CF01_CANDIDATES) + [
            {"object_id": "plan_syn_1", "revision": 1, "type": "experiment_plan", "label": "plan", "aliases": []}]
        return cm.build_context(cm.ContextInputs(
            "req_cf01", "dom_synthetic_personal", loader.profile("cf02_reconstructed_catalog"), "src_cf01", 1,
            loader.CF01_SOURCE_TEXT, cm.CaptureClockProfile("2026-01-05T13:00:00+09:00", cm.CLOCK_TRUSTED), cands), B.DIGEST)

    def _with_plan_edge(self, with_intent_evidence: bool):
        snap = self._plan_context()
        p = B.cf01_proposal(snap)
        attempt = find_op(p, temp_id="tmp_attempt")
        del attempt["unknowns"]
        del attempt["field_evidence"]["unknowns.plan_ref"]
        edge = copy.deepcopy(find_op(p, rel_type="attempt_participates"))
        edge.update(rel_type="attempt_realizes_plan", object={"existing_id": "plan_syn_1", "expected_revision": 1},
                    qualifiers={"intent": "actual", "evidence_status": "stated"})
        if with_intent_evidence:
            edge["field_evidence"]["qualifiers.intent"] = copy.deepcopy(edge["field_evidence"]["$assertion"])
        ops_of(p).append(edge)
        return snap, p

    def test_catalog_declared_scientific_qualifier_requires_its_own_evidence(self):
        snap, p = self._with_plan_edge(False)
        out = B.run(p, snap.context, sh=B.cf01_shared())
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("evidence_missing", details(out))

    def test_catalog_declared_scientific_qualifier_with_evidence_is_valid(self):
        snap, p = self._with_plan_edge(True)
        out = B.run(p, snap.context, sh=B.cf01_shared())
        self.assertEqual((out.groups[0].status, details(out)), ("valid", []))

    def test_scientific_qualifier_knowledge_comes_only_from_the_shared_port(self):
        """A port that declares no scientific qualifier requires none: WP02 holds no catalog rules."""
        snap, p = self._with_plan_edge(False)

        class NoScientific(DoubleCatalogValidator):
            def qualifier_evidence_required(self, catalog, rel_type):
                return []

        out = B.run(p, snap.context, sh=NoScientific(CF02_SLOT_RULES))
        self.assertEqual(out.groups[0].status, "valid")

    def test_trusted_reference_in_evidence_is_checked_for_every_basis(self):
        for basis, extra in (("derived", {"derivation": "d"}), ("unknown", {"reason": "r"}),
                             ("source_anchor", {"derivation": "d"}), ("trusted_context", {})):
            with self.subTest(basis=basis):
                p = B.g1_only()
                e = B.g1_op(p, 0)["field_evidence"]["attributes.attempt_count"]
                e.clear()
                e.update(basis=basis, certainty="unknown" if basis == "unknown" else "deterministic_normalization",
                         epistemic_status="reported", context_ref={"context_ref": "ctx:nope", "value": "x"}, **extra)
                if basis == "source_anchor":
                    e["anchor"] = {"start": 7, "end": 15, "quote": B.s25_context()["source"]["text"][7:15]}
                self.assertIn(codes.GROUP_TRUSTED_CONTEXT, [f.code for f in B.run(p).groups[0].findings])


# =============================================================================================
class P103PendingAndMandatoryEdges(unittest.TestCase):
    PENDING = {"measured_specimen.object"}
    DECL = {"basis": "source_anchor", "certainty": "explicit_statement", "epistemic_status": "reported"}

    def _declared_pending_group(self, shared_pending=True):
        """measurement_event -(pending, declares its object unresolved)-> a group-local specimen.

        RD-01 representation: the catalog-declared qualifier ``unresolved_participant`` names the
        endpoint, with its own evidence entry, separate from the relation-wide ``$assertion``. The
        temp-ID endpoint form is the only one that can carry it, and it is *not* accepted (see
        ``test_rp03_identity``); this helper builds every other condition correctly.
        """
        p = B.g1_only()
        ops = p["groups"][0]["operations"]
        ops.insert(1, {
            "op": "create_object", "temp_id": "tmp_specimen", "type": "specimen", "label": "specimen",
            "attributes": {"note": "recorded in source"},
            "field_evidence": {"attributes.note": copy.deepcopy(ops[0]["field_evidence"]["attributes.observation"])},
            "anchor": copy.deepcopy(ops[0]["anchor"]),
        })
        rel = ops[2]
        rel["object"] = {"temp_id": "tmp_specimen"}
        rel["qualifiers"].update(evidence_status="pending", unresolved_participant="object")
        rel["field_evidence"]["$assertion"] = {"basis": "unknown", "reason": "association not established", "certainty": "unknown",
                                               "epistemic_status": "unknown"}
        rel["field_evidence"]["qualifiers.unresolved_participant"] = dict(self.DECL, anchor=copy.deepcopy(rel["anchor"]))
        ctx = B.s25_context()
        ctx["catalog"]["relation_types"]["measured_specimen"]["qualifiers"]["unresolved_participant"] = ["subject", "object"]
        return p, ctx, DoubleCatalogValidator(pending=self.PENDING if shared_pending else set())

    def test_pending_without_the_endpoint_declaration_is_blocked(self):
        p, ctx, sh = self._declared_pending_group()
        rel = p["groups"][0]["operations"][2]
        rel["qualifiers"].pop("unresolved_participant")
        rel["field_evidence"].pop("qualifiers.unresolved_participant")
        self.assertIn("pending_without_declared_unresolved_participant", details(B.run(p, ctx, sh=sh)))

    def test_pending_needs_the_catalog_to_allow_that_endpoint(self):
        p, ctx, sh = self._declared_pending_group(shared_pending=False)
        self.assertIn("pending_endpoint_not_permitted", details(B.run(p, ctx, sh=sh)))

    def test_pending_needs_explicit_unknown_provenance(self):
        p, ctx, sh = self._declared_pending_group()
        a = p["groups"][0]["operations"][2]["field_evidence"]["$assertion"]
        a.update(basis="source_anchor", certainty="explicit_statement",
                 anchor=copy.deepcopy(p["groups"][0]["operations"][2]["anchor"]))
        a.pop("reason")
        self.assertIn("pending_requires_unknown_assertion_evidence", details(B.run(p, ctx, sh=sh)))

    def test_pending_between_two_resolved_endpoints_is_never_valid(self):
        p = B.g1_only()
        op = B.g1_op(p, 1)
        op["qualifiers"]["evidence_status"] = "pending"
        op["field_evidence"]["$assertion"] = {"basis": "unknown", "reason": "r", "certainty": "unknown", "epistemic_status": "unknown"}
        sh = DoubleCatalogValidator(pending={"measured_specimen.object"})  # the resolved-pin position
        out = B.run(p, sh=sh)
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertIn("pending_without_declared_unresolved_participant", details(out))

    def test_edge_only_slots_are_mandatory_in_the_cf01_group(self):
        for rel in ("binding_of_attempt", "binding_uses_instrument"):
            with self.subTest(rel=rel):
                snap, p, sh = cf01()
                drop_edge(p, rel, "tmp_b1")
                out = B.run(p, snap.context, sh=sh)
                self.assertEqual(out.groups[0].status, "blocked")
                self.assertIn("mandatory_edge_missing", details(out))

    def test_edge_only_slot_cannot_be_replaced_by_an_unknown(self):
        for rel in ("binding_of_attempt", "binding_uses_instrument"):
            with self.subTest(rel=rel):
                snap, p, sh = cf01()
                drop_edge(p, rel, "tmp_b1")
                b1 = find_op(p, temp_id="tmp_b1")
                b1["unknowns"] = [{"slot": rel, "reason": "not stated"}]
                b1["field_evidence"][f"unknowns.{rel}"] = copy.deepcopy(UNKNOWN_EV)
                out = B.run(p, snap.context, sh=sh)
                self.assertEqual(out.groups[0].status, "blocked")
                self.assertIn("mandatory_edge_cannot_be_unknown", details(out))

    def test_a_pending_edge_does_not_satisfy_a_mandatory_edge(self):
        snap, p, sh = cf01()
        edge = next(o for o in ops_of(p) if o["op"] == "add_relation" and o["rel_type"] == "binding_of_attempt"
                    and o["subject"] == {"temp_id": "tmp_b1"})
        edge["qualifiers"]["evidence_status"] = "pending"
        edge["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_EV)
        sh = DoubleCatalogValidator(CF02_SLOT_RULES, pending={"binding_of_attempt.object"})
        out = B.run(p, snap.context, sh=sh)
        self.assertIn("mandatory_edge_missing", details(out))

    def test_edge_or_unknown_slot_is_exactly_one(self):
        snap, p, sh = cf01()
        drop_edge(p, "binding_uses_configuration", "tmp_b1")
        self.assertIn("required_slot_edge_xor_unknown", details(B.run(p, snap.context, sh=sh)))        # neither
        b1 = find_op(p, temp_id="tmp_b1")
        b1["unknowns"] = [{"slot": "configuration_ref", "reason": "not stated"}]
        b1["field_evidence"]["unknowns.configuration_ref"] = copy.deepcopy(UNKNOWN_EV)
        self.assertEqual(B.run(p, snap.context, sh=sh).groups[0].status, "valid")                      # unknown only
        p2 = B.cf01_proposal(snap)
        find_op(p2, temp_id="tmp_b1")["unknowns"] = [{"slot": "configuration_ref", "reason": "x"}]
        find_op(p2, temp_id="tmp_b1")["field_evidence"]["unknowns.configuration_ref"] = copy.deepcopy(UNKNOWN_EV)
        self.assertIn("required_slot_edge_xor_unknown", details(B.run(p2, snap.context, sh=sh)))       # both

    def test_slot_rule_kinds_are_validated_by_the_port_contract(self):
        with self.assertRaises(ValueError):
            SlotRule("s", "r", "subject", "sometimes")
        self.assertTrue(SlotRule("s", "r", "subject", EDGE_ONLY).required)
        self.assertFalse(SlotRule("s", "r", "subject", "optional").required)


# =============================================================================================
class P104AndI09ContextVariants(unittest.TestCase):
    """Owner-approved I-09: two V1 context variants; untrusted/unusable clock omits, never nulls."""

    TRUSTED_SCOPE = ["request_id", "domain_id", "catalog_version", "catalog_digest", "catalog", "source.source_id",
                     "source.revision", "source.captured_at", "source.text", "source.text_sha256", "candidates",
                     "trusted_context"]
    UNTRUSTED_SCOPE = [s for s in TRUSTED_SCOPE if s != "source.captured_at"]

    def setUp(self):
        self.spec = loader.ds10("s62_context")
        self.fx = json.loads((loader.FIXTURES / "test_profiles" / "untrusted_clock_context.json").read_bytes().decode("utf-8"))

    def _inputs(self, clock):
        s = self.spec["source"]
        return cm.ContextInputs(self.spec["request_id"], self.spec["domain_id"], self.spec["catalog"], s["source_id"],
                                s["revision"], s["text"], clock, self.spec["candidates"])

    def test_historical_trusted_variant_is_unchanged(self):
        snap = cm.build_context(self._inputs(cm.CaptureClockProfile(self.spec["source"]["captured_at"], cm.CLOCK_TRUSTED)), D)
        self.assertEqual(snap.context, self.spec)
        self.assertEqual(snap.context_digest, "sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8")
        self.assertEqual(list(snap.disclosure_scope), self.TRUSTED_SCOPE)

    def test_untrusted_variant_omits_both_fields_but_keeps_the_trusted_context_object(self):
        for name, clock in (("suspect_clock", cm.CaptureClockProfile(self.spec["source"]["captured_at"], cm.CLOCK_SUSPECT)),
                            ("unusable_offset_clock", cm.CaptureClockProfile("2026-12-11T09:30:00-00:00", cm.CLOCK_TRUSTED))):
            with self.subTest(variant=name):
                snap = cm.build_context(self._inputs(clock), D)
                c = snap.context
                self.assertNotIn("captured_at", c["source"])
                self.assertEqual(c["trusted_context"], {})           # object retained, entry omitted, not nulled
                self.assertNotIn("null", json.dumps(c["source"]).replace('"text"', ""))  # no null substitute
                self.assertEqual(list(snap.disclosure_scope), self.UNTRUSTED_SCOPE)
                self.assertEqual(cm.check_context_shape(c), [])
                # everything else is byte-identical to the accepted context
                trimmed = copy.deepcopy(self.spec)
                del trimmed["source"]["captured_at"]
                trimmed["trusted_context"] = {}
                self.assertEqual(c, trimmed)

    def test_original_clock_evidence_is_retained_locally_and_never_disclosed(self):
        clock = cm.CaptureClockProfile("2026-12-11T09:30:00-00:00", cm.CLOCK_TRUSTED)
        snap = cm.build_context(self._inputs(clock), D)
        self.assertEqual((snap.clock_decision.original_trust, snap.clock_decision.original_value,
                          snap.clock_decision.reason), (cm.CLOCK_TRUSTED, "2026-12-11T09:30:00-00:00", "unknown_local_offset"))
        self.assertNotIn("09:30:00-00:00", json.dumps(snap.context, ensure_ascii=False))

    def test_labeled_untrusted_fixture_matches_construction_and_digest_rules(self):
        self.assertIn("TEST PROFILE", self.fx["label"])
        am = loader.ds10("s62_authority_metadata")
        local = cm.LocalAuthority(**{k: am[k] for k in (
            "request_id", "store_instance_id", "lineage_id", "domain_id", "route_id", "recipient", "policy_revision",
            "prompt_template_version")})
        for name, v in self.fx["variants"].items():
            with self.subTest(variant=name):
                clock = cm.CaptureClockProfile(v["local_clock_evidence"]["value"], v["local_clock_evidence"]["trust"])
                snap = cm.build_context(self._inputs(clock), D)
                self.assertEqual(snap.context, v["context"])
                self.assertEqual(list(snap.disclosure_scope), v["disclosure_scope"])
                self.assertEqual(list(snap.disclosure_scope), self.UNTRUSTED_SCOPE)
                self.assertEqual(snap.catalog_digest, v["catalog_digest"])
                self.assertEqual(snap.context_digest, v["context_digest"])
                self.assertEqual(cm.authority_preimage(local, snap.disclosure_scope), v["authority_preimage"])
                self.assertEqual(cm.authority_binding_digest(local, snap, D), v["authority_binding_digest"])
                # the catalog digest is a function of the catalog only: the clock cannot change it
                self.assertEqual(v["catalog_digest"], self.spec["catalog_digest"])
                # the context and authority digests *do* change with the variant (scope shrinks visibly)
                self.assertNotEqual(v["context_digest"], "sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8")
                self.assertNotEqual(v["authority_binding_digest"], am["authority_binding_digest"])

    def test_relative_time_stays_unresolved_when_no_reference_was_disclosed(self):
        snap = cm.build_context(self._inputs(cm.CaptureClockProfile("x", cm.CLOCK_UNKNOWN)), D)
        p = B.g1_only()
        occ = B.g1_op(p, 0)["attributes"]["occurred"]
        self.assertEqual(occ["kind"], "relative")
        out = B.run(p, snap.context)           # relative time names the (omitted) ctx:source.captured_at
        self.assertIn(codes.GROUP_TRUSTED_CONTEXT, [f.code for f in out.groups[0].findings])
        occ.pop("reference_time")               # resolved value without any reference: DC-01
        occ["value"] = "2026-12-10T00:00:00+09:00"
        self.assertIn("relative_time_without_trusted_reference", details(B.run(p, snap.context)))
        occ.pop("value")                        # unresolved relative time stays allowed
        self.assertEqual(B.run(p, snap.context).groups[0].status, "valid")

    def test_trusted_path_validates_supplied_facts_but_is_not_store_clock_verification(self):
        """The class is a *supplied* fact; mapping a real Store profile onto it is CR-06."""
        self.assertTrue(cm.decide_clock(cm.CaptureClockProfile("2026-01-05T13:00:00+09:00", cm.CLOCK_TRUSTED)).trusted)
        self.assertFalse(cm.decide_clock(cm.CaptureClockProfile("2026-01-05T13:00:00+09:00", cm.CLOCK_USER_STATED)).trusted)


# =============================================================================================
class P2ContextShapeAndBinding(unittest.TestCase):
    def _out(self, ctx, **kw):
        return pipeline.validate_parsed(B.s25_proposal(), ctx, LocalState(), B.shared(), **kw)

    def test_malformed_contexts_yield_finite_diagnostics_never_exceptions(self):
        good = B.s25_context()
        mutations = {
            "none": lambda c: None, "list": lambda c: [], "string": lambda c: "ctx", "int": lambda c: 7, "empty": lambda c: {},
            "request_id_int": lambda c: c.update(request_id=1),
            "catalog_list": lambda c: c.update(catalog=[]),
            "catalog_none": lambda c: c.update(catalog=None),
            "source_list": lambda c: c.update(source=[]),
            "source_text_int": lambda c: c["source"].update(text=5),
            "source_text_none": lambda c: c["source"].update(text=None),
            "source_revision_bool": lambda c: c["source"].update(revision=True),
            "source_revision_str": lambda c: c["source"].update(revision="1"),
            "source_hash_int": lambda c: c["source"].update(text_sha256=3),
            "candidates_dict": lambda c: c.update(candidates={}),
            "candidates_none": lambda c: c.update(candidates=None),
            "candidate_int": lambda c: c["candidates"].append(5),
            "candidate_revision_float": lambda c: c["candidates"][0].update(revision=1.5),
            "candidate_unhashable_id": lambda c: c["candidates"][0].update(object_id=[1]),
            "trusted_list": lambda c: c.update(trusted_context=[]),
            "trusted_entry_int": lambda c: c["trusted_context"].update({"ctx:source.captured_at": 3}),
            "trusted_entry_unhashable_value": lambda c: c["trusted_context"].update(
                {"ctx:source.captured_at": {"type": "instant", "value": []}}),
            "captured_at_int": lambda c: c["source"].update(captured_at=5),
            "extra_field": lambda c: c.update(route_id="x"),
        }
        for name, fn in mutations.items():
            with self.subTest(mutation=name):
                ctx = copy.deepcopy(good)
                res = fn(ctx)
                ctx = res if name in ("none", "list", "string", "int", "empty") else ctx
                out = self._out(ctx)                                  # must not raise
                self.assertEqual(out.kind, "context_invalid")
                self.assertTrue(out.context_problems)
                self.assertFalse(out.proposal_may_be_stored)
                self.assertTrue(all(isinstance(t, str) and t.replace("_", "").isalnum() for t in out.context_problems))
                json.dumps(out.outward())                              # outward form is plain data

    def test_trusted_reference_surface_is_capture_metadata_only(self):
        ctx = B.s25_context()
        ctx["trusted_context"]["ctx:flag"] = {"type": "boolean", "value": True}
        self.assertIn("trusted_context_ref_not_permitted", self._out(ctx).context_problems)
        ctx = B.s25_context()
        ctx["trusted_context"]["ctx:processing.now"] = {"type": "instant", "value": "2026-12-11T09:30:00+09:00"}
        self.assertEqual(self._out(ctx).kind, "context_invalid")

    def test_source_text_digest_and_catalog_version_are_reverified(self):
        ctx = B.s25_context()
        ctx["source"]["text"] += "x"
        self.assertIn("source_text_digest_mismatch", self._out(ctx).context_problems)
        ctx = B.s25_context()
        ctx["catalog_version"] = "prims.catalog/2"
        self.assertIn("catalog_version_mismatch", self._out(ctx).context_problems)

    def test_disclosed_captured_at_must_itself_be_a_usable_instant(self):
        ctx = B.s25_context()
        bad = "2026-12-11T09:30:00-00:00"
        ctx["source"]["captured_at"] = bad
        ctx["trusted_context"]["ctx:source.captured_at"]["value"] = bad
        self.assertIn("captured_at_not_a_usable_instant", self._out(ctx).context_problems)

    def test_digest_bindings_are_reverified_when_the_shared_digest_port_is_supplied(self):
        ctx = B.s25_context()
        good_digest = D.digest(cm.CONTEXT_DOMAIN, ctx)
        ok = pipeline.validate_parsed(B.s25_proposal(), ctx, LocalState(), B.shared(), digest=D,
                                      expected_context_digest=good_digest)
        self.assertEqual(ok.kind, "reviewable")
        bad = pipeline.validate_parsed(B.s25_proposal(), ctx, LocalState(), B.shared(), digest=D,
                                       expected_context_digest="sha256:" + "0" * 64)
        self.assertEqual((bad.kind, bad.context_problems), ("context_invalid", ("context_digest_mismatch",)))
        tampered = copy.deepcopy(ctx)
        tampered["catalog"]["object_types"]["specimen"]["attributes"]["extra"] = "text"
        out = pipeline.validate_parsed(B.s25_proposal(), tampered, LocalState(), B.shared(), digest=D)
        self.assertEqual(out.context_problems, ("catalog_digest_mismatch",))

    def test_gates_still_run_before_the_context_is_examined(self):
        out = pipeline.validate_parsed(B.s25_proposal(), None, LocalState(authority="absent_or_inconsistent"), B.shared())
        self.assertEqual((out.kind, out.envelope_finding.code), ("denied", codes.AUTH_NOT_FOUND_OR_DENIED))

    def test_accepted_contexts_still_pass_the_shape_and_binding_check(self):
        for name in ("s62_context", "p13_context"):
            self.assertEqual(cm.check_context_shape(loader.ds10(name)), [], name)
        for variant in loader.profile("untrusted_clock_context")["variants"].values():
            self.assertEqual(cm.check_context_shape(variant["context"]), [])


# =============================================================================================
class P2DiagnosticSafety(unittest.TestCase):
    CANARY = "SECRET_CANARY_7f3a"

    def _port(self, problem):
        class P(DoubleCatalogValidator):
            def check_object(self, catalog, type_key, attributes):
                return [problem] if type_key == "measurement_event" else super().check_object(catalog, type_key, attributes)
        return P()

    def _assert_safe(self, out):
        blob = json.dumps(out.outward(), ensure_ascii=False) + repr(out.groups)
        self.assertNotIn(self.CANARY, blob)

    def test_arbitrary_paths_and_reasons_from_a_shared_port_are_never_forwarded(self):
        cases = [
            Problem(codes.GROUP_SEMANTIC, f"attributes.{self.CANARY}.deep[3]", f"bad value {self.CANARY}"),
            Problem(codes.GROUP_SEMANTIC, "attributes", f"unit {self.CANARY} unknown"),
            Problem(codes.GROUP_SEMANTIC, f"{self.CANARY}", "attribute_kind"),
            Problem(f"GROUP_{self.CANARY}", "attributes", "attribute_kind"),
        ]
        for prob in cases:
            with self.subTest(problem=prob):
                out = B.run(B.g1_only(), sh=self._port(prob))
                self._assert_safe(out)
                f = out.groups[0].findings[0]
                self.assertEqual(f.code, codes.GROUP_SEMANTIC)
                self.assertRegex(f.path, r"^operations\[0\]\.[a-z_]+$")
                self.assertRegex(f.detail, r"^[a-z_]+$")

    def test_known_locations_and_reasons_pass_through_as_finite_tokens(self):
        out = B.run(B.g1_only(), sh=self._port(Problem(codes.GROUP_SEMANTIC, "attributes", "attribute_kind")))
        f = out.groups[0].findings[0]
        self.assertEqual((f.path, f.detail), ("operations[0].attributes", "attribute_kind"))

    def test_unlisted_location_and_reason_use_the_documented_fallbacks(self):
        out = B.run(B.g1_only(), sh=self._port(Problem(codes.GROUP_SEMANTIC, "elsewhere", "novel_reason")))
        f = out.groups[0].findings[0]
        self.assertEqual((f.path, f.detail), (f"operations[0].{FALLBACK_LOCATION}", FALLBACK_REASON))

    def test_malformed_port_return_values_are_contained(self):
        for bad in (None, [None], ["text"], [object()], [Problem([], [], [])], 5):
            with self.subTest(bad=repr(bad)[:20]):
                class P(DoubleCatalogValidator):
                    def check_object(self, catalog, type_key, attributes):
                        return bad
                out = B.run(B.g1_only(), sh=P())
                self.assertEqual(out.groups[0].status, "blocked")
                self.assertEqual(out.groups[0].findings[0].code, codes.GROUP_SEMANTIC)

    def test_unexpected_code_from_a_port_is_not_registered_and_not_echoed(self):
        out = B.run(B.g1_only(), sh=self._port(Problem(f"X_{self.CANARY}", "attributes", "attribute_kind")))
        self._assert_safe(out)
        self.assertEqual(out.groups[0].findings[0].code, codes.GROUP_SEMANTIC)

    def test_a_group_ref_unavailable_from_a_port_keeps_its_existing_code(self):
        out = B.run(B.g1_only(), sh=self._port(Problem(codes.GROUP_REF_UNAVAILABLE, "attributes", "attribute_kind")))
        self.assertEqual(out.groups[0].findings[0].code, codes.GROUP_REF_UNAVAILABLE)

    def test_no_finding_path_or_detail_echoes_model_names_across_a_defect_sweep(self):
        p = B.g1_only()
        op = B.g1_op(p, 0)
        op["attributes"][self.CANARY] = "x"
        op["field_evidence"][f"attributes.{self.CANARY}.child"] = copy.deepcopy(op["field_evidence"]["attributes.observation"])
        op["unknowns"] = [{"slot": self.CANARY, "reason": "r"}]
        B.g1_op(p, 1)["subject"] = {"temp_id": self.CANARY}
        B.g1_op(p, 1)["object"] = {"existing_id": self.CANARY, "expected_revision": 1}
        out = B.run(p)
        self.assertEqual(out.groups[0].status, "blocked")
        self._assert_safe(out)


# =============================================================================================
class P2ReceivedRequestLifecycle(unittest.TestCase):
    """DS-10 4.2: pre-dispatch binding, echo mismatch in a parsed response and old-lineage recovery
    are three distinct lifecycle points."""

    def test_pre_dispatch_binding_failure_was_never_parsed(self):
        out = B.run_bytes(b"{", local=LocalState(request_binding="mismatch"))
        f = out.envelope_finding
        self.assertEqual((f.code, f.parse_state, f.attempt), (codes.REQ_BINDING, "never_parsed", "not_parsed"))
        self.assertEqual(f.outward()["parse_state"], "never_parsed")

    def test_echo_mismatch_of_an_already_parsed_response_is_not_labeled_never_parsed(self):
        p = B.s25_proposal()
        p["request_id"] = "req_other"
        f = B.run(p).envelope_finding
        self.assertEqual((f.code, f.detail), (codes.REQ_BINDING, "echo_mismatch"))
        self.assertEqual(f.parse_state, "parsed")
        self.assertNotEqual(f.attempt, "not_parsed")
        self.assertEqual(f.outward()["parse_state"], "parsed")

    def test_old_lineage_hold_is_held_before_parse_and_distinct_from_binding(self):
        f = B.run_bytes(b"not json", local=LocalState(lineage="other")).envelope_finding
        self.assertEqual((f.code, f.parse_state, f.attempt), (codes.REC_OLD_LINEAGE, "never_parsed", "held_before_parse"))

    def test_authority_denial_precedes_parse(self):
        f = B.run_bytes(b"{", local=LocalState(authority="absent_or_inconsistent")).envelope_finding
        self.assertEqual((f.code, f.parse_state), (codes.AUTH_NOT_FOUND_OR_DENIED, "never_parsed"))

    def test_parse_failure_and_content_findings_are_not_confused_with_gate_findings(self):
        self.assertEqual(B.run_bytes(b"{").envelope_finding.parse_state, "parse_failed")
        p = B.s25_proposal()
        p["domain_id"] = "dom_other"
        self.assertEqual(B.run(p).envelope_finding.parse_state, "parsed")

    def test_other_echo_mismatches_are_parsed_too(self):
        for key, value, code in (("source_id", "src_other", codes.REQ_SOURCE), ("text_sha256", "sha256:" + "0" * 64, codes.RESP_SOURCE_INTEGRITY)):
            p = B.s25_proposal()
            p["source"][key] = value
            f = B.run(p).envelope_finding
            self.assertEqual((f.code, f.parse_state), (code, "parsed"))


# =============================================================================================
class I04GateOrderAgreesWithTheDocumentedRanking(unittest.TestCase):
    """The contract documents: lineage, authority/scope, pre-dispatch binding; then (after parse)
    request_id, source id/revision, source hash, catalog/stale, domain, then shape/limits."""

    def test_pre_parse_gate_order(self):
        every = LocalState(lineage="other", authority="absent_or_inconsistent", request_binding="mismatch")
        self.assertEqual(B.run_bytes(b"{", local=every).envelope_finding.code, codes.REC_OLD_LINEAGE)
        two = LocalState(authority="absent_or_inconsistent", request_binding="mismatch")
        self.assertEqual(B.run_bytes(b"{", local=two).envelope_finding.code, codes.AUTH_NOT_FOUND_OR_DENIED)
        self.assertEqual(B.run_bytes(b"{", local=LocalState(request_binding="mismatch")).envelope_finding.code, codes.REQ_BINDING)

    def test_post_parse_echo_order(self):
        p = B.s25_proposal()
        p["request_id"], p["source"]["source_id"], p["source"]["text_sha256"] = "r", "s", "sha256:" + "0" * 64
        p["catalog_version"], p["domain_id"] = "v", "d"
        order = []
        for key, fix in (("request_id", lambda q: q.update(request_id=B.s25_context()["request_id"])),
                         ("source_id", lambda q: q["source"].update(source_id=B.s25_context()["source"]["source_id"])),
                         ("text_sha256", lambda q: q["source"].update(text_sha256=B.s25_context()["source"]["text_sha256"])),
                         ("catalog_version", lambda q: q.update(catalog_version=B.s25_context()["catalog_version"])),
                         ("domain_id", lambda q: q.update(domain_id=B.s25_context()["domain_id"]))):
            order.append(B.run(p).envelope_finding.code)
            fix(p)
        self.assertEqual(order, [codes.REQ_BINDING, codes.REQ_SOURCE, codes.RESP_SOURCE_INTEGRITY,
                                 codes.REQ_CONTEXT_STALE, codes.RESP_DOMAIN])


# =============================================================================================
class TotalityOverJunkValues(unittest.TestCase):
    """The pure validator is total: wrong-typed content anywhere in an operation yields a classified
    outcome, never an uncaught exception, and never marks the damaged group valid."""

    JUNK = (None, 0, True, "", "x", [], {}, [1], {"a": 1}, 1.5, [[]], {"temp_id": []}, {"existing_id": {}})

    def _sweep(self, proposal, ctx, sh):
        base = copy.deepcopy(proposal)
        ops = base["groups"][0]["operations"]
        for oi, op in enumerate(ops):
            for key in list(op):
                if key == "op":
                    continue
                for junk in self.JUNK:
                    p = copy.deepcopy(base)
                    p["groups"][0]["operations"][oi][key] = copy.deepcopy(junk)
                    with self.subTest(op=oi, key=key, junk=repr(junk)[:20]):
                        out = B.run(p, ctx, sh=sh)           # must not raise
                        self.assertIn(out.kind, ("reviewable", "held", "rejected"))
                        if out.groups:
                            for g in out.groups:
                                if g.status == "valid":
                                    self.assertEqual(g.findings, ())

    def test_cf01_group(self):
        snap, p, sh = cf01()
        self._sweep(p, snap.context, sh)

    def test_section25_group(self):
        self._sweep(B.g1_only(), B.s25_context(), B.shared())

    def test_nested_junk_inside_evidence_unknowns_and_references(self):
        snap, p, sh = cf01()
        for path in (("field_evidence", "attributes.status"), ("unknowns", 0)):
            for junk in self.JUNK:
                q = copy.deepcopy(p)
                op = q["groups"][0]["operations"][0]
                op[path[0]][path[1]] = copy.deepcopy(junk)
                with self.subTest(path=path, junk=repr(junk)[:20]):
                    B.run(q, snap.context, sh=sh)
        for end in ("subject", "object"):
            for junk in self.JUNK:
                q = copy.deepcopy(p)
                q["groups"][0]["operations"][1][end] = copy.deepcopy(junk)
                with self.subTest(end=end, junk=repr(junk)[:20]):
                    out = B.run(q, snap.context, sh=sh)
                    self.assertEqual(out.groups[0].status, "blocked")


if __name__ == "__main__":
    unittest.main()
