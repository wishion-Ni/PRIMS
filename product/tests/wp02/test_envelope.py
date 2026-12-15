"""Envelope-scope validation: exact shape, trusted echoes, local gates, limits, group identity.

Covers the envelope portion of V1-N01, N02, N03a, N06, N08, N09, N12, N27.
"""

from __future__ import annotations

import copy
import unittest

from prims.ai import codes, envelope, wire
from prims.ai.envelope import LocalState
from wp02_support import builders, loader


def env_code(out):
    return (out.kind, out.envelope_finding.code if out.envelope_finding else None,
            out.envelope_finding.detail if out.envelope_finding else None)


class ExactShapeTest(unittest.TestCase):
    def test_section25_envelope_is_reviewable_with_one_valid_and_one_blocked_group(self):
        out = builders.run(builders.s25_proposal())
        self.assertEqual(out.kind, "reviewable")
        self.assertEqual([g.status for g in out.groups], ["valid", "blocked"])
        self.assertEqual(out.validated.reviewable_group_indexes, (0,))
        self.assertTrue(out.proposal_may_be_stored)

    def test_missing_top_level_field_each(self):
        for k in ("schema", "request_id", "source", "domain_id", "catalog_version", "groups", "unresolved"):
            with self.subTest(missing=k):
                p = builders.s25_proposal()
                del p[k]
                self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_unknown_top_level_field(self):
        for k in ("extra", "proposal_id", "producer", "base", "context", "interpretation_run_id", "request_attempt_id"):
            with self.subTest(field=k):
                p = builders.s25_proposal()
                p[k] = "x"
                self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_wrong_schema_value(self):
        for v in ("prims.proposal/2", "", None, 1):
            p = builders.s25_proposal()
            p["schema"] = v
            self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_wrong_field_types(self):
        cases = [("request_id", 1), ("domain_id", None), ("catalog_version", []), ("groups", {}),
                 ("unresolved", "x"), ("source", []), ]
        for k, v in cases:
            with self.subTest(field=k):
                p = builders.s25_proposal()
                p[k] = v
                self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_source_object_exact_keys_and_types(self):
        for fn in (lambda s: s.pop("revision"), lambda s: s.update(extra=1), lambda s: s.update(revision=True),
                   lambda s: s.update(revision="1"), lambda s: s.update(source_id=7), lambda s: s.pop("text_sha256"),
                   lambda s: s.update(text="leak")):
            p = builders.s25_proposal()
            fn(p["source"])
            self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_group_exact_keys(self):
        for fn in (lambda g: g.pop("group_key"), lambda g: g.pop("operations"), lambda g: g.pop("summary"),
                   lambda g: g.update(group_id="grp_x"), lambda g: g.update(depends_on=[]), lambda g: g.update(base={})):
            p = builders.s25_proposal()
            fn(p["groups"][0])
            self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_group_key_must_be_non_empty_string(self):
        for v in ("", None, 5):
            p = builders.s25_proposal()
            p["groups"][0]["group_key"] = v
            self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_operation_names_are_exactly_two(self):
        for name in ("revise_field", "delete_object", "attach_source", "resolve_mention", "Create_Object", "", None, 3):
            with self.subTest(op=name):
                p = builders.g1_only()
                builders.g1_op(p, 0)["op"] = name
                self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_operation_key_sets_are_exact(self):
        mutations = [
            (0, lambda o: o.pop("temp_id")), (0, lambda o: o.pop("field_evidence")),
            (0, lambda o: o.pop("attributes")), (0, lambda o: o.update(id="x")), (0, lambda o: o.update(depends_on=[])),
            (1, lambda o: o.pop("subject")), (1, lambda o: o.pop("qualifiers")), (1, lambda o: o.update(unknowns=[])),
            (1, lambda o: o.update(temp_id="t")), (1, lambda o: o.pop("rel_type")),
        ]
        for i, fn in mutations:
            p = builders.g1_only()
            fn(builders.g1_op(p, i))
            self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_absent_anchor_is_not_an_envelope_key_fault(self):
        """DS-10 2.4: a missing anchor blocks the owning group (GROUP_ANCHOR); it never rejects the envelope."""
        for i in (0, 1):
            p = builders.g1_only()
            del builders.g1_op(p, i)["anchor"]
            out = builders.run(p)
            self.assertEqual(env_code(out)[:2], ("held", codes.NO_REVIEWABLE_GROUP))
            self.assertEqual(out.groups[0].primary.code, codes.GROUP_ANCHOR)

    def test_operation_field_types_are_group_local_content_faults(self):
        """Value types of operation containers block the owning group (I-05), not the envelope."""
        mutations = [(0, "temp_id", 1), (0, "type", None), (0, "label", 5), (0, "attributes", []),
                     (0, "field_evidence", []), (0, "unknowns", {}), (1, "rel_type", 1), (1, "subject", "tmp"),
                     (1, "object", []), (1, "qualifiers", []), (1, "field_evidence", None)]
        for i, k, v in mutations:
            with self.subTest(op=i, field=k):
                p = builders.g1_only()
                builders.g1_op(p, i)[k] = v
                out = builders.run(p)
                self.assertEqual(env_code(out)[:2], ("held", codes.NO_REVIEWABLE_GROUP))
                self.assertEqual(out.groups[0].primary.code, codes.GROUP_SEMANTIC)

    def test_depends_on_anywhere_is_an_envelope_reject(self):
        """V1-N02 (dependency half): no ``depends_on`` at any level."""
        p = builders.s25_proposal()
        p["groups"][0]["operations"][1]["qualifiers"]["depends_on"] = "g2"
        self.assertEqual(env_code(builders.run(p)), ("rejected", codes.RESP_SCHEMA, "dependency_field"))
        p = builders.s25_proposal()
        p["groups"][1]["operations"][0]["attributes"]["depends_on"] = {"x": 1}
        self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SCHEMA))

    def test_duplicate_group_key_rejects_the_envelope(self):
        """V1-N01 (response half)."""
        p = builders.s25_proposal()
        p["groups"][1]["group_key"] = "g1"
        self.assertEqual(env_code(builders.run(p)), ("rejected", codes.RESP_SCHEMA, "duplicate_group_key"))


