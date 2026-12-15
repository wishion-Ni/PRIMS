"""Lawful synthetic persisted-proposal fixtures for the bounded L1 WP03 tests.

Positive fixtures are written through the real kernel transactions
(``run_system_transaction`` for request/dispatch/ingest, ``run_operation`` for
route registration and review approvals), with every schema trigger, guard and
Commit Seal active.  No receipt is fabricated and no enforcement is disabled.

A small number of deliberately hostile negative fixtures are also provided:
they are schema-lawful rows whose semantic content would have been blocked by
WP02 (for example a missing catalog rule), plus a schema-level seeded approval
so that WP03 admission itself can be shown to fail closed instead of trusting
persisted state.  They are labelled as hostile and are never used as positive
production evidence.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from prims.catalog import engine as catalog_engine
from prims.core import canonical, pins as pinlib
from prims.core.ids import new_id
from prims.service import receipts, review
from prims.store import authority as auth
from prims.store.coordinator import _read
from prims.store.operations import OperationSpec, run_operation, run_system_transaction
from prims.store.lifecycle import Store
from tests.support import load_fixture

SYNTHETIC_TEXT = "昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。"
DISCLOSURE_SCOPE = [
    "request_id", "domain_id", "catalog_version", "catalog_digest", "catalog",
    "source.source_id", "source.revision", "source.captured_at", "source.text",
    "source.text_sha256", "candidates", "trusted_context",
]


@dataclass
class ProposalFixture:
    request_id: str
    proposal_id: str
    attempt_id: str
    source: dict
    context_digest: str
    authority_binding_digest: str
    catalog_version: str
    groups: dict = field(default_factory=dict)
    payload: dict | None = None
    raw: bytes = b""


def _opid(prefix: str = "w3") -> str:
    return prefix + "-" + new_id("op")[3:20]


def install_catalog(kit, catalog: dict, *, op_id: str | None = None) -> dict:
    return kit.facade.install_catalog({
        "operation_id": op_id or _opid("w3-cat"), "actor": kit.actor, "domain_id": kit.domain,
        "catalog": catalog,
    })


def capture_source(kit, *, text: str = SYNTHETIC_TEXT, op_id: str | None = None) -> dict:
    receipt = kit.facade.capture_source(kit.capture_request(op_id or _opid("w3-cap"), text=text))["receipt"]
    return kit.facade.get_source(actor=kit.actor, domain_id=kit.domain,
                                 source_id=receipt["source_id"], revision=receipt["revision"])


def create_record(kit, type_key: str, label: str, attributes: dict | None = None,
                  aliases: list | None = None, catalog_version: str = "prims.catalog/1") -> str:
    req = {"operation_id": _opid("w3-rec"), "actor": kit.actor, "domain_id": kit.domain,
           "catalog_version": catalog_version, "type": type_key, "label": label,
           "attributes": attributes or {}}
    if aliases:
        req["aliases"] = aliases
    return kit.facade.create_record(req)["receipt"]["record_id"]


def revise_record(kit, record_id: str, base_revision: int, label: str, attributes: dict) -> int:
    return kit.facade.revise_record({
        "operation_id": _opid("w3-rev"), "actor": kit.actor, "domain_id": kit.domain,
        "record_id": record_id, "base_revision": base_revision, "reason": "synthetic revision",
        "label": label, "attributes": attributes,
    })["receipt"]["revision"]


def register_route(store: Store, actor: str, domain_id: str, *, route_id: str | None = None):
    route_id = route_id or new_id("route")
    scope = canonical.canonical_text(DISCLOSURE_SCOPE)
    spec = OperationSpec("route_register", _opid("w3-route"), domain_id, actor, {"route_id": route_id})

    def body(ctx):
        ctx.x("INSERT INTO route VALUES (?,1,'dev_fixture',NULL,'synthetic extraction','tmpl/1',?,NULL,NULL,NULL,?)",
              route_id, scope, ctx.seq)
        ctx.x("INSERT INTO route_status VALUES (?,1,'proposed',NULL,?,?)", route_id, ctx.seq, ctx.seq)
        return {"route_id": route_id}

    run_operation(store, spec, body)
    return route_id


def _record_candidate(kit, record_id: str, revision: int) -> dict:
    view = kit.facade.get_record(actor=kit.actor, domain_id=kit.domain, record_id=record_id,
                                 revision=revision)
    return {"object_id": record_id, "revision": revision, "type": view["type"],
            "label": view["label"], "aliases": view.get("aliases", [])}


def _pins_of_group(group: dict) -> list[tuple[str, int]]:
    pairs = set()
    for op in group.get("operations", []):
        if isinstance(op, dict) and op.get("op") == "add_relation":
            for end in ("subject", "object"):
                ref = op.get(end)
                if isinstance(ref, dict) and set(ref) == {"existing_id", "expected_revision"}:
                    pairs.add((ref["existing_id"], ref["expected_revision"]))
    return sorted(pairs)


def _source_pin(source_view: dict) -> dict:
    return {"source_id": source_view["source_id"], "revision": source_view["revision"],
            "text_sha256": source_view["text_sha256"]}


def _context(kit, *, request_id: str, source_view: dict, candidates: list[tuple[str, int]],
             catalog_version: str | None = None) -> tuple[dict, dict, dict]:
    version = catalog_version or "prims.catalog/1"
    cat = kit.facade.get_catalog(actor=kit.actor, domain_id=kit.domain, catalog_version=version)
    source_pin = _source_pin(source_view)
    context_source = {"source_id": source_pin["source_id"], "revision": source_pin["revision"],
                      "text": source_view["text"], "text_sha256": source_pin["text_sha256"]}
    trusted = {}
    if source_view.get("trusted_capture_time") is not None:
        context_source["captured_at"] = source_view["trusted_capture_time"]
        trusted["ctx:source.captured_at"] = {"type": "instant", "value": source_view["trusted_capture_time"]}
    context = {
        "request_id": request_id, "domain_id": kit.domain, "catalog_version": cat["catalog_version"],
        "catalog_digest": cat["catalog_digest"], "catalog": cat["catalog"],
        "source": context_source,
        "candidates": [_record_candidate(kit, rid, rev) for rid, rev in sorted(candidates)],
        "trusted_context": trusted,
    }
    return context, source_pin, cat


def _authority_digest(kit, *, request_id: str, route_id: str, policy_revision: str,
                      prompt_template_version: str) -> str:
    ident = kit.facade.store.identity
    preimage = {
        "request_id": request_id, "store_instance_id": ident.store_instance_id,
        "lineage_id": ident.lineage_id, "domain_id": kit.domain, "route_id": route_id,
        "recipient": None, "policy_revision": policy_revision,
        "prompt_template_version": prompt_template_version,
        "disclosure_scope": list(DISCLOSURE_SCOPE),
    }
    return canonical.digest("prims.request.authority/1", preimage)


def commit_proposal(kit, *, source_id: str, source_revision: int = 1,
                    candidates: list[tuple[str, int]] | None = None, groups: list[dict] | None = None,
                    unresolved: list | None = None, review_codes: dict[str, list] | None = None,
                    hostile: bool = False, catalog_version: str | None = None,
                    blocked_codes: dict[str, list] | None = None) -> ProposalFixture:
    """Persist one lawful (or explicitly hostile negative) proposal fixture.

    ``review_codes``/``blocked_codes`` map ``group_key`` to persisted
    ``group_state.codes`` objects (review-class or block-class respectively).
    """
    store = kit.facade.store
    candidates = sorted(candidates or [])
    groups = copy.deepcopy(groups or [])
    unresolved = copy.deepcopy(unresolved or [])
    source_view = kit.facade.get_source(actor=kit.actor, domain_id=kit.domain, source_id=source_id,
                                        revision=source_revision)
    request_id = new_id("req")
    attempt_id = new_id("att")
    proposal_id = new_id("prop")
    version = catalog_version or "prims.catalog/1"
    context, source_pin, cat = _context(kit, request_id=request_id, source_view=source_view,
                                        candidates=candidates, catalog_version=version)
    context_digest = canonical.digest("prims.request.context/1", context)
    route_id = register_route(store, kit.actor, kit.domain)
    authority_digest = _authority_digest(kit, request_id=request_id, route_id=route_id,
                                         policy_revision="1", prompt_template_version="tmpl/1")
    payload = {
        "schema": "prims.proposal/1", "request_id": request_id, "source": source_pin,
        "domain_id": kit.domain, "catalog_version": version, "groups": groups,
        "unresolved": unresolved,
    }
    payload_text = canonical.canonical_text(payload)
    payload_digest = canonical.digest("prims.proposal.payload/1", payload)
    raw = payload_text.encode("utf-8")
    raw_sha = canonical.raw_sha256(raw)
    ident = store.identity
    context_text = canonical.canonical_text(context)
    cat_obj = catalog_engine.parse_catalog(cat["catalog"])
    candidate_types = {}
    for rid, rev in candidates:
        view = kit.facade.get_record(actor=kit.actor, domain_id=kit.domain, record_id=rid, revision=rev)
        candidate_types[(rid, rev)] = view["type"]
    actor_ids = {kit.actor}
    group_info: dict[str, dict] = {}
    for group in groups:
        key = group["group_key"]
        pins = _pins_of_group(group)
        if not hostile:
            validated = review.validate_group_content(
                group, source_text=source_view["text"], trusted_context=context["trusted_context"],
                catalog=cat_obj, domain_id=kit.domain, candidate_types=candidate_types,
                actor_ids=actor_ids)
            if validated["pins"] != pins:
                raise AssertionError("fixture pins changed during validation")
        gid = new_id("grp")
        base = pinlib.derive_base(pins)
        codes = []
        if review_codes and key in review_codes:
            codes.extend(review_codes[key])
        if blocked_codes and key in blocked_codes:
            codes.extend(blocked_codes[key])
        status = "blocked" if blocked_codes and key in blocked_codes else "valid"
        digest = review.compute_group_digest(
            group_id=gid, group_key=key, proposal_id=proposal_id, proposal_revision=1,
            context_digest=context_digest, source=source_pin, catalog_version=version,
            domain_id=kit.domain, base=base, group=group)
        group_info[key] = {"group_id": gid, "group_key": key, "group_digest": digest,
                           "pins": pins, "base": base, "codes": codes,
                           "validation_status": status, "group": group}

    def request_body(conn, seq, now):
        conn.execute(
            "INSERT INTO proposal_request (request_id, domain_id, source_id, source_revision, route_id, "
            "route_revision, catalog_version, requested_by, text_sha256, catalog_digest, context_digest, "
            "authority_binding_digest, store_instance_id, lineage_id, recipient, policy_revision, "
            "prompt_template_version, disclosure_scope, created_seq) "
            "VALUES (?, ?, ?, ?, ?, 1, ?, ?, ?, ?, ?, ?, ?, ?, NULL, '1', 'tmpl/1', ?, ?)",
            (request_id, kit.domain, source_id, source_revision, route_id, version, kit.actor,
             source_view["text_sha256"], cat["catalog_digest"], context_digest, authority_digest,
             ident.store_instance_id, ident.lineage_id, canonical.canonical_text(DISCLOSURE_SCOPE), seq))
        for rid, rev in candidates:
            conn.execute("INSERT INTO request_candidate VALUES (?, ?, ?, ?, 'exact_alias', ?)",
                         (request_id, rid, rev, kit.domain, seq))
        conn.execute("INSERT INTO request_context VALUES (?, ?, ?, ?)",
                     (request_id, context_text, context_digest, seq))
        conn.execute("INSERT INTO request_attempt VALUES (?, ?, 'prepared', NULL, NULL, NULL, NULL, ?, ?, ?, ?)",
                     (attempt_id, request_id, ident.store_instance_id, ident.lineage_id, seq, seq))

    run_system_transaction(store, "request", actor_id=kit.actor, domain_id=kit.domain, body=request_body)

    def dispatch_body(conn, seq, now):
        conn.execute("UPDATE request_attempt SET attempt_state = 'dispatched', dispatch_authority_digest = ?, "
                     "state_seq = ? WHERE attempt_id = ?", (authority_digest, seq, attempt_id))

    run_system_transaction(store, "dispatch", actor_id=kit.actor, domain_id=kit.domain, body=dispatch_body)

    def raw_body(conn, seq, now):
        conn.execute("UPDATE request_attempt SET attempt_state = 'response_received', raw_sha256 = ?, "
                     "raw_bytes = ?, state_seq = ? WHERE attempt_id = ?", (raw_sha, raw, seq, attempt_id))

    run_system_transaction(store, "ingest", actor_id=kit.actor, domain_id=kit.domain, body=raw_body)

    def final_body(conn, seq, now):
        conn.execute("INSERT INTO proposal VALUES (?, ?, ?, 1, ?)", (proposal_id, kit.domain, request_id, seq))
        conn.execute("INSERT INTO proposal_revision VALUES (?, 1, ?, ?, 'model_response', NULL, NULL, NULL, ?)",
                     (proposal_id, payload_text, payload_digest, seq))
        for info in group_info.values():
            gid = info["group_id"]
            conn.execute("INSERT INTO proposal_group VALUES (?, ?, ?, ?, ?, ?)",
                         (gid, kit.domain, proposal_id, request_id, info["group_key"], seq))
            for obj, rev in info["pins"]:
                conn.execute("INSERT INTO group_pin VALUES (?, 1, ?, ?, ?, ?)",
                             (gid, obj, rev, request_id, seq))
            conn.execute("INSERT INTO group_state VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?)",
                         (gid, proposal_id, request_id, info["group_digest"],
                          canonical.canonical_text(info["base"]), info["validation_status"],
                          canonical.canonical_text(info["codes"]), seq))
            conn.execute("INSERT INTO review_generation VALUES (?, 1, 'initial', NULL, ?)", (gid, seq))
        conn.execute("INSERT INTO request_outcome (request_id, attempt_id, domain_id, store_instance_id, "
                     "lineage_id, outcome, error_code, held_id, created_seq) "
                     "VALUES (?, ?, ?, ?, ?, 'committed', NULL, NULL, ?)",
                     (request_id, attempt_id, kit.domain, ident.store_instance_id, ident.lineage_id, seq))

    run_system_transaction(store, "ingest", actor_id=kit.actor, domain_id=kit.domain, body=final_body)
    return ProposalFixture(request_id=request_id, proposal_id=proposal_id, attempt_id=attempt_id,
                           source=source_pin, context_digest=context_digest,
                           authority_binding_digest=authority_digest, catalog_version=version,
                           groups=group_info, payload=payload, raw=raw)


def ds10_group(key: str, *, specimen_id: str, specimen_revision: int, instrument_id: str,
               instrument_revision: int) -> dict:
    """DS-10 §2.5 narrow g1 group, retargeted to the fixture's exact candidate pairs."""
    group = copy.deepcopy(load_fixture("ds10/proposal.json")["groups"][0])
    group["group_key"] = key
    for op in group["operations"]:
        if op["op"] == "add_relation":
            if op["rel_type"] == "measured_specimen":
                op["object"] = {"existing_id": specimen_id, "expected_revision": specimen_revision}
            elif op["rel_type"] == "used_instrument":
                op["object"] = {"existing_id": instrument_id, "expected_revision": instrument_revision}
    return group


