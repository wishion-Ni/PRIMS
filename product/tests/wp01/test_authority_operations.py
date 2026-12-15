"""WP01 authority, operation identity/idempotency, receipts and admin operations (service level).

The design sources are the contract; these tests assert it, not merely the
current implementation:

- DS-12 §4.2: one in-transaction ``authorize`` before any content is read;
  unknown and unauthorized are indistinguishable outward
  (``AUTH_NOT_FOUND_OR_DENIED``; ``CAP_SCOPE_DENIED`` on the DS-09 capture
  path) and a denial carries no detail; grants are valid only at the domain's
  current policy revision; restricted/retired domains.
- DS-10 §4.2/§4.3/§4.4: the deny shape and the stable code namespaces; no
  protected existence is disclosed.
- DS-12 §8.1, DS-09 §3.3, DS-10 §5.3 (DC-04): operation scope per kind
  (capture has no issuer, every other kind is issued by ``cli``); same id and
  same payload replays the stored receipt byte-for-byte after a *current*
  authority check and writes nothing; a different payload conflicts
  (``CAP_OPERATION_CONFLICT`` / ``MAN_OPERATION_CONFLICT`` / ``OP_CONFLICT``)
  and writes nothing; one receipt per completed operation; a rolled-back
  operation leaves nothing and a retry executes normally.
- DS-09 §10 N-S02..N-S04, N-S15 (global authority absent: denied, no write)
  and N-S17 (revoked authority after a committed receipt: the historical
  receipt is preserved, no new use of it).
- DS-11 authority domains: clock rollback holds bounded authority (never
  extends expiry); durable authorized local work needs no trusted clock.
- WP01 interim admin decisions (``prims.store.admin`` docstring): grants are
  carried forward on policy revision; ``ai_egress`` grants and
  non-``durable_local`` policies are ``WP_NOT_IMPLEMENTED``.

Synthetic data only. Every store lives under the external lab root
(``PRIMS_LAB_ROOT``) through :func:`tests.support.storekit.synthetic_store`.
Raw connection access is limited to inspection, a simulated disk-full
(``PRAGMA max_page_count``) and policy states produced through the WP01
kernel primitive ``run_operation`` that the public admin calls cannot create.
"""

from __future__ import annotations

import contextlib
import copy
import itertools
import unittest
import uuid
from datetime import timedelta

from prims.core import canonical
from prims.core.errors import NotImplementedYet, PrimsError
from prims.core.ids import new_id
from prims.store import authority as auth
from prims.store import integrity, operations
from prims.store.lifecycle import OWNER_CAPABILITIES, fmt_utc
from tests.support.storekit import session
from tests.support import load_fixture, owner_of
from tests.support.storekit import SYNTHETIC_TEXT, synthetic_store

AUTH = "AUTH_NOT_FOUND_OR_DENIED"
CAP = "CAP_SCOPE_DENIED"
CATALOG_VERSION = "prims.catalog/1"
CAPTURED_AT = "2026-12-11T09:30:00+09:00"
CORRECTED_TEXT = "昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是样品表面污染。"
LOCAL_RECEIPT = "prims.store.local_receipt/1"

#: Default marker for request-builder ids: '' / None are tested values, never "use the default".
_UNSET = object()

#: Identifier values that can never name a stored actor or domain.
MALFORMED_IDS = ("", "dom", "DOM_upper", "dom_has space", "dom_" + "x" * 81, "dom_ünï", "dom_x;drop", None, 7,
                 ["dom_x"])

CAPTURE_PATH_CALLS = ("capture_source", "capture_source_bytes", "import_source", "correct_capture")


def unknown_id(prefix: str) -> str:
    """A well-formed identifier that no store holds."""
    return f"{prefix}_{uuid.uuid4().hex}"


def table_counts(conn) -> dict:
    """Row count of every table (authoritative, derived and FTS shadow tables)."""
    names = [n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE "
                                        "'sqlite_%' ORDER BY name")]
    return {n: conn.execute(f'SELECT count(*) FROM "{n}"').fetchone()[0] for n in names}


def cbytes(value) -> bytes:
    return canonical.canonical_bytes(value)


class _Base(unittest.TestCase):
    """One fresh synthetic store per test (facade open, DS-10 catalog installed)."""

    LABEL = "authops"
    CATALOG = True

    def setUp(self) -> None:
        stack = contextlib.ExitStack()
        self.addCleanup(stack.close)
        self.kit = stack.enter_context(synthetic_store(self.LABEL, catalog=self.CATALOG))
        self._ops = itertools.count(1)
        self._refs: dict = {}
        self.t0 = self.kit.clock()

    # -- handles -------------------------------------------------------------
    @property
    def f(self):
        return self.kit.facade

    @property
    def conn(self):
        return session(self.kit.facade.store).conn

    @property
    def A(self) -> str:
        return self.kit.actor

    @property
    def D(self) -> str:
        return self.kit.domain

    def op(self, tag: str = "op") -> str:
        return f"{tag}-{next(self._ops):04d}"

    def iso(self, **delta) -> str:
        return fmt_utc(self.kit.clock() + timedelta(**delta))

    def counts(self) -> dict:
        return table_counts(self.conn)

    # -- request builders ----------------------------------------------------
    def capture(self, op_id: str | None = None, *, actor=_UNSET, domain=_UNSET, text: str = SYNTHETIC_TEXT) -> dict:
        return self.f.capture_source(self.kit.capture_request(op_id or self.op("cap"), text=text,
                                                              actor=(self.A if actor is _UNSET else actor), domain_id=(self.D if domain is _UNSET else domain)))

    def record_request(self, op_id: str, *, actor=_UNSET, domain=_UNSET, label: str = "Synthetic Ga2O3 film",
                       material: str = "Ga2O3") -> dict:
        return {"operation_id": op_id, "actor": (self.A if actor is _UNSET else actor), "domain_id": (self.D if domain is _UNSET else domain),
                "catalog_version": CATALOG_VERSION, "type": "specimen", "label": label,
                "attributes": {"material": material}}

    def revise_request(self, op_id: str, record_id: str, base: int, *, actor=_UNSET, domain=_UNSET,
                       label: str = "Synthetic Ga2O3 film (revised)") -> dict:
        return {"operation_id": op_id, "actor": (self.A if actor is _UNSET else actor), "domain_id": (self.D if domain is _UNSET else domain),
                "record_id": record_id, "base_revision": base, "reason": "synthetic correction", "label": label,
                "attributes": {"material": "Ga2O3"}}

    def correction_request(self, op_id: str, source_id: str, base: int, *, actor=_UNSET, domain=_UNSET,
                           text: str = CORRECTED_TEXT) -> dict:
        return {"operation_id": op_id, "actor": (self.A if actor is _UNSET else actor), "domain_id": (self.D if domain is _UNSET else domain),
                "source_id": source_id, "base_revision": base, "reason": "synthetic typo fix",
                "original": {"encoding": "UTF-8", "language": "zh-Hans+en", "normalization": "none", "text": text}}

    @staticmethod
    def alt_catalog(version: str = "prims.catalog/syn-alt") -> dict:
        cat = copy.deepcopy(load_fixture("ds10/catalog.json"))
        cat["version"] = version
        return cat

    # -- admin helpers ---------------------------------------------------------
    def create_actor(self, label: str = "Synthetic Colleague", *, actor=_UNSET, domain=_UNSET) -> str:
        res = self.f.create_actor({"operation_id": self.op("actor"), "actor": (self.A if actor is _UNSET else actor),
                                   "domain_id": (self.D if domain is _UNSET else domain), "actor_kind": "person", "display_label": label})
        return res["receipt"]["actor_id"]

    def create_domain(self, label: str, *, actor=_UNSET, domain=_UNSET) -> str:
        res = self.f.create_domain({"operation_id": self.op("dom"), "actor": (self.A if actor is _UNSET else actor),
                                    "domain_id": (self.D if domain is _UNSET else domain), "label": label})
        return res["receipt"]["created_domain_id"]

    def grant(self, grantee: str, capability: str, *, domain=_UNSET, valid_to: str | None = None, actor=_UNSET) -> dict:
        req = {"operation_id": self.op("grant"), "actor": (self.A if actor is _UNSET else actor), "domain_id": (self.D if domain is _UNSET else domain),
               "grantee": grantee, "capability": capability}
        if valid_to is not None:
            req["valid_to"] = valid_to
        return self.f.issue_grant(req)

    def revoke(self, grantee: str, capability: str, *, domain=_UNSET, actor=_UNSET) -> dict:
        return self.f.revoke_grant({"operation_id": self.op("revoke"), "actor": (self.A if actor is _UNSET else actor),
                                    "domain_id": (self.D if domain is _UNSET else domain), "grantee": grantee, "capability": capability})

    def revise(self, domain=_UNSET, **extra) -> dict:
        return self.f.revise_policy({"operation_id": self.op("policy"), "actor": self.A,
                                     "domain_id": (self.D if domain is _UNSET else domain), "offline_rule": "durable_local", **extra})

    def simulate_policy_revision(self, domain: str, *, offline_rule: str = "durable_local",
                                 carry: bool = False) -> operations.OperationResult:
        """A policy revision the public admin call cannot produce, made with the WP01 kernel primitive.

        ``carry=False`` leaves every grant at the (now superseded) old revision,
        as a policy procedure without the WP01 interim carry-forward would.
        """
        spec = operations.OperationSpec("policy_revise", self.op("simpol"), domain, self.A,
                                        {"simulated": "policy_revision", "offline_rule": offline_rule,
                                         "carry": "yes" if carry else "no"})

        def body(ctx: operations.TxnContext) -> dict:
            old = ctx.policy_revision
            new = old + 1
            ctx.x("INSERT INTO domain_policy VALUES (?,?,'owner_local',NULL,?,?,NULL,?)", domain, new, offline_rule,
                  ctx.now_s, ctx.seq)
            ctx.x("UPDATE domain SET current_policy_revision = ?, status_seq = ? WHERE domain_id = ?", new, ctx.seq,
                  domain)
            if carry:
                for grant_id, grantee, cap, gvalid in ctx.x(
                        "SELECT grant_id, grantee_actor_id, capability, valid_to_utc FROM grant_ WHERE domain_id = ? "
                        "AND policy_revision = ? AND grant_status = 'active' AND route_id IS NULL", domain,
                        old).fetchall():
                    ctx.x("UPDATE grant_ SET grant_status = 'superseded', status_seq = ? WHERE grant_id = ?", ctx.seq,
                          grant_id)
                    ctx.x("INSERT INTO grant_ VALUES (?,?,?,?,?,NULL,NULL,'active',?,?,?,?)", new_id("grant"), domain,
                          new, grantee, cap, gvalid, ctx.operation_pk, ctx.seq, ctx.seq)
            return {"policy_revision": new}

        return operations.run_operation(self.f.store, spec, body)

    # -- denial assertions -------------------------------------------------------
    def ref_denial(self, code: str) -> PrimsError:
        """The outward denial for a well-formed but nonexistent domain (the reference shape)."""
        if code not in self._refs:
            dom = unknown_id("dom")
            if code == CAP:
                fn = lambda: self.f.capture_source(self.kit.capture_request("ref-denial-cap", domain_id=dom))  # noqa: E731
            else:
                fn = lambda: self.f.list_stream(actor=self.A, domain_id=dom)  # noqa: E731
            with self.assertRaises(PrimsError) as cm:
                fn()
            self._refs[code] = cm.exception
        return self._refs[code]

    def assert_same_denial(self, fn, code: str) -> PrimsError:
        with self.assertRaises(PrimsError) as cm:
            fn()
        err = cm.exception
        self.assertEqual(err.code, code, err.as_dict())
        self.assertEqual(err.outcome, "denied")
        self.assertEqual(err.detail, {})
        self.assertNotIn("detail", err.as_dict())
        self.assertEqual(cbytes(err.as_dict()), cbytes(self.ref_denial(code).as_dict()))
        self.assertEqual(str(err), str(self.ref_denial(code)))
        self.assertFalse(self.conn.in_transaction)
        return err

    def assert_writes_nothing(self, fn, code: str, *, outcome: str | None = None) -> PrimsError:
        before = self.counts()
        with self.assertRaises(PrimsError) as cm:
            fn()
        self.assertEqual(cm.exception.code, code, cm.exception.as_dict())
        if outcome is not None:
            self.assertEqual(cm.exception.outcome, outcome)
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.counts(), before)
        return cm.exception

    def stored_receipt(self, kind: str, op_id: str, *, actor=_UNSET, domain=_UNSET) -> str:
        row = self.conn.execute(
            "SELECT r.receipt_canonical FROM receipt r JOIN operation o USING (operation_pk) WHERE "
            "o.operation_kind = ? AND o.operation_id = ? AND o.actor_id = ? AND o.domain_id = ?",
            (kind, op_id, (self.A if actor is _UNSET else actor), (self.D if domain is _UNSET else domain))).fetchone()
        self.assertIsNotNone(row, "no stored receipt for the operation")
        return row[0]


