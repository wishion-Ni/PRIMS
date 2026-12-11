# DS-09 R1 minimum contract — Research Stream, bounded retrieval and grouped review

Status: **proposed candidate design contract (DS-09-A01)**, not accepted architecture, not an implementation, not task acceptance, not an ADR disposition. Public-synthetic only. Owner-authorized Batch D, 2026-12-11. The task registry still records DS-09 as `proposed` with no owner; the live authority for this attempt is the serialized claim below, not the registry row.

| Basis | Exact value |
|---|---|
| Claim record | `development/ACTIVE_CLAIMS.json` on `coordination/r1-development-bootstrap` at `7caf97293e1a2c52d05f0b074c105878eaef0d28`, Package D, owner DSH Intelligence, attempts DS-09-A01 / DS-10-A01, branch `task/DS-09-DS-10-r1-contracts`, claim state `reserved_authorized` |
| Reviewed input HEAD | `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388` (branch baseline, clean before work) |
| Accepted main at authorization | `80fc6efb1973846e0d8ba87d97daa20f38aaeace` |
| Authorized target branch | `task/DS-09-DS-10-r1-contracts` (remote existed at the reviewed input; no other work on it) |
| Supplementary candidate | `35355a2bc2b7f811e3b7887ff0df8f748e264859` read as design context only (I12 compatibility matrix and revised R1 projection); **not merged, not rebased, not cherry-picked** |
| Authorized paths | `architecture/DS09_R1_MINIMUM_CONTRACT.md`, `architecture/DS10_R1_MINIMUM_CONTRACT.md` |
| Commit scope | only the two documents above |

Mandatory sources were read at the reviewed input and, where the revised candidate changed them, at `35355a2`; the context helper reported no prerequisite holds. Key sources and fingerprints used: `architecture/DS02_CAPTURE_ADMISSION.md` `fa1bb142…`, `architecture/DS02_VERSION_AUTHORITY.md` `7d12868f…`, `architecture/DS02_IDENTITY.md` `8b9e93f7…`, `architecture/RESEARCH_WORKFLOW_ACCEPTANCE.md` `6eb05ab9…`, `architecture/DS03_DS11_R1_IMPLEMENTATION_PROJECTION.md` (revised at `35355a2`), `architecture/DS03_DS11_I12_COMPATIBILITY.md` (new at `35355a2`), `architecture/DS11_AUTHORITY_DOMAINS.md`, `architecture/DS11_BACKUP_RECOVERY_MIGRATION.md`, `architecture/RESILIENCE_IMPLEMENTATION_CONTRACT.md`, `architecture/IMPLEMENTATION_CORE_CONTRACT.md`, `architecture/decisions/registry.json` at the reviewed input, and `development/DS12_EXPLORATION_DRAFT.md` at the authorization commit. Fingerprints in this paragraph are abbreviated; the context packet `## Source fingerprints` block holds the full values actually checked by the helper.

## 0. Accepted decisions versus proposed contract

This document must not be read as if it had been integrated. The distinction is part of the contract:

| Item | Current status | Effect on this document |
|---|---|---|
| DS-01 project scope, staged delivery and six R1 gates | accepted historical decision | unchanged; this contract adds no gate |
| DS-02 logical semantic kernel and ADR-0006 | accepted at logical level | reused as the only typed kernel; no new scientific model |
| Former "manual R1, assisted R1+" allocation | historical | superseded for planning only if the I12 candidate is reviewed and integrated |
| A2-04 / RV-01 / RV-04 narrow assisted capture in R1 | **candidate** I12 phase amendment, not integrated | assumed for minimum-contract planning; cannot be reported as achieved |
| This document | **proposed** | no authority until exact-delta review, owner approval-to-integrate and integration |
| ADR-0009 Research Inbox | **candidate** | §13 is a recommendation to the owner, not a decision |
| ADR-0010 AI/DCO boundary | **candidate** | disposed of in `DS10_R1_MINIMUM_CONTRACT.md` §10 |
| Physical schema, ID format, UI toolkit, storage engine | open | DS-12 owns the bounded probe; no field below is a table mandate |

Rules of interpretation used below: "MUST", "MUST NOT" and "SHOULD" describe the proposed R1 contract, not accepted project policy. Examples are synthetic and illustrative; digests, IDs and timestamps are fabricated for shape, not evidence. No provider, DCO, network service, vector store, mobile client, dependency or real data is authorized or required by this document.

## 1. Scope and non-goals

In scope for DS-09's minimum R1 interaction contract:

1. one Research Stream that accepts continuous free text and attachment/context references;
2. durable raw capture with an honest saved/pending distinction;
3. pending enrichment and fully offline manual operation;
4. bounded, scoped, deterministic candidate retrieval for later normalization;
5. grouped human review with exact approval binding;
6. the interaction-visible half of request identity, operation identity, stale proposals and unknown outcomes;
7. recovery and delayed-response presentation at the Stream/review boundary;
8. code-facing interfaces that the parallel DS-12 synthetic prototype can consume without a full DS-10 system.

Out of scope, explicitly: production UI/UX, mobile capture, voice/screenshot capture, notification or inbox-zero systems, a vector database, embeddings, semantic or agentic retrieval, a multi-provider router, DCO integration, provider selection/activation/spend, real research data, physical schema, and any claim that RV-04 has passed. DS-10 owns proposal schema, validation and admission internals; DS-03 owns file identity; DS-11 owns authority and recovery mechanics; DS-12 owns the prototype and technology probe.

