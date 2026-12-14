"""Pure context construction (DS-10 §6.2) and the DC-01 / CK-2 capture-clock rule.

Digests use ``DoubleDigest`` (labeled test double); an exact match to the accepted
specification values shows WP02 assembles the exact disclosed shape.
"""

from __future__ import annotations

import copy
import json
import unittest

from prims.ai import context as cm
from prims.ai.ports import DigestPort
from wp02_support import builders, loader
from wp02_support.doubles import DoubleDigest

D = DoubleDigest()


def inputs_from(ctx: dict, clock=None, **over) -> cm.ContextInputs:
    s = ctx["source"]
    clock = clock or cm.CaptureClockProfile(s.get("captured_at"), cm.CLOCK_TRUSTED)
    base = dict(request_id=ctx["request_id"], domain_id=ctx["domain_id"], catalog=ctx["catalog"],
                source_id=s["source_id"], source_revision=s["revision"], source_text=s["text"],
                capture_clock=clock, candidates=ctx["candidates"])
    base.update(over)
    return cm.ContextInputs(**base)


S62_SCOPE = ["request_id", "domain_id", "catalog_version", "catalog_digest", "catalog", "source.source_id",
             "source.revision", "source.captured_at", "source.text", "source.text_sha256", "candidates",
             "trusted_context"]


class ExactAssemblyTest(unittest.TestCase):
    def test_section62_context_is_reproduced_exactly_with_its_accepted_digests(self):
        spec = loader.ds10("s62_context")
        snap = cm.build_context(inputs_from(spec), D)
        self.assertEqual(snap.context, spec)
        self.assertEqual(snap.catalog_digest, spec["catalog_digest"])
        self.assertEqual(snap.context_digest, "sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8")
        self.assertEqual(list(snap.disclosure_scope), S62_SCOPE)
        self.assertEqual(list(snap.disclosure_scope), loader.ds10("s62_authority_metadata")["disclosure_scope"])

    def test_p13_context_is_reproduced_exactly_with_its_accepted_digests(self):
        spec = loader.ds10("p13_context")
        snap = cm.build_context(inputs_from(spec), D)
        self.assertEqual(snap.context, spec)
        self.assertEqual(snap.context_digest, "sha256:15df411d738705a8caa911eb0c7aa638488f1e4d25ca88bb734b0a77cc7bd3b3")
        self.assertEqual(list(snap.disclosure_scope), loader.ds10("p13_authority_preimage")["disclosure_scope"])
        pairs = [(c["object_id"], c["revision"]) for c in snap.context["candidates"]]
        self.assertEqual(pairs, [("cfg_syn_pump_700", 2), ("cfg_syn_pump_700", 3)])  # two exact revisions of one object

    def test_authority_binding_digest_matches_the_accepted_values(self):
        for name, ctx_name, want in (
            ("s62_authority_metadata", "s62_context", "sha256:3f1c82933b5360a0f99506f03bae60a03a145a85e0cbd746c8c43fa6656dfbbd"),
            ("p13_authority_preimage", "p13_context", "sha256:1596205d6cd3db46aafa5d3b1ee2f3f0e63e56395118c7e53f7bb78b32caae2b"),
        ):
            am = loader.ds10(name)
            local = cm.LocalAuthority(am["request_id"], am["store_instance_id"], am["lineage_id"], am["domain_id"],
                                      am["route_id"], am["recipient"], am["policy_revision"], am["prompt_template_version"])
            snap = cm.build_context(inputs_from(loader.ds10(ctx_name)), D)
            self.assertEqual(cm.authority_binding_digest(local, snap, D), want)
            self.assertEqual(cm.authority_preimage(local, snap.disclosure_scope),
                             {k: v for k, v in am.items() if k not in ("disclosure_context_digest", "authority_binding_digest")})

    def test_build_is_deterministic_and_does_not_alias_or_mutate_inputs(self):
        spec = loader.ds10("s62_context")
        inp = inputs_from(spec)
        before = copy.deepcopy(spec)
        a = cm.build_context(inp, D)
        b = cm.build_context(inp, D)
        self.assertEqual(a, b)
        self.assertEqual(spec, before)
        a.context["candidates"][0]["aliases"].append("mutated")
        a.context["catalog"]["object_types"].clear()
        self.assertEqual(spec, before)

    def test_exact_context_shape_check(self):
        spec = loader.ds10("s62_context")
        self.assertEqual(cm.check_context_shape(spec), [])
        for fn in (lambda c: c.update(extra=1), lambda c: c.pop("candidates"), lambda c: c["source"].update(base=1),
                   lambda c: c["source"].pop("text"), lambda c: c["candidates"][0].update(domain_id="d"),
                   lambda c: c["trusted_context"]["ctx:source.captured_at"].update(extra=1),
                   lambda c: c["source"].pop("captured_at")):
            c = loader.ds10("s62_context")
            fn(c)
            self.assertTrue(cm.check_context_shape(c))