def ds10_unresolved() -> list:
    return copy.deepcopy(load_fixture("ds10/proposal.json")["unresolved"])


def minimal_group(key: str = "g1", *, temp_id: str = "tmp_measure") -> dict:
    """A minimal valid measurement group with one attribute and no candidate pin."""
    return {
        "group_key": key,
        "summary": "synthetic minimal measurement event",
        "operations": [
            {
                "op": "create_object", "temp_id": temp_id, "type": "measurement_event",
                "label": "synthetic measurement event",
                "attributes": {"attempt_count": 1},
                "field_evidence": {
                    "attributes.attempt_count": {
                        "basis": "source_anchor",
                        "anchor": {"start": 15, "end": 16, "quote": "3"},
                        "certainty": "explicit_statement",
                        "epistemic_status": "reported",
                    },
                },
                "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
            },
        ],
    }


def confirmation_group(key: str = "g1", *, specimen_id: str, specimen_revision: int,
                       instrument_id: str, instrument_revision: int) -> dict:
    """A valid group that confirms an unresolved mention through an exact pinned relation."""
    group = minimal_group(key)
    group["operations"].append({
        "op": "add_relation", "rel_type": "used_instrument",
        "subject": {"temp_id": "tmp_measure"},
        "object": {"existing_id": instrument_id, "expected_revision": instrument_revision},
        "qualifiers": {"role": "instrument", "evidence_status": "stated"},
        "field_evidence": {
            "$assertion": {
                "basis": "source_anchor",
                "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                "certainty": "explicit_statement",
                "epistemic_status": "reported",
            },
        },
        "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
    })
    return group


