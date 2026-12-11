# DS-09 R1 minimum contract — Research Stream, capture identity, review and V1 group lifecycle

Status: **proposed V1 candidate design contract (DS-09-A01)**, not accepted architecture, not an implementation, not task acceptance and not an ADR disposition. Public-synthetic only. Revised from the D-R02 finding set, the CD-01–CD-05 bounded amendment and the CD-R02 integration corrections IC-01–IC-14; starting HEAD `f9bcdacb9608a8203ec1af73f16e4631a36f6f2c`. The final integrated tree containing these corrections is the candidate source of truth for current cross-contract use; older pinned inputs remain historical evidence.

| Basis | Exact value |
|---|---|
| Starting contract HEAD | `f9bcdacb9608a8203ec1af73f16e4631a36f6f2c` |
| Core reviewed input | `f3524f21ebe8b430a2fefb89333d6d7532d647f5` (DS-12-A01 B-F02 final; 123-test checkpoint plus 33 B-F02 tests reported by the implementer) |
| Domain reviewed input (current) | `835ccfb084dc7d83bcd53b85b12b5464bd133c75` (C-F02; CD-R01 B3–B7 corrections) |
| Domain reviewed input (historical C-F01) | `d3ae1a9c2935f83f7b291711691cc24c0680ba88` (read at review time; retained as history) |
| Engineering candidate | `a61ec439f12e57ae707fdfbfd3a00b7ebcdbe8cd` (context-helper evidence binding) |
| IH01 repair | `35355a2bc2b7f811e3b7887ff0df8f748e264859` (compatibility matrix and revised projection, integrated in this candidate) |
| Raw integration head | `e935504f4624736274048a837bb9ba221f91ebdc` (before the bounded corrections) |
| Coordination | `c59e811068694ba61d91e1cb442d040a43986aa8` |
| Claim | `development/ACTIVE_CLAIMS.json` at `7caf97293e1a2c52d05f0b074c105878eaef0d28`, Package D, DS-09-A01 / DS-10-A01, state `reserved_authorized` |
| Authorized paths | `architecture/DS09_R1_MINIMUM_CONTRACT.md`, `architecture/DS10_R1_MINIMUM_CONTRACT.md` plus bounded CD-R02 correction paths |

The authorization claim and paths were rechecked before editing. C-F02 is applied at `835ccfb`; the earlier C-F01 reading at `d3ae1a9` and the frozen Intelligence input at `aca75b06` remain historical evidence. The Domain input is a **static contract closure**: its three Domain documents state that no executable tests were run. It provides normative typed-profile coverage, not runtime evidence. The revised I12 projection integrated from `35355a2` is present in this candidate. Cross-contract compatibility is claimed only for this integrated candidate, subject to independent delta review; it is not product acceptance, ADR approval or runtime evidence.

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
15. Content equality is not identity: stable group terminal/idempotency govern; equal content may produce only a bounded authorized duplicate-review candidate.
16. Every new proposal revision invalidates all previously unconsumed approvals; a rejected group is locked until explicit reopening; admitted groups remain terminal.
17. C-F02 typed semantic mapping (actual-use binding, `TypeRef`/`Qty`/`TimeExpr`/`SrcRef`/`RoleBinding`) is in DS-10 §2.7–§2.8, static coverage only.

The normative e10b775-to-V1 disposition matrix is DS-10 §11.1; no old DS-09 requirement is silently dropped by the shorter V1 contract.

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
- **I-S11 — Approval binds exact content.** Approval binds proposal revision, stable group, `review_generation`, group digest, complete context digest, the local `authority_binding_digest` (exact `prims.request.authority/1` preimage per DS-10 §3.2), source/catalog, base revisions, approver, store instance/lineage and canonical profile. **Every new proposal revision invalidates all previously unconsumed approvals for that proposal**, including groups whose content did not change. Admitted groups remain terminal and historical receipts remain intact. There is no automatic approval transfer, re-signing or revision rebinding. `base` is the disclosed historical-evidence pin set, never a mutation CAS base.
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

1. Persist the request metadata and attempt in `prepared` state, including the complete context digest and the authority binding digest computed over the exact `prims.request.authority/1` preimage in DS-10 §3.2 (route, recipient, policy revision, prompt-template version, disclosure scope), before external effects. The two digests are separate bindings; local authority metadata is not disclosed merely to support either.
2. Commit, then mark the attempt `dispatched` durably before handing bytes to the transport; recheck current disclosure authority immediately before send.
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
- A denied or hidden object contributes no ID, label, count, score or differentiated error. The single outward code `GROUP_REF_UNAVAILABLE` applies to nonexistent, hidden, unauthorized, undisclosed and unavailable references at validation time; internal diagnostics may distinguish the cause only where the actor is authorized to know it.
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

