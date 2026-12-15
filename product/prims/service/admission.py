"""Bounded L1 WP03 admission: one dependency-closed group per transaction.

The admission operation is the shared kernel operation kind ``admission``
(DS-10 §5.3/§5.5; DS-12 §9.2 T-ADMIT).  This module validates the exact
persisted approval/revision/group/base/pin/ack/context/source/catalog bindings
again, resolves the group's temp ids, writes records/relations/field evidence
and operation anchors through the kernel effects view, marks approval consumed
and group admission terminal, and builds the receipt facts only from the rows
actually persisted in that transaction.  Interval/actual-use checks and
positive pending edges fail closed.
"""

from __future__ import annotations

from typing import Any

from prims.catalog import engine as catalog_engine
from prims.core import canonical, contracts as C, pins, values
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_operation_id, new_id
from prims.core.text import anchor_digest, parse_anchor
from prims.core.timeutil import parse_rfc3339
from prims.service import receipts, review
from prims.store import authority as auth
from prims.store.coordinator import _read
from prims.store.lifecycle import Store
from prims.store.operations import OperationSpec, TxnContext, run_operation

_ADMISSION_REQUEST_KEYS = tuple(C.AdmissionRequest.__annotations__)
_ADMISSION_OPERATION_KEYS = tuple(C.AdmissionOperation.__annotations__)
_SCOPE_KEYS = tuple(C.OperationScope.__annotations__)
_ACTOR_UNKNOWN_REASON = "admitted from proposal; record actor not separately asserted"


def _invalid(field: str, message: str = "the admission request is malformed") -> PrimsError:
    return PrimsError("VAL_INVALID", message, field=field)


def _require_shape(obj: Any, keys: tuple, what: str) -> dict:
    if not isinstance(obj, dict) or set(obj) != set(keys):
        raise _invalid("$", f"{what} has unexpected or missing fields")
    return obj


def _shape_request(request: Any) -> dict:
    request = _require_shape(request, _ADMISSION_REQUEST_KEYS, "admission request")
    operation = _require_shape(request["operation"], _ADMISSION_OPERATION_KEYS, "admission operation")
    scope = _require_shape(operation["scope"], _SCOPE_KEYS, "admission scope")
    if not is_operation_id(operation["operation_id"]):
        raise _invalid("operation_id", "invalid operation identifier")
    if not isinstance(scope["issuer"], str) or not scope["issuer"]:
        raise _invalid("scope", "invalid issuer")
    if not is_id(scope["actor"]) or not is_id(scope["domain_id"]):
        raise auth.deny()
    if not is_id(scope["store_instance_id"]) or not is_id(scope["lineage_id"]):
        raise _invalid("scope", "invalid store identity")
    if scope["operation_kind"] != "admission":
        raise _invalid("scope", "admission operation scope must be admission")
    if not is_id(operation["proposal_id"]):
        raise _invalid("proposal_id", "invalid proposal identifier")
    if not is_id(operation["group_id"]):
        raise _invalid("group_id", "invalid group identifier")
    revision = operation["proposal_revision"]
    if isinstance(revision, bool) or not isinstance(revision, int) or revision < 1 or revision > 2 ** 53:
        raise _invalid("proposal_revision", "invalid revision")
    if not canonical.is_digest_string(operation["group_digest"]):
        raise _invalid("group_digest", "invalid digest")
    approval_id = request["approval_id"]
    if not is_id(approval_id) or not approval_id.startswith("appr_"):
        raise _invalid("approval_id", "invalid approval identifier")
    return request


