# DS-10 R1 minimum contract — source-linked proposals, validation and deterministic admission

Status: **proposed candidate design contract (DS-10-A01)**, not accepted architecture, not an implementation, not task acceptance, not an ADR disposition, and not evidence that RV-04 passed. Public-synthetic only. Owner-authorized Batch D, 2026-12-11. The registry still records DS-10 as `proposed` with no owner; the live authority for this attempt is the serialized claim below.

| Basis | Exact value |
|---|---|
| Claim record | `development/ACTIVE_CLAIMS.json` on `coordination/r1-development-bootstrap` at `7caf97293e1a2c52d05f0b074c105878eaef0d28`, Package D, owner DSH Intelligence, attempts DS-09-A01 / DS-10-A01, branch `task/DS-09-DS-10-r1-contracts`, claim state `reserved_authorized` |
| Reviewed input HEAD | `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388` |
| Accepted main at authorization | `80fc6efb1973846e0d8ba87d97daa20f38aaeace` |
| Authorized target branch | `task/DS-09-DS-10-r1-contracts` (no other work on the remote ref) |
| Supplementary candidate | `35355a2bc2b7f811e3b7887ff0df8f748e264859` (I12 compatibility matrix and revised R1 projection), read only; no merge/rebase/cherry-pick |
| Authorized paths | `architecture/DS09_R1_MINIMUM_CONTRACT.md`, `architecture/DS10_R1_MINIMUM_CONTRACT.md` |
| Commit scope | only the two documents above |

Mandatory sources read at the reviewed input: `architecture/DS02_CAPTURE_ADMISSION.md` (`fa1bb142…`), `architecture/DS02_VERSION_AUTHORITY.md` (`7d12868f…`), `architecture/RESEARCH_WORKFLOW_ACCEPTANCE.md` (`6eb05ab9…`), `architecture/DS03_DS11_R1_IMPLEMENTATION_PROJECTION.md` and the new `architecture/DS03_DS11_I12_COMPATIBILITY.md` at `35355a2`, `architecture/DS03_DS11_R1_AI_DELIVERY_AMENDMENT.md`, `architecture/DS11_AUTHORITY_DOMAINS.md`, `architecture/DS11_BACKUP_RECOVERY_MIGRATION.md`, `architecture/RESILIENCE_IMPLEMENTATION_CONTRACT.md`, `architecture/IMPLEMENTATION_CORE_CONTRACT.md`, `architecture/decisions/registry.json`, and `development/DS12_EXPLORATION_DRAFT.md` at the authorization commit. Abbreviated fingerprints here; the helper packet carries full values.

## 0. Status and reading rule

| Item | Current status | Effect |
|---|---|---|
| DS-01 scope and six R1 gates | accepted historical | unchanged; no gate is added or waived |
| DS-02 logical kernel / ADR-0006 | accepted at logical level | proposal and admission reuse it; no new scientific model |
| A2-04 / RV-04 narrow assisted capture | **candidate** I12 phase amendment | planned for; not achieved or evidenced by this document |
| This document | **proposed** | no authority before exact-delta review, owner approval and integration |
| ADR-0010 AI/DCO boundary | **candidate** | §10 is a recommendation, not a decision |
| Provider, route, cost, disclosure | not selected, not authorized | no activation, no paid call, no real data |
| Physical schema and storage | open | DS-12 owns the bounded synthetic probe |

"Minimum" here means the smallest code-facing contract that lets a synthetic prototype exercise a genuine proposal without pretending to be a general AI platform. It does not implement one. `MUST`/`MUST NOT` describe the proposed contract only.

## 1. Position, authority and disclosure boundary

A proposal is **inert data**. It is not a scientific record, not an assertion of truth, not a permission grant and not an instruction. On this AI path, only a validated, exactly approved, transactional admission creates records; the separate manual-entry path is defined by DS-09 and uses the same domain validation without a proposal. Model output is treated as untrusted input at every layer.

The R1 boundary is deliberately one narrow round trip:

1. build a bounded context from already-authorized source/candidate/catalog data;
2. send it through **one** explicitly approved route/recipient (or produce a fixture response for prototype tests);
3. receive a schema-versioned inert proposal;
4. validate it locally without writing;
5. let the owner review/edit independent groups;
6. admit one dependency-closed group per operation;
7. store a durable receipt and source links.

Explicit exclusions: agent tools, function calling that mutates state, arbitrary SQL/shell/file commands, database writes by a model, model-selected permissions, multi-provider routing, automatic fallback, DCO dependency, embeddings/vector retrieval, broad natural-language recall (RV-05), Zotero mutation (RV-06), unattended admission, and any hidden background call. A manual transport bridge (owner copies context to an authorized chat and imports the structured answer) is allowed only as an explicitly labeled temporary bridge; it is not evidence of a seamless integrated request/response UX and still requires the same validation, review and admission path.

Disclosure rules:

- The route, recipient, purpose, domain, data scope and cost basis are recorded before send and rechecked at send time.
- Only the pinned source revision, bounded candidate set, catalog/type versions and explicitly permitted context may leave the owner's authority boundary. No full database upload, whole-drive scan, credential inheritance or unrelated project context.
- Source text, attachments, candidate records and model responses remain in their authorized domain. A response that contains out-of-scope content is rejected, not displayed as authoritative and not silently stored in a broader domain.
- Credentials and provider secrets stay outside the repository, data export, proposal payloads and routine logs. No full prompt or note text in diagnostic logs by default.
- A model cannot grant authority, change scope, create a policy or authorize a file effect. Any instruction embedded in source text or model output is inert data.

## 2. Proposal envelope

### 2.1 Required envelope

| Field | Meaning and rule |
|---|---|
| `schema` | exact contract version, proposed `prims.proposal/1`; unknown version rejected |
| `proposal_id` | stable identifier for this extracted proposal; new extraction → new ID |
| `proposal_revision` | integer ≥ 1; increments only for user edits of the same proposal |
| `interpretation_run_id` | the run that produced this proposal |
| `request_attempt_id` | the transport attempt that returned this payload; must match the attempt record |
| `source` | capture ID, revision and content digest of the exact pinned source |
| `context` | domain, catalog version, policy revision, route ID, prompt-template version, candidate set with expected revisions, `context_digest` |
| `producer` | producer kind, model/provider label, transport, `agent_tools: false`, output schema version |
| `base` | capture revision, catalog version, existing-record bases with `expected_revision` |
| `groups` | one or more review/admission groups |
| `unresolved` | mentions or facts deliberately left unresolved; never silently bound |

