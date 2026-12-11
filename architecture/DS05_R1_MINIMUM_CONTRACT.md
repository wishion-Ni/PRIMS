# DS-05 R1 minimum contract — instruments, configurations, calibration and actual use

Status: candidate DS-05-A01 design proposal, 2026-12-11. Branch `task/DS-04-DS-05-DS-07-r1-contracts`, baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388`. Read with `DS02_CORE_MODEL`, `DS02_IDENTITY`, `DS02_TEMPORAL_MODEL`, `DS02_RELATION_MODEL`, `DS02_DATA_SEMANTICS`, `DS02_ASSERTION_EVIDENCE`, `DS02_CAPTURE_ADMISSION`, `DS02_VERSION_AUTHORITY`, `IMPLEMENTATION_CORE_CONTRACT`, `RESEARCH_WORKFLOW_ACCEPTANCE` A2-06, `ENGINEERING_IMPLEMENTATION_CONTRACT` A3-01/03, `RESILIENCE_IMPLEMENTATION_CONTRACT` A4-05, and `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §§1–2 (durable fact families and code-facing commands) and §5 (gates 1/3; gate 6 where approval applies). ADR-0006 logical kernel is accepted at its recorded baseline; all other cited ADRs remain candidate. Logical, code-facing planning contract only: no production code, physical schema, instrument adapter, monitoring service or product acceptance. Examples are generic and synthetic; no instrument internal paths or real configurations are recorded here. No executable tests were run. Authorized by package C claim at `7caf97293e1a2c52d05f0b074c105878eaef0d28`; independent review and owner approval-to-integrate are required before any integration.

Scope correction (C-F01/C-F02, 2026-12-11): the narrow genuine RV-04 assisted path is required for R1, subject to reviewed integration; individual inputs may use offline/manual fallback. Actual authorized AI, independent backup, supported recovery/promotion, open export, upgrade and installation remain complete-R1 obligations even where implementation is outside Domain responsibility; they are not reclassified as post-R1 enhancements. The revised I12 projection integrated from `35355a2` (`b7a1b4b7…`) is present in this candidate; the older baseline projection (`379c2c33…`) remains historical evidence. A2-11 is the increment-ledger locator in `RESEARCH_WORKFLOW_ACCEPTANCE.md` §8, not a standalone clause.

C-F02 corrections applied: configuration-state identity vs envelope revision vs template version; real change = new state record, correction = `revision_of`; binding lifecycle separated from calibration validity; half-open interval boundary evidence; admission-time state/validity/dependency rechecks; logical JSON labelled non-wire. The logical `field_provenance` map is carried on the V1 wire as `field_evidence` under DS-10 §2.3.1; no second provenance model exists.

## 1. Purpose, scope and non-goals

Define the smallest typed record set needed to answer: which instrument and physical components exist, how they are assembled and when, which configuration revision and calibration a run actually used, what was only intended or inferred, and what remains unknown after changes, repairs and calibration corrections.

In scope: instrument/component/assembly identity; installation epochs; reusable configuration templates; immutable configuration revisions; calibration, adjustment and verification as distinct activities; validity boundaries; qualified actual-use bindings from experiments and analyses; explicit unknown actual state; correction and affected-evidence review.

Out of scope: instrument control, real-time or scheduled adapters, automated log ingestion, calibration scheduling/reminders, predictive maintenance, drift/aging modeling, optical design or ray tracing, full equipment inventory, facility booking, safety clearance, and any claim that PRIMS replaces official instrument or safety records. Monitoring is never a condition of recording research.

## 2. Reused kernel and notation

DS-05 is a boundary slice of the same typed kernel and logical record envelope used by DS-04 and DS-07, not a separate instrument database or physical schema.

| DS-05 contract | Kernel contract | Governing DS-02 source |
|---|---|---|
| Instrument, component, assembly | Entity with stable identity | CORE_MODEL §2; IDENTITY §2 |
| Installation epoch | Qualified relation/state over time | RELATION_MODEL §§1–4; TEMPORAL_MODEL §§1–3 |
| Configuration template | Versioned definition/intention | CORE_MODEL §3; TEMPORAL_MODEL §2 |
| Configuration state (wire type `configuration_revision`) | Immutable state record; correction uses envelope revision | TEMPORAL_MODEL §3; VERSION_AUTHORITY §2 |
| Calibration, adjustment, verification | Events with roles, evidence and validity | TEMPORAL_MODEL §2; ASSERTION_EVIDENCE §1 |
| Instrument state / usage clock | Scoped state assertion | TEMPORAL_MODEL §§3, 9–10 |
| Actual-use binding | Qualified relation with pinned refs | RELATION_MODEL §3; DATA_SEMANTICS §5 |
| Incident / repair | Event grouping with separate status axes | TEMPORAL_MODEL §10 |

Notation and requiredness follow the same conventions as `DS04_R1_MINIMUM_CONTRACT` §2: opaque `ID`, immutable `RevID`, logical/pinned `Ref`, `TimeExpr`, `Qty`, `SrcRef`, `TypeRef`, `DomainID`, `AttrMap`; **R** required at admission, **R?** slot present but may be explicit `unknown`, **C** conditional, **O** optional. Unknown is a valid explicit value, never a fabricated default.

