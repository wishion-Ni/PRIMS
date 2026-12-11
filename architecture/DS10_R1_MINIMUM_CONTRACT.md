# DS-10 R1 minimum contract — V1 wire envelope, catalog-typed semantics, validation and admission

Status: **proposed V1 candidate design contract (DS-10-A01)**, not accepted architecture, not implementation, not task acceptance, not an ADR disposition and not RV-04 evidence. Public-synthetic only. Revised from the D-R02 reconciliation; Intelligence lane remains at `e10b77564872836d3c60ae0797212bde783985f3`.

| Basis | Exact value |
|---|---|
| Starting contract HEAD | `e10b77564872836d3c60ae0797212bde783985f3` |
| Core reviewed input | `4262fbb04acf0da7c8768c295f2994da189e8fce` (123/123 prototype tests independently rerun) |
| Domain reviewed input | `ac5f559f72284de0795e22d54517e5c6dfccd858` (DS-04/05/07) |
| IH01 repair | `35355a2bc2b7f811e3b7887ff0df8f748e264859` |
| Coordination | `c59e811068694ba61d91e1cb442d040a43986aa8` |
| Claim | Package D, DS-09-A01 / DS-10-A01, `reserved_authorized` |
| Authorized paths | the two contract files only |

C-F01 is not present in the inspected refs; its dependency is recorded in §12, not replaced by an invented artifact.

## 0. V1 decisions and status

| Item | Status |
|---|---|
| DS-01 scope and six gates | accepted historical |
| DS-02 logical kernel / ADR-0006 | accepted at logical level |
| Narrow RV-04 | candidate phase amendment, not integrated |
| This contract | proposed V1 candidate |
| ADR-0010 | candidate; §13 recommendation only |
| Physical schema / migration | not frozen; DS-12 owns it |
| Provider, route, cost, real data | not authorized or exercised |

V1 uses the small prototype envelope, two AI operations, catalog-typed semantic profiles, trusted local metadata, a local canonicalization profile, stable group identity and terminal admission. It does not implement the richer D-R02 envelope fields (`proposal_id`, `proposal_revision`, `interpretation_run_id`, `request_attempt_id`, `context`, `producer`, `base` in the model payload), the five extra DS-10 operations, or a provider transport.

## 1. Position, authority and disclosure

A proposal is **inert untrusted data**. It is not a record, truth, permission, instruction or receipt. Only validated, exactly approved, transactionally admitted records exist. Model output is untrusted at every layer.

The R1 boundary is one narrow round trip: build a bounded authorized context; persist request/attempt and its context digest; dispatch through one approved route; receive a schema-versioned proposal; validate locally without writing; review independent groups; admit one dependency-closed group per operation; store an authoritative receipt.

Explicit exclusions: agent tools, state-mutating function calls, SQL/shell/file execution, model-selected permissions, multi-provider routing, automatic fallback, DCO dependency, embeddings/vector recall (RV-05), Zotero mutation (RV-06), unattended admission, hidden background calls and real research data. A manual transport bridge is an explicitly labeled temporary bridge, not evidence of a seamless integrated UX.

Disclosure rules: the route, recipient, purpose and data scope are recorded before send and rechecked at dispatch. Only the pinned source revision, full catalog definition, bounded candidate snapshot and declared context may leave the owner's boundary. No full database upload, drive scan, credential inheritance or unrelated project context. Credentials never appear in the repository, payload, export or routine logs. A model cannot grant authority, change scope, create policy or authorize a file effect.

**Actors are asserted, not authenticated.** The prototype compares an actor string; anyone who can open the store can claim any actor, and the store file is not access-controlled. V1 makes no security-boundary claim from this. Final R1 authority requirements are in DS-09 §7.4; the request owner and the authorized reviewer are separate roles.

## 2. V1 wire envelope

### 2.1 Exact envelope and trusted/model boundary

The model-owned payload has exactly these top-level keys:

`schema`, `request_id`, `source`, `domain_id`, `catalog_version`, `groups`, `unresolved`.

| Trusted local (service-owned) | Untrusted model-owned or model-echoed |
|---|---|
| request ID, attempt ID, source ID/revision/text hash, domain, catalog snapshot/digest, candidate IDs/revisions | `schema`, echoed `request_id`, echoed `source`, echoed `domain_id`, echoed `catalog_version` |
| proposal ID/revision, stable group ID, approval ID/digest, admission operation ID, receipt ID | groups, `group_key`, operations, temporary IDs, attributes, qualifiers, anchors, unresolved mentions |
| store ID/instance/lineage, actor/grant decision, timestamps, commit sequence | producer/model label, transport label, claimed base/authority, any claimed local ID or permission |
| validation status, group terminal state, receipt | any final record ID, approval, receipt, policy or catalog change |

Echoed binding fields are comparisons against trusted rows, never authority. Unknown fields at any level are rejected. No model field may assert a trusted identity or a scientific-version override.

### 2.2 Catalog profile

The catalog is trusted local metadata. It maps a wire `type` key to Domain `kind`, type version, attribute schema and relation profile. Domain-specific validation is mandatory; arbitrary strings are not a semantic escape hatch.