def interval_group(*, instrument_id: str, instrument_revision: int) -> dict:
    """A hostile group requiring the deferred interval/actual-use validation."""
    return {
        "group_key": "iv",
        "summary": "synthetic interval binding requiring deferred validation",
        "operations": [
            {
                "op": "create_object", "temp_id": "tmp_binding",
                "type": "configuration_use_binding", "label": "synthetic binding",
                "attributes": {
                    "role": "pump_path",
                    "effective_scope": {
                        "kind": "interval",
                        "start": {"kind": "instant", "literal": "2026-01-05 11:00",
                                  "timezone": "unknown", "precision": "minute"},
                        "end": {"kind": "instant", "literal": "2026-01-05 11:30",
                                "timezone": "unknown", "precision": "minute"},
                        "precision": "minute", "status": "reported",
                    },
                    "applicability": "reported",
                },
                "field_evidence": {
                    "attributes.role": {
                        "basis": "source_anchor",
                        "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                        "certainty": "explicit_statement", "epistemic_status": "reported",
                    },
                    "attributes.effective_scope": {
                        "basis": "source_anchor",
                        "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                        "certainty": "explicit_statement", "epistemic_status": "reported",
                    },
                    "attributes.effective_scope.start": {
                        "basis": "source_anchor",
                        "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                        "certainty": "explicit_statement", "epistemic_status": "reported",
                    },
                    "attributes.effective_scope.end": {
                        "basis": "source_anchor",
                        "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                        "certainty": "explicit_statement", "epistemic_status": "reported",
                    },
                    "attributes.applicability": {
                        "basis": "source_anchor",
                        "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                        "certainty": "explicit_statement", "epistemic_status": "reported",
                    },
                },
                "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
            },
            {
                "op": "add_relation", "rel_type": "binding_uses_instrument",
                "subject": {"temp_id": "tmp_binding"},
                "object": {"existing_id": instrument_id, "expected_revision": instrument_revision},
                "qualifiers": {"evidence_status": "stated"},
                "field_evidence": {
                    "$assertion": {
                        "basis": "source_anchor",
                        "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
                        "certainty": "explicit_statement", "epistemic_status": "reported",
                    },
                },
                "anchor": {"start": 3, "end": 7, "quote": "光谱仪A"},
            },
        ],
    }