class LocalOnlyValuesStayOutTest(unittest.TestCase):
    def test_no_route_recipient_policy_prompt_lineage_or_instance_value_is_model_facing(self):
        am = loader.ds10("s62_authority_metadata")
        local = cm.LocalAuthority("req_syn_001", "inst_CANARY", "lin_CANARY", "dom_synthetic_personal",
                                  "route_CANARY", "recipient_CANARY", "policy_CANARY", "prompt_CANARY")
        snap = cm.build_context(inputs_from(loader.ds10("s62_context")), D)
        cm.authority_binding_digest(local, snap, D)  # computing the digest must not touch the context
        wire = json.dumps(snap.context, ensure_ascii=False)
        self.assertNotIn("CANARY", wire)
        for key in ("store_instance_id", "lineage_id", "route_id", "recipient", "policy_revision",
                    "prompt_template_version", "authority_binding_digest", "disclosure_context_digest"):
            self.assertNotIn(key, snap.context)
            self.assertNotIn(key, wire)
        self.assertNotIn("clock_decision", snap.context)

    def test_authority_digest_changes_with_every_local_value_and_with_scope(self):
        snap = cm.build_context(inputs_from(loader.ds10("s62_context")), D)
        am = loader.ds10("s62_authority_metadata")
        base = dict(request_id=am["request_id"], store_instance_id=am["store_instance_id"], lineage_id=am["lineage_id"],
                    domain_id=am["domain_id"], route_id=am["route_id"], recipient=am["recipient"],
                    policy_revision=am["policy_revision"], prompt_template_version=am["prompt_template_version"])
        ref = cm.authority_binding_digest(cm.LocalAuthority(**base), snap, D)
        for k in base:
            changed = dict(base, **{k: "other" if base[k] != "other" else "x"})
            self.assertNotEqual(cm.authority_binding_digest(cm.LocalAuthority(**changed), snap, D), ref, k)
        snap2 = cm.build_context(inputs_from(loader.ds10("s62_context"),
                                             clock=cm.CaptureClockProfile(None, cm.CLOCK_UNKNOWN)), D)
        self.assertNotEqual(cm.authority_binding_digest(cm.LocalAuthority(**base), snap2, D), ref)


class SourceTextTest(unittest.TestCase):
    def _text(self, text):
        spec = loader.ds10("s62_context")
        return cm.build_context(inputs_from(spec, source_text=text), D)

    def test_text_is_preserved_byte_exactly_without_normalization(self):
        text = "é     line1\r\nline2\rline3µ μ Ａ \U0001F600"
        snap = self._text(text)
        self.assertEqual(snap.context["source"]["text"], text)
        self.assertEqual(snap.context["source"]["text_sha256"], cm.text_sha256(text))
        self.assertNotEqual(cm.text_sha256("µ"), cm.text_sha256("μ"))   # micro sign != Greek mu
        self.assertNotEqual(cm.text_sha256("é"), cm.text_sha256("é"))  # NFC != NFD, no normalization
        self.assertNotEqual(cm.text_sha256("a\r\nb"), cm.text_sha256("a\nb"))

    def test_text_digest_is_over_exact_utf8_bytes(self):
        import hashlib
        self.assertEqual(cm.text_sha256("硅"), "sha256:" + hashlib.sha256("硅".encode("utf-8")).hexdigest())

    def test_20000_scalar_values_accepted_20001_refused(self):
        self._text("a" * 20_000)
        self._text("\U0001F600" * 20_000)  # code points, not UTF-16 units or bytes
        with self.assertRaises(cm.ContextBuildError) as r:
            self._text("a" * 20_001)
        self.assertEqual(r.exception.reason, "source_text_too_long")

    def test_unencodable_or_non_string_text_is_refused(self):
        for bad, reason in (("a\ud800b", "source_text_unencodable"), (b"bytes", "source_text_invalid"), (None, "source_text_invalid")):
            with self.assertRaises(cm.ContextBuildError) as r:
                self._text(bad)
            self.assertEqual(r.exception.reason, reason)