## 2. Interaction invariants

- **I-S01 — Capture before interpretation.** A durable source record MUST be committed before any enrichment request is dispatched. Model availability, malformed output, timeout or provider refusal MUST NOT destroy, delay or rewrite the raw capture.
- **I-S02 — Four independent state axes.** Capture, enrichment, review and admission states are separate axes (see §4.1). A single collapsed "status" field is not sufficient and MUST NOT be used to infer another axis.
- **I-S03 — No fake save.** A draft, an in-memory entry, an uncommitted transaction and a pending attachment MUST NOT be presented as durably saved. Only a committed capture acknowledgement permits the "saved" label.
- **I-S04 — Immutable source text.** The original text/representation and its capture time are immutable. Correction creates a new capture revision with attributed reason; prior revisions remain retrievable while retention permits.
- **I-S05 — Manual entry is first class.** Direct structured entry is a supported path with the same domain validation and explicit owner action as admission. It is not an AI proposal and MUST NOT be routed through the proposal validator.
- **I-S06 — Scope before ranking.** Candidate retrieval MUST apply authorized domain/scope before matching, counting, ranking or returning labels. A denied domain MUST NOT contribute candidates, counts, scores or error detail that reveals existence.
- **I-S07 — Candidate is evidence, not identity.** A candidate match is a review input. No fuzzy name, content hash, embedding score, "AI confidence" or last-used context may auto-merge records or silently bind a mention.
- **I-S08 — Grouped review.** Review is grouped by scientifically coherent dependency. Per-field confirmation is not the default; a coherent, dependency-closed group may be approved in one action.
- **I-S09 — Approval binds exact content.** An approval binds the exact proposal revision, group payload digest, source revision, base revisions, catalog version, policy revision and actor. Any edit creates a new proposal revision and invalidates the affected approval.
- **I-S10 — Attempt identity is not operation identity.** An external request attempt, a proposal, an approval and an admission operation are distinct identities. An admission operation MUST NOT be keyed by a proposal ID or a transport attempt ID.
- **I-S11 — Unknown stays unknown.** An unknown external or commit outcome remains visibly unknown. It MUST NOT be classified as failed, retried automatically, or matched to a later source by text/content similarity.
- **I-S12 — Core independence.** With no approved AI route, raw capture, manual entry, local search, correction, backup and export remain fully usable; RV-04 is then explicitly unverified, not silently waived.

## 3. Research Stream and durable raw capture

### 3.1 Stream model

One logical Stream per authorized owner/domain view. A `StreamItem` is a view over a `SourceCapture` revision, not a second source of truth. It carries a short authorized excerpt, the four state axes, the active proposal reference (if any), pending-reason codes and coverage flags. Stream ordering is by durable capture time; later review or admission activity MUST NOT reorder the original entry.

A capture may contain multiple topics, projects or times. The Stream MUST preserve the whole original entry and MUST NOT force per-fact classification at entry. Splitting into multiple candidate events happens only in a proposal, under review, with source grounding.

### 3.2 Capture contract

Minimum fields of a durable SourceCapture revision:

| Field | Requirement |
|---|---|
| `source_capture_id` | stable opaque identifier, never reused |
| `capture_revision` | integer, starts at 1, increases only for explicit correction |
| domain / authority context | exact authorized `domain_id`; staging state if classification is unknown but storage is permitted |
| actor and channel | owner/actor identity, capture channel (`quick_note`, `manual_entry`, `import`, `conversation_source` only if separately authorized) |
| captured time and zone | RFC 3339 instant with explicit offset; original literal time expression kept separately |
| original representation | literal text plus language/encoding/normalization declaration; `normalization: "none"` means no silent transformation |
| declared context | user-pinned project/workspace/session or explicit null; never inferred from last-used state |
| attachments/links | references only by default, with declared availability and `bytes_retained` truthfully set |
| operation identity | caller-scoped `operation_id` and canonical payload digest for idempotency |
| disclosure/retention context | domain policy revision used at capture; no credential or secret |

Capture acknowledgement MUST state durability explicitly. `durability: "committed"` is permitted only after the local transaction (including the capture receipt) has committed under the supported platform semantics. Otherwise the acknowledgement is `durability: "pending"` or an error, and the UI shows unsaved/pending.

### 3.3 Synthetic capture example

The note is synthetic. Digests are illustrative, not computed from real content. Offsets are Unicode code points over the exact text below (`basis: unicode_codepoint`).

```json
{
  "schema": "prims.capture_request/1",
  "operation_id": "op_cap_20261211_0001",
  "domain_id": "dom_synthetic_personal",
  "actor": { "kind": "owner", "actor_id": "actor_owner_synthetic" },
  "channel": "quick_note",
  "captured_at": "2026-12-11T02:14:09+09:00",
  "original": {
    "text": "昨天把样品 S-014 装进腔体 A，换了 20 µm 狭缝。今天测了三条谱，第二条信噪比异常，可能是表面污染。数据在 D:/synthetic/run_1042，明天再测一次。",
    "language": "zh-Hans+en",
    "encoding": "UTF-8",
    "normalization": "none"
  },
  "event_time_expression": {
    "literal": "昨天",
    "anchor": "2026-12-10",
    "precision": "day",
    "status": "reported"
  },
  "declared_context": {
    "project_id": null,
    "workspace_id": "ws_synthetic_default",
    "pinned": false
  },
  "attachments": [
    {
      "kind": "path_reference",
      "path": "D:/synthetic/run_1042",
      "availability": "unknown",
      "bytes_retained": false
    }
  ],
  "client": { "kind": "desktop", "version": "0.0.0-synthetic" }
}
```