def _check_review_grant(ctx: TxnContext, actor_id: str, domain_id: str) -> None:
    """Re-verify the approver's current review grant inside the body.

    The kernel's authority check already covers the admitting actor.  The
    guard does not expose the trusted-clock columns to this operation body, so
    the same check is also performed by the current-authority read preflight;
    this in-transaction check re-reads current domain policy and grant rows
    and refused status/bounds.
    """
    dom = ctx.x(
        "SELECT d.domain_status, d.current_policy_revision, p.offline_rule, p.valid_from_utc, p.valid_to_utc "
        "FROM domain d JOIN domain_policy p ON p.domain_id = d.domain_id "
        "AND p.policy_revision = d.current_policy_revision WHERE d.domain_id = ?",
        domain_id).fetchone()
    if dom is None:
        raise auth.deny()
    status, policy_revision, offline_rule, valid_from, valid_to = dom
    if status == "retired" or (status == "restricted"):
        raise auth.deny()
    grant = ctx.x(
        "SELECT grant_id, valid_to_utc FROM grant_ WHERE domain_id = ? AND grantee_actor_id = ? "
        "AND capability = 'review' AND grant_status = 'active' AND policy_revision = ? "
        "AND route_id IS NULL", domain_id, actor_id, policy_revision).fetchone()
    if grant is None:
        raise auth.deny()
    if offline_rule != "durable_local":
        raise PrimsError("OP_HELD", "the domain policy needs an online authority source", stage="authority")
    now = ctx.now
    try:
        if parse_rfc3339(valid_from, "valid_from") > now:
            raise auth.deny()
        if valid_to is not None and parse_rfc3339(valid_to, "valid_to") <= now:
            raise auth.deny()
        if grant[1] is not None and parse_rfc3339(grant[1], "valid_to") <= now:
            raise auth.deny()
    except PrimsError as exc:
        if exc.code == "AUTH_NOT_FOUND_OR_DENIED":
            raise
        raise auth.deny() from None


def _preflight(store: Store, operation: dict, approval_id: str) -> dict:
    actor = operation["scope"]["actor"]
    domain = operation["scope"]["domain_id"]
    with _read(store) as conn:
        auth.authorize(conn, actor, domain, "admit", now=store.now())
        exists = conn.execute(
            "SELECT 1 FROM operation WHERE store_instance_id = ? AND lineage_id = ? AND domain_id = ? "
            "AND issuer IS ? AND actor_id = ? AND operation_kind = 'admission' AND operation_id = ?",
            (operation["scope"]["store_instance_id"], operation["scope"]["lineage_id"], domain,
             operation["scope"]["issuer"], actor, operation["operation_id"])).fetchone()
        if exists is not None:
            return {"replay": True}
        admitted = conn.execute(
            "SELECT 1 FROM group_admission WHERE group_id = ? AND domain_id = ?",
            (operation["group_id"], domain)).fetchone()
        if admitted is not None:
            return {"conflict": True}
        prop = conn.execute("SELECT request_id FROM proposal WHERE proposal_id = ? AND domain_id = ?",
                            (operation["proposal_id"], domain)).fetchone()
        if prop is None:
            raise auth.deny()
        bindings = review._load_request_bindings(conn, domain, prop[0])
        approval = conn.execute(
            "SELECT approved_by, approval_status FROM approval WHERE approval_id = ? AND domain_id = ?",
            (approval_id, domain)).fetchone()
        if approval is not None and approval[1] == "active":
            # Current approver review authority, rechecked here before the write;
            # the body re-reads current grant/policy rows inside the transaction.
            auth.authorize(conn, approval[0], domain, "review", now=store.now())
        return {"replay": False, "conflict": False, "bindings": bindings}