Minimum kernel use in DS-05: every configuration/calibration profile is a `TypeRef`-versioned record; exact references are pinned `Ref`s; settings and calibration readings use `Qty` with definition/unit/uncertainty or explicit unknown; validity/occurrence/recorded times use `TimeExpr`; evidence uses `SrcRef`; calibration/adjustment/verification use `RoleBinding` participation and `Revision`; validity/assessment is an `Assertion` about the referenced record, not a rewrite of it. No separate physical tables are prescribed; the same generic record/relation workspace applies.

Common envelope for every admitted DS-05 record: `record_id`, `revision_id`, `revision_of`, `kind`, `type`, `domain`, `source`, `recorded_at`, `actor`, `record_status`, `completeness`, `attributes` — identical semantics to the DS-04 envelope, including optional `field_provenance`, explicit unknowns and non-destructive revision. Domain lifecycle/status fields are separate. `kind` here is one of `instrument`, `component`, `structure_group`, `installation_epoch`, `configuration_template`, `configuration_revision`, `calibration`, `adjustment`, `verification`, `incident`, `instrument_state`.

## 3. Minimum type contracts

### 3.1 Instrument

A system or identified assembly that is used in experiments.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `label` | str | R | Local display name; may repeat. |
| `instrument_kind` | TypeRef/enum | R | Small catalog: laser_system, microscope, spectrometer, chamber, deposition_system, detector_chain, other. |
| `product_model` | str\|unknown | R? | Reported model claim; not identity. |
| `manufacturer` | str\|unknown | O | Reported. |
| `serial_claims` | list<IdentifierClaim> | O | Serial text with issuer/scope and verification status; same text in another scope is not the same instrument. |
| `location_ref` | Ref\|unknown | O | Physical location reference; not custody permission. |
| `availability` | `{state: available\|in_use\|maintenance\|fault\|unknown, effective_time: TimeExpr}` | R? | Reported operational availability; not a safety or scientific-suitability determination. |
| `custody` | `{actor: ActorRef, effective_time: TimeExpr}` | O | Who currently holds the instrument; separate from ownership and access rights. |
| `attributes` | AttrMap | O | Technique-specific attributes. |

### 3.2 Component

A physical part, replaceable unit or sensing element.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `label` | str | R | Local name. |
| `component_kind` | TypeRef/enum | R | e.g. laser_source, mirror, lens, stage, detector, pressure_gauge, source, other. |
| `product_model` / `manufacturer` | str\|unknown | O | Reported claims. |
| `serial_claims` | list<IdentifierClaim> | O | Scoped, verification-aware. |
| `physical_parent` | Ref\|unknown | O | Structural assembly; installation is recorded separately as an epoch. |
| `replaces` | Ref\|unknown | O | Prior physical component this one replaced; replacement creates a new component identity. |
| `lifecycle_status` | `{state: in_service\|removed\|stored\|discarded\|unknown, effective_time: TimeExpr}` | R? | Physical disposition; historical data remains. |

### 3.3 StructureGroup (assembly / optical path)

An optional named assembly such as an optical path, chamber or detector chain. It groups components but does not itself become a measurement identity.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `label` | str | R | e.g. "synthetic pump path A". |
| `group_kind` | enum | R | optical_path, chamber, detector_chain, beamline, other. |
| `host_ref` | Ref\|unknown | O | Instrument/assembly this group belongs to. |

Membership is queried from installation epochs (component, position role, validity); the group does not keep a second mutable member list.

### 3.4 InstallationEpoch

A time-scoped installation of a component at a position in a host. Reinstallation creates a new epoch, not a new component.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `component_ref` | Ref | R | Physical component. |
| `host_ref` | Ref | R | Instrument/structure group. |
| `position_role` | str\|unknown | R? | Position/slot/function; unknown allowed, no invented slot. |
| `valid_from` / `valid_to` | TimeExpr | R? | Effective interval; unknown boundaries allowed. |
| `evidence` | `{kind: reported\|observed\|readback\|derived, source: SrcRef}` | R | Why this installation is believed. |
| `installation_event_ref` | Ref\|unknown | O | The physical install/repair event. |
| `supersedes` | Ref | O | Prior epoch ended by an evidenced change. |

Constraint: for an exclusive position, two accepted epochs with overlapping *known* intervals are a conflict requiring review; unknown boundaries must not be truncated to manufacture a clean interval.

### 3.5 ConfigurationTemplate

A reusable intended configuration: a plan/default, never actual state. The template has its own stable identity and a declared `template_version`; a material change creates a new template record/version, while a correction to recorded template metadata uses the envelope `revision_of` and does not change the declared version.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `label` | str | R | Template name. |
| `template_version` | str | R | Declared semantic version (e.g. "v1", "v2"); distinct from any configuration-state identity or envelope revision. |
| `intended_for` | TypeRef\|unknown | O | Instrument kind/technique. |
| `settings` | list<Setting> | R | Intended parameter values; may be unknown. |
| `intended_components` | list<`{role: str, component_kind: TypeRef}`> | O | Intended component roles, not serial identities. |
| `supersedes` | Ref | O | Prior template record replaced by a material change; corrections use `revision_of`. |

