# DS-09 R1 minimum contract — Research Stream, capture identity, review and V1 group lifecycle

Status: **proposed V1 candidate design contract (DS-09-A01)**, not accepted architecture, not an implementation, not task acceptance and not an ADR disposition. Public-synthetic only. Revised from the D-R02 finding set; the Intelligence lane remains at `e10b77564872836d3c60ae0797212bde783985f3`.

| Basis | Exact value |
|---|---|
| Starting contract HEAD | `e10b77564872836d3c60ae0797212bde783985f3` |
| Core reviewed input | `4262fbb04acf0da7c8768c295f2994da189e8fce` (prototype at 123/123 tests) |
| Domain reviewed input | `ac5f559f72284de0795e22d54517e5c6dfccd858` (DS-04/05/07 contracts) |
| IH01 repair | `35355a2bc2b7f811e3b7887ff0df8f748e264859` (compatibility matrix and revised projection) |
| Coordination | `c59e811068694ba61d91e1cb442d040a43986aa8` |
| Claim | `development/ACTIVE_CLAIMS.json` at `7caf97293e1a2c52d05f0b074c105878eaef0d28`, Package D, DS-09-A01 / DS-10-A01, state `reserved_authorized` |
| Authorized paths | `architecture/DS09_R1_MINIMUM_CONTRACT.md`, `architecture/DS10_R1_MINIMUM_CONTRACT.md` only |

The exact authorization claim and the two paths above were rechecked before editing. No other repository file, registry, ADR, branch or system setting was changed. C-F01 is not present in any inspected ref; its dependency is recorded in §12 rather than invented.

## 0. V1 decisions and status

| Item | Status |
|---|---|
| DS-01 scope and six R1 gates | accepted historical; unchanged |
| DS-02 logical kernel / ADR-0006 | accepted at logical level; V1 is a profile, not a replacement |
| Narrow RV-04 in R1 (I12) | candidate; still not integrated |
| This contract | proposed V1 candidate; requires cross-contract review and owner approval |
| ADR-0009 Research Inbox | candidate; §13 is a recommendation only |
| Physical schema / migration | **not frozen here**; DS-12 owns physical schema, store schema version and migration policy |
| Provider, route, cost, real data | not selected, not authorized, not exercised |

V1 decisions carried into this contract:

1. Evolve the small prototype wire envelope; do not implement all richer D-R02 fields.
2. Keep trusted local identities and metadata outside the model-owned payload; model echoes are checks, not authority.
3. Use `create_object` and `add_relation` as the initial AI operations, with catalog-typed semantic profiles, qualified roles and explicit endpoint revision semantics.
4. Domain-specific validation is mandatory. Catalog type mapping, `TimeExpr`, `Qty`, roles and qualifiers must be verified against Domain contracts; arbitrary strings are not a semantic escape hatch.
5. Use `prims.canonical/python-sorted-json/1`, domain-separated SHA-256, decimal-string quantities and no JCS claim.
6. Add durable capture operation identity and idempotency.
7. Bind the complete actually disclosed context, including source content, catalog definitions and authorized candidate snapshot.
8. Separate request, attempt, proposal revision, stable group identity, approval, admission operation and receipt.
9. Use a stable logical group identity with terminal admission across revisions; rejection is historical; reopening is explicit.
10. Fail closed at envelope/global-authority level; allow mixed valid/blocked groups only where independence is proven.
11. Preserve current authorization, atomic admission and authoritative receipts; actors are asserted, not authenticated.
12. Distinguish denied, held-persisted, held-non-persisted, request-consumed, proposal-committed and scientific-admission-committed outcomes.
13. Keep diagnostics separate from authoritative transaction evidence.
14. Do not silently freeze a physical schema or migrate exploration stores.

## 1. Scope and non-goals

In scope: the R1 interaction contract for one Research Stream, durable raw capture with operation identity, pending/offline/manual operation, bounded candidate retrieval, grouped review with a stable group lifecycle, approval binding, recovery-facing states, and the code-facing boundary DS-12 can consume.

Out of scope: production UI, mobile capture, a vector/embedding database, a broad recall engine, agent tools, multi-provider routing, provider activation, DCO integration, real research data, physical schema choice and any claim that RV-04 has passed. DS-10 owns proposal validation and admission; DS-03/11 own file identity, authority and recovery; DS-12 owns the implementation.

## 2. Invariants

