"""Pure persisted group-diagnostic representation and the L1 fail-closed gates (R1-L1-02-A01).

This module has no I/O and imports nothing from the store, service or catalog packages
(``test_purity`` enforces it). It defines, in one reviewable place:

1. the exact JSON shape written to ``group_state.codes`` for every group (the *persisted
   diagnostic representation* that the later WP02/WP03 validator-equivalence check compares);
2. the OD-2 gate: a group that would need the deferred interval / actual-use checks is refused with
   ``GROUP_SEMANTIC`` and the safe locator ``interval_checks_unavailable``, never silently accepted;
3. the re-classification of a ``ValidationOutcome`` after that gate (a response whose only valid
   groups were gated is ``held/NO_REVIEWABLE_GROUP``).

Persisted representation (``group_state.codes`` is a JSON array; the DDL trigger enforces the first
four rules, the rest is this module's contract):

* each element is an object ``{"class", "code", "path", "detail"}``;
* ``class`` is ``"block"`` for a blocking finding (the group is ``blocked`` iff at least one
  ``block`` element exists - the DDL checks this equivalence), ``"review"`` for an advisory the
  reviewer must acknowledge before approving (``GROUP_DUPLICATE_CANDIDATE``,
  ``GROUP_ACTUAL_USE_OVERLAP_UNKNOWN``) and ``"info"`` is reserved and never written by WP02;
* ``code`` is an existing DS-10 ``GROUP_*`` code; ``path`` is the finite structural locator of the
  finding (schema field names and list indexes, never a value or an identifier). An empty finding
  path is stored as ``"group"``;
* ``detail`` is the finite internal reason token (informational; **not** part of the equivalence key);
* order is the fixed check sequence of ``groups.validate_group`` (blocking findings first, then
  advisories in index order), with exact duplicates removed. The equivalence key of one element is
  ``(class, code, path)``; WP03 acknowledges review elements by ``(code, path)``.

A valid group persists ``codes == []`` plus any ``review`` advisories; its ``base_canonical`` is the
PIN-01 derivation of its exact pin rows; a blocked group persists no pins and ``base == {}``.
No outward detail carries a model value, a candidate id, a temp id or an attribute name.
"""

from __future__ import annotations

import dataclasses
from typing import Any, Mapping

from . import codes
from .groups import GroupResult
from .pipeline import ValidationOutcome

CLASS_BLOCK = "block"
CLASS_REVIEW = "review"
CLASS_INFO = "info"  # reserved by the DDL; never written here

#: Advisory (non-blocking) group codes that the reviewer must acknowledge.
REVIEW_CODES = frozenset({codes.GROUP_DUPLICATE_CANDIDATE, "GROUP_ACTUAL_USE_OVERLAP_UNKNOWN"})

#: OD-2 safe locator (equal to ``prims.core.contracts.INTERVAL_CHECKS_UNAVAILABLE``).
INTERVAL_CHECKS_UNAVAILABLE = "interval_checks_unavailable"

#: Object types / relation types whose accepted use requires the deferred actual-use / interval rules
#: (the same recognized shapes as the independent WP03 fail-closed boundary; see the evidence file).
ACTUAL_USE_TYPES = frozenset({"configuration_use_binding"})
ACTUAL_USE_RELATIONS = frozenset({
    "binding_of_attempt", "binding_uses_instrument", "binding_uses_configuration",
    "binding_uses_calibration", "observation_uses_condition",
})


def _entry(klass: str, finding: codes.Finding) -> dict[str, str]:
    return {"class": klass, "code": finding.code, "path": finding.path or "group", "detail": finding.detail or ""}


