"""Typed I-1 boundary shapes for WP02/WP03 (DS-09 §4.4/§6/§9, DS-10 §3.2/§5/§6.2/§9) — ``wp01-i1/6``.

These are the request/result types of the facade's proposal, review and
admission stubs (:data:`prims.service.facade.INTERFACES`). WP01 implements none
of those procedures; it pins their names, inputs, bindings and result shapes
so WP02/WP03 implement against one boundary instead of inventing envelopes.

Two kinds of shape:

* **Fixture-backed** (exact key sets, tested against ``fixtures/core/ds10``):
  :class:`AdmissionOperation`, :class:`AdmissionReceipt` (+ :class:`OperationScope`,
  :class:`ReceiptProposal`), :class:`Approval`, :class:`AuthorityBinding`,
  :class:`ContextSnapshot` (+ :class:`ContextSource`) and
  :class:`ProposalEnvelope` (+ :class:`SourcePin`).
* **Contract-derived** (the fields the DS text names, plus the facade's
  asserted ``actor``/``domain_id`` and, for writes, a client ``operation_id``):
  every other request/ack type. An owning package may add fields only by
  publishing a new interface revision; it may not rename these.

Every write ack carries the stored canonical ``receipt`` and ``replayed``
exactly as the facade's other writes do; there is no second envelope.
"""

from __future__ import annotations

from typing import Any, Literal, Mapping, TypedDict, Union

Digest = str        # "sha256:" + 64 lowercase hex (DS-10 §3.2)
Id = str            # opaque local identifier (never meaning, order or domain)
Instant = str       # RFC 3339 with an explicit offset


# ---------------------------------------------------------------------------
# Fixture-backed shapes (DS-10 §3.5 manifest)

class OperationScope(TypedDict):
    """DS-10 §5.3 replay scope as carried by the admission operation and receipt."""
    issuer: str
    actor: Id
    domain_id: Id
    store_instance_id: Id
    lineage_id: Id
    operation_kind: Literal["admission"]


class AdmissionOperation(TypedDict):
    """DS-10 §5.5 admission operation; its digest under ``prims.admission.operation/1`` is the payload digest."""
    operation_id: str
    scope: OperationScope
    proposal_id: Id
    proposal_revision: int
    group_id: Id
    group_digest: Digest


class ReceiptProposal(TypedDict):
    proposal_id: Id
    revision: int
    review_generation: int
    group_id: Id
    group_key: str
    approval_id: Id


class AdmissionReceipt(TypedDict):
    """DS-10 §5.5 receipt (schema and digest domain ``prims.admission.receipt/1``); kernel-validated."""
    schema: Literal["prims.admission.receipt/1"]
    receipt_id: Id
    operation_id: str
    scope: OperationScope
    proposal: ReceiptProposal
    group_digest: Digest
    context_digest: Digest
    authority_binding_digest: Digest
    digest_profile: str
    records: list
    relations: list
    source_links: list
    unanchored_evidence: list
    commit_seq: int
    payload_digest: Digest
    committed_at: Instant


class Approval(TypedDict):
    """DS-09 §6.4 / DS-10 §5.2 approval; ``base`` is the PIN-01 historical pin set (DS-10 §5.6)."""
    approval_id: Id
    proposal_id: Id
    proposal_revision: int
    review_generation: int
    group_id: Id
    group_key: str
    group_digest: Digest
    context_digest: Digest
    authority_binding_digest: Digest
    source_id: Id
    source_revision: int
    text_sha256: Digest
    catalog_version: str
    catalog_digest: Digest
    base: dict
    approved_by: Id
    approved_at: Instant
    domain_id: Id
    store_instance_id: Id
    lineage_id: Id
    digest_profile: str
    status: Literal["active", "invalidated", "suspended", "consumed"]


class AuthorityBinding(TypedDict):
    """DS-10 §3.2 ``prims.request.authority/1`` preimage plus its digest (local, never disclosed)."""
    request_id: Id
    store_instance_id: Id
    lineage_id: Id
    domain_id: Id
    route_id: Id
    recipient: str | None
    policy_revision: str
    prompt_template_version: str
    disclosure_scope: list
    disclosure_context_digest: Digest
    authority_binding_digest: Digest


class _ContextSourceRequired(TypedDict):
    source_id: Id
    revision: int
    text: str
    text_sha256: Digest


