"""Candidate workspace discovery over an open facade.store (WP01 /7).

Each call is a fresh authorized transaction. Use next_after_seq unchanged for
the same selection. A final page exhausts that range at read time only. Refresh
from zero to see corrections and changing statuses. No submission, retry or
admission is implied by any field. Only request-bound outcomes are reported.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from typing import Generic, TypeVar

from prims.ai.limits import V1_LIMITS
from prims.core import canonical, pins
from prims.core.errors import PrimsError
from prims.core.ids import is_id
from prims.service import query, receipts, review
from prims.store import authority as auth
from prims.store.coordinator import _read
from prims.store.lifecycle import Store


@dataclass(frozen=True, slots=True)
class Cursor:
    seq: int
    identity: str


T = TypeVar("T")


@dataclass(frozen=True, slots=True)
class Page(Generic[T]):
    items: tuple[T, ...]
    next_after_seq: Cursor | None
    has_more: bool
    complete: bool  # exhausted the requested range, not all prior pages or revisions


@dataclass(frozen=True, slots=True)
class WorkspaceSource:
    source_id: str
    revision: int
    channel: str
    submission_mode: str
    captured_at: str | None
    captured_literal: str | None
    clock_status: str
    original_recorded_utc: str
    original_recorded_seq: int
    recorded_utc: str
    recorded_seq: int
    base_revision: int | None
    correction_reason: str | None
    preview: str | None
    preview_truncated: bool
    has_request: bool
    has_proposal: bool
    latest_prior_source_revision_with_request: int | None
    latest_prior_source_revision_with_proposal: int | None  # source revision with a proposal

    @property
    def capture_state(self) -> str:
        return "saved" if self.base_revision is None else "corrected"


@dataclass(frozen=True, slots=True)
class WorkspaceGroup:
    group_id: str
    group_key: str
    review_generation: int
    group_state: str
    stored_validation: str  # validation at that revision, never live revalidation


@dataclass(frozen=True, slots=True)
class WorkspaceRequest:
    request_id: str
    created_seq: int
    source_id: str
    source_revision: int
    current_source_revision: int
    source_changed: bool
    attempt_id: str
    attempt_state: str  # dispatched is last recorded evidence only
    outcome: str | None  # committed means proposal persisted, not admission
    error_code: str | None
    proposal_id: str | None
    proposal_revision: int | None
    groups: tuple[WorkspaceGroup, ...]

    @property
    def stored_validation(self) -> str | None:
        """Current persisted proposal revision or terminal response evidence."""
        if self.groups:
            blocked = sum(g.stored_validation == "blocked" for g in self.groups)
            if blocked == len(self.groups):
                return "all_blocked"
            return "partially_blocked" if blocked else "valid"
        if self.error_code == "NO_REVIEWABLE_GROUP":
            return "all_blocked"
        if self.outcome in ("held", "rejected"):
            return self.outcome
        return "received" if self.attempt_state == "response_received" else None


@dataclass(frozen=True, slots=True)
class ApprovalReference:
    approval_id: str  # routing only, must still call admit_group explicitly


def _require(condition):
    if not condition:
        raise auth.deny()


def _position(after, limit, maximum):
    query._limit(limit, maximum)
    if isinstance(after, Cursor):
        if not is_id(after.identity):
            raise PrimsError("QRY_INVALID", "invalid cursor", field="after_seq")
        return query._int_param(after.seq, "after_seq", 1), after.identity
    # A numeric position skips the entire sequence. Returned cursors also
    # handle more than one identity at the same sequence.
    return query._int_param(after, "after_seq", 0), "\U0010ffff"


def _page(items, more, key):
    return Page(tuple(items), key(items[-1]) if more else None, more, not more)


@contextmanager
def _authorized(store, actor, domain, *, approval=False):
    with _read(store) as db:
        now = store.now()
        for cap in ("read", "propose", "review") + (("admit",) if approval else ()):
            auth.authorize(db, actor, domain, cap, now=now)
        identity = store.identity
        _require(store.mode in ("writable", "read_only") and db.execute(
            "SELECT 1 FROM store_meta m JOIN writer_designation w ON w.lineage_id=m.current_lineage_id "
            "WHERE m.store_role='primary' AND w.designation_state='active' "
            "AND m.store_instance_id=? AND m.current_lineage_id=?",
            (identity.store_instance_id, identity.lineage_id)).fetchone())
        yield db, now


# Keep the original stream position even after corrections. The bounded page
# drives one aggregate over requests in this domain. No histories in Python.
_SOURCES = """
WITH page AS MATERIALIZED (
  SELECT s.source_id, s.recorded_seq, s.recorded_utc, s.captured_at, s.captured_literal, s.clock_status,
         (SELECT max(c.revision) FROM source_capture c
           WHERE c.domain_id=s.domain_id AND c.source_id=s.source_id) AS latest
  FROM source_capture s
  WHERE s.domain_id=:domain AND s.revision=1 AND (s.recorded_seq,s.source_id) > (:seq,:key)
  ORDER BY s.recorded_seq,s.source_id LIMIT :take
), flags AS (
  SELECT q.source_id, max(q.source_revision=page.latest) AS requested,
         max(q.source_revision=page.latest AND p.proposal_id IS NOT NULL) AS proposed,
         max(CASE WHEN q.source_revision<page.latest THEN q.source_revision END) AS prior_req,
         max(CASE WHEN q.source_revision<page.latest AND p.proposal_id IS NOT NULL
                  THEN q.source_revision END) AS prior_prop
  FROM proposal_request q JOIN page ON q.source_id=page.source_id
  LEFT JOIN proposal p ON p.request_id=q.request_id AND p.domain_id=q.domain_id
  WHERE q.domain_id=:domain GROUP BY q.source_id
)
SELECT c.source_id,c.revision,c.channel,c.submission_mode,page.captured_at,page.captured_literal,
       page.clock_status,page.recorded_utc,page.recorded_seq,c.recorded_utc,c.recorded_seq,
       c.base_revision,c.correction_reason,
       CASE WHEN c.submission_mode!='manual_structured' THEN substr(c.original_text,1,:preview) END,
       c.submission_mode!='manual_structured' AND length(c.original_text)>:preview,
       flags.requested,flags.proposed,flags.prior_req,flags.prior_prop
