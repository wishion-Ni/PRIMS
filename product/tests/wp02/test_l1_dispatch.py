"""R1-L1-02-A01: dispatch, revocation, staleness, timeout/unknown, duplicate/late and no-resend behaviour."""

from __future__ import annotations

import unittest

from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service import request as svc
from wp02_support.l1kit import SOURCE_TEXT, l1_env, measure_group, proposal


def code_of(test, fn, *args, **kw):
    with test.assertRaises(PrimsError) as caught:
        fn(*args, **kw)
    return caught.exception.code


class PreDispatchTests(unittest.TestCase):
    def assert_not_sent(self, e, ack, code):
        self.assertEqual(e.attempt_state(ack), "not_sent")
        self.assertEqual(e.outcome(ack), [("not_sent", code, None)])
        self.assertEqual(e.count("held_response"), 0)
        self.assertEqual(e.count("proposal"), 0)
        self.assertEqual(e.fixture_calls, [])  # nothing was delivered
        # a consumed request is never resent and never reopened
        self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_NOT_SENDABLE")
        self.assertEqual(code_of(self, e.f.cancel_enrichment, actor=e.owner, domain_id=e.domain,
                                 attempt_id=ack["attempt_id"]), "REQ_NOT_SENDABLE")
        self.assertEqual(e.fixture_calls, [])

    def test_source_revised_before_dispatch_is_not_sent_context_stale(self):
        with l1_env("pre_src") as e:
            cap = e.ready()
            ack = e.prepared(cap)
            e.correct(cap["source_id"], 1, SOURCE_TEXT + " Added later.")
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_CONTEXT_STALE")
            self.assert_not_sent(e, ack, "REQ_CONTEXT_STALE")

    def test_catalog_replaced_before_dispatch_is_not_sent_context_stale(self):
        with l1_env("pre_cat") as e:
            ack = e.prepared(e.ready())
            e.install_catalog_2()
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_CONTEXT_STALE")
            self.assert_not_sent(e, ack, "REQ_CONTEXT_STALE")

    def test_route_revision_changed_before_dispatch_is_not_sent_binding(self):
        with l1_env("pre_route") as e:
            ack = e.prepared(e.ready())
            rid, _ = e.route_id, 1
            e.seed_route(route_id=rid)  # revision 2 of the same route: the request pinned revision 1
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_BINDING")
            self.assert_not_sent(e, ack, "REQ_BINDING")

    def test_policy_revised_without_regrant_is_denied_and_writes_nothing(self):
        with l1_env("pre_pol") as e:
            ack = e.prepared(e.ready())
            e.revise_policy()  # route-bound ai_egress is never carried to the new policy revision
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.attempt_state(ack), "prepared")
            self.assertEqual(e.fixture_calls, [])

    def test_policy_revised_and_regranted_changes_the_authority_digest(self):
        with l1_env("pre_pol2") as e:
            ack = e.prepared(e.ready())
            e.revise_policy()
            e.revoke_egress()
            e.grant_egress(e.route_id, 1)  # exact current authority again, but the digest preimage moved
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_BINDING")
            self.assert_not_sent(e, ack, "REQ_BINDING")

    def test_revoked_egress_is_denied_without_any_write_and_recovers_on_regrant(self):
        with l1_env("pre_rev") as e:
            ack = e.prepared(e.ready())
            e.revoke_egress()
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.attempt_state(ack), "prepared")
            self.assertEqual(e.fixture_calls, [])
            # a new exact grant restores the right to send this still-prepared attempt
            e.grant_egress(e.route_id, 1)
            self.assertEqual(e.f.request_proposal(e.ref(ack))["attempt_state"], "dispatched")

    def test_enrichment_is_denied_without_current_egress(self):
        with l1_env("req_rev") as e:
            cap = e.ready()
            e.revoke_egress()
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_enrichment, e.enrichment(cap["source_id"])),
                             "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)

    def test_suspended_route_is_refused_without_a_write(self):
        with l1_env("pre_susp") as e:
            ack = e.prepared(e.ready())
            before = e.counts()
            with e.route_status("suspended"):
                self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_NOT_SENDABLE")
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.fixture_calls, [])

    def test_missing_fixture_transport_is_refused_without_a_write(self):
        with l1_env("pre_nofx") as e:
            ack = e.prepared(e.ready())
            svc.unregister_dev_fixture_transport(e.store, e.route_id)
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_NOT_SENDABLE")
            self.assertEqual(e.counts(), before)

    def test_unknown_or_foreign_attempt_is_uniformly_not_found(self):
        with l1_env("pre_nf") as e:
            ack = e.prepared(e.ready())
            bogus = dict(e.ref(ack), attempt_id=new_id("att"))
            self.assertEqual(code_of(self, e.f.request_proposal, bogus), "REQ_NOT_FOUND_OR_DENIED")
            self.assertEqual(code_of(self, e.f.get_attempt, actor=e.owner, domain_id=e.domain,
                                     attempt_id=new_id("att")), "REQ_NOT_FOUND_OR_DENIED")
            mismatch = dict(e.ref(ack), request_id=new_id("req"))
            self.assertEqual(code_of(self, e.f.request_proposal, mismatch), "REQ_NOT_FOUND_OR_DENIED")


