"""Exact review/approval and admission receipt helpers for bounded L1 WP03.

The approval binding preimage is exactly the DS-10 §5.5/§5.6 object minus the
mutable ``status`` and ``approved_at`` fields.  The acknowledgment-set digest
is the physical-only DS-12 §9.1 digest.  Admission receipt evidence lists are
built from the rows actually persisted by the admission transaction, never
from caller-supplied values.
"""

from __future__ import annotations

from typing import Any

from prims.core import canonical
from prims.core.errors import PrimsError

APPROVAL_DOMAIN = "prims.approval/1"
ACK_SET_DOMAIN = "prims.store.approval_ack/1"

#: Immutable DS-10 §5.2 binding fields, in the exact fixture-backed approval preimage.
APPROVAL_BINDING_FIELDS = (
    "approval_id", "proposal_id", "proposal_revision", "review_generation",
    "group_id", "group_key", "group_digest", "context_digest", "authority_binding_digest",
    "source_id", "source_revision", "text_sha256", "catalog_version", "catalog_digest",
    "base", "approved_by", "domain_id", "store_instance_id", "lineage_id", "digest_profile",
)


def approval_binding(values: dict) -> dict:
    """Return the exact immutable approval binding preimage from a mapping."""
    return {key: values[key] for key in APPROVAL_BINDING_FIELDS}


def approval_digest(binding: dict) -> str:
    """``prims.approval/1`` digest of the immutable approval binding."""
    return canonical.digest(APPROVAL_DOMAIN, approval_binding(binding))


def ack_set_digest(approval_id: str, approval_digest_value: str, acks: list) -> str:
    """DS-12 §9.1 physical-only acknowledgment-set digest.

    ``acks`` are mappings with ``code``, ``path`` and ``note``.  They are
    ordered by ``(code, path)`` before canonical digesting; nothing is filled.
    """
    ordered = sorted(
        ({"code": a["code"], "path": a["path"], "note": a["note"]} for a in acks),
        key=lambda a: (a["code"], a["path"]),
    )
    return canonical.digest(ACK_SET_DOMAIN, {
        "approval_id": approval_id,
        "approval_digest": approval_digest_value,
        "acks": ordered,
    })


def _target_id(kind: str, record_id, relation_id):
    return record_id if kind == "record" else relation_id


def receipt_evidence_lists(conn, *, operation_pk: str, records: list, relations: list) -> tuple[list, list]:
    """Build ``source_links``/``unanchored_evidence`` from persisted rows.

    ``records`` is a list of ``(target_id, revision)`` in persisted order;
    ``relations`` is the same for relation targets.  Every anchored operation
    anchor and field-evidence path is emitted exactly once.  Evidence with
    basis ``unknown``/``derived`` and no source anchor is listed as
    unanchored; an evidence path already represented by an operation anchor
    (for example a relation's ``$assertion``) is not duplicated.
    """
    source_links: list[dict] = []
    unanchored: list[dict] = []

    def links_for(target_kind: str, target_id: str, revision: int) -> None:
        seen: dict[str, str] = {}
        anchor = conn.execute(
            "SELECT anchor_digest FROM operation_anchor WHERE operation_pk = ? AND target_kind = ? "
            "AND ifnull(record_id, relation_id) = ? AND ifnull(record_revision, relation_revision) = ?",
            (operation_pk, target_kind, target_id, revision),
        ).fetchone()
        if anchor is not None:
            path = "$operation" if target_kind == "record" else "$assertion"
            seen[path] = anchor[0]
            source_links.append({"target_kind": target_kind, "target_id": target_id, "path": path,
                                 "anchor_digest": anchor[0]})
        rows = conn.execute(
            "SELECT path, anchor_digest, basis, reason, derivation FROM field_evidence "
            "WHERE operation_pk = ? AND target_kind = ? "
            "AND ifnull(record_id, relation_id) = ? AND ifnull(record_revision, relation_revision) = ? "
            "ORDER BY path",
            (operation_pk, target_kind, target_id, revision),
        ).fetchall()
        for path, anchor_digest, basis, reason, derivation in rows:
            if anchor_digest is not None:
                if path in seen:
                    if seen[path] != anchor_digest:
                        raise PrimsError("GROUP_ANCHOR",
                                         "one evidence path has two different source anchors", path=path)
                    continue
                seen[path] = anchor_digest
                source_links.append({"target_kind": target_kind, "target_id": target_id, "path": path,
                                     "anchor_digest": anchor_digest})
            elif basis in ("unknown", "derived") and path not in seen:
                text = reason if reason is not None else (derivation if derivation is not None else "")
                unanchored.append({"target_kind": target_kind, "target_id": target_id, "path": path,
                                   "basis": basis, "reason": text})

    for target_id, revision in records:
        links_for("record", target_id, revision)
    for target_id, revision in relations:
        links_for("relation", target_id, revision)
    return source_links, unanchored
