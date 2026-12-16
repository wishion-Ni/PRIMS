"""Toolkit-neutral human-readable presentation of actual WP02/WP03 data.

The presenter uses the actual persisted group payload, source text, catalog
metadata and resolved public record labels already present in the workspace
snapshot.  It never invents facts or categories and keeps raw identifiers,
digests, pins, payloads and diagnostics out of the normal view.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from typing import Any

from .i18n import Localizer


def _state(loc: Localizer, state: Any) -> str:
    return loc.label("state", state, unknown="state.unknown")


def _type(loc: Localizer, key: Any) -> str:
    return loc.label("type", key, unknown="type.unknown")


def _attribute(loc: Localizer, key: Any) -> str:
    return loc.label("attr", key, unknown="attr.unknown")


def _relation(loc: Localizer, key: Any) -> str:
    return loc.label("rel", key, unknown="rel.unknown")


def _evidence_path(loc: Localizer, path: str) -> str:
    if path == "$assertion":
        return loc.t("label.section.evidence")
    if path.startswith("attributes."):
        return f"{loc.t('label.section.evidence')} — {_attribute(loc, path.split('.', 1)[1])}"
    if path.startswith("unknowns."):
        slot = path.split(".", 1)[1]
        return f"{loc.t('label.section.unknowns')} — {_attribute(loc, slot)}"
    if path.startswith("qualifiers."):
        qualifier = path.split(".", 1)[1]
        if qualifier == "role":
            return f"{loc.t('label.role')} — {loc.t('label.section.evidence')}"
        if qualifier == "evidence_status":
            return f"{loc.t('label.evidence_status')} — {loc.t('label.section.evidence')}"
    return loc.t("review.detail.evidence_path_unknown")


def _unknown_text(loc: Localizer, value: Any) -> str:
    reason = value.get("reason") if isinstance(value, dict) else None
    if isinstance(reason, str) and reason:
        return loc.t("value.unknown_value", reason=reason)
    return loc.t("value.not_stated")


def _looks_unknown(value: Any) -> bool:
    return isinstance(value, dict) and (
        value.get("unknown") is True or value.get("kind") == "unknown")


def _time_text(loc: Localizer, value: Any) -> str:
    if _looks_unknown(value):
        return _unknown_text(loc, value)
    if not isinstance(value, dict):
        return str(value)
    kind = value.get("kind")
    if kind == "interval":
        return loc.t("value.interval", start=_time_text(loc, value.get("start")),
                     end=_time_text(loc, value.get("end")))
    if kind == "relative":
        literal = value.get("literal") or value.get("value") or loc.t("label.unknown")
        timezone = value.get("timezone") or loc.t("label.unknown")
        return loc.t("value.relative", literal=literal, timezone=timezone)
    if kind == "instant":
        return str(value.get("value") or value.get("literal") or loc.t("value.not_stated"))
    return loc.t("value.structured")


def _quantity_text(loc: Localizer, value: Any) -> str:
    if _looks_unknown(value) or (isinstance(value, dict) and value.get("status") == "unknown"):
        literal = value.get("original_literal") if isinstance(value, dict) else None
        if isinstance(literal, str) and literal:
            return loc.t("value.quantity_unknown", literal=literal)
        return _unknown_text(loc, value)
    if isinstance(value, dict):
        amount, unit = value.get("value"), value.get("unit")
        if amount is not None and unit is not None:
            return loc.t("value.quantity", value=amount, unit=unit)
        return loc.t("value.structured")
    return str(value)


def render_value(loc: Localizer, value: Any, spec: Any = None) -> str:
    if _looks_unknown(value):
        return _unknown_text(loc, value)
    kind = None
    if isinstance(spec, str):
        kind = spec
    elif isinstance(spec, dict):
        kind = "enum" if "enum" in spec else spec.get("kind")
    if kind == "time" or (isinstance(value, dict) and value.get("kind") in
                          {"instant", "interval", "relative", "unknown"}):
        return _time_text(loc, value)
    if kind == "quantity" or (isinstance(value, dict) and "unit" in value and "value" in value):
        return _quantity_text(loc, value)
    if kind == "actor" or (isinstance(value, dict) and "actor_id" in value):
        return loc.t("value.actor")
    if isinstance(value, list):
        return ", ".join(render_value(loc, item) for item in value)
    if isinstance(value, (str, int)) and not isinstance(value, bool):
        return str(value)
    if value is None:
        return loc.t("value.not_available")
    return loc.t("value.structured")


def _evidence_lines(loc: Localizer, path: str, entry: Any) -> list[str]:
    if not isinstance(entry, dict):
        return [loc.t("review.detail.evidence_path_unknown")]
    lines = []
    basis = loc.label("basis", entry.get("basis"), unknown="basis.unknown")
    certainty = loc.label("certainty", entry.get("certainty"), unknown="certainty.unknown")
    epistemic = loc.label("epistemic", entry.get("epistemic_status"), unknown="epistemic.unknown")
    lines.append(loc.t("review.detail.evidence_line", path=_evidence_path(loc, path),
                       basis=basis, certainty=certainty, epistemic=epistemic))
    anchor = entry.get("anchor")
    if isinstance(anchor, dict) and isinstance(anchor.get("quote"), str):
        lines.append(loc.t("review.detail.quote_line", quote=anchor["quote"]))
    if isinstance(entry.get("reason"), str) and entry["reason"]:
        lines.append(loc.t("review.detail.reason_line", reason=entry["reason"]))
    if isinstance(entry.get("derivation"), str) and entry["derivation"]:
        lines.append(loc.t("review.detail.derivation_line", derivation=entry["derivation"]))
    return lines


def _source_quote(loc: Localizer, operation: dict) -> str | None:
    anchor = operation.get("anchor")
    if isinstance(anchor, dict) and isinstance(anchor.get("quote"), str):
        return loc.t("review.detail.source_quote", quote=anchor["quote"])
    return None


def _candidate_maps(snapshot: dict) -> tuple[dict, dict]:
    review = snapshot.get("review") or {}
    candidates = {}
    for candidate in review.get("candidates") or snapshot.get("candidates") or []:
        if isinstance(candidate, dict) and isinstance(candidate.get("object_id"), str):
            candidates[candidate["object_id"]] = candidate
    resolved = snapshot.get("resolved_objects") or {}
    return candidates, resolved


def _object_info(loc: Localizer, snapshot: dict, record_id: str | None) -> dict | None:
    candidates, resolved = _candidate_maps(snapshot)
    if not isinstance(record_id, str):
        return None
    info = resolved.get(record_id) or candidates.get(record_id)
    if isinstance(info, dict):
        return {"label": info.get("label"), "type": info.get("type")}
    return None


def _object_text(loc: Localizer, snapshot: dict, record_id: str | None) -> str:
    info = _object_info(loc, snapshot, record_id)
    if info and isinstance(info.get("label"), str) and info["label"]:
        return loc.t("review.detail.object_name", name=info["label"],
                     type=_type(loc, info.get("type")))
    if info and info.get("type"):
        return _type(loc, info.get("type"))
    return loc.t("review.detail.object_unknown")


def _endpoint_text(loc: Localizer, snapshot: dict, group: dict,
                   ref: Any, temp_labels: dict) -> str:
    if isinstance(ref, dict):
        if "temp_id" in ref:
            temp_id = ref.get("temp_id")
            info = temp_labels.get(temp_id)
            if info:
                return loc.t("review.detail.object_name", name=info["label"],
                             type=_type(loc, info["type"]))
            return loc.t("review.detail.object_unknown")
        if "existing_id" in ref:
            return _object_text(loc, snapshot, ref.get("existing_id"))
    return loc.t("review.detail.object_unknown")


def _operation_temp_labels(loc: Localizer, group: dict) -> dict:
    labels = {}
    for op in group.get("operations", []):
        if isinstance(op, dict) and op.get("op") == "create_object":
            temp_id = op.get("temp_id")
            if isinstance(temp_id, str):
                labels[temp_id] = {"label": op.get("label") or loc.t("item.activity"),
                                   "type": op.get("type")}
    return labels


def _relation_qualifiers(loc: Localizer, qualifiers: dict) -> list[str]:
    lines = []
    if not isinstance(qualifiers, dict):
        return lines
    for name in sorted(qualifiers):
        value = qualifiers[name]
        if name == "role":
            lines.append(f"{loc.t('label.role')}: {loc.label('role', value, unknown='role.unknown')}")
        elif name == "evidence_status":
            lines.append(
                f"{loc.t('label.evidence_status')}: "
                f"{loc.label('evidence_status', value, unknown='evidence_status.unknown')}")
        else:
            lines.append(f"{loc.t('label.qualifiers')}: {loc.t('value.structured')}")
    return lines


def review_code_label(loc: Localizer, code: Any) -> str:
    if not isinstance(code, str):
        return loc.t("review.code.other")
    key = f"review.code.{code}"
    if loc.has(key):
        return loc.t(key)
    return loc.t("review.code.other")


def _group_label(loc: Localizer, group: dict, index: int) -> str:
    payload = group.get("group") if isinstance(group, dict) else None
    summary = payload.get("summary") if isinstance(payload, dict) else None
    if isinstance(summary, str) and summary.strip():
        return summary.strip()
    if isinstance(payload, dict):
        for op in payload.get("operations", []):
            if isinstance(op, dict) and op.get("op") == "create_object":
                label = op.get("label")
                if isinstance(label, str) and label.strip():
                    return label.strip()
    return f"{loc.t('item.group')} {index + 1}"


class ReviewPresentation:
    def __init__(self, snapshot: dict, localizer: Localizer) -> None:
        self.snapshot = snapshot
        self.loc = localizer
        self.review = snapshot.get("review") or {}
        self.batch = self.review.get("batch") or {}
        self.source = self.review.get("source") or {}
        self.groups = list(self.batch.get("groups") or [])
        self.candidate_map, self.resolved = _candidate_maps(snapshot)
        self.review_map = {
            g.get("group_id"): g for g in self.groups if isinstance(g, dict)}

    @property
    def loaded(self) -> bool:
        return bool(self.review and self.batch)

    def group_label(self, group: dict) -> str:
        index = next((i for i, g in enumerate(self.groups) if g is group), 0)
        return _group_label(self.loc, group, index)

    def state_label(self, group: dict) -> str:
        return _state(self.loc, group.get("group_state"))

    def _catalog_spec(self, type_key: Any, attr_name: str) -> Any:
        catalog = self.review.get("catalog") or {}
        object_types = catalog.get("object_types") or {}
        type_spec = object_types.get(type_key) if isinstance(type_key, str) else None
        if isinstance(type_spec, dict):
            attributes = type_spec.get("attributes") or {}
            if isinstance(attributes, dict):
                return attributes.get(attr_name)
        return None

    def _render_evidence(self, operation: dict) -> list[str]:
        lines = []
        evidence = operation.get("field_evidence")
        if not isinstance(evidence, dict) or not evidence:
            return [self.loc.t("label.no_evidence")]
        for path in sorted(evidence):
            lines.extend(_evidence_lines(self.loc, path, evidence[path]))
        return lines

    def _render_activity(self, loc: Localizer, group: dict, index: int, op: dict,
                         lines: list[str]) -> None:
        label = op.get("label") if isinstance(op.get("label"), str) else loc.t("item.activity")
        type_label = _type(loc, op.get("type"))
        lines.append(f"{loc.t('item.activity')} {index + 1}: {label} — {type_label}")
        attributes = op.get("attributes") if isinstance(op.get("attributes"), dict) else {}
        for name in sorted(attributes):
            spec = self._catalog_spec(op.get("type"), name)
            value = render_value(loc, attributes[name], spec)
            lines.append("  " + loc.t("review.detail.attribute_line",
                                      label=_attribute(loc, name), value=value))
        unknowns = op.get("unknowns")
        if isinstance(unknowns, list) and unknowns:
            lines.append("  " + loc.t("review.detail.unknowns"))
            for item in unknowns:
                if isinstance(item, dict):
                    slot = item.get("slot")
                    reason = item.get("reason") if isinstance(item.get("reason"), str) else ""
                    lines.append("    " + loc.t(
                        "review.detail.unknown_value_line",
                        label=_attribute(loc, slot), reason=reason))
        quote = _source_quote(loc, op)
        if quote:
            lines.append("  " + quote)
        evidence_lines = self._render_evidence(op)
        if evidence_lines:
            lines.append("  " + loc.t("label.section.evidence") + ":")
            lines.extend("    " + line for line in evidence_lines)

    def _render_relation(self, loc: Localizer, group: dict, index: int, op: dict,
                         temp_labels: dict, lines: list[str]) -> None:
        subject = _endpoint_text(loc, self.snapshot, group, op.get("subject"), temp_labels)
        obj = _endpoint_text(loc, self.snapshot, group, op.get("object"), temp_labels)
        lines.append(loc.t("review.detail.relation_line",
                           relation=_relation(loc, op.get("rel_type")),
                           subject=subject, object=obj))
        qualifiers = op.get("qualifiers") if isinstance(op.get("qualifiers"), dict) else {}
        qlines = _relation_qualifiers(loc, qualifiers)
        if qlines:
            lines.append("  " + loc.t("review.detail.relation_qualifiers",
                                      qualifiers="; ".join(qlines)))
        quote = _source_quote(loc, op)
        if quote:
            lines.append("  " + quote)
        evidence_lines = self._render_evidence(op)
        if evidence_lines:
            lines.append("  " + loc.t("label.section.evidence") + ":")
            lines.extend("    " + line for line in evidence_lines)

    def group_detail(self, group: dict) -> str:
        loc = self.loc
        payload = group.get("group") if isinstance(group.get("group"), dict) else {}
        lines = [
            loc.t("review.detail.group", label=self.group_label(group)),
            loc.t("review.detail.group_state", state=self.state_label(group)),
        ]
        summary = payload.get("summary")
        if isinstance(summary, str) and summary:
            lines.append(loc.t("review.detail.summary", summary=summary))
        state = group.get("group_state")
        if state == "blocked":
            lines.append(loc.t("review.detail.blocked_note"))
        if state == "admitted":
            lines.append(loc.t("review.detail.admitted_note"))
        operations = payload.get("operations") if isinstance(payload.get("operations"), list) else []
        temp_labels = _operation_temp_labels(loc, payload)
        create_ops = [op for op in operations if isinstance(op, dict)
                      and op.get("op") == "create_object"]
        relation_ops = [op for op in operations if isinstance(op, dict)
                        and op.get("op") == "add_relation"]
        lines.append("")
        lines.append("[" + loc.t("review.detail.activities") + "]")
        if not create_ops:
            lines.append(loc.t("review.detail.no_activities"))
        for index, op in enumerate(create_ops):
            self._render_activity(loc, payload, index, op, lines)
        lines.append("")
        lines.append("[" + loc.t("review.detail.relations") + "]")
        if not relation_ops:
            lines.append(loc.t("review.detail.no_relations"))
        for index, op in enumerate(relation_ops):
            self._render_relation(loc, payload, index, op, temp_labels, lines)
        codes = group.get("codes") if isinstance(group.get("codes"), list) else []
        lines.append("")
        lines.append("[" + loc.t("review.detail.review_codes") + "]")
        if codes:
            for code in codes:
                lines.append("- " + review_code_label(loc, code.get("code")))
        else:
            lines.append(loc.t("review.detail.no_review_codes"))
        return "\n".join(lines)

    def review_detail(self, group: dict | None) -> str:
        loc = self.loc
        source = self.source
        lines = [
            loc.t("review.detail.source", revision=source.get("revision")),
            source.get("text", ""),
            "",
            "[" + loc.t("review.detail.unresolved") + "]",
        ]
        unresolved = self.batch.get("unresolved") if isinstance(self.batch.get("unresolved"), list) else []
        if not unresolved:
            lines.append(loc.t("review.detail.no_unresolved"))
        for mention in unresolved:
            if not isinstance(mention, dict):
                continue
            text = mention.get("mention") if isinstance(mention.get("mention"), str) else ""
            reason = mention.get("reason") if isinstance(mention.get("reason"), str) else ""
            lines.append(loc.t("review.detail.unresolved_line", mention=text, reason=reason))
            anchor = mention.get("anchor")
            if isinstance(anchor, dict) and isinstance(anchor.get("quote"), str):
                lines.append("  " + loc.t("review.detail.unresolved_quote", quote=anchor["quote"]))
            names = []
            for cid in mention.get("candidate_ids") or []:
                info = _object_info(loc, self.snapshot, cid)
                if info and info.get("label"):
                    names.append(str(info["label"]))
            if names:
                lines.append("  " + loc.t("review.detail.unresolved_candidates",
                                          names=", ".join(names)))
        if group is not None:
            lines.append("")
            lines.append(self.group_detail(group))
        else:
            lines.append("")
            lines.append(loc.t("review.detail.no_activities"))
        return "\n".join(lines)

    def items_for_group(self, group: dict | None) -> list[dict]:
        loc = self.loc
        proposal_revision = self.batch.get("proposal_revision")
        items: list[dict] = [{
            "label": loc.t("item.proposal"),
            "kind": loc.t("kind.proposal"),
            "details": loc.t("review.proposal.info", revision=proposal_revision,
                             source_revision=self.source.get("revision")),
            "target_kind": "proposal",
            "target_reference": loc.t("item.proposal"),
            "operation_index": None,
            "is_create": False,
        }]
        if group is None:
            return items
        payload = group.get("group") if isinstance(group.get("group"), dict) else {}
        group_label = self.group_label(group)
        items.append({
            "label": group_label,
            "kind": loc.t("kind.group"),
            "details": self.state_label(group),
            "target_kind": "group",
            "target_reference": group_label,
            "operation_index": None,
            "is_create": False,
        })
        operations = payload.get("operations") if isinstance(payload.get("operations"), list) else []
        temp_labels = _operation_temp_labels(loc, payload)
        for index, op in enumerate(operations):
            if not isinstance(op, dict):
                continue
            if op.get("op") == "create_object":
                label = op.get("label") if isinstance(op.get("label"), str) else loc.t("item.activity")
                type_label = _type(loc, op.get("type"))
                items.append({
                    "label": label, "kind": loc.t("kind.activity"),
                    "details": type_label, "target_kind": "entity_or_operation",
                    "target_reference": f"{label} — {type_label}",
                    "operation_index": index, "is_create": True,
                })
                attributes = op.get("attributes") if isinstance(op.get("attributes"), dict) else {}
                for name in sorted(attributes):
                    spec = self._catalog_spec(op.get("type"), name)
                    items.append({
                        "label": _attribute(loc, name),
                        "kind": loc.t("kind.attribute"),
                        "details": render_value(loc, attributes[name], spec),
                        "target_kind": "attribute_or_field",
                        "target_reference": f"{label} — {_attribute(loc, name)}",
                        "operation_index": index, "is_create": False,
                    })
                evidence = op.get("field_evidence") if isinstance(op.get("field_evidence"), dict) else {}
                for path in sorted(evidence):
                    items.append({
                        "label": _evidence_path(loc, path),
                        "kind": loc.t("kind.evidence"), "details": "",
                        "target_kind": "source_evidence",
                        "target_reference": f"{label} — {_evidence_path(loc, path)}",
                        "operation_index": index, "is_create": False,
                    })
            elif op.get("op") == "add_relation":
                relation_label = _relation(loc, op.get("rel_type"))
                subject = _endpoint_text(loc, self.snapshot, payload, op.get("subject"), temp_labels)
                obj = _endpoint_text(loc, self.snapshot, payload, op.get("object"), temp_labels)
                summary = f"{subject} → {obj}"
                items.append({
                    "label": relation_label, "kind": loc.t("kind.relation"),
                    "details": summary, "target_kind": "relation",
                    "target_reference": f"{relation_label}: {summary}",
                    "operation_index": index, "is_create": False,
                })
                evidence = op.get("field_evidence") if isinstance(op.get("field_evidence"), dict) else {}
                for path in sorted(evidence):
                    items.append({
                        "label": _evidence_path(loc, path),
                        "kind": loc.t("kind.evidence"), "details": "",
                        "target_kind": "source_evidence",
                        "target_reference": f"{relation_label}: {summary} — {_evidence_path(loc, path)}",
                        "operation_index": index, "is_create": False,
                    })
        return items

    def advanced_group_text(self, group: dict | None) -> str:
        payload = {
            "synthetic_fixture": self.review.get("synthetic_fixture"),
            "proposal": {
                "request_id": self.batch.get("request_id"),
                "proposal_id": self.batch.get("proposal_id"),
                "proposal_revision": self.batch.get("proposal_revision"),
            },
            "source": self.source,
            "catalog_version": self.review.get("catalog_version"),
            "group": group,
        }
        return json.dumps(payload, ensure_ascii=False, indent=2)


def source_detail_text(view: dict, loc: Localizer) -> str:
    revision = view.get("revision")
    latest = view.get("latest_revision", revision)
    lines = [loc.t("stream.source.revision", revision=revision, latest=latest,
                   current=loc.t("stream.source.current" if view.get("is_latest")
                                 else "stream.source.historical"))]
    if view.get("recorded_utc"):
        lines.append(loc.t("stream.source.recorded", recorded=view["recorded_utc"]))
    if view.get("captured_at"):
        clock_key = {"device_clock": "stream.source.clock.device",
                     "suspect": "stream.source.clock.suspect"}.get(
            view.get("clock_status"), "stream.source.clock.unknown")
        lines.append(loc.t("stream.source.captured", captured=view["captured_at"],
                           clock=loc.t(clock_key)))
    if view.get("correction_reason"):
        lines.append(loc.t("stream.source.reason", reason=view["correction_reason"]))
    if view.get("base_revision"):
        lines.append(loc.t("stream.source.base", revision=view["base_revision"]))
    lines += ["", loc.t("stream.source.exact"), view.get("text", "")]
    return "\n".join(lines)


def local_time_with_offset(utc_text: Any) -> str:
    """Format a stored UTC timestamp in the local timezone with an explicit offset."""
    if not isinstance(utc_text, str) or not utc_text:
        return ""
    try:
        value = datetime.fromisoformat(utc_text.replace("Z", "+00:00"))
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone().isoformat(sep=" ", timespec="seconds")
    except ValueError:
        return utc_text


def discovery_source_title(loc: Localizer, source: dict) -> str:
    if source.get("submission_mode") == "manual_structured":
        return loc.t("inbox.source.manual_label")
    preview = source.get("preview")
    if isinstance(preview, str) and preview:
        return preview + ("…" if source.get("preview_truncated") else "")
    return loc.t("inbox.source.no_preview")


def discovery_source_category(loc: Localizer, source: dict) -> str:
    base = loc.t("inbox.category.manual" if source.get("submission_mode") == "manual_structured"
                 else "inbox.category.ordinary")
    if source.get("base_revision"):
        return loc.t("inbox.category.corrected", base=base)
    return base


def discovery_source_organization(loc: Localizer, source: dict) -> str:
    if source.get("has_proposal"):
        text = loc.t("inbox.source.has_proposal")
    elif source.get("has_request"):
        text = loc.t("inbox.source.has_request_unloaded")
    else:
        text = loc.t("inbox.source.no_request")
    prior = []
    if source.get("latest_prior_source_revision_with_proposal"):
        prior.append(loc.t("inbox.source.prior_proposal",
                           revision=source["latest_prior_source_revision_with_proposal"]))
    if source.get("latest_prior_source_revision_with_request"):
        prior.append(loc.t("inbox.source.prior_request",
                           revision=source["latest_prior_source_revision_with_request"]))
    if prior:
        text += " • " + " • ".join(dict.fromkeys(prior))
    return text


def discovery_source_organization_for_view(loc: Localizer, source: dict,
                                           discovery: dict) -> str:
    if (discovery.get("requests_loaded")
            and discovery.get("requests_source_id") == source.get("source_id")
            and discovery.get("requests_source_revision") == source.get("revision")):
        requests = discovery.get("requests") or []
        if requests:
            states = "; ".join(discovery_request_state(loc, request)
                               for request in requests)
            return loc.t("inbox.source.loaded_request_states", states=states)
        return loc.t("inbox.empty.requests"
                     if discovery.get("requests_complete", True)
                     else "inbox.empty.requests_partial")
    return discovery_source_organization(loc, source)


def discovery_prior_revisions(source: dict) -> list[tuple[int, str]]:
    values = []
    proposal = source.get("latest_prior_source_revision_with_proposal")
    request = source.get("latest_prior_source_revision_with_request")
    if isinstance(proposal, int):
        values.append((proposal, "proposal"))
    if isinstance(request, int) and request != proposal:
        values.append((request, "request"))
    return values


def discovery_request_group_summary(loc: Localizer, request: dict) -> str:
    groups = request.get("groups") or []
    return ", ".join(
        f"{group.get('group_key')}: "
        f"{loc.label('state', group.get('group_state'), unknown='state.unknown')}"
        for group in groups if isinstance(group, dict))


def discovery_request_state(loc: Localizer, request: dict) -> str:
    if request.get("proposal_id"):
        if request.get("source_changed"):
            return loc.t("inbox.request.historical_proposal")
        return loc.t("inbox.request.proposal", revision=request.get("proposal_revision"))
    outcome = request.get("outcome")
    attempt = request.get("attempt_state")
    if outcome == "held":
        base = loc.t("inbox.request.held")
    elif outcome == "rejected":
        base = loc.t("inbox.request.rejected")
    elif outcome == "not_sent":
        base = loc.t("inbox.request.not_sent")
    else:
        base = {
            "prepared": loc.t("inbox.request.prepared"),
            "dispatched": loc.t("inbox.request.dispatched"),
            "response_received": loc.t("inbox.request.response_received"),
            "timeout": loc.t("inbox.request.timeout"),
            "unknown": loc.t("inbox.request.unknown"),
            "cancelled": loc.t("inbox.request.cancelled"),
        }.get(attempt, loc.t("inbox.request.state_unknown"))
    code = request.get("error_code")
    if code:
        detail = loc.t(f"error.{code}", default=loc.t("value.not_available"))
        base = loc.t("inbox.request.error_suffix", state=base, detail=detail)
    return base


def discovery_request_details(loc: Localizer, request: dict) -> str:
    parts = []
    if request.get("source_changed"):
        parts.append(loc.t("inbox.request.historical_source",
                           original=request.get("source_revision"),
                           current=request.get("current_source_revision")))
    if request.get("proposal_id"):
        parts.append(loc.t("inbox.request.proposal_revision",
                           revision=request.get("proposal_revision")))
    groups = discovery_request_group_summary(loc, request)
    if groups:
        parts.append(loc.t("inbox.request.groups", groups=groups))
    validation = request.get("stored_validation")
    if validation:
        key = f"inbox.validation.{validation}"
        if loc.has(key):
            parts.append(loc.t(key))
    return " • ".join(parts)


def _record_attribute_lines(loc: Localizer, record: dict, snapshot: dict) -> list[str]:
    lines = []
    attributes = record.get("attributes") if isinstance(record.get("attributes"), dict) else {}
    type_key = record.get("type")
    catalog = (snapshot.get("review") or {}).get("catalog") or {}
    type_spec = (catalog.get("object_types") or {}).get(type_key)
    specs = type_spec.get("attributes") if isinstance(type_spec, dict) else {}
    for name in sorted(attributes):
        spec = specs.get(name) if isinstance(specs, dict) else None
        lines.append(loc.t("review.detail.attribute_line", label=_attribute(loc, name),
                           value=render_value(loc, attributes[name], spec)))
    unknowns = record.get("unknowns") if isinstance(record.get("unknowns"), list) else []
    if unknowns:
        lines.append(loc.t("library.record.unknowns") + ":")
        for item in unknowns:
            if isinstance(item, dict):
                lines.append("  " + loc.t("review.detail.unknown_value_line",
                                          label=_attribute(loc, item.get("slot")),
                                          reason=item.get("reason") or ""))
    evidence = record.get("evidence") if isinstance(record.get("evidence"), dict) else {}
    if evidence:
        lines.append(loc.t("library.record.evidence") + ":")
        for path in sorted(evidence):
            lines.extend("  " + line for line in _evidence_lines(loc, path, evidence[path]))
    return lines


def record_detail_text(record: dict, revisions: list[dict], loc: Localizer,
                       snapshot: dict) -> str:
    name = record.get("label") if isinstance(record.get("label"), str) else loc.t("item.activity")
    lines = [
        loc.t("library.record.title"),
        f"{name} — {_type(loc, record.get('type'))}",
        loc.t("library.record.col.revision") + f": {record.get('revision')} "
        + loc.t("library.record.current_revision",
                revision=record.get("current_revision")),
        "",
        loc.t("library.record.attributes"),
    ]
    attr_lines = _record_attribute_lines(loc, record, snapshot)
    lines.extend(attr_lines or [loc.t("label.not_available")])
    if revisions:
        lines += ["", loc.t("library.record.revisions")]
        for rev in revisions:
            if isinstance(rev, dict):
                lines.append(f"- {loc.t('library.record.col.revision')} {rev.get('revision')}: "
                             f"{rev.get('revision_kind') or ''} {rev.get('label') or ''}".rstrip())
    return "\n".join(lines)


def relation_detail_text(relation: dict, loc: Localizer, snapshot: dict) -> str:
    subject = _object_text(loc, snapshot, (relation.get("subject") or {}).get("record_id"))
    obj = _object_text(loc, snapshot, (relation.get("object") or {}).get("record_id"))
    lines = [
        loc.t("library.relation.title"),
        f"{_relation(loc, relation.get('rel_type'))}: {subject} → {obj}",
        loc.t("label.evidence_status") + ": " +
        loc.label("evidence_status", relation.get("evidence_status"),
                  unknown="evidence_status.unknown"),
    ]
    qlines = _relation_qualifiers(loc, relation.get("qualifiers") or {})
    if qlines:
        lines.append(loc.t("review.detail.relation_qualifiers", qualifiers="; ".join(qlines)))
    evidence = relation.get("evidence") if isinstance(relation.get("evidence"), dict) else {}
    if evidence:
        lines.append(loc.t("label.section.evidence") + ":")
        for path in sorted(evidence):
            lines.extend(_evidence_lines(loc, path, evidence[path]))
    return "\n".join(lines)


def library_coverage_text(result: dict, loc: Localizer) -> str:
    items = result.get("items") or []
    coverage = result.get("coverage") or {}
    fields = coverage.get("searched_fields") or []
    modes = coverage.get("searched_modes") or []
    unsupported = coverage.get("unsupported_modes") or []
    fields_text = ", ".join(loc.label("field", field, unknown="field.unknown")
                            for field in fields) or loc.t("value.not_stated")
    modes_text = ", ".join(loc.label("search_mode", mode, unknown="search_mode.unknown")
                           for mode in modes) or loc.t("value.not_stated")
    unsupported_text = ", ".join(
        loc.label("unsupported", mode, unknown="unsupported.unknown")
        for mode in unsupported) or loc.t("value.not_stated")
    return loc.t("library.search.coverage", count=len(items),
                 fields=fields_text, modes=modes_text,
                 truncated=result.get("truncated"), scan_capped=result.get("scan_capped"),
                 unsupported=unsupported_text)


def _source_reference_view(snapshot: dict, source_id: Any, revision: Any) -> dict | None:
    current = snapshot.get("current_source")
    if isinstance(current, dict) and current.get("source_id") == source_id \
            and current.get("revision") == revision:
        return current
    return None
