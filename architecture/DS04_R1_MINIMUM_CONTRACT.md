# DS-04 R1 minimum contract — samples, specimens, experiments, events and batches

Status: candidate DS-04-A01 design proposal, 2026-12-11. Branch `task/DS-04-DS-05-DS-07-r1-contracts`, baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388`. Read with `DS02_CORE_MODEL`, `DS02_IDENTITY`, `DS02_TEMPORAL_MODEL`, `DS02_RELATION_MODEL`, `DS02_DATA_SEMANTICS`, `DS02_ASSERTION_EVIDENCE`, `DS02_CAPTURE_ADMISSION`, `DS02_VERSION_AUTHORITY`, `IMPLEMENTATION_CORE_CONTRACT`, `RESEARCH_WORKFLOW_ACCEPTANCE` A2-01/06/10/11 and RV-07, `ENGINEERING_IMPLEMENTATION_CONTRACT` A3-01/05, `RESILIENCE_IMPLEMENTATION_CONTRACT` A4-05/08, and `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §§1–2 (durable fact families and code-facing commands) and §5 (gate 1 vertical path; gates 3/6 where authority/approval applies). ADR-0006 logical kernel is accepted at its recorded baseline; all other cited ADRs remain candidate. This is a logical, code-facing contract for planning, not production code, a physical schema, an inventory system, an instrument adapter, or product acceptance. No executable tests were run. Authorized by package C claim at `7caf97293e1a2c52d05f0b074c105878eaef0d28`; independent review and owner approval-to-integrate are required before any integration.

Scope correction (C-F01/C-F02, 2026-12-11): the narrow genuine RV-04 assisted path is required for R1, subject to reviewed integration; individual inputs may use offline/manual fallback. Actual authorized AI, independent backup, supported recovery/promotion, open export, upgrade and installation remain complete-R1 obligations even where implementation is outside Domain responsibility; they are not reclassified as post-R1 enhancements. The revised I12 projection integrated from `35355a2` (`b7a1b4b7…` content hash) is present in this integration candidate; the older baseline projection (`379c2c33…`) remains historical evidence. A2-11 is the increment-ledger locator in `RESEARCH_WORKFLOW_ACCEPTANCE.md` §8, not a standalone clause.

C-F02 corrections applied: configuration-state identity is distinct from envelope revision identity and template version; a real state change creates a new state record, a correction creates `revision_of`; binding lifecycle is separate from calibration validity; exact intervals are half-open with evidenced boundaries; admission rechecks uniqueness/overlap/validity/exact identity/dependency closure; field-level provenance/certainty is preserved; logical JSON is labelled as non-wire. The logical `field_provenance` map is carried on the V1 wire as `field_evidence` under DS-10 §2.3.1; no second provenance model exists.

## 1. Purpose, scope and non-goals

Define the smallest typed record set that lets a researcher record what a specimen is, what happened to it, which reusable plan an execution followed, what was actually done and observed, and which consumable batch was used — while keeping stable identity separate from revisions, plans separate from executions, and observations separate from plans, interpretations and analyses.

In scope: specimen/sample identity, parent/fragment and state history; reusable experiment plan versus actual attempt; typed events with participant roles; actual observations and their evidence links; minimal consumable batch and actual-use relation; explicit unknown conditions and provenance.

Out of scope: full reagent/consumable inventory, stock levels or stocktaking (RV-07, later increment), SOP/protocol execution engine, instrument control, image registration and segmentation, statistical analysis, automated data capture, sample registration with external authorities (e.g. IGSN/DataCite), barcode workflows, retention/GC policy, multi-writer synchronization, and any physical database design. Domain catalogs and requiredness for specific techniques remain open.

## 2. Reused kernel and notation

DS-04, DS-05 and DS-07 are boundary slices of one typed kernel and one logical record envelope, not three physical databases or three competing schemas. Reuse DS-02 contracts; do not create a parallel model.

| DS-04 contract | Kernel contract | Governing DS-02 source |
|---|---|---|
| Specimen (sample) | Entity/Record with stable identity | CORE_MODEL §2; IDENTITY §§1–2 |
| SpecimenState | State assertion scoped to subject/aspect/time | TEMPORAL_MODEL §3 |
| Event, derivation, treatment, transfer | Event with typed participant roles | TEMPORAL_MODEL §2; RELATION_MODEL §3 |
| ExperimentPlan | Versioned definition/intention, not an event | CORE_MODEL §3; TEMPORAL_MODEL §2 |
| ExperimentAttempt | Event specialization (actual execution) | TEMPORAL_MODEL §2 |
| Observation | Assertion plus optional quantity/dataset link | ASSERTION_EVIDENCE §1; DATA_SEMANTICS §3 |
| ConsumableBatch | Entity distinct from product, lot, container and use | IDENTITY §2; CORE_MODEL §5 |
| Provenance/correction | Revision, source and supersession | VERSION_AUTHORITY §2 |

Type notation (illustrative names; catalog IDs are not frozen):

| Notation | Meaning |
|---|---|
| `ID` | Opaque stable identifier; never derived from name, path, time or hash. |
| `RevID` | Immutable revision identifier; a correction creates a new revision. |
| `Ref` | `{mode: logical\|pinned, id: ID, revision?: RevID}`. Pinned refs never silently retarget; unavailable pinned targets stay unavailable. |
| `TimeExpr` | Instant, interval, coarse/relative or explicit `unknown`, carrying original text, zone/offset, precision and uncertainty where known. |
| `Qty` | `{definition: TypeRef, value?: number, unit?: str, uncertainty?: …, status?: known\|unknown}`; no default unit or definition. |
| `SrcRef` | Source capture/revision plus optional locator; `{kind: manual_entry\|source_capture\|instrument_export\|import, …}`. |
| `TypeRef` | `{id: namespaced stable type id, version: int}`. |
| `DomainID` | Authorized authority domain; cross-domain references are deny-by-default. |
| `AttrMap` | Schema-validated extension attributes; core fields are not buried here. |

### 2.1 Minimum logical kernel use

This contract does not prescribe physical tables. Every domain profile below is a validated use of the same logical kernel; the store may implement them as generic records and qualified relations.

