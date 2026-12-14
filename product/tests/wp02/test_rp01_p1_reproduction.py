"""R1-I02-A02-RP01: reproduction and closure of the four P1 findings of review R1-I02-R01.

Expected results here are derived from the accepted DS-10 text (cited per test), not from the
repaired implementation. The module is written against the public pure API only
(``pipeline.validate_parsed`` / ``context.build_context``), so the same file runs unchanged
against the reviewed candidate a9693b6 (where the P1 cases fail) and against the repaired code
(where they pass). Positive controls pass in both.

Fixtures are the verbatim DS-10 section 2.5 / 2.8 examples plus deterministic mutations of them.
The shared validator is the labeled test double (not the WP01 engine).
"""

from __future__ import annotations

import copy
import unittest

from prims.ai import codes
from prims.ai import context as cm
from wp02_support import builders as B


def second_group(p: dict, key: str = "g1b") -> dict:
    """Append an independent copy of g1 (temp ids and label changed so it is not an advisory duplicate)."""
    g = copy.deepcopy(p["groups"][0])
    g["group_key"] = key
    g["summary"] = "second independent group"
    for op in g["operations"]:
        if op["op"] == "create_object":
            op["label"] = "second measurement"
            old, op["temp_id"] = op["temp_id"], "tmp_measure_b"
    for op in g["operations"]:
        for end in ("subject", "object"):
            if op["op"] == "add_relation" and op[end] == {"temp_id": old}:
                op[end] = {"temp_id": "tmp_measure_b"}
    p["groups"].append(g)
    return g


def two_valid_groups() -> dict:
    p = B.g1_only()
    second_group(p)
    out = B.run(p)
    assert [g.status for g in out.groups] == ["valid", "valid"], out.outward()
    return p


def statuses(out):
    return [g.status for g in out.groups]


def finding(out, gi):
    return out.groups[gi].primary


# ---------------------------------------------------------------------------------------------
class P101GroupLocalAnchorAndContainers(unittest.TestCase):
    """DS-10 §2.4 (missing anchor blocks the group), §4.1 mixed groups, §4.2 fault table."""

    def test_absent_create_object_anchor_blocks_only_its_group(self):
        p = two_valid_groups()
        del p["groups"][1]["operations"][0]["anchor"]
        out = B.run(p)
        self.assertEqual(out.kind, "reviewable")
        self.assertEqual(statuses(out), ["valid", "blocked"])
        f = finding(out, 1)
        self.assertEqual((f.code, f.path), (codes.GROUP_ANCHOR, "operations[0].anchor"))

    def test_absent_relation_anchor_blocks_only_its_group(self):
        p = two_valid_groups()
        del p["groups"][0]["operations"][1]["anchor"]
        out = B.run(p)
        self.assertEqual((out.kind, statuses(out)), ("reviewable", ["blocked", "valid"]))
        self.assertEqual(finding(out, 0).code, codes.GROUP_ANCHOR)

    def test_every_group_missing_an_anchor_is_held_not_rejected(self):
        p = two_valid_groups()
        for g in p["groups"]:
            del g["operations"][0]["anchor"]
        out = B.run(p)
        self.assertEqual(out.kind, "held")
        self.assertEqual(out.envelope_finding.code, codes.NO_REVIEWABLE_GROUP)
        self.assertEqual(statuses(out), ["blocked", "blocked"])

    def test_invalid_containers_are_group_local_semantic_faults(self):
        cases = {
            "attributes_not_object": lambda op: op.update(attributes=["occurred"]),
            "field_evidence_not_object": lambda op: op.update(field_evidence="evidence"),
            "label_not_text": lambda op: op.update(label=7),
            "temp_id_not_text": lambda op: op.update(temp_id=7),
            "unknowns_not_list": lambda op: op.update(unknowns="plan_ref"),
        }
        for name, fn in cases.items():
            with self.subTest(case=name):
                p = two_valid_groups()
                fn(p["groups"][1]["operations"][0])
                out = B.run(p)
                self.assertEqual((out.kind, statuses(out)), ("reviewable", ["valid", "blocked"]))
                self.assertEqual(finding(out, 1).code, codes.GROUP_SEMANTIC)

    def test_invalid_relation_containers_are_group_local_semantic_faults(self):
        cases = {
            "qualifiers_not_object": lambda op: op.update(qualifiers="stated"),
            "field_evidence_not_object": lambda op: op.update(field_evidence=[]),
            "subject_not_object": lambda op: op.update(subject="tmp_measure_b"),
            "object_not_object": lambda op: op.update(object=None),
            "rel_type_not_text": lambda op: op.update(rel_type=5),
        }
        for name, fn in cases.items():
            with self.subTest(case=name):
                p = two_valid_groups()
                fn(p["groups"][1]["operations"][1])
                out = B.run(p)
                self.assertEqual((out.kind, statuses(out)), ("reviewable", ["valid", "blocked"]))
                self.assertEqual(finding(out, 1).code, codes.GROUP_SEMANTIC)

    # genuine envelope-wide contract failures must still reject everything (no downgrade)
    def test_unknown_operation_key_still_rejects_the_envelope(self):
        p = two_valid_groups()
        p["groups"][1]["operations"][0]["note"] = "x"
        out = B.run(p)
        self.assertEqual((out.kind, out.envelope_finding.code), ("rejected", codes.RESP_SCHEMA))
        self.assertEqual(out.groups, ())

    def test_missing_non_anchor_wire_key_still_rejects_the_envelope(self):
        for key in ("attributes", "field_evidence", "label", "type", "temp_id"):
            with self.subTest(key=key):
                p = two_valid_groups()
                del p["groups"][1]["operations"][0][key]
                out = B.run(p)
                self.assertEqual((out.kind, out.envelope_finding.code), ("rejected", codes.RESP_SCHEMA))

    def test_unknown_operation_name_duplicate_group_key_depends_on_still_reject(self):
        p = two_valid_groups()
        p["groups"][1]["operations"][0]["op"] = "revise_field"
        self.assertEqual(B.run(p).envelope_finding.code, codes.RESP_SCHEMA)
        p = two_valid_groups()
        p["groups"][1]["group_key"] = p["groups"][0]["group_key"]
        self.assertEqual(B.run(p).envelope_finding.code, codes.RESP_SCHEMA)
        p = two_valid_groups()
        p["groups"][1]["operations"][1]["depends_on"] = ["x"]
        self.assertEqual(B.run(p).envelope_finding.code, codes.RESP_SCHEMA)

    def test_positive_control_two_valid_groups(self):
        out = B.run(two_valid_groups())
        self.assertEqual((out.kind, statuses(out)), ("reviewable", ["valid", "valid"]))


