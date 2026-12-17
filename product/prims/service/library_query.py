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
from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_id
from prims.service.records import _authorized_read
from prims.store import authority as auth
from prims.store.lifecycle import Store

DEFAULT_LIMIT = 50
MAX_LIMIT = 200
_RECEIPT_LIMITS = canonical.Limits(
    max_bytes=1 << 20, max_depth=32, max_object_keys=2048,
    max_list_items=4096, max_string=100000)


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


@dataclass(frozen=True, slots=True)
class RelationCursor:
    created_seq: int
    relation_id: str


@dataclass(frozen=True, slots=True)
class SourceCursor:
    target_id: str
    target_revision: int


@dataclass(frozen=True, slots=True)
class AdmissionCursor:
    created_seq: int
    receipt_id: str


@dataclass(frozen=True, slots=True)
class RevisionCursor:
    revision: int


@dataclass(frozen=True, slots=True)
class TypeCursor:
    type_key: str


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
    rows = conn.execute(
        "SELECT revision FROM source_capture WHERE domain_id = ? AND source_id = ? "
        "ORDER BY revision", (domain_id, source_id)).fetchall()
    revisions = [row[0] for row in rows]
    if not revisions or source_revision not in revisions:
        raise auth.deny()
    latest = max(revisions)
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


def _admission_from_row(row: tuple) -> LibraryAdmission:
    (receipt_id, receipt_kind, receipt_schema, receipt_text, receipt_digest,
     commit_seq, created_seq, operation_id, actor_id, domain_id) = row
    try:
        payload = canonical.strict_loads(receipt_text.encode("utf-8"), _RECEIPT_LIMITS)
    except PrimsError:
        raise PrimsError("ADM_RECEIPT_INTEGRITY",
                         "the admission receipt is not readable") from None
    if not isinstance(payload, dict) or payload.get("schema") != "prims.admission.receipt/1":
        raise PrimsError("ADM_RECEIPT_INTEGRITY",
                         "the admission receipt schema is not supported")
    if payload.get("receipt_id") != receipt_id:
        raise PrimsError("ADM_RECEIPT_INTEGRITY",
                         "the admission receipt identity is inconsistent")
    proposal = payload.get("proposal")
    if not isinstance(proposal, dict):
        raise PrimsError("ADM_RECEIPT_INTEGRITY",
                         "the admission receipt has no proposal binding")
    try:
        for name in ("records", "relations", "source_links", "unanchored_evidence"):
            value = payload.get(name, [])
            if not isinstance(value, list) or any(not isinstance(item, dict)
                                                  for item in value):
                raise PrimsError("ADM_RECEIPT_INTEGRITY",
                                 "the admission receipt evidence list is malformed")
        records = tuple(LibraryAdmissionRecordLink(
            record_id=item["record_id"], revision=item["revision"],
            temp_id=item.get("temp_id"))
            for item in payload.get("records", []) if isinstance(item, dict))
        relations = tuple(LibraryAdmissionRelationLink(
            relation_id=item["relation_id"], rel_type=item["rel_type"])
            for item in payload.get("relations", []) if isinstance(item, dict))
        source_links = tuple(LibraryAdmissionSourceLink(
            target_kind=item["target_kind"], target_id=item["target_id"],
            path=item["path"], anchor_digest=item["anchor_digest"])
            for item in payload.get("source_links", []) if isinstance(item, dict))
        unanchored = tuple(LibraryAdmissionUnanchored(
            target_kind=item["target_kind"], target_id=item["target_id"],
            path=item["path"], basis=item["basis"], reason=item.get("reason", ""))
            for item in payload.get("unanchored_evidence", []) if isinstance(item, dict))
        return LibraryAdmission(
            receipt_id=receipt_id, receipt_kind=receipt_kind,
            receipt_schema=receipt_schema, receipt_digest=receipt_digest,
            operation_id=operation_id, commit_seq=commit_seq,
            created_seq=created_seq, committed_at=payload.get("committed_at"),
            actor_id=actor_id, domain_id=domain_id,
            proposal_id=proposal["proposal_id"], proposal_revision=proposal["revision"],
            group_id=proposal["group_id"], group_key=proposal["group_key"],
            review_generation=proposal["review_generation"],
            approval_id=proposal["approval_id"], records=records,
            relations=relations, source_links=source_links,
            unanchored_evidence=unanchored)
    except (KeyError, TypeError):
        raise PrimsError("ADM_RECEIPT_INTEGRITY",
                         "the admission receipt is malformed") from None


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
            active = conn.execute(
                "SELECT catalog_version FROM catalog_version WHERE status = 'active' "
                "ORDER BY created_seq DESC, catalog_version DESC LIMIT 1").fetchone()
            active_version = active[0] if active else None
            observed = {row[0] for row in conn.execute(
                "SELECT DISTINCT type_key FROM record WHERE domain_id = ?",
                (domain_id,)).fetchall()}
            if active_version is not None:
                active_rows = {row[0]: row[1:] for row in conn.execute(
                    "SELECT cot.type_key, td.kind, td.type_version "
                    "FROM catalog_object_type cot JOIN type_def td ON td.type_key = cot.type_key "
                    "AND td.type_version = cot.type_version WHERE cot.catalog_version = ?",
                    (active_version,)).fetchall()}
            else:
                active_rows = {}
            extras = [row for row in conn.execute(
                "SELECT DISTINCT r.type_key, r.kind, "
                "(SELECT max(td.type_version) FROM type_def td WHERE td.type_key = r.type_key) "
                "FROM record r WHERE r.domain_id = ? ORDER BY r.type_key",
                (domain_id,)).fetchall() if row[0] not in active_rows]
            types = []
            for type_key, (kind, version) in active_rows.items():
                types.append(LibraryRecordType(
                    type_key=type_key, kind=kind, type_version=version,
                    catalog_defined=True, active_catalog_type=True,
                    observed_current_records=type_key in observed))
            for type_key, kind, version in extras:
                types.append(LibraryRecordType(
                    type_key=type_key, kind=kind, type_version=version,
                    catalog_defined=version is not None, active_catalog_type=False,
                    observed_current_records=type_key in observed))
            types.sort(key=lambda item: item.type_key)
            if after is not None:
                types = [item for item in types if item.type_key > after.type_key]
            page_items = types[:limit]
            has_more = len(types) > limit
            next_cursor = (TypeCursor(page_items[-1].type_key)
                           if has_more and page_items else None)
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
            next_cursor = (RecordCursor(page_rows[-1][4], page_rows[-1][0])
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
            next_cursor = (RelationCursor(page_rows[-1][2], page_rows[-1][0])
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
            next_cursor = (RevisionCursor(page_rows[-1][2])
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
            next_cursor = (SourceCursor(page_targets[-1][0], page_targets[-1][1])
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
            next_cursor = (SourceCursor(page_targets[-1][0], page_targets[-1][1])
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
                "o.actor_id, o.domain_id "
                "FROM receipt rc JOIN operation o ON o.operation_pk = rc.operation_pk "
                "WHERE " + " AND ".join(where) +
                " ORDER BY rc.created_seq, rc.receipt_id LIMIT ?",
                [*params, limit + 1]).fetchall()
            page_rows = rows[:limit]
            has_more = len(rows) > limit
            items = tuple(_admission_from_row(row) for row in page_rows)
            next_cursor = (AdmissionCursor(page_rows[-1][6], page_rows[-1][0])
                           if has_more and page_rows else None)
            return AdmissionPage(items=items, next_cursor=next_cursor,
                                 coverage=_coverage(has_more))