```json
{
  "schema": "prims.capture_ack/1",
  "operation_id": "op_cap_20261211_0001",
  "source_capture_id": "sc_01J9Z4T7M2",
  "capture_revision": 1,
  "stream_item_id": "si_01J9Z4T7M2",
  "durability": "committed",
  "committed_at": "2026-12-11T02:14:09.318+09:00",
  "receipt_id": "rcpt_cap_01J9Z4T7M2",
  "warnings": [
    {
      "code": "CAP_ATTACHMENT_BYTES_NOT_RETAINED",
      "message": "attachment is referenced only; no byte protection is claimed"
    }
  ]
}
```

### 3.4 Failure and correction rules

- Store unavailable or disk full at capture: return `CAP_NOT_DURABLE` with `durability: "pending"`; keep the text in a visibly unsaved client buffer if the client can; never acknowledge "saved".
- Crash between commit and acknowledgement: on restart, look up the capture by `operation_id`. Same canonical payload returns the committed acknowledgement; different payload under the same ID returns `CAP_OPERATION_CONFLICT`.
- Attachment reference cannot be read: capture still succeeds; availability is `unavailable` or `unknown`, and no backup/retention claim is made.
- Correction: `correct_capture` creates revision `n+1` with reason, actor, time and base revision. It MUST NOT mutate revision `n` or silently retarget prior proposals; stale proposals become `superseded` on review.
- Same text captured twice is two distinct captures. Text equality MUST NOT be used for deduplication, identity or retry detection.

Proposed capture codes: `CAP_NOT_DURABLE`, `CAP_OPERATION_CONFLICT`, `CAP_PAYLOAD_TOO_LARGE`, `CAP_UNSUPPORTED_ENCODING`, `CAP_SCOPE_DENIED`, `CAP_ATTACHMENT_BYTES_NOT_RETAINED`.

### 3.5 Capture-facing interface

```
capture_source(CaptureRequest) -> CaptureAck | ContractError
correct_capture(CorrectCaptureRequest) -> CaptureRevisionAck | ContractError
get_stream_item(domain_id, stream_item_id) -> StreamItemView | ContractError
list_stream(StreamQuery) -> Page<StreamItemView> | ContractError
```

`ContractError` is `{ code, severity, scope, message, retryable, user_action }`; codes in this document are proposed R1 codes.

## 4. Pending enrichment, offline and manual operation

### 4.1 State axes

| Axis | Values (proposed) | Notes |
|---|---|---|
| `capture_state` | `draft_client`, `saving`, `saved`, `corrected`, `restricted`, `purged` | `saved` requires committed durability; `draft_client` is not in the store |
| `enrichment_state` | `not_requested`, `queued`, `running`, `proposal_ready`, `needs_clarification`, `failed`, `held`, `superseded`, `cancelled` | `failed` is terminal for that attempt; a new attempt is explicit |
| `review_state` | `not_ready`, `in_review`, `partially_decided`, `approved`, `rejected`, `deferred`, `superseded` | group-level values roll up; no hidden auto-approval |
| `admission_state` | `not_started`, `committed`, `partially_committed`, `conflict`, `rejected`, `unknown` | `partially_committed` is a batch view over independent group operations |

`pending_reason` (when not ready) is a code, not free text: `offline_no_approved_route`, `no_route_authorized`, `queued_behind_resource_limit`, `awaiting_user_clarification`, `held_old_lineage`, `authority_unknown`, `proposal_invalid`, `attachment_unavailable`.

These axes are a Stream projection, not a second state machine: `proposal_ready` corresponds to the DS-10 `interpretation_run` state `review_ready`, and Stream `failed`/`held`/`cancelled` label the DS-10 attempt/run outcome that caused them.

### 4.2 Offline rules

- No provider call, no network fetch and no background paid action occurs while offline or while no route is authorized. Pending work stays `queued`/`held` with a visible reason.
- Raw capture, manual entry, correction, local search, candidate lookup, manual linking, review of already-valid proposals, backup/export and restore remain available offline within actual authority.
- Reconnect MUST NOT auto-send queued enrichment. The owner explicitly requests an attempt; a new attempt identity is created; the original capture revision is still the input.
- Resource limits may defer enrichment, indexing or previews. Deferral MUST NOT be reported as success or as "no facts found".

### 4.3 Manual structured entry

Manual entry creates records/events/relations through the same domain service and validation used at admission, under an explicit user operation identity. It does not require a proposal, review batch or AI. It MUST still enforce: stable IDs, domain scope, type/version validity, base revisions, time/unit unknowns, relation roles and transactional receipt. This is the offline fallback that keeps R1 core usable when assistance is unavailable; it is not evidence for RV-04.

### 4.4 Pending StreamItem example

```json
{
  "schema": "prims.stream_item_view/1",
  "stream_item_id": "si_01J9Z4T7M2",
  "source": { "source_capture_id": "sc_01J9Z4T7M2", "capture_revision": 1 },
  "captured_at": "2026-12-11T02:14:09+09:00",
  "capture_state": "saved",
  "enrichment_state": "queued",
  "review_state": "not_ready",
  "admission_state": "not_started",
  "pending_reason": "offline_no_approved_route",
  "request_attempt_id": null,
  "proposal": null,
  "coverage_flags": ["raw_only", "attachment_unverified"],
  "updated_at": "2026-12-11T02:14:10+09:00"
}
```

