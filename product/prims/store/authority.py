"""Current, domain-scoped authority (SC §4; DS-10 §4.2 deny shape).

``authorize`` runs inside the caller's transaction, before any content is
read, matched, counted or disclosed. Every denial — unknown domain,
retired or restricted domain, unknown actor, missing/revoked/expired grant,
grant at a superseded policy revision, malformed identifier — raises the
same code with the same message and no detail, so a denial reveals nothing
about which condition failed. Grants are valid only at the domain's current
policy revision; every page of a multi-page read is reauthorized.

Policy offline rules: ``durable_local`` authorizes locally;
``bounded_offline`` and ``online_dependent`` need an online authority
source that I-1 does not have, so they hold (``OP_HELD``, stage
``authority``) instead of silently authorizing.

Store-wide Owner (RP01 F-03; DS-09 §7.4): Store-wide administration and
diagnostics (actor and domain creation, catalog installation, status, verify,
projection maintenance, and operation lookup of those kinds) are Owner-only.
The Owner is the actor recorded by the store's immutable genesis operation
(``commit_log`` genesis row and genesis ``operation`` row, which must agree);
nothing else establishes it — not a display label, store handle or lock
possession, a domain ``setup_repair`` grant, a request field, a path or an OS
account. If the record is not exactly one consistent genesis actor, protected
calls hold (``OP_HELD``, stage ``owner``). Owner status has no transfer or
revocation path in R1, and asserted actors are not authenticated identities:
this is an application-level boundary, not store access control.

Clock trust: if the host clock reads earlier than the newest committed
timestamp, time-bounded policies/grants cannot be evaluated honestly and
hold (stage ``clock``), never extending an expiry. Unbounded durable-local
authority is unaffected (DS-11: no compulsory trusted time for durable
authorized local work): with an untrusted clock its ``valid_from`` is not
read against the rolled-back clock, so an RTC reset never turns owner
authority into a denial.
"""

from __future__ import annotations

import sqlite3
from types import MappingProxyType
from dataclasses import dataclass
from datetime import datetime

from prims.core.errors import PrimsError
from prims.core.ids import is_id
from prims.core.timeutil import parse_rfc3339

DENY_CODE = "AUTH_NOT_FOUND_OR_DENIED"
DENY_MESSAGE = "not found or not authorized"

CAPABILITIES = ("capture", "read", "search", "propose", "review", "admit", "correct", "manage_files", "backup",
                "restore", "export", "ai_egress", "setup_repair")

#: Operation kind -> capability (S2/S3 interim decisions, reported for owner review).
CAPABILITY_FOR_KIND = MappingProxyType({
    "capture": "capture",
    "capture_correction": "correct",
    "manual_create": "admit",
    "manual_revise": "correct",
    "alias_add": "correct",
    "identifier_claim_add": "correct",
    "catalog_load": "setup_repair",
    "actor_create": "setup_repair",
    "domain_create": "setup_repair",
    "policy_revise": "setup_repair",
    "grant_issue": "setup_repair",
    "grant_revoke": "setup_repair",
    "incident_resolve": "setup_repair",
    "route_register": "setup_repair",
    # RP01 F-02 (SC §4.2: review and admit are separate capabilities; §9 admission also rechecks the
    # approver's current review authority, which is the WP03 admission body's check, not this map's).
    "review_edit": "review",
    "review_reject": "review",
    "review_reopen": "review",
    "review_defer": "review",
    "review_approve": "review",
    "admission": "admit",
    "held_dispose": "propose",  # DS-09 §7.4 / DS-10 §7: the request path's capability (RP02 R02-09A)
})
SYSTEM_TXN_CAPABILITY = MappingProxyType(dict.fromkeys(("request", "dispatch", "ingest"), "propose"))


#: Operation kinds that change Store-wide administration: Owner-only in addition to the domain grant.
OWNER_ONLY_KINDS = ("actor_create", "domain_create", "catalog_load")


@dataclass(frozen=True)
class Authority:
    actor_id: str
    domain_id: str
    capability: str
    policy_revision: int
    grant_id: str


def deny(code: str = DENY_CODE) -> PrimsError:
    return PrimsError(code, DENY_MESSAGE if code == DENY_CODE else "not authorized")


def _bounded(value: str | None, now: datetime) -> bool:
    return value is None or parse_rfc3339(value, "bound") > now


def clock_trusted(conn: sqlite3.Connection, now: datetime) -> bool:
    newest = conn.execute("SELECT committed_utc FROM commit_log ORDER BY seq DESC LIMIT 1").fetchone()
    return newest is None or parse_rfc3339(newest[0], "committed_utc") <= now


