# DS-12 physical store contract — R1 candidate (DS-12-P01, revised DS-12-P02)

Status: **candidate planning contract. Not accepted, not implemented, not a frozen schema, not executable as a whole.** It realizes the accepted logical contracts at `9538dd03c712c257542000ca0a70e083682a7138` on the stack in `DS12_TECHNOLOGY_DECISION.md` (SQLite, STRICT tables, foreign keys on). The one proposed logical change it consumes is the DS-10 §5.6 `base` encoding amendment (PIN-01, DS-12-P02, not accepted; §9). It changes no accepted specialist contract. Choices left to DS-12 are marked **[D-nn]**; items needing an owner confirmation are **[PIN-nn]** (§19). Bounded in-memory SQLite probes of the DS-12-P02 corrections are recorded in `DS12_R1_ENGINEERING_PLAN.md` §13; they exercise specific mechanisms only. Exploration DDL in `experiments/ds12/` is evidence, not this contract; exploration stores are not migrated.

Single owner: WP01 owns this physical schema, its migrations and the shared service interfaces (`development/R1_IMPLEMENTATION_PACKAGES.md`). Other packages request changes; they never write DDL.

## 1. Design rules

1. **One typed hybrid relational kernel** (ADR-0006; SCIENTIFIC_STORAGE_ALTERNATIVES option E): stable record identity + immutable revisions + catalog-validated attributes + typed qualified relations + source capture/admission + dataset/artifact/file evidence + derived indexes. DS-04/05/07 kinds are rows of the common kernel, not tables per noun.
2. **Typed columns** for identity, domain, kind/type/version, revision chain, status, actor, timestamps of record, operation scope, digests and every reference. **Catalog-validated JSON** only for domain attributes and relation qualifiers whose shape the versioned catalog declares; every JSON column has `CHECK (json_valid(col))` and is validated by the WP01 catalog validator before insert.
3. **References are rows, never JSON.** Record-to-record references are `relation_revision` rows; actor references are `actor_slot` rows (§6.3); file and source references are typed FK columns. Attributes hold only scalar, text, enum, `Qty`, `TimeExpr` and `Unknown` values, and the validator rejects an attribute that repeats a reference held as a row.
4. **Domain consistency by composite keys.** Every domain-scoped parent exposes `UNIQUE(domain_id, <id>[, revision])`; children reference it with a composite FK that includes `domain_id`, so a cross-domain reference cannot be inserted (§4.3). R1 has no cross-domain relation.
5. **Immutability by trigger.** *Immutable* rows abort on `UPDATE`/`DELETE`. *Lifecycle-mutable* rows permit `UPDATE` only of named status/pointer columns, through transition triggers. R1 has no delete path for authoritative rows.
6. **Explicit unknowns.** A required-but-unknown value is `Unknown {unknown:true, reason}` in attributes, or a `NULL` column paired with a non-null `*_unknown_reason` under a `CHECK` that exactly one is present. Missing ≠ unknown ≠ not applicable ≠ zero.
7. **No forbidden mechanisms:** no EAV, graph store, event-sourcing log, workflow or policy engine, schema DSL, model-generated SQL or table per scientific noun. Specialized tables exist only for a stated integrity rule.
8. **Every authoritative row** carries `created_seq` → `commit_log(seq)`; execution rows of the AI/admission path also carry `store_instance_id` and `lineage_id`.
9. **Identifiers:** opaque prefixed random 128-bit text [D-01]; never derived from name, path, time or hash.
10. **Text** is stored exactly as received; normalized forms exist only in derived search columns.
11. **Canonical bytes and digests:** `prims.canonical/python-sorted-json/1` and DS-10 §3.2 domain-separated digests, exactly. Wire digests are never recomputed over physical rows with extra fields; physical-only integrity digests use the separate domain prefix `prims.store.` and never appear in DS-09/10 bindings.
12. **Wire values verbatim.** Wherever a DS-09/10 value is stored (operation kind, evidence basis, certainty, epistemic status, evidence status, target kind, outcome codes), the column uses the exact wire string and a `CHECK` over the wire enumeration; any physical-only value is listed in §6.4 with a tested mapping.

## 2. State classes

| Class | Meaning | Examples | Recovery rule |
|---|---|---|---|
| **Authoritative** | Only source of a fact; in backup; never rebuilt | `source_capture`, `record_revision`, `relation_revision`, `field_evidence`, `operation`, `receipt`, `approval`, `approval_ack`, `group_admission`, `effect_intent`, file evidence, store identity, lineage | Restored and verified, never regenerated |
| **Authoritative pointer** | Maintained in the same transaction as the rows it summarizes; verifiable from them | `record.current_revision`, `relation.current_revision`, `proposal.current_revision`, `domain.current_policy_revision`, `store_meta.current_lineage_id` | Recomputed on open-verify and restore; mismatch → integrity incident |
| **Derived in-transaction** | Integrity index rebuilt from authoritative rows, written in the same transaction so constraints can be checked | `exclusive_interval`, `record_time_index`, `catalog_object_type`/`catalog_relation_type` membership | Rebuildable; rebuild must equal stored rows before writes resume |
| **Derived asynchronous** | Projections with markers and coverage; never roll back authoritative writes | per-domain FTS, `projection_state`, `backup_catalog` | Dropped and rebuilt; queries report coverage |
| **Transient** | Never persisted as fact | unsaved draft text, candidate ranking, preview before confirmation, UI selection, open handles | Lost on exit; never called saved |

Outside the database: store **descriptor** and **setup intent** in the store root; managed bytes under the store's managed directory; backup generations at the destination; the **recovery kit** with the independent restore authority record (§14.1); provider secrets in the per-user protected location (never in the store).

## 3. Store identity, lineage and writer designation (SC-C05)

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `store_meta` | PK `singleton=1`; FK `current_lineage_id` → `lineage` | `store_id`, `store_instance_id`, `store_role` ∈ {`primary`,`restore_inspection`,`recovery_candidate`,`retired`,`recovery_isolated`}, `schema_version`, `canonical_profile`, `digest_profile`, `dev_profile` 0/1, `created_utc` | role transitions only by §3.2 procedures | Authoritative; role/lineage pointer lifecycle-mutable |
| `lineage` | PK `lineage_id`; FK `parent_lineage_id` → `lineage` (nullable) | `store_id`, `store_instance_id`, `writer_generation` (advisory), `origin_kind` ∈ {`genesis`,`handoff`,`disaster_replacement`,`restore_inspection`,`recovery_candidate`,`promotion`,`migration`,`rollback`}, `origin_operation_pk`, `parent_cutoff_seq`, `parent_snapshot_digest`, `ancestry_unknown_reason`, `created_utc` | genesis ⇔ no parent; otherwise parent or explicit unknown ancestry | Authoritative, immutable |
| `writer_designation` | PK `lineage_id` → `lineage` | `designation_state` ∈ {`staging`,`ready`,`active`,`quiescing`,`retired`,`recovery_isolated`,`blocked`}, `state_seq` | transitions: staging→ready→active→quiescing→retired; staging/ready/active/quiescing→recovery_isolated or blocked; blocked→ready only by repair; **retired and recovery_isolated are terminal** (trigger) | Authoritative, lifecycle-mutable |
| `lineage_retirement` | PK `lineage_id` → `lineage` | `cutoff_seq`, `cutoff_snapshot_digest` (semantic fingerprint at cutoff), `retirement_operation_pk`, `successor_lineage_id` (nullable until known), `verified_utc` | inserted in the transaction that sets `retired`; a `retired` designation without this row is an integrity incident | Authoritative, immutable (except setting `successor_lineage_id` once) |
| `commit_log` | PK `seq` AUTOINCREMENT; FK `lineage_id` | `txn_kind`, `operation_pk`, `actor_id`, `policy_revision`, `committed_utc` | monotonic within lineage | Authoritative, immutable |

