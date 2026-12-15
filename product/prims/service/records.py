"""Manual typed records (SC T-MAN; DS-09 I-S05; PT-T; EV-T).

A manual create/revise is one operation transaction that writes:

1. a ``manual_entry`` source (``submission_mode='manual_structured'``) whose
   exact text is the canonical JSON of what the user entered — the durable,
   hashable statement every field-evidence row links to;
2. the record (create) and an immutable record revision with typed,
   catalog-validated attributes and explicit ``unknowns``; the current
   pointer advances only by the schema trigger;
3. field evidence for ``$assertion``, each attribute path and each ``unknowns.<slot>``
   (``evidence_origin='manual_entry'``; certainty/epistemic status default to
   ``explicit_statement``/``reported`` only when the user did not state them);
4. actor slots for ``actor``-kind attributes (stored outside the attributes
   JSON, merged back on read);
5. optional aliases (exact text kept; a derived lookup key alongside) and
   unverified identifier claims;
6. a projection marker and the manual receipt.

Revisions are full replacements (no merge) against an explicit
``base_revision``; a stale base is ``MAN_STALE_BASE``. Reads are domain
scoped: a record in another or an unauthorized domain is indistinguishable
from a missing one.
"""

from __future__ import annotations

import unicodedata
from typing import Any

from prims.catalog import engine as catalog_engine
from prims.core import canonical, values
from prims.core.errors import PrimsError
from prims.core.ids import is_id, is_operation_id, new_id
from prims.core.text import require_text
from prims.core.timeutil import to_utc_micros
from prims.store import authority as auth
from contextlib import contextmanager
from prims.store.coordinator import _read
from prims.store.lifecycle import Store, fmt_utc
from prims.store.operations import OperationResult, OperationSpec, TxnContext, run_operation

CREATE_KEYS = ("operation_id", "actor", "domain_id", "catalog_version", "type", "label", "attributes")
CREATE_OPTIONAL = ("unknowns", "evidence", "aliases", "identifiers")
REVISE_KEYS = ("operation_id", "actor", "domain_id", "record_id", "base_revision", "reason", "label", "attributes")
REVISE_OPTIONAL = ("unknowns", "evidence", "catalog_version")
MAX_ALIASES = 32
MAX_IDENTIFIERS = 32


def _man(path: str, message: str) -> PrimsError:
    return PrimsError("MAN_INVALID", message, path=path)


def alias_key(text: str) -> str:
    """Derived lookup key (never the stored alias): NFKC, casefold, collapsed whitespace."""
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def _shape(request: Any, required: tuple, optional: tuple) -> dict:
    if not isinstance(request, dict):
        raise _man("$", "request must be an object")
    for key in required:
        if key not in request:
            raise _man(key, "missing field")
    for key in request:
        if key not in required and key not in optional:
            raise _man(key, "unexpected field")
    if not is_operation_id(request["operation_id"]):
        raise _man("operation_id", "invalid operation id")
    if not is_id(request["actor"]) or not is_id(request["domain_id"]):
        raise auth.deny()
    return request


def _label(value: Any) -> str:
    text = require_text(value, "label", code="MAN_INVALID")
    if "\x00" in text:
        raise _man("label", "NUL cannot be stored")
    return text


def _prepare(request: dict, object_type: catalog_engine.ObjectType) -> tuple[dict, dict, list, dict]:
    """Validate attributes/unknowns/evidence; split actor-kind attributes into slots."""
    attrs = catalog_engine.validate_attributes(object_type, request["attributes"])
    unknowns = request.get("unknowns", [])
    values.validate_unknowns_list(unknowns)
    for item in unknowns:
        if item["slot"] in attrs:
            raise _man(f"unknowns.{item['slot']}", "a slot cannot be both valued and listed unknown")
    slots, stored = {}, {}
    for name, value in attrs.items():
        if values.attribute_kind(object_type.attributes[name]) == "actor":
            slots[name] = value
        else:
            stored[name] = value
    evidence_in = request.get("evidence", {})
    if not isinstance(evidence_in, dict):
        raise _man("evidence", "evidence must be an object keyed by path")
    # DS-10 §2.3.1: evidence paths are $assertion, attributes.<n> and unknowns.<slot>; every entered
    # path (including each unknowns entry) gets a manual-entry evidence row.
    allowed = {"$assertion"} | {f"attributes.{n}" for n in attrs} | {f"unknowns.{u['slot']}" for u in unknowns}
    evidence = {}
    for path in sorted(allowed):  # every entered path is linked to the manual source
        evidence[path] = values.validate_manual_evidence(evidence_in.get(path), f"evidence.{path}")
    for path in evidence_in:
        if path not in allowed:
            raise _man(f"evidence.{path}", "evidence path has no value in this entry")
    return stored, slots, unknowns, evidence


