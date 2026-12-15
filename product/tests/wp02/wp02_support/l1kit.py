"""Synthetic L1 service-lifecycle kit (R1-L1-02-A01). Synthetic data only; no network, no secrets.

Builds a real DEV store through the public facade, seeds the route and the route-bound ``ai_egress`` grant through
the kernel (the facade cannot issue ``ai_egress`` at I-1), and exposes the registered in-process fixture transport.
"""

from __future__ import annotations

import copy
import json
from contextlib import contextmanager

from prims.ai import context as aictx
from prims.core import canonical
from prims.core.ids import new_id
from prims.service import request as svc
from prims.store import operations
from prims.store.coordinator import _read
from tests.support import load_fixture
from tests.support.storekit import session, synthetic_store

SOURCE_TEXT = "Synthetic note: Instrument ALPHA measured Specimen BETA once; the signal looked noisy."
SCOPE_TRUSTED = list(aictx.derive_disclosure_scope(
    {"request_id": 1, "domain_id": 1, "catalog_version": 1, "catalog_digest": 1, "catalog": 1,
     "source": {"source_id": 1, "revision": 1, "captured_at": 1, "text": 1, "text_sha256": 1},
     "candidates": 1, "trusted_context": 1}))
SCOPE_UNTRUSTED = [p for p in SCOPE_TRUSTED if p != "source.captured_at"]


class L1Env:
    """One synthetic DEV store plus a seeded route/grant, a captured source and candidate records."""

    def __init__(self, kit, *, scope=None) -> None:
        self.kit = kit
        self.f = kit.facade
        self.store = kit.facade._store
        self.owner, self.domain = kit.actor, kit.domain
        self.route_id = None
        self.scope = scope

    # -- seeding ---------------------------------------------------------------------------------
    def op(self, kind, body, domain=None):
        return operations.run_operation(self.store, operations.OperationSpec(
            kind, new_id("op"), domain or self.domain, self.owner, {"synthetic": kind}), body)

    def seed_route(self, *, kind="dev_fixture", scope=None, recipient=None, template="tmpl/1",
                   route_id=None) -> tuple[str, int]:
        scope = scope if scope is not None else (self.scope or SCOPE_TRUSTED)
        rid = route_id or new_id("route")

        def body(ctx):
            rev = ctx.x("SELECT ifnull(max(route_revision), 0) + 1 FROM route WHERE route_id = ?",
                        rid).fetchone()[0]
            ctx.x("INSERT INTO route VALUES (?,?,?,?,'synthetic extraction',?,?,NULL,NULL,NULL,?)", rid, rev, kind,
                  recipient, template, json.dumps(scope), ctx.seq)
            ctx.x("INSERT INTO route_status VALUES (?,?,'proposed',NULL,?,?)", rid, rev, ctx.seq, ctx.seq)
            return {"route_id": rid}

        self.op("route_register", body)
        rev = self.one("SELECT max(route_revision) FROM route WHERE route_id = ?", rid)
        self.route_id = rid
        return rid, rev

    @contextmanager
    def route_status(self, status):
        """Inject a route status for the service's route reads.

        At I-1 no kernel writer changes ``route_status`` after its ``proposed`` insert (approval and suspension
        belong to a later package), so ``approved`` / ``suspended`` / ``retired`` are presented to the service
        through its single route-read seam; every other fact is read from the real store.
        """
        import dataclasses
        original = svc._read_route

        def patched(db, route_id, revision=None):
            route = original(db, route_id, revision)
            return None if route is None else dataclasses.replace(route, status=status)

        svc._read_route = patched
        try:
            yield
        finally:
            svc._read_route = original

    def grant_egress(self, rid, rev, *, actor=None, valid_to=None):
        actor = actor or self.owner

        def body(ctx):
            gid = new_id("grant")
            ctx.x("INSERT INTO grant_ VALUES (?,?,?,?,'ai_egress',?,?,'active',?,?,?,?)", gid, self.domain,
                  ctx.policy_revision, actor, rid, rev, valid_to, ctx.operation_pk, ctx.seq, ctx.seq)
            return {"grant_id": gid}

        self.op("grant_issue", body)

    def revoke_egress(self):
        def body(ctx):
            n = ctx.x("UPDATE grant_ SET grant_status = 'revoked', status_seq = ? WHERE capability = 'ai_egress' "
                      "AND grant_status = 'active'", ctx.seq).rowcount
            return {"revoked": n}

        self.op("grant_revoke", body)

    def capture(self, op_id, text=SOURCE_TEXT, **kw):
        return self.f.capture_source(self.kit.capture_request(op_id, text, **kw))["receipt"]

    def create_record(self, label, type_key="specimen", aliases=(), attrs=None, op=None):
        r = self.f.create_record({
            "operation_id": op or new_id("op"), "actor": self.owner, "domain_id": self.domain,
            "catalog_version": self.catalog_version(), "type": type_key, "label": label,
            "attributes": attrs or {}, "aliases": list(aliases)})
        return r["receipt"]

    # -- reads ------------------------------------------------------------------------------------
    def one(self, sql, *args):
        with _read(self.store) as c:
            row = c.execute(sql, args).fetchone()
        return None if row is None else row[0]

    def rows(self, sql, *args):
        with _read(self.store) as c:
            return [tuple(r) for r in c.execute(sql, args).fetchall()]

    def count(self, table):
        return self.one(f"SELECT count(*) FROM {table}")

    def catalog_version(self):
        return self.one("SELECT catalog_version FROM catalog_version WHERE status = 'active' "
                        "ORDER BY created_seq DESC LIMIT 1")

    # -- request helpers ----------------------------------------------------------------------------
    def enrichment(self, source_id, revision=1, *, route=None, recipient=None, template="tmpl/1", scope=None):
        rid = route or self.route_id
        return {"actor": self.owner, "domain_id": self.domain, "source_id": source_id, "source_revision": revision,
                "route_id": rid, "recipient": recipient, "prompt_template_version": template,
                "disclosure_scope": scope if scope is not None else (self.scope or SCOPE_TRUSTED)}

    def ref(self, ack):
        return {"actor": self.owner, "domain_id": self.domain, "request_id": ack["request_id"],
                "attempt_id": ack["attempt_id"]}

    def raw_msg(self, ack, raw):
        return {**self.ref(ack), "raw": raw}

    def context_of(self, ack):
        return self.f.build_context({"actor": self.owner, "domain_id": self.domain, "request_id": ack["request_id"]})

    def register_fixture(self, fn=None, route=None):
        svc.register_dev_fixture_transport(self.store, route or self.route_id, fn or (lambda d: None))

    def cleanup(self):
        if self.route_id:
            svc.unregister_dev_fixture_transport(self.store, self.route_id)