### 3.1 Rules

- StoreID = logical continuity; StoreInstanceID = this copy; a lineage is created per distinct succession/recovery operation and reused on retry of the same operation; `writer_generation` is advisory only (DS11_LOCAL_STORE_WRITER §2).
- **Open check:** descriptor identity = `store_meta`; current lineage designation `active`; schema supported; OS exclusion on the canonical store path acquired before any write. Mismatch → read-only or hold; never auto-repair.
- **Writer admission:** every mutating transaction runs `BEGIN IMMEDIATE`, then compares `store_meta` instance/lineage and designation to the identity the process opened; otherwise abort.
- **No reactivation.** A retired or isolated lineage is never made writable by changing a status column (terminal-state trigger, probe WD-1). Resuming work always means a **new successor lineage** with its own operation and verification.

### 3.2 Succession procedures (each step is a durable, receipted operation)

| Procedure | Steps |
|---|---|
| **Handoff** (DS11 LSW §4) | (1) persist handoff `effect_intent`; (2) quiesce: `active→quiescing`; (3) verify cutoff: record `cutoff_seq` and semantic fingerprint; (4) retire: `retired` + `lineage_retirement` in one transaction; (5) on the target copy verify the fingerprint equals the cutoff fingerprint; (6) activate: new instance, `handoff` lineage with `parent_cutoff_seq`, designation `active`, `store_role='primary'`; (7) record `successor_lineage_id` on the old store if reachable. Interrupted before (4): the old writer resumes only after proving the target was not activated. Interrupted after (4) and before (6): no writer until reconciled. |
| **Migration activation** | (1) verified independent backup; (2) quiesce and retire the pre-migration lineage at a verified cutoff (handoff 2–4); (3) migrate a staged copy (§13); (4) verify semantic fingerprint and export round trip; (5) activate the migrated copy as a `migration` lineage whose parent cutoff is (2). The pre-migration store stays retired and read-only; it is never reopened for writing. |
| **Rollback** | Only by an explicit owner-authorized operation: (1) quiesce and retire the current (migrated) lineage at a verified cutoff; (2) if **no commit exists after the migration activation cutoff**, create a new `rollback` lineage on a fresh copy of the retained pre-migration store (new instance, parent = pre-migration cutoff) and activate it; (3) if **newer work exists**, do not roll back: preserve both retired stores unchanged, report the newer commits and require a separate reconciliation/recovery plan (no automatic reverse migration, no merge). |
| **Restore inspection → recovery candidate** | An inspection store (§14.2) is never made writable. With current independent restore authority (§14.1) and an explicit owner operation, a **new copy** is made from the verified inspection store or a re-verified backup generation into a new non-existing target: new instance, `recovery_candidate` lineage (parent = backup cutoff), designation `staging`, `store_role='recovery_candidate'`, approvals still suspended. It is validated (identity, semantic fingerprint, pending effects, newer-work assessment) and is eligible for promotion only through §14.3. |
| **Disaster replacement / promotion** | §14.3. |

## 4. Domain authorization and domain consistency (SC-C03)

### 4.1 Tables

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `actor` | PK `actor_id` | `actor_kind` ∈ {`person`,`software`,`external_unspecified`}, `display_label`, `created_seq` | label not unique; changes via `actor_alias` | Authoritative, immutable |
| `domain` | PK `domain_id`; `UNIQUE(label)`, `UNIQUE(domain_ordinal)`; **composite FK (`domain_id`,`current_policy_revision`) → `domain_policy(domain_id, policy_revision)` DEFERRABLE INITIALLY DEFERRED** | `label`, `domain_ordinal`, `domain_status` ∈ {`active`,`restricted`,`retired`}, `current_policy_revision`, `created_seq` | pointer may only advance to the newest policy revision (trigger) | Authoritative; status/pointer lifecycle-mutable |
| `domain_policy` | PK (`domain_id`,`policy_revision`); FK `domain_id` → `domain` | `authority_source` ∈ {`owner_local`,`external_reference`}, `external_reference` (no secrets), `offline_rule` ∈ {`durable_local`,`bounded_offline`,`online_dependent`}, `valid_from_utc`, `valid_to_utc` (nullable = no stated expiry), `created_seq` | revision = previous + 1 | Authoritative, immutable |
| `grant_` | PK `grant_id`; FK (`domain_id`,`policy_revision`) → `domain_policy`; FK `grantee_actor_id` → `actor`; FK (`route_id`,`route_revision`) → `route` (nullable) | `capability` ∈ {`capture`,`read`,`search`,`propose`,`review`,`admit`,`correct`,`manage_files`,`backup`,`restore`,`export`,`ai_egress`,`setup_repair`}, `grant_status` ∈ {`active`,`revoked`,`superseded`}, `valid_to_utc`, `created_seq`, `status_seq` | one active grant per (domain, grantee, capability, route); `ai_egress` requires a route | Authoritative, status lifecycle-mutable |

**Creation order (T-GEN and domain creation):** insert `domain` with `current_policy_revision=1` (FK deferred), insert `domain_policy(domain_id, 1)`, insert grants; the deferred FK is checked at `COMMIT`, so a domain without its current policy cannot commit (probe DP-1).

### 4.2 Enforcement

- One function, `authorize(actor, domain, capability, target, purpose/route)`, called **inside the transaction** of the write it guards and before any query computes matches, counts or snippets. It reads only `domain`, `domain_policy`, `grant_`, `route_status` and `store_meta`. It is a fixed table lookup, not a policy engine.
- Unknown and unauthorized are indistinguishable outward (`AUTH_NOT_FOUND_OR_DENIED`, `GROUP_REF_UNAVAILABLE`).
- `review` and `admit` are separate capabilities even when one owner holds both; admission rechecks admitter `admit`, approver's current `review` and approval status (§9).
- `ai_egress` is per route revision and is recomputed at dispatch (§8.3). Restore authority never comes from grants inside a restored copy (§14.1).
- Trust-model limit (unchanged): actors are asserted within one OS account; the store file is not access-controlled against that account; no in-app security boundary is claimed (DS-10 §1, DS-09 §7.4). DEV-flagged stores refuse paths registered for real use and vice versa [D-02].

### 4.3 Domain-consistent keys

| Parent | Exposed key | Children referencing it with `domain_id` included |
|---|---|---|
| `record` | `UNIQUE(domain_id, record_id)` | `record_revision`, `relation_revision` subject/object, `identifier_claim`, `record_alias` |
| `record_revision` | `UNIQUE(domain_id, record_id, revision)` | pinned relation endpoints, `request_candidate`, `field_evidence` (record targets), `actor_slot`, `operation_anchor`, `exclusive_interval`, `dataset_member` |
| `relation_revision` | `UNIQUE(domain_id, relation_id, revision)` | `field_evidence` and `operation_anchor` (relation targets) |
| `source_capture` | `UNIQUE(domain_id, source_id, revision)` | `proposal_request`, `field_evidence`, `operation_anchor`, `interval_transition`, `approval` |
| `proposal_request` | `UNIQUE(domain_id, request_id)` | `request_candidate`, `proposal` |
| `proposal_group` | `UNIQUE(domain_id, group_id)` | `approval`, `group_admission` |
| `approval` | `UNIQUE(domain_id, approval_id)` | `approval_pin`, `approval_ack`, `group_admission` |

Child `domain_id` columns are `NOT NULL`. Probe DC-1 shows a cross-domain relation endpoint and a cross-domain evidence source rejected by FK. Candidate pins inherit domain consistency through `request_candidate` (§9).