def _manual_source(ctx: TxnContext, request: dict, entry: dict) -> str:
    from prims.service.capture import _clock_status, CaptureFields  # local import: shared clock rule
    source_id = new_id("src")
    text = canonical.canonical_text(entry)
    captured_at = fmt_utc(ctx.now)
    f = CaptureFields(request, text, "manual_entry", "manual_structured", "und", captured_at,
                      to_utc_micros(ctx.now), None, None, None, None)
    status = _clock_status(ctx, f)
    ctx.x("INSERT INTO source_capture VALUES (?,?,?,'manual_entry','manual_structured',?,?,'und','UTF-8','none',?,?,"
          "NULL,?,?,?,NULL,NULL,?,NULL,NULL,NULL,?,?)", source_id, 1, request["domain_id"], text,
          canonical.text_sha256(text), captured_at, to_utc_micros(ctx.now), status, ctx.now_s, ctx.seq,
          request["actor"], ctx.operation_pk, ctx.seq)
    ctx.marker(request["domain_id"], "source", source_id, 1)
    return source_id


def _check_actors(ctx: TxnContext, slots: dict) -> None:
    for name, value in slots.items():
        if not values.is_unknown(value):
            if ctx.x("SELECT 1 FROM actor WHERE actor_id = ?", value["actor_id"]).fetchone() is None:
                raise _man(f"attributes.{name}.actor_id", "unknown actor")


def _write_revision(ctx: TxnContext, request: dict, record_id: str, revision: int, base: int | None,
                    object_type: catalog_engine.ObjectType, catalog_version: str, prepared, reason: str | None) -> dict:
    stored, slots, unknowns, evidence = prepared
    _check_actors(ctx, slots)
    entry = {"record_id": record_id, "revision": revision, "type": object_type.key, "label": request["label"],
             "attributes": request["attributes"], "unknowns": unknowns, "catalog_version": catalog_version}
    if reason is not None:
        entry["reason"] = reason
    source_id = _manual_source(ctx, request, entry)
    revision_id = new_id("rrev")
    ctx.x("INSERT INTO record_revision VALUES (?,?,?,?,?,?,?,?,?,?,?,'admitted',?,?,?,NULL,'manual',?,?,?)",
          record_id, revision, request["domain_id"], revision_id, object_type.key, object_type.type_version,
          catalog_version, request["label"], canonical.canonical_text(stored), canonical.canonical_text(unknowns),
          "initial" if revision == 1 else "correction", base, reason, request["actor"], ctx.operation_pk, ctx.now_s,
          ctx.seq)
    evidence_ids = {}
    for path, ev in evidence.items():
        evidence_id = new_id("evd")
        evidence_ids[path] = evidence_id
        ctx.x("INSERT INTO field_evidence VALUES (?,?,'record',?,?,NULL,NULL,?,'manual_entry',?,1,NULL,NULL,NULL,NULL,"
              "NULL,NULL,NULL,?,?,?,?,?,?)", evidence_id, request["domain_id"], record_id, revision, path, source_id,
              ev.get("derivation"), ev.get("reason"), ev["certainty"], ev["epistemic_status"], ctx.operation_pk,
              ctx.seq)
    for name, value in sorted(slots.items()):
        path = f"attributes.{name}"
        unknown = values.is_unknown(value)
        ctx.x("INSERT INTO actor_slot VALUES (?,?,?,?,?,?,?,?,?)", record_id, revision, path, request["domain_id"],
              None if unknown else value["actor_id"], value["reason"] if unknown else None,
              evidence_ids.get(path), ctx.operation_pk, ctx.seq)
    ctx.marker(request["domain_id"], "record", record_id, revision)
    return {"record_id": record_id, "revision": revision, "revision_id": revision_id,
            "source_id": source_id, "catalog_version": catalog_version}


