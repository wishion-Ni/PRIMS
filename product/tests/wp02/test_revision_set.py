"""PIN-01 historical revision-set encoding (DS-10 §5.6, §14): V1-P13 and V1-N29 pure scope."""

from __future__ import annotations

import copy
import unittest

from prims.ai import codes
from prims.ai import revision_set as rs
from wp02_support import builders, loader

PINS_23 = [("cfg_syn_pump_700", 2), ("cfg_syn_pump_700", 3)]


class DeriveBaseTest(unittest.TestCase):
    def test_singleton_is_an_integer_and_multi_is_a_strictly_ascending_list(self):
        self.assertEqual(rs.derive_base([("a", 7)]), {"a": 7})
        self.assertEqual(rs.derive_base(PINS_23), {"cfg_syn_pump_700": [2, 3]})
        self.assertEqual(rs.derive_base([("o", 9), ("o", 2), ("o", 5)]), {"o": [2, 5, 9]})
        self.assertEqual(rs.derive_base([]), {})

    def test_order_of_pin_rows_does_not_matter(self):
        self.assertEqual(rs.derive_base(reversed(PINS_23)), rs.derive_base(PINS_23))

    def test_same_pair_pinned_twice_is_one_pin_row(self):
        self.assertEqual(rs.derive_base(PINS_23 + [("cfg_syn_pump_700", 2)]), {"cfg_syn_pump_700": [2, 3]})

    def test_mixed_objects(self):
        self.assertEqual(rs.derive_base([("b", 1), ("a", 4), ("a", 3)]), {"a": [3, 4], "b": 1})

    def test_malformed_local_pin_rows_raise(self):
        for pin in (("a", 0), ("a", -1), ("a", True), ("a", "1"), ("a", 1.0), ("", 1), (None, 1), (3, 1)):
            with self.assertRaises(ValueError):
                rs.derive_base([pin])

    def test_base_is_derived_from_the_group_never_from_model_output(self):
        p = loader.ds10("p13_proposal")
        g = p["groups"][0]
        self.assertEqual(rs.derive_base(rs.pins_of_group(g)), {"cfg_syn_pump_700": [2, 3]})
        # a model-supplied `base` anywhere is not an input: it is a schema violation at the envelope
        for place in (lambda x: x.update(base={"cfg_syn_pump_700": 3}), lambda x: x["groups"][0].update(base={})):
            q = copy.deepcopy(p)
            place(q)
            out = builders.run(q, loader.ds10("p13_context"))
            self.assertEqual((out.kind, out.envelope_finding.code), ("rejected", codes.RESP_SCHEMA))


class PinsOfGroupTest(unittest.TestCase):
    def test_pins_come_from_both_endpoints_and_exclude_logical_and_temp_refs(self):
        g = {"operations": [
            {"op": "create_object", "temp_id": "t"},
            {"op": "add_relation", "subject": {"temp_id": "t"}, "object": {"existing_id": "x", "expected_revision": 2}},
            {"op": "add_relation", "subject": {"existing_id": "y", "expected_revision": 5}, "object": {"existing_id": "z"}},
        ]}
        self.assertEqual(rs.pins_of_group(g), {("x", 2), ("y", 5)})

    def test_every_pair_appears_once_and_no_other_pair(self):
        g = loader.ds10("p13_proposal")["groups"][0]
        self.assertEqual(rs.pins_of_group(g), set(PINS_23))


class V1P13ValidationTest(unittest.TestCase):
    """V1-P13: the §5.6 group is valid, pins both exact disclosed revisions, never retargeted."""

    def setUp(self):
        self.ctx = loader.ds10("p13_context")
        self.prop = loader.ds10("p13_proposal")

    def test_group_is_valid_with_exact_pins_and_base(self):
        out = builders.run(self.prop, self.ctx)
        g = out.groups[0]
        self.assertEqual((out.kind, g.status, g.findings), ("reviewable", "valid", ()))
        self.assertEqual(g.pins, tuple(PINS_23))
        self.assertEqual(g.base, {"cfg_syn_pump_700": [2, 3]})

    def test_revision_2_is_not_stale_while_revision_3_is_current(self):
        p = copy.deepcopy(self.prop)
        ops = p["groups"][0]["operations"]
        del ops[2]  # keep only the revision-2 pin
        g = builders.run(p, self.ctx).groups[0]
        self.assertEqual(g.status, "valid")
        self.assertEqual(g.base, {"cfg_syn_pump_700": 2})   # integer form; not rewritten to the current revision 3

    def test_undisclosed_revision_1_is_unavailable_and_never_retargeted(self):
        for rev in (1, 4):
            p = copy.deepcopy(self.prop)
            p["groups"][0]["operations"][1]["object"]["expected_revision"] = rev
            g = builders.run(p, self.ctx).groups[0]
            self.assertEqual(g.status, "blocked")
            self.assertEqual(g.primary.code, codes.GROUP_REF_UNAVAILABLE)
            self.assertNotIn("cfg_syn_pump_700", str(g.primary.outward()))

    def test_s28_pin_snapshot_summary_is_consistent_with_p13(self):
        s = loader.ds10("s28_pin_snapshot")
        self.assertEqual(s["current_revision"], 3)
        self.assertEqual([x["revision"] for x in s["disclosed_pinned_pairs"]], [2, 3])
        self.assertEqual(s["undisclosed_pin"]["expected_revision"], 1)
        disclosed = {(c["object_id"], c["revision"]) for c in self.ctx["candidates"]}
        self.assertIn((s["object_id"], s["accepted_historical_pin"]["expected_revision"]), disclosed)
        self.assertNotIn((s["object_id"], s["undisclosed_pin"]["expected_revision"]), disclosed)

    def test_both_pins_are_preserved_when_the_same_pin_is_referenced_twice(self):
        p = copy.deepcopy(self.prop)
        extra = copy.deepcopy(p["groups"][0]["operations"][1])
        p["groups"][0]["operations"].append(extra)
        g = builders.run(p, self.ctx).groups[0]
        self.assertEqual(g.status, "valid")
        self.assertEqual(g.base, {"cfg_syn_pump_700": [2, 3]})


