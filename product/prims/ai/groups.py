"""Group-level validation (DS-10 §2.3, §2.3.1, §2.4, §4.1, §4.2).

Each group is validated against *its own* temp IDs, the disclosed candidate snapshot
and the disclosed ``trusted_context`` only; a defect blocks that group and never
another (group independence). Typed-value / attribute-kind / relation-profile
semantics are delegated to the injected ``SharedCatalogValidator`` (WP01). What stays
here is WP02-owned structural orchestration and AI-specific rules:

* operation anchors and nested anchors against the exact source text;
* temp-ID uniqueness and group-local resolution (``GROUP_TEMP_DUPLICATE``,
  ``GROUP_INDEPENDENCE``);
* exact historical pins ``{existing_id, expected_revision}`` against the disclosed
  ``(object_id, revision)`` pairs (``GROUP_REF_UNAVAILABLE``; never retargeted);
* ``field_evidence`` structure, coverage and evidence-status consistency;
* trusted-context exact match (``GROUP_TRUSTED_CONTEXT``), incl. DC-01 relative time;
* ``unknowns`` slots: edge-xor-unknown for required reference slots.

Findings carry no values. Paths name schema fields and list indexes only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from . import codes
from .envelope import anchor_valid
from .ports import MissingSharedPort, SharedCatalogValidator
from .revision_set import Pair, derive_base, pins_of_group

BASES = ("source_anchor", "trusted_context", "derived", "unknown")
CERTAINTIES = (
    "explicit_statement", "deterministic_normalization", "contextual_resolution",
    "inferred_interpretation", "generated_suggestion", "unknown", "conflict",
)
EPISTEMIC = ("reported", "measured", "derived", "estimated", "assumed", "inferred", "unknown")
EVIDENCE_KEYS = frozenset(
    {"basis", "anchor", "context_ref", "derivation", "reason", "certainty", "epistemic_status"}
)
EVIDENCE_STATUSES = ("stated", "inferred", "pending")
STATED_CERTAINTY = ("explicit_statement", "deterministic_normalization")
_GROUP_CODES = frozenset({
    codes.GROUP_SEMANTIC, codes.GROUP_ANCHOR, codes.GROUP_REF_UNAVAILABLE, codes.GROUP_TRUSTED_CONTEXT,
    codes.GROUP_TEMP_DUPLICATE, codes.GROUP_INDEPENDENCE, codes.GROUP_SCOPE,
})


@dataclass(frozen=True)
class GroupResult:
    index: int
    group_key: str
    status: str  # "valid" | "blocked"
    findings: tuple[codes.Finding, ...] = ()
    warnings: tuple[codes.Finding, ...] = ()
    pins: tuple[Pair, ...] = ()
    base: Any = None  # PIN-01 ``base`` derived locally for a valid group, else None

    @property
    def primary(self) -> codes.Finding | None:
        """Deterministic primary error: the first finding in the fixed check sequence."""
        return self.findings[0] if self.findings else None


def strict_equal(a: Any, b: Any) -> bool:
    """Structural equality that does not conflate ``True``/``1`` or ``1``/``1.0``."""
    if type(a) is not type(b):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(strict_equal(a[k], b[k]) for k in a)
    if isinstance(a, list):
        return len(a) == len(b) and all(strict_equal(x, y) for x, y in zip(a, b))
    return a == b


def _is_int(v: Any) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


class _GroupValidator:
    def __init__(
        self, index: int, group: Mapping[str, Any], context: Mapping[str, Any],
        shared: SharedCatalogValidator, other_temp_ids: set[str],
    ):
        self.index = index
        self.group = group
        self.scope = f"group:{index}"
        self.text: str = context["source"]["text"]
        self.catalog = context["catalog"]
        self.trusted: Mapping[str, Any] = context["trusted_context"]
        self.shared = shared
        self.other_temp_ids = other_temp_ids
        self.candidates: dict[Pair, str] = {(c["object_id"], c["revision"]): c["type"] for c in context["candidates"]}
        self.findings: list[codes.Finding] = []
        self.temp_types: dict[str, str] = {}
        self._unknown_slots_pending: list = []
        self._relation_edges: list = []

    # -- helpers ---------------------------------------------------------------------
    def add(self, code: str, path: str, detail: str = "") -> None:
        self.findings.append(codes.Finding(code, self.scope, path, detail))

    def _anchor(self, anchor: Any, path: str, detail: str = "bad_anchor") -> None:
        if not anchor_valid(anchor, self.text):
            self.add(codes.GROUP_ANCHOR, path, detail)

    def _trusted_ref(self, ref: Any, path: str) -> None:
        """Exact-match of a ``TrustedContextRef`` against the disclosed ``trusted_context``."""
        ok = (
            isinstance(ref, dict) and set(ref) == {"context_ref", "value"}
            and isinstance(ref["context_ref"], str) and ref["context_ref"] in self.trusted
        )
        if ok:
            entry = self.trusted[ref["context_ref"]]
            ok = type(ref["value"]) is type(entry["value"]) and ref["value"] == entry["value"]
        if not ok:
            # generic: never echoes the reference, never reveals whether it exists
            self.add(codes.GROUP_TRUSTED_CONTEXT, path, "unresolved_trusted_context")

    # -- attribute value walk (anchors, trusted-context surface, DC-01) -----------------
    def _walk_value(self, node: Any, path: str, parent_key: str | None) -> None:
        if isinstance(node, list):
            for v in node:
                self._walk_value(v, path, parent_key)
            return
        if not isinstance(node, dict):
            return
        if "context_ref" in node and parent_key != "reference_time":
            self.add(codes.GROUP_TRUSTED_CONTEXT, path, "context_ref_outside_permitted_surface")
        if node.get("kind") == "relative" and "value" in node and "reference_time" not in node:
            # DC-01 / CK-2: a resolved relative time needs a disclosed trusted reference
            self.add(codes.GROUP_TRUSTED_CONTEXT, path, "relative_time_without_trusted_reference")
        for k, v in node.items():
            if k == "reference_time":
                self._trusted_ref(v, path)
            elif k in ("anchor", "relative_anchor"):
                self._anchor(v, path, "nested_anchor")
            else:
                self._walk_value(v, path, k)

    # -- evidence ------------------------------------------------------------------------
    def _evidence_entry(self, entry: Any, path: str) -> dict | None:
        if not isinstance(entry, dict) or not EVIDENCE_KEYS >= set(entry) or not (
            {"basis", "certainty", "epistemic_status"} <= set(entry)
        ):
            self.add(codes.GROUP_SEMANTIC, path, "evidence_shape")
            return None
        if entry["basis"] not in BASES or entry["certainty"] not in CERTAINTIES or entry["epistemic_status"] not in EPISTEMIC:
            self.add(codes.GROUP_SEMANTIC, path, "evidence_enum")
            return None
        basis = entry["basis"]
        text_fields = ("derivation", "reason")
        if any(k in entry and (not isinstance(entry[k], str) or not entry[k].strip()) for k in text_fields):
            self.add(codes.GROUP_SEMANTIC, path, "evidence_text_field")
            return None
        if basis == "source_anchor":
            if "context_ref" in entry:
                self.add(codes.GROUP_SEMANTIC, path, "evidence_basis_mismatch")
            if "anchor" not in entry:
                self.add(codes.GROUP_ANCHOR, path, "missing_anchor")
            else:
                self._anchor(entry["anchor"], path)
        elif basis == "trusted_context":
            if "context_ref" not in entry:
                self.add(codes.GROUP_TRUSTED_CONTEXT, path, "missing_context_ref")
            else:
                self._trusted_ref(entry["context_ref"], path)
            if "anchor" in entry:
                self._anchor(entry["anchor"], path)
        elif basis == "derived":
            if "derivation" not in entry:
                self.add(codes.GROUP_SEMANTIC, path, "derivation_required")
        else:  # unknown
            if "reason" not in entry or entry["certainty"] != "unknown":
                self.add(codes.GROUP_SEMANTIC, path, "unknown_basis_requires_reason_and_unknown_certainty")
        if entry["certainty"] == "inferred_interpretation" and "derivation" not in entry:
            self.add(codes.GROUP_SEMANTIC, path, "inferred_requires_derivation")
        return entry

    def _evidence_map(self, op: Mapping[str, Any], opath: str, required: set[str], allowed_prefixes: set[str],
                      allow_exact: set[str]) -> dict[str, dict]:
        ev = op["field_evidence"]
        out: dict[str, dict] = {}
        for key in ev:
            if key not in allow_exact and not any(key == p or key.startswith(p + ".") for p in allowed_prefixes):
                self.add(codes.GROUP_SEMANTIC, f"{opath}.field_evidence", "evidence_for_unasserted_field")
                continue
            e = self._evidence_entry(ev[key], f"{opath}.field_evidence")
            if e is not None:
                out[key] = e
        for r in sorted(required):
            if not any(k == r or k.startswith(r + ".") for k in ev):
                self.add(codes.GROUP_SEMANTIC, f"{opath}.field_evidence", "evidence_missing")
        return out

    # -- operations ----------------------------------------------------------------------
    def _create(self, i: int, op: Mapping[str, Any]) -> None:
        p = f"operations[{i}]"
        if not op["temp_id"].strip():
            self.add(codes.GROUP_SEMANTIC, p + ".temp_id", "empty_temp_id")
        if not op["label"].strip():
            self.add(codes.GROUP_SEMANTIC, p + ".label", "empty_label")
        self._anchor(op["anchor"], p + ".anchor")
        for prob in self.shared.check_object(self.catalog, op["type"], op["attributes"]):
            self.add(prob.code if prob.code in _GROUP_CODES else codes.GROUP_SEMANTIC, f"{p}.{prob.path}", prob.reason)
        for attr_value in op["attributes"].values():
            self._walk_value(attr_value, p + ".attributes", None)
        unknowns = op.get("unknowns", [])
        slots: dict[str, int] = {}
        for ui, u in enumerate(unknowns):
            up = f"{p}.unknowns[{ui}]"
            if not isinstance(u, dict) or set(u) != {"slot", "reason"}:
                # includes entries carrying an ID, revision or other identity: unknown is not an endpoint
                self.add(codes.GROUP_SEMANTIC, up, "unknown_entry_shape")
                continue
            if not isinstance(u["slot"], str) or not u["slot"].strip() or not isinstance(u["reason"], str) or not u["reason"].strip():
                self.add(codes.GROUP_SEMANTIC, up, "unknown_entry_reason_required")
                continue
            if u["slot"] in slots:
                self.add(codes.GROUP_SEMANTIC, up, "unknown_slot_duplicate")
            slots[u["slot"]] = ui
        rules = {r.slot: r for r in self.shared.reference_slots(self.catalog, op["type"])}
        for slot in slots:
            if slot not in rules:
                self.add(codes.GROUP_SEMANTIC, f"{p}.unknowns", "unknown_slot_not_declared")
        # evidence coverage: every model-supplied attribute and every unknowns entry
        required = {f"attributes.{a}" for a in op["attributes"]} | {f"unknowns.{s}" for s in slots}
        prefixes = {f"attributes.{a}" for a in op["attributes"]} | {f"unknowns.{s}" for s in slots}
        self._evidence_map(op, p, required, prefixes, set())
        self._unknown_slots_pending.append((i, op, set(slots), rules))

    def _resolve_ref(self, ref: Mapping[str, Any], path: str, rel_type: str, endpoint: str) -> str | None:
        """Return the endpoint's catalog type key, or None (finding already recorded)."""
        keys = set(ref)
        if keys == {"temp_id"}:
            tid = ref["temp_id"]
            if not isinstance(tid, str) or not tid:
                self.add(codes.GROUP_SEMANTIC, path, "ref_malformed")
                return None
            if tid in self.temp_types:
                return self.temp_types[tid]
            if tid in self.other_temp_ids:
                self.add(codes.GROUP_INDEPENDENCE, path, "cross_group_temp_reference")
            else:
                self.add(codes.GROUP_SEMANTIC, path, "temp_reference_unresolved")
            return None
        if keys == {"existing_id", "expected_revision"}:
            oid, rev = ref["existing_id"], ref["expected_revision"]
            if not isinstance(oid, str) or not oid or not _is_int(rev) or rev < 1:
                self.add(codes.GROUP_SEMANTIC, path, "pin_malformed")
                return None
            if (oid, rev) not in self.candidates:
                self.add(codes.GROUP_REF_UNAVAILABLE, path, "pin_not_disclosed")
                return None
            return self.candidates[(oid, rev)]
        if keys == {"existing_id"}:
            oid = ref["existing_id"]
            if not isinstance(oid, str) or not oid:
                self.add(codes.GROUP_SEMANTIC, path, "ref_malformed")
                return None
            if not self.shared.allows_logical_reference(self.catalog, rel_type, endpoint):
                self.add(codes.GROUP_SEMANTIC, path, "logical_reference_not_declared")
                return None
            revs = [r for (o, r) in self.candidates if o == oid]
            if not revs:
                self.add(codes.GROUP_REF_UNAVAILABLE, path, "logical_not_disclosed")
                return None
            return self.candidates[(oid, max(revs))]
        self.add(codes.GROUP_SEMANTIC, path, "ref_malformed")
        return None

    def _relation(self, i: int, op: Mapping[str, Any]) -> None:
        p = f"operations[{i}]"
        self._anchor(op["anchor"], p + ".anchor")
        types = {}
        for end in ("subject", "object"):
            types[end] = self._resolve_ref(op[end], f"{p}.{end}", op["rel_type"], end)
        if types["subject"] is not None and types["object"] is not None:
            for prob in self.shared.check_relation(
                self.catalog, op["rel_type"], types["subject"], types["object"], op["qualifiers"]
            ):
                self.add(prob.code if prob.code in _GROUP_CODES else codes.GROUP_SEMANTIC, f"{p}.{prob.path}", prob.reason)
        for q in op["qualifiers"].values():
            self._walk_value(q, p + ".qualifiers", None)
        status = op["qualifiers"].get("evidence_status")
        required = {"$assertion"} if status in ("stated", "inferred") else set()
        prefixes = {f"qualifiers.{q}" for q in op["qualifiers"]}
        ev = self._evidence_map(op, p, required, prefixes, {"$assertion"})
        a = ev.get("$assertion")
        if a is not None:
            if status == "stated" and not (
                (a["basis"] == "source_anchor" and a["certainty"] in STATED_CERTAINTY)
                or a["basis"] == "trusted_context"
            ):
                self.add(codes.GROUP_SEMANTIC, p + ".field_evidence", "stated_without_explicit_support")
            if status == "inferred" and not (a["basis"] == "derived" and a["certainty"] == "inferred_interpretation"):
                self.add(codes.GROUP_SEMANTIC, p + ".field_evidence", "inferred_without_derivation")
        self._relation_edges.append(op)

    def _finish_unknown_slots(self) -> None:
        for i, op, slots, rules in self._unknown_slots_pending:
            for slot, rule in rules.items():
                has_edge = any(
                    r["rel_type"] == rule.relation and r[rule.endpoint].get("temp_id") == op["temp_id"]
                    for r in self._relation_edges
                    if isinstance(r[rule.endpoint], dict)
                )
                has_unknown = slot in slots
                if rule.required and has_edge == has_unknown:  # neither, or both: GROUP_SEMANTIC
                    self.add(codes.GROUP_SEMANTIC, f"operations[{i}]", "required_slot_edge_xor_unknown")

    def run(self) -> list[codes.Finding]:
        ops = self.group["operations"]
        if not ops:
            self.add(codes.GROUP_SEMANTIC, "operations", "empty_group")
            return self.findings
        # pass 1: temp IDs of this group
        for i, op in enumerate(ops):
            if op["op"] == "create_object":
                tid = op["temp_id"]
                if tid in self.temp_types:
                    self.add(codes.GROUP_TEMP_DUPLICATE, f"operations[{i}].temp_id", "duplicate_temp_id")
                else:
                    self.temp_types[tid] = op["type"]
        # pass 2: operations in order
        for i, op in enumerate(ops):
            (self._create if op["op"] == "create_object" else self._relation)(i, op)
        self._finish_unknown_slots()
        return self.findings