def _aliases_and_identifiers(ctx: TxnContext, request: dict, record_id: str) -> None:
    aliases = request.get("aliases", [])
    if not isinstance(aliases, list) or len(aliases) > MAX_ALIASES:
        raise _man("aliases", "aliases must be a bounded list")
    seen = set()
    for i, alias in enumerate(aliases):
        text = require_text(alias, f"aliases[{i}]", max_len=400, code="MAN_INVALID")
        if "\x00" in text or text in seen:
            raise _man(f"aliases[{i}]", "invalid or duplicate alias")
        seen.add(text)
        ctx.x("INSERT INTO record_alias VALUES (?,?,?,?,?,'active',?,?,?)", new_id("alias"), request["domain_id"],
              record_id, text, alias_key(text), ctx.operation_pk, ctx.seq, ctx.seq)
    identifiers = request.get("identifiers", [])
    if not isinstance(identifiers, list) or len(identifiers) > MAX_IDENTIFIERS:
        raise _man("identifiers", "identifiers must be a bounded list")
    for i, ident in enumerate(identifiers):
        p = f"identifiers[{i}]"
        if not isinstance(ident, dict) or not {"scheme", "value"} <= set(ident) or \
                not set(ident) <= {"scheme", "value", "issuer_namespace", "scope"}:
            raise _man(p, "identifier needs scheme and value")
        scheme = require_text(ident["scheme"], p + ".scheme", max_len=64, code="MAN_INVALID")
        value = require_text(ident["value"], p + ".value", max_len=400, code="MAN_INVALID")
        ns = require_text(ident.get("issuer_namespace", ""), p + ".issuer_namespace", max_len=200, allow_empty=True,
                          code="MAN_INVALID")
        scope = require_text(ident.get("scope", ""), p + ".scope", max_len=200, allow_empty=True, code="MAN_INVALID")
        if any("\x00" in t for t in (scheme, value, ns, scope)):
            raise _man(p, "NUL cannot be stored")
        ctx.x("INSERT INTO identifier_claim VALUES (?,?,?,?,?,?,?,?,'unverified','active',NULL,?,?,?)",
              new_id("claim"), request["domain_id"], record_id, scheme, ns, scope, value, value, ctx.operation_pk,
              ctx.seq, ctx.seq)


def create_record(store: Store, request: Any) -> OperationResult:
    request = _shape(request, CREATE_KEYS, CREATE_OPTIONAL)
    _label(request["label"])
    spec = OperationSpec("manual_create", request["operation_id"], request["domain_id"], request["actor"], request,
                         receipt_kind="manual")

    def body(ctx: TxnContext) -> dict:
        catalog = catalog_engine.load(ctx.conn, request["catalog_version"])
        object_type = catalog.object_type(request["type"])
        prepared = _prepare(request, object_type)
        record_id = new_id("rec")
        ctx.x("INSERT INTO record VALUES (?,?,?,?,1,?)", record_id, request["domain_id"], object_type.kind,
              object_type.key, ctx.seq)
        receipt = _write_revision(ctx, request, record_id, 1, None, object_type, catalog.version, prepared, None)
        _aliases_and_identifiers(ctx, request, record_id)
        return receipt

    return run_operation(store, spec, body)


def revise_record(store: Store, request: Any) -> OperationResult:
    request = _shape(request, REVISE_KEYS, REVISE_OPTIONAL)
    _label(request["label"])
    base = request["base_revision"]
    if isinstance(base, bool) or not isinstance(base, int) or base < 1:
        raise _man("base_revision", "invalid base revision")
    reason = require_text(request["reason"], "reason", code="MAN_INVALID")
    if not is_id(request["record_id"]):
        raise auth.deny()
    spec = OperationSpec("manual_revise", request["operation_id"], request["domain_id"], request["actor"], request,
                         receipt_kind="manual")

    def body(ctx: TxnContext) -> dict:
        row = ctx.x("SELECT r.type_key, r.current_revision, v.validated_catalog_version FROM record r JOIN "
                    "record_revision v ON v.record_id = r.record_id AND v.revision = r.current_revision "
                    "WHERE r.record_id = ? AND r.domain_id = ?", request["record_id"], request["domain_id"]).fetchone()
        if row is None:
            raise auth.deny()
        type_key, current, catalog_version = row
        if base != current:
            raise PrimsError("MAN_STALE_BASE", "the base revision is not the current revision",
                             field="base_revision", current_revision_known=True)
        catalog = catalog_engine.load(ctx.conn, request.get("catalog_version", catalog_version))
        object_type = catalog.object_type(type_key)
        prepared = _prepare(request, object_type)
        return _write_revision(ctx, request, request["record_id"], current + 1, current, object_type,
                               catalog.version, prepared, reason)

    return run_operation(store, spec, body)


# ---------------------------------------------------------------------------
# Reads


@contextmanager
def _authorized_read(store: Store, actor: Any, domain_id: Any, capability: str = "read"):
    with _read(store) as conn:
        auth.authorize(conn, actor, domain_id, capability, now=store.now())
        yield conn