## 5. Catalog, records and immutable revisions (SC-C03)

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `type_def` | PK (`type_key`,`type_version`) | `kind` (§5.1), `field_schema` JSON, `relation_profile` JSON, `created_seq` | reusable across catalog versions | Authoritative, immutable |
| `relation_type_def` | PK (`rel_type`,`rel_version`) | `subject_kinds`, `object_kinds`, `allowed_ref_modes`, `qualifier_schema` JSON, `conflict_family`, `acyclic` | reusable | Authoritative, immutable |
| `catalog_version` | PK `catalog_version` | `catalog_canonical` (exact catalog JSON as disclosed), `catalog_digest` (`prims.catalog/1`), `status` ∈ {`active`,`superseded`}, `created_seq` | digest recomputable | Authoritative; status mutable |
| `catalog_object_type` | PK (`catalog_version`,`type_key`); `UNIQUE(catalog_version,type_key,type_version)`; FK (`type_key`,`type_version`) → `type_def` | — | membership independent of definitions; derived from `catalog_canonical` at catalog creation and verified equal | Derived in-transaction |
| `catalog_relation_type` | PK (`catalog_version`,`rel_type`); `UNIQUE(catalog_version,rel_type,rel_version)`; FK → `relation_type_def` | — | as above | Derived in-transaction |
| `record` | PK `record_id`; `UNIQUE(domain_id,record_id)`; FK `domain_id`; **FK (`record_id`,`current_revision`) → `record_revision(record_id,revision)` DEFERRABLE INITIALLY DEFERRED** | `kind`, `type_key`, `current_revision`, `created_seq` | pointer trigger: an update must move to old + 1 | Identity + pointer |
| `record_revision` | PK (`record_id`,`revision`); `UNIQUE(domain_id,record_id,revision)`; `UNIQUE(revision_id)`; FK (`domain_id`,`record_id`) → `record`; **FK (`validated_catalog_version`,`type_key`,`type_version`) → `catalog_object_type`** | `revision_id`, `type_version`, `validated_catalog_version`, `label`, `attributes` JSON, `revision_kind` ∈ {`initial`,`correction`,`status_change`}, `record_status` ∈ {`admitted`,`superseded`,`withdrawn`}, `base_revision`, `reason`, `actor_id` → `actor` or `actor_unknown_reason`, `origin` ∈ {`manual`,`admission`,`import`,`migration`}, `operation_pk` → `operation`, `recorded_utc`, `created_seq` | `revision=1 ⇔ base_revision IS NULL`; otherwise `revision = base_revision + 1` | Authoritative, immutable |
| `record_alias` | PK `alias_id`; FK (`domain_id`,`record_id`) | `alias_text`, `alias_norm` (derived), `alias_status`, `created_seq` | not unique | Authoritative |
| `identifier_claim` | PK `claim_id`; FK (`domain_id`,`record_id`) | `scheme`, `issuer_namespace`, `scope`, `original_value`, `normalized_value`, `verification_status` ∈ {`unverified`,`verified`,`rejected`}, `claim_status` ∈ {`active`,`superseded`}, `evidence_id` (nullable for manual), `operation_pk`, `created_seq` | partial `UNIQUE(scheme, issuer_namespace, scope, normalized_value) WHERE verification_status='verified' AND claim_status='active'` | Authoritative (status mutable) |
| `identity_resolution` | PK `resolution_id` | `record_a`, `record_b`, `resolution_kind`, `resolution_status`, `evidence`, `created_seq` | manual only; no physical merge | Authoritative |

### 5.1 Kind enumeration (closed; extended only by migration)

DS-02 core: `assertion`, `claim`, `dataset`, `selection`, `note_derived`, `generic`. DS-04: `material`, `specimen`, `specimen_state`, `plan`, `attempt`, `event`, `observation`, `batch`, `configuration_use_binding`, plus **`place`** (physical scientific place; PIN-03). DS-05: `instrument`, `component`, `structure_group`, `installation_epoch`, `configuration_template`, `configuration_revision`, `calibration`, `adjustment`, `verification`, `incident`, `instrument_state`. DS-07: `analysis_attempt`, `analysis_input_binding`, `derived_value`, `figure`, `manuscript_work`, `manuscript_version`, `evidence_link`, `evidence_package`. DS-10 wire `type` keys map to kinds through the catalog (for example `experiment_attempt`→`attempt`, `configuration_verification`→`verification`, narrow-fixture `measurement_event`/`configuration_change`→`event`).

### 5.2 Revision and pointer rules

- **Creation order:** insert `record` with `current_revision=1` (deferred FK), insert `record_revision` revision 1 (its FK to `record` is immediate), then evidence and receipt rows; the deferred pointer FK is checked at `COMMIT` (probe PT-1).
- A correction inserts revision n+1 with `base_revision=n` and moves the pointer in the same transaction after an **expected-base compare** (`ADM_STALE_BASE` on mismatch). This mutation-base CAS applies only to corrections; historical evidence pins reference any existing `record_revision` without CAS (DS-10 §2.3, §5.6).
- A real-world change is a **new record** linked by `supersedes`; a correction is `revision_of` (DS-04 §4, DS-05 §3.6). Template version, configuration-state `record_id` and envelope revision are distinct identities.
- `validated_catalog_version` records the catalog under which the attributes were validated; the composite FK guarantees that the type version was a member of that catalog (probe CM-1). A later catalog never re-validates or rewrites old revisions.

## 6. Relations, actor slots, field evidence and unknowns (SC-C02)

### 6.1 Relations

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `relation` | PK `relation_id`; `UNIQUE(domain_id,relation_id)`; deferred FK (`relation_id`,`current_revision`) | `rel_type`, `current_revision`, `created_seq` | pointer trigger as `record` | Identity + pointer |
| `relation_revision` | PK (`relation_id`,`revision`); `UNIQUE(domain_id,relation_id,revision)`; FK (`domain_id`,`subject_record_id`) and (`domain_id`,`object_record_id`) → `record`; FK (`domain_id`,`subject_record_id`,`subject_revision`) and the object equivalent → `record_revision` (when pinned); FK (`validated_catalog_version`,`rel_type`,`rel_version`) → `catalog_relation_type` | `subject_mode`,`object_mode` ∈ {`pinned`,`logical`}, `qualifiers` JSON, `evidence_status` ∈ {`stated`,`inferred`,`pending`}, `intent` ∈ {`actual`,`planned`} (nullable), `relation_status`, `base_revision`, `operation_pk`, `created_seq` | `pinned ⇔ revision NOT NULL`; no uniqueness on endpoint tuples | Authoritative, immutable |

Inverse relations and DS-05/DS-07 inverse views are queries; there is no `attempt_used_configuration` relation type (DS-04 N14).

### 6.2 Field evidence (exact DS-10 enumerations)

