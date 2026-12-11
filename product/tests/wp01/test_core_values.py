"""Stage A: typed values (Qty, TimeExpr, Unknown, refs, FieldEvidence)."""

from __future__ import annotations

import copy
import unittest

from prims.core import values as V
from prims.core.errors import PrimsError
from tests.support import load_fixture

QTY = {
    "definition": {"id": "prims.quantity.counts@1", "version": 1},
    "value": "1240", "unit": "counts", "original_literal": "1240 ± 60",
    "uncertainty": {"kind": "reported", "literal": "± 60", "coverage": "unknown"},
    "reported_precision": {"unknown": True, "reason": "no precision convention stated"},
    "status": "known",
}


def rejects(fn, *args):
    try:
        fn(*args)
    except PrimsError as exc:
        return exc.code
    return None


class FixtureValueTests(unittest.TestCase):
    def test_all_fixture_values_validate(self):
        proposal = load_fixture("ds10/proposal.json")
        cf01 = load_fixture("ds10/cf01_group.json")
        pin01 = load_fixture("pin01/proposal.json")
        count = 0
        for group in proposal["groups"] + [cf01] + pin01["groups"]:
            for op in group["operations"]:
                for path, fe in op.get("field_evidence", {}).items():
                    V.validate_field_evidence(fe, path)
                    count += 1
                for name, value in op.get("attributes", {}).items():
                    if V.looks_like_unknown(value):
                        V.validate_unknown(value, name)
                    elif isinstance(value, dict) and "kind" in value:
                        V.validate_time_expr(value, name)
                    elif isinstance(value, dict) and "definition" in value:
                        V.validate_quantity(value, name)
                    count += 1
                if "unknowns" in op:
                    V.validate_unknowns_list(op["unknowns"])
                for end in ("subject", "object"):
                    if end in op:
                        V.classify_ref(op[end], end)
        self.assertGreater(count, 30)

    def test_evidence_status_consistency_on_fixture_relations(self):
        cf01 = load_fixture("ds10/cf01_group.json")
        for op in cf01["operations"]:
            if op["op"] == "add_relation":
                status = op["qualifiers"]["evidence_status"]
                self.assertTrue(V.evidence_status_consistent(status, op["field_evidence"]["$assertion"]),
                                op["rel_type"])


class QuantityTests(unittest.TestCase):
    def test_valid_quantity(self):
        V.validate_quantity(QTY, "q")

    def test_no_float_no_bool_no_default(self):
        for field, bad in [("value", 1240), ("value", 1240.0), ("value", "1,240"), ("value", "1240."),
                           ("value", ".5"), ("value", "01"), ("value", "+1"), ("value", "1" * 65),
                           ("unit", ""), ("unit", None), ("original_literal", ""),
                           ("status", "approx"), ("definition", {"id": "counts", "version": 1}),
                           ("definition", {"id": "prims.q@1", "version": True}),
                           ("uncertainty", {"kind": "sigma"}), ("uncertainty", {"kind": "standard", "value": 0.5}),
                           ("reported_precision", {"unknown": True, "reason": ""}),
                           ("reported_precision", {"unknown": False, "reason": "x"})]:
            with self.subTest(field=field, bad=bad):
                q = copy.deepcopy(QTY)
                q[field] = bad
                self.assertEqual(rejects(V.validate_quantity, q, "q"), "VAL_INVALID")
        for missing in ["unit", "uncertainty", "reported_precision", "original_literal", "definition"]:
            q = copy.deepcopy(QTY)
            del q[missing]
            self.assertEqual(rejects(V.validate_quantity, q, "q"), "VAL_INVALID", missing)

    def test_explicit_unknown_parts(self):
        q = copy.deepcopy(QTY)
        q.update(status="unknown", value={"unknown": True, "reason": "illegible"},
                 unit={"unknown": True, "reason": "not stated"},
                 definition={"unknown": True, "reason": "not stated"})
        V.validate_quantity(q, "q")
        q["status"] = "known"
        self.assertEqual(rejects(V.validate_quantity, q, "q"), "VAL_INVALID")

    def test_decimal_grammar(self):
        for ok in ["0", "-0", "12", "1.50", "1e-3", "6.02E23", "-3.0e+2"]:
            self.assertTrue(V.is_decimal_string(ok), ok)
        for bad in ["", "1.", ".1", "00", "1e", "--1", "1_000", "NaN", "inf", "１"]:
            self.assertFalse(V.is_decimal_string(bad), bad)