def _field_evidence(conn, target_kind: str, target_id: str, revision: int) -> dict:
    """Accepted field evidence with exact source anchors when present; never fabricated."""
    if target_kind == "record":
        where = "target_kind = 'record' AND record_id = ? AND record_revision = ?"
    else:
        where = "target_kind = 'relation' AND relation_id = ? AND relation_revision = ?"
    evidence = {}
    rows = conn.execute(
        "SELECT path, source_id, source_revision, basis, anchor_start, anchor_end, anchor_quote, "
        "anchor_digest, context_ref, context_value, certainty, epistemic_status, derivation, reason, "
        f"evidence_origin FROM field_evidence WHERE {where} ORDER BY path", (target_id, revision))
    for (path, source_id, source_rev, basis, a_start, a_end, a_quote, a_digest, context_ref,
         context_value, certainty, epistemic, derivation, ev_reason, origin_ev) in rows:
        e = {"source": {"source_id": source_id, "revision": source_rev}, "certainty": certainty,
             "epistemic_status": epistemic, "evidence_origin": origin_ev}
        if basis is not None:
            e["basis"] = basis
        if a_start is not None:
            e["anchor"] = {"start": a_start, "end": a_end, "quote": a_quote}
            e["anchor_digest"] = a_digest
        if context_ref is not None:
            e["context_ref"] = context_ref
            e["context_value"] = canonical.strict_loads(context_value.encode("utf-8"),
                                                        catalog_engine.CATALOG_LIMITS)
        if derivation is not None:
            e["derivation"] = derivation
        if ev_reason is not None:
            e["reason"] = ev_reason
        evidence[path] = e
    return evidence


def _operation_anchors(conn, target_kind: str, target_id: str, revision: int) -> list:
    """Accepted operation anchors with exact source locators; empty when none were persisted."""
    if target_kind == "record":
        where = ("target_kind = 'record' AND ifnull(record_id, relation_id) = ? "
                 "AND ifnull(record_revision, relation_revision) = ?")
    else:
        where = ("target_kind = 'relation' AND ifnull(record_id, relation_id) = ? "
                 "AND ifnull(record_revision, relation_revision) = ?")
    return [{"source": {"source_id": source_id, "revision": source_rev},
             "anchor": {"start": start, "end": end, "quote": quote},
             "anchor_digest": digest}
            for source_id, source_rev, start, end, quote, digest in conn.execute(
                "SELECT source_id, source_revision, anchor_start, anchor_end, anchor_quote, anchor_digest "
                f"FROM operation_anchor WHERE {where} ORDER BY anchor_start, anchor_end, anchor_row_id",
                (target_id, revision))]


def record_view(conn, domain_id: str, record_id: str, revision: int | None = None) -> dict | None:
    head = conn.execute("SELECT kind, type_key, current_revision FROM record WHERE record_id = ? AND domain_id = ?",
                        (record_id, domain_id)).fetchone()
    if head is None:
        return None
    kind, type_key, current = head
    rev = current if revision is None else revision
    row = conn.execute("SELECT revision_id, type_version, validated_catalog_version, label, attributes, unknowns, "
                       "revision_kind, record_status, base_revision, reason, actor_id, origin, recorded_utc "
                       "FROM record_revision WHERE record_id = ? AND revision = ?", (record_id, rev)).fetchone()
    if row is None:
        return None
    (revision_id, type_version, catalog_version, label, attrs, unknowns, revision_kind, status, base, reason,
     actor_id, origin, recorded) = row
    attributes = canonical.strict_loads(attrs.encode("utf-8"), catalog_engine.CATALOG_LIMITS)
    for path, slot_actor, slot_reason in conn.execute(
            "SELECT path, actor_id, unknown_reason FROM actor_slot WHERE record_id = ? AND record_revision = ?",
            (record_id, rev)):
        name = path[len("attributes."):]
        attributes[name] = {"actor_id": slot_actor} if slot_actor else {"unknown": True, "reason": slot_reason}
    evidence = _field_evidence(conn, "record", record_id, rev)
    view = {"record_id": record_id, "domain_id": domain_id, "kind": kind, "type": type_key,
            "type_version": type_version, "catalog_version": catalog_version, "current_revision": current,
            "revision": rev, "is_current": rev == current, "revision_id": revision_id, "label": label,
            "attributes": attributes, "unknowns": canonical.strict_loads(unknowns.encode("utf-8")),
            "revision_kind": revision_kind, "status": status, "origin": origin, "recorded_utc": recorded,
            "evidence": evidence, "operation_anchors": _operation_anchors(conn, "record", record_id, rev)}
    if base is not None:
        view["base_revision"] = base
    if reason is not None:
        view["reason"] = reason
    if actor_id is not None:
        view["actor_id"] = actor_id
    view["aliases"] = [a for (a,) in conn.execute(
        "SELECT alias_text FROM record_alias WHERE record_id = ? AND alias_status = 'active' ORDER BY alias_text",
        (record_id,))]
    view["identifiers"] = [{"scheme": s, "value": v, "issuer_namespace": n, "scope": sc, "verification": vs}
                           for s, v, n, sc, vs in conn.execute(
                               "SELECT scheme, original_value, issuer_namespace, scope, verification_status FROM "
                               "identifier_claim WHERE record_id = ? AND claim_status = 'active' ORDER BY scheme, "
                               "original_value", (record_id,))]
    return view


