"""R1-I02-A02-RP02: reproduction and closure of the three residual categories of review R1-I02-R02.

Residuals (from the repair authorization): (A) P1-03 / I-11 pending participant, (B) context
candidate shape and requested digest verification, (C) parse stage reported for a decoded
response rejected by the group-count limit.

The module uses only the public pure API and constructor signatures that already exist in the
reviewed candidate 80d9889, so the same file runs unchanged against that candidate (where the
residual cases fail) and against the repaired code (where they pass). Expected results come
from DS-10 section 2.3.1 and the Owner-approved interpretation I-11, not from implementation
output. The shared validator is the labeled test double (not the WP01 engine).
"""

from __future__ import annotations

import copy
import json
import unittest

from prims.ai import codes
from prims.ai import context as cm
from prims.ai import pipeline
from prims.ai.envelope import LocalState
from prims.ai.wire import RawResponse
from wp02_support import builders as B
from wp02_support.doubles import DoubleCatalogValidator, DoubleDigest

from test_rp01_p1_reproduction import second_group

D = DoubleDigest()
PENDING_POSITION = {"measured_specimen.object"}
UNKNOWN_ASSERTION = {"basis": "unknown", "reason": "specimen not identifiable", "certainty": "unknown",
                     "epistemic_status": "unknown"}


def details(out, gi=0):
    return [f.detail for f in out.groups[gi].findings]


def pending_group(placeholder_attrs: dict):
    """measurement_event -(pending)-> group-local specimen placeholder with the given attributes.

    Every attribute carries unknown-basis evidence so that evidence completeness is not what
    decides the outcome; only the participant declaration differs between cases.
    """
    p = B.g1_only()
    ops = p["groups"][0]["operations"]
    ev = {f"attributes.{k}": copy.deepcopy(UNKNOWN_ASSERTION) for k in placeholder_attrs}
    ops.insert(1, {
        "op": "create_object", "temp_id": "tmp_specimen", "type": "specimen", "label": "specimen placeholder",
        "attributes": placeholder_attrs, "field_evidence": ev, "anchor": copy.deepcopy(ops[0]["anchor"]),
    })
    rel = ops[2]
    rel["object"] = {"temp_id": "tmp_specimen"}
    rel["qualifiers"]["evidence_status"] = "pending"
    rel["field_evidence"]["$assertion"] = copy.deepcopy(UNKNOWN_ASSERTION)
    return p


def unknown_value(reason="not stated"):
    return {"unknown": True, "reason": reason}


# ---------------------------------------------------------------------------------------------
class ResidualA_PendingParticipant(unittest.TestCase):
    """DS-10 2.3.1: ``pending`` is used only for a declared unresolved/pending participant, never as
    a silent substitute. I-11: it needs catalog permission for that endpoint, a valid participant
    reference, an explicit unresolved declaration about the participant itself, and evidence; a temp
    ID, an unrelated unknown attribute or relation-level unknown evidence alone is insufficient."""

    def _blocked(self, p, sh):
        out = B.run(p, sh=sh)
        self.assertEqual(out.groups[0].status, "blocked", out.outward())
        self.assertIn("pending_without_declared_unresolved_participant", details(out))

    def test_temp_id_plus_relation_level_unknown_evidence_and_permission_is_not_a_declaration(self):
        self._blocked(pending_group({"note": "specimen not identified in source"}), DoubleCatalogValidator(pending=PENDING_POSITION))
        # the placeholder created without any attribute at all
        p = pending_group({})
        self._blocked(p, DoubleCatalogValidator(pending=PENDING_POSITION))

    def test_an_unrelated_unknown_attribute_is_not_a_declaration_about_the_participant(self):
        self._blocked(pending_group({"note": unknown_value()}), DoubleCatalogValidator(pending=PENDING_POSITION))

    def test_the_declaration_must_belong_to_the_endpoint_that_the_catalog_permits(self):
        # the permitted position is .object; make the *subject* the placeholder instead
        p = pending_group({"note": "x"})
        ops = p["groups"][0]["operations"]
        rel = ops[2]
        rel["subject"], rel["object"] = rel["object"], rel["subject"]
        out = B.run(p, sh=DoubleCatalogValidator(pending=PENDING_POSITION))
        self.assertEqual(out.groups[0].status, "blocked")

    def test_a_valid_sibling_group_is_preserved_while_the_bare_pending_group_is_blocked(self):
        p = pending_group({"note": "x"})
        q = B.g1_only()   # an independent, non-pending sibling group
        second_group(q)
        p["groups"].append(q["groups"][1])
        out = B.run(p, sh=DoubleCatalogValidator(pending=PENDING_POSITION))
        self.assertEqual([g.status for g in out.groups], ["blocked", "valid"])
        self.assertEqual(out.kind, "reviewable")


