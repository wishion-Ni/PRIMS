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
from prims.store import schema
from prims.store.lifecycle import Store, fmt_utc

MAX_PAGE = 100
MAX_QUERY = 200
PREVIEW = 200


def _limit(limit: Any) -> int:
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= MAX_PAGE:
        raise PrimsError("QRY_INVALID", "limit must be an integer in 1..100", field="limit", limit=MAX_PAGE)
    return limit


def _query_text(text: Any) -> str:
    if not isinstance(text, str) or not text.strip() or len(text) > MAX_QUERY or "\x00" in text:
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
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int) or revision < 1):
        raise PrimsError("QRY_INVALID", "invalid revision", field="revision")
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
    limit = _limit(limit)
    if isinstance(after_seq, bool) or not isinstance(after_seq, int) or after_seq < 0:
        raise PrimsError("QRY_INVALID", "invalid cursor", field="after_seq")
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


def refresh_projection(store: Store, *, batch: int = 500) -> dict:
    """Index pending markers for every domain (derived rows only; no commit-log entry)."""
    store.require_open()
    conn = store.conn
    done = {}
    conn.execute("BEGIN IMMEDIATE")
    try:
        for domain_id, through in conn.execute("SELECT domain_id, projected_through FROM projection_state").fetchall():
            table = _fts(conn, domain_id)
            markers = conn.execute("SELECT marker_seq, target_kind, target_id FROM projection_marker WHERE "
                                   "domain_id = ? AND marker_seq > ? ORDER BY marker_seq LIMIT ?",
                                   (domain_id, through, batch)).fetchall()
            for marker_seq, kind, target_id in markers:
                conn.execute(f"DELETE FROM {table} WHERE target_kind = ? AND target_id = ?", (kind, target_id))
                if kind == "source":
                    rev, text = conn.execute("SELECT revision, original_text FROM source_capture WHERE source_id = ? "
                                             "ORDER BY revision DESC LIMIT 1", (target_id,)).fetchone()
                    conn.execute(f"INSERT INTO {table}(body, target_kind, target_id, target_revision, field) VALUES "
                                 "(?, 'source', ?, ?, 'text')", (text, target_id, rev))
                else:
                    rev, label = conn.execute("SELECT r.current_revision, v.label FROM record r JOIN record_revision v "
                                              "ON v.record_id = r.record_id AND v.revision = r.current_revision WHERE "
                                              "r.record_id = ?", (target_id,)).fetchone()
                    conn.execute(f"INSERT INTO {table}(body, target_kind, target_id, target_revision, field) VALUES "
                                 "(?, 'record', ?, ?, 'label')", (label, target_id, rev))
                    for (alias,) in conn.execute("SELECT alias_text FROM record_alias WHERE record_id = ? AND "
                                                 "alias_status = 'active'", (target_id,)).fetchall():
                        conn.execute(f"INSERT INTO {table}(body, target_kind, target_id, target_revision, field) "
                                     "VALUES (?, 'record', ?, ?, 'alias')", (alias, target_id, rev))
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


def projection_lag(conn, domain_id: str) -> int:
    return conn.execute("SELECT count(*) FROM projection_marker m JOIN projection_state p USING (domain_id) WHERE "
                        "m.domain_id = ? AND m.marker_seq > p.projected_through", (domain_id,)).fetchone()[0]


def _fts_phrase(text: str) -> str:
    return '"' + text.replace('"', '""') + '"'


def search_sources(store: Store, *, actor: Any, domain_id: Any, query: Any, limit: Any = 20) -> dict:
    """Substring search over current source text in one authorized domain."""
    limit = _limit(limit)
    text = _query_text(query)
    conn = _authorized_read(store, actor, domain_id, "search")
    try:
        if len(text) >= 3:
            table = _fts(conn, domain_id)
            rows = conn.execute(f"SELECT target_id, target_revision FROM {table} WHERE {table} MATCH ? AND "
                                "target_kind = 'source' ORDER BY rowid LIMIT ?", (_fts_phrase(text), limit + 1)).fetchall()
            mode = "fts_trigram"
        else:
            rows = conn.execute("SELECT s.source_id, s.revision FROM source_capture s WHERE s.domain_id = ? AND "
                                "s.revision = (SELECT max(revision) FROM source_capture t WHERE t.source_id = "
                                "s.source_id) AND instr(s.original_text, ?) > 0 ORDER BY s.recorded_seq LIMIT ?",
                                (domain_id, text, limit + 1)).fetchall()
            mode = "bounded_scan"
        lag = projection_lag(conn, domain_id) if mode == "fts_trigram" else 0
        items = []
        for source_id, revision in rows[:limit]:
            r = conn.execute(f"SELECT {_SOURCE_COLS} FROM source_capture s WHERE s.source_id = ? AND s.revision = ?",
                             (source_id, revision)).fetchone()
            items.append(_source_row_view(r, full=False))
    finally:
        conn.execute("ROLLBACK")
    return {"items": items, "truncated": len(rows) > limit, "mode": mode, "projection_lag": lag}