| Table | Keys / FKs | Required fields | Checks | Class |
|---|---|---|---|---|
| `field_evidence` | PK `evidence_id`; target either (`domain_id`,`record_id`,`record_revision`) → `record_revision` **or** (`domain_id`,`relation_id`,`relation_revision`) → `relation_revision`; FK (`domain_id`,`source_id`,`source_revision`) → `source_capture`; FK `operation_pk` → `operation` | `target_kind` ∈ {`record`,`relation`} (DS-10 receipt values), `path` (`attributes.<n>`, `qualifiers.<n>`, `unknowns.<slot>`, `$assertion`), `evidence_origin` ∈ {`proposal`,`manual_entry`}, `basis` ∈ {`source_anchor`,`trusted_context`,`derived`,`unknown`} (NULL only for `manual_entry`), `anchor_start`,`anchor_end`,`anchor_quote`,`anchor_digest` (`prims.review.anchor/1`), `context_ref`, `context_value` JSON, `derivation`, `reason`, `certainty` ∈ {`explicit_statement`,`deterministic_normalization`,`contextual_resolution`,`inferred_interpretation`,`generated_suggestion`,`unknown`,`conflict`}, `epistemic_status` ∈ {`reported`,`measured`,`derived`,`estimated`,`assumed`,`inferred`,`unknown`}, `created_seq` | exactly one target pair, consistent with `target_kind`; partial `UNIQUE(record_id,record_revision,path)` and `UNIQUE(relation_id,relation_revision,path)`; `basis='source_anchor' ⇒ anchor NOT NULL`; `basis='trusted_context' ⇒ context_ref NOT NULL`; `basis='derived' ⇒ derivation NOT NULL`; `basis='unknown' ⇒ reason NOT NULL`; `evidence_origin='proposal' ⇒ basis NOT NULL`; `evidence_origin='manual_entry' ⇒ basis IS NULL AND anchor IS NULL` | Authoritative, immutable |
| `operation_anchor` | PK `anchor_row_id`; same target FKs; FK source | `anchor_start`,`anchor_end`,`anchor_quote`,`anchor_digest`, `operation_pk` | one per admitted operation anchor (`create_object` → receipt path `$operation`; `add_relation` anchors are retained but listed through `$assertion`) | Authoritative, immutable |

Rules:

- **Wire → row (proposal origin):** each `FieldEvidence` at path P of an admitted operation becomes exactly one row with the wire values copied verbatim; `anchor` becomes the anchor columns and digest; `context_ref` becomes `context_ref` + `context_value`. **Row → wire** reproduces the original object byte-identically under the canonical profile (test FE-1 over every DS-10 §2.5/§2.8/§5.6 evidence object).
- **Manual entry mapping:** manual structured entry (DS-09 I-S05) creates a `source_capture` with `channel='manual_entry'` holding the exact submitted entry, and evidence rows with `evidence_origin='manual_entry'`, the user-declared `certainty` (default `explicit_statement`) and `epistemic_status` (default `reported`), `basis NULL` and the manual source FK. This is the DS-04 `field_provenance {source_ref: {kind: manual_entry, id}, selector, certainty}` form; it never fabricates a wire `basis` or anchor. Test FE-2 asserts Domain `field_provenance` ↔ row ↔ (proposal origin only) wire `FieldEvidence` as a bijection over both origins.
- **Receipt linkage:** `source_links` are generated from `operation_anchor` rows of record targets (`$operation`) plus `field_evidence` rows with `basis='source_anchor'`; `unanchored_evidence` from rows with `basis` ∈ {`unknown`,`derived`} and no anchor (DS-10 §5.5). Each entry appears exactly once. Every evidence row's `operation_pk` has exactly one receipt (§8.1).
- **Polymorphic target integrity:** two FK pairs plus the exactly-one `CHECK` (probe FE-3: a row naming a nonexistent target revision, or both targets, is rejected).
- **Restore check:** recompute every receipt's link lists from rows and compare with the stored canonical receipt; mismatch → `ADM_RECEIPT_INTEGRITY` incident (§11).

### 6.3 Actor slots and identifier claims (PIN-02 disposition)

| Table | Keys / FKs | Required fields | Rules |
|---|---|---|---|
| `actor_slot` | PK (`record_id`,`record_revision`,`path`); FK (`domain_id`,`record_id`,`record_revision`) → `record_revision`; FK `actor_id` → `actor` | exactly one of `actor_id` / `unknown_reason`; `evidence_id` (nullable for manual) | Holds every `ActorRef` attribute value (`operator`, `performed_by`, custodian). The attributes JSON must not contain that path (validator). An `{"actor_id"}` that does not resolve to an `actor` row is rejected; arbitrary actor text is rejected (DS-10 §2.7 `ActorRef`); scientific operator identity is not application authorization. |

`record_revision.actor_id` (the recorder) follows the same rule. Identifier claims are authoritative only as `identifier_claim` rows; DS-04 `external_ids` and DS-05 `serial_claims` are read views of those rows, never writable attributes (no duplicate representation).

### 6.4 Wire ↔ physical value table

| Wire (DS-09/10) | Physical | Mapping |
|---|---|---|
| capture scope kind `"capture"` | `operation.operation_kind='capture'` | identity |
| admission scope kind `"admission"` | `operation.operation_kind='admission'` | identity; the canonical operation preimage keeps `"admission"` (DS-10 §5.5) |
| local operations (correction, manual create/revise, review decisions, effects) | `capture_correction`, `manual_create`, `manual_revise`, `review_edit`, `review_reject`, `review_reopen`, `review_defer`, `review_approve`, `intake`, `checkpoint`, `backup`, `restore_inspect`, `recovery_candidate`, `promote`, `retire`, `migrate`, `rollback` | physical-only; never emitted in a DS-09/10 preimage |
| `basis`, `certainty`, `epistemic_status`, `evidence_status`, `target_kind` | same strings | identity, `CHECK` over the wire set |
| — | `evidence_origin='manual_entry'` | physical-only; Domain `SrcRef.kind=manual_entry` (DS-04 §2) |

## 7. Exclusive intervals and transition-specific evidence (SC-C04)

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `interval_transition` | PK `transition_id`; FK (`domain_id`,`source_id`,`source_revision`) → `source_capture`; `UNIQUE(source_id,source_revision,anchor_start,anchor_end)` | `anchor_quote`, `anchor_digest`, `time_lo_utc`,`time_hi_utc` (possible range; nullable when unconvertible), `zone_status` ∈ {`explicit_offset`,`unknown_offset`}, `created_seq` | one row per distinct source expression that states a transition | Authoritative, immutable |
| `exclusive_interval` | PK (`family`,`owner_record_id`); FK (`domain_id`,`owner_record_id`,`owner_revision`) → `record_revision`; FKs `start_evidence_id`, `end_evidence_id` → `field_evidence` (NOT NULL); FKs `start_transition_id`, `end_transition_id` → `interval_transition` (nullable) | `family` ∈ {`actual_use`,`installation_position`,`specimen_state_aspect`}, `key_a`,`key_b`,`key_c`, `start_lo`,`start_hi`,`end_lo`,`end_hi` (UTC µs or printed-local µs per zone; NULL = unbounded/unknown), `start_zone`,`end_zone` ∈ {`explicit_offset`,`unknown_offset`,`unbounded`}, `source_frame` (source of the printed times), `active`, `overlap_ack_approval_id` | key columns are stable record IDs/role, independent of pinned revisions | Derived in-transaction |

- **Conflict key:** for `actual_use`, `key_a` = stable attempt `record_id`, `key_b` = stable instrument `record_id`, `key_c` = role (DS-04 §3.9, DS-10 §2.7). A new attempt revision does not reset it; a binding correction replaces the row's bounds in the same transaction; superseded/withdrawn bindings set `active=0`.
- **Required evidence:** an interval participates only with `start_evidence_id` and `end_evidence_id` pointing at the binding's `attributes.effective_scope.start`/`.end` evidence rows (DS-10 §2.3.1). Missing either → `GROUP_SEMANTIC`.
- **Transition identity:** a boundary evidence row (`attributes.effective_scope.boundary`, `basis='source_anchor'`) resolves to the `interval_transition` row for its exact (source, revision, start, end) anchor, created if new. Interval A's end and interval B's start **share a transition** only if `A.end_transition_id = B.start_transition_id` (the same row). Two flags, two different anchors, two sources or identical printed times do not establish it.
- **Classification for two active rows with the same key** (possible-range algebra; endpoint ranges never narrowed beyond stated precision; a minute literal `11:30` is `[11:30:00, 11:31:00)`):
  1. *Shared transition*: `A.end_transition_id = B.start_transition_id` and the two endpoint ranges intersect → **disjoint** (`end = start` exactly). If the ranges do not intersect, the boundary is inconsistent → `GROUP_SEMANTIC`.
  2. *Definitely disjoint*: only when every endpoint involved has `explicit_offset` (or is the shared transition) and `A.end_hi <= B.start_lo` or `B.end_hi <= A.start_lo`.
  3. *Definitely overlapping*: `A.start_hi < B.end_lo` and `B.start_hi < A.end_lo`, computed in explicit UTC, or — for `unknown_offset` endpoints printed in the **same source frame** — on the printed local values. The same-frame comparison is used only to *detect* conflict (a blocking, conservative outcome) → `GROUP_ACTUAL_USE_CONFLICT`.
  4. Otherwise **overlap unknown** → `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`: a review candidate admissible only with an `approval_ack` for that code (§9), recorded in `overlap_ack_approval_id`.