class ContextSource(_ContextSourceRequired, total=False):
    # L1/OD-4: present only when the locally established capture clock is
    # trusted and usable.  Omitted (never null or fabricated) otherwise; the
    # canonical disclosure bytes contain exactly the fields actually disclosed.
    captured_at: Instant


class ContextSnapshot(TypedDict):
    """DS-10 §6.2 complete disclosed context (digest domain ``prims.request.context/1``)."""
    request_id: Id
    domain_id: Id
    catalog_version: str
    catalog_digest: Digest
    catalog: dict
    source: ContextSource
    candidates: list
    trusted_context: dict


class SourcePin(TypedDict):
    source_id: Id
    revision: int
    text_sha256: Digest


class ProposalEnvelope(TypedDict):
    """DS-10 §2.1 V1 wire envelope (model-facing; inert until validated, reviewed and admitted)."""
    schema: Literal["prims.proposal/1"]
    request_id: Id
    source: SourcePin
    domain_id: Id
    catalog_version: str
    groups: list
    unresolved: list


# ---------------------------------------------------------------------------
# Request preparation, context binding and attempts (DS-09 §4, DS-10 §6.2/§6.3) — WP02

AttemptState = Literal["prepared", "dispatched", "response_received", "not_sent", "timeout", "unknown", "cancelled"]


class EnrichmentRequest(TypedDict):
    """DS-09 §4.3 step 1: the source pin and the authority binding inputs; policy revision is current, not asserted."""
    actor: Id
    domain_id: Id
    source_id: Id
    source_revision: int
    route_id: Id
    recipient: str | None
    prompt_template_version: str
    disclosure_scope: list


class AttemptAck(TypedDict):
    request_id: Id
    attempt_id: Id
    attempt_state: AttemptState
    context_digest: Digest
    authority_binding_digest: Digest
    store_instance_id: Id
    lineage_id: Id


class CancelAck(TypedDict):
    attempt_id: Id
    attempt_state: AttemptState


class AttemptView(TypedDict):
    request_id: Id
    attempt_id: Id
    attempt_state: AttemptState
    pending_reason: str | None
    context_digest: Digest
    authority_binding_digest: Digest
    store_instance_id: Id
    lineage_id: Id


class ContextRequest(TypedDict):
    """DS-10 §9 ``build_context``: the authorized candidate snapshot is bound into the context digest."""
    actor: Id
    domain_id: Id
    request_id: Id


class ProposalRequest(TypedDict):
    """DS-10 §9 ``request_proposal``: dispatch of a prepared attempt (disclosure rechecked before send)."""
    actor: Id
    domain_id: Id
    request_id: Id
    attempt_id: Id


class RawResponse(TypedDict):
    """DS-10 §9 ``store_raw_response``: matched by request/attempt identity only, never content."""
    actor: Id
    domain_id: Id
    request_id: Id
    attempt_id: Id
    raw: bytes


class ResponseAck(TypedDict):
    request_id: Id
    attempt_id: Id
    attempt_state: AttemptState
    raw_sha256: Digest
    raw_size: int


class ResponseDecodeRequest(TypedDict):
    actor: Id
    domain_id: Id
    request_id: Id
    attempt_id: Id


class ValidationRequest(TypedDict):
    actor: Id
    domain_id: Id
    request_id: Id
    attempt_id: Id


class GroupValidation(TypedDict):
    group_id: Id
    group_key: str
    group_state: Literal["valid", "blocked"]
    codes: list           # [{"code": <GROUP_ code>, "path": <safe locator>}]


class ValidationResult(TypedDict):
    """DS-09 §7.3 / DS-10 §5.3 outcome; a committed proposal is never reported as denied (``review_available``)."""
    request_id: Id
    outcome: Literal["proposal_committed", "held_persisted", "held_non_persisted", "denied_no_write",
                     "request_consumed"]
    validation_state: Literal["received", "valid", "partially_blocked", "all_blocked", "rejected", "held", "denied"]
    proposal_id: Id | None
    proposal_revision: int | None
    groups: list          # [GroupValidation]
    review_available: bool


class HeldView(TypedDict):
    """DS-10 §7 held response as stored (RP02 R02-09B): nothing is filled in that the store does not hold.

    ``claimed_request_id`` is the request the response claimed, ``None`` when it was not attributable;
    ``request_matched`` says whether that claim names a request this store holds. ``requested_store_instance_id``
    is ``None`` when the requested instance is unknown. ``received_by`` and ``received_seq`` come from the
    commit that stored the hold (the authoritative commit-log association), never from the response.
    """
    held_id: Id
    held_state: Literal["held_persisted"]   # inspection stores persist nothing and expose no held id
    reason_code: str
    claimed_request_id: Id | None
    request_matched: bool
    requested_store_instance_id: Id | None
    current_store_instance_id: Id
    raw_sha256: Digest
    raw_size: int
    received_by: Id
    received_seq: int


