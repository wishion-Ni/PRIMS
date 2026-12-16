"""Differential WP02/WP03 validator and diagnostic behavior tests (synthetic only).

Each case is first run through the actual WP02 public facade validation path
(actual persisted diagnostics) and then through the actual shared WP02/WP03
validation adapter and public WP03 path with the identical persisted group,
context, installed catalog, candidate snapshot and source.  The matrix verifies
exact deduplicated ``(class, code, path)`` diagnostics and deterministic primary
selection (VA-01–VA-04, R1-L1-04-A01-RP01).
"""

from __future__ import annotations

import copy
import unittest

from prims.core import bindings, canonical
from prims.core.errors import PrimsError
from prims.service import facade as facade_mod
from prims.store import schema
from tests.support import load_fixture
from tests.integration import support as I
from tests.wp02.wp02_support.l1kit import blocked_group, l1_env, measure_group, proposal


_WATCHED_TABLES = ("proposal_revision", "group_state", "group_decision", "approval",
                   "group_admission")


def _table_counts(env):
    return {table: env.count(table) for table in _WATCHED_TABLES}


def _assert_all_blocked_durable(case, env, ack, result):
    case.assertEqual((result["outcome"], result["validation_state"]),
                     ("held_persisted", "all_blocked"))
    case.assertIsNone(result["proposal_id"])
    case.assertEqual(result["groups"], [])
    case.assertEqual(env.count("proposal"), 0)
    rows = env.outcome(ack)
    case.assertEqual([(r[0], r[1]) for r in rows], [("held", "NO_REVIEWABLE_GROUP")])
    held_id = rows[0][2]
    case.assertTrue(held_id)
    case.assertEqual(env.count("held_response"), 1)
    raw = env.one("SELECT length(raw_bytes) FROM request_attempt WHERE attempt_id = ?",
                  ack["attempt_id"])
    case.assertGreater(raw, 0)
    case.assertEqual(env.one("SELECT length(raw_bytes) FROM held_response WHERE held_id = ?",
                             held_id), raw)
    for table in ("group_admission", "operation_anchor", "relation"):
        case.assertEqual(env.count(table), 0, table)
    case.assertEqual(env.count("record"), 2)