- **Null bounds:** missing start → `-∞`; missing or open end → `+∞`. **Unknown offsets** are never assumed equal for disjointness; to compare with an explicit-UTC endpoint, a local value is widened to [local − 14 h, local + 12 h]. **Mixed frames** (different sources with unknown offsets) are never compared on printed values.
- **cf01 stays overlap-unknown:** both bindings have start/end evidence but no boundary evidence, so rule 1 cannot apply. A's end and B's start are both the minute literal `11:30`, i.e. the possible range `[11:30, 11:31)`. Rule 2 fails (offsets unknown, and even with explicit offsets `A.end_hi = 11:31 > B.start_lo = 11:30`). Rule 3 fails (`B.start_hi = 11:31` is not `< A.end_lo = 11:30`). Result: rule 4, matching DS-10 §2.3.1 and §2.8. The V1-P10 positive shape (`11:30 切换至配置 C3` anchored once and referenced by both boundary rows) satisfies rule 1. Probe IV-1 records these classifications.
- Calibration validity is computed at query/admission time, never stored on the binding; zero calibration edges is a valid slot state (V1-P11).
- `record_time_index` (derived in-transaction): (`record_id`,`revision`,`slot`) → `lo`,`hi`,`precision`,`zone_status` for date-range retrieval.

## 8. Operations, receipts, capture and the AI request path

### 8.1 Operations and receipts (SC-C01)

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `operation` | PK `operation_pk` | `store_instance_id`, `lineage_id`, `domain_id`, `issuer` (NULL for `capture`), `actor_id`, `operation_kind` (§6.4), `operation_id`, `payload_digest`, `operation_state` ∈ {`started`,`effect_pending`,`completed`,`failed_no_effect`,`unknown`,`held`}, `state_seq`, `created_seq` | partial `UNIQUE(store_instance_id,lineage_id,domain_id,actor_id,operation_kind,operation_id) WHERE operation_kind='capture'` (DS-09 §3.3 scope); partial `UNIQUE(store_instance_id,lineage_id,domain_id,issuer,actor_id,operation_kind,operation_id) WHERE operation_kind<>'capture'` (DS-10 §5.3 scope); **no receipt column** | Authoritative, state lifecycle-mutable |
| `receipt` | PK `receipt_id`; FK `operation_pk` → `operation`, **UNIQUE** | `receipt_kind`, `receipt_schema`, `receipt_canonical`, `receipt_digest`, `commit_seq` | insert allowed only while the operation is `started`/`effect_pending`; an `AFTER INSERT` trigger sets it `completed`; an update to `completed` without a receipt is rejected | Authoritative, immutable |
| `operation_outcome` | PK `operation_pk` | `outcome_code`, `detail_counts` JSON, `created_seq` | for `failed_no_effect`, `unknown`, `held` | Authoritative, immutable |

State rules:

- **Single-transaction operations** (capture, correction, manual create/revise, review decisions, admission): one transaction inserts the operation (`started`), the effects and the receipt (trigger → `completed`). Rollback leaves nothing; a retry finds no operation and executes normally.
- **Multi-transaction effects** (intake, checkpoint, backup, restore inspection, recovery candidate, promotion, retirement, migration, rollback): T-INTENT inserts the operation (`started`) with its `effect_intent`; external work moves it to `effect_pending`; the terminal transaction either inserts the receipt (→ `completed`) or records `failed_no_effect` (verified that no external effect remains), `unknown` (effect may exist; reconciliation required) or `held` (authority/integrity hold), each with an outcome row. `unknown` and `held` never auto-retry.
- **Replay:** look up by the kind's scope. Different `payload_digest` → `CAP_OPERATION_CONFLICT` / `ADM_OPERATION_CONFLICT` / `EFF_OPERATION_CONFLICT`, no write. Same digest and `completed` → **recheck current authority** for the kind (evidence/read authority for receipts; revoked → `AUTH_NOT_FOUND_OR_DENIED`) → return the stored receipt. `started`/`effect_pending` → `OperationInProgress {state}`; `unknown` → `UnknownOutcome {reconciliation_required:true}` (DS-10 §9 `get_operation`); `held` → held with code; `failed_no_effect` → typed failure. **An unfinished effect never returns a receipt** (probe OR-1).
- A `completed` operation without its receipt, or a receipt whose operation is not `completed`, is an integrity incident (`missing_receipt`).
- `EFF_` is a DS-12 local code family for effect operations, separate from the DS-10 wire namespaces [D-06].

### 8.2 Source capture

| Table | Keys / FKs | Required fields | Checks | Class |
|---|---|---|---|---|
| `source_capture` | PK (`source_id`,`revision`); `UNIQUE(domain_id,source_id,revision)`; FK `operation_pk`; FK (`source_id`,`base_revision`) self | `channel` ∈ {`quick_note`,`manual_entry`,`import`,`conversation_source`}, `original_text` (≤ 20,000 scalars), `text_sha256`, `language`, `encoding`, `normalization`='none', `captured_at` (RFC 3339 with explicit offset, as asserted), `captured_literal`, `clock_status` ∈ {`device_clock`,`user_stated`,`unknown_offset`,`suspect`} [D-07], `recorded_utc`, `recorded_seq`, `event_time_expr` JSON, `declared_context` JSON, `actor_id` or `actor_unknown_reason`, `correction_reason`, `created_seq` | `length(original_text) <= 20000`; revision rule as §5 | Authoritative, immutable |
| `source_attachment` | PK (`source_id`,`revision`,`ordinal`) | `availability`, `bytes_retained`, `file_location_id` / artifact revision | `bytes_retained=1` ⇒ finalized `managed_object` | Authoritative, immutable |

**T-CAP:** `authorize(capture)` → operation lookup → insert operation, `source_capture`, attachments, receipt (`durability:"committed"` only after commit) and projection marker. Text equality is never deduplication. **Uncertain capture clocks:** `captured_at` is stored as asserted; `recorded_seq` orders captures independently of clocks; a capture whose `captured_at` is earlier than the previous capture's while `recorded_seq` is later is stored with `clock_status='suspect'`, never reordered or rejected; trusted-context resolution of relative times uses `captured_at` and discloses its `clock_status` (test CK-1).