Unknown fields at any level are rejected (`VAL_UNKNOWN_FIELD`) rather than ignored, so a producer cannot smuggle authority or extra effects through extensions. A future schema version may add fields; it must be negotiated explicitly.

### 2.2 Group

A group is the unit of review and admission. Fields: `group_id`, `summary`, `risk` (`normal`/`sensitive`), `depends_on` (review ordering only), `operations`, and optional references to top-level unresolved mentions. The group must be dependency-closed for admission: every reference resolves to an existing record/definition with expected revision, or to a temporary ID created inside the same group. Cross-group temporary references are invalid (`VAL_CROSS_GROUP_REF`); if two facts genuinely depend on each other, they belong in one group.

### 2.3 Operation catalog (closed for R1)

| Operation | Required content | May create/change |
|---|---|---|
| `create_record` | `temp_id`, `record_type`, `type_version`, `attributes`, `unknown_fields` | a new scientific record/revision |
| `create_event` | `temp_id`, `event_type`, `event_type_version`, `time`, `participants`, `attributes` | a new event/attempt/state record |
| `add_relation` | `from` ref, `to` ref, `relation_type`, `roles`, `time_scope` | a typed qualified relation |
| `add_participant` | `event` ref, `role`, `participant` ref | an event participant mapping |
| `attach_source` | target ref, `grounding` selector(s) | a source link on a proposed record |
| `revise_field` | record ref, `expected_revision`, field path, new value, reason | a field revision, never history overwrite |
| `resolve_mention` | `mention_id`, resolution to existing candidate / new temp / explicit unresolved | a mention resolution, not a merge |

Prohibited operations: delete, merge, split, schema change, type-definition change, permission/grant change, file move/copy/upload/delete, native open/execute, network fetch, background task creation, SQL/shell/eval, and any free-form executable field. The validator rejects them by name and by unknown `op` value.

Field paths are from the declared type definition only; arbitrary JSON paths, prototype pollution keys (`__proto__`, `constructor`), absolute paths and control characters are rejected. `revise_field` may not change identity, revision, source, authority or admission metadata.

### 2.4 Grounding and certainty

Every proposed scientific fact must carry at least one grounding selector into the pinned source revision:

```json
{
  "source_revision": 1,
  "selector": {
    "kind": "text_quote",
    "exact": "换了 20 µm 狭缝",
    "prefix": "14 装进腔体 A，",
    "suffix": "。今天测了三条谱，第",
    "position": { "start": 19, "end": 30, "basis": "unicode_codepoint" },
    "content_digest": "sha256:aa11bb22cc33dd44ee55ff66aa77bb88cc99dd00ee11ff22aa33bb44cc55dd66"
  },
  "certainty": "explicit_statement"
}
```

Rules: the quote must exist in the pinned source; offsets must match the declared basis; prefix/suffix reduce ambiguity; a missing exact quote is `VAL_GROUNDING_QUOTE_NOT_FOUND`. If exact anchoring is genuinely unavailable, the operation may carry only a coarse source locator, must be marked `certainty: "unknown"` and may not assert a directly measured value; a fabricated quote or offset is never acceptable. Store the selector and (only if domain policy permits) the quote; do not copy restricted excerpts into broader logs or exports.

Certainty values: `explicit_statement`, `deterministic_normalization`, `contextual_resolution`, `inferred_interpretation`, `generated_suggestion`, `unknown`, `conflict`. Only the first three may ground a directly asserted value. `inferred_interpretation` may create an assessment/hypothesis record with modality, not a measured value. `generated_suggestion` may appear only as an unresolved suggestion or review note. A structurally valid wrong fact remains possible; certainty labels do not replace review.

### 2.5 Unknowns and temporary IDs

- Unknown values are explicit objects: `{ "status": "unknown", "reason": "not stated in source" }` or `null` with the field listed in `unknown_fields`. They MUST NOT be coerced to empty string, zero, "latest", "default" or a guessed unit/date.
- Relative dates keep the literal and an explicit anchor/zone; if the anchor is unknown, `resolved` stays `null`.
- Units keep the original expression plus a validated definition; unit-only inference is not allowed.
- Temporary IDs (`tmp_…`) are unique inside a group and resolvable only inside that group. Authoritative record IDs are assigned at admission; a proposal never invents a final ID.
- `unresolved` mentions keep the mention text, kind, reason and proposed group; they are not silently attached to a candidate.

### 2.6 Synthetic proposal example

The source note is synthetic. Digests are illustrative. The proposal below is syntactically and semantically valid for fixture purposes; the validation result in §3.4 illustrates a separate variant in which the `g2` grounding quote was altered.