```json
{
  "version": "prims.catalog/1",
  "object_types": {
    "specimen": {
      "kind": "specimen",
      "type_version": 1,
      "attributes": { "material": "text", "note": "text" }
    },
    "instrument": {
      "kind": "instrument",
      "type_version": 1,
      "attributes": { "model": "text", "note": "text" }
    },
    "measurement_event": {
      "kind": "measurement_event",
      "type_version": 1,
      "attributes": {
        "occurred": "time",
        "attempt_count": "integer",
        "observation": "text"
      }
    },
    "configuration_change": {
      "kind": "configuration_change",
      "type_version": 1,
      "attributes": {
        "occurred": "time",
        "component": "text",
        "note": "text"
      }
    }
  },
  "relation_types": {
    "measured_specimen": {
      "subject": ["measurement_event"],
      "object": ["specimen"],
      "qualifiers": {
        "role": ["specimen"],
        "evidence_status": ["stated", "inferred", "pending"]
      }
    },
    "used_instrument": {
      "subject": ["measurement_event", "configuration_change"],
      "object": ["instrument"],
      "qualifiers": {
        "role": ["instrument"],
        "evidence_status": ["stated", "inferred", "pending"]
      }
    }
  }
}
```

This is a **narrow fixture catalog**, not full Domain coverage. C-F01 must verify the mapping to DS-04/05/07 `kind`, `TypeRef`, `TimeExpr`, `Qty`, `SrcRef` and `RoleBinding`. The catalog is versioned and hashed; the model sees it as disclosed context. A `text` slot is prose or a human label only; scientific quantity, time, role and epistemic semantics use typed kinds, never arbitrary strings.

### 2.3 Operations

Only two operations are permitted in V1.

`create_object`:

| Field | Rule |
|---|---|
| `op` | exactly `create_object` |
| `temp_id` | group-local unique non-empty string; resolves only inside that group |
| `type` | catalog key; no arbitrary type/version |
| `label` | non-empty text; human label, not identity |
| `attributes` | object keyed by catalog attributes; typed values only |
| `anchor` | `{start,end,quote}` exact code-point range in pinned source |

V1 attribute kinds: `text`; `integer` (exact JSON int, `abs(n) ≤ 2^53`, bool/float rejected); `time` (`{"kind":"instant|interval|relative|unknown", "literal"?, "anchor"?, "value"?, "offset"?, "precision"?, "status":"reported|measured|unknown"}` or exactly `{"unknown":true}`, preserving the literal and reported precision); `quantity` (`{definition, value: decimal string matching ^-?(0|[1-9][0-9]*)(\.[0-9]+)?$, unit?, status:"known|unknown"}`, no binary float); `enum` (declared values); `unknown` (`{"unknown":true}` exactly). Negative integers and NUL are permitted only if the Domain catalog later restricts them; V1 does not invent ranges. `time` never converts a relative literal into a guessed absolute time; `quantity` never applies a default unit, definition or precision.

`add_relation`:

| Field | Rule |
|---|---|
| `op` | exactly `add_relation` |
| `rel_type` | catalog relation key |
| `subject`, `object` | `{temp_id}` created in this group, or `{existing_id, expected_revision}` from the authorized candidate snapshot |
| `qualifiers` | catalog-defined; V1 minimum `role` and `evidence_status`; optional catalog-defined quantity/time |
| `anchor` | exact source quote range |

Endpoint revision semantics: `existing_id` must be in the request candidate snapshot with the same `expected_revision`; a changed current revision blocks only the referring group. A `temp_id` must be created in the same group. No cross-group references. No `depends_on`. Relations are binary; an n-ary event is represented by one relation per participant role. Whether that is sufficient for DS-04 Event/RoleBinding is a C-F01 verification item.

`unresolved` items keep `mention`, `anchor`, `reason`, `candidate_ids`; candidates must be in the snapshot. Unknowns are explicit; no fabricated quote, date, unit, identity or cause.

### 2.4 Anchors and types

Anchors are exact code-point ranges over the stored source text, no normalization. `start`/`end` are exact integers; `0 <= start < end <= len(text)`; `quote == text[start:end]`. A fabricated quote or offset is rejected; a missing anchor blocks the group. Literal source text, reported time text and reported precision are retained; canonical numeric representation is separate.

### 2.5 Synthetic proposal fixture

```json
{
  "schema": "prims.proposal/1",
  "request_id": "req_syn_001",
  "source": {
    "source_id": "src_syn_001",
    "revision": 1,
    "text_sha256": "sha256:7c9ec2d066014cffcc1b41dc927af8426f3cb49beacd959d786ce063c05712c0"
  },
  "domain_id": "dom_synthetic_personal",
  "catalog_version": "prims.catalog/1",
  "groups": [
    {
      "group_key": "g1",
      "summary": "记录测量事件与样品、仪器关系",
      "operations": [
        {
          "op": "create_object",
          "temp_id": "tmp_measure",
          "type": "measurement_event",
          "label": "synthetic measurement event",
          "attributes": {
            "occurred": {
              "kind": "relative",
              "literal": "昨天",
              "anchor": "2026-12-10",
              "precision": "day",
              "status": "reported"
            },
            "attempt_count": 3,
            "observation": { "unknown": true }
          },
          "anchor": { "start": 0, "end": 2, "quote": "昨天" }
        },
        {
          "op": "add_relation",
          "rel_type": "measured_specimen",
          "subject": { "temp_id": "tmp_measure" },
          "object": { "existing_id": "sm_syn_ga2o3_film", "expected_revision": 4 },
          "qualifiers": { "role": "specimen", "evidence_status": "stated" },
          "anchor": { "start": 15, "end": 17, "quote": "3次" }
        },
        {
          "op": "add_relation",
          "rel_type": "used_instrument",
          "subject": { "temp_id": "tmp_measure" },
          "object": { "existing_id": "ins_syn_spectrometer_a", "expected_revision": 7 },
          "qualifiers": { "role": "instrument", "evidence_status": "stated" },
          "anchor": { "start": 3, "end": 7, "quote": "光谱仪A" }
        }
      ]
    },
    {
      "group_key": "g2",
      "summary": "blocked fixture: fabricated anchor",
      "operations": [
        {
          "op": "create_object",
          "temp_id": "tmp_bad",
          "type": "configuration_change",
          "label": "synthetic blocked change",
          "attributes": {
            "occurred": { "unknown": true },
            "component": "狭缝",
            "note": { "unknown": true }
          },
          "anchor": { "start": 0, "end": 11, "quote": "换了 20 µm 狭缝" }
        }
      ]
    }
  ],
  "unresolved": [
    {
      "mention": "表面污染",
      "anchor": { "start": 29, "end": 33, "quote": "表面污染" },
      "reason": "source states a possibility, not a measured cause",
      "candidate_ids": []
    }
  ]
}
```