### 8.3 Route, request, context, attempt, held response

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `route` | PK (`route_id`,`route_revision`) | `transport_kind` ∈ {`https_adapter`,`manual_bridge`,`dev_fixture`}, `recipient`, `purpose`, `prompt_template_version`, `disclosure_scope` JSON (exact field-path list), `entitlement_ref`, `cost_approval_ref`, `disclosure_approval_ref` (opaque private references), `created_seq` | **content immutable**; any change = new `route_revision` | Authoritative, immutable |
| `route_status` | PK (`route_id`,`route_revision`) | `status` ∈ {`proposed`,`approved`,`suspended`,`retired`}, `approved_by`, `status_seq` | approval applies to one exact revision | Authoritative, lifecycle-mutable |
| `proposal_request` | PK `request_id`; `UNIQUE(domain_id,request_id)`; FKs (`domain_id`,`source_id`,`source_revision`), (`route_id`,`route_revision`), `catalog_version`, `requested_by` | `text_sha256`, `catalog_digest`, `context_digest`, `authority_binding_digest`, authority preimage columns, `store_instance_id`, `lineage_id`, `created_seq` | `disclosure_scope` equals the route revision's list | Authoritative, immutable |
| `request_context` | PK `request_id` | `context_canonical` (exact disclosed bytes), `context_digest` | — | Authoritative, immutable |
| `request_candidate` | PK (`request_id`,`object_id`,`object_revision`); FK (`domain_id`,`request_id`); FK (`domain_id`,`object_id`,`object_revision`) → `record_revision` | `domain_id`, `match_class` | several revisions of one object allowed | Authoritative, immutable |
| `request_attempt` | PK `attempt_id`; FK `request_id` UNIQUE | `attempt_state` ∈ {`prepared`,`dispatched`,`response_received`,`not_sent`,`timeout`,`unknown`,`cancelled`}, `deadline_utc`, `dispatch_authority_digest`, `state_seq`, `raw_sha256`, `raw_bytes`, `store_instance_id`, `lineage_id` | transition trigger per DS-10 §6.3 | Authoritative, lifecycle-mutable |
| `held_response` | PK `held_id` | `claimed_request_id` (only when attributable), `reason_code`, `requested_instance`, `current_instance`, `raw_sha256`, `raw_bytes`, `created_seq` | not persisted in inspection stores | Authoritative, immutable |

**T-REQ** persists request, context, candidates and attempt `prepared` after `authorize(propose)` and `authorize(ai_egress, route revision)`. **T-DISPATCH** recomputes the authority preimage from **current** rows (route revision content and status, domain policy revision, grants, instance, lineage, disclosure scope) and the context digest from the stored bytes; both must equal the request's digests, else the attempt becomes `not_sent` (`REQ_BINDING` or `AUTH_NOT_FOUND_OR_DENIED`); on success it stores `dispatch_authority_digest` and commits `dispatched` **before** bytes leave (test DA-1). **T-INGEST** checks lineage before parsing, then records the response or a held response.

## 9. Proposal, group, review generation, approval and admission (PIN-01, SC-C02)

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `proposal` | PK `proposal_id`; FK (`domain_id`,`request_id`) UNIQUE | `current_revision` (deferred pointer FK) | one per request | Identity + pointer |
| `proposal_revision` | PK (`proposal_id`,`revision`) | `payload_canonical` (≤ 64 KiB), `payload_digest`, `origin` ∈ {`model_response`,`review_edit`}, `actor_id`, `base_revision`, `created_seq` | revision rule | Authoritative, immutable |
| `proposal_group` | PK `group_id`; `UNIQUE(domain_id,group_id)`; `UNIQUE(proposal_id,group_key)` | `domain_id`, `request_id`, `created_seq` | immutable mapping | Authoritative, immutable |
| `group_state` | PK (`group_id`,`proposal_revision`) | `group_digest`, `base_canonical` (DS-10 §5.6 form), `validation_status`, `codes` JSON, `created_seq` | `base_canonical` must equal the encoding derived from `group_pin` rows | Authoritative, immutable |
| `group_pin` | PK (`group_id`,`proposal_revision`,`object_id`,`object_revision`); FK (`request_id`,`object_id`,`object_revision`) → `request_candidate` | `request_id` | **candidate-snapshot membership enforced by FK** (test CS-1) | Authoritative, immutable |
| `review_generation` | PK (`group_id`,`generation`) | `cause` ∈ {`initial`,`reopen`}, `operation_pk` | n+1 only by reopen of a rejected, non-admitted group | Authoritative, immutable |
| `group_decision` | PK `decision_id`; FK (`group_id`,`generation`) | `decision` ∈ {`rejected`,`deferred`}, `reason`, `actor_id`, `operation_pk` | partial `UNIQUE(group_id,generation) WHERE decision='rejected'` | Authoritative, immutable |
| `approval` | PK `approval_id`; `UNIQUE(domain_id,approval_id)`; FKs (`domain_id`,`group_id`), (`group_id`,`review_generation`), (`group_id`,`proposal_revision`) → `group_state`, (`domain_id`,`source_id`,`source_revision`), `catalog_version`, `approved_by` | every DS-10 §5.2 binding field, `base_canonical`, `approval_digest` (`prims.approval/1`), `ack_set_digest` (§9.1), `approved_utc`, `approval_status` ∈ {`active`,`invalidated`,`suspended`,`consumed`}, `status_seq`, `consumed_by_operation_pk` | partial `UNIQUE(group_id) WHERE approval_status='active'`; transitions active→{invalidated,suspended,consumed}; binding columns immutable | Authoritative, lifecycle-mutable |
| `approval_pin` | PK (`approval_id`,`object_id`,`object_revision`) | — | equals the approved revision's `group_pin` rows | Authoritative, immutable |
| `approval_ack` | PK (`approval_id`,`code`,`path`); FK (`domain_id`,`approval_id`) | `note`, `created_seq` | **immutable**; inserted only in the approval's creation transaction (trigger rejects inserts once the approval's `created_seq` is committed, probe AK-1) | Authoritative, immutable |
| `group_admission` | PK `group_id` (terminal); FKs (`domain_id`,`group_id`), (`domain_id`,`approval_id`) UNIQUE, `operation_pk` UNIQUE | `proposal_revision`, `review_generation`, `approved_by`, `commit_seq` | second admission → `ADM_GROUP_ALREADY_ADMITTED` | Authoritative, immutable |

**PIN-01 (addressed by the proposed DS-10 §5.6 amendment):** pins are stored one row per (`object_id`,`object_revision`); `base_canonical` is derived from them (integer for one revision, strictly ascending list of ≥2 for several) and enters the group and approval digests. Single-revision groups produce the previous integer form, so all accepted fixture digests are unchanged. A stored `base_canonical` that is not the canonical derivation of its pin rows is `APPR_DIGEST_MISMATCH` at approval/admission and an integrity incident on restore; nothing is reduced or reordered (DS-10 V1-P13/N29).

### 9.1 Review acknowledgments

