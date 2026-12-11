# DS-10 R1 minimum contract — V1 wire envelope, catalog-typed semantics, validation and admission

Status: **proposed V1 candidate design contract (DS-10-A01)**, not accepted architecture, not implementation, not task acceptance, not an ADR disposition and not RV-04 evidence. Public-synthetic only. Revised from the D-R02 reconciliation, CD-01–CD-05 bounded amendment and the CD-R02 integration corrections IC-01–IC-14; starting HEAD `f9bcdacb9608a8203ec1af73f16e4631a36f6f2c`. The final integrated tree containing these corrections is the candidate source of truth for current cross-contract use; older pinned inputs remain historical evidence, not silently reinterpreted.

| Basis | Exact value |
|---|---|
| Starting contract HEAD | `f9bcdacb9608a8203ec1af73f16e4631a36f6f2c` |
| Core reviewed input | `f3524f21ebe8b430a2fefb89333d6d7532d647f5` (B-F02 final; 156/156 implementer-reported tests) |
| Domain reviewed input (current) | `835ccfb084dc7d83bcd53b85b12b5464bd133c75` (C-F02; CD-R01 B3–B7 corrections) |
| Domain reviewed input (historical C-F01) | `d3ae1a9c2935f83f7b291711691cc24c0680ba88` (read at review time; retained as history) |
| Engineering candidate | `a61ec439f12e57ae707fdfbfd3a00b7ebcdbe8cd` |
| IH01 repair | `35355a2bc2b7f811e3b7887ff0df8f748e264859` |
| Raw integration head | `e935504f4624736274048a837bb9ba221f91ebdc` (A + E + C + D + B merge commits, before these bounded corrections) |
| Coordination | `c59e811068694ba61d91e1cb442d040a43986aa8` |
| Claim | Package D, DS-09-A01 / DS-10-A01, `reserved_authorized` |
| Authorized paths | the two contract files plus the bounded CD-R02 correction paths |

C-F02 was applied at `835ccfb` as the current Domain typed-contract input; the earlier C-F01 reading at `d3ae1a9` and the frozen Intelligence input at `aca75b06` remain historical review references. The revised projection integrated from `35355a2` is present in this candidate. Runtime Domain evidence remains separate: no executable Domain tests exist. Cross-contract compatibility is claimed only for this integrated candidate, subject to independent delta review; it is not product acceptance or ADR approval.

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
| `base` historical revision-set encoding (PIN-01, §5.6) | **proposed narrow amendment DS-12-P02**, not accepted; compatible with every accepted fixture value |

V1 uses the small prototype envelope, two AI operations, catalog-typed semantic profiles, trusted local metadata, a local canonicalization profile, stable group identity and terminal admission. It does not implement the richer D-R02 envelope fields (`proposal_id`, `proposal_revision`, `interpretation_run_id`, `request_attempt_id`, `context`, `producer`, `base` in the model payload), the five extra DS-10 operations, or a provider transport.

CD-01: content equality is not scientific identity and never blocks distinct groups/proposals/requests; it may only produce a bounded authorized duplicate-review candidate. CD-02: every new proposal revision invalidates all previously unconsumed approvals; admitted groups and historical receipts remain. CD-03: a rejected group is locked and only explicit `reopen_group` creates a fresh review generation. CD-04: C-F01 typed semantics are mapped onto `create_object`/`add_relation` in §2.7–§2.8; no third AI operation is introduced.

## 1. Position, authority and disclosure

A proposal is **inert untrusted data**. It is not a record, truth, permission, instruction or receipt. Only validated, exactly approved, transactionally admitted records exist. Model output is untrusted at every layer.

The R1 boundary is one narrow round trip: build a bounded authorized context; persist request/attempt with both its complete context digest and its local authority binding digest before any external effect; dispatch through one approved route; receive a schema-versioned proposal; validate locally without writing; review independent groups; admit one dependency-closed group per operation; store an authoritative receipt.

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

This is a **narrow fixture catalog**, not full Domain coverage. C-F02 (`835ccfb`) is the current static typed-contract closure; §2.7 maps its `kind`, `TypeRef`, `TimeExpr`, `Qty`, `SrcRef` and `RoleBinding` requirements onto the wire profile. The earlier C-F01 reading at `d3ae1a9` is historical evidence. The catalog is versioned and hashed; the model sees it as disclosed context. A `text` slot is prose or a human label only; scientific quantity, time, role and epistemic semantics use typed kinds, never arbitrary strings.

### 2.3 Operations

Only two operations are permitted in V1.

`create_object`:

| Field | Rule |
|---|---|
| `op` | exactly `create_object` |
| `temp_id` | group-local unique non-empty string; resolves only inside that group |
| `type` | catalog key; no arbitrary type/version |
| `label` | non-empty text; human label, not identity |
| `attributes` | object keyed by catalog attributes; values use the §2.3.1 encoding |
| `unknowns` | optional list of `{slot, reason}` for required reference slots that are explicitly unknown; never an endpoint, ID or free-text identity; §2.3.1 |
| `field_evidence` | map from field path to `FieldEvidence`; required for every model-supplied scientific value and for every `unknowns` entry |
| `anchor` | `{start,end,quote}` exact code-point range in pinned source |

The authoritative typed values are defined once in §2.3.1: `text`, `integer` (exact JSON int, `abs(n) ≤ 2^53`, bool/float rejected), `time` (`TimeExpr`), `quantity` (`Qty`), `enum` (declared catalog values), `ref` and `unknown` (explicit reason where required). A `time` never guesses a timezone or converts a relative literal to an absolute instant. A `quantity` never applies a default unit, definition or precision, and reported uncertainty/precision is not upgraded to a stronger statistical claim.

`add_relation`:

| Field | Rule |
|---|---|
| `op` | exactly `add_relation` |
| `rel_type` | catalog relation key |
| `subject`, `object` | `{temp_id}` created in this group, or `{existing_id, expected_revision}` from the authorized candidate snapshot |
| `qualifiers` | catalog-defined; V1 minimum `role` and `evidence_status`; optional catalog-defined quantity/time, intent (`actual`/`planned`) and selection |
| `field_evidence` | map from qualifier path to `FieldEvidence`; required for every model-supplied scientific qualifier |
| `anchor` | exact source quote range |

Endpoint reference classes are distinct:

1. **Historical evidence pin** — `{existing_id, expected_revision}` for an AI V1 scientific endpoint. It must match an exact `(object_id, revision)` pair in the disclosed candidate snapshot. A newer current revision does **not** invalidate the pin; an unavailable, unauthorized or undisclosed exact pair is rejected with the single outward code `GROUP_REF_UNAVAILABLE` and is never retargeted to latest.
2. **Logical navigation reference** — `{existing_id}` without a revision. Allowed only where the catalog declares navigation semantics; never for actual-use, evidence, observation conditions, calibration/config pins or other scientific assertions.
3. **Mutation base** — an expected revision used by a mutation operation (manual correction/revise). Stale-base/CAS checks apply only here, never to historical pins.

A `temp_id` must be created in the same group. No cross-group references. No `depends_on`. Relations are binary; a role-bearing participant is one edge. The candidate snapshot may contain multiple independently authorized exact revisions of one object. Whether the C-F01 n-ary role/participant profile is fully representable remains a static-coverage check, not executable evidence.

`unresolved` items keep `mention`, `anchor`, `reason`, `candidate_ids`; candidates must be in the snapshot. Unknowns are explicit; no fabricated quote, date, unit, identity or cause.

#### 2.3.1 Authoritative typed encoding

All V1 examples use the following one encoding; §2.7 maps C-F01/C-F02 constructs onto it and does not define a second encoding.

```
TypeRef  = {"id": namespaced stable id, "version": integer}
Ref      = {"existing_id": id, "expected_revision": int}   // historical evidence pin
         | {"existing_id": id}                              // logical navigation only
         | {"temp_id": group-local id}                       // created in this group
ActorRef = {"actor_id": namespaced stable local actor id}   // resolved in authorized context
Qty      = {"definition": TypeRef, "value": decimal string,
            "unit": string, "original_literal": string,
            "uncertainty": {"kind": "reported"|"standard"|"expanded"|"unknown",
                            "value"?: decimal string, "literal"?: string,
                            "coverage"?: string|"unknown"},
            "reported_precision": string|{"unknown":true,"reason":string},
            "status": "known"|"unknown", "qualifiers"?: object}
TrustedContextRef = {"context_ref": string,
                     "value": null|boolean|string|integer} // exact value at context.trusted_context[ref]
TimeExpr = {"kind": "instant"|"interval"|"relative"|"unknown",
            "value"?: string, "start"?: TimeExpr, "end"?: TimeExpr,
            "timezone"?: offset|"unknown", "precision"?: "day"|"hour"|"minute"|...,
            "literal"?: string, "anchor"?: source anchor,
            "reference_time"?: TrustedContextRef,
            "relative_anchor"?: source anchor, "uncertainty"?: object,
            "status"?: "reported"|"measured"|"unknown"}
Enum     = declared catalog value; no free text outside the declared set
Unknown  = {"unknown": true, "reason": string}  // reason required where the slot is required
Unknowns = list<{"slot": string, "reason": string}>         // required reference slot, not an endpoint
EvidenceStatus = "stated"|"inferred"|"pending"
FieldEvidence = {"basis": "source_anchor"|"trusted_context"|"derived"|"unknown",
                 "anchor"?: {"start":int,"end":int,"quote":string},
                 "context_ref"?: TrustedContextRef,
                 "derivation"?: string, "reason"?: string,
                 "certainty": "explicit_statement"|"deterministic_normalization"|
                              "contextual_resolution"|"inferred_interpretation"|
                              "generated_suggestion"|"unknown"|"conflict",
                 "epistemic_status": "reported"|"measured"|"derived"|"estimated"|
                                     "assumed"|"inferred"|"unknown"}
```

`create_object` and `add_relation` carry `field_evidence` keyed by the asserted field path (`attributes.<name>`, `qualifiers.<name>`, `unknowns.<slot>`, or `$assertion` for the relation as a whole). This restores the minimum per-field provenance/derivation/certainty contract of DS02_CAPTURE_ADMISSION §2; only richer D-R02 certainty/prefix–suffix grounding is deferred. Every model-supplied scientific value must have evidence; an operation-level `anchor` grounds the operation/relationship itself, not every field. `inferred_interpretation` must state its derivation and may not be rendered as explicit observation. `reported`, `measured`, `inferred`, `assumed` and `unknown` remain distinct; missing numerical precision or uncertainty type remains unknown.

Domain `field_provenance` (DS-04 §2; DS-05/DS-07 use the same envelope field) maps one-to-one to wire `field_evidence`: Domain `source_ref` becomes `basis`/`anchor`, `selector` becomes the field path, `derivation` maps directly, and `certainty` uses the same value set. The wire profile adds `epistemic_status`, explicit `unknown`, and the resolved `trusted_context` reference; it does not define a second provenance model.

**Trusted context.** Every `TrustedContextRef`, whether it appears in `TimeExpr.reference_time` or in `FieldEvidence.context_ref`, is valid only when its `context_ref` names an entry in the disclosed, digest-bound `context.trusted_context` map and its `value` exactly equals that entry's value. The same exact-match check applies to relative-time resolution and to per-field evidence; there is no second resolution path. A model-supplied reference outside that permitted surface, an invented identifier, a missing entry, or a value mismatch is unresolved and blocks the affected group with the generic outward `GROUP_TRUSTED_CONTEXT`; it never becomes trusted evidence, is never filled from local state, never falls back to a neighboring or processing-time value, and the outward error does not echo the undisclosed reference or reveal whether it exists. Local-only authority/lifecycle metadata (for example binding lifecycle, grants, route or policy) is not placed in `trusted_context` merely so a hash can be computed or the model can name it; if it must be bound, only its locally computed digest is used.

**Evidence-status consistency.** `evidence_status` uses only `stated`, `inferred` or `pending`. A `stated` assertion requires explicit or deterministic support (a matching source anchor with `explicit_statement`/`deterministic_normalization`, or a resolved trusted context). An `inferred` assertion requires `basis:"derived"` and `certainty:"inferred_interpretation"`; it must not be rendered as `stated`. `pending` is used only for a declared unresolved/pending participant, never as a silent substitute for a stated or inferred association.

**Unknown references.** A required reference slot is valid only when exactly one of (a) the corresponding typed edge/attribute is present, or (b) an `unknowns` entry with a non-empty reason and `field_evidence` at `unknowns.<slot>` exists. Both or neither is `GROUP_SEMANTIC`. An `unknowns` entry never carries an ID, revision or free-text identity, and it never duplicates an actual-use endpoint as an independently writable attribute. This applies to attempt `plan_ref` and binding `configuration_ref`; the mandatory actual-use endpoints `binding_of_attempt` and `binding_uses_instrument` remain edges and cannot be replaced by an unknown.

`calibration_refs` follows DS-04 §3.9 and is **optional**, not a required slot. Zero calibration edges is valid and does not imply that calibration was valid, that calibration was unnecessary, or that no calibration was used; it records only that no calibration reference is established for this binding. An explicit `unknowns` entry for `calibration_refs` with a reason and `field_evidence` may be supplied when the source states an unresolved calibration, but it is not mandatory. When calibration references are present, each is an exact authorized pinned revision (`binding_uses_calibration`), and absence never falls back to a template, latest revision, or an adjacent run.

