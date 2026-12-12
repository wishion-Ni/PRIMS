"""Authority administration: actors, domains, grants, policy, catalog install (SC §4, §5).

Each call is one operation authorized by ``setup_repair`` in the operation's
domain (``domain_create`` is authorized in, and recorded against, an
explicitly named authorizing domain). Store-wide administration — creating
actors and domains and installing catalogs — additionally requires the genesis
Owner (RP01 F-03, :func:`prims.store.authority.authorize_owner`), checked in the
transaction before any label lookup, replay or effect; a domain ``setup_repair``
grant alone never creates domains or actors. Interim decisions for owner review:

- a revised policy carries active grants forward (old rows ``superseded``,
  equivalent rows issued at the new revision) so the owner is not silently
  locked out; revoking is always explicit;
- a policy revision states only what changes: an omitted ``domain_status``
  or ``valid_to`` carries forward (an explicit ``null`` clears ``valid_to``);
- only ``durable_local`` policies can be configured in R1: online or
  bounded-offline authority needs an authority source that does not exist
  yet (``WP_NOT_IMPLEMENTED``), and accepting the setting would hold every
  later call in the domain;
- ``ai_egress`` grants need an approved route (WP02) and are refused here.
"""

from __future__ import annotations

from typing import Any

from prims.catalog import engine as catalog_engine
from prims.core.errors import NotImplementedYet, PrimsError
from prims.core.ids import is_id, is_operation_id, new_id
from prims.core.text import require_text
from prims.core.timeutil import parse_rfc3339
from prims.store import authority as auth
from prims.store import schema
from prims.store.lifecycle import OWNER_CAPABILITIES, Store, fmt_utc
from prims.store.operations import OperationResult, OperationSpec, TxnContext, run_operation

LOCAL_RECEIPT = "prims.store.local_receipt/1"

OFFLINE_RULES = ("durable_local", "bounded_offline", "online_dependent")


def _check(request: Any, keys: tuple, optional: tuple = ()) -> dict:
    if not isinstance(request, dict) or not set(keys) <= set(request) or not set(request) <= set(keys) | set(optional):
        raise PrimsError("VAL_INVALID", "unexpected or missing field", field="$")
    if not is_operation_id(request["operation_id"]):
        raise PrimsError("VAL_INVALID", "invalid operation id", field="operation_id")
    return request


def _receipt(ctx: TxnContext, **body: Any) -> dict:
    return {"schema": LOCAL_RECEIPT, "operation": {"kind": ctx.spec.kind, "operation_id": ctx.spec.operation_id},
            "domain_id": ctx.spec.domain_id, "commit_seq": ctx.seq, "committed_at": fmt_utc(ctx.now, "milliseconds"),
            **body}


def _label(value: Any, field: str) -> str:
    text = require_text(value, field, max_len=200)
    if "\x00" in text:
        raise PrimsError("VAL_INVALID", "NUL cannot be stored", field=field)
    return text


def create_actor(store: Store, request: Any) -> OperationResult:
    r = _check(request, ("operation_id", "actor", "domain_id", "actor_kind", "display_label"))
    if r["actor_kind"] not in ("person", "software", "external_unspecified"):
        raise PrimsError("VAL_INVALID", "invalid actor kind", field="actor_kind")
    label = _label(r["display_label"], "display_label")
    spec = OperationSpec("actor_create", r["operation_id"], r["domain_id"], r["actor"], r)

    def body(ctx: TxnContext) -> dict:
        actor_id = new_id("actor")
        ctx.x("INSERT INTO actor VALUES (?,?,?,?)", actor_id, r["actor_kind"], label, ctx.seq)
        return _receipt(ctx, actor_id=actor_id)

    return run_operation(store, spec, body)


def _issue(ctx: TxnContext, domain_id: str, policy_revision: int, grantee: str, capability: str,
           valid_to: str | None) -> str:
    grant_id = new_id("grant")
    ctx.x("INSERT INTO grant_ VALUES (?,?,?,?,?,NULL,NULL,'active',?,?,?,?)", grant_id, domain_id, policy_revision,
          grantee, capability, valid_to, ctx.operation_pk, ctx.seq, ctx.seq)
    return grant_id