class CandidateTest(unittest.TestCase):
    def _build(self, cands):
        return cm.build_context(inputs_from(loader.ds10("s62_context"), candidates=cands), D)

    def test_order_is_preserved_and_multiple_revisions_of_one_object_are_kept(self):
        c = loader.ds10("p13_context")["candidates"]
        snap = cm.build_context(inputs_from(loader.ds10("p13_context"), candidates=list(reversed(c))), D)
        self.assertEqual([x["revision"] for x in snap.context["candidates"]], [3, 2])

    def test_snapshot_limit_is_100(self):
        base = loader.ds10("s62_context")["candidates"][0]
        many = [dict(base, object_id=f"ins_{i}") for i in range(100)]
        self.assertEqual(len(self._build(many).context["candidates"]), 100)
        with self.assertRaises(cm.ContextBuildError) as r:
            self._build(many + [dict(base, object_id="ins_100")])
        self.assertEqual(r.exception.reason, "candidate_snapshot_too_large")

    def test_candidate_defects_are_refused_before_anything_is_disclosed(self):
        base = loader.ds10("s62_context")["candidates"][0]
        cases = {
            "candidate_pair_duplicate": [base, copy.deepcopy(base)],
            "candidate_shape": [dict(base, extra=1)],
            "candidate_identity": [dict(base, revision=0)],
            "candidate_type_not_in_catalog": [dict(base, type="spaceship")],
            "candidate_text_fields": [dict(base, aliases="x")],
        }
        for reason, cands in cases.items():
            with self.subTest(reason=reason):
                with self.assertRaises(cm.ContextBuildError) as r:
                    self._build(cands)
                self.assertEqual(r.exception.reason, reason)
        for rev in (True, "1", 1.0, -3):
            with self.assertRaises(cm.ContextBuildError):
                self._build([dict(base, revision=rev)])

    def test_builder_requires_the_shared_digest_port(self):
        with self.assertRaises(cm.ContextBuildError):
            cm.build_context(inputs_from(loader.ds10("s62_context")), None)  # type: ignore[arg-type]
        self.assertTrue(isinstance(D, DigestPort))


