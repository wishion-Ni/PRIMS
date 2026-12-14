"""LABELED TEST DOUBLES for the WP01-owned shared services.

These stand in for ``DigestPort`` and ``SharedCatalogValidator`` so the WP02 pure
orchestration can be exercised before WP01's interfaces are frozen. They are **not**
the shared engine, are never imported by ``prims.ai``, and passing results obtained
with them prove nothing about WP01 correctness (only that WP02's orchestration and the
double agree). Where the double reproduces an accepted DS-10 digest vector, that shows
the *double* matches the specification, not that WP01's implementation does.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Mapping

from prims.ai.codes import GROUP_SEMANTIC
from prims.ai.ports import EDGE_ONLY, EDGE_OR_UNKNOWN, OPTIONAL, Problem, SlotRule

DOUBLE_LABEL = "TEST DOUBLE - NOT THE WP01 ENGINE"


class DoubleDigest:
    """Reference rendering of ``prims.canonical/python-sorted-json/1`` for fixture checking.

    Implements DS-10 section 3.1/3.2 for the logical types used by the fixtures only
    (null, bool, str, list, dict, int); floats and unsupported types raise.
    """

    label = DOUBLE_LABEL

    def canonical_bytes(self, value: Any) -> bytes:
        self._check(value)
        return json.dumps(
            value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False
        ).encode("utf-8")

    def digest(self, domain: str, value: Any) -> str:
        return "sha256:" + hashlib.sha256(domain.encode("utf-8") + b"\n" + self.canonical_bytes(value)).hexdigest()

    def _check(self, v: Any) -> None:
        if v is None or isinstance(v, (bool, str)):
            return
        if isinstance(v, int):
            if abs(v) > 2**53:
                raise ValueError("CANON_INT_RANGE")
            return
        if isinstance(v, list):
            for x in v:
                self._check(x)
            return
        if isinstance(v, dict):
            for k, x in v.items():
                if not isinstance(k, str):
                    raise ValueError("CANON_UNSUPPORTED_TYPE")
                self._check(x)
            return
        raise ValueError("CANON_UNSUPPORTED_TYPE")


_TIME_KINDS = {"instant", "interval", "relative", "unknown"}


def _is_unknown(v: Any) -> bool:
    return isinstance(v, dict) and set(v) == {"unknown", "reason"} and v["unknown"] is True \
        and isinstance(v["reason"], str) and bool(v["reason"].strip())


def _kind_ok(kind: Any, value: Any) -> bool:
    if _is_unknown(value):
        return True
    if isinstance(kind, dict) and "enum" in kind:
        return isinstance(value, str) and value in kind["enum"]
    if kind == "text":
        return isinstance(value, str)
    if kind == "integer":
        return isinstance(value, int) and not isinstance(value, bool) and abs(value) <= 2**53
    if kind == "time":
        return isinstance(value, dict) and value.get("kind") in _TIME_KINDS
    if kind == "quantity":
        return isinstance(value, dict) and "definition" in value and isinstance(value.get("value"), str)
    if kind == "actor":
        return isinstance(value, dict) and set(value) == {"actor_id"} and isinstance(value["actor_id"], str)
    return False


class DoubleCatalogValidator:
    """Minimal declarative checker over catalogs shaped like DS-10 section 2.2."""

    label = DOUBLE_LABEL

    def __init__(self, slot_rules: Mapping[str, list[SlotRule]] | None = None, navigation: set[str] | None = None,
                 pending: set[str] | None = None, identity_attributes: Mapping[str, list[str]] | None = None):
        self._slots = dict(slot_rules or {})
        # TEST PROFILE: which attributes of a type identify a participant (provisional, labeled).
        self._identity = {k: list(v) for k, v in (identity_attributes or {}).items()}
        self._navigation = set(navigation or ())
        self._pending = set(pending or ())  # "<rel_type>.<endpoint>" positions declared pending-capable

    def check_object(self, catalog, type_key, attributes):
        t = catalog["object_types"].get(type_key)
        if t is None:
            return [Problem(GROUP_SEMANTIC, "type", "unknown_type")]
        out = []
        for name, value in attributes.items():
            if name not in t["attributes"]:
                out.append(Problem(GROUP_SEMANTIC, "attributes", "unknown_attribute"))
            elif not _kind_ok(t["attributes"][name], value):
                out.append(Problem(GROUP_SEMANTIC, "attributes", "attribute_kind"))
        return out

    def check_relation(self, catalog, rel_type, subject_type, object_type, qualifiers):
        r = catalog["relation_types"].get(rel_type)
        if r is None:
            return [Problem(GROUP_SEMANTIC, "rel_type", "unknown_relation")]
        out = []
        if subject_type not in r["subject"] or object_type not in r["object"]:
            out.append(Problem(GROUP_SEMANTIC, "rel_type", "endpoint_type_not_allowed"))
        for q, allowed in r["qualifiers"].items():
            if q not in qualifiers:
                out.append(Problem(GROUP_SEMANTIC, "qualifiers", "qualifier_missing"))
            elif qualifiers[q] not in allowed:
                out.append(Problem(GROUP_SEMANTIC, "qualifiers", "qualifier_value"))
        for q in qualifiers:
            if q not in r["qualifiers"]:
                out.append(Problem(GROUP_SEMANTIC, "qualifiers", "qualifier_not_declared"))
        return out

    def allows_logical_reference(self, catalog, rel_type, endpoint):
        return f"{rel_type}.{endpoint}" in self._navigation

    def reference_slots(self, catalog, type_key):
        return list(self._slots.get(type_key, ()))

    def qualifier_evidence_required(self, catalog, rel_type):
        """Test-profile rule: every declared qualifier except role/evidence_status is scientific."""
        r = catalog["relation_types"].get(rel_type)
        if r is None:
            return []
        return sorted(q for q in r["qualifiers"] if q not in ("role", "evidence_status"))

    def allows_pending_participant(self, catalog, rel_type, endpoint):
        return f"{rel_type}.{endpoint}" in self._pending

    def participant_identity_attributes(self, catalog, type_key):
        """Test-profile declaration (labeled, provisional): identity attributes per catalog type."""
        return list(self._identity.get(type_key, ()))


CF02_SLOT_RULES = {
    "experiment_attempt": [SlotRule("plan_ref", "attempt_realizes_plan", "subject", EDGE_OR_UNKNOWN)],
    "configuration_use_binding": [
        # mandatory actual-use endpoints: edges only, never replaceable by an unknown (DS-10 2.3.1)
        SlotRule("binding_of_attempt", "binding_of_attempt", "subject", EDGE_ONLY),
        SlotRule("binding_uses_instrument", "binding_uses_instrument", "subject", EDGE_ONLY),
        SlotRule("configuration_ref", "binding_uses_configuration", "subject", EDGE_OR_UNKNOWN),
        SlotRule("calibration_refs", "binding_uses_calibration", "subject", OPTIONAL),
    ],
}
