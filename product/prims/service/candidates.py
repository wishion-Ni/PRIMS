"""Bounded candidate lookup for record resolution (SC §8.3 match classes; D-05).

Given a mention, return at most ``limit`` current record revisions of one
authorized domain, each tagged with the strongest match class:

1. ``identifier``    — an active identifier claim's normalized value equals the mention exactly;
2. ``exact_alias``   — an active alias or the current label equals the mention exactly,
                       or their derived lookup keys (NFKC + casefold + collapsed spaces) are equal;
3. ``substring``     — the mention occurs in a current label or active alias.

Coverage (SC §12): identifier, alias and exact-label equality are complete. The
substring class uses the per-domain trigram index for mentions of >= 3 code
points — plus records still waiting for projection, so projection lag never
hides a record — and an escaped bounded scan of at most 500 labels otherwise.
The index folds case, so every index hit is confirmed by exact containment.
At most 500 index hits and the 500 newest pending records are examined (``scan_capped``).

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

        add(conn.execute("SELECT DISTINCT record_id FROM identifier_claim WHERE domain_id = ? AND claim_status = "
                         "'active' AND normalized_value = ? ORDER BY record_id LIMIT ?",
                         (domain_id, text, MAX_SCAN)), "identifier")
        add(conn.execute("SELECT DISTINCT record_id FROM record_alias WHERE domain_id = ? AND alias_status = 'active' "
                         "AND (alias_text = ? OR alias_norm = ?) ORDER BY record_id LIMIT ?",
                         (domain_id, text, key, MAX_SCAN)), "exact_alias")
        add(conn.execute("SELECT r.record_id FROM record r JOIN record_revision v ON v.record_id = r.record_id AND "
                         "v.revision = r.current_revision WHERE r.domain_id = ? AND v.label = ? ORDER BY r.record_id "
                         "LIMIT ?", (domain_id, text, MAX_SCAN)), "exact_alias")
        if len(text) >= 3:
            table = _fts(conn, domain_id)
            hits = [r for (r,) in conn.execute(
                f"SELECT DISTINCT target_id FROM {table} WHERE {table} MATCH ? AND target_kind = 'record' LIMIT ?",
                (_fts_phrase(text), MAX_SCAN + 1))]
            pending = [r for (r, _s) in conn.execute(  # newest pending first
                "SELECT m.target_id, max(m.marker_seq) AS s FROM projection_marker m JOIN projection_state p "
                "USING (domain_id) WHERE m.domain_id = ? AND m.target_kind = 'record' AND m.marker_seq > "
                "p.projected_through GROUP BY m.target_id ORDER BY s DESC LIMIT ?", (domain_id, MAX_SCAN + 1))]
            scan_capped = len(hits) > MAX_SCAN or len(pending) > MAX_SCAN
            for record_id in dict.fromkeys(hits[:MAX_SCAN] + pending[:MAX_SCAN]):
                label = conn.execute("SELECT v.label FROM record r JOIN record_revision v ON v.record_id = "
                                     "r.record_id AND v.revision = r.current_revision WHERE r.record_id = ? AND "
                                     "r.domain_id = ?", (record_id, domain_id)).fetchone()
                if label is None:
                    continue
                aliases = [a for (a,) in conn.execute("SELECT alias_text FROM record_alias WHERE record_id = ? AND "
                                                      "alias_status = 'active'", (record_id,))]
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
            for record_id, label in labels[:MAX_SCAN]:
                if label == text or alias_key(label) == key:
                    found.setdefault(record_id, "exact_alias")
            for record_id, label in labels[:MAX_SCAN]:
                if text in label:
                    found.setdefault(record_id, "substring")
            add(conn.execute("SELECT DISTINCT record_id FROM record_alias WHERE domain_id = ? AND alias_status = "
                             "'active' AND instr(alias_text, ?) > 0 ORDER BY record_id LIMIT ?",
                             (domain_id, text, MAX_SCAN)), "substring")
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