- **I-S01 — Capture before interpretation.** A committed source revision exists before enrichment is dispatched. Model failure never destroys or rewrites the raw source.
- **I-S02 — Split state axes.** Capture, transport attempt, response validation, proposal, group, admission and receipt states are separate. No collapsed status is authoritative.
- **I-S03 — No fake save.** A client draft, an uncommitted transaction or an unretained attachment is never labeled durably saved.
- **I-S04 — Immutable source text.** The original literal, language, encoding and captured time are immutable; correction creates a new revision with attribution.
- **I-S05 — Manual entry is first class.** Direct structured entry uses the same domain service and validation as assisted admission but is not routed through a proposal.
- **I-S06 — Trusted local metadata is separate.** Request, attempt, proposal, group, approval, operation, receipt, store/lineage and authority decisions are service-owned. The model sees only the disclosed context and returns only the wire envelope.
- **I-S07 — Context is bound, not reconstructed.** A response is accepted only against the exact request/attempt whose complete disclosed context digest it echoes.
- **I-S08 — Scope before ranking.** Authorized domain scope is applied before candidate matching, counts, labels or ranking. Denied/hidden scope contributes nothing.
- **I-S09 — Candidate is evidence, not identity.** No name, hash, score, context or last-used value auto-merges or silently binds a mention.
- **I-S10 — Stable group identity.** A logical group has an immutable local `group_id` and an immutable model-facing `group_key`; review and approval are revision-scoped, but admission is terminal across all revisions of that `group_id`.
- **I-S11 — Approval binds exact content.** Approval binds proposal revision, stable group, group digest, context digest, source/catalog, base revisions, approver, store instance/lineage and canonical profile. Editing creates a new proposal revision and invalidates the affected approval; it never reopens a group.
- **I-S12 — Request/attempt/operation separation.** A model request, transport attempt, proposal, approval and admission operation are distinct identities. An admission operation is never keyed by a proposal or attempt ID.
- **I-S13 — Unknown stays unknown.** A dispatched transport or commit outcome with no decisive evidence is visible as unknown. It is never automatically resent, classified as failed, or matched to a later source by text/content.
- **I-S14 — Fail closed.** Envelope structure, duplicate group identity, request/source/catalog/instance/lineage mismatch and global authority failures reject or hold the whole response. Only proven-independent group faults may block a group.
- **I-S15 — Diagnostics are not authority.** No diagnostic line proves a commit, and a missing line never proves no write. Receipts and `commit_log` are authoritative.
- **I-S16 — Scope honesty.** Exploration, narrow RV-04 and complete R1 are separate claims. Complete R1 still requires genuine authorized AI, independent backup/restore, supported promotion, open export, upgrade, installation and user approval.

## 3. Research Stream and durable capture

### 3.1 Stream model

One logical Stream per authorized owner/domain view. A `StreamItem` views a `SourceCapture` revision and carries capture state, transport/attempt state, proposal/group status, pending reason and coverage flags. Ordering is by durable capture time; later review/admission must not reorder the original entry. A capture may contain multiple topics and times; the whole original is preserved, and splitting happens only in a reviewed proposal with anchors.

### 3.2 Capture contract

| Field | Requirement |
|---|---|
| `source_id` | Local opaque ID, stable, never reused; `source_capture_id` is an explanatory alias only |
| `revision` | Integer ≥ 1; correction creates a new revision |
| `domain_id` | Exact authorized domain |
| `actor` | Asserted actor string (not authenticated; see §7) |
| `channel` | `quick_note`, `manual_entry`, `import`, `conversation_source` only if separately authorized |
| `captured_at` | RFC 3339 instant with explicit offset; original literal time expression stored separately |
| `original` | Literal text plus language, encoding and `normalization: "none"`; no silent transformation |
| `event_time_expression` | Literal/anchor/precision/status; unknown is explicit |
| `declared_context` | User-pinned project/workspace/session or explicit null; never inferred |
| `attachments` | References only by default; availability and `bytes_retained` truthful |
| `capture_operation_id` | Client-generated operation identity for retry |
| payload digest | Domain-separated canonical digest of the capture request (§3.3) |

### 3.3 Capture operation identity and idempotency

`capture_operation_id` is generated by the client and scoped to `(store_instance_id, lineage_id, domain_id, actor, "capture")`. The capture operation row, source row and durable receipt commit in one transaction.