Review and approval are scoped to `(proposal_id, proposal_revision, review_generation, group_id, group_digest)`. **Any new proposal revision invalidates every previously unconsumed approval for that proposal**, not only approvals for changed groups. Previously admitted groups remain terminal; their historical receipts are unchanged. There is no automatic approval transfer, re-signing or revision rebinding. Approval binds the exact context digest, authority binding, source/catalog and base revisions, not merely the group text. Rejection and deferral are recorded in their review generation and are historical.

### 6.3 Terminal admission, rejection and reopening

- `group_admission(group_id)` is terminal `admitted` across every revision of that logical group. It records the proposal revision, admission operation, receipt, approver and commit sequence.
- A second admission operation for an admitted `group_id`, even with a new operation ID, returns `ADM_GROUP_ALREADY_ADMITTED` and performs no write. There is no bypass via a re-key, a new proposal revision or a new operation ID.
- Content equality is **not** scientific identity and never blocks admission across distinct groups, proposals or requests. A `group_content_digest` or equivalent content match may produce a scoped, authorized duplicate-review candidate/warning, but it must not create identity, merge records, prohibit legitimate repeated measurements or reject a group solely for equal content. Cross-domain content matching is not performed; duplicate review is bounded to the authorized scope.
- Historical rejection rows are retained by `group_id`, proposal revision, review generation, actor and reason. A rejected group is **locked**: it cannot be edited or approved until an authorized reviewer explicitly calls `reopen_group(group_id)`. Rejection invalidates every active unconsumed approval of that group. It does **not** automatically reopen on edit or revision increment.
- `reopen_group(group_id)` is the only reopening path and only for a rejected, non-admitted group. It creates a fresh immutable `review_generation` with no automatic approval; old approvals are never revived. The historical rejection remains. Deferred groups are not terminal and may be revised or decided without `reopen_group`. An admitted group cannot be reopened; use a deterministic correction/compensating change instead.
- Editing another group after a sibling is admitted leaves the admitted group terminal and cannot re-admit it.
- Re-keying or replacing a `group_id` binding is `GROUP_IDENTITY_MISMATCH`; duplicate `group_key`/`group_id` is an envelope rejection.

State transitions: `valid|blocked → pending_review → approved|rejected|deferred`; `rejected → (explicit reopen) → fresh pending_review`; `approved → admitted` (terminal); `deferred → pending_review` by ordinary revision/decision. `rejected → approved` and `rejected → edited` are forbidden until reopen; `admitted → any non-terminal state` is forbidden. A new proposal revision may change an open group's content and invalidates all unconsumed approvals, but it never changes a terminal admission or an explicit rejection.

### 6.4 Approval record

| Field | Meaning |
|---|---|
| `approval_id` | Local immutable ID |
| `proposal_id`, `proposal_revision` | Exact reviewed proposal revision |
| `review_generation` | Immutable review generation; incremented only by explicit reopen |
| `group_id`, `group_key` | Stable logical group and model-facing label |
| `group_digest` | Domain-separated digest of the group snapshot and binding |
| `context_digest` | Complete disclosed-context digest |
| `authority_binding_digest` | Local provider/recipient/policy/prompt/disclosure-scope binding |
| `source_id`, `source_revision`, `text_sha256` | Pinned source evidence |
| `catalog_version`, `catalog_digest` | Exact catalog profile used |
| `base` | Existing candidate IDs and expected revisions |
| `approved_by`, `approved_at` | Asserted approver and time |
| `store_instance_id`, `lineage_id` | Recovery lineage |
| `digest_profile` | `prims.canonical/python-sorted-json/1` |
| `status` | `active`, `invalidated` (new proposal revision), `suspended` (restore/lineage) or `consumed` (admission committed); admission terminal is in `group_admission` |

The Domain `field_provenance` map is carried on the wire as `field_evidence` under DS-10 §2.3.1; there is no second provenance model, and minimum per-field certainty is restored while only rich certainty is deferred.

The approving actor and the requesting actor are separate **capability roles**, not necessarily separate natural persons or principals; one local owner may hold both, but the authority checks remain distinct. The admission actor may differ only if it holds current admission authority and the approval remains valid. Admission conservatively rechecks the approver's current review authority and the approval's active/generation status. Review content, source quotes and historical receipts are visible only under current review/evidence authority; revocation removes viewer access without erasing authorized history.

### 6.5 Review interface

```
open_review(domain_id, request_id) -> ReviewBatch | ContractError
decide_group(GroupDecision) -> ApprovalAck | ContractError
edit_group(proposal_id, proposal_revision, group_id, new_group) -> RevisionAck | ContractError
reject_group(group_id, proposal_revision, reason) -> DecisionAck | ContractError
reopen_group(group_id, reason) -> ReopenAck | ContractError
```

