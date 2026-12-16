"""Private L1 WP02/WP03 shared group-validation adapter (pure).

WP03 review/admission must classify groups with the same structural rules and
diagnostics as the accepted WP02 persistence path (VA-01–VA-04, R1-L1-04-A01-RP01).
This adapter constructs no second validator: it runs the existing pure WP02
``groups.validate_group`` and, for an otherwise-valid group requiring deferred
interval/actual-use semantics, applies the existing ``persisted`` OD-2 gate.
"""

from __future__ import annotations

from typing import Any, Iterable, Mapping

from . import codes, groups, persisted


def validate_group(index: int, group: Mapping[str, Any], context: Mapping[str, Any],
                   shared, other_temp_ids: Iterable[str] = ()) -> groups.GroupResult:
    """Run the actual WP02 pure validation, then the existing OD-2 L1 gate."""
    result = groups.validate_group(index, group, context, shared, set(other_temp_ids))
    if result.status == "valid":
        path = persisted.requires_unavailable_validation(group)
        if path is not None:
            finding = codes.Finding(
                codes.GROUP_SEMANTIC, f"group:{index}",
                persisted.INTERVAL_CHECKS_UNAVAILABLE, path)
            return groups.GroupResult(index, result.group_key, "blocked", (finding,), (), (), None)
    return result
