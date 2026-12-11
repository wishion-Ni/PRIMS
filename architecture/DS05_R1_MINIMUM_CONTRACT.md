# DS-05 R1 minimum contract — instruments, configurations, calibration and actual use

Status: candidate DS-05-A01 design proposal, 2026-12-11. Branch `task/DS-04-DS-05-DS-07-r1-contracts`, baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388`. Read with `DS02_CORE_MODEL`, `DS02_IDENTITY`, `DS02_TEMPORAL_MODEL`, `DS02_RELATION_MODEL`, `DS02_DATA_SEMANTICS`, `DS02_ASSERTION_EVIDENCE`, `DS02_CAPTURE_ADMISSION`, `DS02_VERSION_AUTHORITY`, `IMPLEMENTATION_CORE_CONTRACT`, `RESEARCH_WORKFLOW_ACCEPTANCE` A2-06, `ENGINEERING_IMPLEMENTATION_CONTRACT` A3-01/03, `RESILIENCE_IMPLEMENTATION_CONTRACT` A4-05, and `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §§1–2/5/7. ADR-0006 logical kernel is accepted at its recorded baseline; all other cited ADRs remain candidate. Logical, code-facing planning contract only: no production code, physical schema, instrument adapter, monitoring service or product acceptance. Examples are generic and synthetic; no instrument internal paths or real configurations are recorded here. No executable tests were run. Authorized by package C claim at `7caf97293e1a2c52d05f0b074c105878eaef0d28`; independent review and owner approval-to-integrate are required before any integration.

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
| Configuration revision | Immutable scoped state/revision | TEMPORAL_MODEL §3; VERSION_AUTHORITY §2 |
| Calibration, adjustment, verification | Events with roles, evidence and validity | TEMPORAL_MODEL §2; ASSERTION_EVIDENCE §1 |
| Instrument state / usage clock | Scoped state assertion | TEMPORAL_MODEL §§3, 9–10 |
| Actual-use binding | Qualified relation with pinned refs | RELATION_MODEL §3; DATA_SEMANTICS §5 |
| Incident / repair | Event grouping with separate status axes | TEMPORAL_MODEL §10 |

Notation and requiredness follow the same conventions as `DS04_R1_MINIMUM_CONTRACT` §2: opaque `ID`, immutable `RevID`, logical/pinned `Ref`, `TimeExpr`, `Qty`, `SrcRef`, `TypeRef`, `DomainID`, `AttrMap`; **R** required at admission, **R?** slot present but may be explicit `unknown`, **C** conditional, **O** optional. Unknown is a valid explicit value, never a fabricated default.

Common envelope for every admitted DS-05 record: `record_id`, `revision_id`, `revision_of`, `kind`, `type`, `domain`, `source`, `recorded_at`, `actor`, `record_status`, `completeness`, `attributes` — identical semantics to the DS-04 envelope. Domain lifecycle/status fields are separate. `kind` here is one of `instrument`, `component`, `structure_group`, `installation_epoch`, `configuration_template`, `configuration_revision`, `calibration`, `adjustment`, `verification`, `incident`, `instrument_state`.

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

A reusable intended configuration: a plan/default, never actual state. The template revision is the record's envelope `revision_id`; attempts or plans pin it.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `label` | str | R | Template name. |
| `intended_for` | TypeRef\|unknown | O | Instrument kind/technique. |
| `settings` | list<Setting> | R | Intended parameter values; may be unknown. |
| `intended_components` | list<`{role: str, component_kind: TypeRef}`> | O | Intended component roles, not serial identities. |

A material change to a template creates a new envelope revision of the same template record; history remains pinned.

### 3.6 ConfigurationRevision

An immutable record of an instrument/assembly configuration over an effective interval. This is the actual/reported state that runs and analyses pin.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `instrument_ref` | Ref | R | Configured instrument or structure group. |
| `effective_time` | TimeExpr | R? | When the configuration is claimed to hold; interval/unknown allowed. |
| `provenance_kind` | enum | R | `reported`, `observed`, `readback`, `derived`, `assumed`. |
| `settings` | list<Setting> | R | Reported/observed parameters; may include explicit unknown slots. |
| `component_epochs` | list<Ref> | O | Installation epochs comprising the configuration when known. |
| `template_ref` | Ref\|unknown | O | Template it was intended to follow; does not make the template actual. |
| `supersedes` | Ref | O | Prior configuration revision corrected/ended; old revisions pinned. |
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

