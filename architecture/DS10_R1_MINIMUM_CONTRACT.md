# DS-10 R1 minimum contract — V1 wire envelope, catalog-typed semantics, validation and admission

Status: **proposed V1 candidate design contract (DS-10-A01)**, not accepted architecture, not implementation, not task acceptance, not an ADR disposition and not RV-04 evidence. Public-synthetic only. Revised from the D-R02 reconciliation and CD-01–CD-05 bounded amendment; starting HEAD `f9bcdacb9608a8203ec1af73f16e4631a36f6f2c`.

| Basis | Exact value |
|---|---|
| Starting contract HEAD | `f9bcdacb9608a8203ec1af73f16e4631a36f6f2c` |
| Core reviewed input | `f3524f21ebe8b430a2fefb89333d6d7532d647f5` (B-F02 final; 156/156 implementer-reported tests) |
| Domain reviewed input | `d3ae1a9c2935f83f7b291711691cc24c0680ba88` (C-F01 closure; predecessor `ac5f559`) |
| Engineering candidate | `a61ec439f12e57ae707fdfbfd3a00b7ebcdbe8cd` |
| IH01 repair | `35355a2bc2b7f811e3b7887ff0df8f748e264859` |
| Coordination | `c59e811068694ba61d91e1cb442d040a43986aa8` |
| Claim | Package D, DS-09-A01 / DS-10-A01, `reserved_authorized` |
| Authorized paths | the two contract files only |

C-F01 was read at `d3ae1a9` as a static typed-contract closure. It has no executable Domain tests; runtime evidence remains separate. The revised projection at `35355a2` remains unmerged on the Domain branch and is treated as candidate context only.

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

CD-01: content equality is not scientific identity and never blocks distinct groups/proposals/requests; it may only produce a bounded authorized duplicate-review candidate. CD-02: every new proposal revision invalidates all previously unconsumed approvals; admitted groups and historical receipts remain. CD-03: a rejected group is locked and only explicit `reopen_group` creates a fresh review generation. CD-04: C-F01 typed semantics are mapped onto `create_object`/`add_relation` in §2.7–§2.8; no third AI operation is introduced.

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

This is a **narrow fixture catalog**, not full Domain coverage. C-F01 (`d3ae1a9`) is read as a static typed-contract closure; §2.7 maps its `kind`, `TypeRef`, `TimeExpr`, `Qty`, `SrcRef` and `RoleBinding` requirements onto the wire profile. The catalog is versioned and hashed; the model sees it as disclosed context. A `text` slot is prose or a human label only; scientific quantity, time, role and epistemic semantics use typed kinds, never arbitrary strings.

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

Endpoint revision semantics: `existing_id` must match a disclosed `(object_id, revision)` pair in the request candidate snapshot; a historical pinned revision is valid when explicitly disclosed and is not stale merely because a newer revision exists. Logical refs (`{existing_id}` without revision) are restricted to catalog-declared navigation and are never used for actual-use/evidence pins. A `temp_id` must be created in the same group. No cross-group references. No `depends_on`. Relations are binary; a role-bearing participant is one edge. Whether the C-F01 n-ary role/participant profile is fully representable remains a static-coverage check, not executable evidence.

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

### 2.6 Operation sufficiency and C-F01 coverage

C-F01 was read at `d3ae1a9` (DS-04/05/07 closure). It is a **static typed-contract closure**, not executable evidence; the Domain documents state that no tests were run. It fixes `ConfigurationUseBinding` as the authoritative actual-use occurrence, the DS-05 derived inverse views, and the separate DS-07 `AnalysisInputBinding`.

`create_object` + `add_relation` + catalog types/qualifiers can represent the C-F01 profiles in §2.7 without a third AI operation: a binding is one typed object plus its exact edges; an attempt/observation is a typed object plus qualified relations. This is a design-coverage claim only. No executable tests, Domain validation implementation or complete-R1 coverage is claimed.

Counterexamples that may require an additional operation (recorded, not implemented):

- Correcting an existing record/field with expected base: V1 has no AI `revise_field`; corrections remain manual/service operations.
- Resolving an unresolved mention to an existing record requires `resolve_mention`; V1 retains it as `unresolved`.
- A source-only fact attached to an existing record with no new object may require `attach_source`; V1 uses a relation or a new object and does not prove every case.
- A true n-ary event with participant roles not representable by one binary relation per role: C-F01 role/participant semantics must be checked; do not add an operation without an exact counterexample.
- Dataset/analysis/figure chains require DS-07 types and later scope; they are not claimed here.

