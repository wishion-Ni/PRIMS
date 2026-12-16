"""R1-L1-02-A01: the persisted group-diagnostic representation, the OD-2 gate and the catalog adapter (pure)."""

from __future__ import annotations

import dataclasses
import unittest

from prims.ai import codes, persisted
from prims.ai.groups import GroupResult
from prims.ai.pipeline import ValidationOutcome
from prims.core.errors import PrimsError
from prims.service import request as svc
from tests.support import load_fixture


def F(code, path="operations[0]", detail="d"):
    return codes.Finding(code, "group:0", path, detail)


class RepresentationTests(unittest.TestCase):
    def test_exact_element_shape_order_and_dedup(self):
        r = GroupResult(0, "g1", "blocked",
                        findings=(F(codes.GROUP_SEMANTIC, "operations[1].object"), F(codes.GROUP_SEMANTIC,
                                                                                    "operations[1].object", "x"),
                                  F(codes.GROUP_ANCHOR, "")),
                        warnings=(F(codes.GROUP_DUPLICATE_CANDIDATE, "operations[0]"),))
        out = persisted.group_codes(r)
        self.assertEqual([tuple(sorted(e)) for e in out], [("class", "code", "detail", "path")] * 3)
        self.assertEqual(persisted.equivalence_key(out), [
            ("block", codes.GROUP_SEMANTIC, "operations[1].object"), ("block", codes.GROUP_ANCHOR, "group"),
            ("review", codes.GROUP_DUPLICATE_CANDIDATE, "operations[0]")])
        self.assertEqual(persisted.outward_codes(out)[1], {"code": codes.GROUP_ANCHOR, "path": "group"})

    def test_valid_group_without_advisories_persists_an_empty_array(self):
        self.assertEqual(persisted.group_codes(GroupResult(0, "g1", "valid")), [])

    def test_detail_is_informational_only(self):
        a = persisted.group_codes(GroupResult(0, "g1", "blocked", findings=(F(codes.GROUP_ANCHOR, "p", "one"),)))
        b = persisted.group_codes(GroupResult(0, "g1", "blocked", findings=(F(codes.GROUP_ANCHOR, "p", "two"),)))
        self.assertNotEqual(a, b)
        self.assertEqual(persisted.equivalence_key(a), persisted.equivalence_key(b))

    def test_unknown_advisory_is_a_defect_not_a_silent_drop(self):
        with self.assertRaises(ValueError):
            persisted.group_codes(GroupResult(0, "g1", "valid", warnings=(F(codes.GROUP_ANCHOR),)))


class GateTests(unittest.TestCase):
    def test_recognized_shapes_and_clean_groups(self):
        iv = {"kind": "interval", "start": {"unknown": True, "reason": "r"}, "end": {"unknown": True, "reason": "r"}}
        cases = [
            ({"operations": [{"op": "create_object", "type": "configuration_use_binding", "attributes": {}}]},
             "operations[0].type"),
            ({"operations": [{"op": "create_object", "type": "x", "attributes": {"effective_scope": 1}}]},
             "operations[0].attributes"),
            ({"operations": [{"op": "create_object", "type": "x", "attributes": {"a": {"k": [iv]}}}]},
             "operations[0].attributes"),
            ({"operations": [{"op": "create_object", "type": "x", "attributes": {}},
                             {"op": "add_relation", "rel_type": "binding_uses_instrument"}]},
             "operations[1].rel_type"),
            ({"operations": [{"op": "add_relation", "rel_type": "measured_specimen", "qualifiers": {"w": iv}}]},
             "operations[0].qualifiers"),
            ({"operations": [{"op": "create_object", "type": "specimen", "attributes": {"a": 1}}]}, None),
            ({"operations": "nope"}, None), ("nope", None), ({"operations": [5]}, None)]
        for group, expected in cases:
            self.assertEqual(persisted.requires_unavailable_validation(group), expected, group)

    def test_gate_is_a_no_op_for_non_reviewable_outcomes(self):
        out = ValidationOutcome("rejected", codes.Finding(codes.RESP_SCHEMA, "envelope", "x", "y"), (), None, "sha256:0")
        self.assertIs(persisted.apply_l1_gates(out), out)


class CatalogAdapterTests(unittest.TestCase):
    def setUp(self):
        self.port = svc.CatalogEnginePort(load_fixture("ds10/catalog.json"))

    def test_object_checks(self):
        self.assertEqual(self.port.check_object(None, "specimen", {"material": "x"}), [])
        self.assertTrue(self.port.check_object(None, "nope", {}))
        self.assertTrue(self.port.check_object(None, "specimen", {"bogus": "x"}))
        self.assertTrue(self.port.check_object(None, "measurement_event", {"attempt_count": "three"}))

    def test_relation_checks(self):
        ok = {"role": "specimen", "evidence_status": "stated"}
        self.assertEqual(self.port.check_relation(None, "measured_specimen", "measurement_event", "specimen", ok), [])
        self.assertTrue(self.port.check_relation(None, "measured_specimen", "instrument", "specimen", ok))
        self.assertTrue(self.port.check_relation(None, "measured_specimen", "measurement_event", "specimen",
                                                 {"role": "specimen"}))
        self.assertTrue(self.port.check_relation(None, "measured_specimen", "measurement_event", "specimen",
                                                 dict(ok, extra="x")))
        self.assertTrue(self.port.check_relation(None, "nope", "measurement_event", "specimen", ok))

    def test_relation_catalog_must_declare_evidence_status(self):
        cat = load_fixture("ds10/catalog.json")
        cat["relation_types"]["measured_specimen"]["qualifiers"].pop("evidence_status", None)
        port = svc.CatalogEnginePort(cat)
        problems = port.check_relation(
            None, "measured_specimen", "measurement_event", "specimen", {"role": "specimen"})
        self.assertTrue(any(p.code == "GROUP_SEMANTIC" and p.path == "qualifiers"
                            and p.reason == "qualifier_missing" for p in problems))
        supplied = port.check_relation(
            None, "measured_specimen", "measurement_event", "specimen",
            {"role": "specimen", "evidence_status": "stated"})
        self.assertTrue(supplied)
        self.assertTrue(all(p.path == "qualifiers" for p in supplied))
        self.assertEqual(
            self.port.check_relation(
                None, "measured_specimen", "measurement_event", "specimen",
                {"role": "specimen", "evidence_status": "stated"}), [])

    def test_deferred_capabilities_fail_closed(self):
        self.assertFalse(self.port.allows_logical_reference(None, "measured_specimen", "object"))
        self.assertFalse(self.port.allows_pending_participant(None, "measured_specimen", "object"))
        self.assertEqual(list(self.port.reference_slots(None, "specimen")), [])
        self.assertEqual(self.port.qualifier_evidence_required(None, "nope"), [])


if __name__ == "__main__":
    unittest.main()
