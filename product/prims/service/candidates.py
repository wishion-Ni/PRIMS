"""Bounded candidate lookup for record resolution (SC §8.3 match classes; D-05).

Given a mention, return at most ``limit`` current record revisions of one
authorized domain, each tagged with the strongest match class:

1. ``identifier``    — an active identifier claim's normalized value equals the mention exactly;
2. ``exact_alias``   — an active alias or the current label equals the mention exactly,
                       or their derived lookup keys (NFKC + casefold + collapsed spaces) are equal;
3. ``substring``     — the mention occurs in a current label or active alias.

Coverage (SC §12): identifier, alias and exact-label equality are complete and
indexed. The substring class (and label key equality) uses the per-domain
trigram index for mentions of >= 3 code points — plus records still waiting for
projection, so projection lag does not hide a recent record — and otherwise an
escaped bounded scan of at most 500 records (label and active aliases). The
index folds case, so every index hit is confirmed by exact containment. At most
500 index hits and the 500 newest pending records are examined. ``scan_capped``
means coverage was incomplete: an empty or short result is then not evidence
that no matching record exists.

``scoped_context`` is reserved for WP02's context builder. Results are
ordered by class, then record id, and are never ranked by text similarity.
The result reports ``truncated`` instead of a total count. Every call
authorizes ``search`` first; nothing outside the domain is consulted.
"""

from __future__ import annotations

from typing import Any

from prims.core.errors import PrimsError
from prims.service.query import CANDIDATE_MAX, SCAN_CAP, _fts, _fts_phrase, _limit, _query_text
from prims.service.records import _authorized_read, alias_key

CLASS_ORDER = ("identifier", "exact_alias", "substring")
MAX_SCAN = SCAN_CAP  # SC §12 / DS-09: substring scan capped at 500 rows examined (reported when reached)


def _aliases(conn, record_id: str) -> list[str]:
    return [a for (a,) in conn.execute("SELECT alias_text FROM record_alias WHERE record_id = ? AND "
                                       "alias_status = 'active'", (record_id,))]


