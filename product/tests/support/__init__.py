"""Shared WP01 test support (synthetic only).

Paths: ``PRODUCT_ROOT`` is the ``product/`` directory; ``REPO_ROOT`` its
parent (used only to re-read the public design documents for fixture
fidelity checks). Runtime artifacts (stores, WAL/SHM sidecars, journals,
fault-test artifacts) are created under :func:`lab_root`, which is taken from
the ``PRIMS_LAB_ROOT`` environment variable and must be outside any Git
checkout. No absolute host path is written into the repository.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import tempfile
import uuid
from pathlib import Path
from typing import Any

from prims.core import canonical as C

PRODUCT_ROOT = Path(__file__).resolve().parents[2]
REPO_ROOT = PRODUCT_ROOT.parent
FIXTURES = PRODUCT_ROOT / "fixtures" / "core"
PYTHON_FLAGS = ("-X", "utf8")

FIXTURE_LIMITS = C.Limits(max_bytes=1 << 20, max_depth=32, max_object_keys=1000, max_list_items=10000,
                          max_string=100000)


def load_fixture(rel: str) -> Any:
    return C.strict_loads((FIXTURES / rel).read_bytes(), FIXTURE_LIMITS)


def manifest() -> dict:
    return load_fixture("manifest.json")


def _inside_git(path: Path) -> bool:
    for parent in [path, *path.parents]:
        if (parent / ".git").exists():
            return True
    return False


def lab_root() -> Path:
    """Root of the isolated synthetic runtime for this test run."""
    env = os.environ.get("PRIMS_LAB_ROOT")
    root = Path(env) if env else Path(tempfile.gettempdir()) / "prims-wp01-test-lab"
    root = root.resolve()
    if _inside_git(root):
        raise RuntimeError("PRIMS_LAB_ROOT must be outside any Git checkout")
    root.mkdir(parents=True, exist_ok=True)
    return root


def new_case_dir(label: str) -> Path:
    """A fresh empty directory for one test case (parent of a store target)."""
    if not re.fullmatch(r"[a-z0-9_\-]{1,40}", label):
        raise ValueError("label must be a short safe token")
    path = lab_root() / f"case-{label}-{uuid.uuid4().hex[:12]}"
    path.mkdir()
    return path


def remove_case_dir(path: Path) -> None:
    """Remove a directory created by :func:`new_case_dir` (and only such)."""
    path = Path(path).resolve()
    root = lab_root()
    if path.parent != root or not path.name.startswith("case-"):
        raise RuntimeError("refusing to remove a directory not created by new_case_dir")
    if os.environ.get("PRIMS_KEEP_LAB") == "1":
        return
    shutil.rmtree(path, ignore_errors=True)


def fenced_json_blocks(markdown_path: Path) -> list:
    """Every fenced block of a design document that parses as strict JSON."""
    lines = markdown_path.read_text(encoding="utf-8").split("\n")
    blocks = []
    i = 0
    while i < len(lines):
        if lines[i].startswith("```"):
            j = i + 1
            while j < len(lines) and not lines[j].startswith("```"):
                j += 1
            body = "\n".join(lines[i + 1:j]).encode("utf-8")
            try:
                blocks.append(C.strict_loads(body, FIXTURE_LIMITS))
            except C.CanonicalError:
                pass
            i = j + 1
        else:
            i += 1
    return blocks


def design_doc(name: str) -> Path | None:
    path = REPO_ROOT / "architecture" / name
    return path if path.is_file() else None


def dumps(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


#: A well-formed actor id that is nobody's: stands in when the store cannot be read (closed handle).
NOBODY = "actor_" + "0" * 32


def owner_of(facade) -> str:
    """The store's genesis Owner (RP01 F-03), read through the kernel handle for Owner-only test calls."""
    try:
        from prims.store import authority
        from tests.support.storekit import session
        return authority.store_owner(session(facade.store).conn)
    except Exception:
        return NOBODY