def group_codes(result: GroupResult) -> list[dict[str, str]]:
    """The exact ``group_state.codes`` array for one validated group (see the module docstring)."""
    out: list[dict[str, str]] = []
    seen: set[tuple[str, str, str]] = set()
    for f in result.findings:
        e = _entry(CLASS_BLOCK, f)
        key = (e["class"], e["code"], e["path"])
        if key not in seen:
            seen.add(key)
            out.append(e)
    for f in result.warnings:
        e = _entry(CLASS_REVIEW if f.code in REVIEW_CODES else CLASS_INFO, f)
        if e["class"] == CLASS_INFO:  # never written: an unknown advisory is a defect, not a silent drop
            raise ValueError("unknown advisory code in a validated group")
        key = (e["class"], e["code"], e["path"])
        if key not in seen:
            seen.add(key)
            out.append(e)
    return out


def equivalence_key(entries: list[Mapping[str, Any]]) -> list[tuple[str, str, str]]:
    """The comparison key of a persisted code array (``detail`` is informational only)."""
    return [(e["class"], e["code"], e["path"]) for e in entries]


def outward_codes(entries: list[Mapping[str, Any]]) -> list[dict[str, str]]:
    """``GroupValidation.codes``: ``[{"code", "path"}]`` for blocking and review elements."""
    return [{"code": e["code"], "path": e["path"]} for e in entries]


# --- OD-2 gate ---------------------------------------------------------------------------------

def _contains_interval(value: Any) -> bool:
    if isinstance(value, dict):
        return value.get("kind") == "interval" or any(_contains_interval(v) for v in value.values())
    if isinstance(value, list):
        return any(_contains_interval(v) for v in value)
    return False


def requires_unavailable_validation(group: Any) -> str | None:
    """Return the structural path of the first operation that needs a deferred interval/actual-use
    check (conservative: a recognized shape is refused), else ``None``. Pure and total."""
    if not isinstance(group, dict) or not isinstance(group.get("operations"), list):
        return None
    for i, op in enumerate(group["operations"]):
        if not isinstance(op, dict):
            continue
        base = f"operations[{i}]"
        if op.get("op") == "create_object":
            if op.get("type") in ACTUAL_USE_TYPES:
                return base + ".type"
            attrs = op.get("attributes")
            if isinstance(attrs, dict):
                if "effective_scope" in attrs:
                    return base + ".attributes"
                if _contains_interval(attrs):
                    return base + ".attributes"
        elif op.get("op") == "add_relation":
            if op.get("rel_type") in ACTUAL_USE_RELATIONS:
                return base + ".rel_type"
            if _contains_interval(op.get("qualifiers")):
                return base + ".qualifiers"
    return None


def apply_l1_gates(outcome: ValidationOutcome) -> ValidationOutcome:
    """Apply the OD-2 gate to every otherwise-valid group and re-classify the outcome.

    A gated group becomes ``blocked/GROUP_SEMANTIC`` with the safe locator
    ``interval_checks_unavailable`` (the finding path is that locator, as in the independent WP03
    boundary; the detail token is the structural operation path). Valid siblings are unchanged. If no group remains valid the response is
    ``held/NO_REVIEWABLE_GROUP`` and nothing is stored as a proposal.
    """
    if outcome.kind != "reviewable" or outcome.validated is None:
        return outcome
    parsed_groups = outcome.validated.payload["groups"]
    new: list[GroupResult] = []
    changed = False
    for r in outcome.groups:
        path = requires_unavailable_validation(parsed_groups[r.index]) if r.status == "valid" else None
        if path is None:
            new.append(r)
            continue
        changed = True
        f = codes.Finding(codes.GROUP_SEMANTIC, f"group:{r.index}", INTERVAL_CHECKS_UNAVAILABLE, path)
        new.append(dataclasses.replace(r, status="blocked", findings=(f,), pins=(), base=None))
    if not changed:
        return outcome
    if not any(r.status == "valid" for r in new):
        none_f = codes.Finding(codes.NO_REVIEWABLE_GROUP, "envelope", "groups", "all_groups_blocked")
        return ValidationOutcome("held", none_f, tuple(new), None, outcome.raw_sha256)
    validated = dataclasses.replace(outcome.validated, groups=tuple(new))
    return dataclasses.replace(outcome, groups=tuple(new), validated=validated)