class TimeTests(unittest.TestCase):
    def test_kinds(self):
        V.validate_time_expr({"kind": "instant", "literal": "11:20", "timezone": "unknown", "precision": "minute"}, "t")
        V.validate_time_expr({"kind": "instant", "value": "2026-12-10", "timezone": "-00:00"}, "t")
        V.validate_time_expr({"kind": "unknown"}, "t")
        V.validate_time_expr({"kind": "interval", "start": {"kind": "instant", "literal": "a"},
                              "end": {"unknown": True, "reason": "not stated"}}, "t")

    def test_rejections(self):
        bad_cases = [
            {"kind": "sometime"},
            {"kind": "instant"},  # neither value nor literal
            {"kind": "instant", "literal": "x", "timezone": "JST"},  # no guessing a zone name
            {"kind": "instant", "literal": "x", "timezone": "+9"},
            {"kind": "instant", "literal": "x", "precision": "fortnight"},
            {"kind": "instant", "literal": "x", "start": {"kind": "unknown"}},
            {"kind": "interval", "start": {"kind": "instant", "literal": "a"}},  # end must be explicit
            {"kind": "interval", "start": {"kind": "instant", "literal": "a"},
             "end": {"kind": "interval", "start": {"kind": "unknown"}, "end": {"kind": "unknown"}}},
            {"kind": "relative", "value": "2026-12-10", "literal": "昨天"},  # resolved without reference
            {"kind": "relative", "value": "2026-12-10"},
            {"kind": "unknown", "value": "2026"},
            {"kind": "instant", "literal": "x", "reference_time": {"context_ref": "c", "value": 1.5}},
            {"kind": "instant", "literal": "x", "status": "guessed"},
            {"kind": "instant", "literal": "x", "extra": 1},
            {"kind": "instant", "literal": ""},
        ]
        for case in bad_cases:
            with self.subTest(case=case):
                self.assertEqual(rejects(V.validate_time_expr, case, "t"), "VAL_INVALID")


