"""Dependency-injection boundary to the WP01-owned shared services.

WP02 owns structural orchestration and AI-specific validation. Everything below is
owned by WP01 and is expressed here only as the *minimal expected interface*. The
Foundation candidate interface (95827164) is under BD02 redesign and is not frozen;
these Protocols are WP02's request to WP01, not a copy of any WP01 signature.

Fail-closed rule: validation that needs a port and has none supplied raises
``MissingSharedPort`` instead of silently passing.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping, Protocol, Sequence, runtime_checkable


class MissingSharedPort(RuntimeError):
    """A shared WP01 dependency was required but not supplied."""


@runtime_checkable
class DigestPort(Protocol):
    """Shared canonicalization contract ``prims.canonical/python-sorted-json/1``.

    ``digest(domain, value)`` is the domain-separated SHA-256 over the canonical encoding of
    ``value`` (DS-10 §3.2). WP02 never serializes or hashes logical objects itself; the only
    hash it computes is the raw-byte SHA-256 of source text / transport bytes, which
    DS-10 §3.2 defines as *not* a canonical object digest.
    """

    def digest(self, domain: str, value: Any) -> str: ...


@dataclass(frozen=True)
class Problem:
    """A shared-validator finding mapped onto an existing DS-10 group code.

    ``path`` uses schema field names only (no attribute values or IDs); ``reason`` is a
    short token from a finite set for authorized diagnostics.
    """

    code: str          # an existing GROUP_* code, normally GROUP_SEMANTIC
    path: str
    reason: str


@dataclass(frozen=True)
class SlotRule:
    """A reference slot of a catalog type that must be an edge or an explicit unknown.

    ``slot``      name used in ``unknowns[].slot`` and ``field_evidence['unknowns.<slot>']``
    ``relation``  catalog relation key that realizes the slot as an edge
    ``endpoint``  which endpoint of that relation the created object occupies
    ``required``  True: exactly one of edge / unknowns entry (DS-10 §2.3.1)
                  False: optional slot (e.g. ``calibration_refs``); an unknowns entry is
                  permitted but not required
    """

    slot: str
    relation: str
    endpoint: str  # "subject" | "object"
    required: bool = True


@runtime_checkable
class SharedCatalogValidator(Protocol):
    """Expected WP01 ``catalog/engine.py`` capabilities used by WP02.

    All methods are pure and receive the trusted catalog from the disclosed context.
    They own typed-value, unit, enum, attribute-kind and relation-profile semantics.
    """

    def check_object(
        self, catalog: Mapping[str, Any], type_key: str, attributes: Mapping[str, Any]
    ) -> Sequence[Problem]:
        """Unknown type / unknown attribute / wrong attribute kind or typed-value shape."""
        ...

    def check_relation(
        self,
        catalog: Mapping[str, Any],
        rel_type: str,
        subject_type: str,
        object_type: str,
        qualifiers: Mapping[str, Any],
    ) -> Sequence[Problem]:
        """Unknown relation, endpoint type not allowed, qualifier missing/not declared/not in enum."""
        ...

    def allows_logical_reference(self, catalog: Mapping[str, Any], rel_type: str, endpoint: str) -> bool:
        """True only where the catalog declares navigation semantics for an unpinned ref."""
        ...

    def reference_slots(self, catalog: Mapping[str, Any], type_key: str) -> Sequence[SlotRule]:
        """Reference slots of ``type_key`` (empty for types without edge-or-unknown slots)."""
        ...