A material change to a template creates a new template record with a new `template_version` and a `supersedes` link; a correction to the recorded template content creates a successor envelope revision of the same template record and leaves the declared version unchanged.

### 3.6 ConfigurationRevision (configuration state record)

One record is one actual/reported configuration state, not a running log of every change. `record_id` is the stable **configuration-state identity**; the envelope `revision_id` is the identity of a revision of that state record. A real configuration change (C2 → C3) creates a **distinct record with a new `record_id`** and a `supersedes` link to the prior state. A correction to a previously recorded state creates a successor revision (`revision_of`) of the same record. `template_ref` pins a template version; it is not the state identity.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `instrument_ref` | Ref | R | Configured instrument or structure group. |
| `effective_time` | TimeExpr | R? | When the configuration state is claimed to hold; interval/unknown allowed. |
| `provenance_kind` | enum | R | `reported`, `observed`, `readback`, `derived`, `assumed`. |
| `settings` | list<Setting> | R | Reported/observed parameters; may include explicit unknown slots. |
| `component_epochs` | list<Ref> | O | Installation epochs comprising the configuration when known. |
| `template_ref` | Ref\|unknown | O | Template version it was intended to follow; does not make the template actual. |
| `supersedes` | Ref | O | Prior **distinct configuration-state record** ended/replaced by a real change. A correction to this record uses `revision_of`, not `supersedes`. |
| `unknowns` | list<`{slot: str, reason: str}`> | O | Missing settings/components; not filled from template or last-known. |

`Setting` fields: `parameter` (TypeRef), `value` (Qty\|str\|enum\|unknown), `value_kind` (`intended`, `reported`, `readback`, `measured`, `derived`, `assumed`), `source` (SrcRef, optional), `uncertainty` (optional). Intended setpoint, commanded value, instrument readback and measured condition are distinct.

### 3.7 Calibration

A calibration activity and its resulting validity claim. It reuses the kernel Event/activity contract with typed participant roles (instrument/component, operator, reference standard). Calibration is not adjustment and not verification.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `subject` | Ref | R | Instrument, component or named measurement chain. |
| `method` | TypeRef/str | R | Principle/procedure, versioned where defined. |
| `reference_standards` | list<Ref\|str\|unknown> | R? | Standards/references used; unknown allowed. |
| `range_conditions` | AttrMap | O | Range, environment and assumptions. |
| `as_found` | list<Measurement> | O | Readings/errors before adjustment, when available. |
| `as_left` | list<Measurement> | O | Readings/errors after adjustment, when available. |
| `uncertainty` | typed value | O | Reported uncertainty and convention. |
| `valid_from` / `valid_to` | TimeExpr | R? | Validity boundary; unknown means applicability is explicitly limited. |
| `validity_status` | enum | R | Asserted at admission: `valid`, `expired`, `superseded`, `unknown`. Live applicability is computed against `valid_from`/`valid_to`, range/conditions and correction state; the stored field is not mutated to imply current validity. |
| `performed_by` | ActorRef\|unknown | O | Operator/lab; not an authorization claim. |
| `certificate_ref` | Ref\|unknown | O | Authorized external record reference. |
| `supersedes` | Ref | O | Prior calibration record this one replaces; old bindings stay pinned to the prior record. |

`Measurement` fields: `quantity` (Qty), `reference_value` (Qty\|unknown), `error` (Qty\|unknown), `conditions` (optional), `source`.

`validity_status` is calibration validity, not binding lifecycle or applicability. Calibration expiry/unknown supersedes only the calibration record; it does not supersede, withdraw or rewrite a DS-04 actual-use binding. A binding may remain `active` while its derived calibration validity is `expired`/`unknown`.

Rule: a calibration supports valid use only within its stated range/conditions/validity. Outside those boundaries the derived calibration validity is `expired`/`unknown`, never silently valid; the DS-04 binding lifecycle remains unchanged. A calibration does not prove fitness for every scientific purpose.

### 3.8 Adjustment and verification

`Adjustment` fields: `subject` (Ref), `changes` (list<`{parameter: TypeRef, before?: Qty, after?: Qty}`>), `reason` (str, optional), `occurrence_time` (TimeExpr), `actor` (optional), `source`. Adjustment is recorded as an Event/activity with roles; it changes settings, is not a calibration and does not by itself establish a new validity claim.

`Verification` fields: `subject` (Ref to calibration/adjustment/incident/component), `criteria` (str/Qty), `result` (`pass`, `fail`, `inconclusive`, `unknown`), `scope` (str), `occurrence_time` (TimeExpr), `source`. A passed check covers only its stated scope; it is not general safety or scientific clearance.

### 3.9 Incident (optional minimal grouping)