def create_domain(store: Store, request: Any) -> OperationResult:
    r = _check(request, ("operation_id", "actor", "domain_id", "label"))
    label = _label(r["label"], "label")
    spec = OperationSpec("domain_create", r["operation_id"], r["domain_id"], r["actor"], r)

    def body(ctx: TxnContext) -> dict:
        if ctx.x("SELECT 1 FROM domain WHERE label = ?", label).fetchone():
            raise PrimsError("OP_CONFLICT", "a domain with this label exists", field="label")
        domain_id = new_id("dom")
        ordinal = ctx.x("SELECT ifnull(max(domain_ordinal), 0) + 1 FROM domain").fetchone()[0]
        ctx.x("INSERT INTO domain VALUES (?,?,?,'active',1,?,?)", domain_id, label, ordinal, ctx.seq, ctx.seq)
        ctx.x("INSERT INTO domain_policy VALUES (?,1,'owner_local',NULL,'durable_local',?,NULL,?)", domain_id,
              ctx.now_s, ctx.seq)
        for cap in OWNER_CAPABILITIES:
            _issue(ctx, domain_id, 1, r["actor"], cap, None)
        ctx.x(schema.fts_table_ddl(ordinal))
        ctx.x("INSERT INTO projection_state VALUES (?, 0, ?)", domain_id, ctx.now_s)
        return _receipt(ctx, created_domain_id=domain_id)

    return run_operation(store, spec, body)


def issue_grant(store: Store, request: Any) -> OperationResult:
    r = _check(request, ("operation_id", "actor", "domain_id", "grantee", "capability"), ("valid_to",))
    if not isinstance(r["capability"], str) or r["capability"] not in auth.CAPABILITIES:
        raise PrimsError("VAL_INVALID", "unknown capability", field="capability")
    if r["capability"] == "ai_egress":
        raise NotImplementedYet("ai_egress grant (requires an approved route)", "WP02")
    if r["capability"] not in auth.CAPABILITIES:
        raise PrimsError("VAL_INVALID", "unknown capability", field="capability")
    if not is_id(r["grantee"]):
        raise PrimsError("VAL_INVALID", "invalid grantee", field="grantee")
    valid_to = r.get("valid_to")
    if valid_to is not None:
        parse_rfc3339(valid_to, "valid_to")
    spec = OperationSpec("grant_issue", r["operation_id"], r["domain_id"], r["actor"], r)

    def body(ctx: TxnContext) -> dict:
        if ctx.x("SELECT 1 FROM actor WHERE actor_id = ?", r["grantee"]).fetchone() is None:
            raise PrimsError("VAL_INVALID", "unknown grantee", field="grantee")
        if ctx.x("SELECT 1 FROM grant_ WHERE domain_id = ? AND grantee_actor_id = ? AND capability = ? AND "
                 "grant_status = 'active' AND route_id IS NULL", r["domain_id"], r["grantee"],
                 r["capability"]).fetchone():
            raise PrimsError("OP_CONFLICT", "an active grant already exists", field="capability")
        grant_id = _issue(ctx, r["domain_id"], ctx.authority.policy_revision, r["grantee"], r["capability"], valid_to)
        return _receipt(ctx, grant_id=grant_id)

    return run_operation(store, spec, body)


def revoke_grant(store: Store, request: Any) -> OperationResult:
    r = _check(request, ("operation_id", "actor", "domain_id", "grantee", "capability"))
    if not isinstance(r["capability"], str) or r["capability"] not in auth.CAPABILITIES:
        raise PrimsError("VAL_INVALID", "unknown capability", field="capability")
    if not is_id(r["grantee"]):
        raise PrimsError("VAL_INVALID", "invalid grantee", field="grantee")
    spec = OperationSpec("grant_revoke", r["operation_id"], r["domain_id"], r["actor"], r)

    def body(ctx: TxnContext) -> dict:
        n = ctx.x("UPDATE grant_ SET grant_status = 'revoked', status_seq = ? WHERE domain_id = ? AND "
                  "grantee_actor_id = ? AND capability = ? AND grant_status = 'active'", ctx.seq, r["domain_id"],
                  r["grantee"], r["capability"]).rowcount
        if n == 0:
            raise PrimsError("OP_CONFLICT", "no active grant to revoke", field="capability")
        return _receipt(ctx, revoked=n)

    return run_operation(store, spec, body)


