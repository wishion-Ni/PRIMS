"""Bounded L1 WP03 review, group edit, rejection, reopening and approval.

All authority, transaction, receipt and schema rules stay in the shared kernel
(``prims.store``).  This module implements the six existing WP03 facade
delegate targets against lawful persisted proposal rows and the frozen /6
contracts (DS-09 §6, DS-10 §5, PIN-01, DC-02/DC-04).

The kernel guard deliberately keeps some immutable request/source/context
columns out of a review operation body.  ``_read_request_bindings`` therefore
loads those immutable bindings in a short current-authority read first; the
operation transaction itself rechecks current authority and every mutable
state/approval/group binding before writing.  No review body writes outside
its kernel operation transaction.
"""

from __future__ import annotations

from typing import Any

from prims.catalog import engine as catalog_engine
from prims.core import canonical, contracts as C, pins, values
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_key, is_operation_id, new_id
from prims.core.text import check_anchor, parse_anchor, require_text
from prims.service import intervals, receipts
from prims.store import authority as auth
from prims.store.coordinator import _read
from prims.store.lifecycle import Store
from prims.store.operations import OperationSpec, TxnContext, run_operation

_PAYLOAD_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=32, max_object_keys=2048,
                                   max_list_items=4096, max_string=100000)
_ACK_NOTE = "acknowledged"
_DEFER_REASON = "review deferred"
_GROUP_KEYS = ("group_key", "summary", "operations")
_CREATE_REQUIRED = {"op", "temp_id", "type", "label", "attributes", "field_evidence", "anchor"}
_CREATE_ALLOWED = _CREATE_REQUIRED | {"unknowns"}
_RELATION_REQUIRED = {"op", "rel_type", "subject", "object", "qualifiers", "field_evidence", "anchor"}
_RELATION_ALLOWED = _RELATION_REQUIRED

_DECISION_KEYS = tuple(C.GroupDecision.__annotations__)
_EDIT_KEYS = tuple(C.GroupEdit.__annotations__)
_REJECTION_KEYS = tuple(C.GroupRejection.__annotations__)
_REOPEN_KEYS = tuple(C.GroupReopen.__annotations__)


# ---------------------------------------------------------------------------
# Small typed-validation helpers

def _invalid(field: str, message: str = "the request is malformed") -> PrimsError:
    return PrimsError("VAL_INVALID", message, field=field)


def _semantic(message: str, path: str = "group") -> PrimsError:
    return PrimsError("GROUP_SEMANTIC", message, path=path)


def _require_shape(obj: Any, keys: tuple, what: str) -> dict:
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise _invalid("$", f"{what} has unexpected or missing fields")
    return obj


def _require_id(value: Any, field: str) -> str:
    if not is_id(value):
        raise _invalid(field, "invalid identifier")
    return value


def _require_opid(value: Any, field: str) -> str:
    if not is_operation_id(value):
        raise _invalid(field, "invalid operation identifier")
    return value