class _MatrixBase(_Base):
    """Every facade read and write, parametrized by the asserted actor and domain."""

    def setUp(self) -> None:
        super().setUp()
        self.B = self.create_actor("Synthetic Colleague")
        self.D2 = self.create_domain("Synthetic Second Domain")
        self.src_home = self.capture(domain=self.D)["receipt"]["source_id"]
        self.src_d2 = self.capture(domain=self.D2)["receipt"]["source_id"]
        self.rec_home = self.f.create_record(self.record_request("setup-rec-1"))["receipt"]["record_id"]

    def read_calls(self, actor, domain) -> list:
        f = self.f
        return [
            ("get_source", lambda: f.get_source(actor=actor, domain_id=domain, source_id=self.src_home), AUTH),
            ("get_source@1", lambda: f.get_source(actor=actor, domain_id=domain, source_id=self.src_home,
                                                  revision=1), AUTH),
            ("list_stream", lambda: f.list_stream(actor=actor, domain_id=domain), AUTH),
            ("search_sources", lambda: f.search_sources(actor=actor, domain_id=domain, query="光谱仪A"), AUTH),
            ("search_sources_short", lambda: f.search_sources(actor=actor, domain_id=domain, query="薄膜"), AUTH),
            ("get_record", lambda: f.get_record(actor=actor, domain_id=domain, record_id=self.rec_home), AUTH),
            ("list_revisions", lambda: f.list_revisions(actor=actor, domain_id=domain, record_id=self.rec_home), AUTH),
            ("get_catalog", lambda: f.get_catalog(actor=actor, domain_id=domain, catalog_version=CATALOG_VERSION),
             AUTH),
            ("find_candidates", lambda: f.find_candidates(actor=actor, domain_id=domain, mention="Ga2O3"), AUTH),
            ("get_operation", lambda: f.get_operation(actor=actor, domain_id=domain, kind="manual_create",
                                                      operation_id="setup-rec-1"), AUTH),
            ("get_operation_capture", lambda: f.get_operation(actor=actor, domain_id=domain, kind="capture",
                                                              operation_id="cap-0003"), CAP),
        ]

    def write_calls(self, actor, domain) -> list:
        """(name, call, expected deny code, needs setup_repair)."""
        f, kit = self.f, self.kit

        def cap_req():
            return kit.capture_request(self.op("w-cap"), actor=actor, domain_id=domain)

        def admin(extra: dict) -> dict:
            return {"operation_id": self.op("w-adm"), "actor": actor, "domain_id": domain, **extra}

        return [
            ("capture_source", lambda: f.capture_source(cap_req()), CAP, False),
            ("capture_source_bytes", lambda: f.capture_source_bytes(cbytes(cap_req())), CAP, False),
            ("import_source", lambda: f.import_source(SYNTHETIC_TEXT.encode("utf-8"), operation_id=self.op("w-imp"),
                                                      actor=actor, domain_id=domain, captured_at=CAPTURED_AT,
                                                      language="zh-Hans+en"), CAP, False),
            ("correct_capture", lambda: f.correct_capture(self.correction_request(
                self.op("w-cor"), self.src_home, 1, actor=actor, domain=domain)), AUTH, False),
            ("create_record", lambda: f.create_record(self.record_request(self.op("w-rec"), actor=actor,
                                                                          domain=domain)), AUTH, False),
            ("revise_record", lambda: f.revise_record(self.revise_request(self.op("w-rev"), self.rec_home, 1,
                                                                          actor=actor, domain=domain)), AUTH, False),
            ("install_catalog", lambda: f.install_catalog(admin({"catalog": self.alt_catalog()})), AUTH, True),
            ("create_actor", lambda: f.create_actor(admin({"actor_kind": "person",
                                                           "display_label": "Synthetic Intruder"})), AUTH, True),
            ("create_domain", lambda: f.create_domain(admin({"label": "Synthetic Denied Domain"})), AUTH, True),
            ("issue_grant", lambda: f.issue_grant(admin({"grantee": self.B, "capability": "search"})), AUTH, True),
            ("revoke_grant", lambda: f.revoke_grant(admin({"grantee": self.A, "capability": "read"})), AUTH, True),
            ("revise_policy", lambda: f.revise_policy(admin({"offline_rule": "durable_local"})), AUTH, True),
        ]

    def assert_uniformly_denied(self, actor, domain, *, reads: bool = True, writes: bool = True,
                                setup: bool = True, only: tuple | None = None, skip: tuple = ()) -> None:
        calls = []
        if reads:
            calls += self.read_calls(actor, domain)
        if writes:
            calls += [(n, fn, code) for n, fn, code, needs_setup in self.write_calls(actor, domain)
                      if setup or not needs_setup]
        calls = [c for c in calls if c[0] not in skip and (only is None or c[0] in only)]
        self.assertTrue(calls)
        before = self.counts()
        for name, fn, code in calls:
            with self.subTest(call=name, actor=repr(actor)[:48], domain=repr(domain)[:48]):
                self.assert_same_denial(fn, code)
        self.assertEqual(self.counts(), before, "a denied call wrote rows")


# ---------------------------------------------------------------------------
# Uniform denial (DS-12 §4.2; DS-10 §4.2/§4.4; DS-09 N-S15)


