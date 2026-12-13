"""V1 envelope validation: exact wire shape, trusted-echo comparison and local gates.

Scope (DS-10 §2.1, §4.1, §4.2): everything that, when wrong, rejects or holds the *whole*
response. Content-dependent group rules live in ``groups``. The first failing check
wins and is deterministic (the order is the sequence of the functions below). DS-10
§4.2 does not rank simultaneous binding faults; the ranking used here is recorded as
interpretation I-04 in ``INTEGRATION_CONTRACT.md``.

Nothing here decides authority. ``LocalState`` carries facts that only the
authoritative local state can establish; this module merely orders and classifies them
(DS-10 §4.1 "authority before content").
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from . import codes
from .limits import V1_LIMITS, Limits

SCHEMA = "prims.proposal/1"
TOP_KEYS = frozenset(
    {"schema", "request_id", "source", "domain_id", "catalog_version", "groups", "unresolved"}
)
SOURCE_KEYS = frozenset({"source_id", "revision", "text_sha256"})
GROUP_KEYS = frozenset({"group_key", "summary", "operations"})
CREATE_REQUIRED = frozenset({"op", "temp_id", "type", "label", "attributes", "field_evidence", "anchor"})
CREATE_OPTIONAL = frozenset({"unknowns"})
RELATION_REQUIRED = frozenset({"op", "rel_type", "subject", "object", "qualifiers", "field_evidence", "anchor"})
UNRESOLVED_KEYS = frozenset({"mention", "anchor", "reason", "candidate_ids"})
OPERATIONS = ("create_object", "add_relation")
FORBIDDEN_KEYS = frozenset({"depends_on"})


@dataclass(frozen=True)
class LocalState:
    """Facts supplied by the caller from authoritative local state (never computed here).

    ``authority``           ``"ok"`` | ``"absent_or_inconsistent"`` (global authority/scope)
    ``lineage``             ``"current"`` | ``"other"`` (response/hold row from another lineage)
    ``request_binding``     ``"ok"`` | ``"mismatch"`` (request/instance/lineage/suspension
                            check performed before dispatch)
    ``context_current``     the disclosed source/catalog digests still equal the current ones
    ``scope_consistent``    the candidate snapshot is consistent with the request domain
    """

    authority: str = "ok"
    lineage: str = "current"
    request_binding: str = "ok"
    context_current: bool = True
    scope_consistent: bool = True


def _f(code: str, path: str = "", detail: str = "") -> codes.Finding:
    return codes.Finding(code, "envelope", path, detail)


def gate_before_parse(local: LocalState) -> codes.Finding | None:
    """Gates that must run before any response bytes are interpreted."""
    if local.lineage != "current":
        return _f(codes.REC_OLD_LINEAGE, "", "held_before_parse")
    if local.authority != "ok" or not local.scope_consistent:
        return _f(codes.AUTH_NOT_FOUND_OR_DENIED, "", "no_write")
    if local.request_binding != "ok":
        return _f(codes.REQ_BINDING, "", "pre_dispatch_binding")
    return None


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _contains_forbidden_key(node: Any) -> bool:
    if isinstance(node, dict):
        return any(k in FORBIDDEN_KEYS or _contains_forbidden_key(v) for k, v in node.items())
    if isinstance(node, list):
        return any(_contains_forbidden_key(v) for v in node)
    return False


def anchor_valid(anchor: Any, text: str) -> bool:
    """DS-10 §2.4: exact code-point range, no normalization, ``quote == text[start:end]``."""
    if not isinstance(anchor, dict) or set(anchor) != {"start", "end", "quote"}:
        return False
    s, e, q = anchor["start"], anchor["end"], anchor["quote"]
    if not (_is_int(s) and _is_int(e) and isinstance(q, str)):
        return False
    if not (0 <= s < e <= len(text)):
        return False
    return text[s:e] == q


def check_shape(parsed: Mapping[str, Any], limits: Limits = V1_LIMITS) -> codes.Finding | None:
    """Exact envelope, group and operation key sets and field types (``RESP_SCHEMA``)."""
    if _contains_forbidden_key(parsed):
        return _f(codes.RESP_SCHEMA, "", "dependency_field")
    if set(parsed) != TOP_KEYS:
        return _f(codes.RESP_SCHEMA, "", "top_level_keys")
    if parsed["schema"] != SCHEMA:
        return _f(codes.RESP_SCHEMA, "schema", "wrong_schema")
    for name in ("request_id", "domain_id", "catalog_version"):
        if not isinstance(parsed[name], str):
            return _f(codes.RESP_SCHEMA, name, "field_type")
    src = parsed["source"]
    if not isinstance(src, dict) or set(src) != SOURCE_KEYS:
        return _f(codes.RESP_SCHEMA, "source", "source_keys")
    if not isinstance(src["source_id"], str) or not _is_int(src["revision"]) or not isinstance(src["text_sha256"], str):
        return _f(codes.RESP_SCHEMA, "source", "field_type")
    if not isinstance(parsed["groups"], list) or not isinstance(parsed["unresolved"], list):
        return _f(codes.RESP_SCHEMA, "groups", "field_type")
    return None


def check_limits(parsed: Mapping[str, Any], limits: Limits = V1_LIMITS) -> codes.Finding | None:
    """Counts from DS-10 §3.3 beyond payload size/depth. Classified as RESP_STRUCTURE (I-02)."""
    groups = parsed["groups"]
    if len(groups) > limits.groups_per_proposal or len(parsed["unresolved"]) > limits.unresolved_mentions:
        return _f(codes.RESP_STRUCTURE, "groups", codes.CANON_SIZE)
    total_ops = 0
    temp_ids = 0
    for g in groups:
        ops = g.get("operations") if isinstance(g, dict) else None
        if not isinstance(ops, list):
            continue  # shape check reports this
        if len(ops) > limits.operations_per_group:
            return _f(codes.RESP_STRUCTURE, "groups", codes.CANON_SIZE)
        total_ops += len(ops)
        temp_ids += sum(1 for o in ops if isinstance(o, dict) and o.get("op") == "create_object")
    if total_ops > limits.operations_per_proposal or temp_ids > limits.temp_ids:
        return _f(codes.RESP_STRUCTURE, "groups", codes.CANON_SIZE)
    return None


def check_bindings(parsed: Mapping[str, Any], context: Mapping[str, Any], local: LocalState) -> codes.Finding | None:
    """Compare model-echoed fields with trusted rows. Echoes are comparisons, never authority."""
    if parsed["request_id"] != context["request_id"]:
        return _f(codes.REQ_BINDING, "request_id", "echo_mismatch")
    src, tsrc = parsed["source"], context["source"]
    if src["source_id"] != tsrc["source_id"] or src["revision"] != tsrc["revision"]:
        return _f(codes.REQ_SOURCE, "source", "echo_mismatch")
    if src["text_sha256"] != tsrc["text_sha256"]:
        return _f(codes.RESP_SOURCE_INTEGRITY, "source.text_sha256", "echo_mismatch")
    if parsed["catalog_version"] != context["catalog_version"] or not local.context_current:
        return _f(codes.REQ_CONTEXT_STALE, "catalog_version", "stale_or_changed")
    if parsed["domain_id"] != context["domain_id"]:
        return _f(codes.RESP_DOMAIN, "domain_id", "echo_mismatch")
    return None


def check_groups_shape(parsed: Mapping[str, Any]) -> codes.Finding | None:
    """Group/operation key sets, operation names and duplicate ``group_key`` (``RESP_SCHEMA``)."""
    seen: set[str] = set()
    for gi, g in enumerate(parsed["groups"]):
        p = f"groups[{gi}]"
        if not isinstance(g, dict) or set(g) != GROUP_KEYS:
            return _f(codes.RESP_SCHEMA, p, "group_keys")
        if not isinstance(g["group_key"], str) or not g["group_key"] or not isinstance(g["summary"], str):
            return _f(codes.RESP_SCHEMA, p, "field_type")
        if g["group_key"] in seen:
            return _f(codes.RESP_SCHEMA, p, "duplicate_group_key")
        seen.add(g["group_key"])
        if not isinstance(g["operations"], list):
            return _f(codes.RESP_SCHEMA, p + ".operations", "field_type")
        for oi, op in enumerate(g["operations"]):
            po = f"{p}.operations[{oi}]"
            if not isinstance(op, dict) or op.get("op") not in OPERATIONS:
                return _f(codes.RESP_SCHEMA, po, "operation_name")
            keys = set(op)
            if op["op"] == "create_object":
                ok = CREATE_REQUIRED <= keys <= CREATE_REQUIRED | CREATE_OPTIONAL
                types_ok = (isinstance(op.get("temp_id"), str) and isinstance(op.get("type"), str)
                            and isinstance(op.get("label"), str) and isinstance(op.get("attributes"), dict)
                            and isinstance(op.get("field_evidence"), dict)
                            and ("unknowns" not in op or isinstance(op["unknowns"], list)))
            else:
                ok = keys == RELATION_REQUIRED
                types_ok = (isinstance(op.get("rel_type"), str) and isinstance(op.get("subject"), dict)
                            and isinstance(op.get("object"), dict) and isinstance(op.get("qualifiers"), dict)
                            and isinstance(op.get("field_evidence"), dict))
            if not ok:
                return _f(codes.RESP_SCHEMA, po, "operation_keys")
            if not types_ok:
                return _f(codes.RESP_SCHEMA, po, "field_type")
    return None


def check_unresolved(parsed: Mapping[str, Any], context: Mapping[str, Any]) -> codes.Finding | None:
    """``unresolved`` items: exact keys, exact anchor, candidate IDs inside the snapshot.

    An unresolved item belongs to no group, so a defective item cannot be isolated as a
    blocked group; it is classified at envelope scope (``RESP_SCHEMA``, interpretation I-03).
    Candidate non-membership is reported with the same generic code and no ID echo.
    """
    text = context["source"]["text"]
    known_ids = {c["object_id"] for c in context["candidates"]}
    for i, item in enumerate(parsed["unresolved"]):
        p = f"unresolved[{i}]"
        if not isinstance(item, dict) or set(item) != UNRESOLVED_KEYS:
            return _f(codes.RESP_SCHEMA, p, "unresolved_keys")
        if not isinstance(item["mention"], str) or not item["mention"] or not isinstance(item["reason"], str):
            return _f(codes.RESP_SCHEMA, p, "field_type")
        if not anchor_valid(item["anchor"], text):
            return _f(codes.RESP_SCHEMA, p + ".anchor", "unresolved_anchor")
        ids = item["candidate_ids"]
        if not isinstance(ids, list) or not all(isinstance(x, str) for x in ids):
            return _f(codes.RESP_SCHEMA, p + ".candidate_ids", "field_type")
        if any(x not in known_ids for x in ids):
            return _f(codes.RESP_SCHEMA, p + ".candidate_ids", "unresolved_candidate_unavailable")
    return None


def check_envelope(
    parsed: Mapping[str, Any], context: Mapping[str, Any], local: LocalState, limits: Limits = V1_LIMITS
) -> codes.Finding | None:
    """Run all envelope-scope checks in the fixed order; return the first failure or ``None``."""
    return (
        check_shape(parsed, limits)
        or check_bindings(parsed, context, local)
        or check_limits(parsed, limits)
        or check_groups_shape(parsed)
        or check_unresolved(parsed, context)
    )


def check_group_identity(
    prior: Mapping[str, str], revision: list[tuple[str, str]]
) -> codes.Finding | None:
    """Re-key / add / remove detection for a *revision* of an existing proposal (DS-09 §6.1).

    ``prior``     local ``group_id -> group_key`` of the stored proposal.
    ``revision``  ``(group_id, group_key)`` pairs of the proposed revision snapshot.

    A revision may edit an open group's content but must not add, remove or re-key
    groups; any such change is an envelope-level ``GROUP_IDENTITY_MISMATCH`` (revision
    rejected, no new identity). Duplicate ``group_key``/``group_id`` inside the revision
    is an envelope rejection (``RESP_SCHEMA``). The authoritative ``group_id`` mapping
    is local state supplied by the caller.
    """
    ids = [gid for gid, _ in revision]
    keys = [gk for _, gk in revision]
    if len(set(ids)) != len(ids) or len(set(keys)) != len(keys):
        return _f(codes.RESP_SCHEMA, "groups", "duplicate_group_identity")
    if set(ids) != set(prior):
        return _f(codes.GROUP_IDENTITY_MISMATCH, "groups", "group_added_or_removed")
    for gid, gk in revision:
        if prior[gid] != gk:
            return _f(codes.GROUP_IDENTITY_MISMATCH, "groups", "group_rekeyed")
    return None