Rule: a calibration supports use only within its stated range/conditions/validity. Outside those boundaries the binding status is `expired`/`unknown`, never silently valid. A calibration does not prove fitness for every scientific purpose.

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
- Configuration templates are versioned intentions; configuration revisions are immutable actual/reported states. Changing a template never edits history, and reusing a template never asserts that a run used it.
- Calibration records are versioned. A corrected calibration supersedes the prior record; old bindings stay pinned to the old version and become review candidates, not silently re-pointed.
- Unknown actual state is first-class: a run may bind `config_ref: unknown` with `applicability: unknown`. It must not inherit the template, the last-known configuration or a time-adjacent configuration by default.
- Installation epochs are time-scoped relations, not mutable "current configuration" fields. Current-state views are derived queries with provenance.
- Envelope `revision_of` corrects a record's own content; domain `supersedes` (where present) links a new domain version record to the prior version. They are not interchangeable and both preserve history.
- Correction of a component identity, serial claim or installation interval is a superseding revision; affected runs/analyses are flagged for review, not automatically invalidated.

## 5. Relationship roles and constraints

| Relation | Endpoints | Cardinality | Required qualification | Constraint |
|---|---|---|---|---|
| `installed_in` | component → instrument/structure group | many-to-many over epochs | position role, validity interval, evidence | Exclusive position conflicts require review; unknown boundaries are not truncated. |
| `replaces` | component → component | many-to-one | replacement event/time if known | Physical identity changes; old component history retained. |
| `group_member_of` | component/epoch → structure group | many-to-many | role/position | Groups are organizational, not measurement identities. |
| `configuration_of` | configuration revision → instrument/group | many-to-one | effective interval | Configuration is immutable; corrections supersede. |
| `includes_epoch` | configuration revision → installation epoch | many-to-many | role | Snapshot of components; not proof of physical presence outside evidence. |
| `applies_template` | configuration revision → template version | many-to-one | applicability kind | Template is intention only; no actual-state inference. |
| `calibrated_by` | calibration → subject | many-to-one | method, validity | Validity applies only within stated range/conditions/time. |
| `adjusted_by` | adjustment → subject | many-to-one | changed parameters | Adjustment ≠ calibration ≠ verification. |
| `verified_by` | verification → subject | many-to-one | criteria/scope | Pass is scoped; not safety clearance. |
| `attempt_used_configuration` | experiment attempt → configuration revision | many-to-many | `actual\|reported\|assumed\|unknown`, evidence | Actual must be evidenced; no adjacency/default inference. |
| `attempt_used_calibration` | attempt/analysis → calibration record | many-to-many | applicability, evidence | Expired/unknown calibration yields review candidate, not silent validity. |
| `incident_concerns` | incident → component/instrument/run | many-to-many | role, scope | Possible impact distinct from demonstrated impact. |
| `repair_of` | repair event → component/incident | many-to-many | time, evidence | Repair completion ≠ verified performance. |
| `state_of` | instrument state → instrument/component | many-to-one | aspect, effective time | State aspects are independent; missing is unknown. |
| `supersedes` | revision → revision | one-to-many | reason | No cascade deletion or automatic invalidation. |

Global rules: no automatic transitivity or propagation of "affected" status; no permission inference from custody, ownership or physical access; missing relation is unknown; explicit negative evidence is retained; n-ary events keep role bindings.

## 6. Source, time, unit and authority requirements

Source: every admitted record has an attributable source. Manual entry is a valid source; vendor documentation, instrument readback, operator report and derived inference are distinct provenance kinds. AI-origin proposals remain reviewed proposals. No external adapter or monitoring is required for R1.

Time: separate recorded time, occurrence time, effective interval and calibration validity. Preserve original timezone/precision and unknown endpoints. `valid_to` unknown does not mean indefinite validity; a later calibration or repair may invalidate continuity, and the system must expose that the actual interval is unknown. As-found/as-left times and post-repair verification are distinct.

