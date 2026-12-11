"""Domain service shared by CLI, tests and any later UI.

Independent of UI and of model transport: proposals enter only as raw bytes via
`ingest_response`, bound to a request this store issued. No DB transaction is
held across transport, review or file IO.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone

from . import CATALOG_VERSION, PROPOSAL_SCHEMA
from . import diagnostics
from .canonical import StrictJSONError, canonical_bytes, digest, is_utf8_text, sha256_text, strict_loads
from .proposal import BindingContext, object_field_problems, validate
from .schema import CATALOG
from .store import PrimsError, Store, new_id, utc_now

MAX_CAPTURE_CHARS = 20000
CANDIDATE_LIMIT_MAX = 50


# ---------------------------------------------------------------- authority
MAX_ID_CHARS = 200


def check_id(value, field: str) -> str:
    """Identifiers reach SQL bindings; reject non-text/surrogates/oversize as a typed outcome."""
    if type(value) is not str or not value or len(value) > MAX_ID_CHARS or not is_utf8_text(value):
        raise PrimsError("rejected", "invalid_identifier", f"{field} is not a valid identifier")
    return value


def require_grant(store: Store, actor: str, domain_id: str, operation: str):
    check_id(actor, "actor")
    check_id(domain_id, "domain")
    rows = store.conn.execute(
        "SELECT operations FROM grant_ WHERE actor=? AND domain_id=? AND revoked=0",
        (actor, domain_id),
    ).fetchall()
    if not any(operation in json.loads(r["operations"]) for r in rows):
        raise PrimsError("denied", "no_current_grant",
                         f"actor has no current {operation!r} grant in this domain")


def require_text(value, field: str, max_chars: int = MAX_CAPTURE_CHARS, allow_empty: bool = False) -> str:
    """Typed rejection for non-text, over-long or unpaired-surrogate input (never a raw exception)."""
    if type(value) is not str:
        raise PrimsError("rejected", "invalid_text", f"{field} must be text")
    if not is_utf8_text(value):
        raise PrimsError("rejected", "invalid_text", f"{field} contains an unpaired surrogate")
    if len(value) > max_chars:
        raise PrimsError("rejected", "text_too_long", f"{field} exceeds {max_chars} chars")
    if not allow_empty and not value.strip():
        raise PrimsError("rejected", "empty_text", f"{field} is empty")
    return value


def check_int(value, field: str, minimum: int | None = None, code: str = "invalid_integer") -> int:
    """Exact integer argument: never bool (True == 1), float, text or None."""
    if type(value) is not int or abs(value) > 2 ** 53 or (minimum is not None and value < minimum):
        raise PrimsError("rejected", code, f"{field} must be an integer"
                         + (f" >= {minimum}" if minimum is not None else ""))
    return value


def check_limit(value, maximum: int) -> int:
    """Page size: exact integer, clamped into [1, maximum] as before."""
    return max(1, min(check_int(value, "limit", code="invalid_limit"), maximum))


def check_offset(value) -> int:
    return check_int(value, "offset", minimum=0, code="invalid_offset")


def check_text_list(value, field: str, max_items: int, max_chars: int = 200) -> list[str]:
    """A real list of text items (a bare string is not silently split into characters)."""
    if type(value) not in (list, tuple) or len(value) > max_items:
        raise PrimsError("rejected", "invalid_list", f"{field} must be a list of at most {max_items} items")
    return [require_text(v, field, max_chars=max_chars, allow_empty=True) for v in value]


def not_found_or_denied() -> PrimsError:
    """One answer for 'does not exist' and 'exists but not yours': no existence,
    domain or revision disclosure before authorization succeeds."""
    return PrimsError("denied", "not_found_or_denied", "no such item for this actor")


def _authorized_source(store: Store, actor: str, source_id, operation: str) -> dict:
    check_id(actor, "actor")
    check_id(source_id, "source id")
    row = store.conn.execute(
        "SELECT * FROM source_capture WHERE source_id=? ORDER BY revision DESC LIMIT 1", (source_id,)
    ).fetchone()
    if row is None:
        raise not_found_or_denied()
    try:
        require_grant(store, actor, row["domain_id"], operation)
    except PrimsError:
        raise not_found_or_denied() from None
    return dict(row)


def _authorized_object(store: Store, actor: str, object_id, operation: str) -> dict:
    check_id(actor, "actor")
    check_id(object_id, "object id")
    row = store.conn.execute("SELECT * FROM object WHERE object_id=?", (object_id,)).fetchone()
    if row is None:
        raise not_found_or_denied()
    try:
        require_grant(store, actor, row["domain_id"], operation)
    except PrimsError:
        raise not_found_or_denied() from None
    return dict(row)


def _authorized_proposal(store: Store, actor: str, proposal_id, operation: str) -> tuple[dict, dict]:
    """Latest proposal revision and payload, only for an actor holding `operation`
    in the proposal's domain; unknown and unauthorized give the same denial."""
    check_id(actor, "actor")
    check_id(proposal_id, "proposal id")
    row = store.conn.execute("SELECT * FROM proposal WHERE proposal_id=? ORDER BY revision DESC LIMIT 1",
                             (proposal_id,)).fetchone()
    if row is None:
        raise not_found_or_denied()
    payload = json.loads(row["payload"])
    try:
        require_grant(store, actor, payload["domain_id"], operation)
    except PrimsError:
        raise not_found_or_denied() from None
    return dict(row), payload


def _disposition(store: Store, proposal_id: str, group_key: str):
    return store.conn.execute(
        "SELECT disposition, operation_id FROM group_disposition WHERE proposal_id=? AND group_key=?",
        (proposal_id, group_key)).fetchone()


def require_any_grant(store: Store, actor: str, operation: str):
    """Actor must hold a current grant for `operation` in at least one domain."""
    check_id(actor, "actor")
    rows = store.conn.execute("SELECT operations FROM grant_ WHERE actor=? AND revoked=0", (actor,)).fetchall()
    if not any(operation in json.loads(r["operations"]) for r in rows):
        raise PrimsError("denied", "no_current_grant", f"actor has no current {operation!r} grant")


def domain_by_label(store: Store, label: str) -> str:
    check_id(label, "domain label")
    row = store.conn.execute("SELECT domain_id FROM domain WHERE label=?", (label,)).fetchone()
    if row is None:
        raise PrimsError("unavailable", "unknown_domain", "unknown domain")
    return row["domain_id"]