@contextmanager
def l1_env(label="l1", *, scope=None, clock=None, trusted=True):
    with synthetic_store(label, catalog=True, clock=clock) as kit:
        env = L1Env(kit, scope=scope if scope is not None else (None if trusted else SCOPE_UNTRUSTED))
        try:
            yield env
        finally:
            env.cleanup()


# ---------------------------------------------------------------------------------------------------------
# Synthetic proposal builders (the model-response side; all values are synthetic)

def anchor(text: str, quote: str) -> dict:
    start = text.index(quote)
    return {"start": start, "end": start + len(quote), "quote": quote}


def unknown_attr(reason="not stated in source"):
    return {"unknown": True, "reason": reason}


def unknown_evidence(names, reason="not stated in source"):
    return {f"attributes.{n}": {"basis": "unknown", "reason": reason, "certainty": "unknown",
                                "epistemic_status": "unknown"} for n in names}


def measure_group(context: dict, key="g1", *, text=SOURCE_TEXT) -> dict:
    """A valid group: a measurement event relating the existing specimen and instrument candidates."""
    cands = {c["type"]: c for c in context["candidates"]}
    a_sp, a_in = anchor(text, "Specimen BETA"), anchor(text, "Instrument ALPHA")
    ev = {"basis": "source_anchor", "anchor": a_sp, "certainty": "explicit_statement", "epistemic_status": "reported"}
    ev2 = dict(ev, anchor=a_in)
    return {"group_key": key, "summary": "synthetic measurement", "operations": [
        {"op": "create_object", "temp_id": "tmp_m", "type": "measurement_event", "label": "synthetic measurement",
         "attributes": {"occurred": unknown_attr(), "attempt_count": unknown_attr(), "observation": unknown_attr()},
         "field_evidence": unknown_evidence(["occurred", "attempt_count", "observation"]),
         "anchor": anchor(text, "measured")},
        {"op": "add_relation", "rel_type": "measured_specimen", "subject": {"temp_id": "tmp_m"},
         "object": {"existing_id": cands["specimen"]["object_id"], "expected_revision": cands["specimen"]["revision"]},
         "qualifiers": {"role": "specimen", "evidence_status": "stated"}, "field_evidence": {"$assertion": ev},
         "anchor": a_sp},
        {"op": "add_relation", "rel_type": "used_instrument", "subject": {"temp_id": "tmp_m"},
         "object": {"existing_id": cands["instrument"]["object_id"],
                    "expected_revision": cands["instrument"]["revision"]},
         "qualifiers": {"role": "instrument", "evidence_status": "stated"}, "field_evidence": {"$assertion": ev2},
         "anchor": a_in}]}