### 2.7 C-F01 typed semantic mapping

The C-F01 verification profile extends the narrow catalog with the entries below. Existing `specimen` and `instrument` resolve to `prims.specimen@1` and `prims.instrument@1`; the narrow catalog remains the digest-bound fixture in §2.2.

| Type key | TypeRef | Attributes |
|---|---|---|
| `experiment_attempt` | `prims.experiment_attempt@1` v1 | `status` enum, `actual_start` time, `actual_end` time, `operator` text |
| `configuration_use_binding` | `prims.configuration_use_binding@1` v1 | `role` enum, `effective_scope` time, `applicability` enum, `binding_status` enum |
| `observation` | `prims.observation@1` v1 | `quantity` quantity, `epistemic_status` enum, `observation_time` time |
| `configuration_revision` | `prims.configuration_revision@1` v1 | `label` text |
| `calibration` | `prims.calibration@1` v1 | `label` text |

| Relation type | Subject → object | Qualifiers |
|---|---|---|
| `attempt_participates` | attempt → specimen | `role`, `evidence_status` |
| `binding_of_attempt` | binding → attempt | `evidence_status` |
| `binding_uses_instrument` | binding → instrument | `evidence_status` |
| `binding_uses_configuration` | binding → configuration_revision | `evidence_status` |
| `binding_uses_calibration` | binding → calibration | `evidence_status` |
| `observation_of_attempt` | observation → attempt | `evidence_status` |
| `observation_of_specimen` | observation → specimen | `role`, `evidence_status` |
| `observation_uses_condition` | observation → configuration_use_binding | `evidence_status` |

Minimum wire mappings:

| C-F01 construct | V1 wire mapping | Validation |
|---|---|---|
| `TypeRef` | `type` is a catalog key; trusted catalog resolves `{type_id, kind, version}` | Unknown key/version blocked; model cannot supply a type version |
| pinned `Ref` | `{existing_id, expected_revision}` | Exact `(id, revision)` must be in the disclosed candidate snapshot; historical pinned revisions are valid even when a newer revision exists; missing/unauthorized pair blocked |
| logical `Ref` | `{existing_id}` without revision | Allowed only for catalog-declared navigation; forbidden for actual-use, evidence, observation conditions and calibration/config pins |
| group-local `Ref` | `{temp_id}` | Resolves only to a creation in the same group; revision 1 at admission |
| `Qty` | `{definition:{id,version}, value: decimal string, unit, reported_precision, uncertainty:{kind,value,coverage}, original_literal, status, qualifiers}` | Definition/version/unit required or explicit unknown; decimal string, no binary float; original literal/precision retained |
| `TimeExpr` | `{kind:"instant/interval/relative/unknown", value/start/end, timezone, precision, uncertainty, literal, anchor, status}` | Interval endpoints may be unknown; no normalization, interpolation or date-only-to-midnight; relative anchors to source |
| `SrcRef` | proposal `source` + operation `anchor` | Exact source revision and quote; every scientific assertion is anchored |
| `RoleBinding` | `add_relation` endpoint qualifiers `{role, evidence_status, time?, quantity?, selection?}` | Role declared by relation catalog; one binary edge per role/participant; no invented flattening |
| `ConfigurationUseBinding` | `create_object` type `configuration_use_binding` plus `binding_of_attempt`, `binding_uses_instrument`, `binding_uses_configuration`, `binding_uses_calibration` edges | Binding object is the only authoritative actual-use occurrence; config/calibration may be explicit `unknown` with reason, never latest fallback; `supersedes`/unknowns retain history; no attempt-side configuration/calibration attribute or `attempt_used_configuration` relation; no duplicate representation |