class UniformDenial(_MatrixBase):
    LABEL = "authops-deny"

    def test_reference_denials_are_bare(self) -> None:
        for code in (AUTH, CAP):
            with self.subTest(code=code):
                ref = self.ref_denial(code)
                d = ref.as_dict()
                self.assertEqual(set(d), {"outcome", "code", "retryable", "user_action", "message"})
                self.assertEqual((d["outcome"], d["code"], d["retryable"], d["user_action"]),
                                 ("denied", code, False, "reauthorize"))
                for fragment in ("dom_", "actor_", "src_", "rec_", self.A, self.D):
                    self.assertNotIn(fragment, d["message"])
                    self.assertNotIn(fragment, str(ref))

    def test_unknown_domain(self) -> None:
        self.assert_uniformly_denied(self.A, unknown_id("dom"))

    def test_existing_domain_without_grant(self) -> None:
        # B exists but holds no grant in any domain; D2 and D both exist.
        self.assert_uniformly_denied(self.B, self.D2)
        self.assert_uniformly_denied(self.B, self.D)

    def test_unknown_actor(self) -> None:
        self.assert_uniformly_denied(unknown_id("actor"), self.D)
        self.assert_uniformly_denied(unknown_id("actor"), unknown_id("dom"))

    def test_malformed_ids(self) -> None:
        for bad in MALFORMED_IDS:
            self.assert_uniformly_denied(self.A, bad, skip=CAPTURE_PATH_CALLS)
            self.assert_uniformly_denied(bad, self.D, skip=CAPTURE_PATH_CALLS)

    def test_malformed_ids_on_capture_path(self) -> None:
        # authority.py contract: "every denial — ... malformed identifier — raises the same
        # code with the same message and no detail"; a parse failure is not a substitute for
        # an authority decision (DS-10 §4.1).
        for bad in MALFORMED_IDS:
            self.assert_uniformly_denied(self.A, bad, only=CAPTURE_PATH_CALLS)
            self.assert_uniformly_denied(bad, self.D, only=CAPTURE_PATH_CALLS)

    def test_revoked_grant(self) -> None:
        caps = ("read", "search", "capture", "correct", "admit", "setup_repair")
        for cap in caps:
            self.grant(self.B, cap)
        self.assertEqual(self.f.list_stream(actor=self.B, domain_id=self.D)["items"][0]["source_id"], self.src_home)
        self.assertFalse(self.capture("b-cap-1", actor=self.B)["replayed"])
        for cap in caps:
            self.revoke(self.B, cap)
        self.assert_uniformly_denied(self.B, self.D)

    def test_expired_grant(self) -> None:
        caps = ("read", "search", "capture", "correct", "admit", "setup_repair")
        for cap in caps:
            self.grant(self.B, cap, valid_to=self.iso(hours=1))
        self.assertTrue(self.f.list_stream(actor=self.B, domain_id=self.D)["items"])
        self.kit.clock.advance(hours=2)
        self.assert_uniformly_denied(self.B, self.D)
        # The owner's unbounded grants are unaffected by the passage of time.
        self.assertTrue(self.f.list_stream(actor=self.A, domain_id=self.D)["items"])

    def test_restricted_domain(self) -> None:
        self.assertEqual(self.revise(self.D2, domain_status="restricted")["receipt"]["domain_status"], "restricted")
        self.assert_uniformly_denied(self.A, self.D2, setup=False)
        # setup_repair still works in a restricted domain (so it can be reopened).
        self.assertFalse(self.f.create_actor({"operation_id": self.op("r-actor"), "actor": self.A,
                                              "domain_id": self.D2, "actor_kind": "software",
                                              "display_label": "Synthetic Tool"})["replayed"])
        self.revise(self.D2, domain_status="active")
        self.assertEqual(self.f.list_stream(actor=self.A, domain_id=self.D2)["items"][0]["source_id"], self.src_d2)

    def test_retired_domain(self) -> None:
        self.revise(self.D2, domain_status="retired")
        self.assert_uniformly_denied(self.A, self.D2)  # including setup_repair and revise_policy
        self.assertEqual(self.conn.execute("SELECT domain_status FROM domain WHERE domain_id = ?",
                                           (self.D2,)).fetchone()[0], "retired")

    def test_grant_at_superseded_policy_revision(self) -> None:
        self.simulate_policy_revision(self.D2, carry=False)
        rows = self.conn.execute("SELECT DISTINCT policy_revision, grant_status FROM grant_ WHERE domain_id = ?",
                                 (self.D2,)).fetchall()
        self.assertEqual(rows, [(1, "active")])  # precondition: grants left at the superseded revision
        self.assertEqual(self.conn.execute("SELECT current_policy_revision FROM domain WHERE domain_id = ?",
                                           (self.D2,)).fetchone()[0], 2)
        self.assert_uniformly_denied(self.A, self.D2)

    def test_expired_policy(self) -> None:
        self.revise(self.D2, valid_to=self.iso(hours=1))
        self.assertTrue(self.f.list_stream(actor=self.A, domain_id=self.D2)["items"])
        self.kit.clock.advance(hours=2)
        self.assert_uniformly_denied(self.A, self.D2)
        self.assertTrue(self.f.list_stream(actor=self.A, domain_id=self.D)["items"])

    def test_other_domain_objects_indistinguishable_from_missing(self) -> None:
        rec_d2 = self.f.create_record(self.record_request("rec-d2", domain=self.D2))["receipt"]["record_id"]
        before = self.counts()
        f, A, D = self.f, self.A, self.D
        pairs = [
            (lambda: f.get_source(actor=A, domain_id=D, source_id=self.src_d2),
             lambda: f.get_source(actor=A, domain_id=D, source_id=unknown_id("src")), AUTH),
            (lambda: f.get_source(actor=A, domain_id=D, source_id=self.src_d2, revision=1),
             lambda: f.get_source(actor=A, domain_id=D, source_id=unknown_id("src"), revision=1), AUTH),
            (lambda: f.get_record(actor=A, domain_id=D, record_id=rec_d2),
             lambda: f.get_record(actor=A, domain_id=D, record_id=unknown_id("rec")), AUTH),
            (lambda: f.list_revisions(actor=A, domain_id=D, record_id=rec_d2),
             lambda: f.list_revisions(actor=A, domain_id=D, record_id=unknown_id("rec")), AUTH),
            (lambda: f.correct_capture(self.correction_request(self.op("x-cor"), self.src_d2, 1)),
             lambda: f.correct_capture(self.correction_request(self.op("x-cor"), unknown_id("src"), 1)), AUTH),
            (lambda: f.revise_record(self.revise_request(self.op("x-rev"), rec_d2, 1)),
             lambda: f.revise_record(self.revise_request(self.op("x-rev"), unknown_id("rec"), 1)), AUTH),
        ]
        for i, (existing, missing, code) in enumerate(pairs):
            with self.subTest(pair=i):
                e1 = self.assert_same_denial(existing, code)
                e2 = self.assert_same_denial(missing, code)
                self.assertEqual(cbytes(e1.as_dict()), cbytes(e2.as_dict()))
                self.assertNotIn(self.src_d2, repr(e1.as_dict()))
                self.assertNotIn(rec_d2, repr(e1.as_dict()))
        # An operation recorded in D2 is simply absent from D's scope.
        self.assertEqual(f.get_operation(actor=A, domain_id=D, kind="manual_create", operation_id="rec-d2"),
                         f.get_operation(actor=A, domain_id=D, kind="manual_create", operation_id="rec-never"))
        self.assertEqual(self.counts(), before)

    def test_non_durable_local_policy_holds_holder_and_denies_others(self) -> None:
        # authority.py: bounded_offline/online_dependent have no online authority source in
        # I-1 and hold (stage authority) instead of silently authorizing; DS-11 hold rule.
        for rule, dom in (("bounded_offline", self.D2), ("online_dependent", self.create_domain("Synthetic Online"))):
            with self.subTest(rule=rule):
                self.simulate_policy_revision(dom, offline_rule=rule, carry=True)
                err = self.assert_writes_nothing(lambda: self.f.list_stream(actor=self.A, domain_id=dom), "OP_HELD",
                                                 outcome="held")
                self.assertEqual(err.detail, {"stage": "authority"})
                err = self.assert_writes_nothing(lambda: self.capture(domain=dom), "OP_HELD", outcome="held")
                self.assertEqual(err.detail, {"stage": "authority"})
                # Without a grant the answer stays the uniform denial (nothing about the policy leaks).
                self.assert_uniformly_denied(self.B, dom, only=("list_stream", "capture_source", "create_actor"))


# ---------------------------------------------------------------------------
# Idempotency and conflicts per write family (DS-12 §8.1; DS-09 §3.3; DS-10 §5.3)


