"""S01 shared pure-layer text/evidence constraints (J-2, J-2A).

These controls exercise the actual WP02 group validator, not the test double's
own text logic.  The wire string limit is separate; B.run validates parsed groups.
"""

from __future__ import annotations

import unittest

from prims.ai import codes
from wp02_support import builders as B


def _blocked(case, out, path):
    group = out.groups[0]
    case.assertEqual(group.status, "blocked")
    case.assertEqual((group.primary.code, group.primary.path),
                     (codes.GROUP_SEMANTIC, path))


class SharedTextConstraintTests(unittest.TestCase):
    def test_label_limit_scalar_and_nul_constraints(self):
        good = "测" * 4000
        p = B.g1_only()
        B.g1_op(p, 0)["label"] = good
        group = B.run(p).groups[0]
        self.assertEqual((group.status, group.findings), ("valid", ()))
        for name, value in (("over_limit", "测" * 4001), ("nul", "x\x00y"),
                            ("non_scalar", "\ud800")):
            with self.subTest(case=name):
                p = B.g1_only()
                B.g1_op(p, 0)["label"] = value
                _blocked(self, B.run(p), "operations[0].label")
        p = B.g1_only()
        B.g1_op(p, 0)["label"] = "   "
        group = B.run(p).groups[0]
        self.assertEqual((group.primary.code, group.primary.path, group.primary.detail),
                         (codes.GROUP_SEMANTIC, "operations[0].label", "empty_label"))

    def test_evidence_reason_and_derivation_constraints(self):
        good = "测" * 4000
        for field in ("reason", "derivation"):
            with self.subTest(field=field):
                p = B.g1_only()
                evidence = B.g1_op(p, 0)["field_evidence"]["attributes.occurred"]
                evidence[field] = good
                out = B.run(p)
                self.assertEqual(out.groups[0].status, "valid")
                self.assertEqual(
                    out.validated.payload["groups"][0]["operations"][0]["field_evidence"]
                    ["attributes.occurred"][field], good)
                for name, value in (("over_limit", "测" * 4001), ("nul", "x\x00y"),
                                    ("non_scalar", "\ud800")):
                    with self.subTest(field=field, case=name):
                        p = B.g1_only()
                        B.g1_op(p, 0)["field_evidence"]["attributes.occurred"][field] = value
                        _blocked(self, B.run(p), "operations[0].field_evidence")
                p = B.g1_only()
                B.g1_op(p, 0)["field_evidence"]["attributes.occurred"][field] = "   "
                group = B.run(p).groups[0]
                self.assertEqual((group.primary.code, group.primary.path, group.primary.detail),
                                 (codes.GROUP_SEMANTIC, "operations[0].field_evidence",
                                  "evidence_text_field"))

    def test_label_precedes_evidence_and_anchor_in_primary_order(self):
        p = B.g1_only()
        B.g1_op(p, 0)["label"] = "x\x00y"
        B.g1_op(p, 0)["field_evidence"]["attributes.occurred"]["reason"] = "y\x00z"
        group = B.run(p).groups[0]
        self.assertEqual((group.primary.code, group.primary.path),
                         (codes.GROUP_SEMANTIC, "operations[0].label"))
        p = B.g1_only()
        B.g1_op(p, 0)["label"] = "测" * 4001
        del B.g1_op(p, 0)["anchor"]
        group = B.run(p).groups[0]
        self.assertEqual((group.primary.code, group.primary.path),
                         (codes.GROUP_SEMANTIC, "operations[0].label"))


if __name__ == "__main__":
    unittest.main()