class DefensiveDecisionTests(unittest.TestCase):
    def decide(self, e, ack, **changes):
        import dataclasses
        from prims.store.coordinator import _read
        with _read(e.store) as conn:
            b = svc._load_bundle(conn, e.domain, ack["request_id"])
            b = dataclasses.replace(b, request=dataclasses.replace(b.request, **changes))
            return svc._predispatch_decision(conn, e.store, b, svc._verified_context(b), e.store.now())

    def test_decision_order_and_defensive_source_mismatch(self):
        with l1_env("def1") as e:
            ack = e.prepared(e.ready())
            self.assertEqual(self.decide(e, ack)[0], "dispatch")
            # a persisted request that no longer agrees with its own disclosed source is not sent (REQ_SOURCE);
            # the schema triggers make this unreachable through writers, so it is exercised on the decision itself
            self.assertEqual(self.decide(e, ack, text_sha256="sha256:" + "1" * 64)[:2], ("not_sent", "REQ_SOURCE"))
            self.assertEqual(self.decide(e, ack, source_revision=2)[:2], ("not_sent", "REQ_SOURCE"))
            # binding is decided before the source
            self.assertEqual(self.decide(e, ack, recipient="other", text_sha256="sha256:" + "1" * 64)[:2],
                             ("not_sent", "REQ_BINDING"))
            # a stored context that disagrees with its stored digest is refused before any decision, with no write
            self.assertEqual(code_of(self, self.decide, e, ack, context_digest="sha256:" + "2" * 64), "REQ_BINDING")


class DispatchOutcomeTests(unittest.TestCase):
    def test_dispatch_is_durable_before_delivery(self):
        with l1_env("disp_order") as e:
            cap = e.ready()
            seen = {}

            def fixture(delivery):
                # at delivery time the attempt is already durably dispatched with its authority digest
                seen["state"] = e.attempt_state(delivery)
                seen["digest"] = e.one("SELECT dispatch_authority_digest FROM request_attempt WHERE attempt_id = ?",
                                       delivery["attempt_id"])
                return None

            e.register_fixture(fixture)
            ack = e.prepared(cap)
            e.f.request_proposal(e.ref(ack))
            self.assertEqual(seen["state"], "dispatched")
            self.assertIsNotNone(seen["digest"])

    def test_timeout_is_recorded_and_never_resent(self):
        with l1_env("disp_to") as e:
            cap = e.ready()
            calls = []

            def fixture(delivery):
                calls.append(1)
                raise svc.DevFixtureTimeout()

            e.register_fixture(fixture)
            ack = e.prepared(cap)
            self.assertEqual(e.f.request_proposal(e.ref(ack))["attempt_state"], "timeout")
            self.assertEqual(e.attempt_state(ack), "timeout")
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_ATTEMPT_UNKNOWN")
            # a late response is inert: no hold, no state change, no outcome
            self.assertEqual(code_of(self, e.f.store_raw_response, e.raw_msg(ack, b"{}")), "REQ_ATTEMPT_UNKNOWN")
            self.assertEqual(code_of(self, e.f.validate_proposal, e.ref(ack)), "REQ_ATTEMPT_UNKNOWN")
            self.assertEqual(e.counts(), before)
            self.assertEqual(calls, [1])

    def test_unknown_delivery_failure_is_recorded_and_never_resent(self):
        with l1_env("disp_unk") as e:
            cap = e.ready()
            calls = []

            def fixture(delivery):
                calls.append(1)
                raise RuntimeError("synthetic transport failure")

            e.register_fixture(fixture)
            ack = e.prepared(cap)
            self.assertEqual(e.f.request_proposal(e.ref(ack))["attempt_state"], "unknown")
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_ATTEMPT_UNKNOWN")
            self.assertEqual(code_of(self, e.f.store_raw_response, e.raw_msg(ack, b"{}")), "REQ_ATTEMPT_UNKNOWN")
            self.assertEqual(e.counts(), before)
            self.assertEqual(calls, [1])

    def test_non_bytes_fixture_result_is_unknown(self):
        with l1_env("disp_bad") as e:
            cap = e.ready(fixture=lambda d: {"not": "bytes"})
            ack = e.prepared(cap)
            self.assertEqual(e.f.request_proposal(e.ref(ack))["attempt_state"], "unknown")

    def test_duplicate_dispatch_is_inert(self):
        with l1_env("disp_dup") as e:
            cap = e.ready()
            ack = e.prepared(cap)
            e.f.request_proposal(e.ref(ack))
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_NOT_SENDABLE")
            self.assertEqual(e.counts(), before)
            self.assertEqual(len(e.fixture_calls), 1)

    def test_single_attempt_per_request(self):
        with l1_env("disp_one") as e:
            ack = e.prepared(e.ready())
            self.assertEqual(e.count("request_attempt"), 1)
            self.assertEqual(e.count("proposal_request"), 1)

    def test_cancel_prepared_then_everything_else_is_inert(self):
        with l1_env("cancel") as e:
            ack = e.prepared(e.ready())
            self.assertEqual(e.f.cancel_enrichment(actor=e.owner, domain_id=e.domain,
                                                   attempt_id=ack["attempt_id"])["attempt_state"], "cancelled")
            before = e.counts()
            self.assertEqual(e.f.cancel_enrichment(actor=e.owner, domain_id=e.domain,
                                                   attempt_id=ack["attempt_id"])["attempt_state"], "cancelled")
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_NOT_SENDABLE")
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.fixture_calls, [])

    def test_cancel_after_dispatch_is_refused(self):
        with l1_env("cancel_late") as e:
            ack = e.dispatched(e.ready())
            before = e.counts()
            self.assertEqual(code_of(self, e.f.cancel_enrichment, actor=e.owner, domain_id=e.domain,
                                     attempt_id=ack["attempt_id"]), "REQ_NOT_SENDABLE")
            self.assertEqual(e.counts(), before)


