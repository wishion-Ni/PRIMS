"""Pure presentation model for the Qt research workspace (no Qt import).

Builds human-readable, localized view data from the toolkit-neutral
``WorkspaceService`` snapshot and read results. It invents no records,
reasons or states: every value shown comes from the snapshot, and anything the
public services do not expose is represented as unavailable.
"""

from __future__ import annotations

import copy
import json
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone, tzinfo
from typing import Any, Callable, Iterable

from . import textspan

# ---------------------------------------------------------------------------
# Time

_MONTHS_EN = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")


def parse_time(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(text)
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    return parsed


def local_time(value: Any, locale: str, *, tz: tzinfo | None = None,
               with_date: bool = True) -> str:
    """A readable local timestamp; empty when the value is not a timezone-aware time."""
    parsed = parse_time(value)
    if parsed is None:
        return ""
    local = parsed.astimezone(tz) if tz is not None else parsed.astimezone()
    hm = f"{local.hour:02d}:{local.minute:02d}"
    if not with_date:
        return hm
    if locale == "zh-Hans":
        return f"{local.year}年{local.month}月{local.day}日 {hm}"
    return f"{local.day} {_MONTHS_EN[local.month - 1]} {local.year}, {hm}"


def local_day(value: Any, locale: str, *, tz: tzinfo | None = None) -> str:
    parsed = parse_time(value)
    if parsed is None:
        return ""
    local = parsed.astimezone(tz) if tz is not None else parsed.astimezone()
    if locale == "zh-Hans":
        return f"{local.year}年{local.month}月{local.day}日"
    return f"{local.day} {_MONTHS_EN[local.month - 1]} {local.year}"


# ---------------------------------------------------------------------------
# Notes

TITLE_LIMIT = 80


def first_line_title(text: Any, limit: int = TITLE_LIMIT) -> str:
    if not isinstance(text, str):
        return ""
    for line in text.splitlines():
        line = " ".join(line.split())
        if line:
            return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"
    return ""


def structured_summary(preview: Any) -> dict | None:
    """Label and type of a manual structured entry from its stream preview.

    The preview is the canonical JSON of the structured entry. Only the label
    and type are read; the JSON itself is never shown as a title.
    """
    if not isinstance(preview, str) or not preview.startswith("{"):
        return None
    try:
        data = json.loads(preview)
    except ValueError:
        return None
    if not isinstance(data, dict):
        return None
    label = data.get("label")
    type_key = data.get("type")
    if not isinstance(label, str) or not label.strip():
        return None
    return {"label": label.strip(), "type": type_key if isinstance(type_key, str) else None}


def is_structured(source: dict) -> bool:
    return source.get("submission_mode") == "manual_structured" \
        or source.get("channel") == "manual_entry"


@dataclass(frozen=True)
class NoteRow:
    source_id: str
    revision: int
    structured: bool
    title: str
    type_key: str | None
    recorded_utc: str | None
    captured_at: str | None
    corrected: bool
    has_request: bool
    has_proposal: bool
    prior_request_revision: int | None
    clock_status: str | None


def note_rows(discovery_sources: Iterable[dict], stream_items: Iterable[dict]) -> list[NoteRow]:
    """Newest-first note rows; structured entries take their label, never their JSON."""
    previews = {}
    for item in stream_items or ():
        if isinstance(item, dict) and isinstance(item.get("source_id"), str):
            previews[item["source_id"]] = item.get("preview")
    rows: list[NoteRow] = []
    for src in discovery_sources or ():
        if not isinstance(src, dict) or not isinstance(src.get("source_id"), str):
            continue
        structured = is_structured(src)
        type_key = None
        if structured:
            summary = structured_summary(previews.get(src["source_id"]))
            title = summary["label"] if summary else ""
            type_key = summary["type"] if summary else None
        else:
            title = first_line_title(src.get("preview"))
        rows.append(NoteRow(
            source_id=src["source_id"], revision=int(src.get("revision") or 0),
            structured=structured, title=title, type_key=type_key,
            recorded_utc=src.get("original_recorded_utc") or src.get("recorded_utc"),
            captured_at=src.get("captured_at"),
            corrected=src.get("capture_state") == "corrected",
            has_request=bool(src.get("has_request")),
            has_proposal=bool(src.get("has_proposal")),
            prior_request_revision=src.get("latest_prior_source_revision_with_request"),
            clock_status=src.get("clock_status")))
    rows.sort(key=lambda r: (r.recorded_utc or ""), reverse=True)
    return rows


# ---------------------------------------------------------------------------
# Inbox (flat, sectioned; no hierarchical rows)

SECTIONS = ("review", "ready", "attention", "waiting", "unorganized", "earlier", "done")
_OPEN_STATES = ("pending_review", "deferred")


@dataclass(frozen=True)
class InboxEntry:
    section: str
    kind: str                     # "request" or "note"
    source_id: str
    source_revision: int
    request_id: str | None
    title: str
    status_key: str
    counts: tuple                 # ((state, n), ...) in display order
    time_utc: str | None
    historical: bool
    error_code: str | None = None


def group_counts(groups: Iterable[dict]) -> tuple:
    order = ("pending_review", "deferred", "approved", "blocked", "rejected", "admitted")
    counts: dict[str, int] = {}
    for g in groups or ():
        state = g.get("group_state") if isinstance(g, dict) else None
        key = state if state in order else "other"
        counts[key] = counts.get(key, 0) + 1
    return tuple((s, counts[s]) for s in (*order, "other") if counts.get(s))


def classify_request(req: dict) -> tuple[str, str]:
    """(section, status key) for one organization request, from stored state only.

    Blocked suggestions never make an organization "done" (UX-F01); a
    dispatched attempt is never presented as delivered (UX-F07).
    """
    if req.get("source_changed"):
        return "earlier", "inbox.status.earlier"
    attempt = req.get("attempt_state")
    outcome = req.get("outcome")
    if outcome == "committed" and req.get("proposal_id"):
        states = [g.get("group_state") for g in req.get("groups") or () if isinstance(g, dict)]
        if any(s in _OPEN_STATES for s in states):
            return "review", "inbox.status.review"
        if any(s == "approved" for s in states):
            return "ready", "inbox.status.ready"
        if any(s == "blocked" for s in states):
            return "attention", "inbox.status.blocked_only"
        if states and all(s in ("admitted", "rejected") for s in states):
            return "done", "inbox.status.done"
        return "attention", "inbox.status.unrecognized"
    if outcome == "held":
        return "attention", "inbox.status.held"
    if outcome == "rejected":
        return "attention", "inbox.status.reply_unusable"
    if outcome == "not_sent" or attempt == "not_sent":
        return "attention", "inbox.status.not_sent"
    if attempt == "timeout":
        return "attention", "inbox.status.no_reply"
    if attempt == "unknown":
        return "attention", "inbox.status.unknown"
    if attempt == "cancelled":
        return "done", "inbox.status.cancelled"
    if attempt == "prepared":
        return "waiting", "inbox.status.prepared"
    if attempt == "dispatched":
        return "waiting", "inbox.status.dispatched"
    if attempt == "response_received":
        return "waiting", "inbox.status.response_received"
    return "attention", "inbox.status.unrecognized"


def build_inbox(rows: list[NoteRow], requests: dict) -> list[InboxEntry]:
    """Flat inbox entries ordered by section, then newest first.

    ``requests`` maps ``(source_id, revision)`` to the request dicts read from
    the accepted read port for that exact source revision.
    """
    entries: list[InboxEntry] = []
    for row in rows:
        found = False
        for rev in (row.revision, row.prior_request_revision):
            if not isinstance(rev, int):
                continue
            for req in requests.get((row.source_id, rev), ()) or ():
                if not isinstance(req, dict):
                    continue
                found = True
                section, status = classify_request(req)
                entries.append(InboxEntry(
                    section=section, kind="request", source_id=row.source_id,
                    source_revision=int(req.get("source_revision") or rev),
                    request_id=req.get("request_id"), title=row.title,
                    status_key=status, counts=group_counts(req.get("groups")),
                    time_utc=row.recorded_utc, historical=bool(req.get("source_changed")),
                    error_code=req.get("error_code")))
        if not found and not row.structured and not row.has_request:
            entries.append(InboxEntry(
                section="unorganized", kind="note", source_id=row.source_id,
                source_revision=row.revision, request_id=None, title=row.title,
                status_key="inbox.status.unorganized", counts=(), time_utc=row.recorded_utc,
                historical=False))
    order = {s: i for i, s in enumerate(SECTIONS)}
    entries.sort(key=lambda e: (order.get(e.section, 99), _neg_time(e.time_utc)))
    return entries


def _neg_time(value: str | None) -> str:
    # Sort newest first within a section using a reversible string key.
    return "".join(chr(0x10FFFF - ord(c)) for c in (value or ""))


# ---------------------------------------------------------------------------
# Review cards

EDITABLE_KINDS = ("text", "integer")
INT_LIMIT = 2 ** 53
_INT_RE = re.compile(r"^[+-]?[0-9]+$")


@dataclass(frozen=True)
class Evidence:
    basis: str | None
    certainty: str | None
    status: str | None
    span: textspan.Span | None
    located: bool
    reason: str | None
    derivation: str | None


@dataclass(frozen=True)
class FieldView:
    path: str
    name: str
    kind: str
    value: Any
    unknown: bool
    unknown_reason: str | None
    evidence: Evidence | None


@dataclass(frozen=True)
class ItemView:
    op_index: int
    temp_id: str | None
    type_key: str | None
    label: str
    fields: tuple
    anchor: Evidence | None


@dataclass(frozen=True)
class LinkView:
    op_index: int
    rel_type: str | None
    subject: str
    obj: str
    evidence_status: str | None
    evidence: Evidence | None


@dataclass(frozen=True)
class CardView:
    group_id: str
    group_key: str
    summary: str
    state: str
    codes: tuple
    items: tuple
    links: tuple
    block_codes: tuple = ()


def _evidence(entry: Any, text: str, fallback_anchor: Any = None) -> Evidence | None:
    if not isinstance(entry, dict) and fallback_anchor is None:
        return None
    entry = entry if isinstance(entry, dict) else {}
    span = textspan.parse_anchor(entry.get("anchor") or fallback_anchor)
    return Evidence(
        basis=entry.get("basis") if isinstance(entry.get("basis"), str) else None,
        certainty=entry.get("certainty") if isinstance(entry.get("certainty"), str) else None,
        status=None, span=span, located=textspan.verify(text, span),
        reason=entry.get("reason") if isinstance(entry.get("reason"), str) else None,
        derivation=entry.get("derivation") if isinstance(entry.get("derivation"), str) else None)


def attribute_kinds(catalog: Any, type_key: Any) -> dict:
    types = (catalog or {}).get("object_types") if isinstance(catalog, dict) else None
    spec = (types or {}).get(type_key) if isinstance(types, dict) else None
    attrs = spec.get("attributes") if isinstance(spec, dict) else None
    return dict(attrs) if isinstance(attrs, dict) else {}


def is_unknown_value(value: Any) -> bool:
    return isinstance(value, dict) and value.get("unknown") is True


def build_cards(review: dict, *, block_codes: dict | None = None) -> list[CardView]:
    """Card data for every suggestion (group) in the open review."""
    batch = review.get("batch") or {}
    text = (review.get("source") or {}).get("text") or ""
    catalog = review.get("catalog")
    candidates = {c.get("object_id"): c for c in review.get("candidates") or ()
                  if isinstance(c, dict)}
    cards: list[CardView] = []
    for group in batch.get("groups") or ():
        if not isinstance(group, dict):
            continue
        payload = group.get("group") or {}
        ops = payload.get("operations") or []
        labels = {op.get("temp_id"): op.get("label") for op in ops
                  if isinstance(op, dict) and op.get("op") == "create_object"}
        items, links = [], []
        for index, op in enumerate(ops):
            if not isinstance(op, dict):
                continue
            evidence_map = op.get("field_evidence") or {}
            if op.get("op") == "create_object":
                kinds = attribute_kinds(catalog, op.get("type"))
                names = list(kinds) or sorted((op.get("attributes") or {}).keys())
                for extra in sorted((op.get("attributes") or {}).keys()):
                    if extra not in names:
                        names.append(extra)
                fields = []
                attributes = op.get("attributes") or {}
                for name in names:
                    path = f"attributes.{name}"
                    value = attributes.get(name)
                    unknown = is_unknown_value(value)
                    fields.append(FieldView(
                        path=path, name=name, kind=str(kinds.get(name) or "text"), value=value,
                        unknown=unknown or value is None,
                        unknown_reason=(value.get("reason") if unknown else None),
                        evidence=_evidence(evidence_map.get(path), text)))
                items.append(ItemView(
                    op_index=index, temp_id=op.get("temp_id"), type_key=op.get("type"),
                    label=str(op.get("label") or ""), fields=tuple(fields),
                    anchor=_evidence(None, text, op.get("anchor"))))
            elif op.get("op") == "add_relation":
                quals = op.get("qualifiers") or {}
                links.append(LinkView(
                    op_index=index, rel_type=op.get("rel_type"),
                    subject=_endpoint_label(op.get("subject"), labels, candidates),
                    obj=_endpoint_label(op.get("object"), labels, candidates),
                    evidence_status=quals.get("evidence_status"),
                    evidence=_evidence(evidence_map.get("$assertion"), text, op.get("anchor"))))
        cards.append(CardView(
            group_id=str(group.get("group_id") or ""), group_key=str(group.get("group_key") or ""),
            summary=str(payload.get("summary") or ""), state=str(group.get("group_state") or ""),
            codes=tuple((c.get("code"), c.get("path")) for c in group.get("codes") or ()
                        if isinstance(c, dict)),
            items=tuple(items), links=tuple(links),
            block_codes=tuple((block_codes or {}).get(group.get("group_id"), ()))))
    return cards


def _endpoint_label(endpoint: Any, labels: dict, candidates: dict) -> str:
    if not isinstance(endpoint, dict):
        return ""
    if endpoint.get("temp_id") in labels:
        return str(labels[endpoint["temp_id"]] or "")
    cand = candidates.get(endpoint.get("existing_id"))
    if isinstance(cand, dict) and isinstance(cand.get("label"), str):
        return cand["label"]
    return ""


def fixture_block_codes(snapshot: dict, batch: dict) -> dict:
    """Blocking codes recorded by this session's own validation result, if any.

    The review read does not expose stored blocking diagnostics. When the
    current session itself produced the proposal, its ``ValidationResult``
    carries the group codes; that exact service output is reused, nothing else.
    """
    fixture = snapshot.get("fixture") if isinstance(snapshot, dict) else None
    validation = (fixture or {}).get("validation") if isinstance(fixture, dict) else None
    if not isinstance(validation, dict) or validation.get("proposal_id") != batch.get("proposal_id"):
        return {}
    out = {}
    for g in validation.get("groups") or ():
        if isinstance(g, dict) and g.get("group_state") == "blocked":
            out[g.get("group_id")] = tuple(c.get("code") for c in g.get("codes") or ()
                                           if isinstance(c, dict) and isinstance(c.get("code"), str))
    return out


# -- action availability ------------------------------------------------------

ACTIONS = ("confirm", "later", "reject", "reopen", "add", "edit_fields", "edit_summary")


def available_actions(card: CardView, *, historical: bool, busy: bool) -> dict:
    """Enabled actions for one card, from its stored state; nothing for blocked/admitted."""
    out = {a: False for a in ACTIONS}
    if historical or busy:
        return out
    state = card.state
    if state in ("pending_review", "deferred"):
        out["confirm"] = True
        out["later"] = state == "pending_review"
        out["reject"] = True
        out["edit_summary"] = True
        out["edit_fields"] = not card.codes
    elif state == "approved":
        out["add"] = True
        out["reject"] = True
        out["edit_summary"] = True
        out["edit_fields"] = not card.codes
    elif state == "rejected":
        out["reopen"] = True
    return out


def confirmations_cancelled_by_edit(cards: Iterable[CardView]) -> int:
    """Approvals an edit would invalidate: every approved, unadmitted suggestion."""
    return sum(1 for c in cards if c.state == "approved")


# -- edits ---------------------------------------------------------------------

class EditError(ValueError):
    def __init__(self, key: str) -> None:
        super().__init__(key)
        self.key = key


def parse_value(kind: str, raw: str) -> Any:
    if kind == "text":
        value = raw.strip()
        if not value:
            raise EditError("edit.err.empty")
        return value
    if kind == "integer":
        value = raw.strip()
        if not _INT_RE.match(value):
            raise EditError("edit.err.integer")
        number = int(value)
        if abs(number) > INT_LIMIT:
            raise EditError("edit.err.integer_range")
        return number
    raise EditError("edit.err.kind_unsupported")


def build_field_edit(group_payload: dict, op_index: int, name: str, kind: str, *,
                     raw_value: str | None = None, span: textspan.Span | None = None,
                     source_text: str = "", unknown_reason: str | None = None) -> dict:
    """A new group with one attribute changed.

    A value must be backed by an exact quote from the source note (UX-F04: a
    comment or a reviewer's memory is not evidence). Alternatively the value
    is marked unknown with a stated reason.
    """
    new_group = copy.deepcopy(group_payload)
    ops = new_group.get("operations") or []
    if not (0 <= op_index < len(ops)) or ops[op_index].get("op") != "create_object":
        raise EditError("edit.err.target")
    op = ops[op_index]
    path = f"attributes.{name}"
    op.setdefault("attributes", {})
    op.setdefault("field_evidence", {})
    if unknown_reason is not None:
        reason = unknown_reason.strip()
        if not reason:
            raise EditError("edit.err.reason")
        op["attributes"][name] = {"unknown": True, "reason": reason}
        op["field_evidence"][path] = {"basis": "unknown", "certainty": "unknown",
                                      "epistemic_status": "unknown", "reason": reason}
        return new_group
    if kind not in EDITABLE_KINDS:
        raise EditError("edit.err.kind_unsupported")
    value = parse_value(kind, raw_value or "")
    if span is None or not textspan.verify(source_text, span):
        raise EditError("edit.err.quote_required")
    op["attributes"][name] = value
    op["field_evidence"][path] = {
        "basis": "source_anchor", "certainty": "explicit_statement",
        "epistemic_status": "reported",
        "anchor": {"start": span.start, "end": span.end, "quote": span.quote}}
    return new_group


def build_label_edit(group_payload: dict, op_index: int, label: str) -> dict:
    new_group = copy.deepcopy(group_payload)
    ops = new_group.get("operations") or []
    if not (0 <= op_index < len(ops)) or ops[op_index].get("op") != "create_object":
        raise EditError("edit.err.target")
    label = label.strip()
    if not label:
        raise EditError("edit.err.empty")
    ops[op_index]["label"] = label
    return new_group


def build_summary_edit(group_payload: dict, summary: str) -> dict:
    new_group = copy.deepcopy(group_payload)
    summary = summary.strip()
    if not summary:
        raise EditError("edit.err.empty")
    new_group["summary"] = summary
    return new_group


# ---------------------------------------------------------------------------
# Value display

def display_value(value: Any) -> str:
    """Scientific values are shown as stored; no rounding, unit or zone is added."""
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, (int, str)):
        return str(value)
    if isinstance(value, dict):
        if "literal" in value and isinstance(value.get("literal"), str):
            return value["literal"]
        if "value" in value and "unit" in value:
            return f"{value.get('value')} {value.get('unit')}".strip()
        if "existing_id" in value or "record_id" in value:
            return ""
    try:
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    except (TypeError, ValueError):
        return ""


# ---------------------------------------------------------------------------
# Scenario support

def scenario_for_text(scenarios: Iterable[dict], text: Any) -> dict | None:
    for scenario in scenarios or ():
        if isinstance(scenario, dict) and scenario.get("note_text") == text:
            return scenario
    return None


@dataclass
class WorkspaceIndex:
    """Durable discovery read for notes and the inbox (one bounded window)."""
    sources: list = field(default_factory=list)
    stream: list = field(default_factory=list)
    requests: dict = field(default_factory=dict)
    request_pages_incomplete: set = field(default_factory=set)
    sources_has_more: bool = False
    sources_complete: bool = False
    error: Any = None
    loaded: bool = False
