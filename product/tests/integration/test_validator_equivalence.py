"""Differential WP02/WP03 validator and diagnostic behavior tests (synthetic only).

Each case is first run through the actual WP02 public facade validation path
(actual persisted diagnostics) and then through the actual WP03
``validate_group_content`` path with the identical persisted group, context,
installed catalog, candidate snapshot and source.  The matrix records where the
bounded implementations agree and where diagnostic path/code differences remain
for the joint gate (F-6) and any required shared-validator change request.
"""

from __future__ import annotations

import copy
import unittest

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.service import facade as facade_mod
from prims.store import schema
from tests.support import load_fixture
from tests.integration import support as I
from tests.wp02.wp02_support.l1kit import blocked_group, l1_env, measure_group, proposal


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
            "blocked_anchor": (
                lambda c: [I.valid_measure_group(c, "g1"), blocked_group("g2")],
                ("GROUP_ANCHOR", "operations[0].anchor", "GROUP_ANCHOR", "operations.0"),
            ),
            "pending": (
                lambda c: [I.valid_measure_group(c, "g1"), I.pending_group(c, "g2")],
                ("GROUP_SEMANTIC", "operations[1].qualifiers", "GROUP_SEMANTIC",
                 "pending_not_supported"),
            ),
            "missing_type": (
                lambda c: [I.valid_measure_group(c, "g1"), I.missing_type_group(c, "g2")],
                ("GROUP_SEMANTIC", "operations[0].type", "GROUP_SEMANTIC", "type"),
            ),
            "bad_attribute": (
                lambda c: [I.valid_measure_group(c, "g1"), I.bad_attribute_group(c, "g2")],
                ("GROUP_SEMANTIC", "operations[0].attributes", "GROUP_SEMANTIC", "attributes"),
            ),
            "missing_evidence": (
                lambda c: [I.valid_measure_group(c, "g1"), I.missing_evidence_group(c, "g2")],
                ("GROUP_SEMANTIC", "operations[0].field_evidence", "GROUP_SEMANTIC",
                 "operations.0"),
            ),
            "undisclosed_pin": (
                lambda c: [I.valid_measure_group(c, "g1"), I.undisclosed_pin_group(c, "g2")],
                ("GROUP_REF_UNAVAILABLE", "operations[1].object", "GROUP_REF_UNAVAILABLE",
                 "operations.1"),
            ),
            "duplicate_temp": (
                lambda c: [I.valid_measure_group(c, "g1"), I.duplicate_temp_group(c, "g2")],
                ("GROUP_TEMP_DUPLICATE", "operations[3].temp_id", "GROUP_TEMP_DUPLICATE",
                 "operations"),
            ),
            "missing_anchor": (
                lambda c: [I.valid_measure_group(c, "g1"), I.missing_anchor_group(c, "g2")],
                ("GROUP_ANCHOR", "operations[0].anchor", "GROUP_SEMANTIC", "operations.0"),
            ),
        }
        observed = {}
        for name, (builder, _expected) in matrix.items():
            with self.subTest(name=name), l1_env("l1-diff-" + name) as env:
                _cap, _ack, result, ctx = I.commit_response(env, builder)
                self.assertEqual(result["outcome"], "proposal_committed")
                stored = I.wp02_states(env, result["proposal_id"])["g2"]
                self.assertEqual(stored["status"], "blocked")
                block_entries = [c for c in stored["codes"] if c["class"] == "block"]
                self.assertTrue(block_entries)
                wp02 = block_entries[0]
                wp03 = I.wp03_validate(env, ctx, I.payload_groups(env, result["proposal_id"])["g2"])
                self.assertEqual(wp03["classification"], "refused")
                observed[name] = (wp02["code"], wp02["path"], wp03["code"],
                                  wp03["detail"].get("path"))
        for name, (_builder, expected) in matrix.items():
            # Current deterministic behavior is asserted explicitly so the
            # diagnostic-code/path differences cannot be silently hidden.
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
            wp03 = I.wp03_validate(env, ctx, I.payload_groups(env, result["proposal_id"])["g2"])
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

    def test_frozen_schema_interface_and_historical_receipt_identity(self) -> None:
        self.assertEqual(facade_mod.INTERFACE_REVISION, "wp01-i1/7")
        self.assertEqual(schema.schema_digest(),
                         "sha256:c1ab510bb5e5c2cf3ff41388bfb331210e8e52180dd2c47ffedfd262358f3b6d")
        receipt = load_fixture("ds10/receipt.json")
        self.assertEqual(canonical.digest("prims.admission.receipt/1", receipt),
                         "sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9")


if __name__ == "__main__":
    unittest.main()