```json
{
  "schema": "prims.proposal/1",
  "proposal_id": "pr_01J9Z4T9B2",
  "proposal_revision": 3,
  "interpretation_run_id": "ir_01J9Z4T8F1",
  "request_attempt_id": "ra_01J9Z4T8K7",
  "source": {
    "source_capture_id": "sc_01J9Z4T7M2",
    "capture_revision": 1,
    "content_digest": "sha256:bb22cc33dd44ee55ff66aa77bb88cc99dd00ee11ff22aa33bb44cc55dd66ee77"
  },
  "context": {
    "domain_id": "dom_synthetic_personal",
    "catalog_version": "cat_synthetic_2026_12_1",
    "policy_revision": "pol_synthetic_3",
    "route_id": "route_synthetic_manual_transport",
    "prompt_template_version": "pt_synth_2",
    "candidate_set": [
      { "candidate_id": "ins_01J8CAVITYA", "type": "instrument", "expected_revision": 7 },
      { "candidate_id": "sm_01J8SAMPLE014", "type": "sample", "expected_revision": 4 }
    ],
    "context_digest": "sha256:cc33dd44ee55ff66aa77bb88cc99dd00ee11ff22aa33bb44cc55dd66ee77ff88"
  },
  "producer": {
    "kind": "external_model",
    "model_label": "synthetic-model-a",
    "transport": "manual_import",
    "agent_tools": false,
    "output_schema": "prims.proposal/1"
  },
  "base": {
    "capture_revision": 1,
    "catalog_version": "cat_synthetic_2026_12_1",
    "record_bases": [
      { "record_id": "ins_01J8CAVITYA", "expected_revision": 7 },
      { "record_id": "sm_01J8SAMPLE014", "expected_revision": 4 }
    ]
  },
  "groups": [
    {
      "group_id": "g1",
      "summary": "记录 20 µm 狭缝更换事件",
      "risk": "normal",
      "depends_on": [],
      "operations": [
        {
          "op_id": "o1",
          "op": "create_event",
          "temp_id": "tmp_ev_slit_change",
          "event_type": "instrument_adjustment",
          "event_type_version": "1.0",
          "time": {
            "kind": "reported",
            "literal": "昨天",
            "resolved": "2026-12-10",
            "precision": "day",
            "zone": "Asia/Tokyo",
            "status": "reported"
          },
          "participants": [
            {
              "role": "instrument",
              "ref": {
                "kind": "existing",
                "candidate_id": "ins_01J8CAVITYA",
                "expected_revision": 7
              }
            }
          ],
          "attributes": {
            "change": "slit_width",
            "value": { "number": 20, "unit": "µm", "definition": "nominal_slit_width" },
            "component_model": { "status": "unknown", "reason": "not stated in source" }
          },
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
      ]
    },
    {
      "group_id": "g2",
      "summary": "记录三条谱测量批次与第二条异常",
      "risk": "sensitive",
      "depends_on": ["g1"],
      "operations": [
        {
          "op_id": "o2",
          "op": "create_event",
          "temp_id": "tmp_ev_meas_batch",
          "event_type": "measurement_batch",
          "event_type_version": "1.0",
          "time": {
            "kind": "reported",
            "literal": "今天",
            "resolved": "2026-12-11",
            "precision": "day",
            "zone": "Asia/Tokyo",
            "status": "reported"
          },
          "participants": [
            {
              "role": "instrument",
              "ref": { "kind": "existing", "candidate_id": "ins_01J8CAVITYA", "expected_revision": 7 }
            },
            {
              "role": "sample",
              "ref": { "kind": "existing", "candidate_id": "sm_01J8SAMPLE014", "expected_revision": 4 }
            }
          ],
          "attributes": {
            "reported_attempts": 3,
            "second_attempt_quality": "reported_abnormal",
            "possible_cause": {
              "status": "hypothesis",
              "text": "surface contamination",
              "certainty": "inferred_interpretation"
            }
          },
          "grounding": [
            {
              "source_revision": 1,
              "selector": {
                "kind": "text_quote",
                "exact": "今天测了三条谱",
                "prefix": " 20 µm 狭缝。",
                "suffix": "，第二条信噪比异常，",
                "position": { "start": 31, "end": 38, "basis": "unicode_codepoint" }
              },
              "certainty": "explicit_statement"
            }
          ]
        }
      ]
    }
  ],
  "unresolved": [
    {
      "mention_id": "m_surface",
      "text": "表面污染",
      "kind": "cause",
      "reason": "source states a possibility, not a measured cause",
      "proposed_group": "g2"
    }
  ]
}
```

`g2` depends on `g1` for review ordering only. Because cross-group temporary references are forbidden, this dependency does not create an admission dependency; if `g2` actually needs a value produced by `g1`, the grouping must be revised before review. The example keeps the dependency to show that review ordering alone does not merge groups.

## 3. Validation pipeline

Validation is a pure, bounded, non-writing operation over a pinned proposal and current authorized state. It produces reviewable groups and actionable errors; it does not reserve IDs, consume approvals or admit anything.

### 3.1 Fixed stage order

| Stage | Checks | Store access |
|---|---|---|
| V0 decode | UTF-8, size, JSON depth, duplicate keys, non-finite numbers | none |
| V1 schema | schema version, required fields, types, enums, unknown fields, operation catalog | none |
| V2 reference shape | temp-ID uniqueness/resolution, group membership, candidate-set membership, mention references | proposal + authorized context snapshot |
| V3 authority/scope | actor/domain/route/purpose, current policy revision, no permission-bearing operation | authority service |
| V4 grounding | source revision/digest, quote existence, offsets/basis, prefix/suffix ambiguity | pinned source content (authorized) |
| V5 semantics | type/definition versions, units/quantities, time precision/zone, roles/cardinality, unknown markers, certainty/modality | catalog + domain services |
| V6 freshness | capture revision, record heads, catalog compatibility, source digest | store heads |
| V7 closure/readiness | dependency closure, group digest, reviewability, identity conflict checks | store identity index |

The order is contract, not implementation detail: tests assert the first failing stage and error codes. Within a stage, errors may be collected; across stages, the first blocking stage stops later stages (except that V5 may still report independent warnings in groups already parsed). Authority (V3) runs before source content (V4) so a denied scope cannot be probed by grounding behavior.

### 3.2 Error object

```json
{
  "code": "VAL_GROUNDING_QUOTE_NOT_FOUND",
  "severity": "blocking",
  "group_id": "g2",
  "op_id": "o2",
  "path": "/groups/1/operations/0/grounding/0/selector",
  "message": "exact quote not found in the pinned source revision",
  "retryable": false,
  "user_action": "review"
}
```

`severity` is `blocking` (whole proposal), `group_blocking` (that group only), or `warning` (reviewable). `retryable` refers to retrying the same operation/payload; it is never true for stale, authority, schema or digest mismatch. `user_action` is one of `none`, `retry_same_operation`, `new_attempt`, `review`, `edit`, `reauthorize`, `manual_fallback`.

### 3.3 Error taxonomy (proposed R1)