| Field | Type | Req | Semantics |
|---|---|---|---|
| `description` | str | R | Reported symptom/fault. |
| `detection_time` / `onset_time` | TimeExpr | R? | Detection is not onset; onset often unknown. |
| `affected_scope` | str\|Ref\|unknown | R? | Known/possible affected components or runs; unknown topology explicit. |
| `axes` | `{investigation: open\|under_investigation\|closed\|unknown, intervention: planned\|attempted\|completed\|failed\|unknown, availability: unknown\|unavailable\|limited\|operating_as_reported, suitability: not_assessed\|pass\|fail\|conditional\|unknown, formal_safety: external_not_cleared\|external_cleared\|unknown}` | R? | Separate status axes; closure does not prove root cause or readiness. |
| `related_events` | list<Ref> | O | Reports, repairs, checks; no forced one-to-one cause. |

### 3.10 Instrument state and usage clocks (optional)

Scoped state assertions cover optical alignment, vacuum, detector gain, drift indicators and similar aspects. Usage clocks (emission hours, cycles, exposure) are distinct from calendar age; store units, anchor, resets, gaps and coverage, and never treat missing intervals as zero or double-count overlaps. A trend/drift model is an optional versioned analysis output, not authoritative physical state.

## 4. Identity and revision semantics

- Instrument identity persists across configuration changes, repairs and reinstallation; a physically replaced component gets a new component ID plus an explicit `replaces` link. Reinstalling the same component creates a new installation epoch, not a new physical entity.
- Model/serial text is a scoped claim, not identity. Same model in two issuer scopes, two acquisition lots or two sessions are distinct unless verified identifiers resolve them.
- Configuration templates are versioned intentions. A material template change creates a new template record/version; a correction to recorded template content uses `revision_of` and leaves `template_version` unchanged. Reusing a template never asserts that a run used it.
- Configuration-state identity is separate from envelope revision identity and template version. A real configuration-state change creates a distinct record (`record_id`); a correction to a previously recorded state creates a successor `revision_id` with `revision_of` on the same record. A newer current revision alone does not invalidate an authorized historical pin.
- Calibration records are versioned. A corrected calibration supersedes the prior record; old use bindings stay pinned to the old version and become review candidates, not silently re-pointed.
- DS-05 owns configuration/calibration definitions, versions, ranges/conditions and validity. It does not own the actual-use occurrence. The authoritative occurrence is DS-04 `ConfigurationUseBinding`; DS-05 exposes only derived inverse views (`configuration used by binding`, `calibration valid for binding`). These views are never independently writable facts.
- Actual-use state is first-class: a DS-04 binding may reference `configuration_ref: unknown` with `applicability: unknown`. DS-05 must not infer actual use from a template, the last-known configuration, a neighboring run or an analysis input.
- Binding lifecycle (`active`/`superseded`/`withdrawn`), calibration validity (`valid`/`expired`/`superseded`/`unknown`) and applicability (`actual`/`reported`/`assumed`/`unknown`) are independent axes. Calibration expiry never erases, supersedes or rewrites actual-use evidence; a binding outside validity remains a reported fact with derived validity `expired`/`unknown`, not valid use.
- Installation epochs are time-scoped relations, not mutable "current configuration" fields. Current-state views are derived queries with provenance.
- Envelope `revision_of` corrects a record's own content; domain `supersedes` (where present) links a new domain version record to the prior version. They are not interchangeable and both preserve history.
- Correction of a component identity, serial claim or installation interval is a superseding revision; affected runs/analyses are flagged for review, not automatically invalidated.

## 5. Relationship roles and constraints

| Relation | Endpoints | Cardinality | Required qualification | Constraint |
|---|---|---|---|---|
| `installed_in` | component → instrument/structure group | many-to-many over epochs | position role, validity interval, evidence | Exclusive position conflicts require review; unknown boundaries are not truncated. |
| `replaces` | component → component | many-to-one | replacement event/time if known | Physical identity changes; old component history retained. |
| `group_member_of` | component/epoch → structure group | many-to-many | role/position | Groups are organizational, not measurement identities. |
| `configuration_of` | configuration-state record → instrument/group | many-to-one | effective interval | State record is immutable; real change = new state ID; correction = `revision_of`. |
| `includes_epoch` | configuration-state record → installation epoch | many-to-many | role | Snapshot of components; not proof of physical presence outside evidence. |
| `applies_template` | configuration-state record → template record/version | many-to-one | applicability kind | Template version is intention only; no actual-state inference and not a state identity. |
| `calibrated_by` | calibration → subject | many-to-one | method, validity | Validity applies only within stated range/conditions/time. |
| `adjusted_by` | adjustment → subject | many-to-one | changed parameters | Adjustment ≠ calibration ≠ verification. |
| `verified_by` | verification → subject | many-to-one | criteria/scope | Pass is scoped; not safety clearance. |
| `configuration_used_by_binding` | configuration-state record → DS-04 binding | one-to-many | derived view only | Rebuilt from DS-04 `binding_uses_configuration`; never an independently writable relation. |
| `calibration_valid_for_binding` | calibration record → DS-04 binding | many-to-many | derived view; validity scope | Rebuilt from DS-04 `binding_uses_calibration`; validity computed at query/use time, not stored as a new fact. |
| `incident_concerns` | incident → component/instrument/run | many-to-many | role, scope | Possible impact distinct from demonstrated impact. |
| `repair_of` | repair event → component/incident | many-to-many | time, evidence | Repair completion ≠ verified performance. |
| `state_of` | instrument state → instrument/component | many-to-one | aspect, effective time | State aspects are independent; missing is unknown. |
| `supersedes` | revision → revision | one-to-many | reason | No cascade deletion or automatic invalidation. |