Actual-use conflict rule: conflict key is `(logical attempt_id, instrument_id, role)` over active bindings, independent of the pinned attempt revision. Known overlapping intervals are blocking (`GROUP_ACTUAL_USE_CONFLICT`); unknown/coarse overlap yields `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate, never an assumed non-overlap. Superseded/withdrawn bindings remain historical but do not count as active. A binding correction creates a new revision with `revision_of`; it does not reset the conflict history, and attempt revision changes do not reset the key.

Duplicate-representation rule: a binding's `configuration_ref`/`calibration_refs` exist only as edges; an attempt attribute or `attempt_used_configuration`/`attempt_used_calibration` relation that repeats actual use is `GROUP_DUPLICATE_ACTUAL_USE`, not an alternate fact. DS-05 inverse views are derived, never writable.

### 2.8 Complete C-F01 synthetic group

Synthetic source text (100 Unicode scalar values; UTF-8 SHA-256 `sha256:b6bf895a70f636ca71be80ccce3e8ef97f0dfd3ce67e0c5258425976853bc1e5`):

`2026-01-05 11:00-12:00 用光谱仪A测量氧化镓薄膜，11:20 计数 1240 ± 60。泵浦路径 11:00-11:30 使用配置 C2，11:30-12:00 使用配置 C3。`

Exact anchors:

| Purpose | Start | End | Quote |
|---|---|---|---|
| attempt occurrence | 0 | 22 | `2026-01-05 11:00-12:00` |
| instrument | 24 | 28 | `光谱仪A` |
| specimen | 30 | 35 | `氧化镓薄膜` |
| observation time | 36 | 41 | `11:20` |
| quantity literal | 45 | 54 | `1240 ± 60` |
| binding b1 interval | 60 | 71 | `11:00-11:30` |
| config C2 | 77 | 79 | `C2` |
| binding b2 interval | 80 | 91 | `11:30-12:00` |
| config C3 | 97 | 99 | `C3` |

Disclosed pinned candidates (the snapshot may contain multiple exact revisions of one object):

| Object | Revision | Type |
|---|---|---|
| `ins_syn_spectrometer_a` | 1 | instrument |
| `sm_syn_ga2o3_film` | 1 | specimen |
| `cfg_syn_pump_700` | 2 | configuration_revision (historical pinned) |
| `cfg_syn_pump_700` | 3 | configuration_revision (current) |

```json
{
  "group_key": "cf01",
  "summary": "C-F01 attempt, two disjoint configuration-use bindings and a typed observation",
  "operations": [
    {
      "op": "create_object",
      "temp_id": "tmp_attempt",
      "type": "experiment_attempt",
      "label": "synthetic experiment attempt",
      "attributes": {
        "status": "completed",
        "actual_start": { "kind": "instant", "value": "2026-01-05T11:00:00+09:00", "timezone": "+09:00", "precision": "minute" },
        "actual_end": { "kind": "instant", "value": "2026-01-05T12:00:00+09:00", "timezone": "+09:00", "precision": "minute" },
        "operator": "synthetic-owner"
      },
      "anchor": { "start": 0, "end": 22, "quote": "2026-01-05 11:00-12:00" }
    },
    {
      "op": "add_relation",
      "rel_type": "attempt_participates",
      "subject": { "temp_id": "tmp_attempt" },
      "object": { "existing_id": "sm_syn_ga2o3_film", "expected_revision": 1 },
      "qualifiers": { "role": "specimen", "evidence_status": "stated" },
      "anchor": { "start": 30, "end": 35, "quote": "氧化镓薄膜" }
    },
    {
      "op": "create_object",
      "temp_id": "tmp_b1",
      "type": "configuration_use_binding",
      "label": "synthetic pump-path binding 1",
      "attributes": {
        "role": "pump_path",
        "effective_scope": {
          "kind": "interval",
          "start": { "kind": "instant", "value": "2026-01-05T11:00:00+09:00", "timezone": "+09:00", "precision": "minute" },
          "end": { "kind": "instant", "value": "2026-01-05T11:30:00+09:00", "timezone": "+09:00", "precision": "minute" }
        },
        "applicability": "reported",
        "binding_status": "active"
      },
      "anchor": { "start": 60, "end": 71, "quote": "11:00-11:30" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_of_attempt",
      "subject": { "temp_id": "tmp_b1" },
      "object": { "temp_id": "tmp_attempt" },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 60, "end": 71, "quote": "11:00-11:30" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_instrument",
      "subject": { "temp_id": "tmp_b1" },
      "object": { "existing_id": "ins_syn_spectrometer_a", "expected_revision": 1 },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 24, "end": 28, "quote": "光谱仪A" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_configuration",
      "subject": { "temp_id": "tmp_b1" },
      "object": { "existing_id": "cfg_syn_pump_700", "expected_revision": 2 },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 77, "end": 79, "quote": "C2" }
    },
    {
      "op": "create_object",
      "temp_id": "tmp_b2",
      "type": "configuration_use_binding",
      "label": "synthetic pump-path binding 2",
      "attributes": {
        "role": "pump_path",
        "effective_scope": {
          "kind": "interval",
          "start": { "kind": "instant", "value": "2026-01-05T11:30:00+09:00", "timezone": "+09:00", "precision": "minute" },
          "end": { "kind": "instant", "value": "2026-01-05T12:00:00+09:00", "timezone": "+09:00", "precision": "minute" }
        },
        "applicability": "reported",
        "binding_status": "active"
      },
      "anchor": { "start": 80, "end": 91, "quote": "11:30-12:00" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_of_attempt",
      "subject": { "temp_id": "tmp_b2" },
      "object": { "temp_id": "tmp_attempt" },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 80, "end": 91, "quote": "11:30-12:00" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_instrument",
      "subject": { "temp_id": "tmp_b2" },
      "object": { "existing_id": "ins_syn_spectrometer_a", "expected_revision": 1 },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 24, "end": 28, "quote": "光谱仪A" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_configuration",
      "subject": { "temp_id": "tmp_b2" },
      "object": { "existing_id": "cfg_syn_pump_700", "expected_revision": 3 },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 97, "end": 99, "quote": "C3" }
    },
    {
      "op": "create_object",
      "temp_id": "tmp_obs",
      "type": "observation",
      "label": "synthetic typed observation",
      "attributes": {
        "quantity": {
          "definition": { "id": "prims.quantity.counts@1", "version": 1 },
          "value": "1240",
          "unit": "counts",
          "reported_precision": "1 count",
          "uncertainty": { "kind": "standard", "value": "60", "coverage": "1sigma" },
          "original_literal": "1240 ± 60",
          "status": "known",
          "qualifiers": { "method": "synthetic_fixture" }
        },
        "epistemic_status": "measured",
        "observation_time": { "kind": "instant", "value": "2026-01-05T11:20:00+09:00", "timezone": "+09:00", "precision": "minute" }
      },
      "anchor": { "start": 45, "end": 54, "quote": "1240 ± 60" }
    },
    {
      "op": "add_relation",
      "rel_type": "observation_of_attempt",
      "subject": { "temp_id": "tmp_obs" },
      "object": { "temp_id": "tmp_attempt" },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 36, "end": 41, "quote": "11:20" }
    },
    {
      "op": "add_relation",
      "rel_type": "observation_of_specimen",
      "subject": { "temp_id": "tmp_obs" },
      "object": { "existing_id": "sm_syn_ga2o3_film", "expected_revision": 1 },
      "qualifiers": { "role": "specimen", "evidence_status": "stated" },
      "anchor": { "start": 30, "end": 35, "quote": "氧化镓薄膜" }
    },
    {
      "op": "add_relation",
      "rel_type": "observation_uses_condition",
      "subject": { "temp_id": "tmp_obs" },
      "object": { "temp_id": "tmp_b1" },
      "qualifiers": { "evidence_status": "stated" },
      "anchor": { "start": 36, "end": 41, "quote": "11:20" }
    }
  ]
}
```

Resolution and atomic validation for this group:

1. `tmp_attempt` resolves to a new attempt revision 1; `tmp_b1`/`tmp_b2` resolve to new binding revision 1 records; `tmp_obs` resolves to a new observation revision 1.
2. `cfg_syn_pump_700` is resolved at **two exact revisions**, 2 and 3, both disclosed in the candidate snapshot. Revision 2 is historical but pinned; it is not stale merely because revision 3 exists. A pinned ref that is not disclosed, or whose object/revision is unavailable, blocks the group.
3. All operations are one dependency-closed group and one admission transaction; any unresolved ref, type/attribute/qualifier error, anchor mismatch or actual-use conflict blocks the whole group. No partial attempt/binding/observation records are admitted.
4. The two binding intervals are disjoint for the same attempt/instrument/role; accepted. If they overlapped in known time, `GROUP_ACTUAL_USE_CONFLICT`; unknown overlap → `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate.
5. Only `configuration_use_binding` plus its edges represent actual use. An attempt-side `configuration_ref`/`calibration_refs` attribute, `attempt_used_configuration` relation or duplicate binding edge set is `GROUP_DUPLICATE_ACTUAL_USE`, not a second fact. DS-05 inverse views are derived.
6. Conflict detection uses the stable logical attempt ID, instrument ID and role, so a later attempt revision does not reset an existing active binding conflict. A binding correction uses `revision_of` and retains history; it does not overwrite or re-key the binding.