def revise_policy(store: Store, request: Any) -> OperationResult:
    r = _check(request, ("operation_id", "actor", "domain_id", "offline_rule"), ("valid_to", "domain_status"))
    if r["offline_rule"] not in OFFLINE_RULES:
        raise PrimsError("VAL_INVALID", "unknown offline rule", field="offline_rule")
    if r["offline_rule"] != "durable_local":
        raise NotImplementedYet("online or bounded-offline authority policy", "WP03")
    # Fields not stated carry forward from the current policy/domain; an explicit null clears valid_to (AUT-03).
    status = r.get("domain_status")
    if "domain_status" in r and status not in ("active", "restricted", "retired"):
        raise PrimsError("VAL_INVALID", "invalid domain status", field="domain_status")
    valid_to = r.get("valid_to")
    if valid_to is not None:
        parse_rfc3339(valid_to, "valid_to")
    spec = OperationSpec("policy_revise", r["operation_id"], r["domain_id"], r["actor"], r)

    def body(ctx: TxnContext) -> dict:
        old = ctx.authority.policy_revision
        new = old + 1
        cur_status, cur_valid_to = ctx.x("SELECT d.domain_status, p.valid_to_utc FROM domain d JOIN domain_policy p "
                                         "ON p.domain_id = d.domain_id AND p.policy_revision = d.current_policy_revision "
                                         "WHERE d.domain_id = ?", r["domain_id"]).fetchone()
        new_status = status if "domain_status" in r else cur_status
        new_valid_to = valid_to if "valid_to" in r else cur_valid_to
        # The policy insert advances domain.current_policy_revision itself (schema trigger, REL-09).
        ctx.x("INSERT INTO domain_policy VALUES (?,?,'owner_local',NULL,'durable_local',?,?,?)", r["domain_id"], new,
              ctx.now_s, new_valid_to, ctx.seq)
        if new_status != cur_status:
            ctx.x("UPDATE domain SET domain_status = ?, status_seq = ? WHERE domain_id = ?", new_status, ctx.seq,
                  r["domain_id"])
        carried = 0
        for grantee, capability, gvalid in ctx.x("SELECT grantee_actor_id, capability, valid_to_utc FROM grant_ WHERE "
                                                 "domain_id = ? AND policy_revision = ? AND grant_status = 'active' "
                                                 "AND route_id IS NULL", r["domain_id"], old).fetchall():
            ctx.x("UPDATE grant_ SET grant_status = 'superseded', status_seq = ? WHERE domain_id = ? AND "
                  "grantee_actor_id = ? AND capability = ? AND grant_status = 'active' AND route_id IS NULL", ctx.seq,
                  r["domain_id"], grantee, capability)
            _issue(ctx, r["domain_id"], new, grantee, capability, gvalid)
            carried += 1
        return _receipt(ctx, policy_revision=new, grants_carried=carried, domain_status=new_status)

    return run_operation(store, spec, body)


def install_catalog(store: Store, request: Any) -> OperationResult:
    r = _check(request, ("operation_id", "actor", "domain_id", "catalog"))
    catalog = catalog_engine.parse_catalog(r["catalog"])
    spec = OperationSpec("catalog_load", r["operation_id"], r["domain_id"], r["actor"],
                         {"catalog_digest": catalog.digest, "operation_id": r["operation_id"]})

    def body(ctx: TxnContext) -> dict:
        return _receipt(ctx, **catalog_engine.install(ctx, catalog))

    return run_operation(store, spec, body)