### 2.6 Operation sufficiency and C-F01 counterexamples

`create_object` + `add_relation` + catalog types/qualifiers are sufficient to express the narrow fixture: one measurement event, two qualified relations, explicit unknown and unresolved cause. They are **not proven sufficient for complete R1 Domain coverage**.

Counterexamples recorded for C-F01:

- Correcting an existing record/field with expected base requires a `revise_field`-style operation; V1 leaves correction to manual/service operations.
- Resolving an unresolved mention to an existing record requires `resolve_mention`; V1 retains it as `unresolved`.
- A source-only fact attached to an existing record with no new object may require `attach_source`; V1 uses a relation or a new object and does not prove every case.
- A true n-ary event with role qualifiers may exceed binary relation expressiveness; C-F01 must verify DS-04 Event/RoleBinding.
- Dataset/analysis/figure chains require Domain types and later operations/catalog entries.

No third operation is claimed necessary for narrow RV-04; no full coverage is claimed without C-F01.

## 3. Canonicalization, limits and fixture vectors

### 3.1 Profile and exact rules

Profile: `prims.canonical/python-sorted-json/1`. It is **not RFC 8785 JCS**, and no JCS conformance is claimed.

- UTF-8, no BOM; `ensure_ascii=False`; separators `,`/`:`; keys sorted by Unicode code point; no Unicode normalization; no duplicate keys; no unpaired surrogates; control characters JSON-escaped.
- Supported logical types: `null`, boolean, string, array, object, integer `|n| ≤ 2^53`.
- **No floating-point values in logical payloads.** Quantities use decimal strings plus definition/unit; Domain validates the decimal and preserves the reported literal/precision. A float in a typed numeric slot is rejected, never coerced.
- Errors: `CANON_UNSUPPORTED_TYPE`, `CANON_FLOAT_FORBIDDEN`, `CANON_INT_RANGE`, `CANON_DUPLICATE_KEY`, `CANON_SURROGATE`, `CANON_DEPTH`, `CANON_SIZE`. Canonicalization never repairs or normalizes valid content.

### 3.2 Digests and raw bytes

`digest(domain, value) = "sha256:" || SHA-256(domain_utf8 || "\n" || canonical_bytes(value))`.

Domain strings include `prims.capture.request/1`, `prims.catalog/1`, `prims.request.context/1`, `prims.proposal.payload/1`, `prims.review.group/1`, `prims.review.anchor/1`, `prims.approval/1`, `prims.admission.operation/1`, `prims.admission.receipt/1`.

Raw transport bytes use `raw_sha256 = "sha256:" || SHA-256(exact received bytes)`. It is separate from every logical digest, proves only byte identity, and does not authenticate the provider or authorize admission.

### 3.3 Limits

| Limit | V1 default |
|---|---|
| Capture text | 20,000 Unicode scalar values |
| Proposal payload | 64 KiB UTF-8 |
| String field | 4,000 code points |
| JSON depth / object keys / list items | 12 / 64 / 200 |
| Groups per proposal / operations per proposal / per group | 16 / 64 / 32 |
| Temporary IDs / unresolved mentions | 64 / 64 |
| Candidate snapshot / candidate page | 100 / default 20, maximum 50 |
| Integer | `abs(n) ≤ 2^53` |
| Decimal quantity string | 64 characters |

These are provisional V1 values; changing them requires a profile/contract version update and new vectors.

### 3.4 Fixed vectors

D-R02 vectors, independently recomputed and matched:

| Value | Canonical bytes | SHA-256 |
|---|---|---|
| `{"b":2,"a":1}` | `{"a":1,"b":2}` | `43258cff783fe7036d8a43033f830adfc60ec037382473548ac742b888292777` |
| `{"z":"é","a":"硅片"}` | `{"a":"硅片","z":"é"}` | `ee0da484ebc431702ee6193dbbc0b5c1bc269c2a874c4d69df1abdac9814683c` |
| `{"q":{"definition":"volume","value":"2.5","unit":"uL"}}` | `{"q":{"definition":"volume","unit":"uL","value":"2.5"}}` | `1725349e2961bffdd54fe049d2e5378d9f084664f32527a470634ac31208e9f6` |
| `prims.request.context/1` over `{"b":2,"a":1}` | `{"a":1,"b":2}` | `7be1313185e02e4619e0ba2e0fc34d0b38bb8e8cb6c2db5bd0c91fda45efaa6f` |

Negative vectors: duplicate key `{"a":1,"a":2}` → reject; `{"x":1.0}` → reject; `"\ud800"` → reject; `9007199254740993` → reject; invalid UTF-8 → reject; oversize/depth → reject.

### 3.5 Complete fixture manifest

Source text (synthetic): `昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。` (34 Unicode scalar values).