def blocked_group(key="g2", *, text=SOURCE_TEXT) -> dict:
    """A group blocked by a fabricated operation anchor (every attribute an explicit unknown)."""
    return {"group_key": key, "summary": "blocked: fabricated anchor", "operations": [
        {"op": "create_object", "temp_id": "tmp_bad", "type": "configuration_change", "label": "synthetic change",
         "attributes": {"occurred": unknown_attr(), "component": unknown_attr(), "note": unknown_attr()},
         "field_evidence": unknown_evidence(["occurred", "component", "note"]),
         "anchor": {"start": 0, "end": 5, "quote": "wrong"}}]}


def proposal(context: dict, groups: list, **overrides) -> bytes:
    src = context["source"]
    body = {"schema": "prims.proposal/1", "request_id": context["request_id"],
            "source": {"source_id": src["source_id"], "revision": src["revision"], "text_sha256": src["text_sha256"]},
            "domain_id": context["domain_id"], "catalog_version": context["catalog_version"], "groups": groups,
            "unresolved": []}
    body.update(overrides)
    return json.dumps(body, ensure_ascii=False).encode("utf-8")


# ---------------------------------------------------------------------------------------------------------
# Environment conveniences added for the L1 service tests

REQUEST_TABLES = ("proposal_request", "request_candidate", "request_context", "request_attempt", "request_outcome",
                  "held_response", "proposal", "proposal_revision", "proposal_group", "group_pin", "group_state",
                  "review_generation", "commit_log")


def _correct(self, source_id, base, text):
    return self.f.correct_capture({
        "operation_id": new_id("op"), "actor": self.owner, "domain_id": self.domain, "source_id": source_id,
        "base_revision": base, "reason": "synthetic correction",
        "original": {"encoding": "UTF-8", "language": "en", "normalization": "none", "text": text}})


def _install_catalog_2(self):
    cat = copy.deepcopy(load_fixture("ds10/catalog.json"))
    cat["version"] = "prims.catalog/2"
    return self.f.install_catalog({"operation_id": new_id("op"), "actor": self.owner, "domain_id": self.domain,
                                   "catalog": cat})


def _revise_policy(self):
    return self.f.revise_policy({"operation_id": new_id("op"), "actor": self.owner, "domain_id": self.domain,
                                 "offline_rule": "durable_local"})


def _counts(self, tables=REQUEST_TABLES):
    return {t: self.count(t) for t in tables}


def _ready(self, label="c1", text=SOURCE_TEXT, *, fixture=None, scope=None, records=True, capture_kw=None,
           **route_kw):
    """Captured source, candidate records, a proposed DEV fixture route, the exact ai_egress grant and a fixture."""
    cap = self.capture(label, text, **(capture_kw or {}))
    if records:
        self.create_record("Specimen BETA", "specimen")
        self.create_record("Instrument ALPHA", "instrument", aliases=["ALPHA"])
    rid, rev = self.seed_route(scope=scope, **route_kw)
    self.grant_egress(rid, rev)
    self.fixture_calls = []

    def default(delivery):
        self.fixture_calls.append(delivery["attempt_id"])
        return proposal(delivery["context"], [measure_group(delivery["context"])])

    self.register_fixture(fixture or default)
    return cap


def _prepared(self, cap):
    return self.f.request_enrichment(self.enrichment(cap["source_id"], cap["revision"]))


def _dispatched(self, cap):
    ack = self.prepared(cap)
    self.f.request_proposal(self.ref(ack))
    return ack


def _received(self, cap, raw=None):
    ack = self.dispatched(cap)
    raw = raw if raw is not None else svc.take_dev_fixture_response(self.store, ack["attempt_id"])
    self.f.store_raw_response(self.raw_msg(ack, raw))
    return ack


def _validate(self, ack):
    return self.f.validate_proposal(self.ref(ack))


def _outcome(self, ack):
    return self.rows("SELECT outcome, error_code, held_id FROM request_outcome WHERE request_id = ?",
                     ack["request_id"])


def _attempt_state(self, ack):
    return self.one("SELECT attempt_state FROM request_attempt WHERE attempt_id = ?", ack["attempt_id"])


for _n, _f in (("correct", _correct), ("install_catalog_2", _install_catalog_2), ("revise_policy", _revise_policy),
               ("counts", _counts), ("ready", _ready), ("prepared", _prepared), ("dispatched", _dispatched),
               ("received", _received), ("validate", _validate), ("outcome", _outcome),
               ("attempt_state", _attempt_state)):
    setattr(L1Env, _n, _f)