class PostDispatchStalenessTests(unittest.TestCase):
    def settle_stale(self, e, ack, raw):
        e.f.store_raw_response(e.raw_msg(ack, raw))
        return e.validate(ack)

    def check_held_stale(self, e, ack, raw, res):
        self.assertEqual((res["outcome"], res["validation_state"]), ("held_persisted", "held"))
        self.assertIsNone(res["proposal_id"])
        [(outcome, code, held_id)] = e.outcome(ack)
        self.assertEqual((outcome, code), ("held", "REQ_CONTEXT_STALE"))
        self.assertIsNotNone(held_id)
        held = e.rows("SELECT claimed_request_id, reason_code, requested_instance, current_instance, raw_sha256, "
                      "raw_bytes FROM held_response WHERE held_id = ?", held_id)[0]
        att = e.rows("SELECT raw_sha256, raw_bytes, store_instance_id FROM request_attempt WHERE attempt_id = ?",
                     ack["attempt_id"])[0]
        self.assertEqual(held[0], ack["request_id"])
        self.assertEqual(held[1], "REQ_CONTEXT_STALE")
        self.assertEqual((held[4], bytes(held[5])), (att[0], bytes(att[1])))
        self.assertEqual(bytes(held[5]), raw)
        self.assertEqual((held[2], held[3]), (att[2], att[2]))
        self.assertEqual(e.count("proposal"), 0)
        self.assertEqual(e.count("group_state"), 0)
        view = e.f.get_held(actor=e.owner, domain_id=e.domain, request_id=ack["request_id"])
        self.assertEqual((view["held_id"], view["reason_code"], view["claimed_request_id"]),
                         (held_id, "REQ_CONTEXT_STALE", ack["request_id"]))
        self.assertTrue(view["request_matched"])
        # consumed: no resend, no second settlement, no new effect
        before = e.counts()
        self.assertEqual(e.validate(ack)["outcome"], "request_consumed")
        self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_ALREADY_RESPONDED")
        self.assertEqual(e.counts(), before)
        self.assertEqual(len(e.fixture_calls), 1)

    def test_source_revised_after_dispatch_holds_context_stale(self):
        with l1_env("post_src") as e:
            cap = e.ready()
            ack = e.dispatched(cap)
            raw = svc.take_dev_fixture_response(e.store, ack["attempt_id"])
            e.correct(cap["source_id"], 1, SOURCE_TEXT + " Added after dispatch.")
            res = self.settle_stale(e, ack, raw)
            self.check_held_stale(e, ack, raw, res)

    def test_catalog_replaced_after_dispatch_holds_context_stale(self):
        with l1_env("post_cat") as e:
            ack = e.dispatched(e.ready())
            raw = svc.take_dev_fixture_response(e.store, ack["attempt_id"])
            e.install_catalog_2()
            res = self.settle_stale(e, ack, raw)
            self.check_held_stale(e, ack, raw, res)

    def test_stale_between_raw_and_validate_also_holds(self):
        with l1_env("post_raw") as e:
            cap = e.ready()
            ack = e.received(cap)
            raw = bytes(e.rows("SELECT raw_bytes FROM request_attempt WHERE attempt_id = ?", ack["attempt_id"])[0][0])
            e.correct(cap["source_id"], 1, SOURCE_TEXT + " Added late.")
            self.check_held_stale(e, ack, raw, e.validate(ack))

    def test_other_outcomes_keep_their_codes_when_context_is_stale_too(self):
        # envelope order: a wrong source echo (held/REQ_SOURCE) precedes staleness
        with l1_env("post_order") as e:
            cap = e.ready()
            ack = e.dispatched(cap)
            raw = svc.take_dev_fixture_response(e.store, ack["attempt_id"])
            ctx = e.context_of(ack)
            bad = proposal(ctx, [measure_group(ctx)], source={"source_id": new_id("src"), "revision": 1,
                                                              "text_sha256": ctx["source"]["text_sha256"]})
            e.correct(cap["source_id"], 1, SOURCE_TEXT + " Added.")
            e.f.store_raw_response(e.raw_msg(ack, bad))
            e.validate(ack)
            self.assertEqual(e.outcome(ack)[0][:2], ("held", "REQ_SOURCE"))