@diagnostics.instrumented("service", "add_domain")
def add_domain(store: Store, owner: str, label: str, grantees: list[str] | None = None) -> str:
    store.require_writable()
    check_id(owner, "owner")
    check_id(label, "domain label")
    if grantees is not None and type(grantees) is not list:
        raise PrimsError("rejected", "invalid_list", "grantees must be a list of actor identifiers")
    actors = [owner]
    for g in grantees or []:
        if check_id(g, "grantee") not in actors:
            actors.append(g)
    store.begin()
    try:
        if store.conn.execute("SELECT 1 FROM domain WHERE label=?", (label,)).fetchone() is not None:
            raise PrimsError("conflict", "domain_label_exists", "a domain with this label already exists")
        seq = store.log("domain", label)
        domain_id = new_id("dom")
        store.conn.execute("INSERT INTO domain VALUES (?,?,?)", (domain_id, label, seq))
        for actor in actors:
            store.conn.execute(
                "INSERT INTO grant_ VALUES (?,?,?,?,0,?)",
                (new_id("grant"), domain_id, actor,
                 json.dumps(["capture", "query", "propose", "review", "admit", "native", "backup"]), seq),
            )
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return domain_id


@diagnostics.instrumented("service", "revoke_grants")
def revoke_grants(store: Store, actor: str, domain_id: str):
    store.require_writable()
    check_id(actor, "actor")
    check_id(domain_id, "domain")
    store.begin()
    try:
        store.log("revoke", f"{actor}@{domain_id}")
        store.conn.execute("UPDATE grant_ SET revoked=1 WHERE actor=? AND domain_id=?", (actor, domain_id))
        store.commit()
    except BaseException:
        store.rollback()
        raise


# ---------------------------------------------------------------- capture
_OFFSET_RE = re.compile(r"(Z|[+-]\d{2}:\d{2})$")


def _parse_capture_time(literal: str | None):
    """Return (offset, utc) without guessing a zone: no offset -> unknown, utc None."""
    if literal is None:
        return "unknown", None
    m = _OFFSET_RE.search(literal.strip())
    if not m:
        return "unknown", None
    try:
        dt = datetime.fromisoformat(literal.strip().replace("Z", "+00:00"))
    except ValueError:
        return "unknown", None
    if dt.tzinfo is None:
        return "unknown", None
    return m.group(1), dt.astimezone(timezone.utc).isoformat()


@diagnostics.instrumented("service", "capture")
def capture_source(store: Store, actor: str, domain_id: str, text: str,
                   captured_literal: str | None = None, channel: str = "cli") -> dict:
    """Durably save raw natural-language input before any enrichment."""
    store.require_writable()
    require_grant(store, actor, domain_id, "capture")
    if type(text) is not str or not text.strip():
        raise PrimsError("rejected", "empty_capture", "capture text is empty")
    if len(text) > MAX_CAPTURE_CHARS:
        raise PrimsError("rejected", "capture_too_large", f"capture exceeds {MAX_CAPTURE_CHARS} chars")
    require_text(text, "capture text")
    if captured_literal is not None:
        require_text(captured_literal, "captured time", max_chars=64)
    require_text(channel, "channel", max_chars=32)
    offset, utc = _parse_capture_time(captured_literal)
    source_id = new_id("src")  # distinct identity even for identical text
    store.begin()
    try:
        seq = store.log("capture", source_id)
        store.conn.execute(
            "INSERT INTO source_capture VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (source_id, 1, domain_id, actor, channel, text, sha256_text(text),
             captured_literal, offset, utc, utc_now(), None, seq),
        )
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "saved", "source_id": source_id, "revision": 1, "captured_offset": offset,
            "captured_utc": utc, "commit_seq": seq}


@diagnostics.instrumented("service", "correct_source")
def correct_source(store: Store, actor: str, source_id: str, new_text: str) -> dict:
    """Source correction creates a new revision; prior revision is retained."""
    store.require_writable()
    cur = _authorized_source(store, actor, source_id, "capture")
    require_text(new_text, "corrected text")
    store.begin()
    try:
        seq = store.log("source_correction", source_id)
        rev = cur["revision"] + 1
        store.conn.execute(
            "INSERT INTO source_capture VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (source_id, rev, cur["domain_id"], actor, "correction", new_text, sha256_text(new_text),
             cur["captured_literal"], cur["captured_offset"], cur["captured_utc"], utc_now(),
             cur["revision"], seq),
        )
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "saved", "source_id": source_id, "revision": rev}


def current_source(store: Store, source_id: str):
    check_id(source_id, "source id")
    row = store.conn.execute(
        "SELECT * FROM source_capture WHERE source_id=? ORDER BY revision DESC LIMIT 1", (source_id,)
    ).fetchone()
    if row is None:
        raise PrimsError("unavailable", "unknown_source", "unknown source")
    return dict(row)


# ---------------------------------------------------------------- manual structured entry
@diagnostics.instrumented("service", "create_object")
def create_object_manual(store: Store, actor: str, domain_id: str, otype: str, label: str,
                         attributes: dict | None = None, aliases: list[str] | None = None,
                         source_id: str | None = None) -> dict:
    """Explicit user structured entry, under the same catalog type rules as AI admission
    (`proposal.object_field_problems`). A linked source must be in the same domain and
    currently readable by the actor; both are re-checked inside the write transaction."""
    store.require_writable()
    require_grant(store, actor, domain_id, "admit")
    if type(otype) is not str or otype not in CATALOG["object_types"]:
        raise PrimsError("rejected", "unknown_type", "type not in catalog")
    attributes = {} if attributes is None else attributes
    aliases = [] if aliases is None else aliases
    problems = object_field_problems(otype, label, attributes, aliases, path="manual")
    if problems:
        raise PrimsError("rejected", "invalid_object", "object fields violate the catalog type rules",
                         problems=problems)
    if source_id is not None:
        check_id(source_id, "source id")
    oid = new_id("obj")
    store.begin()
    try:
        require_grant(store, actor, domain_id, "admit")  # authoritative write boundary
        src_rev = None
        if source_id is not None:
            src = store.conn.execute(
                "SELECT revision, domain_id FROM source_capture WHERE source_id=? ORDER BY revision DESC LIMIT 1",
                (source_id,)).fetchone()
            if src is None or src["domain_id"] != domain_id:
                raise not_found_or_denied()  # no cross-domain link, no existence disclosure
            try:
                require_grant(store, actor, src["domain_id"], "query")
            except PrimsError:
                raise not_found_or_denied() from None
            src_rev = src["revision"]
        seq = store.log("manual_object", oid)
        store.conn.execute("INSERT INTO object VALUES (?,?,?,?,?,?,?)",
                           (oid, domain_id, otype, label, 1, CATALOG_VERSION, seq))
        store.conn.execute("INSERT INTO object_revision VALUES (?,?,?,?,?,?,?,?,?)",
                           (oid, 1, label, json.dumps(attributes, ensure_ascii=False, sort_keys=True),
                            source_id, src_rev, f"manual:{actor}", None, seq))
        for a in sorted(aliases):  # duplicates already rejected; no silent merge
            store.conn.execute("INSERT INTO alias VALUES (?,?)", (oid, a))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "saved", "object_id": oid, "revision": 1}


