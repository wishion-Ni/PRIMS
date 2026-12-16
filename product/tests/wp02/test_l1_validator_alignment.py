"""Focused L1 validator alignment tests (R1-L1-04-A01-RP01, VA-01–VA-04).

Pure WP02 validation controls for the four authorized corrections.  No
production behavior is invented here: assertions use the accepted DS-10
synthetic fixtures and the existing labeled shared-validator test double.
"""

from __future__ import annotations

import copy
import unittest

from prims.ai import codes, groups
from wp02_support import builders as B
from wp02_support import loader


def create_op(group):
    return next(op for op in group["operations"] if op["op"] == "create_object")


def relations(group):
    return [op for op in group["operations"] if op["op"] == "add_relation"]


def rename_temp(group, new):
    op = create_op(group)
    old = op["temp_id"]
    op["temp_id"] = new
    for rel in relations(group):
        for end in ("subject", "object"):
            ref = rel[end]
            if isinstance(ref, dict) and set(ref) == {"temp_id"} and ref["temp_id"] == old:
                ref["temp_id"] = new


def anchor_for(text, quote):
    start = text.index(quote)
    return {"start": start, "end": start + len(quote), "quote": quote}


class L1TempIdAlignment(unittest.TestCase):
    def test_tmp_m_identifier_is_accepted_and_preserved_exactly(self):
        p = B.g1_only()
        group = p["groups"][0]
        rename_temp(group, "Tmp-M")
        out = B.run(p)
        g = out.groups[0]
        self.assertEqual((g.status, g.findings), ("valid", ()))
        self.assertEqual(create_op(out.validated.payload["groups"][0])["temp_id"], "Tmp-M")
        self.assertEqual({rel["subject"]["temp_id"] for rel in relations(group)}, {"Tmp-M"})

    def test_empty_whitespace_duplicate_case_and_cross_group_temp_ids_are_refused(self):
        for invalid in ("", "   "):
            with self.subTest(temp_id=repr(invalid)):
                p = B.g1_only()
                create_op(p["groups"][0])["temp_id"] = invalid
                g = B.run(p).groups[0]
                self.assertEqual(g.status, "blocked")
                self.assertEqual((g.primary.code, g.primary.path),
                                 (codes.GROUP_SEMANTIC, "operations[0].temp_id"))
                self.assertEqual(g.primary.detail, "empty_temp_id")
        p = B.g1_only()
        group = p["groups"][0]
        group["operations"].append(copy.deepcopy(create_op(group)))
        g = B.run(p).groups[0]
        self.assertEqual((g.primary.code, g.primary.path),
                         (codes.GROUP_TEMP_DUPLICATE, "operations[3].temp_id"))
        p = B.g1_only()
        group = p["groups"][0]
        rename_temp(group, "Tmp-M")
        for rel in relations(group):
            rel["subject"] = {"temp_id": "tmp-m"}
        g = B.run(p).groups[0]
        self.assertEqual((g.primary.code, g.primary.path),
                         (codes.GROUP_SEMANTIC, "operations[1].subject"))
        cross = copy.deepcopy(B.g1_only()["groups"][0])
        cross["operations"] = [cross["operations"][1]]
        cross["operations"][0]["subject"] = {"temp_id": "Tmp-M"}
        out = groups.validate_group(0, cross, B.s25_context(), B.shared(), {"Tmp-M"})
        self.assertEqual((out.status, out.primary.code, out.primary.path),
                         ("blocked", codes.GROUP_INDEPENDENCE, "operations[0].subject"))


