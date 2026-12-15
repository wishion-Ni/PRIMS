"""R1-L1-02-A01: raw reception, unbound holds, every RD-05 outcome, sibling groups, rollback and replay."""

from __future__ import annotations

import dataclasses
import json
import unittest
from unittest import mock

from prims.ai import persisted
from prims.core import bindings, canonical, pins
from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service import request as svc
from wp02_support.l1kit import (SOURCE_TEXT, anchor, blocked_group, l1_env, measure_group, proposal, unknown_attr,
                                unknown_evidence)


def code_of(test, fn, *args, **kw):
    with test.assertRaises(PrimsError) as caught:
        fn(*args, **kw)
    return caught.exception.code


def dispatched_with(e, cap, build):
    """Dispatch, then replace the synthetic response by ``build(context)``; returns (ack, raw)."""
    ack = e.dispatched(cap)
    svc.take_dev_fixture_response(e.store, ack["attempt_id"])
    return ack, build(e.context_of(ack))


class RawReceptionTests(unittest.TestCase):
    def test_matched_raw_is_stored_once_with_its_digest_and_no_verdict(self):
        with l1_env("raw1") as e:
            cap = e.ready()
            ack = e.dispatched(cap)
            raw = svc.take_dev_fixture_response(e.store, ack["attempt_id"])
            res = e.f.store_raw_response(e.raw_msg(ack, raw))
            row = e.rows("SELECT attempt_state, raw_sha256, raw_bytes FROM request_attempt WHERE attempt_id = ?",
                         ack["attempt_id"])[0]
            self.assertEqual((row[0], row[1], bytes(row[2])), ("response_received", canonical.raw_sha256(raw), raw))
            self.assertEqual(res["raw_size"], len(raw))
            self.assertEqual((e.count("held_response"), e.count("request_outcome"), e.count("proposal")), (0, 0, 0))

    def test_duplicate_raw_is_inert_and_keeps_the_first_bytes(self):
        with l1_env("raw2") as e:
            ack = e.received(e.ready())
            before = e.counts()
            first = bytes(e.rows("SELECT raw_bytes FROM request_attempt WHERE attempt_id = ?",
                                 ack["attempt_id"])[0][0])
            self.assertEqual(code_of(self, e.f.store_raw_response, e.raw_msg(ack, b'{"other": 1}')),
                             "REQ_ALREADY_RESPONDED")
            self.assertEqual(e.counts(), before)
            self.assertEqual(bytes(e.rows("SELECT raw_bytes FROM request_attempt WHERE attempt_id = ?",
                                          ack["attempt_id"])[0][0]), first)

    def test_unmatched_attempt_is_held_unbound_before_any_parse(self):
        with l1_env("raw3") as e:
            cap = e.ready()
            ack = e.dispatched(cap)
            raw = b"this is not even json"
            bogus = {"actor": e.owner, "domain_id": e.domain, "request_id": new_id("req"),
                     "attempt_id": new_id("att"), "raw": raw}
            before = e.counts()
            self.assertEqual(code_of(self, e.f.store_raw_response, bogus), "REC_ATTEMPT_NOT_FOUND")
            [(claimed, reason, requested, sha, stored)] = e.rows(
                "SELECT claimed_request_id, reason_code, requested_instance, raw_sha256, raw_bytes "
                "FROM held_response")
            self.assertEqual((claimed, reason, requested), (None, "REC_ATTEMPT_NOT_FOUND", None))
            self.assertEqual((sha, bytes(stored)), (canonical.raw_sha256(raw), raw))
            self.assertEqual(e.count("held_response"), before["held_response"] + 1)
            self.assertEqual((e.count("request_outcome"), e.count("proposal")), (0, 0))
            # the matched attempt is untouched
            self.assertEqual(e.attempt_state(ack), "dispatched")

    def test_never_sent_attempt_is_held_not_stored(self):
        with l1_env("raw4") as e:
            ack = e.prepared(e.ready())  # prepared, never dispatched
            self.assertEqual(code_of(self, e.f.store_raw_response, e.raw_msg(ack, b"{}")), "REC_ATTEMPT_NOT_FOUND")
            self.assertEqual(e.attempt_state(ack), "prepared")
            [(claimed, reason)] = e.rows("SELECT claimed_request_id, reason_code FROM held_response")
            self.assertEqual((claimed, reason), (ack["request_id"], "REC_ATTEMPT_NOT_FOUND"))
            self.assertEqual(e.count("request_outcome"), 0)
            # the unbound hold is retrievable through the facade and attributed to the request that exists
            view = e.f.get_held(actor=e.owner, domain_id=e.domain, request_id=ack["request_id"])
            self.assertEqual(view["reason_code"], "REC_ATTEMPT_NOT_FOUND")

    @staticmethod
    def relineaged():
        """Present every loaded attempt as belonging to an older lineage/instance.

        I-1 has no restore/promote path that yields a second lineage inside one store, and the kernel refuses a
        writer identity that differs from the store's own, so the attempt rows are re-presented through the
        service's single bundle-load seam (the WP01 trigger tests cover the schema side of REC_OLD_LINEAGE).
        """
        original = svc._load_bundle

        def patched(conn, domain_id, request_id):
            b = original(conn, domain_id, request_id)
            if b is None:
                return None
            att = dataclasses.replace(b.attempt, lineage_id=new_id("lin"), store_instance_id=new_id("inst"))
            return dataclasses.replace(b, attempt=att)

        return mock.patch.object(svc, "_load_bundle", patched)

    def test_old_lineage_response_is_held_without_a_fabricated_binding(self):
        with l1_env("raw5") as e:
            cap = e.ready()
            ack = e.dispatched(cap)
            raw = svc.take_dev_fixture_response(e.store, ack["attempt_id"])
            msg = e.raw_msg(ack, raw)
            with self.relineaged():
                self.assertEqual(code_of(self, e.f.store_raw_response, msg), "REC_OLD_LINEAGE")
            [(claimed, reason, requested, current)] = e.rows(
                "SELECT claimed_request_id, reason_code, requested_instance, current_instance FROM held_response")
            self.assertEqual((claimed, reason), (ack["request_id"], "REC_OLD_LINEAGE"))
            self.assertNotEqual(requested, ack["store_instance_id"])  # the older instance, as claimed by the row
            self.assertEqual(current, ack["store_instance_id"])
            self.assertEqual(e.attempt_state(ack), "dispatched")  # never advanced by an old-lineage response
            self.assertEqual(e.count("request_outcome"), 0)
            # the unbound hold never becomes a request outcome; validate / decode refuse an old-lineage attempt
            e.f.store_raw_response(e.raw_msg(ack, raw))
            with self.relineaged():
                self.assertEqual(code_of(self, e.f.validate_proposal, e.ref(ack)), "REC_OLD_LINEAGE")
                self.assertEqual(code_of(self, e.f.decode_response, e.ref(ack)), "REC_OLD_LINEAGE")
            self.assertEqual(e.count("request_outcome"), 0)

    def test_oversized_raw_is_refused_without_a_write(self):
        with l1_env("raw6") as e:
            ack = e.dispatched(e.ready())
            before = e.counts()
            self.assertEqual(code_of(self, e.f.store_raw_response, e.raw_msg(ack, b"x" * ((1 << 20) + 1))),
                             "RESP_STRUCTURE")
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.attempt_state(ack), "dispatched")

    def test_late_raw_after_dispatch_without_a_response_is_still_matched(self):
        with l1_env("raw7") as e:
            cap = e.ready(fixture=lambda d: None)  # no response during delivery; it arrives later
            ack = e.dispatched(cap)
            self.assertEqual(e.attempt_state(ack), "dispatched")
            ctx = e.context_of(ack)
            res = e.f.store_raw_response(e.raw_msg(ack, proposal(ctx, [measure_group(ctx)])))
            self.assertEqual(res["attempt_state"], "response_received")
            self.assertEqual(e.validate(ack)["outcome"], "proposal_committed")

    def test_decode_response_is_pure_and_typed(self):
        with l1_env("raw8") as e:
            cap = e.ready()
            ack, raw = dispatched_with(e, cap, lambda ctx: b"not json at all")
            e.f.store_raw_response(e.raw_msg(ack, raw))
            before = e.counts()
            self.assertEqual(code_of(self, e.f.decode_response, e.ref(ack)), "RESP_STRUCTURE")
            self.assertEqual(e.counts(), before)
            # nothing decodes before a response is stored
            ack2 = e.prepared(cap)
            self.assertEqual(code_of(self, e.f.decode_response, e.ref(ack2)), "REQ_NOT_FOUND_OR_DENIED")