@diagnostics.instrumented("service", "revise_object")
def revise_object(store: Store, actor: str, object_id: str, expected_revision: int,
                  label: str | None = None, attributes: dict | None = None) -> dict:
    """Explicit correction: new revision on an exact expected base; history retained.
    Label/attributes follow the same catalog type rules as creation (full attribute
    replacement when given; None keeps the current value)."""
    store.require_writable()
    obj = _authorized_object(store, actor, object_id, "admit")
    check_int(expected_revision, "expected revision", minimum=1, code="invalid_revision")
    problems = object_field_problems(obj["type"], label, attributes, path="revise", partial=True)
    if problems:
        raise PrimsError("rejected", "invalid_object", "object fields violate the catalog type rules",
                         problems=problems)
    store.begin()
    try:
        require_grant(store, actor, obj["domain_id"], "admit")  # authoritative write boundary
        cur = store.conn.execute("SELECT current_revision FROM object WHERE object_id=?",
                                 (object_id,)).fetchone()[0]
        if cur != expected_revision:
            raise PrimsError("conflict", "stale_base", "object revised since expected base",
                             current_revision=cur)
        prev = store.conn.execute("SELECT * FROM object_revision WHERE object_id=? AND revision=?",
                                  (object_id, cur)).fetchone()
        new_label = label if label is not None else prev["label"]
        new_attrs = attributes if attributes is not None else json.loads(prev["attributes"])
        seq = store.log("revise_object", object_id)
        store.conn.execute("INSERT INTO object_revision VALUES (?,?,?,?,?,?,?,?,?)",
                           (object_id, cur + 1, new_label,
                            json.dumps(new_attrs, ensure_ascii=False, sort_keys=True),
                            None, None, f"manual:{actor}", None, seq))
        store.conn.execute("UPDATE object SET current_revision=?, label=? WHERE object_id=?",
                           (cur + 1, new_label, object_id))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "saved", "object_id": object_id, "revision": cur + 1}


# ---------------------------------------------------------------- candidate lookup
def _like_escape(term: str) -> str:
    return term.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@diagnostics.instrumented("service", "candidates")
def list_candidates(store: Store, actor: str, domain_id: str, term: str,
                    types: list[str] | None = None, limit: int = 20) -> dict:
    """Bounded scoped substring lookup on label/alias (works for 2-char CJK).

    Escaped LIKE, domain filter applied before matching, explicit coverage.
    Same label never implies same identity: every match is listed separately.
    """
    require_grant(store, actor, domain_id, "query")
    term = require_text(term or "", "search term", max_chars=200, allow_empty=True).strip()
    if not term:
        raise PrimsError("rejected", "empty_term", "search term is empty")
    limit = check_limit(limit, CANDIDATE_LIMIT_MAX)
    pattern = f"%{_like_escape(term)}%"
    type_sql = ""
    types = [] if types is None else check_text_list(types, "types", max_items=len(CATALOG["object_types"]),
                                                     max_chars=64)
    if types:
        type_sql = f" AND o.type IN ({','.join('?' for _ in types)})"
    params = [pattern, domain_id, pattern, pattern, *types, limit + 1]
    rows = store.conn.execute(
        f"""SELECT o.object_id, o.type, o.label, o.current_revision,
                   (SELECT group_concat(alias, '|') FROM alias a WHERE a.object_id=o.object_id) AS aliases,
                   (o.label LIKE ? ESCAPE '\\') AS label_hit
            FROM object o
            WHERE o.domain_id = ?
              AND (o.label LIKE ? ESCAPE '\\'
                   OR EXISTS (SELECT 1 FROM alias a WHERE a.object_id=o.object_id AND a.alias LIKE ? ESCAPE '\\'))
              {type_sql}
            ORDER BY o.created_seq, o.object_id
            LIMIT ?""",
        params,
    ).fetchall()
    truncated = len(rows) > limit
    rows = rows[:limit]
    items = [{
        "object_id": r["object_id"], "type": r["type"], "label": r["label"],
        "revision": r["current_revision"],
        "aliases": sorted((r["aliases"] or "").split("|")) if r["aliases"] else [],
        "match": "label_substring" if r["label_hit"] else "alias_substring",
    } for r in rows]
    return {"term": term, "items": items,
            "coverage": {"method": "escaped_substring(label, alias)", "scope": "requested domain only",
                         "limit": limit, "truncated": truncated,
                         "complete_within_scope": not truncated}}


# ---------------------------------------------------------------- proposal request / response
@diagnostics.instrumented("service", "request_proposal")
def request_proposal(store: Store, actor: str, source_id: str, candidate_terms: list[str],
                     transport: str = "fixture") -> dict:
    """Persist a request attempt with bounded authorized context before transport."""
    store.require_writable()
    src = _authorized_source(store, actor, source_id, "propose")
    candidate_terms = check_text_list(candidate_terms, "candidate terms", max_items=20)
    require_text(transport, "transport", max_chars=32)
    cands = {}
    for term in candidate_terms:
        for item in list_candidates(store, actor, src["domain_id"], term)["items"]:
            cands[item["object_id"]] = {"revision": item["revision"], "type": item["type"],
                                        "label": item["label"], "aliases": item["aliases"]}
    request_id = new_id("req")
    store.begin()
    try:
        seq = store.log("proposal_request", request_id)
        store.conn.execute(
            "INSERT INTO proposal_request VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (request_id, src["domain_id"], source_id, src["revision"], CATALOG_VERSION,
             json.dumps(cands, ensure_ascii=False, sort_keys=True), digest(cands),
             store.meta["store_instance_id"], store.meta["lineage_id"], transport, actor, "pending", seq),
        )
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "pending", "request_id": request_id,
            "context": build_context(store, actor, request_id)}