class EchoBindingTest(unittest.TestCase):
    """V1-N06 (pure portion): echoed fields are comparisons against trusted rows."""

    def test_wrong_request_id_is_held_req_binding(self):
        p = builders.s25_proposal()
        p["request_id"] = "req_other"
        self.assertEqual(env_code(builders.run(p))[:2], ("held", codes.REQ_BINDING))

    def test_wrong_source_id_or_revision_is_held_req_source(self):
        for fn in (lambda s: s.update(source_id="src_other"), lambda s: s.update(revision=2)):
            p = builders.s25_proposal()
            fn(p["source"])
            self.assertEqual(env_code(builders.run(p))[:2], ("held", codes.REQ_SOURCE))

    def test_source_hash_mismatch_is_rejected_integrity(self):
        p = builders.s25_proposal()
        p["source"]["text_sha256"] = "sha256:" + "0" * 64
        self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_SOURCE_INTEGRITY))

    def test_stale_catalog_is_held(self):
        p = builders.s25_proposal()
        p["catalog_version"] = "prims.catalog/0"
        self.assertEqual(env_code(builders.run(p))[:2], ("held", codes.REQ_CONTEXT_STALE))
        p = builders.s25_proposal()
        self.assertEqual(env_code(builders.run(p, local=LocalState(context_current=False)))[:2],
                         ("held", codes.REQ_CONTEXT_STALE))

    def test_wrong_domain_is_rejected(self):
        p = builders.s25_proposal()
        p["domain_id"] = "dom_other"
        self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_DOMAIN))

    def test_no_proposal_is_stored_for_any_binding_fault(self):
        for fn in (lambda p: p.update(request_id="x"), lambda p: p["source"].update(revision=9),
                   lambda p: p.update(domain_id="x"), lambda p: p.update(catalog_version="x")):
            p = builders.s25_proposal()
            fn(p)
            out = builders.run(p)
            self.assertFalse(out.proposal_may_be_stored)
            self.assertIsNone(out.validated)

    def test_simultaneous_faults_use_the_documented_deterministic_order(self):
        """DS-10 §4.2 does not rank concurrent faults; the implemented order is recorded as I-04."""
        p = builders.s25_proposal()
        p["request_id"] = "x"; p["source"]["revision"] = 9; p["source"]["text_sha256"] = "x"
        p["catalog_version"] = "x"; p["domain_id"] = "x"
        order = []
        for step in (None, "request_id", "source", "hash", "catalog"):
            if step == "request_id": p["request_id"] = "req_syn_001"
            if step == "source": p["source"]["revision"] = 1
            if step == "hash": p["source"]["text_sha256"] = builders.s25_context()["source"]["text_sha256"]
            if step == "catalog": p["catalog_version"] = "prims.catalog/1"
            order.append(env_code(builders.run(copy.deepcopy(p)))[1])
        self.assertEqual(order, [codes.REQ_BINDING, codes.REQ_SOURCE, codes.RESP_SOURCE_INTEGRITY,
                                 codes.REQ_CONTEXT_STALE, codes.RESP_DOMAIN])


