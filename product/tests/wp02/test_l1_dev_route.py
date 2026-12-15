"""R1-L1-02-A01: the Owner-approved DEV-only route interpretation (positive, negatives, no external effect)."""

from __future__ import annotations

import dataclasses
import json
import socket
import unittest
from unittest import mock

from prims.core.errors import PrimsError
from prims.core.ids import new_id
from prims.service import request as svc
from wp02_support.l1kit import SCOPE_TRUSTED, SOURCE_TEXT, l1_env


def code_of(test, fn, *args, **kw):
    with test.assertRaises(PrimsError) as caught:
        fn(*args, **kw)
    return caught.exception.code


class DevRoutePositiveTests(unittest.TestCase):
    def full_lifecycle(self, e, cap):
        ack = e.received(cap)
        res = e.validate(ack)
        self.assertEqual(res["outcome"], "proposal_committed")
        return ack

    def test_proposed_dev_fixture_with_exact_authority_is_usable_and_never_promoted(self):
        with l1_env("rt_prop") as e:
            cap = e.ready()
            self.assertEqual(e.one("SELECT status FROM route_status WHERE route_id = ?", e.route_id), "proposed")
            self.full_lifecycle(e, cap)
            self.assertEqual(e.rows("SELECT status, approved_by FROM route_status"), [("proposed", None)])
            self.assertEqual(e.count("route"), 1)

    def test_approved_dev_fixture_has_the_same_restrictions(self):
        with l1_env("rt_appr") as e:
            cap = e.ready()
            with e.route_status("approved"):
                self.full_lifecycle(e, cap)

    def test_no_socket_or_external_effect_in_the_lifecycle(self):
        with l1_env("rt_net") as e:
            cap = e.ready()
            def forbidden(*a, **k):
                raise AssertionError("network access attempted")
            with mock.patch.object(socket, "socket", forbidden), \
                    mock.patch.object(socket, "create_connection", forbidden), \
                    mock.patch.object(socket, "getaddrinfo", forbidden):
                self.full_lifecycle(e, cap)

    def test_module_has_no_network_process_or_credential_imports(self):
        import ast
        import inspect
        tree = ast.parse(inspect.getsource(svc))
        forbidden = {"socket", "ssl", "http", "urllib", "requests", "subprocess", "ftplib", "smtplib", "asyncio",
                     "keyring", "ctypes", "os", "shutil", "webbrowser", "xmlrpc", "telnetlib"}
        seen = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                seen |= {a.name.split(".")[0] for a in node.names}
            elif isinstance(node, ast.ImportFrom) and node.module:
                seen.add(node.module.split(".")[0])
        self.assertEqual(seen & forbidden, set())


