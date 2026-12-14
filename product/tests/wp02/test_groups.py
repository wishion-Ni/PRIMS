"""Group-scope validation: anchors, temp IDs, pins, evidence, trusted context, unknown slots.

Typed-value/catalog semantics come from ``DoubleCatalogValidator`` (labeled test double);
tests marked "pass-through" only prove WP02 maps and isolates what the shared port returns.
"""

from __future__ import annotations

import copy
import json
import unittest

from prims.ai import codes, groups
from prims.ai import context as cm
from prims.ai import pipeline
from prims.ai.envelope import LocalState
from prims.ai.ports import MissingSharedPort, Problem
from wp02_support import builders
from wp02_support.doubles import DoubleCatalogValidator

B = builders


def only(out, gi=0):
    return out.groups[gi]


def blocked_with(test, out, code, detail=None, gi=0):
    g = only(out, gi)
    test.assertEqual(g.status, "blocked", [f.detail for f in g.findings])
    test.assertEqual(g.primary.code, code, [(f.code, f.detail) for f in g.findings])
    if detail:
        test.assertIn(detail, [f.detail for f in g.findings])
    return g


def with_assertion(op, **kw):
    op["field_evidence"]["$assertion"].update(kw)


class ValidGroupTest(unittest.TestCase):
    def test_g1_valid_with_exact_base_and_pins(self):
        g = B.run(B.s25_proposal()).groups[0]
        self.assertEqual((g.status, g.findings, g.warnings), ("valid", (), ()))
        self.assertEqual(g.pins, (("ins_syn_spectrometer_a", 7), ("sm_syn_ga2o3_film", 4)))
        self.assertEqual(g.base, {"ins_syn_spectrometer_a": 7, "sm_syn_ga2o3_film": 4})

    def test_g2_blocked_for_fabricated_anchor_only_with_no_secondary_defect(self):
        """§2.5: deterministic primary GROUP_ANCHOR, no secondary field-evidence defect."""
        g = B.run(B.s25_proposal()).groups[1]
        self.assertEqual([(f.code, f.path) for f in g.findings], [(codes.GROUP_ANCHOR, "operations[0].anchor")])
        self.assertIsNone(g.base)

    def test_inputs_are_not_mutated_and_results_are_deterministic(self):
        p, c = B.s25_proposal(), B.s25_context()
        before_p, before_c = copy.deepcopy(p), copy.deepcopy(c)
        a = B.run(p, c)
        b = B.run(p, c)
        self.assertEqual(p, before_p)
        self.assertEqual(c, before_c)
        self.assertEqual(a.outward(), b.outward())
        self.assertEqual(a.groups, b.groups)

    def test_validated_payload_is_an_independent_copy(self):
        p = B.s25_proposal()
        out = B.run(p)
        p["groups"][0]["summary"] = "changed after validation"
        self.assertNotEqual(out.validated.payload["groups"][0]["summary"], "changed after validation")


class AnchorTest(unittest.TestCase):
    def _anchor_case(self, fn, i=0):
        p = B.g1_only()
        fn(B.g1_op(p, i)["anchor"])
        return B.run(p)

    def test_fabricated_quote_offsets_and_types(self):
        cases = {
            "wrong_quote": lambda a: a.update(quote="测量了氧化镓薄膛"),
            "start_off_by_one": lambda a: a.update(start=a["start"] + 1),
            "end_beyond_text": lambda a: a.update(end=35, quote="x"),
            "end_equals_start": lambda a: a.update(end=a["start"], quote=""),
            "start_after_end": lambda a: a.update(start=15, end=7),
            "negative_start": lambda a: a.update(start=-1),
            "bool_start": lambda a: a.update(start=True),
            "float_end": lambda a: a.update(end=15.0),
            "string_offset": lambda a: a.update(start="7"),
            "quote_not_string": lambda a: a.update(quote=5),
            "extra_key": lambda a: a.update(prefix="x"),
            "missing_key": lambda a: a.pop("quote"),
        }
        for name, fn in cases.items():
            with self.subTest(case=name):
                blocked_with(self, self._anchor_case(fn), codes.GROUP_ANCHOR)

    def test_missing_or_non_object_anchor_blocks_the_group(self):
        for v in (None, "测量了氧化镓薄膜", [7, 15], {}):
            p = B.g1_only()
            B.g1_op(p, 0)["anchor"] = v
            blocked_with(self, B.run(p), codes.GROUP_ANCHOR)

    def test_quote_must_match_exact_code_points_without_normalization(self):
        p = B.g1_only()
        B.g1_op(p, 0)["anchor"] = {"start": 3, "end": 7, "quote": "光谱仪Ａ"}  # full-width A
        blocked_with(self, B.run(p), codes.GROUP_ANCHOR)

    def test_anchor_is_over_code_points_not_utf16_units(self):
        text = "\U0001F600ab"
        ctx = B.s25_context()
        ctx["source"]["text"] = text
        ctx["source"]["text_sha256"] = cm.text_sha256(text)
        p = B.g1_only()
        p["unresolved"] = []  # its anchor was written for the original text
        p["source"]["text_sha256"] = ctx["source"]["text_sha256"]
        emoji = {"start": 0, "end": 1, "quote": "\U0001F600"}
        ab = {"start": 1, "end": 3, "quote": "ab"}
        B.g1_op(p, 0)["anchor"] = copy.deepcopy(emoji)
        B.g1_op(p, 0)["field_evidence"]["attributes.occurred"]["anchor"] = copy.deepcopy(emoji)
        B.g1_op(p, 0)["field_evidence"]["attributes.attempt_count"]["anchor"] = copy.deepcopy(ab)
        for i in (1, 2):
            B.g1_op(p, i)["anchor"] = copy.deepcopy(ab)
            B.g1_op(p, i)["field_evidence"]["$assertion"]["anchor"] = copy.deepcopy(ab)
        out = B.run(p, ctx)
        self.assertEqual(only(out).status, "valid", [f.detail for f in only(out).findings])

    def test_nested_time_anchor_is_checked(self):
        p = B.g1_only()
        B.g1_op(p, 0)["attributes"]["occurred"]["anchor"] = {"start": 0, "end": 2, "quote": "今天"}
        blocked_with(self, B.run(p), codes.GROUP_ANCHOR, "nested_anchor")

    def test_evidence_anchor_is_checked(self):
        p = B.g1_only()
        B.g1_op(p, 0)["field_evidence"]["attributes.attempt_count"]["anchor"]["quote"] = "4次"
        blocked_with(self, B.run(p), codes.GROUP_ANCHOR)

    def test_source_anchor_basis_without_anchor(self):
        p = B.g1_only()
        del B.g1_op(p, 0)["field_evidence"]["attributes.attempt_count"]["anchor"]
        blocked_with(self, B.run(p), codes.GROUP_ANCHOR, "missing_anchor")

    def test_relation_anchor(self):
        p = B.g1_only()
        B.g1_op(p, 1)["anchor"]["end"] = 99
        blocked_with(self, B.run(p), codes.GROUP_ANCHOR)