HeldDisposition = Literal["discard", "fresh_capture"]   # DS-09 §7.4: never an automatic resend


class HeldDecision(TypedDict):
    """One disposition of one persisted held response: kernel operation ``held_dispose`` (idempotent by
    ``operation_id``; a replay returns the stored receipt and needs current read)."""
    operation_id: str
    actor: Id
    domain_id: Id
    held_id: Id
    decision: HeldDisposition
    reason: str


class DispositionAck(TypedDict):
    held_id: Id
    decision: HeldDisposition
    operation_id: str
    receipt: dict         # the kernel's local receipt (prims.store.local_receipt/1), operation-bound
    replayed: bool


# ---------------------------------------------------------------------------
# Review, approval and admission (DS-09 §6, DS-10 §5) — WP03

GroupState = Literal["valid", "blocked", "pending_review", "approved", "rejected", "deferred", "admitted"]


class ReviewGroup(TypedDict):
    group_id: Id
    group_key: str
    group_digest: Digest
    group_state: GroupState
    review_generation: int
    codes: list           # review codes the reviewer must acknowledge


class UnresolvedMention(TypedDict):
    """Accepted top-level unresolved payload shape (DS-10 §2.5): source-grounded, no selected identity."""
    mention: str
    anchor: dict          # {"start": int, "end": int, "quote": str}
    reason: str
    candidate_ids: list   # authorized candidate object ids, never a chosen identity


class ReviewBatch(TypedDict):
    request_id: Id
    proposal_id: Id
    proposal_revision: int
    groups: list          # [ReviewGroup]
    unresolved: list      # [UnresolvedMention]: presented as unresolved, never a fabricated edge


class GroupDecision(TypedDict):
    """DS-09 §6.5 ``decide_group``: ``approve`` binds the exact revision/generation/digest (else
    ``REV_STALE_GROUP``); ``defer`` is the non-terminal decision (no separate defer call)."""
    operation_id: str
    actor: Id
    domain_id: Id
    proposal_id: Id
    proposal_revision: int
    review_generation: int
    group_id: Id
    group_digest: Digest
    decision: Literal["approve", "defer"]
    acknowledged: list    # [{"code", "path"}]: exactly the group's review codes


class ApprovalAck(TypedDict):
    group_id: Id
    group_state: GroupState
    approval: Approval | None      # None for ``defer``
    receipt: dict
    replayed: bool


class GroupEdit(TypedDict):
    """DS-09 §6.5 ``edit_group(proposal_id, proposal_revision, group_id, new_group)``."""
    operation_id: str
    actor: Id
    domain_id: Id
    proposal_id: Id
    proposal_revision: int
    group_id: Id
    new_group: dict


class RevisionAck(TypedDict):
    proposal_id: Id
    proposal_revision: int         # the new revision; every unconsumed approval is invalidated
    invalidated_approvals: int
    receipt: dict
    replayed: bool


class GroupRejection(TypedDict):
    """DS-09 §6.5 ``reject_group(group_id, proposal_revision, reason)``."""
    operation_id: str
    actor: Id
    domain_id: Id
    group_id: Id
    proposal_revision: int
    reason: str


class DecisionAck(TypedDict):
    group_id: Id
    proposal_revision: int
    review_generation: int
    group_state: GroupState
    receipt: dict
    replayed: bool


#: L1 safe locator for a group whose required interval/actual-use check is
#: unavailable (OD-2).  The future WP03 implementation fails closed with
#: ``GROUP_SEMANTIC`` and this locator; interval tables remain I-2 deferred.
INTERVAL_CHECKS_UNAVAILABLE = "interval_checks_unavailable"


class GroupReopen(TypedDict):
    """DS-09 §6.5 ``reopen_group(group_id, reason)``: one fresh review generation, no approval revived."""
    operation_id: str
    actor: Id
    domain_id: Id
    group_id: Id
    reason: str


class ReopenAck(TypedDict):
    group_id: Id
    review_generation: int
    group_state: Literal["pending_review"]
    receipt: dict
    replayed: bool


