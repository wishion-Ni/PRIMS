"""Strict validation of inert, schema-versioned change proposals.

A proposal is untrusted data. Validation never coerces, never resolves unknown
identifiers, and never grants authority. Structural faults -> `rejected`;
binding faults against current state (request, source revision, base revision,
store instance/lineage) -> `held` until a fresh request and review.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from . import CATALOG_VERSION, PROPOSAL_SCHEMA
from .schema import CATALOG

TOP_KEYS = {"schema", "request_id", "source", "catalog_version", "domain_id", "groups", "unresolved"}
SOURCE_KEYS = {"source_id", "revision", "text_sha256"}
GROUP_KEYS = {"group_key", "summary", "operations"}
CREATE_KEYS = {"op", "temp_id", "type", "label", "attributes", "anchor"}
RELATION_KEYS = {"op", "rel_type", "subject", "object", "anchor"}
ANCHOR_KEYS = {"start", "end", "quote"}
UNRESOLVED_KEYS = {"mention", "anchor", "reason", "candidate_ids"}
UNKNOWN_VALUE = {"unknown": True}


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
    return isinstance(v, int) and not isinstance(v, bool)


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
    if not (_is_int(s) and _is_int(e) and isinstance(q, str)):
        report.rejected.append(f"{path}: start/end must be integers, quote a string")
        return
    # Index basis: Unicode code points of the stored source text, no normalization.
    if not (0 <= s < e <= len(ctx.source_text)) or ctx.source_text[s:e] != q:
        report.rejected.append(f"{path}: anchor does not match pinned source text")


def _check_attr_value(kind, value, path, report):
    if value == UNKNOWN_VALUE:
        return
    if isinstance(value, dict):
        report.rejected.append(f"{path}: only {{'unknown': true}} is allowed as an object value")
    elif kind == "text" and not isinstance(value, str):
        report.rejected.append(f"{path}: expected text")
    elif kind == "integer" and not _is_int(value):
        report.rejected.append(f"{path}: expected integer")


def validate(payload, ctx: BindingContext) -> tuple[ValidationReport, dict]:
    """Return (report, base) where base maps referenced existing IDs -> expected revision."""
    report = ValidationReport()
    base: dict = {}
    if not _exact_keys(payload, TOP_KEYS, "$", report):
        return report, base
    if payload["schema"] != PROPOSAL_SCHEMA:
        report.rejected.append("$.schema: unsupported proposal schema")

    # --- binding to request/source/catalog/domain ---
    if payload["request_id"] != ctx.request_id:
        report.held.append("$.request_id: does not match the request this response was delivered for")
    if not ctx.request_is_current_instance:
        report.held.append("request belongs to another store instance/lineage; not replayed")
    if payload["domain_id"] != ctx.domain_id:
        report.rejected.append("$.domain_id: outside the request scope")
    if payload["catalog_version"] != ctx.catalog_version or ctx.catalog_version != CATALOG_VERSION:
        report.held.append("$.catalog_version: catalog differs from request/current catalog")
    src = payload["source"]
    if _exact_keys(src, SOURCE_KEYS, "$.source", report):
        if src["source_id"] != ctx.source_id or src["revision"] != ctx.source_revision:
            report.held.append("$.source: not the source revision bound to the request")
        if src["text_sha256"] != ctx.source_text_sha256:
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
        if not isinstance(gk, str) or not gk or gk in seen_groups:
            report.rejected.append(f"{gpath}.group_key: missing or duplicate")
        seen_groups.add(gk)
        if not isinstance(group["summary"], str):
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
                if not isinstance(tid, str) or not tid or tid in seen_temp_global:
                    report.rejected.append(f"{opath}.temp_id: missing or duplicate")
                seen_temp_global.add(tid)
                tdef = CATALOG["object_types"].get(otype) if isinstance(otype, str) else None
                if tdef is None:
                    report.rejected.append(f"{opath}.type: not in catalog")
                    continue
                temp_types[tid] = otype
                if not isinstance(op["label"], str) or not op["label"].strip():
                    report.rejected.append(f"{opath}.label: expected non-empty text")
                attrs = op["attributes"]
                if not isinstance(attrs, dict):
                    report.rejected.append(f"{opath}.attributes: expected object")
                else:
                    for name, value in attrs.items():
                        kind = tdef["attributes"].get(name)
                        if kind is None:
                            report.rejected.append(f"{opath}.attributes.{name}: not in catalog for {otype}")
                        else:
                            _check_attr_value(kind, value, f"{opath}.attributes.{name}", report)
                _check_anchor(op["anchor"], f"{opath}.anchor", ctx, report)
            elif op["op"] != "add_relation":
                report.rejected.append(f"{opath}.op: operation {op['op']!r} is not permitted")
        # second pass: relations
        for oi, op in enumerate(ops):
            opath = f"{gpath}.operations[{oi}]"
            if not isinstance(op, dict) or op.get("op") != "add_relation":
                continue
            if not _exact_keys(op, RELATION_KEYS, opath, report):
                continue
            rdef = CATALOG["relation_types"].get(op["rel_type"]) if isinstance(op["rel_type"], str) else None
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
            if not isinstance(item["mention"], str) or not isinstance(item["reason"], str):
                report.rejected.append(f"{upath}: mention/reason must be text")
            _check_anchor(item["anchor"], f"{upath}.anchor", ctx, report)
            cids = item["candidate_ids"]
            if not isinstance(cids, list) or any(c not in ctx.candidates for c in cids):
                report.rejected.append(f"{upath}.candidate_ids: unknown or out-of-scope identifier")
    return report, base


def _check_ref(ref, path, temp_types, ctx, report, base):
    if not isinstance(ref, dict):
        report.rejected.append(f"{path}: expected reference object")
        return None
    if set(ref) == {"temp_id"}:
        tid = ref["temp_id"]
        if tid not in temp_types:
            report.rejected.append(f"{path}.temp_id: not created in this group (dependency closure)")
            return None
        return temp_types[tid]
    if set(ref) == {"existing_id", "expected_revision"}:
        oid, rev = ref["existing_id"], ref["expected_revision"]
        cand = ctx.candidates.get(oid) if isinstance(oid, str) else None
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
