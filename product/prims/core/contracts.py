"""Typed I-1 boundary shapes for WP02/WP03 (DS-09 §4.4/§6/§9, DS-10 §3.2/§5/§6.2/§9) — ``wp01-i1/3``.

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

from typing import Literal, TypedDict, Union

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


class ContextSource(TypedDict):
    source_id: Id
    revision: int
    text: str
    text_sha256: Digest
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
    """DS-10 §7: request, actor, requested/current instance, reason, raw hash and size (no fabricated id)."""
    request_id: Id
    held_state: Literal["held_persisted", "held_non_persisted"]
    reason_code: str
    requested_store_instance_id: Id
    current_store_instance_id: Id
    raw_sha256: Digest
    raw_size: int


class HeldDecision(TypedDict):
    operation_id: str
    actor: Id
    domain_id: Id
    request_id: Id
    decision: str         # values are WP02's (DS-09 §8.4); never an automatic resend
    reason: str


class DispositionAck(TypedDict):
    request_id: Id
    decision: str
    receipt: dict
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


class ReviewBatch(TypedDict):
    request_id: Id
    proposal_id: Id
    proposal_revision: int
    groups: list          # [ReviewGroup]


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