def _authorized_request(store: Store, actor: str, request_id) -> dict:
    """Request visible only to its requester holding a current 'propose' grant.
    Unknown and unauthorized look the same (no existence disclosure)."""
    req = _request(store, request_id)
    if req is None or req["requested_by"] != actor:
        raise PrimsError("denied", "not_found_or_denied", "no such request for this actor")
    require_grant(store, actor, req["domain_id"], "propose")
    return req


@diagnostics.instrumented("service", "build_context")
def build_context(store: Store, actor: str, request_id: str) -> dict:
    """Bounded context handed to a transport. Untrusted downstream; no store handle.
    Only for a pending request issued by this store instance/lineage, for its requester."""
    req = _authorized_request(store, actor, request_id)
    if (not store.writable or req["status"] != "pending"
            or req["store_instance_id"] != store.meta["store_instance_id"]
            or req["lineage_id"] != store.meta["lineage_id"]):
        raise PrimsError("held", "request_not_sendable",
                         "request is not pending in this store instance; no context is rebuilt or resent")
    src = store.conn.execute("SELECT * FROM source_capture WHERE source_id=? AND revision=?",
                             (req["source_id"], req["source_revision"])).fetchone()
    return {
        "schema": PROPOSAL_SCHEMA,
        "request_id": request_id,
        "domain_id": req["domain_id"],
        "catalog_version": req["catalog_version"],
        "catalog": CATALOG,
        "source": {"source_id": src["source_id"], "revision": src["revision"],
                   "text_sha256": src["text_sha256"], "text": src["text"],
                   "captured_literal": src["captured_literal"]},
        "candidates": json.loads(req["candidates"]),
    }


def _request(store: Store, request_id: str):
    check_id(request_id, "request id")
    row = store.conn.execute("SELECT * FROM proposal_request WHERE request_id=?", (request_id,)).fetchone()
    return dict(row) if row else None


def _hold_response(store: Store, claimed_request_id, reason: str, raw: bytes,
                   consume_request: bool = False) -> dict:
    """Keep an unmatched/late/invalid response inert: only its digest and size are
    recorded; it is never parsed into a proposal, matched by content or replayed.

    `claimed_request_id` is None when the response is not attributable to a request
    of the delivering actor: an unmatched delivery never writes evidence into another
    actor's/domain's request history. A durable held ID exists only once persisted."""
    if store.writable:
        held_id = new_id("held")
        store.begin()
        try:
            seq = store.log("held_response", held_id)
            store.conn.execute("INSERT INTO held_response VALUES (?,?,?,?,?,?,?)",
                               (held_id, claimed_request_id, reason,
                                "sha256:" + hashlib.sha256(raw).hexdigest(),
                                len(raw), utc_now(), seq))
            if consume_request:
                # The attempt is spent: a later response for it is late, not a retry.
                store.conn.execute("UPDATE proposal_request SET status='responded' WHERE request_id=? "
                                   "AND status='pending'", (claimed_request_id,))
            store.commit()
        except BaseException:
            store.rollback()
            raise
        persisted = True
    else:
        held_id, persisted = None, False  # inspection store: no write, no fabricated durable ID
    return {"outcome": "held", "code": reason, "held_id": held_id, "persisted": persisted,
            "admitted": False}


@diagnostics.instrumented("service", "ingest_response")
def ingest_response(store: Store, actor: str, request_id: str, raw: bytes | str) -> dict:
    """Accept a transport response for an exact request issued by this store instance,
    delivered on behalf of the requesting actor with a current 'propose' grant.

    Matching is by request identity only (never by content). Late, duplicate,
    unknown, foreign-lineage or post-restore responses are held, not admitted.
    Callers without any current 'propose' grant are denied before any write.
    """
    require_any_grant(store, actor, "propose")
    check_id(request_id, "request id")
    if type(raw) is str:
        if not is_utf8_text(raw):
            raw_b = raw.encode("utf-8", errors="surrogatepass")  # bytes kept only as digest
        else:
            raw_b = raw.encode("utf-8")
    elif isinstance(raw, (bytes, bytearray)):
        raw_b = bytes(raw)
    else:
        raise PrimsError("rejected", "invalid_response_type", "response must be bytes or text")
    req = _request(store, request_id)
    if req is None or req["requested_by"] != actor:
        # Same answer for unknown and someone else's request (no disclosure), and the
        # inert evidence is not attributed to that request's history.
        return _hold_response(store, None, "unmatched_request", raw_b)
    require_grant(store, actor, req["domain_id"], "propose")
    same_instance = (req["store_instance_id"] == store.meta["store_instance_id"]
                     and req["lineage_id"] == store.meta["lineage_id"])
    if not store.writable or not same_instance or req["status"] == "suspended":
        return _hold_response(store, request_id, "request_not_current_instance", raw_b)
    if req["status"] != "pending":
        return _hold_response(store, request_id, "duplicate_or_late_response", raw_b)
    try:
        payload = strict_loads(raw_b)
    except StrictJSONError as exc:
        held = _hold_response(store, request_id, "rejected:malformed", raw_b, consume_request=True)
        raise PrimsError("rejected", "malformed_response", str(exc), request_id=request_id,
                         held_id=held["held_id"])
    ctx = binding_context(store, req)
    report, _base = validate(payload, ctx)
    _note_validation(report, payload)
    if not report.ok:
        held = _hold_response(store, request_id, f"{report.outcome()}:invalid_proposal", raw_b,
                              consume_request=True)
        raise PrimsError(report.outcome(), "invalid_proposal", "proposal failed validation",
                         request_id=request_id, report=report.as_dict(), held_id=held["held_id"])
    proposal_id = new_id("prop")
    store.begin()
    try:
        seq = store.log("proposal", proposal_id)
        store.conn.execute("INSERT INTO proposal VALUES (?,?,?,?,?,?,?,?)",
                           (proposal_id, 1, request_id, canonical_bytes(payload).decode("utf-8"),
                            digest(payload), f"transport:{req['transport']}", "ready", seq))
        store.conn.execute("UPDATE proposal_request SET status='responded' WHERE request_id=?",
                           (request_id,))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    # The proposal is durably committed from here on; report that truthfully even
    # when the requester may not see the review view (no 'review' grant).
    try:
        view = review(store, actor, proposal_id)
    except PrimsError as exc:
        if exc.outcome != "denied":
            raise
        view = None
    return {"outcome": "proposal_ready", "proposal_id": proposal_id, "revision": 1,
            "review": view, "review_available": view is not None}