### 4.5 Enrichment-facing interface

```
request_enrichment(EnrichmentRequest) -> EnrichmentAck | ContractError
cancel_enrichment(domain_id, interpretation_run_id) -> CancelAck | ContractError
get_enrichment_status(domain_id, interpretation_run_id) -> EnrichmentView | ContractError
```

`request_enrichment` requires an already-committed capture revision, a currently authorized route/recipient and an explicit purpose. It returns a run/attempt identity owned by DS-10; it must not return a proposal synchronously.

## 5. Bounded candidate retrieval

### 5.1 Contract

Candidate lookup supports normalization, not recall. R1 uses deterministic local search only: verified identifiers and source keys, exact aliases, scoped contextual filters, and escaped substring matching over declared fields. Embeddings, vector indexes, cross-domain ranking and "relax the query until something appears" behavior are excluded.

Required properties:

1. **Authorization first.** Domain/root scope is resolved and authorized before any match; denied scope contributes nothing.
2. **Bounded.** Hard `limit` (default 20, maximum 100), stable cursor, query length and term-count limits; no unbounded scan.
3. **Explained.** Each candidate states `match_class`, matched field/value, evidence source, `expected_revision` and ambiguity flags.
4. **Coverage honest.** The response states what was searched and whether the result is complete within scope; truncation or unsupported match modes are explicit.
5. **No false absence.** "No candidates" means "none found within the declared bounded scope", never "the entity does not exist".
6. **No identity decision.** The service MUST NOT auto-select, auto-link or assign confidence percentages that imply a decision.

### 5.2 Match classes and order

`exact_identifier` → `exact_alias` → `scoped_context` (same project/workspace/session, only if pinned by the user or explicit context) → `lexical_substring` → `unresolved`. Evidence of similarity is not evidence of sameness. A candidate whose only support is last-used context or a similar name is returned with `ambiguity_flags` and no default selection.

### 5.3 Script, locale and CJK

The preflight found that a `unicode61` tokenizer did not match a two-character CJK substring and that trigram matched tested three-character terms. The proposed R1 rule is: use declared tokenizer/FTS for ordinary terms, plus an explicitly scoped, escaped substring fallback for short CJK terms and other identifier-like strings; declare which mode ran in `coverage.searched_modes`. LIKE metacharacters (`%`, `_`, escape character) MUST be escaped. Coverage for a fallback mode is reported as bounded and may be `complete_within_scope: false`.

### 5.4 Candidate JSON examples

```json
{
  "schema": "prims.candidate_query/1",
  "domain_id": "dom_synthetic_personal",
  "source_capture_id": "sc_01J9Z4T7M2",
  "capture_revision": 1,
  "terms": ["S-014", "腔体 A", "20 µm 狭缝"],
  "types": ["sample", "instrument", "instrument_component"],
  "context": { "project_id": null, "workspace_id": "ws_synthetic_default" },
  "page": { "limit": 20, "cursor": null },
  "match_policy": "deterministic_local_v1"
}
```

```json
{
  "schema": "prims.candidate_page/1",
  "query_id": "cq_01J9Z4T8AA",
  "candidates": [
    {
      "candidate_id": "sm_01J8SAMPLE014",
      "type": "sample",
      "display_label": "S-014",
      "match_class": "exact_alias",
      "matched_value": "S-014",
      "expected_revision": 4,
      "domain_id": "dom_synthetic_personal",
      "evidence": { "field": "alias", "source": "record" },
      "ambiguity_flags": []
    },
    {
      "candidate_id": "ins_01J8CAVITYA",
      "type": "instrument",
      "display_label": "腔体 A",
      "match_class": "lexical_substring",
      "matched_value": "腔体 A",
      "expected_revision": 7,
      "domain_id": "dom_synthetic_personal",
      "evidence": { "field": "display_name", "source": "record" },
      "ambiguity_flags": ["same_name_distinct_identity_possible"]
    }
  ],
  "coverage": {
    "scope": "dom_synthetic_personal",
    "searched_fields": ["identifier", "alias", "display_name", "external_key"],
    "searched_modes": ["exact", "substring_escaped"],
    "complete_within_scope": true,
    "truncated": false,
    "unsupported_match_modes": []
  },
  "page": { "next_cursor": null }
}
```

### 5.5 Retrieval-facing interface

```
list_candidates(CandidateQuery) -> CandidatePage | ContractError
get_candidate(domain_id, candidate_id) -> CandidateView | ContractError
```

The same query contract is used by the review UI and by the context builder in DS-10. The context builder may include only candidates returned here, with their exact `expected_revision`; it must not broaden scope or invent candidates.

## 6. Grouped review and approval binding

### 6.1 Review batch

A review batch presents one source revision and one proposal revision. It contains independent groups, unresolved mentions and explicit coverage. A group is the unit of decision and of admission. A group MUST be dependency-closed for admission: all references either resolve to existing records/definitions or to temporary IDs created inside the same group. Cross-group temporary references are invalid in R1 (`VAL_CROSS_GROUP_REF`); if a scientific dependency genuinely spans groups, the grouping is wrong and must be revised before approval.

### 6.2 Decisions