| Construct | Minimum DS-04 use | Rule |
|---|---|---|
| `TypeRef` | Every typed record/profile and every catalog extension | Namespaced stable ID plus version. Unknown or incompatible versions are rejected or retained as explicit unknown/opaque, never silently interpreted. |
| `Ref` | Attempt→plan, binding→configuration/calibration, observation→dataset/selection, correction references | Declares `logical` or `pinned`. Evidence, corrections and frozen scientific references use pinned exact revisions; pinned targets never retarget to latest; unavailable remains unavailable. |
| `Qty` | Conditions, observations, batch quantities, calibration-related settings where used by DS-04 | Carries quantity definition/version, original value/literal, unit, reported precision, uncertainty kind/value/coverage and status, or explicit unknown. No default unit, reference or precision; no uncertainty inferred from a bare ± value. |
| `TimeExpr` | Occurrence/effective/recorded/admitted times; binding effective scope; state intervals | Preserves original expression, timezone/offset, precision and uncertainty, or explicit unknown. Date-only is not midnight; relative dates anchor to the source capture; no interpolation or fabricated boundaries. Missing timezone/precision remains unknown unless grounded in authorized evidence. |
| `SrcRef` | Every admitted record and every qualified relation that asserts a scientific fact | Source capture/revision plus locator/grounding where available; direct manual entry is a recorded source kind. AI-origin values remain proposals until reviewed admission. Field-level provenance/certainty may be attached per field. |
| `RoleBinding` | Event and attempt participants; binding instrument/role | Role, participant, qualifiers (selection, quantity, time, actual/planned), evidence status. An n-ary event is not flattened into invented unrelated pairwise facts. |
| `Revision` | Every record; `revision_id`, `revision_of`, `record_status` | Immutable revision content; correction creates a successor revision; prior revisions and pins remain queryable as permitted. Non-destructive; no in-place history overwrite. |
| `Assertion` | Observation and any reported/derived scientific statement | Attributed, source-linked content with scope/modality and epistemic status; admission is not scientific truth. Observation, interpretation and plan remain distinct. |

Requiredness legend: **R** = must be present at admission; **R?** = slot must be present but may be an explicit `unknown` with reason; **C** = required when the stated condition holds; **O** = optional. "Present" means the slot exists and validates. Required does *not* mean the science is known: unknown time, unknown lot or pending participant role is a valid explicit value, never a fabricated one.

Common envelope for every admitted DS-04 record:

| Field | Type | Req | Semantics |
|---|---|---|---|
| `record_id` | ID | R | Stable across revisions and renames; collision rejected. |
| `revision_id` | RevID | R | Identity of this exact admitted revision. |
| `revision_of` | Ref | C | Predecessor revision when the same record's content is corrected; absent on initial revision. |
| `kind` | enum | R | `specimen`, `specimen_state`, `plan`, `attempt`, `event`, `observation`, `batch`, `material`, `configuration_use_binding`. |
| `type` | TypeRef | R | Versioned domain definition; old revisions remain interpretable with their pinned version. |
| `domain` | DomainID | R | Authority boundary for disclosure and linkage. |
| `source` | list<SrcRef> | R | At least one attributable source; direct manual entry is itself a recorded source kind. |
| `recorded_at` | TimeExpr | R | Admission time; not the event time. |
| `actor` | ActorRef | R? | Responsible recorder/owner; `unknown` allowed only when the record documents that gap. |
| `record_status` | enum | R | `admitted`, `superseded`, `withdrawn`; admission is not scientific truth. Domain lifecycle/status fields are separate. |
| `field_provenance` | map<str, `{source_ref: SrcRef, selector?: str, derivation?: str, certainty: explicit_statement\|deterministic_normalization\|contextual_resolution\|inferred_interpretation\|generated_suggestion\|unknown\|conflict}`> | O | Per-field source/derivation/certainty under DS-02. Absence of a field, or a missing operator/timezone/uncertainty kind/coverage/precision/status, remains unknown; no inferred default. |
| `completeness` | `{level: recorded\|partial\|unknown, pending: list<str>}` | O | Explicit partial capture; pending items are unresolved, not defaults. |
| `attributes` | AttrMap | O | Extension attributes validated by the pinned type definition. |

`field_provenance` is the Domain-side map; on the V1 wire it is carried as `field_evidence` with the same field path, derivation and certainty values, plus the wire `epistemic_status`, explicit `unknown` and resolved `trusted_context` reference defined in DS-10 §2.3.1.

## 3. Minimum type contracts

### 3.1 Material (optional referent)

A material concept (composition, phase/structure, surface treatment class) is not a physical specimen and is not required in R1. When recorded, it is a normal entity.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `label` | str | R | Human label; not an identifier. |
| `composition` | AttrMap/str | R? | Formula/elements/stoichiometry as reported; no invented purity. |
| `structure` | AttrMap | O | Phase, orientation, polymorph, surface class; each claim source-linked. |
| `external_ids` | list<IdentifierClaim> | O | Scoped scheme/issuer/value; verification status required. |

A specimen may instead carry `material_text` and `material_ref: unknown`; this is valid and must not force material-catalog entry.

### 3.2 Specimen (sample)

One physical sample specimen or a defined fragment/region carrier. "Sample" is a UI synonym; do not create a second identity class.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `label` | str | R | Local display label, may repeat across projects/sessions. |
| `material_ref` | Ref\|unknown | R? | Link to material concept if known. |
| `parent_specimen` | Ref\|unknown | R? | Direct parent for fragments/cut pieces; `unknown` if not established. |
| `origin` | `{kind: synthesized\|acquired\|derived\|unknown, event_ref?: Ref}` | R? | How the specimen came to exist; synthesis/acquisition details may be a linked event. |
| `external_ids` | list<IdentifierClaim> | O | Scoped external identifiers with provenance and verification status. |
| `lifecycle_status` | `{state: available\|transferred\|consumed\|destroyed\|lost\|unknown, effective_time: TimeExpr}` | R | Physical availability only; data and identity survive consumption. |
| `location_ref` | Ref\|unknown | O | Current or historical location via DS-03 location reference; not a storage inventory. |
| `attributes` | AttrMap | O | Technique-specific attributes, validated by type. |

Invariants: stable ID across treatment, location change, renaming and consumption; cutting creates *child* specimens plus a derivation event, never an alias; treatment changes state unless physical identity changes; same label, material, model or coordinate does not prove identity.

### 3.3 SpecimenState

A scoped, source-linked assertion about one aspect of a specimen at an effective time. State is evidence, not global mutable truth.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `subject` | Ref | R | Specimen (or region/target ref when defined). |
| `aspect` | TypeRef/str | R | e.g. composition, structure, surface, treatment, location, custody, quantity, mounting. |
| `value` | Qty\|str\|enum\|Ref\|unknown | R | Typed by aspect definition; unknown must be explicit. |
| `effective_time` | TimeExpr | R? | When the assertion is claimed to hold; unknown interval allowed. |
| `epistemic_status` | enum | R | `reported`, `measured`, `derived`, `estimated`, `assumed`, `unknown`. |
| `method_ref` | Ref\|unknown | O | Measurement/treatment method and its revision when known. |
| `region_ref` | Ref\|unknown | O | ROI/region when the aspect is spatially scoped. |
| `supersedes` | Ref | O | Prior state record explicitly superseded; old record remains queryable. |

Constraints: aspect definitions declare exclusive vs multi-valued and allowed value types; exclusive aspects cannot have two accepted overlapping known intervals without an explicit conflict/unresolved record; missing state is not "unchanged"; persistence/last-known rules are optional and must be labelled inferred.

### 3.4 Event and participant roles