def _note_validation(report, payload):
    groups = payload.get("groups") if isinstance(payload, dict) else None
    diagnostics.event(
        diagnostics.logging.INFO if report.ok else diagnostics.logging.WARNING, "service",
        "proposal.validated", outcome="ok" if report.ok else report.outcome(),
        count_rejected=len(report.rejected), count_held=len(report.held),
        count_groups=len(groups) if isinstance(groups, list) else None)

def binding_context(store: Store, req: dict) -> BindingContext:
    src = store.conn.execute("SELECT * FROM source_capture WHERE source_id=? AND revision=?",
                             (req["source_id"], req["source_revision"])).fetchone()
    latest = current_source(store, req["source_id"])["revision"]
    cands = json.loads(req["candidates"])
    current = {}
    for oid in cands:
        row = store.conn.execute("SELECT current_revision, domain_id FROM object WHERE object_id=?",
                                 (oid,)).fetchone()
        if row is not None and row["domain_id"] == req["domain_id"]:
            current[oid] = row["current_revision"]
    return BindingContext(
        request_id=req["request_id"], domain_id=req["domain_id"],
        source_id=src["source_id"], source_revision=src["revision"], source_text=src["text"],
        source_text_sha256=src["text_sha256"], source_is_current=(latest == src["revision"]),
        catalog_version=req["catalog_version"], candidates=cands, current_revisions=current,
        request_is_current_instance=(req["store_instance_id"] == store.meta["store_instance_id"]
                                     and req["lineage_id"] == store.meta["lineage_id"]),
    )


# ---------------------------------------------------------------- review
def _proposal(store: Store, proposal_id: str, revision: int | None = None):
    check_id(proposal_id, "proposal id")
    if revision is not None and type(revision) is not int:
        raise PrimsError("rejected", "invalid_revision", "revision must be an integer")
    if revision is None:
        row = store.conn.execute("SELECT * FROM proposal WHERE proposal_id=? ORDER BY revision DESC LIMIT 1",
                                 (proposal_id,)).fetchone()
    else:
        row = store.conn.execute("SELECT * FROM proposal WHERE proposal_id=? AND revision=?",
                                 (proposal_id, revision)).fetchone()
    if row is None:
        raise PrimsError("unavailable", "unknown_proposal", "unknown proposal/revision")
    return dict(row)


def group_digest(proposal_id: str, revision: int, payload: dict, group: dict) -> str:
    base = {}
    for op in group["operations"]:
        if op["op"] == "add_relation":
            for end in ("subject", "object"):
                if "existing_id" in op[end]:
                    base[op[end]["existing_id"]] = op[end]["expected_revision"]
    return digest({
        "proposal_id": proposal_id, "proposal_revision": revision,
        "binding": {"request_id": payload["request_id"], "source": payload["source"],
                    "catalog_version": payload["catalog_version"], "domain_id": payload["domain_id"],
                    "base": base},
        "group": group,
    })


@diagnostics.instrumented("service", "review")
def review(store: Store, actor: str, proposal_id: str) -> dict:
    """Review view (contains source quotes) only for an actor with a current 'review' grant."""
    try:
        prop = _proposal(store, proposal_id)
    except PrimsError:
        raise PrimsError("denied", "not_found_or_denied", "no such proposal for this actor")
    payload = json.loads(prop["payload"])
    try:
        require_grant(store, actor, payload["domain_id"], "review")
    except PrimsError:
        raise PrimsError("denied", "not_found_or_denied", "no such proposal for this actor")
    groups = []
    for g in payload["groups"]:
        disp = store.conn.execute(
            "SELECT disposition, operation_id FROM group_disposition WHERE proposal_id=? AND group_key=?",
            (proposal_id, g["group_key"])).fetchone()
        approvals = store.conn.execute(
            "SELECT approval_id, group_digest, status FROM approval WHERE proposal_id=? "
            "AND proposal_revision=? AND group_key=?",
            (proposal_id, prop["revision"], g["group_key"])).fetchall()
        gd = group_digest(proposal_id, prop["revision"], payload, g)
        groups.append({
            "group_key": g["group_key"], "summary": g["summary"], "digest": gd,
            "operations": g["operations"],
            "disposition": disp["disposition"] if disp else "pending",
            "approved": any(a["group_digest"] == gd and a["status"] == "active" for a in approvals),
        })
    return {"proposal_id": proposal_id, "revision": prop["revision"], "status": prop["status"],
            "request_id": payload["request_id"], "source": payload["source"],
            "groups": groups, "unresolved": payload["unresolved"]}


@diagnostics.instrumented("service", "approve_group")
def approve_group(store: Store, actor: str, proposal_id: str, revision: int, group_key: str,
                  shown_digest: str) -> dict:
    """Bind approval to the exact displayed group digest, proposal revision and instance."""
    store.require_writable()
    check_id(group_key, "group key")
    check_id(shown_digest, "digest")
    check_int(revision, "revision", minimum=1, code="invalid_revision")
    prop, payload = _authorized_proposal(store, actor, proposal_id, "review")
    if prop["revision"] != revision or prop["status"] != "ready":
        raise PrimsError("held", "superseded_revision", "proposal revision is not current; review again",
                         current_revision=prop["revision"])
    group = next((g for g in payload["groups"] if g["group_key"] == group_key), None)
    if group is None:
        raise PrimsError("rejected", "unknown_group", "unknown group")
    disp = _disposition(store, proposal_id, group_key)
    if disp is not None:
        raise PrimsError("conflict", "group_already_disposed", f"group already {disp['disposition']}")
    current = group_digest(proposal_id, revision, payload, group)
    if current != shown_digest:
        raise PrimsError("conflict", "digest_mismatch", "approved digest differs from current group payload")
    approval_id = new_id("appr")
    store.begin()
    try:
        seq = store.log("approval", approval_id)
        store.conn.execute("INSERT INTO approval VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (approval_id, proposal_id, revision, group_key, current, actor,
                            payload["domain_id"], store.meta["store_instance_id"],
                            store.meta["lineage_id"], "active", seq))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "approved", "approval_id": approval_id, "digest": current}