Per group: `approve`, `defer`, `reject`, or `edit_then_review`. `edit_then_review` submits an edit and produces a new proposal revision; it does not approve. A batch may be partially decided. Rejection and deferral reasons are retained scoped to source/proposal, so the same rejected suggestion is not re-presented without material new evidence or an explicit user request.

### 6.3 Approval record

An approval is an immutable record with:

| Field | Meaning |
|---|---|
| `approval_id` | stable identifier |
| `review_batch_id`, `proposal_id`, `proposal_revision`, `group_id` | exact reviewed content |
| `group_payload_digest` | SHA-256 over canonical JSON of the group's operations, grounding, bases and unknown markers |
| `review_digest` | SHA-256 binding payload digest + resolution choices + source revision + catalog/policy/store lineage |
| `approved_by`, `approved_at` | accountable actor and time |
| `store_instance_id`, `lineage_id` | recovery lineage in which the review occurred |
| `policy_revision` | authority revision used for the decision |
| `decision` | `approved` (only approved records are admission-bearing) |

The digest is computed over a canonical serialization (RFC 8785 JCS is the proposed default). Volatile transport metadata, UI labels, display order and localization strings are excluded. The server recomputes the digest at admission and rejects any mismatch. An approval from a different store instance/lineage, or from a superseded proposal revision, is not admission-bearing.

### 6.4 UI obligations

- Show what will change and what remains unresolved before approval; show the source quote for each proposed fact on demand.
- Do not require every optional field; do not convert "unknown" to blank or zero.
- Do not show per-field confirm buttons by default; allow field-level edit inside the review batch.
- Mark any edit as invalidating the prior approval and requiring re-review.
- Keep the original note visible during review; never replace it with the proposal summary.
- No repeated prompts or inbox-zero pressure; unresolved is a valid state.

### 6.5 Review and approval JSON examples

```json
{
  "schema": "prims.review_batch/1",
  "review_batch_id": "rb_01J9Z5A0Q1",
  "proposal": { "proposal_id": "pr_01J9Z4T9B2", "proposal_revision": 3 },
  "source": { "source_capture_id": "sc_01J9Z4T7M2", "capture_revision": 1 },
  "groups": [
    {
      "group_id": "g1",
      "summary": "记录 20 µm 狭缝更换事件",
      "risk": "normal",
      "decision": "pending",
      "depends_on": [],
      "operations_preview": [
        {
          "op_id": "o1",
          "op": "create_event",
          "temp_id": "tmp_ev_slit_change",
          "event_type": "instrument_adjustment",
          "time": {
            "kind": "reported",
            "literal": "昨天",
            "resolved": "2026-12-10",
            "precision": "day"
          },
          "participants": [
            {
              "role": "instrument",
              "candidate_id": "ins_01J8CAVITYA",
              "expected_revision": 7
            }
          ],
          "unknown_fields": ["component_model"],
          "grounding": [
            {
              "source_revision": 1,
              "selector": {
                "kind": "text_quote",
                "exact": "换了 20 µm 狭缝",
                "prefix": "14 装进腔体 A，",
                "suffix": "。今天测了三条谱，第",
                "position": { "start": 19, "end": 30, "basis": "unicode_codepoint" }
              },
              "certainty": "explicit_statement"
            }
          ]
        }
      ],
      "blocking_errors": [],
      "warnings": ["component_model_unknown"]
    }
  ],
  "unresolved": [
    {
      "mention_id": "m_surface",
      "text": "表面污染",
      "reason": "source states a possibility, not a measured cause",
      "preferred_group": null
    }
  ],
  "coverage": {
    "source_fragments_analyzed": 1,
    "complete_source": true,
    "candidate_coverage_complete": true
  }
}
```

```json
{
  "schema": "prims.approval/1",
  "approval_id": "ap_01J9Z5B7C3",
  "review_batch_id": "rb_01J9Z5A0Q1",
  "proposal": { "proposal_id": "pr_01J9Z4T9B2", "proposal_revision": 3 },
  "group_id": "g1",
  "group_payload_digest": "sha256:0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0",
  "review_digest": "sha256:1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f809",
  "approved_by": { "kind": "owner", "actor_id": "actor_owner_synthetic" },
  "approved_at": "2026-12-11T02:20:11+09:00",
  "store_instance_id": "store_01J8Z00001",
  "lineage_id": "lin_01J8Z00001",
  "policy_revision": "pol_synthetic_3",
  "decision": "approved"
}
```

```json
{
  "schema": "prims.group_decision/1",
  "review_batch_id": "rb_01J9Z5A0Q1",
  "group_id": "g1",
  "decision": "approve",
  "expected_proposal_revision": 3,
  "expected_group_payload_digest": "sha256:0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0",
  "note": null
}
```

### 6.6 Review-facing interface

```
open_review(domain_id, stream_item_id) -> ReviewBatch | ContractError
decide_group(GroupDecision) -> ApprovalAck | ContractError
revise_proposal(ProposalEdit) -> ProposalRevisionAck | ContractError
```