class TempIdTest(unittest.TestCase):
    def test_duplicate_temp_id_in_a_group(self):
        p = B.g1_only()
        p["groups"][0]["operations"].append(copy.deepcopy(B.g1_op(p, 0)))
        blocked_with(self, B.run(p), codes.GROUP_TEMP_DUPLICATE)

    def test_cross_group_temp_reference_blocks_only_that_group(self):
        """V1-N02 (group half): no group becomes valid by borrowing another group's object."""
        p = B.s25_proposal()
        g2 = p["groups"][1]
        g2["operations"][0] = copy.deepcopy(B.s25_proposal()["groups"][0]["operations"][0])
        g2["operations"][0]["temp_id"] = "tmp_other"
        g2["operations"].append({
            "op": "add_relation", "rel_type": "measured_specimen",
            "subject": {"temp_id": "tmp_measure"},  # created in g1, not in g2
            "object": {"existing_id": "sm_syn_ga2o3_film", "expected_revision": 4},
            "qualifiers": {"role": "specimen", "evidence_status": "stated"},
            "field_evidence": {"$assertion": {"basis": "source_anchor", "certainty": "explicit_statement",
                                              "epistemic_status": "reported",
                                              "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"}}},
            "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
        })
        out = B.run(p)
        self.assertEqual(out.groups[0].status, "valid")  # sibling untouched
        blocked_with(self, out, codes.GROUP_INDEPENDENCE, gi=1)
        self.assertEqual(out.kind, "reviewable")

    def test_dangling_temp_reference_is_semantic(self):
        p = B.g1_only()
        B.g1_op(p, 1)["subject"] = {"temp_id": "tmp_nowhere"}
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "temp_reference_unresolved")

    def test_empty_temp_id(self):
        p = B.g1_only()
        for i, key in ((1, "subject"), (2, "subject")):
            B.g1_op(p, i)[key] = {"temp_id": " "}
        B.g1_op(p, 0)["temp_id"] = " "
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "empty_temp_id")

    def test_empty_operation_list_and_empty_label(self):
        p = B.g1_only()
        p["groups"][0]["operations"] = []
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "empty_group")
        p = B.g1_only()
        B.g1_op(p, 0)["label"] = "  "
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "empty_label")