This C-F01 group is shown without the outer §2.1 envelope for brevity; it is wrapped with the C-F01 source ID/revision and the source hash above. It is a semantic-profile fixture, not part of the digest-bound narrow fixture manifest in §3.5; the ten existing fixture digests are unaffected. It is validated for JSON shape, exact anchors and the semantic rules above, not admitted by any production implementation.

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
| Rejected group edited/approved before reopen | group | `blocked/GROUP_REJECTED_LOCKED` | existing proposal only | no new revision/write |
| Content equality only | group/advisory | `GROUP_DUPLICATE_CANDIDATE` warning | yes | consumed |
| Known actual-use interval overlap | group | `blocked/GROUP_ACTUAL_USE_CONFLICT` | yes if ≥1 valid | consumed |
| Unknown actual-use overlap | group | `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate | yes if ≥1 valid | consumed |
| Duplicate actual-use representation | group | `blocked/GROUP_DUPLICATE_ACTUAL_USE` | yes if ≥1 valid | consumed |
| All groups blocked | proposal | `held/NO_REVIEWABLE_GROUP` | no | consumed |

`AUTH_NOT_FOUND_OR_DENIED` is identical for unknown and unauthorized lookups. `GROUP_REF_NOT_IN_CONTEXT` is identical for nonexistent and hidden candidates. No error reveals protected existence.

### 4.3 Error namespaces

Finite V1 namespaces: `AUTH_`, `CAP_`, `REQ_`, `RESP_`, `GROUP_`, `APPR_`, `ADM_`, `REC_`, `CANON_`, `DIAG_`. Codes are stable strings; diagnostics may log the code, outcome and counts only. Proposed admission codes include `ADM_APPROVAL_MISMATCH`, `ADM_GROUP_ALREADY_ADMITTED`, `ADM_GROUP_TERMINAL`, `ADM_STALE_BASE`, `ADM_AUTHORITY_REVOKED`, `ADM_OPERATION_CONFLICT`, `ADM_RECEIPT_UNAVAILABLE`, `ADM_UNKNOWN`. Group-level codes include `GROUP_REJECTED_LOCKED`, `GROUP_IDENTITY_MISMATCH`, `GROUP_DUPLICATE_CANDIDATE` (advisory, nonblocking), `GROUP_ACTUAL_USE_CONFLICT`, `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, `GROUP_DUPLICATE_ACTUAL_USE`.