- Same operation ID + same canonical payload → the same `source_id`/`revision` acknowledgement; no second source.
- Same operation ID + different payload → `CAP_OPERATION_CONFLICT`; no write.
- Different operation ID + identical text → a distinct source record. Text equality is never deduplication, identity or retry detection.
- A correction has its own operation identity and creates a new revision; it never mutates the prior revision.
- A retry after an unknown commit looks up the operation/receipt; it does not blindly repeat.
- `durability: "committed"` is permitted only after the local transaction (including the capture receipt) committed. Otherwise the ack is `pending` or an error.

### 3.4 Capture fixture and acknowledgement

Source text (synthetic, exactly as hashed in DS-10 §3.5):

`昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。`

```json
{
  "capture_operation_id": "capop_syn_001",
  "actor": "actor_owner_synthetic",
  "domain_id": "dom_synthetic_personal",
  "channel": "quick_note",
  "captured_at": "2026-12-11T09:30:00+09:00",
  "original": {
    "encoding": "UTF-8",
    "language": "zh-Hans+en",
    "normalization": "none",
    "text": "昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。"
  }
}
```

```json
{
  "outcome": "committed",
  "capture_operation_id": "capop_syn_001",
  "source_id": "src_syn_001",
  "revision": 1,
  "durability": "committed",
  "payload_digest": "sha256:8d72976cd2fbd4caac1c14f5307f201721b53e50063b6748eec7d2a2be674357",
  "committed_at": "2026-12-11T09:30:00.120+09:00"
}
```

### 3.5 Failure and correction rules

- Store unavailable/disk full: `CAP_NOT_DURABLE`, `durability: "pending"`, text stays in a visibly unsaved client buffer; never label saved.
- Crash between commit and acknowledgement: lookup by `capture_operation_id`; same payload returns the committed ack; different payload conflicts.
- Missing attachment bytes: capture succeeds; availability is `unavailable`/`unknown`; no byte-protection claim.
- Source correction: new revision, reason/actor/time/base revision; stale proposals become superseded on review.
- Source retention/restriction: a source that cannot be lawfully retained is not admitted; no hidden copy.

### 3.6 Capture-facing interface

```
capture_source(CaptureRequest) -> CaptureAck | ContractError
correct_capture(CorrectCaptureRequest) -> CaptureRevisionAck | ContractError
get_stream_item(domain_id, stream_item_id) -> StreamItemView | ContractError
list_stream(StreamQuery) -> Page<StreamItemView> | ContractError
```

Stable capture codes: `CAP_NOT_DURABLE`, `CAP_OPERATION_CONFLICT`, `CAP_PAYLOAD_TOO_LARGE`, `CAP_UNSUPPORTED_ENCODING`, `CAP_SCOPE_DENIED`, `CAP_ATTACHMENT_BYTES_NOT_RETAINED`.

## 4. Pending enrichment, offline operation and request attempts

### 4.1 State axes

| Axis | Values |
|---|---|
| `capture_state` | `draft_client`, `saving`, `saved`, `corrected`, `restricted`, `purged` |
| `attempt_state` | `prepared`, `dispatched`, `response_received`, `not_sent`, `timeout`, `unknown`, `cancelled` |
| `validation_state` | `received`, `valid`, `partially_blocked`, `all_blocked`, `rejected`, `held`, `denied` |
| `proposal_state` | `validated`, `reviewable`, `committed`, `all_blocked`, `superseded` |
| `group_state` | `valid`, `blocked`, `pending_review`, `approved`, `rejected`, `deferred`, `admitted`, `terminal` |
| `admission_state` | `not_started`, `committed`, `replayed`, `conflict`, `rejected`, `unknown` |

`pending_reason` codes: `offline_no_approved_route`, `no_route_authorized`, `queued_resource_limit`, `awaiting_clarification`, `held_old_lineage`, `authority_unknown`, `proposal_invalid`, `attachment_unavailable`.

### 4.2 Offline and manual operation

No provider call, network fetch or background paid action occurs while offline or unauthorized. Raw capture, manual entry, correction, local search, candidate lookup, review of already-valid proposals, backup/export and restore remain usable offline within actual authority. Reconnect never auto-sends queued enrichment; the owner explicitly creates a new request/attempt. Manual structured entry uses the same domain validation and explicit actor action; it does not require a proposal or review batch and is not RV-04 evidence.

### 4.3 Request and attempt dispatch

