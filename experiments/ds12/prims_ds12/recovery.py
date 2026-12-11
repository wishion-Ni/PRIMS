"""Consistent SQLite backup and isolated restore inspection.

Mechanism evidence only: destination is whatever owned synthetic directory the
caller names. Same-volume destinations do NOT establish an independent failure
domain, and inspection never promotes the restored copy to a writable primary.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
from pathlib import Path, PurePosixPath, PureWindowsPath

from . import diagnostics
from .canonical import StrictJSONError, canonical_bytes, digest, strict_loads
from .store import (DB_NAME, ROLE_RESTORE_INSPECTION, PrimsError, Store, ensure_fresh_owned_dir,
                    new_id, utc_now, write_descriptor)

MANIFEST = "manifest.json"
MARKER = "COMPLETE.json"
PAYLOAD_DIR = "payload"
MEMBER_PATH = f"{PAYLOAD_DIR}/{DB_NAME}"  # the only supported member, by exact literal
BACKUP_KIND = "prims.ds12.backup/1"
MAX_MARKER_BYTES = 4096
MAX_MANIFEST_BYTES = 8 * 1024 * 1024
MAX_MANIFEST_LIST_ITEMS = 100_000
MARKER_KEYS = {"generation_id", "manifest_sha256", "verified"}
MANIFEST_KEYS = {"kind", "generation_id", "created_utc", "store", "cutoff", "members", "semantic_fingerprint",
                 "external_references_not_backed_up", "limitations"}
STORE_KEYS = {"store_id", "store_instance_id", "lineage_id", "schema_version", "catalog_version"}
FINGERPRINT_KEYS = {"sources", "objects", "object_revisions", "relations", "receipts", "native_refs"}
_SHA = re.compile(r"sha256:[0-9a-f]{64}")
_GEN = re.compile(r"bkgen_[0-9a-f]{32}")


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


def _lstat_kind(path: Path):
    """('missing'|'link'|'dir'|'file'|'other', stat). Links/junctions/reparse points are
    reported as 'link' and are never followed."""
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "missing", None
    if stat.S_ISLNK(st.st_mode) or getattr(st, "st_file_attributes", 0) & getattr(
            stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400):
        return "link", st
    if stat.S_ISDIR(st.st_mode):
        return "dir", st
    if stat.S_ISREG(st.st_mode):
        return "file", st
    return "other", st


def _confined_file(path: Path, max_bytes: int | None, what: str) -> os.stat_result:
    kind, st = _lstat_kind(path)
    if kind == "missing":
        raise PrimsError("held", "member_missing", f"{what} is missing")
    if kind == "link":
        raise PrimsError("rejected", "unsupported_link", f"{what} is a link/reparse point")
    if kind != "file":
        raise PrimsError("rejected", "unexpected_backup_layout", f"{what} is not a regular file")
    if getattr(st, "st_nlink", 1) != 1:
        raise PrimsError("rejected", "unsupported_link", f"{what} has additional hard links")
    if max_bytes is not None and st.st_size > max_bytes:
        raise PrimsError("rejected", "invalid_manifest", f"{what} exceeds {max_bytes} bytes")
    return st


def _member_path_reason(path) -> str:
    if type(path) is not str:
        return "not_text"
    if (PureWindowsPath(path).is_absolute() or PurePosixPath(path).is_absolute()
            or path.startswith(("\\", "/")) or PureWindowsPath(path).drive):
        return "absolute"
    if any(part in ("..", ".") for part in re.split(r"[\\/]", path)):
        return "traversal"
    return "unexpected"


def _check_marker(marker) -> dict:
    if (type(marker) is not dict or set(marker) != MARKER_KEYS
            or type(marker["generation_id"]) is not str or not _GEN.fullmatch(marker["generation_id"])
            or type(marker["manifest_sha256"]) is not str or not _SHA.fullmatch(marker["manifest_sha256"])
            or type(marker["verified"]) is not list
            or not all(type(v) is str and v.isidentifier() for v in marker["verified"])):
        raise PrimsError("held", "invalid_completion_marker",
                         "completion marker is malformed; backup is not trusted complete")
    return marker


def _check_manifest(manifest, marker: dict) -> dict:
    def bad(why):
        return PrimsError("rejected", "invalid_manifest", f"manifest structure: {why}")

    if type(manifest) is not dict or set(manifest) != MANIFEST_KEYS:
        raise bad("unexpected or missing keys")
    if manifest["kind"] != BACKUP_KIND:
        raise bad("unsupported kind")
    if manifest["generation_id"] != marker["generation_id"]:
        raise bad("generation differs from completion marker")
    if type(manifest["created_utc"]) is not str:
        raise bad("created_utc")
    st = manifest["store"]
    if type(st) is not dict or set(st) != STORE_KEYS or not all(type(v) is str for v in st.values()):
        raise bad("store identity")
    cut = manifest["cutoff"]
    if (type(cut) is not dict or set(cut) != {"lineage_id", "commit_seq"} or type(cut["lineage_id"]) is not str
            or type(cut["commit_seq"]) is not int or cut["commit_seq"] < 1):
        raise bad("cutoff")
    members = manifest["members"]
    if type(members) is not list or not members:
        raise bad("members")
    paths = [m.get("path") if type(m) is dict else None for m in members]
    for m in members:
        if type(m) is not dict or set(m) != {"path", "sha256"}:
            raise bad("member entry")
        if m["path"] != MEMBER_PATH:
            raise PrimsError("rejected", "unsupported_member_path",
                             "member path outside the supported backup layout",
                             reason=_member_path_reason(m["path"]))
        if type(m["sha256"]) is not str or not _SHA.fullmatch(m["sha256"]):
            raise bad("member digest")
    if len(members) != 1:
        raise PrimsError("rejected", "unsupported_member_path", "duplicate or extra members",
                         reason="duplicate" if len(set(map(str, paths))) < len(paths) else "unexpected")
    fp = manifest["semantic_fingerprint"]
    if type(fp) is not dict or set(fp) != FINGERPRINT_KEYS or not all(
            type(v) is dict and set(v) == {"count", "digest"} and type(v["count"]) is int
            and type(v["digest"]) is str for v in fp.values()):
        raise bad("semantic fingerprint")
    ext = manifest["external_references_not_backed_up"]
    if type(ext) is not list or not all(
            type(e) is dict and set(e) == {"ref_id", "rel_path", "sha256"}
            and all(type(v) is str for v in e.values()) for e in ext):
        raise bad("external references")
    if type(manifest["limitations"]) is not list or not all(type(v) is str for v in manifest["limitations"]):
        raise bad("limitations")
    return manifest


@diagnostics.instrumented("recovery", "verify_backup")
def verify_backup(backup_dir: Path) -> dict:
    """Validate the completion marker, manifest structure and backup layout strictly
    *before* any member byte is read. Only the fixed member `payload/store.sqlite`,
    a regular single-link file directly inside the backup directory's own `payload`
    directory, is ever read. Links/reparse points are refused, not followed.

    Not an authenticated manifest and not complete TOCTOU protection: a writer able to
    change the backup directory between these checks and the read is out of scope."""
    if not isinstance(backup_dir, (str, os.PathLike)):
        raise PrimsError("rejected", "invalid_path", "backup location must be a path")
    backup_dir = Path(backup_dir)
    kind, _ = _lstat_kind(backup_dir)
    if kind == "link":
        raise PrimsError("rejected", "unsupported_link", "backup directory is a link/reparse point")
    if kind != "dir":
        raise PrimsError("unavailable", "no_backup", "backup directory not found")
    entries = set(os.listdir(backup_dir))
    if MARKER not in entries:
        raise PrimsError("held", "no_completion_marker", "backup has no valid completion marker; incomplete")
    if entries != {MANIFEST, MARKER, PAYLOAD_DIR}:
        raise PrimsError("rejected", "unexpected_backup_layout", "backup directory has unexpected entries")

    if _confined_file(backup_dir / MARKER, None, "completion marker").st_size > MAX_MARKER_BYTES:
        raise PrimsError("held", "invalid_completion_marker",
                         "completion marker is malformed; backup is not trusted complete")
    try:
        marker = strict_loads((backup_dir / MARKER).read_bytes(), max_bytes=MAX_MARKER_BYTES)
    except (StrictJSONError, OSError):
        raise PrimsError("held", "invalid_completion_marker",
                         "completion marker is malformed; backup is not trusted complete") from None
    marker = _check_marker(marker)

    _confined_file(backup_dir / MANIFEST, MAX_MANIFEST_BYTES, "manifest")
    manifest_bytes = (backup_dir / MANIFEST).read_bytes()
    if "sha256:" + hashlib.sha256(manifest_bytes).hexdigest() != marker["manifest_sha256"]:
        raise PrimsError("held", "manifest_mismatch", "manifest does not match completion marker")
    try:
        manifest = strict_loads(manifest_bytes, max_bytes=MAX_MANIFEST_BYTES,
                                max_list_items=MAX_MANIFEST_LIST_ITEMS)
    except StrictJSONError:
        raise PrimsError("rejected", "invalid_manifest", "manifest is not strict JSON") from None
    manifest = _check_manifest(manifest, marker)

    payload_dir = backup_dir / PAYLOAD_DIR
    kind, _ = _lstat_kind(payload_dir)
    if kind == "link":
        raise PrimsError("rejected", "unsupported_link", "payload directory is a link/reparse point")
    if kind != "dir" or set(os.listdir(payload_dir)) != {DB_NAME}:
        raise PrimsError("rejected", "unexpected_backup_layout", "payload directory has unexpected entries")
    member = member_file(backup_dir)
    _confined_file(member, None, "backup member")
    if os.path.normcase(str(member.resolve(strict=True).parent)) != os.path.normcase(
            str(payload_dir.resolve(strict=True))):
        raise PrimsError("rejected", "unsupported_member_path", "member resolves outside the backup",
                         reason="escaping")
    if _file_sha256(member) != manifest["members"][0]["sha256"]:
        raise PrimsError("held", "member_mismatch", "member digest mismatch")
    return manifest


def member_file(backup_dir: Path) -> Path:
    """The fixed member location; never derived from manifest text."""
    return Path(backup_dir) / PAYLOAD_DIR / DB_NAME


@diagnostics.instrumented("recovery", "restore_inspect")
def restore_inspect(backup_dir: Path, restore_dir: Path) -> dict:
    """Restore into a separate new directory as an isolated, non-writable inspection
    store with a new StoreInstanceID and a distinct recovery lineage."""
    manifest = verify_backup(backup_dir)
    restore_dir = ensure_fresh_owned_dir(Path(restore_dir), "restore target")
    src_db = member_file(backup_dir)  # validated fixed member, not a manifest-supplied path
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