class ReferenceTest(unittest.TestCase):
    """Exact disclosed ``(object_id, revision)`` pins; never retargeted (DS-10 §2.3, §4.1)."""

    def _obj(self, p, v):
        B.g1_op(p, 1)["object"] = v
        return B.run(p)

    def test_nonexistent_and_undisclosed_revision_and_wrong_id_all_the_same_outward_code(self):
        """V1-N07 (pure portion): one outward code, no ID echo."""
        variants = [
            {"existing_id": "sm_does_not_exist", "expected_revision": 4},
            {"existing_id": "sm_syn_ga2o3_film", "expected_revision": 5},
            {"existing_id": "sm_syn_ga2o3_film", "expected_revision": 3},
            {"existing_id": "ins_syn_spectrometer_a", "expected_revision": 4},
        ]
        outward = []
        for v in variants:
            out = self._obj(B.g1_only(), v)
            blocked_with(self, out, codes.GROUP_REF_UNAVAILABLE)
            outward.append(json.dumps(out.outward(), sort_keys=True))
        self.assertEqual(len(set(outward)), 1)
        for needle in ("sm_does_not_exist", "sm_syn_ga2o3_film", "ins_syn_spectrometer_a"):
            self.assertNotIn(needle, outward[0])

    def test_pin_never_retargets_to_latest(self):
        ctx = B.s25_context()
        ctx["candidates"].append({"object_id": "sm_syn_ga2o3_film", "revision": 5, "type": "specimen",
                                  "label": "x", "aliases": []})
        out = B.run(B.g1_only(), ctx)
        self.assertEqual(only(out).status, "valid")
        self.assertEqual(only(out).base["sm_syn_ga2o3_film"], 4)  # exact pin, not 5

    def test_malformed_pin_representations(self):
        for rev in [True, False, 0, -1, "4", 4.0, None, [4], {"n": 4}]:
            with self.subTest(rev=rev):
                out = self._obj(B.g1_only(), {"existing_id": "sm_syn_ga2o3_film", "expected_revision": rev})
                blocked_with(self, out, codes.GROUP_SEMANTIC, "pin_malformed")

    def test_malformed_reference_objects(self):
        for v in ({}, {"temp_id": "a", "existing_id": "b"},
                  {"existing_id": "sm_syn_ga2o3_film", "expected_revision": 4, "x": 1},
                  {"id": "sm_syn_ga2o3_film"}, {"existing_id": 5, "expected_revision": 4}, {"existing_id": ""},
                  {"temp_id": 7}, {"temp_id": ""}):
            with self.subTest(ref=v):
                blocked_with(self, self._obj(B.g1_only(), v), codes.GROUP_SEMANTIC)

    def test_logical_navigation_reference_needs_catalog_declaration(self):
        ref = {"existing_id": "sm_syn_ga2o3_film"}
        blocked_with(self, self._obj(B.g1_only(), ref), codes.GROUP_SEMANTIC, "logical_reference_not_declared")
        sh = DoubleCatalogValidator(navigation={"measured_specimen.object"})
        p = B.g1_only()
        B.g1_op(p, 1)["object"] = ref
        out = B.run(p, sh=sh)
        self.assertEqual(only(out).status, "valid")
        self.assertEqual(only(out).pins, (("ins_syn_spectrometer_a", 7),))  # a logical ref is not a pin
        self.assertEqual(only(out).base, {"ins_syn_spectrometer_a": 7})
        p2 = B.g1_only()
        B.g1_op(p2, 1)["object"] = {"existing_id": "unknown_object"}
        blocked_with(self, B.run(p2, sh=sh), codes.GROUP_REF_UNAVAILABLE)

    def test_endpoint_type_comes_from_the_disclosed_candidate_not_from_the_model(self):
        p = B.g1_only()
        B.g1_op(p, 1)["object"] = {"existing_id": "ins_syn_spectrometer_a", "expected_revision": 7}
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "endpoint_type_not_allowed")

    def test_model_claimed_local_identity_fields_are_refused(self):
        for key in ("object_id", "record_id", "revision", "approval_id", "store_id", "actor", "permission"):
            p = B.g1_only()
            B.g1_op(p, 1)["object"][key] = "x"
            with self.subTest(key=key):
                blocked_with(self, B.run(p), codes.GROUP_SEMANTIC)

    def test_calibration_style_pin_must_be_an_exact_disclosed_pair(self):
        """V1-N28 (pure portion): an undisclosed exact pair is GROUP_REF_UNAVAILABLE; no latest fallback."""
        snap = B.cf01_context()
        p = B.cf01_proposal(snap)
        p["groups"][0]["operations"].append({
            "op": "add_relation", "rel_type": "binding_uses_calibration",
            "subject": {"temp_id": "tmp_b1"}, "object": {"existing_id": "cal_syn_1", "expected_revision": 1},
            "qualifiers": {"evidence_status": "stated"},
            "field_evidence": {"$assertion": {"basis": "source_anchor", "certainty": "explicit_statement",
                                              "epistemic_status": "reported",
                                              "anchor": {"start": 60, "end": 71, "quote": "11:00-11:30"}}},
            "anchor": {"start": 60, "end": 71, "quote": "11:00-11:30"}})
        blocked_with(self, B.run(p, snap.context, sh=B.cf01_shared()), codes.GROUP_REF_UNAVAILABLE)