class CaptureClockTrustTest(unittest.TestCase):
    """DC-01 / CK-2: only a trusted capture-time profile may populate ctx:source.captured_at."""

    REF = "ctx:source.captured_at"
    GOOD = "2026-12-11T09:30:00+09:00"

    def _snap(self, value, trust):
        return cm.build_context(inputs_from(loader.ds10("s62_context"), clock=cm.CaptureClockProfile(value, trust)), D)

    def test_trusted_profile_populates_both_places_with_an_instant_entry(self):
        s = self._snap(self.GOOD, cm.CLOCK_TRUSTED)
        self.assertTrue(s.clock_decision.trusted)
        self.assertEqual(s.context["source"]["captured_at"], self.GOOD)
        self.assertEqual(s.context["trusted_context"], {self.REF: {"type": "instant", "value": self.GOOD}})

    def test_suspect_unknown_and_user_stated_clocks_are_never_promoted(self):
        for trust, value, reason in ((cm.CLOCK_SUSPECT, self.GOOD, "suspect_clock"), (cm.CLOCK_UNKNOWN, self.GOOD, "unknown_clock"),
                                     (cm.CLOCK_USER_STATED, self.GOOD, "user_stated_time"), (cm.CLOCK_UNKNOWN, None, "unknown_clock")):
            with self.subTest(trust=trust, value=value):
                s = self._snap(value, trust)
                self.assertFalse(s.clock_decision.trusted)
                self.assertEqual(s.clock_decision.reason, reason)
                self.assertEqual(s.context["trusted_context"], {})
                self.assertNotIn("captured_at", s.context["source"])
                self.assertNotIn("source.captured_at", s.disclosure_scope)
                self.assertEqual(cm.check_context_shape(s.context), [])

    def test_trusted_label_without_a_usable_instant_is_not_trusted(self):
        cases = ((None, "missing_value"), ("", "missing_value"), ("2026-12-11T09:30:00", "no_explicit_offset"),
                 ("2026-12-11", "unparseable"), ("2026-12-11 09:30:00+09:00", "unparseable"),
                 ("yesterday", "unparseable"), ("2026-13-45T09:30:00+09:00", "calendar_invalid"),
                 ("20261211T093000+0900", "unparseable"), (1733877000, "missing_value"))
        for value, reason in cases:
            with self.subTest(value=value):
                s = self._snap(value, cm.CLOCK_TRUSTED)
                self.assertFalse(s.clock_decision.trusted)
                self.assertEqual(s.clock_decision.reason, reason)
                self.assertEqual(s.context["trusted_context"], {})

    def test_no_offset_is_invented_and_the_value_is_not_rewritten(self):
        for value in ("2026-12-11T00:30:00Z", "2026-12-11T09:30:00.123456+09:00", "2026-12-11T09:30:00-05:00"):
            s = self._snap(value, cm.CLOCK_TRUSTED)
            self.assertEqual(s.context["source"]["captured_at"], value)   # verbatim, no normalization to UTC

    def test_unknown_trust_class_is_refused(self):
        with self.assertRaises(cm.ContextBuildError):
            self._snap(self.GOOD, "mostly_trusted")

    def test_no_new_wire_time_kind_is_created(self):
        s = self._snap(self.GOOD, cm.CLOCK_TRUSTED)
        self.assertEqual({e["type"] for e in s.context["trusted_context"].values()}, {"instant"})
        for e in s.context["trusted_context"].values():
            self.assertEqual(set(e), {"type", "value"})

    def test_scientific_event_time_is_separate_from_capture_time(self):
        """The builder takes no event-time input and never derives one from the capture clock."""
        s = self._snap(self.GOOD, cm.CLOCK_TRUSTED)
        self.assertNotIn("occurred", json.dumps(s.context["trusted_context"]))
        self.assertEqual(set(s.context["source"]), {"source_id", "revision", "captured_at", "text", "text_sha256"})

    def test_untrusted_clock_changes_context_and_authority_digests_visibly(self):
        a = self._snap(self.GOOD, cm.CLOCK_TRUSTED)
        b = self._snap(self.GOOD, cm.CLOCK_SUSPECT)
        self.assertNotEqual(a.context_digest, b.context_digest)
        self.assertEqual(len(a.disclosure_scope) - len(b.disclosure_scope), 1)  # shrinks, never silently grows
        self.assertTrue(set(b.disclosure_scope) < set(a.disclosure_scope))

    def test_validator_rejects_a_context_whose_captured_at_is_not_in_trusted_context(self):
        ctx = loader.ds10("s62_context")
        del ctx["trusted_context"]["ctx:source.captured_at"]
        self.assertIn("captured_at_without_matching_trusted_context", cm.check_context_shape(ctx))
        ctx = loader.ds10("s62_context")
        del ctx["source"]["captured_at"]
        self.assertIn("trusted_captured_at_without_source_field", cm.check_context_shape(ctx))
        from prims.ai import pipeline
        from prims.ai.envelope import LocalState
        out = pipeline.validate_parsed(builders.s25_proposal(), ctx, LocalState(), builders.shared())
        self.assertEqual(out.kind, "context_invalid")  # a finite diagnostic, never an uncaught exception
        self.assertIn("trusted_captured_at_without_source_field", out.context_problems)


if __name__ == "__main__":
    unittest.main()