Global rules: no automatic transitivity or propagation of "affected" status; no permission inference from custody, ownership or physical access; missing relation is unknown; explicit negative evidence is retained; n-ary events keep role bindings.

Actual-use constraint: DS-05 has no writable attempt→configuration or attempt→calibration relation. Those are derived inverse views over DS-04 bindings. A direct independently written `attempt_used_configuration` row is a contract/schema violation; analysis context is recorded separately by DS-07 analysis input bindings. Within authoritative admission, DS-05 rechecks the exact configuration-state revision, calibration validity at the binding's half-open effective scope, and dependency closure; review-time validity alone is insufficient.

## 6. Source, time, unit and authority requirements

Source: every admitted record has an attributable source. Manual entry is a valid source; vendor documentation, instrument readback, operator report and derived inference are distinct provenance kinds. AI-origin proposals remain reviewed proposals. No external adapter or monitoring is required for R1.

Time: separate recorded time, occurrence time, effective interval and calibration validity. Preserve original timezone/precision and unknown endpoints. Exact supported intervals are half-open `[start,end)`; adjacent intervals are non-overlapping only when the common boundary is established by evidence, and minute precision alone does not establish second-level precision or an exact boundary. `valid_to` unknown does not mean indefinite validity; a later calibration or repair may invalidate continuity, and the system must expose that the actual interval is unknown. As-found/as-left times and post-repair verification are distinct.

Units and quantities: settings, readbacks and measurements carry quantity definitions and units, reported precision, uncertainty kind/coverage where applicable, or explicit unknown. Wavelength, average power, pulse energy, fluence, pressure and temperature are different quantities; unit-only conversion is not scientific equivalence. Commanded setpoint, readback and measured sample-plane value are distinct. Missing operator, timezone, uncertainty type/coverage, precision or status remains `unknown` unless explicitly grounded in authorized evidence.

Authority: instrument records may reference shared/institutional equipment; recording does not grant control, scheduling or data access. Current rights govern disclosure and cross-domain linking. Real instrument internal paths, configurations and serial inventories are private operational data and must not be published in this repository; the examples here are synthetic. PRIMS is not an instrument controller, work-order system or safety authority; official maintenance/safety records remain authoritative and are linked only where authorized.

Epistemic separation: intended template, reported configuration, instrument readback, observed condition, inferred actual state and unknown are distinct. A completed repair does not prove scientific suitability; a calibration does not prove every use is valid; an incident does not automatically invalidate temporally overlapping data.

## 7. Representative synthetic examples

Example A — assembly change with uncertain boundary:

1. Instrument `ins_syn_01` ("synthetic laser bench"), structure group `grp_syn_07` (pump path A).
2. Components `cmp_syn_101` (source) and `cmp_syn_102` (mirror M1) installed in epochs `epo_syn_201`, `epo_syn_202`; exclusive position "M1" for the mirror.
3. Mirrors are swapped: `cmp_syn_103` replaces `cmp_syn_102`; a report two days later says the swap happened "around Tuesday". New epoch `epo_syn_203` starts with an unknown-boundary interval; the old epoch ends with an uncertain boundary. A conflict review flag is raised rather than inventing exact times.
4. Calibration `cal_syn_401` (valid before the swap) and `cal_syn_402` (after) are recorded. DS-04 binding `bnd_syn_501-r1` records the actual use by `att_syn_501` with `cfg_syn_601-r1` and `cal_syn_401-r1`; DS-04 binding `bnd_syn_502-r1` for `att_syn_502` has `configuration_ref: unknown`, `applicability: unknown`.
5. A later note establishes that `att_syn_502` actually used `cfg_syn_602-r1`; DS-04 creates `bnd_syn_502-r2` with `revision_of r1`, leaving `bnd_syn_501-r1` and its evidence pins unchanged and flagging analyses that used `att_syn_502` for review. DS-05's inverse views are rebuilt for the corrected binding; no DS-05 relation row is edited. `cfg_syn_601` and `cfg_syn_602` are distinct configuration-state records; if the recorded C1 settings are later found wrong, a correction is `cfg_syn_601-r2` with `revision_of r1`, not a new state record.

Example A2 — state identity versus correction versus template version: C2 (`cfg_syn_610`) is a distinct state record from C3 (`cfg_syn_611`); the planned template `tpl_syn_301` v2 is a third identity. Correcting a recorded C2 value creates `cfg_syn_610-r2`; it does not create a C2′ state and does not change the template version.

Minimal logical JSON forms (not authoritative V1 wire encodings; DS-10 owns the shared wire):