class ValidatorEquivalenceTests(unittest.TestCase):
    def test_valid_group_digest_pins_base_anchors_and_review_batch_equivalence(self) -> None:
        with l1_env("l1-diff-valid") as env:
            _cap, ack, result, ctx = I.commit_response(
                env, lambda context: [I.valid_measure_group(context, "g1")])
            self.assertEqual(result["outcome"], "proposal_committed")
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)["g1"]
            self.assertEqual((stored["status"], stored["codes"]), ("valid", []))
            batch = I.open_batch(env, ack["request_id"])
            grp = I.group_of(batch, "g1")
            pg = I.payload_groups(env, proposal_id)["g1"]
            self.assertEqual(grp["group"], pg)
            self.assertEqual((grp["group_state"], grp["codes"]), ("pending_review", []))
            result03 = I.wp03_validate(env, ctx, pg)
            self.assertEqual(result03["classification"], "accepted")
            context_digest = env.one("SELECT context_digest FROM proposal_request WHERE request_id = ?",
                                     ack["request_id"])
            payload = I.payload(env, proposal_id)
            from prims.core import bindings
            expected_digest = bindings.group_digest(
                group_id=grp["group_id"], group_key="g1", proposal_id=proposal_id,
                proposal_revision=1, context_digest=context_digest, source=payload["source"],
                catalog_version=payload["catalog_version"], domain_id=env.domain,
                base=stored["base"], group=pg)
            self.assertEqual(expected_digest, stored["group_digest"])
            self.assertEqual(expected_digest, grp["group_digest"])
            pins = [{"object_id": o, "revision": r}
                    for o, r in sorted(I.wp02_pins(env, grp["group_id"]))]
            self.assertEqual(grp["pins"], pins)
            self.assertEqual(grp["base"], stored["base"])
            self.assertEqual(grp["base"],
                             {c["object_id"]: 1 for c in ctx["candidates"]
                              if c["type"] in ("specimen", "instrument")})
            text = ctx["source"]["text"]
            for op in pg["operations"]:
                a = op["anchor"]
                self.assertEqual(text[a["start"]:a["end"]], a["quote"])
                for ev in op["field_evidence"].values():
                    if "anchor" in ev:
                        b = ev["anchor"]
                        self.assertEqual(text[b["start"]:b["end"]], b["quote"])

    def test_blocked_diagnostic_matrix_is_explicit_about_codes_and_paths(self) -> None:
        matrix = {
            "blocked_anchor": (lambda c: [I.valid_measure_group(c, "g1"), blocked_group("g2")],
                               ("GROUP_ANCHOR", "operations[0].anchor")),
            "pending": (lambda c: [I.valid_measure_group(c, "g1"), I.pending_group(c, "g2")],
                        ("GROUP_SEMANTIC", "operations[1].qualifiers")),
            "missing_type": (lambda c: [I.valid_measure_group(c, "g1"), I.missing_type_group(c, "g2")],
                             ("GROUP_SEMANTIC", "operations[0].type")),
            "bad_attribute": (lambda c: [I.valid_measure_group(c, "g1"), I.bad_attribute_group(c, "g2")],
                              ("GROUP_SEMANTIC", "operations[0].attributes")),
            "missing_evidence": (lambda c: [I.valid_measure_group(c, "g1"),
                                            I.missing_evidence_group(c, "g2")],
                                 ("GROUP_SEMANTIC", "operations[0].field_evidence")),
            "undisclosed_pin": (lambda c: [I.valid_measure_group(c, "g1"),
                                           I.undisclosed_pin_group(c, "g2")],
                                ("GROUP_REF_UNAVAILABLE", "operations[1].object")),
            "trusted_context": (lambda c: [I.valid_measure_group(c, "g1"),
                                           I.bad_trusted_context_group(c, "g2")],
                                ("GROUP_TRUSTED_CONTEXT", "operations[0].attributes")),
            "duplicate_temp": (lambda c: [I.valid_measure_group(c, "g1"),
                                          I.duplicate_temp_group(c, "g2")],
                               ("GROUP_TEMP_DUPLICATE", "operations[3].temp_id")),
            "missing_anchor": (lambda c: [I.valid_measure_group(c, "g1"),
                                          I.missing_operation_anchor_group(c, "g2", 0)],
                               ("GROUP_ANCHOR", "operations[0].anchor")),
            "missing_relation_anchor": (lambda c: [I.valid_measure_group(c, "g1"),
                                                   I.missing_operation_anchor_group(c, "g2", 1)],
                                        ("GROUP_ANCHOR", "operations[1].anchor")),
            "bad_quote_create_anchor": (lambda c: [I.valid_measure_group(c, "g1"),
                                                   I.bad_operation_anchor_group(c, "g2", 0)],
                                        ("GROUP_ANCHOR", "operations[0].anchor")),
            "malformed_create_anchor": (lambda c: [I.valid_measure_group(c, "g1"),
                                                   I.malformed_operation_anchor_group(c, "g2", 0)],
                                        ("GROUP_ANCHOR", "operations[0].anchor")),
            "bad_quote_relation_anchor": (lambda c: [I.valid_measure_group(c, "g1"),
                                                     I.bad_operation_anchor_group(c, "g2", 1)],
                                          ("GROUP_ANCHOR", "operations[1].anchor")),
            "malformed_relation_anchor": (lambda c: [
                I.valid_measure_group(c, "g1"), I.malformed_operation_anchor_group(c, "g2", 1)],
                ("GROUP_ANCHOR", "operations[1].anchor")),
            "distinct_assertion_anchor": (lambda c: [
                I.valid_measure_group(c, "g1"), I.distinct_assertion_anchor_group(c, "g2")],
                ("GROUP_ANCHOR", "operations[1].field_evidence")),
            "empty_temp_id": (lambda c: [I.valid_measure_group(c, "g1"),
                                         I.single_create_group(c, "g2", "")],
                              ("GROUP_SEMANTIC", "operations[0].temp_id")),
            "whitespace_temp_id": (lambda c: [I.valid_measure_group(c, "g1"),
                                              I.single_create_group(c, "g2", "   ")],
                                   ("GROUP_SEMANTIC", "operations[0].temp_id")),
            "temp_case_mismatch": (lambda c: [I.valid_measure_group(c, "g1"),
                                              I.temp_case_mismatch_group(c, "g2")],
                                   ("GROUP_SEMANTIC", "operations[1].subject")),
            "cross_group_temp": (I.cross_group_temp_groups,
                                 ("GROUP_INDEPENDENCE", "operations[0].subject")),
        }
        observed = {}
        for name, (builder, expected) in matrix.items():
            with self.subTest(name=name), l1_env("l1-diff-" + name) as env:
                _cap, _ack, result, ctx = I.commit_response(env, builder)
                self.assertEqual(result["outcome"], "proposal_committed")
                stored = I.wp02_states(env, result["proposal_id"])["g2"]
                self.assertEqual(stored["status"], "blocked")
                groups = I.payload_groups(env, result["proposal_id"])
                others = I.group_temp_ids(groups, exclude_key="g2")
                shared, shared_codes = I.shared_validate(
                    env, ctx, groups["g2"], index=1, other_temp_ids=others)
                self.assertEqual(shared_codes,
                                 [(c["class"], c["code"], c["path"]) for c in stored["codes"]])
                primary = shared.primary
                self.assertIsNotNone(primary)
                self.assertEqual((primary.code, primary.path), expected)
                self.assertEqual(I.wp03_validate(env, ctx, groups["g1"],
                                                 other_temp_ids=I.group_temp_ids(
                                                     groups, exclude_key="g1"))["classification"],
                                 "accepted")
                wp03 = I.wp03_validate(env, ctx, groups["g2"], other_temp_ids=others)
                self.assertEqual(wp03["classification"], "refused")
                self.assertEqual((wp03["code"], wp03["detail"].get("path")),
                                 (primary.code, primary.path))
                # Public approve, defer and edit must all report the same deterministic
                # primary diagnostic, with no writes on refusal (J-1 included).
                batch = I.open_batch(env, _ack["request_id"])
                g2 = I.group_of(batch, "g2")
                watched = ("proposal_revision", "group_state", "group_decision",
                           "approval", "group_admission")
                before = {table: env.count(table) for table in watched}
                for decision in ("approve", "defer"):
                    with self.assertRaises(PrimsError) as cm:
                        I.decide(env, result["proposal_id"], 1, g2, decision=decision,
                                 acknowledged=g2["codes"],
                                 op_id=f"l1-diff-{decision}-{name}")
                    self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                     (primary.code, primary.path))
                attempted = copy.deepcopy(groups["g2"])
                with self.assertRaises(PrimsError) as cm:
                    I.edit(env, result["proposal_id"], 1, g2, attempted,
                           op_id="l1-diff-edit-" + name)
                self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                 (primary.code, primary.path))
                self.assertEqual({table: env.count(table) for table in watched}, before)
                observed[name] = (wp03["code"], wp03["detail"].get("path"))
        for name, (_builder, expected) in matrix.items():
            self.assertEqual(observed[name], expected, name)

    def test_interval_actual_use_fails_closed_equivalently(self) -> None:
        with l1_env("l1-diff-interval") as env:
            I.install_integration_catalog(env)
            _cap, _ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"), I.interval_group(c, "g2")])
            self.assertEqual(result["outcome"], "proposal_committed")
            stored = I.wp02_states(env, result["proposal_id"])["g2"]
            self.assertEqual(stored["status"], "blocked")
            block = [c for c in stored["codes"] if c["class"] == "block"]
            self.assertEqual(block, [{
                "class": "block", "code": "GROUP_SEMANTIC",
                "detail": "operations[0].type", "path": "interval_checks_unavailable",
            }])
            groups = I.payload_groups(env, result["proposal_id"])
            others = I.group_temp_ids(groups, exclude_key="g2")
            shared, shared_codes = I.shared_validate(env, ctx, groups["g2"], index=1,
                                                     other_temp_ids=others)
            self.assertEqual(shared_codes,
                             [(c["class"], c["code"], c["path"]) for c in stored["codes"]])
            self.assertEqual((shared.primary.code, shared.primary.path),
                             ("GROUP_SEMANTIC", "interval_checks_unavailable"))
            wp03 = I.wp03_validate(env, ctx, groups["g2"], other_temp_ids=others)
            self.assertEqual((wp03["classification"], wp03["code"],
                              wp03["detail"].get("path")),
                             ("refused", "GROUP_SEMANTIC", "interval_checks_unavailable"))

    def test_review_duplicate_acknowledgment_inheritance_and_clean_edit(self) -> None:
        with l1_env("l1-diff-review") as env:
            cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"), I.valid_measure_group(c, "g2")])
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)
            self.assertEqual(stored["g2"]["codes"], [{
                "class": "review", "code": "GROUP_DUPLICATE_CANDIDATE",
                "detail": "intra_response_equal_content", "path": "group",
            }])
            groups = I.payload_groups(env, proposal_id)
            self.assertEqual(I.wp03_validate(env, ctx, groups["g1"])["classification"], "accepted")
            self.assertEqual(I.wp03_validate(env, ctx, groups["g2"])["classification"], "accepted")
            batch = I.open_batch(env, ack["request_id"])
            g1, g2 = I.group_of(batch, "g1"), I.group_of(batch, "g2")
            self.assertEqual(g2["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])
            with self.assertRaises(PrimsError) as cm:
                I.decide(env, proposal_id, 1, g2, acknowledged=[], op_id="diff-dup-empty")
            self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")
            approved = I.decide(env, proposal_id, 1, g2, op_id="diff-dup-approve")
            self.assertEqual(approved["group_state"], "approved")
            new_g2 = copy.deepcopy(g2["group"])
            new_g2["summary"] = "summary-only diagnostic inheritance check"
            edit = I.edit(env, proposal_id, 1, g2, new_g2, op_id="diff-dup-summary")
            self.assertEqual((edit["proposal_revision"], edit["invalidated_approvals"]), (2, 1))
            batch2 = I.open_batch(env, ack["request_id"])
            g2b = I.group_of(batch2, "g2")
            self.assertEqual(g2b["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])
            with self.assertRaises(PrimsError) as cm:
                I.decide(env, proposal_id, 2, g2b, acknowledged=[],
                         op_id="diff-dup-empty-rev2")
            self.assertEqual(cm.exception.code, "APPR_DIGEST_MISMATCH")
            self.assertEqual(
                I.decide(env, proposal_id, 2, g2b, op_id="diff-dup-approve-rev2")["group_state"],
                "approved")
            material = copy.deepcopy(g2b["group"])
            material["operations"][0]["label"] = "changed label"
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 2, g2b, material, op_id="diff-dup-material")
            self.assertEqual(cm.exception.code, "GROUP_SEMANTIC")
            self.assertEqual(cm.exception.detail.get("path"),
                             "diagnostic_revalidation_unavailable")
            # A clean sibling material edit remains lawful and preserves the diagnosed sibling.
            g1b = I.group_of(batch2, "g1")
            clean = copy.deepcopy(g1b["group"])
            clean["operations"][0]["label"] = "clean sibling edit"
            clean_edit = I.edit(env, proposal_id, 2, g1b, clean, op_id="diff-clean-material")
            self.assertEqual((clean_edit["proposal_revision"],
                              clean_edit["invalidated_approvals"]), (3, 1))
            batch3 = I.open_batch(env, ack["request_id"])
            self.assertEqual(I.group_of(batch3, "g1")["codes"], [])
            self.assertEqual(I.group_of(batch3, "g2")["codes"],
                             [{"code": "GROUP_DUPLICATE_CANDIDATE", "path": "group"}])

    def test_tmp_m_temp_id_creation_reference_admission_and_receipt(self) -> None:
        with l1_env("l1-rp01-tmpm") as env:
            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.temp_aligned_group(c, "g1", "Tmp-M")])
            self.assertEqual(result["outcome"], "proposal_committed")
            self.assertEqual(result["validation_state"], "valid")
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)["g1"]
            self.assertEqual((stored["status"], stored["codes"]), ("valid", []))
            groups = I.payload_groups(env, proposal_id)
            group = groups["g1"]
            self.assertEqual(group["operations"][0]["temp_id"], "Tmp-M")
            self.assertEqual({op["subject"]["temp_id"] for op in group["operations"][1:]},
                             {"Tmp-M"})
            shared, shared_codes = I.shared_validate(env, ctx, group, index=0)
            self.assertEqual((shared.status, shared_codes), ("valid", []))
            self.assertEqual(I.wp03_validate(env, ctx, group)["classification"], "accepted")
            batch = I.open_batch(env, ack["request_id"])
            grp = I.group_of(batch, "g1")
            self.assertEqual(grp["group"]["operations"][0]["temp_id"], "Tmp-M")
            self.assertEqual((grp["group_state"], grp["codes"]), ("pending_review", []))
            context_digest = env.one(
                "SELECT context_digest FROM proposal_request WHERE request_id = ?",
                ack["request_id"])
            payload = I.payload(env, proposal_id)
            expected_digest = bindings.group_digest(
                group_id=grp["group_id"], group_key="g1", proposal_id=proposal_id,
                proposal_revision=1, context_digest=context_digest, source=payload["source"],
                catalog_version=payload["catalog_version"], domain_id=env.domain,
                base=stored["base"], group=group)
            self.assertEqual(expected_digest, stored["group_digest"])
            self.assertEqual(expected_digest, grp["group_digest"])
            self.assertEqual(grp["pins"],
                             [{"object_id": o, "revision": r}
                              for o, r in sorted(I.wp02_pins(env, grp["group_id"]))])
            self.assertEqual(grp["base"], stored["base"])
            approved = I.decide(env, proposal_id, 1, grp, op_id="rp01-approve-tmpm")
            admitted = I.admit(env, proposal_id, 1, grp,
                               approved["approval"]["approval_id"], op_id="rp01-admit-tmpm")
            self.assertEqual(admitted["receipt"]["records"][0]["temp_id"], "Tmp-M")
            record_id = admitted["receipt"]["records"][0]["record_id"]
            relation = env.f.get_relation(
                actor=env.owner, domain_id=env.domain,
                relation_id=admitted["receipt"]["relations"][0]["relation_id"])
            self.assertEqual(relation["subject"]["record_id"], record_id)
            # A sibling-group temp reference fails closed through public WP03 edit.
            _cap2, _ack2, result2, ctx2 = I.commit_response(
                env, lambda c: [I.temp_aligned_group(c, "g1", "Tmp-M"),
                                I.valid_measure_group(c, "g2")])
            self.assertEqual(result2["outcome"], "proposal_committed")
            groups2 = I.payload_groups(env, result2["proposal_id"])
            batch2 = I.open_batch(env, _ack2["request_id"])
            g2b = I.group_of(batch2, "g2")
            escaped = copy.deepcopy(g2b["group"])
            escaped["operations"] = [escaped["operations"][1]]
            escaped["operations"][0]["subject"] = {"temp_id": "Tmp-M"}
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, result2["proposal_id"], 1, g2b, escaped, op_id="rp01-cross-group")
            self.assertEqual(cm.exception.code, "GROUP_INDEPENDENCE")
            self.assertEqual(cm.exception.detail.get("path"), "operations[0].subject")

    def test_assertion_anchor_equality_positive_distinct_and_derived_evidence(self) -> None:
        with l1_env("l1-rp01-anchor-positive") as env:
            _cap, _ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1")])
            group = I.payload_groups(env, result["proposal_id"])["g1"]
            relation = group["operations"][1]
            self.assertEqual(relation["field_evidence"]["$assertion"]["anchor"],
                             relation["anchor"])
            shared, codes = I.shared_validate(env, ctx, group, index=0)
            self.assertEqual((shared.status, codes), ("valid", []))
        with l1_env("l1-rp01-anchor-distinct") as env:
            _cap, _ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"),
                                I.distinct_assertion_anchor_group(c, "g2")])
            stored = I.wp02_states(env, result["proposal_id"])["g2"]
            self.assertEqual(stored["status"], "blocked")
            self.assertEqual([(c["class"], c["code"], c["path"]) for c in stored["codes"]],
                             [("block", "GROUP_ANCHOR", "operations[1].field_evidence")])
            groups = I.payload_groups(env, result["proposal_id"])
            others = I.group_temp_ids(groups, exclude_key="g2")
            shared, codes = I.shared_validate(env, ctx, groups["g2"], index=1,
                                             other_temp_ids=others)
            self.assertEqual(codes, [(c["class"], c["code"], c["path"]) for c in stored["codes"]])
            self.assertEqual((shared.primary.code, shared.primary.path),
                             ("GROUP_ANCHOR", "operations[1].field_evidence"))
            wp03 = I.wp03_validate(env, ctx, groups["g2"], other_temp_ids=others)
            self.assertEqual((wp03["code"], wp03["detail"].get("path")),
                             ("GROUP_ANCHOR", "operations[1].field_evidence"))
            relation = groups["g2"]["operations"][1]
            self.assertNotEqual(relation["anchor"], relation["field_evidence"]["$assertion"]["anchor"])
            text = ctx["source"]["text"]
            for a in (relation["anchor"], relation["field_evidence"]["$assertion"]["anchor"]):
                self.assertEqual(text[a["start"]:a["end"]], a["quote"])
        with l1_env("l1-rp01-anchor-derived") as env:
            _cap, _ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"),
                                I.derived_assertion_group(c, "g2")])
            stored = I.wp02_states(env, result["proposal_id"])["g2"]
            self.assertEqual((stored["status"], stored["codes"]), ("valid", []))
            group = I.payload_groups(env, result["proposal_id"])["g2"]
            assertion = group["operations"][1]["field_evidence"]["$assertion"]
            self.assertNotIn("anchor", assertion)
            self.assertEqual(assertion["basis"], "derived")
            shared, codes = I.shared_validate(env, ctx, group, index=1)
            self.assertEqual((shared.status, codes), ("valid", []))
            self.assertEqual(I.wp03_validate(env, ctx, group)["classification"], "accepted")
        with l1_env("l1-rp01-anchor-trusted") as env:
            def trusted_group(c):
                group = I.valid_measure_group(c, "g1")
                relation = group["operations"][1]
                name, entry = next(iter(c["trusted_context"].items()))
                relation["qualifiers"]["evidence_status"] = "stated"
                relation["field_evidence"]["$assertion"] = {
                    "basis": "trusted_context",
                    "context_ref": {"context_ref": name, "value": entry["value"]},
                    "certainty": "deterministic_normalization",
                    "epistemic_status": "reported",
                }
                return [group]

            _cap, _ack, result, ctx = I.commit_response(env, trusted_group)
            stored = I.wp02_states(env, result["proposal_id"])["g1"]
            self.assertEqual((stored["status"], stored["codes"]), ("valid", []))
            group = I.payload_groups(env, result["proposal_id"])["g1"]
            assertion = group["operations"][1]["field_evidence"]["$assertion"]
            self.assertEqual(assertion["basis"], "trusted_context")
            self.assertNotIn("anchor", assertion)
            shared, codes = I.shared_validate(env, ctx, group, index=0)
            self.assertEqual((shared.status, codes), ("valid", []))
            self.assertEqual(I.wp03_validate(env, ctx, group)["classification"], "accepted")

    def test_multiple_findings_primary_order_valid_siblings_and_all_blocked(self) -> None:
        with l1_env("l1-rp01-multi") as env:
            _cap, _ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"),
                                I.multiple_fault_group(c, "g2")])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("proposal_committed", "partially_blocked"))
            stored = I.wp02_states(env, result["proposal_id"])["g2"]
            groups = I.payload_groups(env, result["proposal_id"])
            others = I.group_temp_ids(groups, exclude_key="g2")
            shared, codes = I.shared_validate(env, ctx, groups["g2"], index=1,
                                             other_temp_ids=others)
            self.assertEqual(codes, [(c["class"], c["code"], c["path"]) for c in stored["codes"]])
            self.assertEqual(codes[0], ("block", "GROUP_SEMANTIC", "operations[0].label"))
            primary = shared.primary
            self.assertEqual((primary.code, primary.path),
                             ("GROUP_SEMANTIC", "operations[0].label"))
            wp03 = I.wp03_validate(env, ctx, groups["g2"], other_temp_ids=others)
            self.assertEqual((wp03["code"], wp03["detail"].get("path")),
                             ("GROUP_SEMANTIC", "operations[0].label"))
            batch = I.open_batch(env, _ack["request_id"])
            self.assertEqual(I.group_of(batch, "g1")["group_state"], "pending_review")
            self.assertEqual(I.group_of(batch, "g2")["group_state"], "blocked")
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, result["proposal_id"], 1, I.group_of(batch, "g1"),
                       I.multiple_fault_group(ctx, "g1"), op_id="rp01-multi-edit")
            self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                             ("GROUP_SEMANTIC", "operations[0].label"))
        with l1_env("l1-rp01-allblocked") as env:
            _cap, ack, result, _ctx = I.commit_response(
                env, lambda c: [I.missing_operation_anchor_group(c, "g1", 0)])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("held_persisted", "all_blocked"))
            self.assertIsNone(result["proposal_id"])
            self.assertEqual(result["groups"], [])
            self.assertEqual(env.count("proposal"), 0)
            rows = env.outcome(ack)
            self.assertEqual([(r[0], r[1]) for r in rows], [("held", "NO_REVIEWABLE_GROUP")])
            self.assertTrue(rows[0][2])

    def test_actual_wp02_blocked_summary_edit_fails_closed_without_promotion(self) -> None:
        with l1_env("l1-diff-blocked-edit") as env:
            cap, ack, result, _ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"), blocked_group("g2")])
            proposal_id = result["proposal_id"]
            before = I.wp02_states(env, proposal_id)["g2"]
            self.assertEqual(before["status"], "blocked")
            self.assertIn("GROUP_ANCHOR",
                          {c["code"] for c in before["codes"] if c["class"] == "block"})
            batch = I.open_batch(env, ack["request_id"])
            g2 = I.group_of(batch, "g2")
            new_g2 = copy.deepcopy(g2["group"])
            new_g2["summary"] = "summary-only edit of an actual WP02 blocked group"
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, g2, new_g2, op_id="diff-blocked-summary")
            self.assertEqual(cm.exception.code, "GROUP_ANCHOR")
            after = I.open_batch(env, ack["request_id"])
            self.assertEqual(I.group_of(after, "g2")["group_state"], "blocked")
            stored = I.wp02_states(env, proposal_id, 1)["g2"]
            self.assertEqual(stored["status"], "blocked")
            self.assertEqual(stored["codes"], before["codes"])
            self.assertEqual(env.one("SELECT current_revision FROM proposal WHERE proposal_id = ?",
                                     proposal_id), 1)

    def test_unresolved_mentions_presented_exactly_and_invalid_unresolved_fails_closed(self) -> None:
        with l1_env("l1-diff-unresolved") as env:
            cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1")],
                unresolved_fn=I.valid_unresolved)
            self.assertEqual(result["outcome"], "proposal_committed")
            payload = I.payload(env, result["proposal_id"])
            batch = I.open_batch(env, ack["request_id"])
            self.assertEqual(batch["unresolved"], payload["unresolved"])
            self.assertEqual(batch["unresolved"][0]["mention"], "noisy")
            self.assertEqual(batch["unresolved"][0]["reason"], "synthetic unresolved mention")
            a = batch["unresolved"][0]["anchor"]
            specimen_id = next(c["object_id"] for c in ctx["candidates"]
                               if c["type"] == "specimen")
            self.assertEqual(batch["unresolved"][0]["candidate_ids"], [specimen_id])
            source = env.f.get_source(actor=env.owner, domain_id=env.domain,
                                      source_id=batch["source"]["source_id"], revision=1)
            self.assertEqual(source["text"][a["start"]:a["end"]], a["quote"])
        with l1_env("l1-diff-unresolved-bad") as env:
            cap = env.ready("c1")

            def bad_fixture(delivery):
                ctx = delivery["context"]
                return proposal(ctx, [measure_group(ctx, "g1")], unresolved=[{
                    "mention": "noisy", "anchor": {"start": 0, "end": 5, "quote": "wrong"},
                    "reason": "synthetic invalid unresolved", "candidate_ids": [],
                }])

            env.register_fixture(bad_fixture)
            ack = env.received(cap)
            result = env.validate(ack)
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("request_consumed", "rejected"))
            self.assertEqual(env.outcome(ack), [("rejected", "RESP_SCHEMA", None)])
            self.assertEqual(env.count("proposal"), 0)

    def test_j1_cross_group_temp_context_is_consistent_for_public_paths(self) -> None:
        with l1_env("l1-rp02-j1") as env:
            _cap, ack, result, ctx = I.commit_response(env, I.cross_group_temp_groups)
            self.assertEqual(result["outcome"], "proposal_committed")
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)["g2"]
            expected = [("block", "GROUP_INDEPENDENCE", "operations[0].subject")]
            self.assertEqual([(c["class"], c["code"], c["path"]) for c in stored["codes"]],
                             expected)
            groups = I.payload_groups(env, proposal_id)
            others = I.group_temp_ids(groups, exclude_key="g2")
            _shared, shared_codes = I.shared_validate(
                env, ctx, groups["g2"], index=1, other_temp_ids=others)
            self.assertEqual(shared_codes, expected)
            batch = I.open_batch(env, ack["request_id"])
            g2 = I.group_of(batch, "g2")
            before = _table_counts(env)
            for decision in ("approve", "defer"):
                with self.assertRaises(PrimsError) as cm:
                    I.decide(env, proposal_id, 1, g2, decision=decision,
                             acknowledged=g2["codes"], op_id="rp02-j1-" + decision)
                self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                 ("GROUP_INDEPENDENCE", "operations[0].subject"))
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, g2, copy.deepcopy(groups["g2"]),
                       op_id="rp02-j1-edit")
            self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                             ("GROUP_INDEPENDENCE", "operations[0].subject"))
            self.assertEqual(_table_counts(env), before)

    def test_j2_edit_label_and_evidence_text_boundaries(self) -> None:
        def label(c, value):
            return I.label_group(c, "g1", value)

        def reason(c, value):
            return I.evidence_text_group(c, "g1", field="reason", value=value)

        def derivation(c, value):
            return I.evidence_text_group(c, "g1", field="derivation", value=value)

        cases = (
            ("label", label, "operations[0].label"),
            ("reason", reason, "operations[0].field_evidence"),
            ("derivation", derivation, "operations[0].field_evidence"),
        )
        good, over = "测" * 4000, "测" * 4001
        for name, builder, expected_path in cases:
            with self.subTest(field=name), l1_env("l1-rp02-j2-edit-" + name) as env:
                _cap, ack, result, ctx = I.commit_response(
                    env, lambda c: [measure_group(c, "g1")])
                proposal_id = result["proposal_id"]
                batch = I.open_batch(env, ack["request_id"])
                group = I.group_of(batch, "g1")
                before = _table_counts(env)
                with self.assertRaises(PrimsError) as cm:
                    I.edit(env, proposal_id, 1, group, builder(ctx, over),
                           op_id="rp02-j2-edit-over-" + name)
                self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                 ("GROUP_SEMANTIC", expected_path))
                self.assertEqual(_table_counts(env), before)
                edited = I.edit(env, proposal_id, 1, group, builder(ctx, good),
                                op_id="rp02-j2-edit-boundary-" + name)
                self.assertEqual(edited["proposal_revision"], 2)
                payload_group = I.payload_groups(env, proposal_id, 2)["g1"]
                if name == "label":
                    self.assertEqual(payload_group["operations"][0]["label"], good)
                else:
                    self.assertEqual(
                        payload_group["operations"][0]["field_evidence"]
                        ["attributes.occurred"][name], good)

    def test_j2_direct_wp02_text_boundaries_and_unicode_preservation(self) -> None:
        def label(c, text):
            return I.label_group(c, "g1", text)

        def reason(c, text):
            return I.evidence_text_group(c, "g1", field="reason", value=text)

        def derivation(c, text):
            return I.evidence_text_group(c, "g1", field="derivation", value=text)

        cases = (("label", label), ("reason", reason), ("derivation", derivation))
        value = "测" * 4000
        with l1_env("l1-rp02-j2-direct-boundary") as env:
            def boundary_group(c):
                group = measure_group(c, "g1")
                group["operations"][0]["label"] = value
                evidence = group["operations"][0]["field_evidence"]["attributes.occurred"]
                evidence["reason"] = value
                evidence["derivation"] = value
                return group

            _cap, ack, result, ctx = I.commit_response(env, lambda c: [boundary_group(c)])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("proposal_committed", "valid"))
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)["g1"]
            self.assertEqual((stored["status"], stored["codes"]), ("valid", []))
            group = I.payload_groups(env, proposal_id)["g1"]
            self.assertEqual(group["operations"][0]["label"], value)
            self.assertEqual(
                group["operations"][0]["field_evidence"]["attributes.occurred"]["reason"], value)
            self.assertEqual(
                group["operations"][0]["field_evidence"]["attributes.occurred"]["derivation"], value)
            shared, codes = I.shared_validate(env, ctx, group)
            self.assertEqual((shared.status, codes), ("valid", []))
            batch = I.open_batch(env, ack["request_id"])
            grp = I.group_of(batch, "g1")
            approved = I.decide(env, proposal_id, 1, grp, acknowledged=[],
                                op_id="rp02-j2-boundary-approve")
            admitted = I.admit(env, proposal_id, 1, grp,
                               approved["approval"]["approval_id"],
                               op_id="rp02-j2-boundary-admit")
            record = env.f.get_record(
                actor=env.owner, domain_id=env.domain,
                record_id=admitted["receipt"]["records"][0]["record_id"])
            self.assertEqual(record["label"], value)
            self.assertEqual(record["evidence"]["attributes.occurred"]["reason"], value)
            self.assertEqual(record["evidence"]["attributes.occurred"]["derivation"], value)
        for name, builder in cases:
            with self.subTest(overlong=name), l1_env("l1-rp02-j2-direct-" + name) as env:
                _cap, ack, result, _ctx = I.commit_response(
                    env, lambda c, builder=builder: [builder(c, "测" * 4001)])
                self.assertEqual((result["outcome"], result["validation_state"]),
                                 ("request_consumed", "rejected"))
                self.assertEqual(env.outcome(ack), [("rejected", "RESP_STRUCTURE", None)])
                self.assertEqual(env.count("proposal"), 0)

    def test_j2_nul_evidence_restored_and_residual_wp02_validity(self) -> None:
        # RP02 test ID retained; S01 closes the residual so WP02, shared and WP03 refuse.
        expected_path = "operations[0].field_evidence"
        for field in ("reason", "derivation"):
            with self.subTest(field=field), l1_env("l1-rp02-j2-nul-" + field) as env:
                value = "synthetic\x00" + field
                _cap, ack, result, ctx = I.commit_response(
                    env, lambda c: [I.valid_measure_group(c, "g1"),
                                    I.evidence_text_group(c, "g2", field=field, value=value)])
                self.assertEqual((result["outcome"], result["validation_state"]),
                                 ("proposal_committed", "partially_blocked"))
                proposal_id = result["proposal_id"]
                stored = I.wp02_states(env, proposal_id)
                self.assertEqual((stored["g1"]["status"], stored["g1"]["codes"]), ("valid", []))
                self.assertEqual(stored["g2"]["status"], "blocked")
                self.assertEqual(
                    [(c["class"], c["code"], c["path"]) for c in stored["g2"]["codes"]],
                    [("block", "GROUP_SEMANTIC", expected_path)])
                groups = I.payload_groups(env, proposal_id)
                others = I.group_temp_ids(groups, exclude_key="g2")
                shared, codes = I.shared_validate(
                    env, ctx, groups["g2"], index=1, other_temp_ids=others)
                self.assertEqual(codes, [("block", "GROUP_SEMANTIC", expected_path)])
                batch = I.open_batch(env, ack["request_id"])
                grp = I.group_of(batch, "g2")
                before = _table_counts(env)
                for decision in ("approve", "defer"):
                    with self.assertRaises(PrimsError) as cm:
                        I.decide(env, proposal_id, 1, grp, decision=decision,
                                 acknowledged=grp["codes"],
                                 op_id=f"rp02-j2-nul-{field}-{decision}")
                    self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                     ("GROUP_SEMANTIC", expected_path))
                with self.assertRaises(PrimsError) as cm:
                    I.edit(env, proposal_id, 1, grp, copy.deepcopy(groups["g2"]),
                           op_id="rp02-j2-nul-" + field + "-edit")
                self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                 ("GROUP_SEMANTIC", expected_path))
                self.assertEqual(_table_counts(env), before)
                self.assertEqual(
                    I.payload_groups(env, proposal_id)["g2"]["operations"][0]
                    ["field_evidence"]["attributes.occurred"][field], value)

    def test_j3_catalog_without_evidence_status_is_typed_refusal(self) -> None:
        with l1_env("l1-rp02-j3") as env:
            installed = I.install_catalog_without_evidence_status(env)
            version = "prims.catalog/l1-rp02-no-evidence-status"
            self.assertEqual(installed["receipt"]["catalog_version"], version)
            self.assertEqual(env.catalog_version(), version)
            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_used_instrument_group(c, "g1"),
                                I.relation_without_evidence_status_group(c, "g2")])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("proposal_committed", "partially_blocked"))
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)
            self.assertEqual((stored["g1"]["status"], stored["g1"]["codes"]), ("valid", []))
            self.assertEqual(stored["g2"]["status"], "blocked")
            self.assertEqual(
                [(c["class"], c["code"], c["path"]) for c in stored["g2"]["codes"]],
                [("block", "GROUP_SEMANTIC", "operations[1].qualifiers")])
            groups = I.payload_groups(env, proposal_id)
            group = groups["g2"]
            self.assertNotIn("evidence_status", group["operations"][1]["qualifiers"])
            others = I.group_temp_ids(groups, exclude_key="g2")
            shared, codes = I.shared_validate(env, ctx, group, index=1,
                                              other_temp_ids=others)
            self.assertEqual(codes, [("block", "GROUP_SEMANTIC", "operations[1].qualifiers")])
            batch = I.open_batch(env, ack["request_id"])
            grp = I.group_of(batch, "g2")
            before = _table_counts(env)
            for decision in ("approve", "defer"):
                with self.assertRaises(PrimsError) as cm:
                    I.decide(env, proposal_id, 1, grp, decision=decision,
                             acknowledged=grp["codes"],
                             op_id="rp02-j3-" + decision)
                self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                 ("GROUP_SEMANTIC", "operations[1].qualifiers"))
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, grp, copy.deepcopy(group),
                       op_id="rp02-j3-edit")
            self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                             ("GROUP_SEMANTIC", "operations[1].qualifiers"))
            self.assertEqual(_table_counts(env), before)
            self.assertNotIn(
                "evidence_status",
                I.payload_groups(env, proposal_id)["g2"]["operations"][1]["qualifiers"])

    def test_j2a_label_nul_shared_and_public_paths(self) -> None:
        expected = [("block", "GROUP_SEMANTIC", "operations[0].label")]
        with l1_env("l1-s01-j2a-mixed") as env:
            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"),
                                I.label_group(c, "g2", "x\x00y")])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("proposal_committed", "partially_blocked"))
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)
            self.assertEqual((stored["g1"]["status"], stored["g1"]["codes"]), ("valid", []))
            self.assertEqual(stored["g2"]["status"], "blocked")
            self.assertEqual(
                [(c["class"], c["code"], c["path"]) for c in stored["g2"]["codes"]], expected)
            groups = I.payload_groups(env, proposal_id)
            others = I.group_temp_ids(groups, exclude_key="g2")
            shared, codes = I.shared_validate(
                env, ctx, groups["g2"], index=1, other_temp_ids=others)
            self.assertEqual(codes, expected)
            batch = I.open_batch(env, ack["request_id"])
            g2 = I.group_of(batch, "g2")
            self.assertEqual(g2["group_state"], "blocked")
            before = _table_counts(env)
            for decision in ("approve", "defer"):
                with self.assertRaises(PrimsError) as cm:
                    I.decide(env, proposal_id, 1, g2, decision=decision,
                             acknowledged=g2["codes"], op_id="s01-j2a-" + decision)
                self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                 ("GROUP_SEMANTIC", "operations[0].label"))
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, g2, copy.deepcopy(groups["g2"]),
                       op_id="s01-j2a-edit-blocked")
            self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                             ("GROUP_SEMANTIC", "operations[0].label"))
            self.assertEqual(_table_counts(env), before)
        with l1_env("l1-s01-j2a-edit") as env:
            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1")])
            proposal_id = result["proposal_id"]
            batch = I.open_batch(env, ack["request_id"])
            group = I.group_of(batch, "g1")
            before = _table_counts(env)
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, group, I.label_group(ctx, "g1", "x\x00y"),
                       op_id="s01-j2a-edit-nul")
            self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                             ("GROUP_SEMANTIC", "operations[0].label"))
            self.assertEqual(_table_counts(env), before)
            good = "测量氧化镓薄膜"
            edited = I.edit(env, proposal_id, 1, group,
                            I.label_group(ctx, "g1", good), op_id="s01-j2a-edit-unicode")
            self.assertEqual(edited["proposal_revision"], 2)
            self.assertEqual(
                I.payload_groups(env, proposal_id, 2)["g1"]["operations"][0]["label"], good)

    def test_j3_missing_supplied_status_and_legal_catalog_controls(self) -> None:
        expected = [("block", "GROUP_SEMANTIC", "operations[1].qualifiers")]
        with l1_env("l1-s01-j3-supplied-missing") as env:
            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"),
                                I.relation_without_evidence_status_group(c, "g2")])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("proposal_committed", "partially_blocked"))
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)
            self.assertEqual((stored["g1"]["status"], stored["g1"]["codes"]), ("valid", []))
            self.assertEqual(
                [(c["class"], c["code"], c["path"]) for c in stored["g2"]["codes"]], expected)
            groups = I.payload_groups(env, proposal_id)
            others = I.group_temp_ids(groups, exclude_key="g2")
            _shared, codes = I.shared_validate(
                env, ctx, groups["g2"], index=1, other_temp_ids=others)
            self.assertEqual(codes, expected)
        with l1_env("s01-j3-cat-supplied") as env:
            installed = I.install_catalog_without_evidence_status(env)
            self.assertEqual(installed["receipt"]["catalog_version"],
                             "prims.catalog/l1-rp02-no-evidence-status")
            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_used_instrument_group(c, "g1"),
                                I.measure_group(c, "g2")])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("proposal_committed", "partially_blocked"))
            stored = I.wp02_states(env, result["proposal_id"])
            self.assertEqual(
                [(c["class"], c["code"], c["path"]) for c in stored["g2"]["codes"]], expected)
            self.assertEqual((stored["g1"]["status"], stored["g1"]["codes"]), ("valid", []))

    def test_s01_mixed_sibling_and_all_blocked_settlement(self) -> None:
        families = (
            ("j2_reason", False,
             lambda c: I.evidence_text_group(c, "g2", field="reason", value="x\x00y"),
             "operations[0].field_evidence"),
            ("j2_derivation", False,
             lambda c: I.evidence_text_group(c, "g2", field="derivation", value="x\x00y"),
             "operations[0].field_evidence"),
            ("j2a_label", False, lambda c: I.label_group(c, "g2", "x\x00y"),
             "operations[0].label"),
            ("j3_catalog", True,
             lambda c: I.relation_without_evidence_status_group(c, "g2"),
             "operations[1].qualifiers"),
        )
        for name, custom, invalid_builder, expected_path in families:
            with self.subTest(family=name, mode="mixed"), \
                    l1_env("l1-s01-mixed-" + name) as env:
                if custom:
                    I.install_catalog_without_evidence_status(env)
                valid_builder = (I.valid_used_instrument_group if custom
                                 else I.valid_measure_group)
                _cap, ack, result, ctx = I.commit_response(
                    env, lambda c, valid_builder=valid_builder,
                    invalid_builder=invalid_builder: [valid_builder(c, "g1"),
                                                      invalid_builder(c)])
                self.assertEqual((result["outcome"], result["validation_state"]),
                                 ("proposal_committed", "partially_blocked"))
                proposal_id = result["proposal_id"]
                stored = I.wp02_states(env, proposal_id)
                self.assertEqual((stored["g1"]["status"], stored["g1"]["codes"]),
                                 ("valid", []))
                expected = [("block", "GROUP_SEMANTIC", expected_path)]
                self.assertEqual(
                    [(c["class"], c["code"], c["path"]) for c in stored["g2"]["codes"]],
                    expected)
                groups = I.payload_groups(env, proposal_id)
                others = I.group_temp_ids(groups, exclude_key="g2")
                _shared, codes = I.shared_validate(
                    env, ctx, groups["g2"], index=1, other_temp_ids=others)
                self.assertEqual(codes, expected)
                batch = I.open_batch(env, ack["request_id"])
                g1 = I.group_of(batch, "g1")
                g2 = I.group_of(batch, "g2")
                self.assertEqual((g1["group_state"], g2["group_state"]),
                                 ("pending_review", "blocked"))
                before = {t: env.count(t) for t in
                          ("record", "relation", "field_evidence", "operation_anchor",
                           "group_admission", "proposal_revision")}
                approved = I.decide(env, proposal_id, 1, g1, acknowledged=[],
                                    op_id="s01-mixed-" + name + "-approve")
                admitted = I.admit(env, proposal_id, 1, g1,
                                   approved["approval"]["approval_id"],
                                   op_id="s01-mixed-" + name + "-admit")
                receipt = admitted["receipt"]
                self.assertEqual(receipt["schema"], "prims.admission.receipt/1")
                self.assertTrue(receipt["source_links"])
                self.assertEqual(len(receipt["records"]), 1)
                expected_relations = 1 if custom else 2
                self.assertEqual(len(receipt["relations"]), expected_relations)
                after = {t: env.count(t) for t in before}
                self.assertEqual(after["record"] - before["record"], 1)
                self.assertEqual(after["relation"] - before["relation"],
                                 expected_relations)
                self.assertEqual(after["group_admission"] - before["group_admission"], 1)
                self.assertGreater(after["field_evidence"] - before["field_evidence"], 0)
                self.assertGreater(after["operation_anchor"] - before["operation_anchor"], 0)
                self.assertEqual(
                    [(c["class"], c["code"], c["path"])
                     for c in I.wp02_states(env, proposal_id)["g2"]["codes"]],
                    expected)
                self.assertIsNone(env.one(
                    "SELECT 1 FROM group_admission WHERE group_id = ?", g2["group_id"]))
                reopened = I.open_batch(env, ack["request_id"])
                self.assertEqual(I.group_of(reopened, "g1")["group_state"], "admitted")
                self.assertEqual(I.group_of(reopened, "g2")["group_state"], "blocked")
            with self.subTest(family=name, mode="all_blocked"), \
                    l1_env("l1-s01-allblocked-" + name) as env:
                if custom:
                    I.install_catalog_without_evidence_status(env)
                _cap, ack, result, _ctx = I.commit_response(
                    env, lambda c, invalid_builder=invalid_builder: [invalid_builder(c)])
                _assert_all_blocked_durable(self, env, ack, result)

    def test_s01_combined_faults_primary_order(self) -> None:
        expected = [("block", "GROUP_SEMANTIC", "operations[0].label"),
                    ("block", "GROUP_ANCHOR", "operations[0].anchor")]
        with l1_env("l1-s01-combined") as env:
            def combined(c):
                group = I.label_group(c, "g2", "x\x00y")
                del group["operations"][0]["anchor"]
                return group

            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1"), combined(c)])
            self.assertEqual((result["outcome"], result["validation_state"]),
                             ("proposal_committed", "partially_blocked"))
            proposal_id = result["proposal_id"]
            stored = I.wp02_states(env, proposal_id)["g2"]
            self.assertEqual(
                [(c["class"], c["code"], c["path"]) for c in stored["codes"]], expected)
            groups = I.payload_groups(env, proposal_id)
            others = I.group_temp_ids(groups, exclude_key="g2")
            shared, codes = I.shared_validate(
                env, ctx, groups["g2"], index=1, other_temp_ids=others)
            self.assertEqual(codes, expected)
            self.assertEqual((shared.primary.code, shared.primary.path),
                             ("GROUP_SEMANTIC", "operations[0].label"))
            batch = I.open_batch(env, ack["request_id"])
            g2 = I.group_of(batch, "g2")
            before = _table_counts(env)
            for decision in ("approve", "defer"):
                with self.assertRaises(PrimsError) as cm:
                    I.decide(env, proposal_id, 1, g2, decision=decision,
                             acknowledged=g2["codes"], op_id="s01-combined-" + decision)
                self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                                 ("GROUP_SEMANTIC", "operations[0].label"))
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, g2, copy.deepcopy(groups["g2"]),
                       op_id="s01-combined-edit")
            self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                             ("GROUP_SEMANTIC", "operations[0].label"))
            self.assertEqual(_table_counts(env), before)
        with l1_env("l1-s01-combined-edit") as env:
            _cap, ack, result, ctx = I.commit_response(
                env, lambda c: [I.valid_measure_group(c, "g1")])
            proposal_id = result["proposal_id"]
            batch = I.open_batch(env, ack["request_id"])
            group = I.group_of(batch, "g1")
            bad = I.label_group(ctx, "g1", "测" * 4001)
            del bad["operations"][0]["anchor"]
            before = _table_counts(env)
            with self.assertRaises(PrimsError) as cm:
                I.edit(env, proposal_id, 1, group, bad, op_id="s01-combined-edit-4001")
            self.assertEqual((cm.exception.code, cm.exception.detail.get("path")),
                             ("GROUP_SEMANTIC", "operations[0].label"))
            self.assertEqual(_table_counts(env), before)

    def test_frozen_schema_interface_and_historical_receipt_identity(self) -> None:
        self.assertEqual(facade_mod.INTERFACE_REVISION, "wp01-i1/7")
        self.assertEqual(schema.schema_digest(),
                         "sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d")
        receipt = load_fixture("ds10/receipt.json")
        self.assertEqual(canonical.digest("prims.admission.receipt/1", receipt),
                         "sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9")


if __name__ == "__main__":
    unittest.main()