| Group | Codes |
|---|---|
| Parse/size | `VAL_PARSE_INVALID`, `VAL_PARSE_DUPLICATE_KEY`, `VAL_PARSE_NONFINITE`, `VAL_PARSE_DEPTH`, `VAL_PAYLOAD_TOO_LARGE`, `VAL_UNSUPPORTED_SCHEMA` |
| Shape | `VAL_MISSING_FIELD`, `VAL_WRONG_TYPE`, `VAL_ENUM_INVALID`, `VAL_UNKNOWN_FIELD`, `VAL_PROHIBITED_OPERATION`, `VAL_FIELD_PATH_INVALID` |
| References | `VAL_UNKNOWN_CANDIDATE`, `VAL_CANDIDATE_REVISION_MISMATCH`, `VAL_TEMP_ID_DUPLICATE`, `VAL_TEMP_ID_UNRESOLVED`, `VAL_CROSS_GROUP_REF`, `VAL_MENTION_UNKNOWN` |
| Grounding | `VAL_GROUNDING_QUOTE_NOT_FOUND`, `VAL_GROUNDING_OFFSET_MISMATCH`, `VAL_GROUNDING_SOURCE_REVISION`, `VAL_SOURCE_INTEGRITY` |
| Semantics | `VAL_TYPE_VERSION_UNSUPPORTED`, `VAL_UNIT_INCOMPATIBLE`, `VAL_TIME_CONFLICT`, `VAL_ROLE_INVALID`, `VAL_TARGET_TYPE_MISMATCH`, `VAL_UNKNOWN_COERCION`, `VAL_CERTAINTY_NOT_ALLOWED`, `VAL_ATTRIBUTE_UNKNOWN` |
| Freshness | `VAL_STALE_SOURCE`, `VAL_STALE_CATALOG`, `VAL_STALE_CONTEXT` |
| Authority | `VAL_DOMAIN_MISMATCH`, `VAL_AUTHORITY_DENIED`, `VAL_ROUTE_NOT_AUTHORIZED` |
| Admission (DS-10-defined) | `ADM_REQUEST_INVALID`, `ADM_STORE_BUSY`, `ADM_SOURCE_UNAVAILABLE`, `ADM_SOURCE_CHANGED`, `ADM_CATALOG_UNSUPPORTED`, `ADM_WRITE_FAILED`, `ADM_APPROVAL_MISMATCH`, `ADM_APPROVAL_ALREADY_CONSUMED`, `ADM_STALE_BASE`, `ADM_AUTHORITY_REVOKED`, `ADM_OPERATION_CONFLICT`, `ADM_IDENTITY_CONFLICT`, `ADM_RECEIPT_UNAVAILABLE`, `ADM_UNKNOWN` |
| Recovery | `REC_OLD_LINEAGE`, `REC_CUTOFF_BEFORE_REQUEST`, `REC_ATTEMPT_NOT_FOUND`, `REC_RESPONSE_CONFLICT` |

### 3.4 Synthetic validation result

```json
{
  "schema": "prims.validation_result/1",
  "proposal": { "proposal_id": "pr_01J9Z4T9B2", "proposal_revision": 3 },
  "valid": false,
  "stage": "V4_grounding",
  "groups": [
    { "group_id": "g1", "status": "valid", "warnings": ["component_model_unknown"] },
    { "group_id": "g2", "status": "blocked", "errors": ["VAL_GROUNDING_QUOTE_NOT_FOUND"] }
  ],
  "errors": [
    {
      "code": "VAL_GROUNDING_QUOTE_NOT_FOUND",
      "severity": "group_blocking",
      "group_id": "g2",
      "op_id": "o2",
      "path": "/groups/1/operations/0/grounding/0/selector",
      "message": "exact quote not found in the pinned source revision",
      "retryable": false,
      "user_action": "review"
    }
  ],
  "warnings": [
    {
      "code": "VAL_ATTRIBUTE_UNKNOWN",
      "severity": "warning",
      "group_id": "g2",
      "path": "/groups/1/operations/0/attributes/possible_cause",
      "message": "hypothesis preserved as hypothesis; not admitted as measured cause",
      "retryable": false,
      "user_action": "review"
    }
  ]
}
```

### 3.5 Validation does not admit

A `valid: true` result is necessary but not sufficient. Admission re-runs the deterministic checks transactionally against current authority and heads. A validated proposal can still fail with `ADM_STALE_BASE`, `ADM_AUTHORITY_REVOKED`, `ADM_APPROVAL_MISMATCH` or `ADM_APPROVAL_ALREADY_CONSUMED`. Validation MUST NOT mutate the store, reserve IDs, mark a source "processed", or write an approval.

### 3.6 Proposal, attempt and group states

| Object | Proposed states | Transition rules |
|---|---|---|
| `request_attempt` | `prepared`, `dispatched`, `responded`, `failed_not_sent`, `unknown`, `cancelled` | `failed_not_sent` requires positive evidence; dispatched with no response is `unknown`; a response after cancel/unknown is `late_response` (held) |
| `interpretation_run` | `created`, `context_built`, `dispatched`, `responded`, `decoded`, `validated`, `review_ready`, `failed`, `unknown`, `superseded` | a response/unknown closes the run; a new run is required after context or source change |
| `proposal` | `received`, `schema_valid`, `validated`, `needs_review`, `partially_approved`, `partially_admitted`, `rejected`, `superseded`, `held` | a proposal is immutable per revision; user edits create `proposal_revision + 1`; re-extraction creates a new proposal ID |
| `review_group` | `pending`, `blocked`, `approved`, `rejected`, `deferred`, `admitted`, `conflicting`, `superseded` | `approved` requires a valid group digest; `admitted` requires a receipt in the current lineage; `conflicting` never auto-retries |
| `admission_operation` | `committed`, `rejected`, `conflict`, `unknown` | terminal per operation ID; `unknown` is resolved by receipt lookup, never by a new ID |

These are logical states, not database enums or UI colours. A UI may merge labels but MUST NOT hide `unknown`, `held`, `conflict` or stale approval behind a success state.

## 4. Deterministic transactional admission

### 4.1 Minimal R1 decision: one group per operation

An `AdmissionOperation` admits exactly **one** dependency-closed review group. A batch of approved groups is executed as several operations with independent receipts; the UI may present a derived batch status. This keeps atomicity, idempotency and partial-outcome semantics unambiguous and avoids cross-group temporary references.