class LocalGateTest(unittest.TestCase):
    """Gates use facts supplied by the caller; this layer orders and classifies, never decides."""

    def test_old_lineage_is_held_before_parse(self):
        """V1-N12 (pure portion): not even the bytes are interpreted."""
        from unittest import mock
        with mock.patch.object(wire, "parse_response", side_effect=AssertionError("parsed")):
            out = builders.run_bytes(b"\xff not even json", local=LocalState(lineage="other"))
        self.assertEqual(env_code(out)[:2], ("held", codes.REC_OLD_LINEAGE))
        self.assertEqual(out.envelope_finding.detail, "held_before_parse")

    def test_old_lineage_with_matching_content_is_still_held(self):
        out = builders.run_bytes(loader.raw(builders.s25_proposal()), local=LocalState(lineage="other"))
        self.assertEqual(env_code(out)[:2], ("held", codes.REC_OLD_LINEAGE))
        self.assertIsNone(out.validated)

    def test_pre_dispatch_binding_failure_is_req_binding_and_distinct_from_old_lineage(self):
        """V1-N27: different lifecycle points, no shared alias."""
        a = builders.run_bytes(b"{}", local=LocalState(request_binding="mismatch"))
        b = builders.run_bytes(b"{}", local=LocalState(lineage="other"))
        self.assertEqual((a.envelope_finding.code, b.envelope_finding.code), (codes.REQ_BINDING, codes.REC_OLD_LINEAGE))
        self.assertNotEqual(a.envelope_finding.code, b.envelope_finding.code)
        self.assertNotEqual(a.envelope_finding.detail, b.envelope_finding.detail)

    def test_authority_absent_is_denied_with_no_write_and_precedes_content(self):
        """V1-N08 (pure classification): authority is classified before any content."""
        out = builders.run_bytes(b"not json at all", local=LocalState(authority="absent_or_inconsistent"))
        self.assertEqual(env_code(out)[:2], ("denied", codes.AUTH_NOT_FOUND_OR_DENIED))
        self.assertEqual(out.envelope_finding.detail, "no_write")

    def test_scope_inconsistency_is_denied_not_a_recoverable_group_error(self):
        out = builders.run(builders.s25_proposal(), local=LocalState(scope_consistent=False))
        self.assertEqual(env_code(out)[:2], ("denied", codes.AUTH_NOT_FOUND_OR_DENIED))
        self.assertEqual(out.groups, ())

    def test_unknown_and_unauthorized_are_indistinguishable_at_this_layer(self):
        a = builders.run(builders.s25_proposal(), local=LocalState(authority="absent_or_inconsistent"))
        self.assertEqual(a.outward(), builders.run(builders.s25_proposal(),
                         local=LocalState(authority="absent_or_inconsistent")).outward())

    def test_gate_order_is_lineage_then_authority_then_binding(self):
        both = LocalState(lineage="other", authority="absent_or_inconsistent", request_binding="mismatch")
        self.assertEqual(envelope.gate_before_parse(both).code, codes.REC_OLD_LINEAGE)
        self.assertEqual(envelope.gate_before_parse(
            LocalState(authority="absent_or_inconsistent", request_binding="mismatch")).code,
            codes.AUTH_NOT_FOUND_OR_DENIED)
        self.assertIsNone(envelope.gate_before_parse(LocalState()))