class AdmissionRequest(TypedDict):
    """DS-10 §5.3: the exact admission operation (its ``scope`` carries actor and domain) and the approval."""
    operation: AdmissionOperation
    approval_id: Id


class AdmissionResult(TypedDict):
    receipt: AdmissionReceipt
    replayed: bool


class AdmissionConflict(TypedDict):
    """DS-10 §5.3 conflict (e.g. ``ADM_GROUP_ALREADY_ADMITTED``); no write."""
    code: str
    group_id: Id


AdmissionOutcome = Union[AdmissionResult, AdmissionConflict]


# ---------------------------------------------------------------------------
# Group-level outcomes (DS-10 §5.3 fault table; RP02 R02-09C)


ENVELOPE_GROUP_CODES = ("GROUP_IDENTITY_MISMATCH",)  # DS-09 §7.2: a re-keyed group rejects the revision


def proposal_outcome(envelope_code: str | None, groups: Mapping[str, list]) -> dict:
    """Classify one validated response from its envelope code and each group's codes.

    An envelope code (``RESP_``/``REQ_``/``REC_``/``AUTH_``, or the envelope-scope
    ``GROUP_IDENTITY_MISMATCH``) decides the whole response and stores no proposal. Any other
    ``GROUP_`` code never rejects the envelope. A group with a ``blocked`` (or ``conflict``
    or ``rejected``) group code is blocked on its own; ``warning`` codes are advisory. A proposal is stored
    when at least one group is valid; if every group is blocked, the result is ``held/NO_REVIEWABLE_GROUP``.
    """
    from prims.core.errors import CODES  # local: errors imports nothing from here

    if envelope_code is not None:
        if envelope_code not in CODES or (envelope_code.startswith("GROUP_")
                                          and envelope_code not in ENVELOPE_GROUP_CODES):
            raise ValueError("not an envelope code")
        return {"outcome": CODES[envelope_code].outcome, "code": envelope_code, "proposal_stored": False,
                "groups": {}}
    states = {}
    for group_id, codes in groups.items():
        if any(not c.startswith("GROUP_") or c not in CODES or c in ENVELOPE_GROUP_CODES for c in codes):
            raise ValueError("group results carry only registered group-scope GROUP_ codes")
        blocking = [c for c in codes if CODES[c].outcome in ("blocked", "conflict", "rejected")]
        states[group_id] = "blocked" if blocking else "valid"
    if not states:
        raise ValueError("a response without groups is an envelope fault")
    if all(v == "blocked" for v in states.values()):
        return {"outcome": "held", "code": "NO_REVIEWABLE_GROUP", "proposal_stored": False, "groups": states}
    return {"outcome": "ok", "code": None, "proposal_stored": True, "groups": states}


# ---------------------------------------------------------------------------
# Candidate page (DS-09 §5.4; RP02 R02-09D)


class CandidateItem(TypedDict):
    object_id: Id
    revision: int                 # the exact current revision read in the candidate snapshot
    type: str
    label: str
    aliases: list
    match_class: Literal["identifier", "exact_alias", "scoped_context", "substring"]
    matched_field: Literal["identifier", "alias", "label"]
    matched_value: str            # the stored value that matched (never the mention echoed back)
    ambiguity_flags: list


class CandidateCoverage(TypedDict):
    scope: Id
    searched_fields: list
    searched_modes: list
    complete_within_scope: bool
    truncated: bool
    unsupported_modes: list


class CandidatePage(TypedDict):
    schema: Literal["prims.candidate_page/1"]
    query_id: str
    items: list                   # [CandidateItem]
    coverage: CandidateCoverage
    page: dict                    # {"next_cursor": None}: paging is deferred (R-13), truncation is declared


CANDIDATE_ITEM_KEYS = tuple(CandidateItem.__annotations__)
CANDIDATE_COVERAGE_KEYS = tuple(CandidateCoverage.__annotations__)


def candidate_page(result: Mapping[str, Any], *, query_id: str) -> CandidatePage:
    """Normalize a ``find_candidates`` result to the DS-09 page shape (exact keys; nothing invented)."""
    items = [{k: item[k] for k in CANDIDATE_ITEM_KEYS} for item in result["items"]]
    coverage = {k: result["coverage"][k] for k in CANDIDATE_COVERAGE_KEYS}
    return {"schema": "prims.candidate_page/1", "query_id": query_id, "items": items, "coverage": coverage,
            "page": {"next_cursor": None}}
