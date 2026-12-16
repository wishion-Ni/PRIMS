"""Shared helpers for bounded synthetic L1 joint integration tests (synthetic only).

Actual end-to-end proposals are produced by the accepted WP02 service through
the public facade, using the existing WP02 synthetic ``dev_fixture`` transport
seam.  WP03 review/admission operations use the public facade.  Only the
route/``ai_egress`` seeding needed at L1 (the facade has no route issue API)
uses the existing kernel operation seam from the WP02 test kit.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path

from prims.catalog import engine as catalog_engine
from prims.ai import l1_validation, persisted
from prims.core import canonical
from prims.core.errors import PrimsError
from prims.service import review as review_service
from prims.service.request import CatalogEnginePort
from tests.wp02.wp02_support.l1kit import (
    SOURCE_TEXT,
    anchor,
    blocked_group,
    measure_group,
    proposal,
    unknown_attr,
    unknown_evidence,
)

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
FIXTURES = PRODUCT_ROOT / "fixtures" / "integration"
_PAYLOAD_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=32, max_object_keys=2048,
                                   max_list_items=4096, max_string=100000)


def load_integration_catalog() -> dict:
    return json.loads((FIXTURES / "catalog_l1_integration.json").read_text(encoding="utf-8"))


def load_note_text() -> str:
    return json.loads((FIXTURES / "synthetic_note.json").read_text(encoding="utf-8"))["text"]


def install_integration_catalog(env) -> dict:
    catalog = load_integration_catalog()
    env.f.install_catalog({
        "operation_id": "integration-catalog", "actor": env.owner, "domain_id": env.domain,
        "catalog": catalog,
    })
    return catalog


def valid_measure_group(ctx, key="g1"):
    return measure_group(ctx, key)


def pending_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    group["operations"][1]["qualifiers"]["evidence_status"] = "pending"
    return group


def missing_type_group(ctx, key="g2"):
    return {
        "group_key": key, "summary": "missing catalog rule", "operations": [
            {"op": "create_object", "temp_id": "tmp_x", "type": "configuration_template",
             "label": "synthetic missing type", "attributes": {}, "field_evidence": {},
             "anchor": anchor(ctx["source"]["text"], "measured")},
        ],
    }


def bad_attribute_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    group["operations"][0]["attributes"]["bogus"] = "x"
    group["operations"][0]["field_evidence"]["attributes.bogus"] = {
        "basis": "source_anchor", "anchor": anchor(ctx["source"]["text"], "measured"),
        "certainty": "explicit_statement", "epistemic_status": "reported",
    }
    return group


def missing_evidence_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    del group["operations"][0]["field_evidence"]["attributes.occurred"]
    return group


def undisclosed_pin_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    group["operations"][1]["object"] = {
        "existing_id": "rec_00000000000000000000000000000000", "expected_revision": 1,
    }
    return group


def duplicate_temp_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    group["operations"].append(copy.deepcopy(group["operations"][0]))
    return group


def missing_anchor_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    del group["operations"][0]["anchor"]
    return group


def bad_trusted_context_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    group["operations"][0]["attributes"]["occurred"] = {
        "kind": "relative", "literal": "once", "timezone": "unknown", "precision": "day",
        "reference_time": {"context_ref": "ctx:source.not_disclosed", "value": "2026-01-01T00:00:00Z"},
        "status": "reported",
    }
    group["operations"][0]["field_evidence"]["attributes.occurred"] = {
        "basis": "trusted_context",
        "context_ref": {"context_ref": "ctx:source.not_disclosed", "value": "2026-01-01T00:00:00Z"},
        "certainty": "deterministic_normalization", "epistemic_status": "reported",
    }
    return group


def temp_aligned_group(ctx, key="g1", temp_id="Tmp-M"):
    group = measure_group(ctx, key)
    group["operations"][0]["temp_id"] = temp_id
    for op in group["operations"][1:]:
        op["subject"] = {"temp_id": temp_id}
    return group


def temp_case_mismatch_group(ctx, key="g2", created="Tmp-M", referenced="tmp-m"):
    group = measure_group(ctx, key)
    group["operations"][0]["temp_id"] = created
    for op in group["operations"][1:]:
        op["subject"] = {"temp_id": referenced}
    return group


def single_create_group(ctx, key="g2", temp_id="Tmp-M"):
    group = measure_group(ctx, key)
    group["operations"] = [group["operations"][0]]
    group["operations"][0]["temp_id"] = temp_id
    return group


def duplicate_temp_group(ctx, key="g2", temp_id="Tmp-M"):
    group = measure_group(ctx, key)
    group["operations"][0]["temp_id"] = temp_id
    for op in group["operations"][1:]:
        op["subject"] = {"temp_id": temp_id}
    group["operations"].append(copy.deepcopy(group["operations"][0]))
    return group


def distinct_assertion_anchor_group(ctx, key="g2", op_index=0):
    group = measure_group(ctx, key)
    relation_index = 1 if op_index == 0 else 2
    group["operations"][relation_index]["field_evidence"]["$assertion"]["anchor"] = \
        anchor(ctx["source"]["text"], "measured")
    return group


def derived_assertion_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    rel = group["operations"][1]
    rel["qualifiers"]["evidence_status"] = "inferred"
    rel["field_evidence"]["$assertion"] = {
        "basis": "derived", "derivation": "synthetic inferred relation",
        "certainty": "inferred_interpretation", "epistemic_status": "inferred",
    }
    return group


def label_group(ctx, key="g1", label="synthetic measurement"):
    group = measure_group(ctx, key)
    group["operations"][0]["label"] = label
    return group


def evidence_text_group(ctx, key="g1", *, field="reason", value="synthetic"):
    group = measure_group(ctx, key)
    group["operations"][0]["field_evidence"]["attributes.occurred"][field] = value
    return group


def catalog_without_evidence_status():
    catalog = load_integration_catalog()
    catalog["version"] = "prims.catalog/l1-rp02-no-evidence-status"
    catalog["relation_types"]["measured_specimen"]["qualifiers"].pop("evidence_status", None)
    return catalog


def install_catalog_without_evidence_status(env):
    return env.f.install_catalog({
        "operation_id": "rp02-catalog-no-evidence-status", "actor": env.owner,
        "domain_id": env.domain, "catalog": catalog_without_evidence_status(),
    })


def relation_without_evidence_status_group(ctx, key="g1"):
    group = measure_group(ctx, key)
    group["operations"][1]["qualifiers"].pop("evidence_status", None)
    return group


def valid_used_instrument_group(ctx, key="g1"):
    """A valid sibling under the synthetic catalog lacking measured_specimen evidence_status."""
    group = measure_group(ctx, key)
    group["operations"] = [group["operations"][0], group["operations"][2]]
    return group


def missing_operation_anchor_group(ctx, key="g2", op_index=0):
    group = measure_group(ctx, key)
    del group["operations"][op_index]["anchor"]
    return group


def bad_operation_anchor_group(ctx, key="g2", op_index=0):
    group = measure_group(ctx, key)
    group["operations"][op_index]["anchor"] = {"start": 0, "end": 5, "quote": "wrong"}
    return group


def malformed_operation_anchor_group(ctx, key="g2", op_index=0):
    group = measure_group(ctx, key)
    group["operations"][op_index]["anchor"] = {"start": 0, "end": 5}
    return group


def cross_group_temp_groups(ctx):
    g1 = temp_aligned_group(ctx, "g1", "Tmp-M")
    g2 = measure_group(ctx, "g2")
    relation = g2["operations"][1]
    relation["subject"] = {"temp_id": "Tmp-M"}
    g2["operations"] = [relation]
    return [g1, g2]


def multiple_fault_group(ctx, key="g2"):
    group = measure_group(ctx, key)
    group["operations"][0]["label"] = ""
    del group["operations"][0]["anchor"]
    group["operations"][0]["type"] = "configuration_template"
    return group


def interval_group(ctx, key="g2"):
    text = ctx["source"]["text"]
    a = anchor(text, "measured")
    ev = {"basis": "source_anchor", "anchor": a, "certainty": "explicit_statement",
          "epistemic_status": "reported"}
    return {
        "group_key": key, "summary": "synthetic interval binding",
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
                    "attributes.role": ev,
                    "attributes.effective_scope": ev,
                    "attributes.effective_scope.start": ev,
                    "attributes.effective_scope.end": ev,
                    "attributes.applicability": ev,
                },
                "anchor": a,
            },
        ],
    }


def valid_unresolved(ctx):
    specimen = next(c for c in ctx["candidates"] if c["type"] == "specimen")
    return [{
        "mention": "noisy", "anchor": anchor(ctx["source"]["text"], "noisy"),
        "reason": "synthetic unresolved mention", "candidate_ids": [specimen["object_id"]],
    }]


def commit_response(env, groups_fn, *, unresolved_fn=None, label="c1", text=SOURCE_TEXT):
    """Run the actual WP02 request/dispatch/raw/validate path for one synthetic response."""
    cap = env.ready(label, text)

    def fixture(delivery):
        ctx = delivery["context"]
        unresolved = unresolved_fn(ctx) if unresolved_fn is not None else []
        return proposal(ctx, groups_fn(ctx), unresolved=unresolved)

    env.register_fixture(fixture)
    ack = env.received(cap)
    result = env.validate(ack)
    ctx = env.context_of(ack)
    return cap, ack, result, ctx


def payload(env, proposal_id, revision=1):
    text = env.one("SELECT payload_canonical FROM proposal_revision WHERE proposal_id = ? "
                   "AND revision = ?", proposal_id, revision)
    return canonical.loads_canonical(text.encode("utf-8"), _PAYLOAD_LIMITS)


def payload_groups(env, proposal_id, revision=1):
    return {g["group_key"]: g for g in payload(env, proposal_id, revision)["groups"]}


def wp02_states(env, proposal_id, revision=1):
    rows = env.rows(
        "SELECT g.group_key, s.validation_status, s.codes, s.group_digest, s.base_canonical "
        "FROM proposal_group g JOIN group_state s ON s.group_id = g.group_id "
        "AND s.proposal_revision = ? WHERE g.proposal_id = ? "
        "ORDER BY g.group_key", revision, proposal_id)
    out = {}
    for key, status, codes_text, digest, base_text in rows:
        out[key] = {
            "status": status,
            "codes": json.loads(codes_text),
            "group_digest": digest,
            "base": json.loads(base_text),
        }
    return out


def wp02_pins(env, group_id, revision=1):
    return [tuple(r) for r in env.rows(
        "SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
        "AND proposal_revision = ? ORDER BY object_id, object_revision", group_id, revision)]


def wp03_validate(env, ctx, group, *, other_temp_ids=()):
    catalog_view = env.f.get_catalog(actor=env.owner, domain_id=env.domain,
                                     catalog_version=ctx["catalog_version"])
    catalog = catalog_engine.parse_catalog(catalog_view["catalog"])
    candidate_types = {(c["object_id"], c["revision"]): c["type"] for c in ctx["candidates"]}
    actor_ids = {a for (a,) in env.rows("SELECT actor_id FROM actor")}
    try:
        result = review_service.validate_group_content(
            group, source_text=ctx["source"]["text"], trusted_context=ctx["trusted_context"],
            catalog=catalog, domain_id=env.domain, candidate_types=candidate_types,
            actor_ids=actor_ids, other_temp_ids=tuple(other_temp_ids))
        return {"classification": "accepted", "result": result}
    except PrimsError as exc:
        return {"classification": "refused", "code": exc.code, "detail": exc.detail}


def shared_validate(env, ctx, group, *, index=0, other_temp_ids=()):
    """Run the actual shared WP02/WP03 pure validation adapter and return its diagnostics."""
    catalog_view = env.f.get_catalog(actor=env.owner, domain_id=env.domain,
                                     catalog_version=ctx["catalog_version"])
    catalog = catalog_engine.parse_catalog(catalog_view["catalog"])
    context = {
        "source": {"text": ctx["source"]["text"]},
        "catalog": catalog.canonical_value,
        "trusted_context": ctx["trusted_context"],
        "candidates": [{"object_id": c["object_id"], "revision": c["revision"], "type": c["type"]}
                       for c in ctx["candidates"]],
    }
    result = l1_validation.validate_group(
        index, group, context, CatalogEnginePort(catalog.canonical_value), set(other_temp_ids))
    return result, persisted.equivalence_key(persisted.group_codes(result))


def group_temp_ids(groups, *, exclude_key=None):
    out = set()
    for key, group in groups.items():
        if key == exclude_key:
            continue
        for op in group.get("operations", []):
            if isinstance(op, dict) and op.get("op") == "create_object":
                tid = op.get("temp_id")
                if isinstance(tid, str):
                    out.add(tid)
    return out


def open_batch(env, request_id, actor=None):
    return env.f.open_review(actor=actor or env.owner, domain_id=env.domain, request_id=request_id)


def group_of(batch, key):
    return next(g for g in batch["groups"] if g["group_key"] == key)


def decide(env, proposal_id, revision, group, *, decision="approve", acknowledged=None,
           actor=None, op_id=None):
    return env.f.decide_group({
        "operation_id": op_id or f"integration-{decision}-{group['group_key']}-{revision}",
        "actor": actor or env.owner, "domain_id": env.domain, "proposal_id": proposal_id,
        "proposal_revision": revision, "review_generation": group["review_generation"],
        "group_id": group["group_id"], "group_digest": group["group_digest"],
        "decision": decision,
        "acknowledged": group["codes"] if acknowledged is None else acknowledged,
    })


def admission_request(env, proposal_id, revision, group, approval_id, *, actor=None, op_id=None):
    return {
        "operation": {
            "operation_id": op_id or f"integration-admit-{group['group_key']}-{revision}",
            "scope": {
                "issuer": "cli", "actor": actor or env.owner, "domain_id": env.domain,
                "store_instance_id": env.store.identity.store_instance_id,
                "lineage_id": env.store.identity.lineage_id,
                "operation_kind": "admission",
            },
            "proposal_id": proposal_id, "proposal_revision": revision,
            "group_id": group["group_id"], "group_digest": group["group_digest"],
        },
        "approval_id": approval_id,
    }


def admit(env, proposal_id, revision, group, approval_id, *, actor=None, op_id=None):
    return env.f.admit_group(admission_request(
        env, proposal_id, revision, group, approval_id, actor=actor, op_id=op_id))


def edit(env, proposal_id, revision, group, new_group, *, actor=None, op_id=None):
    return env.f.edit_group({
        "operation_id": op_id or f"integration-edit-{group['group_key']}-{revision}",
        "actor": actor or env.owner, "domain_id": env.domain, "proposal_id": proposal_id,
        "proposal_revision": revision, "group_id": group["group_id"], "new_group": new_group,
    })
