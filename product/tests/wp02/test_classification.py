"""Fault classification (DS-10 §4.2), actionability and non-disclosure (§4.4), outcome honesty."""

from __future__ import annotations

import copy
import dataclasses
import json
import unittest

from prims.ai import codes
from prims.ai.envelope import LocalState
from wp02_support import builders, loader

B = builders


def top(out):
    f = out.envelope_finding
    return (out.kind, f.code if f else None, f.scope if f else None)


class Section42RowsTest(unittest.TestCase):
    """One assertion per §4.2 row that the pure layer can decide on its own."""

    def test_parse_size_depth_duplicate_nonfinite(self):
        for data in (b"{", b'{"a":1,"a":2}', b'{"a":NaN}', b'{"a":' + b"[" * 13 + b"]" * 13 + b"}", b" " * 70000 + b"{}"):
            self.assertEqual(top(B.run_bytes(data)), ("rejected", codes.RESP_STRUCTURE, "envelope"))

    def test_unknown_field_schema_missing_field_duplicate_group_key_depends_on(self):
        rows = [lambda p: p.update(extra=1), lambda p: p.update(schema="x"), lambda p: p.pop("groups"),
                lambda p: p["groups"][1].update(group_key="g1"), lambda p: p["groups"][0].update(depends_on=["g2"])]
        for fn in rows:
            p = B.s25_proposal()
            fn(p)
            self.assertEqual(top(B.run(p)), ("rejected", codes.RESP_SCHEMA, "envelope"))

    def test_binding_rows(self):
        cases = [
            (lambda p: p.update(request_id="x"), ("held", codes.REQ_BINDING)),
            (lambda p: p["source"].update(source_id="x"), ("held", codes.REQ_SOURCE)),
            (lambda p: p["source"].update(revision=2), ("held", codes.REQ_SOURCE)),
            (lambda p: p["source"].update(text_sha256="sha256:" + "1" * 64), ("rejected", codes.RESP_SOURCE_INTEGRITY)),
            (lambda p: p.update(catalog_version="x"), ("held", codes.REQ_CONTEXT_STALE)),
            (lambda p: p.update(domain_id="x"), ("rejected", codes.RESP_DOMAIN)),
        ]
        for fn, (kind, code) in cases:
            p = B.s25_proposal()
            fn(p)
            self.assertEqual(top(B.run(p)), (kind, code, "envelope"))

    def test_global_authority_and_lineage_rows(self):
        self.assertEqual(top(B.run(B.s25_proposal(), local=LocalState(authority="absent_or_inconsistent"))),
                         ("denied", codes.AUTH_NOT_FOUND_OR_DENIED, "envelope"))
        self.assertEqual(top(B.run(B.s25_proposal(), local=LocalState(lineage="other"))),
                         ("held", codes.REC_OLD_LINEAGE, "envelope"))
        self.assertEqual(top(B.run(B.s25_proposal(), local=LocalState(request_binding="mismatch"))),
                         ("held", codes.REQ_BINDING, "envelope"))

    def test_group_rows(self):
        def code_of(mut, sh=None, ctx=None):
            p = B.g1_only()
            mut(p)
            g = B.run(p, ctx, sh=sh).groups[0]
            return (g.status, g.primary.code if g.primary else None)

        self.assertEqual(code_of(lambda p: B.g1_op(p, 0).update(type="spaceship")), ("blocked", codes.GROUP_SEMANTIC))
        self.assertEqual(code_of(lambda p: B.g1_op(p, 0)["attributes"].update(zzz=1)), ("blocked", codes.GROUP_SEMANTIC))
        self.assertEqual(code_of(lambda p: B.g1_op(p, 0)["attributes"].update(attempt_count="3")), ("blocked", codes.GROUP_SEMANTIC))
        self.assertEqual(code_of(lambda p: B.g1_op(p, 0)["anchor"].update(quote="x")), ("blocked", codes.GROUP_ANCHOR))
        self.assertEqual(code_of(lambda p: B.g1_op(p, 1)["object"].update(expected_revision=99)), ("blocked", codes.GROUP_REF_UNAVAILABLE))
        self.assertEqual(code_of(lambda p: B.g1_op(p, 0)["attributes"]["occurred"]["reference_time"].update(value="x")),
                         ("blocked", codes.GROUP_TRUSTED_CONTEXT))
        self.assertEqual(code_of(lambda p: p["groups"][0]["operations"].append(copy.deepcopy(B.g1_op(p, 0)))),
                         ("blocked", codes.GROUP_TEMP_DUPLICATE))
        self.assertEqual(code_of(lambda p: None), ("valid", None))   # historical pin: accepted, no stale check

    def test_missing_mandatory_reference_without_unknown_reason_is_group_semantic(self):
        snap = B.cf01_context()
        p = B.cf01_proposal(snap)
        del p["groups"][0]["operations"][0]["unknowns"]
        del p["groups"][0]["operations"][0]["field_evidence"]["unknowns.plan_ref"]
        g = B.run(p, snap.context, sh=B.cf01_shared()).groups[0]
        self.assertEqual((g.status, g.primary.code), ("blocked", codes.GROUP_SEMANTIC))

    def test_mixed_vs_all_blocked(self):
        mixed = B.run(B.s25_proposal())
        self.assertEqual((mixed.kind, mixed.proposal_may_be_stored), ("reviewable", True))
        p = B.s25_proposal()
        B.g1_op(p, 0)["anchor"]["quote"] = "x"
        allb = B.run(p)
        self.assertEqual(top(allb), ("held", codes.NO_REVIEWABLE_GROUP, "envelope"))
        self.assertFalse(allb.proposal_may_be_stored)

    def test_pure_layer_never_emits_codes_that_need_authoritative_state(self):
        """GROUP_SCOPE, GROUP_REJECTED_LOCKED, GROUP_ACTUAL_USE_*, ADM_* are not decidable here (deferred)."""
        emitted = set()
        for out in (B.run(B.s25_proposal()),):
            for g in out.groups:
                emitted |= {f.code for f in g.findings + g.warnings}
        self.assertFalse(emitted & {"GROUP_SCOPE", "GROUP_REJECTED_LOCKED", "GROUP_ACTUAL_USE_CONFLICT",
                                    "GROUP_ACTUAL_USE_OVERLAP_UNKNOWN", "GROUP_DUPLICATE_ACTUAL_USE",
                                    "GROUP_IDENTITY_CONFLICT"})
        for name in ("GROUP_REJECTED_LOCKED", "GROUP_ACTUAL_USE_CONFLICT", "ADM_STALE_BASE", "ADM_GROUP_ALREADY_ADMITTED",
                     "ADM_OPERATION_CONFLICT", "AUTH_DENIED", "AUTH_REVOKED"):
            self.assertNotIn(name, codes.ALL_CODES)