# ---------------------------------------------------------------------------------------------
class P102ExactProvenance(unittest.TestCase):
    """DS-10 §2.3.1: field_evidence keyed by the asserted field path; every present anchor and
    TrustedContextRef is validated; trusted-context exact match applies to every use."""

    def _ev(self, p, key):
        return B.g1_op(p, 0)["field_evidence"][key]

    def test_invented_descendant_of_an_asserted_scalar_is_not_evidence_for_it(self):
        p = B.g1_only()
        ev = B.g1_op(p, 0)["field_evidence"]
        ev["attributes.attempt_count.invented"] = ev.pop("attributes.attempt_count")
        out = B.run(p)
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertEqual(finding(out, 0).code, codes.GROUP_SEMANTIC)

    def test_an_extra_invented_descendant_next_to_real_evidence_is_refused(self):
        p = B.g1_only()
        ev = B.g1_op(p, 0)["field_evidence"]
        ev["attributes.observation.anything"] = copy.deepcopy(ev["attributes.observation"])
        self.assertEqual(B.run(p).groups[0].status, "blocked")

    def test_derived_basis_still_validates_a_present_anchor(self):
        p = B.g1_only()
        e = self._ev(p, "attributes.attempt_count")
        e.update(basis="derived", derivation="counted from the sentence")
        e["anchor"] = {"start": 0, "end": 2, "quote": "不存在"}  # fabricated
        out = B.run(p)
        self.assertEqual(finding(out, 0).code, codes.GROUP_ANCHOR)

    def test_unknown_basis_still_validates_a_present_anchor(self):
        p = B.g1_only()
        e = self._ev(p, "attributes.observation")
        e["anchor"] = {"start": 0, "end": 2, "quote": "不存在"}
        self.assertEqual(finding(B.run(p), 0).code, codes.GROUP_ANCHOR)

    def test_derived_basis_still_validates_a_present_trusted_context_reference(self):
        p = B.g1_only()
        e = self._ev(p, "attributes.attempt_count")
        e.update(basis="derived", derivation="counted from the sentence")
        e.pop("anchor")
        e["context_ref"] = {"context_ref": "ctx:invented", "value": "x"}
        out = B.run(p)
        self.assertEqual(finding(out, 0).code, codes.GROUP_TRUSTED_CONTEXT)

    def test_unknown_basis_still_validates_a_present_trusted_context_reference(self):
        p = B.g1_only()
        self._ev(p, "attributes.observation")["context_ref"] = {"context_ref": "ctx:source.captured_at", "value": "wrong"}
        self.assertEqual(finding(B.run(p), 0).code, codes.GROUP_TRUSTED_CONTEXT)

    def test_positive_control_valid_derived_entry_with_exact_trusted_reference(self):
        p = B.g1_only()
        ctx = B.s25_context()
        value = ctx["trusted_context"]["ctx:source.captured_at"]["value"]
        e = self._ev(p, "attributes.attempt_count")
        e.update(basis="derived", derivation="counted from the sentence")
        e.pop("anchor")
        e["context_ref"] = {"context_ref": "ctx:source.captured_at", "value": value}
        self.assertEqual(B.run(p, ctx).groups[0].status, "valid")

    def test_positive_control_assertion_only_fixtures_stay_valid(self):
        out = B.run(B.s25_proposal())
        self.assertEqual(out.groups[0].status, "valid")  # §2.5 g1: role/evidence_status under $assertion only
        snap = B.cf01_context()
        out = B.run(B.cf01_proposal(snap), snap.context, sh=B.cf01_shared())
        self.assertEqual(out.groups[0].status, "valid")  # §2.8 incl. effective_scope.start/.end evidence


