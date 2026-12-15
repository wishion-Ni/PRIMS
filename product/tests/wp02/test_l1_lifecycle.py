"""R1-L1-02-A01: the synthetic L1 request-to-durable-proposal lifecycle through the public facade.

Real DEV store, real kernel transactions, real triggers; the only fake is the deterministic in-process
synthetic response function. Nothing here touches a network, a secret or real data.
"""

from __future__ import annotations

import json
import unittest

from prims.ai import context as aictx
from prims.core import bindings, canonical, pins
from prims.core.errors import PrimsError
from prims.core.ids import is_id
from prims.service import request as svc
from wp02_support.l1kit import (SCOPE_TRUSTED, SCOPE_UNTRUSTED, SOURCE_TEXT, blocked_group, l1_env, measure_group,
                                proposal)


class LifecycleTests(unittest.TestCase):
    def test_facade_exposes_the_ten_delegates(self):
        for name in ("request_enrichment", "build_context", "request_proposal", "cancel_enrichment", "get_attempt",
                     "store_raw_response", "decode_response", "validate_proposal", "get_held", "dispose_held"):
            self.assertTrue(callable(getattr(svc, name)), name)

    def test_request_to_durable_proposal(self):
        with l1_env("life") as e:
            cap = e.ready()
            ack = e.prepared(cap)
            self.assertEqual(ack["attempt_state"], "prepared")
            self.assertTrue(is_id(ack["request_id"]) and is_id(ack["attempt_id"]))
            # exact persisted request / context / candidate rows
            ctx = e.context_of(ack)
            self.assertEqual(canonical.digest(aictx.CONTEXT_DOMAIN, ctx), ack["context_digest"])
            req = e.rows("SELECT source_id, source_revision, route_revision, text_sha256, catalog_version, "
                         "context_digest, authority_binding_digest, disclosure_scope, policy_revision "
                         "FROM proposal_request WHERE request_id = ?", ack["request_id"])[0]
            self.assertEqual(req[:2], (cap["source_id"], 1))
            self.assertEqual(req[3], ctx["source"]["text_sha256"])
            self.assertEqual(req[5], ack["context_digest"])
            self.assertEqual(req[6], ack["authority_binding_digest"])
            self.assertEqual(json.loads(req[7]), SCOPE_TRUSTED)
            self.assertEqual(sorted(e.rows("SELECT object_id, object_revision FROM request_candidate "
                                           "WHERE request_id = ?", ack["request_id"])),
                             sorted((c["object_id"], c["revision"]) for c in ctx["candidates"]))
            self.assertEqual(len(ctx["candidates"]), 2)
            # exact authority digest, recomputed independently
            meta = {"request_id": ack["request_id"], "store_instance_id": ack["store_instance_id"],
                    "lineage_id": ack["lineage_id"], "domain_id": e.domain, "route_id": e.route_id,
                    "recipient": None, "policy_revision": req[8], "prompt_template_version": "tmpl/1",
                    "disclosure_scope": SCOPE_TRUSTED}
            self.assertEqual(bindings.authority_digest(meta), ack["authority_binding_digest"])
            self.assertEqual(e.attempt_state(ack), "prepared")
            self.assertEqual(e.f.get_attempt(actor=e.owner, domain_id=e.domain,
                                              attempt_id=ack["attempt_id"])["attempt_state"], "prepared")

            # dispatch commits before delivery and the response is held in the outbox only
            sent = e.f.request_proposal(e.ref(ack))
            self.assertEqual(sent["attempt_state"], "dispatched")
            self.assertEqual(e.fixture_calls, [ack["attempt_id"]])
            self.assertIsNotNone(e.one("SELECT dispatch_authority_digest FROM request_attempt WHERE attempt_id = ?",
                                       ack["attempt_id"]))
            raw = svc.take_dev_fixture_response(e.store, ack["attempt_id"])
            self.assertIsNone(svc.take_dev_fixture_response(e.store, ack["attempt_id"]))  # handed over once
            self.assertEqual(e.count("request_outcome"), 0)

            # separate authorized raw reception stage
            rec = e.f.store_raw_response(e.raw_msg(ack, raw))
            self.assertEqual(rec["attempt_state"], "response_received")
            self.assertEqual(rec["raw_sha256"], canonical.raw_sha256(raw))
            self.assertEqual(rec["raw_size"], len(raw))
            self.assertEqual(e.count("request_outcome"), 0)
            self.assertEqual(e.count("proposal"), 0)
            decoded = e.f.decode_response(e.ref(ack))
            self.assertEqual(decoded["request_id"], ack["request_id"])

            # final settlement
            res = e.validate(ack)
            self.assertEqual((res["outcome"], res["validation_state"]), ("proposal_committed", "valid"))
            self.assertEqual(res["proposal_revision"], 1)
            self.assertTrue(res["review_available"])
            [group] = res["groups"]
            self.assertEqual((group["group_key"], group["group_state"], group["codes"]), ("g1", "valid", []))
            self.assertEqual(e.outcome(ack), [("committed", None, None)])
            pid = res["proposal_id"]
            payload_text, payload_digest = e.rows(
                "SELECT payload_canonical, payload_digest FROM proposal_revision WHERE proposal_id = ?", pid)[0]
            payload = json.loads(payload_text)
            self.assertEqual(payload_digest, canonical.digest("prims.proposal.payload/1", payload))
            self.assertEqual(payload["request_id"], ack["request_id"])
            self.assertEqual(payload["source"], {"source_id": cap["source_id"], "revision": 1,
                                                 "text_sha256": ctx["source"]["text_sha256"]})
            # pins, base and group digest recompute exactly (the WP03 recomputation shape)
            gid = group["group_id"]
            pin_rows = e.rows("SELECT object_id, object_revision FROM group_pin WHERE group_id = ?", gid)
            self.assertEqual(sorted(pin_rows), sorted((c["object_id"], c["revision"]) for c in ctx["candidates"]))
            base_text, gdigest, status, codes = e.rows(
                "SELECT base_canonical, group_digest, validation_status, codes FROM group_state WHERE group_id = ?",
                gid)[0]
            base = pins.derive_base(sorted(pin_rows))
            self.assertEqual(base_text, canonical.canonical_text(base))
            self.assertEqual(gdigest, bindings.group_digest(
                group_id=gid, group_key="g1", proposal_id=pid, proposal_revision=1,
                context_digest=ack["context_digest"], source=payload["source"],
                catalog_version=ctx["catalog_version"], domain_id=e.domain, base=base, group=payload["groups"][0]))
            self.assertEqual((status, json.loads(codes)), ("valid", []))
            self.assertEqual(e.rows("SELECT generation, cause FROM review_generation WHERE group_id = ?", gid),
                             [(1, "initial")])
            self.assertEqual(e.count("held_response"), 0)

    def test_settlement_replay_is_inert(self):
        with l1_env("replay") as e:
            ack = e.received(e.ready())
            first = e.validate(ack)
            before = e.counts()
            again = e.validate(ack)
            self.assertEqual(again["outcome"], "request_consumed")
            self.assertEqual(again["proposal_id"], first["proposal_id"])
            self.assertEqual(again["groups"], first["groups"])
            self.assertEqual(e.counts(), before)
            # later steps on a consumed request are inert refusals, never new effects
            with self.assertRaises(PrimsError) as ctx:
                e.f.request_proposal(e.ref(ack))
            self.assertEqual(ctx.exception.code, "REQ_ALREADY_RESPONDED")
            with self.assertRaises(PrimsError) as ctx:
                e.f.store_raw_response(e.raw_msg(ack, b"{}"))
            self.assertEqual(ctx.exception.code, "REQ_ALREADY_RESPONDED")
            self.assertEqual(e.counts(), before)

    def test_ck2_trusted_clock_discloses_captured_at(self):
        with l1_env("ck2t") as e:
            ack = e.prepared(e.ready())
            ctx = e.context_of(ack)
            self.assertIn("captured_at", ctx["source"])
            self.assertIn(aictx.CAPTURED_AT_REF, ctx["trusted_context"])
            self.assertEqual(list(aictx.derive_disclosure_scope(ctx)), SCOPE_TRUSTED)

    UNTRUSTED = {"captured_at": "sometime last week", "captured_at_status": "unknown_offset"}

    def test_ck2_untrusted_clock_omits_captured_at_and_requires_matching_scope(self):
        with l1_env("ck2u", trusted=False) as e:
            cap = e.ready(capture_kw=self.UNTRUSTED)
            ack = e.prepared(cap)
            ctx = e.context_of(ack)
            self.assertNotIn("captured_at", ctx["source"])
            self.assertEqual(ctx["trusted_context"], {})
            self.assertEqual(list(aictx.derive_disclosure_scope(ctx)), SCOPE_UNTRUSTED)

    def test_ck2_route_declaring_captured_at_refuses_an_untrusted_capture(self):
        with l1_env("ck2m") as e:  # route + request declare the trusted scope
            cap = e.ready(capture_kw=self.UNTRUSTED)
            before = e.counts()
            with self.assertRaises(PrimsError) as ctx:
                e.prepared(cap)
            self.assertEqual(ctx.exception.code, "REQ_BINDING")
            self.assertEqual(e.counts(), before)

    def test_context_is_returned_exactly_as_persisted(self):
        with l1_env("ctxstable") as e:
            ack = e.prepared(e.ready())
            self.assertEqual(e.context_of(ack), e.context_of(ack))
            self.assertEqual(canonical.canonical_text(e.context_of(ack)),
                             e.one("SELECT context_canonical FROM request_context WHERE request_id = ?",
                                   ack["request_id"]))


class BuildFailuresWriteNothing(unittest.TestCase):
    def test_context_invalid_and_binding_failures_leave_no_rows(self):
        with l1_env("nowrite") as e:
            cap = e.ready()
            before = e.counts()
            for kw, code in (({"template": "tmpl/other"}, "REQ_BINDING"),
                             ({"scope": SCOPE_UNTRUSTED}, "REQ_BINDING"),
                             ({"recipient": "someone"}, "REQ_BINDING")):
                with self.assertRaises(PrimsError) as ctx:
                    e.f.request_enrichment(e.enrichment(cap["source_id"], 1, **kw))
                self.assertEqual(ctx.exception.code, code, kw)
            with self.assertRaises(PrimsError) as ctx:
                e.f.request_enrichment(e.enrichment(cap["source_id"], 7))  # unknown source revision
            self.assertEqual(ctx.exception.code, "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)


if __name__ == "__main__":
    unittest.main()