def get_record(store: Store, *, actor: Any, domain_id: Any, record_id: Any, revision: Any = None) -> dict:
    """Current (``revision=None``) or exact historical revision; never substitutes one for the other."""
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)
                                 or not 1 <= revision <= (1 << 63) - 1):
        raise PrimsError("QRY_INVALID", "invalid revision", field="revision")
    with _authorized_read(store, actor, domain_id) as conn:
        view = record_view(conn, domain_id, record_id, revision) if is_id(record_id) else None
    if view is None:
        raise auth.deny()
    return view


def relation_view(conn, domain_id: str, relation_id: str, revision: int | None = None) -> dict | None:
    head = conn.execute("SELECT current_revision FROM relation WHERE relation_id = ? AND domain_id = ?",
                        (relation_id, domain_id)).fetchone()
    if head is None:
        return None
    current = head[0]
    rev = current if revision is None else revision
    row = conn.execute("SELECT rel_type, rel_version, validated_catalog_version, subject_record_id, "
                       "subject_mode, subject_revision, object_record_id, object_mode, object_revision, "
                       "qualifiers, evidence_status, intent, relation_status, base_revision, reason, origin, "
                       "recorded_utc FROM relation_revision WHERE relation_id = ? AND revision = ?",
                       (relation_id, rev)).fetchone()
    if row is None:
        return None
    (rel_type, rel_version, catalog_version, subject_id, subject_mode, subject_rev, object_id, object_mode,
     object_rev, qualifiers, evidence_status, intent, status, base, reason, origin, recorded) = row
    view = {
        "relation_id": relation_id, "domain_id": domain_id, "rel_type": rel_type,
        "rel_version": rel_version, "catalog_version": catalog_version,
        "current_revision": current, "revision": rev, "is_current": rev == current,
        "subject": {"record_id": subject_id, "mode": subject_mode, "revision": subject_rev},
        "object": {"record_id": object_id, "mode": object_mode, "revision": object_rev},
        "qualifiers": canonical.strict_loads(qualifiers.encode("utf-8"), catalog_engine.CATALOG_LIMITS),
        "evidence_status": evidence_status, "intent": intent, "status": status, "origin": origin,
        "recorded_utc": recorded,
        "evidence": _field_evidence(conn, "relation", relation_id, rev),
        "operation_anchors": _operation_anchors(conn, "relation", relation_id, rev),
    }
    if base is not None:
        view["base_revision"] = base
    if reason is not None:
        view["reason"] = reason
    return view


def get_relation(store: Store, *, actor: Any, domain_id: Any, relation_id: Any,
                 revision: Any = None) -> dict:
    """Current (``revision=None``) or exact historical relation revision; never substitutes one for the other."""
    if revision is not None and (isinstance(revision, bool) or not isinstance(revision, int)
                                 or not 1 <= revision <= (1 << 63) - 1):
        raise PrimsError("QRY_INVALID", "invalid revision", field="revision")
    with _authorized_read(store, actor, domain_id) as conn:
        view = relation_view(conn, domain_id, relation_id, revision) if is_id(relation_id) else None
    if view is None:
        raise auth.deny()
    return view


def list_revisions(store: Store, *, actor: Any, domain_id: Any, record_id: Any) -> list[dict]:
    with _authorized_read(store, actor, domain_id) as conn:
        rows = conn.execute("SELECT v.revision, v.revision_id, v.revision_kind, v.label, v.recorded_utc FROM "
                            "record_revision v JOIN record r ON r.record_id = v.record_id WHERE v.record_id = ? AND "
                            "r.domain_id = ? ORDER BY v.revision", (record_id, domain_id)).fetchall() \
            if is_id(record_id) else []
    if not rows:
        raise auth.deny()
    return [{"revision": r, "revision_id": i, "revision_kind": k, "label": l, "recorded_utc": t}
            for r, i, k, l, t in rows]