class LimitsTest(unittest.TestCase):
    def _many_groups(self, n_groups: int, ops_each: int = 1):
        p = builders.g1_only()
        g = p["groups"][0]
        p["groups"] = []
        for i in range(n_groups):
            gi = copy.deepcopy(g)
            gi["group_key"] = f"g{i}"
            gi["operations"] = [copy.deepcopy(g["operations"][0]) for _ in range(ops_each)]
            for j, op in enumerate(gi["operations"]):
                op["temp_id"] = f"t{i}_{j}"
            p["groups"].append(gi)
        return p

    def test_16_groups_accepted_17_rejected(self):
        self.assertEqual(builders.run(self._many_groups(16)).kind, "reviewable")
        self.assertEqual(env_code(builders.run(self._many_groups(17)))[:2], ("rejected", codes.RESP_STRUCTURE))

    def test_32_operations_per_group_accepted_33_rejected(self):
        self.assertEqual(builders.run(self._many_groups(1, 32)).kind, "reviewable")
        self.assertEqual(env_code(builders.run(self._many_groups(1, 33)))[:2], ("rejected", codes.RESP_STRUCTURE))

    def test_64_operations_per_proposal_accepted_65_rejected(self):
        self.assertEqual(builders.run(self._many_groups(2, 32)).kind, "reviewable")
        self.assertEqual(env_code(builders.run(self._many_groups(3, 22)))[:2], ("rejected", codes.RESP_STRUCTURE))

    def test_unresolved_mentions_limit(self):
        p = builders.g1_only()
        item = {"mention": "表面污染", "anchor": {"start": 29, "end": 33, "quote": "表面污染"},
                "reason": "possibility only", "candidate_ids": []}
        p["unresolved"] = [copy.deepcopy(item) for _ in range(64)]
        self.assertEqual(builders.run(p).kind, "reviewable")
        p["unresolved"].append(copy.deepcopy(item))
        self.assertEqual(env_code(builders.run(p))[:2], ("rejected", codes.RESP_STRUCTURE))


class UnresolvedTest(unittest.TestCase):
    ITEM = {"mention": "表面污染", "anchor": {"start": 29, "end": 33, "quote": "表面污染"},
            "reason": "source states a possibility, not a measured cause", "candidate_ids": []}

    def _run(self, item):
        p = builders.g1_only()
        p["unresolved"] = [item]
        return builders.run(p)

    def test_valid_item_with_disclosed_candidate(self):
        item = {**self.ITEM, "candidate_ids": ["sm_syn_ga2o3_film"]}
        self.assertEqual(self._run(item).kind, "reviewable")

    def test_defective_items_are_envelope_rejections_without_echo(self):
        bad = [
            {**self.ITEM, "anchor": {"start": 29, "end": 33, "quote": "表面污垢"}},
            {**self.ITEM, "candidate_ids": ["hidden_obj_CANARY"]},
            {**self.ITEM, "extra": 1},
            {k: v for k, v in self.ITEM.items() if k != "reason"},
            {**self.ITEM, "mention": ""},
            {**self.ITEM, "candidate_ids": "sm_syn_ga2o3_film"},
        ]
        for item in bad:
            out = self._run(item)
            self.assertEqual(env_code(out)[:2], ("rejected", codes.RESP_SCHEMA))
            self.assertNotIn("CANARY", str(out.outward()))


class GroupIdentityContinuityTest(unittest.TestCase):
    """V1-N03a (envelope portion): a revision may not re-key, add or remove groups."""

    PRIOR = {"grp_syn_measure": "g1", "grp_syn_config": "g2"}

    def test_unchanged_identity_passes(self):
        self.assertIsNone(envelope.check_group_identity(self.PRIOR, [("grp_syn_measure", "g1"), ("grp_syn_config", "g2")]))

    def test_rekey_is_group_identity_mismatch_with_no_new_identity(self):
        f = envelope.check_group_identity(self.PRIOR, [("grp_syn_measure", "g1_renamed"), ("grp_syn_config", "g2")])
        self.assertEqual((f.code, f.outcome, f.scope), (codes.GROUP_IDENTITY_MISMATCH, "rejected", "envelope"))

    def test_swapping_keys_between_groups_is_a_rekey(self):
        f = envelope.check_group_identity(self.PRIOR, [("grp_syn_measure", "g2"), ("grp_syn_config", "g1")])
        self.assertEqual(f.code, codes.GROUP_IDENTITY_MISMATCH)

    def test_added_or_removed_group_is_a_mismatch(self):
        self.assertEqual(envelope.check_group_identity(self.PRIOR, [("grp_syn_measure", "g1")]).code,
                         codes.GROUP_IDENTITY_MISMATCH)
        self.assertEqual(envelope.check_group_identity(
            self.PRIOR, [("grp_syn_measure", "g1"), ("grp_syn_config", "g2"), ("grp_new", "g3")]).code,
            codes.GROUP_IDENTITY_MISMATCH)

    def test_duplicate_key_or_id_in_a_revision_is_an_envelope_reject(self):
        self.assertEqual(envelope.check_group_identity(
            self.PRIOR, [("grp_syn_measure", "g1"), ("grp_syn_config", "g1")]).code, codes.RESP_SCHEMA)
        self.assertEqual(envelope.check_group_identity(
            self.PRIOR, [("grp_syn_measure", "g1"), ("grp_syn_measure", "g2")]).code, codes.RESP_SCHEMA)


if __name__ == "__main__":
    unittest.main()