@diagnostics.instrumented("service", "edit_group")
def edit_group(store: Store, actor: str, proposal_id: str, revision: int, group_key: str,
               new_group: dict) -> dict:
    """Reviewer edit -> new proposal revision, revalidated; prior approvals no longer match.

    Group identity is immutable (exploration rule): the edited group keeps its key, the
    set of group keys never changes, and an admitted or rejected group cannot be edited.
    Disposed groups therefore stay disposed under every later revision."""
    store.require_writable()
    check_id(group_key, "group key")
    check_int(revision, "revision", minimum=1, code="invalid_revision")
    if type(new_group) is not dict:
        raise PrimsError("rejected", "malformed_edit", "edited group must be an object")
    prop, payload = _authorized_proposal(store, actor, proposal_id, "review")
    if prop["revision"] != revision or prop["status"] != "ready":
        raise PrimsError("held", "superseded_revision", "edit base is not the current revision")
    keys_before = [g["group_key"] for g in payload["groups"]]
    idx = next((i for i, g in enumerate(payload["groups"]) if g["group_key"] == group_key), None)
    if idx is None:
        raise PrimsError("rejected", "unknown_group", "unknown group")
    disp = _disposition(store, proposal_id, group_key)
    if disp is not None:
        raise PrimsError("conflict", "group_already_disposed",
                         f"group already {disp['disposition']}; disposed groups cannot be edited")
    if new_group.get("group_key") != group_key:
        raise PrimsError("rejected", "group_identity_immutable",
                         "an edit must keep the group's key; re-keying is not allowed")
    payload["groups"][idx] = new_group
    try:
        payload = strict_loads(canonical_bytes(payload))
    except (StrictJSONError, ValueError, TypeError) as exc:
        raise PrimsError("rejected", "malformed_edit", str(exc))
    req = _request(store, payload["request_id"])
    report, _ = validate(payload, binding_context(store, req))
    if not report.ok:
        raise PrimsError(report.outcome(), "invalid_edit", "edited proposal failed validation",
                         report=report.as_dict())
    if [g["group_key"] for g in payload["groups"]] != keys_before:  # defence in depth
        raise PrimsError("rejected", "group_identity_immutable", "group keys changed")
    store.begin()
    try:
        if _disposition(store, proposal_id, group_key) is not None:  # re-check at the write boundary
            raise PrimsError("conflict", "group_already_disposed", "group was disposed concurrently")
        seq = store.log("proposal_edit", proposal_id)
        store.conn.execute("UPDATE proposal SET status='superseded' WHERE proposal_id=? AND revision=?",
                           (proposal_id, revision))
        store.conn.execute("INSERT INTO proposal VALUES (?,?,?,?,?,?,?,?)",
                           (proposal_id, revision + 1, prop["request_id"],
                            canonical_bytes(payload).decode("utf-8"), digest(payload),
                            f"review_edit:{actor}", "ready", seq))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "revised", "proposal_id": proposal_id, "revision": revision + 1,
            "review": review(store, actor, proposal_id)}


@diagnostics.instrumented("service", "reject_group")
def reject_group(store: Store, actor: str, proposal_id: str, group_key: str) -> dict:
    """Reviewer rejection. Repeating it is a documented idempotent no-op (`replayed`);
    rejecting an admitted group is a typed conflict. Never a storage exception."""
    store.require_writable()
    check_id(group_key, "group key")
    prop, payload = _authorized_proposal(store, actor, proposal_id, "review")
    if not any(g["group_key"] == group_key for g in payload["groups"]):
        raise PrimsError("rejected", "unknown_group", "unknown group")
    store.begin()
    try:
        disp = _disposition(store, proposal_id, group_key)
        if disp is not None:
            store.rollback()
            if disp["disposition"] == "rejected":
                return {"outcome": "rejected_by_reviewer", "group_key": group_key, "replayed": True}
            raise PrimsError("conflict", "group_already_disposed", f"group already {disp['disposition']}")
        seq = store.log("group_rejected", f"{proposal_id}/{group_key}")
        store.conn.execute("INSERT INTO group_disposition VALUES (?,?,?,?,?)",
                           (proposal_id, group_key, "rejected", None, seq))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return {"outcome": "rejected_by_reviewer", "group_key": group_key}