1. Persist the request metadata and attempt in `prepared` state, including the complete context digest, before external effects.
2. Commit, then mark the attempt `dispatched` durably before handing bytes to the transport.
3. Send; store the raw response digest and attempt outcome separately from the logical proposal.
4. A crash after `dispatched` but before a decisive response leaves the attempt `unknown`, not failed and not safe to resend.
5. A retry after `unknown` is a **new explicit request** with a new `request_id`/`attempt_id`; the old attempt remains visible. No automatic resend, no provider switching, no content-based recovery.

### 4.4 Request/attempt interface

```
request_enrichment(EnrichmentRequest) -> AttemptAck | ContractError
cancel_enrichment(domain_id, attempt_id) -> CancelAck | ContractError
get_attempt(domain_id, attempt_id) -> AttemptView | ContractError
```

Request codes: `REQ_NOT_FOUND_OR_DENIED`, `REQ_NOT_SENDABLE`, `REQ_CONTEXT_STALE`, `REQ_ATTEMPT_UNKNOWN`, `REQ_ALREADY_RESPONDED`.

## 5. Bounded candidate retrieval

### 5.1 Contract

Candidate lookup supports normalization, not recall. V1 uses deterministic local search: exact identifier/alias where available, scoped contextual filters and escaped substring matching over declared fields. Embeddings, vector indexes, cross-domain ranking and query relaxation are excluded. The request's candidate snapshot is the only set the model may reference.

### 5.2 Match classes and order

`identifier` → `exact_alias` → `scoped_context` (only explicit/pinned context) → `substring` → `unresolved`. Similarity is not sameness. The response states `match_class`, matched field/value, evidence, `expected_revision` and ambiguity flags. No confidence percentage is treated as a decision.

### 5.3 Coverage and existence

- Authorize scope before matching/counting/labels.
- Enforce a hard page limit and stable cursor; declare truncation and complete-within-scope.
- "No candidates" means none in the declared bounded scope, never "does not exist".
- A denied or hidden object contributes no ID, label, count, score or differentiated error. The same `GROUP_REF_NOT_IN_CONTEXT` result applies to nonexistent and unauthorized references at validation time.
- Short CJK terms use an escaped substring fallback with declared coverage; LIKE metacharacters are escaped.

### 5.4 Candidate fixture

```json
{
  "schema": "prims.candidate_page/1",
  "query_id": "cq_syn_001",
  "items": [
    {
      "object_id": "ins_syn_spectrometer_a",
      "revision": 7,
      "type": "instrument",
      "label": "光谱仪A",
      "aliases": ["spectrometer A"],
      "match_class": "exact_alias",
      "matched_value": "光谱仪A",
      "ambiguity_flags": []
    },
    {
      "object_id": "sm_syn_ga2o3_film",
      "revision": 4,
      "type": "specimen",
      "label": "氧化镓薄膜",
      "aliases": ["Ga2O3 film"],
      "match_class": "exact_alias",
      "matched_value": "氧化镓薄膜",
      "ambiguity_flags": []
    }
  ],
  "coverage": {
    "scope": "dom_synthetic_personal",
    "searched_fields": ["identifier", "alias", "display_name"],
    "searched_modes": ["exact", "substring_escaped"],
    "complete_within_scope": true,
    "truncated": false,
    "unsupported_modes": []
  },
  "page": { "next_cursor": null }
}
```

### 5.5 Interface and limits

```
list_candidates(CandidateQuery) -> CandidatePage | ContractError
get_candidate(domain_id, candidate_id) -> CandidateView | ContractError
```

Candidate page default 20, maximum 50; candidate snapshot maximum 100; term total maximum 200 code points; scan cap 500. Exact identifier lookup is required where the domain service supports it; substring-only matching must be labeled as such.

## 6. Grouped review and the V1 group lifecycle

### 6.1 Stable logical group identity

A proposal group has two identifiers with different jobs:

| Identifier | Owner | Meaning |
|---|---|---|
| `group_id` | Local service | Immutable logical identity, generated when a structurally valid group first enters a proposal (a blocked group still receives an ID so it can be edited/reopened); stable across every proposal revision |
| `group_key` | Model payload, local-validated | Immutable model-facing label mapped one-to-one to a `group_id`; must not be re-keyed |

The proposal revision contains a group snapshot. A revision may edit the content of an **open** group; it must not add, remove or re-key groups. Adding/removing groups requires a new proposal/request. An admitted group is frozen and terminal.

### 6.2 Revision-scoped review and approval

