"""PIN-01 canonical historical revision-set encoding of ``base`` (DS-10 §5.6).

Rules implemented exactly:

1. ``base`` is derived locally from authorized exact pin rows
   ``(object_id, revision)``; it is never taken from model output.
2. Per object: exactly one pinned revision -> the JSON integer; two or more
   distinct revisions -> a strictly ascending list. Keys are ordered by the
   canonical profile at serialization time.
3. A revision is a JSON integer >= 1. Booleans, empty lists, singleton lists,
   duplicates, non-ascending order, zero/negative values and other types make
   the binding invalid (``APPR_DIGEST_MISMATCH``); nothing is repaired,
   reduced, deduplicated or reordered.
4. Expansion is exact: every pair appears once and nothing else.
5. Historical pins are not mutation CAS bases: this module never consults a
   current revision, so an older exact pin is never "stale" here. The only
   stale-base compare in WP01 is the expected-base check of a manual record
   revision (``prims.service.records``).
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from .canonical import canonical_text
from .errors import PrimsError
from .ids import RevisionRef, is_id

BASE_ERROR = "APPR_DIGEST_MISMATCH"


def _is_revision(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 2 ** 53


def derive_base(pins: Iterable[RevisionRef | tuple[str, int]]) -> dict[str, Any]:
    """Derive the canonical ``base`` from exact pin pairs.

    Duplicate input pairs are a caller defect (pin rows are unique by key) and
    are rejected rather than silently collapsed.
    """
    grouped: dict[str, list[int]] = {}
    seen: set[tuple[str, int]] = set()
    for pin in pins:
        if isinstance(pin, RevisionRef):
            object_id, revision = pin.object_id, pin.revision
        else:
            object_id, revision = pin
        if not is_id(object_id) or not _is_revision(revision):
            raise PrimsError(BASE_ERROR, "invalid pin pair")
        if (object_id, revision) in seen:
            raise PrimsError(BASE_ERROR, "duplicate pin pair")
        seen.add((object_id, revision))
        grouped.setdefault(object_id, []).append(revision)
    base: dict[str, Any] = {}
    for object_id, revisions in grouped.items():
        revisions.sort()
        base[object_id] = revisions[0] if len(revisions) == 1 else revisions
    return base


def validate_base(base: Any) -> None:
    """Raise ``APPR_DIGEST_MISMATCH`` unless ``base`` is in canonical form."""
    if not isinstance(base, Mapping):
        raise PrimsError(BASE_ERROR, "base must be an object")
    for object_id, value in base.items():
        if not is_id(object_id):
            raise PrimsError(BASE_ERROR, "invalid base key")
        if _is_revision(value):
            continue
        if not isinstance(value, list) or len(value) < 2:
            raise PrimsError(BASE_ERROR, "base value must be an integer or a list of >= 2 revisions")
        for i, revision in enumerate(value):
            if not _is_revision(revision):
                raise PrimsError(BASE_ERROR, "base list holds a non-revision value")
            if i and not value[i - 1] < revision:
                raise PrimsError(BASE_ERROR, "base list is not strictly ascending")


def expand_base(base: Any) -> frozenset[RevisionRef]:
    """Exact expansion of a canonical ``base``; invalid forms are refused."""
    validate_base(base)
    pairs = set()
    for object_id, value in base.items():
        for revision in ([value] if isinstance(value, int) else value):
            pairs.add(RevisionRef(object_id, revision))
    return frozenset(pairs)


def base_matches_pins(base: Any, pins: Iterable[RevisionRef | tuple[str, int]]) -> bool:
    """True only when ``base`` is canonical *and* equals the derivation from
    ``pins`` byte-for-byte under the canonical profile."""
    try:
        validate_base(base)
        derived = derive_base(pins)
    except PrimsError:
        return False
    return canonical_text(base) == canonical_text(derived)


def require_base_matches(base: Any, pins: Iterable[RevisionRef | tuple[str, int]]) -> None:
    if not base_matches_pins(base, pins):
        raise PrimsError(BASE_ERROR, "base is not the canonical derivation of the pin rows")


def base_canonical(pins: Iterable[RevisionRef | tuple[str, int]]) -> str:
    """Canonical text of the derived base (stored in ``group_state.base_canonical``)."""
    return canonical_text(derive_base(pins))