def authorize(conn: sqlite3.Connection, actor_id: object, domain_id: object, capability: str, *, now: datetime,
              deny_code: str = DENY_CODE) -> Authority:
    if capability not in CAPABILITIES:
        raise AssertionError("unknown capability")
    if not (is_id(actor_id) and is_id(domain_id)):
        raise deny(deny_code)
    dom = conn.execute(
        "SELECT d.domain_status, d.current_policy_revision, p.offline_rule, p.valid_from_utc, p.valid_to_utc "
        "FROM domain d JOIN domain_policy p ON p.domain_id = d.domain_id AND p.policy_revision = d.current_policy_revision "
        "WHERE d.domain_id = ?", (domain_id,)).fetchone()
    if dom is None:
        raise deny(deny_code)
    status, policy_revision, offline_rule, valid_from, valid_to = dom
    if status == "retired" or (status == "restricted" and capability != "setup_repair"):
        raise deny(deny_code)
    grant = conn.execute(
        "SELECT grant_id, valid_to_utc FROM grant_ WHERE domain_id = ? AND grantee_actor_id = ? AND capability = ? "
        "AND grant_status = 'active' AND policy_revision = ? AND route_id IS NULL", (domain_id, actor_id, capability,
                                                                                   policy_revision)).fetchone()
    if grant is None:
        raise deny(deny_code)
    grant_id, grant_valid_to = grant
    if offline_rule != "durable_local":
        raise PrimsError("OP_HELD", "the domain policy needs an online authority source", stage="authority")
    bounded = valid_to is not None or grant_valid_to is not None
    if not clock_trusted(conn, now):
        if bounded:
            raise PrimsError("OP_HELD", "the host clock is behind committed history", stage="clock")
        return Authority(actor_id, domain_id, capability, policy_revision, grant_id)
    if parse_rfc3339(valid_from, "valid_from") > now or not _bounded(valid_to, now) or not _bounded(grant_valid_to, now):
        raise deny(deny_code)
    return Authority(actor_id, domain_id, capability, policy_revision, grant_id)


def visible_domains(conn: sqlite3.Connection, actor_id: str, capability: str, *, now: datetime) -> list[str]:
    """Domains in which ``actor_id`` currently holds ``capability`` (no others are revealed)."""
    out = []
    for (dom,) in conn.execute("SELECT DISTINCT domain_id FROM grant_ WHERE grantee_actor_id = ? AND capability = ? "
                               "AND grant_status = 'active' ORDER BY domain_id", (actor_id, capability)):
        try:
            authorize(conn, actor_id, dom, capability, now=now)
        except PrimsError:
            continue
        out.append(dom)
    return out


def store_owner(conn: sqlite3.Connection) -> str:
    """The genesis Owner: the actor of the store's single genesis operation (immutable rows)."""
    # The first commit is the genesis commit (DDL admits a genesis commit only before store_meta exists).
    rows = conn.execute("SELECT c.actor_id, o.actor_id FROM commit_log c JOIN operation o ON o.operation_pk = "
                        "c.operation_pk WHERE c.seq = (SELECT min(seq) FROM commit_log) AND c.txn_kind = 'genesis' "
                        "AND o.operation_kind = 'genesis'").fetchall()
    if len(rows) != 1 or rows[0][0] != rows[0][1] or not is_id(rows[0][0]):
        raise PrimsError("OP_HELD", "the store owner cannot be established from genesis", stage="owner")
    return rows[0][0]


def authorize_owner(conn: sqlite3.Connection, actor_id: object, *, deny_code: str = DENY_CODE) -> str:
    """Require the asserted actor to be the genesis Owner (uniform denial otherwise); call inside a transaction."""
    if not is_id(actor_id):
        raise deny(deny_code)
    if actor_id != store_owner(conn):
        raise deny(deny_code)
    return actor_id


def operation(conn, spec, now, *, historical=False):
    """Explicit history requires read even for a miss. Held dispositions always read evidence."""
    if historical or spec.kind == "held_dispose":
        authorize(conn, spec.actor_id, spec.domain_id, "read", now=now, deny_code=spec.deny_code)
    if spec.store_owner or spec.kind in OWNER_ONLY_KINDS:
        authorize_owner(conn, spec.actor_id, deny_code=spec.deny_code)
    return authorize(conn, spec.actor_id, spec.domain_id, CAPABILITY_FOR_KIND.get(spec.kind, "read"),
                     now=now, deny_code=spec.deny_code)


def held_target(conn, actor, domain, held_id):
    """Verified matched association is authoritative; unbound evidence keeps the conservative contract."""
    verified = conn.execute("SELECT domain_id FROM request_outcome "
                            "WHERE held_id = ? AND outcome = 'held'", (held_id,)).fetchone()
    if verified is not None:
        if verified[0] != domain:
            raise deny()
        return
    row = conn.execute("SELECT q.domain_id FROM held_response h LEFT JOIN proposal_request q "
                       "ON q.request_id=h.claimed_request_id WHERE h.held_id=?", (held_id,)).fetchone()
    if not row:
        raise deny()
    if row[0] is None:
        authorize_owner(conn, actor)
    elif row[0] != domain:
        raise deny()
