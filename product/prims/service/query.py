"""Source-linked query, stream paging and the derived FTS projection (SC §12; T-PROJ; D-05).

Every call authorizes (``read`` or ``search``) inside its read transaction
before touching content; each page is reauthorized. Results never include
other domains, totals across domains, or rows the caller cannot read.

The per-domain FTS5 trigram tables are derived and asynchronous: writes
append ``projection_marker`` rows; :func:`refresh_projection` indexes the
latest revision of each marked target and advances ``projection_state``.
Search reports ``projection_lag`` (markers not yet indexed) instead of
pretending completeness. Queries shorter than the trigram width use a
bounded exact substring scan over current source revisions.
"""

from __future__ import annotations

from typing import Any

from prims.core import canonical
from prims.core.errors import PrimsError
from prims.core.ids import is_id
from prims.service.records import _authorized_read
from prims.store import authority as auth
from prims.store import kernel_guard
from prims.store import schema
from prims.store.lifecycle import Store, fmt_utc

#: Page maxima (DS-09 §9 / DS-10 §3.3: stream page default 50, maximum 200; candidate page default 20,
#: maximum 50). Source search has no contract page size; it uses an interim maximum of 100.
STREAM_MAX = 200
CANDIDATE_MAX = 50
SEARCH_MAX = 100
MAX_PAGE = SEARCH_MAX
#: Rows a short-query (< 3 code points) bounded scan may examine (SC §12: "bounded scan capped at 500").
SCAN_CAP = 500
MAX_QUERY = 200
PREVIEW = 200
MAX_INT = (1 << 63) - 1


def _limit(limit: Any, maximum: int = SEARCH_MAX) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= maximum:
        raise PrimsError("QRY_INVALID", "limit is outside the page bounds", field="limit", limit=maximum)
    return limit


def _int_param(value: Any, field: str, minimum: int) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or not minimum <= value <= MAX_INT:
        raise PrimsError("QRY_INVALID", "invalid integer parameter", field=field)
    return value


def _query_text(text: Any) -> str:
    if (not isinstance(text, str) or not text.strip() or len(text) > MAX_QUERY or "\x00" in text
            or not canonical.is_scalar_text(text)):  # lone surrogates cannot be matched or bound
        raise PrimsError("QRY_INVALID", "query text must be 1..200 characters", field="query", limit=MAX_QUERY)
    return text


def _source_row_view(row, *, full: bool) -> dict:
    (source_id, revision, channel, mode, text, sha, language, captured_at, literal, clock, recorded_utc, seq,
     event_time, declared, base, reason) = row
    view = {"source_id": source_id, "revision": revision, "channel": channel, "submission_mode": mode,
            "text_sha256": sha, "language": language, "clock_status": clock, "recorded_utc": recorded_utc,
            "recorded_seq": seq}
    view["text" if full else "preview"] = text if full else text[:PREVIEW]
    if not full:
        view["preview_truncated"] = len(text) > PREVIEW
    if captured_at is not None:
        view["captured_at"] = captured_at
    if literal is not None:
        view["captured_literal"] = literal
    if full:
        view["trusted_capture_time"] = captured_at if clock == "device_clock" else None
        if event_time is not None:
            view["event_time_expression"] = canonical.strict_loads(event_time.encode("utf-8"))
        if declared is not None:
            view["declared_context"] = canonical.strict_loads(declared.encode("utf-8"))
        if base is not None:
            view["base_revision"] = base
            view["correction_reason"] = reason
    return view


_SOURCE_COLS = ("s.source_id, s.revision, s.channel, s.submission_mode, s.original_text, s.text_sha256, s.language, "
                "s.captured_at, s.captured_literal, s.clock_status, s.recorded_utc, s.recorded_seq, s.event_time_expr, "
                "s.declared_context, s.base_revision, s.correction_reason")