class ActionabilityTableTest(unittest.TestCase):
    EXPECTED_OUTCOME = {
        codes.RESP_STRUCTURE: "rejected", codes.RESP_SCHEMA: "rejected", codes.RESP_SOURCE_INTEGRITY: "rejected",
        codes.RESP_DOMAIN: "rejected", codes.REQ_BINDING: "held", codes.REQ_SOURCE: "held",
        codes.REQ_CONTEXT_STALE: "held", codes.REC_OLD_LINEAGE: "held", codes.AUTH_NOT_FOUND_OR_DENIED: "denied",
        codes.NO_REVIEWABLE_GROUP: "held", codes.GROUP_SEMANTIC: "blocked", codes.GROUP_ANCHOR: "blocked",
        codes.GROUP_REF_UNAVAILABLE: "blocked", codes.GROUP_TRUSTED_CONTEXT: "blocked",
        codes.GROUP_TEMP_DUPLICATE: "blocked", codes.GROUP_INDEPENDENCE: "blocked", codes.GROUP_SCOPE: "blocked",
        codes.GROUP_DUPLICATE_CANDIDATE: "warning", codes.GROUP_IDENTITY_MISMATCH: "rejected",
        codes.APPR_DIGEST_MISMATCH: "conflict",
    }

    def test_outcomes_follow_section_42(self):
        self.assertEqual({c: a.outcome for c, a in codes.ACTIONABILITY.items()}, self.EXPECTED_OUTCOME)

    def test_every_code_has_the_required_actionability_fields(self):
        for c, a in codes.ACTIONABILITY.items():
            self.assertIn(a.outcome, codes.OUTCOMES, c)
            self.assertIn(a.user_action, codes.USER_ACTIONS, c)
            self.assertIsInstance(a.retryable, bool, c)

    def test_only_existing_namespaces_are_used(self):
        for c in codes.ALL_CODES:
            self.assertTrue(c == codes.NO_REVIEWABLE_GROUP or any(c.startswith(ns) for ns in codes.NAMESPACES), c)
        self.assertEqual(codes.NAMESPACES,
                         {"AUTH_", "CAP_", "REQ_", "RESP_", "GROUP_", "APPR_", "ADM_", "REC_", "CANON_", "DIAG_"})

    def test_canon_details_are_the_existing_section31_names(self):
        self.assertEqual({c for c in codes.ALL_CODES if c.startswith("CANON_")},
                         {"CANON_UNSUPPORTED_TYPE", "CANON_FLOAT_FORBIDDEN", "CANON_INT_RANGE", "CANON_DUPLICATE_KEY",
                          "CANON_SURROGATE", "CANON_DEPTH", "CANON_SIZE"})

    def test_distinct_user_actionable_distinctions_are_preserved(self):
        """Different faults keep different codes or user actions (no collapsing into one error)."""
        sigs = {c: (a.outcome, a.retryable, a.user_action) for c, a in codes.ACTIONABILITY.items()}
        self.assertNotEqual(sigs[codes.REQ_BINDING], sigs[codes.REQ_CONTEXT_STALE])
        self.assertNotEqual(sigs[codes.GROUP_ANCHOR][2], sigs[codes.RESP_STRUCTURE][2])
        self.assertNotEqual(sigs[codes.GROUP_DUPLICATE_CANDIDATE], sigs[codes.GROUP_SEMANTIC])
        self.assertNotEqual(codes.REC_OLD_LINEAGE, codes.REQ_BINDING)

    def test_finding_is_immutable_and_hashable(self):
        f = codes.Finding(codes.GROUP_ANCHOR, "group:0", "operations[0].anchor", "bad_anchor")
        with self.assertRaises(dataclasses.FrozenInstanceError):
            f.code = "x"  # type: ignore[misc]
        self.assertEqual(len({f, dataclasses.replace(f)}), 1)