def _require_revision(value: Any, field: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 2 ** 53:
        raise _invalid(field, "invalid revision")
    return value


def _require_digest(value: Any, field: str) -> str:
    if not canonical.is_digest_string(value):
        raise _invalid(field, "invalid digest")
    return value


def _require_ack_list(value: Any) -> list:
    if not isinstance(value, list):
        raise _invalid("acknowledged", "acknowledged must be a list")
    out = []
    seen = set()
    for item in value:
        if not isinstance(item, dict) or set(item) != {"code", "path"}:
            raise _invalid("acknowledged", "an acknowledgment has unexpected or missing fields")
        code, path = item["code"], item["path"]
        if not isinstance(code, str) or not isinstance(path, str):
            raise _invalid("acknowledged", "acknowledgment code and path must be text")
        if (code, path) in seen:
            raise _invalid("acknowledged", "duplicate acknowledgment")
        seen.add((code, path))
        out.append({"code": code, "path": path})
    return out


# ---------------------------------------------------------------------------
# Immutable request/source/context bindings (loaded in a current-authority read)

def _load_request_bindings(conn, domain_id: str, request_id: str) -> dict:
    """Load the immutable request/source/context/candidate bindings for a request.

    The caller has already authorized the capability and is inside a read
    transaction.  The values are immutable rows (source revisions, context,
    candidate snapshot); mutable group/approval state is never cached here.
    """
    row = conn.execute(
        "SELECT request_id, domain_id, source_id, source_revision, catalog_version, catalog_digest, "
        "context_digest, authority_binding_digest, text_sha256, store_instance_id, lineage_id "
        "FROM proposal_request WHERE request_id = ? AND domain_id = ?",
        (request_id, domain_id),
    ).fetchone()
    if row is None:
        raise auth.deny()
    (req_id, dom, source_id, source_revision, catalog_version, catalog_digest, context_digest,
     authority_digest, text_sha256, instance_id, lineage_id) = row
    source_row = conn.execute(
        "SELECT original_text, text_sha256 FROM source_capture WHERE domain_id = ? AND source_id = ? "
        "AND revision = ?", (domain_id, source_id, source_revision)).fetchone()
    if source_row is None or source_row[1] != text_sha256 \
            or canonical.text_sha256(source_row[0]) != text_sha256:
        raise PrimsError("GROUP_REF_UNAVAILABLE", "the pinned source revision is unavailable",
                         field="source_id")
    context_row = conn.execute(
        "SELECT context_canonical, context_digest FROM request_context WHERE request_id = ?",
        (request_id,)).fetchone()
    if context_row is None:
        raise _semantic("the request context is unavailable", "context")
    try:
        context = canonical.strict_loads(context_row[0].encode("utf-8"), _PAYLOAD_LIMITS)
    except PrimsError:
        raise _semantic("the request context is not readable", "context") from None
    if not isinstance(context, dict) or context.get("request_id") != request_id \
            or context.get("domain_id") != domain_id:
        raise _semantic("the request context does not bind this request", "context")
    if canonical.digest("prims.request.context/1", context) != context_digest \
            or context_row[1] != context_digest:
        raise _semantic("the request context does not match its digest", "context")
    trusted_context = context.get("trusted_context", {})
    if not isinstance(trusted_context, dict):
        raise _semantic("the trusted context is malformed", "context")
    candidate_rows = conn.execute(
        "SELECT rc.object_id, rc.object_revision, rr.type_key, rc.match_class, rr.label, rr.attributes "
        "FROM request_candidate rc JOIN record_revision rr ON rr.domain_id = rc.domain_id "
        "AND rr.record_id = rc.object_id AND rr.revision = rc.object_revision "
        "WHERE rc.request_id = ? ORDER BY rc.object_id, rc.object_revision", (request_id,)).fetchall()
    candidate_types = {(o, r): t for o, r, t, _mc, _label, _attrs in candidate_rows}
    candidate_ids = {o for o, _r, _t, _mc, _label, _attrs in candidate_rows}
    return {
        "request_id": req_id, "domain_id": dom, "source_id": source_id,
        "source_revision": source_revision, "source_text": source_row[0], "text_sha256": text_sha256,
        "catalog_version": catalog_version, "catalog_digest": catalog_digest,
        "context_digest": context_digest, "authority_binding_digest": authority_digest,
        "context": context, "trusted_context": trusted_context,
        "candidate_types": candidate_types, "candidate_ids": candidate_ids,
        "store_instance_id": instance_id, "lineage_id": lineage_id,
    }


def _preflight_by_proposal(store: Store, actor: str, domain_id: str, capability: str,
                           proposal_id: str) -> dict:
    with _read(store) as conn:
        auth.authorize(conn, actor, domain_id, capability, now=store.now())
        row = conn.execute("SELECT request_id FROM proposal WHERE proposal_id = ? AND domain_id = ?",
                           (proposal_id, domain_id)).fetchone()
        if row is None:
            raise auth.deny()
        return _load_request_bindings(conn, domain_id, row[0])


def _preflight_by_group(store: Store, actor: str, domain_id: str, capability: str,
                        group_id: str, proposal_id: str) -> dict:
    with _read(store) as conn:
        auth.authorize(conn, actor, domain_id, capability, now=store.now())
        row = conn.execute(
            "SELECT g.request_id FROM proposal_group g JOIN proposal p ON p.proposal_id = g.proposal_id "
            "AND p.domain_id = g.domain_id WHERE g.group_id = ? AND g.domain_id = ? AND g.proposal_id = ?",
            (group_id, domain_id, proposal_id)).fetchone()
        if row is None:
            raise auth.deny()
        return _load_request_bindings(conn, domain_id, row[0])


def _parse_payload(payload_text: str) -> dict:
    try:
        payload = canonical.loads_canonical(payload_text.encode("utf-8"), _PAYLOAD_LIMITS)
    except PrimsError:
        raise _semantic("the stored proposal payload is not canonical", "payload") from None
    if not isinstance(payload, dict) or payload.get("schema") != "prims.proposal/1":
        raise _semantic("the stored proposal payload is not a proposal envelope", "payload")
    return payload


def _payload_group(payload: dict, group_key: str) -> dict:
    groups = payload.get("groups")
    if not isinstance(groups, list):
        raise _semantic("the proposal groups are malformed", "groups")
    found = [g for g in groups if isinstance(g, dict) and g.get("group_key") == group_key]
    if len(found) != 1:
        raise PrimsError("GROUP_IDENTITY_MISMATCH", "the persisted group set does not match the payload",
                         path="groups")
    return found[0]


# ---------------------------------------------------------------------------
# Group binding, pins and semantic validation

def group_binding(*, group_id: str, group_key: str, proposal_id: str, proposal_revision: int,
                  context_digest: str, source: dict, catalog_version: str, domain_id: str,
                  base: dict, group: dict) -> dict:
    return {
        "group_id": group_id, "group_key": group_key, "proposal_id": proposal_id,
        "proposal_revision": proposal_revision, "context_digest": context_digest,
        "source": source, "catalog_version": catalog_version, "domain_id": domain_id,
        "base": base, "group": group,
    }


def compute_group_digest(**values_) -> str:
    return canonical.digest("prims.review.group/1", group_binding(**values_))


def _check_anchor_value(source_text: str, anchor: Any, path: str) -> None:
    try:
        parsed = parse_anchor(anchor, path, code="GROUP_ANCHOR")
        check_anchor(source_text, parsed, path, code="GROUP_ANCHOR")
    except PrimsError:
        raise PrimsError("GROUP_ANCHOR", "the source anchor does not match the pinned source",
                         path=path) from None


def _check_anchors_in(value: Any, source_text: str, path: str) -> None:
    if isinstance(value, dict):
        if set(value) == {"start", "end", "quote"}:
            _check_anchor_value(source_text, value, path)
            return
        for child in value.values():
            _check_anchors_in(child, source_text, path)
    elif isinstance(value, list):
        for child in value:
            _check_anchors_in(child, source_text, path)


def _resolve_trusted_in(value: Any, trusted_context: dict) -> None:
    if isinstance(value, dict):
        if set(value) == {"context_ref", "value"}:
            values.resolve_trusted_context_ref(value, trusted_context)
            return
        for child in value.values():
            _resolve_trusted_in(child, trusted_context)
    elif isinstance(value, list):
        for child in value:
            _resolve_trusted_in(child, trusted_context)


def _validate_field_evidence(evidence: Any, *, allowed: set, required: set, source_text: str,
                             trusted_context: dict, operation_path: str) -> dict:
    if not isinstance(evidence, dict):
        raise _semantic("field_evidence must be an object", operation_path)
    if any(not isinstance(k, str) for k in evidence) or not set(evidence) <= allowed \
            or not required <= set(evidence):
        raise _semantic("field_evidence paths do not match the supplied values", operation_path)
    for path, ev in evidence.items():
        try:
            values.validate_field_evidence(ev, f"field_evidence.{path}")
        except PrimsError as exc:
            if exc.code in ("GROUP_ANCHOR", "GROUP_TRUSTED_CONTEXT", "GROUP_SEMANTIC"):
                raise
            if "anchor" in path:
                raise PrimsError("GROUP_ANCHOR", "the field evidence anchor is invalid",
                                 path=path) from None
            raise _semantic("field evidence is not valid", operation_path) from None
        if "anchor" in ev:
            _check_anchor_value(source_text, ev["anchor"], path)
        if "context_ref" in ev:
            values.resolve_trusted_context_ref(ev["context_ref"], trusted_context)
    return evidence


def _validate_attributes(object_type, attributes: Any) -> dict:
    try:
        return catalog_engine.validate_attributes(object_type, attributes)
    except PrimsError:
        raise _semantic("attributes are not valid for the catalog type", "attributes") from None


def _object_type(catalog, key: Any):
    try:
        return catalog.object_type(key)
    except PrimsError:
        raise _semantic("the type is not a rule of the installed catalog", "type") from None


def _relation_type(catalog, key: Any):
    try:
        return catalog.relation_type(key)
    except PrimsError:
        raise _semantic("the relation type is not a rule of the installed catalog", "rel_type") from None


def validate_group_content(group: Any, *, source_text: str, trusted_context: dict, catalog,
                           domain_id: str, candidate_types: dict, actor_ids: set) -> dict:
    """Validate one group snapshot and return its normalized operations/pins.

    This validates the exact wire group against the installed catalog, the
    pinned source text, the disclosed trusted context and the authorized
    candidate snapshot.  It fails closed for interval/actual-use validation,
    positive pending edges and missing catalog rules.
    """
    if not isinstance(group, dict) or set(group) != set(_GROUP_KEYS):
        raise _semantic("the group has unexpected or missing fields", "group")
    if not is_key(group["group_key"]):
        raise _semantic("the group key is invalid", "group_key")
    if not isinstance(group["summary"], str):
        raise _semantic("the group summary is invalid", "summary")
    operations = group["operations"]
    if not isinstance(operations, list) or not operations:
        raise _semantic("the group has no operations", "operations")

    intervals.require_supported(group)

    temp_ids = {}
    temp_types_early = {}
    for op in operations:
        if isinstance(op, dict) and op.get("op") == "create_object":
            temp = op.get("temp_id")
            if isinstance(temp, str):
                if not is_key(temp):
                    raise _semantic("a temp id is invalid", "operations")
                if temp in temp_ids:
                    raise PrimsError("GROUP_TEMP_DUPLICATE", "a temp id is created twice",
                                     path="operations")
                temp_ids[temp] = None
                if isinstance(op.get("type"), str):
                    try:
                        temp_types_early[temp] = catalog.object_type(op["type"]).key
                    except PrimsError:
                        pass

    records: list[dict] = []
    relations: list[dict] = []
    pin_pairs: set[tuple[str, int]] = set()
    temp_types: dict[str, str] = dict(temp_types_early)

    for index, op in enumerate(operations):
        op_path = f"operations.{index}"
        if not isinstance(op, dict) or op.get("op") not in ("create_object", "add_relation"):
            raise _semantic("the operation is not a V1 operation", op_path)
        if op["op"] == "create_object":
            if set(op) - _CREATE_ALLOWED or not _CREATE_REQUIRED <= set(op):
                raise _semantic("the create_object has unexpected or missing fields", op_path)
            temp_id = op["temp_id"]
            if not isinstance(temp_id, str) or not is_key(temp_id):
                raise _semantic("the temp id is invalid", op_path)
            object_type = _object_type(catalog, op["type"])
            try:
                label = require_text(op["label"], "label", code="GROUP_SEMANTIC")
            except PrimsError:
                raise _semantic("the label is invalid", op_path) from None
            if not isinstance(op["attributes"], dict):
                raise _semantic("attributes must be an object", op_path)
            attributes = _validate_attributes(object_type, op["attributes"])
            unknowns = op.get("unknowns", [])
            try:
                values.validate_unknowns_list(unknowns)
            except PrimsError:
                raise _semantic("unknowns are malformed", op_path) from None
            if any(item["slot"] in op["attributes"] for item in unknowns):
                raise _semantic("a slot cannot be both valued and listed unknown", op_path)
            _check_anchors_in(attributes, source_text, op_path)
            _resolve_trusted_in(attributes, trusted_context)
            stored_attributes = {}
            slots = {}
            for name, value in attributes.items():
                kind = values.attribute_kind(object_type.attributes[name])
                if kind == "actor":
                    slots[name] = value
                    if not values.is_unknown(value):
                        if value["actor_id"] not in actor_ids:
                            raise _semantic("a referenced actor is not known", op_path)
                else:
                    stored_attributes[name] = value
            allowed_paths = {f"attributes.{name}" for name in op["attributes"]}
            allowed_paths |= {f"unknowns.{u['slot']}" for u in unknowns}
            required_paths = set(allowed_paths)
            evidence = _validate_field_evidence(
                op["field_evidence"], allowed=allowed_paths, required=required_paths,
                source_text=source_text, trusted_context=trusted_context, operation_path=op_path)
            if "anchor" not in op:
                raise PrimsError("GROUP_ANCHOR", "the operation requires an exact source anchor",
                                 path=op_path)
            _check_anchor_value(source_text, op["anchor"], op_path)
            temp_types[temp_id] = object_type.key
            records.append({
                "temp_id": temp_id, "object_type": object_type, "label": label,
                "attributes": stored_attributes, "unknowns": unknowns, "actor_slots": slots,
                "field_evidence": evidence, "anchor": op["anchor"],
            })
        else:
            if set(op) - _RELATION_ALLOWED or not _RELATION_REQUIRED <= set(op):
                raise _semantic("the add_relation has unexpected or missing fields", op_path)
            relation_type = _relation_type(catalog, op["rel_type"])
            endpoints = {}
            for end_name in ("subject", "object"):
                ref = op[end_name]
                try:
                    mode = values.classify_ref(ref, end_name)
                except PrimsError:
                    raise _semantic("the relation endpoint is malformed", op_path) from None
                if mode == "temp":
                    temp_id = ref["temp_id"]
                    if temp_id not in temp_ids:
                        raise PrimsError("GROUP_INDEPENDENCE",
                                         "a relation references a temp id outside this group", path=op_path)
                    resolved = {"mode": "temp", "temp_id": temp_id}
                    type_key = temp_types.get(temp_id)
                    if type_key is None:
                        raise _semantic("a temp reference is not resolved", op_path)
                elif mode == "pinned":
                    pair = (ref["existing_id"], ref["expected_revision"])
                    if pair not in candidate_types:
                        raise PrimsError("GROUP_REF_UNAVAILABLE",
                                         "a pinned reference is not in the authorized candidate snapshot",
                                         path=op_path)
                    resolved = {"mode": "pinned", "object_id": pair[0], "revision": pair[1]}
                    type_key = candidate_types[pair]
                    pin_pairs.add(pair)
                else:
                    raise _semantic("logical navigation references are not supported in L1", op_path)
                allowed_types = relation_type.subject if end_name == "subject" else relation_type.object
                if type_key not in allowed_types:
                    raise _semantic("the relation endpoint type is not allowed by the catalog", op_path)
                endpoints[end_name] = resolved
            if not isinstance(op["qualifiers"], dict):
                raise _semantic("qualifiers must be an object", op_path)
            if "evidence_status" not in relation_type.qualifiers:
                raise _semantic("the relation catalog rule lacks evidence_status", op_path)
            if "evidence_status" not in op["qualifiers"]:
                raise _semantic("evidence_status is required", op_path)
            if "role" in relation_type.qualifiers and "role" not in op["qualifiers"]:
                raise _semantic("role is required by the relation catalog rule", op_path)
            for qname, qvalue in op["qualifiers"].items():
                if qname not in relation_type.qualifiers or not isinstance(qvalue, str) \
                        or qvalue not in relation_type.qualifiers[qname]:
                    raise _semantic("a qualifier is not allowed by the catalog", op_path)
            allowed_ev_paths = {"$assertion"} | {f"qualifiers.{q}" for q in op["qualifiers"]}
            evidence = _validate_field_evidence(
                op["field_evidence"], allowed=allowed_ev_paths, required={"$assertion"},
                source_text=source_text, trusted_context=trusted_context, operation_path=op_path)
            assertion_ev = evidence["$assertion"]
            evidence_status = op["qualifiers"]["evidence_status"]
            if evidence_status == "pending" or any(v == "pending" for v in op["qualifiers"].values()):
                raise _semantic("positive pending edges are deferred and not supported in L1",
                                "pending_not_supported")
            if not values.evidence_status_consistent(evidence_status, assertion_ev):
                raise _semantic("evidence_status does not match the assertion evidence", op_path)
            if "anchor" not in op:
                raise PrimsError("GROUP_ANCHOR", "the operation requires an exact source anchor",
                                 path=op_path)
            _check_anchor_value(source_text, op["anchor"], op_path)
            if "anchor" in assertion_ev:
                # One receipt path must retain one exact anchor.
                if assertion_ev["anchor"] != op["anchor"]:
                    raise PrimsError("GROUP_ANCHOR",
                                     "the assertion evidence anchor differs from the operation anchor",
                                     path=op_path)
            relations.append({
                "rel_type": op["rel_type"], "relation_type": relation_type,
                "subject": endpoints["subject"], "object": endpoints["object"],
                "qualifiers": dict(op["qualifiers"]), "evidence_status": evidence_status,
                "intent": op["qualifiers"].get("intent"),
                "field_evidence": evidence, "anchor": op["anchor"],
            })

    return {"records": records, "relations": relations,
            "pins": sorted(pin_pairs), "temp_ids": temp_ids}


def semantic_gate_without_source(group: Any, catalog) -> None:
    """Fail-closed interval/pending/catalog gate usable without source text."""
    intervals.require_supported(group)
    if not isinstance(group, dict) or not isinstance(group.get("operations"), list):
        raise _semantic("the group is malformed", "group")
    for op in group["operations"]:
        if not isinstance(op, dict):
            raise _semantic("the operation is malformed", "operations")
        if op.get("op") == "create_object":
            object_type = _object_type(catalog, op.get("type"))
            attributes = op.get("attributes")
            if not isinstance(attributes, dict):
                raise _semantic("attributes must be an object", "operations")
            for name in attributes:
                if name not in object_type.attributes:
                    raise _semantic("an attribute is not defined by the catalog", "operations")
        elif op.get("op") == "add_relation":
            relation_type = _relation_type(catalog, op.get("rel_type"))
            qualifiers = op.get("qualifiers")
            if not isinstance(qualifiers, dict):
                raise _semantic("qualifiers must be an object", "operations")
            if "evidence_status" not in relation_type.qualifiers or "evidence_status" not in qualifiers:
                raise _semantic("the relation catalog rule lacks evidence_status", "operations")
            if qualifiers.get("evidence_status") == "pending" or any(v == "pending"
                                                                    for v in qualifiers.values()):
                raise _semantic("positive pending edges are deferred and not supported in L1",
                                "pending_not_supported")
            if "role" in relation_type.qualifiers and "role" not in qualifiers:
                raise _semantic("role is required by the relation catalog rule", "operations")
            for qname, qvalue in qualifiers.items():
                if qname not in relation_type.qualifiers or not isinstance(qvalue, str) \
                        or qvalue not in relation_type.qualifiers[qname]:
                    raise _semantic("a qualifier is not allowed by the catalog", "operations")
        else:
            raise _semantic("the operation is not a V1 operation", "operations")


# ---------------------------------------------------------------------------
# Persisted review state

def _load_codes(text: Any) -> list:
    try:
        codes = canonical.strict_loads(text.encode("utf-8") if isinstance(text, str) else text,
                                       _PAYLOAD_LIMITS)
    except (PrimsError, AttributeError):
        raise _semantic("the stored group codes are not readable", "codes") from None
    if not isinstance(codes, list):
        raise _semantic("the stored group codes are malformed", "codes")
    return codes


def _review_codes(codes: list) -> list:
    out = []
    for item in codes:
        if not isinstance(item, dict):
            continue
        if item.get("class") == "review" and isinstance(item.get("code"), str) \
                and isinstance(item.get("path"), str):
            out.append({"code": item["code"], "path": item["path"]})
    return out


def _derive_group_state(conn, *, group_id: str, proposal_id: str, revision: int,
                        validation_status: str, codes_created_seq: int) -> str:
    if conn.execute("SELECT 1 FROM group_admission WHERE group_id = ?", (group_id,)).fetchone():
        return "admitted"
    gen = conn.execute("SELECT ifnull(max(generation), 0) FROM review_generation WHERE group_id = ?",
                       (group_id,)).fetchone()[0]
    if conn.execute("SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? "
                    "AND decision = 'rejected'", (group_id, gen)).fetchone():
        return "rejected"
    if conn.execute("SELECT 1 FROM approval WHERE group_id = ? AND approval_status = 'active'",
                    (group_id,)).fetchone():
        return "approved"
    if validation_status == "blocked":
        return "blocked"
    deferred = conn.execute(
        "SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? AND decision = 'deferred' "
        "AND created_seq > ? ORDER BY created_seq DESC LIMIT 1",
        (group_id, gen, codes_created_seq)).fetchone()
    if deferred is not None:
        return "deferred"
    return "pending_review"


def _group_state_row(conn, group_id: str, revision: int):
    return conn.execute(
        "SELECT group_digest, base_canonical, validation_status, codes, created_seq "
        "FROM group_state WHERE group_id = ? AND proposal_revision = ?",
        (group_id, revision)).fetchone()


def _current_generation(conn, group_id: str) -> int:
    return conn.execute("SELECT ifnull(max(generation), 0) FROM review_generation WHERE group_id = ?",
                        (group_id,)).fetchone()[0]


def _approval_view(conn, where: str, value: str):
    row = conn.execute(
        "SELECT approval_id, domain_id, proposal_id, proposal_revision, review_generation, group_id, "
        "group_key, group_digest, context_digest, authority_binding_digest, source_id, source_revision, "
        "text_sha256, catalog_version, catalog_digest, base_canonical, approved_by, approved_utc, "
        "store_instance_id, lineage_id, digest_profile, approval_status "
        "FROM approval WHERE " + where + " = ?", (value,)).fetchone()
    if row is None:
        return None
    (approval_id, domain_id, proposal_id, proposal_revision, review_generation, group_id, group_key,
     group_digest, context_digest, authority_digest, source_id, source_revision, text_sha256,
     catalog_version, catalog_digest, base_canonical, approved_by, approved_utc, instance_id,
     lineage_id, digest_profile, status) = row
    try:
        base = canonical.strict_loads(base_canonical.encode("utf-8"), _PAYLOAD_LIMITS)
    except PrimsError:
        base = None
    return {
        "approval_id": approval_id, "proposal_id": proposal_id,
        "proposal_revision": proposal_revision, "review_generation": review_generation,
        "group_id": group_id, "group_key": group_key, "group_digest": group_digest,
        "context_digest": context_digest, "authority_binding_digest": authority_digest,
        "source_id": source_id, "source_revision": source_revision, "text_sha256": text_sha256,
        "catalog_version": catalog_version, "catalog_digest": catalog_digest, "base": base,
        "approved_by": approved_by, "approved_at": approved_utc, "domain_id": domain_id,
        "store_instance_id": instance_id, "lineage_id": lineage_id,
        "digest_profile": digest_profile, "status": status,
    }


# ---------------------------------------------------------------------------
# open_review

def open_review(store: Store, *, actor: str, domain_id: str, request_id: str) -> C.ReviewBatch:
    with _read(store) as conn:
        auth.authorize(conn, actor, domain_id, "review", now=store.now())
        if not is_id(request_id):
            raise auth.deny()
        prop_row = conn.execute(
            "SELECT proposal_id, current_revision FROM proposal WHERE request_id = ? AND domain_id = ?",
            (request_id, domain_id)).fetchone()
        if prop_row is None:
            request_exists = conn.execute(
                "SELECT 1 FROM proposal_request WHERE request_id = ? AND domain_id = ?",
                (request_id, domain_id)).fetchone()
            if request_exists is not None:
                raise PrimsError("GROUP_REF_UNAVAILABLE", "no proposal is available for review",
                                 field="request_id")
            raise auth.deny()
        proposal_id, current_revision = prop_row
        bindings = _load_request_bindings(conn, domain_id, request_id)
        rev_row = conn.execute(
            "SELECT payload_canonical, payload_digest FROM proposal_revision WHERE proposal_id = ? "
            "AND revision = ?", (proposal_id, current_revision)).fetchone()
        if rev_row is None:
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "the proposal revision is missing", path="proposal")
        payload = _parse_payload(rev_row[0])
        if canonical.digest("prims.proposal.payload/1", payload) != rev_row[1]:
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "the proposal payload does not match its digest",
                             path="payload")
        source = payload.get("source")
        if not isinstance(source, dict) or set(source) != {"source_id", "revision", "text_sha256"} \
                or source.get("source_id") != bindings["source_id"] \
                or source.get("revision") != bindings["source_revision"] \
                or source.get("text_sha256") != bindings["text_sha256"] \
                or payload.get("request_id") != request_id or payload.get("domain_id") != domain_id \
                or payload.get("catalog_version") != bindings["catalog_version"]:
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "the proposal does not bind this request/source",
                             path="proposal")
        unresolved = payload.get("unresolved")
        if not isinstance(unresolved, list):
            raise _semantic("the proposal unresolved list is malformed", "unresolved")
        unresolved_out = []
        for item in unresolved:
            if not isinstance(item, dict) or set(item) != {"mention", "anchor", "reason", "candidate_ids"}:
                raise _semantic("an unresolved mention is malformed", "unresolved")
            if not isinstance(item["mention"], str) or not isinstance(item["reason"], str):
                raise _semantic("an unresolved mention is malformed", "unresolved")
            _check_anchor_value(bindings["source_text"], item["anchor"], "unresolved")
            ids = item["candidate_ids"]
            if not isinstance(ids, list) or any(not is_id(i) or i not in bindings["candidate_ids"]
                                                for i in ids):
                raise PrimsError("GROUP_REF_UNAVAILABLE",
                                 "an unresolved candidate is not in the disclosed snapshot",
                                 field="candidate_ids")
            unresolved_out.append({"mention": item["mention"], "anchor": item["anchor"],
                                   "reason": item["reason"], "candidate_ids": ids})
        db_groups = conn.execute(
            "SELECT group_id, group_key FROM proposal_group WHERE proposal_id = ? AND domain_id = ?",
            (proposal_id, domain_id)).fetchall()
        by_key = {key: gid for gid, key in db_groups}
        payload_groups = payload.get("groups")
        if not isinstance(payload_groups, list) or len(by_key) != len(payload_groups) \
                or len(by_key) != len(db_groups):
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "the persisted group set does not match the payload",
                             path="groups")
        groups_out = []
        seen_keys = set()
        for group in payload_groups:
            if not isinstance(group, dict) or not isinstance(group.get("group_key"), str):
                raise PrimsError("GROUP_IDENTITY_MISMATCH", "the persisted group is malformed", path="groups")
            key = group["group_key"]
            if key in seen_keys or key not in by_key:
                raise PrimsError("GROUP_IDENTITY_MISMATCH", "the persisted group set does not match the payload",
                                 path="groups")
            seen_keys.add(key)
            group_id = by_key[key]
            state = _group_state_row(conn, group_id, current_revision)
            if state is None:
                raise PrimsError("GROUP_IDENTITY_MISMATCH", "the group state is missing",
                                 path="groups")
            group_digest, base_canonical, validation_status, codes_text, state_seq = state
            try:
                base = canonical.loads_canonical(base_canonical.encode("utf-8"), _PAYLOAD_LIMITS)
            except PrimsError:
                raise _semantic("the stored base is not canonical", "base") from None
            pins_rows = conn.execute(
                "SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
                "AND proposal_revision = ? ORDER BY object_id, object_revision",
                (group_id, current_revision)).fetchall()
            pin_list = [(o, r) for o, r in pins_rows]
            if not pins.base_matches_pins(base, pin_list):
                raise _semantic("the stored base is not the derivation of its pin rows", "base")
            computed = compute_group_digest(
                group_id=group_id, group_key=key, proposal_id=proposal_id,
                proposal_revision=current_revision, context_digest=bindings["context_digest"],
                source=source, catalog_version=bindings["catalog_version"], domain_id=domain_id,
                base=base, group=group)
            if computed != group_digest:
                raise PrimsError("GROUP_IDENTITY_MISMATCH",
                                 "the persisted group digest does not bind the current revision",
                                 path="group_digest")
            codes = _load_codes(codes_text)
            gen = _current_generation(conn, group_id)
            state_name = _derive_group_state(
                conn, group_id=group_id, proposal_id=proposal_id, revision=current_revision,
                validation_status=validation_status, codes_created_seq=state_seq)
            groups_out.append({
                "group_id": group_id, "group_key": key, "group_digest": group_digest,
                "group_state": state_name, "review_generation": gen,
                "codes": _review_codes(codes),
                # Additive persisted read detail required by the L1 WP03 checkpoint;
                # the frozen required keys above are unchanged.
                "base": base,
                "pins": [{"object_id": o, "revision": r} for o, r in pin_list],
                "group": group,
            })
        if seen_keys != set(by_key):
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "the persisted group set does not match the payload",
                             path="groups")
        return {"request_id": request_id, "proposal_id": proposal_id,
                "proposal_revision": current_revision, "groups": groups_out,
                "unresolved": unresolved_out, "source": source}


