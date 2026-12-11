# DS-07 R1 minimum contract — analysis, figures, manuscripts and scientific evidence

Status: candidate DS-07-A01 design proposal, 2026-12-11. Branch `task/DS-04-DS-05-DS-07-r1-contracts`, baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388`. Read with `DS02_CORE_MODEL`, `DS02_IDENTITY`, `DS02_TEMPORAL_MODEL`, `DS02_RELATION_MODEL`, `DS02_DATA_SEMANTICS`, `DS02_ASSERTION_EVIDENCE`, `DS02_CAPTURE_ADMISSION`, `DS02_VERSION_AUTHORITY`, `IMPLEMENTATION_CORE_CONTRACT`, `RESEARCH_WORKFLOW_ACCEPTANCE` A2-02/08/10/11 and RV-10/RV-11, `ENGINEERING_IMPLEMENTATION_CONTRACT` A3-01/06, `RESILIENCE_IMPLEMENTATION_CONTRACT` A4-05/08/09, and `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` §§1–2 (durable fact families and code-facing commands), §3 (portable export/reader path) and §5 (gate 1 and gate 5). ADR-0006 logical kernel is accepted at its recorded baseline; all other cited ADRs remain candidate. Logical, code-facing planning contract only: no production code, physical schema, figure renderer, publication system or product acceptance. Examples are synthetic. No executable tests were run. Authorized by package C claim at `7caf97293e1a2c52d05f0b074c105878eaef0d28`; independent review and owner approval-to-integrate are required before any integration.

Scope correction (C-F01/C-F02, 2026-12-11): the narrow genuine RV-04 assisted path is required for R1, subject to reviewed integration; individual inputs may use offline/manual fallback. Actual authorized AI, independent backup, supported recovery/promotion, open export, upgrade and installation remain complete-R1 obligations even where implementation is outside Domain responsibility; they are not reclassified as post-R1 enhancements. The revised I12 projection integrated from `35355a2` (`b7a1b4b7…`) is present in this candidate; the older baseline projection (`379c2c33…`) remains historical evidence. A2-11 is the increment-ledger locator in `RESEARCH_WORKFLOW_ACCEPTANCE.md` §8, not a standalone clause. The logical `field_provenance` map is carried on the V1 wire as `field_evidence` under DS-10 §2.3.1; no second provenance model exists.

## 1. Purpose, scope and non-goals

Define the smallest typed record set needed to answer: which analysis attempt produced which result from exactly which inputs, which figure revision a manuscript used, which claim an evidence item supports or opposes under which scope, what was shared in an authorized portable package, and what changed after a correction — without rewriting published or pinned history.

In scope: analysis attempt and alternative-analysis identities; pinned dataset/selection inputs; derived outputs; figure identity/revision and panel sources; manuscript work versus version; claim/evidence links with scope and direction; authorized portable evidence packages with recipient-readable manifests; correction and affected-evidence review; source attribution and return-of-feedback.

Out of scope: a numerical analysis engine, fitting/statistics, figure rendering or image editing, manuscript authoring (LaTeX/Word remain native tools), journal submission, DOI/Crossref synchronization, public website deployment (RV-11, later), contribution/author-order tracking as a full system (RV-10, R2), literature/Zotero workflows (DS-08), automated publication, and any automatic scientific adjudication.

## 2. Reused kernel and notation

DS-07 is a boundary slice of the same typed kernel and logical record envelope used by DS-04 and DS-05, not a separate publication database. Dataset identity/revision itself remains DS-02.5/DS-03; this document defines only the minimum pins used by analysis, figures, manuscripts and packages.

| DS-07 contract | Kernel contract | Governing DS-02 source |
|---|---|---|
| Analysis attempt | Event/activity with exact input/output lineage | TEMPORAL_MODEL §2; DATA_SEMANTICS §5 |
| Dataset/selection pin | Dataset revision and frozen selection | DATA_SEMANTICS §§1, 5 |
| Derived output | Versioned analysis result / quantity | DATA_SEMANTICS §§3, 5 |
| Figure | Versioned artifact/representation linked to results | DATA_SEMANTICS §§1, 10 |
| Manuscript work/version | Entity with versioned manifestations | IDENTITY §2; VERSION_AUTHORITY §2 |
| Claim, evidence, assessment | Assertion and scoped evidence relation | ASSERTION_EVIDENCE §§1–5 |
| Evidence package | Authorized export package, distinct from backup | VERSION_AUTHORITY §6 |
| Correction/impact | Revision, supersession and review candidates | VERSION_AUTHORITY §§2–3; A4-05/08 |

Notation and requiredness follow `DS04_R1_MINIMUM_CONTRACT` §2: opaque `ID`, immutable `RevID`, logical/pinned `Ref`, `TimeExpr`, `Qty`, `SrcRef`, `TypeRef`, `DomainID`, `AttrMap`; **R** required at admission, **R?** slot present but may be explicit `unknown`, **C** conditional, **O** optional. Unknown is explicit, never fabricated.

Minimum kernel use in DS-07: every analysis/figure/manuscript/claim/package profile is `TypeRef`-versioned; scientific evidence uses pinned `Ref` endpoints; derived quantities use `Qty` with definition/unit/uncertainty or explicit unknown; analysis/figure/publication dates use `TimeExpr`; source attribution uses `SrcRef`; analysis input roles use `RoleBinding`-style qualifiers; every correction uses `Revision`; claims/evidence assessments use `Assertion`. Dataset membership, artifact identity and selection remain owned by DS-02.5/DS-03/DS-11; DS-07 only pins exact revisions. No separate physical tables are prescribed.

Dataset/selection alignment: `dataset_ref`/`artifact_refs`/`selection_ref` are DS-02.5/DS-03 references, never copies or redefinitions. A dataset revision pins membership and roles; a selection revision pins the exact window/mask; an artifact revision pins native bytes or an explicit unavailable reference. Evidence packages reuse the DS-03/DS-11 checkpoint/manifest/authority interface and are not a second preservation system.

Common envelope for every admitted DS-07 record: `record_id`, `revision_id`, `revision_of`, `kind`, `type`, `domain`, `source`, `recorded_at`, `actor`, `record_status`, `completeness`, `attributes` — same semantics as DS-04, including optional `field_provenance`, explicit unknowns and non-destructive revision. Domain lifecycle/status fields are separate. `kind` here is one of `analysis_attempt`, `analysis_input_binding`, `derived_value`, `figure`, `manuscript_work`, `manuscript_version`, `evidence_link`, `evidence_package`.

## 3. Minimum type contracts

### 3.1 Dataset and selection pins (usage profile, not redefinition)

DS-07 does not redefine datasets, artifacts or selections. When analysis or a figure depends on them, it pins:

| Field | Type | Req | Semantics |
|---|---|---|---|
| `dataset_ref` | Ref (pinned) | R | Exact dataset revision; logical refs are not sufficient for evidence. |
| `artifact_refs` | list<Ref> | O | Exact artifact revisions/members used, with roles when known. |
| `selection_ref` | Ref\|unknown | R? | Frozen selection revision; `unknown` for coarse/inexact lineage. |
| `roles` | list<enum> | R | signal, reference, dark/background, mask, calibration, auxiliary, metadata, log. |
| `availability` | enum | O | available, external_offline, missing, unverified; verified bytes vs reference only. |

Rules: identical bytes do not merge scientific identity; a live query is not a frozen selection; a raster/plot is not quantitative data; a missing member is explicit, not zero.

### 3.2 AnalysisAttempt

| Field | Type | Req | Semantics |
|---|---|---|---|
| `method` | TypeRef/str | R | Analysis method/procedure; versioned where defined. |
| `tool` | `{name: str, version: str\|unknown, code_ref?: str, environment?: AttrMap}` | R? | Tool/code/environment; unknown is valid and limits reproducibility claims. |
| `parameters` | list<Setting> | R? | Fit range, model, weights, thresholds etc.; unknown allowed. |
| `operator` | ActorRef\|unknown | R? | Who ran the analysis. |
| `occurrence_time` | TimeExpr | R? | When executed; may differ from data acquisition. |
| `status` | enum | R | started, completed, aborted, failed, unknown. A planned but unexecuted analysis is a plan, not an attempt. |
| `alternative_of` | Ref | O | Explicit alternative to another attempt; both retained. |
| `unknowns` | list<`{slot: str, reason: str}`> | O | Missing method details/dependencies; reproducibility limitation exposed. |

Actual inputs are recorded as separate `AnalysisInputBinding` records (§3.2.1) that carry `analysis_ref`; an attempt-side list of inputs is a derived navigation view, not a second authority.

#### 3.2.1 AnalysisInputBinding

A separate record of what an analysis actually consumed. It is not a DS-04 experiment actual-use binding and must not be stored as one.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `analysis_ref` | Ref (pinned) | R | Exact analysis attempt revision that consumed the input. |
| `role` | enum | R | `signal`, `reference`, `background`, `calibration`, `configuration`, `mask`, `auxiliary`, `metadata`. |
| `dataset_ref` | Ref (pinned)\|unknown | R? | Exact dataset revision; unknown only with reason. |
| `selection_ref` | Ref (pinned)\|unknown | O | Exact frozen selection revision used. |
| `artifact_refs` | list<Ref (pinned)> | O | Exact native artifact revisions/members used. |
| `configuration_ref` | Ref (pinned)\|unknown | O | Configuration revision the analysis assumed/used, not necessarily the experiment's actual use. |
| `calibration_refs` | list<Ref (pinned)> | O | Exact calibration revisions applied. |
| `applicability` | enum | R | `actual`, `reported`, `assumed`, `unknown`, interpreted for the analysis context only. |
| `evidence_ref` | Ref/SrcRef\|unknown | O | Evidence for the input/selection. |
| `unknowns` | list<`{slot: str, reason: str}`> | O | Missing selection/params/environment; no defaults. |

Rules: an analysis may consume a reprocessed configuration or a superseded calibration; the input binding records that with applicability and exact revisions. It does not claim the experiment actually used them. A change to the analysis input set creates a new analysis attempt or a new input binding revision with `revision_of`; prior analysis/figure/manuscript pins remain.

### 3.3 DerivedValue

A typed scientific value produced by an analysis, distinct from the attempt and from later interpretation.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `analysis_ref` | Ref | R | Producing attempt record/revision. |
| `quantity` | Qty | R | Definition, value/unit, uncertainty convention or explicit unknown. |
| `selection_ref` | Ref\|unknown | R? | Exact selection the value depends on. |
| `method_ref` | Ref/str | O | Fit/model/estimator and version. |
| `input_binding_refs` | list<Ref> | O | Analysis input bindings (configuration/calibration/selection/conditions) affecting comparability. |
| `epistemic_status` | enum | R | derived, fitted, estimated, simulated; never promoted to observed. |

### 3.4 Figure

A logical scientific figure with an immutable revision (the envelope `revision_id`; manuscripts pin it). A figure is evidence presentation, not raw data.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `title` | str | R | Human title. |
| `figure_kind` | enum | R | plot, micrograph, schematic, composite, other. |
| `panels` | list<Panel> | R | At least one panel; each pins its sources. |
| `caption` | str\|unknown | O | Caption text and its source; not proof of claim. |
| `artifacts` | list<`{ref: Ref, role: editable\|raster\|vector\|preview, availability}`> | R? | Native figure and/or representation; independent of datasets. |
| `figure_status` | enum | R | draft, selected, frozen, used_in_manuscript, superseded. |
| `frozen_at` | TimeExpr | C | Required when `figure_status` is frozen/used_in_manuscript. |

A material semantic/display change creates a new envelope revision of the same figure record; previous revisions stay pinned.

`Panel`: `{panel_id, sources: list<`{role: quantitative\|illustration\|composite, result_ref?: Ref, dataset_ref?: Ref, selection_ref?: Ref, representation_ref?: Ref}`>, display: {axes?: list<Axis>, transformations?: list<str>, notes?}}`. `Axis`: quantity definition/unit, scale, limits, orientation. Plot settings, smoothing, normalization and cropping are display transformations; material numerical changes require a new revision.

Rules: a panel with a quantitative claim pins an exact result/selection; a panel that is only a representation (screenshot, exported raster) records that limitation; one figure may reuse the same source in multiple manuscripts, but each manuscript pins the exact figure revision.

### 3.5 Manuscript work and version

`ManuscriptWork`: stable `record_id`, `title`, `work_kind` (article, preprint, thesis, report, other), optional external identifiers as scoped claims (DOI, arXiv, PubMed — verified per scheme), optional contributors, domain.

`ManuscriptVersion`:

| Field | Type | Req | Semantics |
|---|---|---|---|
| `work_ref` | Ref | R | The continuing work identity. |
| `version_label` | str | R | e.g. "submitted v1", "accepted manuscript". |
| `manuscript_status` | enum | R | draft, submitted, accepted, published, corrected, retracted, withdrawn, unknown. |
| `version_date` | TimeExpr | R? | Date associated with the version; publication date separate where known. |
| `venue` | str\|unknown | O | Journal/conference/publisher. |
| `uses_figures` | list<`{figure_ref: Ref, placement?: str}`> | O | When figures are used, each is pinned; no live figure links. |
| `asserts_claims` | list<Ref> | O | Pinned claim revisions used by the version. |
| `evidence_package_ref` | Ref\|unknown | O | Package shared/frozen with the version. |
| `source` | list<SrcRef> | R | Native manuscript file/version and capture provenance. |
| `supersedes` | Ref | O | Prior version corrected/replaced; published versions are never edited. |

Rules: publication status is not scientific truth; an accepted/published version is immutable as a record; a correction creates a new version with `corrects`/`supersedes`; retraction is a status/event, not deletion; external venue metadata may be unknown.

### 3.6 Claim and evidence link

Reuse `DS02_ASSERTION_EVIDENCE`; no parallel claim model. The DS-07 profile adds the manuscript-facing relation:

`EvidenceLink` fields: `claim_revision` (Ref, R), `evidence` (`{kind: observation|dataset|analysis_output|figure_panel|source_excerpt|prior_assertion, ref: Ref, panel_id?: str}`, R), `role` (R; `supports`, `opposes`, `consistent_non_discriminating`, `challenges`, `constrains`, `control`, `background`, `missing`, `inconclusive`, `not_applicable`), `scope_conditions` (R?; population/region/conditions/method), `rationale` (str, O), `assessor` (ActorRef, R), `assessed_at` (TimeExpr, R), `limitations` (O), `source` (R).

Rules: evidence direction is per claim and per scope; a citation is not endorsement; the same item may support one claim and be non-discriminating for another; evidence groups/argument structure may use existing assertion/collection contracts; no propagation of support to related claims; shared ancestry is not independent replication; assessment is versioned and attributed.

### 3.7 EvidencePackage

An authorized, portable, recipient-readable package. Its immutable revision is the envelope `revision_id`; a new share is a new package revision. Distinct from backup, cache and replica.

| Field | Type | Req | Semantics |
|---|---|---|---|
| `purpose` | str | R | Why the package exists (review, collaboration, submission). |
| `recipient_scope` | `{kind: person\|group\|external, ref: str\|ActorRef, authorization_ref: Ref}` | R | Who may receive it and the permission record. `public` sharing/release is RV-11 and out of R1 scope. |
| `manifest` | list<ManifestEntry> | R | Exact selected records/revisions with roles and inclusion mode. |
| `definitions` | list<TypeRef> | R | Type/quantity/schema definitions needed to interpret the content. |
| `reader_index` | Ref | R | Recipient-readable README/index: scope, versions, units, conditions, limitations, native software needs. |
| `format_version` | str | R | Package format version. |
| `limitations` | list<`{kind: missing\|unavailable\|not_authorized\|not_convertible\|unknown, description}`> | R? | Known gaps; an incomplete package must say so. |
| `package_status` | enum | R | draft, frozen, shared, superseded. |
| `created_at` / `frozen_at` | TimeExpr | R/C | Freeze before sharing. |

`ManifestEntry`: `{record_ref: Ref (pinned), role: data|figure|provenance|readme, inclusion: bytes|reference|representation, digest?: {algorithm, value}, availability}`. Type/quantity definitions travel in `definitions`, not as manifest members.

Rules: only permitted content; no hidden IDs, forbidden counts, restricted members or unauthorized derivations; references may be included only where allowed, and an unavailable dependency is stated without leaking it; freeze precedes share; the recipient must be able to interpret the selected evidence without PRIMS or see accurate limitations; returned feedback/revisions become new attributed sources, never overwrite the original; package generation is not publication.

## 4. Identity and revision semantics

- Analysis attempts are never reused: a rerun, a changed parameter or a corrected input creates a new attempt; alternative analyses from the same data coexist with explicit `alternative_of`.
- Analysis input bindings are separate from DS-04 experiment actual-use bindings. An analysis records what it consumed (including a reprocessed configuration or superseded calibration) with its own `applicability`; it does not claim the experiment actually used it. Input binding corrections use `revision_of`; prior analysis/figure/manuscript pins remain.
- Dataset/selection/artifact pins are exact revisions. A pinned unavailable target remains unavailable; a logical ref never substitutes the latest revision for historical evidence.
- Figure identity persists across revisions; the artifact bytes, editable source and representation are separate. A figure revision pins its panel sources; a manuscript version pins figure revisions.
- Manuscript work identity persists across versions; version status is a lifecycle, not truth. Published versions are immutable; corrections create new versions.
- Claim identity/revision follows DS-02.6; material scope/predicate changes create related claims rather than silent rewording. Evidence assessments are versioned and attributed.
- Evidence packages are immutable once shared; a corrected package is a new revision, and old recipients' copies are not recallable.
- Envelope `revision_of` corrects a record's own content; domain `supersedes` (where present) links a new domain version record to the prior version. They are not interchangeable. Status transitions (e.g. accepted to published) create a new metadata revision or dated status event of the same version record; they never rewrite content fields of a published version.
- Corrections (calibration, identity, reanalysis, source retraction) create scoped review candidates naming exact dependent refs; they do not auto-invalidate figures, claims or papers.

## 5. Relationship roles and constraints

| Relation | Endpoints | Cardinality | Required qualification | Constraint |
|---|---|---|---|---|
| `binding_of_analysis` | input binding → analysis attempt | many-to-one | role | Authoritative occurrence; attempt-side views are derived. |
| `analysis_input_binding` (derived) | analysis attempt → input binding | one-to-many | role | Derived inverse of `binding_of_analysis`; no independent write. |
| `input_uses_dataset` | input binding → dataset revision | many-to-one | exact pinned revision | No live/latest substitution. |
| `input_uses_selection` | input binding → selection revision | many-to-one | exact pinned revision | Frozen selection; no re-evaluation as evidence. |
| `input_uses_configuration` | input binding → configuration revision | many-to-one | applicability | Analysis context only; not experiment actual use. |
| `input_uses_calibration` | input binding → calibration record | many-to-one | applicability | Validity evaluated by DS-05; superseded calibration retained. |
| `analysis_used` (derived) | analysis → dataset/selection/calibration view | many-to-many | role, exact revision | Derived from input bindings; never independently writable. |
| `analysis_generated` | attempt → derived value/dataset/figure | one-to-many | role | Outputs explicit; failed attempt may have none. |
| `alternative_of` | attempt → attempt | many-to-many | reason/scope | Symmetric presentation only; no ranking as truth. |
| `figure_panel_uses` | figure revision → result/selection/representation | many-to-many | panel id, role | Quantitative panels pin selections; representations disclose limits. |
| `manuscript_uses_figure` | manuscript version → figure revision | many-to-many | placement | Pinned; no auto-upgrade to a later figure. |
| `manuscript_asserts` | manuscript version → claim revision | many-to-many | section/role | Exact wording/scope pinned; no silent relink. |
| `claim_supported_by` / `claim_opposed_by` | claim revision → evidence ref | many-to-many | scope, rationale, assessor | Per-claim, per-scope; no propagation or majority vote. |
| `package_contains` | package revision → record revision | one-to-many | role, inclusion mode, digest | Permission-checked; no hidden members. |
| `package_shared_with` | package revision → recipient | one-to-many | authorization ref, time | Sharing is explicit; not publication. |
| `feedback_from` | returned item → package/manuscript | many-to-many | recipient, time, attribution | New attributed source; never overwrite original. |
| `corrects` / `supersedes` | new record/revision → prior record/revision | one-to-many | reason | New revision/version; published record preserved. |
| `contributed_to` | actor → work | many-to-many | role, order? | R2/RV-10; not a rights claim. |
| `cites` | manuscript version → external work | many-to-many | locator | Citation ≠ support/endorsement; DS-08 later. |

Global rules: missing evidence is unknown, not negative; a claim may be retrievable without its full evidence package; permission checks apply at query/export, including counts and explanations; no automatic cross-domain linkage; relation corrections supersede with provenance. An analysis input binding is never a substitute for a DS-04 actual-use binding, and a DS-04 binding is never an analysis input.

## 6. Source, time, unit and authority requirements

Source: every record has an attributable source. Analysis provenance includes tool/code version and exact inputs where known; manual recipes are valid but must expose missing dependencies. Manuscript source records the native file/version. Returned feedback is attributed to the recipient and time; it does not silently replace local content.

Time: analysis occurrence time, figure revision/freeze time, manuscript version/publication/correction dates and assessment time are distinct. Date-only or unknown publication metadata is explicit; no invented timestamps. As-of queries expose record/admission cutoff separately from event time. Analysis input bindings carry exact dataset/selection/config/calibration revisions; an input binding may use a reprocessed configuration or superseded calibration, with applicability and correction history explicit.

Units and quantities: figure axes, derived values and package content carry quantity definitions and units or explicit unknown. Plot scale, normalization, smoothing and crop are display transformations. Raster figures are representations with limited quantitative recovery, not numeric data. Missing operator/timezone/uncertainty kind/coverage/precision/status remains `unknown`; field-level provenance/derivation/certainty follows DS-02 and is never inferred from display appearance.

Authority: figures, manuscripts and claims inherit project/domain restrictions. Sharing a package requires explicit recipient/purpose authorization and a permission record; the package contains only permitted members. Published status does not permit redistribution, and an authorized package is not an automatic public disclosure. Cross-domain evidence, hidden dependencies and counts must not leak. Real manuscripts and unpublished findings are private; this document contains only synthetic examples.

Epistemic separation: measured/derived/estimated/simulated values, figure display, claim wording, evidence assessment, manuscript status and publication status are independent axes. Admission of a claim is not acceptance of its truth; a published paper's claim may remain contested.

## 7. Representative synthetic examples

Example A — alternative analyses, figure and manuscript:

1. Dataset revision `ds_syn_900-r2` has two frozen selections `sel_syn_11-r1` and `sel_syn_12-r1`.
2. Analysis input bindings `aib_syn_01-r1` and `aib_syn_02-r1` record the exact dataset/selection/configuration/calibration each analysis consumed. They are separate from the DS-04 experiment actual-use binding; analysis 1 may use a reprocessed configuration with `applicability: assumed`.
3. Alternative analyses `ana_syn_01` (fit range A) and `ana_syn_02` (fit range B) use the same selection with different parameters; both are `completed`, both produce derived values; `ana_syn_02.alternative_of = ana_syn_01`.
4. Figure `fig_syn_10-r1` has panel P1 using `ana_syn_01`'s derived value and a second panel P2 showing the alternative fit as a representation. `figure_status: frozen`.
5. Manuscript work `ms_syn_01` version v1 (submitted) pins `fig_syn_10-r1` and claim revision `clm_syn_5-r3`; an evidence link records `supports` under a stated condition, plus a competing evidence item with role `challenges`.
6. A later calibration correction affects `ds_syn_900`. Review candidates name `aib_syn_01-r1`, `ana_syn_01`, `ana_syn_02`, `fig_syn_10-r1` and `ms_syn_01-v1`. Nothing is invalidated automatically; the researcher may create `fig_syn_10-r2` and manuscript `v2`, while the submitted v1 stays pinned.

Minimal logical analysis-input form (not a V1 wire encoding; DS-10 owns the shared wire):

```json
{"record_id": "aib_syn_01", "revision_id": "aib_syn_01-r1", "kind": "analysis_input_binding",
 "type": {"id": "prims.analysis_input_binding@1", "version": 1}, "domain": "synthetic-pilot",
 "analysis_ref": {"mode": "pinned", "id": "ana_syn_01", "revision": "ana_syn_01-r1"},
 "role": "signal",
 "dataset_ref": {"mode": "pinned", "id": "ds_syn_900", "revision": "ds_syn_900-r2"},
 "selection_ref": {"mode": "pinned", "id": "sel_syn_11", "revision": "sel_syn_11-r1"},
 "configuration_ref": {"mode": "pinned", "id": "cfg_syn_700", "revision": "cfg_syn_700-r2"},
 "calibration_refs": [{"mode": "pinned", "id": "cal_syn_401", "revision": "cal_syn_401-r1"}],
 "applicability": "assumed",
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-02-02T09:00:00+09:00"}],
 "recorded_at": "2026-02-02T09:00:00+09:00", "record_status": "admitted"}