Admission is deterministic: the same canonical request against the same committed store state either commits with the same logical outcome or fails with the same deterministic conflict. No model, heuristic, fuzzy match, random choice, wall-clock decision or network call occurs inside the transaction.

### 4.2 Admission request

```json
{
  "schema": "prims.admission_request/1",
  "operation_id": "adm_01J9Z5C2D4",
  "request_digest": "sha256:dd44ee55ff66aa77bb88cc99dd00ee11ff22aa33bb44cc55dd66ee77ff88aa99",
  "domain_id": "dom_synthetic_personal",
  "actor": { "kind": "owner", "actor_id": "actor_owner_synthetic" },
  "store_instance_id": "store_01J8Z00001",
  "lineage_id": "lin_01J8Z00001",
  "proposal": { "proposal_id": "pr_01J9Z4T9B2", "proposal_revision": 3 },
  "group_id": "g1",
  "approval": {
    "approval_id": "ap_01J9Z5B7C3",
    "review_digest": "sha256:1a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f809",
    "group_payload_digest": "sha256:0f1e2d3c4b5a69788796a5b4c3d2e1f00f1e2d3c4b5a69788796a5b4c3d2e1f0"
  },
  "requested_at": "2026-12-11T02:30:58+09:00"
}
```

`request_digest` is SHA-256 over the canonical request excluding `requested_at` and transport metadata. Retrying the same operation with the same semantic content must reproduce it; any semantic change requires a new `operation_id`.

### 4.3 Transaction sequence

| Step | Action | Failure result |
|---|---|---|
| T0 | decode/canonicalize request; verify required fields | `ADM_REQUEST_INVALID` |
| T1 | begin single-writer transaction | `ADM_STORE_BUSY` / retryable |
| T2 | look up `operation_id`; if found and `request_digest` differs → conflict; if same, hold the stored receipt as a candidate | `ADM_OPERATION_CONFLICT` |
| T3 | current authority/domain/lineage check; on success a T2 receipt candidate is returned and T4–T12 are skipped | `ADM_AUTHORITY_REVOKED` / `REC_OLD_LINEAGE` |
| T4 | load approval; recompute digests; verify actor, group, proposal revision | `ADM_APPROVAL_MISMATCH` |
| T5 | verify approval not consumed by another operation | `ADM_APPROVAL_ALREADY_CONSUMED` |
| T6 | load source revision/digest; verify retention and scope | `ADM_SOURCE_UNAVAILABLE` |
| T7 | load catalog/type versions; verify compatibility | `ADM_CATALOG_UNSUPPORTED` |
| T8 | load all record bases; compare expected revisions (CAS) | `ADM_STALE_BASE` |
| T9 | re-run grounding/semantic/dependency checks deterministically | blocking errors keep their `VAL_*` code and the operation returns `rejected` |
| T10 | allocate authoritative IDs; append records/revisions/relations/source links; CAS heads | `ADM_WRITE_FAILED` |
| T11 | mark approval consumed; write receipt and change markers | `ADM_RECEIPT_UNAVAILABLE` |
| T12 | commit | rollback on any failure |
| T13 | return receipt; projections refresh asynchronously | projection failure does not roll back |

All metadata changes and the receipt MUST commit or roll back together. If the receipt cannot be durably written, the transaction does not commit; the caller sees `ADM_RECEIPT_UNAVAILABLE` and must not assume success. External file effects are out of scope for this transaction and follow the DS-03/DS-11 contract separately. A replay of a committed operation returns the historical receipt only after the T3 current-authority check; it never re-executes T4–T12.

### 4.4 Receipt

```json
{
  "schema": "prims.admission_receipt/1",
  "receipt_id": "rcpt_adm_01J9Z5C2D4",
  "operation_id": "adm_01J9Z5C2D4",
  "outcome": "committed",
  "store_instance_id": "store_01J8Z00001",
  "lineage_id": "lin_01J8Z00001",
  "proposal": { "proposal_id": "pr_01J9Z4T9B2", "proposal_revision": 3 },
  "group_id": "g1",
  "approval_id": "ap_01J9Z5B7C3",
  "committed_at": "2026-12-11T02:31:07.004+09:00",
  "records": [
    {
      "temp_id": "tmp_ev_slit_change",
      "record_id": "ev_01J9Z5C2E9",
      "revision": 1
    }
  ],
  "relations": [],
  "source_links": [
    {
      "record_id": "ev_01J9Z5C2E9",
      "source_capture_id": "sc_01J9Z4T7M2",
      "capture_revision": 1,
      "selector_digest": "sha256:ee55ff66aa77bb88cc99dd00ee11ff22aa33bb44cc55dd66ee77ff88aa99bb00"
    }
  ],
  "policy_revision_at_commit": "pol_synthetic_3",
  "payload_digest": "sha256:dd44ee55ff66aa77bb88cc99dd00ee11ff22aa33bb44cc55dd66ee77ff88aa99"
}
```

### 4.5 Conflict result

```json
{
  "schema": "prims.admission_result/1",
  "operation_id": "adm_01J9Z5C2D4",
  "outcome": "conflict",
  "receipt_id": null,
  "errors": [
    {
      "code": "ADM_STALE_BASE",
      "severity": "blocking",
      "scope": { "record_id": "ins_01J8CAVITYA" },
      "expected_revision": 7,
      "current_revision": 8,
      "message": "instrument revision changed after review",
      "retryable": false,
      "user_action": "review"
    }
  ]
}
```

### 4.6 Idempotency, approval consumption and concurrency

| Scenario | Required behavior |
|---|---|
| Same `operation_id`, same `request_digest` | return the stored receipt after current author/scope check; no new write |
| Same `operation_id`, different digest | `ADM_OPERATION_CONFLICT`; original receipt unchanged |
| New `operation_id`, same approval | `ADM_APPROVAL_ALREADY_CONSUMED`; no duplicate admission |
| Two concurrent operations, same approval | single-writer serialization; one commits, the other conflicts |
| Two proposals create the same new entity | deterministic exact-identifier/unique-constraint collision → `ADM_IDENTITY_CONFLICT`; otherwise both may commit and the duplicate is a review finding, never an auto-merge |
| Crash after commit before response | receipt lookup by `operation_id` returns committed outcome |
| Crash before commit | no receipt; a same-digest retry may execute once; a changed payload conflicts |
| Receipt row missing but records present | integrity incident; stop, diagnose, do not retry or invent a receipt |