class Idempotency(_Base):
    LABEL = "authops-idem"
    CATALOG = False

    def setUp(self) -> None:
        super().setUp()
        self.catalog_first = self.kit.install_catalog("catalog-idem")

    def assert_replay(self, call, first: dict, kind: str, op_id: str, *, actor=_UNSET, domain=_UNSET) -> dict:
        self.assertFalse(first["replayed"])
        before = self.counts()
        again = call()
        self.assertTrue(again["replayed"])
        self.assertEqual(cbytes(again["receipt"]), cbytes(first["receipt"]))
        self.assertEqual(again["receipt"], first["receipt"])
        self.assertEqual(self.stored_receipt(kind, op_id, actor=actor, domain=domain).encode("utf-8"),
                         cbytes(first["receipt"]))
        self.assertEqual(self.counts(), before, "a replay wrote rows")
        self.assertFalse(self.conn.in_transaction)
        return again

    def assert_conflict(self, call, code: str) -> PrimsError:
        return self.assert_writes_nothing(call, code, outcome="conflict")

    def test_capture_replay_and_conflict(self) -> None:
        req = self.kit.capture_request("cap-idem-1")
        first = self.f.capture_source(req)
        self.assert_replay(lambda: self.f.capture_source(copy.deepcopy(req)), first, "capture", "cap-idem-1")
        # The transport (bytes) path is the same operation identity.
        self.assert_replay(lambda: self.f.capture_source_bytes(cbytes(req)), first, "capture", "cap-idem-1")
        variants = {
            "text": self.kit.capture_request("cap-idem-1", text=SYNTHETIC_TEXT + "。"),
            "captured_at": self.kit.capture_request("cap-idem-1", captured_at="2026-12-11T09:31:00+09:00"),
            "channel": self.kit.capture_request("cap-idem-1", channel="manual_entry"),
            "declared_context": dict(req, declared_context={"project": "synthetic-project"}),
            "language": dict(req, original=dict(req["original"], language="zh-Hans")),
        }
        for name, changed in variants.items():
            with self.subTest(changed=name):
                self.assert_conflict(lambda: self.f.capture_source(changed), "CAP_OPERATION_CONFLICT")
        # N-S04: a different operation id with identical text is a distinct source.
        other = self.f.capture_source(self.kit.capture_request("cap-idem-2"))
        self.assertNotEqual(other["receipt"]["source_id"], first["receipt"]["source_id"])
        self.assertEqual(self.conn.execute("SELECT count(*) FROM source_capture WHERE original_text = ?",
                                           (SYNTHETIC_TEXT,)).fetchone()[0], 2)

    def test_capture_correction_replay_and_conflict(self) -> None:
        src = self.capture("cap-corr-base")["receipt"]["source_id"]
        req = self.correction_request("corr-idem-1", src, 1)
        first = self.f.correct_capture(req)
        self.assertEqual(first["receipt"]["revision"], 2)
        self.assert_replay(lambda: self.f.correct_capture(copy.deepcopy(req)), first, "capture_correction",
                           "corr-idem-1")
        self.assert_conflict(lambda: self.f.correct_capture(dict(req, reason="another synthetic reason")),
                             "CAP_OPERATION_CONFLICT")
        self.assert_conflict(lambda: self.f.correct_capture(self.correction_request("corr-idem-1", src, 1,
                                                                                    text=SYNTHETIC_TEXT + "!")),
                             "CAP_OPERATION_CONFLICT")
        self.assertEqual(self.conn.execute("SELECT max(revision) FROM source_capture WHERE source_id = ?",
                                           (src,)).fetchone()[0], 2)

    def test_manual_create_replay_and_conflict(self) -> None:
        req = self.record_request("man-idem-1")
        first = self.f.create_record(req)
        self.assert_replay(lambda: self.f.create_record(copy.deepcopy(req)), first, "manual_create", "man-idem-1")
        self.assert_conflict(lambda: self.f.create_record(self.record_request("man-idem-1", material="GaN")),
                             "MAN_OPERATION_CONFLICT")
        self.assert_conflict(lambda: self.f.create_record(dict(req, label="Synthetic other film")),
                             "MAN_OPERATION_CONFLICT")
        self.assertEqual(self.conn.execute("SELECT count(*) FROM record").fetchone()[0], 1)

    def test_manual_revise_replay_and_conflict(self) -> None:
        rec = self.f.create_record(self.record_request("man-base"))["receipt"]["record_id"]
        req = self.revise_request("rev-idem-1", rec, 1)
        first = self.f.revise_record(req)
        self.assertEqual(first["receipt"]["revision"], 2)
        self.assert_replay(lambda: self.f.revise_record(copy.deepcopy(req)), first, "manual_revise", "rev-idem-1")
        self.assert_conflict(lambda: self.f.revise_record(dict(req, label="Synthetic film v3")),
                             "MAN_OPERATION_CONFLICT")
        self.assertEqual(self.conn.execute("SELECT current_revision FROM record WHERE record_id = ?",
                                           (rec,)).fetchone()[0], 2)

    def test_admin_replay_and_conflict(self) -> None:
        B = self.create_actor("Synthetic Grantee")
        self.grant(B, "export")
        A, D = self.A, self.D
        # Each changed payload would succeed if it were executed, so the only possible
        # refusal is the operation-identity conflict.
        cases = [
            ("actor_create", self.f.create_actor,
             {"operation_id": "adm-actor", "actor": A, "domain_id": D, "actor_kind": "person",
              "display_label": "Synthetic Person"},
             {"display_label": "Synthetic Person Renamed"}),
            ("domain_create", self.f.create_domain,
             {"operation_id": "adm-domain", "actor": A, "domain_id": D, "label": "Synthetic Idem Domain"},
             {"label": "Synthetic Idem Domain 2"}),
            ("grant_issue", self.f.issue_grant,
             {"operation_id": "adm-grant", "actor": A, "domain_id": D, "grantee": B, "capability": "search"},
             {"capability": "review"}),
            ("grant_revoke", self.f.revoke_grant,
             {"operation_id": "adm-revoke", "actor": A, "domain_id": D, "grantee": B, "capability": "search"},
             {"capability": "export"}),
            ("policy_revise", self.f.revise_policy,
             {"operation_id": "adm-policy", "actor": A, "domain_id": D, "offline_rule": "durable_local"},
             {"valid_to": self.iso(days=30)}),
        ]
        for kind, call, req, change in cases:
            with self.subTest(kind=kind):
                first = call(copy.deepcopy(req))
                self.assert_replay(lambda: call(copy.deepcopy(req)), first, kind, req["operation_id"])
                err = self.assert_conflict(lambda: call(dict(req, **change)), "OP_CONFLICT")
                self.assertEqual(err.detail.get("operation_kind"), kind)
        with self.subTest(kind="catalog_load"):
            self.assert_replay(lambda: self.kit.install_catalog("catalog-idem"), self.catalog_first, "catalog_load",
                               "catalog-idem")
            self.assert_conflict(lambda: self.f.install_catalog({"operation_id": "catalog-idem", "actor": A,
                                                                 "domain_id": D, "catalog": self.alt_catalog()}),
                                 "OP_CONFLICT")
        # Exactly one row per first execution.
        self.assertEqual(self.conn.execute("SELECT count(*) FROM domain WHERE label LIKE 'Synthetic Idem%'"
                                           ).fetchone()[0], 1)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM domain_policy WHERE domain_id = ?",
                                           (D,)).fetchone()[0], 2)

    def test_replay_after_later_state_changes_returns_stored_receipt(self) -> None:
        B = self.create_actor()
        issue_req = {"operation_id": "later-grant", "actor": self.A, "domain_id": self.D, "grantee": B,
                     "capability": "read"}
        issued = self.f.issue_grant(issue_req)
        self.revoke(B, "read")
        self.assert_replay(lambda: self.f.issue_grant(dict(issue_req)), issued, "grant_issue", "later-grant")
        self.assert_same_denial(lambda: self.f.list_stream(actor=B, domain_id=self.D), AUTH)  # not re-granted
        pol_req = {"operation_id": "later-policy", "actor": self.A, "domain_id": self.D,
                   "offline_rule": "durable_local"}
        pol = self.f.revise_policy(pol_req)
        self.revise()
        again = self.assert_replay(lambda: self.f.revise_policy(dict(pol_req)), pol, "policy_revise", "later-policy")
        self.assertEqual(again["receipt"]["policy_revision"], 2)
        self.assertEqual(self.conn.execute("SELECT current_policy_revision FROM domain WHERE domain_id = ?",
                                           (self.D,)).fetchone()[0], 3)
        cap_req = self.kit.capture_request("later-cap")
        cap = self.f.capture_source(cap_req)
        self.f.correct_capture(self.correction_request(self.op("later-corr"), cap["receipt"]["source_id"], 1))
        self.assert_replay(lambda: self.f.capture_source(dict(cap_req)), cap, "capture", "later-cap")

    def test_authority_is_rechecked_before_replay_or_conflict(self) -> None:
        # DS-12 §8.1 replay: recheck current authority (revoked -> denied) before returning
        # the stored receipt; DS-09 N-S17: the historical receipt stays preserved.
        req = self.kit.capture_request("revoked-cap")
        first = self.f.capture_source(req)
        stored = self.stored_receipt("capture", "revoked-cap")
        self.revoke(self.A, "capture")
        before = self.counts()
        self.assert_same_denial(lambda: self.f.capture_source(dict(req)), CAP)                   # replay
        self.assert_same_denial(lambda: self.f.capture_source(dict(req, captured_at="2026-12-11T10:00:00+09:00")),
                                CAP)                                                              # would conflict
        self.assert_same_denial(lambda: self.f.get_operation(actor=self.A, domain_id=self.D, kind="capture",
                                                             operation_id="revoked-cap"), CAP)
        self.assertEqual(self.counts(), before)
        self.assertEqual(self.stored_receipt("capture", "revoked-cap"), stored)
        view = self.f.get_source(actor=self.A, domain_id=self.D, source_id=first["receipt"]["source_id"])
        self.assertEqual(view["text"], SYNTHETIC_TEXT)
        # Same for an admin kind. Store-wide administration is Owner-only (RP01 F-03): a second actor
        # holding setup_repair never creates (or replays) one; the Owner's replay is rechecked too.
        B = self.create_actor()
        self.grant(B, "setup_repair")
        breq = {"operation_id": "b-admin-1", "actor": B, "domain_id": self.D, "actor_kind": "software",
                "display_label": "Synthetic Instrument Agent"}
        before = self.counts()
        self.assert_same_denial(lambda: self.f.create_actor(dict(breq)), AUTH)
        self.assertEqual(self.counts(), before)
        areq = dict(breq, operation_id="a-admin-1", actor=self.A)
        self.assertFalse(self.f.create_actor(dict(areq))["replayed"])
        self.assertTrue(self.f.create_actor(dict(areq))["replayed"])
        self.revoke(self.A, "setup_repair")
        before = self.counts()
        self.assert_same_denial(lambda: self.f.create_actor(dict(areq)), AUTH)
        self.assert_same_denial(lambda: self.f.create_actor(dict(areq, display_label="Changed")), AUTH)
        self.assertEqual(self.counts(), before)

    def test_failed_commit_leaves_nothing_and_retry_executes(self) -> None:
        # DS-12 §8.1: rollback leaves nothing; a retry finds no operation and executes normally.
        # Disk-full is simulated with PRAGMA max_page_count on this store connection only.
        conn = self.conn
        default_max = conn.execute("PRAGMA max_page_count").fetchone()[0]
        self.addCleanup(lambda: session(self.kit.facade.store).conn.execute(f"PRAGMA max_page_count = {default_max}"))
        big = "氧化镓薄膜" * 3800  # 19,000 scalars, below the capture limit
        cases = [
            ("capture", "full-cap", lambda: self.capture("full-cap", text=big), "CAP_NOT_DURABLE", "failed"),
            ("domain_create", "full-dom",
             lambda: self.f.create_domain({"operation_id": "full-dom", "actor": self.A, "domain_id": self.D,
                                           "label": "Synthetic Full Domain"}), "OP_FAILED_NO_EFFECT", "failed"),
        ]
        for kind, op_id, call, code, outcome in cases:
            with self.subTest(kind=kind):
                pages = conn.execute("PRAGMA page_count").fetchone()[0]
                conn.execute(f"PRAGMA max_page_count = {pages}")
                try:
                    err = self.assert_writes_nothing(call, code, outcome=outcome)
                finally:
                    conn.execute(f"PRAGMA max_page_count = {default_max}")
                self.assertEqual(err.detail.get("durability"), "pending")
                self.assertEqual(self.f.get_operation(actor=self.A, domain_id=self.D, kind=kind, operation_id=op_id),
                                 {"state": "not_found"})
                retried = call()
                self.assertFalse(retried["replayed"])
                self.assertEqual(self.f.get_operation(actor=self.A, domain_id=self.D, kind=kind,
                                                      operation_id=op_id)["receipt"], retried["receipt"])
        self.assertTrue(self.f.verify(actor=owner_of(self.f))["ok"])


# ---------------------------------------------------------------------------
# DC-04 at service level: operation scope and issuer


