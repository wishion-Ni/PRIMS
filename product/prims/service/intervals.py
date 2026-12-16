"""L1 fail-closed boundary for interval and actual-use validation (OD-2).

D-03 / IV-T interval tables, interval classification and actual-use conflict
checks are explicitly deferred beyond the bounded L1 WP03 checkpoint.  WP03
must never skip a required check: a group that would require one of those
checks is refused with ``GROUP_SEMANTIC`` and the safe locator
``interval_checks_unavailable`` (``prims.core.contracts.INTERVAL_CHECKS_UNAVAILABLE``).

This module deliberately does **not** implement interval algebra, a
classifier, interval tables or actual-use conflict detection.  It only
recognizes the shapes that require those deferred rules and fails closed.
"""

from __future__ import annotations

from typing import Any

from prims.core import contracts as C
from prims.core.errors import PrimsError

#: Object types whose accepted use requires the deferred actual-use/interval rules.
ACTUAL_USE_TYPES = frozenset({"configuration_use_binding"})

#: Relation types that establish or inspect actual-use bindings.
ACTUAL_USE_RELATIONS = frozenset({
    "binding_of_attempt",
    "binding_uses_instrument",
    "binding_uses_configuration",
    "binding_uses_calibration",
    "observation_uses_condition",
})


def _refuse() -> None:
    raise PrimsError(
        "GROUP_SEMANTIC",
        "interval or actual-use validation is not available at the L1 checkpoint",
        path=C.INTERVAL_CHECKS_UNAVAILABLE,
    )


def _contains_interval(value: Any) -> bool:
    """True when a value contains a TimeExpr interval (or any interval-shaped time)."""
    if isinstance(value, dict):
        if value.get("kind") == "interval":
            return True
        return any(_contains_interval(v) for v in value.values())
    if isinstance(value, list):
        return any(_contains_interval(v) for v in value)
    return False


def requires_unavailable_validation(group: Any) -> bool:
    """Conservatively detect a group that needs the deferred interval/actual-use checks."""
    if not isinstance(group, dict):
        return False
    operations = group.get("operations")
    if not isinstance(operations, list):
        return False
    for op in operations:
        if not isinstance(op, dict):
            continue
        kind = op.get("op")
        if kind == "create_object":
            if op.get("type") in ACTUAL_USE_TYPES:
                return True
            attributes = op.get("attributes")
            if isinstance(attributes, dict):
                if "effective_scope" in attributes:
                    return True
                if _contains_interval(attributes):
                    return True
        elif kind == "add_relation":
            if op.get("rel_type") in ACTUAL_USE_RELATIONS:
                return True
            if _contains_interval(op.get("qualifiers")):
                return True
    return False


def require_supported(group: Any) -> None:
    """Fail closed if the group requires the unavailable interval/actual-use validation."""
    if requires_unavailable_validation(group):
        _refuse()
