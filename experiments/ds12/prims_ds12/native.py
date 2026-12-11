"""Non-copying native file references inside a bounded, ordinary local path envelope.

Supported envelope (deliberately narrow, Windows-first): an explicitly bound
local directory root; relative paths of ordinary components; no UNC/device or
extended-length prefixes, reparse points/symlinks/junctions, alternate data
streams, reserved device names, parent traversal, or paths beyond the classic
length limit. Anything else is held as `unsupported`, never normalized.
Files are only read (hash/size); never copied, moved, written or opened by a
shell.
"""

from __future__ import annotations

import hashlib
import os
import stat
from pathlib import Path, PurePath

from . import diagnostics
from .store import PrimsError, Store, new_id, utc_now

MAX_PATH_CHARS = 259
RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)),
            *(f"LPT{i}" for i in range(1, 10))}
HASH_CHUNK = 1 << 20


def _is_reparse_or_link(p: Path) -> bool:
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400))


def check_root_path(path: str) -> Path:
    if not isinstance(path, (str, PurePath)):
        raise PrimsError("unsupported", "invalid_path_text", "path must be text")
    raw = str(path)
    if "\x00" in raw or not _encodable(raw):
        raise PrimsError("unsupported", "invalid_path_text", "path contains NUL or unpaired surrogate")
    if raw.startswith("\\\\") or raw.startswith("//"):
        raise PrimsError("unsupported", "unc_or_device_path", "UNC/device/extended paths are not supported")
    p = Path(raw)
    if not p.is_absolute():
        raise PrimsError("unsupported", "relative_root", "root must be an absolute local path")
    if len(raw) > MAX_PATH_CHARS:
        raise PrimsError("unsupported", "long_path", "path exceeds supported length")
    for candidate in (p, *p.parents):
        if _is_reparse_or_link(candidate):
            raise PrimsError("unsupported", "reparse_point", "root traverses a link/reparse point")
    if not p.is_dir():
        raise PrimsError("unavailable", "root_missing", "root directory unavailable")
    return p


def _encodable(text: str) -> bool:
    try:
        text.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def check_relative(rel: str) -> PurePath:
    if type(rel) is not str or not rel or "\x00" in rel or not _encodable(rel):
        raise PrimsError("unsupported", "bad_relative_path", "empty or invalid relative path")
    if rel.startswith(("\\", "/")) or (len(rel) > 1 and rel[1] == ":"):
        raise PrimsError("unsupported", "absolute_relative_path", "relative path must not be absolute")
    parts = [x for x in rel.replace("\\", "/").split("/")]
    for part in parts:
        if part in ("", ".", ".."):
            raise PrimsError("unsupported", "traversal", "empty, '.' or '..' components are not allowed")
        if ":" in part:
            raise PrimsError("unsupported", "alternate_stream", "':' (drive/ADS) not allowed in components")
        if part.rstrip(" .") != part:
            raise PrimsError("unsupported", "trailing_dot_space", "trailing dot/space component")
        if part.split(".")[0].upper() in RESERVED:
            raise PrimsError("unsupported", "reserved_name", "reserved device name")
    return PurePath(*parts)


def resolve_target(root: Path, rel: str) -> Path:
    relp = check_relative(rel)
    target = root.joinpath(relp)
    if len(str(target)) > MAX_PATH_CHARS:
        raise PrimsError("unsupported", "long_path", "path exceeds supported length")
    cur = root
    for part in relp.parts:
        cur = cur / part
        if _is_reparse_or_link(cur):
            raise PrimsError("unsupported", "reparse_point", "path traverses a link/reparse point")
    try:
        resolved = target.resolve(strict=True)
    except (FileNotFoundError, OSError):
        raise PrimsError("unavailable", "missing", "referenced file is not present")
    if os.path.normcase(str(resolved)) != os.path.normcase(str(target)) or \
            not str(os.path.normcase(resolved)).startswith(os.path.normcase(str(root)) + os.sep):
        raise PrimsError("unsupported", "outside_root", "resolved target differs or leaves the root")
    if not stat.S_ISREG(os.stat(resolved).st_mode):
        raise PrimsError("unsupported", "not_regular_file", "target is not a regular file")
    return resolved