# ---------------------------------------------------------------------------
# decide_group

def _shape_decision(decision: Any) -> dict:
    _require_shape(decision, _DECISION_KEYS, "group decision")
    _require_opid(decision["operation_id"], "operation_id")
    if not is_id(decision["actor"]) or not is_id(decision["domain_id"]):
        raise auth.deny()
    _require_id(decision["proposal_id"], "proposal_id")
    _require_id(decision["group_id"], "group_id")
    _require_revision(decision["proposal_revision"], "proposal_revision")
    _require_revision(decision["review_generation"], "review_generation")
    _require_digest(decision["group_digest"], "group_digest")
    if decision["decision"] not in ("approve", "defer"):
        raise _invalid("decision", "unknown decision")
    decision["acknowledged"] = _require_ack_list(decision["acknowledged"])
    return decision


def _group_context(conn, *, group_id: str, proposal_id: str, domain_id: str):
    row = conn.execute(
        "SELECT g.group_id, g.proposal_id, g.request_id, g.group_key, p.current_revision "
        "FROM proposal_group g JOIN proposal p ON p.proposal_id = g.proposal_id AND p.domain_id = g.domain_id "
        "WHERE g.group_id = ? AND g.domain_id = ?", (group_id, domain_id)).fetchone()
    if row is None:
        raise auth.deny()
    if row[1] != proposal_id:
        raise PrimsError("REV_STALE_GROUP", "the group does not belong to this proposal",
                         field="proposal_id")
    return row