| Anchor | Start | End | Quote |
|---|---|---|---|
| event time | 0 | 2 | `昨天` |
| instrument | 3 | 7 | `光谱仪A` |
| specimen | 10 | 15 | `氧化镓薄膜` |
| count | 15 | 17 | `3次` |
| unresolved cause | 29 | 33 | `表面污染` |

| Fixture object | Digest domain | Recomputed value |
|---|---|---|
| Source literal, exact UTF-8 | raw text hash | `sha256:7c9ec2d066014cffcc1b41dc927af8426f3cb49beacd959d786ce063c05712c0` |
| Capture request (§3, DS-09) | `prims.capture.request/1` | `sha256:8d72976cd2fbd4caac1c14f5307f201721b53e50063b6748eec7d2a2be674357` |
| Catalog (§2.2) | `prims.catalog/1` | `sha256:6d520851a93fad8389fe1b895752e51ff6d7d264cc89938383db14b6ba146983` |
| Context (§6.2) | `prims.request.context/1` | `sha256:50dc433dc96d7af65716e85c94f2a0b4472bf49721db5a009bdc22ec579e1476` |
| Proposal payload (§2.5) | `prims.proposal.payload/1` | `sha256:0d65fcac18268bf1190df9b8f83e3c656a0125716e9f8c2a24fff95d3c77ed11` |
| Group `grp_syn_measure` / `g1` | `prims.review.group/1` | `sha256:2b49516c208e02a9a24b50795d54833d86d9283f264670292cac0384516003e7` |
| Group `grp_syn_config` / `g2` | `prims.review.group/1` | `sha256:ec2abee3a9e11451bd1f8b8bce6ff4b0bf0924bf9c3bb46bcb20a47ee7ae0510` |
| Approval `appr_syn_001` | `prims.approval/1` | `sha256:cdd79792f1e1bde855fac1def620d53eed416edeac60e9189312cf133e73b57e` |
| Operation `adm_syn_001` | `prims.admission.operation/1` | `sha256:a1aa85783a1137be30314e88cb858663085ec64b7c3f00a914965af613ca0667` |
| Receipt `rcpt_syn_001` | `prims.admission.receipt/1` | `sha256:028cb2967ebf1c69b260601ef767d34d54e1b0d91f0f8d15da99f2f550b07b91` |

Group binding is the exact object `{group_id, group_key, proposal_id, proposal_revision, context_digest, source, catalog_version, domain_id, base, group}`; `g1` has base `{ins_syn_spectrometer_a:7, sm_syn_ga2o3_film:4}`; `g2` has base `{}`. Approval/operation/receipt objects are exactly the examples in §5.5. All values are recomputable with the profile and domain formula; no placeholder hash is used. The approval binding digest excludes the mutable `status` and local `approved_at` fields; the example includes them for record shape only.

## 4. Validation scope

### 4.1 Envelope and group rules

- **Envelope fail-closed:** malformed/size/depth/duplicate-key/non-finite JSON, unknown top-level field, wrong schema, duplicate `group_key`, missing required field, `depends_on`/dependency field, wrong request/source/catalog/domain/instance/lineage, or global authority failure → no proposal. Denied/held as classified in §4.2.
- **Group independence:** each group resolves only its own `temp_id`s or the authorized candidate snapshot. V1 supports no cross-group dependency or `depends_on`. A cross-group reference blocks that group; no group becomes valid by borrowing another group's object.
- **Mixed groups:** a valid envelope with at least one valid group is stored with per-group statuses. Valid groups may be reviewed/admitted; blocked groups cannot be approved or admitted.
- **All blocked:** no reviewable proposal; held, attempt consumed, no proposal.
- **Actual trusted scope/authority inconsistency** (for example, a candidate snapshot that violates the request domain, or a request/instance that no longer matches): envelope denied/held. It is not a recoverable group syntax error and cannot be "fixed" by editing a group.
- **Existence:** out-of-context/hidden candidate IDs block the group with the same `GROUP_REF_NOT_IN_CONTEXT` as nonexistent IDs; the ID is not echoed to the reviewer.

### 4.2 Fault classification

| Fault | Scope | Result | Proposal stored | Attempt |
|---|---|---|---|---|
| Parse/size/depth/duplicate key/non-finite | envelope | `rejected/RESP_STRUCTURE` | no | consumed for response |
| Unknown field/schema/missing field/duplicate group key/`depends_on` | envelope | `rejected/RESP_SCHEMA` | no | consumed |
| Wrong request/instance/lineage/suspended request | envelope | `held/REQ_BINDING` | no | not parsed; state visible |
| Wrong source ID/revision | envelope | `held/REQ_SOURCE` | no | consumed |
| Source hash mismatch | envelope | `rejected/RESP_SOURCE_INTEGRITY` | no | consumed |
| Stale source/catalog | envelope | `held/REQ_CONTEXT_STALE` | no | consumed |
| Wrong domain | envelope | `rejected/RESP_DOMAIN` | no | consumed |
| Global authority absent/inconsistent | envelope | `denied/AUTH_NOT_FOUND_OR_DENIED` | no | no write |
| Unknown type/attribute/attribute kind | group | `blocked/GROUP_SEMANTIC` | yes if ≥1 valid | consumed |
| Bad anchor/quote/offset | group | `blocked/GROUP_ANCHOR` | yes if ≥1 valid | consumed |
| Unknown/hidden existing ID | group | `blocked/GROUP_REF_NOT_IN_CONTEXT` | yes if ≥1 valid | consumed |
| Candidate revision changed | group | `blocked/GROUP_STALE_BASE` | yes if ≥1 valid | consumed |
| Cross-group temp/cross-domain endpoint | group | `blocked/GROUP_INDEPENDENCE` / `GROUP_SCOPE` | yes if ≥1 valid | consumed |
| Duplicate temp ID | group | `blocked/GROUP_TEMP_DUPLICATE` | yes if ≥1 valid | consumed |
| All groups blocked | proposal | `held/NO_REVIEWABLE_GROUP` | no | consumed |