A typed occurrence with n-ary participation. Events are not inferred from file timestamps or UI activity.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `event_type` | TypeRef/enum | R | Small catalog: `derivation` (cut/split), `treatment`, `acquisition`, `measurement`, `transfer`, `custody_change`, `acquisition_of_consumable`, `other`. |
| `occurrence_time` | TimeExpr | R? | Actual/reported time; planned events use an explicit plan record instead. |
| `participants` | list<RoleBinding> | R | At least the roles required by the event type; incomplete roles may be `pending`. |
| `conditions` | list<`{parameter: TypeRef, value: Qty\|str\|unknown, source?}`> | O | Actual conditions as reported; no defaults. |
| `status` | `{execution: completed\|partial\|aborted\|failed\|ongoing\|unknown, evidence_ref?}` | R? | Execution status separate from record admission and scientific quality. |
| `parent_event` | Ref\|unknown | O | Organizational grouping only; not proof of temporal containment. |

`RoleBinding` fields: `role` (input, output, target, specimen, operator, instrument, configuration_use_binding, calibration, consumable_batch, reference, location, other), `participant` (Ref\|unresolved), `qualifiers` (quantity, selection, time, actual/planned, evidence), `evidence_status` (`stated`, `inferred`, `pending`).

Constraints: outputs are expressed as participant bindings with role `output` (or as observations referencing the attempt); there is no separate authoritative output list to drift. Do not flatten a multi-input/multi-output event into invented pairwise derivations; every output is not automatically derived from every input; explicit contribution or unknown mapping is required where it matters.

### 3.5 ExperimentPlan

A reusable, versioned intention. The plan revision is the record's envelope `revision_id`; attempts pin it. Plans may be reused; their observations never are.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `title` | str | R | Human title. |
| `research_question_ref` | Ref\|unknown | O | Reused question/decision reference (A2-10). |
| `intended_specimen` | `{criteria?: str, specimen_refs?: list<Ref>, unknown?: bool}` | R? | Intended material/specimen; no placeholder specimens. |
| `intended_parameters` | list<`{parameter: TypeRef, target: Qty\|str\|unknown, tolerance?}`> | R | Intended factors and settings; values may be unknown. |
| `protocol` | list<`{step: str, intended_time?: TimeExpr, note?}`> or text | O | Lightweight procedure description; not an SOP engine. |
| `configuration_template_ref` | Ref\|unknown | O | Reusable instrument configuration template from DS-05. |
| `expected_outputs` | list<str> | O | Expected observations/datasets; not evidence of execution. |

### 3.6 ExperimentAttempt

An actual execution. Every attempt has its own identity, including repeated, failed and aborted attempts.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `plan_ref` | Ref\|unknown | R? | Pinned plan revision realized by this attempt; unplanned execution allowed with `unknown`. |
| `series_ref` | Ref\|unknown | O | Optional campaign/session grouping; organizational only. |
| `operator` | ActorRef\|unknown | R? | Person/actor responsible for execution. |
| `actual_start` / `actual_end` | TimeExpr | R? | Actual occurrence; `unknown` rather than derived from file mtime. |
| `status` | enum | R | `started`, `paused`, `resumed`, `completed`, `aborted`, `failed`, `unknown`. A not-yet-started intention is a plan, not an attempt. |
| `deviations` | list<`{from: Ref/str, description: str, reason?: str}`> | O | Explicit departures from plan; no silent editing of the plan revision. |
| `participants` | list<RoleBinding> | R | Specimens/targets, batches, operator, outputs with roles. Configuration/calibration use is recorded by `ConfigurationUseBinding` (§3.9), not duplicated here. |
| `unknowns` | list<`{slot: str, reason: str, evidence_ref?}`> | O | Explicit missing conditions/settings; not filled with nominal values. |

Actual configuration/calibration use is not a writable field of the attempt. It is recorded as one or more authoritative `ConfigurationUseBinding` records (§3.9); any attempt-side list of bindings is a derived navigation view.

Invariants: repeated execution under the same plan is a new attempt with new observations; a failed attempt is retained beside a later successful one; changing a plan creates a new plan revision, not a rewrite of the old attempt's plan reference. A produced observation references the attempt; no separate mutable output list is authoritative.

### 3.7 Observation

An actual measurement/observation record. Distinct from the plan, from the event that produced it, and from later interpretation.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `subject` | Ref\|unresolved | R | Specimen/target/region observed; unresolved target allowed with scope. |
| `measurement_event_ref` | Ref\|unknown | R? | Attempt/event that produced the observation. |
| `quantity` | Qty\|unknown | R? | Measured value and definition/unit, or explicit unknown. |
| `result_ref` | Ref\|unknown | O | Dataset/artifact revision (DS-03/DS-07) holding the evidence. |
| `conditions_ref` | list<Ref> | O | Pinned configuration/calibration/condition records. |
| `epistemic_status` | enum | R | `observed`, `measured`, `derived`, `estimated`, `reported`, `unknown`. |
| `quality` | `{status: valid\|suspect\|excluded\|unknown, reason?}` | O | Quality flag is not deletion; excluded data remains available. |
| `observation_time` | TimeExpr | R? | When observed; may differ from attempt interval. |

### 3.8 ConsumableBatch

Minimum record for a consumable/reagent batch and its use in experiments. Full stock/inventory behaviour is RV-07, later.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `product` | `{name: str, material_ref?: Ref, manufacturer?: str, model?: str}` | R | Product type; not a physical batch. |
| `manufacturer_lot` | str\|unknown | R? | Vendor lot text; unknown is valid. |
| `local_batch_label` | str | R | Local acquisition batch identity; may repeat across vendors. |
| `quantity` | Qty\|unknown | R? | Amount as acquired/reported; no automatic stock arithmetic. |
| `acquisition_event_ref` | Ref\|unknown | R? | Acquisition event; procurement is not proof of possession/use. |
| `storage_location_ref` | Ref\|unknown | O | Location reference; not a full inventory. |
| `opened` / `expiry` | TimeExpr\|unknown | O | Reported only; not an automatic safety determination. |

Use is a relation to an attempt/event with `role: input`, optional amount and time. `planned_use` and `actual_use` are distinct relation types. A batch may be referenced by many attempts.

### 3.9 ConfigurationUseBinding (authoritative actual use)

One occurrence of an attempt using a specific instrument/path under a specific configuration-state revision and calibration revision for an effective scope. DS-04 owns this occurrence identity, role and time semantics; DS-05 owns the referenced configuration/calibration definitions, versions and validity. The logical endpoint fields below are the scientific semantics; DS-10 V1 realizes them as qualified edges (`binding_of_attempt`, `binding_uses_instrument`, `binding_uses_configuration`, `binding_uses_calibration`) and must not duplicate them as independent wire attributes.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `attempt_ref` | Ref (pinned) | R | Exact attempt evidence revision; the conflict key uses the stable `attempt_id`, not this revision. |
| `instrument_ref` | Ref (pinned) | R | Instrument or structure group used; the conflict key uses the stable `instrument_id`. |
| `role` | enum/TypeRef | R | Small catalog: `pump_path`, `probe_path`, `analyzer_path`, `detector_chain`, `environment`, `other`. |
| `effective_scope` | TimeExpr\|segment selector | R? | Interval/segment during which this use held; exact supported intervals are half-open. Unknown boundaries allowed. |
| `configuration_ref` | Ref (pinned)\|unknown | R? | Exact configuration-state record revision; a real configuration change is a new state record, a correction is a successor revision of that state. `unknown` only with explicit reason; no template or latest fallback. |
| `calibration_refs` | list<Ref (pinned)> | O | Exact calibration records used; DS-05 evaluates validity at the bound scope. Expiry never removes or rewrites this evidence. |
| `applicability` | enum | R | `actual`, `reported`, `assumed`, `unknown`. `actual` requires recorded evidence; reported/assumed/unknown are not silently promoted. |
| `evidence_ref` | Ref/SrcRef\|unknown | O | Source/evidence for the binding; inherited envelope `source` remains mandatory. |
| `binding_status` | enum | R | `active`, `superseded`, `withdrawn` — binding lifecycle only. Separate from calibration validity and from `applicability`. |
| `supersedes` | Ref | O | Prior binding record explicitly replaced; history remains. A correction to the same binding uses `revision_of`, not `supersedes`. |
| `unknowns` | list<`{slot: str, reason: str}`> | O | Missing role/interval/config/calibration details; not filled with template or last-known values. |