def pending_group(*, specimen_id: str, specimen_revision: int) -> dict:
    """A hostile group with a positive pending edge (deferred positive-pending scope)."""
    group = minimal_group("pend")
    group["operations"].append({
        "op": "add_relation", "rel_type": "measured_specimen",
        "subject": {"temp_id": "tmp_measure"},
        "object": {"existing_id": specimen_id, "expected_revision": specimen_revision},
        "qualifiers": {"role": "specimen", "evidence_status": "pending"},
        "field_evidence": {
            "$assertion": {
                "basis": "derived", "derivation": "synthetic pending participant",
                "certainty": "inferred_interpretation", "epistemic_status": "inferred",
            },
        },
        "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
    })
    return group


def missing_catalog_group() -> dict:
    """A hostile group whose type is not a rule of the installed DS-10 catalog."""
    return {
        "group_key": "ms",
        "summary": "synthetic group with a missing catalog rule",
        "operations": [
            {
                "op": "create_object", "temp_id": "tmp_missing",
                "type": "configuration_template", "label": "synthetic missing-rule object",
                "attributes": {}, "field_evidence": {},
                "anchor": {"start": 7, "end": 15, "quote": "测量了氧化镓薄膜"},
            },
        ],
    }


# ---------------------------------------------------------------------------
# Hostile negative fixture support