### 4.4 Error actionability and non-disclosure

Every blocking result carries a stable code, scope (`envelope` or `group_id`), path/field where safe, `retryable`, and an actionable `user_action` (`review`, `edit`, `reauthorize`, `new_request`, `manual_fallback`, `none`). Errors must not echo raw payload values, hidden object IDs, cross-domain counts or protected existence. The exact error object shape is a DS-12 implementation detail; the V1 requirement is that outcomes remain distinguishable and actionable without disclosing data. A proposal-commit outcome is returned separately from review readability; commit is never converted to denial by a missing review grant.

## 5. Group lifecycle, approval and admission

### 5.1 Stable group identity and terminal admission

`group_id` is local and immutable; `group_key` is the model-facing label, mapped one-to-one and immutable for that `group_id`. A proposal revision may edit the content of an open group but may not add, remove, rename or re-key groups. New groups require a new proposal/request.

`group_admission` is keyed by `group_id` and is terminal `admitted` across all proposal revisions. It records admitted revision, operation, receipt, approver and commit sequence. A new operation ID, new revision or re-key cannot admit an already admitted group: `ADM_GROUP_ALREADY_ADMITTED`/`ADM_GROUP_TERMINAL`, no write. Editing another group does not change the terminal state. An admitted group is frozen; corrections use a deterministic record correction, not re-admission.

**Content equality is not identity.** A `group_content_digest` or equivalent content match may produce a scoped, authorized duplicate-review candidate/warning, but it must not block admission across distinct groups, proposals or requests, create identity, merge records or prohibit legitimate independent repeated measurements. Cross-domain duplicate detection is prohibited; the candidate query is bounded to the authorized scope and returns no hidden IDs/counts. Same-source/same-group replay is handled by group terminal/idempotency, not content equality.

Rejection is recorded per group and proposal revision, with actor/reason/time. A rejected group is **locked**: `edit_group` and `decide_group(approve)` return `GROUP_REJECTED_LOCKED` until an authorized reviewer explicitly calls `reopen_group`; an ordinary edit or new revision does not reopen it. `reopen_group` is the only reopening path, only for a non-admitted rejected group, and creates a fresh review generation with no automatic approval while preserving the historical rejection. Admission never reopens; an admitted group cannot be reopened.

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
| `status` | `active`/`invalidated` (new revision)/`suspended` (restore); admission terminal is in `group_admission` |

The approval binding digest excludes lifecycle metadata (`status`, `approved_at`) and covers the immutable binding fields plus `group_digest`/`context_digest`; the §3.5 fixture follows that distinction. **Every new proposal revision invalidates all previously unconsumed approvals for that proposal**, including unchanged groups. There is no automatic approval transfer, re-signing or revision rebinding; each remaining group requires fresh review and a fresh approval. Previously admitted groups remain terminal and their historical receipts remain intact. The approver and request owner are separate roles. Admission conservatively requires the admitting actor's current admission authority, the approval's active status and the approver's current review authority. Historical committed receipts remain durable after revocation but never authorize a new admission.