# ---------------------------------------------------------------- admission
@diagnostics.instrumented("service", "admission")
def admit_group(store: Store, actor: str, operation_id: str, proposal_id: str, revision: int,
                group_key: str, approved_digest: str, issuer: str = "cli") -> dict:
    """Atomically admit one approved group with a qualified idempotent receipt."""
    store.require_writable()
    check_id(actor, "actor")
    check_id(issuer, "issuer")
    if type(operation_id) is not str or not operation_id.strip():
        raise PrimsError("rejected", "missing_operation_id", "operation identity required")
    require_text(operation_id, "operation id", max_chars=200)
    check_id(proposal_id, "proposal id")
    check_id(group_key, "group key")
    check_id(approved_digest, "approved digest")
    if type(revision) is not int:
        raise PrimsError("rejected", "invalid_revision", "revision must be an integer")
    op_payload = {"proposal_id": proposal_id, "proposal_revision": revision,
                  "group_key": group_key, "approved_digest": approved_digest}
    op_digest = digest(op_payload)
    store.begin()
    try:
        latest = store.conn.execute("SELECT payload FROM proposal WHERE proposal_id=? "
                                    "ORDER BY revision DESC LIMIT 1", (proposal_id,)).fetchone()
        if latest is None:
            raise not_found_or_denied()
        domain_id = json.loads(latest["payload"])["domain_id"]
        try:
            require_grant(store, actor, domain_id, "admit")  # current authority, every time
        except PrimsError:
            raise not_found_or_denied() from None
        prop = store.conn.execute("SELECT * FROM proposal WHERE proposal_id=? AND revision=?",
                                  (proposal_id, revision)).fetchone()
        if prop is None:
            raise PrimsError("rejected", "unknown_revision", "unknown proposal revision")
        payload = json.loads(prop["payload"])
        existing = store.conn.execute(
            "SELECT * FROM admission_receipt WHERE issuer=? AND domain_id=? AND operation_id=?",
            (issuer, domain_id, operation_id)).fetchone()
        if existing is not None:
            store.rollback()
            if existing["payload_digest"] == op_digest:
                receipt = json.loads(existing["receipt"])
                receipt["replayed_lookup"] = True
                return receipt
            raise PrimsError("conflict", "operation_payload_mismatch",
                             "operation identity already used with a different payload; not replayed")
        if prop["status"] != "ready":
            raise PrimsError("held", "superseded_revision", "proposal revision superseded; approval invalid")
        group = next((g for g in payload["groups"] if g["group_key"] == group_key), None)
        if group is None:
            raise PrimsError("rejected", "unknown_group", "unknown group")
        gd = group_digest(proposal_id, revision, payload, group)
        if gd != approved_digest:
            raise PrimsError("conflict", "digest_mismatch", "group payload differs from approved digest")
        # Disposition is keyed by the immutable (proposal, group key): no revision,
        # re-key or new operation ID can admit a disposed group a second time.
        disp = _disposition(store, proposal_id, group_key)
        if disp is not None:
            raise PrimsError("conflict", "group_already_disposed",
                             f"group already {disp['disposition']}", operation_id=disp["operation_id"])
        appr = store.conn.execute(
            "SELECT * FROM approval WHERE proposal_id=? AND proposal_revision=? AND group_key=? "
            "AND group_digest=? AND status='active' AND store_instance_id=? AND lineage_id=?",
            (proposal_id, revision, group_key, gd, store.meta["store_instance_id"],
             store.meta["lineage_id"])).fetchone()
        if appr is None:
            raise PrimsError("held", "no_matching_approval",
                             "no active approval for this exact group digest in this store instance")
        req = dict(store.conn.execute("SELECT * FROM proposal_request WHERE request_id=?",
                                      (payload["request_id"],)).fetchone())
        report, _ = validate(payload, binding_context(store, req))
        if not report.ok:
            raise PrimsError(report.outcome(), "revalidation_failed",
                             "proposal no longer valid against current state", report=report.as_dict())

        seq = store.log("admission", operation_id)
        created, relations, temp_map = [], [], {}
        src_id, src_rev = payload["source"]["source_id"], payload["source"]["revision"]
        for op in group["operations"]:
            if op["op"] != "create_object":
                continue
            oid = new_id("obj")
            temp_map[op["temp_id"]] = (oid, 1)
            store.conn.execute("INSERT INTO object VALUES (?,?,?,?,?,?,?)",
                               (oid, domain_id, op["type"], op["label"], 1, payload["catalog_version"], seq))
            store.conn.execute("INSERT INTO object_revision VALUES (?,?,?,?,?,?,?,?,?)",
                               (oid, 1, op["label"],
                                json.dumps(op["attributes"], ensure_ascii=False, sort_keys=True),
                                src_id, src_rev, f"proposal:{proposal_id}@{revision}", operation_id, seq))
            created.append({"temp_id": op["temp_id"], "object_id": oid, "revision": 1, "type": op["type"]})
        store.fault("after_objects")
        for op in group["operations"]:
            if op["op"] != "add_relation":
                continue
            ends = []
            for end in ("subject", "object"):
                ref = op[end]
                ends.append(temp_map[ref["temp_id"]] if "temp_id" in ref
                            else (ref["existing_id"], ref["expected_revision"]))
            rid = new_id("rel")
            store.conn.execute("INSERT INTO relation VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                               (rid, domain_id, op["rel_type"], ends[0][0], ends[1][0], ends[1][1],
                                src_id, src_rev, json.dumps(op["anchor"], ensure_ascii=False, sort_keys=True),
                                operation_id, seq))
            relations.append({"relation_id": rid, "rel_type": op["rel_type"],
                              "subject_id": ends[0][0], "object_id": ends[1][0]})
        store.fault("after_relations")
        store.conn.execute("INSERT INTO group_disposition VALUES (?,?,?,?,?)",
                           (proposal_id, group_key, "admitted", operation_id, seq))
        receipt = {
            "outcome": "admitted",
            "operation": {"issuer": issuer, "domain_id": domain_id, "operation_id": operation_id,
                          "payload_digest": op_digest},
            "store": {"store_id": store.meta["store_id"],
                      "store_instance_id": store.meta["store_instance_id"],
                      "lineage_id": store.meta["lineage_id"], "commit_seq": seq},
            "proposal": {"proposal_id": proposal_id, "revision": revision, "group_key": group_key,
                         "approved_digest": gd, "approval_id": appr["approval_id"]},
            "source": {"source_id": src_id, "revision": src_rev},
            "created": created, "relations": relations, "actor": actor,
        }
        store.fault("before_receipt")
        store.conn.execute("INSERT INTO admission_receipt VALUES (?,?,?,?,?,?)",
                           (issuer, domain_id, operation_id, op_digest,
                            json.dumps(receipt, ensure_ascii=False, sort_keys=True), seq))
        store.commit()
    except BaseException:
        store.rollback()
        raise
    return receipt