def get_source(store: Store, *, actor: Any, domain_id: Any, source_id: Any, revision: Any = None) -> dict:
    if revision is not None:
        _int_param(revision, "revision", 1)
    conn = _authorized_read(store, actor, domain_id)
    try:
        row = None
        if is_id(source_id):
            if revision is None:
                row = conn.execute(f"SELECT {_SOURCE_COLS} FROM source_capture s WHERE s.source_id = ? AND "
                                   "s.domain_id = ? ORDER BY s.revision DESC LIMIT 1", (source_id, domain_id)).fetchone()
            else:
                row = conn.execute(f"SELECT {_SOURCE_COLS} FROM source_capture s WHERE s.source_id = ? AND "
                                   "s.domain_id = ? AND s.revision = ?", (source_id, domain_id, revision)).fetchone()
        latest = conn.execute("SELECT max(revision) FROM source_capture WHERE source_id = ? AND domain_id = ?",
                              (source_id, domain_id)).fetchone()[0] if row else None
    finally:
        conn.execute("ROLLBACK")
    if row is None:
        raise auth.deny()
    view = _source_row_view(row, full=True)
    view["latest_revision"] = latest
    view["is_latest"] = view["revision"] == latest
    return view


def list_stream(store: Store, *, actor: Any, domain_id: Any, after_seq: Any = 0, limit: Any = 50) -> dict:
    """Stream page ordered by durable recording sequence (never by asserted capture time)."""
    limit = _limit(limit, STREAM_MAX)
    _int_param(after_seq, "after_seq", 0)
    conn = _authorized_read(store, actor, domain_id)
    try:
        rows = conn.execute(
            f"SELECT {_SOURCE_COLS} FROM source_capture s WHERE s.domain_id = ? AND s.recorded_seq > ? AND "
            "s.revision = (SELECT max(revision) FROM source_capture t WHERE t.source_id = s.source_id) "
            "ORDER BY s.recorded_seq LIMIT ?", (domain_id, after_seq, limit + 1)).fetchall()
    finally:
        conn.execute("ROLLBACK")
    items = [_source_row_view(r, full=False) for r in rows[:limit]]
    return {"items": items, "next_after_seq": items[-1]["recorded_seq"] if len(rows) > limit else None}


# ---------------------------------------------------------------------------
# Projection (derived)


def _fts(conn, domain_id: str) -> str:
    ordinal = conn.execute("SELECT domain_ordinal FROM domain WHERE domain_id = ?", (domain_id,)).fetchone()[0]
    return schema.fts_table_name(ordinal)


#: FTS rowids of one projected marker: ``marker_seq * FTS_SLOTS + slot`` (slot 0 = text/label, then aliases).
FTS_SLOTS = 64