# ---------------------------------------------------------------------------------------------
def malformed_label_context():
    ctx = B.s25_context()
    ctx["candidates"][0]["label"] = 7
    return ctx


def malformed_aliases_context():
    ctx = B.s25_context()
    ctx["candidates"][0]["aliases"] = "not-a-list"
    return ctx


class ResidualB_ContextShapeAndDigest(unittest.TestCase):
    def _out(self, ctx, **kw):
        return pipeline.validate_parsed(B.s25_proposal(), ctx, LocalState(), B.shared(), **kw)

    def test_candidate_label_and_aliases_types_are_validated_even_when_a_digest_matches(self):
        for name, make in (("label", malformed_label_context), ("aliases", malformed_aliases_context)):
            with self.subTest(field=name):
                ctx = make()
                matching = D.digest(cm.CONTEXT_DOMAIN, ctx)       # the digest of the malformed context itself
                out = self._out(ctx, digest=D, expected_context_digest=matching)
                self.assertEqual(out.kind, "context_invalid", out.outward())
                self.assertTrue(out.context_problems)

    def test_candidate_label_and_aliases_types_are_validated_without_any_digest(self):
        for make in (malformed_label_context, malformed_aliases_context):
            self.assertEqual(self._out(make()).kind, "context_invalid")

    def test_alias_items_must_be_text(self):
        ctx = B.s25_context()
        ctx["candidates"][0]["aliases"] = ["ok", 3]
        self.assertEqual(self._out(ctx).kind, "context_invalid")

    def test_requested_digest_verification_cannot_silently_succeed_without_the_digest_port(self):
        ctx = B.s25_context()
        want = D.digest(cm.CONTEXT_DOMAIN, ctx)
        out = self._out(ctx, digest=None, expected_context_digest=want)
        self.assertEqual(out.kind, "context_invalid", out.outward())
        self.assertIn("digest_port_unavailable", out.context_problems)

    def test_controls_a_well_formed_context_passes_with_and_without_the_port(self):
        ctx = B.s25_context()
        want = D.digest(cm.CONTEXT_DOMAIN, ctx)
        self.assertEqual(self._out(ctx).kind, "reviewable")
        self.assertEqual(self._out(ctx, digest=D, expected_context_digest=want).kind, "reviewable")


# ---------------------------------------------------------------------------------------------
def encode(p: dict) -> bytes:
    return json.dumps(p, ensure_ascii=False).encode("utf-8")


def too_many_groups() -> dict:
    p = B.g1_only()
    g = p["groups"][0]
    p["groups"] = []
    for i in range(17):  # limit is 16 (DS-10 section 3.3)
        h = copy.deepcopy(g)
        h["group_key"] = f"g{i}"
        p["groups"].append(h)
    return p


class ResidualC_ParseLifecycle(unittest.TestCase):
    def test_a_decoded_response_rejected_by_the_group_count_limit_is_not_a_parse_failure(self):
        out = B.run_bytes(encode(too_many_groups()))
        f = out.envelope_finding
        self.assertEqual((out.kind, f.code), ("rejected", codes.RESP_STRUCTURE))   # response code preserved
        self.assertEqual(f.parse_state, "parsed")
        self.assertEqual(out.outward()["envelope"]["parse_state"], "parsed")

    def test_the_other_decoded_count_limits_report_the_same_stage(self):
        p = B.g1_only()
        p["unresolved"] = [{"mention": f"m{i}", "anchor": copy.deepcopy(p["groups"][0]["operations"][0]["anchor"]),
                            "reason": "r", "candidate_ids": []} for i in range(65)]
        f = B.run_bytes(encode(p)).envelope_finding
        self.assertEqual((f.code, f.parse_state), (codes.RESP_STRUCTURE, "parsed"))

    def test_controls_malformed_json_and_byte_limits_are_parse_failures(self):
        for data in (b"{", b"\xff\xfe", b" " * 70000 + b"{}", json.dumps({"a": list(range(201))}).encode()):
            f = B.run_bytes(data).envelope_finding
            self.assertEqual((f.code, f.parse_state), (codes.RESP_STRUCTURE, "parse_failed"), data[:8])

    def test_controls_never_parsed_requests_stay_never_parsed(self):
        for local in (LocalState(lineage="other"), LocalState(authority="absent_or_inconsistent"),
                      LocalState(request_binding="mismatch")):
            out = B.run_bytes(encode(too_many_groups()), local=local)
            self.assertEqual(out.envelope_finding.parse_state, "never_parsed")


if __name__ == "__main__":
    unittest.main()