class OperationScope(_Base):
    LABEL = "authops-scope"

    def test_capture_has_no_issuer_every_other_kind_is_cli(self) -> None:
        B = self.create_actor()
        self.grant(B, "read")
        self.revoke(B, "read")
        self.create_domain("Synthetic Scope Domain")
        src = self.capture()["receipt"]["source_id"]
        self.f.correct_capture(self.correction_request(self.op("corr"), src, 1))
        rec = self.f.create_record(self.record_request(self.op("rec")))["receipt"]["record_id"]
        self.f.revise_record(self.revise_request(self.op("rev"), rec, 1))
        self.revise()
        rows = self.conn.execute("SELECT operation_kind, issuer FROM operation").fetchall()
        kinds = {k for k, _ in rows}
        self.assertEqual(kinds, {"genesis", "catalog_load", "actor_create", "grant_issue", "grant_revoke",
                                 "domain_create", "capture", "capture_correction", "manual_create", "manual_revise",
                                 "policy_revise"})
        for kind, issuer in rows:
            with self.subTest(kind=kind):
                self.assertEqual(issuer, None if kind == "capture" else "cli")

    def test_same_operation_id_is_distinct_across_kind_domain_actor(self) -> None:
        shared = "shared-op-0001"
        B = self.create_actor()
        self.grant(B, "capture")
        D2 = self.create_domain("Synthetic Scope Two")
        results = {
            ("capture", self.A, self.D): self.capture(shared),
            ("capture", self.A, D2): self.capture(shared, domain=D2),
            ("capture", B, self.D): self.capture(shared, actor=B),
            ("actor_create", self.A, self.D): self.f.create_actor({"operation_id": shared, "actor": self.A,
                                                                   "domain_id": self.D, "actor_kind": "person",
                                                                   "display_label": "Synthetic Shared"}),
            ("manual_create", self.A, self.D): self.f.create_record(self.record_request(shared)),
            ("grant_issue", self.A, D2): self.f.issue_grant({"operation_id": shared, "actor": self.A,
                                                             "domain_id": D2, "grantee": B,
                                                             "capability": "read"}),
        }
        for scope, res in results.items():
            with self.subTest(scope=scope[0]):
                self.assertFalse(res["replayed"])
        sources = {results[k]["receipt"]["source_id"] for k in results if k[0] == "capture"}
        self.assertEqual(len(sources), 3)  # identical text, three scopes, three sources
        rows = self.conn.execute("SELECT operation_kind, actor_id, domain_id, issuer FROM operation WHERE "
                                 "operation_id = ?", (shared,)).fetchall()
        self.assertEqual(sorted((k, a, d) for k, a, d, _ in rows), sorted(results))
        for kind, _a, _d, issuer in rows:
            self.assertEqual(issuer, None if kind == "capture" else "cli")
        # Historical access needs current read (RP02 R02-05): B is capture-only so far, so its own
        # receipt is neither looked up nor replayed; the first acknowledgment above still reached it.
        for call in (lambda: self.f.get_operation(actor=B, domain_id=self.D, kind="capture", operation_id=shared),
                     lambda: self.capture(shared, actor=B)):
            with self.assertRaises(PrimsError) as cm:
                call()
            self.assertEqual(cm.exception.code, "CAP_SCOPE_DENIED")
        self.grant(B, "read")
        for (kind, actor, dom), res in results.items():
            with self.subTest(lookup=kind, same_actor=actor == self.A, same_domain=dom == self.D):
                view = self.f.get_operation(actor=actor, domain_id=dom, kind=kind, operation_id=shared)
                self.assertEqual(view["state"], "completed")
                self.assertEqual(view["receipt"], res["receipt"])
        self.assertEqual(self.f.get_operation(actor=self.A, domain_id=self.D, kind="manual_revise",
                                              operation_id=shared), {"state": "not_found"})
        # A conflict in one scope leaves every other scope's replay intact.
        with self.assertRaises(PrimsError) as cm:
            self.capture(shared, text="另一条合成笔记")
        self.assertEqual(cm.exception.code, "CAP_OPERATION_CONFLICT")
        again = self.capture(shared, actor=B)
        self.assertTrue(again["replayed"])
        self.assertEqual(again["receipt"], results[("capture", B, self.D)]["receipt"])


# ---------------------------------------------------------------------------
# Grants and policy revision (SC §4; WP01 interim admin decisions)


class Grants(_Base):
    LABEL = "authops-grant"
    CATALOG = False

    def setUp(self) -> None:
        super().setUp()
        self.B = self.create_actor("Synthetic Grantee")
        self.capture("grant-base-cap")

    def active_grants(self, domain=_UNSET) -> list:
        return self.conn.execute("SELECT grant_id, grantee_actor_id, capability, policy_revision, valid_to_utc FROM "
                                 "grant_ WHERE domain_id = ? AND grant_status = 'active' ORDER BY grantee_actor_id, "
                                 "capability", ((self.D if domain is _UNSET else domain),)).fetchall()

    def test_issue_and_revoke(self) -> None:
        self.assert_same_denial(lambda: self.f.list_stream(actor=self.B, domain_id=self.D), AUTH)
        res = self.grant(self.B, "read")
        rc = res["receipt"]
        row = self.conn.execute("SELECT g.domain_id, g.policy_revision, g.grantee_actor_id, g.capability, g.route_id, "
                                "g.grant_status, g.valid_to_utc, g.created_seq, o.operation_kind, o.operation_id FROM "
                                "grant_ g JOIN operation o USING (operation_pk) WHERE g.grant_id = ?",
                                (rc["grant_id"],)).fetchone()
        self.assertEqual(row, (self.D, 1, self.B, "read", None, "active", None, rc["commit_seq"], "grant_issue",
                               rc["operation"]["operation_id"]))
        self.assertTrue(self.f.list_stream(actor=self.B, domain_id=self.D)["items"])
        # One active grant per (domain, grantee, capability): a second issue writes nothing.
        err = self.assert_writes_nothing(lambda: self.grant(self.B, "read"), "OP_CONFLICT", outcome="conflict")
        self.assertEqual(err.detail, {"field": "capability"})
        rv = self.revoke(self.B, "read")["receipt"]
        self.assertEqual(rv["revoked"], 1)
        self.assertEqual(self.conn.execute("SELECT grant_status, status_seq FROM grant_ WHERE grant_id = ?",
                                           (rc["grant_id"],)).fetchone(), ("revoked", rv["commit_seq"]))
        self.assert_same_denial(lambda: self.f.list_stream(actor=self.B, domain_id=self.D), AUTH)
        self.assert_writes_nothing(lambda: self.revoke(self.B, "read"), "OP_CONFLICT", outcome="conflict")
        # Re-granting after revocation is a new grant row.
        again = self.grant(self.B, "read")["receipt"]["grant_id"]
        self.assertNotEqual(again, rc["grant_id"])
        self.assertTrue(self.f.list_stream(actor=self.B, domain_id=self.D)["items"])

    def test_grant_administration_needs_setup_repair(self) -> None:
        self.grant(self.B, "read")
        self.grant(self.B, "capture")
        B, D = self.B, self.D
        calls = [
            lambda: self.f.issue_grant({"operation_id": self.op(), "actor": B, "domain_id": D, "grantee": B,
                                        "capability": "setup_repair"}),
            lambda: self.f.revoke_grant({"operation_id": self.op(), "actor": B, "domain_id": D, "grantee": self.A,
                                         "capability": "read"}),
            lambda: self.f.revise_policy({"operation_id": self.op(), "actor": B, "domain_id": D,
                                          "offline_rule": "durable_local"}),
            lambda: self.f.create_actor({"operation_id": self.op(), "actor": B, "domain_id": D,
                                         "actor_kind": "person", "display_label": "Synthetic Sock"}),
            lambda: self.f.create_domain({"operation_id": self.op(), "actor": B, "domain_id": D,
                                          "label": "Synthetic Escalation"}),
            lambda: self.f.install_catalog({"operation_id": self.op(), "actor": B, "domain_id": D,
                                            "catalog": self.alt_catalog()}),
        ]
        before = self.counts()
        for i, call in enumerate(calls):
            with self.subTest(call=i):
                self.assert_same_denial(call, AUTH)
        self.assertEqual(self.counts(), before)

    def test_issue_grant_rejects_invalid_requests(self) -> None:
        base = {"operation_id": "bad-grant", "actor": self.A, "domain_id": self.D, "grantee": self.B,
                "capability": "read"}
        cases = {
            "unknown_capability": (dict(base, capability="superuser"), "capability"),
            "malformed_grantee": (dict(base, grantee="not an id"), "grantee"),
            "unknown_grantee": (dict(base, grantee=unknown_id("actor")), "grantee"),
            "bad_valid_to": (dict(base, valid_to="tomorrow"), "valid_to"),
            "naive_valid_to": (dict(base, valid_to="2027-01-01T00:00:00"), "valid_to"),
            "extra_field": (dict(base, route_id="route_x"), "$"),
        }
        for name, (req, field) in cases.items():
            with self.subTest(case=name):
                err = self.assert_writes_nothing(lambda: self.f.issue_grant(req), "VAL_INVALID", outcome="rejected")
                self.assertEqual(err.detail.get("field"), field)

    def test_ai_egress_grant_is_not_implemented(self) -> None:
        req = {"operation_id": "egress-1", "actor": self.A, "domain_id": self.D, "grantee": self.B,
               "capability": "ai_egress"}
        err = self.assert_writes_nothing(lambda: self.f.issue_grant(req), "WP_NOT_IMPLEMENTED",
                                         outcome="not_implemented")
        self.assertIsInstance(err, NotImplementedYet)
        self.assertEqual(err.detail.get("owner_package"), "WP02")
        self.assertEqual(self.f.get_operation(actor=self.A, domain_id=self.D, kind="grant_issue",
                                              operation_id="egress-1"), {"state": "not_found"})
        # Genesis and domain creation never hand out ai_egress.
        self.create_domain("Synthetic Egress Check")
        self.assertNotIn("ai_egress", OWNER_CAPABILITIES)
        self.assertEqual(self.conn.execute("SELECT count(*) FROM grant_ WHERE capability = 'ai_egress'"
                                           ).fetchone()[0], 0)

    def test_non_durable_local_policy_is_not_implemented(self) -> None:
        for rule in ("bounded_offline", "online_dependent"):
            with self.subTest(rule=rule):
                req = {"operation_id": self.op("pol"), "actor": self.A, "domain_id": self.D, "offline_rule": rule}
                err = self.assert_writes_nothing(lambda: self.f.revise_policy(req), "WP_NOT_IMPLEMENTED",
                                                 outcome="not_implemented")
                self.assertIsInstance(err, NotImplementedYet)
        self.assertEqual(self.conn.execute("SELECT current_policy_revision FROM domain WHERE domain_id = ?",
                                           (self.D,)).fetchone()[0], 1)

    def test_unknown_offline_rule_is_rejected_not_stubbed(self) -> None:
        # DS-12 §4.1: offline_rule ∈ {durable_local, bounded_offline, online_dependent}.
        # An out-of-enumeration value is invalid input (rejected), not a capability owned by
        # another package (not_implemented).
        for rule in ("bogus", "DURABLE_LOCAL", ""):
            with self.subTest(rule=rule):
                req = {"operation_id": self.op("pol"), "actor": self.A, "domain_id": self.D, "offline_rule": rule}
                self.assert_writes_nothing(lambda: self.f.revise_policy(req), "VAL_INVALID", outcome="rejected")

    def test_revise_policy_rejects_invalid_status(self) -> None:
        req = {"operation_id": "pol-bad", "actor": self.A, "domain_id": self.D, "offline_rule": "durable_local",
               "domain_status": "frozen"}
        self.assert_writes_nothing(lambda: self.f.revise_policy(req), "VAL_INVALID", outcome="rejected")

    def test_policy_revision_carries_active_grants_forward(self) -> None:
        vt = self.iso(days=30)
        self.grant(self.B, "read", valid_to=vt)
        self.grant(self.B, "capture")
        self.revoke(self.B, "capture")
        before = self.active_grants()
        self.assertTrue(all(r[3] == 1 for r in before))
        res = self.revise()
        rc = res["receipt"]
        seq = rc["commit_seq"]
        self.assertEqual((rc["policy_revision"], rc["grants_carried"], rc["domain_status"]), (2, len(before), "active"))
        self.assertEqual(self.conn.execute("SELECT current_policy_revision FROM domain WHERE domain_id = ?",
                                           (self.D,)).fetchone()[0], 2)
        pol = self.conn.execute("SELECT authority_source, offline_rule, valid_to_utc, created_seq FROM domain_policy "
                                "WHERE domain_id = ? AND policy_revision = 2", (self.D,)).fetchone()
        self.assertEqual(pol, ("owner_local", "durable_local", None, seq))
        # Old rows superseded in the revising transaction; equivalent rows active at the new revision.
        for grant_id, *_ in before:
            self.assertEqual(self.conn.execute("SELECT grant_status, status_seq, policy_revision FROM grant_ WHERE "
                                               "grant_id = ?", (grant_id,)).fetchone(), ("superseded", seq, 1))
        after = self.active_grants()
        self.assertEqual(sorted((g, c, v) for _, g, c, _, v in after), sorted((g, c, v) for _, g, c, _, v in before))
        self.assertTrue(all(r[3] == 2 for r in after))
        self.assertTrue(set(r[0] for r in after).isdisjoint(r[0] for r in before))
        self.assertIn((self.B, "read", vt), [(g, c, v) for _, g, c, _, v in after])
        self.assertNotIn((self.B, "capture"), [(g, c) for _, g, c, _, _ in after])  # revoked stays revoked
        # Authority continues at the new revision; commit_log binds each commit to its authorizing revision.
        self.assertTrue(self.f.list_stream(actor=self.B, domain_id=self.D)["items"])
        self.assert_same_denial(lambda: self.capture(actor=self.B), CAP)
        nxt = self.capture()
        log = dict(self.conn.execute("SELECT seq, policy_revision FROM commit_log").fetchall())
        self.assertEqual(log[seq], 1)
        self.assertEqual(log[max(log)], 2)
        self.assertFalse(nxt["replayed"])
        self.assertTrue(self.f.verify(actor=owner_of(self.f))["ok"])

    def test_policy_valid_to_is_recorded(self) -> None:
        vt = self.iso(days=7)
        rc = self.revise(valid_to=vt)["receipt"]
        self.assertEqual(self.conn.execute("SELECT valid_to_utc FROM domain_policy WHERE domain_id = ? AND "
                                           "policy_revision = ?", (self.D, rc["policy_revision"])).fetchone()[0], vt)
        self.assertTrue(self.f.list_stream(actor=self.A, domain_id=self.D)["items"])

    def test_retired_domain_cannot_be_reactivated(self) -> None:
        D2 = self.create_domain("Synthetic Retiring")
        self.revise(D2, domain_status="retired")
        self.assert_same_denial(lambda: self.revise(D2, domain_status="active"), AUTH)
        self.assert_same_denial(lambda: self.grant(self.A, "read", domain=D2), AUTH)