Units and quantities: settings, readbacks and measurements carry quantity definitions and units, or explicit unknown. Wavelength, average power, pulse energy, fluence, pressure and temperature are different quantities; unit-only conversion is not scientific equivalence. Commanded setpoint, readback and measured sample-plane value are distinct.

Authority: instrument records may reference shared/institutional equipment; recording does not grant control, scheduling or data access. Current rights govern disclosure and cross-domain linking. Real instrument internal paths, configurations and serial inventories are private operational data and must not be published in this repository; the examples here are synthetic. PRIMS is not an instrument controller, work-order system or safety authority; official maintenance/safety records remain authoritative and are linked only where authorized.

Epistemic separation: intended template, reported configuration, instrument readback, observed condition, inferred actual state and unknown are distinct. A completed repair does not prove scientific suitability; a calibration does not prove every use is valid; an incident does not automatically invalidate temporally overlapping data.

## 7. Representative synthetic examples

Example A — assembly change with uncertain boundary:

1. Instrument `ins_syn_01` ("synthetic laser bench"), structure group `grp_syn_07` (pump path A).
2. Components `cmp_syn_101` (source) and `cmp_syn_102` (mirror M1) installed in epochs `epo_syn_201`, `epo_syn_202`; exclusive position "M1" for the mirror.
3. Mirrors are swapped: `cmp_syn_103` replaces `cmp_syn_102`; a report two days later says the swap happened "around Tuesday". New epoch `epo_syn_203` starts with an unknown-boundary interval; the old epoch ends with an uncertain boundary. A conflict review flag is raised rather than inventing exact times.
4. Calibration `cal_syn_401` (valid before the swap) and `cal_syn_402` (after) are recorded. Run `att_syn_501` reports configuration `cfg_syn_601` and calibration `cal_syn_401`; run `att_syn_502` has `config_ref: unknown`, `applicability: unknown`.
5. A later note establishes that `att_syn_502` actually used `cfg_syn_602`; this creates a reviewed binding correction, leaving `att_syn_501` pinned and flagging analyses that used `att_syn_502` for review.

Minimal JSON slices:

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

Example B — template versus actual: plan `plan_syn_220` references template `tpl_syn_301-v2` (power 5 mW, delay sweep). Attempt `att_syn_503` actually ran at 4 mW because of an adjustment; its configuration revision records 4 mW `reported`, with `template_ref` pinned for intention only. A query comparing planned versus actual shows the deviation explicitly; it does not silently rewrite the plan.

Example C — calibration boundary: an analysis pins `cal_syn_401`. After its `valid_to`, a new run uses `cal_syn_402`; the old analysis is not invalidated, but a review candidate links the expired boundary to affected results. If `valid_to` were unknown, the binding must show `unknown` validity, not "valid indefinitely".

## 8. Positive and negative acceptance cases

| ID | Case | Expected outcome |
|---|---|---|
| D5-P01 | Instrument with unknown serial/model | Admitted with explicit unknown claims; no fabricated identifier. |
| D5-P02 | Component replaced | New component ID, `replaces` link, new installation epoch; old history retained. |
| D5-P03 | Same component reinstalled | New epoch; same physical identity. |
| D5-P04 | Template reused by a plan | Template pinned as intention; no actual configuration created. |
| D5-P05 | Run reports a configuration | Config binding `reported` with evidence and pinned revision. |
| D5-P06 | Actual configuration unknown | Binding `unknown`; no adjacency/template inheritance. |
| D5-P07 | Calibration with as-found/as-left | Both retained; adjustment distinct; validity recorded. |
| D5-P08 | Calibration correction | New calibration record supersedes the prior one; dependents flagged for review, not invalidated. |
| D5-P09 | Unknown calibration validity boundary | Binding shows `unknown`, not indefinite validity. |
| D5-P10 | Manual offline record, no adapter | Same validation and admission path. |
| D5-P11 | Shared instrument referenced | Record allowed within authority; no control or scheduling claim. |
| D5-P12 | Incident with unknown onset | Detection time recorded; onset unknown; possible impact scoped. |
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

## 9. Service-interface and requirement mapping