def admit_group(store: Store, request: Any) -> C.AdmissionOutcome:
    request = _shape_request(request)
    operation = request["operation"]
    approval_id = request["approval_id"]
    scope = operation["scope"]
    spec = OperationSpec("admission", operation["operation_id"], scope["domain_id"], scope["actor"],
                         operation, issuer=scope["issuer"])

    pre = _preflight(store, operation, approval_id)
    if pre.get("replay"):
        # Kernel replay rechecks current authority (admit + current read) and
        # returns the stored receipt without entering the effect body.
        result = run_operation(store, spec, _unreachable_body)
        return {"receipt": result.receipt, "replayed": result.replayed}
    if pre.get("conflict"):
        return {"code": "ADM_GROUP_ALREADY_ADMITTED", "group_id": operation["group_id"]}

    def body(ctx: TxnContext) -> dict:
        if pre.get("replay"):
            raise PrimsError("ADM_OPERATION_CONFLICT", "the admission operation state changed")
        bindings = pre["bindings"]
        payload_op = ctx.payload
        if not isinstance(payload_op, dict):
            raise _invalid("payload", "the admission operation payload is malformed")
        domain = payload_op["scope"]["domain_id"]
        op_proposal_id = payload_op["proposal_id"]
        op_revision = payload_op["proposal_revision"]
        op_group_id = payload_op["group_id"]
        op_group_digest = payload_op["group_digest"]

        incident = ctx.x(
            "SELECT 1 FROM integrity_incident WHERE incident_status IN ('open', 'held') "
            "AND (domain_id = ? OR domain_id IS NULL) AND (scope_ref IS NULL OR scope_ref = ?) LIMIT 1",
            domain, op_group_id).fetchone()
        if incident is not None:
            raise PrimsError("INT_INCIDENT_OPEN", "admission is held by an open integrity incident")

        appr = ctx.x(
            "SELECT approval_id, domain_id, proposal_id, proposal_revision, review_generation, group_id, "
            "group_key, group_digest, context_digest, authority_binding_digest, source_id, source_revision, "
            "text_sha256, catalog_version, catalog_digest, base_canonical, approved_by, store_instance_id, "
            "lineage_id, digest_profile, approval_digest, ack_set_digest, approval_status, "
            "consumed_by_operation_pk FROM approval WHERE approval_id = ? AND domain_id = ?",
            approval_id, domain).fetchone()
        if appr is None:
            raise PrimsError("APPR_STALE", "the approval is unavailable", field="approval_id")
        (appr_id, appr_domain, appr_proposal, appr_revision, appr_generation, appr_group, appr_key,
         appr_group_digest, appr_context_digest, appr_authority_digest, appr_source_id,
         appr_source_revision, appr_text_sha, appr_catalog_version, appr_catalog_digest,
         appr_base_canonical, appr_approved_by, appr_instance, appr_lineage, appr_profile,
         appr_digest_stored, appr_ack_digest, appr_status, appr_consumed_by) = appr
        if appr_status != "active" or appr_consumed_by is not None:
            raise PrimsError("APPR_STALE", "the approval is not active", field="approval_status")
        prop = ctx.x("SELECT current_revision, request_id FROM proposal WHERE proposal_id = ? "
                     "AND domain_id = ?", op_proposal_id, domain).fetchone()
        if prop is None:
            raise auth.deny()
        current_revision, request_id = prop
        if current_revision != op_revision or appr_proposal != op_proposal_id \
                or appr_revision != op_revision or appr_group != op_group_id:
            raise PrimsError("APPR_STALE", "the approval does not bind this proposal revision/group",
                             field="proposal_revision")
        if appr_group_digest != op_group_digest:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the approval group digest differs from the operation",
                             field="group_digest")
        grp = ctx.x("SELECT group_id, proposal_id, request_id, group_key FROM proposal_group "
                    "WHERE group_id = ? AND domain_id = ?", op_group_id, domain).fetchone()
        if grp is None:
            raise auth.deny()
        _gid, grp_proposal, grp_request, grp_key = grp
        if grp_proposal != op_proposal_id or grp_request != request_id or grp_key != appr_key:
            raise PrimsError("ADM_APPROVAL_MISMATCH", "the group does not match the approval",
                             field="group_id")
        state = review._group_state_row(ctx.conn, op_group_id, op_revision)
        if state is None:
            raise PrimsError("APPR_STALE", "the group state is unavailable", field="group_state")
        state_digest, state_base_canonical, validation_status, codes_text, state_seq = state
        if state_digest != appr_group_digest or state_digest != op_group_digest:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the group digest does not bind the approved revision",
                             field="group_digest")
        gen = review._current_generation(ctx.conn, op_group_id)
        if gen != appr_generation:
            raise PrimsError("APPR_STALE", "the approval generation is not current",
                             field="review_generation")
        if ctx.x("SELECT 1 FROM group_admission WHERE group_id = ?", op_group_id).fetchone() is not None:
            raise PrimsError("ADM_GROUP_ALREADY_ADMITTED", "the group is already admitted")
        if ctx.x("SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? "
                 "AND decision = 'rejected'", op_group_id, gen).fetchone() is not None:
            raise PrimsError("GROUP_REJECTED_LOCKED", "the rejected group is locked until reopened")
        if validation_status != "valid":
            raise PrimsError("GROUP_SEMANTIC", "the group validation state is not valid", path="group")

        # Exact approval/source/catalog/context bindings from the immutable request bindings.
        if (bindings["request_id"] != request_id
                or bindings["context_digest"] != appr_context_digest
                or bindings["authority_binding_digest"] != appr_authority_digest
                or bindings["source_id"] != appr_source_id
                or bindings["source_revision"] != appr_source_revision
                or bindings["text_sha256"] != appr_text_sha
                or bindings["catalog_version"] != appr_catalog_version
                or bindings["catalog_digest"] != appr_catalog_digest
                or bindings["store_instance_id"] != appr_instance
                or bindings["lineage_id"] != appr_lineage):
            raise PrimsError("APPR_DIGEST_MISMATCH", "the approval does not bind the current request",
                             field="approval")
        if canonical.text_sha256(bindings["source_text"]) != appr_text_sha:
            raise PrimsError("GROUP_REF_UNAVAILABLE", "the pinned source text does not match its digest",
                             field="source_id")

        # Exact base, pin and acknowledgment binding.
        try:
            base = canonical.loads_canonical(state_base_canonical.encode("utf-8"),
                                             review._PAYLOAD_LIMITS)
        except PrimsError:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the stored base is not canonical",
                             field="base") from None
        group_pin_rows = ctx.x(
            "SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
            "AND proposal_revision = ? ORDER BY object_id, object_revision",
            op_group_id, op_revision).fetchall()
        pin_list = [(o, r) for o, r in group_pin_rows]
        if not isinstance(base, dict) or not pins.base_matches_pins(base, pin_list):
            raise PrimsError("APPR_DIGEST_MISMATCH", "the base is not the derivation of its pin rows",
                             field="base")
        if canonical.canonical_text(base) != appr_base_canonical:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the approval base differs from the group base",
                             field="base")
        approval_pin_rows = ctx.x(
            "SELECT object_id, object_revision FROM approval_pin WHERE approval_id = ? "
            "ORDER BY object_id, object_revision", approval_id).fetchall()
        if [(o, r) for o, r in approval_pin_rows] != pin_list:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the approval pins differ from the group pins",
                             field="pins")
        codes = review._load_codes(codes_text)
        review_codes = review._review_codes(codes)
        ack_rows = ctx.x(
            "SELECT code, path, note FROM approval_ack WHERE approval_id = ? ORDER BY code, path",
            approval_id).fetchall()
        if sorted((c, p) for c, p, _n in ack_rows) != \
                sorted((c["code"], c["path"]) for c in review_codes) \
                or any(not isinstance(n, str) or not n for _c, _p, n in ack_rows):
            raise PrimsError("APPR_DIGEST_MISMATCH",
                             "the approval acknowledgments do not match the review codes",
                             field="acknowledgments")
        binding_values = {
            "approval_id": appr_id, "proposal_id": appr_proposal,
            "proposal_revision": appr_revision, "review_generation": appr_generation,
            "group_id": appr_group, "group_key": appr_key, "group_digest": appr_group_digest,
            "context_digest": appr_context_digest, "authority_binding_digest": appr_authority_digest,
            "source_id": appr_source_id, "source_revision": appr_source_revision,
            "text_sha256": appr_text_sha, "catalog_version": appr_catalog_version,
            "catalog_digest": appr_catalog_digest, "base": base, "approved_by": appr_approved_by,
            "domain_id": appr_domain, "store_instance_id": appr_instance, "lineage_id": appr_lineage,
            "digest_profile": appr_profile,
        }
        if receipts.approval_digest(binding_values) != appr_digest_stored:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the stored approval digest is invalid",
                             field="approval_digest")
        ack_dicts = [{"code": c, "path": p, "note": n} for c, p, n in ack_rows]
        if receipts.ack_set_digest(approval_id, appr_digest_stored, ack_dicts) != appr_ack_digest:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the stored acknowledgment digest is invalid",
                             field="ack_set_digest")

        # Every pin must still be an available, disclosed exact pair.
        for object_id, obj_revision in pin_list:
            if (object_id, obj_revision) not in bindings["candidate_types"]:
                raise PrimsError("GROUP_REF_UNAVAILABLE", "a pinned exact pair is not disclosed",
                                 field="pins")
            if ctx.x("SELECT 1 FROM record_revision WHERE domain_id = ? AND record_id = ? "
                     "AND revision = ?", domain, object_id, obj_revision).fetchone() is None:
                raise PrimsError("GROUP_REF_UNAVAILABLE", "a pinned exact pair is unavailable",
                                 field="pins")

        # Current catalog and group content revalidation (interval/pending/catalog rules fail closed).
        try:
            catalog = catalog_engine.load(ctx.conn, appr_catalog_version)
        except PrimsError:
            raise PrimsError("GROUP_SEMANTIC", "the installed catalog rule is unavailable",
                             path="catalog") from None
        if catalog.version != bindings["catalog_version"] or catalog.digest != appr_catalog_digest:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the catalog binding is invalid", field="catalog")
        rev_row = ctx.x("SELECT payload_canonical, payload_digest FROM proposal_revision "
                        "WHERE proposal_id = ? AND revision = ?",
                        op_proposal_id, op_revision).fetchone()
        if rev_row is None:
            raise PrimsError("APPR_STALE", "the approved proposal revision is missing",
                             field="proposal_revision")
        payload = review._parse_payload(rev_row[0])
        if canonical.digest("prims.proposal.payload/1", payload) != rev_row[1]:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the proposal payload does not match its digest",
                             field="payload")
        if payload.get("request_id") != request_id or payload.get("domain_id") != domain \
                or payload.get("catalog_version") != appr_catalog_version \
                or payload.get("source") != {"source_id": appr_source_id,
                                             "revision": appr_source_revision,
                                             "text_sha256": appr_text_sha}:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the proposal does not bind the approval request",
                             field="proposal")
        group_snapshot = review._payload_group(payload, appr_key)
        computed_digest = review.compute_group_digest(
            group_id=op_group_id, group_key=appr_key, proposal_id=op_proposal_id,
            proposal_revision=op_revision, context_digest=appr_context_digest,
            source=payload["source"], catalog_version=appr_catalog_version, domain_id=domain,
            base=base, group=group_snapshot)
        if computed_digest != appr_group_digest:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the group digest does not bind this content",
                             field="group_digest")
        actor_ids = {a for (a,) in ctx.x("SELECT actor_id FROM actor").fetchall()}
        validated = review.validate_group_content(
            group_snapshot, source_text=bindings["source_text"],
            trusted_context=bindings["trusted_context"], catalog=catalog, domain_id=domain,
            candidate_types=bindings["candidate_types"], actor_ids=actor_ids)
        if validated["pins"] != pin_list:
            raise PrimsError("APPR_DIGEST_MISMATCH", "the base is not the pin derivation of the content",
                             field="base")
        _check_review_grant(ctx, appr_approved_by, domain)

        # Effects: records and relations, mapped through the group's temp ids.
        records_out: list[dict] = []
        relations_out: list[dict] = []
        temp_to_record: dict[str, str] = {}
        source_id = bindings["source_id"]
        source_revision = bindings["source_revision"]
        record_receipt_links = []
        relation_receipt_links = []
        for rec in validated["records"]:
            record_id = new_id("rec")
            temp_to_record[rec["temp_id"]] = record_id
            object_type = rec["object_type"]
            revision_id = new_id("rrev")
            ctx.x("INSERT INTO record (record_id, domain_id, kind, type_key, current_revision, created_seq) "
                  "VALUES (?, ?, ?, ?, 1, ?)", record_id, domain, object_type.kind, object_type.key,
                  ctx.seq)
            ctx.x(
                "INSERT INTO record_revision (record_id, revision, domain_id, revision_id, type_key, "
                "type_version, validated_catalog_version, label, attributes, unknowns, revision_kind, "
                "record_status, base_revision, reason, actor_id, actor_unknown_reason, origin, operation_pk, "
                "recorded_utc, created_seq) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?, ?, 'initial', 'admitted', "
                "NULL, NULL, NULL, ?, 'admission', ?, ?, ?)",
                record_id, domain, revision_id, object_type.key, object_type.type_version,
                appr_catalog_version, rec["label"], canonical.canonical_text(rec["attributes"]),
                canonical.canonical_text(rec["unknowns"]), _ACTOR_UNKNOWN_REASON, ctx.operation_pk,
                ctx.now_s, ctx.seq)
            evidence_ids = {}
            for path, ev in rec["field_evidence"].items():
                evidence_ids[path] = _insert_field_evidence(
                    ctx, domain=domain, target_kind="record", record_id=record_id,
                    record_revision=1, relation_id=None, relation_revision=None, path=path, ev=ev,
                    source_id=source_id, source_revision=source_revision)
            for name, value in sorted(rec["actor_slots"].items()):
                path = f"attributes.{name}"
                unknown = values.is_unknown(value)
                ctx.x(
                    "INSERT INTO actor_slot (record_id, record_revision, path, domain_id, actor_id, "
                    "unknown_reason, evidence_id, operation_pk, created_seq) VALUES (?, 1, ?, ?, ?, ?, ?, ?, ?)",
                    record_id, path, domain, None if unknown else value["actor_id"],
                    value["reason"] if unknown else None, evidence_ids.get(path),
                    ctx.operation_pk, ctx.seq)
            _insert_operation_anchor(ctx, domain=domain, target_kind="record", record_id=record_id,
                                     record_revision=1, relation_id=None, relation_revision=None,
                                     source_id=source_id, source_revision=source_revision,
                                     anchor=rec["anchor"])
            ctx.marker(domain, "record", record_id, 1)
            if ctx.x("SELECT revision FROM record_revision WHERE record_id = ? AND revision = 1",
                     record_id).fetchone() is None:
                raise PrimsError("ADM_RECEIPT_INTEGRITY", "an admitted record revision is missing",
                                 field="records")
            records_out.append({"temp_id": rec["temp_id"], "record_id": record_id, "revision": 1})
            record_receipt_links.append((record_id, 1))

        for rel in validated["relations"]:
            relation_id = new_id("rel")
            rel_type = rel["rel_type"]
            rel_row = ctx.x(
                "SELECT rel_version FROM catalog_relation_type WHERE catalog_version = ? AND rel_type = ?",
                appr_catalog_version, rel_type).fetchone()
            if rel_row is None:
                raise PrimsError("GROUP_SEMANTIC", "the relation catalog rule is unavailable",
                                 path="rel_type")
            subject_id, subject_revision = _resolve_endpoint(rel["subject"], temp_to_record)
            object_id, object_revision = _resolve_endpoint(rel["object"], temp_to_record)
            ctx.x("INSERT INTO relation (relation_id, domain_id, rel_type, current_revision, created_seq) "
                  "VALUES (?, ?, ?, 1, ?)", relation_id, domain, rel_type, ctx.seq)
            ctx.x(
                "INSERT INTO relation_revision (relation_id, revision, domain_id, rel_type, rel_version, "
                "validated_catalog_version, subject_record_id, subject_mode, subject_revision, "
                "object_record_id, object_mode, object_revision, qualifiers, evidence_status, intent, "
                "relation_status, base_revision, reason, origin, operation_pk, recorded_utc, created_seq) "
                "VALUES (?, 1, ?, ?, ?, ?, ?, 'pinned', ?, ?, 'pinned', ?, ?, ?, ?, 'admitted', NULL, NULL, "
                "'admission', ?, ?, ?)",
                relation_id, domain, rel_type, rel_row[0], appr_catalog_version, subject_id,
                subject_revision, object_id, object_revision,
                canonical.canonical_text(rel["qualifiers"]), rel["evidence_status"], rel["intent"],
                ctx.operation_pk, ctx.now_s, ctx.seq)
            for path, ev in rel["field_evidence"].items():
                _insert_field_evidence(
                    ctx, domain=domain, target_kind="relation", record_id=None, record_revision=None,
                    relation_id=relation_id, relation_revision=1, path=path, ev=ev,
                    source_id=source_id, source_revision=source_revision)
            _insert_operation_anchor(ctx, domain=domain, target_kind="relation", record_id=None,
                                     record_revision=None, relation_id=relation_id, relation_revision=1,
                                     source_id=source_id, source_revision=source_revision,
                                     anchor=rel["anchor"])
            if ctx.x("SELECT rel_type FROM relation_revision WHERE relation_id = ? AND revision = 1 "
                     "AND operation_pk = ?", relation_id, ctx.operation_pk).fetchone() is None:
                raise PrimsError("ADM_RECEIPT_INTEGRITY", "an admitted relation revision is missing",
                                 field="relations")
            relations_out.append({"relation_id": relation_id, "rel_type": rel_type})
            relation_receipt_links.append((relation_id, 1))

        ctx.x("INSERT INTO group_admission VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
              op_group_id, domain, approval_id, ctx.operation_pk, op_revision, appr_generation,
              appr_approved_by, ctx.seq, ctx.seq)
        updated = ctx.x(
            "UPDATE approval SET approval_status = 'consumed', consumed_by_operation_pk = ?, "
            "status_seq = ? WHERE approval_id = ? AND approval_status = 'active'",
            ctx.operation_pk, ctx.seq, approval_id)
        if updated.rowcount != 1:
            raise PrimsError("APPR_STALE", "the approval could not be consumed", field="approval_id")

        source_links, unanchored = receipts.receipt_evidence_lists(
            ctx.conn, operation_pk=ctx.operation_pk, records=record_receipt_links,
            relations=relation_receipt_links)
        return {
            "proposal": {"proposal_id": op_proposal_id, "revision": op_revision,
                         "review_generation": appr_generation, "group_id": op_group_id,
                         "group_key": appr_key, "approval_id": approval_id},
            "context_digest": appr_context_digest,
            "authority_binding_digest": appr_authority_digest,
            "records": records_out,
            "relations": relations_out,
            "source_links": source_links,
            "unanchored_evidence": unanchored,
        }

    result = run_operation(store, spec, body)
    return {"receipt": result.receipt, "replayed": result.replayed}