class V1N29NoncanonicalBaseTest(unittest.TestCase):
    """V1-N29: every non-canonical base is refused with APPR_DIGEST_MISMATCH and never repaired."""

    VECTORS = {
        "descending": [3, 2], "singleton_list": [2], "empty_list": [], "duplicate": [2, 2, 3],
        "boolean": True, "boolean_in_list": [True, 3], "zero": 0,
    }

    def test_each_vector_listed_in_the_spec_is_refused(self):
        for name, value in self.VECTORS.items():
            base = {"cfg_syn_pump_700": value}
            candidate = copy.deepcopy(base)
            with self.subTest(vector=name):
                self.assertTrue(rs.base_form_problems(base))
                f = rs.verify_base(candidate, PINS_23)
                self.assertEqual((f.code, f.outcome), (codes.APPR_DIGEST_MISMATCH, "conflict"))
                self.assertEqual(candidate, base)  # not repaired, reduced, deduplicated or reordered

    def test_additional_noncanonical_forms(self):
        for name, value in {"negative": -1, "float": 2.0, "string": "2", "null": None, "nested": [[2], 3],
                            "list_of_float": [2.0, 3], "list_of_string": ["2", "3"], "dict": {"a": 1},
                            "list_negative": [-1, 3], "list_zero": [0, 3], "list_descending_three": [5, 3, 2]}.items():
            with self.subTest(vector=name):
                self.assertTrue(rs.base_form_problems({"cfg_syn_pump_700": value}))
                self.assertEqual(rs.verify_base({"cfg_syn_pump_700": value}, PINS_23).code, codes.APPR_DIGEST_MISMATCH)

    def test_precise_reasons_for_each_spec_vector(self):
        expect = {"descending": "not_strictly_ascending", "singleton_list": "singleton_list", "empty_list": "empty_list",
                  "duplicate": "duplicate_revision", "boolean": "boolean_revision", "boolean_in_list": "boolean_revision",
                  "zero": "revision_not_positive"}
        for name, value in self.VECTORS.items():
            self.assertIn(expect[name], rs.base_form_problems({"cfg_syn_pump_700": value}), name)

    def test_canonical_forms_are_accepted_only_when_equal_to_the_derived_base(self):
        self.assertIsNone(rs.verify_base({"cfg_syn_pump_700": [2, 3]}, PINS_23))
        self.assertIsNone(rs.verify_base({"a": 7, "b": 4}, [("a", 7), ("b", 4)]))
        self.assertIsNone(rs.verify_base({}, []))
        for wrong in ({"cfg_syn_pump_700": 3}, {"cfg_syn_pump_700": 2}, {"cfg_syn_pump_700": [2, 3, 4]},
                      {"cfg_syn_pump_700": [2, 3], "other": 1}, {}):
            with self.subTest(wrong=wrong):
                f = rs.verify_base(wrong, PINS_23)
                self.assertEqual(f.code, codes.APPR_DIGEST_MISMATCH)
                self.assertEqual(f.detail, "base_not_derived_from_pins")

    def test_silent_reduction_to_the_current_revision_is_not_accepted(self):
        f = rs.verify_base({"cfg_syn_pump_700": 3}, PINS_23)
        self.assertEqual(f.code, codes.APPR_DIGEST_MISMATCH)

    def test_non_object_base_and_bad_keys(self):
        for v in (None, [], "x", 1, True):
            self.assertEqual(rs.verify_base(v, PINS_23).code, codes.APPR_DIGEST_MISMATCH)
        self.assertEqual(rs.verify_base({"": 1}, [("", 1)] if False else [("a", 1)]).code, codes.APPR_DIGEST_MISMATCH)

    def test_finding_is_binding_scoped_and_does_not_echo_values(self):
        f = rs.verify_base({"CANARY_OBJECT": [3, 2]}, PINS_23)
        self.assertEqual(f.scope, "binding")
        self.assertNotIn("CANARY", str(f.outward()) + f.detail + f.path)

    def test_historical_pin_is_not_a_mutation_base(self):
        """No CAS on pins: the pure layer exposes no stale-base check and raises nothing for an older pin."""
        self.assertFalse(hasattr(rs, "check_stale_base"))
        self.assertNotIn("ADM_STALE_BASE", codes.ALL_CODES)


if __name__ == "__main__":
    unittest.main()