Constraints:

- Multiple bindings per attempt are legitimate: different roles (pump/probe/analyzer), disjoint half-open intervals, or explicit point/segment selectors.
- Conflict key is `(stable attempt_id, stable instrument_id, role)` across attempt revisions. Pinned attempt/instrument refs are for evidence only; a new attempt or instrument revision does not reset the key. For the same key, active bindings must not overlap in known effective time.
- Exact supported intervals are half-open `[start,end)`. Adjacent intervals are non-overlapping only when their common boundary is established by evidence. Minute precision alone does not establish second-level precision or an exact common boundary; without boundary evidence, `[..,11:30)` and `[11:30,..)` are `overlap_unknown` and require review. Unknown/coarse overlap remains explicit, never an invented non-overlap.
- Binding lifecycle (`active`/`superseded`/`withdrawn`) is separate from calibration validity (`valid`/`expired`/`superseded`/`unknown`) and from `applicability`. A calibration may expire while the binding stays `active`; expiry does not erase, supersede or rewrite the actual-use evidence.
- A correction to a previously recorded binding creates a successor revision with `revision_of`, reason and base; the prior revision and all evidence pins remain. Binding identity is stable across corrections.
- A real configuration-state change creates a distinct configuration-state record; a correction to a previously recorded state creates a successor revision of that state record. Configuration-state identity, envelope revision identity and template version are distinct.
- A configuration or calibration reference is pinned. If the exact revision is unavailable, the binding records `unknown`/unavailable; it never falls back to the current revision. A newer current revision alone does not invalidate authorized historical evidence.
- The authoritative admission transaction rechecks actual-use uniqueness, interval overlap, calibration validity, exact identity/pinned references and dependency closure. Review-time checks are insufficient.
- Reported invalid calibration use may be preserved as a reported fact (`applicability: reported`) but cannot be represented as valid calibration use. The derived calibration validity is `expired`/`unknown`; the binding remains.
- The binding is not an analysis input. DS-07 records separate analysis input bindings; an analysis may reference a configuration/calibration revision that was not the experiment's actual use.

Three independent axes (do not conflate):

| Axis | Values | Owner |
|---|---|---|
| Binding lifecycle | `active`, `superseded`, `withdrawn` | DS-04 |
| Evidence applicability | `actual`, `reported`, `assumed`, `unknown` | DS-04 |
| Calibration validity | `valid`, `expired`, `superseded`, `unknown` | DS-05 (derived for the binding) |

## 4. Identity and revision semantics

- All domain records use opaque stable IDs. Display labels, plan titles and local batch labels may repeat; duplicates become candidates, never automatic merges.
- A record's logical ID persists across corrections, state changes, renames and location moves. `revision_id` identifies exact content; `revision_of` corrects that same record's content, while domain `supersedes` (where present) links a new domain version record to a prior one. They are not interchangeable, and prior records stay queryable as permitted.
- Specimen lineage: a cut/split creates new child specimen IDs plus a derivation event; treatment creates a state unless the physical identity actually changes (consumed/destroyed).
- Experiment identity: plan identity/version is separate from attempt identity. Attempts are never reused, and their observations are never inherited by a later attempt.
- Actual-use identity: a `ConfigurationUseBinding` is a stable record; its revision pins the attempt/instrument evidence revisions, effective scope, exact configuration/calibration references and applicability. Multiple bindings per attempt are allowed; the conflict key is `(stable attempt_id, stable instrument_id, role)` across attempt revisions, and overlapping known effective time is a conflict. A correction creates a new binding revision with `revision_of`; prior bindings and historical evidence pins remain.
- Configuration-state identity: a real configuration-state change creates a distinct configuration-state record; a correction to a previously recorded state creates a successor revision of that record. Configuration-state identity, envelope revision identity and template version are distinct. A newer current revision alone does not invalidate an authorized historical pin.
- Binding lifecycle (`active`/`superseded`/`withdrawn`), calibration validity (`valid`/`expired`/`superseded`/`unknown`) and `applicability` (`actual`/`reported`/`assumed`/`unknown`) are independent axes. Calibration expiry does not erase or rewrite actual-use evidence.
- DS-05 inverse views (`configuration used by binding`, `calibration valid for binding`) are derived from DS-04 bindings and are never independently writable. No attempt-side configuration field or writable attempt→configuration relation duplicates the binding.
- Observation identity: every distinct measurement is a distinct observation. Reprocessing or reanalysis is a new derived record (DS-07), not a new observation.
- Batch identity: product type, manufacturer lot, local acquisition batch and individual container are distinct levels. R1 may stop at local batch; it must not claim more granularity than recorded.
- References declare `logical` or `pinned` mode. Evidence, corrections and publication evidence use pinned revisions; navigation may use logical refs under current authority.
- Identity resolution: verified scoped external identifiers may link; name/serial/label similarity alone never merges. Incorrect resolution is superseded, not deleted, and affected references are reviewed.

## 5. Relationship roles and constraints