def decide_group(store: Store, decision: Any) -> C.ApprovalAck:
    decision = _shape_decision(decision)
    kind = "review_approve" if decision["decision"] == "approve" else "review_defer"
    spec = OperationSpec(kind, decision["operation_id"], decision["domain_id"], decision["actor"],
                         decision)
    bindings = None
    if kind == "review_approve":
        bindings = _preflight_by_group(store, decision["actor"], decision["domain_id"], "review",
                                       decision["group_id"], decision["proposal_id"])
    captured: dict = {}

    def body(ctx: TxnContext) -> dict:
        row = _group_context(ctx.conn, group_id=decision["group_id"], proposal_id=decision["proposal_id"],
                             domain_id=decision["domain_id"])
        _gid, proposal_id, request_id, group_key, current_revision = row
        if decision["proposal_revision"] != current_revision:
            raise PrimsError("REV_STALE_GROUP", "the proposal revision is not current",
                             field="proposal_revision")
        state = _group_state_row(ctx.conn, decision["group_id"], current_revision)
        if state is None:
            raise PrimsError("REV_STALE_GROUP", "the group state is not current", field="group_state")
        group_digest, base_canonical, validation_status, codes_text, state_seq = state
        gen = _current_generation(ctx.conn, decision["group_id"])
        if decision["review_generation"] != gen:
            raise PrimsError("REV_STALE_GROUP", "the review generation is not current",
                             field="review_generation")
        if decision["group_digest"] != group_digest:
            raise PrimsError("REV_STALE_GROUP", "the group digest is not current", field="group_digest")
        if ctx.x("SELECT 1 FROM group_admission WHERE group_id = ?",
                 decision["group_id"]).fetchone() is not None:
            raise PrimsError("ADM_GROUP_ALREADY_ADMITTED", "the group is already admitted")
        if ctx.x("SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? "
                 "AND decision = 'rejected'", decision["group_id"], gen).fetchone() is not None:
            raise PrimsError("GROUP_REJECTED_LOCKED", "the rejected group is locked until reopened")
        state_name = _derive_group_state(
            ctx.conn, group_id=decision["group_id"], proposal_id=proposal_id,
            revision=current_revision, validation_status=validation_status, codes_created_seq=state_seq)
        rev_row = ctx.x("SELECT payload_canonical, payload_digest FROM proposal_revision "
                        "WHERE proposal_id = ? AND revision = ?",
                        proposal_id, current_revision).fetchone()
        if rev_row is None:
            raise PrimsError("REV_STALE_GROUP", "the proposal revision is missing", field="proposal_revision")
        payload = _parse_payload(rev_row[0])
        if canonical.digest("prims.proposal.payload/1", payload) != rev_row[1]:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the proposal payload does not match its digest",
                             field="payload")
        group_snapshot = _payload_group(payload, group_key)
        catalog_version = ctx.x("SELECT catalog_version FROM proposal_request WHERE request_id = ?",
                                request_id).fetchone()
        if catalog_version is None:
            raise _semantic("the request is missing", "request")
        try:
            catalog = catalog_engine.load(ctx.conn, catalog_version[0])
        except PrimsError:
            raise _semantic("the installed catalog rule is unavailable", "catalog") from None
        if kind == "review_approve" and bindings is not None:
            if payload.get("request_id") != request_id \
                    or payload.get("domain_id") != decision["domain_id"] \
                    or payload.get("catalog_version") != bindings["catalog_version"] \
                    or payload.get("source") != {
                        "source_id": bindings["source_id"],
                        "revision": bindings["source_revision"],
                        "text_sha256": bindings["text_sha256"],
                    }:
                raise PrimsError("APPR_DIGEST_MISMATCH",
                                 "the proposal does not bind the review request", field="proposal")
            if bindings["request_id"] != request_id or bindings["catalog_version"] != catalog.version \
                    or bindings["catalog_digest"] != catalog.digest:
                raise PrimsError("APPR_DIGEST_MISMATCH", "the request bindings changed",
                                 field="catalog_version")
            if canonical.digest("prims.request.context/1", bindings["context"]) != bindings["context_digest"]:
                raise PrimsError("APPR_DIGEST_MISMATCH", "the context binding is invalid",
                                 field="context_digest")
            actor_ids = {a for (a,) in ctx.x("SELECT actor_id FROM actor").fetchall()}
            validated = validate_group_content(
                group_snapshot, source_text=bindings["source_text"],
                trusted_context=bindings["trusted_context"], catalog=catalog,
                domain_id=decision["domain_id"], candidate_types=bindings["candidate_types"],
                actor_ids=actor_ids)
            computed = compute_group_digest(
                group_id=decision["group_id"], group_key=group_key, proposal_id=proposal_id,
                proposal_revision=current_revision, context_digest=bindings["context_digest"],
                source=payload["source"], catalog_version=bindings["catalog_version"],
                domain_id=decision["domain_id"], base=_parse_base(base_canonical),
                group=group_snapshot)
            if computed != group_digest:
                raise PrimsError("APPR_DIGEST_MISMATCH", "the group digest does not bind this content",
                                 field="group_digest")
            group_pin_rows = ctx.x("SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
                                   "AND proposal_revision = ? ORDER BY object_id, object_revision",
                                   decision["group_id"], current_revision).fetchall()
            pin_list = [(o, r) for o, r in group_pin_rows]
            if not pins.base_matches_pins(_parse_base(base_canonical), pin_list) \
                    or [(o, r) for o, r in validated["pins"]] != pin_list:
                raise PrimsError("APPR_DIGEST_MISMATCH", "the base is not the pin derivation",
                                 field="base")
        else:
            semantic_gate_without_source(group_snapshot, catalog)
        codes = _load_codes(codes_text)
        if validation_status == "blocked" or state_name == "blocked":
            blocking = next((c.get("code") for c in codes if isinstance(c, dict) and c.get("class") == "block"
                             and isinstance(c.get("code"), str)), None)
            if isinstance(blocking, str) and blocking in ("GROUP_SEMANTIC", "GROUP_ANCHOR",
                                                          "GROUP_REF_UNAVAILABLE", "GROUP_TRUSTED_CONTEXT",
                                                          "GROUP_SCOPE", "GROUP_INDEPENDENCE",
                                                          "GROUP_TEMP_DUPLICATE", "GROUP_REJECTED_LOCKED",
                                                          "GROUP_ACTUAL_USE_CONFLICT",
                                                          "GROUP_DUPLICATE_ACTUAL_USE"):
                raise PrimsError(blocking, "the blocked group cannot be decided", path="group")
            raise _semantic("the blocked group cannot be decided", "group")
        if kind == "review_defer":
            reason = require_text(_DEFER_REASON, "reason", code="GROUP_SEMANTIC")
            ctx.x("INSERT INTO group_decision VALUES (?,?,?, 'deferred', ?, ?, ?, ?)",
                  new_id("dec"), decision["group_id"], gen, reason, decision["actor"],
                  ctx.operation_pk, ctx.seq)
            state_name = _derive_group_state(
                ctx.conn, group_id=decision["group_id"], proposal_id=proposal_id,
                revision=current_revision, validation_status=validation_status,
                codes_created_seq=state_seq)
            captured["group_state"] = state_name
            captured["approval"] = None
            return {}

        review_codes = _review_codes(codes)
        if sorted((a["code"], a["path"]) for a in decision["acknowledged"]) != \
                sorted((a["code"], a["path"]) for a in review_codes):
            raise PrimsError("APPR_DIGEST_MISMATCH", "the acknowledged review codes do not match the group",
                             field="acknowledged")
        if ctx.x("SELECT 1 FROM approval WHERE group_id = ? AND approval_status = 'active'",
                 decision["group_id"]).fetchone() is not None:
            raise PrimsError("APPR_STALE", "an active approval already exists for the group",
                             field="approval")
        if bindings is None:
            raise _semantic("the approval binding is unavailable", "request")
        group_pin_rows = ctx.x("SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
                               "AND proposal_revision = ? ORDER BY object_id, object_revision",
                               decision["group_id"], current_revision).fetchall()
        approval_id = new_id("appr")
        base = _parse_base(base_canonical)
        binding_values = {
            "approval_id": approval_id, "proposal_id": proposal_id,
            "proposal_revision": current_revision, "review_generation": gen,
            "group_id": decision["group_id"], "group_key": group_key,
            "group_digest": group_digest, "context_digest": bindings["context_digest"],
            "authority_binding_digest": bindings["authority_binding_digest"],
            "source_id": bindings["source_id"], "source_revision": bindings["source_revision"],
            "text_sha256": bindings["text_sha256"], "catalog_version": bindings["catalog_version"],
            "catalog_digest": bindings["catalog_digest"], "base": base,
            "approved_by": decision["actor"], "domain_id": decision["domain_id"],
            "store_instance_id": store.identity.store_instance_id,
            "lineage_id": store.identity.lineage_id,
            "digest_profile": canonical.CANONICAL_PROFILE,
        }
        approval_digest = receipts.approval_digest(binding_values)
        acks = [{"code": c["code"], "path": c["path"], "note": _ACK_NOTE} for c in review_codes]
        ack_digest = receipts.ack_set_digest(approval_id, approval_digest, acks)
        for object_id, object_revision in group_pin_rows:
            ctx.x("INSERT INTO approval_pin VALUES (?,?,?,?,?,?,?)",
                  approval_id, object_id, object_revision, decision["domain_id"],
                  decision["group_id"], current_revision, ctx.seq)
        ordered_codes = sorted(review_codes, key=lambda c: (c["code"], c["path"]))
        for code in ordered_codes:
            ctx.x("INSERT INTO approval_ack VALUES (?,?,?,?,?,?)",
                  approval_id, code["code"], code["path"], decision["domain_id"], _ACK_NOTE, ctx.seq)
        ctx.x(
            "INSERT INTO approval VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,'active',NULL,?,?,?)",
            approval_id, decision["domain_id"], proposal_id, current_revision, gen,
            decision["group_id"], group_key, request_id, group_digest, bindings["context_digest"],
            bindings["authority_binding_digest"], bindings["source_id"], bindings["source_revision"],
            bindings["text_sha256"], bindings["catalog_version"], bindings["catalog_digest"],
            canonical.canonical_text(base), decision["actor"], store.identity.store_instance_id,
            store.identity.lineage_id, canonical.CANONICAL_PROFILE, approval_digest, ack_digest,
            ctx.now_s, ctx.operation_pk, ctx.seq, ctx.seq,
        )
        captured["group_state"] = "approved"
        captured["approval"] = _approval_view(ctx.conn, "approval_id", approval_id)
        return {}

    result = run_operation(store, spec, body)
    if not result.replayed:
        return {"group_id": decision["group_id"], "group_state": captured["group_state"],
                "approval": captured["approval"], "receipt": result.receipt, "replayed": False}
    with _read(store) as conn:
        auth.authorize(conn, decision["actor"], decision["domain_id"], "review", now=store.now())
        row = _group_context(conn, group_id=decision["group_id"], proposal_id=decision["proposal_id"],
                             domain_id=decision["domain_id"])
        proposal_id, current_revision = row[1], row[4]
        state = _group_state_row(conn, decision["group_id"], current_revision)
        if state is None:
            raise PrimsError("REV_STALE_GROUP", "the group state is missing", field="group_state")
        state_name = _derive_group_state(
            conn, group_id=decision["group_id"], proposal_id=proposal_id, revision=current_revision,
            validation_status=state[2], codes_created_seq=state[4])
        approval = (_approval_view(conn, "operation_pk", result.operation_pk)
                    if kind == "review_approve" else None)
        return {"group_id": decision["group_id"], "group_state": state_name,
                "approval": approval, "receipt": result.receipt, "replayed": True}