`AUTH_NOT_FOUND_OR_DENIED` is identical for unknown and unauthorized lookups. `GROUP_REF_NOT_IN_CONTEXT` is identical for nonexistent and hidden candidates. No error reveals protected existence.

### 4.3 Error namespaces

Finite V1 namespaces: `AUTH_`, `CAP_`, `REQ_`, `RESP_`, `GROUP_`, `APPR_`, `ADM_`, `REC_`, `CANON_`, `DIAG_`. Codes are stable strings; diagnostics may log the code, outcome and counts only. Proposed admission codes include `ADM_APPROVAL_MISMATCH`, `ADM_GROUP_ALREADY_ADMITTED`, `ADM_GROUP_TERMINAL`, `ADM_STALE_BASE`, `ADM_AUTHORITY_REVOKED`, `ADM_OPERATION_CONFLICT`, `ADM_RECEIPT_UNAVAILABLE`, `ADM_UNKNOWN`.

## 5. Group lifecycle, approval and admission

### 5.1 Stable group identity and terminal admission

`group_id` is local and immutable; `group_key` is the model-facing label, mapped one-to-one and immutable for that `group_id`. A proposal revision may edit the content of an open group but may not add, remove, rename or re-key groups. New groups require a new proposal/request.

`group_admission` is keyed by `group_id` and is terminal `admitted` across all proposal revisions. It records admitted revision, operation, receipt, approver, commit sequence and a `group_content_digest` over the canonical operations (order-sensitive, excluding local IDs, `group_key` and presentation summary). A new operation ID, new revision or re-key cannot admit an already admitted group: `ADM_GROUP_ALREADY_ADMITTED`/`ADM_GROUP_TERMINAL`, no write. A new proposal/request presenting the same `group_content_digest` under a new group ID is also a duplicate terminal admission and is rejected; a changed payload is a correction/new group requiring separate review, not re-admission. This is exact-content duplicate detection, not full semantic identity resolution. Editing another group does not change the terminal state. An admitted group is frozen; corrections use a deterministic record correction, not re-admission.

Rejection is recorded per group and proposal revision, with actor/reason/time. Editing a rejected group does not reopen it. `reopen_group` is the only reopening path, only for a non-admitted rejected group, by an authorized reviewer, and creates a fresh review generation with no automatic approval. Admission never reopens.

### 5.2 Approval binding and invalidation

| Field | Meaning |
|---|---|
| `approval_id` | Local immutable ID |
| `proposal_id`, `proposal_revision` | Exact reviewed revision |
| `group_id`, `group_key` | Stable identity and immutable label |
| `group_digest`, `context_digest` | Domain-separated exact bindings |
| `source_id`, `source_revision`, `text_sha256` | Pinned source |
| `catalog_version`, `catalog_digest` | Exact catalog |
| `base` | Candidate IDs and expected revisions |
| `approved_by`, `approved_at` | Asserted approver/time |
| `store_instance_id`, `lineage_id` | Lineage |
| `digest_profile` | Canonical profile |
| `status` | `active`/`suspended`; admission is terminal in `group_admission` |

The approval binding digest excludes lifecycle metadata (`status`, `approved_at`) and covers the immutable binding fields plus `group_digest`/`context_digest`; the §3.5 fixture follows that distinction. Editing a group creates a new proposal revision and invalidates prior approvals for changed groups. The approver and request owner are separate roles. Admission conservatively requires the admitting actor's current admission authority, the approval's active status and the approver's current review authority. Historical committed receipts remain durable after revocation but never authorize a new admission.

### 5.3 Admission transaction and replay scope

One dependency-closed group per transaction. Recheck current authority, exact approval in the current instance/lineage, group digest/context digest, proposal revision, source/catalog, base revisions, terminal group state, stored `group_content_digest` duplicate and group disposition. Write records/revisions/relations/source links, terminal `group_admission`, revision-scoped disposition and receipt in one transaction. No network or file effect inside the transaction.

Replay scope is `(store_instance_id, lineage_id, domain_id, issuer, actor, operation_kind, operation_id)`. Same operation and canonical payload returns the receipt after current authority check; different payload conflicts. A second admission operation for an already-admitted `group_id` conflicts regardless of operation ID. A new operation ID is required for the first admission of a different group. A receipt is authoritative; projections are async and non-authoritative.

Outcome semantics: `denied_no_write`, `held_persisted`, `held_non_persisted`, `request_consumed`, `proposal_committed`, `admission_committed`. A successful proposal commit is not denied because review access is absent: return `proposal_committed` with `review_available:false`; review content is a separate authorized read.

### 5.4 Required lifecycle tests

- Scenario A: revision 1 has `g1`, `g2`, `g3`; admit `g1`; edit `g2`; `g1` stays terminal; a new admission operation for `g1` conflicts; `g2` can be independently reviewed/admitted.
- Scenario A: re-key `g1` in a later revision → `GROUP_IDENTITY_MISMATCH`; no new identity.
- Scenario B: reject `g3`; edit it and verify it stays rejected (no automatic reopening); `reopen_group` creates fresh review; historical rejection remains.
- Scenario A: new operation ID for admitted `g1` → `ADM_GROUP_ALREADY_ADMITTED`; no duplicate records.
- Same operation ID + same payload → receipt replay; changed payload → conflict.
- Approval after edit → `APPR_STALE`; approval from another instance/lineage → suspended/held.