| Relation | Endpoints | Cardinality | Required qualification | Constraint |
|---|---|---|---|---|
| `derived_from` | child specimen → parent specimen | many-to-one/one-to-many | derivation event ref | Acyclic at specimen lineage; event must exist. |
| `state_of` | state → specimen | many-to-one | aspect, effective time | Exclusive aspects: no overlapping accepted conflicting values without unresolved conflict. |
| `realizes` | attempt → plan revision | many-to-one | none | Plan pinned; attempt may be unplanned (`unknown`). |
| `participates_in` | participant ref → event/attempt | many-to-many | role, actual/planned | Role semantics from catalog; no invented pairwise flattening. |
| `planned_for` | batch → attempt/plan | many-to-many | intended amount/time | Does not authorize, prove or date actual use. |
| `actually_used_in` | batch → attempt/event | many-to-many | amount, time, evidence | Requires execution evidence; procurement alone insufficient. |
| `observed_on` | observation → specimen/target/region | many-to-one | role, selection/ROI if known | Subject may be unresolved with scope. |
| `produced` | attempt/event → observation/dataset | one-to-many | role | Outputs are explicit; no inference from co-location. |
| `binding_of_attempt` | configuration use binding → attempt | many-to-one | role, effective scope | Authoritative occurrence; attempt-side views are derived. |
| `binding_uses_instrument` | binding → instrument | many-to-one | exact pinned revision | Conflict key uses the stable instrument ID, not the revision. |
| `binding_uses_configuration` | binding → configuration-state record revision | many-to-one | exact pinned revision | DS-05 owns definition/version/validity; real change = new state ID, correction = revision_of; no latest fallback. |
| `binding_uses_calibration` | binding → calibration record | many-to-many | exact pinned revision, applicability | DS-05 validity is derived; expiry does not rewrite the binding. |
| `part_of_series` | attempt → series | many-to-one | none | Organizational; no temporal containment guarantee. |
| `located_at` | specimen/state → location | many-to-many over time | effective time | Location is not identity and not custody permission. |
| `custody_of` | actor/state → specimen | many-to-many over time | effective time | Custody does not imply ownership or access rights. |
| `supersedes` | domain version record → prior version | one-to-one/one-to-many | reason | No cascade deletion of unrelated evidence. |

Global rules: missing edges mean unknown, not negative; no transitivity or causal inference; relation changes create new assertions; an event's participant set may be partial with explicit pending roles; relation assertions carry source and admission status.

Actual-use uniqueness rule: one authoritative `ConfigurationUseBinding` occurrence is the only writable representation of actual configuration/calibration use. DS-05 relations are derived inverse views. The conflict key is `(stable attempt_id, stable instrument_id, role)` across attempt revisions. For that key, active bindings may not overlap in known effective time; exact intervals are half-open `[start,end)`, and adjacency counts as non-overlapping only when the common boundary is established by evidence. A second independently writable attempt→configuration relation is a schema/contract violation, not an alternate view.

## 6. Source, time, unit and authority requirements

Source: every admitted record has at least one `SrcRef`; a manual structured entry records the user action/time as its source. AI-origin values remain proposals until reviewed admission (RV-04), and the source capture survives rejection. Original literal text is never replaced by normalized values.

Time: store capture time, event/occurrence time, state effective interval and admission time separately. Preserve original timezone/precision/relative expression; date-only input is not midnight; relative dates anchor to the source capture. Unknown or coarse intervals are explicit; no interpolation, carry-forward or clock fabrication. Plan time is intention and never proves execution. Binding `effective_scope` is occurrence/effective time; exact supported intervals are half-open `[start,end)`. Adjacent intervals are non-overlapping only when the common boundary is established by evidence; minute precision alone does not establish second-level precision or an exact common boundary. The conflict check uses interval semantics, never equality of time strings.

Units and quantities: every numeric scientific value carries a quantity definition and compatible unit, reported precision, uncertainty kind/coverage where applicable, or explicit unknown. No default unit, reference, precision or uncertainty type. Unit conversion is not scientific equivalence; derived values record method and inputs.

Evidence pins and field provenance: configuration and calibration references in a binding are exact pinned revisions; dataset/selection/observation evidence references are pinned where the evidence is frozen. A pinned target that is unavailable remains unavailable; it is never replaced by the latest revision or by a same-named record. Field-level provenance/derivation/certainty follows DS-02; a missing operator, timezone, uncertainty type/coverage, precision or status remains `unknown`, never a guessed default.

Authority: `domain` is mandatory. Cross-domain specimen, batch or dataset references are deny-by-default and must not leak existence through counts, suggestions or errors. Permission is checked at query/export time against current authority; historical records do not bypass revocation. Instrument and institutional data remain governed by `PUBLICATION_POLICY`; public examples here are synthetic only.

Epistemic separation: intended/planned, reported, measured, derived, estimated and unknown are distinct and never upgraded implicitly. Record admission does not make a report true; a completed attempt does not make its data usable; an excluded observation remains evidence of what was observed.

## 7. Representative synthetic examples

Example A — cut, treat, repeat, fail, observe:

1. Specimen `spc_syn_041` (`label: "S-041"`) is created with `material_ref: unknown`, `origin: {kind: synthesized}` and an explicit unknown synthesis time.
2. Derivation event `evt_syn_110` splits it into `spc_syn_041a` and `spc_syn_041b`; both carry `derived_from` and the event.
3. Treatment event `evt_syn_111` records a surface treatment; a new `SpecimenState` record records `aspect: surface`, `value: "treated"`, `epistemic_status: reported`, effective time unknown.
4. Plan `plan_syn_220` v1 sets intended parameters (excitation power 5 mW, delay range) and a configuration template.
5. Attempt `att_syn_301` runs on `spc_syn_041a`, realizes plan v1, status `failed`; a binding with `configuration_ref: unknown` and `applicability: unknown` records that actual configuration use is unresolved. Attempt `att_syn_302` repeats the same plan on the same specimen, status `completed`, with two authoritative bindings: `bnd_syn_701-r1` for pump path `[11:00,11:30)` using configuration state `cfg_syn_700-r2` and `cal_syn_401-r1`; `bnd_syn_702-r1` for pump path `[11:30,12:00)` using **distinct configuration state** `cfg_syn_701-r1` and the same calibration. The intervals are disjoint only if the 11:30 boundary is established by evidence; if only minute precision is recorded, the pair is `overlap_unknown`. `cfg_syn_700-r3` would be a correction revision of `cfg_syn_700`, not the real C3 state. The second attempt is a repeated measurement, not a retry of the first; it gets new identity and does not reuse the failed attempt's observation.
6. Observation `obs_syn_501` references `att_syn_302`, specimen `spc_syn_041a`, a measured quantity and dataset revision `ds_syn_900-r1`.

The failed attempt and the observation of the first specimen remain; nothing is overwritten or re-used.

Minimal logical JSON forms (not authoritative V1 wire encodings; DS-10 owns the shared wire):

```json
{"record_id": "spc_syn_041a", "revision_id": "spc_syn_041a-r1", "kind": "specimen",
 "type": {"id": "prims.specimen@1", "version": 1}, "domain": "synthetic-pilot",
 "label": "S-041-A", "parent_specimen": {"mode": "pinned", "id": "spc_syn_041", "revision": "spc_syn_041-r1"},
 "origin": {"kind": "derived", "event_ref": {"mode": "pinned", "id": "evt_syn_110", "revision": "evt_syn_110-r1"}},
 "lifecycle_status": {"state": "available", "effective_time": {"kind": "unknown", "reason": "not recorded"}},
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-01-05T10:02:00+09:00"}],
 "recorded_at": "2026-01-05T10:02:00+09:00", "record_status": "admitted"}
```