### 5.3 Admission transaction and replay scope

One dependency-closed group per transaction. Recheck current authority, exact approval in the current instance/lineage, group digest/context digest, proposal revision, source/catalog, base revisions, terminal group state and group disposition. Content equality is not an admission gate; any duplicate-review candidate is advisory and outside the transaction's authority checks. Write records/revisions/relations/source links, terminal `group_admission`, revision-scoped disposition and receipt in one transaction. No network or file effect inside the transaction.

Replay scope is `(store_instance_id, lineage_id, domain_id, issuer, actor, operation_kind, operation_id)`. Same operation and canonical payload returns the receipt after current authority check; different payload conflicts. A second admission operation for an already-admitted `group_id` conflicts regardless of operation ID. A new operation ID is required for the first admission of a different group. A receipt is authoritative; projections are async and non-authoritative.

Outcome semantics: `denied_no_write`, `held_persisted`, `held_non_persisted`, `request_consumed`, `proposal_committed`, `admission_committed`. A successful proposal commit is not denied because review access is absent: return `proposal_committed` with `review_available:false`; review content is a separate authorized read.

### 5.4 Required lifecycle tests

- Scenario A: revision 1 has `g1`, `g2`, `g3`; approve `g3`; admit `g1`; edit `g2` into revision 2; `g1` stays terminal, the edit invalidates **all** unconsumed approvals including `g3`, and `g2`/`g3` require fresh review. A new admission operation for `g1` conflicts.
- Scenario A: re-key `g1` in a later revision → `GROUP_IDENTITY_MISMATCH`; no new identity.
- Scenario B: reject `g3`; `edit_group`/`decide_group` return `GROUP_REJECTED_LOCKED`; `reopen_group` creates fresh review; historical rejection remains.
- Scenario A: new operation ID for admitted `g1` → `ADM_GROUP_ALREADY_ADMITTED`; no duplicate records.
- Same operation ID + same payload → receipt replay; changed payload → conflict.
- Same source/same group replay → terminal/idempotent; same source/distinct group identical content → allowed, duplicate-review candidate only; different sources identical text → distinct; independent repeated experiments → distinct; cross-domain equal content → no comparison/no existence disclosure.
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

The context object above embeds the full catalog from §2.2; the context hash `50dc…` is computed over that exact object, including `catalog` and `catalog_digest`. A candidate snapshot may contain multiple exact revisions of one object (`object_id`, `revision` pairs); each pair is separately authorized and disclosed. A pinned historical pair is valid even when a newer revision exists; a logical ref resolves current only under its catalog rule. Raw transport bytes are hashed separately as `raw_sha256`; they are never used as the context or proposal digest.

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
| `GROUP_` | `blocked`, `rejected`, `conflict`, `warning` | `GROUP_SEMANTIC`, `GROUP_ANCHOR`, `GROUP_REF_NOT_IN_CONTEXT`, `GROUP_TEMP_DUPLICATE`, `GROUP_STALE_BASE`, `GROUP_REJECTED_LOCKED`, `GROUP_IDENTITY_MISMATCH`, `GROUP_DUPLICATE_CANDIDATE`, `GROUP_ACTUAL_USE_CONFLICT`, `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, `GROUP_DUPLICATE_ACTUAL_USE` |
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

Fixtures DS-12 can consume: the exact §2.5 proposal; the §3.5 source/anchors; the §2.8 complete C-F01 group; capture operation replay; context digest change; mixed valid/blocked; group admission + sibling edit with all-approval invalidation; duplicate-review candidate cases; rejected-group lock/reopen; re-key/terminal; stale base; actual-use conflict/duplicate representation; late response after restore; inspection non-persisted hold; canonical vectors.

## 10. Positive and negative vectors

| ID | Vector | Expected |
|---|---|---|
| V1-P01 | Capture same operation/payload twice | same source/revision ack; one source |
| V1-P02 | Capture different operation, same text | two distinct sources |
| V1-P03 | Recompute §3.5 fixture | all ten digests match |
| V1-P04 | Valid proposal; `g1` valid, `g2` blocked | proposal stored; `g1` reviewable, `g2` blocked |
| V1-P05 | Approve/admit `g1`; replay operation | one receipt; no duplicate |
| V1-P06 | Edit `g2` after `g1` admitted | `g1` terminal; `g2` requires fresh review; all unconsumed approvals invalidated |
| V1-P07 | Approve `g1`/`g3`, then edit `g2` | both unconsumed approvals invalid; no old-approval admission |
| V1-P08 | Complete C-F01 group with two disjoint bindings | atomic admission; both bindings accepted; typed observation resolved |
| V1-N01 | Duplicate `group_key`/`group_id` | envelope reject |
| V1-N02 | Cross-group temp/`depends_on` | group blocked / envelope reject |
| V1-N03a | Re-key admitted group inside its proposal | `GROUP_IDENTITY_MISMATCH`; no new identity |
| V1-N03b | New distinct group/proposal with identical content | allowed; duplicate-review candidate only; no content-based rejection |
| V1-N04 | New operation/revision on same admitted group | `ADM_GROUP_ALREADY_ADMITTED` |
| V1-N05 | Reject group, edit/approve without reopen | `GROUP_REJECTED_LOCKED`; historical rejection remains |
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
| V1-N16 | Same attempt/instrument/role bindings overlap in known time | `GROUP_ACTUAL_USE_CONFLICT`; no partial records |
| V1-N17 | Attempt attribute/relation duplicates a binding | `GROUP_DUPLICATE_ACTUAL_USE`; no duplicate fact |
| V1-N18 | Overlap unknown boundary | `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate; no invented non-overlap |
| V1-N19 | Attempt revision changes, existing active binding remains | conflict key persists by stable attempt ID; no reset |
| V1-N20 | Same source/distinct group equal content; different sources identical text; repeated experiments | distinct identities; candidate only; no merge/block |
| V1-N21 | Cross-domain equal-content probe | no comparison/count/ID disclosure |

