"""Integrity checks: schema identity, pointer recomputation, digests, incidents (SC §11).

Checks never repair. A mismatch is reported (and, on open, turns the store
``held``); repair is an explicit, reviewed operation (I-2 for anything that
needs restore/promotion).
"""

from __future__ import annotations

import sqlite3
from functools import lru_cache

from prims.core import canonical
from prims.store import schema

#: Bounds for re-reading canonical bytes the store itself wrote (larger than wire V1 bounds).
STORED_LIMITS = canonical.Limits(max_bytes=1 << 20, max_depth=24, max_object_keys=4096, max_list_items=100000,
                                 max_string=20000)

#: Digest domain per receipt kind: the kernel's receipt profiles (schema name and digest domain are separate).
RECEIPT_DOMAINS = {kind: profile.digest_domain for kind, profile in schema.RECEIPT_PROFILES.items()}


@lru_cache(maxsize=1)
def expected_schema_objects() -> frozenset:
    probe = sqlite3.connect(":memory:")
    try:
        probe.execute("BEGIN")
        schema.apply_schema(probe)
        probe.execute("COMMIT")
        return frozenset(_objects(probe))
    finally:
        probe.close()


def _is_fts(name: str, tbl: str) -> bool:
    return name.startswith("fts_d") or tbl.startswith("fts_d") or name.startswith("sqlite_autoindex_fts_d")


def _objects(conn: sqlite3.Connection):
    for typ, name, tbl, sql in conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"):
        if name.startswith("sqlite_") or _is_fts(name, tbl):
            continue
        yield (typ, name, tbl, sql)


def schema_matches(conn: sqlite3.Connection) -> bool:
    """Exact DDL identity of every non-FTS object (tampered/missing/extra tables, indexes, triggers)."""
    return frozenset(_objects(conn)) == expected_schema_objects()


@lru_cache(maxsize=64)
def _expected_fts(ordinals: tuple) -> frozenset:
    probe = sqlite3.connect(":memory:")
    try:
        for ordinal in ordinals:
            probe.execute(schema.fts_table_ddl(ordinal))
        return frozenset(_fts_objects(probe))
    finally:
        probe.close()


def _fts_objects(conn: sqlite3.Connection):
    for typ, name, tbl, sql in conn.execute("SELECT type, name, tbl_name, sql FROM sqlite_master"):
        if _is_fts(name, tbl):
            yield (typ, name, tbl, sql)


def fts_tables_match(conn: sqlite3.Connection) -> bool:
    """Exactly the per-domain FTS tables (with their FTS5 shadow tables) and nothing else named fts_d*:
    no extra tables, triggers, views or indexes on them, and no altered FTS DDL (REL-11)."""
    ordinals = tuple(sorted(o for (o,) in conn.execute("SELECT domain_ordinal FROM domain")))
    return frozenset(_fts_objects(conn)) == _expected_fts(ordinals)


POINTER_CHECKS = (
    ("record", "SELECT count(*) FROM record r WHERE r.current_revision IS NOT "
               "(SELECT max(revision) FROM record_revision v WHERE v.record_id = r.record_id)"),
    ("relation", "SELECT count(*) FROM relation r WHERE r.current_revision IS NOT "
                 "(SELECT max(revision) FROM relation_revision v WHERE v.relation_id = r.relation_id)"),
    ("proposal", "SELECT count(*) FROM proposal r WHERE r.current_revision IS NOT "
                 "(SELECT max(revision) FROM proposal_revision v WHERE v.proposal_id = r.proposal_id)"),
    ("domain_policy", "SELECT count(*) FROM domain d WHERE d.current_policy_revision IS NOT "
                      "(SELECT max(policy_revision) FROM domain_policy p WHERE p.domain_id = d.domain_id)"),
    ("receipt_state", "SELECT count(*) FROM operation o WHERE (o.operation_state = 'completed') IS NOT "
                      "EXISTS (SELECT 1 FROM receipt r WHERE r.operation_pk = o.operation_pk)"),
)


def pointer_mismatches(conn: sqlite3.Connection) -> dict:
    return {name: n for name, sql in POINTER_CHECKS if (n := conn.execute(sql).fetchone()[0])}


def unfinished_operations(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM operation WHERE operation_state IN ('started', 'effect_pending')"
                        ).fetchone()[0]


def open_incidents(conn: sqlite3.Connection) -> int:
    return conn.execute("SELECT count(*) FROM integrity_incident WHERE incident_status <> 'resolved'").fetchone()[0]


def digest_mismatches(conn: sqlite3.Connection) -> dict:
    """Recompute stored digests from stored canonical bytes (full scan; verify only)."""
    bad = {"receipt": 0, "source_text": 0, "catalog": 0, "canonical_form": 0}
    from prims.store.operations import _stored
    from prims.core.errors import PrimsError
    for pk, text in conn.execute("SELECT operation_pk, receipt_canonical FROM receipt"):
        try:
            value = canonical.loads_canonical(text.encode("utf-8"), STORED_LIMITS)
        except Exception:
            bad["canonical_form"] += 1
            continue
        try:
            _stored(conn, pk)
        except PrimsError:
            bad["receipt"] += 1
    for text, dig in conn.execute("SELECT original_text, text_sha256 FROM source_capture"):
        if canonical.text_sha256(text) != dig:
            bad["source_text"] += 1
    for text, dig in conn.execute("SELECT catalog_canonical, catalog_digest FROM catalog_version"):
        try:
            value = canonical.loads_canonical(text.encode("utf-8"), STORED_LIMITS)
        except Exception:
            bad["canonical_form"] += 1
            continue
        if canonical.digest("prims.catalog/1", value) != dig:
            bad["catalog"] += 1
    return {k: v for k, v in bad.items() if v}


def verify(conn: sqlite3.Connection) -> dict:
    """Full read-only verification report (bounded, value-free)."""
    report = {
        "quick_check": conn.execute("PRAGMA quick_check").fetchone()[0] == "ok",
        "foreign_key_violations": len(conn.execute("PRAGMA foreign_key_check").fetchall()),
        "schema_matches": schema_matches(conn),
        "fts_tables_match": fts_tables_match(conn),
        "pointer_mismatches": pointer_mismatches(conn),
        "digest_mismatches": digest_mismatches(conn),
        "unfinished_operations": unfinished_operations(conn),
        "open_incidents": open_incidents(conn),
    }
    report["ok"] = (report["quick_check"] and not report["foreign_key_violations"] and report["schema_matches"]
                    and report["fts_tables_match"] and not report["pointer_mismatches"]
                    and not report["digest_mismatches"] and not report["unfinished_operations"]
                    and not report["open_incidents"])
    return report
