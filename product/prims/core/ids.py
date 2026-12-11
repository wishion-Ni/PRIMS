"""Opaque identifiers and immutable revision references (SC §1 rule 9, D-01).

Generated identifiers are ``<prefix>_<uuid4 hex>`` (128-bit random), never
derived from name, path, time or hash. Supplied identifiers (synthetic
fixtures, imports, client operation IDs) are validated against fixed ASCII
grammars and are never normalized, trimmed or case-folded.
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

from .errors import PrimsError

# Local entity identifiers: lowercase prefix, underscore, opaque body.
_ID_RE = re.compile(r"[a-z][a-z0-9]{0,15}_[A-Za-z0-9_]{1,80}")
# Client-generated operation identifiers (capture_operation_id, admission
# operation_id): broader, still ASCII and bounded.
_OPID_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:\-]{0,127}")
# Catalog versions (e.g. ``prims.catalog/1``, ``prims.catalog/pin01-v1``).
_CATALOG_VERSION_RE = re.compile(r"[a-z][a-z0-9_.\-]{0,63}/[A-Za-z0-9_.\-]{1,32}")
# Catalog type / relation / attribute keys.
_KEY_RE = re.compile(r"[a-z][a-z0-9_]{0,63}")

PREFIXES = frozenset({
    "store", "inst", "lin", "dom", "actor", "grant", "rec", "rrev", "rel", "src", "evd", "anc",
    "claim", "alias", "rcpt", "req", "att", "held", "prop", "grp", "appr", "dec", "inc", "route",
    "res", "mk", "op",
})


def new_id(prefix: str) -> str:
    if prefix not in PREFIXES:
        raise AssertionError(f"unknown id prefix {prefix!r}")
    return f"{prefix}_{uuid.uuid4().hex}"


def is_id(value: object) -> bool:
    return isinstance(value, str) and _ID_RE.fullmatch(value) is not None


def is_operation_id(value: object) -> bool:
    return isinstance(value, str) and _OPID_RE.fullmatch(value) is not None


def is_catalog_version(value: object) -> bool:
    return isinstance(value, str) and _CATALOG_VERSION_RE.fullmatch(value) is not None


def is_key(value: object) -> bool:
    return isinstance(value, str) and _KEY_RE.fullmatch(value) is not None


def require_id(value: object, field: str, code: str = "VAL_INVALID") -> str:
    if not is_id(value):
        raise PrimsError(code, "invalid identifier", field=field)
    return value  # type: ignore[return-value]


def require_operation_id(value: object, field: str, code: str = "VAL_INVALID") -> str:
    if not is_operation_id(value):
        raise PrimsError(code, "invalid operation identifier", field=field)
    return value  # type: ignore[return-value]


def require_revision(value: object, field: str, code: str = "VAL_INVALID") -> int:
    """A revision is an exact integer >= 1; booleans are never integers."""
    if isinstance(value, bool) or not isinstance(value, int) or value < 1 or value > 2 ** 53:
        raise PrimsError(code, "invalid revision", field=field)
    return value


@dataclass(frozen=True, order=True)
class RevisionRef:
    """Exact (object, revision) pair: a historical evidence pin, never a CAS base."""

    object_id: str
    revision: int

    def __post_init__(self):
        require_id(self.object_id, "object_id")
        require_revision(self.revision, "revision")


@dataclass(frozen=True)
class SourceRef:
    """Exact pinned source revision."""

    source_id: str
    revision: int

    def __post_init__(self):
        require_id(self.source_id, "source_id")
        require_revision(self.revision, "revision")