def refresh_projection(store: Store, *, actor: Any, batch: int = 500) -> dict:
    """Index pending markers for every domain (derived rows only; no commit-log entry).

    Derived rows are still writes: a read-only, held, retired or inspection store refuses (AUT-04).
    Each marker's rows get rowids derived from its ``marker_seq``; projecting a newer marker for
    the same target deletes exactly the rowid range of the target's previous marker, so the cost
    per marker does not depend on the size of the index.

    Authority (RP02 R02-08): the run is genesis-Owner-only Store-wide maintenance, and each domain
    is processed only while the same actor currently holds ``read`` and ``search`` there. The check
    runs before any marker, source text or record label of that domain is read. A domain that is
    unauthorized, restricted, retired or held by its authority keeps its markers pending, so its
    searches keep reporting incomplete coverage. The result counts only processed domains and
    reports nothing per domain.
    """
    store.require_writable()
    kernel_guard.guard_of(store).require_idle()
    conn = store.conn
    done = {}
    now = store.now()
    conn.execute("BEGIN IMMEDIATE")
    try:
        meta = conn.execute("SELECT s.store_instance_id, s.current_lineage_id, s.store_role, d.designation_state "
                            "FROM store_meta s JOIN writer_designation d ON d.lineage_id = s.current_lineage_id"
                            ).fetchone()
        if meta[:2] != (store.identity.store_instance_id, store.identity.lineage_id):
            raise PrimsError("STORE_WRITER_IDENTITY_CHANGED", "the store identity changed while open")
        if meta[2:] != ("primary", "active"):
            raise PrimsError("STORE_NOT_WRITABLE", "the writer designation does not admit writes", state=meta[3])
        auth.authorize_owner(conn, actor)  # Store-wide maintenance; its count spans every domain (RP01 F-03)
        for domain_id, through in conn.execute("SELECT domain_id, projected_through FROM projection_state").fetchall():
            if not _may_project(conn, actor, domain_id, now):
                continue  # stays pending; nothing of the domain is read
            table = _fts(conn, domain_id)
            markers = conn.execute("SELECT marker_seq, target_kind, target_id FROM projection_marker WHERE "
                                   "domain_id = ? AND marker_seq > ? ORDER BY marker_seq LIMIT ?",
                                   (domain_id, through, batch)).fetchall()
            insert = (f"INSERT INTO {table}(rowid, body, target_kind, target_id, target_revision, field) "
                      "VALUES (?, ?, ?, ?, ?, ?)")
            for marker_seq, kind, target_id in markers:
                prev = conn.execute("SELECT max(marker_seq) FROM projection_marker WHERE domain_id = ? AND "
                                    "target_kind = ? AND target_id = ? AND marker_seq < ?",
                                    (domain_id, kind, target_id, marker_seq)).fetchone()[0]
                if prev is not None:  # every earlier marker is projected: remove the target's previous rows
                    conn.execute(f"DELETE FROM {table} WHERE rowid BETWEEN ? AND ?",
                                 (prev * FTS_SLOTS, prev * FTS_SLOTS + FTS_SLOTS - 1))
                base = marker_seq * FTS_SLOTS
                if kind == "source":
                    rev, text = conn.execute("SELECT revision, original_text FROM source_capture WHERE source_id = ? "
                                             "ORDER BY revision DESC LIMIT 1", (target_id,)).fetchone()
                    conn.execute(insert, (base, text, "source", target_id, rev, "text"))
                else:
                    rev, label = conn.execute("SELECT r.current_revision, v.label FROM record r JOIN record_revision v "
                                              "ON v.record_id = r.record_id AND v.revision = r.current_revision WHERE "
                                              "r.record_id = ?", (target_id,)).fetchone()
                    aliases = [a for (a,) in conn.execute("SELECT alias_text FROM record_alias WHERE record_id = ? AND "
                                                          "alias_status = 'active' ORDER BY alias_text", (target_id,))]
                    if len(aliases) >= FTS_SLOTS:  # records allow at most 32 aliases (MAX_ALIASES)
                        raise PrimsError("STORE_CONSTRAINT", "too many aliases to project", rule="FTS_SLOTS")
                    conn.execute(insert, (base, label, "record", target_id, rev, "label"))
                    for slot, alias in enumerate(aliases, start=1):
                        conn.execute(insert, (base + slot, alias, "record", target_id, rev, "alias"))
                through = marker_seq
            if markers:
                conn.execute("UPDATE projection_state SET projected_through = ?, updated_utc = ? WHERE domain_id = ?",
                             (through, fmt_utc(store.now()), domain_id))
                done[domain_id] = len(markers)
        conn.execute("COMMIT")
    except BaseException:
        if conn.in_transaction:
            conn.execute("ROLLBACK")
        raise
    return {"indexed": sum(done.values())}


def _may_project(conn, actor: Any, domain_id: str, now) -> bool:
    """Current read and search in the domain (R02-08); a denial or an authority hold skips the domain."""
    try:
        auth.authorize(conn, actor, domain_id, "read", now=now)
        auth.authorize(conn, actor, domain_id, "search", now=now)
    except PrimsError as exc:
        if exc.outcome in ("denied", "held"):
            return False
        raise
    return True