Review and approval are scoped to `(proposal_id, proposal_revision, group_id, group_digest)`. A new proposal revision invalidates prior approvals for the changed groups. Approval binds the exact context digest, source/catalog and base revisions, not merely the group text. Rejection and deferral are recorded at the revision in which they occurred and are historical.

### 6.3 Terminal admission, rejection and reopening

- `group_admission(group_id)` is terminal `admitted` across every revision of that logical group. It records the proposal revision, admission operation, receipt, approver and commit sequence.
- A second admission operation for an admitted `group_id`, even with a new operation ID, returns `ADM_GROUP_ALREADY_ADMITTED` and performs no write. There is no bypass via a re-key, a new proposal revision or a new operation ID.
- A new proposal/request group whose canonical operations digest (order-sensitive, excluding local IDs, `group_key` and presentation summary) matches an admitted group's stored content digest is a duplicate terminal admission, even if it presents a new `group_id`, `group_key`, proposal or operation ID; reject with `ADM_GROUP_ALREADY_ADMITTED`. A changed payload is a correction/new group and requires separate review, not re-admission. This is exact-content duplicate detection, not full semantic identity resolution; C-F01 and identity review cover broader equivalence.
- Historical rejection rows are retained by `group_id`, proposal revision, actor and reason. Rejection does **not** automatically reopen on edit or revision increment.
- `reopen_group(group_id)` is the only reopening path, and only for a rejected (`not admitted`) group, by an authorized reviewer, creating a fresh review generation with no automatic approval. Deferred groups are not terminal and may be revised or decided without `reopen_group`. An admitted group cannot be reopened; use a deterministic correction/compensating change instead.
- Editing another group after a sibling is admitted leaves the admitted group terminal and cannot re-admit it.
- Re-keying or replacing a `group_id` binding is `GROUP_IDENTITY_MISMATCH`; duplicate `group_key`/`group_id` is an envelope rejection.

### 6.4 Approval record

| Field | Meaning |
|---|---|
| `approval_id` | Local immutable ID |
| `proposal_id`, `proposal_revision` | Exact reviewed proposal revision |
| `group_id`, `group_key` | Stable logical group and model-facing label |
| `group_digest` | Domain-separated digest of the group snapshot and binding |
| `context_digest` | Complete disclosed-context digest |
| `source_id`, `source_revision`, `text_sha256` | Pinned source evidence |
| `catalog_version`, `catalog_digest` | Exact catalog profile used |
| `base` | Existing candidate IDs and expected revisions |
| `approved_by`, `approved_at` | Asserted approver and time |
| `store_instance_id`, `lineage_id` | Recovery lineage |
| `digest_profile` | `prims.canonical/python-sorted-json/1` |
| `status` | `active`, `suspended` only; admission is terminal in `group_admission`, not here |

The approving actor and the requesting actor are separate roles. The admission actor may differ only if it holds current admission authority and the approval remains valid. Admission conservatively rechecks the approver's current review authority and the approval's active status.

### 6.5 Review interface

```
open_review(domain_id, request_id) -> ReviewBatch | ContractError
decide_group(GroupDecision) -> ApprovalAck | ContractError
edit_group(proposal_id, proposal_revision, group_id, new_group) -> RevisionAck | ContractError
reject_group(group_id, proposal_revision, reason) -> DecisionAck | ContractError
reopen_group(group_id, reason) -> ReopenAck | ContractError
```

`decide_group` with `approve` fails `REV_STALE_GROUP` if the current revision/group digest differs. `edit_group` may edit only an open, non-admitted group and must preserve the group set/keys; a new revision never changes `group_admission`. `reopen_group` never admits and never bypasses review.

### 6.6 Required lifecycle test

1. Revision 1 contains `g1`, `g2` and `g3`; approve/admit `g1`; it becomes terminal.
2. Edit `g2` into revision 2; `g1` remains terminal and frozen.
3. Attempt a new admission operation for `g1` → `ADM_GROUP_ALREADY_ADMITTED`; no write.
4. Approve/admit `g2` in revision 2 → independent receipt.
5. Attempt to re-key `g1` in a later revision → `GROUP_IDENTITY_MISMATCH`.
6. Separately, reject `g3`; edit it into a later revision and verify it stays rejected (no automatic reopening); call `reopen_group` and verify a fresh review cycle with the historical rejection retained.
7. Also verify that a new operation ID cannot admit `g1` again and that a new operation ID is accepted for the first admission of `g2`.

## 7. Identity, authority, stale and unknown outcomes