## 11. Scope and evidence levels

| Level | Minimum |
|---|---|
| **Exploration** | Fixture proposal, strict validator, review/admission, local canonical profile, synthetic tests; no provider/real data. |
| **Narrow RV-04** | Durable capture op identity; bounded candidates; persisted request/attempt/context digest; one authorized route or fixture interface; two ops with catalog/typed profiles; anchor grounding; mixed-group review; stable group terminal admission; replay/stale/held recovery; no fabricated science. This validates the interface, not RV-04 completion. |
| **Complete usable R1** | Domain-verified catalog and type/envelope coverage, TimeExpr/Qty/roles/qualifiers, dataset/file/analysis/figure chain, authority/current rights, independent backup/restore, supported promotion, open export, upgrade/migration, disconnected installed runtime, genuine authorized AI, six gates and owner real-use approval. |
| **Post-R1** | Broad recall/RV-05, Zotero/RV-06, adapters, vector/semantic retrieval, multi-device/sync, agentic automation, mobile/UI expansion. Not V1 blockers. |

V1 must not remove genuine authorized AI, independent backup/restore, supported promotion, open export, upgrade, installation or user approval from complete R1. Physical schema version/migration is DS-12-owned; exploration stores are not silently migrated.

### 11.1 Normative disposition of e10b775 requirements

This matrix accounts for every substantive section of the two e10b775 contracts. “Replaced” means the requirement is restated in a different V1 shape; it is not silently dropped.