```json
{"record_id": "att_syn_302", "revision_id": "att_syn_302-r1", "kind": "attempt",
 "type": {"id": "prims.experiment_attempt@1", "version": 1}, "domain": "synthetic-pilot",
 "plan_ref": {"mode": "pinned", "id": "plan_syn_220", "revision": "plan_syn_220-v1"},
 "status": "completed", "actual_start": {"kind": "instant", "value": "2026-01-05T11:00:00+09:00", "precision": "minute"},
 "participants": [{"role": "specimen", "participant": {"mode": "pinned", "id": "spc_syn_041a", "revision": "spc_syn_041a-r1"}}],
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-01-05T12:10:00+09:00"}],
 "recorded_at": "2026-01-05T12:10:00+09:00", "record_status": "admitted"}
```

```json
{"record_id": "bnd_syn_701", "revision_id": "bnd_syn_701-r1", "kind": "configuration_use_binding",
 "type": {"id": "prims.configuration_use_binding@1", "version": 1}, "domain": "synthetic-pilot",
 "attempt_ref": {"mode": "pinned", "id": "att_syn_302", "revision": "att_syn_302-r1"},
 "instrument_ref": {"mode": "pinned", "id": "ins_syn_01", "revision": "ins_syn_01-r1"},
 "role": "pump_path",
 "effective_scope": {"kind": "interval",
   "start": {"kind": "instant", "value": "2026-01-05T11:00:00+09:00", "timezone": "+09:00", "precision": "minute"},
   "end": {"kind": "instant", "value": "2026-01-05T11:30:00+09:00", "timezone": "+09:00", "precision": "minute"}},
 "configuration_ref": {"mode": "pinned", "id": "cfg_syn_700", "revision": "cfg_syn_700-r2"},
 "calibration_refs": [{"mode": "pinned", "id": "cal_syn_401", "revision": "cal_syn_401-r1"}],
 "applicability": "reported", "binding_status": "active",
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-01-05T12:12:00+09:00"}],
 "recorded_at": "2026-01-05T12:12:00+09:00", "record_status": "admitted"}
```

```json
{"record_id": "obs_syn_501", "revision_id": "obs_syn_501-r1", "kind": "observation",
 "type": {"id": "prims.observation@1", "version": 1}, "domain": "synthetic-pilot",
 "subject": {"mode": "pinned", "id": "spc_syn_041a", "revision": "spc_syn_041a-r1"},
 "measurement_event_ref": {"mode": "pinned", "id": "att_syn_302", "revision": "att_syn_302-r1"},
 "quantity": {"definition": {"id": "prims.quantity.counts@1", "version": 1}, "value": 1240, "unit": "counts",
   "uncertainty": {"kind": "standard", "value": 60, "coverage": "1sigma"}, "original_literal": "1240 +/- 60 counts"},
 "result_ref": {"mode": "pinned", "id": "ds_syn_900", "revision": "ds_syn_900-r1"},
 "conditions_ref": [{"mode": "pinned", "id": "bnd_syn_701", "revision": "bnd_syn_701-r1"}],
 "epistemic_status": "measured",
 "observation_time": {"kind": "instant", "value": "2026-01-05T11:20:00+09:00", "timezone": "+09:00", "precision": "minute"},
 "field_provenance": {"quantity.value": {"source_ref": {"kind": "manual_entry", "id": "src_syn_002"}, "certainty": "explicit_statement"}},
 "unknowns": [{"slot": "pump_spot_diameter", "reason": "not recorded"}, {"slot": "operator", "reason": "not stated in source"}],
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-01-05T12:15:00+09:00"}],
 "recorded_at": "2026-01-05T12:15:00+09:00", "record_status": "admitted"}
```

Example B — batch plan versus actual use: batch `bat_syn_012` records `manufacturer_lot: unknown`; `planned_for` links it to `plan_syn_220`; only `att_syn_302` carries `actually_used_in` with `{amount: {value: 2, unit: "uL"}}` and evidence. A query for actual use returns `att_syn_302` only; it does not return the plan, and it does not infer possession from the acquisition event.

Example C — ambiguous specimen reference: a note says "the sample from yesterday" and two candidates exist. The observation is admitted with `subject: unresolved` plus candidate refs and scope; no specimen is chosen automatically, and no state/actual-use link is created until reviewed.

Example D — actual-use overlap and interval boundaries: bindings `bnd_a` `[11:00,12:00)` and `bnd_b` `[11:30,12:30)` are both `active` for the same stable attempt/instrument/role. They overlap in known time, so admission is held as a conflict. `[11:00,11:30)` and `[11:30,12:00)` are accepted only when the common 11:30 boundary is established by evidence; if both endpoints carry only minute precision and no boundary evidence, the result is `overlap_unknown`, not an assumed non-overlap and not invented second-level boundaries. A binding correction creates a successor revision; a real configuration change creates a distinct configuration-state record.

## 8. Positive and negative acceptance cases

Desk-based contract cases; expected outcomes are design requirements, not executed tests.

| ID | Case | Expected outcome |
|---|---|---|
| D4-P01 | Register a specimen with unknown material, origin time and lot | Admitted with explicit unknowns; no placeholder values. |
| D4-P02 | Split a specimen | Child IDs plus derivation event; parent unchanged; lineage queryable. |
| D4-P03 | Repeat an experiment under the same plan | Two attempt IDs; new observations; plan revision unchanged. |
| D4-P04 | First attempt fails, second succeeds | Both retained; failure not overwritten; observations separate. |
| D4-P05 | Reuse a plan with changed parameter | New plan revision; old attempts still pin the old revision. |
| D4-P06 | Record a state correction | New state record supersedes the prior one; a content correction to either record uses `revision_of`; old state queryable; affected observations flagged for review. |
| D4-P07 | Plan a batch use, then actually use it | Only the actual-use relation appears in actual-use queries. |
| D4-P08 | Batch lot unknown | Admitted; product model does not merge it with another lot. |
| D4-P09 | Event participant unknown | Pending role retained; no fabricated specimen/batch/config ID. |
| D4-P10 | Specimen consumed | Lifecycle status changes; data/identity remain accessible under authority. |
| D4-P11 | Manual offline entry, no AI | Same validation and admission as assisted path. |
| D4-P12 | Two independent observations of the same specimen | Two observation IDs; repeat measurement not deduplicated. |
| D4-P13 | One attempt has two disjoint configuration intervals | Two active bindings; intervals accepted; uniqueness check passes. |
| D4-P14 | Correct a binding's calibration reference | New binding revision with `revision_of`; old revision and evidence pins retained. |
| D4-P15 | Binding with unknown configuration revision | Admitted with `configuration_ref: unknown` and reason; no template/latest fallback. |
| D4-P16 | Real configuration-state change C2 → C3 | C3 is a distinct configuration-state record; C2 correction revision remains separate. |
| D4-P17 | Correct a previously recorded configuration state | Successor `revision_of` on the same state record; older pin remains valid for historical evidence. |
| D4-P18 | Attempt revision changes after binding | Conflict key still uses stable attempt/instrument IDs and role; no reset. |
| D4-P19 | Adjacent half-open intervals with evidenced boundary | `[11:00,11:30)` and `[11:30,12:00)` accepted; boundary evidence recorded. |
| D4-P20 | Reported use outside calibration validity | Binding preserved as reported; derived validity expired/unknown; never represented as valid use. |
| D4-N01 | Later attempt auto-inherits the prior attempt's observation | Reject; observations must be explicit per attempt. |
| D4-N02 | Procurement implies possession/use | Reject inference; plan/actual use require their own evidence. |
| D4-N03 | Same label "S-1" in two projects merged | Reject; distinct scoped candidates. |
| D4-N04 | Treatment silently creates a new specimen | Reject unless physical split/identity change is evidenced. |
| D4-N05 | Timestamp fabricated from filename or import time | Reject; unknown or source-reported time only. |
| D4-N06 | Unknown condition replaced by nominal/default value | Reject; explicit unknown retained. |
| D4-N07 | Quantity stored without definition/unit | Reject admission of the numeric fact; preserve source text. |
| D4-N08 | Automatic stock decrement treated as authoritative | Reject for R1; RV-07 may add reviewed stock events later. |
| D4-N09 | Multi-output preparation flattened into all-to-all derivation | Reject; explicit contribution or unknown mapping. |
| D4-N10 | Correction overwrites prior revision | Reject; superseding revision required. |
| D4-N11 | Cross-domain reference exposes hidden specimen existence | Deny without count/ID leak. |
| D4-N12 | Completed status inferred from presence of files | Reject; status must be recorded/evidenced. |
| D4-N13 | Two active bindings overlap in known time for same attempt/instrument/role | Reject/conflict; no silent truncation or last-wins. |
| D4-N14 | Independent writable attempt→configuration relation duplicates a binding | Reject as schema/contract violation; inverse views derived only. |
| D4-N15 | Binding uses a logical/latest configuration reference | Reject; exact pinned revision or explicit unknown required. |
| D4-N16 | Real configuration change recorded as revision of the old state record | Reject; create a distinct configuration-state record. |
| D4-N17 | Correction recorded as a new configuration-state record | Reject/prefer `revision_of` on the same state record. |
| D4-N18 | Conflict key includes attempt revision | Reject; key uses stable attempt_id/instrument_id/role across revisions. |
| D4-N19 | Minute-precision adjacent intervals assumed exactly non-overlapping | `overlap_unknown` review; minute precision does not establish second-level boundary. |
| D4-N20 | Calibration expiry deletes or supersedes the binding | Reject; lifecycle stays separate; actual-use evidence preserved. |
| D4-N21 | Missing operator/timezone/uncertainty type/coverage inferred | Reject; absent values remain `unknown` unless grounded. |