### 7.1 Identity and ownership

| Identity | Generator | Scope / lifetime |
|---|---|---|
| `capture_operation_id` | Client | `(store_instance, lineage, domain, actor, "capture")`; durable idempotency |
| `source_id` + `revision` | Service | Store-wide; stable source, monotonic revision |
| `request_id` | Service | `(store_instance, lineage, domain, requested_by)`; immutable request |
| `attempt_id` | Service | One transport attempt; V1 1:1 with request; state durable |
| `proposal_id` + `proposal_revision` | Service | Assigned after valid envelope; revision increments only on edit |
| `group_id` / `group_key` | Service / model-validated | Stable across proposal revisions; key immutable |
| `approval_id` | Service | Immutable; scope proposal revision/group/context/instance/lineage |
| admission `operation_id` | Client | `(store_instance, lineage, domain, issuer, actor, operation kind)`; idempotency |
| `receipt_id` | Service | Immutable; authoritative; same scope as operation |
| `store_instance_id`, `lineage_id` | Service | Change only on explicit restore/promotion |

No model-owned payload field may assert any of these trusted IDs, approvals, receipts, policies, grants or final record IDs. The model echoes `request_id`, `source` and catalog/domain values only for binding checks.

### 7.2 Staleness matrix

| Change | Scope | Result |
|---|---|---|
| Capture revised after request | envelope | `REQ_CONTEXT_STALE`; response held |
| Source hash mismatch | envelope | `RESP_SOURCE_INTEGRITY`; response rejected |
| Catalog version/digest mismatch | envelope | `REQ_CONTEXT_STALE`; response held |
| Store instance/lineage mismatch | envelope | `REC_OLD_LINEAGE`; held, no parse/admission |
| Existing candidate revision changed | group | `GROUP_STALE_BASE`; group blocked, other groups reviewable |
| Group admitted | terminal | `ADM_GROUP_ALREADY_ADMITTED`; no write |
| Approval digest/revision mismatch | admission | `APPR_STALE` / `APPR_DIGEST_MISMATCH`; re-review |
| Policy/authority changed | envelope/admission | `AUTH_DENIED` / `AUTH_REVOKED`; no write |
| Group re-keyed | envelope | `GROUP_IDENTITY_MISMATCH`; revision rejected |

### 7.3 Outcome vocabulary

| Outcome | Meaning |
|---|---|
| `denied_no_write` | Current authority absent or scope inconsistent; nothing written or disclosed |
| `held_persisted` | A durable hold/history row exists; no proposal or admission |
| `held_non_persisted` | Inspection store cannot write; outcome is visible only; no fabricated held ID |
| `request_consumed` | The attempt is spent; a later response is late, not a retry |
| `proposal_committed` | Inert proposal stored; not scientific admission |
| `admission_committed` | Records/relations/source links and authoritative receipt committed in one transaction |

A successful proposal commit must not be reported as denied because the actor lacks review access. `ingest_response` returns `proposal_committed` with the proposal ID and `review_available: false` when review authority is absent; review content is fetched separately by an authorized reviewer. Historical committed receipts remain durable after revocation and may be returned as historical evidence only after a current historical-evidence/read authority check; they never authorize a new admission.

### 7.4 Authority wording correction

Current prototype actors are **asserted strings, not authenticated identities**. Anyone who can open the store can claim an actor; the store file is not access-controlled. V1 must not claim that actor-bound service calls establish a security boundary. Final R1 authority requirements (separate from the prototype) are:

- an authenticated or otherwise current local principal, with store access control and integrity outside the application layer;
- current, domain-scoped authority for capture, query, propose, review, admit and restore, with validity/revocation evidence;
- at admission, current admission authority plus a still-valid approval and current approver review authority;
- separate request-owner, reviewer and admission roles, not one inherited model/owner credential;
- no authority inherited by a model, adapter or restored configuration; current independent evidence at admission and restore;
- historical committed receipts readable only under current evidence authority and never usable as new admission authority.

`counts`, `identity`, `status`, `domain_by_label` and restore inspection are unauthenticated diagnostics/operations in the prototype and must be owner-only or actor-bound in a product implementation.

## 8. Recovery and delayed responses

### 8.1 Lineage binding

Every request, attempt, proposal, group admission, approval, operation and receipt records `store_instance_id` and `lineage_id`. Current authority is evaluated against the current instance; historical state is evidence, not permission.

### 8.2 Restart, same instance