class L1AssertionAnchorAlignment(unittest.TestCase):
    def test_distinct_valid_assertion_and_operation_anchors_block(self):
        p = B.g1_only()
        rel = B.g1_op(p, 1)
        text = B.s25_context()["source"]["text"]
        distinct = anchor_for(text, "3次")
        rel["field_evidence"]["$assertion"]["anchor"] = copy.deepcopy(distinct)
        g = B.run(p).groups[0]
        self.assertEqual(g.status, "blocked")
        self.assertEqual((g.primary.code, g.primary.path, g.primary.detail),
                         (codes.GROUP_ANCHOR, "operations[1].field_evidence",
                          "assertion_anchor_mismatch"))
        self.assertNotEqual(rel["anchor"], rel["field_evidence"]["$assertion"]["anchor"])

    def test_same_anchors_attribute_evidence_and_derived_evidence_remain_valid(self):
        p = B.g1_only()
        g = B.run(p).groups[0]
        self.assertEqual((g.status, g.findings), ("valid", ()))
        create = create_op(p["groups"][0])
        self.assertNotEqual(create["anchor"],
                            create["field_evidence"]["attributes.occurred"]["anchor"])
        for rel in relations(p["groups"][0]):
            self.assertEqual(rel["anchor"], rel["field_evidence"]["$assertion"]["anchor"])
        rel = B.g1_op(p, 1)
        rel["qualifiers"]["evidence_status"] = "inferred"
        rel["field_evidence"]["$assertion"] = {
            "basis": "derived", "derivation": "synthetic inferred relation",
            "certainty": "inferred_interpretation", "epistemic_status": "inferred"}
        g = B.run(p).groups[0]
        self.assertEqual((g.status, g.findings), ("valid", ()))

    def test_separate_qualifier_evidence_anchor_stays_independent(self):
        p = B.g1_only()
        rel = B.g1_op(p, 1)
        text = B.s25_context()["source"]["text"]
        rel["field_evidence"]["qualifiers.role"] = {
            "basis": "source_anchor", "anchor": anchor_for(text, "3次"),
            "certainty": "explicit_statement", "epistemic_status": "reported"}
        self.assertNotEqual(rel["field_evidence"]["qualifiers.role"]["anchor"], rel["anchor"])
        g = B.run(p).groups[0]
        self.assertEqual((g.status, g.findings), ("valid", ()))

    def test_canonical_cf01_distinct_assertion_anchors_block_under_l1(self):
        snap = B.cf01_context()
        p = B.cf01_proposal(snap)
        p["groups"][0] = loader.ds10("s28_cf01_group")
        g = B.run(p, snap.context, sh=B.cf01_shared()).groups[0]
        self.assertEqual(g.status, "blocked")
        mismatches = [f for f in g.findings
                      if f.code == codes.GROUP_ANCHOR
                      and f.detail == "assertion_anchor_mismatch"]
        self.assertEqual(len(mismatches), 2)
        for finding in mismatches:
            self.assertTrue(finding.path.endswith(".field_evidence"))


class L1AnchorClassificationAlignment(unittest.TestCase):
    def test_missing_malformed_and_nonmatching_anchors_for_both_operations(self):
        for index, label in ((0, "create_object"), (1, "add_relation")):
            cases = {
                "missing": lambda op: op.pop("anchor"),
                "malformed": lambda op: op.update(anchor={"start": 0, "end": 5}),
                "nonmatching": lambda op: op.update(
                    anchor={"start": 0, "end": 5, "quote": "wrong"}),
            }
            for name, mutate in cases.items():
                with self.subTest(operation=label, case=name):
                    p = B.g1_only()
                    mutate(B.g1_op(p, index))
                    g = B.run(p).groups[0]
                    self.assertEqual(g.status, "blocked")
                    self.assertEqual((g.primary.code, g.primary.path),
                                     (codes.GROUP_ANCHOR, f"operations[{index}].anchor"))

    def test_structural_paths_and_primary_order_for_simultaneous_findings(self):
        p = B.g1_only()
        create = B.g1_op(p, 0)
        create["label"] = ""
        create.pop("anchor")
        findings = B.run(p).groups[0].findings
        self.assertEqual([(f.code, f.path) for f in findings[:2]],
                         [(codes.GROUP_SEMANTIC, "operations[0].label"),
                          (codes.GROUP_ANCHOR, "operations[0].anchor")])
        pending = B.g1_only()
        B.g1_op(pending, 1)["qualifiers"]["evidence_status"] = "pending"
        g = B.run(pending).groups[0]
        self.assertEqual((g.primary.code, g.primary.path),
                         (codes.GROUP_SEMANTIC, "operations[1].qualifiers"))


if __name__ == "__main__":
    unittest.main()