class EvidenceTest(unittest.TestCase):
    def _ev(self, p, key="attributes.attempt_count"):
        return B.g1_op(p, 0)["field_evidence"][key]

    def test_missing_evidence_for_an_asserted_attribute(self):
        p = B.g1_only()
        del B.g1_op(p, 0)["field_evidence"]["attributes.attempt_count"]
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "evidence_missing")

    def test_unknown_attribute_value_still_needs_evidence(self):
        p = B.g1_only()
        del B.g1_op(p, 0)["field_evidence"]["attributes.observation"]
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "evidence_missing")

    def test_evidence_for_a_field_that_was_not_asserted(self):
        p = B.g1_only()
        B.g1_op(p, 0)["field_evidence"]["attributes.material"] = copy.deepcopy(self._ev(p))
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "evidence_for_unasserted_field")
        p = B.g1_only()
        B.g1_op(p, 1)["field_evidence"]["qualifiers.nonexistent"] = copy.deepcopy(self._ev(B.g1_only()))
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC)

    def test_entry_shape_and_enums(self):
        cases = {
            "missing_basis": lambda e: e.pop("basis"),
            "bad_basis": lambda e: e.update(basis="vibes"),
            "bad_certainty": lambda e: e.update(certainty="certain"),
            "bad_epistemic": lambda e: e.update(epistemic_status="true"),
            "extra_key": lambda e: e.update(confidence=0.9),
            "empty_derivation": lambda e: e.update(derivation=" "),
        }
        for name, fn in cases.items():
            p = B.g1_only()
            fn(self._ev(p))
            with self.subTest(case=name):
                self.assertEqual(only(B.run(p)).status, "blocked")
        p = B.g1_only()
        B.g1_op(p, 0)["field_evidence"]["attributes.attempt_count"] = "explicit"
        self.assertEqual(only(B.run(p)).status, "blocked")

    def test_basis_specific_requirements(self):
        p = B.g1_only()
        e = self._ev(p)
        e["basis"] = "derived"
        e.pop("anchor")
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "derivation_required")
        p = B.g1_only()
        self._ev(p, "attributes.observation")["reason"] = ""
        self.assertEqual(only(B.run(p)).status, "blocked")
        p = B.g1_only()
        self._ev(p, "attributes.observation")["certainty"] = "explicit_statement"
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "unknown_basis_requires_reason_and_unknown_certainty")
        p = B.g1_only()
        self._ev(p)["context_ref"] = {"context_ref": "ctx:source.captured_at", "value": "x"}
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "evidence_basis_mismatch")

    def test_inferred_interpretation_must_state_its_derivation(self):
        p = B.g1_only()
        e = self._ev(p)
        e["certainty"] = "inferred_interpretation"
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "inferred_requires_derivation")
        e["derivation"] = "deduced from the surrounding sentence"
        self.assertEqual(only(B.run(p)).status, "valid")

    def test_evidence_status_stated_requires_explicit_or_deterministic_support(self):
        for certainty in ("inferred_interpretation", "contextual_resolution", "generated_suggestion", "unknown", "conflict"):
            p = B.g1_only()
            with_assertion(B.g1_op(p, 1), certainty=certainty, derivation="x")
            with self.subTest(certainty=certainty):
                self.assertIn("stated_without_explicit_support", [f.detail for f in only(B.run(p)).findings])
        p = B.g1_only()
        with_assertion(B.g1_op(p, 1), certainty="deterministic_normalization")
        self.assertEqual(only(B.run(p)).status, "valid")

    def test_evidence_status_inferred_requires_derived_inference(self):
        p = B.g1_only()
        B.g1_op(p, 1)["qualifiers"]["evidence_status"] = "inferred"  # still anchored + explicit
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "inferred_without_derivation")
        a = B.g1_op(p, 1)["field_evidence"]["$assertion"]
        a.update(basis="derived", certainty="inferred_interpretation", derivation="two-step reading",
                 epistemic_status="inferred")
        a.pop("anchor")
        self.assertEqual(only(B.run(p)).status, "valid")

    def test_stated_or_inferred_relation_needs_an_assertion_entry(self):
        p = B.g1_only()
        del B.g1_op(p, 1)["field_evidence"]["$assertion"]
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "evidence_missing")

    def test_pending_relation_is_not_a_silent_substitute_for_a_resolved_one(self):
        p = B.g1_only()
        B.g1_op(p, 1)["qualifiers"]["evidence_status"] = "pending"
        del B.g1_op(p, 1)["field_evidence"]["$assertion"]
        g = blocked_with(self, B.run(p), codes.GROUP_SEMANTIC)
        self.assertIn("evidence_missing", [f.detail for f in g.findings])

    def test_undeclared_evidence_status_value_is_a_shared_validator_finding(self):
        p = B.g1_only()
        B.g1_op(p, 1)["qualifiers"]["evidence_status"] = "certain"
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "qualifier_value")