Committed captures/receipts remain. `prepared` attempts stay prepared; `dispatched` attempts with no response become `unknown`; `sent` is never invented. Queued enrichment stays queued. Approvals remain valid only if proposal revision/group digest/context still match. No enrichment auto-starts.

### 8.3 Restore and current authority

Restore inspection requires current independent authority over every domain in the manifest: the grant/permission must come from current evidence, **not from grants contained in the backup being restored**. The restored copy is non-writable, gets a new instance/lineage and `restore_inspection` role; pending requests and active approvals are suspended. Old approvals, attempts and receipts are historical. Promotion is outside V1; when added it must be explicit, staged, current-rights checked and reconciled with newer work.

### 8.4 Held responses

A foreign-lineage, duplicate, late, unmatched or suspended response is held before parsing. On a writable store the hold row is durable and records request, actor, requested/current instance, reason and raw `sha256`/size. On inspection the hold is `held_non_persisted`: no fabricated held ID, no cross-domain attribution, and the caller must surface/export the visible outcome. Held responses never admit directly. A response is never matched by source text or content.

### 8.5 GI03 mapping

Persist raw source and attempt; crash or promote a restored/replacement store with a new instance/lineage, including unchanged source ID/revision. Old attempts/approvals/queued effects remain suspended. A late response is held inert and cannot activate old authority or create/admit records. Check current instance/lineage, source revision, catalog/schema, candidate/base revisions, exact reviewed payload, dependency closure and current authority. Reconcile unknown external requests without automatic resend; never infer `not_sent` from a restored snapshot; a historical receipt is evidence only.

## 9. Interface boundary for DS-12

| Component | Owns | Must not |
|---|---|---|
| Stream UI | entry, capture ack, state badges, review navigation, held/unknown display | write records; hide unknown as failed; auto-send |
| Capture service | source revision, operation row, ack | interpret; call a model; mutate prior revisions |
| Candidate service | scoped deterministic lookup, coverage | cross-domain search; auto-link; hidden-existence disclosure |
| Review service | batches, stable groups, revision decisions, approval digests | admit; reopen admitted groups; relax independence |
| Enrichment adapter | request/attempt state, dispatch, raw response storage | parse as authority; write records; auto-retry |
| Proposal validator (DS-10) | envelope/group validation, catalog profiles | write; reserve; auto-fix payload |
| Admission service (DS-10) | single-group transaction, terminal group, receipt | partial group; bypass terminal admission |
| Authority service (DS-11) | current rights, lineage, restore authority | infer from possession/history/backup grants |
| File service (DS-03) | references, availability, native open | copy/hydrate by default; execute content |
| Projections | search/index/summary | be authoritative; hide stale/coverage |

Minimal commands:

```
capture_source(CaptureRequest) -> CaptureAck
correct_capture(CorrectCaptureRequest) -> CaptureRevisionAck
list_stream(StreamQuery) -> Page<StreamItemView>
list_candidates(CandidateQuery) -> CandidatePage
request_enrichment(EnrichmentRequest) -> AttemptAck
open_review(domain_id, request_id) -> ReviewBatch
decide_group(GroupDecision) -> ApprovalAck
edit_group(proposal_id, proposal_revision, group_id, new_group) -> RevisionAck
reject_group(group_id, proposal_revision, reason) -> DecisionAck
reopen_group(group_id, reason) -> ReopenAck
admit_group(AdmissionRequest) -> AdmissionReceipt | AdmissionConflict
get_operation(domain_id, operation_id) -> ReceiptView | UnknownOutcome
get_held(domain_id, request_id) -> HeldView
dispose_held(HeldDecision) -> DispositionAck
```

DS-12 fixtures: valid two-group proposal with mixed blocked group; capture operation replay; context digest change; group admission + sibling edit; re-key rejection; terminal re-admission conflict; late response after restore; inspection non-persisted hold; canonical vectors from DS-10.

Limits are owned by DS-10 §3.3; capture text 20,000 scalar values, candidate page 20/50, stream page 50/200.

## 10. Negative acceptance cases

