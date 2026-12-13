"""PIN-01: canonical historical revision-set encoding of ``base`` (DS-10 §5.6, §14).

Accepted at ``9779309`` (integrated in ``402cc5b``) for the approved synthetic scope.

* ``base`` is derived **locally** from a group's exact historical pin pairs
  ``(object_id, revision)``; model output is never an input.
* One revision of an object -> JSON integer. Two or more distinct revisions ->
  list of integers in strictly ascending order.
* A revision is an integer >= 1 (no bool, zero, negative, float, string).
* Invalid forms are *refused*, never repaired, reduced, de-duplicated or reordered.
* A historical pin is not a mutation base: no current-revision substitution, no CAS.

This module builds/validates the value only. The group and approval *digests* over it
use the shared canonical profile (``ports.DigestPort``); none is computed here.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from . import codes

Pair = tuple[str, int]


def _is_revision(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool) and v >= 1


def pins_of_group(group: Mapping[str, Any]) -> set[Pair]:
    """Exact historical pins referenced by a (structurally valid) group's relation endpoints.

    Logical navigation references (no ``expected_revision``) are not pins. The result is
    a set because storage keeps one row per distinct pair (§5.6 rule 6).
    """
    pins: set[Pair] = set()
    for op in group.get("operations", []):
        if op.get("op") != "add_relation":
            continue
        for end in ("subject", "object"):
            ref = op.get(end)
            if isinstance(ref, Mapping) and "existing_id" in ref and "expected_revision" in ref:
                pins.add((ref["existing_id"], ref["expected_revision"]))
    return pins


def derive_base(pins: Iterable[Pair]) -> dict[str, int | list[int]]:
    """Derive the canonical ``base`` from authorized exact pin rows.

    Raises ``ValueError`` if a *local* pin row is itself malformed (that is a defect in
    trusted local state, not a model fault).
    """
    by_obj: dict[str, set[int]] = {}
    for oid, rev in pins:
        if not (isinstance(oid, str) and oid) or not _is_revision(rev):
            raise ValueError("pin_row_invalid")
        by_obj.setdefault(oid, set()).add(rev)
    base: dict[str, int | list[int]] = {}
    for oid in sorted(by_obj):  # code-point order, matching the canonical key order
        revs = sorted(by_obj[oid])
        base[oid] = revs[0] if len(revs) == 1 else revs
    return base


def base_form_problems(base: Any) -> list[str]:
    """Finite tokens naming every violation of the §5.6 form. Empty list means canonical form."""
    if not isinstance(base, dict):
        return ["base_not_object"]
    problems: list[str] = []
    for oid, val in base.items():
        if not (isinstance(oid, str) and oid):
            problems.append("object_id_invalid")
        if isinstance(val, bool):
            problems.append("boolean_revision")
        elif isinstance(val, int):
            if val < 1:
                problems.append("revision_not_positive")
        elif isinstance(val, list):
            if not val:
                problems.append("empty_list")
                continue
            if len(val) == 1:
                problems.append("singleton_list")
            if any(isinstance(x, bool) for x in val):
                problems.append("boolean_revision")
            elif not all(isinstance(x, int) for x in val):
                problems.append("revision_not_integer")
            elif any(x < 1 for x in val):
                problems.append("revision_not_positive")
            else:
                if len(set(val)) != len(val):
                    problems.append("duplicate_revision")
                if any(a >= b for a, b in zip(val, val[1:])) and len(set(val)) == len(val):
                    problems.append("not_strictly_ascending")
        else:
            problems.append("revision_not_integer")
    return problems


def verify_base(candidate: Any, pins: Iterable[Pair]) -> codes.Finding | None:
    """Check an alleged ``base`` (e.g. one carried by an approval binding) against local pins.

    Returns ``None`` when ``candidate`` is canonical *and* equals the base derived from
    ``pins`` (exact expansion: every pair once, no other pair). Otherwise returns an
    ``APPR_DIGEST_MISMATCH`` finding; the candidate is never repaired.
    """
    if base_form_problems(candidate):
        return codes.Finding(codes.APPR_DIGEST_MISMATCH, "binding", "base", "noncanonical_base_form")
    if candidate != derive_base(pins):
        return codes.Finding(codes.APPR_DIGEST_MISMATCH, "binding", "base", "base_not_derived_from_pins")
    return None


def group_binding_preimage(
    *, group_id: str, group_key: str, proposal_id: str, proposal_revision: int,
    context_digest: str, source: Mapping[str, Any], catalog_version: str, domain_id: str,
    base: Any, group: Mapping[str, Any],
) -> dict:
    """The exact DS-10 §3.5 group-binding object (digest domain ``prims.review.group/1``).

    Provided so PIN-01 vectors can be consumed; the group/approval digest itself and the
    approval binding are WP01/WP03 responsibilities.
    """
    return {
        "group_id": group_id,
        "group_key": group_key,
        "proposal_id": proposal_id,
        "proposal_revision": proposal_revision,
        "context_digest": context_digest,
        "source": dict(source),
        "catalog_version": catalog_version,
        "domain_id": domain_id,
        "base": base,
        "group": dict(group),
    }