class OutcomeMatrixTests(unittest.TestCase):
    def settle(self, label, build):
        """Run the lifecycle with ``build(context) -> bytes`` as the response; returns (env-context-manager pieces)."""
        raise NotImplementedError

    def run_case(self, label, build, check):
        with l1_env(label) as e:
            cap = e.ready()
            ack, raw = dispatched_with(e, cap, build)
            e.f.store_raw_response(e.raw_msg(ack, raw))
            res = e.validate(ack)
            check(e, ack, raw, res)

    def test_wrong_source_echo_is_held_req_source(self):
        def check(e, ack, raw, res):
            self.assertEqual((res["outcome"], res["validation_state"]), ("held_persisted", "held"))
            [(o, c, h)] = e.outcome(ack)
            self.assertEqual((o, c), ("held", "REQ_SOURCE"))
            self.assertEqual(bytes(e.rows("SELECT raw_bytes FROM held_response WHERE held_id = ?", h)[0][0]), raw)
            self.assertEqual(e.count("proposal"), 0)
        self.run_case("rd_src", lambda ctx: proposal(ctx, [measure_group(ctx)], source={
            "source_id": new_id("src"), "revision": 1, "text_sha256": ctx["source"]["text_sha256"]}), check)

    def test_request_echo_mismatch_is_held_req_binding_with_claimed_id(self):
        other = new_id("req")

        def check(e, ack, raw, res):
            [(o, c, h)] = e.outcome(ack)
            self.assertEqual((o, c), ("held", "REQ_BINDING"))
            self.assertEqual(e.rows("SELECT claimed_request_id, reason_code FROM held_response WHERE held_id = ?",
                                    h)[0], (other, "REQ_BINDING"))
            view = e.f.get_held(actor=e.owner, domain_id=e.domain, request_id=ack["request_id"])
            self.assertEqual((view["held_id"], view["claimed_request_id"], view["request_matched"]),
                             (h, other, False))
        self.run_case("rd_bind", lambda ctx: proposal(ctx, [measure_group(ctx)], request_id=other), check)

    def test_text_hash_mismatch_is_rejected_source_integrity(self):
        def check(e, ack, raw, res):
            self.assertEqual((res["outcome"], res["validation_state"]), ("request_consumed", "rejected"))
            self.assertEqual(e.outcome(ack), [("rejected", "RESP_SOURCE_INTEGRITY", None)])
            self.assertEqual((e.count("held_response"), e.count("proposal")), (0, 0))
            self.assertEqual(e.attempt_state(ack), "response_received")
        self.run_case("rd_hash", lambda ctx: proposal(ctx, [measure_group(ctx)], source={
            "source_id": ctx["source"]["source_id"], "revision": 1, "text_sha256": "sha256:" + "0" * 64}), check)

    def test_wrong_domain_is_rejected_domain(self):
        def check(e, ack, raw, res):
            self.assertEqual(e.outcome(ack), [("rejected", "RESP_DOMAIN", None)])
            self.assertEqual((e.count("held_response"), e.count("proposal")), (0, 0))
        self.run_case("rd_dom", lambda ctx: proposal(ctx, [measure_group(ctx)], domain_id=new_id("dom")), check)

    def test_malformed_response_is_rejected_structure(self):
        def check(e, ack, raw, res):
            self.assertEqual(e.outcome(ack), [("rejected", "RESP_STRUCTURE", None)])
        self.run_case("rd_struct", lambda ctx: b"{not json", check)

    def test_schema_violation_is_rejected_schema(self):
        def check(e, ack, raw, res):
            self.assertEqual(e.outcome(ack), [("rejected", "RESP_SCHEMA", None)])
        self.run_case("rd_schema", lambda ctx: proposal(ctx, [measure_group(ctx)], surprise=1), check)

    def test_all_blocked_groups_are_held_no_reviewable_group(self):
        def check(e, ack, raw, res):
            self.assertEqual((res["outcome"], res["validation_state"]), ("held_persisted", "all_blocked"))
            self.assertEqual((res["proposal_id"], res["groups"]), (None, []))
            [(o, c, h)] = e.outcome(ack)
            self.assertEqual((o, c), ("held", "NO_REVIEWABLE_GROUP"))
            self.assertEqual(bytes(e.rows("SELECT raw_bytes FROM held_response WHERE held_id = ?", h)[0][0]), raw)
            self.assertEqual((e.count("proposal"), e.count("group_state"), e.count("group_pin")), (0, 0, 0))
        self.run_case("rd_blocked", lambda ctx: proposal(ctx, [blocked_group()]), check)

    def test_valid_sibling_is_retained_beside_a_blocked_group(self):
        def check(e, ack, raw, res):
            self.assertEqual((res["outcome"], res["validation_state"]), ("proposal_committed", "partially_blocked"))
            states = {g["group_key"]: g for g in res["groups"]}
            self.assertEqual([g["group_key"] for g in res["groups"]], ["g1", "g2"])  # payload order
            self.assertEqual(states["g1"]["group_state"], "valid")
            self.assertEqual(states["g2"]["group_state"], "blocked")
            self.assertTrue(states["g2"]["codes"])
            self.assertEqual(e.outcome(ack), [("committed", None, None)])
            self.assertEqual(e.count("proposal_group"), 2)
            self.assertEqual(e.count("group_state"), 2)
            pid = res["proposal_id"]
            payload = json.loads(e.one("SELECT payload_canonical FROM proposal_revision WHERE proposal_id = ?", pid))
            self.assertEqual([g["group_key"] for g in payload["groups"]], ["g1", "g2"])  # blocked group kept in payload
            # blocked group: no pins, empty base, persisted block diagnostics in the exact representation
            gid = states["g2"]["group_id"]
            self.assertEqual(e.rows("SELECT object_id FROM group_pin WHERE group_id = ?", gid), [])
            base_text, status, codes_text, gdigest = e.rows(
                "SELECT base_canonical, validation_status, codes, group_digest FROM group_state "
                "WHERE group_id = ?", gid)[0]
            self.assertEqual((base_text, status), ("{}", "blocked"))
            entries = json.loads(codes_text)
            self.assertTrue(entries and all(set(x) == {"class", "code", "path", "detail"} for x in entries))
            self.assertEqual(entries[0]["class"], "block")
            self.assertEqual(persisted.outward_codes(entries), states["g2"]["codes"])
            self.assertEqual(gdigest, bindings.group_digest(
                group_id=gid, group_key="g2", proposal_id=pid, proposal_revision=1,
                context_digest=ack["context_digest"], source=payload["source"],
                catalog_version=payload["catalog_version"], domain_id=e.domain, base={}, group=payload["groups"][1]))
            # the valid sibling keeps all its pins
            gid1 = states["g1"]["group_id"]
            self.assertEqual(len(e.rows("SELECT object_id FROM group_pin WHERE group_id = ?", gid1)), 2)
        self.run_case("rd_sib", lambda ctx: proposal(ctx, [measure_group(ctx), blocked_group()]), check)

    def test_pinless_valid_group_has_an_empty_pin_set_and_base(self):
        # a group relating no existing candidate pins nothing; its base is the empty derivation
        def build(ctx):
            g = measure_group(ctx)
            g["operations"] = [g["operations"][0]]
            return proposal(ctx, [g])

        def check(e, ack, raw, res):
            [grp] = res["groups"]
            self.assertEqual(grp["group_state"], "valid")
            self.assertEqual(e.rows("SELECT object_id FROM group_pin WHERE group_id = ?", grp["group_id"]), [])
            self.assertEqual(e.one("SELECT base_canonical FROM group_state WHERE group_id = ?", grp["group_id"]),
                             canonical.canonical_text(pins.derive_base([])))
        self.run_case("rd_nopin", build, check)

    def test_unresolved_mentions_stay_in_the_canonical_payload(self):
        def build(ctx):
            return proposal(ctx, [measure_group(ctx)], unresolved=[{
                "mention": "noisy", "anchor": anchor(SOURCE_TEXT, "noisy"),
                "reason": "source states an impression only", "candidate_ids": []}])

        def check(e, ack, raw, res):
            payload = json.loads(e.one("SELECT payload_canonical FROM proposal_revision WHERE proposal_id = ?",
                                       res["proposal_id"]))
            self.assertEqual([u["mention"] for u in payload["unresolved"]], ["noisy"])
        self.run_case("rd_unres", build, check)