class TrustedContextTest(unittest.TestCase):
    """V1-N22, N23, N23b and DC-01/CK-2 handling in the validator."""

    def _occ(self, p):
        return B.g1_op(p, 0)["attributes"]["occurred"]

    def _group_only(self, p, ctx):
        """Group validator on a context the pipeline would refuse (V1 surface is capture metadata
        only): isolates the strict value-type comparison of ``TrustedContextRef``."""
        return groups.validate_group(0, p["groups"][0], ctx, B.shared(), set())

    def _flag_context(self):
        ctx = B.s25_context()
        ctx["trusted_context"]["ctx:flag"] = {"type": "boolean", "value": True}
        return ctx

    def _snap(self, clock):
        c = B.s25_context()
        return cm.build_context(cm.ContextInputs(
            c["request_id"], c["domain_id"], c["catalog"], c["source"]["source_id"], c["source"]["revision"],
            c["source"]["text"], clock, c["candidates"]), B.DIGEST)

    def test_valid_reference_time_resolves_exactly(self):
        self.assertEqual(only(B.run(B.g1_only())).status, "valid")

    def test_n22_invented_context_ref_in_field_evidence(self):
        p = B.g1_only()
        e = B.g1_op(p, 0)["field_evidence"]["attributes.occurred"]
        e.update(basis="trusted_context",
                 context_ref={"context_ref": "ctx:invented.INVENTED_CANARY", "value": "2026-12-11T09:30:00+09:00"})
        e.pop("anchor")
        out = B.run(p)
        blocked_with(self, out, codes.GROUP_TRUSTED_CONTEXT)
        self.assertNotIn("INVENTED_CANARY", json.dumps(out.outward()))
        self.assertNotIn("INVENTED_CANARY", repr(out.groups))

    def test_n23_resolving_ref_with_different_value(self):
        p = B.g1_only()
        e = B.g1_op(p, 0)["field_evidence"]["attributes.occurred"]
        e.update(basis="trusted_context",
                 context_ref={"context_ref": "ctx:source.captured_at", "value": "2026-12-11T09:31:00+09:00"})
        e.pop("anchor")
        blocked_with(self, B.run(p), codes.GROUP_TRUSTED_CONTEXT)

    def test_valid_trusted_context_evidence_is_accepted(self):
        p = B.g1_only()
        e = B.g1_op(p, 0)["field_evidence"]["attributes.occurred"]
        e.update(basis="trusted_context",
                 context_ref={"context_ref": "ctx:source.captured_at", "value": "2026-12-11T09:30:00+09:00"})
        e.pop("anchor")
        self.assertEqual(only(B.run(p)).status, "valid")

    def test_trusted_context_basis_without_reference(self):
        p = B.g1_only()
        e = B.g1_op(p, 0)["field_evidence"]["attributes.occurred"]
        e["basis"] = "trusted_context"
        e.pop("anchor")
        blocked_with(self, B.run(p), codes.GROUP_TRUSTED_CONTEXT, "missing_context_ref")

    def test_n23b_reference_time_value_mismatch_leaves_relative_time_unresolved(self):
        p = B.g1_only()
        self._occ(p)["reference_time"]["value"] = "2026-12-12T09:30:00+09:00"
        g = blocked_with(self, B.run(p), codes.GROUP_TRUSTED_CONTEXT)
        self.assertIsNone(g.base)

    def test_reference_time_naming_an_undisclosed_entry(self):
        p = B.g1_only()
        self._occ(p)["reference_time"]["context_ref"] = "ctx:processing.now"
        blocked_with(self, B.run(p), codes.GROUP_TRUSTED_CONTEXT)

    def test_value_type_must_match_exactly(self):
        for v in (1, "True", "true", None):
            p = B.g1_only()
            e = B.g1_op(p, 0)["field_evidence"]["attributes.attempt_count"]
            e.clear()
            e.update(basis="trusted_context", certainty="deterministic_normalization", epistemic_status="reported",
                     context_ref={"context_ref": "ctx:flag", "value": v})
            with self.subTest(value=v):
                self.assertEqual(self._group_only(p, self._flag_context()).primary.code, codes.GROUP_TRUSTED_CONTEXT)
        e.update(context_ref={"context_ref": "ctx:flag", "value": True})
        self.assertEqual(self._group_only(p, self._flag_context()).status, "valid")

    def test_context_ref_outside_the_permitted_surface(self):
        p = B.g1_only()
        B.g1_op(p, 0)["attributes"]["observation"] = {"context_ref": "ctx:source.captured_at", "value": "x"}
        self.assertIn(codes.GROUP_TRUSTED_CONTEXT, [f.code for f in only(B.run(p)).findings])

    def test_malformed_trusted_reference_objects(self):
        for ref in ({"context_ref": "ctx:source.captured_at"}, {"value": "x"}, [], "ctx:source.captured_at", None,
                    {"context_ref": 5, "value": "x"},
                    {"context_ref": "ctx:source.captured_at", "value": "2026-12-11T09:30:00+09:00", "extra": 1}):
            p = B.g1_only()
            self._occ(p)["reference_time"] = ref
            with self.subTest(ref=ref):
                blocked_with(self, B.run(p), codes.GROUP_TRUSTED_CONTEXT)

    def test_dc01_resolved_relative_time_without_reference_time_is_blocked(self):
        p = B.g1_only()
        del self._occ(p)["reference_time"]
        blocked_with(self, B.run(p), codes.GROUP_TRUSTED_CONTEXT, "relative_time_without_trusted_reference")

    def test_dc01_unresolved_relative_time_stays_unresolved_and_is_allowed(self):
        p = B.g1_only()
        B.g1_op(p, 0)["attributes"]["occurred"] = {"kind": "relative", "literal": "昨天", "status": "unknown"}
        self.assertEqual(only(B.run(p)).status, "valid")
        B.g1_op(p, 0)["attributes"]["occurred"] = {"unknown": True, "reason": "no trusted capture time"}
        B.g1_op(p, 0)["field_evidence"]["attributes.occurred"] = {
            "basis": "unknown", "reason": "no trusted capture time", "certainty": "unknown",
            "epistemic_status": "unknown"}
        self.assertEqual(only(B.run(p)).status, "valid")

    def test_dc01_untrusted_clock_context_makes_a_relative_reference_unresolvable(self):
        for trust, value in ((cm.CLOCK_SUSPECT, "2026-12-11T09:30:00+09:00"), (cm.CLOCK_UNKNOWN, None),
                             (cm.CLOCK_USER_STATED, "2026-12-11T09:30:00+09:00")):
            with self.subTest(trust=trust):
                snap = self._snap(cm.CaptureClockProfile(value, trust))
                self.assertNotIn("ctx:source.captured_at", snap.context["trusted_context"])
                blocked_with(self, B.run(B.g1_only(), snap.context), codes.GROUP_TRUSTED_CONTEXT)

    def test_no_processing_time_fallback_exists(self):
        """The validator has no clock: it cannot fall back to processing time."""
        import time
        from unittest import mock
        with mock.patch.object(time, "time", side_effect=AssertionError("clock read")):
            self.assertEqual(only(B.run(B.g1_only())).status, "valid")