class RefAndEvidenceTests(unittest.TestCase):
    def test_ref_classes(self):
        self.assertEqual(V.classify_ref({"existing_id": "rec_a", "expected_revision": 2}, "r"), "pinned")
        self.assertEqual(V.classify_ref({"existing_id": "rec_a"}, "r"), "logical")
        self.assertEqual(V.classify_ref({"temp_id": "tmp_a"}, "r"), "temp")
        for bad in [{"existing_id": "rec_a", "expected_revision": True}, {"existing_id": "rec_a", "expected_revision": 0},
                    {"existing_id": "rec_a", "temp_id": "t"}, {}, {"existing_id": "Rec"}]:
            self.assertEqual(rejects(V.classify_ref, bad, "r"), "VAL_INVALID", bad)

    def test_actor_ref_rejects_free_text(self):
        V.validate_actor_ref({"actor_id": "actor_owner_synthetic"}, "a")
        for bad in [{"actor_id": "Dr. Somebody"}, {"name": "x"}, "actor_owner_synthetic"]:
            self.assertEqual(rejects(V.validate_actor_ref, bad, "a"), "VAL_INVALID")

    def test_trusted_context_exact_match(self):
        ctx = {"ctx:source.captured_at": {"type": "instant", "value": "2026-12-11T09:30:00+09:00"},
               "ctx:flag": {"type": "flag", "value": True}, "ctx:n": {"type": "count", "value": 1},
               "ctx:bare": "2026-12-11T09:30:00+09:00"}
        V.resolve_trusted_context_ref({"context_ref": "ctx:source.captured_at", "value": "2026-12-11T09:30:00+09:00"}, ctx)
        # the DS-10 §2.5 proposal reference resolves against the §6.2 disclosed context
        context = load_fixture("ds10/context.json")
        occurred = load_fixture("ds10/proposal.json")["groups"][0]["operations"][0]["attributes"]["occurred"]
        V.resolve_trusted_context_ref(occurred["reference_time"], context["trusted_context"])
        for ref in [{"context_ref": "ctx:missing", "value": None},
                    {"context_ref": "ctx:bare", "value": "2026-12-11T09:30:00+09:00"},  # malformed entry
                    {"context_ref": "ctx:source.captured_at"},
                    {"context_ref": "ctx:source.captured_at", "value": "2026-12-11T09:30:00+09:01"},
                    {"context_ref": "ctx:flag", "value": 1},  # bool vs int distinct
                    {"context_ref": "ctx:n", "value": True}]:
            with self.subTest(ref=ref):
                with self.assertRaises(PrimsError) as cm:
                    V.resolve_trusted_context_ref(ref, ctx)
                self.assertEqual(cm.exception.code, "GROUP_TRUSTED_CONTEXT")
                self.assertNotIn("detail", cm.exception.as_dict())  # never echoes the reference

    def test_field_evidence_predicates(self):
        base = {"certainty": "explicit_statement", "epistemic_status": "reported"}
        bad = [
            dict(base, basis="source_anchor"),
            dict(base, basis="trusted_context"),
            dict(base, basis="derived"),
            dict(base, basis="unknown"),
            dict(base, basis="derived", derivation="d", certainty="likely"),
            dict(base, basis="unknown", reason="r", epistemic_status="observed"),
            dict(base, basis="derived", derivation="d", certainty="inferred_interpretation", extra=1),
            {"basis": "unknown", "reason": "r", "certainty": "unknown"},
            dict(base, basis="unknown", reason="r", certainty="inferred_interpretation"),
        ]
        for fe in bad:
            with self.subTest(fe=fe):
                self.assertEqual(rejects(V.validate_field_evidence, fe, "fe"), "VAL_INVALID")

    def test_manual_evidence_defaults(self):
        self.assertEqual(V.validate_manual_evidence(None, "e"),
                         {"certainty": "explicit_statement", "epistemic_status": "reported"})
        out = V.validate_manual_evidence({"epistemic_status": "measured"}, "e")
        self.assertEqual(out["epistemic_status"], "measured")
        self.assertEqual(rejects(V.validate_manual_evidence, {"basis": "source_anchor"}, "e"), "VAL_INVALID")
        self.assertEqual(rejects(V.validate_manual_evidence, {"certainty": "inferred_interpretation"}, "e"),
                         "VAL_INVALID")

    def test_unknown_requires_reason(self):
        for bad in [{"unknown": True}, {"unknown": True, "reason": ""}, {"unknown": 1, "reason": "x"},
                    {"unknown": True, "reason": "x", "id": "rec_a"}]:
            self.assertEqual(rejects(V.validate_unknown, bad, "u"), "VAL_INVALID")
        self.assertEqual(rejects(V.validate_unknowns_list, [{"slot": "plan_ref", "reason": "x"},
                                                            {"slot": "plan_ref", "reason": "y"}]), "VAL_INVALID")
        self.assertEqual(rejects(V.validate_unknowns_list, [{"slot": "plan_ref", "reason": "x",
                                                             "existing_id": "rec_a"}]), "VAL_INVALID")

    def test_attribute_dispatch(self):
        self.assertEqual(V.validate_attribute("integer", 3, "a"), 3)
        self.assertEqual(rejects(V.validate_attribute, "integer", True, "a"), "VAL_INVALID")
        self.assertEqual(rejects(V.validate_attribute, "integer", 3.0, "a"), "VAL_INVALID")
        self.assertEqual(rejects(V.validate_attribute, "integer", 2 ** 53 + 1, "a"), "VAL_INVALID")
        self.assertEqual(V.validate_attribute({"enum": ["a", "b"]}, "a", "e"), "a")
        self.assertEqual(rejects(V.validate_attribute, {"enum": ["a", "b"]}, "A", "e"), "VAL_INVALID")
        V.validate_attribute({"enum": ["a"]}, {"unknown": True, "reason": "x"}, "e")
        self.assertEqual(rejects(V.validate_attribute, "ref", {"existing_id": "rec_a"}, "r"), "VAL_INVALID")
        self.assertEqual(rejects(V.validate_attribute, "text", "a\x00b", "t"), "VAL_INVALID")


if __name__ == "__main__":
    unittest.main()
