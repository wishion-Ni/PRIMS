"""Bounded candidate lookup for record resolution (DS-09 §5; SC §12 match classes; D-05).

Given a mention, return at most ``limit`` current record revisions of one
authorized domain, each tagged with the strongest match class and how it
matched:

1. ``identifier``  — an active identifier claim's value equals the mention exactly
                     (``match_basis: exact``);
2. ``exact_alias`` — an active alias or the current label equals the mention exactly
                     (``exact``), or an active alias's derived lookup key (NFKC + casefold +
                     collapsed spaces) equals the mention's key (``normalized_key``; a derived
                     comparison, never a claim that the scientific symbols are identical);
3. ``substring``   — the mention occurs, exactly and unfolded, in a current label or an
                     active alias (``exact``).

Every query applies the authorized domain, active/current status and the
requested type filter *before* its row limit (RP01 F-01).

Coverage (DS-09 §5.3, reported in ``coverage``):

- Equality classes are complete and indexed: each source is read in record-id
  order (distinct ids) with ``limit + 1`` rows, which detects omitted results. Once the
  stronger classes alone hold more than a page, weaker classes cannot change the
  page and are not searched (``truncated`` says more exist).
- The substring class examines at most 500 candidates: for mentions of >= 3 code
  points the per-domain trigram index (case-folded, derived; every hit is
  confirmed by exact containment) plus the 500 newest records still pending
  projection; shorter mentions use an escaped bounded scan of the first 500
  records (of the requested types) by id. If more existed, ``scan_capped`` is
  true and ``complete_within_scope`` false: an empty or short page is then not
  evidence that no matching record exists.
- Equality of a *label's* derived key is checked only inside the examined
  substring set (no index; R-20/F-07) and is declared in ``unsupported_modes``.

``truncated`` means the page omits matches (more exist, or coverage was
capped); ``scan_capped`` means coverage was incomplete. ``scoped_context`` is
reserved for WP02's context builder. Results are ordered by class, then record
id, never by text similarity. Every call authorizes ``search`` first; nothing
outside the domain is consulted or counted.
"""

from __future__ import annotations

from typing import Any

from prims.core.errors import PrimsError
from prims.service.query import CANDIDATE_MAX, SCAN_CAP, _fts, _fts_phrase, _limit, _query_text
from prims.service.records import _authorized_read, alias_key

CLASS_ORDER = ("identifier", "exact_alias", "substring")
MAX_SCAN = SCAN_CAP  # SC §12 / DS-09: substring examination capped at 500 candidates (reported when reached)
MAX_TYPES = 32
#: Modes the lookup declares it does not cover completely (DS-09 §5.4 ``unsupported_modes``).
UNSUPPORTED_MODES = ("label_normalized_key_index",)


SEARCHED_FIELDS = ("identifier", "alias", "label")


def _matched_value(text: str, key: str, field: str, basis: str, label: str, aliases: list) -> str:
    """The stored value that matched (R02-09D): the identifier's normalized value (equal to the mention),
    the label, or the stored alias: the exact one, else the first (sorted) normalized-key or containing one."""
    if field == "identifier":
        return text
    if field == "label" or not aliases:
        return label
    if basis == "exact" and text in aliases:
        return text
    for alias in aliases:
        if alias_key(alias) == key if basis == "normalized_key" else text in alias:
            return alias
    return label


def _aliases(conn, record_id: str) -> list[str]:
    return [a for (a,) in conn.execute("SELECT alias_text FROM record_alias WHERE record_id = ? AND "
                                       "alias_status = 'active'", (record_id,))]


def _type_keys(type_keys: Any) -> tuple[str, ...] | None:
    if type_keys is None:
        return None
    if not isinstance(type_keys, list) or not type_keys or len(type_keys) > MAX_TYPES or \
            not all(isinstance(t, str) and 0 < len(t) <= 64 for t in type_keys):
        raise PrimsError("QRY_INVALID", "type filter must be a non-empty list of type keys", field="type_keys")
    return tuple(sorted(set(type_keys)))