def _parse_base(base_canonical: str) -> dict:
    try:
        base = canonical.loads_canonical(base_canonical.encode("utf-8"), _PAYLOAD_LIMITS)
    except PrimsError:
        raise PrimsError("APPR_DIGEST_MISMATCH", "the stored base is not canonical", field="base") from None
    if not isinstance(base, dict):
        raise PrimsError("APPR_DIGEST_MISMATCH", "the stored base must be an object", field="base")
    return base


# ---------------------------------------------------------------------------
# edit_group

def _shape_edit(edit: Any) -> dict:
    _require_shape(edit, _EDIT_KEYS, "group edit")
    _require_opid(edit["operation_id"], "operation_id")
    if not is_id(edit["actor"]) or not is_id(edit["domain_id"]):
        raise auth.deny()
    _require_id(edit["proposal_id"], "proposal_id")
    _require_id(edit["group_id"], "group_id")
    _require_revision(edit["proposal_revision"], "proposal_revision")
    if not isinstance(edit["new_group"], dict):
        raise _invalid("new_group", "new_group must be an object")
    return edit


def edit_group(store: Store, edit: Any) -> C.RevisionAck:
    edit = _shape_edit(edit)
    spec = OperationSpec("review_edit", edit["operation_id"], edit["domain_id"], edit["actor"], edit)
    bindings = _preflight_by_proposal(store, edit["actor"], edit["domain_id"], "review",
                                      edit["proposal_id"])
    captured: dict = {}

    def body(ctx: TxnContext) -> dict:
        prop = ctx.x("SELECT current_revision, request_id FROM proposal WHERE proposal_id = ? "
                     "AND domain_id = ?", edit["proposal_id"], edit["domain_id"]).fetchone()
        if prop is None:
            raise auth.deny()
        current_revision, request_id = prop
        if current_revision != edit["proposal_revision"]:
            raise PrimsError("REV_STALE_GROUP", "the proposal revision is not current",
                             field="proposal_revision")
        grp = ctx.x("SELECT group_key FROM proposal_group WHERE group_id = ? AND proposal_id = ? "
                    "AND domain_id = ?", edit["group_id"], edit["proposal_id"], edit["domain_id"]).fetchone()
        if grp is None:
            raise auth.deny()
        group_key = grp[0]
        if ctx.x("SELECT 1 FROM group_admission WHERE group_id = ?", edit["group_id"]).fetchone() is not None:
            raise PrimsError("ADM_GROUP_ALREADY_ADMITTED", "an admitted group cannot be edited")
        gen = _current_generation(ctx.conn, edit["group_id"])
        if ctx.x("SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? "
                 "AND decision = 'rejected'", edit["group_id"], gen).fetchone() is not None:
            raise PrimsError("GROUP_REJECTED_LOCKED", "the rejected group is locked until reopened")
        rev_row = ctx.x("SELECT payload_canonical, payload_digest FROM proposal_revision "
                        "WHERE proposal_id = ? AND revision = ?",
                        edit["proposal_id"], current_revision).fetchone()
        if rev_row is None:
            raise PrimsError("REV_STALE_GROUP", "the proposal revision is missing",
                             field="proposal_revision")
        payload = _parse_payload(rev_row[0])
        if canonical.digest("prims.proposal.payload/1", payload) != rev_row[1]:
            raise PrimsError("GROUP_SEMANTIC", "the proposal payload does not match its digest",
                             path="payload")
        if payload.get("request_id") != request_id \
                or payload.get("domain_id") != edit["domain_id"] \
                or payload.get("catalog_version") != bindings["catalog_version"] \
                or payload.get("source") != {
                    "source_id": bindings["source_id"],
                    "revision": bindings["source_revision"],
                    "text_sha256": bindings["text_sha256"],
                }:
            raise PrimsError("GROUP_IDENTITY_MISMATCH",
                             "the proposal does not bind the edit request", path="payload")
        new_group = edit["new_group"]
        if "group_id" in new_group:
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "trusted group identity is not model-editable",
                             path="new_group")
        if new_group.get("group_key") != group_key:
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "a group key cannot be changed",
                             path="new_group")
        old_group = _payload_group(payload, group_key)
        db_keys = {k for (k,) in ctx.x(
            "SELECT group_key FROM proposal_group WHERE proposal_id = ? AND domain_id = ?",
            edit["proposal_id"], edit["domain_id"]).fetchall()}
        payload_keys = {g.get("group_key") for g in payload.get("groups", [])
                        if isinstance(g, dict)}
        if db_keys != payload_keys or len(payload_keys) != len(payload.get("groups", [])):
            raise PrimsError("GROUP_IDENTITY_MISMATCH",
                             "the persisted group set does not match the proposal payload",
                             path="groups")
        try:
            catalog = catalog_engine.load(ctx.conn, bindings["catalog_version"])
        except PrimsError:
            raise _semantic("the installed catalog rule is unavailable", "catalog") from None
        if catalog.digest != bindings["catalog_digest"]:
            raise _semantic("the catalog digest is not current", "catalog")
        actor_ids = {a for (a,) in ctx.x("SELECT actor_id FROM actor").fetchall()}
        validated = validate_group_content(
            new_group, source_text=bindings["source_text"],
            trusted_context=bindings["trusted_context"], catalog=catalog,
            domain_id=edit["domain_id"], candidate_types=bindings["candidate_types"],
            actor_ids=actor_ids)
        old_target_state = _group_state_row(ctx.conn, edit["group_id"], current_revision)
        if old_target_state is None:
            raise PrimsError("GROUP_IDENTITY_MISMATCH", "the prior group state is missing",
                             path="groups")
        old_codes = _load_codes(old_target_state[3])
        operations_unchanged = (
            canonical.canonical_text(old_group.get("operations"))
            == canonical.canonical_text(new_group.get("operations"))
        )
        # Conservative diagnostic inheritance (WP03-R01 F-1): an edit may not erase
        # stored review/block diagnostics or upgrade group validity merely because
        # payload bytes changed.  The current partial validator is not an equivalent
        # revalidation of the original WP02 diagnostic predicates, so material edits
        # of a group carrying diagnostics fail closed.  Nonmaterial (summary-only)
        # edits inherit the exact stored codes and validation status.
        if not operations_unchanged and old_codes:
            raise PrimsError(
                "GROUP_SEMANTIC",
                "a material edit cannot equivalently revalidate stored group diagnostics at this checkpoint",
                path="diagnostic_revalidation_unavailable")
        old_groups = payload["groups"]
        new_groups = []
        for old in old_groups:
            if isinstance(old, dict) and old.get("group_key") == group_key:
                new_groups.append(new_group)
            else:
                new_groups.append(old)
        new_payload = dict(payload)
        new_payload["groups"] = new_groups
        if new_payload.get("unresolved") != payload.get("unresolved"):
            raise _semantic("unresolved mentions are preserved through review edits", "unresolved")
        invalidated = ctx.x(
            "UPDATE approval SET approval_status = 'invalidated', status_seq = ? "
            "WHERE proposal_id = ? AND domain_id = ? AND approval_status = 'active'",
            ctx.seq, edit["proposal_id"], edit["domain_id"]).rowcount
        new_revision = current_revision + 1
        payload_text = canonical.canonical_text(new_payload)
        payload_digest = canonical.digest("prims.proposal.payload/1", new_payload)
        ctx.x("INSERT INTO proposal_revision VALUES (?,?,?,?,'review_edit',?,?,?,?)",
              edit["proposal_id"], new_revision, payload_text, payload_digest, edit["actor"],
              current_revision, ctx.operation_pk, ctx.seq)
        for group_snapshot in new_groups:
            key = group_snapshot["group_key"]
            gid_row = ctx.x("SELECT group_id, request_id FROM proposal_group WHERE proposal_id = ? "
                            "AND group_key = ?", edit["proposal_id"], key).fetchone()
            if gid_row is None:
                raise PrimsError("GROUP_IDENTITY_MISMATCH", "the group set cannot change",
                                 path="groups")
            gid, group_request_id = gid_row
            old_state = _group_state_row(ctx.conn, gid, current_revision)
            if old_state is None:
                raise PrimsError("GROUP_IDENTITY_MISMATCH", "the prior group state is missing",
                                 path="groups")
            if gid == edit["group_id"]:
                new_pins = validated["pins"]
                if operations_unchanged:
                    codes = old_codes
                    status = old_target_state[2]
                else:
                    codes = []
                    status = "valid"
            else:
                pin_rows = ctx.x("SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
                                 "AND proposal_revision = ? ORDER BY object_id, object_revision",
                                 gid, current_revision).fetchall()
                new_pins = [(o, r) for o, r in pin_rows]
                codes = _load_codes(old_state[3])
                status = old_state[2]
            base = pins.derive_base(new_pins)
            base_canonical = pins.base_canonical(new_pins)
            group_digest = compute_group_digest(
                group_id=gid, group_key=key, proposal_id=edit["proposal_id"],
                proposal_revision=new_revision, context_digest=bindings["context_digest"],
                source=payload["source"], catalog_version=payload["catalog_version"],
                domain_id=edit["domain_id"], base=base, group=group_snapshot)
            for object_id, object_revision in new_pins:
                ctx.x("INSERT INTO group_pin VALUES (?,?,?,?,?,?)", gid, new_revision, object_id,
                      object_revision, group_request_id, ctx.seq)
            ctx.x("INSERT INTO group_state VALUES (?,?,?,?,?,?,?,?,?)",
                  gid, new_revision, edit["proposal_id"], group_request_id, group_digest,
                  base_canonical, status, canonical.canonical_text(codes), ctx.seq)
        captured["proposal_revision"] = new_revision
        captured["invalidated_approvals"] = invalidated
        return {}

    result = run_operation(store, spec, body)
    if not result.replayed:
        return {"proposal_id": edit["proposal_id"], "proposal_revision": captured["proposal_revision"],
                "invalidated_approvals": captured["invalidated_approvals"],
                "receipt": result.receipt, "replayed": False}
    with _read(store) as conn:
        auth.authorize(conn, edit["actor"], edit["domain_id"], "review", now=store.now())
        row = conn.execute("SELECT revision, created_seq FROM proposal_revision WHERE operation_pk = ?",
                           (result.operation_pk,)).fetchone()
        if row is None:
            raise PrimsError("REV_STALE_GROUP", "the edit revision is missing", field="proposal_revision")
        revision, commit_seq = row
        count = conn.execute(
            "SELECT count(*) FROM approval WHERE proposal_id = ? AND domain_id = ? "
            "AND approval_status = 'invalidated' AND status_seq = ?",
            (edit["proposal_id"], edit["domain_id"], commit_seq)).fetchone()[0]
        return {"proposal_id": edit["proposal_id"], "proposal_revision": revision,
                "invalidated_approvals": count, "receipt": result.receipt, "replayed": True}