### 5.5 Approval, operation and receipt examples

Approval (hash `cdd797…`):

```json
{
  "approval_id": "appr_syn_001",
  "proposal_id": "prop_syn_001",
  "proposal_revision": 1,
  "group_id": "grp_syn_measure",
  "group_key": "g1",
  "group_digest": "sha256:2b49516c208e02a9a24b50795d54833d86d9283f264670292cac0384516003e7",
  "context_digest": "sha256:50dc433dc96d7af65716e85c94f2a0b4472bf49721db5a009bdc22ec579e1476",
  "approved_by": "actor_owner_synthetic",
  "approved_at": "2026-12-11T03:17:00+09:00",
  "domain_id": "dom_synthetic_personal",
  "store_instance_id": "inst_syn_001",
  "lineage_id": "lin_syn_001",
  "digest_profile": "prims.canonical/python-sorted-json/1",
  "status": "active"
}
```

Admission operation (hash `a553…`):

```json
{
  "operation_id": "adm_syn_001",
  "scope": {
    "issuer": "cli",
    "actor": "actor_owner_synthetic",
    "domain_id": "dom_synthetic_personal",
    "store_instance_id": "inst_syn_001",
    "lineage_id": "lin_syn_001",
    "operation_kind": "admission"
  },
  "proposal_id": "prop_syn_001",
  "proposal_revision": 1,
  "group_id": "grp_syn_measure",
  "group_digest": "sha256:2b49516c208e02a9a24b50795d54833d86d9283f264670292cac0384516003e7"
}
```

Receipt (hash `de269…`):

```json
{
  "schema": "prims.admission.receipt/1",
  "receipt_id": "rcpt_syn_001",
  "operation_id": "adm_syn_001",
  "scope": {
    "issuer": "cli",
    "actor": "actor_owner_synthetic",
    "domain_id": "dom_synthetic_personal",
    "store_instance_id": "inst_syn_001",
    "lineage_id": "lin_syn_001",
    "operation_kind": "admission"
  },
  "proposal": {
    "proposal_id": "prop_syn_001",
    "revision": 1,
    "group_id": "grp_syn_measure",
    "group_key": "g1",
    "approval_id": "appr_syn_001"
  },
  "group_digest": "sha256:2b49516c208e02a9a24b50795d54833d86d9283f264670292cac0384516003e7",
  "context_digest": "sha256:50dc433dc96d7af65716e85c94f2a0b4472bf49721db5a009bdc22ec579e1476",
  "digest_profile": "prims.canonical/python-sorted-json/1",
  "records": [
    { "temp_id": "tmp_measure", "record_id": "obj_syn_001", "revision": 1 }
  ],
  "relations": [
    { "relation_id": "rel_syn_001", "rel_type": "measured_specimen" },
    { "relation_id": "rel_syn_002", "rel_type": "used_instrument" }
  ],
  "source_links": [
    {
      "record_id": "obj_syn_001",
      "source_id": "src_syn_001",
      "source_revision": 1,
      "anchor_digest": "sha256:4ae5e2d7ac954187ca81985226ab24d30364b66f62858f65534b016928b63bc5"
    }
  ],
  "commit_seq": 42,
  "payload_digest": "sha256:a1aa85783a1137be30314e88cb858663085ec64b7c3f00a914965af613ca0667",
  "committed_at": "2026-12-11T03:18:22.004+09:00"
}
```

## 6. Capture, request, attempt and context

### 6.1 Capture operation

Same capture operation/payload returns the same acknowledgement; different operation + identical text creates a distinct source; changed payload under the same operation conflicts. Capture operation and source commit together. A `capture_operation` row is durable and scoped to store instance, lineage, domain, actor and operation kind.

### 6.2 Request/attempt and complete context digest

`request_id` is local; `attempt_id` is local and one per request in V1. Before any external effect, persist request + attempt `prepared` with the complete context digest; then mark `dispatched` durably before handing bytes to the transport. A crash after dispatch is `unknown`, never automatically resent.

Context object (exact fields; `catalog` is §2.2, source text is §3.5, candidates are the authorized snapshot):

```json
{
  "request_id": "req_syn_001",
  "domain_id": "dom_synthetic_personal",
  "catalog_version": "prims.catalog/1",
  "catalog_digest": "sha256:6d520851a93fad8389fe1b895752e51ff6d7d264cc89938383db14b6ba146983",
  "catalog": {
    "version": "prims.catalog/1",
    "object_types": {
      "specimen": {
        "kind": "specimen",
        "type_version": 1,
        "attributes": { "material": "text", "note": "text" }
      },
      "instrument": {
        "kind": "instrument",
        "type_version": 1,
        "attributes": { "model": "text", "note": "text" }
      },
      "measurement_event": {
        "kind": "measurement_event",
        "type_version": 1,
        "attributes": {
          "occurred": "time",
          "attempt_count": "integer",
          "observation": "text"
        }
      },
      "configuration_change": {
        "kind": "configuration_change",
        "type_version": 1,
        "attributes": {
          "occurred": "time",
          "component": "text",
          "note": "text"
        }
      }
    },
    "relation_types": {
      "measured_specimen": {
        "subject": ["measurement_event"],
        "object": ["specimen"],
        "qualifiers": {
          "role": ["specimen"],
          "evidence_status": ["stated", "inferred", "pending"]
        }
      },
      "used_instrument": {
        "subject": ["measurement_event", "configuration_change"],
        "object": ["instrument"],
        "qualifiers": {
          "role": ["instrument"],
          "evidence_status": ["stated", "inferred", "pending"]
        }
      }
    }
  },
  "source": {
    "source_id": "src_syn_001",
    "revision": 1,
    "text": "昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。",
    "text_sha256": "sha256:7c9ec2d066014cffcc1b41dc927af8426f3cb49beacd959d786ce063c05712c0"
  },
  "candidates": [
    { "object_id": "ins_syn_spectrometer_a", "revision": 7, "type": "instrument",
      "label": "光谱仪A", "aliases": ["spectrometer A"] },
    { "object_id": "sm_syn_ga2o3_film", "revision": 4, "type": "specimen",
      "label": "氧化镓薄膜", "aliases": ["Ga2O3 film"] }
  ]
}
```