```

Example B — authorized portable package without PRIMS:

The owner freezes package `pkg_syn_20-r1` for a collaborator: manifest includes dataset revision `ds_syn_900-r2` (selected members), frozen selection definitions, figure `fig_syn_10-r1` with editable source and a PDF representation, the claim/evidence summary, type/quantity definitions, a README with units/conditions/known limitations, and an explicit note that one external calibration certificate is unavailable. The recipient reads the CSV/PDF/README and understands the limitation. Returned annotated figure `fig_syn_10-r1_feedback` becomes a new source record attributed to the recipient; the original package and figure are untouched.

Minimal logical package form (not a V1 wire encoding; DS-10 owns the shared wire):

```json
{"record_id": "pkg_syn_20", "revision_id": "pkg_syn_20-r1", "kind": "evidence_package",
 "type": {"id": "prims.evidence_package@1", "version": 1}, "domain": "synthetic-pilot",
 "purpose": "collaborator review of a synthetic figure", "package_status": "frozen",
 "recipient_scope": {"kind": "person", "ref": "synthetic-collaborator-1", "authorization_ref": {"mode": "pinned", "id": "auth_syn_7", "revision": "auth_syn_7-r1"}},
 "manifest": [
   {"record_ref": {"mode": "pinned", "id": "ds_syn_900", "revision": "ds_syn_900-r2"}, "role": "data", "inclusion": "reference"},
   {"record_ref": {"mode": "pinned", "id": "fig_syn_10", "revision": "fig_syn_10-r1"}, "role": "figure", "inclusion": "bytes", "digest": {"algorithm": "sha256", "value": "synthetic-digest"}}],
 "definitions": [{"id": "prims.quantity.power@1", "version": 1}],
 "reader_index": {"mode": "pinned", "id": "doc_syn_readme", "revision": "doc_syn_readme-r1"},
 "limitations": [{"kind": "unavailable", "description": "external calibration certificate not included"}],
 "format_version": "prims.package/1",
 "source": [{"kind": "manual_entry", "actor": "owner", "captured_at": "2026-02-01T10:00:00+09:00"}],
 "recorded_at": "2026-02-01T10:00:00+09:00", "record_status": "admitted"}
