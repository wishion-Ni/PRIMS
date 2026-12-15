"""R1-I02-A02-RP02: totality and preservation controls for the context boundary and parse lifecycle.

Complements ``test_rp02_reproduction`` (which also runs on the reviewed candidate) with controls
that need the repaired API: finite diagnostics for every malformed candidate form, the digest
dependency contract, and the preserved historical / I-09 context digests.
"""

from __future__ import annotations

import copy
import unittest

from prims.ai import codes
from prims.ai import context as cm
from prims.ai import pipeline
from prims.ai.envelope import LocalState
from wp02_support import builders as B
from wp02_support import loader
from wp02_support.doubles import DoubleDigest

D = DoubleDigest()


def check(ctx, **kw):
    return pipeline.validate_parsed(B.s25_proposal(), ctx, LocalState(), B.shared(), **kw)


class CandidateShape(unittest.TestCase):
    JUNK = (None, 7, 1.5, True, [], {}, ["a"], b"x")

    def test_every_non_text_label_is_a_finite_diagnostic(self):
        for bad in self.JUNK:
            with self.subTest(label=repr(bad)):
                ctx = B.s25_context()
                ctx["candidates"][0]["label"] = bad
                self.assertEqual(cm.check_context_shape(ctx), ["candidate_label_type"])
                out = check(ctx)
                self.assertEqual((out.kind, out.context_problems), ("context_invalid", ("candidate_label_type",)))

    def test_every_malformed_aliases_value_is_a_finite_diagnostic(self):
        for bad in (None, "abc", 3, {}, {"a": 1}, [1], ["ok", None], [["x"]], [b"x"]):
            with self.subTest(aliases=repr(bad)):
                ctx = B.s25_context()
                ctx["candidates"][0]["aliases"] = bad
                self.assertEqual(cm.check_context_shape(ctx), ["candidate_aliases_type"])
                self.assertEqual(check(ctx).kind, "context_invalid")

    def test_empty_text_label_and_empty_aliases_stay_legal(self):
        ctx = B.s25_context()
        ctx["candidates"][0]["label"] = ""
        ctx["candidates"][0]["aliases"] = []
        self.assertEqual(cm.check_context_shape(ctx), [])

    def test_a_matching_digest_does_not_repair_a_malformed_context(self):
        ctx = B.s25_context()
        ctx["candidates"][0]["aliases"] = "oops"
        ctx["catalog_digest"] = D.digest(cm.CATALOG_DOMAIN, ctx["catalog"])
        want = D.digest(cm.CONTEXT_DOMAIN, ctx)
        self.assertEqual(cm.check_context_binding(ctx, D, want), [])            # the digest itself matches
        self.assertEqual(check(ctx, digest=D, expected_context_digest=want).kind, "context_invalid")


class DigestDependency(unittest.TestCase):
    def test_no_request_for_verification_means_nothing_is_checked(self):
        ctx = B.s25_context()
        self.assertEqual(cm.check_context_binding(ctx, None, None), [])

    def test_expected_digest_without_a_port_is_reported_not_passed(self):
        ctx = B.s25_context()
        want = D.digest(cm.CONTEXT_DOMAIN, ctx)
        self.assertEqual(cm.check_context_binding(ctx, None, want), ["digest_port_unavailable"])

    def test_a_port_without_a_digest_method_is_unavailable(self):
        ctx = B.s25_context()
        for port in (object(), "sha256", 5, {"digest": 1}):
            with self.subTest(port=repr(port)):
                self.assertEqual(cm.check_context_binding(ctx, port, None), ["digest_port_unavailable"])

    def test_a_failing_port_is_contained(self):
        class Broken:
            def digest(self, domain, value):
                raise RuntimeError("SECRET_CANARY_9d1")
        ctx = B.s25_context()
        problems = cm.check_context_binding(ctx, Broken(), "sha256:" + "0" * 64)
        self.assertEqual(problems, ["context_not_canonicalizable"])
        self.assertNotIn("SECRET_CANARY_9d1", repr(problems))

    def test_mismatches_are_still_finite_tokens(self):
        ctx = B.s25_context()
        self.assertEqual(cm.check_context_binding(ctx, D, "sha256:" + "0" * 64), ["context_digest_mismatch"])
        ctx2 = copy.deepcopy(ctx)
        ctx2["catalog_digest"] = "sha256:" + "1" * 64
        self.assertEqual(cm.check_context_binding(ctx2, D), ["catalog_digest_mismatch"])

    def test_malformed_expected_digest_is_finite(self):
        ctx = B.s25_context()
        for bad in ("", 5, b"x", ["a"]):
            with self.subTest(value=repr(bad)):
                self.assertIn("expected_context_digest_malformed", cm.check_context_binding(ctx, D, bad))

    def test_pipeline_reports_the_dependency_as_context_invalid_and_never_reviewable(self):
        ctx = B.s25_context()
        out = check(ctx, digest=None, expected_context_digest=D.digest(cm.CONTEXT_DOMAIN, ctx))
        self.assertEqual((out.kind, out.context_problems, out.groups), ("context_invalid", ("digest_port_unavailable",), ()))
        self.assertFalse(out.proposal_may_be_stored)