Intervals are half-open `[start,end)`. Adjacent intervals are non-overlapping only when (a) each interval carries explicit field evidence at `attributes.effective_scope.start` and `attributes.effective_scope.end`, and (b) a field-evidence entry at `attributes.effective_scope.boundary` anchors an actual source expression that states the common transition. Printed minute endpoints alone, even when the same minute text appears as one range's end and the next range's start, do not establish the common transition: the result is `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` and review, never an assumed disjoint interval. Seconds or finer precision are never invented. A `binding_status` (`active`/`superseded`/`withdrawn`) is trusted local lifecycle, separate from calibration validity or applicability; it is not model-writable and the three axes are never collapsed into one status. The plan/realize relation uses a pinned plan ref and an intent qualifier (`actual`/`planned`); planned intent does not prove execution.

### 2.4 Anchors and types

Anchors are exact code-point ranges over the stored source text, no normalization. `start`/`end` are exact integers; `0 <= start < end <= len(text)`; `quote == text[start:end]`. A fabricated quote or offset is rejected; a missing anchor blocks the group. Literal source text, reported time text and reported precision are retained; canonical numeric representation is separate.

### 2.5 Synthetic proposal fixture

This narrow fixture uses §2.3.1 `field_evidence`; the operation anchor grounds the event/relation, while each asserted attribute carries its own anchor/unknown marker. The `occurred` relative literal is resolved against the disclosed capture reference time in `context.trusted_context`, with day precision and no invented time. `g2` is intentionally blocked by a fabricated operation anchor; its attributes are all explicit unknown and carry field evidence, so the deterministic primary error is `GROUP_ANCHOR` with no secondary field-evidence defect. The fixture is synthetic and not a claim of measured scientific truth.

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
              "value": "2026-12-10",
              "timezone": "+09:00",
              "precision": "day",
              "reference_time": {
                "context_ref": "ctx:source.captured_at",
                "value": "2026-12-11T09:30:00+09:00"
              },
              "status": "reported"
            },
            "attempt_count": 3,
            "observation": { "unknown": true, "reason": "not stated in source" }
          },
          "field_evidence": {
            "attributes.occurred": {
              "basis": "source_anchor",
              "anchor": { "start": 0, "end": 2, "quote": "昨天" },
              "derivation": "relative day resolved deterministically against the disclosed capture reference time ctx:source.captured_at; date precision retained; no time invented",
              "certainty": "deterministic_normalization",
              "epistemic_status": "reported"
            },
            "attributes.attempt_count": {
              "basis": "source_anchor",
              "anchor": { "start": 15, "end": 17, "quote": "3次" },
              "certainty": "explicit_statement",
              "epistemic_status": "reported"
            },
            "attributes.observation": {
              "basis": "unknown",
              "reason": "no observation value stated",
              "certainty": "unknown",
              "epistemic_status": "unknown"
            }
          },
          "anchor": { "start": 7, "end": 15, "quote": "测量了氧化镓薄膜" }
        },
        {
          "op": "add_relation",
          "rel_type": "measured_specimen",
          "subject": { "temp_id": "tmp_measure" },
          "object": { "existing_id": "sm_syn_ga2o3_film", "expected_revision": 4 },
          "qualifiers": { "role": "specimen", "evidence_status": "stated" },
          "field_evidence": {
            "$assertion": {
              "basis": "source_anchor",
              "anchor": { "start": 7, "end": 15, "quote": "测量了氧化镓薄膜" },
              "certainty": "explicit_statement",
              "epistemic_status": "reported"
            }
          },
          "anchor": { "start": 7, "end": 15, "quote": "测量了氧化镓薄膜" }
        },
        {
          "op": "add_relation",
          "rel_type": "used_instrument",
          "subject": { "temp_id": "tmp_measure" },
          "object": { "existing_id": "ins_syn_spectrometer_a", "expected_revision": 7 },
          "qualifiers": { "role": "instrument", "evidence_status": "stated" },
          "field_evidence": {
            "$assertion": {
              "basis": "source_anchor",
              "anchor": { "start": 3, "end": 7, "quote": "光谱仪A" },
              "certainty": "explicit_statement",
              "epistemic_status": "reported"
            }
          },
          "anchor": { "start": 3, "end": 7, "quote": "光谱仪A" }
        }
      ]
    },
    {
      "group_key": "g2",
      "summary": "blocked fixture: fabricated operation anchor; all attributes explicit unknown",
      "operations": [
        {
          "op": "create_object",
          "temp_id": "tmp_bad",
          "type": "configuration_change",
          "label": "synthetic blocked change",
          "attributes": {
            "occurred": { "unknown": true, "reason": "not stated in source" },
            "component": { "unknown": true, "reason": "not stated in source" },
            "note": { "unknown": true, "reason": "not stated in source" }
          },
          "field_evidence": {
            "attributes.occurred": {
              "basis": "unknown",
              "reason": "not stated in source",
              "certainty": "unknown",
              "epistemic_status": "unknown"
            },
            "attributes.component": {
              "basis": "unknown",
              "reason": "not stated in source",
              "certainty": "unknown",
              "epistemic_status": "unknown"
            },
            "attributes.note": {
              "basis": "unknown",
              "reason": "not stated in source",
              "certainty": "unknown",
              "epistemic_status": "unknown"
            }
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

### 2.6 Operation sufficiency and C-F01/C-F02 coverage

C-F01 was read at `d3ae1a9` for the original DS-04/05/07 closure and C-F02 is applied at `835ccfb` (CD-R01 B3–B7 corrections); `aca75b06` remains the historical frozen-Intelligence reference. The Domain input is a **static typed-contract closure**, not executable evidence; the Domain documents state that no tests were run. It fixes `ConfigurationUseBinding` as the authoritative actual-use occurrence, the DS-05 derived inverse views, and the separate DS-07 `AnalysisInputBinding`.

`create_object` + `add_relation` + catalog types/qualifiers can represent the C-F02 profiles in §2.7 without a third AI operation: a binding is one typed object plus its exact edges; an attempt/observation is a typed object plus qualified relations. This is a design-coverage claim only. No executable tests, Domain validation implementation or complete-R1 coverage is claimed.

Minimum per-field certainty is **restored** in V1 by the §2.3.1 `field_evidence` map, including the `inferred` epistemic status, explicit unknowns, trusted-context resolution and stated/inferred consistency. Only the richer D-R02 certainty vocabulary (prefix/suffix grounding, generated alternative scoring and similar rich forms) remains deferred; minimum certainty is not deferred.

Counterexamples that may require an additional operation (recorded, not implemented):

- Correcting an existing record/field with expected base: V1 has no AI `revise_field`; corrections remain manual/service operations.
- Resolving an unresolved mention to an existing record requires `resolve_mention`; V1 retains it as `unresolved`.
- A source-only fact attached to an existing record with no new object may require `attach_source`; V1 uses a relation or a new object and does not prove every case.
- A true n-ary event with participant roles not representable by one binary relation per role: C-F01/C-F02 role/participant semantics must be checked; do not add an operation without an exact counterexample.
- Dataset/analysis/figure chains require DS-07 types and later scope; they are not claimed here.

### 2.7 C-F01/C-F02 typed semantic mapping

The C-F01/C-F02 verification profile extends the narrow catalog with the entries below. Existing `specimen` and `instrument` resolve to `prims.specimen@1` and `prims.instrument@1`; the narrow catalog remains the digest-bound fixture in §2.2. Domain `field_provenance` (DS-04 §2) maps to wire `field_evidence` as defined in §2.3.1.

| Type key | TypeRef | Attributes / declared enums |
|---|---|---|
| `experiment_attempt` | `prims.experiment_attempt@1` v1 | `status` enum `{started,paused,resumed,completed,aborted,failed,unknown}` (exact DS-04 §3.6); `actual_start` time; `actual_end` time; `operator` `ActorRef`|unknown; reserved `unknowns` slot `plan_ref` when no `attempt_realizes_plan` edge exists |
| `configuration_use_binding` | `prims.configuration_use_binding@1` v1 | `role` enum `{pump_path,probe_path,analyzer_path,detector_chain,environment,other}`; `effective_scope` time; `applicability` enum `{actual,reported,assumed,unknown}`; optional `calibration_refs` (zero or more exact pins; absence is not evidence of valid, unnecessary or absent calibration); reserved `unknowns` slot `configuration_ref` when no `binding_uses_configuration` edge exists, and optionally `calibration_refs` when an unresolved calibration is explicitly stated. `binding_status` is trusted local lifecycle, not model-writable and not a wire attribute |
| `observation` | `prims.observation@1` v1 | `quantity` quantity; `epistemic_status` enum `{observed,measured,derived,estimated,reported,unknown}` (exact DS-04 §3.7); `observation_time` time |
| `configuration_revision` | `prims.configuration_revision@1` v1 | `label` text |
| `calibration` | `prims.calibration@1` v1 | `label` text; validity is separate from binding lifecycle |
| `experiment_plan` | `prims.experiment_plan@1` v1 | `label` text |

| Relation type | Subject → object | Qualifiers |
|---|---|---|
| `attempt_realizes_plan` | attempt → experiment_plan | `intent` enum `{actual,planned}`, `evidence_status` |
| `attempt_participates` | attempt → specimen | `role`, `evidence_status` |
| `binding_of_attempt` | binding → attempt | `evidence_status` |
| `binding_uses_instrument` | binding → instrument | `evidence_status` |
| `binding_uses_configuration` | binding → configuration_revision | `evidence_status` |
| `binding_uses_calibration` | binding → calibration | `evidence_status` |
| `observation_of_attempt` | observation → attempt | `evidence_status` |
| `observation_of_specimen` | observation → specimen | `role`, `evidence_status` |
| `observation_uses_condition` | observation → configuration_use_binding | `evidence_status` |

Minimum wire mappings:

| C-F01/C-F02 construct | V1 wire mapping | Validation |
|---|---|---|
| `TypeRef` | `type` is a catalog key; trusted catalog resolves `{type_id, kind, version}` | Unknown key/version blocked; model cannot supply a type version |
| pinned `Ref` | `{existing_id, expected_revision}` | Exact `(id, revision)` must be in the disclosed candidate snapshot; historical pinned revisions are valid even when a newer revision exists; missing/unauthorized pair blocked |
| logical `Ref` | `{existing_id}` without revision | Allowed only for catalog-declared navigation; forbidden for actual-use, evidence, observation conditions and calibration/config pins |
| group-local `Ref` | `{temp_id}` | Resolves only to a creation in the same group; revision 1 at admission |
| `Qty` | the single §2.3.1 `Qty` shape | Definition/version/unit required or explicit unknown; decimal string, no binary float; original literal, reported precision and uncertainty type retained without upgrading |
| `TimeExpr` | the single §2.3.1 `TimeExpr` shape | Interval endpoints may be unknown; half-open `[start,end)`; no normalization, interpolation or date-only-to-midnight; relative anchors to source; a `reference_time` must resolve exactly against the disclosed `trusted_context`; minute precision never implies finer precision |
| `SrcRef` | proposal `source` + operation `anchor` + per-field `field_evidence` | Exact source revision and quote per asserted field; an operation anchor alone does not ground every value |
| `FieldEvidence` | §2.3.1 `FieldEvidence` map on `create_object`/`add_relation` | Every model-supplied scientific value/qualifier and every `unknowns` entry; source anchor, resolved trusted context, derived/inferred or explicit unknown; epistemic status distinct; minimum certainty restored, rich certainty still deferred |
| `field_provenance` | Domain `{source_ref, selector, derivation, certainty}` maps to wire `{basis, anchor, derivation, certainty}` plus `field_evidence` path and `epistemic_status` | One provenance model; no second Domain/wire representation |
| `ActorRef` | `{"actor_id": stable local actor id}` resolved in authorized context, or explicit `unknown` | Arbitrary actor-identity text is rejected; scientific operator identity is not application authorization |
| `RoleBinding` | `add_relation` endpoint qualifiers `{role, evidence_status, time?, quantity?, selection?, intent?}` with `field_evidence` | Role declared by relation catalog; one binary edge per role/participant; `intent` is `actual`/`planned`; no invented flattening; `evidence_status` is `stated`/`inferred`/`pending` and must match the assertion evidence |
| `Plan/realize` | `attempt_realizes_plan` relation to a pinned plan ref with `intent` = `actual`/`planned` | Planned intent never proves execution; pinned plan ref resolution follows B1; an attempt with no plan edge must carry an explicit `unknowns` entry for `plan_ref` |
| `ConfigurationUseBinding` | `create_object` type `configuration_use_binding` plus `binding_of_attempt`, `binding_uses_instrument`, `binding_uses_configuration`, optional `binding_uses_calibration` edges with field evidence | Binding object is the only authoritative actual-use occurrence; configuration may be explicit `unknown` with reason and never falls back to latest/template; calibration is optional, and no calibration edge does not mean valid, unnecessary or no calibration use; present calibration refs are exact authorized pins; `supersedes`/unknowns retain history; binding lifecycle is trusted local metadata separate from calibration validity; no attempt-side configuration/calibration attribute or `attempt_used_configuration` relation; no duplicate representation |
| interval boundary | `attributes.effective_scope.start`/`.end` field evidence plus `attributes.effective_scope.boundary` anchor | Half-open `[start,end)`; adjacency accepted only with an actual source anchor for the common transition; printed minute endpoints alone yield `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` |

Actual-use conflict rule: conflict key is `(logical attempt_id, instrument_id, role)` over active bindings, independent of the pinned attempt revision. Known overlapping intervals are blocking (`GROUP_ACTUAL_USE_CONFLICT`); unknown/coarse overlap yields `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate, never an assumed non-overlap. Superseded/withdrawn bindings remain historical but do not count as active. A binding correction creates a new revision with `revision_of`; it does not reset the conflict history, and attempt revision changes do not reset the key.

Duplicate-representation rule: a binding's `configuration_ref`/`calibration_refs` exist only as edges; an attempt attribute or `attempt_used_configuration`/`attempt_used_calibration` relation that repeats actual use is `GROUP_DUPLICATE_ACTUAL_USE`, not an alternate fact. `calibration_refs` being optional does not make a repeated calibration edge or attribute valid, and an absent calibration edge is not a negative calibration fact. DS-05 inverse views are derived, never writable.

### 2.8 Complete C-F01/C-F02 synthetic group

The source is intentionally ambiguous: it gives no timezone, operator, completion status, plan, measurement method or uncertainty type, and its two binding ranges print only minute-precision boundaries. Those gaps remain explicit unknown/`reported` values; they are not filled from local conventions. `actual_start`/`actual_end` are printed-range boundaries with unknown timezone; the quantity `1240 ± 60` is a reported literal, not standard uncertainty, 1-sigma, or one-count precision. C2 and C3 are distinct configuration-state record identities, not envelope revisions. The two binding ranges share the printed minute text `11:30`, but the source never states a common transition; the pair is therefore `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` and requires review, not an automatically admissible disjoint-interval example. The `active` binding lifecycle is trusted local metadata set by the service at admission, not a source fact and not model-writable.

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
| binding role | 55 | 59 | `泵浦路径` |
| binding b1 interval | 60 | 71 | `11:00-11:30` |
| binding b1 start | 60 | 65 | `11:00` |
| binding b1 end | 66 | 71 | `11:30` |
| config C2 | 77 | 79 | `C2` |
| binding b2 interval | 80 | 91 | `11:30-12:00` |
| binding b2 start | 80 | 85 | `11:30` |
| binding b2 end | 86 | 91 | `12:00` |
| config C3 | 97 | 99 | `C3` |

Disclosed pinned candidates (the snapshot may contain multiple exact revisions of one object):

| Object | Revision | Type |
|---|---|---|
| `ins_syn_spectrometer_a` | 1 | instrument |
| `sm_syn_ga2o3_film` | 1 | specimen |
| `cfg_syn_pump_c2` | 1 | configuration_revision (C2 actual state) |
| `cfg_syn_pump_c3` | 1 | configuration_revision (C3 actual state) |

```json
{
  "group_key": "cf01",
  "summary": "C-F01 attempt, two configuration-use bindings with an ambiguous 11:30 boundary, and a typed observation",
  "operations": [
    {
      "op": "create_object",
      "temp_id": "tmp_attempt",
      "type": "experiment_attempt",
      "label": "synthetic experiment attempt",
      "attributes": {
        "status": { "unknown": true, "reason": "completion not stated in source" },
        "actual_start": {
          "kind": "instant",
          "literal": "2026-01-05 11:00",
          "timezone": "unknown",
          "precision": "minute",
          "status": "reported"
        },
        "actual_end": {
          "kind": "instant",
          "literal": "2026-01-05 12:00",
          "timezone": "unknown",
          "precision": "minute",
          "status": "reported"
        },
        "operator": { "unknown": true, "reason": "operator not stated in source" }
      },
      "unknowns": [
        { "slot": "plan_ref", "reason": "plan not stated in source" }
      ],
      "field_evidence": {
        "attributes.status": {
          "basis": "unknown",
          "reason": "completion not stated",
          "certainty": "unknown",
          "epistemic_status": "unknown"
        },
        "attributes.actual_start": {
          "basis": "source_anchor",
          "anchor": { "start": 0, "end": 22, "quote": "2026-01-05 11:00-12:00" },
          "derivation": "printed range boundary; source gives no timezone",
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.actual_end": {
          "basis": "source_anchor",
          "anchor": { "start": 0, "end": 22, "quote": "2026-01-05 11:00-12:00" },
          "derivation": "printed range boundary; source gives no timezone",
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.operator": {
          "basis": "unknown",
          "reason": "operator not stated",
          "certainty": "unknown",
          "epistemic_status": "unknown"
        },
        "unknowns.plan_ref": {
          "basis": "unknown",
          "reason": "plan not stated in source",
          "certainty": "unknown",
          "epistemic_status": "unknown"
        }
      },
      "anchor": { "start": 0, "end": 22, "quote": "2026-01-05 11:00-12:00" }
    },
    {
      "op": "add_relation",
      "rel_type": "attempt_participates",
      "subject": { "temp_id": "tmp_attempt" },
      "object": { "existing_id": "sm_syn_ga2o3_film", "expected_revision": 1 },
      "qualifiers": { "role": "specimen", "evidence_status": "stated" },
      "field_evidence": {
        "$assertion": {
          "basis": "source_anchor",
          "anchor": { "start": 23, "end": 35, "quote": "用光谱仪A测量氧化镓薄膜" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        }
      },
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
          "start": { "kind": "instant", "literal": "2026-01-05 11:00", "timezone": "unknown", "precision": "minute" },
          "end": { "kind": "instant", "literal": "2026-01-05 11:30", "timezone": "unknown", "precision": "minute" },
          "precision": "minute",
          "status": "reported"
        },
        "applicability": "reported"
      },
      "field_evidence": {
        "attributes.role": {
          "basis": "source_anchor",
          "anchor": { "start": 55, "end": 59, "quote": "泵浦路径" },
          "certainty": "deterministic_normalization",
          "epistemic_status": "reported"
        },
        "attributes.effective_scope": {
          "basis": "source_anchor",
          "anchor": { "start": 60, "end": 71, "quote": "11:00-11:30" },
          "derivation": "half-open interval from printed range; no common-transition anchor",
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.effective_scope.start": {
          "basis": "source_anchor",
          "anchor": { "start": 60, "end": 65, "quote": "11:00" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.effective_scope.end": {
          "basis": "source_anchor",
          "anchor": { "start": 66, "end": 71, "quote": "11:30" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.applicability": {
          "basis": "source_anchor",
          "anchor": { "start": 60, "end": 71, "quote": "11:00-11:30" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        }
      },
      "anchor": { "start": 60, "end": 71, "quote": "11:00-11:30" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_of_attempt",
      "subject": { "temp_id": "tmp_b1" },
      "object": { "temp_id": "tmp_attempt" },
      "qualifiers": { "evidence_status": "inferred" },
      "field_evidence": {
        "$assertion": {
          "basis": "derived",
          "derivation": "binding is associated with the attempt by the shared synthetic source note; not separately stated",
          "certainty": "inferred_interpretation",
          "epistemic_status": "inferred"
        }
      },
      "anchor": { "start": 60, "end": 71, "quote": "11:00-11:30" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_instrument",
      "subject": { "temp_id": "tmp_b1" },
      "object": { "existing_id": "ins_syn_spectrometer_a", "expected_revision": 1 },
      "qualifiers": { "evidence_status": "inferred" },
      "field_evidence": {
        "$assertion": {
          "basis": "derived",
          "derivation": "the source states the instrument for the measurement event, not separately for this binding; the binding inherits the instrument for the same attempt",
          "certainty": "inferred_interpretation",
          "epistemic_status": "inferred"
        }
      },
      "anchor": { "start": 24, "end": 28, "quote": "光谱仪A" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_configuration",
      "subject": { "temp_id": "tmp_b1" },
      "object": { "existing_id": "cfg_syn_pump_c2", "expected_revision": 1 },
      "qualifiers": { "evidence_status": "stated" },
      "field_evidence": {
        "$assertion": {
          "basis": "source_anchor",
          "anchor": { "start": 77, "end": 79, "quote": "C2" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        }
      },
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
          "start": { "kind": "instant", "literal": "2026-01-05 11:30", "timezone": "unknown", "precision": "minute" },
          "end": { "kind": "instant", "literal": "2026-01-05 12:00", "timezone": "unknown", "precision": "minute" },
          "precision": "minute",
          "status": "reported"
        },
        "applicability": "reported"
      },
      "field_evidence": {
        "attributes.role": {
          "basis": "source_anchor",
          "anchor": { "start": 55, "end": 59, "quote": "泵浦路径" },
          "certainty": "deterministic_normalization",
          "epistemic_status": "reported"
        },
        "attributes.effective_scope": {
          "basis": "source_anchor",
          "anchor": { "start": 80, "end": 91, "quote": "11:30-12:00" },
          "derivation": "half-open interval from printed range; no common-transition anchor",
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.effective_scope.start": {
          "basis": "source_anchor",
          "anchor": { "start": 80, "end": 85, "quote": "11:30" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.effective_scope.end": {
          "basis": "source_anchor",
          "anchor": { "start": 86, "end": 91, "quote": "12:00" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.applicability": {
          "basis": "source_anchor",
          "anchor": { "start": 80, "end": 91, "quote": "11:30-12:00" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        }
      },
      "anchor": { "start": 80, "end": 91, "quote": "11:30-12:00" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_of_attempt",
      "subject": { "temp_id": "tmp_b2" },
      "object": { "temp_id": "tmp_attempt" },
      "qualifiers": { "evidence_status": "inferred" },
      "field_evidence": {
        "$assertion": {
          "basis": "derived",
          "derivation": "binding is associated with the attempt by the shared synthetic source note; not separately stated",
          "certainty": "inferred_interpretation",
          "epistemic_status": "inferred"
        }
      },
      "anchor": { "start": 80, "end": 91, "quote": "11:30-12:00" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_instrument",
      "subject": { "temp_id": "tmp_b2" },
      "object": { "existing_id": "ins_syn_spectrometer_a", "expected_revision": 1 },
      "qualifiers": { "evidence_status": "inferred" },
      "field_evidence": {
        "$assertion": {
          "basis": "derived",
          "derivation": "the source states the instrument for the measurement event, not separately for this binding; the binding inherits the instrument for the same attempt",
          "certainty": "inferred_interpretation",
          "epistemic_status": "inferred"
        }
      },
      "anchor": { "start": 24, "end": 28, "quote": "光谱仪A" }
    },
    {
      "op": "add_relation",
      "rel_type": "binding_uses_configuration",
      "subject": { "temp_id": "tmp_b2" },
      "object": { "existing_id": "cfg_syn_pump_c3", "expected_revision": 1 },
      "qualifiers": { "evidence_status": "stated" },
      "field_evidence": {
        "$assertion": {
          "basis": "source_anchor",
          "anchor": { "start": 97, "end": 99, "quote": "C3" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        }
      },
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
          "original_literal": "1240 ± 60",
          "uncertainty": { "kind": "reported", "literal": "± 60", "coverage": "unknown" },
          "reported_precision": { "unknown": true, "reason": "no precision convention stated" },
          "status": "known"
        },
        "epistemic_status": "reported",
        "observation_time": {
          "kind": "instant",
          "literal": "11:20",
          "timezone": "unknown",
          "precision": "minute",
          "status": "reported"
        }
      },
      "field_evidence": {
        "attributes.quantity": {
          "basis": "source_anchor",
          "anchor": { "start": 45, "end": 54, "quote": "1240 ± 60" },
          "derivation": "decimal value and printed uncertainty literal; no uncertainty type or precision stated",
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.epistemic_status": {
          "basis": "source_anchor",
          "anchor": { "start": 45, "end": 54, "quote": "1240 ± 60" },
          "derivation": "reported count; no independent measurement procedure recorded",
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        },
        "attributes.observation_time": {
          "basis": "source_anchor",
          "anchor": { "start": 36, "end": 41, "quote": "11:20" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        }
      },
      "anchor": { "start": 45, "end": 54, "quote": "1240 ± 60" }
    },
    {
      "op": "add_relation",
      "rel_type": "observation_of_attempt",
      "subject": { "temp_id": "tmp_obs" },
      "object": { "temp_id": "tmp_attempt" },
      "qualifiers": { "evidence_status": "inferred" },
      "field_evidence": {
        "$assertion": {
          "basis": "derived",
          "derivation": "11:20 lies within the printed 11:00-12:00 attempt range",
          "certainty": "inferred_interpretation",
          "epistemic_status": "inferred"
        }
      },
      "anchor": { "start": 36, "end": 41, "quote": "11:20" }
    },
    {
      "op": "add_relation",
      "rel_type": "observation_of_specimen",
      "subject": { "temp_id": "tmp_obs" },
      "object": { "existing_id": "sm_syn_ga2o3_film", "expected_revision": 1 },
      "qualifiers": { "role": "specimen", "evidence_status": "stated" },
      "field_evidence": {
        "$assertion": {
          "basis": "source_anchor",
          "anchor": { "start": 23, "end": 35, "quote": "用光谱仪A测量氧化镓薄膜" },
          "certainty": "explicit_statement",
          "epistemic_status": "reported"
        }
      },
      "anchor": { "start": 30, "end": 35, "quote": "氧化镓薄膜" }
    },
    {
      "op": "add_relation",
      "rel_type": "observation_uses_condition",
      "subject": { "temp_id": "tmp_obs" },
      "object": { "temp_id": "tmp_b1" },
      "qualifiers": { "evidence_status": "inferred" },
      "field_evidence": {
        "$assertion": {
          "basis": "derived",
          "derivation": "11:20 lies in the half-open [11:00,11:30) binding interval",
          "certainty": "inferred_interpretation",
          "epistemic_status": "inferred"
        }
      },
      "anchor": { "start": 36, "end": 41, "quote": "11:20" }
    }
  ]
}
```

Historical-pin fixture (independent of the C2/C3 actual-state example):

```json
{
  "object_id": "cfg_syn_pump_700",
  "current_revision": 3,
  "disclosed_pinned_pairs": [
    { "revision": 2 },
    { "revision": 3 }
  ],
  "accepted_historical_pin": { "existing_id": "cfg_syn_pump_700", "expected_revision": 2 },
  "mutation_base_example": { "existing_id": "cfg_syn_pump_700", "expected_revision": 2 },
  "undisclosed_pin": { "existing_id": "cfg_syn_pump_700", "expected_revision": 1 }
}
```

The pinned revision 2 remains valid while revision 3 is current. A mutation using expected revision 2 when current is 3 is the only stale-CAS case; revision 1, not disclosed, is `GROUP_REF_UNAVAILABLE` and is never retargeted to 3.

Resolution and atomic validation for this group:

1. `tmp_attempt` resolves to a new attempt revision 1; `tmp_b1`/`tmp_b2` resolve to new binding revision 1 records; `tmp_obs` resolves to a new observation revision 1.
2. `cfg_syn_pump_c2` and `cfg_syn_pump_c3` are **distinct configuration-state record identities**, each revision 1. They are not envelope revisions of one configuration object. The separate historical-pin fixture above pins `cfg_syn_pump_700` revisions 2 and 3; revision 2 remains valid while 3 is current, and only a mutation using 2 as a CAS base becomes stale.
3. All operations are one dependency-closed group and one admission transaction; any unresolved ref, type/attribute/qualifier error, anchor mismatch, field-evidence failure or actual-use conflict blocks the whole group. No partial attempt/binding/observation records are admitted.
4. The two binding intervals `[11:00,11:30)` and `[11:30,12:00)` are **not established as disjoint**. Each interval now carries explicit `attributes.effective_scope.start`/`.end` anchors, but no `attributes.effective_scope.boundary` entry anchors a source expression stating the common transition; the repeated printed minute text is not such a transition statement. The result is `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, requiring review; it is not an automatically admissible disjoint-interval example. Known overlap remains `GROUP_ACTUAL_USE_CONFLICT`; unknown/coarse overlap is never an assumed non-overlap. Minute precision is not extended.
5. Only `configuration_use_binding` plus its edges represent actual use. Both cf01 bindings carry `binding_of_attempt`, `binding_uses_instrument` and `binding_uses_configuration`, and neither carries a calibration edge. Under DS-04 §3.9 that is valid because `calibration_refs` is optional: it does not assert valid calibration, does not assert that calibration was unnecessary, and does not assert that no calibration was used. No `unknowns` entry is required for this optional slot; an explicit reason-bearing unknown could be supplied when the source states an unresolved calibration, but the fixture does not need one. Any present calibration reference would have to be an exact authorized pin. An attempt-side `configuration_ref`/`calibration_refs` attribute, `attempt_used_configuration` relation or duplicate binding edge set is `GROUP_DUPLICATE_ACTUAL_USE`, not a second fact. The binding `active` lifecycle is trusted local metadata set at admission, not model input; DS-05 inverse views are derived; binding lifecycle is separate from calibration validity.
6. Field evidence is required for every asserted attribute/qualifier and for the attempt's explicit `unknowns.plan_ref` slot: status/operator/plan are explicit unknown, times retain literal `unknown` timezone and minute precision, quantity uncertainty is `reported` with `coverage:"unknown"` and no invented precision, `binding_of_attempt` and `binding_uses_instrument` are `inferred` with matching inferred evidence, and `observation_uses_condition` is `inferred_interpretation` from the printed interval. `reported`, `measured`, `inferred` and `unknown` are not collapsed.
7. Conflict detection uses the stable logical attempt ID, instrument ID and role, so a later attempt revision does not reset an existing active binding conflict. A binding correction uses `revision_of` and retains history; it does not overwrite or re-key the binding.

Positive boundary-evidence shape (static, separate from the digest fixture): an interval pair is accepted as non-overlapping only when both intervals carry `attributes.effective_scope.start`/`.end` evidence and `attributes.effective_scope.boundary` anchors a source expression that states the common transition, for example a printed `11:30 切换至配置 C3`. The anchor is that transition expression; the intervals remain half-open at printed minute precision, and no seconds or finer precision are introduced. The cf01 source above has no such transition expression, so it remains `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`.

This C-F01/C-F02 group is shown without the outer §2.1 envelope for brevity; it is wrapped with the source ID/revision and the source hash above. It is a semantic-profile fixture, not part of the digest-bound narrow fixture manifest in §3.5; the corrected narrow fixture digest chain is recorded there. It is validated for JSON shape, exact anchors, explicit unknowns, inferred/stated consistency and the semantic rules above; it is a review candidate for the overlap-unknown condition and is not admitted by any production implementation.

## 3. Canonicalization, limits and fixture vectors

### 3.1 Profile and exact rules

Profile: `prims.canonical/python-sorted-json/1`. It is **not RFC 8785 JCS**, and no JCS conformance is claimed.

- UTF-8, no BOM; `ensure_ascii=False`; separators `,`/`:`; keys sorted by Unicode code point; no Unicode normalization; no duplicate keys; no unpaired surrogates; control characters JSON-escaped.
- Supported logical types: `null`, boolean, string, array, object, integer `|n| ≤ 2^53`.
- **No floating-point values in logical payloads.** Quantities use decimal strings plus definition/unit; Domain validates the decimal and preserves the reported literal/precision. A float in a typed numeric slot is rejected, never coerced.
- Errors: `CANON_UNSUPPORTED_TYPE`, `CANON_FLOAT_FORBIDDEN`, `CANON_INT_RANGE`, `CANON_DUPLICATE_KEY`, `CANON_SURROGATE`, `CANON_DEPTH`, `CANON_SIZE`. Canonicalization never repairs or normalizes valid content.

### 3.2 Digests and raw bytes

`digest(domain, value) = "sha256:" || SHA-256(domain_utf8 || "\n" || canonical_bytes(value))`.

Domain strings include `prims.capture.request/1`, `prims.catalog/1`, `prims.request.context/1`, `prims.request.authority/1`, `prims.proposal.payload/1`, `prims.review.group/1`, `prims.review.anchor/1`, `prims.approval/1`, `prims.admission.operation/1`, `prims.admission.receipt/1`.

**Authority binding preimage.** `authority_binding_digest = digest("prims.request.authority/1", AuthorityPreimage)` over exactly:

```
AuthorityPreimage = {
  "request_id": string,
  "store_instance_id": string,
  "lineage_id": string,
  "domain_id": string,
  "route_id": string,
  "recipient": string|null,
  "policy_revision": string,
  "prompt_template_version": string,
  "disclosure_scope": list<string>
}
```

The preimage deliberately excludes the `authority_binding_digest` field itself and `disclosure_context_digest`. It binds route, recipient, policy revision, prompt-template version and the exact disclosure-scope field list, while the separate complete-context digest binds the actually disclosed bytes. `disclosure_scope` is not a coarse label: it is the exact list of disclosed context field paths audited in §6.2, so adding or removing a disclosed field changes the authority digest. The two digests are kept separate and are **jointly** bound in the approval, and the receipt carries both, so neither the authority metadata nor the disclosed content can be substituted independently. Local-only authority metadata is never added to the disclosed context merely to support the hash. The authority preimage is local authority evidence; it may be bound into an approval without being disclosed to the model. Historical I-A01 checkpoint values (authority `sha256:cbd9de86…`, approval `sha256:c0d17f1d…`, receipt `sha256:ff6b1fb4…`) remain historical evidence and are not the current fixture values.

`anchor_digest = digest("prims.review.anchor/1", {start, end, quote})`; it binds one exact source locator, not a group or proposal. A group digest binds the group payload plus source/context/base; an approval binding digest binds the reviewed group/context/authority/generation plus source/catalog/base; a receipt payload digest binds the admission operation. Labels in §3.5 name the exact object whose digest is shown.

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
| measurement/specimen relation | 7 | 15 | `测量了氧化镓薄膜` |
| instrument | 3 | 7 | `光谱仪A` |
| specimen | 10 | 15 | `氧化镓薄膜` |
| count | 15 | 17 | `3次` |
| unresolved cause | 29 | 33 | `表面污染` |

| Fixture object | Digest domain | Recomputed value |
|---|---|---|
| Source literal, exact UTF-8 | raw SHA-256 of bytes (not a canonical object digest) | `sha256:7c9ec2d066014cffcc1b41dc927af8426f3cb49beacd959d786ce063c05712c0` |
| Capture request (§3, DS-09) | `prims.capture.request/1` | `sha256:8d72976cd2fbd4caac1c14f5307f201721b53e50063b6748eec7d2a2be674357` |
| Catalog (§2.2) | `prims.catalog/1` | `sha256:6d520851a93fad8389fe1b895752e51ff6d7d264cc89938383db14b6ba146983` |
| Context (§6.2) | `prims.request.context/1` | `sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8` |
| Authority binding (§6.2) | `prims.request.authority/1` | `sha256:3f1c82933b5360a0f99506f03bae60a03a145a85e0cbd746c8c43fa6656dfbbd` |
| Proposal payload (§2.5) | `prims.proposal.payload/1` | `sha256:0df721d07caebac42aa9b2eb4ad2b04fc9480ee2d147912313828fe465774a51` |
| Group `grp_syn_measure` / `g1` | `prims.review.group/1` | `sha256:5504dac190510b60153b1d678b693c02c00a26d307f9ea99403b5e4afbd1bec3` |
| Group `grp_syn_config` / `g2` | `prims.review.group/1` | `sha256:877dc4c276665ab490873645ca8036d098a8668bfd99c25e1d7ecdb4347ceb0a` |
| Approval binding `appr_syn_001` (excludes mutable status/approved_at) | `prims.approval/1` | `sha256:6d3b3ef55e36a74af18b5ec199c4dc93115228b655845194cbfdcd4234a41ffe` |
| Admission operation `adm_syn_001` | `prims.admission.operation/1` | `sha256:bc9e45f5557cbb0797d21ab4fe8077bd86aec0f41682e01797e5e79f45b79f70` |
| Receipt payload `rcpt_syn_001` | `prims.admission.receipt/1` | `sha256:85bcb69bc4159b69bffa3cb92cdfb399d630ddf5ceaf9a623c9501d32e7963e9` |

Group binding is the exact object `{group_id, group_key, proposal_id, proposal_revision, context_digest, source, catalog_version, domain_id, base, group}`; `g1` has base `{ins_syn_spectrometer_a:7, sm_syn_ga2o3_film:4}`; `g2` has base `{}`. `base` follows the §5.6 canonical revision-set encoding (proposed DS-12-P02 amendment); both fixtures pin at most one revision per object, so the integer form and all eleven values are unchanged by that amendment. Approval/operation/receipt objects are exactly the examples in §5.5. All eleven values are recomputable with the profile and domain formula; no placeholder hash is used. The approval binding digest excludes the mutable `status` and local `approved_at` fields; the example includes them for record shape only, and it covers source, catalog and base explicitly. The authority digest uses the §3.2 preimage that excludes both its own field and `disclosure_context_digest`; it changed because the audited `disclosure_scope` now names every disclosed context field. The admission operation digest is unchanged because the group/context digests did not change. Historical I-A01 checkpoint values (authority `sha256:cbd9de86…`, approval `sha256:c0d17f1d…`, receipt `sha256:ff6b1fb4…`) remain historical evidence; they are not silently reused or reinterpreted as the current fixture.

## 4. Validation scope

### 4.1 Envelope and group rules

- **Envelope fail-closed:** malformed/size/depth/duplicate-key/non-finite JSON, unknown top-level field, wrong schema, duplicate `group_key`, missing required field, `depends_on`/dependency field, wrong request/source/catalog/domain/instance/lineage, or global authority failure → no proposal. Denied/held as classified in §4.2.
- **Group independence:** each group resolves only its own `temp_id`s or the authorized candidate snapshot. V1 supports no cross-group dependency or `depends_on`. A cross-group reference blocks that group; no group becomes valid by borrowing another group's object.
- **Mixed groups:** a valid envelope with at least one valid group is stored with per-group statuses. Valid groups may be reviewed/admitted; blocked groups cannot be approved or admitted.
- **All blocked:** no reviewable proposal; held, attempt consumed, no proposal.
- **Actual trusted scope/authority inconsistency** (for example, a candidate snapshot that violates the request domain, or a request/instance that no longer matches): envelope denied/held. It is not a recoverable group syntax error and cannot be "fixed" by editing a group.
- **Authority before content.** Trusted authority/scope is checked before content-dependent lookup, validation or disclosure. Structural parsing remains bounded and must not reveal hidden data; a parse failure is not a substitute for an authority decision.
- **Existence:** out-of-context, hidden, unauthorized, unavailable or nonexistent candidate IDs block the group with the single outward code `GROUP_REF_UNAVAILABLE`; the ID is not echoed to the reviewer. Internal diagnostics may distinguish nonexistent/hidden/unauthorized/unavailable only for an actor authorized to know that distinction, and never leak it in the outward error. Exact identifier collisions are `GROUP_IDENTITY_CONFLICT`/`ADM_IDENTITY_CONFLICT`, distinct from advisory content similarity; no semantic merge is performed.
- **Outcome honesty:** deferred, blocked, unknown or not-executed states are never reported as success or as "no facts found".

### 4.2 Fault classification

| Fault | Scope | Result | Proposal stored | Attempt |
|---|---|---|---|---|
| Parse/size/depth/duplicate key/non-finite | envelope | `rejected/RESP_STRUCTURE` | no | consumed for response |
| Unknown field/schema/missing field/duplicate group key/`depends_on` | envelope | `rejected/RESP_SCHEMA` | no | consumed |
| Wrong request/instance/lineage/suspended request before dispatch | envelope | `held/REQ_BINDING` | no | not parsed; state visible |
| Response or hold row from another lineage after restore/replacement | recovery | `held/REC_OLD_LINEAGE` | no | held before parse |
| Wrong source ID/revision | envelope | `held/REQ_SOURCE` | no | consumed |
| Source hash mismatch | envelope | `rejected/RESP_SOURCE_INTEGRITY` | no | consumed |
| Stale source/catalog | envelope | `held/REQ_CONTEXT_STALE` | no | consumed |
| Wrong domain | envelope | `rejected/RESP_DOMAIN` | no | consumed |
| Global authority absent/inconsistent | envelope | `denied/AUTH_NOT_FOUND_OR_DENIED` | no | no write |
| Unknown type/attribute/attribute kind | group | `blocked/GROUP_SEMANTIC` | yes if ≥1 valid | consumed |
| Bad anchor/quote/offset | group | `blocked/GROUP_ANCHOR` | yes if ≥1 valid | consumed |
| Unknown/hidden/unauthorized existing ID | group | `blocked/GROUP_REF_UNAVAILABLE` | yes if ≥1 valid | consumed |
| Unresolved/unauthorized trusted `context_ref` | group | `blocked/GROUP_TRUSTED_CONTEXT` | yes if ≥1 valid | consumed |
| Mutation base expected revision changed (not a historical pin) | mutation | `ADM_STALE_BASE` | not a proposal group fault | consumed |
| Historical pin older than current, but exact pair disclosed | group | accepted; no stale check | yes | not a fault |
| Undisclosed/unavailable/unauthorized historical pin | group | `blocked/GROUP_REF_UNAVAILABLE` | yes if ≥1 valid | consumed |
| Missing mandatory reference with no explicit unknown reason | group | `blocked/GROUP_SEMANTIC` | yes if ≥1 valid | consumed |
| Cross-group temp/cross-domain endpoint | group | `blocked/GROUP_INDEPENDENCE` / `GROUP_SCOPE` | yes if ≥1 valid | consumed |
| Duplicate temp ID | group | `blocked/GROUP_TEMP_DUPLICATE` | yes if ≥1 valid | consumed |
| Rejected group edited/approved before reopen | group | `blocked/GROUP_REJECTED_LOCKED` | existing proposal only | no new revision/write |
| Content equality only | group/advisory | `GROUP_DUPLICATE_CANDIDATE` warning | yes | consumed |
| Known actual-use interval overlap | group | `blocked/GROUP_ACTUAL_USE_CONFLICT` | yes if ≥1 valid | consumed |
| Unknown actual-use overlap | group | `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate | yes if ≥1 valid | consumed |
| Duplicate actual-use representation | group | `blocked/GROUP_DUPLICATE_ACTUAL_USE` | yes if ≥1 valid | consumed |
| All groups blocked | proposal | `held/NO_REVIEWABLE_GROUP` | no | consumed |

`AUTH_NOT_FOUND_OR_DENIED` is identical for unknown and unauthorized lookups. `GROUP_REF_UNAVAILABLE` is the single outward code for nonexistent, hidden, unauthorized, undisclosed or unavailable references; no error reveals protected existence, and internal distinctions are bounded to authorized diagnostics. `REQ_BINDING` is a pre-dispatch request/attempt binding failure; `REC_OLD_LINEAGE` is a received response or hold row from another lineage after restore/replacement. They are distinct lifecycle points, not two names for one fault.

### 4.3 Error namespaces

Finite V1 namespaces: `AUTH_`, `CAP_`, `REQ_`, `RESP_`, `GROUP_`, `APPR_`, `ADM_`, `REC_`, `CANON_`, `DIAG_`. Codes are stable strings; diagnostics may log the code, outcome and counts only. Proposed admission codes include `ADM_APPROVAL_MISMATCH`, `ADM_GROUP_ALREADY_ADMITTED`, `ADM_STALE_BASE`, `ADM_AUTHORITY_REVOKED`, `ADM_OPERATION_CONFLICT`, `ADM_RECEIPT_UNAVAILABLE`, `ADM_UNKNOWN`. Group-level codes include `GROUP_REJECTED_LOCKED`, `GROUP_IDENTITY_MISMATCH`, `GROUP_IDENTITY_CONFLICT`, `GROUP_DUPLICATE_CANDIDATE` (advisory, nonblocking), `GROUP_ACTUAL_USE_CONFLICT`, `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, `GROUP_DUPLICATE_ACTUAL_USE`, `GROUP_REF_UNAVAILABLE` (single outward reference code; no separate `GROUP_REF_NOT_IN_CONTEXT` outward code), `GROUP_TRUSTED_CONTEXT`, `GROUP_INDEPENDENCE`, `GROUP_SCOPE`. Admission-level identity/receipt codes include `ADM_IDENTITY_CONFLICT` and `ADM_RECEIPT_INTEGRITY`.

### 4.4 Error actionability and non-disclosure

Every blocking result carries a stable code, scope (`envelope` or `group_id`), path/field where safe, `retryable`, and an actionable `user_action` (`review`, `edit`, `reauthorize`, `new_request`, `manual_fallback`, `none`). Errors must not echo raw payload values, hidden object IDs, cross-domain counts or protected existence. The exact error object shape is a DS-12 implementation detail; the V1 requirement is that outcomes remain distinguishable and actionable without disclosing data. A proposal-commit outcome is returned separately from review readability; commit is never converted to denial by a missing review grant.

## 5. Group lifecycle, approval and admission

### 5.1 Stable group identity and terminal admission

`group_id` is local and immutable; `group_key` is the model-facing label, mapped one-to-one and immutable for that `group_id`. A proposal revision may edit the content of an open group but may not add, remove, rename or re-key groups. New groups require a new proposal/request.

`group_admission` is keyed by `group_id` and is terminal `admitted` across all proposal revisions. It records admitted revision, operation, receipt, approver and commit sequence. A new operation ID, new revision or re-key cannot admit an already admitted group: `ADM_GROUP_ALREADY_ADMITTED`, no write. Editing another group does not change the terminal state. An admitted group is frozen; corrections use a deterministic record correction, not re-admission.

**Content equality is not identity.** A `group_content_digest` or equivalent content match may produce a scoped, authorized duplicate-review candidate/warning, but it must not block admission across distinct groups, proposals or requests, create identity, merge records or prohibit legitimate independent repeated measurements. Cross-domain duplicate detection is prohibited; the candidate query is bounded to the authorized scope and returns no hidden IDs/counts. Same-source/same-group replay is handled by group terminal/idempotency, not content equality.

Rejection is recorded per group, proposal revision and immutable review generation, with actor/reason/time. A rejected group is **locked**: `edit_group` and `decide_group(approve)` return `GROUP_REJECTED_LOCKED` until an authorized reviewer explicitly calls `reopen_group`; rejection invalidates every active unconsumed approval of that group. An ordinary edit or new revision does not reopen it. `reopen_group` is the only reopening path, only for a non-admitted rejected group, and creates a fresh review generation with no automatic approval while preserving the historical rejection. Old approvals are never revived. Admission never reopens; an admitted group cannot be reopened.

### 5.2 Approval binding and invalidation

| Field | Meaning |
|---|---|
| `approval_id` | Local immutable ID |
| `proposal_id`, `proposal_revision` | Exact reviewed revision |
| `review_generation` | Immutable review generation; only explicit reopen advances it |
| `group_id`, `group_key` | Stable identity and immutable label |
| `group_digest`, `context_digest`, `authority_binding_digest` | Domain-separated exact bindings; complete-context and authority metadata are separately and jointly bound |
| `source_id`, `source_revision`, `text_sha256` | Pinned source |
| `catalog_version`, `catalog_digest` | Exact catalog |
| `base` | Disclosed candidate IDs and expected revisions used as historical evidence pins, encoded by §5.6 (an integer when one revision of an object is pinned, a strictly ascending list of ≥2 distinct revisions when several are); not a mutation CAS base. A mutation operation uses its own expected revision (§2.3) |
| `approved_by`, `approved_at` | Asserted approver/time |
| `store_instance_id`, `lineage_id` | Lineage |
| `digest_profile` | Canonical profile |
| `status` | `active`/`invalidated` (new revision)/`suspended` (restore)/`consumed` (admission); admission terminal is in `group_admission` |

The approval binding digest excludes mutable lifecycle metadata (`status`, `approved_at`) and covers the immutable binding fields, `review_generation`, `group_digest`, `context_digest`, `authority_binding_digest`, source, catalog and `base`; the §5.5 fixture follows that distinction. `base` is the set of disclosed historical evidence pins used by the reviewed group, encoded by §5.6, not a mutation base: a historical pin older than current is valid, and only a mutation operation's own expected revision is subject to stale-CAS. **Every new proposal revision invalidates all previously unconsumed approvals for that proposal**, including unchanged groups. There is no automatic approval transfer, re-signing or revision rebinding; each remaining group requires fresh review and a fresh approval. Previously admitted groups remain terminal and their historical receipts remain intact. The approver and request owner are separate capability roles, not necessarily separate principals; the authority checks remain distinct. Admission conservatively requires the admitting actor's current admission authority, the approval's active status, the current approval authority and the approver's current review authority. Review content and historical receipts are visible only under current review/evidence authority; revocation removes viewer access without erasing authorized history. Admission atomically consumes the exact approval (`status=consumed`), writes records, sets terminal `group_admission` and writes the receipt in one transaction. A replay returns authorized historical evidence; it never creates a new write or renews an approval. Historical committed receipts remain durable after revocation but never authorize a new admission.

### 5.3 Admission transaction and replay scope

One dependency-closed group per transaction. Inside that transaction, recheck at least: current admission authority and approval authority; the exact approval active/current generation and not consumed; the proposal revision/group/context/authority binding digests; exact reference availability and authorization for every pin (including every disclosed historical pair); source/catalog/current policy; dependency closure and temp-ID resolution; stable scientific identity/uniqueness; actual-use overlap and duplicate representation; calibration applicability and binding lifecycle; all other catalog/Domain invariants; terminal group state and revision-scoped disposition. Sequential or concurrent groups that were separately valid must not bypass a constraint established by an earlier committed group (for example an actual-use overlap, a new identity collision or a consumed approval). No partial group is admitted. Content equality is not an admission gate; any duplicate-review candidate is advisory and outside the transaction's authority checks. Write records/revisions/relations/source links, terminal `group_admission`, consumed approval, revision-scoped disposition and receipt in one transaction. No network or file effect inside the transaction.

Replay scope is `(store_instance_id, lineage_id, domain_id, issuer, actor, operation_kind, operation_id)`. Same operation and canonical payload returns the receipt after current authority check; different payload conflicts. A second admission operation for an already-admitted `group_id` conflicts regardless of operation ID. A new operation ID is required for the first admission of a different group. A receipt is authoritative; projections are async and non-authoritative.

Outcome semantics: `denied_no_write`, `held_persisted`, `held_non_persisted`, `request_consumed`, `proposal_committed`, `admission_committed`. A successful proposal commit is not denied because review access is absent: return `proposal_committed` with `review_available:false`; review content is a separate authorized read.

**Receipt integrity.** Records without the required receipt are an integrity incident: stop affected replay/admission work pending reconciliation, report a bounded diagnostic, and never automatically retry or infer success. `ADM_RECEIPT_UNAVAILABLE` is not a failed or successful admission. A replay returns the stored receipt only after current evidence/read authority checks; it never creates a new write or renews an approval.

### 5.4 Required lifecycle tests

- Scenario A: revision 1 has `g1`, `g2`, `g3`; approve `g3`; admit `g1`; edit `g2` into revision 2; `g1` stays terminal, the edit invalidates **all** unconsumed approvals including `g3`, and `g2`/`g3` require fresh review. A new admission operation for `g1` conflicts.
- Scenario A: re-key `g1` in a later revision → `GROUP_IDENTITY_MISMATCH`; no new identity.
- Scenario B: reject `g3`; rejection invalidates every active unconsumed approval of `g3`; replaying the rejection in the same review generation is an idempotent historical no-op, not a new rejection. `edit_group`/`decide_group` return `GROUP_REJECTED_LOCKED`; `reopen_group` creates exactly one fresh generation; replaying reopen does not advance the generation again or revive an old approval; historical rejection remains.
- Scenario A: approve `g2` and `g3`; edit sibling `g1` (open) -> all unconsumed approvals invalid; an old-approval admission fails; `g1` admission is independent.
- Scenario A: new operation ID for admitted `g1` → `ADM_GROUP_ALREADY_ADMITTED`; replay returns the historical receipt, not a new write or renewed approval.
- Same operation ID + same payload → receipt replay; changed payload → conflict.
- Same source/same group replay → terminal/idempotent; same source/distinct group identical content → allowed, duplicate-review candidate only; different sources identical text → distinct; independent repeated experiments → distinct; cross-domain equal content → no comparison/no existence disclosure.
- Approval after edit → `APPR_STALE`; approval from another instance/lineage → suspended/held; approval consumed by admission cannot be reused.

### 5.5 Approval, operation and receipt examples

Approval (binding hash `6d3b3e…`; excluding mutable status/approved_at, including source/catalog/base and the audited authority digest):

```json
{
  "approval_id": "appr_syn_001",
  "proposal_id": "prop_syn_001",
  "proposal_revision": 1,
  "review_generation": 1,
  "group_id": "grp_syn_measure",
  "group_key": "g1",
  "group_digest": "sha256:5504dac190510b60153b1d678b693c02c00a26d307f9ea99403b5e4afbd1bec3",
  "context_digest": "sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8",
  "authority_binding_digest": "sha256:3f1c82933b5360a0f99506f03bae60a03a145a85e0cbd746c8c43fa6656dfbbd",
  "source_id": "src_syn_001",
  "source_revision": 1,
  "text_sha256": "sha256:7c9ec2d066014cffcc1b41dc927af8426f3cb49beacd959d786ce063c05712c0",
  "catalog_version": "prims.catalog/1",
  "catalog_digest": "sha256:6d520851a93fad8389fe1b895752e51ff6d7d264cc89938383db14b6ba146983",
  "base": { "ins_syn_spectrometer_a": 7, "sm_syn_ga2o3_film": 4 },
  "approved_by": "actor_owner_synthetic",
  "approved_at": "2026-12-11T03:17:00+09:00",
  "domain_id": "dom_synthetic_personal",
  "store_instance_id": "inst_syn_001",
  "lineage_id": "lin_syn_001",
  "digest_profile": "prims.canonical/python-sorted-json/1",
  "status": "active"
}
```

Admission operation (hash `bc9e45…`):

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
  "group_digest": "sha256:5504dac190510b60153b1d678b693c02c00a26d307f9ea99403b5e4afbd1bec3"
}
```

Receipt (hash `85bcb6…`; authority and complete-context digests separately bound):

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
    "review_generation": 1,
    "group_id": "grp_syn_measure",
    "group_key": "g1",
    "approval_id": "appr_syn_001"
  },
  "group_digest": "sha256:5504dac190510b60153b1d678b693c02c00a26d307f9ea99403b5e4afbd1bec3",
  "context_digest": "sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8",
  "authority_binding_digest": "sha256:3f1c82933b5360a0f99506f03bae60a03a145a85e0cbd746c8c43fa6656dfbbd",
  "digest_profile": "prims.canonical/python-sorted-json/1",
  "records": [
    { "temp_id": "tmp_measure", "record_id": "obj_syn_001", "revision": 1 }
  ],
  "relations": [
    { "relation_id": "rel_syn_001", "rel_type": "measured_specimen" },
    { "relation_id": "rel_syn_002", "rel_type": "used_instrument" }
  ],
  "source_links": [
    { "target_kind": "record", "target_id": "obj_syn_001", "path": "$operation",
      "anchor_digest": "sha256:fcf9724dbea72983b4fd6d7bb409b9374a515da5625f60fa18f2176a823c7cd4" },
    { "target_kind": "record", "target_id": "obj_syn_001", "path": "attributes.occurred",
      "anchor_digest": "sha256:4ae5e2d7ac954187ca81985226ab24d30364b66f62858f65534b016928b63bc5" },
    { "target_kind": "record", "target_id": "obj_syn_001", "path": "attributes.attempt_count",
      "anchor_digest": "sha256:cb6d12fa57275c2d2c4736149e04068652372489ea9298899dc7570af39a05a5" },
    { "target_kind": "relation", "target_id": "rel_syn_001", "path": "$assertion",
      "anchor_digest": "sha256:fcf9724dbea72983b4fd6d7bb409b9374a515da5625f60fa18f2176a823c7cd4" },
    { "target_kind": "relation", "target_id": "rel_syn_002", "path": "$assertion",
      "anchor_digest": "sha256:109042dd6cde1145b4852fcbb107bc5ba11d1847e7e1d18108fadb945fa15c8a" }
  ],
  "unanchored_evidence": [
    { "target_kind": "record", "target_id": "obj_syn_001", "path": "attributes.observation",
      "basis": "unknown", "reason": "no observation value stated" }
  ],
  "commit_seq": 42,
  "payload_digest": "sha256:bc9e45f5557cbb0797d21ab4fe8077bd86aec0f41682e01797e5e79f45b79f70",
  "committed_at": "2026-12-11T03:18:22.004+09:00"
}
```

**Receipt evidence links.** The receipt and each admitted record/relation retain exactly the source locators that grounded the accepted scientific assertions. `$operation` links the `create_object` operation anchor; `$assertion` links an `add_relation` assertion anchor; `attributes.<name>`/`qualifiers.<name>` link the corresponding field-evidence anchor; `unknowns.<slot>` has no anchor. Every anchored operation and field-evidence path admitted in the group appears exactly once in `source_links`, with the Domain-separated `anchor_digest`. Evidence with `basis:"unknown"` or `basis:"derived"` and no anchor has no source-link row; its basis/reason remains in the admitted record's field evidence and is listed in `unanchored_evidence`. This keeps accepted provenance traceable without treating an operation anchor as grounding every field.

### 5.6 Canonical historical revision-set encoding of `base` (PIN-01; proposed DS-12-P02 amendment)

Status: **proposed narrow amendment**, not accepted and not a reopening of the accepted V1 logical design. It fixes only the serialization of `base` inside the group binding (§3.5) and the approval binding (§5.2) when a group pins more than one exact revision of one object, a case already permitted by §2.3, §6.2 and §12. Every accepted fixture value is unchanged.

Rules:

1. `base` is derived **locally** from the group's authorized exact historical pin rows `(object_id, revision)` — the `{existing_id, expected_revision}` endpoints of the reviewed group, each a member of the disclosed candidate snapshot. It is never taken from model output (§2.1).
2. For each object ID: exactly one pinned revision → the integer revision; two or more distinct pinned revisions → a JSON list of those revisions in strictly ascending order. Object keys are ordered by the canonical profile (§3.1).
3. A revision is a JSON integer ≥ 1. Booleans, empty lists, singleton lists, duplicate revisions, non-ascending order, zero or negative values, and any other type make the binding invalid: the approval or admission is refused (`APPR_DIGEST_MISMATCH`), the value is never repaired, reduced, deduplicated or reordered, and the stored pin rows are not changed to fit it.
4. Expansion is exact: every `(object_id, revision)` pair in the pin rows appears once in `base`, and `base` contains no other pair. A group pinning several revisions of one object is legitimate; it is neither reduced to one pin nor rejected because older fixtures used only the integer form.
5. Historical pins stay separate from mutation bases. Pinning revision 2 while revision 3 is current is valid evidence; only a mutation operation's own expected revision is subject to stale-CAS (`ADM_STALE_BASE`).
6. Admission rechecks every expanded pair for availability and authorization (§5.3). Storage keeps one row per pair; the encoded `base` is recomputed from those rows when verifying an approval, at admission and on restore.

Compatibility: a `base` in which every object has one pinned revision is byte-identical to the previous integer-map form, so `g1` (`{"ins_syn_spectrometer_a":7,"sm_syn_ga2o3_film":4}`), `g2` (`{}`), `appr_syn_001`, `adm_syn_001`, `rcpt_syn_001` and all other §3.4/§3.5 values are unchanged.

**Positive vector V1-P13 (two historical revisions of `cfg_syn_pump_700`).** Synthetic source `src_syn_pin01` revision 1, 41 Unicode scalar values (the `µ` is U+00B5 MICRO SIGN):

`复核泵浦配置700：第2版记录狭缝20 µm，第3版更正为50 µm，两版均保留。`

| Anchor | Start | End | Quote |
|---|---|---|---|
| verification operation | 0 | 9 | `复核泵浦配置700` |
| revision-2 record | 10 | 22 | `第2版记录狭缝20 µm` |
| revision-3 record | 23 | 34 | `第3版更正为50 µm` |
| note | 10 | 34 | `第2版记录狭缝20 µm，第3版更正为50 µm` |

The vector is consistent with the §2.8 historical-pin fixture: `cfg_syn_pump_700` has current revision 3, and the disclosed snapshot contains revisions 2 and 3. Its narrow vector catalog `prims.catalog/pin01-v1` (shown inside the context) maps `configuration_verification` to the DS-05 `verification` kind; it is vector-only and claims no Domain coverage.

Context (complete disclosed object; digest domain `prims.request.context/1`):

```json
{
  "request_id": "req_syn_pin01",
  "domain_id": "dom_synthetic_personal",
  "catalog_version": "prims.catalog/pin01-v1",
  "catalog_digest": "sha256:23f9888afcd642a0cf410d6fab031769a9988188df7a33f887440d447e523492",
  "catalog": {
    "version": "prims.catalog/pin01-v1",
    "object_types": {
      "configuration_revision": {
        "kind": "configuration_revision",
        "type_version": 1,
        "attributes": {
          "label": "text"
        }
      },
      "configuration_verification": {
        "kind": "verification",
        "type_version": 1,
        "attributes": {
          "occurred": "time",
          "note": "text"
        }
      }
    },
    "relation_types": {
      "verification_reviews_configuration": {
        "subject": [
          "configuration_verification"
        ],
        "object": [
          "configuration_revision"
        ],
        "qualifiers": {
          "role": [
            "reviewed_record"
          ],
          "evidence_status": [
            "stated",
            "inferred",
            "pending"
          ]
        }
      }
    }
  },
  "source": {
    "source_id": "src_syn_pin01",
    "revision": 1,
    "captured_at": "2026-12-11T10:05:00+09:00",
    "text": "复核泵浦配置700：第2版记录狭缝20 µm，第3版更正为50 µm，两版均保留。",
    "text_sha256": "sha256:dc8c4e5e7441539638c06f4979cccc344cc066696fa7a621dd6f8e71b3272c46"
  },
  "candidates": [
    {
      "object_id": "cfg_syn_pump_700",
      "revision": 2,
      "type": "configuration_revision",
      "label": "泵浦配置700",
      "aliases": [
        "pump configuration 700"
      ]
    },
    {
      "object_id": "cfg_syn_pump_700",
      "revision": 3,
      "type": "configuration_revision",
      "label": "泵浦配置700",
      "aliases": [
        "pump configuration 700"
      ]
    }
  ],
  "trusted_context": {
    "ctx:source.captured_at": {
      "type": "instant",
      "value": "2026-12-11T10:05:00+09:00"
    }
  }
}
```

Authority preimage (local; §3.2):

```json
{
  "request_id": "req_syn_pin01",
  "store_instance_id": "inst_syn_001",
  "lineage_id": "lin_syn_001",
  "domain_id": "dom_synthetic_personal",
  "route_id": "route_synthetic_manual_transport",
  "recipient": null,
  "policy_revision": "pol_synthetic_3",
  "prompt_template_version": "pt_syn_2",
  "disclosure_scope": [
    "request_id",
    "domain_id",
    "catalog_version",
    "catalog_digest",
    "catalog",
    "source.source_id",
    "source.revision",
    "source.captured_at",
    "source.text",
    "source.text_sha256",
    "candidates",
    "trusted_context"
  ]
}
```

Proposal payload (`prims.proposal.payload/1`); its only group `p1` pins revisions 2 and 3:

```json
{
  "schema": "prims.proposal/1",
  "request_id": "req_syn_pin01",
  "source": {
    "source_id": "src_syn_pin01",
    "revision": 1,
    "text_sha256": "sha256:dc8c4e5e7441539638c06f4979cccc344cc066696fa7a621dd6f8e71b3272c46"
  },
  "domain_id": "dom_synthetic_personal",
  "catalog_version": "prims.catalog/pin01-v1",
  "groups": [
    {
      "group_key": "p1",
      "summary": "核对同一配置记录的两个历史版本",
      "operations": [
        {
          "op": "create_object",
          "temp_id": "tmp_verify",
          "type": "configuration_verification",
          "label": "synthetic configuration record verification",
          "attributes": {
            "occurred": {
              "unknown": true,
              "reason": "verification time not stated in source"
            },
            "note": "第2版记录狭缝20 µm，第3版更正为50 µm"
          },
          "field_evidence": {
            "attributes.occurred": {
              "basis": "unknown",
              "reason": "verification time not stated",
              "certainty": "unknown",
              "epistemic_status": "unknown"
            },
            "attributes.note": {
              "basis": "source_anchor",
              "anchor": {
                "start": 10,
                "end": 34,
                "quote": "第2版记录狭缝20 µm，第3版更正为50 µm"
              },
              "certainty": "explicit_statement",
              "epistemic_status": "reported"
            }
          },
          "anchor": {
            "start": 0,
            "end": 9,
            "quote": "复核泵浦配置700"
          }
        },
        {
          "op": "add_relation",
          "rel_type": "verification_reviews_configuration",
          "subject": {
            "temp_id": "tmp_verify"
          },
          "object": {
            "existing_id": "cfg_syn_pump_700",
            "expected_revision": 2
          },
          "qualifiers": {
            "role": "reviewed_record",
            "evidence_status": "stated"
          },
          "field_evidence": {
            "$assertion": {
              "basis": "source_anchor",
              "anchor": {
                "start": 10,
                "end": 22,
                "quote": "第2版记录狭缝20 µm"
              },
              "certainty": "explicit_statement",
              "epistemic_status": "reported"
            }
          },
          "anchor": {
            "start": 10,
            "end": 22,
            "quote": "第2版记录狭缝20 µm"
          }
        },
        {
          "op": "add_relation",
          "rel_type": "verification_reviews_configuration",
          "subject": {
            "temp_id": "tmp_verify"
          },
          "object": {
            "existing_id": "cfg_syn_pump_700",
            "expected_revision": 3
          },
          "qualifiers": {
            "role": "reviewed_record",
            "evidence_status": "stated"
          },
          "field_evidence": {
            "$assertion": {
              "basis": "source_anchor",
              "anchor": {
                "start": 23,
                "end": 34,
                "quote": "第3版更正为50 µm"
              },
              "certainty": "explicit_statement",
              "epistemic_status": "reported"
            }
          },
          "anchor": {
            "start": 23,
            "end": 34,
            "quote": "第3版更正为50 µm"
          }
        }
      ]
    }
  ],
  "unresolved": []
}
```

Group binding preimage: `{group_id: "grp_syn_pin01", group_key: "p1", proposal_id: "prop_syn_pin01", proposal_revision: 1, context_digest, source: <proposal source>, catalog_version, domain_id, base: {"cfg_syn_pump_700": [2, 3]}, group: <group p1>}`.

Approval binding (excludes mutable `status`/`approved_at`, which are omitted here):

```json
{
  "approval_id": "appr_syn_pin01",
  "proposal_id": "prop_syn_pin01",
  "proposal_revision": 1,
  "review_generation": 1,
  "group_id": "grp_syn_pin01",
  "group_key": "p1",
  "group_digest": "sha256:7985aed1d6bf5a36dc93b9e255ff0859889fd5037d24a2ff9a46d12b98c40d0d",
  "context_digest": "sha256:15df411d738705a8caa911eb0c7aa638488f1e4d25ca88bb734b0a77cc7bd3b3",
  "authority_binding_digest": "sha256:1596205d6cd3db46aafa5d3b1ee2f3f0e63e56395118c7e53f7bb78b32caae2b",
  "source_id": "src_syn_pin01",
  "source_revision": 1,
  "text_sha256": "sha256:dc8c4e5e7441539638c06f4979cccc344cc066696fa7a621dd6f8e71b3272c46",
  "catalog_version": "prims.catalog/pin01-v1",
  "catalog_digest": "sha256:23f9888afcd642a0cf410d6fab031769a9988188df7a33f887440d447e523492",
  "base": {
    "cfg_syn_pump_700": [
      2,
      3
    ]
  },
  "approved_by": "actor_owner_synthetic",
  "domain_id": "dom_synthetic_personal",
  "store_instance_id": "inst_syn_001",
  "lineage_id": "lin_syn_001",
  "digest_profile": "prims.canonical/python-sorted-json/1"
}
```

Admission operation (downstream link to the group digest):

```json
{
  "operation_id": "adm_syn_pin01",
  "scope": {
    "issuer": "cli",
    "actor": "actor_owner_synthetic",
    "domain_id": "dom_synthetic_personal",
    "store_instance_id": "inst_syn_001",
    "lineage_id": "lin_syn_001",
    "operation_kind": "admission"
  },
  "proposal_id": "prop_syn_pin01",
  "proposal_revision": 1,
  "group_id": "grp_syn_pin01",
  "group_digest": "sha256:7985aed1d6bf5a36dc93b9e255ff0859889fd5037d24a2ff9a46d12b98c40d0d"
}
```

| V1-P13 object | Digest domain | Value |
|---|---|---|
| Source literal, exact UTF-8 | raw SHA-256 | `sha256:dc8c4e5e7441539638c06f4979cccc344cc066696fa7a621dd6f8e71b3272c46` |
| Vector catalog | `prims.catalog/1` | `sha256:23f9888afcd642a0cf410d6fab031769a9988188df7a33f887440d447e523492` |
| Context | `prims.request.context/1` | `sha256:15df411d738705a8caa911eb0c7aa638488f1e4d25ca88bb734b0a77cc7bd3b3` |
| Authority binding | `prims.request.authority/1` | `sha256:1596205d6cd3db46aafa5d3b1ee2f3f0e63e56395118c7e53f7bb78b32caae2b` |
| Proposal payload | `prims.proposal.payload/1` | `sha256:375077e446acfc12e014dbb10d300b92cd9384068c03dd0959282236874f8fcf` |
| Group `grp_syn_pin01` / `p1` | `prims.review.group/1` | `sha256:7985aed1d6bf5a36dc93b9e255ff0859889fd5037d24a2ff9a46d12b98c40d0d` |
| Approval binding `appr_syn_pin01` | `prims.approval/1` | `sha256:86b7901e92581b3ff8443ba9954fd8e0744e3c9dbd33b94c00b59120dafce748` |
| Admission operation `adm_syn_pin01` | `prims.admission.operation/1` | `sha256:fb31445560a25ebf0a1acb1b01efbb0f4690ad77c075a66fc5509f1c28f234b9` |

Expected: group `p1` is valid; both pins are exact disclosed pairs; neither revision is retargeted; revision 2 is not stale while revision 3 is current; `base` expands to exactly `(cfg_syn_pump_700, 2)` and `(cfg_syn_pump_700, 3)`. A group pinning only revision 2 derives `{"cfg_syn_pump_700": 2}` (integer form). No receipt vector is defined for V1-P13; receipt linkage follows §5.5 unchanged.

**Negative vector V1-N29 (noncanonical `base`).** Replacing the derived `base` in the V1-P13 group or approval binding with any of `{"cfg_syn_pump_700": [3, 2]}`, `[2]`, `[]`, `[2, 2, 3]`, `true`, `[true, 3]` or `0` → binding invalid, approval/admission refused with `APPR_DIGEST_MISMATCH`, no repair. For reference, hashing the descending form would give group digest `sha256:20cf1f850d205f6654b9025d7f616b24dd4e9d9b62760332856cce43506a83e8` and silently reducing to the current revision `{"cfg_syn_pump_700": 3}` would give `sha256:c6059b26338c5d199fc61dcc7413b01aa26cbc05925e4e6c62fa9f87e309a05c`; neither equals the derived binding, so neither can satisfy an approval made over the canonical value.

## 6. Capture, request, attempt and context

### 6.1 Capture operation

Same capture operation/payload returns the same acknowledgement; different operation + identical text creates a distinct source; changed payload under the same operation conflicts. Capture operation and source commit together. A `capture_operation` row is durable and scoped to store instance, lineage, domain, actor and operation kind.

### 6.2 Request/attempt and complete context digest

`request_id` is local; `attempt_id` is local and one per request in V1. Before any external effect, persist request + attempt `prepared` with both the complete context digest and the local authority binding digest (§3.2 preimage); then mark `dispatched` durably before handing bytes to the transport. A crash after dispatch is `unknown`, never automatically resent.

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
    "captured_at": "2026-12-11T09:30:00+09:00",
    "text": "昨天用光谱仪A测量了氧化镓薄膜3次，第二次信号异常，可能是表面污染。",
    "text_sha256": "sha256:7c9ec2d066014cffcc1b41dc927af8426f3cb49beacd959d786ce063c05712c0"
  },
  "candidates": [
    { "object_id": "ins_syn_spectrometer_a", "revision": 7, "type": "instrument",
      "label": "光谱仪A", "aliases": ["spectrometer A"] },
    { "object_id": "sm_syn_ga2o3_film", "revision": 4, "type": "specimen",
      "label": "氧化镓薄膜", "aliases": ["Ga2O3 film"] }
  ],
  "trusted_context": {
    "ctx:source.captured_at": {
      "type": "instant",
      "value": "2026-12-11T09:30:00+09:00"
    }
  }
}
```

The context object above embeds the full catalog from §2.2; the context hash `c73cb7…` is computed over that exact object, including `catalog`, `catalog_digest`, `source.captured_at` and `trusted_context`. `trusted_context` is the complete model-usable trusted reference surface: every entry is non-authority capture metadata, disclosed and digest-bound; a `FieldEvidence.context_ref` must name one of these entries and carry its exact value. A candidate snapshot may contain multiple exact revisions of one object (`object_id`, `revision` pairs); each pair is separately authorized and disclosed. A pinned historical pair is valid even when a newer revision exists; a logical ref resolves current only under its catalog rule. Raw transport bytes are hashed separately as `raw_sha256`; they are never used as the context or proposal digest.

Trusted request authority metadata (local; never sent merely to be hashed):

```json
{
  "request_id": "req_syn_001",
  "store_instance_id": "inst_syn_001",
  "lineage_id": "lin_syn_001",
  "domain_id": "dom_synthetic_personal",
  "route_id": "route_synthetic_manual_transport",
  "recipient": null,
  "policy_revision": "pol_synthetic_3",
  "prompt_template_version": "pt_syn_2",
  "disclosure_scope": [
    "request_id",
    "domain_id",
    "catalog_version",
    "catalog_digest",
    "catalog",
    "source.source_id",
    "source.revision",
    "source.captured_at",
    "source.text",
    "source.text_sha256",
    "candidates",
    "trusted_context"
  ],
  "disclosure_context_digest": "sha256:c73cb74a320a23bf0eb64f24e0ef0b063013224393a7d78929db9c745c4afcd8",
  "authority_binding_digest": "sha256:3f1c82933b5360a0f99506f03bae60a03a145a85e0cbd746c8c43fa6656dfbbd"
}
```

The authority binding digest is computed over exactly the §3.2 `AuthorityPreimage`: provider route, recipient, current policy revision, prompt-template version and disclosure scope. It deliberately excludes its own field and `disclosure_context_digest`; those are kept as separate bindings and are jointly bound in the approval and receipt. It is local authority evidence and may be bound into an approval digest without being disclosed to the model. The context digest covers only actually disclosed content, including the permitted `trusted_context` surface; `raw_sha256` covers the exact transport bytes. Before send, current disclosure authority is rechecked; before a new admission, the current relevant policy revision is rechecked. A local-only value is never added to the disclosed context merely to appear in a digest.

**Disclosure-scope audit.** The `disclosure_scope` list is the exact field-path inventory of the disclosed context object, not a coarse capability label. For the fixture it maps exhaustively:

| Scope entry | Exact context field(s) disclosed |
|---|---|
| `request_id` | `context.request_id` |
| `domain_id` | `context.domain_id` |
| `catalog_version` | `context.catalog_version` |
| `catalog_digest` | `context.catalog_digest` |
| `catalog` | `context.catalog` (including its nested `version`) |
| `source.source_id` | `context.source.source_id` |
| `source.revision` | `context.source.revision` |
| `source.captured_at` | `context.source.captured_at` (the reference time used by `TimeExpr.reference_time`) |
| `source.text` | `context.source.text` |
| `source.text_sha256` | `context.source.text_sha256` |
| `candidates` | `context.candidates` |
| `trusted_context` | `context.trusted_context` (the complete model-usable exact-match surface) |

Every field of the disclosed context object is covered by exactly one entry. The local-only authority fields (`store_instance_id`, `lineage_id`, `route_id`, `recipient`, `policy_revision`, `prompt_template_version`) and lifecycle/grants are **not** in the disclosed context and are not added to `disclosure_scope`; they enter only the local authority preimage/digest. A disclosed field added or removed without updating this list is a binding defect, and because the list is part of the authority preimage it changes the authority digest.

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
| `REQ_` | `held`, `rejected` | `REQ_BINDING`, `REQ_SOURCE`, `REQ_CONTEXT_STALE`, `REQ_NOT_SENDABLE`, `REQ_ALREADY_RESPONDED`, `REQ_ATTEMPT_UNKNOWN` |
| `RESP_` | `rejected`, `held` | `RESP_STRUCTURE`, `RESP_SCHEMA`, `RESP_SOURCE_INTEGRITY` |
| `GROUP_` | `blocked`, `rejected`, `conflict`, `warning` | `GROUP_SEMANTIC`, `GROUP_ANCHOR`, `GROUP_REF_UNAVAILABLE`, `GROUP_TRUSTED_CONTEXT`, `GROUP_TEMP_DUPLICATE`, `GROUP_INDEPENDENCE`, `GROUP_SCOPE`, `GROUP_REJECTED_LOCKED`, `GROUP_IDENTITY_MISMATCH`, `GROUP_IDENTITY_CONFLICT`, `GROUP_DUPLICATE_CANDIDATE`, `GROUP_ACTUAL_USE_CONFLICT`, `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, `GROUP_DUPLICATE_ACTUAL_USE` |
| `APPR_` | `held`, `conflict` | `APPR_STALE`, `APPR_DIGEST_MISMATCH` |
| `ADM_` | `committed`, `replayed`, `conflict`, `held`, `unknown` | `ADM_GROUP_ALREADY_ADMITTED`, `ADM_STALE_BASE`, `ADM_IDENTITY_CONFLICT`, `ADM_RECEIPT_INTEGRITY`, `ADM_OPERATION_CONFLICT`, `ADM_RECEIPT_UNAVAILABLE` |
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

Fixtures DS-12 can consume: the exact §2.5 proposal; the §3.5 source/anchors; the §2.8 complete C-F01/C-F02 group; capture operation replay; context digest change; mixed valid/blocked; group admission + sibling edit with all-approval invalidation; duplicate-review candidate cases; rejected-group lock/reopen; re-key/terminal; stale base; actual-use conflict/duplicate representation; late response after restore; inspection non-persisted hold; canonical vectors.

## 10. Positive and negative vectors

| ID | Vector | Expected |
|---|---|---|
| V1-P01 | Capture same operation/payload twice | same source/revision ack; one source |
| V1-P02 | Capture different operation, same text | two distinct sources |
| V1-P03 | Recompute §3.5 fixture | all eleven digests match |
| V1-P04 | Valid proposal; `g1` valid, `g2` blocked | proposal stored; `g1` reviewable, `g2` blocked |
| V1-P05 | Approve/admit `g1`; replay operation | one receipt; no duplicate |
| V1-P06 | Edit `g2` after `g1` admitted | `g1` terminal; `g2` requires fresh review; all unconsumed approvals invalidated |
| V1-P07 | Approve `g1`/`g3`, then edit `g2` | both unconsumed approvals invalid; no old-approval admission |
| V1-P08 | Complete C-F01/C-F02 group with ambiguous 11:30 boundary | `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate; not an automatically admissible disjoint-interval example; both bindings admitted only after explicit review records the uncertainty; typed observation resolved |
| V1-P09 | Binding with no configuration edge but explicit `unknowns` entry `configuration_ref` with reason | admitted with explicit unknown; no latest/template fallback; no duplicate endpoint attribute |
| V1-P10 | Separate static positive vector: two printed ranges plus an anchor on an explicit shared-transition expression | `[start,end)` accepted as non-overlapping with boundary evidence; no seconds/finer precision invented |
| V1-P11 | cf01 binding with no calibration edge (`tmp_b1`/`tmp_b2`) | admitted; `calibration_refs` optional; absence is not valid calibration, not unnecessary calibration and not proof no calibration was used |
| V1-P12 | Binding with explicit `unknowns` entry `calibration_refs` and FieldEvidence, no calibration edge | admitted with unresolved calibration; no template/latest/adjacent-run fallback |
| V1-P13 | §5.6 group pinning `cfg_syn_pump_700` revisions 2 and 3 (proposed DS-12-P02 amendment) | valid; `base` = `{"cfg_syn_pump_700":[2,3]}`; both exact pairs preserved; group/approval/operation digests as §5.6 |
| V1-N01 | Duplicate `group_key`/`group_id` | envelope reject |
| V1-N02 | Cross-group temp/`depends_on` | group blocked / envelope reject |
| V1-N03a | Re-key admitted group inside its proposal | `GROUP_IDENTITY_MISMATCH`; no new identity |
| V1-N03b | New distinct group/proposal with identical content | allowed; duplicate-review candidate only; no content-based rejection |
| V1-N04 | New operation/revision on same admitted group | `ADM_GROUP_ALREADY_ADMITTED` |
| V1-N05 | Reject group, edit/approve without reopen | `GROUP_REJECTED_LOCKED`; historical rejection remains |
| V1-N06 | Wrong request/source/catalog/instance/lineage | envelope held/rejected; no proposal |
| V1-N07 | Unknown vs hidden vs unauthorized candidate | same `GROUP_REF_UNAVAILABLE`; no ID echo; internal distinction only in authorized diagnostics |
| V1-N08 | Global unauthorized vs unknown | same `AUTH_NOT_FOUND_OR_DENIED`; no write |
| V1-N09 | Mixed/all blocked | mixed stored; all blocked held/no proposal |
| V1-N10 | Float/duplicate key/lone surrogate/oversize/2^53+1 | reject; no proposal |
| V1-N11 | Same operation changed payload | `ADM_OPERATION_CONFLICT` |
| V1-N12 | Late/foreign-lineage response after restore | `REC_OLD_LINEAGE`; held before parse; no resend/admission; distinct from pre-dispatch `REQ_BINDING` |
| V1-N13 | Restore without current all-domain authority | denied; no protected read |
| V1-N14 | Proposal committed but review unauthorized | `proposal_committed`, `review_available:false`; not denied |
| V1-N15 | Diagnostics canary data | no sensitive values; not authority |
| V1-N16 | Same attempt/instrument/role bindings overlap in known time | `GROUP_ACTUAL_USE_CONFLICT`; no partial records |
| V1-N17 | Attempt attribute/relation duplicates a binding | `GROUP_DUPLICATE_ACTUAL_USE`; no duplicate fact |
| V1-N18 | Overlap unknown boundary | `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` review candidate; no invented non-overlap |
| V1-N19 | Attempt revision changes, existing active binding remains | conflict key persists by stable attempt ID; no reset |
| V1-N20 | Same source/distinct group equal content; different sources identical text; repeated experiments | distinct identities; candidate only; no merge/block |
| V1-N21 | Cross-domain equal-content probe | no comparison/count/ID disclosure |
| V1-N22 | `field_evidence` uses `basis:"trusted_context"` with an invented/unauthorized `context_ref` | `GROUP_TRUSTED_CONTEXT`; no fallback; identifier not echoed |
| V1-N23 | `context_ref` resolves but supplied value differs from `context.trusted_context` | `GROUP_TRUSTED_CONTEXT`; no coercion |
| V1-N23b | `TimeExpr.reference_time` resolves to a disclosed ref but its value is mismatched | `GROUP_TRUSTED_CONTEXT`; relative time unresolved; no processing-time or neighboring-value fallback |
| V1-N24 | Attempt has neither `attempt_realizes_plan` edge nor `unknowns` entry for `plan_ref` | `GROUP_SEMANTIC`; missing mandatory reference without unknown reason |
| V1-N25 | Binding has neither `binding_uses_configuration` edge nor `unknowns` entry for `configuration_ref` | `GROUP_SEMANTIC`; no template/latest fallback |
| V1-N26 | An `unknowns` entry carries an object ID, revision or free-text identity | `GROUP_SEMANTIC`; unknown is not an endpoint |
| V1-N27 | Pre-dispatch request/instance/lineage mismatch vs post-restore response from old lineage | `REQ_BINDING` vs `REC_OLD_LINEAGE`; different lifecycle points, no shared alias |
| V1-N28 | Calibration edge present but not an exact authorized pinned revision | `GROUP_REF_UNAVAILABLE`; no template/latest fallback; no derived validity substitution |
| V1-N29 | §5.6 `base` with descending, singleton, empty, duplicate, boolean or zero revision value (proposed DS-12-P02 amendment) | `APPR_DIGEST_MISMATCH`; no repair, reduction or reordering |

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
| DS-10 §2 envelope, group, seven ops, grounding/certainty, unknowns | replaced: small envelope, two ops, typed catalog, anchors, explicit unknowns; minimum per-field certainty restored; five extra ops and rich certainty deferred | DS-10 §2, §2.3.1, §2.7 |
| DS-10 §3 validation pipeline, error object/taxonomy, states | replaced by V1 envelope/group fault scopes and namespaces; detailed stage/error-object fields delegated to DS-12 implementation | DS-10 §4 |
| DS-10 §4 admission, determinism, receipts, idempotency | retained/expanded with terminal group and all-approval invalidation | DS-10 §5 |
| DS-10 §5 identity, context digest, stale, unknown | retained/expanded; request/attempt represented 1:1 in V1 | DS-10 §6, DS-09 §7 |
| DS-10 §6 recovery, held responses, GI03 | retained/expanded | DS-10 §7 |
| DS-10 §7 interface, commands, fixtures, limits | retained/reduced to V1 | DS-10 §9, §3.3 |
| DS-10 §8 negative cases | retained/replaced/expanded | DS-10 §10 |
| DS-10 §9 trace, §10 ADR-0010, §11 unresolved | retained/updated | DS-10 §11.3, §13, §12 |
| JCS canonicalization, payload proposal/run/attempt IDs, seven-op catalog | replaced | local canonical profile, trusted local IDs, two ops + deferred catalog |
| Scientific `TypeRef`/`Qty`/`TimeExpr`/`RoleBinding`/actual-use semantics | delegated to C-F02 and mapped | DS-04/05/07 `835ccfb`, DS-10 §2.7–§2.8 |
| File/dataset identity, authority, backup/restore/promotion | delegated to owning contracts | DS-03/DS-11 |
| Physical schema and migration | delegated | DS-12 |
| IH01/I12 phase compatibility | integrated from Project Control candidate; historical evidence retained | `35355a2` (integrated in this candidate), coordination record |
| Rich certainty/prefix-suffix grounding, five extra operations, JCS, raw held-response retention, diagnostics actor attribution | explicitly deferred from V1; minimum certainty is restored, rich certainty is deferred; reasons and counterexamples retained | DS-10 §2.6, §3, §12; DS-09 §8 |
| Genuine authorized AI, independent backup, promotion, export, upgrade, installation, user approval | retained as complete-R1 obligations | DS-10 §11, DS-09 §2 |

### 11.2 CD-R01 clause closure map

| Clause | V1 closure |
|---|---|
| B1 historical pins vs mutation bases | §2.3–§2.4, §2.7; DS-09 §7.2; historical-pin fixture §2.8 |
| B2 approval consumption/review generations | §5.1–§5.4; DS-09 §6.2–§6.6 |
| B3 transactional semantic rechecks | §5.3 |
| B4/B5 grounded scientific fields, uncertain fixture | §2.3.1, §2.8; per-field `field_evidence`; unknown/inferred distinction |
| B6/B7 unified encoding, intervals, exact fixtures | §2.3.1, §2.7, §2.8; §3.5 digest chain |
| E1 route/recipient/policy/prompt/disclosure binding | §5.2, §6.2; `authority_binding_digest` |
| E2 per-field grounding | §2.3.1, §2.8 |
| E3 receipt integrity | §5.3 |
| E4 authority before content lookup | §4.1 |
| E5 identity conflict vs content similarity | §4.1, §4.3 |
| E6 requirement traceability | §11.1, §11.3, this table |
| E7 unknown/deferred honesty | §4.4, §11.3; DS-09 §7.5 |

### 11.3 Restored requirement trace

This restores the e10b775 requirement trace that the shorter V1 draft had omitted. It is a locator, not a claim that the implementation exists.

| Requirement / rule | Where satisfied |
|---|---|
| REQ-AI-002 assisted R1 path | §0, §1, §2, §5; RV-04 status explicit in §0; synthetic fixture is not genuine-AI evidence |
| REQ-CORE-004 authority/disclosure | §1, §4.1, §5.3, §6.2; DS-11 remains authoritative |
| A2-04 / RV-04 | §0, §2.6, §2.7, §8, §10; fixture is not genuine AI evidence |
| A2-09 conversation source | DS-09 §3.2 (`conversation_source` channel only if separately authorized), §8.4; no account sync |
| R1 gates 1, 3, 6 | §2.6, §4, §5, §10; no new gate |
| C1 rule 6 | §2.3, §4.1, §5.3: capture vs candidate vs admitted; inert proposal; idempotent operation; stale rejection |
| A1-08 / A1-10 | §1, §2.3, §5.1, §5.3: source/authority separation, group-level operation/receipt, no partial admission |
| A4-01 / A4-04 / A4-11 | §4.4, §5.3, §6.3: atomic receipt, untrusted output, actionable/unknown states |
| DS02_CAPTURE_ADMISSION §§2–5 | §2, §4, §5: proposal, grounding, clarification, admission, idempotency |
| DS02_VERSION_AUTHORITY §3 | §2.3, §5.3, §6.2: scoped dependency review, stale base, receipt |
| OP01/02/03/05/09/11/14/15 | §1, §2.4, §3, §4, §6, §7 |
| P12/P14/P18/P21/P23/P24/P25 | §10 cases |
| V08/V10/V26/V30 | §4.2, §4.4, §5, §6 |
| GI03 | §7; DS-09 §8.5 |

## 12. C-F02 coverage and remaining decisions

**C-F02 is applied at `835ccfb`** (DS-04/05/07); the earlier C-F01 reading at `d3ae1a9` remains historical review evidence. It is static contract coverage only: the Domain documents state that no executable tests were run. C-F02 establishes the typed actual-use binding, exact pinned references, `Qty`/`TimeExpr`/`RoleBinding` semantics, DS-05 derived inverse views and DS-07 analysis-input separation. DS-10 §2.7–§2.8 maps these onto the two-operation wire and provides a complete synthetic group; runtime Domain implementation and full R1 coverage are not claimed.

The revised I12 projection integrated from `35355a2` is present in this candidate; the older pinned projection remains historical evidence. Counterexamples requiring an additional operation or explicit deferral: correction (`revise_field`), mention resolution (`resolve_mention`), source-only attachment (`attach_source`), exact n-ary role cases not representable by binary edges, and dataset/analysis/figure chains. No third AI operation is introduced without an exact counterexample; report such a blocker rather than changing the operation catalog independently.

Settled by this candidate and not reopened here: half-open intervals with explicit boundary evidence (§2.3.1); typed `TimeExpr`/`Qty` and relative-date resolution through trusted capture metadata (§2.3.1, §6.2); multiple exact revisions per object in the candidate snapshot (§6.2); mixed-group independence (§4.1); approval generation/consumption, reopen and historical-receipt read authority (§5.1–§5.3, DS-09 §6–§8); authority digest preimage (§3.2); and receipt source-link provenance (§5.5).

Remaining decisions: residual interval algebra for coarse/unknown overlap and validity evaluation; per-field evidence storage/indexing and UI presentation; restore/promotion authority beyond V1; migration policy; diagnostics code registry/pseudonymization; and provider/RV-04 evidence. These are implementation obligations for DS-12/later scopes, not permission to weaken the settled rules above. The `base` revision-set encoding for several pinned revisions of one object is addressed by the proposed §5.6 amendment (DS-12-P02), pending review.

## 13. ADR-0010 disposition recommendation (candidate)

ADR-0010 currently reads: “DCO可选，PRIMS权威认知独立，外部AI按授权”. Recommendation only: retain DCO optional/non-authoritative; PRIMS retains identity, revision, source, review and admission authority; one approved route/recipient/purpose/cost per attempt; bounded permitted context; no agent tools or arbitrary execution; no direct record/file/schema/permission write; no credential inheritance; manual transport only as a labeled bridge; no unattended admission or automatic retry; full local core without a model. Do not use ADR-0010 to select a provider, freeze a price, authorize disclosure or assert RV-04. Keep candidate; no registry edit or acceptance claim.

---

## 14. PIN-01 compatibility acceptance supplement (bookkeeping)

Status: **supplementary owner-approval and compatibility evidence appended after the limited DS-10 design acceptance.** It does not rewrite the historical acceptance record at `9538dd03c712c257542000ca0a70e083682a7138`, does not reopen §1–§13, and does not change any accepted fixture value or accepted clause. The original §5.6 status text is retained as the authoring-time proposal; this section records the later owner disposition.

| Item | Value |
|---|---|
| Original accepted DS-10 design | `9538dd03c712c257542000ca0a70e083682a7138` (historical acceptance preserved) |
| PIN-01 amendment | `9779309cb0d7e08079db1dfdb7dee1fd1a92721e` (DS-12-P02 proposed §5.6) |
| Integrated plan containing the amendment | `402cc5b933bae3e9b18356e88a51f3c4ee0f94e8` |
| Owner approval | 2026-12-12 JST; PIN-01 compatibility amendment approved |
| Compatibility disposition | Applicable to the approved synthetic implementation scope; §5.6 is the canonical `base` encoding for that scope |

Approved encoding summary:

1. One pinned revision for an object is encoded as a JSON integer.
2. Two or more distinct pinned revisions are encoded as a JSON list of integers in strictly ascending order.
3. `base` is derived locally from the group's authorized exact pin rows; it is never taken from model output, and expansion is exact.
4. Invalid forms are refused without repair, reduction, deduplication or reordering.
5. Historical pins are not mutation bases; no current-revision substitution or historical-pin CAS is permitted.
6. V1-P13 and V1-N29 apply. The eleven historical fixture digests and four canonical vectors are unchanged.

Exclusions: this supplement does not authorize product code, a physical schema, provider activation, real data, release or any change to the accepted DS-10 logical design. It does not alter the historical acceptance record or the accepted 9538dd0 source.

---

End of proposed V1 DS-10 contract. Related document: `architecture/DS09_R1_MINIMUM_CONTRACT.md`.