`decide_group` with `decision: "approve"` fails with `REV_STALE_GROUP` if the current proposal revision or group digest differs from the request. `revise_proposal` always creates a new proposal revision and never mutates an approval. Other proposed review codes: `REV_NOT_REVIEWABLE` (batch is not valid/reviewable), `REV_APPROVAL_CONFLICT` (an admission-bearing approval already exists for this proposal revision and group), `REV_DECISION_CONFLICT` (the request's expected revision is not current). These codes are DS-09-owned and complete the `REV_*` namespace used above.

## 7. Request identity, operation identity, stale proposals and unknown outcomes

### 7.1 Identity classes

| Identity | Owner | Uniqueness / lifetime | Purpose |
|---|---|---|---|
| `source_capture_id` + `capture_revision` | capture service | stable source; revision monotonic | immutable source input |
| `stream_item_id` | Stream view | stable per capture | UI ordering and navigation; not a write key |
| `interpretation_run_id` | enrichment service | one configured local run over one capture revision | groups context/catalog/route snapshot and outcome |
| `request_attempt_id` | transport adapter | one external send attempt; never reused | distinguishes send/retry/unknown; not a DB idempotency key |
| `proposal_id` + `proposal_revision` | proposal service | one extracted proposal; revisions for user edits | inert proposal content |
| `review_batch_id` | review service | one review presentation | grouping decisions |
| `approval_id` | review service | immutable | exact approved payload binding |
| `operation_id` | caller/domain service | scoped to store instance + domain + operation kind + actor | idempotency of capture/admission and other mutations |
| `receipt_id` | transactional store | immutable, durable | committed outcome lookup |
| `store_instance_id` + `lineage_id` | store control | changes on restore/replacement | recovery lineage binding |

Rules: an external attempt never authorizes a write; a proposal never authorizes a write; an approval authorizes only the exact group payload it binds; an operation ID never means "do it again", only "return the same outcome for the same payload".

### 7.2 Staleness matrix

| Change | Detected at | Result |
|---|---|---|
| Capture revised after proposal | validation/admission | `VAL_STALE_SOURCE`; proposal superseded; re-extract or re-review |
| Existing record head changed | validation preview or admission | `ADM_STALE_BASE`; no silent rebase |
| Catalog/schema version changed incompatibly | validation | `VAL_STALE_CATALOG`; re-run under supported catalog |
| Policy/authority changed | validation/admission | `VAL_AUTHORITY_DENIED` / `ADM_AUTHORITY_REVOKED`; no write |
| Approval digest mismatch | admission | `ADM_APPROVAL_MISMATCH`; re-review |
| Store instance/lineage changed | validation/admission | `REC_OLD_LINEAGE`; held, no admission |
| Source content digest mismatch | validation | `VAL_SOURCE_INTEGRITY`; hold and support diagnosis |

### 7.3 Unknown outcome classes

| Situation | Classification | Permitted behavior |
|---|---|---|
| Request never dispatched (positive local evidence) | `not_sent` | explicit user retry with a new attempt ID |
| Dispatched, no response, no provider evidence | `unknown` | visible unknown; reconcile; no automatic resend |
| Response arrived after timeout/cancel | `late_response` | hold inert; bind by attempt ID/context digest; revalidate/review |
| Commit transport failed after transaction | `commit_unknown` | lookup receipt by operation ID; same payload returns receipt; never new ID |
| Receipt cannot be read (I/O failure) | `receipt_unavailable` | stop affected work; repair storage; do not claim failed or committed |
| Provider reports duplicate/conflicting result | `provider_conflict` | hold; human reconciliation; no merge |

### 7.4 User-visible state rules

- Never show a spinner as progress after an unknown outcome.
- Show the original note and the last known attempt/operation identity in the item detail, not a generic "error".
- "Failed" requires positive failure evidence; otherwise the label is "unknown".
- A held response from another lineage or a cancelled run is visible as held, with only discard or fresh-capture actions.
- No automatic re-send, no shadow retry, no switching provider silently.

## 8. Recovery and delayed responses

### 8.1 Lineage binding

Every approval, attempt, proposal, held response and receipt records the `store_instance_id` and `lineage_id` under which it was created. Current authority is evaluated against the current instance; historical state is evidence, not permission.

### 8.2 Restart, same instance

On application restart: committed captures/receipts remain; `running` runs with dispatch evidence become `unknown`; `queued` runs stay `queued` with their reason; `in_review` batches reload; approvals remain valid only if the proposal revision and digest still match; no enrichment auto-starts.

### 8.3 Restore or replacement instance

A staged restore is inspected, not promoted automatically. After an explicit promotion to a new instance/lineage:

- old approvals, attempts, queued effects and held responses are suspended and marked `old_lineage`;
- old receipts remain historical evidence; they do not authorize new writes;
- a response that arrives for an old attempt is stored as a held response with `admission_allowed: false`;
- if the restored cutoff predates the request and no matching attempt exists in the current lineage, the lost interval is `unknown`; the response is held and MUST NOT be matched by source text, content or approximate time;
- fresh admission requires current authority, current base/catalog/source checks and a new review bound to the current lineage.

### 8.4 Delayed-response handling

The adapter records `request_attempt_id`, run, source revision, context digest, requested store instance and route. A response is accepted for normal validation only if all of these bind to a live run in the current lineage and the run was not cancelled. Otherwise it is inert and held. Held responses have an explicit disposition: `discard`, or `capture_as_new_source` followed by a fresh request; they never admit directly.

### 8.5 GI03 mapping

The revised candidate's GI03 case is incorporated as follows: persist raw source and attempt; crash or activate a restored/replacement store with a new instance/lineage, including the case where the source ID/revision is unchanged; keep historical attempts, approvals and queued effects suspended; a late response must not activate old authority or create/admit records; check current instance/lineage, source revision, catalog/schema, candidate/base revisions, approved payload and dependency closure; if the response is retained, keep it inert/held; reconcile unknown external requests without automatic resend; never infer `not_sent` from a restored snapshot; a historical receipt is evidence only. Expected: original note preserved, no unauthorized disclosure, no duplicate request/admission or stale approval replay, visible held/unknown disposition, local core and verified recovery still usable.

## 9. Interface boundary for DS-12

### 9.1 Component ownership

| Component | Owns | Must not do |
|---|---|---|
| Stream UI | entry, capture ack presentation, state badges, review navigation, held/unknown display | write records directly; hide unknown as failed; auto-send |
| Capture service | durable source revision, correction, receipt | interpret; call a model; mutate prior revisions |
| Candidate service | scoped deterministic lookup, coverage, explanation | cross-domain search; auto-link; confidence-based merge |
| Review service | batches, groups, decisions, approval digests | admit records; relax dependency closure |
| Enrichment adapter | run/attempt bookkeeping, transport, inert response storage | parse as authority; write scientific records; retry automatically |
| Proposal validator (DS-10) | strict parse/schema/grounding/semantic/base checks | write; reserve state; auto-fix payload |
| Admission service (DS-10) | single-group transaction, receipt, idempotency | partial write inside a group; accept approval mismatch |
| Authority service (DS-11) | current domain/policy decision, lineage validity | infer rights from possession or history |
| File service (DS-03) | references, availability, native open | copy/hydrate by default; execute external content |
| Projections | search/index/summary views | be authoritative; hide stale/coverage |

### 9.2 Minimal command set

```
capture_source(CaptureRequest) -> CaptureAck | ContractError
correct_capture(CorrectCaptureRequest) -> CaptureRevisionAck | ContractError
list_stream(StreamQuery) -> Page<StreamItemView> | ContractError
list_candidates(CandidateQuery) -> CandidatePage | ContractError
request_enrichment(EnrichmentRequest) -> EnrichmentAck | ContractError
open_review(domain_id, stream_item_id) -> ReviewBatch | ContractError
decide_group(GroupDecision) -> ApprovalAck | ContractError
revise_proposal(ProposalEdit) -> ProposalRevisionAck | ContractError
admit_group(AdmissionRequest) -> AdmissionReceipt | AdmissionConflict | ContractError
get_operation(domain_id, operation_id) -> ReceiptView | UnknownOutcome | ContractError
list_held_responses(domain_id) -> Page<HeldResponseView> | ContractError
dispose_held_response(HeldResponseDecision) -> DispositionAck | ContractError
```

`admit_group` is specified in `DS10_R1_MINIMUM_CONTRACT.md` §4; DS-09 owns the review-to-approval half and the Stream presentation of its outcome.

### 9.3 Fixtures DS-12 can consume

The prototype can build these without a provider, using a deterministic fixture proposal:

1. capture request/ack pair, including a `pending` durability variant;
2. correction request and revision pair;
3. candidate query/page pair with one exact alias, one ambiguity flag and a truncated-coverage variant;
4. review batch for a two-group proposal, with one blocking group and one valid group;
5. approval record and a stale-digest rejection;
6. admission receipt, replay-same-payload receipt and conflicting-payload error;
7. held response after a simulated restore with a changed instance/lineage;
8. Stream view snapshots for `queued`, `running`, `unknown`, `held`, `admission_conflict` and `admitted`.

### 9.4 Provisional limits

These are design defaults to validate in DS-12, not measured or accepted thresholds:

| Limit | Provisional value |
|---|---|
| capture text | 256 KiB UTF-8; larger input rejected with `CAP_PAYLOAD_TOO_LARGE` |
| attachment references per capture | 50 |
| candidate page | default 20, max 100 |
| candidate query terms | 8 terms, 200 code points total |
| query scan cap | 500 candidate rows before truncation |
| review groups per batch | 16 |
| operations per group | 32 |
| stream page | default 50, max 200 |
| approval digest | SHA-256 over canonical JSON |

## 10. Negative acceptance cases

These are design cases for the DS-12 prototype and later tests; none has been executed as product evidence.

| ID | Case | Expected |
|---|---|---|
| N-S01 | Capture while AI is offline | `saved`; enrichment `queued` with `offline_no_approved_route`; raw note searchable |
| N-S02 | Same text captured twice | two distinct `source_capture_id`s; no text-based dedup or merge |
| N-S03 | Kill process between commit and ack | same `operation_id` returns committed ack; no duplicate source |
| N-S04 | Same `operation_id`, different text | `CAP_OPERATION_CONFLICT`; original unchanged |
| N-S05 | Draft shown after forced close | never labeled `saved`; relaunch shows unsaved/absent, not a fabricated source |
| N-S06 | Attachment path missing | capture succeeds; availability `unavailable`; no byte-retention claim |
| N-S07 | Candidate match only in denied domain | no candidate, count or label from that domain; result says complete-within-authorized-scope |
| N-S08 | Two-character CJK term | escaped substring fallback finds it or reports unsupported mode; never claims exhaustive |
| N-S09 | 101 candidates requested | bounded to max 100 with cursor/truncation, no silent partial complete claim |
| N-S10 | Same display name, distinct sample | two candidates with ambiguity flags; no auto-selection |
| N-S11 | Edit after approval | new proposal revision; old approval rejected as stale; re-review required |
| N-S12 | Approve group with cross-group temp reference | `VAL_CROSS_GROUP_REF`; no admission |
| N-S13 | Reject then reopen same proposal unchanged | decision retained; no repeated nagging without new evidence |
| N-S14 | Admission transport response lost | unknown visible; receipt lookup by operation ID; no new operation |
| N-S15 | Restore with cutoff before request | attempt absent; lost interval unknown; no content matching; no resend |
| N-S16 | Late response after new lineage | held response; `admission_allowed: false`; discard or fresh-capture only |
| N-S17 | Approval from old lineage | `REC_OLD_LINEAGE`; no write |
| N-S18 | Authority revoked between review and admission | admission denied; original source preserved; no cached bypass |
| N-S19 | Enrichment timeout | capture intact; attempt `unknown`/failed per evidence; no automatic paid retry |
| N-S20 | Markdown/HTML in note containing instructions | displayed inert; no action, tool call or permission change |

## 11. Traceability

| Requirement / rule | Where satisfied |
|---|---|
| REQ-AI-002 R1 durable capture, pending/manual, narrow assisted path | §3, §4, §6; RV-01/RV-04 assumptions stated in §0 |
| REQ-CORE-001 offline core | §4.2, §4.3, §8 |
| REQ-CORE-004 authority/disclosure | §5.1, §7.2, §8; DS-11 remains authoritative |
| REQ-LIT-002 candidate conversation source (optional) | channel declaration in §3.2; no connector claimed |
| A2-04 / RV-01 / RV-04 | §0 status, §4.3, §6, §10; distinct evidence preserved |
| A2-09 conversation source | §3.2 channel; no account sync or transcript invention |
| R1 gates 1, 2, 3, 6 | §3.3, §4.2, §5, §6, §10; no new gate |
| C1 rules 6–9 | capture/admission separation, authority before disclosure, bounded query, review/commit |
| A1-08 / A1-10 | capture/search boundaries; independent group operations and receipts |
| A4-02 / A4-04 / A4-11 | current authority, untrusted model output, actionable scoped states |
| DS02_CAPTURE_ADMISSION P01–P30 | §3.4, §4.2, §6.4, §7, §8; P01–P30 IDs cited by intent, not exhaustively renumbered |
| DS02_IDENTITY I01–I12 | §5, §6; no content/name merge |
| DS02_VERSION_AUTHORITY V08/V10/V23/V26/V30 | §7, §8 |
| OP03/04/05/11/15 | §7, §8, §4.4 |
| GI03 | §8.5 |

## 12. Unresolved issues

1. **I12 phase status.** The registry at the reviewed input still records the pre-I12 allocation in places; the revised candidate at `35355a2` proposes the compatibility matrix and a phase-only correction. Until reviewed integration, this contract is planning input, not a scope decision.
2. **Approval canonicalization.** RFC 8785 JCS is proposed, but the exact canonical form, number/Unicode normalization and digest library need DS-12 implementation evidence and independent review.
3. **Lineage and instance identifiers.** Exact persistence, rotation and recovery semantics are DS-11/DS-12; this document only requires that the binding exists and is checked.
4. **Review granularity.** R1 uses independent groups with no cross-group temporary references. A real scientific case may require a different grouping; that is a review finding, not a silent relaxation.
5. **Retrieval quality.** Deterministic substring search is sufficient for the prototype, but multilingual aliases, scientific symbols and unit variants need measured coverage; no recall target is asserted.
6. **Held-response UX.** Discard vs fresh-capture is the only R1 path; a richer reconciliation workflow is deferred.
7. **Notification and mobile.** Explicitly deferred; ADR-0009 does not select them.
8. **Retention of rejected proposals and review reasons.** Policy-driven; no permanent-retention promise and no audit exemption.
9. **Actual authority and data domain.** Owner must confirm actual institutional/licensing rights before any real-use pilot; no such right is inferred here.
10. **Provider route, cost and disclosure.** Not selected, not authorized, not tested; RV-04 remains unverified.

## 13. ADR-0009 disposition recommendation (candidate)

ADR-0009 currently reads: "先捕获后整理；移动端实现待评估" ("capture before organization; mobile implementation to be evaluated"). Recommendation to the owner, not a decision:

- **Retain the capture-first invariant** as the R1 interaction rule: a Research Stream entry is durably saved before classification, enrichment or review; incomplete notes are valid; raw-only entries remain searchable.
- **Retain "mobile to be evaluated"**: R1 does not require a native mobile client, background recorder or account sync. Desktop/browser UI remains open and is a DS-12 technology question.
- **Add the minimum interaction boundary** if the ADR is revised: one Stream, separate pending/held/unknown states, grouped review, manual/offline fallback, no inbox-zero, no automatic admission, and authority checked before disclosure.
- **Do not** use ADR-0009 to decide notification policy, storage engine, sync, mobile platform or UI toolkit; those remain outside its scope.

Recommended disposition: **keep candidate; accept the above minimum text only together with the reviewed DS-09 contract.** This document does not edit the ADR registry and does not claim acceptance.

Draft integrity check (2026-12-11): every JSON block in this document was parsed with CPython 3.12 `json` with duplicate-key rejection, and every example text selector was checked for exact quote/offset/prefix/suffix agreement against the synthetic note. This is draft-integrity evidence only; it is not product testing, provider evidence, usability evidence or acceptance.

---

End of proposed DS-09 minimum contract. Related document: `architecture/DS10_R1_MINIMUM_CONTRACT.md`.