# ---------------------------------------------------------------- query
@diagnostics.instrumented("service", "query")
def query(store: Store, actor: str, domain_id: str, term: str | None = None,
          otype: str | None = None, limit: int = 20, offset: int = 0) -> dict:
    require_grant(store, actor, domain_id, "query")
    limit = check_limit(limit, 100)
    offset = check_offset(offset)
    if term is not None:
        require_text(term, "query term", max_chars=200, allow_empty=True)
    if otype is not None:
        require_text(otype, "type", max_chars=64, allow_empty=True)
    where, params = ["o.domain_id=?"], [domain_id]
    if term:
        pat = f"%{_like_escape(term)}%"
        where.append("(o.label LIKE ? ESCAPE '\\' OR EXISTS (SELECT 1 FROM alias a WHERE "
                     "a.object_id=o.object_id AND a.alias LIKE ? ESCAPE '\\'))")
        params += [pat, pat]
    if otype:
        where.append("o.type=?")
        params.append(otype)
    rows = store.conn.execute(
        f"SELECT o.* FROM object o WHERE {' AND '.join(where)} ORDER BY o.created_seq, o.object_id "
        f"LIMIT ? OFFSET ?", params + [limit + 1, offset]).fetchall()
    more = len(rows) > limit
    out = []
    for o in rows[:limit]:
        rev = store.conn.execute("SELECT * FROM object_revision WHERE object_id=? AND revision=?",
                                 (o["object_id"], o["current_revision"])).fetchone()
        rels = store.conn.execute(
            "SELECT relation_id, rel_type, subject_id, object_id, source_id, source_revision "
            "FROM relation WHERE domain_id=? AND (subject_id=? OR object_id=?) ORDER BY created_seq",
            (domain_id, o["object_id"], o["object_id"])).fetchall()
        refs = store.conn.execute(
            "SELECT ref_id, rel_path, original_name, size, sha256 FROM native_ref WHERE object_id=?",
            (o["object_id"],)).fetchall()
        origin_src = store.conn.execute(
            "SELECT source_id, source_revision FROM object_revision WHERE object_id=? AND revision=1",
            (o["object_id"],)).fetchone()
        out.append({
            "object_id": o["object_id"], "type": o["type"], "label": o["label"],
            "revision": o["current_revision"], "attributes": json.loads(rev["attributes"]),
            "origin": rev["origin"],
            "source": ({"source_id": origin_src["source_id"], "revision": origin_src["source_revision"]}
                       if origin_src["source_id"] else None),
            "relations": [dict(r) for r in rels],
            "native_refs": [dict(r) for r in refs],
        })
    return {"items": out, "coverage": {"limit": limit, "offset": offset, "more": more,
                                       "scope": "requested domain only"}}


@diagnostics.instrumented("service", "search_sources")
def search_sources(store: Store, actor: str, domain_id: str, term: str, limit: int = 20) -> dict:
    """Raw-only retrieval over the latest revision of captured notes (no AI needed)."""
    require_grant(store, actor, domain_id, "query")
    term = require_text(term or "", "search term", max_chars=200, allow_empty=True).strip()
    if not term:
        raise PrimsError("rejected", "empty_term", "search term is empty")
    limit = check_limit(limit, 100)
    rows = store.conn.execute(
        """SELECT s.source_id, s.revision, s.text, s.captured_literal FROM source_capture s
           WHERE s.domain_id=? AND s.revision=(SELECT max(revision) FROM source_capture t
                                               WHERE t.source_id=s.source_id)
             AND s.text LIKE ? ESCAPE '\\'
           ORDER BY s.created_seq LIMIT ?""",
        (domain_id, f"%{_like_escape(term)}%", limit + 1)).fetchall()
    return {"items": [dict(r) for r in rows[:limit]],
            "coverage": {"scope": "requested domain, latest source revisions", "limit": limit,
                         "truncated": len(rows) > limit}}


@diagnostics.instrumented("service", "recent_sources")
def recent_sources(store: Store, actor: str, domain_id: str, limit: int = 50, offset: int = 0) -> dict:
    """Paged list of latest source revisions, newest first (Research Stream view)."""
    require_grant(store, actor, domain_id, "query")
    limit = check_limit(limit, 100)
    offset = check_offset(offset)
    rows = store.conn.execute(
        """SELECT s.source_id, s.revision, s.text, s.captured_literal, s.recorded_utc FROM source_capture s
           WHERE s.domain_id=? AND s.revision=(SELECT max(revision) FROM source_capture t
                                               WHERE t.source_id=s.source_id)
           ORDER BY s.created_seq DESC LIMIT ? OFFSET ?""",
        (domain_id, limit + 1, offset)).fetchall()
    return {"items": [dict(r) for r in rows[:limit]],
            "coverage": {"limit": limit, "offset": offset, "more": len(rows) > limit}}


@diagnostics.instrumented("service", "source_status")
def source_status(store: Store, actor: str, source_id: str) -> dict:
    """Durable disposition of a source: requests, proposals and group outcomes."""
    src = _authorized_source(store, actor, source_id, "query")
    reqs = store.conn.execute(
        "SELECT request_id, source_revision, status FROM proposal_request WHERE source_id=? ORDER BY created_seq",
        (source_id,)).fetchall()
    out = []
    for r in reqs:
        props = store.conn.execute(
            "SELECT proposal_id, max(revision) AS revision FROM proposal WHERE request_id=? GROUP BY proposal_id",
            (r["request_id"],)).fetchall()
        held = store.conn.execute("SELECT count(*) FROM held_response WHERE claimed_request_id=?",
                                  (r["request_id"],)).fetchone()[0]
        out.append({"request_id": r["request_id"], "source_revision": r["source_revision"],
                    "status": r["status"], "held_responses": held,
                    "proposals": [dict(p) for p in props]})
    return {"source_id": source_id, "current_revision": src["revision"], "requests": out}


@diagnostics.instrumented("service", "source_view")
def source_view(store: Store, actor: str, source_id: str) -> dict:
    src = _authorized_source(store, actor, source_id, "query")
    revs = store.conn.execute("SELECT revision, text, recorded_utc FROM source_capture WHERE source_id=? "
                              "ORDER BY revision", (source_id,)).fetchall()
    linked = store.conn.execute(  # same-domain links only (defence in depth)
        "SELECT DISTINCT r.object_id FROM object_revision r JOIN object o ON o.object_id=r.object_id "
        "WHERE r.source_id=? AND o.domain_id=? ORDER BY r.object_id",
        (source_id, src["domain_id"])).fetchall()
    return {"source_id": source_id, "domain_id": src["domain_id"],
            "captured_literal": src["captured_literal"], "captured_offset": src["captured_offset"],
            "captured_utc": src["captured_utc"],
            "revisions": [dict(r) for r in revs], "linked_objects": [r["object_id"] for r in linked]}


def counts(store: Store) -> dict:
    tables = ["source_capture", "object", "object_revision", "alias", "relation", "proposal_request",
              "proposal", "approval", "group_disposition", "admission_receipt", "held_response",
              "storage_root", "native_ref", "commit_log"]
    return {t: store.conn.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in tables}