class UnknownSlotTest(unittest.TestCase):
    """V1-N24..N26 and the pure portion of V1-P09, P11, P12 over the §2.8 group."""

    def setUp(self):
        self.snap = B.cf01_context()
        self.sh = B.cf01_shared()

    def _run(self, p):
        return B.run(p, self.snap.context, sh=self.sh)

    def _binding(self, p, temp="tmp_b1"):
        return next(o for o in p["groups"][0]["operations"] if o.get("temp_id") == temp)

    def _drop_edge(self, p, rel, temp):
        ops = p["groups"][0]["operations"]
        i = next(i for i, o in enumerate(ops)
                 if o["op"] == "add_relation" and o["rel_type"] == rel and o["subject"].get("temp_id") == temp)
        del ops[i]

    def _unknown_ev(self):
        return {"basis": "unknown", "reason": "not stated", "certainty": "unknown", "epistemic_status": "unknown"}

    def test_complete_cf01_group_passes_the_pure_structural_checks(self):
        g = self._run(B.cf01_proposal(self.snap)).groups[0]
        self.assertEqual((g.status, g.findings), ("valid", ()), [(f.code, f.detail) for f in g.findings])
        self.assertEqual(g.base, {"cfg_syn_pump_c2": 1, "cfg_syn_pump_c3": 1,
                                  "ins_syn_spectrometer_a": 1, "sm_syn_ga2o3_film": 1})

    def test_n24_attempt_without_plan_edge_and_without_unknown(self):
        p = B.cf01_proposal(self.snap)
        op = p["groups"][0]["operations"][0]
        del op["unknowns"]
        del op["field_evidence"]["unknowns.plan_ref"]
        blocked_with(self, self._run(p), codes.GROUP_SEMANTIC, "required_slot_edge_xor_unknown")

    def test_n25_binding_without_configuration_edge_and_without_unknown(self):
        p = B.cf01_proposal(self.snap)
        self._drop_edge(p, "binding_uses_configuration", "tmp_b1")
        blocked_with(self, self._run(p), codes.GROUP_SEMANTIC, "required_slot_edge_xor_unknown")

    def test_p09_binding_with_explicit_configuration_unknown_and_no_edge(self):
        p = B.cf01_proposal(self.snap)
        self._drop_edge(p, "binding_uses_configuration", "tmp_b1")
        b1 = self._binding(p)
        b1["unknowns"] = [{"slot": "configuration_ref", "reason": "configuration not identified in source"}]
        b1["field_evidence"]["unknowns.configuration_ref"] = self._unknown_ev()
        g = self._run(p).groups[0]
        self.assertEqual((g.status, g.findings), ("valid", ()), [(f.code, f.detail) for f in g.findings])
        self.assertNotIn(("cfg_syn_pump_c2", 1), g.pins)  # no latest/template fallback was invented

    def test_both_edge_and_unknown_is_semantic(self):
        p = B.cf01_proposal(self.snap)
        b1 = self._binding(p)
        b1["unknowns"] = [{"slot": "configuration_ref", "reason": "also unknown?"}]
        b1["field_evidence"]["unknowns.configuration_ref"] = self._unknown_ev()
        blocked_with(self, self._run(p), codes.GROUP_SEMANTIC, "required_slot_edge_xor_unknown")

    def test_n26_unknown_entry_carrying_an_identity_is_not_an_endpoint(self):
        for extra in ({"existing_id": "cfg_syn_pump_c2"}, {"expected_revision": 1}, {"id": "x"}, {"temp_id": "t"}):
            p = B.cf01_proposal(self.snap)
            p["groups"][0]["operations"][0]["unknowns"][0].update(extra)
            with self.subTest(extra=extra):
                blocked_with(self, self._run(p), codes.GROUP_SEMANTIC, "unknown_entry_shape")

    def test_unknown_entry_requires_reason_slot_and_evidence(self):
        cases = (
            (lambda o: o["unknowns"][0].update(reason=""), "unknown_entry_reason_required"),
            (lambda o: o["unknowns"][0].update(slot=""), "unknown_entry_reason_required"),
            (lambda o: o["field_evidence"].pop("unknowns.plan_ref"), "evidence_missing"),
            (lambda o: o["unknowns"][0].update(slot="not_a_slot"), "unknown_slot_not_declared"),
            (lambda o: o["unknowns"].append(dict(o["unknowns"][0])), "unknown_slot_duplicate"),
        )
        for fn, detail in cases:
            p = B.cf01_proposal(self.snap)
            fn(p["groups"][0]["operations"][0])
            with self.subTest(detail=detail):
                self.assertIn(detail, [f.detail for f in self._run(p).groups[0].findings])

    def test_p11_absent_optional_calibration_slot_is_valid_and_not_a_negative_fact(self):
        g = self._run(B.cf01_proposal(self.snap)).groups[0]
        self.assertEqual(g.status, "valid")
        self.assertFalse([pin for pin in g.pins if pin[0].startswith("cal")])

    def test_p12_explicit_calibration_unknown_with_evidence_and_no_edge(self):
        p = B.cf01_proposal(self.snap)
        b1 = self._binding(p)
        b1["unknowns"] = [{"slot": "calibration_refs", "reason": "calibration mentioned but not identified"}]
        b1["field_evidence"]["unknowns.calibration_refs"] = self._unknown_ev()
        g = self._run(p).groups[0]
        self.assertEqual((g.status, g.findings), ("valid", ()), [(f.code, f.detail) for f in g.findings])

    def test_unknowns_on_a_type_without_reference_slots(self):
        p = B.g1_only()
        B.g1_op(p, 0)["unknowns"] = [{"slot": "plan_ref", "reason": "r"}]
        B.g1_op(p, 0)["field_evidence"]["unknowns.plan_ref"] = self._unknown_ev()
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "unknown_slot_not_declared")

    def test_cf01_ambiguous_boundary_is_not_decided_here(self):
        """V1-P08/N18 need typed time interpretation + the actual-use conflict engine (deferred).

        The pure layer must neither admit the pair as 'disjoint' nor invent a conflict: it only
        reports structural validity and leaves overlap classification to the shared engine.
        """
        g = self._run(B.cf01_proposal(self.snap)).groups[0]
        self.assertNotIn("GROUP_ACTUAL_USE", " ".join(f.code for f in g.findings + g.warnings))