`decide_group` with `approve` fails `REV_STALE_GROUP` if the current revision/generation/group digest differs; on a rejected group it fails `GROUP_REJECTED_LOCKED` until explicit reopening. `edit_group` may edit only an open, non-admitted, non-rejected group and must preserve the group set/keys; a new revision never changes `group_admission`. `reopen_group` never admits, never bypasses review and never applies to an admitted group. Every successful new revision invalidates all previously unconsumed approvals for the proposal, regardless of which groups changed. Admission atomically consumes the exact approval, writes records, sets terminal admission and writes the receipt; replay returns historical evidence only.

### 6.6 Required lifecycle tests

1. Revision 1 contains `g1`, `g2` and `g3`; approve/admit `g1`; it becomes terminal.
2. Edit `g2` into revision 2; `g1` remains terminal and frozen. Approve `g3` before the edit, then verify the edit invalidates **all** previously unconsumed approvals, including `g3` whose content did not change; re-review is required for both `g2` and `g3`.
3. Attempt a new admission operation for `g1` → `ADM_GROUP_ALREADY_ADMITTED`; no write.
4. Approve/admit `g2` in revision 2 → independent receipt.
5. Attempt to re-key `g1` in a later revision → `GROUP_IDENTITY_MISMATCH`.
6. Separately, reject `g3`; verify the rejection invalidates all active unconsumed approvals of `g3`; replaying the rejection is an idempotent historical no-op; `edit_group`/`decide_group` are locked (`GROUP_REJECTED_LOCKED`); `reopen_group` creates exactly one fresh generation, replaying it does not advance the generation or revive an old approval, and the historical rejection remains.
7. Edit a sibling open group after another sibling was approved and admitted; verify all unconsumed approvals are invalidated, the admitted sibling remains terminal, and replay of its admission returns the historical receipt without a new write or renewed approval.
8. Same source and distinct group with identical content: both are reviewable; content equality only yields a duplicate-review candidate and never blocks admission.
9. Different sources containing identical text, and independent repeated experiments: distinct source/group/record identities; no merge, dedup or false terminal admission.
10. Duplicate-review attempt across a denied/other domain: no ID, count, label or existence disclosure.

### 6.7 Duplicate review, not identity

Content equality is a bounded review aid only. A duplicate-review candidate must be computed within the requester's authorized domain/context, return no hidden existence or cross-domain count, and never mutate identity or block admission by itself. The following are explicitly distinct: same-source/group replay (idempotency), same-source/distinct-group equal content (candidate), different-source identical text (candidate; distinct records), independent repeated experiments (candidate; distinct attempts/observations), and cross-domain equal content (no comparison outside authority). A duplicate-review candidate is a warning/candidate, not an `ADM_` rejection.

### 6.8 Review UX obligations

Show what will change and what remains unresolved; show source quotes on demand; keep the original note visible; do not convert unknown to blank/zero; do not require per-field confirmation by default; require no inbox-zero; do not re-present an identical rejected suggestion without new evidence or request; mark edits as invalidating approvals; surface blocked/terminal/rejected/reopened states rather than coercing them into approval.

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
| Request/attempt cannot bind to current instance/lineage before dispatch | envelope | `REQ_BINDING`; held; state visible |
| Response or hold row from another lineage after restore/replacement | recovery | `REC_OLD_LINEAGE`; held before parse, no admission |
| Historical pinned revision older than current revision | group | accepted when the exact pair is disclosed/authorized; no stale-base |
| Undisclosed/unavailable/unauthorized exact pin | group | `GROUP_REF_UNAVAILABLE`; no latest retarget |
| Mutation base expected revision changed | mutation | `ADM_STALE_BASE`; CAS only for the mutation |
| Group admitted | terminal | `ADM_GROUP_ALREADY_ADMITTED`; no write |
| Approval digest/revision/generation mismatch | admission | `APPR_STALE`/`APPR_DIGEST_MISMATCH`; re-review |
| Policy/authority changed | envelope/admission | `AUTH_DENIED`/`AUTH_REVOKED`; no write |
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

### 7.5 User-visible state rules

Never show a spinner as progress after an unknown outcome. Show the original note and the last known attempt/operation identity, not a generic error. "Failed" requires positive failure evidence; otherwise label the state unknown. Show held-persisted vs held-non-persisted, request-consumed, proposal-committed and admission-committed distinctly. A held response from another lineage or a cancelled run offers only discard or fresh-capture; no automatic resend, shadow retry or silent provider switch. Blocked/rejected/terminal groups are shown as such, not as approval-ready. Deferred, blocked, unknown and not-executed states are never reported as success or as "no facts found".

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