FROM page JOIN source_capture c ON c.domain_id=:domain AND c.source_id=page.source_id
     AND c.revision=page.latest
LEFT JOIN flags ON flags.source_id=page.source_id
ORDER BY page.recorded_seq,page.source_id
"""

_REQUESTS = """
SELECT q.request_id,q.created_seq,a.attempt_id,a.attempt_state,o.outcome,o.error_code,
       p.proposal_id,p.current_revision
FROM proposal_request q
LEFT JOIN request_attempt a ON a.request_id=q.request_id
LEFT JOIN request_outcome o ON o.request_id=q.request_id AND o.attempt_id=a.attempt_id
     AND o.domain_id=q.domain_id
LEFT JOIN proposal p ON p.request_id=q.request_id AND p.domain_id=q.domain_id
WHERE q.domain_id=? AND q.source_id=? AND q.source_revision=? AND (q.created_seq,q.request_id) > (?,?)
ORDER BY q.created_seq,q.request_id LIMIT ?
"""


class _DecisionReads:
    """Batch the one unindexed lookup used by /7 review._derive_group_state.

    Other reads are point or indexed max lookups on primary/partial keys.
    The exact deferred query asks only for existence after the state sequence.
    Keep the helper in charge of precedence. No cached data survives this call.
    """

    _DEFER = ("SELECT 1 FROM group_decision WHERE group_id = ? AND generation = ? "
              "AND decision = 'deferred' AND created_seq > ? ORDER BY created_seq DESC LIMIT 1")

    def __init__(self, db, ids):
        self.db = db
        marks = ",".join("?" for _ in ids)
        self.latest = {(gid, gen): seq for gid, gen, seq in db.execute(
            f"SELECT group_id,generation,max(created_seq) FROM group_decision d "
            f"WHERE decision='deferred' AND group_id IN ({marks}) "
            "AND generation=(SELECT max(generation) FROM review_generation r WHERE r.group_id=d.group_id) "
            "GROUP BY group_id,generation", ids)}

    def execute(self, sql, params):
        if sql == self._DEFER:
            gid, gen, since = params
            return _Exists(self.latest.get((gid, gen), 0) > since)
        return self.db.execute(sql, params)


@dataclass(frozen=True)
class _Exists:
    present: bool

    def fetchone(self):
        return (1,) if self.present else None


def _groups(db, domain, requests):
    result = {row[6]: [] for row in requests if row[6] is not None}
    if not result:
        return result
    maximum = V1_LIMITS.groups_per_proposal
    marks = ",".join("?" for _ in result)
    rows = db.execute(
        "SELECT p.proposal_id,p.current_revision,g.group_id,g.group_key,s.validation_status,s.created_seq "
        "FROM proposal p JOIN proposal_group g ON g.proposal_id=p.proposal_id AND g.request_id=p.request_id "
        "AND g.domain_id=p.domain_id LEFT JOIN group_state s ON s.group_id=g.group_id "
        "AND s.proposal_revision=p.current_revision AND s.proposal_id=p.proposal_id "
        f"WHERE p.domain_id=? AND p.proposal_id IN ({marks}) "
        "ORDER BY p.proposal_id,g.group_key LIMIT ?", (domain, *result, maximum * len(result) + 1)).fetchall()
    _require(0 < len(rows) <= maximum * len(result))
    reads = _DecisionReads(db, [row[2] for row in rows])
    for pid, rev, gid, key, validation, seq in rows:
        _require(validation is not None and len(result[pid]) < maximum)
        gen = review._current_generation(db, gid)
        _require(gen > 0)
        state = review._derive_group_state(reads, group_id=gid, proposal_id=pid, revision=rev,
                                           validation_status=validation, codes_created_seq=seq)
        result[pid].append(WorkspaceGroup(gid, key, gen, state, validation))
    _require(all(result.values()))
    return result


@dataclass(frozen=True, slots=True)
class WorkspaceReadPort:
    store: Store

    def list_workspace_sources(self, actor: str, domain_id: str, after_seq: int | Cursor = 0,
                               limit: int = 50) -> Page[WorkspaceSource]:
        """One row per logical source. has_request and has_proposal refer to its latest revision."""
        seq, key = _position(after_seq, limit, query.STREAM_MAX)
        with _authorized(self.store, actor, domain_id) as (db, _):
            rows = db.execute(_SOURCES, dict(domain=domain_id, seq=seq, key=key, take=limit + 1,
                                             preview=query.PREVIEW)).fetchall()
            items = [WorkspaceSource(*r[:14], bool(r[14]), bool(r[15]), bool(r[16]), *r[17:])
                     for r in rows[:limit]]
            return _page(items, len(rows) > limit, lambda s: Cursor(s.original_recorded_seq, s.source_id))

    def list_source_requests(self, actor: str, domain_id: str, source_id: str, source_revision: int,
                             after_seq: int | Cursor = 0, limit: int = 20) -> Page[WorkspaceRequest]:
        """Exact source revision. Use request_id with open_review when proposal_id is present."""
        seq, key = _position(after_seq, limit, 50)
        query._int_param(source_revision, "source_revision", 1)
        with _authorized(self.store, actor, domain_id) as (db, _):
            _require(is_id(source_id))
            latest = db.execute(
                "SELECT max(revision) FROM source_capture WHERE domain_id=? AND source_id=? "
                "AND EXISTS (SELECT 1 FROM source_capture WHERE domain_id=? AND source_id=? AND revision=?)",
                (domain_id, source_id, domain_id, source_id, source_revision)).fetchone()[0]
            _require(latest is not None)
            rows = db.execute(_REQUESTS, (domain_id, source_id, source_revision, seq, key, limit + 1)).fetchall()
            groups = _groups(db, domain_id, rows[:limit])
            items = []
            for rid, created, aid, attempt, outcome, code, pid, rev in rows[:limit]:
                _require(aid is not None and (outcome == "committed") == (pid is not None))
                items.append(WorkspaceRequest(rid, created, source_id, source_revision, latest,
                                              source_revision != latest, aid, attempt, outcome, code,
                                              pid, rev, tuple(groups.get(pid, ()))))
            return _page(items, len(rows) > limit, lambda r: Cursor(r.created_seq, r.request_id))

    def recover_active_approval(self, actor: str, domain_id: str, request_id: str, proposal_id: str,
                                proposal_revision: int, group_id: str, review_generation: int,
                                group_digest: str) -> ApprovalReference:
        """Recover only the exact reference for an already opened, current review group.

        Stale source, inactive approval, wrong selection or insufficient authority
        all refuse. No approval ID is included in ordinary discovery results.
        """
        with _authorized(self.store, actor, domain_id, approval=True) as (db, now):
            _require(all(is_id(x) for x in (request_id, proposal_id, group_id)))
            _require(all(type(v) is int and 1 <= v <= query.MAX_INT
                         for v in (proposal_revision, review_generation)) and type(group_digest) is str)
            row = db.execute(
                "SELECT a.approval_id,a.approval_digest,a.ack_set_digest,g.group_key,"
                "r.payload_canonical,r.payload_digest FROM proposal p "
                "JOIN proposal_revision r ON r.proposal_id=p.proposal_id AND r.revision=p.current_revision "
                "JOIN proposal_group g ON g.proposal_id=p.proposal_id AND g.request_id=p.request_id "
                "JOIN approval a ON a.group_id=g.group_id AND a.domain_id=p.domain_id "
                "JOIN request_outcome o ON o.request_id=p.request_id AND o.domain_id=p.domain_id "
                "WHERE p.domain_id=? AND g.domain_id=p.domain_id AND p.request_id=? AND p.proposal_id=? "
                "AND p.current_revision=? AND g.group_id=? AND a.approval_status='active' "
                "AND a.request_id=p.request_id AND a.consumed_by_operation_pk IS NULL AND o.outcome='committed' "
                "AND o.lineage_id=a.lineage_id AND o.store_instance_id=a.store_instance_id",
                (domain_id, request_id, proposal_id, proposal_revision, group_id)).fetchone()
            _require(row)
            aid, digest, ack_digest, key, payload_text, payload_digest = row
            approval = review._approval_view(db, "approval_id", aid)
            auth.authorize(db, approval["approved_by"], domain_id, "review", now=now)
            bindings = review._load_request_bindings(db, domain_id, request_id)
            identity = self.store.identity
            _require(bindings["store_instance_id"] == identity.store_instance_id
                     and bindings["lineage_id"] == identity.lineage_id)
            _require(not db.execute(
                "SELECT 1 FROM source_capture WHERE domain_id=? AND source_id=? AND revision>? LIMIT 1",
                (domain_id, bindings["source_id"], bindings["source_revision"])).fetchone())
            state = review._group_state_row(db, group_id, proposal_revision)
            _require(state and state[0] == group_digest and state[2] == "valid")
            _require(review._current_generation(db, group_id) == review_generation)
            _require(review._derive_group_state(db, group_id=group_id, proposal_id=proposal_id,
                                                 revision=proposal_revision, validation_status=state[2],
                                                 codes_created_seq=state[4]) == "approved")
            expected = dict(proposal_id=proposal_id, proposal_revision=proposal_revision,
                            group_id=group_id, group_key=key, group_digest=group_digest,
                            review_generation=review_generation, digest_profile=canonical.CANONICAL_PROFILE,
                            status="active", base=review._parse_base(state[1]))
            expected.update({k: bindings[k] for k in (
                "domain_id", "source_id", "source_revision", "text_sha256", "catalog_version",
                "catalog_digest", "context_digest", "authority_binding_digest", "store_instance_id", "lineage_id")})
            _require(all(approval[k] == v for k, v in expected.items()))
            _require(receipts.approval_digest(approval) == digest)
            payload = review._parse_payload(payload_text)
            source = dict(source_id=bindings["source_id"], revision=bindings["source_revision"],
                          text_sha256=bindings["text_sha256"])
            _require(canonical.digest("prims.proposal.payload/1", payload) == payload_digest
                     and payload.get("source") == source and payload.get("domain_id") == domain_id
                     and payload.get("request_id") == request_id
                     and payload.get("catalog_version") == bindings["catalog_version"])
            _require(review.compute_group_digest(
                group_id=group_id, group_key=key, proposal_id=proposal_id, proposal_revision=proposal_revision,
                context_digest=bindings["context_digest"], source=source, catalog_version=bindings["catalog_version"],
                domain_id=domain_id, base=expected["base"], group=review._payload_group(payload, key)) == group_digest)
            pairs = db.execute("SELECT object_id,object_revision FROM group_pin WHERE group_id=? "
                               "AND proposal_revision=? ORDER BY 1,2", (group_id, proposal_revision)).fetchall()
            _require(pins.base_matches_pins(expected["base"], pairs)
                     and all(pair in bindings["candidate_types"] for pair in pairs)
                     and pairs == db.execute("SELECT object_id,object_revision FROM approval_pin "
                                             "WHERE approval_id=? ORDER BY 1,2", (aid,)).fetchall())
            acks = [dict(code=c, path=p, note=n) for c, p, n in db.execute(
                "SELECT code,path,note FROM approval_ack WHERE approval_id=? ORDER BY code,path", (aid,))]
            _require([(a["code"], a["path"]) for a in acks] == sorted(
                (c["code"], c["path"]) for c in review._review_codes(review._load_codes(state[3]))))
            _require(all(a["note"] for a in acks) and receipts.ack_set_digest(aid, digest, acks) == ack_digest)
            return ApprovalReference(aid)