class SharedPortTest(unittest.TestCase):
    def test_missing_shared_validator_fails_closed(self):
        with self.assertRaises(MissingSharedPort):
            pipeline.validate_parsed(B.s25_proposal(), B.s25_context(), LocalState(), None)

    def test_shared_problems_are_pass_through_and_confined_to_their_group(self):
        class Rejecting(DoubleCatalogValidator):
            def check_object(self, catalog, type_key, attributes):
                if type_key == "configuration_change":
                    return [Problem(codes.GROUP_SEMANTIC, "attributes", "from_shared_engine")]
                return super().check_object(catalog, type_key, attributes)

        p = B.s25_proposal()
        p["groups"][1]["operations"][0]["anchor"] = {"start": 0, "end": 2, "quote": "昨天"}  # repair g2's anchor
        out = B.run(p, sh=Rejecting())
        self.assertEqual(out.groups[0].status, "valid")
        # the port's own text is never forwarded: it is mapped onto the finite fallback token
        self.assertEqual([f.detail for f in out.groups[1].findings], ["shared_validator_problem"])

    def test_unexpected_codes_from_the_shared_port_are_not_registered(self):
        class Odd(DoubleCatalogValidator):
            def check_object(self, catalog, type_key, attributes):
                return [Problem("GROUP_BRAND_NEW_CODE", "attributes", "x")]

        self.assertEqual(only(B.run(B.g1_only(), sh=Odd())).primary.code, codes.GROUP_SEMANTIC)

    def test_catalog_semantics_are_not_reimplemented_in_wp02(self):
        p = B.g1_only()
        B.g1_op(p, 0)["type"] = "no_such_type"
        self.assertEqual(only(B.run(p, sh=_AlwaysAccept())).status, "valid")  # WP02 itself does not know types
        blocked_with(self, B.run(p), codes.GROUP_SEMANTIC, "unknown_type")      # the shared double does


class _AlwaysAccept:
    def check_object(self, *a, **k):
        return []

    def check_relation(self, *a, **k):
        return []

    def allows_logical_reference(self, *a, **k):
        return False

    def reference_slots(self, *a, **k):
        return []

    def qualifier_evidence_required(self, *a, **k):
        return []

    def allows_pending_participant(self, *a, **k):
        return False

    def participant_identity_attributes(self, *a, **k):
        return []


class SharedProblemMappingTest(unittest.TestCase):
    """Pass-through: unknown type/attribute/kind, bad qualifiers (shared-engine scope)."""

    def test_shared_double_findings_map_to_group_semantic(self):
        mutations = [
            ("unknown_type", lambda p: B.g1_op(p, 0).update(type="spaceship")),
            ("unknown_attribute", lambda p: B.g1_op(p, 0)["attributes"].update(color="red")),
            ("attribute_kind", lambda p: B.g1_op(p, 0)["attributes"].update(attempt_count="3")),
            ("attribute_kind", lambda p: B.g1_op(p, 0)["attributes"].update(attempt_count=True)),
            ("attribute_kind", lambda p: B.g1_op(p, 0)["attributes"].update(attempt_count=3.0)),
            ("unknown_relation", lambda p: B.g1_op(p, 1).update(rel_type="owns")),
            ("qualifier_missing", lambda p: B.g1_op(p, 1)["qualifiers"].pop("role")),
            ("qualifier_not_declared", lambda p: B.g1_op(p, 1)["qualifiers"].update(weight="heavy")),
            ("qualifier_value", lambda p: B.g1_op(p, 1)["qualifiers"].update(role="instrument")),
        ]
        for detail, fn in mutations:
            p = B.g1_only()
            fn(p)
            with self.subTest(detail=detail):
                out = B.run(p)
                self.assertEqual(only(out).status, "blocked")
                self.assertIn(detail, [f.detail for f in only(out).findings])
                self.assertEqual(only(out).primary.code, codes.GROUP_SEMANTIC)