## 9. Service-interface and requirement mapping

| Contract need | Common R1 service surface (planning names) |
|---|---|
| Source capture and manual record | `capture_source`; direct structured entry through the same domain service |
| Candidate matching and proposal | `list_candidates`, `build_context`/`request_proposal`, `validate_proposal`, `admit_proposal` (RV-04); proposals inert until review |
| Specimen/plan/attempt/event/observation/state write | Domain service commands mapped onto the common admission transaction: `register_specimen`, `record_plan_revision`, `record_event`, `start_attempt`, `bind_plan`, `record_observation`, `record_state`, `record_batch_use` |
| Actual-use binding | `record_configuration_use_binding`, `revise_configuration_use_binding`, `query_actual_use`; overlap/uniqueness checks are deterministic local service logic |
| Correction | `revise` with expected base revision; no overwrite of admitted revisions |
| Query | `query` by specimen, plan, attempt, time, batch, state with coverage; no false absence |
| Files/datasets | `preview_intake`/`commit_intake`, `locate`/`open`/`checkpoint` for referenced native data |
| Export | `export` of permitted IDs/revisions/definitions; no hidden or unauthorized members |

| Requirement / clause | Contribution |
|---|---|
| REQ-ELN-001 (sample lifecycle) | Specimen identity, state, location/custody, lineage and lifecycle status. |
| REQ-ELN-002 (experiment record) | Plan/attempt separation, participants, conditions, observations, dataset links. |
| REQ-CORE-005 (extensible types) | Versioned type refs plus validated attributes; new batch/event types need no core rewrite. |
| REQ-AI-002 (assisted capture) | Proposals target these contracts; source-linked, reviewed admission; manual fallback. |
| A2-01/06 | Shared context/defaults are scoped, exceptions explicit; plan reuse does not inherit observations. |
| A2-10/11 | Question/decision refs reused; A2-11 is the §8 increment-ledger locator (not a separate clause); batch actual use tracked as an independent increment (RV-07 later). |
| A3-01/05 | Minimal typed core, no legacy code; one shared service boundary. |
| A4-05/08 | Semantic migration preserves pinned revisions; bulk mis-association needs preview/compensation and evidence review. |

### 9.1 Proposal V1 compatibility (analysis only; no shared-wire change)

Project Control prefers two generic AI operations, `create_object` and `add_relation`, with catalog-typed semantic profiles and deterministic local handlers. This section tests that surface against the minimum groups required by this contract. It does not change the shared proposal protocol.

| Required group | `create_object` profile | `add_relation` bindings | Deterministic handler checks |
|---|---|---|---|
| Event/attempt | `experiment_attempt`/`event` profile with `type_ref`, occurrence `TimeExpr`, status, conditions/unknowns | `realizes` plan; participant links | Event type/role catalog; time precision; dependency closure |
| Participant | No separate object required | `participates_in` with explicit `role`, `actual/planned`, selection/time qualifiers and pinned participant/event refs | Role allowed by event type; duplicate/stale role; unresolved participant remains pending |
| Configuration use | `configuration_use_binding` profile with role, effective scope, applicability, binding status | `binding_of_attempt`, `binding_uses_instrument`, `binding_uses_configuration`, `binding_uses_calibration` | Stable-ID conflict key; half-open overlap; exact pinned refs; calibration validity; no independently writable inverse |
| Observation | `observation` profile with `Qty` (definition/version/value/unit/uncertainty), `TimeExpr`, unknowns, quality | `produced`/`observed_on`; dataset/selection refs | Definition/unit validation; epistemic status; source grounding; no plan-as-observation |

Two operations are sufficient **if and only if** all of the following hold:

1. `create_object` carries a catalog-typed semantic profile with typed `Ref`, `Qty`, `TimeExpr`, `RoleBinding`/qualifier and explicit-unknown values, not untyped text.
2. `add_relation` carries role/qualifiers, effective scope and both endpoint revisions where the relation is evidence-bearing.
3. Deterministic admission handlers enforce cross-record constraints (half-open overlap on the stable-ID conflict key, calibration validity, uniqueness, exact identity, dependency closure and current authority) **again inside the authoritative admission transaction**, not only at review.

A precise failure case for a naive two-operation model: attempt `att_1` uses instrument `ins_A` as `pump_path` from `[10:00,11:00)` and as `probe_path` from `[11:00,12:00)`. A single untyped `add_relation(att_1, ins_A, used_instrument)` loses both role and interval. Encoding roles only in `rel_type` forces relation-type explosion; encoding intervals in text loses overlap semantics. The two-operation model is still sufficient once role/interval are typed relation qualifiers and `ConfigurationUseBinding` profiles carry the exact config/calibration edges. A second failure case is one event with one participant in two roles (`instrument` and `reference`); a bare relation tuple cannot distinguish the roles, while a role-qualified relation can.

