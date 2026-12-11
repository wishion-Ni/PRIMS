"""Strict validation of inert, schema-versioned change proposals.

A proposal is untrusted data. Validation never coerces, never resolves unknown
identifiers, and never grants authority. Structural faults -> `rejected`;
binding faults against current state (request, source revision, base revision,
store instance/lineage) -> `held` until a fresh request and review.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import CATALOG_VERSION, PROPOSAL_SCHEMA
from .canonical import INT_LIMIT, MAX_STRING_CHARS, is_utf8_text
from .schema import CATALOG

TOP_KEYS = {"schema", "request_id", "source", "catalog_version", "domain_id", "groups", "unresolved"}
SOURCE_KEYS = {"source_id", "revision", "text_sha256"}
GROUP_KEYS = {"group_key", "summary", "operations"}
CREATE_KEYS = {"op", "temp_id", "type", "label", "attributes", "anchor"}
RELATION_KEYS = {"op", "rel_type", "subject", "object", "anchor"}
ANCHOR_KEYS = {"start", "end", "quote"}
UNRESOLVED_KEYS = {"mention", "anchor", "reason", "candidate_ids"}

# Object field rules shared by AI admission and manual create/revise (one rule set).
LABEL_MAX_CHARS = 200
ALIAS_MAX_CHARS = 200
MAX_ALIASES = 32
TEXT_ATTR_MAX_CHARS = MAX_STRING_CHARS


@dataclass
class ValidationReport:
    rejected: list = field(default_factory=list)
    held: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.rejected and not self.held

    def outcome(self) -> str:
        if self.rejected:
            return "rejected"
        if self.held:
            return "held"
        return "valid"

    def as_dict(self):
        return {"outcome": self.outcome(), "rejected": self.rejected, "held": self.held}


@dataclass
class BindingContext:
    request_id: str
    domain_id: str
    source_id: str
    source_revision: int
    source_text: str
    source_text_sha256: str
    source_is_current: bool
    catalog_version: str
    candidates: dict  # object_id -> {"revision": int, "type": str}
    current_revisions: dict  # object_id -> current revision (for candidates only)
    request_is_current_instance: bool


def _is_int(v):
    """Exact JSON integer: excludes bool (True == 1) and float (1.0 == 1)."""
    return type(v) is int


def _is_key(v):
    """Non-empty string usable as an identifier key; never hash untyped values."""
    return type(v) is str and v != ""


def _is_unknown(v):
    """Exactly {"unknown": true}; dict equality would also accept 1 or 1.0."""
    return type(v) is dict and len(v) == 1 and v.get("unknown") is True


def _exact_keys(obj, allowed, path, report, required=None):
    if not isinstance(obj, dict):
        report.rejected.append(f"{path}: expected object")
        return False
    extra = set(obj) - allowed
    missing = (required if required is not None else allowed) - set(obj)
    if extra:
        report.rejected.append(f"{path}: unknown field(s) {sorted(extra)}")
    if missing:
        report.rejected.append(f"{path}: missing field(s) {sorted(missing)}")
    return not extra and not missing


def _check_anchor(anchor, path, ctx, report):
    if not _exact_keys(anchor, ANCHOR_KEYS, path, report):
        return
    s, e, q = anchor["start"], anchor["end"], anchor["quote"]
    if not (_is_int(s) and _is_int(e) and type(q) is str):
        report.rejected.append(f"{path}: start/end must be integers, quote a string")
        return
    # Index basis: Unicode code points of the stored source text, no normalization.
    if not (0 <= s < e <= len(ctx.source_text)) or ctx.source_text[s:e] != q:
        report.rejected.append(f"{path}: anchor does not match pinned source text")


def _text_problem(value, max_chars, allow_empty):
    if type(value) is not str:
        return "expected text"
    if not is_utf8_text(value):
        return "contains an unpaired surrogate"
    if len(value) > max_chars:
        return f"exceeds {max_chars} chars"
    if not allow_empty and not value.strip():
        return "expected non-empty text"
    return None


def _attr_value_problem(kind, value):
    """Exact catalog kinds: text is str; integer is int (never bool/float) within the
    exact interchange range; the only object value is exactly {"unknown": true}."""
    if _is_unknown(value):
        return None
    if type(value) is dict:
        return "only {'unknown': true} is allowed as an object value"
    if kind == "text":
        return _text_problem(value, TEXT_ATTR_MAX_CHARS, allow_empty=True)
    if kind == "integer":
        if not _is_int(value):
            return "expected integer"
        if abs(value) > INT_LIMIT:
            return "integer outside exact interchange range"
        return None
    return "unsupported attribute kind"


def object_field_problems(otype, label, attributes, aliases=None, path="$",
                          partial: bool = False) -> list[str]:
    """Catalog type rules for one object's fields, identical for AI and manual entry.
    Returns problems (empty when valid); never coerces and never raises.
    `partial` (revision): a None label/attributes means "unchanged"; otherwise both
    are required. Aliases are checked only when given (manual entry)."""
    problems = []
    tdef = CATALOG["object_types"].get(otype) if type(otype) is str else None
    if tdef is None:
        return [f"{path}.type: not in catalog"]
    if label is not None or not partial:
        why = _text_problem(label, LABEL_MAX_CHARS, allow_empty=False)
        if why:
            problems.append(f"{path}.label: {why}")
    if attributes is not None or not partial:
        if type(attributes) is not dict:
            problems.append(f"{path}.attributes: expected object")
        else:
            for name, value in attributes.items():
                shown = name[:40] if type(name) is str and is_utf8_text(name) else type(name).__name__
                kind = tdef["attributes"].get(name) if type(name) is str else None
                if kind is None:
                    problems.append(f"{path}.attributes.{shown}: not in catalog for {otype}")
                    continue
                why = _attr_value_problem(kind, value)
                if why:
                    problems.append(f"{path}.attributes.{shown}: {why}")
    if aliases is not None:
        if type(aliases) is not list:
            problems.append(f"{path}.aliases: expected list of text")
        elif len(aliases) > MAX_ALIASES:
            problems.append(f"{path}.aliases: more than {MAX_ALIASES} aliases")
        else:
            seen = set()
            for i, a in enumerate(aliases):
                why = _text_problem(a, ALIAS_MAX_CHARS, allow_empty=False)
                if why:
                    problems.append(f"{path}.aliases[{i}]: {why}")
                elif a in seen:
                    problems.append(f"{path}.aliases[{i}]: duplicate alias")
                else:
                    seen.add(a)
    return problems


def validate(payload, ctx: BindingContext) -> tuple[ValidationReport, dict]:
    """Return (report, base) where base maps referenced existing IDs -> expected revision."""
    report = ValidationReport()
    base: dict = {}
    if not _exact_keys(payload, TOP_KEYS, "$", report):
        return report, base
    if payload["schema"] != PROPOSAL_SCHEMA:
        report.rejected.append("$.schema: unsupported proposal schema")

    # --- binding to request/source/catalog/domain ---
    if type(payload["request_id"]) is not str:
        report.rejected.append("$.request_id: expected text")
    elif payload["request_id"] != ctx.request_id:
        report.held.append("$.request_id: does not match the request this response was delivered for")
    if not ctx.request_is_current_instance:
        report.held.append("request belongs to another store instance/lineage; not replayed")
    if payload["domain_id"] != ctx.domain_id:
        report.rejected.append("$.domain_id: outside the request scope")
    if payload["catalog_version"] != ctx.catalog_version or ctx.catalog_version != CATALOG_VERSION:
        report.held.append("$.catalog_version: catalog differs from request/current catalog")
    src = payload["source"]
    if _exact_keys(src, SOURCE_KEYS, "$.source", report):
        if type(src["source_id"]) is not str or not _is_int(src["revision"]):
            report.rejected.append("$.source: source_id must be text and revision an integer")
        elif src["source_id"] != ctx.source_id or src["revision"] != ctx.source_revision:
            report.held.append("$.source: not the source revision bound to the request")
        if type(src["text_sha256"]) is not str or src["text_sha256"] != ctx.source_text_sha256:
            report.rejected.append("$.source.text_sha256: does not match pinned source")
    if not ctx.source_is_current:
        report.held.append("source has a newer revision; proposal is stale")

    groups = payload["groups"]
    if not isinstance(groups, list) or not groups:
        report.rejected.append("$.groups: expected non-empty list")
        groups = []
    seen_groups = set()
    seen_temp_global = set()
    for gi, group in enumerate(groups):
        gpath = f"$.groups[{gi}]"
        if not _exact_keys(group, GROUP_KEYS, gpath, report):
            continue
        gk = group["group_key"]
        if not _is_key(gk):
            report.rejected.append(f"{gpath}.group_key: expected non-empty text")
        elif gk in seen_groups:
            report.rejected.append(f"{gpath}.group_key: duplicate")
        else:
            seen_groups.add(gk)
        if type(group["summary"]) is not str:
            report.rejected.append(f"{gpath}.summary: expected text")
        ops = group["operations"]
        if not isinstance(ops, list) or not ops:
            report.rejected.append(f"{gpath}.operations: expected non-empty list")
            continue
        temp_types = {}
        # first pass: creations (temp ids are scoped to the group)
        for oi, op in enumerate(ops):
            opath = f"{gpath}.operations[{oi}]"
            if not isinstance(op, dict) or "op" not in op:
                report.rejected.append(f"{opath}: missing op")
                continue
            if op["op"] == "create_object":
                if not _exact_keys(op, CREATE_KEYS, opath, report):
                    continue
                tid, otype = op["temp_id"], op["type"]
                tid_ok = _is_key(tid) and tid not in seen_temp_global
                if not _is_key(tid):
                    report.rejected.append(f"{opath}.temp_id: expected non-empty text")
                elif tid in seen_temp_global:
                    report.rejected.append(f"{opath}.temp_id: duplicate")
                else:
                    seen_temp_global.add(tid)
                tdef = CATALOG["object_types"].get(otype) if type(otype) is str else None
                if tdef is None:
                    report.rejected.append(f"{opath}.type: not in catalog")
                    continue
                if tid_ok:
                    temp_types[tid] = otype
                report.rejected.extend(object_field_problems(otype, op["label"], op["attributes"],
                                                             path=opath))
                _check_anchor(op["anchor"], f"{opath}.anchor", ctx, report)
            elif op["op"] != "add_relation":
                shown = op["op"] if type(op["op"]) is str else type(op["op"]).__name__
                report.rejected.append(f"{opath}.op: operation {shown[:40]!r} is not permitted")
        # second pass: relations
        for oi, op in enumerate(ops):
            opath = f"{gpath}.operations[{oi}]"
            if not isinstance(op, dict) or op.get("op") != "add_relation":
                continue
            if not _exact_keys(op, RELATION_KEYS, opath, report):
                continue
            rdef = CATALOG["relation_types"].get(op["rel_type"]) if type(op["rel_type"]) is str else None
            if rdef is None:
                report.rejected.append(f"{opath}.rel_type: not in catalog")
                continue
            for end in ("subject", "object"):
                etype = _check_ref(op[end], f"{opath}.{end}", temp_types, ctx, report, base)
                if etype is not None and etype not in rdef[end]:
                    report.rejected.append(f"{opath}.{end}: type {etype} not allowed for {op['rel_type']}")
            _check_anchor(op["anchor"], f"{opath}.anchor", ctx, report)

    unresolved = payload["unresolved"]
    if not isinstance(unresolved, list):
        report.rejected.append("$.unresolved: expected list")
    else:
        for ui, item in enumerate(unresolved):
            upath = f"$.unresolved[{ui}]"
            if not _exact_keys(item, UNRESOLVED_KEYS, upath, report):
                continue
            if type(item["mention"]) is not str or type(item["reason"]) is not str:
                report.rejected.append(f"{upath}: mention/reason must be text")
            _check_anchor(item["anchor"], f"{upath}.anchor", ctx, report)
            cids = item["candidate_ids"]
            if type(cids) is not list or any(type(c) is not str or c not in ctx.candidates for c in cids):
                report.rejected.append(f"{upath}.candidate_ids: unknown or out-of-scope identifier")
    return report, base


def _check_ref(ref, path, temp_types, ctx, report, base):
    if not isinstance(ref, dict):
        report.rejected.append(f"{path}: expected reference object")
        return None
    if set(ref) == {"temp_id"}:
        tid = ref["temp_id"]
        if not _is_key(tid) or tid not in temp_types:
            report.rejected.append(f"{path}.temp_id: not created in this group (dependency closure)")
            return None
        return temp_types[tid]
    if set(ref) == {"existing_id", "expected_revision"}:
        oid, rev = ref["existing_id"], ref["expected_revision"]
        cand = ctx.candidates.get(oid) if type(oid) is str else None
        if cand is None:
            # Do not reveal whether the ID exists outside the bounded candidate set.
            report.rejected.append(f"{path}.existing_id: not among the request's authorized candidates")
            return None
        if not _is_int(rev) or rev != cand["revision"]:
            report.rejected.append(f"{path}.expected_revision: differs from the request's candidate base")
            return None
        if ctx.current_revisions.get(oid) != rev:
            report.held.append(f"{path}: base revision is stale (record revised since request)")
        base[oid] = rev
        return cand["type"]
    report.rejected.append(f"{path}: reference must be {{temp_id}} or {{existing_id, expected_revision}}")
    return None