class SiblingAndAggregateTest(unittest.TestCase):
    def test_defective_group_never_invalidates_an_unrelated_valid_sibling(self):
        """V1-P04/V1-N09 (mixed): both orders."""
        p = B.s25_proposal()
        p["groups"].reverse()
        out = B.run(p)
        self.assertEqual([g.status for g in out.groups], ["blocked", "valid"])
        self.assertEqual(out.kind, "reviewable")
        self.assertEqual(out.validated.reviewable_group_indexes, (1,))

    def test_many_defects_in_one_group_do_not_change_the_sibling_result(self):
        clean = B.run(B.s25_proposal()).groups[0]
        p = B.s25_proposal()
        bad = p["groups"][1]
        bad["operations"][0]["attributes"]["bogus"] = 1
        bad["operations"][0]["anchor"]["quote"] = "x"
        bad["operations"][0]["temp_id"] = ""
        out = B.run(p)
        self.assertEqual(out.groups[0], clean)
        self.assertGreaterEqual(len(out.groups[1].findings), 3)

    def test_all_groups_blocked_is_held_no_reviewable_group(self):
        """V1-N09 (all blocked)."""
        p = B.s25_proposal()
        B.g1_op(p, 0)["anchor"]["quote"] = "x"
        out = B.run(p)
        self.assertEqual((out.kind, out.envelope_finding.code), ("held", codes.NO_REVIEWABLE_GROUP))
        self.assertFalse(out.proposal_may_be_stored)
        self.assertIsNone(out.validated)
        self.assertEqual([g.status for g in out.groups], ["blocked", "blocked"])

    def test_no_groups_is_held_not_reported_as_success_or_no_facts(self):
        p = B.g1_only()
        p["groups"] = []
        out = B.run(p)
        self.assertEqual((out.kind, out.envelope_finding.code, out.envelope_finding.detail),
                         ("held", codes.NO_REVIEWABLE_GROUP, "no_groups"))

    def test_equal_content_groups_are_advisory_only_n03b_n20(self):
        """V1-N03b / V1-N20 (intra-response portion): equal content is a warning, never a block."""
        p = B.s25_proposal()
        again = copy.deepcopy(p["groups"][0])
        again["group_key"] = "g1_again"
        p["groups"] = [p["groups"][0], again]
        out = B.run(p)
        self.assertEqual([g.status for g in out.groups], ["valid", "valid"])
        w = out.groups[1].warnings[0]
        self.assertEqual((w.code, w.outcome, w.severity), (codes.GROUP_DUPLICATE_CANDIDATE, "warning", "warning"))
        self.assertEqual(out.groups[0].warnings, ())
        self.assertEqual(out.kind, "reviewable")

    def test_equality_check_does_not_conflate_bool_and_int(self):
        self.assertFalse(groups.strict_equal({"x": [True]}, {"x": [1]}))
        self.assertTrue(groups.strict_equal({"x": [True]}, {"x": [True]}))

    def test_repeated_experiment_with_different_counts_is_not_a_duplicate(self):
        p = B.s25_proposal()
        g = copy.deepcopy(p["groups"][0])
        g["group_key"] = "g1b"
        g["operations"][0]["attributes"]["attempt_count"] = 4
        p["groups"] = [p["groups"][0], g]
        self.assertEqual(B.run(p).groups[1].warnings, ())


class NonDisclosureTest(unittest.TestCase):
    CANARIES = ("CANARY_TEMP", "CANARY_ID", "CANARY_ATTR", "CANARY_LABEL", "CANARY_KEY", "CANARY_TEXT", "CANARY_ID2")

    def test_outward_results_contain_no_payload_values_ids_or_names(self):
        p = B.g1_only()
        p["groups"][0]["group_key"] = "CANARY_KEY"
        op0 = B.g1_op(p, 0)
        op0["temp_id"] = "CANARY_TEMP"
        op0["label"] = "CANARY_LABEL"
        op0["attributes"]["CANARY_ATTR"] = "CANARY_TEXT"
        op0["anchor"]["quote"] = "CANARY_TEXT"
        B.g1_op(p, 1)["subject"] = {"temp_id": "CANARY_TEMP"}
        B.g1_op(p, 1)["object"] = {"existing_id": "CANARY_ID", "expected_revision": 1}
        B.g1_op(p, 2)["object"] = {"temp_id": "CANARY_ID2"}
        out = B.run(p)
        wire = json.dumps(out.outward(), ensure_ascii=False)
        for c in self.CANARIES:
            self.assertNotIn(c, wire)
        for f in out.groups[0].findings:
            self.assertNotIn("CANARY", f.path)
            self.assertNotIn("CANARY", f.detail)
        self.assertGreaterEqual(len(out.groups[0].findings), 3)

    def test_findings_have_the_actionability_fields_required_by_section_44(self):
        out = B.run(B.s25_proposal())
        for g in out.groups:
            for f in g.findings:
                o = f.outward()
                self.assertEqual(set(o), {"code", "outcome", "scope", "path", "retryable", "user_action", "parse_state"})
                self.assertIn(o["user_action"], codes.USER_ACTIONS)
                self.assertIsInstance(o["retryable"], bool)
                self.assertTrue(o["scope"].startswith("group:"))


if __name__ == "__main__":
    unittest.main()