def find_candidates(store, *, actor: Any, domain_id: Any, mention: Any, limit: Any = 20,
                    type_keys: Any = None) -> dict:
    limit = _limit(limit, CANDIDATE_MAX)
    text = _query_text(mention)
    types = _type_keys(type_keys)
    key = alias_key(text)
    need = limit + 1  # one row past the page detects omitted results
    typed = "" if types is None else f" AND r.type_key IN ({','.join('?' * len(types))})"
    targs = () if types is None else types
    conn = _authorized_read(store, actor, domain_id, "search")
    try:
        found: dict[str, tuple[str, str, str]] = {}   # record_id -> (class, matched field, basis)
        searched: list[str] = []

        def add(rows, klass, field, basis):
            for (record_id,) in rows:
                found.setdefault(record_id, (klass, field, basis))

        def full() -> bool:
            return len(found) >= need

        # Identifier: the domain's schemes by index skip-scan, then one ordered probe per scheme that returns at
        # most ``need`` *distinct* records in record-id order: one record's claims in several issuer namespaces
        # are adjacent in the index and collapse before the limit (RP02 R02-04), so repeated claims cannot use
        # up the allowance and hide other records. The merged, de-duplicated first ``need`` ids form the page.
        schemes = [sc for (sc,) in conn.execute(
            "WITH RECURSIVE s(scheme) AS (SELECT (SELECT min(scheme) FROM identifier_claim WHERE domain_id = ? AND "
            "claim_status = 'active') UNION ALL SELECT (SELECT min(scheme) FROM identifier_claim WHERE domain_id = ? "
            "AND claim_status = 'active' AND scheme > s.scheme) FROM s WHERE s.scheme IS NOT NULL) "
            "SELECT scheme FROM s WHERE scheme IS NOT NULL", (domain_id, domain_id))]
        ids: set = set()
        for scheme in schemes:
            ids.update(r for (r,) in conn.execute(
                "SELECT DISTINCT c.record_id FROM identifier_claim c JOIN record r ON r.record_id = c.record_id AND "
                f"r.domain_id = c.domain_id{typed} WHERE c.domain_id = ? AND c.claim_status = 'active' AND "
                "c.scheme = ? AND c.normalized_value = ? ORDER BY c.record_id LIMIT ?",
                (*targs, domain_id, scheme, text, need)))
        add([(r,) for r in sorted(ids)[:need]], "identifier", "identifier", "exact")
        searched.append("identifier_exact")
        if not full():
            add(conn.execute("SELECT DISTINCT a.record_id FROM record_alias a JOIN record r ON r.record_id = a.record_id "
                             "AND r.domain_id = a.domain_id WHERE a.domain_id = ? AND a.alias_status = 'active' AND "
                             f"a.alias_text = ?{typed} ORDER BY a.record_id LIMIT ?",
                             (domain_id, text, *targs, need)), "exact_alias", "alias", "exact")
            add(conn.execute("SELECT v.record_id FROM record_revision v INDEXED BY record_revision_label JOIN record r "
                             "ON r.record_id = v.record_id AND r.current_revision = v.revision WHERE v.domain_id = ? "
                             f"AND v.label = ?{typed} ORDER BY v.record_id LIMIT ?",
                             (domain_id, text, *targs, need)), "exact_alias", "label", "exact")
            add(conn.execute("SELECT DISTINCT a.record_id FROM record_alias a JOIN record r ON r.record_id = a.record_id "
                             "AND r.domain_id = a.domain_id WHERE a.domain_id = ? AND a.alias_status = 'active' AND "
                             f"a.alias_norm = ?{typed} ORDER BY a.record_id LIMIT ?",
                             (domain_id, key, *targs, need)), "exact_alias", "alias", "normalized_key")
            searched += ["alias_exact", "label_exact", "alias_normalized_key"]
        scan_capped = False
        mode = "fts_trigram" if len(text) >= 3 else "bounded_scan"
        if not full():
            if mode == "fts_trigram":
                table = _fts(conn, domain_id)
                hits = [r for (r,) in conn.execute(
                    f"SELECT DISTINCT f.target_id FROM {table} f JOIN record r ON r.record_id = f.target_id AND "
                    f"r.domain_id = ?{typed} WHERE {table} MATCH ? AND f.target_kind = 'record' LIMIT ?",
                    (domain_id, *targs, _fts_phrase(text), MAX_SCAN + 1))]
                # Newest pending first, read from the pending range only (marker_seq > projected_through).
                pending = [r for (r, _s) in conn.execute(
                    "SELECT m.target_id, max(m.marker_seq) AS s FROM projection_marker m INDEXED BY "
                    "projection_marker_domain JOIN projection_state p USING (domain_id) JOIN record r ON "
                    f"r.record_id = m.target_id AND r.domain_id = m.domain_id{typed} WHERE m.domain_id = ? AND "
                    "m.target_kind = 'record' AND m.marker_seq > p.projected_through GROUP BY m.target_id "
                    "ORDER BY s DESC LIMIT ?", (*targs, domain_id, MAX_SCAN + 1))]
                scan_capped = len(hits) > MAX_SCAN or len(pending) > MAX_SCAN
                examined = list(dict.fromkeys(hits[:MAX_SCAN] + pending[:MAX_SCAN]))
                rows = []
                for record_id in examined:
                    label = conn.execute("SELECT v.label FROM record r JOIN record_revision v ON v.record_id = "
                                         "r.record_id AND v.revision = r.current_revision WHERE r.record_id = ? AND "
                                         "r.domain_id = ?", (record_id, domain_id)).fetchone()
                    if label is not None:
                        rows.append((record_id, label[0]))
            else:
                if types is None:
                    rows = conn.execute("SELECT r.record_id, v.label FROM record r JOIN record_revision v ON "
                                        "v.record_id = r.record_id AND v.revision = r.current_revision WHERE "
                                        "r.domain_id = ? ORDER BY r.record_id LIMIT ?",
                                        (domain_id, MAX_SCAN + 1)).fetchall()
                else:  # the first 500 records *of the requested types* by id: one ordered probe per type
                    rows = sorted(row for t in types for row in conn.execute(
                        "SELECT r.record_id, v.label FROM record r JOIN record_revision v ON v.record_id = "
                        "r.record_id AND v.revision = r.current_revision WHERE r.domain_id = ? AND r.type_key = ? "
                        "ORDER BY r.record_id LIMIT ?", (domain_id, t, MAX_SCAN + 1)))[:MAX_SCAN + 1]
                scan_capped = len(rows) > MAX_SCAN
                rows = rows[:MAX_SCAN]
            for record_id, label in rows:  # label, then active aliases, exact unfolded containment
                if label == text:
                    found.setdefault(record_id, ("exact_alias", "label", "exact"))
                elif alias_key(label) == key:
                    found.setdefault(record_id, ("exact_alias", "label", "normalized_key"))
                elif text in label:
                    found.setdefault(record_id, ("substring", "label", "exact"))
                elif any(text in a for a in _aliases(conn, record_id)):
                    found.setdefault(record_id, ("substring", "alias", "exact"))
            searched.append("substring_" + mode)
        ranked = sorted(found.items(), key=lambda kv: (CLASS_ORDER.index(kv[1][0]), kv[0]))[:need]
        per_class: dict = {}
        for klass, _f, _b in found.values():
            per_class[klass] = per_class.get(klass, 0) + 1
        items = []
        for record_id, (klass, field, basis) in ranked:
            # One snapshot read: the exact current revision, its label and active aliases (R02-09D).
            row = conn.execute("SELECT r.type_key, r.current_revision, v.label FROM record r JOIN record_revision v ON "
                               "v.record_id = r.record_id AND v.revision = r.current_revision WHERE r.record_id = ?",
                               (record_id,)).fetchone()
            aliases = sorted(_aliases(conn, record_id))
            flags = []
            if per_class[klass] > 1:
                flags.append("multiple_matches")
            if basis == "normalized_key":
                flags.append("normalized_match")
            if klass == "substring":
                flags.append("substring_only")
            items.append({"object_id": record_id, "revision": row[1], "match_class": klass, "matched_field": field,
                          "match_basis": basis, "type": row[0], "label": row[2], "aliases": aliases,
                          "matched_value": _matched_value(text, key, field, basis, row[2], aliases),
                          "ambiguity_flags": flags})
    finally:
        conn.execute("ROLLBACK")
    truncated = len(items) > limit or scan_capped
    return {"items": items[:limit], "truncated": truncated, "scan_capped": scan_capped, "mode": mode,
            "coverage": {"scope": domain_id, "searched_fields": list(SEARCHED_FIELDS), "searched_modes": searched,
                         "complete_within_scope": not scan_capped,
                         "truncated": truncated, "unsupported_modes": list(UNSUPPORTED_MODES)}}