class NonDisclosureTest(unittest.TestCase):
    def test_envelope_failures_never_echo_model_or_context_values(self):
        cases = [
            lambda p: p.update(request_id="CANARY_REQ"),
            lambda p: p["source"].update(source_id="CANARY_SRC"),
            lambda p: p["source"].update(text_sha256="sha256:CANARY_HASH"),
            lambda p: p.update(domain_id="CANARY_DOM"),
            lambda p: p.update(catalog_version="CANARY_CAT"),
            lambda p: p.update(CANARY_FIELD=1),
            lambda p: p["groups"][1].update(group_key="g1", summary="CANARY_SUMMARY"),
            lambda p: p["groups"][0]["operations"][0].update(op="CANARY_OP"),
            lambda p: p["unresolved"][0].update(candidate_ids=["CANARY_CAND"]),
        ]
        for fn in cases:
            p = B.s25_proposal()
            fn(p)
            out = B.run(p)
            self.assertIsNotNone(out.envelope_finding)
            blob = json.dumps(out.outward(), ensure_ascii=False) + repr(out.envelope_finding)
            self.assertNotIn("CANARY", blob)

    def test_group_failure_outward_form_has_no_attribute_names_ids_or_quotes(self):
        p = B.s25_proposal()
        g2 = p["groups"][1]["operations"][0]
        g2["attributes"]["CANARY_ATTR"] = "CANARY_VALUE"
        g2["anchor"]["quote"] = "CANARY_QUOTE"
        blob = json.dumps(B.run(p).outward(), ensure_ascii=False)
        self.assertNotIn("CANARY", blob)

    def test_hidden_and_nonexistent_candidates_are_indistinguishable_outwardly(self):
        """V1-N07 (pure portion): 'hidden' is simply absent from the disclosed snapshot."""
        ctx_hidden = B.s25_context()   # disclosed snapshot lacks the hidden object
        outs = []
        for oid in ("sm_hidden_object", "sm_nonexistent"):
            p = B.g1_only()
            B.g1_op(p, 1)["object"] = {"existing_id": oid, "expected_revision": 1}
            outs.append(json.dumps(B.run(p, ctx_hidden).outward(), sort_keys=True))
        self.assertEqual(outs[0], outs[1])

    def test_diagnostic_detail_tokens_are_finite_and_value_free(self):
        out = B.run(B.s25_proposal())
        for g in out.groups:
            for f in g.findings:
                self.assertRegex(f.detail, r"^[a-z_]+$")
                self.assertRegex(f.path, r"^[A-Za-z_\[\]\.0-9]*$")