| Contract need | Common R1 service surface (planning names) |
|---|---|
| Instrument/component/assembly registration | Domain service commands over the common admission transaction: `register_instrument`, `register_component`, `record_installation_epoch` |
| Configuration and calibration capture | `record_configuration_revision`, `record_calibration`, `record_adjustment`, `record_verification`; manual entry and reviewed AI proposals use the same validators |
| Source/proposal path | `capture_source`, `list_candidates`, `build_context`/`request_proposal`, `validate_proposal`, `admit_proposal` |
| Actual-use binding | `bind_attempt_configuration`, `bind_attempt_calibration` with applicability and evidence |
| Query | `query` by instrument, component, config, calibration validity, run; coverage and unknowns explicit |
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

Real-time adapter and native log ingestion; automated calibration scheduling/reminders; predictive maintenance and remaining-useful-life models; drift/aging analysis and correction engines; optical design, ray tracing or alignment computation; full equipment inventory and facility booking; instrument control; automated incident impact propagation; safety or regulatory clearance; multi-writer and shared live configuration editing.

## 11. Design risks and unresolved decisions

| Risk | Mitigation in this contract |
|---|---|
| Configuration model becomes a physical equipment inventory | Minimal identity/epoch/config/calibration set; inventory and scheduling deferred. |
| "Last known" configuration silently becomes current actual | Explicit applicability and evidence on every binding; no default inheritance. |
| Calibration corrections invalidate years of data | Superseding calibration record plus scoped review candidates; pinned history preserved. |
| Template reuse is mistaken for executed setup | Separate template/config types and negative case D5-N03. |
| Monitoring/adapters creep into R1 | Manual/native-log-first; adapters and monitoring explicitly deferred and separately authorized. |
| Real instrument details leak into the public repo | Synthetic examples only; internal paths/configurations are private operational data. |

Unresolved: per-technique configuration/setting catalog; whether optical paths are instruments or structure groups in the physical schema; position/exclusivity model; calibration hierarchy/traceability and uncertainty representation; validity policy for unknown boundaries; component identity across institutions; serial-claim verification; exact state-aspect catalog; adapter admission and resource budgets. Routed to DS-12, DS-11 and later increments.

Provisional cross-lane assumptions (not integrated; for coordinator conflict check): (a) DS-03/DS-11 file, location, backup and export interfaces are candidate/in review, so certificate/log references are pinned external references only; (b) DS-04 owns the experiment/attempt contract that consumes the configuration/calibration binding; this document must not duplicate attempt identity or specimen roles; (c) DS-07 owns analysis/evidence and any figure-level configuration references; (d) DS-09/DS-10 own proposal review UX and provider transport; (e) the identity algorithm and time/unit serialization remain DS-12 decisions, so fields are logical, not encodings; (f) the I12 phase assumption (narrow RV-04 in R1) is candidate from `35355a2` and not merged.

## 12. Trace

Sources read at baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388` and matched to the DS-05 context packet fingerprints: `DS02_CORE_MODEL` `6487f29f…`, `DS02_IDENTITY` `8b9e93f7…`, `DS02_TEMPORAL_MODEL` `88cea7d2…`, `DS02_RELATION_MODEL` `3601af10…`, `DS02_DATA_SEMANTICS` `87dc885e…`, `DS02_ASSERTION_EVIDENCE` `b42fcdff…`, `DS02_CAPTURE_ADMISSION` `fa1bb142…`, `DS02_VERSION_AUTHORITY` `7d12868f…`, `IMPLEMENTATION_CORE_CONTRACT` `cd392a1a…`, `RESEARCH_WORKFLOW_ACCEPTANCE` `6eb05ab9…`, `ENGINEERING_IMPLEMENTATION_CONTRACT` `6f057c63…`, `RESILIENCE_IMPLEMENTATION_CONTRACT` `bc5a8e45…`, `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` `379c2c33…`, plus `PROJECT_SCOPE`, `CORE_CONTRACT_AMENDMENTS`, `DS02_INTEGRATED_REVIEW`, `DS02_ACCEPTANCE_BASELINE` and `SCIENTIFIC_WORKFLOW_STRESS_TEST`. Task acceptance IDs: A2-06, A3-01/03, A4-05. Scenario routes: S03, T10/T19/T36–T38/T40–T44, L07, I22, Q13/Q14. No production code, shared schema, registry edit, provider call, real instrument data or executable test occurred.