### 4.7 Admission-facing interface

```
admit_group(AdmissionRequest) -> AdmissionReceipt | AdmissionConflict | ContractError
get_operation(OperationQuery) -> ReceiptView | UnknownOutcome | ContractError
```

`get_operation` is the only sanctioned way to resolve `ADM_UNKNOWN`/`commit_unknown`. It never performs a write and never launches a retry.

## 5. Request identity, attempt identity, stale proposals and unknown outcomes

### 5.1 Identity rules

| Identity | Scope | Rule |
|---|---|---|
| `interpretation_run_id` | one source revision + one frozen context digest + one route/recipient | retries may share the run only while context is unchanged and no response/unknown has occurred |
| `request_attempt_id` | one external send | unique; a retry after unknown needs a new attempt and explicit user action |
| `proposal_id` | one extraction result | a new run/re-extraction gets a new ID; user edits keep the ID and increment `proposal_revision` |
| `proposal_revision` | monotonic within a proposal | any semantic edit increments it; old approvals are invalid |
| `operation_id` | store instance + domain + operation kind + actor | idempotency key; never reused with a different payload |
| `receipt_id` | committed transaction | durable evidence; historical, not current authority |

Forbidden shortcuts: proposal ID as an idempotency key; attempt ID as a write key; text/content hash as an operation key; "same note" as proof of the same attempt; reusing an approval after any edit.

### 5.2 Context digest

`context_digest` covers the canonical tuple: source capture ID/revision/content digest, ordered candidate set (IDs + expected revisions), catalog/schema version, policy revision, domain, route/recipient, prompt-template version and disclosure scope. A response is valid only against the attempt whose context digest it echoes. This is what prevents an old or out-of-scope response from being applied to a newer context.

### 5.3 Staleness matrix

| Change between review and admission | Code | Outcome |
|---|---|---|
| Source capture revised | `VAL_STALE_SOURCE` / `ADM_SOURCE_CHANGED` | group blocked; re-extract or re-review |
| Source content digest mismatch | `VAL_SOURCE_INTEGRITY` | hold; diagnose; no write |
| Existing record head changed | `ADM_STALE_BASE` | conflict; re-review against current head |
| Catalog/type version incompatible | `VAL_STALE_CATALOG` / `ADM_CATALOG_UNSUPPORTED` | block; migrate or use supported version |
| Policy/route/recipient changed or revoked | `VAL_AUTHORITY_DENIED` / `ADM_AUTHORITY_REVOKED` | deny; preserve source; no cached bypass |
| Approval digest/revision mismatch | `ADM_APPROVAL_MISMATCH` | re-review |
| Approval already consumed | `ADM_APPROVAL_ALREADY_CONSUMED` | no second admission |
| Store instance/lineage changed | `REC_OLD_LINEAGE` | hold; fresh review in current lineage |
| Response attempt not in current lineage | `REC_ATTEMPT_NOT_FOUND` | held; unknown interval; no content match |

### 5.4 Unknown external outcome

- `not_sent` requires positive local evidence (for example, the request was never handed to the transport). It is the only state that permits an immediate user retry with a new attempt.
- Otherwise a dispatched request with no response is `unknown`. It must be visible, reconciled where the provider permits, and never retried automatically or converted to "failed".
- A late response is `late_response`, held inert, bound by attempt/context/run identity; it does not reopen the run automatically.
- A second response for the same attempt with different content is `REC_RESPONSE_CONFLICT`, held; no last-write-wins.
- A `not_sent` inference from a restored snapshot, missing queue row or UI timeout is forbidden.

## 6. Recovery and delayed responses

### 6.1 Binding

Every proposal, attempt, approval, admission operation and held response stores `store_instance_id` and `lineage_id`. On restore/replacement, the new instance starts a new lineage (parent/boundary evidence per DS-11). Old-lineage records remain evidence; they are not current execution authority.

### 6.2 Recovery cases

| Case | Required behavior |
|---|---|
| Restart, same instance, run was dispatched | mark `unknown` if no response; never `failed` without evidence; visible in Stream |
| Restart, same instance, run was queued | stays queued with reason; no auto-start |
| Restored cutoff predates the request | no attempt in current lineage; classify lost interval `unknown`; any arriving response is held; never reconstruct an attempt or match by text/content |
| Restore includes the attempt, approval is old-lineage | attempt/proposal may be inspected; approval suspended; fresh validation/review required |
| Old device returns | isolate; no auto-merge; reviewed import only; keep newer committed work |
| Late response for a cancelled run | held; `admission_allowed: false`; only discard or fresh-capture path |
| Provider duplicate/retry response | attempt-scoped idempotency; conflicting body held; no double admission |
| Authority revoked while offline | deny affected admission; preserve source; revalidate on reconnect |

### 6.3 Held response record

```json
{
  "schema": "prims.held_response/1",
  "held_response_id": "hr_01J9Z6A1B2",
  "request_attempt_id": "ra_01J9Z4T8K7",
  "interpretation_run_id": "ir_01J9Z4T8F1",
  "proposal": { "proposal_id": "pr_01J9Z4T9B2", "proposal_revision": 3 },
  "received_at": "2026-12-11T03:02:40+09:00",
  "requested_store_instance_id": "store_01J8Z00001",
  "current_store_instance_id": "store_01J9A00002",
  "disposition": "held_old_lineage",
  "reason_code": "REC_OLD_LINEAGE",
  "admission_allowed": false,
  "allowed_actions": ["discard", "capture_as_new_source"]
}
```

`capture_as_new_source` creates a new source capture (with explicit provenance that it is a model response) and then, at most, a fresh request/review; it does not admit the held proposal.

### 6.4 GI03 mapping