# ---------------------------------------------------------------------------
# reject_group and reopen_group

def _shape_rejection(rejection: Any) -> dict:
    _require_shape(rejection, _REJECTION_KEYS, "group rejection")
    _require_opid(rejection["operation_id"], "operation_id")
    if not is_id(rejection["actor"]) or not is_id(rejection["domain_id"]):
        raise auth.deny()
    _require_id(rejection["group_id"], "group_id")
    _require_revision(rejection["proposal_revision"], "proposal_revision")
    try:
        rejection["reason"] = require_text(rejection["reason"], "reason", code="VAL_INVALID")
    except PrimsError:
        raise _invalid("reason", "invalid rejection reason") from None
    return rejection


def reject_group(store: Store, rejection: Any) -> C.DecisionAck:
    rejection = _shape_rejection(rejection)
    spec = OperationSpec("review_reject", rejection["operation_id"], rejection["domain_id"],
                         rejection["actor"], rejection)
    captured: dict = {}

    def body(ctx: TxnContext) -> dict:
        grp = ctx.x("SELECT g.group_id, g.proposal_id, g.group_key, p.current_revision "
                    "FROM proposal_group g JOIN proposal p ON p.proposal_id = g.proposal_id "
                    "AND p.domain_id = g.domain_id WHERE g.group_id = ? AND g.domain_id = ?",
                    rejection["group_id"], rejection["domain_id"]).fetchone()
        if grp is None:
            raise auth.deny()
        group_id, proposal_id, _group_key, current_revision = grp
        if current_revision != rejection["proposal_revision"]:
            raise PrimsError("REV_STALE_GROUP", "the proposal revision is not current",
                             field="proposal_revision")
        if ctx.x("SELECT 1 FROM group_admission WHERE group_id = ?", group_id).fetchone() is not None:
            raise PrimsError("ADM_GROUP_ALREADY_ADMITTED", "the group is already admitted")
        gen = _current_generation(ctx.conn, group_id)
        already = ctx.x("SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? "
                        "AND decision = 'rejected'", group_id, gen).fetchone() is not None
        if not already:
            ctx.x("INSERT INTO group_decision VALUES (?,?,?, 'rejected', ?, ?, ?, ?)",
                  new_id("dec"), group_id, gen, rejection["reason"], rejection["actor"],
                  ctx.operation_pk, ctx.seq)
        captured["group_state"] = "rejected"
        captured["review_generation"] = gen
        return {}

    result = run_operation(store, spec, body)
    if not result.replayed:
        return {"group_id": rejection["group_id"], "proposal_revision": rejection["proposal_revision"],
                "review_generation": captured["review_generation"],
                "group_state": captured["group_state"], "receipt": result.receipt, "replayed": False}
    with _read(store) as conn:
        auth.authorize(conn, rejection["actor"], rejection["domain_id"], "review", now=store.now())
        row = conn.execute(
            "SELECT g.proposal_id, p.current_revision FROM proposal_group g JOIN proposal p "
            "ON p.proposal_id = g.proposal_id AND p.domain_id = g.domain_id "
            "WHERE g.group_id = ? AND g.domain_id = ?",
            (rejection["group_id"], rejection["domain_id"])).fetchone()
        if row is None:
            raise auth.deny()
        proposal_id, current_revision = row
        gen = _current_generation(conn, rejection["group_id"])
        state = _group_state_row(conn, rejection["group_id"], current_revision)
        if state is None:
            raise PrimsError("REV_STALE_GROUP", "the group state is missing", field="group_state")
        state_name = _derive_group_state(
            conn, group_id=rejection["group_id"], proposal_id=proposal_id, revision=current_revision,
            validation_status=state[2], codes_created_seq=state[4])
        return {"group_id": rejection["group_id"], "proposal_revision": current_revision,
                "review_generation": gen, "group_state": state_name,
                "receipt": result.receipt, "replayed": True}