class FailClosedGateTests(unittest.TestCase):
    """OD-2: interval and actual-use shapes are never accepted at L1; they block the group with a safe locator."""

    @staticmethod
    def interval_group(ctx, key="gi"):
        g = measure_group(ctx, key)
        a = anchor(SOURCE_TEXT, "once")
        g["operations"][0]["attributes"]["occurred"] = {
            "kind": "interval", "start": {"unknown": True, "reason": "not stated"},
            "end": {"unknown": True, "reason": "not stated"}, "status": "reported"}
        g["operations"][0]["field_evidence"]["attributes.occurred"] = {
            "basis": "source_anchor", "anchor": a, "certainty": "explicit_statement", "epistemic_status": "reported"}
        return g

    def test_interval_group_is_blocked_with_a_safe_locator_beside_a_valid_sibling(self):
        with l1_env("gate1") as e:
            cap = e.ready()
            ack, raw = dispatched_with(e, cap, lambda ctx: proposal(ctx, [measure_group(ctx),
                                                                          self.interval_group(ctx)]))
            e.f.store_raw_response(e.raw_msg(ack, raw))
            res = e.validate(ack)
            self.assertEqual(res["validation_state"], "partially_blocked")
            blocked = [g for g in res["groups"] if g["group_state"] == "blocked"]
            self.assertEqual(len(blocked), 1)
            self.assertIn({"code": "GROUP_SEMANTIC", "path": "interval_checks_unavailable"}, blocked[0]["codes"])
            entries = json.loads(e.one("SELECT codes FROM group_state WHERE group_id = ?", blocked[0]["group_id"]))
            self.assertEqual(entries[-1]["class"], "block")
            self.assertEqual(e.rows("SELECT object_id FROM group_pin WHERE group_id = ?", blocked[0]["group_id"]), [])

    def test_only_interval_group_is_held_not_admitted(self):
        with l1_env("gate2") as e:
            cap = e.ready()
            ack, raw = dispatched_with(e, cap, lambda ctx: proposal(ctx, [self.interval_group(ctx)]))
            e.f.store_raw_response(e.raw_msg(ack, raw))
            res = e.validate(ack)
            self.assertEqual(res["validation_state"], "all_blocked")
            self.assertEqual(e.outcome(ack)[0][:2], ("held", "NO_REVIEWABLE_GROUP"))
            self.assertEqual((e.count("proposal"), e.count("group_state")), (0, 0))

    def test_pending_participant_is_never_accepted(self):
        with l1_env("gate3") as e:
            cap = e.ready()

            def build(ctx):
                g = measure_group(ctx)
                g["operations"][2]["qualifiers"]["evidence_status"] = "pending"
                g["operations"][2]["object"] = {"unresolved_participant": True}
                return proposal(ctx, [g, measure_group(ctx, "g2")])

            ack, raw = dispatched_with(e, cap, build)
            e.f.store_raw_response(e.raw_msg(ack, raw))
            res = e.validate(ack)
            states = {g["group_key"]: g for g in res["groups"]}
            self.assertEqual(states["g1"]["group_state"], "blocked")  # positive pending is deferred (RD-01C)
            self.assertEqual(states["g2"]["group_state"], "valid")    # the sibling is retained
            self.assertTrue(all(c["code"] == "GROUP_SEMANTIC" for c in states["g1"]["codes"]))
            self.assertEqual(e.rows("SELECT object_id FROM group_pin WHERE group_id = ?",
                                    states["g1"]["group_id"]), [])