```json
{"record_id": "cfg_syn_601", "revision_id": "cfg_syn_601-r1", "kind": "configuration_revision",
 "type": {"id": "prims.configuration_revision@1", "version": 1}, "domain": "synthetic-pilot",
 "instrument_ref": {"mode": "pinned", "id": "grp_syn_07", "revision": "grp_syn_07-r1"},
 "effective_time": {"kind": "interval", "start": "2026-01-02T09:00:00+09:00", "end": {"kind": "unknown", "reason": "swap date uncertain"}},
 "provenance_kind": "reported",
 "settings": [{"parameter": {"id": "prims.parameter.average_power@1", "version": 1},
               "value": {"definition": {"id": "prims.quantity.power@1", "version": 1}, "value": 5.0, "unit": "mW"},
               "value_kind": "reported"}],
 "component_epochs": [{"mode": "pinned", "id": "epo_syn_201", "revision": "epo_syn_201-r1"}],
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-01-03T16:20:00+09:00"}],
 "recorded_at": "2026-01-03T16:20:00+09:00", "record_status": "admitted"}
```

```json
{"record_id": "cal_syn_401", "revision_id": "cal_syn_401-r1", "kind": "calibration",
 "type": {"id": "prims.calibration@1", "version": 1}, "domain": "synthetic-pilot",
 "subject": {"mode": "pinned", "id": "grp_syn_07", "revision": "grp_syn_07-r1"},
 "method": "synthetic two-point power check", "reference_standards": ["synthetic reference meter"],
 "range_conditions": {"power_range": "0-10 mW"}, "valid_from": {"kind": "instant", "value": "2026-01-02T08:30:00+09:00"},
 "valid_to": {"kind": "instant", "value": "2026-02-02T08:30:00+09:00"}, "validity_status": "valid",
 "as_found": [{"quantity": {"definition": {"id": "prims.quantity.power@1", "version": 1}, "value": 4.8, "unit": "mW"}}],
 "as_left": [{"quantity": {"definition": {"id": "prims.quantity.power@1", "version": 1}, "value": 5.0, "unit": "mW"}}],
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-01-02T09:10:00+09:00"}],
 "recorded_at": "2026-01-02T09:10:00+09:00", "record_status": "admitted"}
```

Example B — template versus actual: plan `plan_syn_220` references template `tpl_syn_301` version `v2` (power 5 mW, delay sweep). Attempt `att_syn_503` actually ran at 4 mW because of an adjustment; its configuration-state record records 4 mW `reported`, with `template_ref` pinned to v2 for intention only. A query comparing planned versus actual shows the deviation explicitly; it does not silently rewrite the plan.

Example C — calibration boundary: a DS-07 analysis input binding pins `cal_syn_401-r1` for an analysis. After its `valid_to`, a new run uses `cal_syn_402`; the old analysis is not invalidated, but a review candidate links the expired boundary to affected results. If `valid_to` were unknown, the binding must show `unknown` validity, not "valid indefinitely". A DS-04 actual-use binding that cites `cal_syn_401` remains `active`; only its derived calibration validity becomes `expired`.

Example D — inverse actual-use view: a query asks which configuration `bnd_syn_501-r1` used. DS-05 derives `configuration_used_by_binding` from the DS-04 binding and returns `cfg_syn_601-r1` with the binding's applicability and evidence. There is no independently writable DS-05 row for that result. An attempt to create `attempt_used_configuration` directly is rejected as a contract violation; the correction path is a new DS-04 binding revision.

## 8. Positive and negative acceptance cases