Reported invalid calibration use remains a reported fact: admission preserves the binding with `applicability: reported` and records derived validity `expired`/`unknown`; it is never rewritten as valid use. If Project Control declines typed attributes/qualifiers, the smallest additional operation is **`add_participant`** (event ref, role, participant ref, qualifiers), not a new `create_event`/`attach_source`/`revise_field` operation. With typed profiles, no additional AI operation is required for the four minimum groups. Correction, file binding, export, approval/admission and other privileged effects remain deterministic local-service operations, never AI proposal operations.

Historical cross-contract inconsistency at frozen Intelligence input `aca75b06`: DS-10 §2.8 represented C2/C3 as revisions 2 and 3 of `cfg_syn_pump_700`, and its adjacent minute-precision intervals did not record boundary evidence. That input remains historical evidence. The integrated DS-10 candidate corrects it: C2/C3 are distinct configuration-state records, the 11:30 adjacency carries explicit start/end evidence but no common-transition anchor, and its result is `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` rather than an assumed disjoint interval. DS-10 §2.7's edge mapping (`binding_uses_instrument`, etc.) is the V1 wire realization of the logical endpoint fields here; it is not a second Domain fact.

## 10. Deferred functionality

Mandatory R1 semantics in this contract: specimen/state/event/plan/attempt identities, authoritative configuration-use bindings with overlap/uniqueness checks, observations with typed quantity/time/unknown fields, source grounding, pinned evidence references and non-destructive correction. Optional specialist features: full reagent inventory/stock, SOP engine, image registration, instrument control/adapters, statistical analysis, retention automation and multi-writer sync.

Full reagent/consumable inventory, stock levels, barcode scanning, safety data, purchase workflows (RV-07); SOP/protocol execution engine and deviation automation; instrument control or automatic run creation; image registration/segmentation and spatial statistics; automatic sample registration or external persistent identifiers; automated extraction beyond the narrow RV-04 path; retention/GC and multi-writer sync; domain-specific requiredness and catalogs for particular techniques.

## 11. Design risks and unresolved decisions

| Risk | Mitigation in this contract |
|---|---|
| Over-required forms recreate the burden PRIMS avoids | Two-level rule: structural minimum at admission, scientific closures may remain explicit unknown/pending. |
| "Plan reuse" silently becomes observation reuse | Separate plan/attempt/observation identities and a negative case (D4-N01). |
| Batch tracking expands into an inventory system | Minimal batch plus two distinct use relations; stock arithmetic deferred to RV-07. |
| Unknown conditions get replaced by defaults during normalization | Explicit unknown slots, source literals preserved, no default unit/time. |
| Actual use is duplicated as an attempt field and a DS-05 relation | One authoritative `ConfigurationUseBinding`; DS-05 inverse views derived; overlap/uniqueness checks deterministic. |
| Cross-lane configuration binding drifts from DS-05 | DS-04 owns occurrence/role/time; DS-05 owns referenced definitions/versions/validity; exact pinned refs. |

Unresolved: exact specimen/material type catalog and per-technique required fields; region/ROI identity model; whether location and custody are state aspects or relations in the physical schema; batch quantity/stock event model for RV-07; campaign/series semantics; time-expression serialization and precision algebra; unit registry; cross-domain rules; how much observation metadata is R1-required versus optional; the exact interval algebra for unknown/coarse binding scopes. These are routed to DS-12, DS-05/07 and later increments, not decided here.

Provisional cross-lane assumptions (not integrated; for coordinator conflict check): (a) DS-03/DS-11 file, location, backup and export interfaces are candidate/in review, so this contract treats native file/dataset refs as pinned external references only; (b) the narrow genuine RV-04 assisted path is required for R1 from the `35355a2` projection, subject to reviewed integration, while individual inputs may use offline/manual fallback; actual authorized AI, independent backup, supported recovery/promotion, open export, upgrade and installation remain complete-R1 obligations even where implementation is outside Domain; (c) DS-09/DS-10 own proposal review UX and provider transport — this contract constrains only the target types and admission invariants; (d) DS-05 owns configuration/calibration definitions, versions and validity; DS-04 owns the binding occurrence and inverse views are derived; (e) the identity algorithm and time/unit serialization remain DS-12 decisions, so fields are logical, not encodings; (f) the revised projection at `35355a2` is integrated in this candidate; the historical baseline projection remains evidence, so dependencies on the revised text are no longer provisional; (g) A2-11 is the `RESEARCH_WORKFLOW_ACCEPTANCE.md` §8 ledger locator, not a standalone requirement clause.

Projection reconciliation against `35355a2`: the revised projection adds the `DS03_DS11_I12_COMPATIBILITY` reference and clarifies GI03 delayed-response handling (a cutoff before the request means an unmatched response is held; no content-based matching or replay). This contract depends only on the RV-04/R1 and RV-05/RV-06 phase allocation and the six retained gates; it does not depend on the GI03 wording. The revised projection is integrated in this candidate; IH01 remains a review/hold condition for Project Control, and the DS-03/DS-11 file/export interfaces are still candidate.

## 12. Trace

Sources read at baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388` and matched to the DS-04 context packet fingerprints: `DS02_CORE_MODEL` `6487f29f…`, `DS02_IDENTITY` `8b9e93f7…`, `DS02_TEMPORAL_MODEL` `88cea7d2…`, `DS02_RELATION_MODEL` `3601af10…`, `DS02_DATA_SEMANTICS` `87dc885e…`, `DS02_ASSERTION_EVIDENCE` `b42fcdff…`, `DS02_CAPTURE_ADMISSION` `fa1bb142…`, `DS02_VERSION_AUTHORITY` `7d12868f…`, `IMPLEMENTATION_CORE_CONTRACT` `cd392a1a…`, `RESEARCH_WORKFLOW_ACCEPTANCE` `6eb05ab9…`, `ENGINEERING_IMPLEMENTATION_CONTRACT` `6f057c63…`, `RESILIENCE_IMPLEMENTATION_CONTRACT` `bc5a8e45…`, `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` `379c2c33…`, plus `PROJECT_SCOPE`, `CORE_CONTRACT_AMENDMENTS`, `DS02_INTEGRATED_REVIEW`, `DS02_ACCEPTANCE_BASELINE` and `SCIENTIFIC_WORKFLOW_STRESS_TEST`. Supplementary candidate read only: revised projection at `35355a2` (`b7a1b4b7…`), `DS03_DS11_I12_COMPATIBILITY.md` (`f8e5cf30…`), and Intelligence input `aca75b06` (`DS09_R1_MINIMUM_CONTRACT.md`, `DS10_R1_MINIMUM_CONTRACT.md`); not merged, not rebased. Task acceptance IDs: A2-01/06/10/11, A3-01/05, A4-05/08. Scenario routes: M03–M06/M09, S01/S02/S04/S06/S08, Q01–Q90 relevant subset, T01–T45 relevant subset. No production code, shared schema, registry edit, provider call, real data or executable test occurred.
