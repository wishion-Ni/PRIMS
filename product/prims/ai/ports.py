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


# Structural locations and reason tokens a shared-validator problem may be *reported* under.
# WP02 never forwards an arbitrary path or free text from a shared port to an outward
# diagnostic: a problem is mapped onto these finite sets or onto the generic fallback.
SAFE_LOCATIONS = frozenset({
    "type", "attributes", "qualifiers", "rel_type", "label", "subject", "object", "unknowns",
    "field_evidence", "anchor",
})
SAFE_REASONS = frozenset({
    "unknown_type", "unknown_attribute", "attribute_kind", "unknown_relation",
    "endpoint_type_not_allowed", "qualifier_missing", "qualifier_value", "qualifier_not_declared",
    "value_invalid", "unit_invalid", "enum_value", "scientific_qualifier_invalid",
})
FALLBACK_LOCATION = "operation"
FALLBACK_REASON = "shared_validator_problem"


@dataclass(frozen=True)
class Problem:
    """A shared-validator finding mapped onto an existing DS-10 group code.

    ``path`` is a top-level operation field name (one of ``SAFE_LOCATIONS``) and ``reason`` a
    token from ``SAFE_REASONS``; anything else is reported under ``FALLBACK_LOCATION`` /
    ``FALLBACK_REASON`` by WP02 so no model-derived path or port text reaches a diagnostic.
    """

    code: str          # an existing GROUP_* code, normally GROUP_SEMANTIC
    path: str
    reason: str


EDGE_ONLY = "edge_only"                # mandatory edge; an unknowns entry can never replace it
EDGE_OR_UNKNOWN = "edge_or_unknown"    # exactly one of: the edge, or an explicit unknowns entry
OPTIONAL = "optional"                  # edge, or explicit unknown, or neither; never both
SLOT_KINDS = frozenset({EDGE_ONLY, EDGE_OR_UNKNOWN, OPTIONAL})


@dataclass(frozen=True)
class SlotRule:
    """A reference slot of a catalog type (DS-10 section 2.3.1).

    ``slot``      name used in ``unknowns[].slot`` and ``field_evidence['unknowns.<slot>']``; for an
                  ``edge_only`` slot it is only a label (an unknowns entry for it is refused)
    ``relation``  catalog relation key that realizes the slot as an edge
    ``endpoint``  which endpoint of that relation the created object occupies
    ``kind``      ``edge_only`` (mandatory actual-use edge), ``edge_or_unknown`` (required slot:
                  exactly one of edge / unknowns entry) or ``optional`` (edge, explicit unknown or
                  neither; both is contradictory)
    """

    slot: str
    relation: str
    endpoint: str  # "subject" | "object"
    kind: str = EDGE_OR_UNKNOWN

    def __post_init__(self) -> None:
        if self.kind not in SLOT_KINDS:
            raise ValueError("slot kind must be one of " + ",".join(sorted(SLOT_KINDS)))

    @property
    def required(self) -> bool:
        return self.kind != OPTIONAL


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

    def qualifier_evidence_required(self, catalog: Mapping[str, Any], rel_type: str) -> Sequence[str]:
        """Names of catalog-declared *scientific* qualifiers of ``rel_type`` that need their own
        ``field_evidence`` entry at ``qualifiers.<name>`` (DS-10 section 2.3: required for every
        model-supplied scientific qualifier). ``role`` and ``evidence_status`` are grounded by the
        ``$assertion`` entry and are not listed. WP02 owns no scientific catalog knowledge."""
        ...

    def allows_pending_participant(self, catalog: Mapping[str, Any], rel_type: str, endpoint: str) -> bool:
        """True only where the catalog declares that ``endpoint`` of ``rel_type`` may be an
        unresolved/pending participant (DS-10 section 2.3.1 ``pending``). Permission is
        endpoint-specific and is necessary but never sufficient: the participant itself must also
        declare that it is unresolved (see ``participant_identity_attributes``)."""
        ...

    def participant_identity_attributes(self, catalog: Mapping[str, Any], type_key: str) -> Sequence[str]:
        """Names of the catalog-declared *identity* attributes of ``type_key`` (empty when the type
        has none, so an object of that type cannot be a declared unresolved participant).

        A participant declares that it is unresolved by supplying one of these attributes with the
        accepted typed Unknown value ``{"unknown": true, "reason": <text>}`` and its own
        ``field_evidence`` entry at ``attributes.<name>``; a known value of such an attribute says
        the participant is identified. This reuses the accepted Unknown value and field-evidence
        representations: it is neither a reference-slot ``unknowns`` entry nor a new wire field.
        WP02 owns no catalog knowledge of which attributes identify a participant."""
        ...