| ID | Case | Expected outcome |
|---|---|---|
| D5-P01 | Instrument with unknown serial/model | Admitted with explicit unknown claims; no fabricated identifier. |
| D5-P02 | Component replaced | New component ID, `replaces` link, new installation epoch; old history retained. |
| D5-P03 | Same component reinstalled | New epoch; same physical identity. |
| D5-P04 | Template reused by a plan | Template pinned as intention; no actual configuration created. |
| D5-P05 | Run reports a configuration | DS-04 binding records `reported` with evidence and pinned configuration/calibration revisions. |
| D5-P06 | Actual configuration unknown | DS-04 binding `unknown`; no adjacency/template inheritance. |
| D5-P07 | Calibration with as-found/as-left | Both retained; adjustment distinct; validity recorded. |
| D5-P08 | Calibration correction | New calibration record supersedes the prior one; dependents flagged for review, not invalidated. |
| D5-P09 | Unknown calibration validity boundary | Derived binding view shows `unknown`, not indefinite validity. |
| D5-P10 | Manual offline record, no adapter | Same validation and admission path. |
| D5-P11 | Shared instrument referenced | Record allowed within authority; no control or scheduling claim. |
| D5-P12 | Incident with unknown onset | Detection time recorded; onset unknown; possible impact scoped. |
| D5-P13 | Two bindings use two configuration states for one attempt | DS-05 resolves each exact state revision; no latest fallback; derived views remain separate. |
| D5-P14 | Binding outside calibration range | Derived validity is `expired`/`unknown`; review candidate, not valid use. |
| D5-P15 | Real C2 → C3 configuration change | C3 is a distinct configuration-state record; C2 remains pinned. |
| D5-P16 | Correction to recorded C2 | Successor `revision_of` on C2; no new state; older pin remains valid. |
| D5-P17 | Newer revision exists for a state | Historical authorized evidence stays pinned; no automatic invalidation. |
| D5-P18 | Template version and state identity coexist | Template v2 and configuration state C2 are distinct identities. |
| D5-N01 | Same model/serial text auto-merged across scopes | Reject; distinct scoped identities. |
| D5-N02 | Configuration inferred from time adjacency | Reject; explicit binding evidence required. |
| D5-N03 | Template treated as actual configuration | Reject; template remains intention. |
| D5-N04 | Calibration used outside range/conditions/validity as valid | Reject; expired/unknown status and review candidate. |
| D5-N05 | Adjustment recorded as calibration | Reject; distinct activity types. |
| D5-N06 | Repair automatically invalidates all prior data | Reject; scoped review candidates only. |
| D5-N07 | Configuration corrected in place | Reject; superseding record or `revision_of` correction required. |
| D5-N08 | Missing serial replaced by guessed value | Reject; unknown retained. |
| D5-N09 | Run silently omits configuration binding | Reject/partial; explicit unknown slot required. |
| D5-N10 | Automatic monitoring added without authorization/config | Reject for R1; monitoring is optional, configured and separately authorized. |
| D5-N11 | Cross-domain instrument reference leaks existence | Deny without count/ID leak. |
| D5-N12 | Sensor readback treated as sample-plane quantity | Reject; distinct quantities and provenance. |
| D5-N13 | A DS-05 `attempt_used_configuration` row written as authoritative | Reject; actual use is a DS-04 binding, DS-05 view is derived. |
| D5-N14 | Analysis input binding treated as experiment actual use | Reject; DS-07 analysis context is separate from DS-04 actual occurrence. |
| D5-N15 | Real configuration change recorded as revision of the old state | Reject; new configuration-state record required. |
| D5-N16 | Correction recorded as a new configuration-state record | Reject; use `revision_of` on the same state record. |
| D5-N17 | Template version used as the configuration-state identity | Reject; template version and state record ID are distinct. |
| D5-N18 | Minute-precision adjacent intervals assumed exactly non-overlapping | `overlap_unknown` review; common boundary needs evidence. |

## 9. Service-interface and requirement mapping

| Contract need | Common R1 service surface (planning names) |
|---|---|
| Instrument/component/assembly registration | Domain service commands over the common admission transaction: `register_instrument`, `register_component`, `record_installation_epoch` |
| Configuration and calibration capture | `record_configuration_state` (wire type `configuration_revision`), `record_calibration`, `record_adjustment`, `record_verification`; real change creates new state ID, correction uses `revision_of`; manual entry and reviewed AI proposals use the same validators |
| Source/proposal path | `capture_source`, `list_candidates`, `build_context`/`request_proposal`, `validate_proposal`, `admit_proposal` |
| Actual-use binding | DS-04 owns `record_configuration_use_binding`/`revise_configuration_use_binding`; DS-05 only supplies `resolve_configuration_revision`, `resolve_calibration_validity` and derived `configuration_used_by_binding`/`calibration_valid_for_binding` views |
| Query | `query` by instrument, component, config, calibration validity, binding; coverage/unknowns explicit |
| Correction | `revise` with expected base; supersession and affected-review candidates |
| Files | `locate`/`open`/`checkpoint` for authorized certificates/log extracts where applicable |
| Export | `export` of permitted instrument/config/calibration IDs and revisions; no hidden operational details |

| Requirement / clause | Contribution |
|---|---|
| REQ-INS-001 (instrument and optical path) | Instrument/assembly/component identity, configuration, adjustment, calibration and state of use in experiments. |
| REQ-CORE-005 (extensible types) | Versioned type refs and validated attributes; technique-specific settings added without core rewrite. |
| REQ-AI-002 (assisted capture) | Source-linked proposals for adjustments/calibrations; manual fallback; no auto control. |
| A2-06 | Configuration template reuse and change are distinct from actual state; new run owns its actual context. |
| A3-01/03 | Minimal typed core, on-demand views, no mandatory real-time adapter or heavy monitoring. |
| A4-05 | Definition evolution preserves actual-use refs and historical config/calibration versions; no silent reinterpretation. |

## 10. Deferred functionality

Mandatory R1 semantics in this contract: instrument/component identity, configuration template/revision, calibration validity boundaries, exact pinned references for actual use, and explicit unknown actual state. Optional specialist features: real-time adapters, automated log ingestion, calibration scheduling/reminders, predictive maintenance, drift models, optical design, equipment inventory and facility booking.

Real-time adapter and native log ingestion; automated calibration scheduling/reminders; predictive maintenance and remaining-useful-life models; drift/aging analysis and correction engines; optical design, ray tracing or alignment computation; full equipment inventory and facility booking; instrument control; automated incident impact propagation; safety or regulatory clearance; multi-writer and shared live configuration editing.

## 11. Design risks and unresolved decisions

