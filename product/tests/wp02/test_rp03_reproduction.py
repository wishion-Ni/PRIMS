"""R1-I02-A02-RP03: reproduction of the two R1-I02-R03 residuals (RD-01 identity, DigestPort).

Only the public pure API and constructor signatures that already exist in the reviewed candidate
a7a54b0 are used, so this file runs unchanged against that candidate (the residual cases fail
there) and against the repaired code (they pass). Expected results come from the Owner-approved
RD01-I01..I08 and DG-I01..I03 in the claim, not from implementation output.

The R03 source is reproduced verbatim: "Specimen S1 was measured. Material was not determined."
The shared validator is the labeled test double (not the WP01 engine). To reproduce the rejected
RP02 representation the reviewed candidate needs its provisional identity-attribute declaration, so
``AttributeDerivedProfile`` adds it; the repaired code ignores that method.
"""

from __future__ import annotations

import copy
import unittest

from prims.ai import context as cm
from prims.ai import pipeline
from prims.ai.envelope import LocalState
from wp02_support import builders as B
from wp02_support.doubles import DoubleCatalogValidator, DoubleDigest

D = DoubleDigest()
R03_TEXT = "Specimen S1 was measured. Material was not determined."
KNOWN_TEXT = "Specimen S1 was measured. Material was silicon."


class AttributeDerivedProfile(DoubleCatalogValidator):
    """The RP02 test profile that the Owner rejected: ``specimen.material`` as an identity attribute."""

    def participant_identity_attributes(self, catalog, type_key):
        return ["material"] if type_key == "specimen" else []


def span(text: str, quote: str) -> dict:
    s = text.index(quote)
    return {"start": s, "end": s + len(quote), "quote": quote}


def r03_context(text: str = R03_TEXT, catalog_extra: bool = False) -> dict:
    ctx = B.s25_context()
    ctx["source"]["text"] = text
    ctx["source"]["text_sha256"] = cm.text_sha256(text)
    ctx["candidates"] = []   # no disclosed candidate: S1 is a new record in this source
    if catalog_extra:        # test profile: the catalog declares the optional qualifier (RD-01)
        ctx["catalog"]["relation_types"]["measured_specimen"]["qualifiers"]["unresolved_participant"] = ["subject", "object"]
    return ctx


def r03_proposal(text: str = R03_TEXT, status: str = "stated", material=None, inferred: bool = False) -> dict:
    """measurement event --measured_specimen--> created specimen S1 (identified by label)."""
    measured = span(text, "Specimen S1 was measured.")
    p = B.s25_proposal()
    p["source"]["text_sha256"] = cm.text_sha256(text)
    p["unresolved"] = []
    if material is None:
        material = {"unknown": True, "reason": "Material was not determined."}
        mat_anchor = span(text, "Material was not determined.")
    else:
        mat_anchor = span(text, "Material was silicon.")
    support = ({"basis": "derived", "derivation": "S1 is the specimen of the measured sentence", "certainty": "inferred_interpretation",
                "epistemic_status": "inferred"} if inferred else
               {"basis": "source_anchor", "anchor": copy.deepcopy(measured), "certainty": "explicit_statement",
                "epistemic_status": "reported"})
    p["groups"] = [{
        "group_key": "g1", "summary": "S1 was measured",
        "operations": [
            {"op": "create_object", "temp_id": "tmp_measure", "type": "measurement_event", "label": "measurement of S1",
             "attributes": {"observation": {"unknown": True, "reason": "no observation value stated"}},
             "field_evidence": {"attributes.observation": {"basis": "unknown", "reason": "no observation value stated",
                                                           "certainty": "unknown", "epistemic_status": "unknown"}},
             "anchor": copy.deepcopy(measured)},
            {"op": "create_object", "temp_id": "tmp_s1", "type": "specimen", "label": "S1",
             "attributes": {"material": material},
             "field_evidence": {"attributes.material": {"basis": "source_anchor", "anchor": mat_anchor,
                                                        "certainty": "explicit_statement", "epistemic_status": "reported"}},
             "anchor": span(text, "S1")},
            {"op": "add_relation", "rel_type": "measured_specimen", "subject": {"temp_id": "tmp_measure"},
             "object": {"temp_id": "tmp_s1"}, "qualifiers": {"role": "specimen", "evidence_status": status},
             "field_evidence": {"$assertion": support}, "anchor": copy.deepcopy(measured)},
        ],
    }]
    if status == "pending":
        p["groups"][0]["operations"][2]["field_evidence"]["$assertion"] = {
            "basis": "unknown", "reason": "association not established", "certainty": "unknown", "epistemic_status": "unknown"}
    return p