DS-12 fixtures: valid two-group proposal with mixed blocked group; capture operation replay; context digest change; group admission + sibling edit with all-approval invalidation; re-key rejection; terminal re-admission conflict; rejected-group lock/reopen; duplicate-review candidate cases; C-F02 complete group (DS-10 §2.8); late response after restore; inspection non-persisted hold; canonical vectors from DS-10.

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
| N-S08 | Approve group, then edit any group | new revision; **all** unconsumed approvals invalid; no admission on old approval |
| N-S09 | Admit group A, edit group B | A remains terminal; B reviewable; A cannot be re-admitted |
| N-S10a | Re-key admitted group inside its proposal | `GROUP_IDENTITY_MISMATCH`; no new group identity |
| N-S10b | New proposal/distinct group with identical content | allowed as a distinct group; duplicate-review candidate only; no content-based rejection |
| N-S11 | Reject group, edit or approve it, then reopen | `GROUP_REJECTED_LOCKED` until explicit `reopen_group`; historical rejection retained |
| N-S12 | New operation ID for admitted group | `ADM_GROUP_ALREADY_ADMITTED`; no write |
| N-S13 | Foreign-lineage late response | held before parse; non-persisted on inspection; no resend |
| N-S14 | Source/catalog mismatch | envelope held; no group-level workaround |
| N-S15 | Global authority absent | denied/no write; no proposal commit mislabel |
| N-S16 | Proposal commits but actor lacks review grant | `proposal_committed`, `review_available:false`; not denied |
| N-S17 | Revoked authority after committed receipt | historical receipt preserved/read-only; no new admission |
| N-S18 | Restore without current independent authority | denied; no protected read/copy |
| N-S19 | Same source, same group replay | same group terminal/idempotent receipt; no duplicate |
| N-S20 | Same source, distinct group, identical content | both groups independently reviewable; duplicate-review candidate only |
| N-S21 | Different sources contain identical text | distinct sources/records; no identity or dedup |
| N-S22 | Independent repeated experiments with identical notes/results | distinct attempts/observations; candidate only |
| N-S23 | Cross-domain identical content | no comparison outside authority; no count/ID existence disclosure |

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

## 12. C-F02 coverage and unresolved issues

**C-F02 applied at `835ccfb`** (DS-04/05/07); the earlier C-F01 reading at `d3ae1a9` remains historical review evidence. It is static typed-contract coverage, not executable evidence: the Domain documents state that no tests were run. C-F02 fixes the authoritative actual-use `ConfigurationUseBinding` (DS-04), the derived inverse views and configuration/calibration definition/validity ownership (DS-05), and the separate `AnalysisInputBinding` (DS-07). V1's typed mapping and complete synthetic group are in DS-10 §2.7–§2.8; approval/identity/group rules remain DS-09 responsibilities.

The revised I12 projection integrated from `35355a2` is present in this candidate; the older pinned projection remains historical evidence.

Counterexamples that may require an additional operation (recorded, not implemented):

- Correcting an existing record/field with expected base: V1 has no AI `revise_field`; corrections remain manual/service operations.
- Resolving a mention to an existing record or a merged identity: V1 keeps `unresolved`; no AI `resolve_mention`.
- Source-only facts attached to an existing record with no new object: V1 may require a relation/source link; no separate `attach_source` operation.
- True n-ary events where multiple participant roles cannot be represented by one binary relation per role: C-F02 role/participant semantics must be checked; no new operation is introduced before that exact counterexample is established.
- Dataset/analysis/figure chain: DS-07 and later scope; not this narrow group.

Settled by this candidate and not reopened here: reopen policy and review generations (§6.3–§6.4); approval authority after reviewer revocation and historical-receipt read authority (§6.4, §7.3); the `prims.request.authority/1` preimage (DS-10 §3.2); and minimum per-field certainty with wire `field_evidence` (DS-10 §2.3.1).

Other unresolved issues: residual interval algebra for coarse/unknown overlap and validity; rich `TimeExpr`/`Qty` serialization beyond the V1 encoding; schema migration; restore/promotion beyond V1; diagnostics actor attribution; provider/RV-04 evidence. These are implementation obligations, not permission to weaken settled rules.

## 13. ADR-0009 disposition recommendation (candidate)

ADR-0009 currently reads: “先捕获后整理；移动端实现待评估”. Recommendation only: retain capture-first for R1; retain “mobile to be evaluated”; add one Stream, operation-id capture, pending/held/unknown states, stable group lifecycle, grouped review, manual/offline fallback, no inbox-zero and no automatic admission. Do not use ADR-0009 to select notification policy, storage engine, sync, mobile platform or UI toolkit. Keep candidate; no registry edit and no acceptance claim.

---

End of proposed V1 DS-09 contract. Related document: `architecture/DS10_R1_MINIMUM_CONTRACT.md`.