- `ack_set_digest = digest("prims.store.approval_ack/1", {approval_id, approval_digest, acks: [{code, path, note}] sorted by (code, path)})` — a **physical-only** integrity digest, not part of the DS-10 approval binding; no accepted fixture changes.
- **Before admission:** recompute `approval_digest` and `ack_set_digest` from rows; require an ack for every review-candidate code in the approved `group_state` (e.g. `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, `GROUP_DUPLICATE_CANDIDATE`); a missing or extra ack, or a digest mismatch → `APPR_DIGEST_MISMATCH`.
- **On restore:** recompute both digests for every approval, suspended or consumed; mismatch → integrity incident.

### 9.2 Lifecycle transactions

T-EDIT (new proposal revision + new group states/pins + invalidate all active approvals of the proposal); T-REJECT (+ invalidate that group's approvals; group locked); T-REOPEN (new generation; nothing revived); T-APPROVE (review authority, valid current state, not rejected in this generation, not admitted, all acks present; approval + pins + acks in one transaction); **T-ADMIT** (one dependency-closed group: `BEGIN IMMEDIATE`; lineage check; open incident in scope → held; operation lookup/replay; `authorize(admit)`; approver's current `review`; approval active/current/unconsumed with digests and acks re-verified; every pin available and authorized; source/catalog/policy current; dependency closure; identifier uniqueness; §7 classification; duplicate actual use; calibration applicability; insert records, revisions, relations, actor slots, field evidence, operation anchors, intervals, `group_admission`, approval `consumed`, operation and receipt → `COMMIT`; no network or file effect inside).

## 10. Datasets, artifacts, file locations and managed bytes

| Table | Keys / FKs | Required fields | Rules | Class |
|---|---|---|---|---|
| `storage_root` | PK `root_id`; FK `domain_id` | `root_kind` ∈ {`external_reference`,`managed`,`working`}, `label`, `root_status` | — | Authoritative |
| `root_binding` | PK `binding_id`; FK `root_id` | `local_path` (private store data, never in public artifacts), `namespace_kind`, `volume_evidence` JSON, `binding_status` | rebind = new row | Authoritative |
| `file_location` | PK `file_location_id`; FK `binding_id`; `UNIQUE(binding_id, rel_path_native)` | `rel_path_native`, `original_name`, `path_norm` (derived) | **native-file location only**; never a physical scientific place (§10.1) | Authoritative, immutable |
| `file_observation` | PK `observation_id`; FK `file_location_id` | separate axes `availability`, `access`, `content_evidence`; `size`, `mtime_utc`, `os_file_id`, `digest`, `observed_utc`, `method` | no combined state column | Authoritative, append-only |
| `artifact`, `artifact_revision`, `replica_assertion`, `manifest_member` | as DS-03 file contracts | digest not unique (same bytes ≠ same observation) | — | Authoritative |
| `dataset_member` | PK (`dataset_record_id`,`dataset_revision`,`member_key`); FK (`domain_id`,`dataset_record_id`,`dataset_revision`) → `record_revision` | exactly one of exact artifact revision or (`file_location_id`, `unresolved_reason`); role; selection; coverage | frozen unresolved never becomes exact | Authoritative, immutable |
| `managed_object` | PK `managed_id`; `UNIQUE(store_rel_path)` | digest, size, `managed_status`, `intent_id` | — | Authoritative, lifecycle-mutable |
| `effect_intent`, `effect_member` | PK `intent_id` / (`intent_id`,`member_key`); FK `operation_pk` | `effect_kind`, `plan_canonical`, `plan_digest`, `intent_state`, per-member expected evidence and outcome | tied to the §8.1 operation state | Authoritative, lifecycle-mutable |

Reference is the default; managed bytes only through T-INTENT → stage create-exclusive → verify → finalize no-replace → T-LINK. Startup reconciliation scans only non-terminal intents. Ambiguous files are never deleted.

### 10.1 Physical scientific places, custody and optical paths (PIN-03 disposition)

- **Places** are `place` records (§5.1: room, cabinet, chamber position, mount) with identity and revisions. DS-04 `located_at` (specimen/state → place) and DS-05 `location_ref` are typed relations to `place` records with effective `TimeExpr` qualifiers and field evidence. Native-file locations are a different table (`file_location`) and never stand for a place.
- **Custody** has one authority: a state record (`specimen_state` or `instrument_state`) with aspect `custody`, whose custodian is an `actor_slot` (ActorRef or typed unknown), whose effective interval is a `TimeExpr` with field evidence, and whose subject is a pinned relation to the specimen or instrument. DS-04 `custody_of` and the DS-05 instrument `custody` attribute are read projections of these state records, never separately writable. Several concurrent custody states are allowed (not an exclusive family); custody never implies ownership or permission.
- **Optical path** is a `structure_group` record with `group_kind='optical_path'` (DS-05 §3.3). An actual-use binding keeps `binding_uses_instrument` → the instrument, and its conflict key stays (attempt, instrument, role). Whether a binding also needs an optional pinned edge to the structure group is a DS-05 owner confirmation (PIN-04) before the WP04 interface freeze; until then the binding `role` (e.g. `pump_path`) carries the path role and no structure-group edge is written.

## 11. Integrity incidents

`integrity_incident` (PK `incident_id`; `incident_kind` ∈ {`receipt_digest_mismatch`,`receipt_links_mismatch`,`missing_receipt`,`approval_binding_mismatch`,`ack_mismatch`,`base_noncanonical`,`managed_bytes_missing`,`digest_mismatch`,`pointer_mismatch`,`lineage_conflict`,`schema_mismatch`}, `domain_id`, `scope_ref`, `detected_seq`, `incident_status` ∈ {`open`,`held`,`resolved`}, `resolution_ref`). Written in its own short transaction; an open incident in scope makes admission/replay there `held`; resolution is an explicit owner operation; nothing auto-retries.

## 12. Source links, indexing and bounded search

Source-linked queries use `field_evidence` and `operation_anchor` by (`source_id`,`source_revision`). Per-domain FTS5 trigram tables `fts_d<domain_ordinal>` [D-05], fed asynchronously from `projection_marker` with `projection_state` coverage; matching happens only inside authorized domain tables (no post-filtering). Candidate order: verified identifier → exact alias → scoped context → substring (FTS for ≥3 code points, escaped bounded scan capped at 500 otherwise); page 20 (max 50); snapshot ≤ 100; every result carries match class, expected revision and coverage. No delete path; lawful purge is an owner-directed, reviewed migration-class procedure (A1-07), not automation.

## 13. Schema versions, migrations and rollback (SC-C05)

`schema_migration` (PK `to_version`; `from_version`, `migration_digest`, `app_build`, `applied_seq`, `outcome`). Version axes stay separate (physical schema, catalog/type versions, record revisions, export format). Forward-only scripted migrations, each with a digest, are applied to a **staged copy** of a store whose writer has been retired at a verified cutoff (§3.2 migration activation); structural checks, semantic fingerprint comparison and an export round trip precede activation of the migrated copy as a new `migration` lineage. Rollback follows §3.2: a new `rollback` lineage from the retained pre-migration copy only when no commit exists after the migration activation cutoff; otherwise both stores are preserved and a separate reconciliation/recovery plan is required. A build refuses to write a newer schema and opens it read-only only if listed read-compatible.

## 14. Backup, restore authority, inspection and promotion (SC-C06)

### 14.1 Independent restore authority

- **Source of authority (never the restored copy):** in priority order — (a) the **live primary store** of the same StoreID when it exists and its writer is `active`: `authorize(actor, domain, 'restore')` for every domain in the backup manifest; (b) otherwise the owner's **recovery authority record** in the recovery kit (DS11 BRM §2, §3.1 "independently current authority source"): a file kept outside the store and outside every backup generation, in the per-user protected location, listing `store_id`, the domain IDs holding `restore`, the policy revisions they came from, the authorized actor and its own digest. The primary writes a new revision of it (never an in-place edit) whenever restore-relevant grants or policy change.
- **Scope check:** target (new, non-existing), StoreID, generation ID, the manifest's domain set (every domain covered) and the operation (`restore_inspect`, `recovery_candidate` or `promote`). Any domain without current authority → the whole operation is denied (V1-N13); there is no partial silent restore.
- **Durable receipt:** the `operation` and receipt are written in the **target** store's first transaction (and, in case (a), also in the live primary), recording the authority source kind, the source record ID/revision and digest, the scope and the actor.
- **No manufactured capability.** A confirmation dialog collects the owner's intent but grants nothing; without (a) or (b) restore is refused. Re-establishing authority after losing both is a separate, explicit setup-class operation (DS11 LSW §1 independent setup control) recorded as its own policy act — owner decision O-10, not a restore option.
- **Trust limit:** in the single-OS-account model, anyone controlling that account can modify the recovery authority record and the store; the record prevents accidental resurrection of revoked grants and confused restores, not a determined local attacker.

### 14.2 Backup and restore inspection

- T-BACKUP-INTENT persists the effect intent with destination and scope; the online backup API produces the cutoff snapshot from the writer connection; managed bytes are copied by digest; the destination manifest and a completion marker (written last, no-replace) establish completion at the destination.
- T-RESTORE: authority per §14.1; validate layout, marker, manifest and digests; copy to a new target; in the copy write a new `store_instance_id`, a `restore_inspection` lineage (parent = backup cutoff), `store_role='restore_inspection'`, designation `recovery_isolated` (never writable) and suspend every `active` approval; verify FK and integrity checks, receipt/approval/ack/context/payload digests, canonical `base` derivations, pointer recomputation, field-evidence ↔ receipt link equality and managed-byte digests. Old-lineage responses are held before parse.

### 14.3 Promotion

From a verified `recovery_candidate` (§3.2) only, with fresh §14.1 authority and an effect intent: for handoff, the old store must be durably `retired` at a cutoff equal to the candidate's base; for disaster replacement, the old node is recorded as lost/unverified and the candidate's cutoff is reported as the known recovery point. The promoted copy gets a new instance, `writer_generation+1`, a `promotion` lineage, designation `active`, `store_role='primary'`; historical approvals stay suspended; attempts stay inert; work after the cutoff is reported as unknown. Promotion is a DS-12 capability beyond DS-10 V1 and is critical-risk.

## 15. Transaction boundary summary

| ID | Transaction | Atomic contents | Outside the transaction |
|---|---|---|---|
| T-GEN | Genesis | `store_meta`, genesis lineage, designation `active`, owner actor, domain (deferred policy FK), policy, grants, catalog rows, FTS tables, operation + receipt | setup intent (before), descriptor (after) |
| T-CAP | Capture / correction | operation, source revision, attachments, receipt, marker | attachment bytes (separate effect) |
| T-MAN | Manual create/revise | operation, manual-entry source, record/revision (deferred pointer), relations, actor slots, field evidence, intervals, receipt | — |
| T-REQ / T-DISPATCH / T-INGEST | AI path | §8.3 | context serialization, transport, parsing |
| T-EDIT / T-REJECT / T-REOPEN / T-APPROVE / T-DEFER | Review | §9.2, each with operation + receipt | — |
| T-ADMIT | Admission | §9.2 | — |
| T-INTENT / T-LINK | File effects | §10 | stage, copy, hash, finalize |
| Backup / restore / candidate / promotion / retirement / migration / rollback | §§3.2, 13, 14 | operation state transitions per §8.1 | file copy, verification |
| T-INCIDENT | Incident | incident row | — |
| T-PROJ | Projection | FTS rows + `projection_state` | — |

## 16. Gap closure map

| Gap | Closure |
|---|---|
| Durable capture idempotency | `operation` with the DS-09 scope (partial unique), T-CAP, §8.1 replay |
| Multiple historical candidate revisions | `request_candidate`/`group_pin`/`approval_pin` rows; DS-10 §5.6 encoding |
| Current authority | in-transaction `authorize`; dispatch recomputation; §14.1 restore authority |
| Review generations / rejected-group reopen | `review_generation`, `group_decision` |
| Consumed approvals | approval status + terminal `group_admission` |
| Per-field evidence | `field_evidence` with exact wire enums, manual mapping, receipt equality |
| Interval conflicts | `exclusive_interval` + `interval_transition` + §7 rules |
| Receipt integrity | receipt-completes-operation trigger, recomputation, incidents |
| Authorized restore and promotion | §§3.2, 14 |

**V1-P11 vs cf01:** zero calibration edges is a valid slot state and asserts nothing about calibration; cf01 remains `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN` (§7) and is admissible only with an explicit `approval_ack` (`development/R1_DESIGN_ACCEPTANCE.md` V1-P11 clarification; DS-10 §2.8).

## 17. Executed probes (bounded)

The DS-12-P02 in-memory probes (plan §13) cover: deferred domain/policy and record/pointer FKs (DP-1, PT-1); domain-consistent composite FKs (DC-1); catalog membership FK (CM-1); polymorphic field-evidence targets and basis checks (FE-3); receipt-completes-operation trigger and no receipt for unfinished effects (OR-1); terminal writer designation (WD-1); immutable acknowledgments (AK-1); transition-identity interval classification including cf01 (IV-1); the restore-authority decision rule (RA-1) and the rollback decision rule (LN-1). IV-1, RA-1 and LN-1 test the specified decision functions in Python, not product code. None of the probes shows that the whole schema is executable.

## 18. Named implementation test obligations

Obligations for the owning packages; none is claimed as existing product functionality.

| ID | Obligation | Package |
|---|---|---|
| PT-T | Current-pointer integrity: pointer equals the newest revision for every record/relation/proposal/domain after each transaction and after restore; an update to a non-successor revision is rejected | WP01 |
| EV-T | Evidence-target integrity: every evidence, actor-slot and operation-anchor row resolves to exactly one existing target revision in the same domain; FE-1/FE-2 round trips | WP01/WP03 |
| DA-1 | Dispatch authority recomputation: revoking `ai_egress`, suspending or revising the route, changing the policy revision, instance or lineage, or changing disclosed bytes between T-REQ and T-DISPATCH → `not_sent`; no bytes leave | WP02 |
| RT-1 | Immutable route content and exact disclosure scope: a route content update is rejected; disclosed context fields equal the scope list exactly | WP02 |
| CK-1 | Uncertain capture clocks: backwards clock, unknown offset and user-stated time captured without reordering, rejection or invented offset; `clock_status` shown | WP01 |
| CO-1 | Durable capture operation identity across restart: kill after commit and before acknowledgment; restart; replay returns the same source/revision; changed payload conflicts | WP01 |
| CS-1 | Candidate-snapshot pin membership: a pin not in `request_candidate` is rejected by FK and outward `GROUP_REF_UNAVAILABLE`; two revisions of one object are both pinnable (V1-P13) | WP02/WP03 |
| EX-1 | Standalone export reader: a reader using only the standard library and the export format description (no PRIMS code) reconstructs records, revisions, relations, pins, field evidence and definitions, and the scientific meaning of a representative chain (attempt, bindings with configuration pins and intervals, observation quantity with unit and uncertainty literal, analysis/figure links) equals the store's | WP05 |
| AK-T | Acknowledgment binding verified before admission and on restore | WP03/WP05 |
| IV-T | §7 rules incl. null bounds, precision ranges, unknown offsets, mixed frames, shared vs distinct transitions, cf01 and V1-P10 | WP03 |
| SR-T | §14.1: restore with only restored grants denied; recovery authority scope mismatch denied; dialog-only confirmation denied | WP05 |
| LN-T | §3.2: a retired lineage cannot be reactivated; rollback refused when newer work exists | WP05 |

## 19. Open decisions

| ID | Decision | Proposed | Closure |
|---|---|---|---|
| D-01 | ID format | prefixed UUIDv4 text | WP01 review |
| D-02 | DEV vs real-use separation | `dev_profile` + path registry | WP01; gate-3 test |
| D-03 | Interval algebra | §7 (transition identity, possible ranges, conservative offsets) | DS-04/05/10 owner confirmation before WP03 freeze |
| D-04 | Scope uniqueness per kind | partial unique indexes, §8.1 | WP01 |
| D-05 | FTS layout | per-domain trigram table | V-05/V-06 |
| D-06 | Local effect error family | `EFF_` | WP01 |
| D-07 | Capture `clock_status` vocabulary | §8.2 | DS-09 owner confirmation |
| PIN-01 | `base` encoding | DS-10 §5.6 (proposed amendment) | DS-10 owner review of the amendment |
| PIN-02 | ActorRef and IdentifierClaim physical form | §6.3 (adopted) | DS-04 owner confirmation |
| PIN-03 | Places and custody | §10.1 (adopted; adds kind `place`) | DS-04/05 owner confirmation before WP04 freeze |
| PIN-04 | Optional binding → structure-group edge | none in R1 unless confirmed | DS-05 owner before WP04 freeze |