def run(p, ctx, shared=None):
    return pipeline.validate_parsed(p, ctx, LocalState(), shared or AttributeDerivedProfile())


def details(out, gi=0):
    return [f.detail for f in out.groups[gi].findings]


# ---------------------------------------------------------------------------------------------
class RD01IdentifiedParticipantWithUnknownAttributes(unittest.TestCase):
    """RD01-I01 / I06: object identity, attribute completeness and relation status are independent."""

    def test_identified_specimen_with_unknown_material_may_have_a_stated_association(self):
        out = run(r03_proposal(), r03_context())
        self.assertEqual((out.groups[0].status, details(out)), ("valid", []))

    def test_identified_specimen_with_unknown_material_may_have_an_inferred_association(self):
        out = run(r03_proposal(inferred=True, status="inferred"), r03_context())
        self.assertEqual((out.groups[0].status, details(out)), ("valid", []))

    def test_control_known_material_stated_association_is_valid(self):
        out = run(r03_proposal(KNOWN_TEXT, material="silicon"), r03_context(KNOWN_TEXT))
        self.assertEqual((out.groups[0].status, details(out)), ("valid", []))

    def test_control_pending_on_an_identified_participant_is_blocked(self):
        out = run(r03_proposal(status="pending"), r03_context())
        self.assertEqual(out.groups[0].status, "blocked")


# ---------------------------------------------------------------------------------------------
class _RaisingAccessor:
    @property
    def digest(self):
        raise RuntimeError("SECRET_CANARY_accessor")


class _RaisingCall:
    def digest(self, domain, value):
        raise RuntimeError("SECRET_CANARY_call")


class _FixedPort:
    def __init__(self, value):
        self.value = value

    def digest(self, domain, value):
        return self.value


class DigestPortBoundary(unittest.TestCase):
    def _out(self, ctx, **kw):
        return pipeline.validate_parsed(B.s25_proposal(), ctx, LocalState(), B.shared(), **kw)

    def test_a_raising_digest_accessor_is_a_finite_diagnostic_not_an_exception(self):
        ctx = B.s25_context()
        out = self._out(ctx, digest=_RaisingAccessor())
        self.assertEqual(out.kind, "context_invalid")
        self.assertNotIn("SECRET_CANARY", repr(out.outward()))

    def test_a_raising_digest_invocation_is_a_finite_diagnostic(self):
        out = self._out(B.s25_context(), digest=_RaisingCall())
        self.assertEqual(out.kind, "context_invalid")
        self.assertNotIn("SECRET_CANARY", repr(out.outward()))

    def test_equal_malformed_digest_strings_are_not_a_successful_verification(self):
        for bad in ("x", "sha256:abc", "SHA256:" + "a" * 64, "sha256:" + "A" * 64, "sha256:" + "a" * 63,
                    "sha256:" + "a" * 65, "sha256:" + "g" * 64, " sha256:" + "a" * 64, "sha256:" + "a" * 64 + "\n"):
            with self.subTest(bad=bad):
                ctx = B.s25_context()
                ctx["catalog_digest"] = bad
                out = self._out(ctx, digest=_FixedPort(bad), expected_context_digest=bad)
                self.assertEqual(out.kind, "context_invalid", out.outward())

    def test_control_valid_matching_and_mismatching_digests(self):
        ctx = B.s25_context()
        want = D.digest(cm.CONTEXT_DOMAIN, ctx)
        self.assertEqual(self._out(ctx, digest=D, expected_context_digest=want).kind, "reviewable")
        self.assertEqual(self._out(ctx, digest=D, expected_context_digest="sha256:" + "0" * 64).kind, "context_invalid")

    def test_control_no_verification_requested_is_unchanged(self):
        self.assertEqual(self._out(B.s25_context()).kind, "reviewable")


if __name__ == "__main__":
    unittest.main()