# ---------------------------------------------------------------------------------------------
class P103PendingAndSlots(unittest.TestCase):
    """DS-10 §2.3.1: pending only for a declared unresolved/pending participant; edge-or-unknown
    slots are exactly one; optional calibration may be absent or explicitly unresolved."""

    def test_relabeling_a_resolved_relation_pending_and_removing_evidence_is_refused(self):
        p = B.g1_only()
        op = B.g1_op(p, 1)
        op["qualifiers"]["evidence_status"] = "pending"
        del op["field_evidence"]["$assertion"]
        out = B.run(p)
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertEqual(finding(out, 0).code, codes.GROUP_SEMANTIC)

    def test_relabeling_with_retained_explicit_evidence_is_still_refused(self):
        """Both endpoints are exact pins/created objects with an explicit source statement: that
        is a stated relation, not an unresolved participant."""
        p = B.g1_only()
        B.g1_op(p, 1)["qualifiers"]["evidence_status"] = "pending"
        self.assertEqual(B.run(p).groups[0].status, "blocked")

    def test_known_and_unknown_assertions_for_one_optional_slot_are_contradictory(self):
        profile = B.loader.profile("cf02_reconstructed_catalog")
        cands = copy.deepcopy(B.CF01_CANDIDATES) + [
            {"object_id": "cal_syn_1", "revision": 1, "type": "calibration", "label": "cal", "aliases": []}]
        snap = cm.build_context(cm.ContextInputs(
            "req_cf01", "dom_synthetic_personal", profile, "src_cf01", 1, B.loader.CF01_SOURCE_TEXT,
            cm.CaptureClockProfile("2026-01-05T13:00:00+09:00", cm.CLOCK_TRUSTED), cands), B.DIGEST)
        p = B.cf01_proposal(snap)
        ops = p["groups"][0]["operations"]
        b1 = next(o for o in ops if o.get("temp_id") == "tmp_b1")
        b1["unknowns"] = [{"slot": "calibration_refs", "reason": "calibration mentioned but not identified"}]
        b1["field_evidence"]["unknowns.calibration_refs"] = {
            "basis": "unknown", "reason": "not stated", "certainty": "unknown", "epistemic_status": "unknown"}
        edge = copy.deepcopy(next(o for o in ops if o.get("rel_type") == "binding_uses_configuration"
                                  and o["subject"] == {"temp_id": "tmp_b1"}))
        edge.update(rel_type="binding_uses_calibration", object={"existing_id": "cal_syn_1", "expected_revision": 1})
        ops.append(edge)
        # control: the same edge alone (no unknowns entry) is valid
        q = B.cf01_proposal(snap)
        q["groups"][0]["operations"].append(copy.deepcopy(edge))
        self.assertEqual(B.run(q, snap.context, sh=B.cf01_shared()).groups[0].status, "valid")
        out = B.run(p, snap.context, sh=B.cf01_shared())
        self.assertEqual(out.groups[0].status, "blocked")
        self.assertEqual(finding(out, 0).code, codes.GROUP_SEMANTIC)

    def test_positive_controls_optional_calibration_absent_or_explicitly_unresolved(self):
        snap = B.cf01_context()
        sh = B.cf01_shared()
        p = B.cf01_proposal(snap)
        self.assertEqual(B.run(p, snap.context, sh=sh).groups[0].status, "valid")  # absent
        ops = p["groups"][0]["operations"]
        b1 = next(o for o in ops if o.get("temp_id") == "tmp_b1")
        b1["unknowns"] = [{"slot": "calibration_refs", "reason": "calibration mentioned but not identified"}]
        b1["field_evidence"]["unknowns.calibration_refs"] = {
            "basis": "unknown", "reason": "not stated", "certainty": "unknown", "epistemic_status": "unknown"}
        self.assertEqual(B.run(p, snap.context, sh=sh).groups[0].status, "valid")  # explicit unknown