def seed_approval(kit, fixture: ProposalFixture, *, group_key: str, operation_id: str | None = None) -> str:
    """Seed a schema-lawful active approval for a hostile persisted proposal.

    Used only for negative fail-closed admission tests where the real review
    validation would (correctly) refuse to create the approval.  The approval
    still passes every schema trigger and kernel transaction rule.
    """
    store = kit.facade.store
    group = fixture.groups[group_key]
    gid = group["group_id"]
    proposal_id = fixture.proposal_id
    with _read(store) as conn:
        row = conn.execute(
            "SELECT p.current_revision, p.request_id, pr.catalog_version, pr.catalog_digest, "
            "pr.context_digest, pr.authority_binding_digest, pr.source_id, pr.source_revision, pr.text_sha256 "
            "FROM proposal p JOIN proposal_request pr ON pr.request_id = p.request_id "
            "WHERE p.proposal_id = ? AND p.domain_id = ?", (proposal_id, kit.domain)).fetchone()
        state = conn.execute(
            "SELECT group_digest, base_canonical, codes, validation_status FROM group_state "
            "WHERE group_id = ? AND proposal_revision = ?", (gid, row[0])).fetchone()
        pin_rows = conn.execute(
            "SELECT object_id, object_revision FROM group_pin WHERE group_id = ? AND proposal_revision = ? "
            "ORDER BY object_id, object_revision", (gid, row[0])).fetchall()
        gen = conn.execute("SELECT max(generation) FROM review_generation WHERE group_id = ?",
                           (gid,)).fetchone()[0]
    current_revision, request_id, catalog_version, catalog_digest, context_digest, authority_digest, \
        source_id, source_revision, text_sha = row
    group_digest, base_canonical, codes_text, _status = state
    base = canonical.strict_loads(base_canonical.encode("utf-8"), review._PAYLOAD_LIMITS)
    codes = canonical.strict_loads(codes_text.encode("utf-8"), review._PAYLOAD_LIMITS)
    review_codes = review._review_codes(codes)
    approval_id = new_id("appr")
    binding_values = {
        "approval_id": approval_id, "proposal_id": proposal_id,
        "proposal_revision": current_revision, "review_generation": gen,
        "group_id": gid, "group_key": group_key, "group_digest": group_digest,
        "context_digest": context_digest, "authority_binding_digest": authority_digest,
        "source_id": source_id, "source_revision": source_revision, "text_sha256": text_sha,
        "catalog_version": catalog_version, "catalog_digest": catalog_digest, "base": base,
        "approved_by": kit.actor, "domain_id": kit.domain,
        "store_instance_id": store.identity.store_instance_id,
        "lineage_id": store.identity.lineage_id,
        "digest_profile": canonical.CANONICAL_PROFILE,
    }
    approval_digest = receipts.approval_digest(binding_values)
    acks = [{"code": c["code"], "path": c["path"], "note": "acknowledged"} for c in review_codes]
    ack_digest = receipts.ack_set_digest(approval_id, approval_digest, acks)
    spec = OperationSpec("review_approve", operation_id or _opid("w3-seed"), kit.domain, kit.actor,
                         {"seed": approval_id})

    def body(ctx):
        for obj, rev in pin_rows:
            ctx.x("INSERT INTO approval_pin VALUES (?,?,?,?,?,?,?)", approval_id, obj, rev, kit.domain,
                  gid, current_revision, ctx.seq)
        for c in sorted(review_codes, key=lambda c: (c["code"], c["path"])):
            ctx.x("INSERT INTO approval_ack VALUES (?,?,?,?,?,?)", approval_id, c["code"], c["path"],
                  kit.domain, "acknowledged", ctx.seq)
        ctx.x(
            "INSERT INTO approval VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',NULL,?,?,?)",
            approval_id, kit.domain, proposal_id, current_revision, gen, gid, group_key, request_id,
            group_digest, context_digest, authority_digest, source_id, source_revision, text_sha,
            catalog_version, catalog_digest, base_canonical, kit.actor,
            store.identity.store_instance_id, store.identity.lineage_id,
            canonical.CANONICAL_PROFILE, approval_digest, ack_digest, ctx.now_s,
            ctx.operation_pk, ctx.seq, ctx.seq)
        return {}

    run_operation(store, spec, body)
    return approval_id


def admission_request(kit, fixture: ProposalFixture, *, group_key: str, approval_id: str,
                      operation_id: str | None = None, group_digest: str | None = None,
                      proposal_revision: int | None = None) -> dict:
    info = fixture.groups[group_key]
    operation = {
        "operation_id": operation_id or _opid("w3-adm"),
        "scope": {"issuer": "cli", "actor": kit.actor, "domain_id": kit.domain,
                  "store_instance_id": kit.facade.store.identity.store_instance_id,
                  "lineage_id": kit.facade.store.identity.lineage_id,
                  "operation_kind": "admission"},
        "proposal_id": fixture.proposal_id,
        "proposal_revision": proposal_revision if proposal_revision is not None else 1,
        "group_id": info["group_id"],
        "group_digest": group_digest or info["group_digest"],
    }
    return {"operation": operation, "approval_id": approval_id}
