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
* ``field_evidence`` structure, exact asserted paths, coverage and evidence-status consistency;
  every present anchor / trusted-context reference is validated whatever the evidence basis;
* trusted-context exact match (``GROUP_TRUSTED_CONTEXT``), incl. DC-01 relative time;
* ``unknowns`` slots: mandatory edge-only, edge-or-explicit-unknown and optional slots;
* ``pending`` only with the catalog-declared ``unresolved_participant`` endpoint declaration, its own
  evidence and endpoint permission (DS-10 section 2.3.1, RD-01); see ``_finish_pending`` for why no
  pending edge is currently representable.

Group-local vs envelope-wide (interpretation I-05): wire *keys* (unknown or missing operation
keys other than ``anchor``, operation names, ``depends_on``) are envelope contract faults checked in
``envelope``; everything about an operation's *content* - absent/invalid anchor, wrongly typed
containers, references, evidence - blocks only the owning group here.

Findings carry no values. Paths name schema fields and list indexes only.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Sequence

from . import codes
from .envelope import anchor_valid
from .limits import V1_LIMITS
from .ports import (
    EDGE_ONLY, EDGE_OR_UNKNOWN, FALLBACK_LOCATION, FALLBACK_REASON, OPTIONAL, SAFE_LOCATIONS,
    SAFE_REASONS, MissingSharedPort, Problem, SharedCatalogValidator,
)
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
# RD-01 (Owner-approved): the catalog-declared relation qualifier that declares the participant at one
# endpoint unresolved. It lives in the existing qualifiers container; it is not a new wire field.
UNRESOLVED_PARTICIPANT = "unresolved_participant"
STATED_CERTAINTY = ("explicit_statement", "deterministic_normalization")
_FIELD_TEXT_LIMIT = V1_LIMITS.string_code_points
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


def _is_str(v: Any) -> bool:
    return isinstance(v, str)


def _nonblank(v: Any) -> bool:
    return isinstance(v, str) and bool(v.strip())


def _field_text_ok(v: Any) -> bool:
    """Existing DS-10 string-field constraints for labels and evidence text (pure)."""
    if not isinstance(v, str) or "\x00" in v or len(v) > _FIELD_TEXT_LIMIT:
        return False
    try:
        v.encode("utf-8", "strict")
    except UnicodeEncodeError:
        return False
    return True