def _resolve_endpoint(endpoint: dict, temp_to_record: dict) -> tuple[str, int]:
    if endpoint["mode"] == "temp":
        return temp_to_record[endpoint["temp_id"]], 1
    if endpoint["mode"] == "pinned":
        return endpoint["object_id"], endpoint["revision"]
    raise PrimsError("GROUP_SEMANTIC", "an unsupported endpoint mode is present", path="group")


def _unreachable_body(ctx: TxnContext) -> dict:
    raise PrimsError("ADM_OPERATION_CONFLICT", "the admission operation state changed")


def _insert_field_evidence(ctx: TxnContext, *, domain: str, target_kind: str, record_id,
                           record_revision, relation_id, relation_revision, path: str, ev: dict,
                           source_id: str, source_revision: int) -> str:
    evidence_id = new_id("evd")
    anchor = ev.get("anchor")
    if anchor is not None:
        parsed = parse_anchor(anchor, path, code="GROUP_ANCHOR")
        start, end, quote = parsed.start, parsed.end, parsed.quote
        digest = anchor_digest(start, end, quote)
    else:
        start = end = quote = digest = None
    context_ref = ev.get("context_ref")
    if context_ref is not None:
        context_name = context_ref["context_ref"]
        context_value = canonical.canonical_text(context_ref["value"])
    else:
        context_name = context_value = None
    ctx.x(
        "INSERT INTO field_evidence (evidence_id, domain_id, target_kind, record_id, record_revision, "
        "relation_id, relation_revision, path, evidence_origin, source_id, source_revision, basis, "
        "anchor_start, anchor_end, anchor_quote, anchor_digest, context_ref, context_value, derivation, "
        "reason, certainty, epistemic_status, operation_pk, created_seq) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'proposal', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        evidence_id, domain, target_kind, record_id, record_revision, relation_id, relation_revision,
        path, source_id, source_revision, ev.get("basis"), start, end, quote, digest, context_name,
        context_value, ev.get("derivation"), ev.get("reason"), ev["certainty"],
        ev["epistemic_status"], ctx.operation_pk, ctx.seq)
    return evidence_id


def _insert_operation_anchor(ctx: TxnContext, *, domain: str, target_kind: str, record_id,
                             record_revision, relation_id, relation_revision, source_id: str,
                             source_revision: int, anchor: dict) -> None:
    parsed = parse_anchor(anchor, "anchor", code="GROUP_ANCHOR")
    digest = anchor_digest(parsed.start, parsed.end, parsed.quote)
    ctx.x(
        "INSERT INTO operation_anchor (anchor_row_id, domain_id, target_kind, record_id, record_revision, "
        "relation_id, relation_revision, source_id, source_revision, anchor_start, anchor_end, "
        "anchor_quote, anchor_digest, operation_pk, created_seq) "
        "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        new_id("anc"), domain, target_kind, record_id, record_revision, relation_id, relation_revision,
        source_id, source_revision, parsed.start, parsed.end, parsed.quote, digest,
        ctx.operation_pk, ctx.seq)