```

Example C — scope-sensitive evidence: claim `clm_syn_9-r1` ("treatment X increases response in region R under condition C") is supported only by evidence scoped to region R. A second observation outside R neither supports nor refutes it; an evidence link with role `not_applicable` records that, rather than treating it as opposition or adding it to a count.

## 8. Positive and negative acceptance cases

| ID | Case | Expected outcome |
|---|---|---|
| D7-P01 | Two alternative analyses from one dataset | Both attempts and outputs retained; no overwrite or automatic preference. |
| D7-P02 | Figure pins analysis output and selection | Panel source exact; plot settings/transforms recorded. |
| D7-P03 | Manuscript version uses frozen figure | Manuscript pins figure revision; later figure revision does not relink it. |
| D7-P04 | Published version exists | Record immutable; status retained; correction creates a new version. |
| D7-P05 | Calibration correction after publication | Review candidates name dependents; published record unchanged. |
| D7-P06 | Authorized package to recipient without PRIMS | Manifest/README/definitions/limitations permit interpretation; no PRIMS required. |
| D7-P07 | Package excludes an unavailable dependency | Limitation explicit; no hidden ID/count leak; package marked incomplete. |
| D7-P08 | Recipient returns annotations | New attributed feedback source; original package/figure untouched. |
| D7-P09 | Same evidence assessed for two claims | Separate evidence links with separate roles/scope. |
| D7-P10 | Retracted external work | Status/review recorded; prior local claim/evidence history retained. |
| D7-P11 | Claim wording narrowed | New claim revision with scope; old wording/use pinned. |
| D7-P12 | Raster-only historical figure | Representation recorded with quantitative limitation; no invented raw data. |
| D7-P13 | Analysis uses a reprocessed configuration distinct from experiment actual use | Analysis input binding records the config with applicability; DS-04 binding remains unchanged. |
| D7-P14 | Figure/manuscript chain pins exact selection and revisions | Later dataset/figure revision does not relink historical manuscript. |
| D7-N01 | Manuscript auto-relinked to latest figure | Reject; pinned revision required. |
| D7-N02 | Reanalysis overwrites prior analysis | Reject; new attempt with `alternative_of`/derivation. |
| D7-N03 | Plot/thumbnail treated as numeric dataset | Reject as quantitative source; representation-only record. |
| D7-N04 | Package includes an unapproved restricted member | Deny package; no hidden ID or partial leak. |
| D7-N05 | Citation treated as evidence support | Reject automatic support; explicit assessment required. |
| D7-N06 | Correction overwrites the published manuscript version | Reject; new version with `corrects`. |
| D7-N07 | Returned feedback replaces the shared original | Reject; feedback is a new attributed source. |
| D7-N08 | Support propagates to every related claim | Reject; per-claim/per-scope assessment. |
| D7-N09 | Package claims completeness while a dependency is missing | Reject; `limitations` required. |
| D7-N10 | Publication status treated as scientific truth | Reject; axes independent. |
| D7-N11 | Cross-domain evidence leaks through package/search/explanation | Deny without count/ID leak. |
| D7-N12 | Automatic publication or website update | Out of scope; separate authorized action (RV-11). |
| D7-N13 | Analysis input binding reuses a DS-04 actual-use binding as its input | Reject; analysis context is separate and must state applicability. |
| D7-N14 | Evidence package treated as backup/restore | Reject; package is not a backup; backup/restore contract remains DS-11. |

## 9. Service-interface and requirement mapping

| Contract need | Common R1 service surface (planning names) |
|---|---|
| Analysis/result/figure/manuscript capture | Domain service commands over the common admission transaction: `record_analysis_input_binding`, `record_analysis_attempt`, `record_derived_value`, `register_figure`, `freeze_figure`, `register_manuscript_version`, `link_claim_evidence` |
| Source/proposal path | `capture_source`, `list_candidates`, `build_context`/`request_proposal`, `validate_proposal`, `admit_proposal` |
| Native manuscript/figure files | `preview_intake`/`commit_intake`, `locate`/`open`/`checkpoint`; native tools remain authoritative |
| Query | `query` by dataset/analysis/figure/manuscript/claim/evidence with pinned history and coverage |
| Correction | `revise` with expected base; supersession and scoped review candidates |
| Portable evidence | `export` with a permission-checked manifest, definitions and reader index; verification of content and limitations |
| Recovery/backup | DS-11 `backup`/`inspect_restore`; package is not a backup and backup is not a publication package |

| Requirement / clause | Contribution |
|---|---|
| REQ-PUB-001 (paper components) | Analysis/figure/manuscript/claim/evidence identities, pinned versions and authorized portable evidence. |
| REQ-PUB-002 (collaboration and outcomes) | Minimal contribution/status fields now; RV-10 contribution and RV-11 website remain later increments. |
| REQ-CORE-005 (extensible types) | Versioned figure/manuscript/evidence types without a separate publication database. |
| A2-02/08 | Retrieval reaches exact sources/versions; recipient-readable authorized package with limitations; feedback does not overwrite. |
| A2-10/11 | Questions/decisions and outcomes tracked separately; A2-11 is the §8 increment-ledger locator (not a separate clause); RV-10/RV-11 deferred increments. |
| A3-01/06 | Minimal typed core; selective authorized checkpoints; reuse common services, no separate export engine. |
| A4-05/08/09 | Fixed evidence versions, scoped impact review, scientific interpretability of packages, local correction of wrong links. |

## 10. Deferred functionality

Mandatory R1 semantics in this contract: analysis input bindings, derived values with quantity/time/unknown, frozen figure revisions with panel sources, manuscript version pins, claim/evidence links, and authorized portable evidence packages. Optional specialist features: public website/contributions, manuscript authoring/submission, DOI/Crossref synchronization, figure rendering/plot digitization, automated evidence extraction, collaborative editing and package encryption/DRM.

Contribution/author-order and public-profile tracking (RV-10, R2); public website draft/preview/publish (RV-11, R3, separately authorized); manuscript authoring, reference managers and journal submission; DOI/Crossref/PubMed synchronization; figure rendering, image editing and plot digitization; automated claim/evidence extraction beyond RV-04; literature/Zotero workflows (DS-08); collaborative editing; automated impact propagation; package encryption/DRM; public release automation.

## 11. Design risks and unresolved decisions

| Risk | Mitigation in this contract |
|---|---|
| Published papers get silently rewritten by "latest" data | Pinned figure/claim revisions; published versions immutable; corrections are new versions. |
| Evidence counts/paths substitute for scientific judgment | Per-claim/per-scope assessment; no confidence from citation count or graph paths. |
| Package export becomes an unauthorized disclosure channel | Recipient/purpose authorization, permission-checked manifest, explicit limitations, no hidden IDs. |
| Figure is mistaken for numerical evidence | Panels distinguish quantitative sources from representations; plot transforms recorded. |
| Alternative analyses collapse into one preferred result | Explicit `alternative_of` and retained outputs; no forced ranking. |
| Correction scope sprawls into blanket invalidation | Scoped review candidates name exact dependents; unrelated evidence remains valid. |
| R1 drifts into a publication system | Manuscript authoring/submission/website explicitly deferred; native tools authoritative. |
| Analysis context is confused with experiment actual use | Separate `AnalysisInputBinding`; no reuse of DS-04 binding; applicability explicit. |

Unresolved: figure/panel granularity and whether figures are first-class or figures-by-reference; manuscript version model versus venue-specific versions (preprint/accepted/published); package serialization, digest coverage and reader-index format; evidence-assessment vocabulary and group/argument representation; contributor/author rights and order (RV-10); publisher metadata and external identifier verification; permissions/retention for packages after sharing; linkage to DS-08 literature; how much figure provenance is R1-required. Routed to DS-12, DS-11, DS-08 and later increments.

Provisional cross-lane assumptions (not integrated; for coordinator conflict check): (a) dataset/artifact/selection and native-file identity come from DS-02.5 and the candidate DS-03/DS-11 projection; this document references, but does not redefine, them; (b) evidence-package manifests depend on DS-03 preservation/checkpoint and DS-11 authority/export boundaries, both in review; (c) DS-04 owns actual-use `ConfigurationUseBinding`; DS-05 owns configuration/calibration definitions/versions/validity; DS-07 uses separate `AnalysisInputBinding` records for analysis context; (d) narrow genuine RV-04 is required for R1, subject to reviewed integration; individual inputs may use offline/manual fallback; actual authorized AI, independent backup, supported recovery/promotion, open export, upgrade and installation remain complete-R1 obligations even outside Domain; (e) DS-08 owns literature/Zotero citation identity — `cites` here is a placeholder link only; (f) identity, time/unit serialization and package format remain DS-12 decisions, so fields are logical, not encodings; (g) revised projection `35355a2` (`b7a1b4b7…`) is integrated in this candidate; the historical baseline remains evidence, so dependencies on the revised text are no longer provisional; the historical baseline `379c2c33…` remains evidence; (h) A2-11 is the `RESEARCH_WORKFLOW_ACCEPTANCE.md` §8 ledger locator, not a standalone clause.

## 12. Trace

Sources read at baseline `3cf7b9ff9e0607f3b931bda4646af8ddbd37c388` and matched to the DS-07 context packet fingerprints: `DS02_CORE_MODEL` `6487f29f…`, `DS02_IDENTITY` `8b9e93f7…`, `DS02_TEMPORAL_MODEL` `88cea7d2…`, `DS02_RELATION_MODEL` `3601af10…`, `DS02_DATA_SEMANTICS` `87dc885e…`, `DS02_ASSERTION_EVIDENCE` `b42fcdff…`, `DS02_CAPTURE_ADMISSION` `fa1bb142…`, `DS02_VERSION_AUTHORITY` `7d12868f…`, `IMPLEMENTATION_CORE_CONTRACT` `cd392a1a…`, `RESEARCH_WORKFLOW_ACCEPTANCE` `6eb05ab9…`, `ENGINEERING_IMPLEMENTATION_CONTRACT` `6f057c63…`, `RESILIENCE_IMPLEMENTATION_CONTRACT` `bc5a8e45…`, `DS03_DS11_R1_IMPLEMENTATION_PROJECTION` `379c2c33…`, plus `PROJECT_SCOPE`, `CORE_CONTRACT_AMENDMENTS`, `DS02_INTEGRATED_REVIEW`, `DS02_ACCEPTANCE_BASELINE` and `SCIENTIFIC_WORKFLOW_STRESS_TEST`. Supplementary candidate read only: revised projection at `35355a2` (`b7a1b4b7…`), `DS03_DS11_I12_COMPATIBILITY.md` (`f8e5cf30…`), and Intelligence input `aca75b06` (`DS09_R1_MINIMUM_CONTRACT.md`, `DS10_R1_MINIMUM_CONTRACT.md`); not merged, not rebased. C-F02 affects DS-07 only for field-level provenance/unknown defaults and logical-json labelling; no analysis-input or evidence-chain semantics changed. Task acceptance IDs: A2-02/08/10/11, A3-01/06, A4-05/08/09. Scenario routes: M04/M06, S05/S06/S08/S10, E07/E08/E17/E21/E23/E24, Q39/Q45, V05, L13/L24/L29–L31. No production code, shared schema, registry edit, provider call, real data or executable test occurred.