def find_candidates(store, *, actor: Any, domain_id: Any, mention: Any, limit: Any = 20,
                    type_keys: Any = None) -> dict:
    limit = _limit(limit, CANDIDATE_MAX)
    text = _query_text(mention)
    if type_keys is not None and (not isinstance(type_keys, list) or not all(isinstance(t, str) for t in type_keys)
                                  or len(type_keys) > 32):
        raise PrimsError("QRY_INVALID", "type filter must be a list of type keys", field="type_keys")
    key = alias_key(text)
    conn = _authorized_read(store, actor, domain_id, "search")
    try:
        found: dict[str, str] = {}

        def add(rows, klass):
            for (record_id,) in rows:
                found.setdefault(record_id, klass)

        # Identifier: walk the domain's schemes (index skip-scan), one indexed probe per scheme.
        add(conn.execute("WITH RECURSIVE s(scheme) AS (SELECT (SELECT min(scheme) FROM identifier_claim WHERE "
                         "domain_id = ?1 AND claim_status = 'active') UNION ALL SELECT (SELECT min(scheme) FROM "
                         "identifier_claim WHERE domain_id = ?1 AND claim_status = 'active' AND scheme > s.scheme) "
                         "FROM s WHERE s.scheme IS NOT NULL) SELECT DISTINCT c.record_id FROM s CROSS JOIN "
                         "identifier_claim c ON c.domain_id = ?1 AND c.claim_status = 'active' AND c.scheme = s.scheme AND "
                         "c.normalized_value = ?2 ORDER BY c.record_id LIMIT ?3", (domain_id, text, MAX_SCAN)),
            "identifier")
        add(conn.execute("SELECT record_id FROM record_alias WHERE domain_id = ?1 AND alias_status = 'active' AND "
                         "alias_text = ?2 UNION SELECT record_id FROM record_alias WHERE domain_id = ?1 AND "
                         "alias_status = 'active' AND alias_norm = ?3 ORDER BY 1 LIMIT ?4",
                         (domain_id, text, key, MAX_SCAN)), "exact_alias")
        add(conn.execute("SELECT v.record_id FROM record_revision v INDEXED BY record_revision_label JOIN record r ON r.record_id = v.record_id AND "
                         "r.current_revision = v.revision WHERE v.domain_id = ? AND v.label = ? ORDER BY v.record_id "
                         "LIMIT ?", (domain_id, text, MAX_SCAN)), "exact_alias")
        if len(text) >= 3:
            table = _fts(conn, domain_id)
            hits = [r for (r,) in conn.execute(
                f"SELECT DISTINCT target_id FROM {table} WHERE {table} MATCH ? AND target_kind = 'record' LIMIT ?",
                (_fts_phrase(text), MAX_SCAN + 1))]
            # Newest pending first. The pending range (marker_seq > projected_through) bounds the work;
            # without the hint the planner walks every record marker of the domain in target order.
            pending = [r for (r, _s) in conn.execute(
                "SELECT m.target_id, max(m.marker_seq) AS s FROM projection_marker m INDEXED BY "
                "projection_marker_domain JOIN projection_state p "
                "USING (domain_id) WHERE m.domain_id = ? AND m.target_kind = 'record' AND m.marker_seq > "
                "p.projected_through GROUP BY m.target_id ORDER BY s DESC LIMIT ?", (domain_id, MAX_SCAN + 1))]
            scan_capped = len(hits) > MAX_SCAN or len(pending) > MAX_SCAN
            for record_id in dict.fromkeys(hits[:MAX_SCAN] + pending[:MAX_SCAN]):
                label = conn.execute("SELECT v.label FROM record r JOIN record_revision v ON v.record_id = "
                                     "r.record_id AND v.revision = r.current_revision WHERE r.record_id = ? AND "
                                     "r.domain_id = ?", (record_id, domain_id)).fetchone()
                if label is None:
                    continue
                aliases = _aliases(conn, record_id)
                if label[0] == text or alias_key(label[0]) == key:
                    found.setdefault(record_id, "exact_alias")
                elif text in label[0] or any(text in a for a in aliases):
                    found.setdefault(record_id, "substring")
            mode = "fts_trigram"
        else:
            labels = conn.execute("SELECT r.record_id, v.label FROM record r JOIN record_revision v ON v.record_id = "
                                  "r.record_id AND v.revision = r.current_revision WHERE r.domain_id = ? ORDER BY "
                                  "r.record_id LIMIT ?", (domain_id, MAX_SCAN + 1)).fetchall()
            scan_capped = len(labels) > MAX_SCAN
            for record_id, label in labels[:MAX_SCAN]:  # the same 500 records: label, then active aliases
                if label == text or alias_key(label) == key:
                    found.setdefault(record_id, "exact_alias")
                elif text in label or any(text in a for a in _aliases(conn, record_id)):
                    found.setdefault(record_id, "substring")
            mode = "bounded_scan"
        ranked = sorted(found.items(), key=lambda kv: (CLASS_ORDER.index(kv[1]), kv[0]))
        items = []
        for record_id, klass in ranked:
            row = conn.execute("SELECT r.type_key, r.current_revision, v.label FROM record r JOIN record_revision v ON "
                               "v.record_id = r.record_id AND v.revision = r.current_revision WHERE r.record_id = ?",
                               (record_id,)).fetchone()
            if type_keys is not None and row[0] not in type_keys:
                continue
            items.append({"object_id": record_id, "revision": row[1], "match_class": klass, "type": row[0],
                          "label": row[2]})
            if len(items) > limit:
                break
    finally:
        conn.execute("ROLLBACK")
    return {"items": items[:limit], "truncated": len(items) > limit or scan_capped, "scan_capped": scan_capped,
            "mode": mode}