def _hash(path: Path) -> tuple[int, str]:
    h = hashlib.sha256()
    size = 0
    with open(path, "rb") as fh:  # read-only; no copy
        while True:
            chunk = fh.read(HASH_CHUNK)
            if not chunk:
                break
            size += len(chunk)
            h.update(chunk)
    return size, "sha256:" + h.hexdigest()


@diagnostics.instrumented("native", "bind_root")
def bind_root(store: Store, actor: str, domain_id: str, path: str) -> dict:
    from .service import require_grant
    store.require_writable()
    require_grant(store, actor, domain_id, "native")
    root = check_root_path(path)
    root_id = new_id("root")
    store.begin()
    try:
        seq = store.log("bind_root", root_id)
        store.conn.execute("INSERT INTO storage_root VALUES (?,?,?,?)", (root_id, domain_id, str(root), seq))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "bound", "root_id": root_id}


def _authorized_root(store: Store, actor: str, root_id: str):
    """Root only for an actor with a current 'native' grant in its domain; unknown
    and unauthorized give the same denial (no existence disclosure)."""
    from .service import check_id, not_found_or_denied, require_grant
    check_id(actor, "actor")
    check_id(root_id, "root id")
    row = store.conn.execute("SELECT * FROM storage_root WHERE root_id=?", (root_id,)).fetchone()
    if row is None:
        raise not_found_or_denied()
    try:
        require_grant(store, actor, row["domain_id"], "native")
    except PrimsError:
        raise not_found_or_denied() from None
    return row


def _root(store: Store, root_id: str):
    from .service import check_id
    check_id(root_id, "root id")
    row = store.conn.execute("SELECT * FROM storage_root WHERE root_id=?", (root_id,)).fetchone()
    if row is None:
        raise PrimsError("unavailable", "unknown_root", "unknown root")
    return row


@diagnostics.instrumented("native", "reference_file")
def reference_file(store: Store, actor: str, root_id: str, rel_path: str,
                   object_id: str | None = None) -> dict:
    """Register a native file by reference: observe size/digest, never copy."""
    store.require_writable()
    root = _authorized_root(store, actor, root_id)
    root_path = check_root_path(root["bound_path"])
    target = resolve_target(root_path, rel_path)
    size, sha = _hash(target)  # outside any DB transaction
    if object_id is not None:
        from .service import check_id
        check_id(object_id, "object id")
        obj = store.conn.execute("SELECT domain_id FROM object WHERE object_id=?", (object_id,)).fetchone()
        if obj is None or obj["domain_id"] != root["domain_id"]:
            raise PrimsError("rejected", "object_out_of_scope", "object not in the root's domain")
    ref_id = new_id("ref")
    store.begin()
    try:
        seq = store.log("native_ref", ref_id)
        store.conn.execute("INSERT INTO native_ref VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (ref_id, root["domain_id"], root_id, check_relative(rel_path).as_posix(),
                            target.name, size, sha, utc_now(), object_id, seq))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "referenced", "ref_id": ref_id, "size": size, "sha256": sha,
            "copied": False, "original_name": target.name}


@diagnostics.instrumented("native", "verify_reference")
def verify_reference(store: Store, actor: str, ref_id: str) -> dict:
    """Revalidate at use: present+match, mismatch, missing or unsupported. Read-only."""
    from .service import check_id, not_found_or_denied, require_grant
    check_id(actor, "actor")
    check_id(ref_id, "reference id")
    ref = store.conn.execute("SELECT * FROM native_ref WHERE ref_id=?", (ref_id,)).fetchone()
    if ref is None:
        raise not_found_or_denied()
    try:
        require_grant(store, actor, ref["domain_id"], "native")
    except PrimsError:
        raise not_found_or_denied() from None
    root = _root(store, ref["root_id"])
    try:
        target = resolve_target(check_root_path(root["bound_path"]), ref["rel_path"])
    except PrimsError as exc:
        return {"ref_id": ref_id, "availability": exc.outcome, "code": exc.code,
                "expected_sha256": ref["sha256"]}
    size, sha = _hash(target)
    return {"ref_id": ref_id, "availability": "present",
            "content": "verified" if sha == ref["sha256"] and size == ref["size"] else "mismatch",
            "expected_sha256": ref["sha256"], "observed_sha256": sha}