def asserted_value_paths(prefix: str, name: str, value: Any) -> set[str]:
    """Evidence paths legitimately attached to one asserted value.

    The exact path ``<prefix>.<name>`` is always the value itself. A descendant path is permitted
    only for a ``time`` interval (DS-10 section 2.3.1, interval boundaries): ``.start`` / ``.end``
    when that endpoint is actually present in the value, and ``.boundary`` (the anchor of the
    stated common transition). No other descendant is evidence for any value; in particular a
    scalar has no descendants.
    """
    base = f"{prefix}.{name}"
    paths = {base}
    if isinstance(value, dict) and value.get("kind") == "interval":
        for end in ("start", "end"):
            if end in value:
                paths.add(f"{base}.{end}")
        paths.add(f"{base}.boundary")
    return paths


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
        self.temp_types: dict[str, str | None] = {}
        self._slot_checks: list = []
        self._relation_edges: list = []
        self._relation_checks: list = []

    # -- helpers ---------------------------------------------------------------------
    def add(self, code: str, path: str, detail: str = "") -> None:
        self.findings.append(codes.Finding(code, self.scope, path, detail))

    def _anchor(self, anchor: Any, path: str, detail: str = "bad_anchor") -> None:
        if not anchor_valid(anchor, self.text):
            self.add(codes.GROUP_ANCHOR, path, detail)

    def _operation_anchor(self, op: Mapping[str, Any], p: str) -> None:
        """DS-10 section 2.4: a missing anchor blocks the group; so does an invalid one."""
        if "anchor" not in op:
            self.add(codes.GROUP_ANCHOR, p + ".anchor", "missing_anchor")
        else:
            self._anchor(op["anchor"], p + ".anchor")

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

    def _shared_problems(self, problems: Any, prefix: str) -> None:
        """Map shared-validator problems onto existing group codes, permitted structural
        locations and finite reason tokens. Nothing a port returns is forwarded verbatim."""
        try:
            items = list(problems)
        except TypeError:
            items = [None]
        for prob in items:
            if isinstance(prob, Problem):
                code = prob.code if isinstance(prob.code, str) and prob.code in _GROUP_CODES else codes.GROUP_SEMANTIC
                loc = prob.path if isinstance(prob.path, str) and prob.path in SAFE_LOCATIONS else FALLBACK_LOCATION
                reason = prob.reason if isinstance(prob.reason, str) and prob.reason in SAFE_REASONS else FALLBACK_REASON
            else:
                code, loc, reason = codes.GROUP_SEMANTIC, FALLBACK_LOCATION, FALLBACK_REASON
            self.add(code, f"{prefix}.{loc}", reason)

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
        if (entry["basis"] not in BASES or entry["certainty"] not in CERTAINTIES
                or entry["epistemic_status"] not in EPISTEMIC):
            self.add(codes.GROUP_SEMANTIC, path, "evidence_enum")
            return None
        basis = entry["basis"]
        text_fields = ("derivation", "reason")
        if any(k in entry and (not _field_text_ok(entry[k]) or not entry[k].strip())
               for k in text_fields):
            self.add(codes.GROUP_SEMANTIC, path, "evidence_text_field")
            return None
        if basis == "source_anchor":
            if "context_ref" in entry:
                self.add(codes.GROUP_SEMANTIC, path, "evidence_basis_mismatch")
            if "anchor" not in entry:
                self.add(codes.GROUP_ANCHOR, path, "missing_anchor")
        elif basis == "trusted_context":
            if "context_ref" not in entry:
                self.add(codes.GROUP_TRUSTED_CONTEXT, path, "missing_context_ref")
        elif basis == "derived":
            if "derivation" not in entry:
                self.add(codes.GROUP_SEMANTIC, path, "derivation_required")
        else:  # unknown
            if "reason" not in entry or entry["certainty"] != "unknown":
                self.add(codes.GROUP_SEMANTIC, path, "unknown_basis_requires_reason_and_unknown_certainty")
        # Whatever the basis, a *present* anchor and a *present* trusted-context reference are
        # asserted content and must verify exactly (DS-10 sections 2.3.1, 2.4).
        if "anchor" in entry:
            self._anchor(entry["anchor"], path)
        if "context_ref" in entry:
            self._trusted_ref(entry["context_ref"], path)
        if entry["certainty"] == "inferred_interpretation" and "derivation" not in entry:
            self.add(codes.GROUP_SEMANTIC, path, "inferred_requires_derivation")
        return entry

    def _evidence_map(self, op: Mapping[str, Any], opath: str, permitted: set[str],
                      required: set[str]) -> dict[str, dict]:
        """Validate ``field_evidence`` against the *exact* set of asserted paths."""
        ev = op["field_evidence"]
        out: dict[str, dict] = {}
        if not isinstance(ev, dict):
            self.add(codes.GROUP_SEMANTIC, f"{opath}.field_evidence", "evidence_shape")
            return out
        for key in ev:
            if key not in permitted:
                self.add(codes.GROUP_SEMANTIC, f"{opath}.field_evidence", "evidence_for_unasserted_field")
                continue
            e = self._evidence_entry(ev[key], f"{opath}.field_evidence")
            if e is not None:
                out[key] = e
        for r in sorted(required):
            if r not in ev:
                self.add(codes.GROUP_SEMANTIC, f"{opath}.field_evidence", "evidence_missing")
        return out

    # -- operations ----------------------------------------------------------------------
    def _create(self, i: int, op: Mapping[str, Any]) -> None:
        p = f"operations[{i}]"
        if not _is_str(op["temp_id"]) or not op["temp_id"].strip():
            self.add(codes.GROUP_SEMANTIC, p + ".temp_id", "empty_temp_id")
        if not _is_str(op["label"]) or not op["label"].strip():
            self.add(codes.GROUP_SEMANTIC, p + ".label", "empty_label")
        elif not _field_text_ok(op["label"]):
            self.add(codes.GROUP_SEMANTIC, p + ".label", "label_text_field")
        self._operation_anchor(op, p)
        typed = _is_str(op["type"])
        attrs = op["attributes"] if isinstance(op["attributes"], dict) else None
        if not typed:
            self.add(codes.GROUP_SEMANTIC, p + ".type", "operation_container_type")
        if attrs is None:
            self.add(codes.GROUP_SEMANTIC, p + ".attributes", "operation_container_type")
        if typed and attrs is not None:
            self._shared_problems(self.shared.check_object(self.catalog, op["type"], attrs), p)
        for attr_value in (attrs or {}).values():
            self._walk_value(attr_value, p + ".attributes", None)
        raw_unknowns = op.get("unknowns", [])
        if not isinstance(raw_unknowns, list):
            self.add(codes.GROUP_SEMANTIC, p + ".unknowns", "operation_container_type")
            raw_unknowns = []
        slots: dict[str, int] = {}
        for ui, u in enumerate(raw_unknowns):
            up = f"{p}.unknowns[{ui}]"
            if not isinstance(u, dict) or set(u) != {"slot", "reason"}:
                # includes entries carrying an ID, revision or other identity: unknown is not an endpoint
                self.add(codes.GROUP_SEMANTIC, up, "unknown_entry_shape")
                continue
            if not _nonblank(u["slot"]) or not _nonblank(u["reason"]):
                self.add(codes.GROUP_SEMANTIC, up, "unknown_entry_reason_required")
                continue
            if u["slot"] in slots:
                self.add(codes.GROUP_SEMANTIC, up, "unknown_slot_duplicate")
            slots[u["slot"]] = ui
        rules = {r.slot: r for r in self.shared.reference_slots(self.catalog, op["type"])} if typed else {}
        for slot in slots:
            if slot not in rules:
                self.add(codes.GROUP_SEMANTIC, f"{p}.unknowns", "unknown_slot_not_declared")
        # evidence: every model-supplied attribute value and every unknowns entry, at exact paths
        permitted: set[str] = set()
        required: set[str] = set()
        for name, value in (attrs or {}).items():
            permitted |= asserted_value_paths("attributes", name, value)
            required.add(f"attributes.{name}")
        for s in slots:
            permitted.add(f"unknowns.{s}")
            required.add(f"unknowns.{s}")
        self._evidence_map(op, p, permitted, required)
        if typed:
            self._slot_checks.append((i, op, set(slots), rules))

    def _resolve_ref(self, ref: Any, path: str, rel_type: Any, endpoint: str) -> str | None:
        """Return the endpoint's catalog type key, or None (finding already recorded)."""
        if not isinstance(ref, dict):
            self.add(codes.GROUP_SEMANTIC, path, "ref_malformed")
            return None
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
            if not isinstance(rel_type, str) or not self.shared.allows_logical_reference(self.catalog, rel_type, endpoint):
                self.add(codes.GROUP_SEMANTIC, path, "logical_reference_not_declared")
                return None
            revs = [r for (o, r) in self.candidates if o == oid]
            if not revs:
                self.add(codes.GROUP_REF_UNAVAILABLE, path, "logical_not_disclosed")
                return None
            return self.candidates[(oid, max(revs))]
        self.add(codes.GROUP_SEMANTIC, path, "ref_malformed")
        return None

    def _finish_pending(self) -> None:
        """Unresolved-participant declaration and ``pending`` (DS-10 2.3.1; RD-01, RD01-I01..I08).

        Object identity, attribute completeness and relation evidence status are independent: an
        identified participant with unknown attributes may have a stated or inferred association
        (nothing here looks at attributes). The only way to say that a participant at a relation
        endpoint is unresolved is the catalog-declared relation qualifier ``unresolved_participant``
        (value ``subject`` or ``object``) with its own ``field_evidence`` entry. ``pending`` and the
        declaration require each other, and for the one declared endpoint all of these must hold:
        a valid reference, endpoint-specific catalog permission, the declaration's own evidence and
        unknown-basis assertion evidence. A temp ID, an ordinary Unknown value, an ``unknowns`` slot
        or relation-level unknown evidence alone is never a declaration.

        Representability (RD01-I07/I08): every legal endpoint form names a concrete record - an
        exact pin or logical reference names an established identity (a declaration contradicts it);
        a group-local ``temp_id`` names a *new* record, and the pure logic cannot tell a
        source-grounded record from a placeholder created only to give the edge an endpoint. So no
        pending edge is accepted: the unresolved participant is preserved in the response's
        ``unresolved`` mention list instead and the contract gap is reported (see
        INTEGRATION_CONTRACT.md section 6 and RD-01). This is the single point to revisit once the
        Owner decides how a genuine unresolved participant is represented.
        """
        for i, op, status, ev in self._relation_checks:
            p = f"operations[{i}]"
            q = op["qualifiers"] if isinstance(op["qualifiers"], dict) else {}
            declared = UNRESOLVED_PARTICIPANT in q
            if status == "pending" and not declared:
                self.add(codes.GROUP_SEMANTIC, p + ".qualifiers", "pending_without_declared_unresolved_participant")
            if not declared:
                continue
            end = q[UNRESOLVED_PARTICIPANT]
            if end not in ("subject", "object"):
                self.add(codes.GROUP_SEMANTIC, p + ".qualifiers", "unresolved_participant_value")
                continue
            if status != "pending":
                # an established (stated/inferred) association cannot also declare its participant unresolved
                self.add(codes.GROUP_SEMANTIC, p + ".qualifiers", "declaration_requires_pending")
                continue
            if not self.shared.allows_pending_participant(self.catalog, op["rel_type"], end):
                self.add(codes.GROUP_SEMANTIC, f"{p}.{end}", "pending_endpoint_not_permitted")
            if f"qualifiers.{UNRESOLVED_PARTICIPANT}" not in ev:
                self.add(codes.GROUP_SEMANTIC, p + ".field_evidence", "pending_declaration_evidence_missing")
            a = ev.get("$assertion")
            if a is None or a["basis"] != "unknown" or a["certainty"] != "unknown":
                self.add(codes.GROUP_SEMANTIC, p + ".field_evidence", "pending_requires_unknown_assertion_evidence")
            ref = op[end]
            if isinstance(ref, dict) and set(ref) == {"temp_id"} and _is_str(ref["temp_id"]) and ref["temp_id"] in self.temp_types:
                self.add(codes.GROUP_SEMANTIC, f"{p}.{end}", "pending_participant_not_representable")
            elif isinstance(ref, dict) and "existing_id" in ref and set(ref) <= {"existing_id", "expected_revision"} \
                    and self._resolves(ref, op["rel_type"], end):
                self.add(codes.GROUP_SEMANTIC, f"{p}.{end}", "declaration_contradicts_established_identity")

    def _resolves(self, ref: Mapping[str, Any], rel_type: Any, endpoint: str) -> bool:
        """Whether an existing-record reference is itself valid (so its identity is established)."""
        oid = ref["existing_id"]
        if not _is_str(oid) or not oid:
            return False
        if "expected_revision" in ref:
            rev = ref["expected_revision"]
            return _is_int(rev) and rev >= 1 and (oid, rev) in self.candidates
        return (_is_str(rel_type) and self.shared.allows_logical_reference(self.catalog, rel_type, endpoint)
                and any(o == oid for (o, _r) in self.candidates))

    def _relation(self, i: int, op: Mapping[str, Any]) -> None:
        p = f"operations[{i}]"
        self._operation_anchor(op, p)
        rel_type = op["rel_type"]
        qualifiers = op["qualifiers"] if isinstance(op["qualifiers"], dict) else None
        if not _is_str(rel_type):
            self.add(codes.GROUP_SEMANTIC, p + ".rel_type", "operation_container_type")
        if qualifiers is None:
            self.add(codes.GROUP_SEMANTIC, p + ".qualifiers", "operation_container_type")
        types = {end: self._resolve_ref(op[end], f"{p}.{end}", rel_type, end) for end in ("subject", "object")}
        if (_is_str(rel_type) and qualifiers is not None
                and types["subject"] is not None and types["object"] is not None):
            self._shared_problems(
                self.shared.check_relation(self.catalog, rel_type, types["subject"], types["object"], qualifiers), p)
        for q in (qualifiers or {}).values():
            self._walk_value(q, p + ".qualifiers", None)
        status = (qualifiers or {}).get("evidence_status")
        permitted: set[str] = {"$assertion"}
        required: set[str] = {"$assertion"} if status in ("stated", "inferred", "pending") else set()
        if qualifiers is not None and UNRESOLVED_PARTICIPANT in qualifiers:
            required.add(f"qualifiers.{UNRESOLVED_PARTICIPANT}")   # the declaration has its own evidence
        for name, value in (qualifiers or {}).items():
            permitted |= asserted_value_paths("qualifiers", name, value)
        if _is_str(rel_type) and qualifiers is not None:
            scientific = self.shared.qualifier_evidence_required(self.catalog, rel_type)
            for name in scientific:
                if _is_str(name) and name in qualifiers:
                    required.add(f"qualifiers.{name}")
        ev = self._evidence_map(op, p, permitted, required)
        a = ev.get("$assertion")
        if a is not None:
            # VA-02 (L1 only): if the relation $assertion evidence carries an anchor,
            # it must be exactly the operation anchor.  Both are preserved as supplied;
            # only the accepted diagnostic is emitted and no evidence is rewritten.
            if "anchor" in a and "anchor" in op and a["anchor"] != op["anchor"]:
                self.add(codes.GROUP_ANCHOR, p + ".field_evidence", "assertion_anchor_mismatch")
            if status == "stated" and not (
                (a["basis"] == "source_anchor" and a["certainty"] in STATED_CERTAINTY)
                or a["basis"] == "trusted_context"
            ):
                self.add(codes.GROUP_SEMANTIC, p + ".field_evidence", "stated_without_explicit_support")
            if status == "inferred" and not (a["basis"] == "derived" and a["certainty"] == "inferred_interpretation"):
                self.add(codes.GROUP_SEMANTIC, p + ".field_evidence", "inferred_without_derivation")
        if _is_str(rel_type):
            self._relation_checks.append((i, op, status, ev))
        self._relation_edges.append(op)

    def _finish_slots(self) -> None:
        """Mandatory edge-only, edge-or-unknown and optional slots (DS-10 section 2.3.1).

        A *pending* edge is a declared unresolved participant, not an established reference, so it
        does not satisfy a slot and is not contradicted by an unknown for the same slot.
        """
        for i, op, slots, rules in self._slot_checks:
            tid = op["temp_id"]
            for slot, rule in rules.items():
                has_edge = any(
                    isinstance(r["rel_type"], str) and r["rel_type"] == rule.relation
                    and isinstance(r[rule.endpoint], dict) and r[rule.endpoint].get("temp_id") == tid
                    and isinstance(r["qualifiers"], dict) and r["qualifiers"].get("evidence_status") != "pending"
                    for r in self._relation_edges
                )
                has_unknown = slot in slots
                where = f"operations[{i}]"
                if rule.kind == EDGE_ONLY:
                    if not has_edge:
                        self.add(codes.GROUP_SEMANTIC, where, "mandatory_edge_missing")
                    if has_unknown:
                        self.add(codes.GROUP_SEMANTIC, where, "mandatory_edge_cannot_be_unknown")
                elif rule.kind == EDGE_OR_UNKNOWN:
                    if has_edge == has_unknown:  # neither, or both
                        self.add(codes.GROUP_SEMANTIC, where, "required_slot_edge_xor_unknown")
                elif rule.kind == OPTIONAL and has_edge and has_unknown:
                    self.add(codes.GROUP_SEMANTIC, where, "slot_known_and_unknown")

    def run(self) -> list[codes.Finding]:
        ops = self.group["operations"]
        if not ops:
            self.add(codes.GROUP_SEMANTIC, "operations", "empty_group")
            return self.findings
        # pass 1: temp IDs of this group
        for i, op in enumerate(ops):
            if op["op"] == "create_object" and _is_str(op["temp_id"]):
                tid = op["temp_id"]
                if tid in self.temp_types:
                    self.add(codes.GROUP_TEMP_DUPLICATE, f"operations[{i}].temp_id", "duplicate_temp_id")
                else:
                    self.temp_types[tid] = op["type"] if _is_str(op["type"]) else None
        # pass 2: operations in order
        for i, op in enumerate(ops):
            (self._create if op["op"] == "create_object" else self._relation)(i, op)
        self._finish_slots()
        self._finish_pending()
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
