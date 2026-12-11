"""Consistent SQLite backup and isolated restore inspection.

Mechanism evidence only: destination is whatever owned synthetic directory the
caller names. Same-volume destinations do NOT establish an independent failure
domain, and inspection never promotes the restored copy to a writable primary.
"""

from __future__ import annotations

import hashlib
import json
import os
import sqlite3
from pathlib import Path

from . import diagnostics
from .canonical import canonical_bytes, digest
from .store import (DB_NAME, ROLE_RESTORE_INSPECTION, PrimsError, Store, ensure_fresh_owned_dir,
                    new_id, utc_now, write_descriptor)

MANIFEST = "manifest.json"
MARKER = "COMPLETE.json"
PAYLOAD_DIR = "payload"


def _file_sha256(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


def _write_exclusive(path: Path, data: bytes):
    with open(path, "xb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def semantic_fingerprint(conn: sqlite3.Connection) -> dict:
    """Identity-level fingerprint independent of physical page layout."""
    q = lambda sql: [tuple(r) for r in conn.execute(sql).fetchall()]  # noqa: E731
    parts = {
        "sources": q("SELECT source_id, revision, text_sha256 FROM source_capture ORDER BY 1,2"),
        "objects": q("SELECT object_id, type, current_revision, domain_id FROM object ORDER BY 1"),
        "object_revisions": q("SELECT object_id, revision, label, attributes, source_id, source_revision "
                              "FROM object_revision ORDER BY 1,2"),
        "relations": q("SELECT relation_id, rel_type, subject_id, object_id, object_revision, source_id, "
                       "source_revision FROM relation ORDER BY 1"),
        "receipts": q("SELECT issuer, domain_id, operation_id, payload_digest FROM admission_receipt "
                      "ORDER BY 1,2,3"),
        "native_refs": q("SELECT ref_id, rel_path, size, sha256 FROM native_ref ORDER BY 1"),
    }
    return {k: {"count": len(v), "digest": digest([list(x) for x in v])} for k, v in parts.items()}


def semantic_checks(conn: sqlite3.Connection) -> list[str]:
    """Referential/semantic checks beyond engine integrity. Returns problems."""
    problems = []
    if conn.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
        problems.append("integrity_check failed")
    if conn.execute("PRAGMA foreign_key_check").fetchall():
        problems.append("foreign_key_check reported violations")
    for oid, cur in conn.execute("SELECT object_id, current_revision FROM object"):
        n = conn.execute("SELECT count(*) FROM object_revision WHERE object_id=? AND revision BETWEEN 1 AND ?",
                         (oid, cur)).fetchone()[0]
        if n != cur:
            problems.append(f"object {oid} revision history incomplete")
    for (raw,) in conn.execute("SELECT receipt FROM admission_receipt"):
        rec = json.loads(raw)
        for c in rec["created"]:
            if conn.execute("SELECT 1 FROM object WHERE object_id=?", (c["object_id"],)).fetchone() is None:
                problems.append(f"receipt references missing object {c['object_id']}")
        for r in rec["relations"]:
            if conn.execute("SELECT 1 FROM relation WHERE relation_id=?", (r["relation_id"],)).fetchone() is None:
                problems.append(f"receipt references missing relation {r['relation_id']}")
    for (rid, sid, srev) in conn.execute("SELECT relation_id, source_id, source_revision FROM relation"):
        if conn.execute("SELECT 1 FROM source_capture WHERE source_id=? AND revision=?",
                        (sid, srev)).fetchone() is None:
            problems.append(f"relation {rid} source missing")
    return problems


@diagnostics.instrumented("recovery", "backup")
def backup(store: Store, actor: str, dest: Path) -> dict:
    """Engine-consistent snapshot into a new owned directory, verified before the marker."""
    domains = [r[0] for r in store.conn.execute("SELECT domain_id FROM domain")]
    from .service import require_grant
    for d in domains:  # whole-store envelope requires backup authority over every domain
        require_grant(store, actor, d, "backup")
    if store.conn.in_transaction:
        raise PrimsError("held", "transaction_open", "cannot snapshot during an open transaction")
    dest = ensure_fresh_owned_dir(Path(dest), "backup destination")
    staging = dest / f"staging-{new_id('stg')}"
    staging.mkdir()
    staged_db = staging / DB_NAME
    dst = sqlite3.connect(str(staged_db))
    try:
        store.conn.backup(dst)  # whole database in one step: consistent snapshot
        dst.execute("PRAGMA journal_mode=DELETE")  # self-contained single-file member
    finally:
        dst.close()
    ro = sqlite3.connect(f"file:{staged_db.as_posix()}?mode=ro", uri=True)
    try:
        problems = semantic_checks(ro)
        cutoff = ro.execute("SELECT max(seq) FROM commit_log").fetchone()[0]
        meta = {r[0]: r[1] for r in ro.execute("SELECT key, value FROM store_meta")}
        fingerprint = semantic_fingerprint(ro)
        external = [dict(zip(("ref_id", "rel_path", "sha256"), r))
                    for r in ro.execute("SELECT ref_id, rel_path, sha256 FROM native_ref ORDER BY ref_id")]
    finally:
        ro.close()
    if problems or meta.get("store_id") != store.meta["store_id"]:
        return {"outcome": "failed_verification", "problems": problems, "complete": False,
                "destination_left_incomplete": True}
    payload = dest / PAYLOAD_DIR
    os.rename(staging, payload)  # fails rather than replaces if target exists
    db_sha = _file_sha256(payload / DB_NAME)
    generation_id = new_id("bkgen")
    manifest = {
        "kind": "prims.ds12.backup/1",
        "generation_id": generation_id,
        "created_utc": utc_now(),
        "store": {k: meta[k] for k in ("store_id", "store_instance_id", "lineage_id", "schema_version",
                                       "catalog_version")},
        "cutoff": {"lineage_id": meta["lineage_id"], "commit_seq": cutoff},
        "members": [{"path": f"{PAYLOAD_DIR}/{DB_NAME}", "sha256": db_sha}],
        "semantic_fingerprint": fingerprint,
        "external_references_not_backed_up": external,
        "limitations": [
            "native referenced bytes are not included (reference-only)",
            "destination failure-domain independence not established by this mechanism",
        ],
    }
    manifest_bytes = canonical_bytes(manifest)
    _write_exclusive(dest / MANIFEST, manifest_bytes)
    marker = {"generation_id": generation_id, "manifest_sha256": "sha256:" + hashlib.sha256(manifest_bytes).hexdigest(),
              "verified": ["integrity_check", "foreign_key_check", "semantic_checks", "member_sha256"]}
    _write_exclusive(dest / MARKER, canonical_bytes(marker))
    return {"outcome": "complete", "generation_id": generation_id, "cutoff": manifest["cutoff"],
            "db_sha256": db_sha, "fingerprint": fingerprint,
            "external_references_not_backed_up": len(external)}


@diagnostics.instrumented("recovery", "verify_backup")
def verify_backup(backup_dir: Path) -> dict:
    backup_dir = Path(backup_dir)
    try:
        marker = json.loads((backup_dir / MARKER).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise PrimsError("held", "no_completion_marker", "backup has no valid completion marker; incomplete")
    manifest_bytes = (backup_dir / MANIFEST).read_bytes()
    if "sha256:" + hashlib.sha256(manifest_bytes).hexdigest() != marker["manifest_sha256"]:
        raise PrimsError("held", "manifest_mismatch", "manifest does not match completion marker")
    manifest = json.loads(manifest_bytes.decode("utf-8"))
    for m in manifest["members"]:
        if _file_sha256(backup_dir / m["path"]) != m["sha256"]:
            raise PrimsError("held", "member_mismatch", f"member {m['path']} digest mismatch")
    return manifest


@diagnostics.instrumented("recovery", "restore_inspect")
def restore_inspect(backup_dir: Path, restore_dir: Path) -> dict:
    """Restore into a separate new directory as an isolated, non-writable inspection
    store with a new StoreInstanceID and a distinct recovery lineage."""
    manifest = verify_backup(backup_dir)
    restore_dir = ensure_fresh_owned_dir(Path(restore_dir), "restore target")
    src_db = Path(backup_dir) / manifest["members"][0]["path"]
    dst_db = restore_dir / DB_NAME
    with open(src_db, "rb") as fin, open(dst_db, "xb") as fout:  # never overwrite
        for chunk in iter(lambda: fin.read(1 << 20), b""):
            fout.write(chunk)
        fout.flush()
        os.fsync(fout.fileno())
    if _file_sha256(dst_db) != manifest["members"][0]["sha256"]:
        raise PrimsError("held", "restore_copy_mismatch", "restored bytes differ from manifest")

    conn = sqlite3.connect(str(dst_db), isolation_level=None)
    try:
        conn.execute("PRAGMA foreign_keys = ON")
        pre = semantic_fingerprint(conn)
        new_instance, new_lineage = new_id("inst"), new_id("lin")
        old = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM store_meta")}
        conn.execute("BEGIN IMMEDIATE")
        # Accounted diagnostic writes on the isolated copy (identity + suspension only).
        for key, value in (("store_instance_id", new_instance), ("lineage_id", new_lineage),
                           ("parent_lineage_id", old["lineage_id"]),
                           ("parent_cutoff_seq", str(manifest["cutoff"]["commit_seq"])),
                           ("role", ROLE_RESTORE_INSPECTION)):
            conn.execute("UPDATE store_meta SET value=? WHERE key=?", (value, key))
        suspended_requests = conn.execute(
            "UPDATE proposal_request SET status='suspended' WHERE status='pending'").rowcount
        suspended_approvals = conn.execute(
            "UPDATE approval SET status='suspended' WHERE status='active'").rowcount
        conn.execute("INSERT INTO commit_log(lineage_id, kind, ref, recorded_utc) VALUES (?,?,?,?)",
                     (new_lineage, "restore_inspection_staged", manifest["generation_id"], utc_now()))
        conn.execute("COMMIT")
        diagnostics.txn("committed")
        diagnostics.note(count_suspended=suspended_requests + suspended_approvals)
        meta = {r[0]: r[1] for r in conn.execute("SELECT key, value FROM store_meta")}
    finally:
        conn.close()
    write_descriptor(restore_dir, meta)

    with Store.open(restore_dir) as restored:
        post = semantic_fingerprint(restored.conn)
        problems = semantic_checks(restored.conn)
        identity = restored.identity()
    expected = manifest["semantic_fingerprint"]
    mismatches = sorted(k for k in expected if expected[k] != post.get(k) or pre.get(k) != post.get(k))
    return {
        "outcome": "inspection_ready" if not problems and not mismatches else "inspection_failed",
        "promoted": False,
        "identity": identity,
        "source_backup": {"generation_id": manifest["generation_id"], "cutoff": manifest["cutoff"],
                          "source_instance_id": manifest["store"]["store_instance_id"]},
        "semantic_match": not mismatches, "mismatches": mismatches, "problems": problems,
        "suspended": {"requests": suspended_requests, "approvals": suspended_approvals},
        "accounted_writes": ["store_meta identity/role", "pending requests suspended",
                             "active approvals suspended", "commit_log restore entry"],
        "external_references_not_restored": len(manifest["external_references_not_backed_up"]),
        "limitations": manifest["limitations"],
    }