| ID | Case | Expected |
|---|---|---|
| N-S01 | Capture offline / model unavailable | durable save; enrichment queued with reason; raw searchable |
| N-S02 | Same capture operation/payload retry | same source/revision ack; one source |
| N-S03 | Same capture operation, different text | `CAP_OPERATION_CONFLICT`; no write |
| N-S04 | Different operation, identical text | two distinct sources |
| N-S05 | Draft after forced close | never labeled saved; no fabricated source |
| N-S06 | Hidden/denied candidate | no ID/label/count leak; generic scope result |
| N-S07 | Two-character CJK term | escaped substring or declared unsupported; no exhaustive claim |
| N-S08 | Approve group, then edit it | new revision; old approval stale; no admission |
| N-S09 | Admit group A, edit group B | A remains terminal; B reviewable; A cannot be re-admitted |
| N-S10 | Re-key admitted group with identical payload | `ADM_GROUP_ALREADY_ADMITTED`; no new group identity or duplicate records |
| N-S11 | Reject group, edit, then admit | rejection historical; no automatic reopen; explicit reopen required |
| N-S12 | New operation ID for admitted group | `ADM_GROUP_ALREADY_ADMITTED`; no write |
| N-S13 | Foreign-lineage late response | held before parse; non-persisted on inspection; no resend |
| N-S14 | Source/catalog mismatch | envelope held; no group-level workaround |
| N-S15 | Global authority absent | denied/no write; no proposal commit mislabel |
| N-S16 | Proposal commits but actor lacks review grant | `proposal_committed`, `review_available:false`; not denied |
| N-S17 | Revoked authority after committed receipt | historical receipt preserved/read-only; no new admission |
| N-S18 | Restore without current independent authority | denied; no protected read/copy |

## 11. Traceability

| Requirement / rule | Where satisfied |
|---|---|
| REQ-AI-002 durable capture/pending/manual | §3, §4 |
| REQ-CORE-001 offline core | §4.2, §8 |
| REQ-CORE-004 authority/disclosure | §5.3, §7, §8 |
| A2-04 / RV-01 / RV-04 | §0, §3.3, §6, §10 |
| R1 gates 1, 2, 3, 6 | §3–§8, §10; no new gate |
| C1 rules 6–9 | capture/admission separation, authority, bounded query, review/commit |
| A1-08 / A1-10 | source boundaries; stable group operations and receipts |
| A4-02 / A4-04 / A4-11 | current authority, untrusted output, actionable states |
| DS02_CAPTURE_ADMISSION P01–P30 | §3–§8; behavior by intent |
| DS02_IDENTITY I01–I12 | §5, §6; no name/content merge |
| DS02_VERSION_AUTHORITY V08/V10/V23/V26/V30 | §7, §8 |
| GI03 | §8.5 |

## 12. C-F01 dependency and unresolved issues

**C-F01 locator unavailable.** No file, commit or branch artifact named C-F01 exists in the inspected refs (`4262fbb`, `ac5f559`, `35355a2`, `c59e811`) or remote branch list. The dependency is recorded, not invented: V1’s catalog-type mapping, `TimeExpr`/`Qty`/role/qualifier profiles and the claim that two operations suffice for the Domain workflow require the Domain closure/verification artifact C-F01 and independent review. Until it exists, no full Domain coverage claim is made.

Counterexamples that may require an additional operation (recorded for C-F01, not implemented):

- Correcting an existing record/field with expected base: V1 has no AI `revise_field`; corrections remain manual/service operations.
- Resolving a mention to an existing record or a merged identity: V1 keeps `unresolved`; no AI `resolve_mention`.
- Source-only facts attached to an existing record with no new object: V1 may require a relation/source link; no separate `attach_source` operation.
- N-ary events with more than two participant roles: V1 represents one relation per role; this must be validated against Domain Event/RoleBinding semantics.
- Full dataset/analysis/figure chain: outside this narrow contract.

Other unresolved issues: exact catalog mapping and type-version strategy; `TimeExpr`/`Qty` serialization; approval authority after reviewer revocation; historical-receipt read authority; group reopen policy; schema migration; restore/promotion; diagnostics actor attribution; provider/RV-04 evidence.

## 13. ADR-0009 disposition recommendation (candidate)

ADR-0009 currently reads: “先捕获后整理；移动端实现待评估”. Recommendation only: retain capture-first for R1; retain “mobile to be evaluated”; add one Stream, operation-id capture, pending/held/unknown states, stable group lifecycle, grouped review, manual/offline fallback, no inbox-zero and no automatic admission. Do not use ADR-0009 to select notification policy, storage engine, sync, mobile platform or UI toolkit. Keep candidate; no registry edit and no acceptance claim.

---

End of proposed V1 DS-09 contract. Related document: `architecture/DS10_R1_MINIMUM_CONTRACT.md`.