class OutcomeHonestyTest(unittest.TestCase):
    def test_validation_outcome_claims_neither_authorization_nor_commit(self):
        fields = {f.name for f in dataclasses.fields(B.pipeline.ValidationOutcome)}
        for forbidden in ("committed", "admitted", "authorized", "approved", "receipt", "stored", "persisted"):
            self.assertFalse([f for f in fields if forbidden in f], forbidden)
        self.assertEqual(fields, {"kind", "envelope_finding", "groups", "validated", "raw_sha256", "context_problems"})

    def test_only_reviewable_outcomes_carry_validated_content(self):
        samples = [B.run(B.s25_proposal()), B.run(B.s25_proposal(), local=LocalState(lineage="other")),
                   B.run_bytes(b"{"), B.run(B.g1_only())]
        for out in samples:
            self.assertEqual(out.validated is not None, out.kind == "reviewable")
            self.assertEqual(out.proposal_may_be_stored, out.kind == "reviewable")

    def test_empty_response_is_never_reported_as_no_facts_found(self):
        p = B.g1_only()
        p["groups"] = []
        out = B.run(p)
        self.assertNotEqual(out.kind, "reviewable")
        self.assertEqual(out.envelope_finding.code, codes.NO_REVIEWABLE_GROUP)

    def test_blocked_group_is_not_reviewable(self):
        out = B.run(B.s25_proposal())
        self.assertNotIn(1, out.validated.reviewable_group_indexes)

    def test_outcome_kind_values_are_finite(self):
        kinds = {B.run(B.s25_proposal()).kind, B.run_bytes(b"{").kind,
                 B.run(B.s25_proposal(), local=LocalState(lineage="other")).kind,
                 B.run(B.s25_proposal(), local=LocalState(authority="absent_or_inconsistent")).kind}
        self.assertEqual(kinds, {"reviewable", "rejected", "held", "denied"})


class LateAndForeignResponseTest(unittest.TestCase):
    def test_foreign_lineage_response_is_never_parsed_matched_or_admitted(self):
        """V1-N12 (pure portion): held before parse; content that would otherwise be valid changes nothing."""
        good = loader.raw(B.s25_proposal())
        held = B.run_bytes(good, local=LocalState(lineage="other"))
        ok = B.run_bytes(good)
        self.assertEqual((held.kind, held.envelope_finding.code), ("held", codes.REC_OLD_LINEAGE))
        self.assertEqual(ok.kind, "reviewable")
        self.assertEqual(held.groups, ())
        self.assertEqual(held.raw_sha256, ok.raw_sha256)  # byte identity is all that survives


if __name__ == "__main__":
    unittest.main()
