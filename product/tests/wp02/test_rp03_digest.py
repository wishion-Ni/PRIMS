"""R1-I02-A02-RP03: DigestPort verification at the context boundary (DG-I01..DG-I03).

Every case returns a finite token list or a ``context_invalid`` outcome; none raises. Digest values
must have the DS-10 representation (``sha256:`` + 64 lowercase hex characters) before equality is
considered. The canonical algorithm, domains and historical values are untouched: valid digests come
from the labeled test double, which reproduces the accepted DS-10 vectors.
"""

from __future__ import annotations

import copy
import unittest

from prims.ai import context as cm
from prims.ai import pipeline
from prims.ai.envelope import LocalState
from wp02_support import builders as B
from wp02_support.doubles import DoubleDigest

D = DoubleDigest()
GOOD = "sha256:" + "0123456789abcdef" * 4
MALFORMED = ("", "x", "sha256:", "sha256:abc", "SHA256:" + "a" * 64, "sha256:" + "A" * 64, "sha256:" + "a" * 63,
             "sha256:" + "a" * 65, "sha256:" + "g" * 64, " sha256:" + "a" * 64, "sha256:" + "a" * 64 + "\n",
             "sha256:" + "١" * 64, "sha1:" + "a" * 64, 5, None, b"sha256:" + b"a" * 64, ["sha256:" + "a" * 64])


class Fixed:
    def __init__(self, value):
        self.value = value

    def digest(self, domain, value):
        return self.value


class RaisingAccessor:
    @property
    def digest(self):
        raise RuntimeError("SECRET_CANARY_accessor")


class RaisingCall:
    def digest(self, domain, value):
        raise RuntimeError("SECRET_CANARY_call")


def check(ctx, port, expected=None):
    return cm.check_context_binding(ctx, port, expected)


def outcome(ctx, **kw):
    return pipeline.validate_parsed(B.s25_proposal(), ctx, LocalState(), B.shared(), **kw)


class Representation(unittest.TestCase):
    def test_accepts_exactly_the_ds10_form(self):
        self.assertTrue(cm.digest_representation_ok(GOOD))
        self.assertTrue(cm.digest_representation_ok(D.digest(cm.CONTEXT_DOMAIN, B.s25_context())))
        for bad in MALFORMED:
            self.assertFalse(cm.digest_representation_ok(bad), repr(bad))


class ValidAndMismatching(unittest.TestCase):
    def test_valid_matching(self):
        ctx = B.s25_context()
        self.assertEqual(check(ctx, D, D.digest(cm.CONTEXT_DOMAIN, ctx)), [])
        self.assertEqual(outcome(ctx, digest=D, expected_context_digest=D.digest(cm.CONTEXT_DOMAIN, ctx)).kind, "reviewable")

    def test_valid_but_mismatching(self):
        ctx = B.s25_context()
        self.assertEqual(check(ctx, D, GOOD), ["context_digest_mismatch"])
        ctx2 = copy.deepcopy(ctx)
        ctx2["catalog_digest"] = GOOD
        self.assertEqual(check(ctx2, D), ["catalog_digest_mismatch"])
        self.assertEqual(outcome(ctx2, digest=D).kind, "context_invalid")

    def test_no_verification_requested_is_unchanged(self):
        ctx = B.s25_context()
        ctx["catalog_digest"] = "anything"                    # not examined when nothing is requested
        self.assertEqual(check(ctx, None, None), [])
        self.assertEqual(outcome(ctx).kind, "reviewable")


class PortFaults(unittest.TestCase):
    def test_missing_port_with_an_expected_digest(self):
        self.assertEqual(check(B.s25_context(), None, GOOD), ["digest_port_unavailable"])

    def test_noncallable_or_absent_digest_member(self):
        for port in (object(), "sha256", 5, {"digest": 1}, type("P", (), {"digest": 3})()):
            with self.subTest(port=repr(port)):
                self.assertEqual(check(B.s25_context(), port), ["digest_port_unavailable"])

    def test_raising_accessor_is_contained(self):
        ctx = B.s25_context()
        self.assertEqual(check(ctx, RaisingAccessor()), ["digest_port_unavailable"])
        out = outcome(ctx, digest=RaisingAccessor(), expected_context_digest=GOOD)
        self.assertEqual((out.kind, out.context_problems), ("context_invalid", ("digest_port_unavailable",)))
        self.assertNotIn("SECRET_CANARY", repr(out.outward()))

    def test_raising_invocation_is_contained(self):
        ctx = B.s25_context()
        self.assertEqual(check(ctx, RaisingCall(), GOOD), ["context_not_canonicalizable"])
        out = outcome(ctx, digest=RaisingCall())
        self.assertEqual(out.kind, "context_invalid")
        self.assertNotIn("SECRET_CANARY", repr(out.outward()))

    def test_any_exception_type_from_the_port_is_contained(self):
        class Odd(Exception):
            pass
        for exc in (Odd, ValueError, TypeError, ZeroDivisionError, RecursionError, MemoryError, AttributeError, KeyError):
            class P:
                def digest(self, d, v, exc=exc):
                    raise exc("x")
            with self.subTest(exc=exc.__name__):
                self.assertEqual(check(B.s25_context(), P()), ["context_not_canonicalizable"])


class MalformedValues(unittest.TestCase):
    def test_malformed_expected_digest(self):
        for bad in MALFORMED:
            with self.subTest(expected=repr(bad)):
                if bad is None:
                    continue                                   # None means "no expected digest"
                problems = check(B.s25_context(), D, bad)
                self.assertIn("expected_context_digest_malformed", problems)

    def test_malformed_supplied_catalog_digest(self):
        for bad in MALFORMED:
            with self.subTest(supplied=repr(bad)):
                ctx = B.s25_context()
                ctx["catalog_digest"] = bad
                self.assertIn("catalog_digest_malformed", check(ctx, D))

    def test_malformed_recomputed_digest_is_never_verified_even_when_equal(self):
        for bad in MALFORMED:
            with self.subTest(value=repr(bad)):
                ctx = B.s25_context()
                ctx["catalog_digest"] = bad
                problems = check(ctx, Fixed(bad), bad if isinstance(bad, str) else None)
                self.assertTrue(problems)
                self.assertIn("recomputed_digest_malformed", problems)
                self.assertNotIn("catalog_digest_mismatch", problems)

    def test_equal_well_formed_digests_still_verify(self):
        ctx = B.s25_context()
        ctx["catalog_digest"] = GOOD
        self.assertEqual(check(ctx, Fixed(GOOD), GOOD), [])

    def test_pipeline_outcomes_are_finite_context_invalid(self):
        ctx = B.s25_context()
        ctx["catalog_digest"] = "x"
        out = outcome(ctx, digest=Fixed("x"), expected_context_digest="x")
        self.assertEqual(out.kind, "context_invalid")
        self.assertFalse(out.proposal_may_be_stored)
        self.assertTrue(set(out.context_problems) <= {"expected_context_digest_malformed", "catalog_digest_malformed",
                                                       "recomputed_digest_malformed"})

    def test_historical_digests_still_verify(self):
        snap = B.cf01_context()
        self.assertEqual(check(snap.context, D, snap.context_digest), [])


if __name__ == "__main__":
    unittest.main()