def projection_lag(conn, domain_id: str) -> int:
    return conn.execute("SELECT count(*) FROM projection_marker m JOIN projection_state p USING (domain_id) WHERE "
                        "m.domain_id = ? AND m.marker_seq > p.projected_through", (domain_id,)).fetchone()[0]


def _fts_phrase(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def search_sources(store: Store, *, actor: Any, domain_id: Any, query: Any, limit: Any = 20) -> dict:
    """Substring search over source text in one authorized domain (RP01 F-05/F-06).

    Every item states the revision whose text matched (``revision``), the source's
    ``current_revision`` and ``is_current``: an index hit on a superseded revision
    (the correction is not projected yet) is returned as that exact historical
    revision, never as the current one. ``match_basis`` says what matched:
    ``exact_substring`` (the stored text contains the query exactly), or
    ``case_folded_index`` (the derived trigram index matched after case folding;
    no exact-symbol claim), or ``exact_substring_scan`` (short queries: an exact
    ``instr`` scan of at most 500 current revisions). Authoritative text is never
    normalized. ``coverage.complete_within_scope`` is false while projection lags
    or the scan is capped: an unprojected source is not a nonexistent one.
    """
    limit = _limit(limit)
    text = _query_text(query)
    scan_capped = False
    conn = _authorized_read(store, actor, domain_id, "search")
    try:
        if len(text) >= 3:
            table = _fts(conn, domain_id)
            rows = conn.execute(f"SELECT target_id, target_revision FROM {table} WHERE {table} MATCH ? AND "
                                "target_kind = 'source' ORDER BY rowid LIMIT ?", (_fts_phrase(text), limit + 1)).fetchall()
            mode = "fts_trigram"
        else:
            # Examine at most SCAN_CAP current sources (newest first); report when the cap was reached.
            scanned = conn.execute("SELECT s.source_id, s.revision, s.recorded_seq, instr(s.original_text, ?) > 0 "
                                   "FROM source_capture s WHERE s.domain_id = ? AND s.revision = (SELECT "
                                   "max(revision) FROM source_capture t WHERE t.source_id = s.source_id) "
                                   "ORDER BY s.recorded_seq DESC LIMIT ?", (text, domain_id, SCAN_CAP + 1)).fetchall()
            scan_capped = len(scanned) > SCAN_CAP
            rows = [(sid, rev) for sid, rev, _seq, hit in reversed(scanned[:SCAN_CAP]) if hit]  # oldest first
            mode = "bounded_scan"
        lag = projection_lag(conn, domain_id) if mode == "fts_trigram" else 0
        items = []
        for source_id, revision in rows[:limit]:
            r = conn.execute(f"SELECT {_SOURCE_COLS}, instr(s.original_text, ?) > 0, (SELECT max(t.revision) FROM "
                             "source_capture t WHERE t.source_id = s.source_id) FROM source_capture s WHERE "
                             "s.source_id = ? AND s.revision = ?", (text, source_id, revision)).fetchone()
            view = _source_row_view(r[:-2], full=False)
            exact, current = bool(r[-2]), r[-1]
            view["current_revision"] = current
            view["is_current"] = revision == current
            view["match_basis"] = ("exact_substring_scan" if mode == "bounded_scan" else
                                   "exact_substring" if exact else "case_folded_index")
            items.append(view)
    finally:
        conn.execute("ROLLBACK")
    truncated = len(rows) > limit or scan_capped
    out = {"items": items, "truncated": truncated, "mode": mode, "projection_lag": lag,
           "coverage": {"scope": "domain_sources", "searched_fields": ["text"], "searched_modes": [mode],
                        "complete_within_scope": not scan_capped and lag == 0, "truncated": truncated,
                        "unsupported_modes": [], "stale_items": sum(not i["is_current"] for i in items)}}
    if mode == "bounded_scan":
        out["scan_capped"] = scan_capped
    return out