def validate_group(
    index: int, group: Mapping[str, Any], context: Mapping[str, Any],
    shared: SharedCatalogValidator, other_temp_ids: set[str],
) -> GroupResult:
    """Validate one structurally well-formed group; independent of every other group."""
    if shared is None:
        raise MissingSharedPort("SharedCatalogValidator is required to validate a group")
    findings = _GroupValidator(index, group, context, shared, other_temp_ids).run()
    # de-duplicate identical findings while keeping first-seen order (deterministic)
    seen: set[codes.Finding] = set()
    uniq = tuple(f for f in findings if not (f in seen or seen.add(f)))
    if uniq:
        return GroupResult(index, group["group_key"], "blocked", uniq)
    pins = pins_of_group(group)
    return GroupResult(index, group["group_key"], "valid", (), (), tuple(sorted(pins)), derive_base(pins))


def intra_response_duplicate_warnings(groups: Sequence[Mapping[str, Any]]) -> dict[int, codes.Finding]:
    """Advisory-only content-equality candidates between groups of one response (DS-10 §5.1).

    Equality of operations is never identity and never blocks; cross-request/cross-domain
    comparison needs authoritative local state and is out of scope here.
    """
    out: dict[int, codes.Finding] = {}
    for j in range(len(groups)):
        for i in range(j):
            if strict_equal(groups[i]["operations"], groups[j]["operations"]):
                out[j] = codes.Finding(codes.GROUP_DUPLICATE_CANDIDATE, f"group:{j}", "", "intra_response_equal_content")
                break
    return out