| Risk | Mitigation in this contract |
|---|---|
| Configuration model becomes a physical equipment inventory | Minimal identity/epoch/config/calibration set; inventory and scheduling deferred. |
| "Last known" configuration silently becomes current actual | DS-04 binding carries applicability/evidence; DS-05 never infers use from template or adjacency. |
| Actual-use duplication between DS-04 binding and DS-05 relation | One authoritative DS-04 binding; DS-05 inverse views derived; no writable attempt→config row. |
| Calibration corrections invalidate years of data | Superseding calibration record plus scoped review candidates; pinned history preserved. |
| Template reuse is mistaken for executed setup | Separate template/config types and negative case D5-N03. |
| Monitoring/adapters creep into R1 | Manual/native-log-first; adapters and monitoring explicitly deferred and separately authorized. |
| Real instrument details leak into the public repo | Synthetic examples only; internal paths/configurations are private operational data. |

Unresolved: per-technique configuration/setting catalog; whether optical paths are instruments or structure groups in the physical schema; position/exclusivity model; calibration hierarchy/traceability and uncertainty representation; validity policy for unknown boundaries; component identity across institutions; serial-claim verification; exact state-aspect catalog; adapter admission and resource budgets; exact interval algebra for evaluating validity over coarse/unknown binding scopes. Routed to DS-12, DS-11 and later increments.

Provisional cross-lane assumptions (not integrated; for coordinator conflict check): (a) DS-03/DS-11 file, location, backup and export interfaces are candidate/in review, so certificate/log references are pinned external references only; (b) DS-04 owns the actual-use `ConfigurationUseBinding` and its occurrence/role/time; DS-05 owns referenced configuration/calibration definitions, versions and validity; inverse views are derived only; (c) DS-07 owns analysis/evidence and separate analysis input bindings; DS-05 does not own analysis context; (d) DS-09/DS-10 own proposal review UX and provider transport; (e) the identity algorithm and time/unit serialization remain DS-12 decisions, so fields are logical, not encodings; (f) narrow genuine RV-04 is required for R1, subject to reviewed integration; individual inputs may use offline/manual fallback; actual authorized AI, independent backup, supported recovery/promotion, open export, upgrade and installation remain complete-R1 obligations even outside Domain; (g) revised projection `35355a2` (`b7a1b4b7…`) is integrated in this candidate; the historical baseline remains evidence, so dependencies on the revised text are no longer provisional; the historical baseline `379c2c33…` remains evidence; (h) A2-11 is the `RESEARCH_WORKFLOW_ACCEPTANCE.md` §8 ledger locator, not a standalone clause.

C-F02 fixed decisions applied here: configuration-state identity is distinct from envelope revision identity and template version; a real state change creates a new record, a correction creates `revision_of`; binding lifecycle is separate from calibration validity; exact intervals are half-open with evidenced boundaries; admission rechecks exact state/validity/dependency closure; logical JSON is not a V1 wire encoding. Historical cross-contract inconsistency at frozen Intelligence input `aca75b06`: DS-10 §2.8 then used `cfg_syn_pump_700` revisions 2/3 for C2/C3 and minute-precision adjacent intervals without boundary evidence; that input remains historical evidence. The integrated DS-10 candidate now uses distinct configuration-state records `cfg_syn_pump_c2`/`cfg_syn_pump_c3` and records the 11:30 pair as `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` with explicit start/end evidence and no common-transition anchor.

## 12. Trace

Sources read at baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388` and matched to the DS-05 context packet fingerprints: `DS02_CORE_MODEL` `6487f29f…`, `DS02_IDENTITY` `8b9e93f7…`, `DS02_TEMPORAL_MODEL` `88cea7d2…`, `DS02_RELATION_MODEL` `3601af10…`, `DS02_DATA_SEMANTICS` `87dc885e…`, `DS02_ASSERTION_EVIDENCE` `b42fcdff…`, `DS02_CAPTURE_ADMISSION` `fa1bb142…`, `DS02_VERSION_AUTHORITY` `7d12868f…`, `IMPLEMENTATION_CORE_CONTRACT` `cd392a1a…`, `RESEARCH_WORKFLOW_ACCEPTANCE` `6eb05ab9…`, `ENGINEERING_IMPLEMENTATION_CONTRACT` `6f057c63…`, `RESILIENCE_IMPLEMENTATION_CONTRACT` `bc5a8e45…`, `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` `379c2c33…`, plus `PROJECT_SCOPE`, `CORE_CONTRACT_AMENDMENTS`, `DS02_INTEGRATED_REVIEW`, `DS02_ACCEPTANCE_BASELINE` and `SCIENTIFIC_WORKFLOW_STRESS_TEST`. Supplementary candidate read only: revised projection at `35355a2` (`b7a1b4b7…`), `DS03_DS11_I12_COMPATIBILITY.md` (`f8e5cf30…`), and Intelligence input `aca75b06` (`DS09_R1_MINIMUM_CONTRACT.md`, `DS10_R1_MINIMUM_CONTRACT.md`); not merged. Task acceptance IDs: A2-06, A3-01/03, A4-05. Scenario routes: S03, T10/T19/T36–T38/T40–T44, L07, I22, Q13/Q14. No production code, shared schema, registry edit, provider call, real instrument data or executable test occurred.