# ---------------------------------------------------------------------------------------------
class P104TrustedClockValidity(unittest.TestCase):
    """DS-10 §6.2 / DC-01 / CK-2: a trusted capture reference must be a usable instant with an
    explicit, usable offset; the unknown-local-offset convention is not a trusted local time."""

    def _decide(self, value, trust=cm.CLOCK_TRUSTED):
        return cm.decide_clock(cm.CaptureClockProfile(value, trust))

    def test_accepted_positive_instants_keep_their_exact_literal(self):
        for v in ("2026-01-05T13:00:00+09:00", "2026-01-05T04:00:00Z", "2026-01-05T13:00:00-05:00",
                  "2026-01-05T13:00:00+05:30", "2026-01-05T13:00:00.123456789+05:30",
                  "2026-01-05T13:00:00+14:00", "2026-01-05T13:00:00-12:00", "2026-01-05T13:00:00+00:00",
                  "2024-02-29T23:59:59Z"):
            with self.subTest(value=v):
                self.assertTrue(self._decide(v).trusted)
                snap = B.cf01_context(cm.CaptureClockProfile(v, cm.CLOCK_TRUSTED))
                self.assertEqual(snap.context["source"]["captured_at"], v)
                self.assertEqual(snap.context["trusted_context"]["ctx:source.captured_at"]["value"], v)

    def test_unusable_or_unknown_offsets_cannot_establish_a_trusted_reference(self):
        for v in ("2026-01-05T13:00:00-00:00",   # RFC 3339 4.3: local offset unknown
                  "2026-01-05T13:00:00+23:59",   # no such civil offset
                  "2026-01-05T13:00:00+09:60",   # minutes out of range
                  "2026-01-05T13:00:00+15:00",
                  "2026-01-05T13:00:00-12:30",
                  "2026-01-05T13:00:00+99:99"):
            with self.subTest(value=v):
                self.assertFalse(self._decide(v).trusted)
                snap = B.cf01_context(cm.CaptureClockProfile(v, cm.CLOCK_TRUSTED))
                self.assertNotIn("captured_at", snap.context["source"])
                self.assertEqual(snap.context["trusted_context"], {})

    def test_invalid_calendar_and_time_components_are_not_trusted(self):
        for v in ("2026-02-30T13:00:00Z", "2025-02-29T00:00:00Z", "2026-13-01T00:00:00Z",
                  "2026-01-05T24:00:00Z", "2026-01-05T13:60:00Z", "2026-01-05T13:00:60Z",
                  "0000-01-01T00:00:00Z", "2026-01-05T13:00:00", "2026-01-05", "", "now"):
            with self.subTest(value=v):
                self.assertFalse(self._decide(v).trusted)

    def test_untrusted_profile_classes_are_never_promoted(self):
        for trust in (cm.CLOCK_SUSPECT, cm.CLOCK_UNKNOWN, cm.CLOCK_USER_STATED):
            self.assertFalse(self._decide("2026-01-05T13:00:00+09:00", trust).trusted)


if __name__ == "__main__":
    unittest.main()