class PreservedContextEvidence(unittest.TestCase):
    """Both I-09 context shapes and the historical digests are unchanged (independently verified by R02)."""

    def test_historical_trusted_context_passes_the_shape_and_digest_checks(self):
        for name in ("s62_context",):
            ctx = loader.ds10(name)
            self.assertEqual(cm.check_context_shape(ctx), [], name)
            self.assertEqual(cm.check_context_binding(ctx, D), [], name)

    def test_the_cf01_trusted_context_is_still_accepted_and_digest_stable(self):
        snap = B.cf01_context()
        self.assertEqual(cm.check_context_shape(snap.context), [])
        self.assertEqual(cm.check_context_binding(snap.context, D, snap.context_digest), [])

    def test_the_labeled_untrusted_variant_is_still_accepted(self):
        import json
        from pathlib import Path
        path = Path(__file__).resolve().parents[2] / "fixtures" / "ai" / "test_profiles" / "untrusted_clock_context.json"
        fx = json.loads(path.read_text(encoding="utf-8"))
        for name, variant in fx["variants"].items():
            ctx = variant["context"]
            self.assertEqual(cm.check_context_shape(ctx), [], name)
            self.assertEqual(cm.check_context_binding(ctx, D, variant.get("context_digest")), [], name)


class DecodedStageBoundary(unittest.TestCase):
    """The lifecycle stage of a response-level finding follows where the fault was found."""

    def test_stage_is_part_of_the_finding_but_not_of_its_outward_identity(self):
        f = codes.Finding(codes.RESP_STRUCTURE, "envelope", "groups", codes.CANON_SIZE, codes.STAGE_DECODED)
        g = codes.Finding(codes.RESP_STRUCTURE, "envelope", "", codes.CANON_SIZE)
        self.assertEqual((f.parse_state, g.parse_state), ("parsed", "parse_failed"))
        self.assertEqual({k: v for k, v in f.outward().items() if k != "parse_state"},
                         {k: v for k, v in g.outward().items() if k != "parse_state"} | {"path": "groups"})
        self.assertEqual((f.code, f.outcome, f.actionability), (g.code, g.outcome, g.actionability))

    def test_an_unknown_stage_value_is_not_treated_as_decoded(self):
        f = codes.Finding(codes.RESP_STRUCTURE, "envelope", "", codes.CANON_SIZE, "whatever")
        self.assertEqual(f.parse_state, "parse_failed")

    def test_exactly_the_post_decode_count_limits_are_parsed(self):
        from prims.ai.envelope import check_limits
        from prims.ai.limits import Limits
        ok = B.g1_only()
        for lim, name in ((Limits(groups_per_proposal=0), "groups"), (Limits(unresolved_mentions=-1), "unresolved"),
                          (Limits(operations_per_group=1), "ops_per_group"), (Limits(operations_per_proposal=1), "ops_total"),
                          (Limits(temp_ids=0), "temp_ids")):
            with self.subTest(limit=name):
                f = check_limits(ok, lim)
                self.assertEqual((f.code, f.detail, f.parse_state), (codes.RESP_STRUCTURE, codes.CANON_SIZE, "parsed"))


if __name__ == "__main__":
    unittest.main()