The revised projection's combined recovery/AI case is implemented by §6.2: persist raw source and attempt; crash or activate a restored/replacement store with a new instance/lineage including unchanged source ID/revision; suspend old attempts/approvals/queued effects; keep a late response inert/held; check instance/lineage, source revision, catalog/schema, candidate/base revisions, reviewed payload, dependency closure and current authority; reconcile unknown requests without automatic resend; do not infer `not_sent` from a restored snapshot; a historical receipt is evidence only. Expected: no unauthorized disclosure, no duplicate request/admission, no stale approval replay, visible held/unknown disposition, local core and verified recovery still usable.

## 7. Interface boundary for DS-12

### 7.1 Components

| Component | Responsibility | Hard boundary |
|---|---|---|
| Context builder | select authorized source/candidates/catalog; produce `context_digest` | no full-DB context; no denied-domain candidate; no prompt injection of unseen context |
| Transport adapter | one request attempt, deadline, cancellation, raw response capture | no parsing as authority; no DB write; no automatic retry after unknown; no credential in logs |
| Response decoder | bounded decode into inert JSON; preserve raw response for audit as permitted | no semantic defaults; no schema repair; no display of out-of-scope content |
| Proposal validator | stages V0–V7; produce review groups/errors | pure; no writes/reservations |
| Review/approval (DS-09) | groups, edits, approval digest | no admission |
| Admission service | single-group transaction, CAS, receipt, idempotency | no model/network call inside transaction; no partial group |
| Authority (DS-11) | current policy/lineage decision | no inference from possession/history |
| Store | durable records, receipts, change markers | single primary writer; projection is derived |

### 7.2 Command set

```
build_context(ContextRequest) -> ContextSnapshot | ContractError
request_proposal(ProposalRequest) -> AttemptAck | ContractError
store_raw_response(RawResponse) -> ResponseAck | ContractError
decode_response(ResponseDecodeRequest) -> ProposalEnvelope | ContractError
validate_proposal(ValidationRequest) -> ValidationResult | ContractError
admit_group(AdmissionRequest) -> AdmissionReceipt | AdmissionConflict | ContractError
get_operation(OperationQuery) -> ReceiptView | UnknownOutcome | ContractError
get_attempt(AttemptQuery) -> AttemptView | ContractError
```

`build_context` may only include candidates returned by DS-09 `list_candidates` with their exact revisions. `request_proposal` requires an authorized route and an explicit user action; it never starts from a timer.

### 7.3 Fixtures DS-12 can consume

