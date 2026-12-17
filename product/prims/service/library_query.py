"""Read-only scientific library queries over an open facade.store (WP01 /7).

This is a separate candidate read port; it is not a public facade contract yet
and creates no tables, indexes or mutation paths.  Every call uses one fresh
authorized read transaction.  Pagination is bounded and keyset-based; a final
page exhausts only the requested authorized range at read time.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from prims.catalog import engine as catalog_engine
from prims.core import canonical, pins
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_key
from prims.core.text import anchor_digest
from prims.service import review as review_service
from prims.service import receipts as receipt_service
from prims.service.records import _authorized_read
from prims.store import authority as auth
from prims.store import operations as store_operations
from prims.store.lifecycle import Store

DEFAULT_LIMIT = 50
MAX_LIMIT = 200


@dataclass(frozen=True, slots=True)
class LibraryCoverage:
    complete: bool
    has_more: bool
    truncated: bool
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class RecordCursor:
    created_seq: int
    record_id: str
    method: str | None = None
    actor: str | None = None
    domain_id: str | None = None
    type_key: str | None = None


@dataclass(frozen=True, slots=True)
class RelationCursor:
    created_seq: int
    relation_id: str
    method: str | None = None
    actor: str | None = None
    domain_id: str | None = None
    record_id: str | None = None
    direction: str | None = None


@dataclass(frozen=True, slots=True)
class SourceCursor:
    target_id: str
    target_revision: int
    method: str | None = None
    actor: str | None = None
    domain_id: str | None = None
    source_id: str | None = None
    source_revision: int | None = None


@dataclass(frozen=True, slots=True)
class AdmissionCursor:
    created_seq: int
    receipt_id: str
    method: str | None = None
    actor: str | None = None
    domain_id: str | None = None
    group_id: str | None = None


@dataclass(frozen=True, slots=True)
class RevisionCursor:
    revision: int
    method: str | None = None
    actor: str | None = None
    domain_id: str | None = None
    record_id: str | None = None


@dataclass(frozen=True, slots=True)
class TypeCursor:
    type_key: str
    method: str | None = None
    actor: str | None = None
    domain_id: str | None = None


@dataclass(frozen=True, slots=True)
class LibraryEvidence:
    path: str
    source_id: str
    source_revision: int
    basis: str | None
    anchor_start: int | None
    anchor_end: int | None
    anchor_quote: str | None
    anchor_digest: str | None
    context_ref: str | None
    context_value: Any
    certainty: str | None
    epistemic_status: str | None
    derivation: str | None
    reason: str | None
    evidence_origin: str | None


@dataclass(frozen=True, slots=True)
class LibraryOperationAnchor:
    path: str
    source_id: str
    source_revision: int
    anchor_start: int
    anchor_end: int
    anchor_quote: str
    anchor_digest: str


@dataclass(frozen=True, slots=True)
class LibrarySourceRevisionRef:
    source_id: str
    source_revision: int
    latest_source_revision: int
    is_latest_source_revision: bool


@dataclass(frozen=True, slots=True)
class LibraryRelatedObject:
    record_id: str
    mode: str
    revision: int | None
    resolved_revision: int | None
    current_revision: int | None
    is_current: bool | None
    label: str | None
    type_key: str | None
    kind: str | None
    available: bool


@dataclass(frozen=True, slots=True)
class LibraryRelation:
    relation_id: str
    rel_type: str
    rel_version: int
    catalog_version: str
    current_revision: int
    revision: int
    is_current: bool
    direction: str | None
    subject: LibraryRelatedObject
    object: LibraryRelatedObject
    qualifiers: dict[str, Any]
    evidence_status: str
    intent: str | None
    relation_status: str
    origin: str
    recorded_utc: str
    created_seq: int
    evidence: tuple[LibraryEvidence, ...]
    operation_anchors: tuple[LibraryOperationAnchor, ...]


@dataclass(frozen=True, slots=True)
class LibraryRecordType:
    type_key: str
    kind: str
    type_version: int | None
    catalog_defined: bool
    active_catalog_type: bool
    observed_current_records: bool


@dataclass(frozen=True, slots=True)
class LibraryRecordSummary:
    record_id: str
    kind: str
    type_key: str
    type_version: int
    catalog_version: str
    label: str
    current_revision: int
    revision_kind: str
    record_status: str
    origin: str
    recorded_utc: str
    created_seq: int
    attributes: dict[str, Any]
    unknowns: tuple[Any, ...]


@dataclass(frozen=True, slots=True)
class LibraryRecordRevision:
    record_id: str
    revision_id: str
    revision: int
    current_revision: int
    is_current: bool
    kind: str
    type_key: str
    type_version: int
    catalog_version: str
    label: str
    attributes: dict[str, Any]
    unknowns: tuple[Any, ...]
    revision_kind: str
    record_status: str
    base_revision: int | None
    reason: str | None
    origin: str
    recorded_utc: str
    source_references: tuple[LibrarySourceRevisionRef, ...]


@dataclass(frozen=True, slots=True)
class LibrarySourceRecord:
    record_id: str
    record_revision: int
    current_revision: int | None
    is_current: bool | None
    kind: str | None
    type_key: str | None
    label: str | None
    record_status: str | None
    revision_kind: str | None
    origin: str | None
    recorded_utc: str | None
    attributes: dict[str, Any] | None
    unknowns: tuple[Any, ...] | None
    available: bool
    evidence: tuple[LibraryEvidence, ...]
    operation_anchors: tuple[LibraryOperationAnchor, ...]


@dataclass(frozen=True, slots=True)
class LibraryAdmissionRecordLink:
    record_id: str
    revision: int
    temp_id: str | None


@dataclass(frozen=True, slots=True)
class LibraryAdmissionRelationLink:
    relation_id: str
    rel_type: str


@dataclass(frozen=True, slots=True)
class LibraryAdmissionSourceLink:
    target_kind: str
    target_id: str
    path: str
    anchor_digest: str


@dataclass(frozen=True, slots=True)
class LibraryAdmissionUnanchored:
    target_kind: str
    target_id: str
    path: str
    basis: str
    reason: str


@dataclass(frozen=True, slots=True)
class LibraryAdmission:
    receipt_id: str
    receipt_kind: str
    receipt_schema: str
    receipt_digest: str
    operation_id: str
    commit_seq: int
    created_seq: int
    committed_at: str | None
    actor_id: str
    domain_id: str
    proposal_id: str
    proposal_revision: int
    group_id: str
    group_key: str
    review_generation: int
    approval_id: str
    records: tuple[LibraryAdmissionRecordLink, ...]
    relations: tuple[LibraryAdmissionRelationLink, ...]
    source_links: tuple[LibraryAdmissionSourceLink, ...]
    unanchored_evidence: tuple[LibraryAdmissionUnanchored, ...]


@dataclass(frozen=True, slots=True)
class RecordPage:
    items: tuple[LibraryRecordSummary, ...]
    next_cursor: RecordCursor | None
    coverage: LibraryCoverage


@dataclass(frozen=True, slots=True)
class RelationPage:
    record_id: str
    items: tuple[LibraryRelation, ...]
    next_cursor: RelationCursor | None
    coverage: LibraryCoverage


@dataclass(frozen=True, slots=True)
class AdmissionPage:
    items: tuple[LibraryAdmission, ...]
    next_cursor: AdmissionCursor | None
    coverage: LibraryCoverage


@dataclass(frozen=True, slots=True)
class RecordRevisionPage:
    record_id: str
    current_revision: int
    items: tuple[LibraryRecordRevision, ...]
    next_cursor: RevisionCursor | None
    coverage: LibraryCoverage


@dataclass(frozen=True, slots=True)
class TypePage:
    catalog_version: str | None
    items: tuple[LibraryRecordType, ...]
    next_cursor: TypeCursor | None
    coverage: LibraryCoverage


@dataclass(frozen=True, slots=True)
class SourceRecordPage:
    source_id: str
    source_revision: int
    source_latest_revision: int
    source_is_current: bool
    items: tuple[LibrarySourceRecord, ...]
    next_cursor: SourceCursor | None
    coverage: LibraryCoverage


@dataclass(frozen=True, slots=True)
class SourceRelationPage:
    source_id: str
    source_revision: int
    source_latest_revision: int
    source_is_current: bool
    items: tuple[LibraryRelation, ...]
    next_cursor: SourceCursor | None
    coverage: LibraryCoverage


def _limit(value: Any, *, field: str = "limit") -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not 1 <= value <= MAX_LIMIT:
        raise PrimsError("QRY_INVALID", "limit is outside the page bounds",
                         field=field, limit=MAX_LIMIT)
    return value


def _int(value: Any, field: str, minimum: int = 0) -> int:
    if isinstance(value, bool) or not isinstance(value, int) \
            or not minimum <= value <= (1 << 63) - 1:
        raise PrimsError("QRY_INVALID", "invalid integer parameter", field=field)
    return value


def _require_cursor(cursor: Any, cls: type, fields: tuple[str, ...]) -> None:
    if cursor is None:
        return
    if not isinstance(cursor, cls) or any(not hasattr(cursor, f) for f in fields):
        raise PrimsError("QRY_INVALID", "invalid continuation cursor", field="after")


def _bind_cursor(cursor: Any, *, method: str, actor: str, domain_id: str,
                 **filters: Any) -> None:
    """Reject a cursor that was not produced for this query and authorized scope."""
    if cursor is None:
        return
    expected = {"method": method, "actor": actor, "domain_id": domain_id, **filters}
    for field, expected_value in expected.items():
        actual = getattr(cursor, field, None)
        if type(actual) is not type(expected_value) or actual != expected_value:
            raise PrimsError(
                "QRY_INVALID",
                "continuation cursor is not bound to this query and authorized scope",
                field="after")


def _coverage(has_more: bool, *, complete: bool | None = None,
              reason: str | None = None) -> LibraryCoverage:
    if complete is None:
        complete = not has_more
    if reason is None:
        reason = "page_limited" if has_more else None
    return LibraryCoverage(complete=complete, has_more=has_more,
                           truncated=has_more, reason=reason)


def _pair_clause(id_col: str, rev_col: str, pairs: list[tuple[str, int]]) -> tuple[str, list]:
    clauses = []
    params: list = []
    for ident, revision in pairs:
        clauses.append(f"({id_col} = ? AND {rev_col} = ?)")
        params.extend([ident, revision])
    return "(" + " OR ".join(clauses) + ")", params


def _decode_record_values(attrs_text: str, unknowns_text: str,
                          slots: list[tuple[str, str | None, str | None]]) -> tuple[dict, tuple]:
    attributes = canonical.strict_loads(attrs_text.encode("utf-8"),
                                        catalog_engine.CATALOG_LIMITS)
    unknowns = canonical.strict_loads(unknowns_text.encode("utf-8"),
                                      catalog_engine.CATALOG_LIMITS)
    for path, actor_id, unknown_reason in slots:
        name = path[len("attributes."):]
        attributes[name] = ({"actor_id": actor_id} if actor_id
                            else {"unknown": True, "reason": unknown_reason})
    return attributes, tuple(unknowns)


def _actor_slots(conn, pairs: list[tuple[str, int]]) -> dict:
    if not pairs:
        return {}
    clause, params = _pair_clause("record_id", "record_revision", pairs)
    rows = conn.execute(
        "SELECT record_id, record_revision, path, actor_id, unknown_reason "
        f"FROM actor_slot WHERE {clause}", params).fetchall()
    result: dict = {}
    for record_id, revision, path, actor_id, unknown_reason in rows:
        result.setdefault((record_id, revision), []).append(
            (path, actor_id, unknown_reason))
    return result


def _evidence_for_pairs(conn, domain_id: str, target_kind: str,
                        pairs: list[tuple[str, int]], *,
                        source_id: str | None = None,
                        source_revision: int | None = None) -> tuple[dict, dict]:
    evidence: dict = {}
    anchors: dict = {}
    if not pairs:
        return evidence, anchors
    id_col = "record_id" if target_kind == "record" else "relation_id"
    rev_col = "record_revision" if target_kind == "record" else "relation_revision"
    clause, params = _pair_clause(id_col, rev_col, pairs)
    source_clause = ""
    source_params: list = []
    if source_id is not None:
        source_clause = " AND f.source_id = ? AND f.source_revision = ?"
        source_params = [source_id, source_revision]
    rows = conn.execute(
        "SELECT f." + id_col + ", f." + rev_col + ", f.path, f.source_id, "
        "f.source_revision, f.basis, f.anchor_start, f.anchor_end, f.anchor_quote, "
        "f.anchor_digest, f.context_ref, f.context_value, f.certainty, "
        "f.epistemic_status, f.derivation, f.reason, f.evidence_origin "
        "FROM field_evidence f "
        f"WHERE f.domain_id = ? AND f.target_kind = ? AND {clause}"
        + source_clause +
        " ORDER BY f.path, f.source_id, f.source_revision, f.evidence_id",
        [domain_id, target_kind, *params, *source_params]).fetchall()
    for (target_id, target_revision, path, source, source_rev, basis, a_start,
         a_end, a_quote, a_digest, context_ref, context_value, certainty,
         epistemic, derivation, reason, evidence_origin) in rows:
        context = None
        if context_value is not None:
            context = canonical.strict_loads(
                context_value.encode("utf-8"), catalog_engine.CATALOG_LIMITS)
        evidence.setdefault((target_id, target_revision), []).append(LibraryEvidence(
            path=path, source_id=source, source_revision=source_rev,
            basis=basis, anchor_start=a_start, anchor_end=a_end,
            anchor_quote=a_quote, anchor_digest=a_digest,
            context_ref=context_ref, context_value=context,
            certainty=certainty, epistemic_status=epistemic,
            derivation=derivation, reason=reason, evidence_origin=evidence_origin))
    anchor_clause, anchor_params = _pair_clause(id_col, rev_col, pairs)
    anchor_source = ""
    anchor_source_params: list = []
    if source_id is not None:
        anchor_source = " AND a.source_id = ? AND a.source_revision = ?"
        anchor_source_params = [source_id, source_revision]
    anchor_rows = conn.execute(
        "SELECT a." + id_col + ", a." + rev_col + ", a.source_id, a.source_revision, "
        "a.anchor_start, a.anchor_end, a.anchor_quote, a.anchor_digest "
        "FROM operation_anchor a "
        f"WHERE a.domain_id = ? AND a.target_kind = ? AND {anchor_clause}"
        + anchor_source +
        " ORDER BY a.anchor_start, a.anchor_end, a.anchor_row_id",
        [domain_id, target_kind, *anchor_params, *anchor_source_params]).fetchall()
    path = "$operation" if target_kind == "record" else "$assertion"
    for (target_id, target_revision, source, source_rev, a_start, a_end,
         a_quote, a_digest) in anchor_rows:
        anchors.setdefault((target_id, target_revision), []).append(
            LibraryOperationAnchor(
                path=path, source_id=source, source_revision=source_rev,
                anchor_start=a_start, anchor_end=a_end,
                anchor_quote=a_quote, anchor_digest=a_digest))
    return ({k: tuple(v) for k, v in evidence.items()},
            {k: tuple(v) for k, v in anchors.items()})


def _related_objects(conn, domain_id: str,
                     refs: list[tuple[str, str, int | None]]) -> list[LibraryRelatedObject]:
    if not refs:
        return []
    ids = sorted({ident for ident, _mode, _rev in refs})
    placeholders = ",".join("?" for _ in ids)
    heads = {row[0]: row[1:] for row in conn.execute(
        f"SELECT record_id, current_revision, kind, type_key FROM record "
        f"WHERE domain_id = ? AND record_id IN ({placeholders})",
        [domain_id, *ids]).fetchall()}
    resolved = []
    for ident, mode, revision in refs:
        head = heads.get(ident)
        current = head[0] if head else None
        rev = revision if revision is not None else current
        resolved.append((ident, mode, revision, current, rev, head))
    pairs = sorted({(ident, rev) for ident, _m, _r, _c, rev, _h in resolved
                    if isinstance(rev, int)})
    revisions = {}
    if pairs:
        clause, params = _pair_clause("record_id", "revision", pairs)
        for row in conn.execute(
                "SELECT record_id, revision, label, type_key "
                f"FROM record_revision WHERE domain_id = ? AND {clause}",
                [domain_id, *params]).fetchall():
            revisions[(row[0], row[1])] = row[2:]
    result = []
    for ident, mode, revision, current, rev, head in resolved:
        meta = revisions.get((ident, rev)) if isinstance(rev, int) else None
        available = meta is not None
        result.append(LibraryRelatedObject(
            record_id=ident, mode=mode, revision=revision,
            resolved_revision=rev, current_revision=current,
            is_current=(rev == current) if available and current is not None else None,
            label=meta[0] if meta else None,
            type_key=meta[1] if meta else (head[2] if head else None),
            kind=head[1] if head else None,
            available=available))
    return result


def _relation_rows(conn, domain_id: str, pairs: list[tuple[str, int]]) -> dict:
    if not pairs:
        return {}
    clause, params = _pair_clause("r.relation_id", "rv.revision", pairs)
    rows = conn.execute(
        "SELECT r.relation_id, r.current_revision, r.created_seq, rv.revision, "
        "rv.rel_type, rv.rel_version, rv.validated_catalog_version, "
        "rv.subject_record_id, rv.subject_mode, rv.subject_revision, "
        "rv.object_record_id, rv.object_mode, rv.object_revision, rv.qualifiers, "
        "rv.evidence_status, rv.intent, rv.relation_status, rv.origin, rv.recorded_utc "
        "FROM relation r JOIN relation_revision rv "
        "ON rv.relation_id = r.relation_id AND rv.domain_id = r.domain_id "
        f"WHERE r.domain_id = ? AND {clause}", [domain_id, *params]).fetchall()
    return {(row[0], row[3]): row for row in rows}


def _build_relations(conn, domain_id: str, rows: list[tuple], *,
                     direction_record_id: str | None = None,
                     evidence_override: tuple[dict, dict] | None = None) -> list[LibraryRelation]:
    if not rows:
        return []
    pairs = [(row[0], row[3]) for row in rows]
    refs = []
    for row in rows:
        refs.append((row[7], row[8], row[9]))
        refs.append((row[10], row[11], row[12]))
    related = _related_objects(conn, domain_id, refs)
    if evidence_override is not None:
        evidence_map, anchors_map = evidence_override
    else:
        evidence_map, anchors_map = _evidence_for_pairs(
            conn, domain_id, "relation", pairs)
    result = []
    for index, row in enumerate(rows):
        (relation_id, current_revision, created_seq, revision, rel_type, rel_version,
         catalog_version, subject_id, subject_mode, subject_revision, object_id,
         object_mode, object_revision, qualifiers_text, evidence_status, intent,
         relation_status, origin, recorded_utc) = row
        subject = related[index * 2]
        obj = related[index * 2 + 1]
        direction = None
        if direction_record_id is not None:
            if subject.record_id == direction_record_id \
                    and obj.record_id == direction_record_id:
                direction = "self"
            elif subject.record_id == direction_record_id:
                direction = "outgoing"
            else:
                direction = "incoming"
        result.append(LibraryRelation(
            relation_id=relation_id, rel_type=rel_type, rel_version=rel_version,
            catalog_version=catalog_version, current_revision=current_revision,
            revision=revision, is_current=revision == current_revision,
            direction=direction, subject=subject, object=obj,
            qualifiers=canonical.strict_loads(
                qualifiers_text.encode("utf-8"), catalog_engine.CATALOG_LIMITS),
            evidence_status=evidence_status, intent=intent,
            relation_status=relation_status, origin=origin,
            recorded_utc=recorded_utc, created_seq=created_seq,
            evidence=evidence_map.get((relation_id, revision), ()),
            operation_anchors=anchors_map.get((relation_id, revision), ())))
    return result


def _record_summary(conn, domain_id: str, row: tuple, slots: dict) -> LibraryRecordSummary:
    (record_id, kind, type_key, current_revision, created_seq, revision_kind,
     record_status, label, recorded_utc, origin, type_version, catalog_version,
     attrs_text, unknowns_text) = row
    attributes, unknowns = _decode_record_values(
        attrs_text, unknowns_text, slots.get((record_id, current_revision), []))
    return LibraryRecordSummary(
        record_id=record_id, kind=kind, type_key=type_key,
        type_version=type_version, catalog_version=catalog_version, label=label,
        current_revision=current_revision, revision_kind=revision_kind,
        record_status=record_status, origin=origin, recorded_utc=recorded_utc,
        created_seq=created_seq, attributes=attributes, unknowns=unknowns)


def _source_revision_info(conn, domain_id: str, source_id: str,
                          source_revision: int) -> tuple[int, bool]:
    latest_row = conn.execute(
        "SELECT max(revision) FROM source_capture WHERE domain_id = ? AND source_id = ?",
        (domain_id, source_id)).fetchone()
    exact = conn.execute(
        "SELECT 1 FROM source_capture WHERE domain_id = ? AND source_id = ? AND revision = ?",
        (domain_id, source_id, source_revision)).fetchone()
    if latest_row is None or latest_row[0] is None or exact is None:
        raise auth.deny()
    latest = latest_row[0]
    return latest, source_revision == latest


def _source_evidence_refs(conn, domain_id: str,
                          pairs: list[tuple[str, int]]) -> dict:
    if not pairs:
        return {}
    evidence_map, anchors_map = _evidence_for_pairs(
        conn, domain_id, "record", pairs)
    sources: dict = {}
    for pair in pairs:
        values = set()
        for item in evidence_map.get(pair, ()):
            values.add((item.source_id, item.source_revision))
        for item in anchors_map.get(pair, ()):
            values.add((item.source_id, item.source_revision))
        sources[pair] = values
    all_ids = sorted({sid for values in sources.values() for sid, _rev in values})
    latest = {}
    if all_ids:
        placeholders = ",".join("?" for _ in all_ids)
        for row in conn.execute(
                f"SELECT source_id, max(revision) FROM source_capture "
                f"WHERE domain_id = ? AND source_id IN ({placeholders}) GROUP BY source_id",
                [domain_id, *all_ids]).fetchall():
            latest[row[0]] = row[1]
    result = {}
    for pair, values in sources.items():
        result[pair] = tuple(sorted(
            (LibrarySourceRevisionRef(
                source_id=sid, source_revision=rev,
                latest_source_revision=latest.get(sid, rev),
                is_latest_source_revision=(latest.get(sid, rev) == rev))
             for sid, rev in values), key=lambda ref: (ref.source_id, ref.source_revision)))
    return result


def _receipt_bad() -> PrimsError:
    return PrimsError("ADM_RECEIPT_INTEGRITY",
                      "the stored admission receipt cannot be verified")


def _verify_admission_binding(conn, *, domain_id: str, operation_pk: str,
                              receipt: dict) -> tuple:
    proposal = receipt["proposal"]
    admission = conn.execute(
        "SELECT domain_id, group_id, approval_id, operation_pk, proposal_revision, "
        "review_generation, commit_seq FROM group_admission WHERE operation_pk = ?",
        (operation_pk,)).fetchone()
    expected_admission = (domain_id, proposal["group_id"], proposal["approval_id"],
                          operation_pk, proposal["revision"],
                          proposal["review_generation"], receipt["commit_seq"])
    if admission != expected_admission:
        raise _receipt_bad()
    approval = conn.execute(
        "SELECT domain_id, proposal_id, proposal_revision, review_generation, "
        "group_id, group_key, group_digest, context_digest, authority_binding_digest, "
        "approval_status, consumed_by_operation_pk, request_id, source_id, source_revision, "
        "text_sha256, catalog_version, catalog_digest, base_canonical "
        "FROM approval WHERE approval_id = ?",
        (proposal["approval_id"],)).fetchone()
    expected_approval = (
        domain_id, proposal["proposal_id"], proposal["revision"],
        proposal["review_generation"], proposal["group_id"], proposal["group_key"],
        receipt["group_digest"], receipt["context_digest"],
        receipt["authority_binding_digest"], "consumed", operation_pk)
    if approval is None or approval[:11] != expected_approval:
        raise _receipt_bad()
    return approval


def _approved_group_operations(conn, *, domain_id: str, receipt: dict,
                               approval: tuple) -> dict:
    (_, proposal_id, revision, _, group_id, group_key, group_digest,
     context_digest, _authority_digest, _status, _consumed, request_id,
     source_id, source_revision, text_sha256, catalog_version,
     _catalog_digest, base_text) = approval
    group_row = conn.execute(
        "SELECT domain_id, proposal_id, request_id, group_key FROM proposal_group "
        "WHERE group_id = ?", (group_id,)).fetchone()
    if group_row != (domain_id, proposal_id, request_id, group_key):
        raise _receipt_bad()
    revision_row = conn.execute(
        "SELECT payload_canonical, payload_digest FROM proposal_revision "
        "WHERE proposal_id = ? AND revision = ?",
        (proposal_id, revision)).fetchone()
    if revision_row is None:
        raise _receipt_bad()
    try:
        payload = review_service._parse_payload(revision_row[0])
    except PrimsError:
        raise _receipt_bad() from None
    if canonical.digest("prims.proposal.payload/1", payload) != revision_row[1]:
        raise _receipt_bad()
    if payload.get("request_id") != request_id \
            or payload.get("domain_id") != domain_id \
            or payload.get("catalog_version") != catalog_version \
            or payload.get("source") != {"source_id": source_id,
                                         "revision": source_revision,
                                         "text_sha256": text_sha256}:
        raise _receipt_bad()
    try:
        group = review_service._payload_group(payload, group_key)
        base = canonical.loads_canonical(
            base_text.encode("utf-8"), review_service._PAYLOAD_LIMITS)
    except PrimsError:
        raise _receipt_bad() from None
    if not isinstance(base, dict):
        raise _receipt_bad()
    group_pins = [(row[0], row[1]) for row in conn.execute(
        "SELECT object_id, object_revision FROM group_pin WHERE group_id = ? "
        "AND proposal_revision = ? ORDER BY object_id, object_revision",
        (group_id, revision)).fetchall()]
    approval_pins = [(row[0], row[1]) for row in conn.execute(
        "SELECT object_id, object_revision FROM approval_pin WHERE approval_id = ? "
        "ORDER BY object_id, object_revision",
        (receipt["proposal"]["approval_id"],)).fetchall()]
    if group_pins != approval_pins \
            or not pins.base_matches_pins(base, group_pins):
        raise _receipt_bad()
    state = conn.execute(
        "SELECT group_digest, base_canonical, validation_status FROM group_state "
        "WHERE group_id = ? AND proposal_revision = ?",
        (group_id, revision)).fetchone()
    if state is None or state[0] != group_digest or state[2] != "valid":
        raise _receipt_bad()
    try:
        state_base = canonical.loads_canonical(
            state[1].encode("utf-8"), review_service._PAYLOAD_LIMITS)
    except PrimsError:
        raise _receipt_bad() from None
    if canonical.canonical_text(state_base) != canonical.canonical_text(base):
        raise _receipt_bad()
    try:
        computed = review_service.compute_group_digest(
            group_id=group_id, group_key=group_key, proposal_id=proposal_id,
            proposal_revision=revision, context_digest=context_digest,
            source=payload["source"], catalog_version=catalog_version,
            domain_id=domain_id, base=base, group=group)
    except (KeyError, TypeError):
        raise _receipt_bad() from None
    if computed != group_digest:
        raise _receipt_bad()
    operations = group.get("operations") if isinstance(group, dict) else None
    if not isinstance(operations, list):
        raise _receipt_bad()
    for operation in operations:
        if not isinstance(operation, dict):
            raise _receipt_bad()
        if operation.get("op") not in ("create_object", "add_relation"):
            raise _receipt_bad()
    return operations


def _creation_signature(operation: dict) -> str:
    payload = {
        "type": operation.get("type"),
        "label": operation.get("label"),
        "attributes": operation.get("attributes"),
        "unknowns": operation.get("unknowns", []),
        "field_evidence": operation.get("field_evidence"),
        "anchor": operation.get("anchor"),
    }
    try:
        return canonical.canonical_text(payload)
    except PrimsError:
        raise _receipt_bad() from None


def _persisted_creation_evidence(conn, *, domain_id: str, target_kind: str,
                                 target_id: str, revision: int, source_id: str,
                                 source_revision: int) -> dict:
    if target_kind == "record":
        where = "record_id = ? AND record_revision = ?"
    else:
        where = "relation_id = ? AND relation_revision = ?"
    rows = conn.execute(
        "SELECT path, evidence_origin, source_id, source_revision, basis, "
        "anchor_start, anchor_end, anchor_quote, anchor_digest, context_ref, "
        "context_value, derivation, reason, certainty, epistemic_status "
        "FROM field_evidence WHERE domain_id = ? AND target_kind = ? AND "
        + where, (domain_id, target_kind, target_id, revision)).fetchall()
    result = {}
    for (path, origin, evidence_source, evidence_revision, basis, start, end,
         quote, digest, context_ref, context_value, derivation, reason,
         certainty, epistemic_status) in rows:
        if not isinstance(path, str) or path in result \
                or origin != "proposal" \
                or evidence_source != source_id \
                or evidence_revision != source_revision \
                or not isinstance(certainty, str) \
                or not isinstance(epistemic_status, str):
            raise _receipt_bad()
        evidence = {"certainty": certainty, "epistemic_status": epistemic_status}
        if basis is not None:
            evidence["basis"] = basis
        if start is not None:
            if end is None or quote is None or digest is None \
                    or digest != anchor_digest(start, end, quote):
                raise _receipt_bad()
            evidence["anchor"] = {"start": start, "end": end, "quote": quote}
        elif end is not None or quote is not None or digest is not None:
            raise _receipt_bad()
        if context_ref is not None:
            if context_value is None or not isinstance(context_ref, str):
                raise _receipt_bad()
            try:
                context_value = canonical.strict_loads(
                    context_value.encode("utf-8"), review_service._PAYLOAD_LIMITS)
            except PrimsError:
                raise _receipt_bad() from None
            evidence["context_ref"] = {"context_ref": context_ref,
                                       "value": context_value}
        elif context_value is not None:
            raise _receipt_bad()
        if derivation is not None:
            evidence["derivation"] = derivation
        if reason is not None:
            evidence["reason"] = reason
        result[path] = evidence
    return result


def _persisted_creation_anchor(conn, *, domain_id: str, target_kind: str,
                               target_id: str, revision: int, operation_pk: str,
                               source_id: str, source_revision: int) -> dict:
    if target_kind == "record":
        where = "record_id = ? AND record_revision = ?"
    else:
        where = "relation_id = ? AND relation_revision = ?"
    rows = conn.execute(
        "SELECT source_id, source_revision, anchor_start, anchor_end, "
        "anchor_quote, anchor_digest FROM operation_anchor "
        "WHERE domain_id = ? AND target_kind = ? AND " + where
        + " AND operation_pk = ?",
        (domain_id, target_kind, target_id, revision, operation_pk)).fetchall()
    if len(rows) != 1:
        raise _receipt_bad()
    evidence_source, evidence_revision, start, end, quote, digest = rows[0]
    if evidence_source != source_id or evidence_revision != source_revision \
            or digest != anchor_digest(start, end, quote):
        raise _receipt_bad()
    return {"start": start, "end": end, "quote": quote}


def _record_creation_signature(conn, record_id: str, facts: tuple,
                               approval: tuple, operation_pk: str) -> str:
    type_key, label, attrs_text, unknowns_text = facts
    try:
        attrs = canonical.strict_loads(
            attrs_text.encode("utf-8"), catalog_engine.CATALOG_LIMITS)
        unknowns = canonical.strict_loads(
            unknowns_text.encode("utf-8"), catalog_engine.CATALOG_LIMITS)
    except PrimsError:
        raise _receipt_bad() from None
    if not isinstance(attrs, dict) or not isinstance(unknowns, list):
        raise _receipt_bad()
    attrs = dict(attrs)
    for path, actor_id, unknown_reason in conn.execute(
            "SELECT path, actor_id, unknown_reason FROM actor_slot "
            "WHERE record_id = ? AND record_revision = 1", (record_id,)).fetchall():
        if not isinstance(path, str) or not path.startswith("attributes."):
            raise _receipt_bad()
        name = path[len("attributes."):]
        if not name or name in attrs:
            raise _receipt_bad()
        if actor_id is not None:
            if not is_id(actor_id) or unknown_reason is not None:
                raise _receipt_bad()
            attrs[name] = {"actor_id": actor_id}
        else:
            if not isinstance(unknown_reason, str) or not unknown_reason:
                raise _receipt_bad()
            attrs[name] = {"unknown": True, "reason": unknown_reason}
    evidence = _persisted_creation_evidence(
        conn, domain_id=approval[0], target_kind="record", target_id=record_id,
        revision=1, source_id=approval[12], source_revision=approval[13])
    anchor = _persisted_creation_anchor(
        conn, domain_id=approval[0], target_kind="record", target_id=record_id,
        revision=1, operation_pk=operation_pk, source_id=approval[12],
        source_revision=approval[13])
    try:
        return canonical.canonical_text({
            "type": type_key, "label": label, "attributes": attrs,
            "unknowns": unknowns, "field_evidence": evidence, "anchor": anchor})
    except PrimsError:
        raise _receipt_bad() from None


def _relation_creation_facts(conn, relation_id: str, approval: tuple,
                             operation_pk: str) -> dict:
    row = conn.execute(
        "SELECT rel_type, subject_record_id, subject_mode, subject_revision, "
        "object_record_id, object_mode, object_revision, qualifiers "
        "FROM relation_revision WHERE domain_id = ? AND relation_id = ? "
        "AND revision = 1 AND operation_pk = ?",
        (approval[0], relation_id, operation_pk)).fetchone()
    if row is None:
        raise _receipt_bad()
    rel_type, subject_id, subject_mode, subject_revision, object_id, \
        object_mode, object_revision, qualifiers_text = row
    try:
        qualifiers = canonical.strict_loads(
            qualifiers_text.encode("utf-8"), catalog_engine.CATALOG_LIMITS)
    except PrimsError:
        raise _receipt_bad() from None
    if not isinstance(qualifiers, dict):
        raise _receipt_bad()
    evidence = _persisted_creation_evidence(
        conn, domain_id=approval[0], target_kind="relation",
        target_id=relation_id, revision=1, source_id=approval[12],
        source_revision=approval[13])
    anchor = _persisted_creation_anchor(
        conn, domain_id=approval[0], target_kind="relation",
        target_id=relation_id, revision=1, operation_pk=operation_pk,
        source_id=approval[12], source_revision=approval[13])
    try:
        signature = canonical.canonical_text({
            "rel_type": rel_type, "qualifiers": qualifiers,
            "field_evidence": evidence, "anchor": anchor})
    except PrimsError:
        raise _receipt_bad() from None
    return {"signature": signature,
            "subject": (subject_id, subject_mode, subject_revision),
            "object": (object_id, object_mode, object_revision)}


def _relation_ref_matches(ref: dict, endpoint: tuple,
                          allowed_record_ids: set | None) -> bool:
    if not isinstance(ref, dict):
        raise _receipt_bad()
    keys = set(ref)
    if keys == {"temp_id"}:
        temp_id = ref["temp_id"]
        if type(temp_id) is not str or not temp_id:
            raise _receipt_bad()
        record_id, mode, revision = endpoint
        return mode == "pinned" and revision == 1 \
            and record_id in (allowed_record_ids or set())
    if keys == {"existing_id", "expected_revision"}:
        if not is_id(ref["existing_id"]) or type(ref["expected_revision"]) is not int:
            raise _receipt_bad()
        record_id, mode, revision = endpoint
        return mode == "pinned" and record_id == ref["existing_id"] \
            and revision == ref["expected_revision"]
    raise _receipt_bad()


def _verify_record_mapping(conn, records: list, record_facts: dict,
                           group_operations: list, approval: tuple,
                           operation_pk: str, relation_ids: set) -> None:
    create_operations = {}
    relation_operations = []
    for operation in group_operations:
        kind = operation.get("op")
        if kind == "create_object":
            temp_id = operation.get("temp_id")
            if type(temp_id) is not str or not temp_id \
                    or temp_id in create_operations:
                raise _receipt_bad()
            create_operations[temp_id] = operation
        elif kind == "add_relation":
            relation_operations.append(operation)
        else:
            raise _receipt_bad()
    if set(create_operations) != {item["temp_id"] for item in records}:
        raise _receipt_bad()
    if len(relation_operations) != len(relation_ids):
        raise _receipt_bad()
    record_signatures = {
        record_id: _record_creation_signature(
            conn, record_id, facts, approval, operation_pk)
        for record_id, facts in record_facts.items()}
    candidates = {}
    for temp_id, operation in create_operations.items():
        signature = _creation_signature(operation)
        candidates[temp_id] = {
            record_id for record_id, record_signature in record_signatures.items()
            if record_signature == signature}
    relation_id_list = sorted(relation_ids)
    relation_facts = {
        relation_id: _relation_creation_facts(
            conn, relation_id, approval, operation_pk)
        for relation_id in relation_id_list}
    relation_metadata = []
    for operation in relation_operations:
        try:
            content_signature = canonical.canonical_text({
                "rel_type": operation.get("rel_type"),
                "qualifiers": operation.get("qualifiers"),
                "field_evidence": operation.get("field_evidence"),
                "anchor": operation.get("anchor")})
        except PrimsError:
            raise _receipt_bad() from None
        refs = {}
        for end in ("subject", "object"):
            ref = operation.get(end)
            if not isinstance(ref, dict):
                raise _receipt_bad()
            if set(ref) == {"temp_id"}:
                temp_id = ref["temp_id"]
                if type(temp_id) is not str or not temp_id \
                        or temp_id not in create_operations:
                    raise _receipt_bad()
            refs[end] = ref
        relation_metadata.append((operation, content_signature, refs))
    max_steps = len(create_operations) * max(1, len(record_facts)) + 2
    for _step in range(max_steps):
        changed = False
        for temp_id in sorted(candidates):
            allowed = candidates[temp_id]
            if not allowed:
                raise _receipt_bad()
            if len(allowed) == 1:
                record_id = next(iter(allowed))
                for other in sorted(candidates):
                    if other != temp_id and record_id in candidates[other]:
                        candidates[other].discard(record_id)
                        changed = True
                        if not candidates[other]:
                            raise _receipt_bad()
        relation_matches = {}
        row_matches = {relation_id: 0 for relation_id in relation_id_list}
        for index, (operation, content_signature, refs) in enumerate(relation_metadata):
            allowed_subject = (candidates[refs["subject"]["temp_id"]]
                               if set(refs["subject"]) == {"temp_id"} else None)
            allowed_object = (candidates[refs["object"]["temp_id"]]
                              if set(refs["object"]) == {"temp_id"} else None)
            matches = []
            for relation_id in relation_id_list:
                fact = relation_facts[relation_id]
                if fact["signature"] != content_signature:
                    continue
                if not _relation_ref_matches(
                        refs["subject"], fact["subject"], allowed_subject) \
                        or not _relation_ref_matches(
                            refs["object"], fact["object"], allowed_object):
                    continue
                matches.append(relation_id)
            if not matches:
                raise _receipt_bad()
            relation_matches[index] = matches
            for relation_id in matches:
                row_matches[relation_id] += 1
        if any(count == 0 for count in row_matches.values()):
            raise _receipt_bad()
        for index, operation in enumerate(relation_operations):
            matches = relation_matches[index]
            if len(matches) != 1 or row_matches[matches[0]] != 1:
                continue
            fact = relation_facts[matches[0]]
            for end, endpoint in (("subject", fact["subject"]),
                                  ("object", fact["object"])):
                ref = operation[end]
                if set(ref) == {"temp_id"}:
                    temp_id = ref["temp_id"]
                    record_id = endpoint[0]
                    if record_id not in record_facts:
                        raise _receipt_bad()
                    narrowed = candidates[temp_id] & {record_id}
                    if not narrowed:
                        raise _receipt_bad()
                    if narrowed != candidates[temp_id]:
                        candidates[temp_id] = narrowed
                        changed = True
        if not changed:
            break
    else:
        raise _receipt_bad()
    if any(len(allowed) != 1 for allowed in candidates.values()):
        raise _receipt_bad()
    mapping = {temp_id: next(iter(allowed))
               for temp_id, allowed in candidates.items()}
    if len(set(mapping.values())) != len(mapping) \
            or set(mapping.values()) != set(record_facts):
        raise _receipt_bad()
    for item in records:
        if mapping.get(item["temp_id"]) != item["record_id"]:
            raise _receipt_bad()


def _verify_admission_links(conn, *, domain_id: str, operation_pk: str,
                            receipt: dict, approval: tuple) -> None:
    records = receipt.get("records")
    relations = receipt.get("relations")
    source_links = receipt.get("source_links")
    unanchored = receipt.get("unanchored_evidence")
    if not all(isinstance(value, list)
               for value in (records, relations, source_links, unanchored)):
        raise _receipt_bad()

    record_ids: set[str] = set()
    temp_ids: set[str] = set()
    record_facts: dict = {}
    for item in records:
        if type(item) is not dict or set(item) != {"temp_id", "record_id", "revision"}:
            raise _receipt_bad()
        temp_id, record_id, revision = item["temp_id"], item["record_id"], item["revision"]
        if type(temp_id) is not str or not temp_id \
                or type(revision) is not int or revision != 1 \
                or not is_id(record_id) or not record_id.startswith("rec_"):
            raise _receipt_bad()
        if record_id in record_ids or temp_id in temp_ids:
            raise _receipt_bad()
        record_ids.add(record_id)
        temp_ids.add(temp_id)
        row = conn.execute(
            "SELECT r.domain_id, rr.domain_id, rr.operation_pk, rr.type_key, rr.label, "
            "rr.attributes, rr.unknowns FROM record r "
            "JOIN record_revision rr ON rr.record_id = r.record_id AND rr.revision = ? "
            "WHERE r.record_id = ?", (revision, record_id)).fetchone()
        if row is None or row[:3] != (domain_id, domain_id, operation_pk):
            raise _receipt_bad()
        record_facts[record_id] = row[3:]

    relation_ids: set[str] = set()
    for item in relations:
        if type(item) is not dict or set(item) != {"relation_id", "rel_type"}:
            raise _receipt_bad()
        relation_id, rel_type = item["relation_id"], item["rel_type"]
        if not is_id(relation_id) or not relation_id.startswith("rel_") \
                or not is_key(rel_type):
            raise _receipt_bad()
        if relation_id in relation_ids:
            raise _receipt_bad()
        relation_ids.add(relation_id)
        row = conn.execute(
            "SELECT r.domain_id, rr.domain_id, rr.operation_pk, rr.rel_type "
            "FROM relation r JOIN relation_revision rr ON rr.relation_id = r.relation_id "
            "AND rr.revision = 1 WHERE r.relation_id = ?", (relation_id,)).fetchone()
        if row != (domain_id, domain_id, operation_pk, rel_type):
            raise _receipt_bad()

    created_records = {row[0] for row in conn.execute(
        "SELECT record_id FROM record_revision WHERE domain_id = ? AND operation_pk = ?",
        (domain_id, operation_pk)).fetchall()}
    created_relations = {row[0] for row in conn.execute(
        "SELECT relation_id FROM relation_revision WHERE domain_id = ? AND operation_pk = ?",
        (domain_id, operation_pk)).fetchall()}
    if created_records != record_ids or created_relations != relation_ids:
        raise _receipt_bad()
    group_operations = _approved_group_operations(
        conn, domain_id=domain_id, receipt=receipt, approval=approval)
    _verify_record_mapping(
        conn, records, record_facts, group_operations, approval, operation_pk,
        relation_ids)

    target_ids = {"record": record_ids, "relation": relation_ids}
    for item in source_links:
        if type(item) is not dict \
                or set(item) != {"target_kind", "target_id", "path", "anchor_digest"}:
            raise _receipt_bad()
        kind, target_id = item["target_kind"], item["target_id"]
        path, digest = item["path"], item["anchor_digest"]
        if type(kind) is not str or type(target_id) is not str \
                or type(path) is not str or type(digest) is not str:
            raise _receipt_bad()
        if kind not in target_ids or not is_id(target_id) \
                or target_id not in target_ids[kind] or not path \
                or not store_operations._is_digest(digest):
            raise _receipt_bad()
    for item in unanchored:
        if type(item) is not dict \
                or set(item) != {"target_kind", "target_id", "path", "basis", "reason"}:
            raise _receipt_bad()
        kind, target_id = item["target_kind"], item["target_id"]
        path, basis, reason = item["path"], item["basis"], item["reason"]
        if type(kind) is not str or type(target_id) is not str \
                or type(path) is not str or type(basis) is not str \
                or type(reason) is not str:
            raise _receipt_bad()
        if kind not in target_ids or not is_id(target_id) \
                or target_id not in target_ids[kind] or not path \
                or basis not in ("unknown", "derived"):
            raise _receipt_bad()

    try:
        expected_links, expected_unanchored = receipt_service.receipt_evidence_lists(
            conn, operation_pk=operation_pk,
            records=[(item["record_id"], item["revision"]) for item in records],
            relations=[(item["relation_id"], 1) for item in relations])
    except PrimsError:
        raise _receipt_bad() from None
    if source_links != expected_links or unanchored != expected_unanchored:
        raise _receipt_bad()


def _admission_from_row(conn, row: tuple) -> LibraryAdmission:
    (receipt_id, receipt_kind, receipt_schema, _receipt_text, receipt_digest,
     commit_seq, created_seq, operation_id, actor_id, domain_id, operation_pk) = row
    if receipt_kind != "admission":
        raise _receipt_bad()
    receipt = store_operations._stored(conn, operation_pk)
    if receipt.get("receipt_id") != receipt_id \
            or receipt.get("schema") != receipt_schema \
            or receipt.get("operation_id") != operation_id \
            or receipt.get("commit_seq") != commit_seq \
            or receipt.get("scope", {}).get("domain_id") != domain_id:
        raise _receipt_bad()
    approval = _verify_admission_binding(
        conn, domain_id=domain_id, operation_pk=operation_pk, receipt=receipt)
    _verify_admission_links(
        conn, domain_id=domain_id, operation_pk=operation_pk, receipt=receipt,
        approval=approval)
    proposal = receipt["proposal"]
    try:
        records = tuple(LibraryAdmissionRecordLink(
            record_id=item["record_id"], revision=item["revision"],
            temp_id=item["temp_id"]) for item in receipt["records"])
        relations = tuple(LibraryAdmissionRelationLink(
            relation_id=item["relation_id"], rel_type=item["rel_type"])
            for item in receipt["relations"])
        source_links = tuple(LibraryAdmissionSourceLink(
            target_kind=item["target_kind"], target_id=item["target_id"],
            path=item["path"], anchor_digest=item["anchor_digest"])
            for item in receipt["source_links"])
        unanchored = tuple(LibraryAdmissionUnanchored(
            target_kind=item["target_kind"], target_id=item["target_id"],
            path=item["path"], basis=item["basis"], reason=item["reason"])
            for item in receipt["unanchored_evidence"])
        return LibraryAdmission(
            receipt_id=receipt_id, receipt_kind=receipt_kind,
            receipt_schema=receipt_schema, receipt_digest=receipt_digest,
            operation_id=operation_id, commit_seq=commit_seq,
            created_seq=created_seq, committed_at=receipt.get("committed_at"),
            actor_id=actor_id, domain_id=domain_id,
            proposal_id=proposal["proposal_id"], proposal_revision=proposal["revision"],
            group_id=proposal["group_id"], group_key=proposal["group_key"],
            review_generation=proposal["review_generation"],
            approval_id=proposal["approval_id"], records=records,
            relations=relations, source_links=source_links,
            unanchored_evidence=unanchored)
    except (KeyError, TypeError):
        raise _receipt_bad() from None


class LibraryReadPort:
    def __init__(self, store: Store) -> None:
        self._store = store

    def list_record_types(self, actor: str, domain_id: str, *,
                          after: TypeCursor | None = None,
                          limit: int = DEFAULT_LIMIT) -> TypePage:
        limit = _limit(limit)
        _require_cursor(after, TypeCursor, ("type_key",))
        if after is not None and not isinstance(after.type_key, str):
            raise PrimsError("QRY_INVALID", "invalid continuation cursor", field="after")
        with _authorized_read(self._store, actor, domain_id) as conn:
            _bind_cursor(after, method="list_record_types", actor=actor,
                         domain_id=domain_id)
            active = conn.execute(
                "SELECT catalog_version FROM catalog_version WHERE status = 'active' "
                "ORDER BY created_seq DESC, catalog_version DESC LIMIT 1").fetchone()
            active_version = active[0] if active else None
            rows = conn.execute(
                "SELECT type_key, kind, type_version, active_catalog_type, "
                "catalog_defined, observed_current_records FROM ("
                "SELECT cot.type_key AS type_key, td.kind AS kind, "
                "td.type_version AS type_version, 1 AS active_catalog_type, "
                "1 AS catalog_defined, "
                "EXISTS (SELECT 1 FROM record r WHERE r.domain_id = ? "
                "AND r.type_key = cot.type_key) AS observed_current_records "
                "FROM catalog_object_type cot JOIN type_def td "
                "ON td.type_key = cot.type_key AND td.type_version = cot.type_version "
                "WHERE cot.catalog_version = ? "
                "UNION ALL "
                "SELECT r.type_key AS type_key, td.kind AS kind, "
                "td.type_version AS type_version, 0 AS active_catalog_type, 1 AS catalog_defined, "
                "1 AS observed_current_records "
                "FROM record r JOIN type_def td ON td.type_key = r.type_key "
                "AND td.type_version = (SELECT max(td2.type_version) FROM type_def td2 "
                "WHERE td2.type_key = r.type_key) "
                "WHERE r.domain_id = ? AND NOT EXISTS ("
                "SELECT 1 FROM catalog_object_type cot "
                "WHERE cot.catalog_version = ? AND cot.type_key = r.type_key) "
                "GROUP BY r.type_key, td.kind, td.type_version"
                ") WHERE (? IS NULL OR type_key > ?) ORDER BY type_key LIMIT ?",
                [domain_id, active_version, domain_id, active_version,
                 after.type_key if after is not None else None,
                 after.type_key if after is not None else None, limit + 1]).fetchall()
            page_rows = rows[:limit]
            has_more = len(rows) > limit
            page_items = tuple(LibraryRecordType(
                type_key=row[0], kind=row[1], type_version=row[2],
                catalog_defined=bool(row[4]), active_catalog_type=bool(row[3]),
                observed_current_records=bool(row[5])) for row in page_rows)
            next_cursor = (TypeCursor(page_rows[-1][0], "list_record_types",
                                      actor, domain_id)
                           if has_more and page_rows else None)
            return TypePage(catalog_version=active_version, items=tuple(page_items),
                            next_cursor=next_cursor,
                            coverage=_coverage(has_more))

    def browse_records(self, actor: str, domain_id: str, *,
                       type_key: str | None = None,
                       after: RecordCursor | None = None,
                       limit: int = DEFAULT_LIMIT) -> RecordPage:
        limit = _limit(limit)
        _require_cursor(after, RecordCursor, ("created_seq", "record_id"))
        if after is not None:
            _int(after.created_seq, "after.created_seq")
            if not is_id(after.record_id):
                raise PrimsError("QRY_INVALID", "invalid continuation cursor", field="after")
        if type_key is not None and (not isinstance(type_key, str) or not type_key):
            raise PrimsError("QRY_INVALID", "invalid type_key", field="type_key")
        with _authorized_read(self._store, actor, domain_id) as conn:
            _bind_cursor(after, method="browse_records", actor=actor,
                         domain_id=domain_id, type_key=type_key)
            if type_key is not None:
                if conn.execute("SELECT 1 FROM type_def WHERE type_key = ? LIMIT 1",
                                (type_key,)).fetchone() is None:
                    raise PrimsError("QRY_INVALID", "unknown record type",
                                     field="type_key")
            where = ["r.domain_id = ?"]
            params: list = [domain_id]
            if type_key is not None:
                where.append("r.type_key = ?")
                params.append(type_key)
            if after is not None:
                where.append("(r.created_seq > ? OR (r.created_seq = ? AND r.record_id > ?))")
                params.extend([after.created_seq, after.created_seq, after.record_id])
            rows = conn.execute(
                "SELECT r.record_id, r.kind, r.type_key, r.current_revision, r.created_seq, "
                "rv.revision_kind, rv.record_status, rv.label, rv.recorded_utc, rv.origin, "
                "rv.type_version, rv.validated_catalog_version, rv.attributes, rv.unknowns "
                "FROM record r JOIN record_revision rv ON rv.domain_id = r.domain_id "
                "AND rv.record_id = r.record_id AND rv.revision = r.current_revision "
                "WHERE " + " AND ".join(where) +
                " ORDER BY r.created_seq, r.record_id LIMIT ?",
                [*params, limit + 1]).fetchall()
            page_rows = rows[:limit]
            has_more = len(rows) > limit
            slots = _actor_slots(conn, [(row[0], row[3]) for row in page_rows])
            items = tuple(_record_summary(conn, domain_id, row, slots) for row in page_rows)
            next_cursor = (RecordCursor(page_rows[-1][4], page_rows[-1][0],
                                        "browse_records", actor, domain_id, type_key)
                           if has_more and page_rows else None)
            return RecordPage(items=items, next_cursor=next_cursor,
                              coverage=_coverage(has_more))

    def list_record_relations(self, actor: str, domain_id: str, record_id: str, *,
                              direction: str = "both",
                              after: RelationCursor | None = None,
                              limit: int = DEFAULT_LIMIT) -> RelationPage:
        limit = _limit(limit)
        if direction not in ("both", "incoming", "outgoing"):
            raise PrimsError("QRY_INVALID", "direction must be both, incoming or outgoing",
                             field="direction")
        _require_cursor(after, RelationCursor, ("created_seq", "relation_id"))
        if after is not None:
            _int(after.created_seq, "after.created_seq")
            if not is_id(after.relation_id):
                raise PrimsError("QRY_INVALID", "invalid continuation cursor", field="after")
        if not is_id(record_id):
            raise auth.deny()
        with _authorized_read(self._store, actor, domain_id) as conn:
            if conn.execute("SELECT 1 FROM record WHERE domain_id = ? AND record_id = ?",
                            (domain_id, record_id)).fetchone() is None:
                raise auth.deny()
            _bind_cursor(after, method="list_record_relations", actor=actor,
                         domain_id=domain_id, record_id=record_id,
                         direction=direction)
            where = ["r.domain_id = ?", "rv.revision = r.current_revision"]
            params: list = [domain_id]
            if direction == "outgoing":
                where.append("rv.subject_record_id = ?")
                params.append(record_id)
            elif direction == "incoming":
                where.append("rv.object_record_id = ?")
                params.append(record_id)
            else:
                where.append("(rv.subject_record_id = ? OR rv.object_record_id = ?)")
                params.extend([record_id, record_id])
            if after is not None:
                where.append("(r.created_seq > ? OR (r.created_seq = ? AND r.relation_id > ?))")
                params.extend([after.created_seq, after.created_seq, after.relation_id])
            head_rows = conn.execute(
                "SELECT r.relation_id, r.current_revision, r.created_seq "
                "FROM relation r JOIN relation_revision rv ON rv.relation_id = r.relation_id "
                "AND rv.domain_id = r.domain_id WHERE " + " AND ".join(where) +
                " ORDER BY r.created_seq, r.relation_id LIMIT ?",
                [*params, limit + 1]).fetchall()
            page_rows = head_rows[:limit]
            has_more = len(head_rows) > limit
            pairs = [(row[0], row[1]) for row in page_rows]
            relation_rows = _relation_rows(conn, domain_id, pairs)
            ordered = [relation_rows[pair] for pair in pairs if pair in relation_rows]
            missing = len(ordered) != len(page_rows)
            items = tuple(_build_relations(conn, domain_id, ordered,
                                           direction_record_id=record_id))
            unavailable = any(not item.subject.available or not item.object.available
                              for item in items)
            complete = not has_more and not unavailable and not missing
            reason = ("page_limited" if has_more else
                      ("related_object_unavailable" if (unavailable or missing) else None))
            next_cursor = (RelationCursor(page_rows[-1][2], page_rows[-1][0],
                                          "list_record_relations", actor, domain_id,
                                          record_id, direction)
                           if has_more and page_rows else None)
            return RelationPage(record_id=record_id, items=items,
                                next_cursor=next_cursor,
                                coverage=_coverage(has_more, complete=complete, reason=reason))

    def list_record_revisions(self, actor: str, domain_id: str, record_id: str, *,
                              after: RevisionCursor | None = None,
                              limit: int = DEFAULT_LIMIT) -> RecordRevisionPage:
        limit = _limit(limit)
        _require_cursor(after, RevisionCursor, ("revision",))
        if after is not None:
            _int(after.revision, "after.revision", 1)
        if not is_id(record_id):
            raise auth.deny()
        with _authorized_read(self._store, actor, domain_id) as conn:
            head = conn.execute(
                "SELECT kind, current_revision FROM record WHERE domain_id = ? AND record_id = ?",
                (domain_id, record_id)).fetchone()
            if head is None:
                raise auth.deny()
            _bind_cursor(after, method="list_record_revisions", actor=actor,
                         domain_id=domain_id, record_id=record_id)
            kind, current_revision = head
            rows = conn.execute(
                "SELECT record_id, revision_id, revision, type_key, type_version, "
                "validated_catalog_version, label, attributes, unknowns, revision_kind, "
                "record_status, base_revision, reason, origin, recorded_utc "
                "FROM record_revision WHERE domain_id = ? AND record_id = ? AND revision > ? "
                "ORDER BY revision LIMIT ?",
                (domain_id, record_id, after.revision if after else 0, limit + 1)).fetchall()
            page_rows = rows[:limit]
            has_more = len(rows) > limit
            slots = _actor_slots(conn, [(row[0], row[2]) for row in page_rows])
            pairs = [(row[0], row[2]) for row in page_rows]
            refs = _source_evidence_refs(conn, domain_id, pairs)
            items = []
            for row in page_rows:
                (rid, revision_id, revision, type_key, type_version, catalog_version,
                 label, attrs_text, unknowns_text, revision_kind, record_status,
                 base, reason, origin, recorded) = row
                attributes, unknowns = _decode_record_values(
                    attrs_text, unknowns_text, slots.get((rid, revision), []))
                items.append(LibraryRecordRevision(
                    record_id=rid, revision_id=revision_id, revision=revision,
                    current_revision=current_revision, is_current=revision == current_revision,
                    kind=kind, type_key=type_key, type_version=type_version,
                    catalog_version=catalog_version, label=label,
                    attributes=attributes, unknowns=unknowns,
                    revision_kind=revision_kind, record_status=record_status,
                    base_revision=base, reason=reason, origin=origin,
                    recorded_utc=recorded, source_references=refs.get((rid, revision), ())))
            next_cursor = (RevisionCursor(page_rows[-1][2], "list_record_revisions",
                                          actor, domain_id, record_id)
                           if has_more and page_rows else None)
            return RecordRevisionPage(record_id=record_id, current_revision=current_revision,
                                      items=tuple(items), next_cursor=next_cursor,
                                      coverage=_coverage(has_more))

    def list_source_records(self, actor: str, domain_id: str, source_id: str,
                            source_revision: int, *, after: SourceCursor | None = None,
                            limit: int = DEFAULT_LIMIT) -> SourceRecordPage:
        limit = _limit(limit)
        _require_cursor(after, SourceCursor, ("target_id", "target_revision"))
        if after is not None:
            if not is_id(after.target_id):
                raise PrimsError("QRY_INVALID", "invalid continuation cursor", field="after")
            _int(after.target_revision, "after.target_revision", 1)
        if not is_id(source_id):
            raise auth.deny()
        _int(source_revision, "source_revision", 1)
        with _authorized_read(self._store, actor, domain_id) as conn:
            latest, is_current = _source_revision_info(
                conn, domain_id, source_id, source_revision)
            _bind_cursor(after, method="list_source_records", actor=actor,
                         domain_id=domain_id, source_id=source_id,
                         source_revision=source_revision)
            cursor_clause = ""
            cursor_params: list = []
            if after is not None:
                cursor_clause = " WHERE (target_id > ? OR (target_id = ? AND target_revision > ?))"
                cursor_params = [after.target_id, after.target_id, after.target_revision]
            targets = conn.execute(
                "SELECT target_id, target_revision FROM ("
                "SELECT record_id AS target_id, record_revision AS target_revision "
                "FROM field_evidence WHERE domain_id = ? AND target_kind = 'record' "
                "AND source_id = ? AND source_revision = ? UNION "
                "SELECT record_id AS target_id, record_revision AS target_revision "
                "FROM operation_anchor WHERE domain_id = ? AND target_kind = 'record' "
                "AND source_id = ? AND source_revision = ?"
                ")" + cursor_clause +
                " ORDER BY target_id, target_revision LIMIT ?",
                [domain_id, source_id, source_revision,
                 domain_id, source_id, source_revision, *cursor_params, limit + 1]).fetchall()
            page_targets = targets[:limit]
            has_more = len(targets) > limit
            pairs = [(row[0], row[1]) for row in page_targets]
            evidence_map, anchors_map = _evidence_for_pairs(
                conn, domain_id, "record", pairs,
                source_id=source_id, source_revision=source_revision)
            heads = {}
            if pairs:
                ids = sorted({ident for ident, _rev in pairs})
                placeholders = ",".join("?" for _ in ids)
                for row in conn.execute(
                        f"SELECT record_id, current_revision, kind, type_key FROM record "
                        f"WHERE domain_id = ? AND record_id IN ({placeholders})",
                        [domain_id, *ids]).fetchall():
                    heads[row[0]] = row[1:]
            revision_rows = {}
            if pairs:
                clause, params = _pair_clause("record_id", "revision", pairs)
                for row in conn.execute(
                        "SELECT record_id, revision, label, type_key, type_version, "
                        "validated_catalog_version, attributes, unknowns, revision_kind, "
                        "record_status, origin, recorded_utc "
                        f"FROM record_revision WHERE domain_id = ? AND {clause}",
                        [domain_id, *params]).fetchall():
                    revision_rows[(row[0], row[1])] = row[2:]
            slots = _actor_slots(conn, pairs)
            items = []
            for ident, revision in pairs:
                head = heads.get(ident)
                meta = revision_rows.get((ident, revision))
                if meta is None:
                    items.append(LibrarySourceRecord(
                        record_id=ident, record_revision=revision,
                        current_revision=head[0] if head else None,
                        is_current=(revision == head[0]) if head else None,
                        kind=None, type_key=None, label=None, record_status=None,
                        revision_kind=None, origin=None, recorded_utc=None,
                        attributes=None, unknowns=None, available=False,
                        evidence=evidence_map.get((ident, revision), ()),
                        operation_anchors=anchors_map.get((ident, revision), ())))
                    continue
                (label, type_key, type_version, catalog_version, attrs_text,
                 unknowns_text, revision_kind, record_status, origin, recorded) = meta
                attributes, unknowns = _decode_record_values(
                    attrs_text, unknowns_text, slots.get((ident, revision), []))
                items.append(LibrarySourceRecord(
                    record_id=ident, record_revision=revision,
                    current_revision=head[0] if head else None,
                    is_current=(revision == head[0]) if head else None,
                    kind=head[1] if head else None, type_key=type_key, label=label,
                    record_status=record_status, revision_kind=revision_kind,
                    origin=origin, recorded_utc=recorded, attributes=attributes,
                    unknowns=unknowns, available=True,
                    evidence=evidence_map.get((ident, revision), ()),
                    operation_anchors=anchors_map.get((ident, revision), ())))
            unavailable = any(not item.available for item in items)
            complete = not has_more and not unavailable
            reason = ("page_limited" if has_more else
                      ("target_unavailable" if unavailable else None))
            next_cursor = (SourceCursor(page_targets[-1][0], page_targets[-1][1],
                                        "list_source_records", actor, domain_id,
                                        source_id, source_revision)
                           if has_more and page_targets else None)
            return SourceRecordPage(
                source_id=source_id, source_revision=source_revision,
                source_latest_revision=latest, source_is_current=is_current,
                items=tuple(items), next_cursor=next_cursor,
                coverage=_coverage(has_more, complete=complete, reason=reason))

    def list_source_relations(self, actor: str, domain_id: str, source_id: str,
                              source_revision: int, *, after: SourceCursor | None = None,
                              limit: int = DEFAULT_LIMIT) -> SourceRelationPage:
        limit = _limit(limit)
        _require_cursor(after, SourceCursor, ("target_id", "target_revision"))
        if after is not None:
            if not is_id(after.target_id):
                raise PrimsError("QRY_INVALID", "invalid continuation cursor", field="after")
            _int(after.target_revision, "after.target_revision", 1)
        if not is_id(source_id):
            raise auth.deny()
        _int(source_revision, "source_revision", 1)
        with _authorized_read(self._store, actor, domain_id) as conn:
            latest, is_current = _source_revision_info(
                conn, domain_id, source_id, source_revision)
            _bind_cursor(after, method="list_source_relations", actor=actor,
                         domain_id=domain_id, source_id=source_id,
                         source_revision=source_revision)
            cursor_clause = ""
            cursor_params: list = []
            if after is not None:
                cursor_clause = " WHERE (target_id > ? OR (target_id = ? AND target_revision > ?))"
                cursor_params = [after.target_id, after.target_id, after.target_revision]
            targets = conn.execute(
                "SELECT target_id, target_revision FROM ("
                "SELECT relation_id AS target_id, relation_revision AS target_revision "
                "FROM field_evidence WHERE domain_id = ? AND target_kind = 'relation' "
                "AND source_id = ? AND source_revision = ? UNION "
                "SELECT relation_id AS target_id, relation_revision AS target_revision "
                "FROM operation_anchor WHERE domain_id = ? AND target_kind = 'relation' "
                "AND source_id = ? AND source_revision = ?"
                ")" + cursor_clause +
                " ORDER BY target_id, target_revision LIMIT ?",
                [domain_id, source_id, source_revision,
                 domain_id, source_id, source_revision, *cursor_params, limit + 1]).fetchall()
            page_targets = targets[:limit]
            has_more = len(targets) > limit
            pairs = [(row[0], row[1]) for row in page_targets]
            relation_rows = _relation_rows(conn, domain_id, pairs)
            ordered = [relation_rows[pair] for pair in pairs if pair in relation_rows]
            missing = len(ordered) != len(page_targets)
            evidence_map, anchors_map = _evidence_for_pairs(
                conn, domain_id, "relation", pairs,
                source_id=source_id, source_revision=source_revision)
            items = tuple(_build_relations(
                conn, domain_id, ordered,
                evidence_override=(evidence_map, anchors_map)))
            unavailable = missing or any(
                not item.subject.available or not item.object.available for item in items)
            complete = not has_more and not unavailable
            reason = ("page_limited" if has_more else
                      ("related_object_unavailable" if unavailable else None))
            next_cursor = (SourceCursor(page_targets[-1][0], page_targets[-1][1],
                                        "list_source_relations", actor, domain_id,
                                        source_id, source_revision)
                           if has_more and page_targets else None)
            return SourceRelationPage(
                source_id=source_id, source_revision=source_revision,
                source_latest_revision=latest, source_is_current=is_current,
                items=items, next_cursor=next_cursor,
                coverage=_coverage(has_more, complete=complete, reason=reason))

    def list_admission_history(self, actor: str, domain_id: str, *,
                               group_id: str | None = None,
                               after: AdmissionCursor | None = None,
                               limit: int = DEFAULT_LIMIT) -> AdmissionPage:
        limit = _limit(limit)
        _require_cursor(after, AdmissionCursor, ("created_seq", "receipt_id"))
        if after is not None:
            _int(after.created_seq, "after.created_seq")
            if not is_id(after.receipt_id):
                raise PrimsError("QRY_INVALID", "invalid continuation cursor", field="after")
        if group_id is not None and not is_id(group_id):
            raise PrimsError("QRY_INVALID", "invalid group_id", field="group_id")
        with _authorized_read(self._store, actor, domain_id) as conn:
            _bind_cursor(after, method="list_admission_history", actor=actor,
                         domain_id=domain_id, group_id=group_id)
            where = ["o.domain_id = ?", "rc.receipt_kind = 'admission'",
                     "o.operation_kind = 'admission'"]
            params: list = [domain_id]
            if group_id is not None:
                where.append("EXISTS (SELECT 1 FROM group_admission ga "
                             "WHERE ga.operation_pk = o.operation_pk AND ga.group_id = ?)")
                params.append(group_id)
            if after is not None:
                where.append("(rc.created_seq > ? OR (rc.created_seq = ? AND rc.receipt_id > ?))")
                params.extend([after.created_seq, after.created_seq, after.receipt_id])
            rows = conn.execute(
                "SELECT rc.receipt_id, rc.receipt_kind, rc.receipt_schema, rc.receipt_canonical, "
                "rc.receipt_digest, rc.commit_seq, rc.created_seq, o.operation_id, "
                "o.actor_id, o.domain_id, o.operation_pk "
                "FROM receipt rc JOIN operation o ON o.operation_pk = rc.operation_pk "
                "WHERE " + " AND ".join(where) +
                " ORDER BY rc.created_seq, rc.receipt_id LIMIT ?",
                [*params, limit + 1]).fetchall()
            page_rows = rows[:limit]
            has_more = len(rows) > limit
            items = tuple(_admission_from_row(conn, row) for row in page_rows)
            next_cursor = (AdmissionCursor(page_rows[-1][6], page_rows[-1][0],
                                           "list_admission_history", actor, domain_id,
                                           group_id)
                           if has_more and page_rows else None)
            return AdmissionPage(items=items, next_cursor=next_cursor,
                                 coverage=_coverage(has_more))