class RollbackAndReplayTests(unittest.TestCase):
    def test_failed_settlement_rolls_back_completely_and_can_be_retried(self):
        with l1_env("rb1") as e:
            ack = e.received(e.ready())
            before = e.counts()
            with mock.patch.object(persisted, "group_codes", side_effect=RuntimeError("injected")):
                with self.assertRaises(RuntimeError):
                    e.validate(ack)
            self.assertEqual(e.counts(), before)  # nothing persisted, not even a held row or an outcome
            self.assertEqual(e.attempt_state(ack), "response_received")
            self.assertEqual(e.outcome(ack), [])
            self.assertEqual(e.validate(ack)["outcome"], "proposal_committed")  # replay settles exactly once
            self.assertEqual(e.count("proposal"), 1)

    def test_constraint_failure_inside_the_commit_rolls_back(self):
        with l1_env("rb2") as e:
            ack = e.received(e.ready())
            before = e.counts()
            real = bindings.group_digest

            def broken(**kw):
                return "not-a-digest"  # violates the group_state digest CHECK after proposal rows were written

            with mock.patch.object(bindings, "group_digest", broken):
                self.assertIsInstance(code_of(self, e.validate, ack), str)
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.outcome(ack), [])
            self.assertEqual(e.validate(ack)["outcome"], "proposal_committed")

    def test_inconsistent_scope_denies_without_any_write(self):
        with l1_env("rb4") as e:
            ack = e.received(e.ready())
            before = e.counts()
            real = svc._snapshot

            def skewed(store, r):
                return dataclasses.replace(real(store, r), scope_ok=False)

            with mock.patch.object(svc, "_snapshot", skewed):
                self.assertEqual(code_of(self, e.validate, ack), "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.outcome(ack), [])

    def test_dispatch_rolls_back_when_delivery_state_write_fails(self):
        with l1_env("rb3") as e:
            ack = e.prepared(e.ready())
            before = e.counts()
            real = svc._predispatch_decision

            def boom(*a, **k):
                raise RuntimeError("injected")

            with mock.patch.object(svc, "_predispatch_decision", boom):
                with self.assertRaises(RuntimeError):
                    e.f.request_proposal(e.ref(ack))
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.attempt_state(ack), "prepared")
            self.assertEqual(e.fixture_calls, [])


if __name__ == "__main__":
    unittest.main()