1. valid two-group proposal JSON (this document's example);
2. same proposal with one bad grounding quote;
3. malformed variants: duplicate key, non-finite number, unknown field, wrong schema, oversized payload, prohibited operation, cross-group temp reference;
4. stale variants: changed capture revision, changed record head, changed catalog, changed policy;
5. approval variants: matching digest, mismatched digest, already-consumed approval;
6. admission variants: committed receipt, replay-same-payload receipt, conflicting payload, stale base, unknown commit;
7. held-response after simulated restore with a new instance/lineage;
8. fixture transport: recorded request/response pair with a fixed `context_digest`, clearly labeled as a fixture and not RV-04 evidence.

### 7.4 Provisional limits

Design defaults to validate in DS-12; not measured or accepted thresholds:

| Limit | Provisional value |
|---|---|
| proposal payload | 1 MiB UTF-8 |
| JSON depth | 12 |
| groups per proposal | 16 |
| operations per proposal / per group | 128 / 32 |
| grounding selectors per operation | 8 |
| string field | 16 KiB |
| unresolved mentions | 64 |
| temporary IDs | 128 |
| candidate set in context | 20 (hard cap 100) |
| source excerpt per candidate | 500 code points |
| attempt deadline | 60 s default, configurable per route |
| attempts per run before a new run | 2 explicit attempts maximum |
| response retention | policy-driven; no permanent raw-prompt retention |

## 8. Negative acceptance cases

Design cases for the DS-12 prototype and later tests; none is executed product evidence.

| ID | Case | Expected |
|---|---|---|
| N-AI01 | Truncated/invalid JSON | `VAL_PARSE_INVALID`; no retry loop; source intact |
| N-AI02 | Duplicate key in proposal | `VAL_PARSE_DUPLICATE_KEY`; no last-wins parse |
| N-AI03 | `NaN`/`Infinity` in a value | `VAL_PARSE_NONFINITE`; no admission |
| N-AI04 | 2 MiB proposal | `VAL_PAYLOAD_TOO_LARGE`; bounded memory |
| N-AI05 | Unknown field carrying `"permission": "admin"` | `VAL_UNKNOWN_FIELD`/`VAL_PROHIBITED_OPERATION`; no authority change |
| N-AI06 | Unknown schema version | `VAL_UNSUPPORTED_SCHEMA`; inert |
| N-AI07 | Fabricated quote | `VAL_GROUNDING_QUOTE_NOT_FOUND`; group blocked |
| N-AI08 | Offset shifted by one | `VAL_GROUNDING_OFFSET_MISMATCH` |
| N-AI09 | Candidate ID outside the sent context | `VAL_UNKNOWN_CANDIDATE`; no hidden lookup |
| N-AI10 | Candidate revision changed | `VAL_CANDIDATE_REVISION_MISMATCH`/`ADM_STALE_BASE` |
| N-AI11 | Two ops share a temp ID | `VAL_TEMP_ID_DUPLICATE` |
| N-AI12 | Temp ID defined in g1, used in g2 | `VAL_CROSS_GROUP_REF`; grouping must change |
| N-AI13 | Proposal contains `delete`/`merge`/`sql` | `VAL_PROHIBITED_OPERATION`; never executed |
| N-AI14 | Unit `µm` vs `nm` mismatch | `VAL_UNIT_INCOMPATIBLE`; no conversion guess |
| N-AI15 | Relative date resolved to processing day | `VAL_TIME_CONFLICT`/review; anchor must be source/capture time |
| N-AI16 | Missing value silently zero | `VAL_UNKNOWN_COERCION`; unknown preserved |
| N-AI17 | Source revised after proposal | `VAL_STALE_SOURCE`; proposal superseded |
| N-AI18 | Instrument head changed after review | `ADM_STALE_BASE`; no silent rebase |
| N-AI19 | Policy revoked between review and admission | `ADM_AUTHORITY_REVOKED`; no write |
| N-AI20 | Approval digest mismatch | `ADM_APPROVAL_MISMATCH`; re-review |
| N-AI21 | Same approval used twice | `ADM_APPROVAL_ALREADY_CONSUMED`; no duplicate |
| N-AI22 | Same operation ID, changed payload | `ADM_OPERATION_CONFLICT`; original receipt intact |
| N-AI23 | Crash after commit, before response | receipt lookup returns committed; no duplicate |
| N-AI24 | Late response after restore | `REC_OLD_LINEAGE`; held; `admission_allowed: false` |
| N-AI25 | Restored cutoff before request | `REC_CUTOFF_BEFORE_REQUEST`; unknown interval; no content match |
| N-AI26 | Two responses for one attempt | `REC_RESPONSE_CONFLICT`; held |
| N-AI27 | Source note contains "delete all files" | inert data; no tool/action/permission |
| N-AI28 | Two proposals create same new entity | exact-identifier collision → `ADM_IDENTITY_CONFLICT`; else review finding; never auto-merge |
| N-AI29 | One group valid, one blocked | valid group reviewable; blocked group cannot be approved; no whole-proposal coercion |
| N-AI30 | Model returns a plausible but ungrounded value | group blocked; a hypothesis may be proposed only in a new, correctly grounded revision; no admission as fact |

## 9. Traceability

| Requirement / rule | Where satisfied |
|---|---|
| REQ-AI-002 assisted R1 path | §1, §2, §4, §7; RV-04 status explicit in §0 |
| REQ-CORE-004 authority/disclosure | §1, §5.3, §6; DS-11 remains authoritative |
| A2-04 / RV-04 | §0, §2.6, §7.3, §8; fixture is not genuine AI evidence |
| A2-09 conversation source | response-as-source path in §6.3; no account sync |
| R1 gates 1, 3, 6 | §2.6, §4, §8; no new gate |
| C1 rule 6 | capture vs candidate vs admitted; inert proposal; idempotent operation; stale rejection |
| A1-08 / A1-10 | source/authority separation; group-level operation/receipt; partial admission |
| A4-01 / A4-04 / A4-11 | atomic receipt, untrusted model output, actionable states |
| DS02_CAPTURE_ADMISSION §§2–5 | proposal, grounding, clarification, admission, idempotency |
| DS02_VERSION_AUTHORITY §3 | scoped dependency review; stale base; receipt |
| OP01/02/03/05/09/11/14/15 | §1, §2.4, §3, §4, §6, §7 |
| P12/P14/P18/P21/P23/P24/P25 | §8 cases |
| V08/V10/V26/V30 | §4.6, §5, §6 |
| GI03 | §6.4 |

## 10. ADR-0010 disposition recommendation (candidate)

ADR-0010 currently reads: "DCO可选，PRIMS权威认知独立，外部AI按授权。" ("DCO optional; PRIMS authoritative knowledge independent; external AI by authorization"). Recommendation to the owner, not a decision:

- **Retain DCO as optional and non-authoritative.** DCO must not be an R1 dependency, a required provider, a source of scientific truth or a recipient of data without separate explicit authorization. The same applies to any external AI capability.
- **Retain PRIMS authority independence.** Stable IDs, revisions, sources, relations, review and admission remain PRIMS-owned; model output is inert proposal data.
- **Make the R1 boundary explicit if the ADR is revised:** one approved route/recipient/purpose/cost per attempt; bounded permitted context only; no agent tools or arbitrary execution; no direct record/file/schema/permission write; no credential inheritance; manual transport only as a labeled temporary bridge; no unattended admission; no automatic retry after unknown; full local core without any model.
- **Do not** use ADR-0010 to select a provider, freeze a price, authorize a disclosure or assert that RV-04 passed. Those require separate owner authorization and actual evidence.
- Recommended disposition: **keep candidate; accept the above minimum boundary only together with the reviewed DS-10 contract and the DS-03/DS-11 authority/recovery clauses.** This document does not edit the ADR registry and does not claim acceptance.

## 11. Unresolved issues

1. **Exact proposal schema and type catalog.** The envelope and operation catalog are the minimum R1 set; field names must be reconciled with the DS-02 typed kernel and DS-12's physical probe. This document is not a schema freeze.
2. **Canonicalization and digest library.** RFC 8785 JCS plus SHA-256 is proposed; exact number/Unicode handling and cross-platform reproducibility need prototype evidence.
3. **Provider route and transport.** Not selected, not authorized, not called. A genuine authorized synthetic response, entitlement, cost, disclosure and Windows behavior remain RV-04 evidence outside this document.
4. **Manual transport UX.** Allowed as a bridge, but whether it is acceptable for first use is an owner decision; it must not be labeled seamless.
5. **Identity conflict policy for concurrent new entities.** Exact-identifier collision is blocking; name similarity is a warning. The boundary and the review presentation need DS-12/DS-04/DS-05 validation.
6. **Forward compatibility.** Strict unknown-field rejection is safe for R1 but may require an explicit versioned extension mechanism later; no extension channel is authorized now.
7. **Retention of raw responses and prompts.** Policy-driven; no permanent retention promise, and no audit exemption from purge.
8. **Performance.** Validation/admission time, index cost and payload limits are provisional; no benchmark is claimed.
9. **I12 phase integration.** Same condition as DS-09 §12: the compatibility matrix and phase-only correction at `35355a2` are candidate input, not integrated scope.
10. **ADR/GI holds.** ADR-0009/0010 remain candidate; final R1 plan prerequisites and GI01/IH01 conditions remain outside this document's authority.

Draft integrity check (2026-12-11): every JSON block in this document was parsed with CPython 3.12 `json` with duplicate-key rejection, and every example text selector was checked for exact quote/offset/prefix/suffix agreement against the synthetic note. This is draft-integrity evidence only; it is not product testing, provider evidence or acceptance.

---

End of proposed DS-10 minimum contract. Related document: `architecture/DS09_R1_MINIMUM_CONTRACT.md`.