The context object above embeds the full catalog from §2.2; the context hash `50dc…` is computed over that exact object, including `catalog` and `catalog_digest`. Raw transport bytes are hashed separately as `raw_sha256`; they are never used as the context or proposal digest.

### 6.3 Attempt states and outcomes

`prepared` → `dispatched` → `response_received` | `not_sent` | `timeout` | `unknown` | `cancelled`. A response is matched by request/attempt identity only, never content. After `timeout`/`unknown`, a new explicit request is required; the old attempt and any late response remain historical and inert.

## 7. Recovery, held responses and promotion

- Every request/attempt/proposal/group admission/approval/operation/receipt carries store instance/lineage.
- Old-lineage responses are held before parsing; no source/content matching; no automatic resend.
- Restore inspection requires current independent authority over all manifest domains, not grants from the backup. New instance/lineage and non-writable inspection; pending requests/active approvals suspended.
- Held responses on writable stores are durable with request, actor, requested/current instance, reason, raw hash/size. On inspection they are `held_non_persisted`: no fabricated held ID, no cross-domain attribution, visible/exportable only.
- Promotion is outside V1. A future promotion must be explicit, staged, current-rights checked and reconciled with newer work; old approvals/queues never regain execution authority.
- Historical committed receipts remain durable; current authority controls who may read them; they never authorize new writes.

## 8. Diagnostics

Stable finite namespaces: `AUTH_`, `CAP_`, `REQ_`, `RESP_`, `GROUP_`, `APPR_`, `ADM_`, `REC_`, `CANON_`, `DIAG_`. Outcomes: `ok`, `committed`, `replayed`, `held`, `rejected`, `denied`, `conflict`, `unsupported`, `unavailable`, `locked`, `unknown`, `degraded`.

| Namespace | Typical outcomes | Examples |
|---|---|---|
| `AUTH_` | `denied` | `AUTH_NOT_FOUND_OR_DENIED`, `AUTH_DENIED`, `AUTH_REVOKED` |
| `CAP_` | `committed`, `conflict`, `unavailable` | `CAP_OPERATION_CONFLICT`, `CAP_NOT_DURABLE` |
| `REQ_` | `held`, `rejected` | `REQ_BINDING`, `REQ_STALE`, `REQ_NOT_SENDABLE` |
| `RESP_` | `rejected`, `held` | `RESP_STRUCTURE`, `RESP_SCHEMA`, `RESP_SOURCE_INTEGRITY` |
| `GROUP_` | `blocked`, `rejected` | `GROUP_SEMANTIC`, `GROUP_ANCHOR`, `GROUP_REF_NOT_IN_CONTEXT`, `GROUP_TEMP_DUPLICATE`, `GROUP_STALE_BASE` |
| `APPR_` | `held`, `conflict` | `APPR_STALE`, `APPR_DIGEST_MISMATCH` |
| `ADM_` | `committed`, `replayed`, `conflict`, `held`, `unknown` | `ADM_GROUP_ALREADY_ADMITTED`, `ADM_OPERATION_CONFLICT`, `ADM_RECEIPT_UNAVAILABLE` |
| `REC_` | `held` | `REC_OLD_LINEAGE`, `REC_ATTEMPT_NOT_FOUND` |
| `CANON_` | `rejected` | `CANON_FLOAT_FORBIDDEN`, `CANON_SURROGATE`, `CANON_INT_RANGE` |
| `DIAG_` | `ok`, `degraded` | `DIAG_SINK_UNAVAILABLE`, `DIAG_DROPPED` |

Diagnostics may log operation/component, stable code, outcome, transaction state, commit sequence, safe counts, correlation/parent, elapsed time and sanitized exception class/package-relative frames. They must not log source text, query terms, prompts, responses, actor/domain/object/source/request IDs, paths, credentials, SQL bindings, arbitrary exception messages or private resource data. Diagnostics are not transaction authority; `commit_log` and receipts are. A missing diagnostic line never proves no write; `committed` is emitted only after `COMMIT` returned. Production log location, retention, ACL and build stamping remain DS-12 obligations. Current diagnostics have no actor attribution; V1 does not claim authorization-audit capability.

## 9. DS-12 interface and test fixtures

Components: context builder, transport adapter, response decoder, proposal validator, review/approval (DS-09), admission service, authority service, store. No model/network call inside admission; no partial group; projections are derived.

```
build_context(ContextRequest) -> ContextSnapshot
request_proposal(ProposalRequest) -> AttemptAck
store_raw_response(RawResponse) -> ResponseAck
decode_response(ResponseDecodeRequest) -> ProposalEnvelope
validate_proposal(ValidationRequest) -> ValidationResult
admit_group(AdmissionRequest) -> AdmissionReceipt | AdmissionConflict
get_operation(OperationQuery) -> ReceiptView | UnknownOutcome
get_attempt(AttemptQuery) -> AttemptView
```