# ---------------------------------------------------------------------------
# Clock trust (authority.py; DS-11 authority domains: rollback holds, never extends)


class ClockTrust(_Base):
    LABEL = "authops-clock"
    CATALOG = False

    def setUp(self) -> None:
        super().setUp()
        self.B = self.create_actor("Synthetic Timed Colleague")
        self.capture("clock-base")

    def roll_back_behind_newest_commit(self) -> None:
        self.kit.clock.advance(hours=2)
        self.capture()                           # newest commit at t0 + 2h
        self.kit.clock.set(self.t0 + timedelta(hours=1))

    def test_time_bounded_grant_holds_when_clock_behind_newest_commit(self) -> None:
        vt = self.iso(days=10)
        self.grant(self.B, "read", valid_to=vt)
        self.grant(self.B, "capture", valid_to=vt)
        self.assertTrue(self.f.list_stream(actor=self.B, domain_id=self.D)["items"])
        self.roll_back_behind_newest_commit()
        for name, call in (("read", lambda: self.f.list_stream(actor=self.B, domain_id=self.D)),
                           ("capture", lambda: self.capture(actor=self.B))):
            with self.subTest(call=name):
                err = self.assert_writes_nothing(call, "OP_HELD", outcome="held")
                self.assertEqual(err.detail, {"stage": "clock"})
        # Unbounded authority is unaffected; actors without a grant still get the uniform denial.
        self.assertTrue(self.f.list_stream(actor=self.A, domain_id=self.D)["items"])
        self.assertFalse(self.capture()["replayed"])
        self.assert_same_denial(lambda: self.f.list_stream(actor=unknown_id("actor"), domain_id=self.D), AUTH)
        self.kit.clock.set(self.t0 + timedelta(hours=3))
        self.assertTrue(self.f.list_stream(actor=self.B, domain_id=self.D)["items"])

    def test_time_bounded_policy_holds_when_clock_behind_newest_commit(self) -> None:
        D2 = self.create_domain("Synthetic Timed Domain")
        self.revise(D2, valid_to=self.iso(days=10))
        self.roll_back_behind_newest_commit()
        err = self.assert_writes_nothing(lambda: self.f.list_stream(actor=self.A, domain_id=D2), "OP_HELD",
                                         outcome="held")
        self.assertEqual(err.detail, {"stage": "clock"})
        err = self.assert_writes_nothing(lambda: self.capture(domain=D2), "OP_HELD", outcome="held")
        self.assertEqual(err.detail, {"stage": "clock"})
        self.assert_same_denial(lambda: self.f.list_stream(actor=self.B, domain_id=D2), AUTH)
        self.assertTrue(self.f.list_stream(actor=self.A, domain_id=self.D)["items"])

    def test_clock_rollback_never_extends_expiry(self) -> None:
        self.grant(self.B, "read", valid_to=self.iso(hours=1))
        self.kit.clock.advance(hours=2)
        self.assert_same_denial(lambda: self.f.list_stream(actor=self.B, domain_id=self.D), AUTH)
        self.capture()                           # newest commit after the expiry
        self.kit.clock.set(self.t0 + timedelta(minutes=30))
        with self.assertRaises(PrimsError) as cm:
            self.f.list_stream(actor=self.B, domain_id=self.D)
        self.assertEqual(cm.exception.code, "OP_HELD")
        self.assertEqual(cm.exception.detail, {"stage": "clock"})

    def test_unbounded_authority_unaffected_when_clock_behind_newest_commit(self) -> None:
        self.roll_back_behind_newest_commit()
        self.assertEqual(len(self.f.list_stream(actor=self.A, domain_id=self.D)["items"]), 2)
        self.assertFalse(self.capture()["replayed"])
        self.assertFalse(self.create_actor("Synthetic Late Actor") is None)

    def test_unbounded_authority_unaffected_when_clock_reads_before_policy_start(self) -> None:
        # authority.py: "time-bounded policies/grants ... hold (stage clock); unbounded ones
        # are unaffected"; DS-11: no compulsory trusted time for independently durable
        # authorized local work. A host clock rolled back before the policy's valid_from
        # (e.g. an RTC reset) must not turn durable_local owner authority into a denial.
        self.kit.clock.set(self.t0 - timedelta(days=2))
        with self.subTest(call="read"):
            try:
                page = self.f.list_stream(actor=self.A, domain_id=self.D)
            except PrimsError as exc:
                self.fail(f"unbounded durable_local read refused after clock rollback: {exc.code}")
            else:
                self.assertEqual(len(page["items"]), 1)
        with self.subTest(call="capture"):
            try:
                res = self.capture()
            except PrimsError as exc:
                self.fail(f"unbounded durable_local capture refused after clock rollback: {exc.code}")
            else:
                self.assertFalse(res["replayed"])


# ---------------------------------------------------------------------------
# domain_create is authorized in, and recorded against, a named domain


class DomainCreate(_Base):
    LABEL = "authops-domain"
    CATALOG = False

    def test_authorized_and_recorded_in_named_domain(self) -> None:
        res = self.f.create_domain({"operation_id": "dom-new-1", "actor": self.A, "domain_id": self.D,
                                    "label": "Synthetic Lab Notebook"})
        rc = res["receipt"]
        new = rc["created_domain_id"]
        self.assertNotEqual(new, self.D)
        self.assertEqual((rc["schema"], rc["domain_id"], rc["operation"]),
                         (LOCAL_RECEIPT, self.D, {"kind": "domain_create", "operation_id": "dom-new-1"}))
        op = self.conn.execute("SELECT operation_pk, domain_id, issuer, actor_id, operation_state FROM operation "
                               "WHERE operation_kind = 'domain_create'").fetchone()
        self.assertEqual(op[1:], (self.D, "cli", self.A, "completed"))
        self.assertEqual(self.conn.execute("SELECT label, domain_status, current_policy_revision, created_seq FROM "
                                           "domain WHERE domain_id = ?", (new,)).fetchone(),
                         ("Synthetic Lab Notebook", "active", 1, rc["commit_seq"]))
        self.assertEqual(self.conn.execute("SELECT authority_source, offline_rule, valid_to_utc FROM domain_policy "
                                           "WHERE domain_id = ?", (new,)).fetchall(),
                         [("owner_local", "durable_local", None)])
        grants = self.conn.execute("SELECT grantee_actor_id, capability, policy_revision, grant_status, valid_to_utc, "
                                   "operation_pk FROM grant_ WHERE domain_id = ?", (new,)).fetchall()
        self.assertEqual(sorted(g[1] for g in grants), sorted(OWNER_CAPABILITIES))
        self.assertTrue(all(g[0] == self.A and g[2:] == (1, "active", None, op[0]) for g in grants))
        # The new domain is usable and the store still verifies (projection table created).
        self.assertFalse(self.capture(domain=new)["replayed"])
        self.assertTrue(self.f.list_stream(actor=self.A, domain_id=new)["items"])
        report = self.f.verify(actor=owner_of(self.f))
        self.assertTrue(report["ok"], report)
        self.assertEqual(self.f.get_operation(actor=self.A, domain_id=self.D, kind="domain_create",
                                              operation_id="dom-new-1")["receipt"], rc)
        self.assertEqual(self.f.get_operation(actor=self.A, domain_id=new, kind="domain_create",
                                              operation_id="dom-new-1"), {"state": "not_found"})

    def test_needs_setup_repair_in_the_named_domain(self) -> None:
        B = self.create_actor()
        self.grant(B, "read")
        self.grant(B, "capture")
        req = {"operation_id": "b-dom-1", "actor": B, "domain_id": self.D, "label": "Synthetic B Domain"}
        before = self.counts()
        self.assert_same_denial(lambda: self.f.create_domain(dict(req)), AUTH)
        self.assert_same_denial(lambda: self.f.create_domain(dict(req, domain_id=unknown_id("dom"))), AUTH)
        self.assertEqual(self.counts(), before)
        # A domain setup_repair grant never creates domains (RP01 F-03): Store-wide, Owner-only.
        self.grant(B, "setup_repair")
        before = self.counts()
        self.assert_same_denial(lambda: self.f.create_domain(dict(req)), AUTH)
        self.assertEqual(self.counts(), before)
        # The genesis Owner creates it, authorized by setup_repair in the named domain.
        D3 = self.f.create_domain(dict(req, operation_id="a-dom-1", actor=self.A))["receipt"]["created_domain_id"]
        self.assertEqual(sorted(c for (c,) in self.conn.execute(
            "SELECT capability FROM grant_ WHERE domain_id = ? AND grantee_actor_id = ?", (D3, self.A))),
            sorted(OWNER_CAPABILITIES))
        self.assertTrue(self.capture(domain=D3))
        # B holds nothing in the new domain: an existing domain without grant.
        before = self.counts()
        self.assert_same_denial(lambda: self.f.list_stream(actor=B, domain_id=D3), AUTH)
        self.assert_same_denial(lambda: self.capture(actor=B, domain=D3), CAP)
        self.assert_same_denial(lambda: self.grant(B, "read", domain=D3, actor=B), AUTH)
        self.assertEqual(self.counts(), before)
        # Even the Owner needs setup_repair in the named authorizing domain.
        self.revoke(self.A, "setup_repair", domain=D3)
        oreq = {"operation_id": "a-dom-2", "actor": self.A, "domain_id": D3, "label": "Synthetic Owner Domain"}
        before = self.counts()
        self.assert_same_denial(lambda: self.f.create_domain(dict(oreq)), AUTH)
        self.assertEqual(self.counts(), before)
        self.assertTrue(self.f.create_domain(dict(oreq, domain_id=self.D))["receipt"]["created_domain_id"])

    def test_duplicate_label_conflicts_without_write(self) -> None:
        self.create_domain("Synthetic Unique Label")
        err = self.assert_writes_nothing(lambda: self.create_domain("Synthetic Unique Label"), "OP_CONFLICT",
                                         outcome="conflict")
        self.assertEqual(err.detail, {"field": "label"})