class AuthorityTests(unittest.TestCase):
    def test_actor_without_propose_is_denied_everywhere_with_no_write(self):
        with l1_env("auth") as e:
            cap = e.ready()
            ack = e.received(cap)
            other = e.f.create_actor({"operation_id": new_id("op"), "actor": e.owner, "domain_id": e.domain,
                                      "actor_kind": "person", "display_label": "Synthetic other"})["receipt"]["actor_id"]
            before = e.counts()
            who = dict(actor=other, domain_id=e.domain)
            ref = dict(e.ref(ack), actor=other)
            for name, call in (
                    ("request_enrichment", lambda: e.f.request_enrichment(dict(e.enrichment(cap["source_id"]),
                                                                              actor=other))),
                    ("build_context", lambda: e.f.build_context({"actor": other, "domain_id": e.domain,
                                                                 "request_id": ack["request_id"]})),
                    ("request_proposal", lambda: e.f.request_proposal(ref)),
                    ("cancel", lambda: e.f.cancel_enrichment(attempt_id=ack["attempt_id"], **who)),
                    ("get_attempt", lambda: e.f.get_attempt(attempt_id=ack["attempt_id"], **who)),
                    ("store_raw", lambda: e.f.store_raw_response(dict(ref, raw=b"{}"))),
                    ("decode", lambda: e.f.decode_response(ref)),
                    ("validate", lambda: e.f.validate_proposal(ref))):
                self.assertEqual(code_of(self, call), "AUTH_NOT_FOUND_OR_DENIED", name)
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.outcome(ack), [])

    def test_only_the_requester_can_send_the_attempt(self):
        with l1_env("auth_req") as e:
            ack = e.prepared(e.ready())
            other = e.f.create_actor({"operation_id": new_id("op"), "actor": e.owner, "domain_id": e.domain,
                                      "actor_kind": "person", "display_label": "Synthetic proposer"})["receipt"]["actor_id"]
            e.f.issue_grant({"operation_id": new_id("op"), "actor": e.owner, "domain_id": e.domain,
                             "grantee": other, "capability": "propose"})
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_proposal, dict(e.ref(ack), actor=other)),
                             "REQ_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)
            self.assertEqual(e.fixture_calls, [])

    def test_other_domain_cannot_reach_the_request(self):
        with l1_env("auth_dom") as e:
            cap = e.ready()
            ack = e.received(cap)
            dom2 = e.f.create_domain({"operation_id": new_id("op"), "actor": e.owner, "domain_id": e.domain,
                                      "label": "Synthetic second domain"})["receipt"]["created_domain_id"]
            before = e.counts()
            wrong = dict(e.ref(ack), domain_id=dom2)
            for call in (lambda: e.f.request_proposal(wrong), lambda: e.f.validate_proposal(wrong),
                         lambda: e.f.decode_response(wrong)):
                self.assertEqual(code_of(self, call), "REQ_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)
            # a response naming a request of another domain is held unbound (no attribution across domains)
            self.assertEqual(code_of(self, e.f.store_raw_response, dict(wrong, raw=b"{}")), "REC_ATTEMPT_NOT_FOUND")
            [(claimed, reason)] = e.rows("SELECT claimed_request_id, reason_code FROM held_response")
            self.assertEqual((claimed, reason), (None, "REC_ATTEMPT_NOT_FOUND"))
            self.assertEqual(e.outcome(ack), [])
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_enrichment,
                                     dict(e.enrichment(cap["source_id"]), domain_id=dom2)),
                             "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)


if __name__ == "__main__":
    unittest.main()