def _shape_reopen(reopen: Any) -> dict:
    _require_shape(reopen, _REOPEN_KEYS, "group reopen")
    _require_opid(reopen["operation_id"], "operation_id")
    if not is_id(reopen["actor"]) or not is_id(reopen["domain_id"]):
        raise auth.deny()
    _require_id(reopen["group_id"], "group_id")
    try:
        reopen["reason"] = require_text(reopen["reason"], "reason", code="VAL_INVALID")
    except PrimsError:
        raise _invalid("reason", "invalid reopen reason") from None
    return reopen


def reopen_group(store: Store, reopen: Any) -> C.ReopenAck:
    reopen = _shape_reopen(reopen)
    spec = OperationSpec("review_reopen", reopen["operation_id"], reopen["domain_id"],
                         reopen["actor"], reopen)
    captured: dict = {}

    def body(ctx: TxnContext) -> dict:
        grp = ctx.x("SELECT g.group_id, g.proposal_id FROM proposal_group g JOIN proposal p "
                    "ON p.proposal_id = g.proposal_id AND p.domain_id = g.domain_id "
                    "WHERE g.group_id = ? AND g.domain_id = ?",
                    reopen["group_id"], reopen["domain_id"]).fetchone()
        if grp is None:
            raise auth.deny()
        group_id, proposal_id = grp
        if ctx.x("SELECT 1 FROM group_admission WHERE group_id = ?", group_id).fetchone() is not None:
            raise PrimsError("ADM_GROUP_ALREADY_ADMITTED", "an admitted group cannot be reopened")
        gen = _current_generation(ctx.conn, group_id)
        rejected = ctx.x("SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? "
                         "AND decision = 'rejected'", group_id, gen).fetchone()
        if rejected is None:
            raise PrimsError("REV_STALE_GROUP", "only a rejected group can be reopened",
                             field="group_state")
        new_gen = gen + 1
        ctx.x("INSERT INTO review_generation VALUES (?,?, 'reopen', ?, ?)",
              group_id, new_gen, ctx.operation_pk, ctx.seq)
        captured["review_generation"] = new_gen
        captured["group_state"] = "pending_review"
        return {}

    result = run_operation(store, spec, body)
    if not result.replayed:
        return {"group_id": reopen["group_id"], "review_generation": captured["review_generation"],
                "group_state": captured["group_state"], "receipt": result.receipt, "replayed": False}
    with _read(store) as conn:
        auth.authorize(conn, reopen["actor"], reopen["domain_id"], "review", now=store.now())
        row = conn.execute("SELECT generation FROM review_generation WHERE operation_pk = ?",
                           (result.operation_pk,)).fetchone()
        if row is None:
            raise PrimsError("REV_STALE_GROUP", "the reopen generation is missing",
                             field="review_generation")
        return {"group_id": reopen["group_id"], "review_generation": row[0],
                "group_state": "pending_review", "receipt": result.receipt, "replayed": True}