# ---------------------------------------------------------------------------
# Receipts (DS-12 §8.1; SC §11 recomputation)


class Receipts(_Base):
    LABEL = "authops-rcpt"

    def exercise(self) -> list:
        """One first execution of every WP01 write kind; returns (kind, op_id, actor, domain, receipt)."""
        out = []

        def keep(kind, result, op_id, actor=_UNSET, domain=_UNSET):
            self.assertFalse(result["replayed"])
            out.append((kind, op_id, (self.A if actor is _UNSET else actor), (self.D if domain is _UNSET else domain), result["receipt"]))
            return result

        B = self.create_actor()
        out.append(("actor_create", self.conn.execute("SELECT operation_id FROM operation WHERE operation_kind = "
                                                      "'actor_create'").fetchone()[0], self.A, self.D, None))
        keep("grant_issue", self.f.issue_grant({"operation_id": "r-grant", "actor": self.A, "domain_id": self.D,
                                                 "grantee": B, "capability": "capture"}), "r-grant")
        keep("capture", self.capture("r-cap-b", actor=B), "r-cap-b", actor=B)
        keep("grant_revoke", self.f.revoke_grant({"operation_id": "r-revoke", "actor": self.A, "domain_id": self.D,
                                                  "grantee": B, "capability": "capture"}), "r-revoke")
        cap = keep("capture", self.capture("r-cap"), "r-cap")
        keep("capture_correction", self.f.correct_capture(self.correction_request(
            "r-corr", cap["receipt"]["source_id"], 1)), "r-corr")
        imp = self.f.import_source(SYNTHETIC_TEXT.encode("utf-8"), operation_id="r-imp", actor=self.A,
                                   domain_id=self.D, captured_at=CAPTURED_AT, language="zh-Hans+en")
        keep("capture", imp, "r-imp")
        rec = keep("manual_create", self.f.create_record(self.record_request("r-rec")), "r-rec")
        keep("manual_revise", self.f.revise_record(self.revise_request("r-rev", rec["receipt"]["record_id"], 1)),
             "r-rev")
        dom = keep("domain_create", self.f.create_domain({"operation_id": "r-dom", "actor": self.A,
                                                          "domain_id": self.D, "label": "Synthetic Receipts"}),
                   "r-dom")
        keep("capture", self.capture("r-cap-d2", domain=dom["receipt"]["created_domain_id"]), "r-cap-d2",
             domain=dom["receipt"]["created_domain_id"])
        keep("catalog_load", self.f.install_catalog({"operation_id": "r-cat", "actor": self.A, "domain_id": self.D,
                                                     "catalog": self.alt_catalog()}), "r-cat")
        keep("policy_revise", self.revise(), self.conn.execute(
            "SELECT operation_id FROM operation WHERE operation_kind = 'policy_revise'").fetchone()[0])
        return out

    def test_one_receipt_per_completed_operation_and_digests_recompute(self) -> None:
        done = self.exercise()
        # Replays, conflicts and denials add no receipts.
        self.assertTrue(self.capture("r-cap")["replayed"])
        with self.assertRaises(PrimsError):
            self.capture("r-cap", text="另一条合成笔记")
        with self.assertRaises(PrimsError):
            self.capture("r-cap-x", domain=unknown_id("dom"))
        conn = self.conn
        ops = conn.execute("SELECT operation_pk, operation_kind, operation_id, actor_id, domain_id, operation_state, "
                           "payload_digest, created_seq FROM operation").fetchall()
        # genesis + catalog installed by the kit + every first execution above
        self.assertEqual(len(ops), len(done) + 2)
        self.assertEqual(conn.execute("SELECT count(*) FROM receipt").fetchone()[0], len(ops))
        for pk, kind, op_id, actor, dom, state, payload_digest, created_seq in ops:
            with self.subTest(kind=kind, op=op_id):
                self.assertEqual(state, "completed")
                rows = conn.execute("SELECT receipt_kind, receipt_schema, receipt_canonical, receipt_digest, "
                                    "commit_seq FROM receipt WHERE operation_pk = ?", (pk,)).fetchall()
                self.assertEqual(len(rows), 1)
                rkind, rschema, text, digest, commit_seq = rows[0]
                value = canonical.loads_canonical(text.encode("utf-8"), integrity.STORED_LIMITS)
                self.assertEqual(canonical.canonical_text(value), text)                 # canonical form
                self.assertEqual(rschema, integrity.RECEIPT_DOMAINS[rkind])
                self.assertEqual(canonical.digest(rschema, value), digest)             # digest recomputes
                self.assertEqual(commit_seq, created_seq)
                self.assertEqual(conn.execute("SELECT seq FROM commit_log WHERE operation_pk = ?",
                                              (pk,)).fetchall(), [(created_seq,)])
                if rkind == "capture" or "payload_digest" in value:
                    self.assertEqual(value["payload_digest"], payload_digest)
                if rschema == LOCAL_RECEIPT and kind != "genesis":
                    self.assertEqual(value["operation"], {"kind": kind, "operation_id": op_id})
                    self.assertEqual(value["domain_id"], dom)
                    self.assertEqual(value["commit_seq"], created_seq)
        # Every receipt returned by the facade is exactly the stored canonical receipt.
        for kind, op_id, actor, dom, receipt in done:
            if receipt is None:
                continue
            with self.subTest(returned=kind, op=op_id):
                self.assertEqual(self.stored_receipt(kind, op_id, actor=actor, domain=dom).encode("utf-8"),
                                 cbytes(receipt))
        report = self.f.verify(actor=owner_of(self.f))
        self.assertTrue(report["ok"], report)
        self.assertEqual(report["digest_mismatches"], {})
        self.assertEqual(report["pointer_mismatches"], {})
        self.assertEqual(report["unfinished_operations"], 0)

    def test_genesis_receipt_is_the_stored_receipt(self) -> None:
        genesis = self.kit.info["receipt"]
        view = self.f.get_operation(actor=self.A, domain_id=self.D, kind="genesis",
                                    operation_id=genesis["operation"]["operation_id"])
        self.assertEqual(view["state"], "completed")
        self.assertEqual(cbytes(view["receipt"]), cbytes(genesis))


# ---------------------------------------------------------------------------
# get_operation (DS-12 §8.1; DS-09 §3.3 "look up, never blindly resubmit")