class DevRouteNegativeTests(unittest.TestCase):
    def refuse(self, e, cap, code):
        before = e.counts()
        self.assertEqual(code_of(self, e.f.request_enrichment, e.enrichment(cap["source_id"])), code)
        self.assertEqual(e.counts(), before)

    def test_https_and_manual_bridge_routes_are_refused_even_with_exact_authority(self):
        for kind in ("https_adapter", "manual_bridge"):
            with self.subTest(kind=kind), l1_env("rt_" + kind) as e:
                cap = e.capture("c1")
                rid, rev = e.seed_route(kind=kind, recipient="synthetic-recipient")
                e.grant_egress(rid, rev)
                svc.register_dev_fixture_transport(e.store, rid, lambda d: b"{}")
                before = e.counts()
                req = e.enrichment(cap["source_id"], recipient="synthetic-recipient")
                self.assertEqual(code_of(self, e.f.request_enrichment, req), "REQ_NOT_SENDABLE")
                self.assertEqual(e.counts(), before)
                self.assertEqual(e.rows("SELECT status FROM route_status"), [("proposed",)])

    def test_non_dev_store_is_refused(self):
        class Db:
            def execute(self, sql, params=()):
                class R:
                    def fetchone(_):
                        return (0,)
                return R()
        store = mock.Mock()
        store.identity.dev_profile = True
        route = svc._Route("route_x", 1, "dev_fixture", None, "t", [], "proposed")
        with self.assertRaises(PrimsError) as caught:
            svc._check_route_usable(Db(), store, route)  # the store row says dev_profile = 0
        self.assertEqual(caught.exception.code, "REQ_NOT_SENDABLE")
        store.identity.dev_profile = False
        class Db1(Db):
            def execute(self, sql, params=()):
                class R:
                    def fetchone(_):
                        return (1,)
                return R()
        with self.assertRaises(PrimsError):
            svc._check_route_usable(Db1(), store, route)  # identity says not DEV

    def test_status_matrix(self):
        class Db:
            def execute(self, sql, params=()):
                class R:
                    def fetchone(_):
                        return (1,)
                return R()
        store = mock.Mock()
        store.identity.dev_profile = True
        for status, ok in (("proposed", True), ("approved", True), ("suspended", False), ("retired", False)):
            route = svc._Route("route_x", 1, "dev_fixture", None, "t", [], status)
            if ok:
                svc._check_route_usable(Db(), store, route)
            else:
                with self.assertRaises(PrimsError) as caught:
                    svc._check_route_usable(Db(), store, route)
                self.assertEqual(caught.exception.code, "REQ_NOT_SENDABLE")
        for kind in ("https_adapter", "manual_bridge", "other"):
            with self.assertRaises(PrimsError):
                svc._check_route_usable(Db(), store, svc._Route("route_x", 1, kind, None, "t", [], "proposed"))

    def test_suspended_and_retired_routes_refuse_request_and_dispatch(self):
        for status in ("suspended", "retired"):
            with self.subTest(status=status), l1_env("rt_" + status) as e:
                cap = e.ready()
                ack = e.prepared(cap)
                before = e.counts()
                with e.route_status(status):
                    self.refuse(e, cap, "REQ_NOT_SENDABLE")
                    self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_NOT_SENDABLE")
                self.assertEqual(e.counts(), before)
                self.assertEqual(e.fixture_calls, [])

    def test_missing_route_missing_grant_and_wrong_route_revision(self):
        with l1_env("rt_miss") as e:
            cap = e.capture("c1")
            self.assertEqual(code_of(self, e.f.request_enrichment,
                                     e.enrichment(cap["source_id"], route=new_id("route"))),
                             "AUTH_NOT_FOUND_OR_DENIED")
            rid, rev = e.seed_route()  # no ai_egress grant at all
            self.refuse(e, cap, "AUTH_NOT_FOUND_OR_DENIED")
            e.grant_egress(rid, rev)
            e.register_fixture()
            e.seed_route(route_id=rid)  # revision 2 exists, but the grant names revision 1
            self.refuse(e, cap, "AUTH_NOT_FOUND_OR_DENIED")

    def test_grant_for_another_actor_or_route_does_not_authorize(self):
        with l1_env("rt_other") as e:
            cap = e.capture("c1")
            rid, rev = e.seed_route()
            other_rid, other_rev = e.seed_route()
            e.grant_egress(other_rid, other_rev)  # a different route's grant
            e.route_id = rid
            self.refuse(e, cap, "AUTH_NOT_FOUND_OR_DENIED")

    def test_wrong_recipient_template_or_scope_is_a_binding_refusal(self):
        with l1_env("rt_bind") as e:
            cap = e.ready()
            for kw in ({"recipient": "elsewhere"}, {"template": "tmpl/2"}, {"scope": SCOPE_TRUSTED[:-1]}):
                with self.subTest(kw=kw):
                    before = e.counts()
                    self.assertEqual(code_of(self, e.f.request_enrichment, e.enrichment(cap["source_id"], **kw)),
                                     "REQ_BINDING")
                    self.assertEqual(e.counts(), before)

    def test_route_declaring_a_scope_that_is_not_the_disclosed_inventory_is_refused(self):
        with l1_env("rt_scope") as e:
            cap = e.capture("c1")
            e.create_record("Specimen BETA", "specimen")
            e.create_record("Instrument ALPHA", "instrument")
            rid, rev = e.seed_route(scope=["source.text"])  # the route under-declares what the context discloses
            e.grant_egress(rid, rev)
            e.register_fixture()
            before = e.counts()
            req = e.enrichment(cap["source_id"], scope=["source.text"])
            self.assertEqual(code_of(self, e.f.request_enrichment, req), "REQ_BINDING")
            self.assertEqual(e.counts(), before)

    def test_stale_disclosure_after_issue_is_not_sent(self):
        # the route gains a new revision with a different declared scope after the request was prepared
        with l1_env("rt_stale") as e:
            ack = e.prepared(e.ready())
            e.seed_route(route_id=e.route_id, scope=SCOPE_TRUSTED[:-1])
            self.assertEqual(code_of(self, e.f.request_proposal, e.ref(ack)), "REQ_BINDING")
            self.assertEqual(e.outcome(ack)[0][:2], ("not_sent", "REQ_BINDING"))
            self.assertEqual(e.fixture_calls, [])

    def test_revoked_authority_is_refused_with_no_write_and_the_route_stays_proposed(self):
        with l1_env("rt_revoked") as e:
            cap = e.ready()
            e.revoke_egress()
            self.refuse(e, cap, "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.rows("SELECT status FROM route_status"), [("proposed",)])

    def test_other_domain_without_an_exact_grant_is_denied(self):
        with l1_env("rt_dom") as e:
            cap = e.ready()
            dom2 = e.f.create_domain({"operation_id": new_id("op"), "actor": e.owner, "domain_id": e.domain,
                                      "label": "Synthetic second domain"})["receipt"]["created_domain_id"]
            req = dict(e.enrichment(cap["source_id"]), domain_id=dom2)
            before = e.counts()
            self.assertEqual(code_of(self, e.f.request_enrichment, req), "AUTH_NOT_FOUND_OR_DENIED")
            self.assertEqual(e.counts(), before)


if __name__ == "__main__":
    unittest.main()