| Original e10b775 requirement | Disposition | V1 destination / owner |
|---|---|---|
| DS-09 §0 accepted-vs-proposed, six gates, ADR-0009 | retained | DS-09 §0, §13 |
| DS-09 §2 interaction invariants | retained/refined | DS-09 §2 |
| DS-09 §3 Stream, durable capture, failure/interface | retained; capture operation identity added | DS-09 §3 |
| DS-09 §4 pending/offline/manual/state interfaces | retained | DS-09 §4 |
| DS-09 §5 bounded candidate retrieval, CJK/coverage/JSON/interface | retained/refined | DS-09 §5 |
| DS-09 §6 grouped review, decisions, approval record, UI/interface | replaced by stable group lifecycle, duplicate-review and UX clauses | DS-09 §6.1–§6.8 |
| DS-09 §7 identity, stale, unknown, user-visible rules | retained/expanded | DS-09 §7.1–§7.5 |
| DS-09 §8 recovery, delayed responses, GI03 | retained/expanded | DS-09 §8 |
| DS-09 §9 interface, fixtures, limits | retained/reduced to V1 | DS-09 §9 + DS-10 §3 |
| DS-09 §10 negative cases | retained/replaced/expanded | DS-09 §10 |
| DS-09 §11 trace, §12 unresolved, §13 ADR-0009 | retained/updated | DS-09 §11–§13 |
| DS-10 §1 authority/disclosure | retained; asserted-actor and final R1 authority made explicit | DS-10 §1, DS-09 §7.4 |
| DS-10 §2 envelope, group, seven ops, grounding/certainty, unknowns | replaced: small envelope, two ops, typed catalog, anchors; five ops and rich certainty deferred | DS-10 §2, §2.7 |
| DS-10 §3 validation pipeline, error object/taxonomy, states | replaced by V1 envelope/group fault scopes and namespaces; detailed stage/error-object fields delegated to DS-12 implementation | DS-10 §4 |
| DS-10 §4 admission, determinism, receipts, idempotency | retained/expanded with terminal group and all-approval invalidation | DS-10 §5 |
| DS-10 §5 identity, context digest, stale, unknown | retained/expanded; request/attempt represented 1:1 in V1 | DS-10 §6, DS-09 §7 |
| DS-10 §6 recovery, held responses, GI03 | retained/expanded | DS-10 §7 |
| DS-10 §7 interface, commands, fixtures, limits | retained/reduced to V1 | DS-10 §9, §3.3 |
| DS-10 §8 negative cases | retained/replaced/expanded | DS-10 §10 |
| DS-10 §9 trace, §10 ADR-0010, §11 unresolved | retained/updated | DS-10 §10, §13, §12 |
| JCS canonicalization, payload proposal/run/attempt IDs, seven-op catalog | replaced | local canonical profile, trusted local IDs, two ops + deferred catalog |
| Scientific `TypeRef`/`Qty`/`TimeExpr`/`RoleBinding`/actual-use semantics | delegated to C-F01 and mapped | DS-04/05/07 `d3ae1a9`, DS-10 §2.7–§2.8 |
| File/dataset identity, authority, backup/restore/promotion | delegated to owning contracts | DS-03/DS-11 |
| Physical schema and migration | delegated | DS-12 |
| IH01/I12 phase compatibility | delegated to Project Control/coordinator; revised projection unmerged | `35355a2`, coordination record |
| Rich certainty/prefix-suffix grounding, five extra operations, JCS, raw held-response retention, diagnostics actor attribution | explicitly deferred from V1; reasons and counterexamples retained | DS-10 §2.6, §3, §12; DS-09 §8 |
| Genuine authorized AI, independent backup, promotion, export, upgrade, installation, user approval | retained as complete-R1 obligations | DS-10 §11, DS-09 §2 |

## 12. C-F01 coverage and remaining decisions

**C-F01 was read at `d3ae1a9`** (DS-04/05/07). It is static contract coverage only: the Domain documents state that no executable tests were run. C-F01 establishes the typed actual-use binding, exact pinned references, `Qty`/`TimeExpr`/`RoleBinding` semantics, DS-05 derived inverse views and DS-07 analysis-input separation. DS-10 §2.7–§2.8 maps these onto the two-operation wire and provides a complete synthetic group; runtime Domain implementation and full R1 coverage are not claimed.

The revised I12 projection at `35355a2` remains unmerged relative to the Domain branch baseline projection; this is an unresolved cross-lane integration dependency. Counterexamples requiring an additional operation or explicit deferral: correction (`revise_field`), mention resolution (`resolve_mention`), source-only attachment (`attach_source`), exact n-ary role cases not representable by binary edges, and dataset/analysis/figure chains. No third AI operation is introduced without an exact counterexample; report such a blocker rather than changing the operation catalog independently.

Remaining decisions: exact interval algebra for actual-use overlap/validity; `TimeExpr`/`Qty` serialization details under Domain review; mixed-group storage confirmation; approval authority after reviewer revocation; historical-receipt read authority; reopen policy; restore/promotion authority; migration policy; diagnostics code registry/pseudonymization; provider/RV-04 evidence.

## 13. ADR-0010 disposition recommendation (candidate)

ADR-0010 currently reads: “DCO可选，PRIMS权威认知独立，外部AI按授权”. Recommendation only: retain DCO optional/non-authoritative; PRIMS retains identity, revision, source, review and admission authority; one approved route/recipient/purpose/cost per attempt; bounded permitted context; no agent tools or arbitrary execution; no direct record/file/schema/permission write; no credential inheritance; manual transport only as a labeled bridge; no unattended admission or automatic retry; full local core without a model. Do not use ADR-0010 to select a provider, freeze a price, authorize disclosure or assert RV-04. Keep candidate; no registry edit or acceptance claim.

---

End of proposed V1 DS-10 contract. Related document: `architecture/DS09_R1_MINIMUM_CONTRACT.md`.