Fixtures DS-12 can consume: the exact §2.5 proposal; the §3.5 source/anchors; capture operation replay; context digest change; mixed valid/blocked; group admission + sibling edit; re-key/terminal; stale base; late response after restore; inspection non-persisted hold; canonical vectors.

## 10. Positive and negative vectors

| ID | Vector | Expected |
|---|---|---|
| V1-P01 | Capture same operation/payload twice | same source/revision ack; one source |
| V1-P02 | Capture different operation, same text | two distinct sources |
| V1-P03 | Recompute §3.5 fixture | all ten digests match |
| V1-P04 | Valid proposal; `g1` valid, `g2` blocked | proposal stored; `g1` reviewable, `g2` blocked |
| V1-P05 | Approve/admit `g1`; replay operation | one receipt; no duplicate |
| V1-P06 | Edit `g2` after `g1` admitted | `g1` terminal; `g2` independent; `g1` not re-admitted |
| V1-N01 | Duplicate `group_key`/`group_id` | envelope reject |
| V1-N02 | Cross-group temp/`depends_on` | group blocked / envelope reject |
| V1-N03 | Re-key/re-propose admitted group with identical content | `ADM_GROUP_ALREADY_ADMITTED`; no new identity/records |
| V1-N04 | New operation/revision on admitted group | `ADM_GROUP_ALREADY_ADMITTED` |
| V1-N05 | Reject group, edit, admit without reopen | rejection remains; no admission |
| V1-N06 | Wrong request/source/catalog/instance/lineage | envelope held/rejected; no proposal |
| V1-N07 | Unknown vs hidden candidate | same `GROUP_REF_NOT_IN_CONTEXT`; no ID echo |
| V1-N08 | Global unauthorized vs unknown | same `AUTH_NOT_FOUND_OR_DENIED`; no write |
| V1-N09 | Mixed/all blocked | mixed stored; all blocked held/no proposal |
| V1-N10 | Float/duplicate key/lone surrogate/oversize/2^53+1 | reject; no proposal |
| V1-N11 | Same operation changed payload | `ADM_OPERATION_CONFLICT` |
| V1-N12 | Late/foreign-lineage response | held before parse; no resend/admission |
| V1-N13 | Restore without current all-domain authority | denied; no protected read |
| V1-N14 | Proposal committed but review unauthorized | `proposal_committed`, `review_available:false`; not denied |
| V1-N15 | Diagnostics canary data | no sensitive values; not authority |

## 11. Scope and evidence levels

| Level | Minimum |
|---|---|
| **Exploration** | Fixture proposal, strict validator, review/admission, local canonical profile, synthetic tests; no provider/real data. |
| **Narrow RV-04** | Durable capture op identity; bounded candidates; persisted request/attempt/context digest; one authorized route or fixture interface; two ops with catalog/typed profiles; anchor grounding; mixed-group review; stable group terminal admission; replay/stale/held recovery; no fabricated science. This validates the interface, not RV-04 completion. |
| **Complete usable R1** | Domain-verified catalog and type/envelope coverage, TimeExpr/Qty/roles/qualifiers, dataset/file/analysis/figure chain, authority/current rights, independent backup/restore, supported promotion, open export, upgrade/migration, disconnected installed runtime, genuine authorized AI, six gates and owner real-use approval. |
| **Post-R1** | Broad recall/RV-05, Zotero/RV-06, adapters, vector/semantic retrieval, multi-device/sync, agentic automation, mobile/UI expansion. Not V1 blockers. |

V1 must not remove genuine authorized AI, independent backup/restore, supported promotion, open export, upgrade, installation or user approval from complete R1. Physical schema version/migration is DS-12-owned; exploration stores are not silently migrated.

## 12. C-F01 dependency and remaining decisions

**C-F01 is not present in the inspected refs.** V1 records the dependency rather than claiming it: Domain closure/verification of DS-04/05/07 is required for catalog kind/TypeRef mapping, TimeExpr/Qty/SrcRef/RoleBinding profiles, qualifier semantics, event n-ary representation and the two-operation sufficiency claim. Until C-F01 exists and is reviewed, V1 remains a narrow interface candidate, not full Domain coverage.

Counterexamples requiring an additional operation or explicit deferral: correction (`revise_field`), mention resolution (`resolve_mention`), source-only attachment (`attach_source`), n-ary role expressiveness, and dataset/analysis/figure chain. No third operation is proven necessary for narrow RV-04; full R1 may require them.

Remaining decisions: C-F01 locator/scope; typed quantity/time serialization; mixed-group storage confirmation; approval authority after reviewer revocation; historical-receipt read authority; reopen policy; restore/promotion authority; migration policy; diagnostics code registry/pseudonymization; provider route/RV-04 evidence.

## 13. ADR-0010 disposition recommendation (candidate)

ADR-0010 currently reads: “DCO可选，PRIMS权威认知独立，外部AI按授权”. Recommendation only: retain DCO optional/non-authoritative; PRIMS retains identity, revision, source, review and admission authority; one approved route/recipient/purpose/cost per attempt; bounded permitted context; no agent tools or arbitrary execution; no direct record/file/schema/permission write; no credential inheritance; manual transport only as a labeled bridge; no unattended admission or automatic retry; full local core without a model. Do not use ADR-0010 to select a provider, freeze a price, authorize disclosure or assert RV-04. Keep candidate; no registry edit or acceptance claim.

---

End of proposed V1 DS-10 contract. Related document: `architecture/DS09_R1_MINIMUM_CONTRACT.md`.