class GetOperation(_Base):
    LABEL = "authops-getop"

    def test_not_found_then_completed_with_receipt(self) -> None:
        get = self.f.get_operation
        self.assertEqual(get(actor=self.A, domain_id=self.D, kind="capture", operation_id="look-1"),
                         {"state": "not_found"})
        cap = self.capture("look-1")
        view = get(actor=self.A, domain_id=self.D, kind="capture", operation_id="look-1")
        self.assertEqual(set(view), {"state", "payload_digest", "receipt"})
        self.assertEqual(view["state"], "completed")
        self.assertEqual(view["receipt"], cap["receipt"])
        self.assertEqual(view["payload_digest"], cap["receipt"]["payload_digest"])
        actor_res = self.f.create_actor({"operation_id": "look-2", "actor": self.A, "domain_id": self.D,
                                         "actor_kind": "person", "display_label": "Synthetic Lookup"})
        self.assertEqual(get(actor=self.A, domain_id=self.D, kind="actor_create", operation_id="look-2")["receipt"],
                         actor_res["receipt"])
        rec = self.f.create_record(self.record_request("look-3"))
        view = get(actor=self.A, domain_id=self.D, kind="manual_create", operation_id="look-3")
        self.assertEqual((view["state"], view["receipt"]), ("completed", rec["receipt"]))
        self.assertEqual(view["payload_digest"], rec["receipt"]["payload_digest"])

    def test_lookup_is_scoped(self) -> None:
        B = self.create_actor()
        self.grant(B, "capture")
        self.grant(B, "setup_repair")
        D2 = self.create_domain("Synthetic Lookup Two")
        self.capture("scoped-1")
        get = self.f.get_operation
        # Without current read nothing is looked up at all (RP02 R02-05) ...
        self.assert_same_denial(lambda: get(actor=B, domain_id=self.D, kind="capture", operation_id="scoped-1"),
                                "CAP_SCOPE_DENIED")
        # ... and with it, the lookup stays scoped to the caller's own operations.
        self.grant(B, "read")
        for actor, dom, kind in ((B, self.D, "capture"), (self.A, D2, "capture"),
                                 (self.A, self.D, "capture_correction"), (self.A, self.D, "actor_create")):
            with self.subTest(other_actor=actor != self.A, other_domain=dom != self.D, kind=kind):
                self.assertEqual(get(actor=actor, domain_id=dom, kind=kind, operation_id="scoped-1"),
                                 {"state": "not_found"})
        # Store-wide administration kinds are Owner-only to look up as well (RP01 F-03): a non-Owner
        # holding setup_repair receives the uniform denial, before any lookup.
        for kind in ("actor_create", "domain_create", "catalog_load"):
            with self.subTest(other_actor=True, kind=kind):
                self.assert_same_denial(lambda: get(actor=B, domain_id=self.D, kind=kind, operation_id="scoped-1"),
                                        AUTH)

    def test_denied_uniformly_and_after_revocation(self) -> None:
        self.capture("deny-look-1")
        before = self.counts()
        get = self.f.get_operation
        for kind, code in (("capture", CAP), ("actor_create", AUTH), ("manual_create", AUTH)):
            with self.subTest(kind=kind):
                self.assert_same_denial(lambda: get(actor=self.A, domain_id=unknown_id("dom"), kind=kind,
                                                    operation_id="deny-look-1"), code)
                self.assert_same_denial(lambda: get(actor=unknown_id("actor"), domain_id=self.D, kind=kind,
                                                    operation_id="deny-look-1"), code)
                self.assert_same_denial(lambda: get(actor="bad actor", domain_id=self.D, kind=kind,
                                                    operation_id="deny-look-1"), code)
        self.assertEqual(self.counts(), before)
        self.revoke(self.A, "capture")
        self.assert_same_denial(lambda: get(actor=self.A, domain_id=self.D, kind="capture",
                                            operation_id="deny-look-1"), CAP)

    def test_invalid_operation_id_rejected(self) -> None:
        for bad in ("", "has space", "-leading", "x" * 129, None, 5):
            with self.subTest(op_id=repr(bad)[:20]):
                err = self.assert_writes_nothing(lambda: self.f.get_operation(actor=self.A, domain_id=self.D,
                                                                              kind="capture", operation_id=bad),
                                                 "VAL_INVALID", outcome="rejected")
                self.assertEqual(err.detail, {"field": "operation_id"})

    def test_lookup_on_read_only_handle(self) -> None:
        cap = self.capture("ro-look-1")
        self.kit.reopen(read_only=True)
        before = self.counts()
        view = self.f.get_operation(actor=self.A, domain_id=self.D, kind="capture", operation_id="ro-look-1")
        self.assertEqual((view["state"], view["receipt"]), ("completed", cap["receipt"]))
        self.assertEqual(self.counts(), before)
        self.assertFalse(self.conn.in_transaction)


# ---------------------------------------------------------------------------
# operations.run_system_transaction (SC §8.3 T-REQ/T-DISPATCH/T-INGEST boundary)


class SystemTransaction(_Base):
    LABEL = "authops-systx"
    CATALOG = False

    def run_sys(self, body, *, kind="request", actor=_UNSET, domain=_UNSET, capability="propose"):
        return operations.run_system_transaction(self.f.store, kind, actor_id=(self.A if actor is _UNSET else actor),
                                                 domain_id=(self.D if domain is _UNSET else domain), capability=capability, body=body)

    def test_authorized_transaction_writes_commit_log_without_operation(self) -> None:
        for kind in operations.SYSTEM_TXN_KINDS:
            with self.subTest(kind=kind):
                seen = []
                ops_before = self.conn.execute("SELECT count(*) FROM operation").fetchone()[0]
                rcpt_before = self.conn.execute("SELECT count(*) FROM receipt").fetchone()[0]

                def body(conn, seq, now):
                    self.assertTrue(self.conn.in_transaction)
                    seen.append((seq, now))
                    return {"body": "done", "seq": seq}

                result = self.run_sys(body, kind=kind)
                self.assertEqual(len(seen), 1)
                seq, now = seen[0]
                self.assertEqual(result, {"body": "done", "seq": seq})
                self.assertEqual(now, self.kit.clock())
                row = self.conn.execute("SELECT txn_kind, operation_pk, actor_id, policy_revision, committed_utc FROM "
                                        "commit_log WHERE seq = (SELECT max(seq) FROM commit_log)").fetchone()
                self.assertEqual(row, (kind, None, self.A, 1, fmt_utc(now)))
                self.assertEqual(self.conn.execute("SELECT max(seq) FROM commit_log").fetchone()[0], seq)
                self.assertEqual(self.conn.execute("SELECT count(*) FROM operation").fetchone()[0], ops_before)
                self.assertEqual(self.conn.execute("SELECT count(*) FROM receipt").fetchone()[0], rcpt_before)
                self.assertFalse(self.conn.in_transaction)
        self.assertTrue(self.f.verify(actor=owner_of(self.f))["ok"])

    def test_denied_before_body_and_writes_nothing(self) -> None:
        B = self.create_actor()
        self.grant(B, "read")  # but not propose
        calls = []

        def body(conn, seq, now):
            calls.append(seq)

        before = self.counts()
        for actor, dom in ((self.A, unknown_id("dom")), (unknown_id("actor"), self.D), (B, self.D),
                           ("bad actor", self.D), (self.A, None)):
            with self.subTest(actor=repr(actor)[:24], domain=repr(dom)[:24]):
                self.assert_same_denial(lambda: operations.run_system_transaction(
                    self.f.store, "request", actor_id=actor, domain_id=dom, capability="propose", body=body), AUTH)
        self.assertEqual(calls, [])
        self.assertEqual(self.counts(), before)

    def test_body_error_rolls_back_everything(self) -> None:
        ghost = new_id("held")

        def body(conn, seq, now):
            conn.execute("INSERT INTO held_response VALUES (?,NULL,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                         (ghost, self.f.store.identity.store_instance_id, "sha256:" + "ab"*32, b"{}", seq))
            raise RuntimeError("synthetic body failure")

        before = self.counts()
        with self.assertRaises(RuntimeError):
            self.run_sys(body, kind="ingest")
        self.assertFalse(self.conn.in_transaction)
        self.assertEqual(self.counts(), before)
        self.kit.reopen()
        self.assertIsNone(self.conn.execute("SELECT 1 FROM held_response WHERE held_id = ?", (ghost,)).fetchone())
        self.assertFalse(self.capture()["replayed"])

    def test_body_constraint_violation_is_store_constraint(self) -> None:
        def body(conn, seq, now):
            for _ in range(2):
                conn.execute("INSERT INTO held_response VALUES (?,NULL,'REC_OLD_LINEAGE',NULL,?,?,?,?)",
                             ("held_duplicate", self.f.store.identity.store_instance_id, "sha256:" + "ab"*32, b"{}", seq))

        err = self.assert_writes_nothing(lambda: self.run_sys(body, kind="ingest"), "STORE_CONSTRAINT", outcome="rejected")
        self.assertNotIn(self.A, repr(err.as_dict()))
        self.kit.reopen()
        self.assertIsNone(self.conn.execute("SELECT 1 FROM held_response WHERE held_id='held_duplicate'").fetchone())

    def test_rejects_operation_kinds(self) -> None:
        before = self.counts()
        calls = []
        for kind in ("capture", "admission", "genesis", "incident", "bogus"):
            with self.subTest(kind=kind):
                # RP01 F-02: a typed kernel refusal (was an AssertionError); still nothing runs or is written.
                err = self.assert_writes_nothing(lambda: self.run_sys(lambda conn, seq, now: calls.append(seq),
                                                                      kind=kind), "STORE_CONSTRAINT",
                                                 outcome="rejected")
                self.assertEqual(err.detail, {"rule": "SYSTEM_TXN_UNREGISTERED"})
        self.assertEqual((self.counts(), calls), (before, []))

    def test_read_only_handle_refuses(self) -> None:
        self.kit.reopen(read_only=True)
        calls = []
        err = self.assert_writes_nothing(lambda: self.run_sys(lambda conn, seq, now: calls.append(seq)),
                                         "STORE_NOT_WRITABLE")
        self.assertEqual(err.detail.get("mode"), "read_only")
        self.assertEqual(calls, [])


# ---------------------------------------------------------------------------
# Kernel authority primitives


class AuthorityKernel(_Base):
    LABEL = "authops-kernel"
    CATALOG = False

    def test_authorize_binds_current_grant_and_revision(self) -> None:
        conn = self.conn
        now = self.f.store.now()
        a = auth.authorize(conn, self.A, self.D, "read", now=now)
        grant_id = conn.execute("SELECT grant_id FROM grant_ WHERE domain_id = ? AND grantee_actor_id = ? AND "
                                "capability = 'read' AND grant_status = 'active'", (self.D, self.A)).fetchone()[0]
        self.assertEqual((a.actor_id, a.domain_id, a.capability, a.policy_revision, a.grant_id),
                         (self.A, self.D, "read", 1, grant_id))
        self.revise()
        b = auth.authorize(conn, self.A, self.D, "read", now=self.f.store.now())
        self.assertEqual(b.policy_revision, 2)
        self.assertNotEqual(b.grant_id, grant_id)
        with self.assertRaises(AssertionError):
            auth.authorize(conn, self.A, self.D, "superuser", now=now)
        # ai_egress is route-bound; a route-less authorization never succeeds.
        with self.assertRaises(PrimsError) as cm:
            auth.authorize(conn, self.A, self.D, "ai_egress", now=now)
        self.assertEqual(cm.exception.code, AUTH)
        self.assertFalse(conn.in_transaction)

    def test_visible_domains_reveal_only_current_authority(self) -> None:
        B = self.create_actor()
        D2 = self.create_domain("Synthetic Visible Two")
        D3 = self.create_domain("Synthetic Visible Three")
        D4 = self.create_domain("Synthetic Visible Four")
        for dom in (self.D, D2, D3, D4):
            self.grant(B, "read", domain=dom)
        self.revoke(B, "read", domain=D2)
        self.revise(D3, domain_status="restricted")
        self.revise(D4, domain_status="retired")
        now = self.f.store.now()
        self.assertEqual(auth.visible_domains(self.conn, B, "read", now=now), [self.D])
        self.assertEqual(auth.visible_domains(self.conn, self.A, "read", now=now), sorted([self.D, D2]))
        self.assertEqual(auth.visible_domains(self.conn, self.A, "setup_repair", now=now), sorted([self.D, D2, D3]))
        self.assertEqual(auth.visible_domains(self.conn, unknown_id("actor"), "read", now=now), [])


if __name__ == "__main__":
    unittest.main()
